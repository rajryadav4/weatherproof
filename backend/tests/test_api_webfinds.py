"""Web finds on the map, detours around closures, and list geocoding through the shared fallback geocoder."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app import ai, features, geocode, lists, routing
from app.main import app
from app.routers import features as froutes


def test_web_finds_merges_lists_and_news(monkeypatch):
    lists._cache["help-centers"] = (1e18, {"rows": [{"name": "Rainier CC", "kind": "cooling", "address": "4600 38th Ave S",
                                                     "hours": "10-6", "lat": 47.56, "lng": -122.28, "source": "https://s"},
                                                    {"name": "No coords", "kind": "shelter"}]})
    lists._cache["road-closures"] = (1e18, {"rows": [{"name": "Pine St closed", "kind": "full_closure", "lat": 47.61, "lng": -122.33,
                                                      "source": "https://sdot"}]})

    async def pins(lang=None):
        return {"pins": [{"id": "x", "kind": "outage", "title": "Power out", "detail": "d", "when": "today",
                          "lat": 47.6, "lng": -122.29, "source": {"title": "t", "url": "https://n"}}]}

    monkeypatch.setattr(features, "news_pins", pins)
    items = TestClient(app).get("/api/web-finds").json()["items"]
    assert sorted(i["kind"] for i in items) == ["closure", "help", "outage"]
    lists._cache.pop("help-centers"); lists._cache.pop("road-closures")


def test_route_avoid(monkeypatch):
    class Fake:
        def valhalla_avoiding(self, mode, start, end, avoid):
            assert len(avoid) == 1 and avoid[0][0] == avoid[0][-1]
            return routing.Route([(47.6, -122.3), (47.61, -122.31)], 300, 900, [{"instruction": "Go", "distanceM": 900}])

    monkeypatch.setattr(routing, "get_router", lambda: Fake())
    r = TestClient(app).post("/api/route/avoid", json={"from": {"lat": 47.6, "lng": -122.3}, "to": {"lat": 47.61, "lng": -122.31},
                                                       "avoid": [{"lat": 47.605, "lng": -122.305}]})
    assert r.status_code == 200 and r.json()["distance"] == 900


def test_route_avoid_none_is_404(monkeypatch):
    monkeypatch.setattr(routing, "get_router", lambda: type("R", (), {"valhalla_avoiding": lambda *a: None})())
    r = TestClient(app).post("/api/route/avoid", json={"from": {"lat": 47.6, "lng": -122.3}, "to": {"lat": 47.61, "lng": -122.31},
                                                       "avoid": [{"lat": 47.605, "lng": -122.305}]})
    assert r.status_code == 404


def test_list_geocoding_uses_fallback_geocoder(monkeypatch):
    async def fake(q, client=None):
        return (47.55, -122.3) if "Rainier" in q else None

    monkeypatch.setattr(ai, "geocode", fake)
    monkeypatch.setattr(geocode.config, "offline", lambda: False)
    rows = [{"name": "Rainier CC", "address": ""}, {"name": "Nowhere", "address": ""}]
    asyncio.run(geocode.geocode_rows(rows))
    assert rows[0]["lat"] == 47.55 and "lat" not in rows[1]
