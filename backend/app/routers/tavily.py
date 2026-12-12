"""The Tavily capabilities, each as an endpoint, plus how they stack.

  GET  /api/tavily/status           which capabilities are on, and where each one feeds another
  GET  /api/crawl                    Crawl: official sources, pages kept, freshest pages, new and changed pages
  POST /api/crawl/run                Crawl: run every source now (or ?source=id)
  GET  /api/help-centers/live        List rows with coordinates, for the Safe places map (no build triggered)
  GET  /api/monitor                  Monitor: watched sources, last run, what changed
  POST /api/monitor/run              Monitor: check every watched source now
  GET  /api/lists/{slug}             List: a current, structured, deduplicated list (help-centers, road-closures)
  POST /api/entity                   Entity: a profile of one organization or place
  POST /api/rumor-check              Rumor check: a verdict on a claim, with the evidence for and against
  POST /api/research                 Research: start a deep, cited report for a point
  GET  /api/research/{request_id}    Research: poll it
Search lives in the briefing (POST /api/briefing).
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field, model_validator

from fastapi import Query

from .. import crawler, entity, factcheck, guard, lists, llm, monitor, research, tavily_client, tavily_extras
from .alerts import Location, active_alerts

router = APIRouter(tags=["tavily"])

CAPABILITIES = [
    {"capability": "crawl", "label": "Crawl", "what": "Keeps official pages current on a schedule",
     "here": "Follows the City of Seattle alert blog, City Light, SDOT, WSDOT, the WA smoke blog and Public Health "
             "to their newest posts, maps the Office of Emergency Management site, and re-reads status pages.",
     "feeds": ["briefing", "monitor", "list"]},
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
    {"capability": "factcheck", "label": "Rumor check", "what": "Checks a claim against the evidence",
     "here": "Type something you heard (a closure, an outage, unsafe water). Official alerts, crawled official pages "
             "and two searches decide true, false, misleading, outdated or unverified, with the receipts.",
     "feeds": []},
    {"capability": "research", "label": "Research", "what": "Deep, cited research",
     "here": "A cited preparedness report for your area: earthquake, heat, smoke, outages, floods, snow.",
     "feeds": []},
]


async def _off_topic(text: str, kind: guard.Kind) -> dict | None:
    """The topic guard for free text, before any Tavily call: a refusal for off-topic text, else None.
    Emergencies are never refused here (the Tavily modes do not answer them; Ask does)."""
    verdict = await guard.check(text, kind)
    return guard.refusal(verdict) if verdict.refused else None


def _tavily_errors(exc: Exception) -> HTTPException:
    if isinstance(exc, (tavily_client.TavilyOff, tavily_extras.TavilyUnavailable)):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, llm.LLMUnavailable):
        return HTTPException(status_code=503, detail=str(exc))
    return HTTPException(status_code=502, detail=f"Tavily error: {exc}"[:200])


@router.get("/tavily/status")
def tavily_status() -> dict:
    return {"enabled": tavily_client.off_reason() is None, "note": tavily_client.off_reason(), "model": llm.MODEL,
            "capabilities": CAPABILITIES,
            "stack": "Crawl + Search + Monitor + List feed one briefing written by Claude; Crawl feeds Monitor and "
                     "List; List rows open Entity profiles and go on the Safe places map."}


@router.get("/crawl")
def crawl_status(response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    return crawler.status()


@router.post("/crawl/run")
async def crawl_run(source: str | None = Query(None, description="One source id; all sources when left out")) -> dict:
    if source and source not in crawler.BY_ID:
        raise HTTPException(status_code=404, detail=f"Unknown source {source}")
    try:
        events = await crawler.run_due(force=True, only=[source] if source else None)
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc
    return {**crawler.status(), "newEvents": events}


@router.get("/help-centers/live")
def live_help_centers(response: Response) -> dict:
    """The current help-centers list with coordinates, as last built (the background refresher keeps it fresh)."""
    response.headers["Cache-Control"] = "no-store"
    built = lists.cached("help-centers")
    if not built:
        return {"rows": [], "asOf": None, "note": "Not built yet: in Ask Tavily, choose Lists, then Open help centers and shelters."}
    return {"rows": [r for r in built["rows"] if "lat" in r], "unmapped": sum(1 for r in built["rows"] if "lat" not in r),
            "asOf": built["asOf"], "inclusion": built["inclusion"], "note": None}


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
    if refused := await _off_topic(f"{body.name} {body.hint}".strip(), "entity"):
        return refused
    try:
        return await entity.profile(body.name, body.hint, body.website)
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc


class RumorQuery(BaseModel):
    claim: str = Field(..., min_length=8, max_length=300)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)


@router.post("/rumor-check")
async def rumor_check(body: RumorQuery) -> dict:
    if refused := await _off_topic(body.claim, "rumor"):
        return refused
    alerts, area = [], ""
    if body.lat is not None and body.lng is not None:
        alerts = active_alerts(Location(lat=body.lat, lng=body.lng), Response()).get("alerts", [])
        area = f"{body.lat:.2f},{body.lng:.2f}"
    try:
        return await factcheck.check_claim(body.claim, alerts, area)
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc


class ResearchQuery(BaseModel):
    """Either a preparedness topic at a point (topic + lat + lng) or a free-form question (Ask's Deep dive)."""
    topic: research.Topic | None = None
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    depth: Literal["mini", "pro"] = "mini"
    area: str = Field("", max_length=80, description="Neighborhood name, if known.")
    question: str | None = Field(None, min_length=3, max_length=1500)

    @model_validator(mode="after")
    def _one_kind(self) -> "ResearchQuery":
        if self.question is None and (self.topic is None or self.lat is None or self.lng is None):
            raise ValueError("Send either a question, or a topic with lat and lng.")
        return self


@router.get("/research/topics")
def research_topics() -> dict:
    return {"topics": [{"topic": k, "label": v["label"]} for k, v in research.TOPICS.items()]}


@router.post("/research")
async def start_research(body: ResearchQuery) -> dict:
    if body.question is not None:
        question = body.question.strip()
        if refused := await _off_topic(question, "research"):
            return refused
        if "seattle" not in question.lower():
            question += " Focus on Seattle, Washington."
        try:
            request_id = await tavily_extras.start_research(question)
        except Exception as exc:  # noqa: BLE001
            raise _tavily_errors(exc) from exc
        return {"id": request_id, "requestId": request_id, "status": "pending"}
    official = active_alerts(Location(lat=body.lat, lng=body.lng), Response())
    known = [f"Active alert: {a['event']}. {a.get('headline') or ''}".strip()
             for a in official.get("alerts", [])[:5]]
    try:
        started = await research.start(body.topic, body.lat, body.lng, known, body.depth, body.area)
        return {"id": started["requestId"], "status": "pending", **started}
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc


@router.get("/research/{request_id}")
async def poll_research(request_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        result = await research.get(request_id)
        # Both clients read this: `content`/`requestId` (topic research), `report`/`id` (Ask's Deep dive).
        return {"id": request_id, "report": result.get("content"), "error": result.get("error"), **result}
    except Exception as exc:  # noqa: BLE001
        raise _tavily_errors(exc) from exc
