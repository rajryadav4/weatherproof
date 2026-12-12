"""Tavily Monitor, List, Entity and Research, plus their endpoints (Tavily and Claude are faked)."""

from __future__ import annotations

import asyncio

import pytest
from fastapi.testclient import TestClient

from app import entity, lists, llm, monitor, research, tavily_client
from app.main import app


class FakeTavily:
    """Answers search, extract and research from fixed data."""

    def __init__(self, search=None, extract=None):
        self.search_body = search or {"results": []}
        self.extract_body = extract or {"results": []}
        self.calls = []

    async def search(self, **params):
        self.calls.append(("search", params))
        return self.search_body

    async def extract(self, **params):
        self.calls.append(("extract", params))
        return self.extract_body

    async def research(self, **params):
        self.calls.append(("research", params))
        return {"request_id": "req-1"}

    async def get_research(self, request_id):
        return {"status": "completed", "content": "# Report [1]",
                "sources": [{"title": "KC", "url": "https://kingcounty.gov/x"}], "response_time": 30}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("WEATHERPROOF_BACKEND_DATA", str(tmp_path))
    f = FakeTavily()
    monkeypatch.setattr(tavily_client, "client", lambda: f)
    monitor._state.clear()
    lists._cache.clear()
    entity._cache.clear()
    research._tasks.clear()
    research._done.clear()
    return f


# ---- Monitor ---------------------------------------------------------------

def test_max_age_hours_follows_cadence():
    assert tavily_client.max_age_hours(30) == 0
    assert tavily_client.max_age_hours(60) == 1
    assert tavily_client.max_age_hours(24 * 60) == 24
    assert tavily_client.max_age_hours(60 * 24 * 60) == 720


def test_monitor_ids_change_with_definition():
    m = monitor.MONITORS[0]
    other = monitor.Monitor(m.name, m.kind, m.topic, m.alert_when, query="another query")
    assert m.id != other.id and m.id.startswith("seattle-power-outage-news-")
    assert all(m.kind == "search" for m in monitor.MONITORS)   # official pages are the crawler's job now


def test_search_diff_baseline_then_new_urls():
    items = [{"url": "https://a", "title": "A", "snippet": ""}]
    assert monitor.diff_search(None, items) == []                     # first run is the baseline
    prev = {"items": items}
    new = items + [{"url": "https://b", "title": "B", "snippet": "s"}]
    assert [c["url"] for c in monitor.diff_search(prev, new)] == ["https://b"]
    assert monitor.diff_search({"items": new}, items) == []          # a missing URL is not an alert


def test_page_diff_quotes_new_lines_only():
    old = monitor.page_entry("https://p", "# Alerts\n[Home](https://x)\nWind advisory lifted for the region today")
    same = monitor.page_entry("https://p", "# Alerts\n[Home](https://y)\nWind advisory lifted for the region today")
    assert old["sha256"] == same["sha256"]                            # link targets do not count as a change
    new = monitor.page_entry("https://p", old_text := "# Alerts\nCooling centers open Saturday at 10 am\n"
                             "Wind advisory lifted for the region today\nMay 2")
    changes = monitor.diff_pages({"pages": [old]}, [new])
    assert len(changes) == 1 and changes[0]["excerpt"] == "Cooling centers open Saturday at 10 am"
    assert old_text


def test_monitor_run_keeps_baseline_and_flags_changes(fake):
    m = monitor.Monitor("Test news watch", "search", "outages", "new url", query="q", domains=("seattle.gov",))
    fake.search_body = {"results": [{"url": "https://a", "title": "A", "content": "x"}]}
    assert asyncio.run(monitor.run_one(m, fake)) == []
    params = fake.calls[0][1]
    assert params["max_age_hours"] == tavily_client.max_age_hours(monitor.CADENCE_MINUTES)
    assert params["include_domains_mode"] == "prefer"
    assert (monitor.folder(m) / "snapshot.json").exists() and (monitor.folder(m) / "monitor.json").exists()
    fake.search_body = {"results": [{"url": "https://a"}, {"url": "https://b", "title": "B", "content": "y"}]}
    changes = asyncio.run(monitor.run_one(m, fake))
    assert [c["url"] for c in changes] == ["https://b"] and changes[0]["topic"] == "outages"
    monitor._state.clear()                                             # a restart reads the saved snapshot
    assert monitor._load(m)["changes"][0]["url"] == "https://b"


