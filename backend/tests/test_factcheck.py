"""Rumor check (factcheck.py): evidence gathering, the citation check and the two-source rule (Tavily and Claude faked)."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import crawler, factcheck, llm, tavily_client
from app.main import app
from tests.test_tavily_capabilities import FakeTavily

RESULTS = {"results": [
    {"url": "https://sdotblog.seattle.gov/2026/12/11/bridge", "title": "West Seattle Bridge closed overnight",
     "content": "The West Seattle Bridge is closed in both directions until 5 a.m.", "score": 0.9},
    {"url": "https://kiro7.com/news/bridge", "title": "Bridge closed", "content": "Crews closed the bridge.", "score": 0.8},
    {"url": "https://blog.example.com/x", "title": "Low", "content": "unrelated", "score": 0.1},
]}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("WEATHERPROOF_BACKEND_DATA", str(tmp_path))
    f = FakeTavily(search=RESULTS, extract={"results": [{"url": RESULTS["results"][0]["url"],
                                                         "raw_content": "Full SDOT post: bridge closed until 5 a.m."}]})
    monkeypatch.setattr(tavily_client, "client", lambda: f)
    monkeypatch.setattr(crawler, "fresh_pages", lambda *a, **k: [])
    factcheck._cache.clear()
    return f


def judged(verdict, *evidence):
    return factcheck.Judgment(claim="The West Seattle Bridge is closed.", verdict=verdict, summary="s",
                              what_to_do="Use the lower bridge.",
                              evidence=[factcheck.Evidence(source_id=i, stance=st, quote="q") for i, st in evidence])


def test_search_prefers_official_and_is_fresh():
    news = factcheck.search_params("West Seattle Bridge closed", news=True)
    web = factcheck.search_params("I-5 closed", news=False)
    assert news["topic"] == "news" and news["max_age_hours"] == 0 and news["include_domains_mode"] == "prefer"
    assert news["query"] == "West Seattle Bridge closed"
    assert web["query"] == "I-5 closed Seattle" and web["country"] == "united states"


def test_crawled_matches_need_shared_words(monkeypatch):
    pages = [{"url": "https://a", "title": "West Seattle Bridge closure", "text": "bridge closed tonight"},
             {"url": "https://b", "title": "Heat advisory", "text": "cooling centers open"}]
    monkeypatch.setattr(crawler, "fresh_pages", lambda *a, **k: pages)
    assert [p["url"] for p in factcheck.crawled_matches("Is the West Seattle Bridge closed?")] == ["https://a"]


def test_check_drops_unknown_sources_and_keeps_official_true():
    sources = factcheck.number_sources([], [], [
        {"url": "https://sdotblog.seattle.gov/p", "title": "SDOT", "content": "closed", "official": True, "domain": "sdotblog.seattle.gov"}])
    out = factcheck.check(judged("true", (1, "supports"), (9, "supports")), sources)
    assert out["verdict"] == "true" and out["droppedEvidence"] == 1 and out["grounding"]["official"] == 1


def test_one_unofficial_site_is_not_enough():
    sources = factcheck.number_sources([], [], [
        {"url": "https://kiro7.com/a", "title": "K", "content": "c", "official": False, "domain": "kiro7.com"},
        {"url": "https://kiro7.com/b", "title": "K2", "content": "c", "official": False, "domain": "kiro7.com"}])
    out = factcheck.check(judged("false", (1, "contradicts"), (2, "contradicts")), sources)
    assert out["verdict"] == "unverified" and out["downgraded"]


def test_two_independent_sites_are_enough():
    sources = factcheck.number_sources([], [], [
        {"url": "https://kiro7.com/a", "title": "K", "content": "c", "official": False, "domain": "kiro7.com"},
        {"url": "https://komonews.com/b", "title": "M", "content": "c", "official": False, "domain": "komonews.com"}])
    assert factcheck.check(judged("true", (1, "supports"), (2, "supports")), sources)["verdict"] == "true"


def test_check_claim_end_to_end(fake, monkeypatch):
    seen = {}

    def parse(system, prompt, schema, **k):
        seen["prompt"] = prompt
        return judged("true", (2, "supports"))

    monkeypatch.setattr(llm, "parse", parse)
    alerts = [{"source": "nws", "sender": "NWS Seattle", "event": "Wind Advisory", "headline": "Gusts to 50 mph",
               "url": "https://weather.gov/x"}]
    out = asyncio.run(factcheck.check_claim("West Seattle Bridge closed", alerts, "47.57,-122.37"))
    assert out["verdict"] == "true" and out["evidence"][0]["site"] == "sdotblog.seattle.gov"
    assert "Full SDOT post" in seen["prompt"] and "Wind Advisory" in seen["prompt"]
    assert "blog.example.com" not in seen["prompt"]                      # below MIN_SCORE
    assert [c[0] for c in fake.calls] == ["search", "search", "extract"]
    again = asyncio.run(factcheck.check_claim("West  Seattle Bridge closed", alerts, "47.57,-122.37"))
    assert again["cached"] and len(fake.calls) == 3


def test_endpoint(fake, monkeypatch):
    monkeypatch.setattr(llm, "parse", lambda *a, **k: judged("false", (1, "contradicts")))
    r = TestClient(app).post("/api/rumor-check", json={"claim": "West Seattle Bridge is closed", "lat": 47.57, "lng": -122.37})
    assert r.status_code == 200 and r.json()["verdict"] == "false"
