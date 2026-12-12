"""Tavily search layer: parameters, cleaning and failure handling (Tavily is faked)."""

from __future__ import annotations

import asyncio
import sys
import types

from app import tavily_client
from app import web_search as ws


def test_tavily_key_from_cli_config(tmp_path, monkeypatch):
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(ws.Path, "home", lambda: tmp_path)
    (tmp_path / ".tavily").mkdir()
    (tmp_path / ".tavily" / "config.json").write_text('{"auth": {"apiKey": "tvly-abc"}}')
    assert ws.tavily_key() == "tvly-abc"


def test_params_follow_the_skill():
    news = ws.search_params(ws.SEARCHES[0])
    assert news["search_depth"] == "advanced" and news["max_results"] == 10
    assert news["chunks_per_source"] == 3 and news["max_age_hours"] == 0
    assert news["topic"] == "news" and "country" not in news
    assert news["include_domains_mode"] == "prefer" and news["include_domains"]
    assert all(len(s.query) < 400 for s in ws.SEARCHES)
    general = ws.search_params(next(s for s in ws.SEARCHES if not s.news))
    assert general["topic"] == "general" and general["country"] == "united states"


def test_official_domains():
    assert ws.is_official("https://www.seattle.gov/city-light/outages")
    assert ws.is_official("https://alerts.weather.gov/x")
    assert ws.is_official("https://wsdot.wa.gov/travel")
    assert not ws.is_official("https://www.seattletimes.com/x")
    assert not ws.is_official("https://notseattle.gov.example.com/")


def _r(url, score, title="t"):
    return {"url": url, "score": score, "title": title, "content": "  some   text ", "published_date": None}


def test_clean_filters_dedupes_and_ranks(monkeypatch):
    monkeypatch.setattr(ws, "PER_TOPIC", 2)
    raw = [
        ("outages", {"results": [_r("https://news.example/a", 0.9), _r("https://weak.example", 0.1),
                                 _r("https://www.seattle.gov/outage/", 0.5)]}),
        ("outages", {"results": [_r("https://seattle.gov/outage", 0.7), _r("https://news.example/b", 0.8)]}),
        ("road_closures", {"results": [_r("https://wsdot.wa.gov/x", 0.6)]}),
    ]
    out = ws.clean(raw)
    urls = [r["url"] for r in out]
    assert "https://weak.example" not in urls                       # below MIN_SCORE
    outages = [r for r in out if r["topic"] == "outages"]
    assert len(outages) == 2                                        # PER_TOPIC
    assert outages[0]["official"] and outages[0]["score"] == 0.7    # merged duplicate, official first
    assert outages[1]["url"] == "https://news.example/a"
    assert outages[0]["content"] == "some text"
    summary = ws.summarize(out)
    assert summary["outages"] == {"results": 2, "independentSources": 2, "official": 1}


def test_run_reports_partial_failure(monkeypatch):
    monkeypatch.setattr(tavily_client.config, "offline", lambda: False)
    monkeypatch.setenv("TAVILY_API_KEY", "tvly-test")
    calls = []

    class FakeClient:
        def __init__(self, **kwargs):
            pass

        async def search(self, **params):
            calls.append(params)
            if "Puget" in params["query"]:
                raise RuntimeError("boom")
            return {"results": [_r(f"https://x.example/{len(calls)}", 0.8),
                                _r(f"https://www.seattle.gov/{len(calls)}", 0.6)]}

        async def extract(self, urls, extract_depth, **kw):
            extracts.append((urls[0], extract_depth))
            if "seattle.gov/1" in urls[0]:  # one official page is unreadable even with advanced
                return {"results": [], "failed_results": [{"url": urls[0], "error": "x"}]}
            return {"results": [{"url": urls[0], "raw_content": "full   page text"}]}

    extracts = []
    monkeypatch.setitem(sys.modules, "tavily", types.SimpleNamespace(AsyncTavilyClient=FakeClient))
    results, note = asyncio.run(ws.run())
    assert len(calls) == len(ws.SEARCHES)
    assert results and "outages" in note
    read = [r for r in results if r.get("read")]
    assert read and read[0]["content"] == "full page text" and read[0]["official"]
    assert ("https://www.seattle.gov/1", "advanced") in extracts   # basic failed, retried with advanced
    assert "Could not read 1 official page" in note


def test_run_without_key(monkeypatch, tmp_path):
    monkeypatch.setattr(tavily_client.config, "offline", lambda: False)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    monkeypatch.setattr(ws.Path, "home", lambda: tmp_path)
    results, note = asyncio.run(ws.run())
    assert results == [] and "TAVILY_API_KEY" in note


def test_test_and_staging_sites_are_not_official():
    from app.web_search import is_official
    assert is_official("https://www.seattle.gov/city-light/outages")
    assert is_official("https://sdotblog.seattle.gov/2026/12/11/x")
    assert not is_official("https://test-qa.seattle.gov/page")
    assert not is_official("https://staging.wsdot.wa.gov/x")
    assert not is_official("https://dev2.kingcounty.gov/x")
    assert is_official("https://devices.seattle.gov/x") is True   # a word that only starts with "dev" is fine
