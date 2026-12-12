"""News-to-map pins, the open help centers list, the household plan, and the supported languages."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from .. import ai, features

router = APIRouter(tags=["features"])


def _fail(exc: Exception):
    raise HTTPException(503, str(exc)) from exc


@router.get("/news-pins")
async def news_pins(lang: str | None = Query(None, max_length=5)) -> dict:
    """Current outages, closures, smoke and storm damage from the news, as map pins with source links (15 min cache)."""
    try:
        return await features.news_pins(lang)
    except ai.AIUnavailable as exc:
        _fail(exc)


@router.get("/help-centers")
async def help_centers(lang: str | None = Query(None, max_length=5)) -> dict:
    """Cooling, warming and shelter places the web says are open now (Tavily List pattern; 1 h cache)."""
    try:
        return await features.help_centers(lang)
    except ai.AIUnavailable as exc:
        _fail(exc)


@router.post("/plan")
async def plan(body: features.Household) -> dict:
    """A household emergency plan from Claude, with the nearest safe places as meeting points."""
    try:
        return await features.household_plan(body)
    except ai.AIUnavailable as exc:
        _fail(exc)


@router.get("/languages")
def languages() -> dict:
    return {"languages": [{"code": k, **v} for k, v in ai.LANGUAGES.items()]}
