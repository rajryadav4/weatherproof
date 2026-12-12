"""Live briefing: citation checker, source numbering and the endpoint (Claude and Tavily are faked)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app import briefing
from app.main import app


def _briefing(ids):
    return briefing.Briefing(status="stay_alert", headline="Wind advisory tonight.", sections=[
        briefing.Section(topic="storms_heat", summary="Wind advisory until 6 am.", actions=["Secure loose items"],
                         source_ids=ids),
        briefing.Section(topic="outages", summary="No current reports found.", actions=[], source_ids=[]),
    ])


SOURCES = [{"id": 1, "kind": "official_alert", "title": "NWS: Wind Advisory", "url": "https://nws.example", "text": ""},
           {"id": 2, "kind": "web", "title": "News", "url": "https://news.example", "text": ""}]


def test_checker_drops_unknown_and_duplicate_ids():
    out = briefing.check_citations(_briefing([1, 1, 2, 9]), SOURCES)
    assert [s["id"] for s in out["sections"][0]["sources"]] == [1, 2]
    assert out["droppedCitations"] == 2
    assert out["sections"][0]["label"] == "Storms and heat"


def test_sources_are_numbered_in_order():
    official = {"alerts": [{"sender": "NWS Seattle", "source": "nws", "event": "Wind Advisory", "url": "u",
                            "headline": "h", "description": "d", "instruction": None, "effective": None}],
                "incidents": [{"type": "Fire", "distanceKm": 1.2, "time": None}]}
    web = [{"topic": "outages", "title": "Outage", "url": "https://x", "content": "c", "published": None}]
    sources = briefing.number_sources(official, {"outlook": []}, web)
    assert [s["id"] for s in sources] == [1, 2, 3]
    assert [s["kind"] for s in sources] == ["official_alert", "official_911", "web"]


def test_official_web_results_are_marked():
    web = [{"topic": "outages", "title": "City Light", "url": "https://seattle.gov/x", "content": "c",
            "published": None, "official": True, "domain": "seattle.gov"}]
    sources = briefing.number_sources({}, {"outlook": []}, web)
    assert sources[0]["kind"] == "official_web" and sources[0]["site"] == "seattle.gov"


def test_model_is_always_opus(monkeypatch):
    assert briefing.MODEL.startswith("claude-opus-")
    assert briefing._opus("claude-haiku-4-5") == briefing.DEFAULT_MODEL
    assert briefing._opus("claude-opus-5") == "claude-opus-5"
    assert briefing._opus(None) == briefing.DEFAULT_MODEL


def test_endpoint_offline_is_503():
    briefing._cache.clear()
    r = TestClient(app).post("/api/briefing", json={"lat": 47.61, "lng": -122.33})
    assert r.status_code == 503


def test_endpoint_with_fakes(monkeypatch):
    briefing._cache.clear()
    monkeypatch.setattr(briefing.config, "offline", lambda: False)

    async def fake_search():
        return [{"topic": "storms_heat", "title": "News", "url": "https://news.example", "content": "c",
                 "published": None}], None

    monkeypatch.setattr(briefing, "web_search", fake_search)
    monkeypatch.setattr(briefing, "ask_claude", lambda sources, lat, lng, lang=None: _briefing([len(sources), 99]))
    client = TestClient(app)
    first = client.post("/api/briefing", json={"lat": 47.61, "lng": -122.33}).json()
    assert first["status"] == "stay_alert" and first["droppedCitations"] == 1 and first["webSearch"]
    assert first["sections"][0]["sources"][0]["url"] == "https://news.example"
    assert client.post("/api/briefing", json={"lat": 47.612, "lng": -122.331}).json()["cached"] is True


def test_no_cited_hazard_means_all_clear():
    quiet = briefing.Briefing(status="stay_alert", headline="Nothing current found.", sections=[
        briefing.Section(topic="storms_heat", summary="No current reports found.", actions=[], source_ids=[]),
        briefing.Section(topic="where_to_get_help", summary="City Light outage line.", actions=[], source_ids=[2]),
    ])
    assert briefing.check_citations(quiet, SOURCES)["status"] == "all_clear"


def test_cited_hazard_keeps_status():
    assert briefing.check_citations(_briefing([1]), SOURCES)["status"] == "stay_alert"
