"""Live updates over Server-Sent Events.

  GET /api/stream          text/event-stream of alert, incident, page, news and list events (see events.py).
                           Reconnects send Last-Event-ID and get the events they missed.
  GET /api/stream/recent   the last events as JSON (for the live feed card, and for clients without SSE)
  POST /api/stream/test-event
                           push a TEST hurricane (default; {"hazard": "hurricane", "category": 1-5}) or earthquake
                           ({"hazard": "earthquake", "magnitude": ...}) to every open app, marked demo: "TEST"
                           notification, alarm, then the simulator from each user's own location. Allowed from this
                           machine, or anywhere when LIVE_TEST_EVENTS=1. Never stored with the real alerts.
  POST /api/stream/test-earthquake   the same, always an earthquake (the earlier name).
"""

from __future__ import annotations

import os
from typing import Literal

from fastapi import APIRouter, Header, HTTPException, Query, Request
from pydantic import BaseModel, Field
from fastapi.responses import StreamingResponse

from datetime import datetime, timezone

from .. import events

router = APIRouter(tags=["live"])


@router.get("/stream")
async def stream(last_event_id: str | None = Header(None, alias="Last-Event-ID"),
                 since: int = Query(0, ge=0, description="Replay events after this id (when Last-Event-ID can't be sent)"),
                 once: bool = Query(False, include_in_schema=False)) -> StreamingResponse:
    last = int(last_event_id) if last_event_id and last_event_id.isdigit() else since
    return StreamingResponse(events.stream(last, once=once), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


class TestEvent(BaseModel):
    hazard: Literal["hurricane", "earthquake"] = "hurricane"
    lat: float = Field(47.5960, ge=47.39, le=47.84, description="Where it hits (default: SoDo)")
    lng: float = Field(-122.3290, ge=-122.59, le=-122.09)
    category: int = Field(3, ge=1, le=5, description="Hurricane: Saffir-Simpson category")
    magnitude: float = Field(6.8, ge=4.0, le=9.0, description="Earthquake: magnitude")


# Hurricane: sustained wind (km/h, the bottom of each category) and the storm model's radius in meters. The simulator
# models it as a storm: a storm cell 2.5 x the radius across and a damage path along its track (models.storm).
HURRICANE = {1: (119, 3000), 2: (154, 3500), 3: (178, 4000), 4: (209, 4500), 5: (252, 5000)}
_LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}


def test_alert(t: TestEvent) -> dict:
    """The TEST alert as the live stream carries it (same shape as a real alert, marked demo)."""
    pad = 0.5  # the alert box covers the city, so every user nearby counts as covered
    base = {"id": -int(datetime.now(timezone.utc).timestamp()), "sender": "Weatherproof test", "urgency": "Immediate",
            "bbox": [t.lng - pad, t.lat - pad, t.lng + pad, t.lat + pad], "ended": False, "reason": None,
            "expires": None, "demo": True}
    at = {"at": "point", "lat": round(t.lat, 5), "lng": round(t.lng, 5)}
    if t.hazard == "earthquake":
        return {**base, "source": "usgs", "event": "Earthquake", "severity": "Severe", "hazard": "earthquake",
                "headline": f"TEST: M {t.magnitude:.1f} earthquake in Seattle",
                "simulate": {"hazard": "earthquake", **at, "size": t.magnitude}}
    wind, radius = HURRICANE[t.category]
    return {**base, "source": "nws", "event": "Hurricane Warning", "severity": "Extreme", "hazard": "storm",
            "headline": f"TEST: Category {t.category} hurricane hitting Seattle, winds {wind}+ km/h",
            "simulate": {"hazard": "storm", **at, "size": radius}}


def _allowed(request: Request) -> None:
    if os.environ.get("LIVE_TEST_EVENTS") != "1" and (request.client.host if request.client else "") not in _LOCAL:
        raise HTTPException(status_code=403, detail="Test events are off here: set LIVE_TEST_EVENTS=1 on the server.")


@router.post("/stream/test-event")
def test_event(request: Request, body: TestEvent | None = None) -> dict:
    _allowed(request)
    event = events.publish("alert", test_alert(body or TestEvent()))
    return {"sent": event, "listeners": events.subscribers()}


@router.post("/stream/test-earthquake")
def test_earthquake(request: Request, body: TestEvent | None = None) -> dict:
    """The earlier name: always an earthquake."""
    _allowed(request)
    t = (body or TestEvent()).model_copy(update={"hazard": "earthquake"})
    event = events.publish("alert", test_alert(t))
    return {"sent": event, "listeners": events.subscribers()}


@router.get("/stream/recent")
def recent(limit: int = Query(30, ge=1, le=300)) -> dict:
    return {"events": events.recent(limit), "subscribers": events.subscribers()}
