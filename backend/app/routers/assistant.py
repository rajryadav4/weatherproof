"""POST /api/assistant: ask Weatherproof anything (Claude with alert, outlook, safe-place, web and navigation tools)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Response
from pydantic import BaseModel, Field

from .. import assistant

router = APIRouter(tags=["assistant"])


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class Question(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[Turn] = Field(default_factory=list, max_length=30)
    lat: float | None = Field(None, ge=-90, le=90, allow_inf_nan=False)
    lng: float | None = Field(None, ge=-180, le=180, allow_inf_nan=False)
    lang: str | None = Field(None, max_length=5)


@router.post("/assistant")
async def ask(body: Question, response: Response) -> dict:
    """Claude answers, calling tools as needed. `actions` may hold a navigate request the app turns into directions."""
    try:
        result = await assistant.ask(body.message, [t.model_dump() for t in body.history], body.lat, body.lng, body.lang)
    except assistant.AssistantUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/assistant/status")
def status() -> dict:
    return {"model": assistant.MODEL, "tools": ["get_official_alerts", "get_hazard_outlook", "get_location_risk", "get_web_monitor", "find_safe_places",
                                                 "web_search", "read_page", "navigate_to"]}
