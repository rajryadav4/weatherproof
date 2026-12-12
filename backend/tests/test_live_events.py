"""Live updates: the event bus, the SSE stream, and the publishers (official feeds and Tavily)."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
from shapely.geometry import box

from app import events
from app.alerts_store import AlertStore
from app.main import app


def setup_function():
    events.reset()


def test_publish_buffer_and_replay():
    a = events.publish("page", {"title": "A"})
    b = events.publish("alert", {"event": "Wind Advisory"})
    assert b["id"] == a["id"] + 1
    assert [e["id"] for e in events.since(a["id"])] == [b["id"]]
    assert events.recent(1)[0]["kind"] == "alert"
    text = events.sse(b)
    assert text.startswith(f"id: {b['id']}\nevent: alert\ndata: ") and text.endswith("\n\n")


def _collect(gen, n):
    async def run():
        out = []
        async for chunk in gen:
            out.append(chunk)
            if len(out) >= n:
                break
        await gen.aclose()
        return out
    return run


def test_stream_replays_only_on_reconnect_then_goes_live():
    first = events.publish("page", {"title": "old"})
    events.publish("page", {"title": "missed"})

    async def scenario():
        fresh = events.stream(0, heartbeat=0.05)
        assert await fresh.__anext__() == "retry: 5000\n\n"
        assert await fresh.__anext__() == ": heartbeat\n\n"           # a new client does not get old events
        await fresh.aclose()

        again = events.stream(first["id"], heartbeat=5)
        await again.__anext__()
        assert '"missed"' in await again.__anext__()                   # a reconnect gets what it missed
        task = asyncio.ensure_future(again.__anext__())
        await asyncio.sleep(0)
        events.publish("alert", {"event": "live one"})
        assert '"live one"' in await asyncio.wait_for(task, 1)
        await again.aclose()
        assert events.subscribers() == 0

    asyncio.run(scenario())


def test_slow_subscriber_drops_oldest():
    q = events.subscribe()
    for i in range(events.QUEUE + 5):
        events.publish("page", {"n": i})
    assert q.qsize() == events.QUEUE and q.get_nowait()["data"]["n"] == 5
    events.unsubscribe(q)


def test_alert_store_publishes_new_ended_alerts_and_calls():
    store = AlertStore()
    now = datetime.now(timezone.utc)
    row = {"source": "nws", "source_id": "x1", "feed": "WA", "event": "Wind Advisory", "headline": "Windy",
           "severity": "Moderate", "urgency": "Expected", "sender": "NWS Seattle", "msg_type": "Alert", "refs": [],
           "status": "Actual",
           "sent": now, "effective": now, "expires": now + timedelta(hours=6), "geometry": None, "point": None}
    before = store._live_state(now)
    store.upsert_alerts([row], now)
    key = ("nws", "x1")
    store.alerts[key]["geom"] = box(-122.5, 47.4, -122.2, 47.8)
    store.calls["F1"] = {"source_call_id": "F1", "call_type": "Aid Response", "lat": 47.61, "lng": -122.33,
                         "call_time": now, "hidden": False}
    store.calls["F2"] = {"source_call_id": "F2", "call_type": "x", "lat": 47.6, "lng": -122.3, "call_time": now,
                         "hidden": True}
    assert store._publish_changes(before, now) == {"new": 1, "ended": 0, "calls": 1}
    kinds = [(e["kind"], e["data"].get("event") or e["data"].get("type")) for e in events.recent()]
    assert ("alert", "Wind Advisory") in kinds and ("incident", "Aid Response") in kinds
    alert = next(e for e in events.recent() if e["kind"] == "alert")["data"]
    assert alert["bbox"] == [-122.5, 47.4, -122.2, 47.8] and alert["ended"] is False

    before = store._live_state(now)
    store.alerts[key]["ended_at"], store.alerts[key]["end_reason"] = now, "cancelled"
    assert store._publish_changes(before, now)["ended"] == 1
    assert events.recent(1)[0]["data"]["reason"] == "cancelled"


def test_recent_endpoint_and_stream_route():
    events.publish("news", {"title": "Outage in Ballard"})
    c = TestClient(app)
    body = c.get("/api/stream/recent").json()
    assert body["events"][0]["data"]["title"] == "Outage in Ballard"
    assert "/api/stream" in c.get("/openapi.json").json()["paths"]


def test_alerts_outside_washington_are_not_pushed():
    store = AlertStore()
    now = datetime.now(timezone.utc)
    quake = {"source": "usgs", "source_id": "q1", "feed": "usgs", "event": "Earthquake", "headline": "M 4.5 - Timor Leste",
             "severity": "Moderate", "urgency": "Immediate", "sender": "USGS", "msg_type": "Alert", "refs": [],
             "status": "Actual", "sent": now, "effective": now, "expires": now + timedelta(hours=6), "geometry": None,
             "point": (126.96, -6.95)}
    local = {**quake, "source_id": "q2", "headline": "M 3.1 - Seattle", "point": (-122.3, 47.6)}
    before = store._live_state(now)
    store.upsert_alerts([quake, local], now)
    assert store._publish_changes(before, now)["new"] == 1
    assert events.recent(1)[0]["data"]["headline"] == "M 3.1 - Seattle"


def test_simulation_hints():
    from app.simulation import from_event
    quake = {"hazard": "earthquake", "point": (-122.3, 47.6), "magnitude": 3.2}
    assert from_event.for_alert(quake) == {"hazard": "earthquake", "at": "point", "lat": 47.6, "lng": -122.3,
                                           "size": 4.0, "realSize": 3.2}            # clamped to the simulator's range
    assert from_event.for_alert({"hazard": "storm"}) == {"hazard": "storm", "at": "user"}
    assert from_event.for_alert({"hazard": "crime"}) is None
    assert from_event.for_alert({"hazard": None}) is None
    assert from_event.incident_hazard("HazMat - Gas Leak") == ("hazmat", 400)
    assert from_event.incident_hazard("Brush Fire") == ("wildfire", 300)
    assert from_event.incident_hazard("Fire in Building") == ("other", 300)
    assert from_event.incident_hazard("Aid Response") is None
    assert from_event.for_incident({"call_type": "Natural Gas Leak", "lat": 47.61, "lng": -122.33})["hazard"] == "hazmat"


def test_live_alert_and_incident_carry_hints():
    store = AlertStore()
    now = datetime.now(timezone.utc)
    quake = {"source": "usgs", "source_id": "q9", "feed": "usgs", "event": "Earthquake", "headline": "M 5.1 - Seattle",
             "severity": "Severe", "urgency": "Immediate", "sender": "USGS", "msg_type": "Alert", "refs": [],
             "status": "Actual", "sent": now, "effective": now, "expires": now + timedelta(hours=6), "geometry": None,
             "point": (-122.3, 47.6), "hazard": "earthquake", "magnitude": 5.1}
    before = store._live_state(now)
    store.upsert_alerts([quake], now)
    store.calls["H1"] = {"source_call_id": "H1", "call_type": "Hazmat", "lat": 47.61, "lng": -122.33, "call_time": now,
                         "hidden": False}
    store._publish_changes(before, now)
    by_kind = {e["kind"]: e["data"] for e in events.recent()}
    assert by_kind["alert"]["simulate"]["size"] == 5.1 and by_kind["alert"]["hazard"] == "earthquake"
    assert by_kind["incident"]["simulate"]["hazard"] == "hazmat"


def test_test_earthquake_is_pushed_as_a_demo_alert():
    from fastapi.testclient import TestClient
    from app import events
    from app.main import app
    events.reset()
    r = TestClient(app).post("/api/stream/test-earthquake", json={"magnitude": 7.1})
    assert r.status_code == 200
    e = events.recent(1)[0]
    assert e["kind"] == "alert" and e["data"]["demo"] is True and e["data"]["headline"].startswith("TEST")
    assert e["data"]["simulate"] == {"hazard": "earthquake", "at": "point", "lat": 47.596, "lng": -122.329, "size": 7.1}
    assert TestClient(app).post("/api/stream/test-earthquake", json={"lat": 40.0, "lng": -100.0}).status_code == 422


def test_test_event_is_a_hurricane_by_default():
    from fastapi.testclient import TestClient
    from app import events
    from app.main import app
    events.reset()
    c = TestClient(app)
    assert c.post("/api/stream/test-event", json={"category": 4}).status_code == 200
    d = events.recent(1)[0]["data"]
    assert d["hazard"] == "storm" and d["event"] == "Hurricane Warning" and d["demo"] is True
    assert d["headline"].startswith("TEST: Category 4 hurricane")
    assert d["simulate"] == {"hazard": "storm", "at": "point", "lat": 47.596, "lng": -122.329, "size": 4500}
    assert c.post("/api/stream/test-event", json={"category": 6}).status_code == 422
    c.post("/api/stream/test-event", json={"hazard": "earthquake", "magnitude": 7.0})
    assert events.recent(1)[0]["data"]["hazard"] == "earthquake"
