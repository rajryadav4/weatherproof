"""News-to-map pins, the open help centers list, and the household plan.

- News pins: Tavily finds current outage, closure, smoke and storm reports; Claude pulls out each incident and where it
  is; Photon geocodes the place; each pin keeps its source link.
- Help centers (Tavily List pattern): a fixed inclusion rule, fixed columns and a cap; several search angles; rows merged
  by identity (name + address); every row cites its page.
- Household plan: Claude writes a plan for this household, using the nearest suitable safe places as meeting points.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Literal

import httpx
from pydantic import BaseModel, Field

from . import ai, config, geodata

_cache: dict[tuple, tuple[float, dict]] = {}


def cached(key: tuple, seconds: int) -> dict | None:
    hit = _cache.get(key)
    return hit[1] if hit and time.monotonic() - hit[0] < seconds else None


def store(key: tuple, value: dict) -> dict:
    _cache[key] = (time.monotonic(), value)
    return value


# ---------------------------------------------------------------- news pins

NEWS_QUERIES = [
    {"angle": "outage", "query": "Seattle power outage neighborhood Seattle City Light", "topic": "news", "time_range": "day"},
    {"angle": "closure", "query": "Seattle road closure street closed SDOT", "topic": "news", "time_range": "day"},
    {"angle": "closure", "query": "Seattle bridge closure WSDOT this weekend", "topic": "news", "time_range": "week"},
    {"angle": "smoke", "query": "Seattle air quality smoke advisory neighborhood", "topic": "news", "time_range": "week"},
    {"angle": "storm", "query": "Seattle storm damage downed trees flooding street", "topic": "news", "time_range": "day"},
]

Kind = Literal["outage", "closure", "smoke", "storm", "flood", "fire", "other"]


class Incident(BaseModel):
    kind: Kind
    title: str = Field(description="Under 10 words, e.g. 'Power out in Leschi'.")
    place: str = Field(description="The most specific place in the source: an address, intersection, bridge or "
                                   "neighborhood, written so a map search finds it, e.g. 'Leschi, Seattle'.")
    detail: str = Field(description="One sentence: what, how many affected, until when, if the source says.")
    when: str = Field(description="Date or time the source gives, or 'no date'.")
    source: int = Field(description="The number of the source it came from.")


class Incidents(BaseModel):
    incidents: list[Incident]


NEWS_SYSTEM = """You turn news search results into map pins for Seattle residents.
Only include incidents that are current (today or ongoing) and inside the Seattle area. Skip anything old, undated with no
sign it is ongoing, outside the region, or only general advice. One pin per incident and place; at most 15.
Use only what the source says. Never guess a place the source does not name."""


async def news_pins(lang: str | None = None) -> dict:
    key = ("news", lang or "en")
    if hit := cached(key, 900):
        return {**hit, "cached": True}
    sources = await ai.search_many(NEWS_QUERIES, max_results=5)
    if not sources:
        return store(key, {"pins": [], "generatedAt": _now(), "cached": False, "sourceCount": 0})
    found = await asyncio.to_thread(ai.parse, NEWS_SYSTEM + ai.language_rule(lang),
                                    f"Today is {time.strftime('%A %B %d, %Y')}.\n\nSources:\n{ai.numbered(sources)}",
                                    Incidents, "low")
    pins = []
    async with httpx.AsyncClient(timeout=10, headers={"User-Agent": config.USER_AGENT}) as client:
        points = await asyncio.gather(*(ai.geocode(i.place, client) for i in found.incidents))
    for i, point in zip(found.incidents, points):
        src = sources[i.source - 1] if 1 <= i.source <= len(sources) else None
        if not point or not src:
            continue
        pins.append({"id": f"{i.kind}:{point[0]},{point[1]}:{i.title[:20]}", "kind": i.kind, "title": i.title,
                     "place": i.place, "detail": i.detail, "when": i.when, "lat": point[0], "lng": point[1],
                     "source": {"title": src["title"], "url": src["url"]}})
    return store(key, {"pins": pins, "generatedAt": _now(), "cached": False, "sourceCount": len(sources),
                       "incidentsFound": len(found.incidents), "geocoder": dict(ai.GEO_STATS)})


# ---------------------------------------------------------------- help centers (Tavily List)

HELP_QUERIES = [
    {"angle": "cooling", "query": "Seattle cooling centers open today", "time_range": "week"},
    {"angle": "warming", "query": "Seattle warming centers open tonight severe weather shelter", "time_range": "week"},
    {"angle": "county", "query": "King County severe weather shelters list", "time_range": "month"},
    {"angle": "libraries", "query": "Seattle Public Library community centers cooling warming hours", "time_range": "month"},
    {"angle": "clean air", "query": "Seattle clean air shelter smoke library community center", "time_range": "month"},
    {"angle": "roundup", "query": "list of Seattle emergency shelters and resource centers open", "time_range": "month"},
]
HELP_CAP = 15


class Center(BaseModel):
    name: str
    kind: Literal["cooling", "warming", "shelter", "clean_air", "resource", "other"]
    address: str = Field(description="Street address as the source gives it, or '' if none.")
    hours: str = Field(description="Hours or dates as the source gives them, or ''.")
    website: str = Field(description="The center's own website if the source names it, or ''.")
    description: str = Field(description="One line: who it serves and what it offers.")
    source: int = Field(description="The number of the source page.")


class Centers(BaseModel):
    centers: list[Center]


HELP_SYSTEM = f"""You build a list of places in Seattle or nearby King County where residents can get help in bad weather:
cooling centers, warming centers, severe-weather or overnight shelters, clean-air spaces and resource centers.
Inclusion rule: a row gets in only when a source page names the place and says it serves that purpose this season or now.
Pull every qualifying name off pages that are themselves lists. Leave a field '' when no page states it. Never invent
addresses or hours. At most {HELP_CAP} rows. The list is what the sources show, not every place that exists."""


def identity(name: str, address: str) -> str:
    norm = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())  # noqa: E731
    return norm(address)[:24] or norm(name)


def merge(rows: list[dict]) -> list[dict]:
    """Merge rows that share an identity, keeping the fuller one."""
    by_id: dict[str, dict] = {}
    for r in rows:
        k = identity(r["name"], r["address"])
        old = by_id.get(k)
        if old is None or sum(bool(v) for v in r.values()) > sum(bool(v) for v in old.values()):
            by_id[k] = r
    return list(by_id.values())


async def help_centers(lang: str | None = None) -> dict:
    key = ("help", lang or "en")
    if hit := cached(key, 3600):
        return {**hit, "cached": True}
    sources = await ai.search_many(HELP_QUERIES, max_results=5)
    found = await asyncio.to_thread(ai.parse, HELP_SYSTEM + ai.language_rule(lang),
                                    f"Today is {time.strftime('%A %B %d, %Y')}.\n\nSources:\n{ai.numbered(sources)}",
                                    Centers, "medium")
    rows = []
    for c in found.centers:
        src = sources[c.source - 1] if 1 <= c.source <= len(sources) else None
        if not src:
            continue
        rows.append({"name": c.name, "kind": c.kind, "address": c.address, "hours": c.hours, "website": c.website,
                     "description": c.description, "sourceTitle": src["title"], "sourceUrl": src["url"]})
    rows = merge(rows)[:HELP_CAP]
    async with httpx.AsyncClient(timeout=10, headers={"User-Agent": config.USER_AGENT}) as client:
        points = await asyncio.gather(*(ai.geocode(r["address"] or r["name"], client) for r in rows))
    for r, p in zip(rows, points):
        r["lat"], r["lng"] = (p if p else (None, None))
    return store(key, {"centers": rows, "generatedAt": _now(), "cached": False, "angles": len(HELP_QUERIES),
                       "sourceCount": len(sources), "cap": HELP_CAP,
                       "note": "The list is what web sources show today, not every place that exists. Call ahead.",
                       "geocoder": dict(ai.GEO_STATS)})


# ---------------------------------------------------------------- household plan

class Household(BaseModel):
    adults: int = Field(1, ge=0, le=20)
    children: int = Field(0, ge=0, le=20)
    older_adults: int = Field(0, ge=0, le=20)
    mobility: str = Field("", max_length=300, description="Wheelchair, walker, cannot do stairs, and so on.")
    medical: str = Field("", max_length=500, description="Medicines, oxygen, insulin, dialysis, power-dependent devices.")
    pets: str = Field("", max_length=200)
    home: str = Field("", max_length=200, description="Apartment floor, house, near water, hillside, and so on.")
    car: bool = False
    notes: str = Field("", max_length=500)
    lat: float | None = Field(None, ge=-90, le=90)
    lng: float | None = Field(None, ge=-180, le=180)
    lang: str | None = None
    contacts: int = Field(0, ge=0, le=10)


class PlanSection(BaseModel):
    title: str
    items: list[str]


class Plan(BaseModel):
    summary: str = Field(description="Two sentences about this household's biggest risks and first steps.")
    meeting_point: str = Field(description="Which safe place below to meet at and why, in one sentence.")
    sections: list[PlanSection] = Field(description="Before: get ready; During: earthquake, storm and outage, heat "
                                                    "and smoke, flood; After; Go-bag for this household.")


PLAN_SYSTEM = """You write a short, practical emergency plan for one Seattle household, based on Ready.gov and Seattle
Office of Emergency Management guidance. Tailor every item to the household (children, older adults, mobility, medical
needs, pets, home, car). Use the safe places provided for the meeting point; do not invent others. Items are short
imperatives, 4 to 8 per section. Mention that power-dependent medical devices need a backup plan when relevant.
Plain words, no markdown."""


async def household_plan(h: Household) -> dict:
    lat, lng = (h.lat, h.lng) if h.lat is not None and h.lng is not None else (47.6062, -122.3321)
    places = [p.as_json() for p in geodata.nearest_for_hazard(lat, lng, "earthquake", None, 3)]
    places_text = "\n".join(f"- {p['name']} ({p['kindLabel']}), {p.get('distanceM', '?')} m away, {p.get('address') or ''}"
                            for p in places) or "- none found"
    prompt = (f"Household: {h.adults} adults, {h.children} children, {h.older_adults} older adults. Mobility: "
              f"{h.mobility or 'none'}. Medical: {h.medical or 'none'}. Pets: {h.pets or 'none'}. Home: {h.home or 'not given'}. "
              f"Car: {'yes' if h.car else 'no'}. People on their safety list: {h.contacts}. Notes: {h.notes or 'none'}.\n\n"
              f"Nearest safe places:\n{places_text}")
    plan = await asyncio.to_thread(ai.parse, PLAN_SYSTEM + ai.language_rule(h.lang), prompt, Plan, "medium")
    return {"summary": plan.summary, "meetingPoint": plan.meeting_point,
            "sections": [s.model_dump() for s in plan.sections], "places": places, "generatedAt": _now()}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")
