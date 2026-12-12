"""Tavily Crawl: link following, freshness, change events, persistence and the endpoints (Tavily is faked)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import briefing, crawler, lists, monitor, tavily_client
from app.main import app

NOW = datetime(2026, 12, 12, 18, 0, tzinfo=timezone.utc)
FEED = crawler.Source("test-feed", "Test feed", "feed", "https://blog.example/", ("outages",), 30,
                      r"^https://blog\.example/20\d\d/\d\d/\d\d/[^/]+/?$", max_new=2)
PAGE = crawler.Source("test-page", "Test status page", "page", "https://status.example/outages", ("outages",), 15)
SITE = crawler.Source("test-site", "Test site", "site", "https://city.example/em", ("where_to_get_help",), 1440,
                      instructions="shelters", select_paths=("/em/.*",))

INDEX = """# Blog
[Old post](https://blog.example/2026/09/01/old-news/)
[Storm outage update](https://blog.example/2026/12/10/storm-outage-update/#comments)
[Crews restore power](https://blog.example/2026/12/11/crews-restore-power/)
[Snow tips](https://blog.example/2026/12/05/snow-tips/)
![img](https://blog.example/wp-content/2026/12/pic.jpg)
[About](https://blog.example/about/)
"""


class FakeTavily:
    def __init__(self):
        self.pages: dict[str, tuple[str, str]] = {}
        self.map_urls: list[str] = []
        self.calls: list[tuple] = []
        self.fail_basic: set[str] = set()

    async def extract(self, urls, extract_depth="basic", format="markdown", **kw):
        self.calls.append(("extract", tuple(urls), extract_depth))
        ok = [u for u in urls if u in self.pages and not (extract_depth == "basic" and u in self.fail_basic)]
        return {"results": [{"url": u, "raw_content": self.pages[u][0], "title": self.pages[u][1]} for u in ok],
                "failed_results": [{"url": u} for u in urls if u not in ok]}

    async def map(self, url, **params):
        self.calls.append(("map", url, params))
        return {"results": self.map_urls}


@pytest.fixture
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("WEATHERPROOF_BACKEND_DATA", str(tmp_path))
    monkeypatch.setattr(crawler.config, "offline", lambda: False)
    monkeypatch.setattr(crawler, "SOURCES", [FEED, PAGE, SITE])
    monkeypatch.setattr(crawler, "BY_ID", {s.id: s for s in [FEED, PAGE, SITE]})
    monkeypatch.setattr(crawler, "utcnow", lambda: NOW)
    crawler._pages.clear(); crawler._events.clear(); crawler._runs.clear()
    monkeypatch.setattr(crawler, "_loaded", True)
    f = FakeTavily()
    f.pages = {
        "https://blog.example/": (INDEX, "Blog"),
        "https://blog.example/2026/12/11/crews-restore-power/": ("# Crews restore power\nCity Light crews restored power to 4,000 customers after the outage.", "Crews restore power | Powerlines"),
        "https://blog.example/2026/12/10/storm-outage-update/": ("# Storm\nWind storm outage update: 12,000 without power, restoration expected tonight.", "Storm outage update"),
        "https://blog.example/2026/12/05/snow-tips/": ("Snow tips", "Snow tips"),
        "https://status.example/outages": ("# Outages\nNo major outages right now in the service area today.", "Outages - City Light"),
        "https://city.example/em/shelters": ("# Shelters\nWarming centers and shelter list for severe weather.", "Shelters | City"),
        "https://city.example/em/gone": ("Sorry", "404 Error: Page Not Found"),
    }
    f.map_urls = ["https://city.example/em/shelters", "https://city.example/em/gone"]
    monkeypatch.setattr(tavily_client, "client", lambda: f)
    return f


# ---- pure helpers -----------------------------------------------------------

def test_post_links_follow_recent_posts_newest_first():
    links = crawler.post_links(INDEX, FEED.post_pattern, NOW, 21)
    assert links == ["https://blog.example/2026/12/11/crews-restore-power/",
                     "https://blog.example/2026/12/10/storm-outage-update/",
                     "https://blog.example/2026/12/05/snow-tips/"]          # old post, image and about page left out


def test_blogspot_month_dates():
    md = "[a](https://wasmoke.blogspot.com/2026/11/smoke.html) [b](https://wasmoke.blogspot.com/2026/12/clear.html#x)"
    rx = r"^https://wasmoke\.blogspot\.com/20\d\d/\d\d/[^/]+\.html$"
    assert crawler.post_links(md, rx, NOW, 21) == ["https://wasmoke.blogspot.com/2026/12/clear.html",
                                                   "https://wasmoke.blogspot.com/2026/11/smoke.html"]


def test_titles_topics_and_dates():
    assert crawler.url_date("https://x/2026/08/03/oem-smoke-advisory/") == datetime(2026, 8, 3, tzinfo=timezone.utc)
    assert crawler.title_of("## Find Posts By Topic", "https://x/2026/08/03/oem-smoke-advisory-2/") == "Oem smoke advisory"
    assert crawler._clean_title("Excessive Heat - Emergency Management | seattle.gov") == "Excessive Heat"
    topics = crawler.classify("Smoke from the wildfire: air quality is poor. Smoke expected all week.", ("outages",))
    assert topics == ["outages", "wildfire_smoke"]


# ---- running ---------------------------------------------------------------

def test_first_run_is_baseline_then_new_posts_are_events(fake):
    assert asyncio.run(crawler.run_due()) == []                         # baseline: pages stored, no events
    assert "https://blog.example/2026/12/11/crews-restore-power/" in crawler._pages
    assert len([u for u in crawler._pages if u.startswith("https://blog.example/2026")]) == 2   # max_new
    assert "https://city.example/em/gone" not in crawler._pages        # dead link Map found: dropped
    page = crawler._pages["https://blog.example/2026/12/11/crews-restore-power/"]
    assert page["title"] == "Crews restore power" and page["published"].startswith("2026-12-11")
    # nothing is due again until its cadence passes
    assert asyncio.run(crawler.run_due()) == [] and not [c for c in fake.calls[-1:] if c[0] == "map" and len(fake.calls) > 20]
    # a new post and a changed status page, on a forced run
    fake.pages["https://blog.example/"] = (INDEX + "[New](https://blog.example/2026/12/12/new-outage/)\n", "Blog")
    fake.pages["https://blog.example/2026/12/12/new-outage/"] = ("# New\nOutage in Ballard: 900 customers without power now.", "New outage")
    fake.pages["https://status.example/outages"] = ("# Outages\nNo major outages right now in the service area today.\n"
                                                    "Ballard outage affecting 900 customers, crews on site.", "Outages")
    events = asyncio.run(crawler.run_due(force=True))
    kinds = {(e["source"], e["type"]) for e in events}
    assert ("test-feed", "new") in kinds and ("test-page", "changed") in kinds
    changed = next(e for e in events if e["type"] == "changed")
    assert changed["excerpt"] == "Ballard outage affecting 900 customers, crews on site."


def test_failed_basic_is_retried_advanced_and_failures_back_off(fake):
    fake.fail_basic = {"https://status.example/outages"}
    asyncio.run(crawler.run_due(only=["test-page"]))
    assert ("extract", ("https://status.example/outages",), "advanced") in fake.calls
    assert "https://status.example/outages" in crawler._pages

    async def boom(*a, **k):
        raise RuntimeError("HTTP 434")

    fake.extract = boom
    asyncio.run(crawler.run_due(force=True, only=["test-page"]))
    run = crawler._runs["test-page"]
    assert run["status"] == "refused" and run["failures"] == 1 and run["next_due"] > crawler.iso(NOW)
    assert "https://status.example/outages" in crawler._pages          # the last copy is kept


def test_freshness_and_persistence(fake):
    asyncio.run(crawler.run_due())
    fresh = [p["url"] for p in crawler.fresh_pages("outages", days=3)]
    assert fresh[0] == "https://status.example/outages"                # a status page is current when read
    assert "https://blog.example/2026/12/11/crews-restore-power/" in fresh
    assert "https://city.example/em/shelters" not in [p["url"] for p in crawler.fresh_pages(days=3)]  # reference page
    assert [p["url"] for p in crawler.reference_pages("where_to_get_help")] == ["https://city.example/em/shelters"]
    saved = dict(crawler._pages)
    crawler._pages.clear()
    crawler._loaded = False
    crawler._load()
    assert crawler._pages.keys() == saved.keys()


def test_old_posts_are_pruned(fake):
    asyncio.run(crawler.run_due())
    later = NOW + timedelta(days=61)
    crawler._prune(later)
    assert not any(p.get("published") for p in crawler._pages.values())


# ---- readers ---------------------------------------------------------------

def test_crawl_feeds_monitor_briefing_and_lists(fake):
    asyncio.run(crawler.run_due())
    fake.pages["https://blog.example/"] = (INDEX + "[New](https://blog.example/2026/12/12/new-outage/)\n", "Blog")
    fake.pages["https://blog.example/2026/12/12/new-outage/"] = ("# New\nOutage in Ballard, 900 without power.", "New outage")
    asyncio.run(crawler.run_due(force=True, only=["test-feed"]))
    changes = monitor.crawl_changes(24)
    assert changes and changes[0]["kind"] == "crawl" and changes[0]["topic"] == "outages"
    pages = briefing.crawled_pages()
    sources = briefing.number_sources({}, {"outlook": []}, [{"url": pages[0]["url"], "title": "dup", "content": "",
                                                             "topic": "outages"}], crawled=pages)
    assert sum(1 for s in sources if s["url"] == pages[0]["url"]) == 1  # a crawled page is not repeated from search
    assert briefing.stack([], [], [], pages)[0] == {"capability": "crawl", "used": True,
                                                     "detail": f"{len(pages)} fresh official pages from the crawler"}


def test_endpoints(fake):
    c = TestClient(app)
    body = c.post("/api/crawl/run").json()
    assert body["pages"] >= 4 and {s["id"] for s in body["sources"]} == {"test-feed", "test-page", "test-site"}
    assert c.post("/api/crawl/run?source=nope").status_code == 404
    assert c.get("/api/crawl").json()["freshThisWeek"] >= 2
    assert c.get("/api/help-centers/live").json()["rows"] == []


def test_live_help_centers_only_mapped_rows(monkeypatch):
    lists._cache["help-centers"] = (0.0, {"rows": [{"name": "A", "lat": 47.6, "lng": -122.3}, {"name": "B"}],
                                          "asOf": "2026-12-12 10:00", "inclusion": "x"})
    body = TestClient(app).get("/api/help-centers/live").json()
    assert [r["name"] for r in body["rows"]] == ["A"] and body["unmapped"] == 1
    lists._cache.clear()
