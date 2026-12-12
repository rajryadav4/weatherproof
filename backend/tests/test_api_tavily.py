"""Tavily Monitor (baseline, new-URL rule, max_age_hours), Research and Extract endpoints and tools."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from app import assistant, monitor, tavily_client
from app.main import app


def test_max_age_hours_follows_cadence():
    assert tavily_client.max_age_hours(30) == 0
    assert tavily_client.max_age_hours(24 * 60) == 24
    assert tavily_client.max_age_hours(60 * 24 * 60) == 720


def test_first_run_is_baseline_then_only_new_urls_alert():
    items = [{"url": "https://a", "title": "A", "snippet": ""}]
    assert monitor.diff_search(None, items) == []
    new = monitor.diff_search({"items": items}, [*items, {"url": "https://b", "title": "B", "snippet": "b"}])
    assert [c["url"] for c in new] == ["https://b"]


def test_monitor_event_is_stable_and_in_app_shape():
    change = {"url": "https://b", "title": "B", "excerpt": "b", "at": "2026-01-01T00:00:00+00:00",
              "monitor": "Seattle power outage news", "monitorId": "outages-1"}
    e = monitor.event(change)
    assert e == monitor.event({**change, "at": "2026-01-02T00:00:00+00:00"}) | {"detectedAt": change["at"]}
    assert {k: e[k] for k in ("monitorName", "url", "snippet", "detectedAt")} == {
        "monitorName": "Seattle power outage news", "url": "https://b", "snippet": "b", "detectedAt": change["at"]}
    assert monitor.event({**change, "monitorId": "other"})["id"] != e["id"]


def test_monitor_endpoint_shape():
    body = TestClient(app).get("/api/monitor").json()
    assert body["enabled"] is False and len(body["monitors"]) == len(monitor.MONITORS)
    # The app's useMonitor hook reads these.
    assert isinstance(body["events"], list) and isinstance(body["maxAgeHours"], int)
    assert all({"key", "name", "query", "lastRun", "baseline", "error"} <= set(m) for m in body["monitors"])


def test_research_needs_a_question_or_a_topic_at_a_point():
    client = TestClient(app)
    assert client.post("/api/research", json={}).status_code == 422
    assert client.post("/api/research", json={"topic": "heat"}).status_code == 422
    assert client.post("/api/research", json={"topic": "heat", "lat": 47.6, "lng": -122.3}).status_code == 503


def test_research_offline_is_503():
    assert TestClient(app).post("/api/research", json={"question": "How ready is Ballard for a flood?"}).status_code == 503


def test_read_page_tool_offline_reports_error():
    tools = assistant._tools(47.6, -122.3, [], [])
    tool = next(t for t in tools if t.name == "read_page")
    assert "error" in json.loads(asyncio.run(tool.call({"url": "https://example.org"})))
