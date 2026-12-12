"""Ask Weatherproof: a Claude assistant with tools for alerts, the outlook, safe places, the web and navigation.

Claude decides which tools to call. Every tool reads data this server already has (official alerts, hazard outlook,
safe places) or searches the web with Tavily. `navigate_to` does not move anyone: it records a destination, and the
app offers turn-by-turn walking guidance to it.
"""

from __future__ import annotations

import asyncio
import json
import os
import time

from fastapi import Response

from . import ai, briefing, config, geodata, guard

MODEL = os.environ.get("ASSISTANT_MODEL", briefing.MODEL)
EFFORT = os.environ.get("ASSISTANT_EFFORT", "low")
MAX_HISTORY = 12

SYSTEM = """You are Weatherproof, a calm, practical assistant for people in Seattle. You help with storms and heat,
wildfire and smoke, power outages, road closures, earthquakes, floods and other emergencies, and where to get help.
You answer only questions about those topics and about this app.

Use your tools instead of guessing. For any question about hazards, alerts, safety, weather, outages or closures,
check the official datasets FIRST, then add the web:
- get_official_alerts (NWS, USGS earthquakes, FEMA IPAWS, Seattle Fire 911) and get_hazard_outlook (NOAA, NWS, USGS,
  NASA EONET, GDACS, tsunami.gov, Open-Meteo weather and air quality) for what is happening or coming.
- get_location_risk for the official hazard zones covering a place (FEMA flood, tsunami, landslide, liquefaction,
  lahar), its exposure scores and elevation.
- get_web_monitor for outage, closure, smoke and warning reports the web monitors found since they started.
- find_safe_places for shelters, hospitals, emergency hubs and high ground.
- web_search for anything current: outages, closures, news, open cooling or warming centers, or facts on these topics.
- read_page to read a search result in full when the snippet is not enough.
- navigate_to when the person wants to go somewhere, or when they are in danger and need a safe place. Pick the place
  with find_safe_places first, then call navigate_to with its exact name and coordinates. The app then shows a walking
  route with spoken turn-by-turn directions.

Rules:
- In danger, say "call 911" first, then the one most useful action.
- Official alerts outrank news. Say where a fact came from (agency or website). Never invent places, numbers or times.
- Keep answers short: 2 to 5 sentences, or a short list. Plain words, no markdown headings or tables.
  Your reply may be read aloud.""" + guard.SCOPE_RULES


class AssistantUnavailable(RuntimeError):
    pass


