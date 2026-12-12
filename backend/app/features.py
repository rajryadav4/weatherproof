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


# ---------------------------------------------------------------- household plan (for a pinned home)

class Household(BaseModel):
    name: str = Field("Our household", max_length=80)
    adults: int = Field(1, ge=0, le=20)
    children: int = Field(0, ge=0, le=20)
    older_adults: int = Field(0, ge=0, le=20)
    mobility: str = Field("", max_length=300, description="Wheelchair, walker, cannot do stairs, and so on.")
    medical: str = Field("", max_length=500, description="Medicines, oxygen, insulin, dialysis, power-dependent devices.")
    pets: str = Field("", max_length=200)
    home: str = Field("", max_length=200, description="Apartment floor, house, basement and so on.")
    car: bool = False
    notes: str = Field("", max_length=500)
    lat: float = Field(ge=47.0, le=48.5, description="Where the home is (picked on the map).")
    lng: float = Field(ge=-123.5, le=-121.5)
    lang: str | None = None
    contacts: int = Field(0, ge=0, le=10)


Level = Literal["high", "moderate", "low"]


class Threat(BaseModel):
    hazard: str = Field(description="e.g. Earthquake (liquefaction), Flooding, Power outage, Wildfire smoke, Heat.")
    level: Level
    why: str = Field(description="One or two sentences of evidence for THIS home, citing the numbered facts.")
    sources: list[int] = Field(description="Numbers of the facts and web sources used.")
    actions: list[str] = Field(description="2 to 4 specific things this household should do about it.")


class PlanSection(BaseModel):
    title: str
    items: list[str]


class HomePlan(BaseModel):
    summary: str = Field(description="Two or three sentences: this home's top risks and the first three steps.")
    threats: list[Threat] = Field(description="Ranked, most serious first; 3 to 6.")
    meeting_point: str = Field(description="Which listed safe place to meet at and why, in one sentence.")
    evacuation: str = Field(description="Where to go and how if they must leave (on foot or by car), using listed places.")
    sections: list[PlanSection] = Field(description="Get ready now; During an earthquake; During a storm or outage; "
                                                    "During heat or smoke; After; Go-bag for this household.")


PLAN_SYSTEM = """You write an emergency plan for one household at one home in the Seattle area.
You get numbered facts: official data measured at the home (hazard zones covering it, exposure scores, elevation,
active alerts and the 72-hour outlook), the nearest safe places, and web search results about the neighborhood.
Rules:
- Rank the probable threats for THIS home. Every threat cites fact or source numbers. Official zones and scores outrank
  web results. Do not claim a hazard the facts do not support; say "lower" when the facts show low exposure.
- Seattle-wide threats (earthquake, winter storm and power outage, heat waves, wildfire smoke) apply everywhere; rate them
  with the local facts.
- Tailor every action to the household (children, older adults, mobility, medical needs, pets, home type, car).
- Use only the listed safe places for meeting and evacuation. Power-dependent medical devices need a backup plan.
- Base the guidance on Ready.gov and Seattle Office of Emergency Management practice. Short imperatives, plain words,
  no markdown."""

HAZARD_LABEL = {"tsunami": "Tsunami", "flood": "Flood", "earthquake": "Earthquake", "volcano": "Volcano (lahar)"}


async def neighborhood(lat: float, lng: float) -> str | None:
    """The neighborhood name from OpenStreetMap (Nominatim reverse), paced like other Nominatim calls."""
    if config.offline():
        return None
    try:
        async with httpx.AsyncClient(timeout=10, headers={"User-Agent": config.USER_AGENT}) as client:
            async with ai._nominatim_lock:
                r = await client.get(f"{ai.NOMINATIM_URL}/reverse", params={"lat": lat, "lon": lng, "format": "jsonv2", "zoom": 16})
                await asyncio.sleep(1.1)
        addr = r.json().get("address", {}) if r.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return None
    return addr.get("neighbourhood") or addr.get("suburb") or addr.get("quarter") or addr.get("city_district")


def home_facts(lat: float, lng: float) -> dict:
    """Official data measured at the home."""
    from . import grid_terrain
    from . import hazard_exposure as hx
    from .routers.alerts import Location, active_alerts
    from .routers.outlook import Location as OutlookLocation
    from .routers.outlook import outlook
    from fastapi import Response
    import json as _json

    cell = hx.cell_for(lat, lng)
    exposure = [{**e, "label": HAZARD_LABEL.get(e["hazard"], e["hazard"])} for e in hx.at_cell(cell)] if hx.available() else []
    zones = [{"hazard": z.hazard, "kind": z.kind, "level": z.level, "name": z.name, "source": z.source}
             for z in geodata.zones_at(lat, lng)]
    try:
        elevation = grid_terrain.elevations().get(cell) if cell is not None else None
    except Exception:  # noqa: BLE001 - terrain is optional
        elevation = None
    alerts = active_alerts(Location(lat=lat, lng=lng), Response())["alerts"]
    look = _json.loads(outlook(OutlookLocation(lat=lat, lng=lng)).body)["outlook"]
    places = {}
    for hz in ("earthquake", "flood", "heat"):
        places[hz] = [p.as_json() for p in geodata.nearest_for_hazard(lat, lng, hz, None, 3)]
    return {"exposure": exposure, "zones": zones, "elevationM": round(elevation, 1) if elevation is not None else None,
            "alerts": [{k: a.get(k) for k in ("event", "severity", "headline")} for a in alerts[:5]],
            "outlook": [{k: o.get(k) for k in ("title", "level", "hazardLabel")} for o in look[:5]], "places": places}