def test_monitor_refused_run_keeps_snapshot(fake):
    m = monitor.Monitor("Test refused watch", "search", "outages", "new url", query="q")
    fake.search_body = {"results": [{"url": "https://a"}]}
    asyncio.run(monitor.run_one(m, fake))

    async def refuse(**params):
        raise RuntimeError("HTTP 434")

    fake.search = refuse
    assert asyncio.run(monitor.run_one(m, fake)) == []
    st = monitor._load(m)
    assert st["status"] == "refused" and st["snapshot"]["items"][0]["url"] == "https://a"


def test_monitor_extract_keeps_unread_pages(fake):
    m = monitor.Monitor("Test page watch", "extract", "outages", "hash", urls=("https://p1", "https://p2"))
    fake.extract_body = {"results": [{"url": "https://p1", "raw_content": "one line that is long enough here"},
                                     {"url": "https://p2", "raw_content": "two line that is long enough here"}]}
    asyncio.run(monitor.run_one(m, fake))
    fake.extract_body = {"results": [{"url": "https://p1", "raw_content": "one line that is long enough here"}],
                         "failed_results": [{"url": "https://p2"}]}
    asyncio.run(monitor.run_one(m, fake))
    st = monitor._load(m)
    assert {p["url"] for p in st["snapshot"]["pages"]} == {"https://p1", "https://p2"}
    assert "p2" in st["error"]
    assert any(c[1].get("extract_depth") == "advanced" for c in fake.calls)   # retried with advanced


# ---- List ------------------------------------------------------------------

def test_list_identity_and_merge():
    rows = [
        {"name": "Garfield Community Center", "website": "https://seattle.gov/parks/garfield", "address": "2323 E Cherry St",
         "hours": "", "kind": "cooling", "description": "", "source": "s1"},
        {"name": "Garfield Community Center", "website": "", "address": "2323 E Cherry St", "hours": "10-8",
         "kind": "cooling", "description": "AC", "source": "s2"},
        {"name": "Mary's Place", "website": "https://www.marysplaceseattle.org/", "address": "", "hours": "",
         "kind": "shelter", "description": "", "source": "s3"},
        {"name": "Marys Place Shelter", "website": "https://marysplaceseattle.org/help", "address": "", "hours": "24h",
         "kind": "shelter", "description": "", "source": "s4"},
    ]
    kept, merged = lists.merge(rows)
    assert len(kept) == 2
    garfield = next(r for r in kept if r["name"].startswith("Garfield"))
    assert garfield["hours"] == "10-8" and garfield["website"]        # blanks filled from the other row
    assert merged and merged[0]["folded"]


def test_list_build_drops_unsourced_rows(fake, monkeypatch):
    fake.search_body = {"results": [{"url": "https://seattle.gov/cool", "title": "Cooling", "content": "x", "score": 0.9}]}
    fake.extract_body = {"results": [{"url": "https://seattle.gov/cool", "raw_content": "Cooling centers: Garfield"}]}
    rows = lists.Rows(rows=[
        lists.Row(name="Garfield CC", website="", description="Cooling", kind="cooling", address="2323 E Cherry St",
                  hours="", source_id=1),
        lists.Row(name="Invented", website="", description="", kind="cooling", address="", hours="", source_id=99),
    ])
    monkeypatch.setattr(lists, "ask_rows", lambda spec, sources: rows)
    out = asyncio.run(lists.build("help-centers"))
    assert [r["name"] for r in out["rows"]] == ["Garfield CC"] and out["droppedRows"] == 1
    assert out["rows"][0]["source"] == "https://seattle.gov/cool"
    assert out["stop"] == "every angle ran" and "Not exhaustive" in out["coverage"]["note"]
    searches = [c[1] for c in fake.calls if c[0] == "search"]
    assert len(searches) == len(lists.LISTS["help-centers"].angles)
    assert all(s["search_depth"] == "advanced" and s["max_results"] == 10 for s in searches)
    monkeypatch.setattr(lists.config, "offline", lambda: False)
    assert lists.cached_rows("help-centers")[0]["name"] == "Garfield CC"


# ---- Entity ----------------------------------------------------------------

