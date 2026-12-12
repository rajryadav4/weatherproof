"""Live updates: one in-process event bus, pushed to the app over Server-Sent Events (GET /api/stream).

Tavily and the official feeds are pull-only, so the backend polls them (alerts_store, crawler, monitor, lists) and
publishes what changed here. Every open app gets it within a second instead of on its next poll.

Event kinds:
  alert        a new official alert (NWS, USGS, FEMA IPAWS), with its bounding box, or an alert that ended
  incident     a new Seattle Fire 911 dispatch, with its point
  page         a new or changed official web page from the Tavily crawler
  news         a new item from a Tavily search monitor
  list         a Tavily list was rebuilt (e.g. open help centers)

Each event gets an increasing id. The last BUFFER events are kept, so a client that reconnects with
Last-Event-ID gets what it missed. Slow clients drop their oldest queued events instead of slowing others.
Coordinates never go into the stream URL; the app filters by its own location.
"""

from __future__ import annotations

import asyncio
import itertools
import json
from collections import deque
from datetime import datetime, timezone

BUFFER = 300
QUEUE = 100
HEARTBEAT_SECONDS = 15

_ids = itertools.count(1)
_recent: deque[dict] = deque(maxlen=BUFFER)
_subscribers: set[asyncio.Queue] = set()


def publish(kind: str, data: dict) -> dict:
    """Send an event to every subscriber. Call from the event loop (all publishers run on it)."""
    event = {"id": next(_ids), "kind": kind, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "data": data}
    _recent.append(event)
    for q in list(_subscribers):
        if q.full():
            with_suppressed(q.get_nowait)
        with_suppressed(lambda: q.put_nowait(event))
    return event


def with_suppressed(fn) -> None:
    try:
        fn()
    except (asyncio.QueueEmpty, asyncio.QueueFull):
        pass


def since(last_id: int) -> list[dict]:
    return [e for e in _recent if e["id"] > last_id]


def recent(limit: int = 50) -> list[dict]:
    return list(_recent)[-limit:][::-1]


def subscribe() -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=QUEUE)
    _subscribers.add(q)
    return q


def unsubscribe(q: asyncio.Queue) -> None:
    _subscribers.discard(q)


def subscribers() -> int:
    return len(_subscribers)


def sse(event: dict) -> str:
    """One event in the text/event-stream format."""
    return f"id: {event['id']}\nevent: {event['kind']}\ndata: {json.dumps(event, default=str)}\n\n"


async def stream(last_id: int = 0, heartbeat: float = HEARTBEAT_SECONDS, once: bool = False):
    """Yield SSE text: missed events first, then live ones, with a comment line as a heartbeat."""
    q = subscribe()
    try:
        yield "retry: 5000\n\n"
        for e in since(last_id) if last_id > 0 else []:  # a reconnect gets what it missed; a new client starts now
            yield sse(e)
        while True:
            try:
                e = await asyncio.wait_for(q.get(), timeout=heartbeat)
                yield sse(e)
            except asyncio.TimeoutError:
                yield ": heartbeat\n\n"
            if once:
                return
    finally:
        unsubscribe(q)


def reset() -> None:
    """For tests."""
    global _ids
    _ids = itertools.count(1)
    _recent.clear()