def _facts_text(facts: dict, hood: str | None) -> tuple[str, int]:
    lines, n = [], 0

    def add(text: str):
        nonlocal n
        n += 1
        lines.append(f"[{n}] {text}")

    add(f"Neighborhood: {hood or 'unknown'}. Ground elevation about {facts['elevationM'] if facts['elevationM'] is not None else 'unknown'} m.")
    for z in facts["zones"]:
        add(f"Official zone covering the home ({z['source']}): {z['name']} - {z['hazard']}, level {z['level']}.")
    if not facts["zones"]:
        add("No official hazard zone (flood, tsunami, landslide, liquefaction, lahar) covers the home.")
    for e in facts["exposure"]:
        add(f"Exposure score for {e['label']} at this block: {e['score']}/100 ({e['level']}).")
    for a in facts["alerts"]:
        add(f"Active official alert: {a['event']} ({a['severity']}): {a['headline']}.")
    for o in facts["outlook"]:
        add(f"72-hour outlook: {o['title']} ({o['level']} {o['hazardLabel']}).")
    for hz, ps in facts["places"].items():
        for p in ps:
            add(f"Safe place for {hz}: {p['name']} ({p['kindLabel']}), {p.get('distanceM', '?')} m away, {p.get('address') or ''}.")
    return "\n".join(lines), n


async def household_plan(h: Household) -> dict:
    facts = await asyncio.to_thread(home_facts, h.lat, h.lng)
    hood = await neighborhood(h.lat, h.lng)
    area = f"{hood} Seattle" if hood else "Seattle"
    web: list[dict] = []
    try:
        web = await ai.search_many([
            {"angle": "flood", "query": f"{area} flooding history streets", "time_range": "year"},
            {"angle": "ground", "query": f"{area} landslide liquefaction earthquake risk", "time_range": "year"},
            {"angle": "outage", "query": f"{area} power outage storm", "time_range": "year"},
            {"angle": "prep", "query": f"{area} emergency hub preparedness", "time_range": "year"},
        ], max_results=3)
    except ai.AIUnavailable:
        web = []
    fact_text, n_facts = _facts_text(facts, hood)
    web_text = "\n\n".join(f"[{n_facts + i + 1}] {w['title']} ({w.get('published') or 'no date'})\n{w['content'][:600]}"
                             for i, w in enumerate(web[:10]))
    prompt = (f"Household '{h.name}': {h.adults} adults, {h.children} children, {h.older_adults} older adults. Mobility: "
              f"{h.mobility or 'none'}. Medical: {h.medical or 'none'}. Pets: {h.pets or 'none'}. Home: {h.home or 'not given'}. "
              f"Car: {'yes' if h.car else 'no'}. People on their safety list: {h.contacts}. Notes: {h.notes or 'none'}.\n\n"
              f"Facts measured at the home ({h.lat:.5f}, {h.lng:.5f}):\n{fact_text}\n\nWeb results about the area:\n"
              f"{web_text or 'none'}")
    plan = await asyncio.to_thread(ai.parse, PLAN_SYSTEM + ai.language_rule(h.lang), prompt, HomePlan, "medium")
    web_sources = {n_facts + i + 1: {"title": w["title"], "url": w["url"]} for i, w in enumerate(web[:10])}
    threats = []
    for t in plan.threats:
        threats.append({"hazard": t.hazard, "level": t.level, "why": t.why, "actions": t.actions,
                        "sources": [web_sources[i] for i in t.sources if i in web_sources],
                        "official": any(1 <= i <= n_facts for i in t.sources)})
    all_places = {p["name"]: p for ps in facts["places"].values() for p in ps}
    return {"summary": plan.summary, "threats": threats, "meetingPoint": plan.meeting_point, "evacuation": plan.evacuation,
            "sections": [s.model_dump() for s in plan.sections], "neighborhood": hood,
            "home": {"lat": h.lat, "lng": h.lng, "elevationM": facts["elevationM"], "zones": facts["zones"],
                     "exposure": facts["exposure"]},
            "places": list(all_places.values())[:6], "webSources": list(web_sources.values()), "generatedAt": _now()}


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")
