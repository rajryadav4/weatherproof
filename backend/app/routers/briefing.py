"""POST /api/briefing: a live, cited briefing for a location (Claude + Tavily + official feeds)."""

from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException, Response

from .. import briefing
from .alerts import Location, active_alerts


class BriefingQuery(Location):
    lang: str | None = None

from .outlook import Location as OutlookLocation
from .outlook import outlook

router = APIRouter(tags=["briefing"])


@router.post("/briefing")
async def live_briefing(body: BriefingQuery, response: Response) -> dict:
    """Storms and heat, wildfire and smoke, outages, road closures and where to get help, near the point.
    Every section cites official alerts or web sources; results are cached for 10 minutes per area."""
    official = active_alerts(Location(lat=body.lat, lng=body.lng), Response())
    near = outlook(OutlookLocation(lat=body.lat, lng=body.lng))
    outlook_body = json.loads(near.body)
    try:
        result = await briefing.build(body.lat, body.lng, official, outlook_body, body.lang)
    except briefing.BriefingUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/briefing/status")
def briefing_status() -> dict:
    return {"model": briefing.MODEL, "webSearch": briefing.tavily_key() is not None,
            "topics": briefing.TOPIC_LABELS}
