"""Live updates over Server-Sent Events.

  GET /api/stream          text/event-stream of alert, incident, page, news and list events (see events.py).
                           Reconnects send Last-Event-ID and get the events they missed.
  GET /api/stream/recent   the last events as JSON (for the live feed card, and for clients without SSE)
  POST /api/stream/test-earthquake
                           push a TEST earthquake to every open app (marked demo: "TEST" notification, alarm, then
                           the simulator from each user's own location). Allowed from this machine, or anywhere when
                           LIVE_TEST_EVENTS=1. Never stored with the real alerts.
"""

from __future__ import annotations

import os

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


class TestQuake(BaseModel):
    lat: float = Field(47.5960, ge=47.39, le=47.84, description="Epicenter (default: SoDo, on the Seattle Fault)")
    lng: float = Field(-122.3290, ge=-122.59, le=-122.09)
    magnitude: float = Field(6.8, ge=4.0, le=9.0)


_LOCAL = {"127.0.0.1", "::1", "localhost", "testclient"}


@router.post("/stream/test-earthquake")
def test_earthquake(request: Request, body: TestQuake | None = None) -> dict:
    if os.environ.get("LIVE_TEST_EVENTS") != "1" and (request.client.host if request.client else "") not in _LOCAL:
        raise HTTPException(status_code=403, detail="Test events are off here: set LIVE_TEST_EVENTS=1 on the server.")
    q = body or TestQuake()
    pad = 0.5  # the alert box covers the city, so every user nearby counts as covered
    event = events.publish("alert", {
        "id": -int(datetime.now(timezone.utc).timestamp()), "source": "usgs", "event": "Earthquake",
        "headline": f"TEST: M {q.magnitude:.1f} earthquake in Seattle", "severity": "Severe", "urgency": "Immediate",
        "sender": "Weatherproof test", "bbox": [q.lng - pad, q.lat - pad, q.lng + pad, q.lat + pad], "ended": False,
        "reason": None, "expires": None, "hazard": "earthquake", "demo": True,
        "simulate": {"hazard": "earthquake", "at": "point", "lat": round(q.lat, 5), "lng": round(q.lng, 5),
                     "size": q.magnitude},
    })
    return {"sent": event, "listeners": events.subscribers()}


@router.get("/stream/recent")
def recent(limit: int = Query(30, ge=1, le=300)) -> dict:
    return {"events": events.recent(limit), "subscribers": events.subscribers()}
