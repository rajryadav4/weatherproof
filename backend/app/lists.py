"""Tavily List: a current, structured, deduplicated list, e.g. the cooling centers, warming centers and shelters
open in Seattle right now.

Follows the tavily-list skill:
- Before searching, fix an inclusion rule in one sentence, the columns and a cap (`ListSpec`).
- Search the set from several angles (the category, "list of" roundups, the official pages), and read the pages
  that are themselves lists with Extract, so every name on them can be pulled.
- Claude Opus pulls rows out of the numbered sources. A row gets in only when it meets the inclusion rule, every
  row cites the source it came from, and a cell no page states stays blank.
- Each row gets an identity (the place's own website host, or name + address on shared hosts such as
  seattle.gov). Rows that share an identity are merged and the folded-in names recorded.
- Stop at the cap, or when every angle has run. Either way the list is "not exhaustive": the response says how
  it stopped, which angles ran, and the likely gaps.

Freshest sources first: the official pages the crawler (crawler.py) has read for this topic go in ahead of the
search results. Rows with an address are geocoded (geocode.py) so Safe places can show them on the map. A background
refresher rebuilds the help-centers list every LIST_REFRESH_MINUTES, and sooner when the crawler sees new
help pages.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import time
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, Field

from . import config, crawler, events, geocode, llm, tavily_client

log = logging.getLogger("weatherproof.lists")
CACHE_SECONDS = 3600
REFRESH_MINUTES = int(os.environ.get("LIST_REFRESH_MINUTES", "180"))
SHARED_HOSTS = ("seattle.gov", "kingcounty.gov", "wa.gov", "facebook.com", "instagram.com", "x.com",
                "twitter.com", "google.com", "yelp.com", "211wa.org", "redcross.org", "spl.org")


@dataclass(frozen=True)
class ListSpec:
    slug: str
    title: str
    inclusion: str
    cap: int
    angles: tuple[str, ...]
    list_pages: tuple[str, ...] = ()
    domains: tuple[str, ...] = ()
    kinds: tuple[str, ...] = ()
    gaps: str = ""
    topic: str = ""             # the crawler topic whose pages feed this list


LISTS: dict[str, ListSpec] = {
    "help-centers": ListSpec(
        slug="help-centers",
        title="Open help centers in Seattle",
        inclusion=("A cooling center, warming center, clean-air center, emergency shelter or resource hub in Seattle "
                   "or King County that an official or news source lists as open or opening in the past week."),
        cap=25,
        angles=("Seattle cooling centers open", "Seattle warming centers open shelter", "King County cooling center list",
                "Seattle clean air center wildfire smoke", "Seattle emergency shelter open severe weather"),
        list_pages=("https://alert.seattle.gov/",),
        domains=("seattle.gov", "kingcounty.gov", "211wa.org", "redcross.org"),
        kinds=("cooling", "warming", "clean_air", "shelter", "resource_hub", "other"),
        gaps="Places only listed on social media or by phone (211), and small faith or community sites.",
        topic="where_to_get_help",
    ),
    "road-closures": ListSpec(
        slug="road-closures",
        title="Current Seattle road closures",
        inclusion=("A road, bridge, lane or ramp closure in Seattle that SDOT, WSDOT, King County or news reports "
                   "as in effect now or starting within the next week."),
        cap=25,
        angles=("Seattle road closure this week", "SDOT street closure", "WSDOT closure Seattle I-5 SR 99 SR 520",
                "Seattle bridge closed", "Seattle weekend closure detour"),
        list_pages=("https://sdotblog.seattle.gov/tag/road-closures/",),
        domains=("seattle.gov", "wsdot.wa.gov", "kingcounty.gov"),
        kinds=("full_closure", "lane_closure", "bridge", "ramp", "other"),
        gaps="Short utility work, events and closures posted only on the WSDOT or SDOT live maps.",
        topic="road_closures",
    ),
}


class Row(BaseModel):
    name: str
    website: str = Field(description="The place's own page if a source gives it, else empty.")
    description: str = Field(description="One line.")
    kind: str
    address: str = Field(description="Street address or location as stated, else empty.")
    hours: str = Field(description="Open hours or dates as stated, else empty.")
    source_id: int


class Rows(BaseModel):
    rows: list[Row]


SYSTEM = """You build a list from numbered web sources. Rules:
- A row gets in only when it meets the inclusion rule. Skip anything outside the area, closed, or older than
  the rule allows.
