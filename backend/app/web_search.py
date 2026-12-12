"""Web search layer for the live briefing, built on Tavily and the practices from the Tavily skills.

What the skills ask for, and where it happens here:
- Advanced search with 10 results, so Tavily reranks passages (chunks) against the query.  -> `search_params`
- One focused, search-engine-style query per question, run in parallel.                    -> `SEARCHES`
- Official sites first. `include_domains` is a hard filter, so we use `include_domains_mode="prefer"`:
  agency pages rank first, but news still comes back when the agencies have nothing.         -> `SEARCHES`
- Fresh results. The briefing refreshes every few minutes, so `max_age_hours=0` stops Tavily from serving
  a cached copy, and `time_range` keeps news current (tavily-monitor).                        -> `search_params`
- Read results critically: drop weak matches, merge duplicate URLs, mark official sources, and count
  independent sources (domains) rather than results.                                          -> `clean`
- Snippets answer most facts; extract only the few pages worth reading. The top official page per topic is
  read with Extract (clean page text, chunks reranked to the topic), retried with `advanced` when `basic`
  fails, and pages that still fail are named in the note.                                   -> `read_pages`
- A failed search is reported, not fatal.                                                     -> `run`

Keys: TAVILY_API_KEY, or the key `tvly login --api-key` saved in ~/.tavily/config.json.
Optional: TAVILY_PROJECT (usage tracking), WEB_SEARCH_DEPTH, WEB_SEARCH_MAX_RESULTS, WEB_SEARCH_MIN_SCORE,
WEB_SEARCH_PER_TOPIC.
"""

from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass, field
from pathlib import Path  # noqa: F401 - tests patch Path.home through this module
from urllib.parse import urlsplit, urlunsplit

from . import tavily_client
from .tavily_client import domain, tavily_key  # noqa: F401 - re-exported

DEPTH = os.environ.get("WEB_SEARCH_DEPTH", "advanced")
MAX_RESULTS = int(os.environ.get("WEB_SEARCH_MAX_RESULTS", "10"))
MIN_SCORE = float(os.environ.get("WEB_SEARCH_MIN_SCORE", "0.3"))
PER_TOPIC = int(os.environ.get("WEB_SEARCH_PER_TOPIC", "5"))
READ_PAGES = int(os.environ.get("WEB_SEARCH_READ_PAGES", "5"))  # official pages to read with Extract, 0 = off
CHUNKS_PER_SOURCE = 3
CONTENT_CHARS = 900
PAGE_CHARS = 1800

# What each topic needs from a page: Extract reranks the page's chunks against this.
FOCUS = {
    "outages": "power outage customers affected area estimated restoration time",
    "road_closures": "road closure lanes closed detour dates times",
    "storms_heat": "warning advisory wind heat temperature timing what to do",
    "wildfire_smoke": "air quality AQI smoke forecast health advice",
    "where_to_get_help": "cooling center warming shelter address hours open",
}

# Agencies and utilities that publish the facts each topic needs. Results from these are marked official.
CITY = ["seattle.gov", "kingcounty.gov", "wa.gov"]
OFFICIAL_DOMAINS: dict[str, list[str]] = {
    "outages": ["seattle.gov", "pse.com", "snopud.com", "kingcounty.gov"],
    "road_closures": ["wsdot.wa.gov", "wsdot.com", "seattle.gov", "kingcounty.gov", "soundtransit.org"],
    "storms_heat": ["weather.gov", "noaa.gov", *CITY],
    "wildfire_smoke": ["airnow.gov", "ecology.wa.gov", "pscleanair.gov", "wasmoke.blogspot.com",
                       "inciweb.wildfire.gov", "dnr.wa.gov"],
    "where_to_get_help": [*CITY, "211wa.org", "redcross.org"],
}
ALL_OFFICIAL = sorted({d for ds in OFFICIAL_DOMAINS.values() for d in ds} | {"gov"})


@dataclass(frozen=True)
class TopicSearch:
    """One focused search: the words we expect on the page, not the user's question."""
    topic: str
    query: str
    news: bool
    time_range: str
    domains: list[str] = field(default_factory=list)


SEARCHES: list[TopicSearch] = [
    TopicSearch("outages", "Seattle City Light power outage map customers without power", True, "day",
                OFFICIAL_DOMAINS["outages"]),
    TopicSearch("outages", "Puget Sound Energy outage King County", True, "day", OFFICIAL_DOMAINS["outages"]),
    TopicSearch("road_closures", "Seattle road closure SDOT traffic alert", True, "day",
                OFFICIAL_DOMAINS["road_closures"]),
    TopicSearch("road_closures", "WSDOT I-5 SR 99 SR 520 closure Seattle", True, "day",
                OFFICIAL_DOMAINS["road_closures"]),
    TopicSearch("storms_heat", "Seattle weather warning wind storm heat advisory", True, "day",
                OFFICIAL_DOMAINS["storms_heat"]),
    TopicSearch("wildfire_smoke", "Seattle air quality wildfire smoke AQI", True, "week",
                OFFICIAL_DOMAINS["wildfire_smoke"]),
    TopicSearch("where_to_get_help", "Seattle cooling center warming shelter open", False, "week",
                OFFICIAL_DOMAINS["where_to_get_help"]),
]