def _tools(lat: float | None, lng: float | None, actions: list[dict], sources: list[dict]):
    from anthropic import beta_async_tool as beta_tool

    from .routers.alerts import Location, active_alerts
    from .routers.outlook import Location as OutlookLocation
    from .routers.outlook import outlook

    def where(a: float | None, b: float | None) -> tuple[float, float]:
        if a is not None and b is not None:
            return a, b
        if lat is not None and lng is not None:
            return lat, lng
        return 47.6062, -122.3321  # downtown Seattle

    @beta_tool
    async def get_official_alerts(latitude: float | None = None, longitude: float | None = None) -> str:
        """Official alerts (NWS, USGS, FEMA) covering a point, and Seattle Fire 911 incidents nearby.

        Args:
            latitude: Latitude; leave empty to use the person's location.
            longitude: Longitude; leave empty to use the person's location.
        """
        a, b = where(latitude, longitude)
        data = active_alerts(Location(lat=a, lng=b), Response())
        alerts = [{k: x.get(k) for k in ("event", "hazardLabel", "severity", "headline", "instruction", "sender",
                                         "effective", "expires", "distanceKm")} for x in data["alerts"][:8]]
        incidents = data["incidents"][:8]
        return json.dumps({"alerts": alerts, "fire911": incidents, "updatedAt": data["updatedAt"]})

    @beta_tool
    async def get_hazard_outlook(latitude: float | None = None, longitude: float | None = None) -> str:
        """What may be coming in the next 72 hours near a point (NOAA, NWS, USGS, NASA, GDACS), and how exposed the
        point is to tsunami, flood, earthquake and volcano hazards.

        Args:
            latitude: Latitude; leave empty to use the person's location.
            longitude: Longitude; leave empty to use the person's location.
        """
        a, b = where(latitude, longitude)
        body = json.loads(outlook(OutlookLocation(lat=a, lng=b)).body)
        items = [{k: o.get(k) for k in ("title", "hazardLabel", "level", "summary", "validFrom", "validTo",
                                        "distanceKm")} for o in body["outlook"][:8]]
        return json.dumps({"outlook": items, "exposure": body["location"].get("exposure", [])})

    @beta_tool
    async def find_safe_places(hazard: str = "other", latitude: float | None = None, longitude: float | None = None,
                         limit: int = 4) -> str:
        """The nearest safe places suited to a hazard: emergency hubs, shelters, hospitals, high ground and more.

        Args:
            hazard: One of earthquake, tsunami, flood, storm, winter, wildfire, heat, air_quality, hazmat,
                volcano, conflict, other.
            latitude: Latitude; leave empty to use the person's location.
            longitude: Longitude; leave empty to use the person's location.
            limit: How many places, 1 to 8.
        """
        a, b = where(latitude, longitude)
        try:
            key = geodata.check_hazard(hazard)
        except ValueError:
            key = "other"
        places = geodata.nearest_for_hazard(a, b, key, None, max(1, min(int(limit), 8)))
        return json.dumps([{k: p.as_json().get(k) for k in ("name", "kindLabel", "lat", "lng", "distanceM",
                                                             "address", "phone", "openingHours")} for p in places])

    @beta_tool
    async def web_search(query: str, recent_only: bool = True) -> str:
        """Search the web with Tavily for current information (outages, closures, news, open centers) or facts.

        Args:
            query: What to search for. Add "Seattle" for local topics.
            recent_only: True for news from the past week; False for general facts.
        """
        key = briefing.tavily_key()
        if not key or config.offline():
            return json.dumps({"error": "web search is not configured"})
        from tavily import AsyncTavilyClient

        try:
            body = await AsyncTavilyClient(api_key=key).search(
                query, topic="news" if recent_only else "general", time_range="week" if recent_only else None,
                max_results=5, search_depth="basic")
        except Exception as exc:  # noqa: BLE001 - report the failure to Claude, not the person
            return json.dumps({"error": f"search failed: {type(exc).__name__}"})
        results = []
        for r in body.get("results", []):
            if not r.get("url"):
                continue
            sources.append({"title": r.get("title") or r["url"], "url": r["url"]})
            results.append({"title": r.get("title"), "url": r["url"], "published": r.get("published_date"),
                            "content": (r.get("content") or "")[:600]})
        return json.dumps(results)

    @beta_tool
    async def get_location_risk(latitude: float | None = None, longitude: float | None = None) -> str:
        """Official hazard data measured at a point: the hazard zones covering it (FEMA flood zones, WA DNR tsunami
        inundation, Seattle landslide and liquefaction areas, USGS lahar), its 0-100 exposure scores for tsunami, flood,
        earthquake and volcano, and ground elevation.

        Args:
            latitude: Latitude; leave empty to use the person's location.
            longitude: Longitude; leave empty to use the person's location.
        """
        from . import features

        a, b = where(latitude, longitude)
        f = await asyncio.to_thread(features.home_facts, a, b)
        return json.dumps({"zones": f["zones"], "exposure": f["exposure"], "elevationM": f["elevationM"]})

    @beta_tool
    async def get_web_monitor() -> str:
        """New outage, road closure, air quality and storm or heat warning reports that the Tavily web monitors found
        (search monitors flag new pages, page monitors and the crawler flag changed official pages)."""
        from . import monitor

        state = monitor.status()
        for e in state["events"][:8]:
            sources.append({"title": e["title"], "url": e["url"]})
        return json.dumps({"enabled": state["enabled"], "events": [{k: e[k] for k in ("monitorName", "title", "url", "published", "detectedAt")}
                                                                   for e in state["events"][:12]]})

    @beta_tool
    async def read_page(url: str, focus: str = "") -> str:
        """Read a web page with Tavily Extract: the parts most relevant to `focus`. Use it on a search result when
        the snippet is not enough (an outage page, a closure notice, a shelter's hours).

        Args:
            url: The page URL, usually from web_search.
            focus: What you need from the page, e.g. "which neighborhoods are without power".
        """
        from . import tavily_extras

        try:
            pages = await tavily_extras.extract([url], query=focus or None, chunks=3)
        except tavily_extras.TavilyUnavailable as exc:
            return json.dumps({"error": str(exc)})
        except Exception as exc:  # noqa: BLE001
            return json.dumps({"error": f"could not read the page: {type(exc).__name__}"})
        if not pages:
            return json.dumps({"error": "the page could not be read"})
        sources.append({"title": url, "url": url})
        return json.dumps({"url": url, "text": next(iter(pages.values()))})

    @beta_tool
    async def navigate_to(name: str, latitude: float, longitude: float, reason: str = "") -> str:
        """Offer turn-by-turn walking directions to a place. Use exact coordinates from find_safe_places.

        Args:
            name: The place's name.
            latitude: Destination latitude.
            longitude: Destination longitude.
            reason: One short line on why this place, e.g. "Emergency hub, 600 m away".
        """
        if not (47.0 < latitude < 48.5 and -123.5 < longitude < -121.5):
            return json.dumps({"error": "destination is outside the Seattle area"})
        actions.append({"type": "navigate", "name": name, "lat": latitude, "lng": longitude, "reason": reason})
        return json.dumps({"ok": True, "note": "The app now shows a Navigate button with walking directions."})

    return [get_official_alerts, get_hazard_outlook, get_location_risk, get_web_monitor, find_safe_places, web_search,
            read_page, navigate_to]