- Every row cites the source id it came from. Use only what that source states. Leave a cell empty when the
  source does not state it. Never guess an address, hours or a website.
- Pull every matching name off a source that is itself a list.
- One row per place or closure. Plain words, no markdown."""


_cache: dict[str, tuple[float, dict]] = {}


def identity(row: dict) -> str:
    """The row's own website host, or its name + address when the host is shared (seattle.gov, social media)."""
    host = tavily_client.domain(row.get("website") or "")
    if host and not any(host == h or host.endswith("." + h) for h in SHARED_HOSTS):
        return host
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()  # noqa: E731
    return f"{norm(row['name'])}|{norm(row.get('address'))}"


def merge(rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """Merge rows with the same identity. Keeps the fuller row; records the names folded into it."""
    kept: dict[str, dict] = {}
    merged: dict[str, set[str]] = {}
    for r in rows:
        key = identity(r)
        if key not in kept:
            kept[key] = r
            continue
        a, b = kept[key], r
        fuller = a if sum(bool(a.get(k)) for k in a) >= sum(bool(b.get(k)) for k in b) else b
        other = b if fuller is a else a
        for k, v in other.items():  # fill blanks from the other row
            if not fuller.get(k) and v:
                fuller[k] = v
        kept[key] = fuller
        if other["name"] != fuller["name"]:
            merged.setdefault(fuller["name"], set()).add(other["name"])
    return list(kept.values()), [{"kept": k, "folded": sorted(v)} for k, v in merged.items()]


async def gather(spec: ListSpec) -> tuple[list[dict], list[str]]:
    """Search every angle, read the list pages, and number the sources."""
    client = tavily_client.client()
    replies = await asyncio.gather(*(client.search(
        query=q, search_depth="advanced", max_results=10, time_range="week", chunks_per_source=3,
        include_domains=list(spec.domains), include_domains_mode="prefer", max_age_hours=0) for q in spec.angles),
        return_exceptions=True)
    results, seen = [], set()
    for reply in replies:
        if isinstance(reply, BaseException):
            continue
        for r in reply.get("results", []):
            if r.get("url") and r["url"] not in seen and (r.get("score") or 0) >= 0.3:
                seen.add(r["url"])
                results.append(r)
    # Read the pages that are lists in full: the fixed ones plus the best-scoring results.
    ranked = sorted(results, key=lambda r: -(r.get("score") or 0))
    to_read = list(dict.fromkeys([*spec.list_pages, *(r["url"] for r in ranked[:5])]))[:8]
    pages: dict[str, str] = {}
    try:
        body = await client.extract(urls=to_read, extract_depth="advanced", format="text")
        pages = {p["url"]: " ".join((p.get("raw_content") or "").split())[:6000] for p in body.get("results", [])}
    except Exception:  # noqa: BLE001 - fall back to the search snippets
        pass
    sources: list[dict] = []
    crawled = {p["url"]: p for p in [*crawler.fresh_pages(spec.topic, days=14, limit=8),
                                     *crawler.reference_pages(spec.topic, limit=4)]} if spec.topic else {}
    for p in crawled.values():  # freshest official pages first, already read by the crawler
        sources.append({"id": len(sources) + 1, "kind": "crawled", "title": p["title"], "url": p["url"],
                        "text": p["text"][:6000], "site": p["site"], "published": p.get("published")})
    pages = {u: t for u, t in pages.items() if u not in crawled}
    for url, text in pages.items():
        sources.append({"id": len(sources) + 1, "kind": "page", "title": url, "url": url, "text": text,
                        "site": tavily_client.domain(url)})
    for r in results:
        if r["url"] not in pages and r["url"] not in crawled:
            sources.append({"id": len(sources) + 1, "kind": "search", "title": r.get("title") or r["url"],
                            "url": r["url"], "text": " ".join((r.get("content") or "").split())[:900],
                            "site": tavily_client.domain(r["url"]), "published": r.get("published_date")})
    return sources, [*crawled, *pages]


def ask_rows(spec: ListSpec, sources: list[dict]) -> Rows:
    prompt = (f"List: {spec.title}\nInclusion rule: {spec.inclusion}\nKinds: {', '.join(spec.kinds)}\n"
              f"Today: {time.strftime('%Y-%m-%d')}\nCap: {spec.cap} rows.\n\nSources:\n{llm.evidence(sources)}")
    return llm.parse(SYSTEM, prompt, Rows, effort="low")


async def build(slug: str, refresh: bool = False) -> dict:
    spec = LISTS[slug]
    hit = _cache.get(slug)
    if hit and not refresh and time.monotonic() - hit[0] < CACHE_SECONDS:
        return {**hit[1], "cached": True}
    sources, read = await gather(spec)
    by_id = {s["id"]: s for s in sources}
    parsed = await asyncio.to_thread(ask_rows, spec, sources)
    rows = [{**r.model_dump(exclude={"source_id"}), "source": by_id[r.source_id]["url"]}
            for r in parsed.rows if r.source_id in by_id]  # a row without a real source is dropped
    dropped = len(parsed.rows) - len(rows)
    rows, merged = merge(rows)
    stop = "hit the cap" if len(rows) >= spec.cap else "every angle ran"
    rows = rows[:spec.cap]
    await geocode.geocode_rows(rows)
    result = {
        "slug": slug, "title": spec.title, "inclusion": spec.inclusion, "asOf": time.strftime("%Y-%m-%d %H:%M"),
        "cap": spec.cap, "stop": stop, "rows": rows, "merged": merged, "droppedRows": dropped,
        "coverage": {"angles": list(spec.angles), "pagesRead": read, "sources": len(sources),
                     "likelyGaps": spec.gaps, "note": "Not exhaustive. This is what the angles above returned."},
        "model": llm.MODEL, "cached": False,
    }
    _cache[slug] = (time.monotonic(), result)
    events.publish("list", {"slug": slug, "title": spec.title, "rows": len(rows),
                            "mapped": sum(1 for r in rows if "lat" in r), "asOf": result["asOf"]})
    return result


def cached(slug: str) -> dict | None:
    """The last built list, however old (Safe places shows it with its date), or None."""
    hit = _cache.get(slug)
    return hit[1] if hit else None


def cached_rows(slug: str) -> list[dict]:
    """Rows from a list built in the last hour, without building one (the briefing must stay fast)."""
    if config.offline():
        return []
    hit = _cache.get(slug)
    return hit[1]["rows"] if hit and time.monotonic() - hit[0] < CACHE_SECONDS else []


Slug = Literal["help-centers", "road-closures"]


# ---- background refresher (started by main.py) ----------------------------------

async def _loop() -> None:
    """Keep the help-centers list current: rebuild it every REFRESH_MINUTES, and within a few minutes of the
    crawler seeing a new or changed help page."""
    last = 0.0
    seen_event = ""
    while True:
        events = [e for e in crawler.recent_events(24) if "where_to_get_help" in e.get("topics", [])]
        newest = events[0]["at"] if events else ""
        due = time.monotonic() - last > REFRESH_MINUTES * 60 or newest > seen_event
        if due:
            try:
                await build("help-centers", refresh=True)
                last, seen_event = time.monotonic(), newest
                log.info("help-centers list rebuilt")
            except (tavily_client.TavilyOff, llm.LLMUnavailable) as exc:
                log.info("help-centers list not rebuilt: %s", exc)
                last = time.monotonic()  # try again next period, not every tick
            except Exception:  # noqa: BLE001
                log.exception("help-centers list rebuild failed")
                last = time.monotonic()
        await asyncio.sleep(300)


def start() -> asyncio.Task | None:
    if tavily_client.off_reason() or REFRESH_MINUTES <= 0 or not os.environ.get("ANTHROPIC_API_KEY"):
        return None
    return asyncio.create_task(_loop())


async def stop(task: asyncio.Task | None) -> None:
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