def search_params(s: TopicSearch) -> dict:
    """Keyword arguments for AsyncTavilyClient.search."""
    params = {
        "query": s.query,
        "search_depth": DEPTH,
        "topic": "news" if s.news else "general",
        "time_range": s.time_range,
        "max_results": MAX_RESULTS,
        "max_age_hours": 0,  # the briefing refreshes every few minutes: never take Tavily's cached copy
    }
    if DEPTH in ("advanced", "fast"):
        params["chunks_per_source"] = CHUNKS_PER_SOURCE
    if s.domains:
        params["include_domains"] = s.domains
        params["include_domains_mode"] = "prefer"  # rank official sites first without hiding news
    if not s.news:
        params["country"] = "united states"  # only valid with the general topic
    return params


# Test and staging copies of agency sites (e.g. test-qa.seattle.gov) are not the agency speaking.
_NOT_LIVE = re.compile(r"(^|[.-])(test|qa|uat|dev|staging|stage|sandbox|preview)([.-]|\d|$)")


def is_official(url: str) -> bool:
    host = domain(url)
    if _NOT_LIVE.search(host.split(".", 1)[0] if "." in host else host):
        return False
    return any(host == d or host.endswith("." + d) for d in ALL_OFFICIAL)


def _norm_url(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme.lower(), domain(url), parts.path.rstrip("/"), parts.query, ""))


def clean(raw: list[tuple[str, dict]]) -> list[dict]:
    """Turn raw Tavily responses into briefing evidence.

    Drops results below MIN_SCORE, merges the same page found by two searches (keeping the higher score),
    keeps the best PER_TOPIC per topic, and puts official pages first within a topic."""
    best: dict[str, dict] = {}
    for topic, body in raw:
        for r in body.get("results", []):
            url = r.get("url")
            score = r.get("score")
            if not url or (score is not None and score < MIN_SCORE):
                continue
            item = {"topic": topic, "title": (r.get("title") or "").strip() or domain(url), "url": url,
                    "domain": domain(url), "official": is_official(url),
                    "content": " ".join((r.get("content") or "").split())[:CONTENT_CHARS],
                    "published": r.get("published_date"), "score": score}
            key = _norm_url(url)
            if key not in best or (score or 0) > (best[key]["score"] or 0):
                best[key] = item

    out: list[dict] = []
    by_topic: dict[str, list[dict]] = {}
    for item in best.values():
        by_topic.setdefault(item["topic"], []).append(item)
    for topic in dict.fromkeys(s.topic for s in SEARCHES):
        items = sorted(by_topic.get(topic, []), key=lambda i: (not i["official"], -(i["score"] or 0)))
        out.extend(items[:PER_TOPIC])
    return out


def summarize(results: list[dict]) -> dict:
    """How much independent evidence each topic has: distinct domains, not result counts."""
    topics: dict[str, dict] = {}
    for r in results:
        t = topics.setdefault(r["topic"], {"results": 0, "domains": set(), "official": 0})
        t["results"] += 1
        t["domains"].add(r.get("domain") or domain(r["url"]))
        t["official"] += bool(r.get("official"))
    return {k: {"results": v["results"], "independentSources": len(v["domains"]), "official": v["official"]}
            for k, v in topics.items()}


async def read_pages(client, results: list[dict]) -> list[str]:
    """Read the best official page of each topic with Extract and swap its snippet for the page text.

    Returns the URLs that could not be read, even with advanced extraction."""
    picks: dict[str, dict] = {}
    for r in results:  # results are already ranked official-first within each topic
        if r["official"] and r["topic"] not in picks:
            picks[r["topic"]] = r
    picks_list = list(picks.values())[:READ_PAGES]
    if not picks_list:
        return []

    async def one(r: dict) -> tuple[dict, str | None]:
        for depth in ("basic", "advanced"):
            try:
                body = await client.extract(urls=[r["url"]], extract_depth=depth, format="text",
                                            query=FOCUS.get(r["topic"]), chunks_per_source=CHUNKS_PER_SOURCE)
            except Exception:  # noqa: BLE001 - try advanced, then give up on this page
                continue
            pages = body.get("results") or []
            if pages and (pages[0].get("raw_content") or "").strip():
                return r, " ".join(pages[0]["raw_content"].split())[:PAGE_CHARS]
        return r, None

    failed = []
    for r, text in await asyncio.gather(*(one(r) for r in picks_list)):
        if text:
            r["content"], r["read"] = text, True
        else:
            failed.append(r["url"])
    return failed


async def run() -> tuple[list[dict], str | None]:
    """Run every topic search in parallel, then read the top official pages. Returns (results, note)."""
    try:
        client = tavily_client.client()
    except tavily_client.TavilyOff as exc:
        if "offline" in str(exc):
            return [], "Web search is off (offline mode)."
        return [], "Web search is off: set TAVILY_API_KEY to add outages, road closures and help centers."
    replies = await asyncio.gather(*(client.search(**search_params(s)) for s in SEARCHES), return_exceptions=True)

    raw, failed = [], []
    for s, reply in zip(SEARCHES, replies):
        if isinstance(reply, BaseException):
            failed.append(s.topic)
        else:
            raw.append((s.topic, reply))
    if not raw:
        return [], "Web search failed, so this briefing uses official data only."
    results = clean(raw)
    unread = await read_pages(client, results)
    notes = []
    if failed:
        labels = ", ".join(sorted(set(failed))).replace("_", " ")
        notes.append(f"Some web searches failed ({labels}); those sections may be missing news.")
    if unread:
        notes.append(f"Could not read {len(unread)} official page{'s' if len(unread) > 1 else ''} in full "
                     f"({', '.join(domain(u) for u in unread)}); their search snippets were used.")
    return results, " ".join(notes) or None
