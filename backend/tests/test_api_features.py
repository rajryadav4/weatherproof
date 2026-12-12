"""News pins, help centers (List pattern), household plan and languages, with Claude, Tavily and Photon faked."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app import ai, features
from app.main import app

SOURCES = [{"angle": "outage", "title": "Outage in Leschi", "url": "https://news/1", "content": "c", "published": None},
           {"angle": "cooling", "title": "Cooling centers", "url": "https://city/2", "content": "c", "published": None}]


def _fake_search(monkeypatch):
    async def search(queries, max_results=5):
        return SOURCES
    monkeypatch.setattr(ai, "search_many", search)


def _fake_geocode(monkeypatch, point=(47.6, -122.29)):
    async def geocode(q, client=None):
        return None if "nowhere" in q else point
    monkeypatch.setattr(ai, "geocode", geocode)


def test_language_rule():
    assert ai.language_rule("en") == "" and ai.language_rule(None) == "" and ai.language_rule("xx") == ""
    assert "Spanish" in ai.language_rule("es")


def test_news_pins_geocode_and_drop_bad_sources(monkeypatch):
    features._cache.clear()
    _fake_search(monkeypatch)
    _fake_geocode(monkeypatch)
    incidents = features.Incidents(incidents=[
        features.Incident(kind="outage", title="Power out in Leschi", place="Leschi, Seattle", detail="d", when="today", source=1),
        features.Incident(kind="closure", title="Bad source", place="Pike St", detail="d", when="today", source=9),
        features.Incident(kind="closure", title="Not found", place="nowhere", detail="d", when="today", source=1),
    ])
    monkeypatch.setattr(ai, "parse", lambda *a, **k: incidents)
    out = asyncio.run(features.news_pins())
    assert [p["title"] for p in out["pins"]] == ["Power out in Leschi"]
    assert out["pins"][0]["source"]["url"] == "https://news/1"
    assert asyncio.run(features.news_pins())["cached"] is True


def test_help_centers_merge_by_identity(monkeypatch):
    features._cache.clear()
    _fake_search(monkeypatch)
    _fake_geocode(monkeypatch)
    rows = features.Centers(centers=[
        features.Center(name="Rainier CC", kind="cooling", address="4600 38th Ave S", hours="", website="", description="d", source=2),
        features.Center(name="Rainier Community Center", kind="cooling", address="4600 38th Ave S", hours="10-6",
                        website="https://x", description="d", source=2),
    ])
    monkeypatch.setattr(ai, "parse", lambda *a, **k: rows)
    out = asyncio.run(features.help_centers())
    assert len(out["centers"]) == 1 and out["centers"][0]["hours"] == "10-6" and out["centers"][0]["lat"] == 47.6


def test_plan_for_a_pinned_home(monkeypatch, geodata_dir):
    captured = {}
    _fake_search(monkeypatch)

    async def no_hood(lat, lng):
        return "Georgetown"

    def fake(system, prompt, schema, effort="medium", max_tokens=16000):
        captured["prompt"] = prompt
        return features.HomePlan(
            summary="s", meeting_point="m", evacuation="e",
            threats=[features.Threat(hazard="Earthquake", level="high", why="w", sources=[1, 99], actions=["a"])],
            sections=[features.PlanSection(title="Go-bag", items=["Water"])])

    monkeypatch.setattr(features, "neighborhood", no_hood)
    monkeypatch.setattr(ai, "parse", fake)
    out = TestClient(app).post("/api/plan", json={"adults": 2, "pets": "dog", "lat": 47.61, "lng": -122.33}).json()
    assert out["threats"][0]["official"] is True and out["neighborhood"] == "Georgetown"
    assert out["home"]["lat"] == 47.61 and out["sections"][0]["items"] == ["Water"]
    assert "dog" in captured["prompt"] and "Facts measured at the home" in captured["prompt"]
    assert "Georgetown" in captured["prompt"]


def test_plan_needs_a_home():
    assert TestClient(app).post("/api/plan", json={"adults": 2}).status_code == 422


def test_endpoints_offline_are_503():
    features._cache.clear()
    client = TestClient(app)
    assert client.get("/api/news-pins").status_code == 503
    assert client.get("/api/help-centers").status_code == 503
    assert len(client.get("/api/languages").json()["languages"]) == 6
