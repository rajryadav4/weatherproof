"""The Tavily capabilities, each as an endpoint, plus how they stack.

  GET  /api/tavily/status           which capabilities are on, and where each one feeds another
  GET  /api/monitor                  Monitor: watched sources, last run, what changed
  POST /api/monitor/run              Monitor: check every watched source now
  GET  /api/lists/{slug}             List: a current, structured, deduplicated list (help-centers, road-closures)
  POST /api/entity                   Entity: a profile of one organization or place
  POST /api/research                 Research: start a deep, cited report for a point
  GET  /api/research/{request_id}    Research: poll it
Search lives in the briefing (POST /api/briefing).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from .. import entity, lists, llm, monitor, research, tavily_client
from .alerts import Location, active_alerts

router = APIRouter(tags=["tavily"])

CAPABILITIES = [
    {"capability": "search", "label": "Search", "what": "Real-time search and clean page text",
     "here": "Seven focused searches feed the live briefing; Extract reads the top official page per topic.",
     "feeds": ["briefing"]},
    {"capability": "monitor", "label": "Monitor", "what": "Watches sources and flags what changed",
     "here": "Watches City of Seattle alerts, City Light outages, SDOT closures and the WA smoke blog, plus "
             "outage and closure news.", "feeds": ["briefing"]},
    {"capability": "list", "label": "List", "what": "A current, structured list",
     "here": "Open cooling and warming centers and shelters, and current road closures, deduplicated.",
     "feeds": ["briefing", "entity"]},
    {"capability": "entity", "label": "Entity", "what": "Profiles a person or organization",
     "here": "Tap a help center or safe place for a sourced profile: who runs it, address, phone, hours.",
     "feeds": []},
    {"capability": "research", "label": "Research", "what": "Deep, cited research",
     "here": "A cited preparedness report for your area: earthquake, heat, smoke, outages, floods, snow.",
     "feeds": []},
]


def _tavily_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, tavily_client.TavilyOff):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, llm.LLMUnavailable):
        return HTTPException(status_code=503, detail=str(exc))
    return HTTPException(status_code=502, detail=f"Tavily error: {exc}"[:200])


@router.get("/tavily/status")
def tavily_status() -> dict:
    return {"enabled": tavily_client.off_reason() is None, "note": tavily_client.off_reason(), "model": llm.MODEL,
            "capabilities": CAPABILITIES,
            "stack": "Search + Monitor + List feed one briefing written by Claude; List rows open Entity profiles."}


@router.get("/monitor")
def monitor_status(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return monitor.status()


@router.post("/monitor/run")
async def monitor_run() -> dict:
    try:
        result = await monitor.run_all()
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc
    return {**monitor.status(), "newChanges": result["changes"]}


@router.get("/lists/{slug}")
async def get_list(slug: Literal["help-centers", "road-closures"], refresh: bool = False) -> dict:
    try:
        return await lists.build(slug, refresh=refresh)
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc


class EntityQuery(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    hint: str = Field("", max_length=200, description="Anything that identifies it: address, kind, operator.")
    website: str = Field("", max_length=300)


@router.post("/entity")
async def get_entity(body: EntityQuery) -> dict:
    try:
        return await entity.profile(body.name, body.hint, body.website)
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc


class ResearchQuery(Location):
    topic: research.Topic
    depth: Literal["mini", "pro"] = "mini"
    area: str = Field("", max_length=80, description="Neighborhood name, if known.")


@router.get("/research/topics")
def research_topics() -> dict:
    return {"topics": [{"topic": k, "label": v["label"]} for k, v in research.TOPICS.items()]}


@router.post("/research")
async def start_research(body: ResearchQuery) -> dict:
    official = active_alerts(Location(lat=body.lat, lng=body.lng), Response())
    known = [f"Active alert: {a['event']}. {a.get('headline') or ''}".strip()
             for a in official.get("alerts", [])[:5]]
    try:
        return await research.start(body.topic, body.lat, body.lng, known, body.depth, body.area)
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc


@router.get("/research/{request_id}")
async def poll_research(request_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await research.get(request_id)
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc
