"""Live city briefing: official alerts + a stack of Tavily capabilities, written up by Claude Opus.

The free feeds (NWS, USGS, FEMA, NOAA, NASA) cover weather and disasters, but not power outages, road
closures or which cooling centers are open today. The briefing stacks four Tavily capabilities on top:

  Crawl    crawler.py     official pages kept current on a schedule (City alerts, City Light, SDOT, WSDOT, smoke)
  Search   web_search.py  real-time search on each topic, then Extract for clean text from official pages
  Monitor  monitor.py     what changed on watched official pages and searches since the last check
  List     lists.py       the current list of open help centers (if one was built in the last hour)

Claude Opus reads all of it next to the official alerts and returns a short briefing where every point cites a
source. The citation checker drops any source id Claude did not get from us.

Keys: TAVILY_API_KEY (or a key saved with `tvly login --api-key`), and Claude credentials from
ANTHROPIC_API_KEY or an `ant auth login` profile. Without Tavily the briefing uses official data only.
"""

from __future__ import annotations

import asyncio
import os
import time
from typing import Literal

from pydantic import BaseModel, Field

from . import ai, config, crawler, lists, llm, monitor
from .llm import DEFAULT_MODEL, MODEL, _opus  # noqa: F401 - re-exported
from .tavily_client import tavily_key  # noqa: F401 - re-exported for the status endpoint
from .web_search import run as web_search
from .web_search import summarize as summarize_web

CACHE_SECONDS = int(os.environ.get("BRIEFING_CACHE_SECONDS", "600"))

Topic = Literal["storms_heat", "wildfire_smoke", "outages", "road_closures", "where_to_get_help"]

TOPIC_LABELS = {"storms_heat": "Storms and heat", "wildfire_smoke": "Wildfire and smoke", "outages": "Outages",
                "road_closures": "Road closures", "where_to_get_help": "Where to get help"}

SYSTEM = """You write a short live briefing for someone in Seattle about storms and heat, wildfire and smoke,
power outages, road closures, and where to get help.

You get numbered sources:
- official_alert, official_911, official_outlook: government feeds.
- official_zones: the official hazard maps at the location (zones, exposure scores, elevation).
- official_web: pages from agencies and utilities, often with the page text read in full. Crawled pages show
  when they were published or last changed: prefer the newest, and do not present an old post as current.
- web: other web results, usually news. Each web source shows its site.
- changed: something a watched official page or search showed that is new since the last check.
- help_center: a row from the current list of cooling centers, warming centers and shelters.
Rules:
- Use only what the sources say. Do not add facts, places, numbers or times that are not in them.
- Every section lists the ids of the sources it relies on. A section with nothing current says so plainly
  ("No current reports found") and lists no sources.
- Official government alerts outrank agency web pages, which outrank news. Say when a point comes from news,
  not an agency.
- Count independent sites, not results. A claim from a single news site is "reported", not confirmed.
  When sources disagree, prefer the official one and say they differ.
- Lead a section with what changed recently when a changed source applies to it.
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


BriefingUnavailable = llm.LLMUnavailable

_cache: dict[tuple, tuple[float, dict]] = {}


def number_sources(official: dict, outlook: dict, web: list[dict], changes: list[dict] | None = None,
                   help_rows: list[dict] | None = None, crawled: list[dict] | None = None,
                   risk: dict | None = None) -> list[dict]:
    """Give every piece of evidence an id Claude can cite."""
    sources: list[dict] = []

    def add(kind: str, title: str, url: str | None, text: str, published: str | None = None, **extra):
        sources.append({"id": len(sources) + 1, "kind": kind, "title": title, "url": url,
                        "text": text, "published": published, **extra})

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
    for c in (changes or [])[:8]:
        add("changed", f"Changed: {c['title']}", c.get("url"), c.get("excerpt", "")[:700], c.get("at"),
            topic=c.get("topic"), site=c.get("site"))
    for r in (help_rows or [])[:10]:
        text = "; ".join(f"{k}: {r[k]}" for k in ("kind", "address", "hours", "description") if r.get(k))
        add("help_center", r["name"], r.get("source") or r.get("website"), text[:500], topic="where_to_get_help")
    crawled_urls = set()
    for p in (crawled or [])[:10]:
        crawled_urls.add(p["url"])
        add("official_web", p["title"], p["url"], p["text"][:1500], p.get("published") or p.get("last_changed"),
            topic=", ".join(p.get("topics", [])[:2]), site=p.get("site"))
    for r in web:
        if r["url"] in crawled_urls:
            continue
        add("official_web" if r.get("official") else "web", r["title"], r["url"], r["content"], r.get("published"),
            topic=r.get("topic"), site=r.get("domain"))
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
    prompt = (f"Location: {lat:.4f}, {lng:.4f} (Seattle area). Time now: {time.strftime('%Y-%m-%d %H:%M %Z')}.\n"
              f"Write one section for each topic: {', '.join(TOPIC_LABELS)}.\n\nSources:\n{llm.evidence(sources)}")
    return llm.parse(SYSTEM + ai.language_rule(lang), prompt, Briefing)


def crawled_pages() -> list[dict]:
    """The two freshest crawled official pages per topic from the last three days, without duplicates."""
    out: dict[str, dict] = {}
    for topic in TOPIC_LABELS:
        for p in crawler.fresh_pages(topic, days=3, limit=2):
            out.setdefault(p["url"], p)
    return list(out.values())


def stack(web: list[dict], changes: list[dict], help_rows: list[dict], crawled: list[dict] | None = None) -> list[dict]:
    """Which Tavily capabilities fed this briefing, for the app to show."""
    read = sum(1 for r in web if r.get("read"))
    crawled = crawled or []
    return [
        {"capability": "crawl", "used": bool(crawled), "detail": f"{len(crawled)} fresh official pages from the crawler"},
        {"capability": "search", "used": bool(web), "detail": f"{len(web)} web results, {read} official pages read in full"},
        {"capability": "monitor", "used": bool(changes), "detail": f"{len(changes)} changes on watched sources"},
        {"capability": "list", "used": bool(help_rows), "detail": f"{len(help_rows)} help centers from the current list"},
    ]


async def build(lat: float, lng: float, official: dict, outlook: dict, lang: str | None = None) -> dict:
    key = (round(lat, 2), round(lng, 2), lang or "en")
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return {**hit[1], "cached": True}
    if config.offline():
        raise BriefingUnavailable("The live briefing is off in offline mode.")
    web, note = await web_search()
    changes = monitor.recent_changes(hours=24)
    help_rows = lists.cached_rows("help-centers")
    crawled = crawled_pages()
    from . import features

    try:
        risk = await asyncio.to_thread(features.home_facts, lat, lng)
    except Exception:  # noqa: BLE001 - the briefing works without it
        risk = None
    sources = number_sources(official, outlook, web, changes, help_rows, crawled, risk)
    briefing = await asyncio.to_thread(ask_claude, sources, lat, lng, lang)
    result = {**check_citations(briefing, sources), "model": MODEL, "webSearch": bool(web) or note is None,
              "webEvidence": summarize_web(web), "stack": stack(web, changes, help_rows, crawled), "note": note,
              "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "cached": False,
              "disclaimer": "AI summary of official alerts and news. Follow official instructions and call 911 "
                            "in an emergency."}
    _cache[key] = (time.monotonic(), result)
    return result
