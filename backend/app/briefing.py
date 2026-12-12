"""Live city briefing: official alerts + Tavily web search, written up by Claude.

The free feeds (NWS, USGS, FEMA, NOAA, NASA) cover weather and disasters, but not power outages, road
closures or which cooling centers are open today. Tavily searches the web for those, Claude reads the
official alerts and the search results together, and returns a short briefing where every point
cites a source. The citation checker drops any source id Claude did not get from us.

Keys: TAVILY_API_KEY (or a key saved with `tvly login --api-key`), and Claude credentials from
ANTHROPIC_API_KEY or an `ant auth login` profile. Without Tavily the briefing uses official data only.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from . import ai, config

MODEL = os.environ.get("BRIEFING_MODEL", "claude-opus-5-5")
EFFORT = os.environ.get("BRIEFING_EFFORT", "medium")
CACHE_SECONDS = int(os.environ.get("BRIEFING_CACHE_SECONDS", "600"))

Topic = Literal["storms_heat", "wildfire_smoke", "outages", "road_closures", "where_to_get_help"]

# One web search per track topic. "news" with a one-day window keeps results current.
SEARCHES: dict[str, dict] = {
    "outages": {"query": "Seattle power outage Seattle City Light Puget Sound Energy", "topic": "news", "time_range": "day"},
    "road_closures": {"query": "Seattle road closure traffic SDOT WSDOT", "topic": "news", "time_range": "day"},
    "storms_heat": {"query": "Seattle weather warning storm wind heat", "topic": "news", "time_range": "day"},
    "wildfire_smoke": {"query": "Seattle air quality wildfire smoke", "topic": "news", "time_range": "week"},
    "where_to_get_help": {"query": "Seattle cooling center warming shelter emergency open today", "topic": "general",
                          "time_range": "week"},
}
TOPIC_LABELS = {"storms_heat": "Storms and heat", "wildfire_smoke": "Wildfire and smoke", "outages": "Outages",
                "road_closures": "Road closures", "where_to_get_help": "Where to get help"}

SYSTEM = """You write a short live briefing for someone in Seattle about storms and heat, wildfire and smoke,
power outages, road closures, and where to get help.

You get numbered sources: official alerts and 911 dispatches, the 72-hour outlook from government feeds, the official
hazard maps at the location, new reports from the web monitors, and web search results.
Rules:
- Use only what the sources say. Do not add facts, places, numbers or times that are not in them.
- Every section lists the ids of the sources it relies on. A section with nothing current says so plainly
  ("No current reports found") and lists no sources.
- Official government alerts outrank news articles. Say when a point comes from news, not an agency.
- Web results can be old or about somewhere else: ignore anything not about the Seattle area or not current.
- Actions are short and concrete. Never tell someone to ignore an official instruction.
- Use plain words. No markdown.

Status:
- all_clear: no current hazard, outage or closure affecting the Seattle area in the sources. Help resources alone
  (phone numbers, websites, shelters that are simply open) are not a hazard.
