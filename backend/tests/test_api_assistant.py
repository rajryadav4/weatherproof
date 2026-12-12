"""Ask Weatherproof: tools run against local data, and the endpoint handles fakes and missing credentials."""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from app import assistant
from app.main import app


def _tool(tools, name):
    return next(t for t in tools if t.name == name)


def test_navigate_tool_records_action_and_rejects_far_places():
    actions, sources = [], []
    nav = _tool(assistant._tools(47.61, -122.33, actions, sources), "navigate_to")
    assert json.loads(asyncio.run(nav.call({"name": "Hub", "latitude": 47.61, "longitude": -122.34})))["ok"]
    assert "error" in json.loads(asyncio.run(nav.call({"name": "Paris", "latitude": 48.85, "longitude": 2.35})))
    assert actions == [{"type": "navigate", "name": "Hub", "lat": 47.61, "lng": -122.34, "reason": ""}]


def test_safe_places_tool_reads_geodata(geodata_dir):
    tools = assistant._tools(47.61, -122.33, [], [])
    places = json.loads(asyncio.run(_tool(tools, "find_safe_places").call({"hazard": "earthquake", "limit": 2})))
    assert places and {"name", "lat", "lng"} <= set(places[0])


def test_web_search_offline_says_not_configured():
    tools = assistant._tools(None, None, [], [])
    assert "error" in json.loads(asyncio.run(_tool(tools, "web_search").call({"query": "Seattle outage"})))


def test_endpoint_offline_is_503():
    r = TestClient(app).post("/api/assistant", json={"message": "Is there a storm?"})
    assert r.status_code == 503


def test_endpoint_with_fake(monkeypatch):
    async def fake(message, history, lat, lng, lang=None):
        return {"reply": f"echo {message} {len(history)}", "actions": [], "sources": [], "model": "m"}

    monkeypatch.setattr(assistant, "ask", fake)
    r = TestClient(app).post("/api/assistant", json={"message": "hi", "history": [{"role": "user", "text": "a"}],
                                                      "lat": 47.6, "lng": -122.3})
    assert r.json()["reply"] == "echo hi 1"
