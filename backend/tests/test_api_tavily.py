"""Tavily Monitor (baseline, new-URL rule, max_age_hours), Research and Extract endpoints and tools."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from app import assistant, monitor
from app.main import app


def test_max_age_hours_follows_cadence():
    assert monitor.max_age_hours(30) == 0
    assert monitor.max_age_hours(24 * 60) == 24
    assert monitor.max_age_hours(60 * 24 * 60) == 720


def test_first_run_is_baseline_then_only_new_urls_alert():
    store = monitor.MonitorStore()
    assert store.apply("outages", "Power outages", [{"url": "https://a", "title": "A"}]) == []
    new = store.apply("outages", "Power outages", [{"url": "https://a"}, {"url": "https://b", "title": "B"}])
    assert [e["url"] for e in new] == ["https://b"]
    assert store.apply("outages", "Power outages", [{"url": "https://b"}]) == []
    assert store.events[0]["monitorName"] == "Power outages"


class FakeTavily:
    def __init__(self):
        self.calls = []

    async def search(self, query, **kw):
        self.calls.append(kw)
        if "air quality" in query:
            raise RuntimeError("434")
        return {"results": [{"url": f"https://x/{len(self.calls)}", "title": query}]}


def test_run_once_sends_max_age_and_keeps_snapshot_on_error(monkeypatch):
    monkeypatch.setattr(monitor.briefing, "tavily_key", lambda: "tvly-test")
    store, fake = monitor.MonitorStore(), FakeTavily()
    asyncio.run(monitor.run_once(store, fake))
    assert all(c["max_age_hours"] == monitor.max_age_hours(monitor.MINUTES) for c in fake.calls)
    assert "air_quality" in store.errors and "air_quality" not in store.snapshots
    assert len(asyncio.run(monitor.run_once(store, fake))) == len(monitor.MONITORS) - 1


def test_monitor_endpoint_shape():
    body = TestClient(app).get("/api/monitor").json()
    assert body["enabled"] is False and len(body["monitors"]) == len(monitor.MONITORS)


def test_research_offline_is_503():
    assert TestClient(app).post("/api/research", json={"question": "How ready is Ballard for a flood?"}).status_code == 503


def test_read_page_tool_offline_reports_error():
    tools = assistant._tools(47.6, -122.3, [], [])
    tool = next(t for t in tools if t.name == "read_page")
    assert "error" in json.loads(asyncio.run(tool.call({"url": "https://example.org"})))
