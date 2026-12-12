"""Tavily Research (deep, cited reports) and Monitor (what changed on the web since the last check)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from .. import monitor, tavily_extras

router = APIRouter(tags=["tavily"])


class ResearchQuestion(BaseModel):
    question: str = Field(min_length=3, max_length=1500)


@router.post("/research")
async def start_research(body: ResearchQuestion) -> dict:
    """Start a Tavily Research task about Seattle preparedness; poll GET /api/research/{id} for the report."""
    question = body.question.strip()
    if "seattle" not in question.lower():
        question += " Focus on Seattle, Washington."
    try:
        return {"id": await tavily_extras.start_research(question), "status": "pending"}
    except tavily_extras.TavilyUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Tavily research could not start ({type(exc).__name__}).") from exc


@router.get("/research/{request_id}")
async def research_status(request_id: str, response: Response) -> dict:
    response.headers["Cache-Control"] = "no-store"
    try:
        return await tavily_extras.get_research(request_id)
    except tavily_extras.TavilyUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Tavily research status failed ({type(exc).__name__}).") from exc


@router.get("/monitor")
def monitor_state(response: Response) -> dict:
    """The web monitors (outages, closures, air quality, warnings), their cadence and the newest changes."""
    response.headers["Cache-Control"] = "no-store"
    return monitor.STORE.as_json()
