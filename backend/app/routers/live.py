"""Live updates over Server-Sent Events.

  GET /api/stream          text/event-stream of alert, incident, page, news and list events (see events.py).
                           Reconnects send Last-Event-ID and get the events they missed.
  GET /api/stream/recent   the last events as JSON (for the live feed card, and for clients without SSE)
"""

from __future__ import annotations

from fastapi import APIRouter, Header, Query
from fastapi.responses import StreamingResponse

from .. import events

router = APIRouter(tags=["live"])


@router.get("/stream")
async def stream(last_event_id: str | None = Header(None, alias="Last-Event-ID"),
                 since: int = Query(0, ge=0, description="Replay events after this id (when Last-Event-ID can't be sent)"),
                 once: bool = Query(False, include_in_schema=False)) -> StreamingResponse:
    last = int(last_event_id) if last_event_id and last_event_id.isdigit() else since
    return StreamingResponse(events.stream(last, once=once), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", "Connection": "keep-alive"})


@router.get("/stream/recent")
def recent(limit: int = Query(30, ge=1, le=300)) -> dict:
    return {"events": events.recent(limit), "subscribers": events.subscribers()}