def _ident(status="identified"):
    return entity.Identification(status=status, name="Mary's Place", entity_type="organization",
                                 identified_by="name + marysplaceseattle.org", domain="marysplaceseattle.org",
                                 read_urls=["https://marysplaceseattle.org/about"],
                                 candidates=[] if status == "identified" else [
                                     entity.Candidate(name="Mary's Place Seattle", website="https://a", differs_by="WA"),
                                     entity.Candidate(name="Mary's Place NC", website="https://b", differs_by="NC")])


def test_entity_ambiguous_returns_candidates(fake, monkeypatch):
    fake.search_body = {"results": [{"url": "https://a", "title": "A"}]}
    monkeypatch.setattr(entity.llm, "parse", lambda *a, **k: _ident("ambiguous"))
    out = asyncio.run(entity.profile("Mary's Place"))
    assert out["status"] == "ambiguous" and len(out["candidates"]) == 2
    assert not any(c[0] == "extract" for c in fake.calls)             # never fills a record it cannot identify


def test_entity_fill_keeps_only_sourced_values(fake, monkeypatch):
    fake.search_body = {"results": [{"url": "https://marysplaceseattle.org/about", "title": "About"}]}
    fake.extract_body = {"results": [{"url": "https://marysplaceseattle.org/about", "raw_content": "Shelter for families"}]}
    record = entity.Record(
        fields=[entity.FieldValue(field="description", value="Family shelter", source_id=1),
                entity.FieldValue(field="phone", value="555", source_id=42)],
        recent_signals=[], unknown=[entity.Unknown(field="hours", tried="about page")])
    answers = iter([_ident(), record])
    monkeypatch.setattr(entity.llm, "parse", lambda *a, **k: next(answers))
    out = asyncio.run(entity.profile("Mary's Place", website="https://marysplaceseattle.org"))
    assert out["status"] == "identified" and out["domain"] == "marysplaceseattle.org"
    assert out["fields"] == [{"field": "description", "value": "Family shelter",
                              "source": "https://marysplaceseattle.org/about"}]
    assert {u["field"] for u in out["unknown"]} == {"hours", "phone"}
    assert any("site:marysplaceseattle.org" in c[1]["query"] for c in fake.calls if c[0] == "search")


# ---- Research --------------------------------------------------------------

def test_research_prompt_carries_place_and_known_facts():
    p = research.prompt("heat", 47.61, -122.33, ["Active alert: Heat Advisory."], "Capitol Hill")
    assert "Capitol Hill" in p and "Heat Advisory" in p and "Cite every claim" in p


def test_research_start_reuses_and_polls(fake):
    first = asyncio.run(research.start("smoke", 47.61, -122.33, []))
    again = asyncio.run(research.start("smoke", 47.611, -122.331, []))
    assert first["requestId"] == again["requestId"] == "req-1" and again["reused"]
    assert fake.calls[0][1]["model"] == "mini"
    done = asyncio.run(research.get("req-1"))
    assert done["status"] == "completed" and done["sources"][0]["url"].startswith("https://kingcounty")


# ---- endpoints -------------------------------------------------------------

def test_status_lists_all_capabilities():
    body = TestClient(app).get("/api/tavily/status").json()
    assert [c["capability"] for c in body["capabilities"]] == ["crawl", "search", "monitor", "list", "entity", "factcheck", "research"]
    assert body["model"].startswith("claude-opus-")


def test_endpoints_offline_are_503():
    c = TestClient(app)
    assert c.get("/api/lists/help-centers").status_code == 503
    assert c.post("/api/entity", json={"name": "Mary's Place"}).status_code == 503
    assert c.post("/api/rumor-check", json={"claim": "West Seattle Bridge is closed"}).status_code == 503
    assert c.post("/api/rumor-check", json={"claim": "no"}).status_code == 422
    assert c.post("/api/research", json={"lat": 47.6, "lng": -122.3, "topic": "heat"}).status_code == 503
    assert c.get("/api/lists/nope").status_code == 422
    assert c.get("/api/monitor").json()["enabled"] is False


def test_llm_errors_become_503(fake, monkeypatch):
    def boom(*a, **k):
        raise llm.LLMUnavailable("No Claude credentials")

    monkeypatch.setattr(lists, "ask_rows", boom)
    r = TestClient(app).get("/api/lists/road-closures")
    assert r.status_code == 503 and "Claude" in r.json()["detail"]