- stay_alert: something current is worth knowing (an advisory, a watch, a local outage, a closure, poor air quality).
- act_now: an official warning or an emergency that calls for action now."""


class Section(BaseModel):
    topic: Topic
    summary: str = Field(description="One to three plain sentences.")
    actions: list[str] = Field(description="Zero to three short things to do.")
    source_ids: list[int]


class Briefing(BaseModel):
    status: Literal["all_clear", "stay_alert", "act_now"]
    headline: str = Field(description="One sentence, under 20 words.")
    sections: list[Section]


class BriefingUnavailable(RuntimeError):
    """Raised when Claude cannot be reached or declines; the router turns it into a 503."""


_cache: dict[tuple, tuple[float, dict]] = {}


def tavily_key() -> str | None:
    """TAVILY_API_KEY, else the key `tvly login --api-key` saved in ~/.tavily/config.json."""
    key = os.environ.get("TAVILY_API_KEY")
    if key:
        return key
    path = Path.home() / ".tavily" / "config.json"
    try:
        found = _find_key(json.loads(path.read_text()))
    except (OSError, ValueError):
        return None
    return found


def _find_key(value) -> str | None:
    if isinstance(value, str) and value.startswith("tvly-"):
        return value
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            found = _find_key(item)
            if found:
                return found
    return None


async def web_search() -> tuple[list[dict], str | None]:
    """Run the topic searches in parallel. Returns (results, note); a failed search is skipped, not fatal."""
    key = tavily_key()
    if config.offline():
        return [], "Web search is off (offline mode)."
    if not key:
        return [], "Web search is off: set TAVILY_API_KEY to add outages, road closures and help centers."
    from tavily import AsyncTavilyClient

    client = AsyncTavilyClient(api_key=key)

    async def one(topic: str, params: dict) -> list[dict]:
        try:
            body = await client.search(params["query"], topic=params["topic"], time_range=params["time_range"],
                                       max_results=4, search_depth="basic")
        except Exception:  # noqa: BLE001 - one failed search should not sink the briefing
            return []
        return [{"topic": topic, "title": r.get("title") or "", "url": r.get("url") or "",
                 "content": (r.get("content") or "")[:700], "published": r.get("published_date")}
                for r in body.get("results", []) if r.get("url")]

    batches = await asyncio.gather(*(one(t, p) for t, p in SEARCHES.items()))
    results = [r for batch in batches for r in batch]
    # Tavily Extract: read the top outage and closure pages in full (the parts about Seattle), not just the snippet.
    top = [next((r for r in results if r["topic"] == t), None) for t in ("outages", "road_closures")]
    urls = [r["url"] for r in top if r]
    if urls:
        from . import tavily_extras

        try:
            pages = await tavily_extras.extract(urls, query="Seattle outage closure affected areas times", chunks=3)
        except Exception:  # noqa: BLE001 - the snippet is still there
            pages = {}
        for r in results:
            if pages.get(r["url"]):
                r["content"] = pages[r["url"]][:1400]
                r["extracted"] = True
    return results, None


def number_sources(official: dict, outlook: dict, web: list[dict], risk: dict | None = None,
                   watched: list[dict] | None = None) -> list[dict]:
    """Give every piece of evidence an id Claude can cite."""
    sources: list[dict] = []

    def add(kind: str, title: str, url: str | None, text: str, published: str | None = None):
        sources.append({"id": len(sources) + 1, "kind": kind, "title": title, "url": url,
                        "text": text, "published": published})

    for a in official.get("alerts", [])[:10]:
        add("official_alert", f"{a['sender'] or a['source']}: {a['event']}", a.get("url"),
            " ".join(filter(None, [a.get("headline"), a.get("description"), a.get("instruction")]))[:900],
            a.get("effective"))
    for i in official.get("incidents", [])[:8]:
        add("official_911", f"Seattle Fire 911: {i['type']}", None,
            f"{i['type']} {i['distanceKm']} km away", i.get("time"))
    for o in outlook.get("outlook", [])[:8]:
        url = (o.get("sources") or [{}])[0].get("url")
        add("official_outlook", f"Outlook: {o['title']}", url, f"{o['level']} {o['hazardLabel']}: {o['summary']}"[:700],
            o.get("validFrom"))
    if risk:
        zones = "; ".join(f"{z['name']} ({z['level']})" for z in risk.get("zones", [])) or "no official hazard zone covers it"
        scores = ", ".join(f"{e['label']} {e['score']}/100" for e in risk.get("exposure", []))
        add("official_zones", "Official hazard maps at this location", None,
            f"Zones: {zones}. Exposure: {scores or 'not scored'}. Elevation: {risk.get('elevationM')} m.")
    for e in (watched or [])[:6]:
        add("web_monitor", f"Web monitor ({e['monitorName']}): {e['title']}", e["url"], e.get("snippet", ""), e.get("published"))
    for r in web:
        add("web", r["title"], r["url"], r["content"], r.get("published"))
    return sources


def check_citations(briefing: Briefing, sources: list[dict]) -> dict:
    """Keep only source ids we supplied; attach their titles and links for the app."""
    by_id = {s["id"]: s for s in sources}
    sections, dropped = [], 0
    for s in briefing.sections:
        kept = [i for i in dict.fromkeys(s.source_ids) if i in by_id]
        dropped += len(s.source_ids) - len(kept)
        sections.append({
            "topic": s.topic, "label": TOPIC_LABELS[s.topic], "summary": s.summary, "actions": s.actions[:3],
            "sources": [{"id": i, "title": by_id[i]["title"], "url": by_id[i]["url"], "kind": by_id[i]["kind"]}
                        for i in kept],
        })
    # A warning label needs evidence: at least one hazard section (not "where to get help") must cite a source.
    hazard_cited = any(sec["sources"] for sec in sections if sec["topic"] != "where_to_get_help")
    status = briefing.status if hazard_cited else "all_clear"
    return {"status": status, "headline": briefing.headline, "sections": sections,
            "droppedCitations": dropped}


def ask_claude(sources: list[dict], lat: float, lng: float, lang: str | None = None) -> Briefing:
    import anthropic

    evidence = "\n\n".join(
        f"[{s['id']}] ({s['kind']}{', ' + s['published'] if s.get('published') else ''}) {s['title']}\n{s['text']}"
        for s in sources) or "No sources were found."
    prompt = (f"Location: {lat:.4f}, {lng:.4f} (Seattle area). Time now: {time.strftime('%Y-%m-%d %H:%M %Z')}.\n"
              f"Write one section for each topic: {', '.join(TOPIC_LABELS)}.\n\nSources:\n{evidence}")
    try:
        client = anthropic.Anthropic()
        response = client.beta.messages.parse(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": EFFORT},
            system=SYSTEM + ai.language_rule(lang),
            messages=[{"role": "user", "content": prompt}],
            output_format=Briefing,
        )
    except TypeError as exc:  # the SDK found no credentials at all
        raise BriefingUnavailable("No Claude credentials: set ANTHROPIC_API_KEY in .env (or run `ant auth login`).") from exc
    except anthropic.AuthenticationError as exc:
        raise BriefingUnavailable("Claude credentials are missing or invalid (set ANTHROPIC_API_KEY or run "
                                  "`ant auth login`).") from exc
    except anthropic.RateLimitError as exc:
        raise BriefingUnavailable("Claude is rate limited right now; try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        raise BriefingUnavailable(f"Claude API error {exc.status_code}.") from exc
    except anthropic.APIConnectionError as exc:
        raise BriefingUnavailable("Could not reach the Claude API.") from exc
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise BriefingUnavailable("Claude could not write this briefing.")
    return response.parsed_output


async def build(lat: float, lng: float, official: dict, outlook: dict, lang: str | None = None) -> dict:
    key = (round(lat, 2), round(lng, 2), lang or "en")
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return {**hit[1], "cached": True}
    if config.offline():
        raise BriefingUnavailable("The live briefing is off in offline mode.")
    web, note = await web_search()
    from . import features, monitor

    try:
        risk = await asyncio.to_thread(features.home_facts, lat, lng)
    except Exception:  # noqa: BLE001 - the briefing works without it
        risk = None
    sources = number_sources(official, outlook, web, risk, monitor.STORE.events)
    briefing = await asyncio.to_thread(ask_claude, sources, lat, lng, lang)
    result = {**check_citations(briefing, sources), "model": MODEL, "webSearch": note is None,
              "note": note, "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "cached": False,
              "disclaimer": "AI summary of official alerts and news. Follow official instructions and call 911 "
                            "in an emergency."}
    _cache[key] = (time.monotonic(), result)
    return result