async def ask(message: str, history: list[dict], lat: float | None, lng: float | None, lang: str | None = None) -> dict:
    """One assistant turn. `history` is [{role, text}] from the app; only text goes back to Claude.

    The topic guard runs first: an off-topic message is refused before any tool (or Tavily credit) is used, and an
    emergency is never refused and always starts with "call 911"."""
    verdict = await guard.check(message, "question", history)
    if verdict.refused:
        return {**guard.refusal(verdict, lang), "actions": [], "sources": [], "model": MODEL}
    emergency = verdict.label == "emergency"
    try:
        result = await _run(message, history, lat, lng, lang)
    except AssistantUnavailable:
        if not emergency:
            raise
        result = {"reply": "", "actions": [], "sources": [], "model": MODEL}
    if emergency:
        result["reply"] = guard.emergency_first(result["reply"], lang)
    return {**result, "refused": False, "reason": verdict.reason}


async def _run(message: str, history: list[dict], lat: float | None, lng: float | None, lang: str | None) -> dict:
    """Claude with tools, until it answers."""
    import anthropic

    if config.offline():
        raise AssistantUnavailable("The assistant is off in offline mode.")
    actions: list[dict] = []
    sources: list[dict] = []
    where = f"The person is at {lat:.4f}, {lng:.4f}." if lat is not None and lng is not None else \
        "The person has not shared a location; assume downtown Seattle and say so if it matters."
    messages = [{"role": h["role"], "content": h["text"]} for h in history[-MAX_HISTORY:]
                if h.get("role") in ("user", "assistant") and h.get("text")]
    while messages and messages[0]["role"] != "user":
        messages.pop(0)
    messages.append({"role": "user", "content": f"{message}\n\n({where} Local time: {time.strftime('%a %H:%M')}.)"})
    try:
        client = anthropic.AsyncAnthropic()
        runner = client.beta.messages.tool_runner(
            model=MODEL,
            max_tokens=16000,
            max_iterations=8,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": EFFORT},
            system=SYSTEM + ai.language_rule(lang),
            tools=_tools(lat, lng, actions, sources),
            messages=messages,
        )
        final = await runner.until_done()
    except TypeError as exc:
        raise AssistantUnavailable("No Claude credentials: set ANTHROPIC_API_KEY.") from exc
    except anthropic.AuthenticationError as exc:
        raise AssistantUnavailable("Claude credentials are missing or invalid.") from exc
    except anthropic.RateLimitError as exc:
        raise AssistantUnavailable("Claude is busy right now; try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        raise AssistantUnavailable(f"Claude API error {exc.status_code}.") from exc
    except anthropic.APIConnectionError as exc:
        raise AssistantUnavailable("Could not reach the Claude API.") from exc
    if final.stop_reason == "refusal":
        reply = "I can't help with that one. If you are in danger, call 911."
    else:
        reply = "\n".join(b.text for b in final.content if b.type == "text").strip() or \
            "Sorry, I could not put an answer together. Please try again."
    seen, unique = set(), []
    for s in sources:
        if s["url"] not in seen:
            seen.add(s["url"])
            unique.append(s)
    return {"reply": reply, "actions": actions[-1:], "sources": unique[:6], "model": MODEL}
