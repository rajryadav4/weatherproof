"""News-to-map pins, the open help centers list, the household plan, and the supported languages."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

import asyncio
import math

from pydantic import BaseModel, Field

from .. import ai, features, lists, routing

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


# ---- everything Tavily found that belongs on the map ----------------------------------

_building: set[str] = set()


def _kick(slug: str) -> None:
    """Build a list in the background when none is cached (never block the map on it)."""
    if slug in _building:
        return
    _building.add(slug)

    async def run():
        try:
            await lists.build(slug)
        except Exception:  # noqa: BLE001
            pass
        finally:
            _building.discard(slug)

    asyncio.create_task(run())


@router.get("/web-finds")
async def web_finds(lang: str | None = Query(None, max_length=5)) -> dict:
    """Map items found on the web: open help centers and road closures (Tavily List), and outages, closures and storm
    damage from today's news (news pins). Each item links its source."""
    items: list[dict] = []
    for slug, kind in (("help-centers", "help"), ("road-closures", "closure")):
        hit = lists.cached(slug)
        if not hit:
            _kick(slug)
            continue
        for r in hit.get("rows", []):
            if r.get("lat") is None or r.get("lng") is None:
                continue
            items.append({"id": f"{slug}:{r['name']}:{r.get('address', '')}", "kind": kind, "title": r["name"],
                          "detail": " · ".join(x for x in (r.get("kind", "").replace("_", " "), r.get("address"), r.get("hours")) if x),
                          "lat": r["lat"], "lng": r["lng"], "url": r.get("source") or r.get("sourceUrl"),
                          "from": "Tavily List"})
    try:
        pins = await features.news_pins(lang)
        for p in pins["pins"]:
            items.append({"id": f"news:{p['id']}", "kind": p["kind"], "title": p["title"], "detail": f"{p['detail']} ({p['when']})",
                          "lat": p["lat"], "lng": p["lng"], "url": p["source"]["url"], "from": "News"})
    except ai.AIUnavailable:
        pass
    seen, unique = set(), []
    for it in items:
        key = (it["kind"], round(it["lat"], 4), round(it["lng"], 4))
        if key not in seen:
            seen.add(key)
            unique.append(it)
    return {"items": unique, "building": sorted(_building)}


class Point(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lng: float = Field(ge=-180, le=180)


class Avoid(Point):
    radiusM: float = Field(120, ge=20, le=2000)


class AvoidRoute(BaseModel):
    origin: Point = Field(alias="from")
    to: Point
    avoid: list[Avoid] = Field(min_length=1, max_length=10)
    mode: str = Field("walk", pattern="^(walk|bike|car)$")


def ring(lat: float, lng: float, radius_m: float, n: int = 16) -> list[tuple[float, float]]:
    dlat = radius_m / 111_320
    dlng = radius_m / (111_320 * math.cos(math.radians(lat)))
    pts = [(lat + dlat * math.sin(2 * math.pi * i / n), lng + dlng * math.cos(2 * math.pi * i / n)) for i in range(n)]
    return pts + [pts[0]]


@router.post("/route/avoid")
def route_avoid(body: AvoidRoute) -> dict:
    """A route that goes around the given spots (road closures), from Valhalla; 404 when no detour exists."""
    route = routing.get_router().valhalla_avoiding(body.mode, (body.origin.lat, body.origin.lng), (body.to.lat, body.to.lng),
                                                   [ring(a.lat, a.lng, a.radiusM) for a in body.avoid])
    if route is None:
        raise HTTPException(404, "No detour found around the closure.")
    return {"coords": [[round(a, 6), round(b, 6)] for a, b in route.coords], "duration": route.duration,
            "distance": route.distance, "steps": route.steps}
