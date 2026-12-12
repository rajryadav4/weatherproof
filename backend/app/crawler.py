"""Tavily Crawl: keep an up-to-date store of official Seattle-area emergency pages.

The structured feeds (NWS, USGS, FEMA, Seattle Fire, NOAA, NASA, Open-Meteo) cover weather and disasters. What they
miss lives on official web pages: City of Seattle emergency posts, City Light outage news, SDOT and WSDOT closures,
the Washington smoke blog, Public Health advisories, shelter and cooling-center pages. This module keeps those pages
current, on a schedule, with Tavily:

  feed  An index page (a blog or news list) is read with Extract (markdown). Its links to dated posts are
        followed, and new posts from the last `max_age_days` are read in full. Newest first.
  page  A status page (e.g. City Light outages) is re-read every run; a changed hash of its text is a change,
        quoting the new lines (the tavily-monitor change rule).
  site  A site section is mapped with Tavily Map (instructions + select_paths) to discover pages, and new or
        stale pages are read with Extract (Map-then-Extract, cheaper than a full Crawl every time).

Everything is incremental: a page is fetched again only when it is new, a status page, or older than
`REVALIDATE`. URLs due in one tick are batched into one Extract call (up to 20 URLs), `basic` first and
`advanced` for the ones that failed. Failed pages keep their last copy. The first run of a source is its baseline
(no change events). State is saved to backend_data()/crawl/ so a restart keeps it.

Readers: briefing.py (fresh official pages), lists.py (fresh pages first), monitor.py (changes), the Crawl card.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone

from . import config, events as live, tavily_client

log = logging.getLogger("weatherproof.crawler")

SCALE = float(os.environ.get("CRAWL_CADENCE_SCALE", "1"))   # 2 = half as often, to save credits
REVALIDATE = timedelta(days=7)          # re-read a non-status page after a week
KEEP_POSTS = timedelta(days=60)         # drop dated posts older than this
KEEP_EVENTS = timedelta(days=3)
MAX_EVENTS = 200
PAGE_CHARS = 8000
MIN_LINE = 25
TICK = 60

TOPICS = ("storms_heat", "wildfire_smoke", "outages", "road_closures", "where_to_get_help")
# Words that put a page under a briefing topic (a page can have several).
KEYWORDS = {
    "storms_heat": r"\b(storm|wind|heat|snow|ice|freez|rain|flood|atmospheric river|weather|cold|temperature)",
    "wildfire_smoke": r"\b(smoke|wildfire|air quality|aqi|fire danger|burn ban)",
    "outages": r"\b(outage|without power|power restored|restoration|city light|puget sound energy|water outage)",
    "road_closures": r"\b(road clos|street clos|clos(ed|ure|ures) (to|on|for)|detour|lanes? clos|bridge clos|ramp clos|"
                     r"full closure|i-5 clos|sr 99|sr 520)",
    "where_to_get_help": r"\b(cooling cent|warming cent|shelter|clean air|resource|hub|211|respite|library|community cent)",
}


@dataclass(frozen=True)
class Source:
    id: str
    name: str
    kind: str                     # "feed" | "page" | "site"
    url: str
    topics: tuple[str, ...]       # default topics; keywords add more
    cadence_minutes: int
    post_pattern: str = ""        # feed: regex a post URL must match (fragment and query removed)
    max_new: int = 6              # pages read per run
    max_age_days: int = 21        # feed: only posts dated within this
    instructions: str = ""        # site: what Map should look for
    select_paths: tuple[str, ...] = ()
    official: bool = True


SOURCES: list[Source] = [
    Source("seattle-alerts", "City of Seattle emergency alerts", "feed", "https://alert.seattle.gov/",
           ("storms_heat",), 10, r"^https://alert\.seattle\.gov/20\d\d/\d\d/\d\d/[^/]+/?$"),
    Source("city-light-outages", "Seattle City Light outages", "page", "https://www.seattle.gov/city-light/outages",
           ("outages",), 5),
    Source("city-light-news", "Seattle City Light news (Powerlines)", "feed", "https://powerlines.seattle.gov/",
           ("outages",), 60, r"^https://powerlines\.seattle\.gov/20\d\d/\d\d/\d\d/[^/]+/?$"),
    Source("sdot-blog", "SDOT blog", "feed", "https://sdotblog.seattle.gov/",
           ("road_closures",), 30, r"^https://sdotblog\.seattle\.gov/20\d\d/\d\d/\d\d/[^/]+/?$"),
    Source("wsdot-blog", "WSDOT blog", "feed", "https://wsdotblog.blogspot.com/",
           ("road_closures",), 60, r"^https://wsdotblog\.blogspot\.com/20\d\d/\d\d/[^/]+\.html$"),
    Source("wa-smoke", "Washington Smoke Information", "feed", "https://wasmoke.blogspot.com/",
           ("wildfire_smoke",), 30, r"^https://wasmoke\.blogspot\.com/20\d\d/\d\d/[^/]+\.html$"),
    Source("public-health", "Public Health Seattle & King County", "feed", "https://publichealthinsider.com/",
           ("where_to_get_help",), 60, r"^https://publichealthinsider\.com/20\d\d/\d\d/\d\d/[^/]+/?$"),
    Source("kc-preparedness", "King County emergency preparedness", "page",
           "https://kingcounty.gov/en/dept/executive-services/health-safety/safety-injury-prevention/emergency-preparedness",
           ("where_to_get_help",), 24 * 60),
    Source("seattle-oem", "Seattle Office of Emergency Management", "site", "https://www.seattle.gov/emergency-management",
           ("where_to_get_help",), 24 * 60, max_new=8,
           instructions="Pages about current emergencies, emergency hubs, shelters, cooling or warming centers, "
                        "clean air spaces and how to get help",
           select_paths=(r"/emergency-management/.*",)),
]
BY_ID = {s.id: s for s in SOURCES}

_pages: dict[str, dict] = {}       # url -> page record
_events: list[dict] = []           # newest first
_runs: dict[str, dict] = {}        # source id -> {"last_run", "next_due", "status", "error", "failures"}
_loaded = False
_lock = asyncio.Lock()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime) -> str:
    return dt.isoformat(timespec="seconds")


def folder():
    return config.backend_data() / "crawl"


# ---- pure helpers (tested without the network) -------------------------------

def clean_url(url: str) -> str:
    return url.split("#", 1)[0].split("?", 1)[0]


def url_date(url: str) -> datetime | None:
    """The date in a post URL: /2026/08/03/ or /2026/08/ (blogspot: the first of the month)."""
    m = re.search(r"/(20\d\d)/(\d\d)(?:/(\d\d))?/", url)
    if not m:
        return None
    try:
        return datetime(int(m[1]), int(m[2]), int(m[3] or 1), tzinfo=timezone.utc)
    except ValueError:
        return None


def post_links(markdown: str, pattern: str, now: datetime, max_age_days: int) -> list[str]:
    """Links in an index page that are posts from the last `max_age_days`, newest first."""
    rx = re.compile(pattern)
    links = {clean_url(u) for u in re.findall(r"\]\((https?://[^)\s]+)\)", markdown)}
    links |= {clean_url(u) for u in re.findall(r"<(https?://[^>\s]+)>", markdown)}
    cutoff = now - timedelta(days=max_age_days)
    dated = [(url_date(u), u) for u in links if rx.match(u)]
    # blogspot dates are month-only: keep a post from the cutoff's month too
    keep = [(d, u) for d, u in dated if d and (d >= cutoff or (d.year, d.month) == (cutoff.year, cutoff.month))]
    return [u for _, u in sorted(keep, key=lambda x: (x[0], x[1]), reverse=True)]


def page_lines(text: str) -> list[str]:
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    lines = (" ".join(line.split()).strip("#*|-> ") for line in text.splitlines())
    return [line for line in lines if line]


def _clean_title(title: str) -> str:
    """Extract's page title without the site name ("Excessive Heat - Emergency Management | seattle.gov")."""
    return re.split(r"\s+[|–—-]\s+", title.strip())[0][:160] if title else ""


GENERIC_TITLES = re.compile(r"^(find posts|posts tagged|search|menu|navigation|share|related|at-a-glance|skip to)", re.I)


def title_of(text: str, url: str) -> str:
    """A post's title from its URL slug (reliable); other pages from their first real heading."""
    slug = clean_url(url).rstrip("/").rsplit("/", 1)[-1].replace(".html", "")
    if url_date(url) and slug:
        words = re.sub(r"-\d+$", "", slug).replace("-", " ").strip()
        return words[:1].upper() + words[1:160]
    for line in text.splitlines():
        m = re.match(r"^\s*#{1,3}\s+(.+)$", line)
        if not m:
            continue
        heading = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", m[1]).strip(" *")
        if len(heading) > 5 and not GENERIC_TITLES.match(heading):
            return heading[:160]
    return (slug.replace("-", " ").strip().capitalize() or tavily_client.domain(url))[:160]


def classify(text: str, defaults: tuple[str, ...]) -> list[str]:
    low = text.lower()
    found = [t for t, rx in KEYWORDS.items() if len(re.findall(rx, low)) >= 2]
    return list(dict.fromkeys([*defaults, *found]))


def record(url: str, raw: str, source: Source, now: datetime, previous: dict | None,
           title: str = "") -> tuple[dict, dict | None]:
    """A page record for `raw` text, and a change event if it is new or changed since `previous`."""
    lines = page_lines(raw)
    text = "\n".join(lines)
    sha = hashlib.sha256(text.encode()).hexdigest()
    published = url_date(url)
    rec = {
        "url": url, "source": source.id, "site": tavily_client.domain(url), "official": source.official,
        "kind": source.kind, "title": _clean_title(title) or title_of(raw, url), "text": text[:PAGE_CHARS], "sha256": sha,
        "topics": classify(text[:PAGE_CHARS], source.topics),
        "published": iso(published) if published else None,
        "first_seen": previous["first_seen"] if previous else iso(now),
        "last_changed": iso(now) if not previous or previous["sha256"] != sha else previous["last_changed"],
        "last_checked": iso(now),
    }
    event = None
    if previous is None:
        event = {"type": "new", "excerpt": " ".join(lines[:6])[:400]}
    elif previous["sha256"] != sha:
        before = set(previous["text"].splitlines())
        added = [line for line in lines if line not in before and len(line) >= MIN_LINE]
        if added:
            event = {"type": "changed", "excerpt": " / ".join(added[:4])[:600]}
    if event:
        event |= {"url": url, "title": rec["title"], "at": iso(now), "source": source.id, "sourceName": source.name,
                  "topics": rec["topics"], "site": rec["site"], "published": rec["published"]}
    return rec, event


# ---- persistence ------------------------------------------------------------

def _load() -> None:
    global _loaded
    if _loaded:
        return
    _loaded = True
    with contextlib.suppress(OSError, ValueError):
        state = json.loads((folder() / "state.json").read_text())
        _pages.update(state.get("pages", {}))
        _events[:] = state.get("events", [])
        _runs.update(state.get("runs", {}))


def _save() -> None:
    try:
        folder().mkdir(parents=True, exist_ok=True)
        tmp = folder() / "state.json.tmp"
        tmp.write_text(json.dumps({"pages": _pages, "events": _events, "runs": _runs,
                                   "sources": [asdict(s) for s in SOURCES]}))
        tmp.replace(folder() / "state.json")
    except OSError as exc:
        log.warning("could not save the crawl state: %s", exc)


def _prune(now: datetime) -> None:
    for url, p in list(_pages.items()):
        if p["source"] not in BY_ID:
            del _pages[url]
        elif p.get("published") and datetime.fromisoformat(p["published"]) < now - KEEP_POSTS:
            del _pages[url]
    cutoff = iso(now - KEEP_EVENTS)
    _events[:] = [e for e in _events if e["at"] >= cutoff][:MAX_EVENTS]


# ---- running ------------------------------------------------------------------

async def _extract(client, urls: list[str], fmt: str = "markdown") -> tuple[dict[str, tuple[str, str]], list[str]]:
    """Read up to 20 URLs per call: basic, then advanced for the failures. Returns ({url: (text, title)}, failed)."""
    texts: dict[str, tuple[str, str]] = {}
    failed: list[str] = []
    error: Exception | None = None
    for i in range(0, len(urls), 20):
        batch = urls[i:i + 20]
        todo = batch
        for depth in ("basic", "advanced"):
            if not todo:
                break
            try:
                body = await client.extract(urls=todo, extract_depth=depth, format=fmt)
            except Exception as exc:  # noqa: BLE001
                log.info("extract %s failed: %s", depth, exc)
                error = exc
                if "434" in str(exc):  # refused: do not retry, the run did not complete
                    raise
                continue
            for r in body.get("results", []):
                if (r.get("raw_content") or "").strip():
                    texts[clean_url(r["url"])] = (r["raw_content"], r.get("title") or "")
            todo = [u for u in todo if clean_url(u) not in texts]
        failed += todo
    if urls and not texts and error is not None:  # every call errored: the run did not complete
        raise error
    return texts, failed


NOT_FOUND = re.compile(r"\b404\b|page not found|page cannot be found|no longer available", re.I)


def _store(url: str, page: tuple[str, str], source: Source, now: datetime, baseline: bool) -> dict | None:
    if NOT_FOUND.search(page[1] or page[0][:300]):  # a dead link Map found: forget it
        _pages.pop(url, None)
        return None
    rec, event = record(url, page[0], source, now, _pages.get(url), page[1])
    _pages[url] = rec
    return None if baseline else event


async def run_source(source: Source, client, now: datetime | None = None) -> list[dict]:
    """Run one source. Returns the change events (none on its first run: that is the baseline)."""
    now = now or utcnow()
    baseline = source.id not in _runs or not _runs[source.id].get("last_run")
    events: list[dict] = []
    failed: list[str] = []
    if source.kind == "page":
        texts, failed = await _extract(client, [source.url])
        for raw in list(texts.values())[:1]:  # one status page
            events.append(_store(source.url, raw, source, now, baseline))
    elif source.kind == "feed":
        index, failed = await _extract(client, [source.url])
        raw_index = next(iter(index.values()), ("", ""))[0]
        links = post_links(raw_index, source.post_pattern, now, source.max_age_days)
        new = [u for u in links if u not in _pages][:source.max_new]
        texts, more_failed = await _extract(client, new)
        failed += more_failed
        for url in new:
            if url in texts:
                events.append(_store(url, texts[url], source, now, baseline))
    else:  # site: Map, then Extract new and stale pages
        body = await client.map(url=source.url, max_depth=2, max_breadth=40, limit=80,
                                instructions=source.instructions or None,
                                select_paths=list(source.select_paths) or None)
        found = [clean_url(u) for u in body.get("results", [])]
        stale = [u for u in found if u in _pages
                 and datetime.fromisoformat(_pages[u]["last_checked"]) < now - REVALIDATE]
        todo = list(dict.fromkeys([u for u in found if u not in _pages] + stale))[:source.max_new]
        texts, failed = await _extract(client, todo)
        for url, raw in texts.items():
            events.append(_store(url, raw, source, now, baseline))
    events = [e for e in events if e]
    _events[:0] = events
    _runs[source.id] = {"last_run": iso(now), "status": "baseline" if baseline else "ok", "failures": 0,
                        "next_due": iso(now + timedelta(minutes=source.cadence_minutes * SCALE)),
                        "error": f"Could not read: {', '.join(failed)}"[:300] if failed else None}
    return events


def _fail(source: Source, now: datetime, exc: Exception) -> None:
    run = _runs.setdefault(source.id, {})
    failures = run.get("failures", 0) + 1
    backoff = min(source.cadence_minutes * SCALE * 2 ** failures, 24 * 60)
    refused = "434" in str(exc)
    run |= {"failures": failures, "status": "refused" if refused else "failed",
            "error": "Tavily refused the request (434)." if refused else f"{type(exc).__name__}: {exc}"[:300],
            "next_due": iso(now + timedelta(minutes=backoff))}


async def run_due(force: bool = False, only: list[str] | None = None) -> list[dict]:
    """Run every source that is due (or all of them with force). Returns the new change events."""
    _load()
    client = tavily_client.client()
    now = utcnow()
    due = [s for s in SOURCES if (only is None or s.id in only)
           and (force or not _runs.get(s.id, {}).get("next_due") or _runs[s.id]["next_due"] <= iso(now))]
    if not due:
        return []
    async with _lock:
        results = await asyncio.gather(*(run_source(s, client, now) for s in due), return_exceptions=True)
        events = []
        for s, r in zip(due, results):
            if isinstance(r, BaseException):
                _fail(s, now, r)
            else:
                events += r
        _prune(now)
        _save()
    for e in events:  # push to every open app (GET /api/stream)
        live.publish("page", {k: e.get(k) for k in ("type", "url", "title", "excerpt", "sourceName", "topics", "site",
                                                     "published")})
    return events


# ---- readers ------------------------------------------------------------------

def _fresh_key(p: dict) -> str:
    """How current a page is. A dated post: its date. A status page: when it was last read (it is the live status).
    Any other page: when it last changed after we first saw it; a reference page that never changed is not news."""
    if p.get("published"):
        return p["published"]
    if p.get("kind") == "page":
        return p.get("last_checked") or ""
    return p["last_changed"] if p.get("last_changed") != p.get("first_seen") else ""


def reference_pages(topic: str | None = None, limit: int = 5) -> list[dict]:
    """Evergreen official pages (guides, hub lists) for a topic, for List and Entity to read."""
    if config.offline():
        return []
    _load()
    pages = [p for p in _pages.values() if not p.get("published") and (topic is None or topic in p["topics"])]
    return sorted(pages, key=lambda p: p["last_checked"], reverse=True)[:limit]


def fresh_pages(topic: str | None = None, days: float = 7, limit: int = 10) -> list[dict]:
    """Pages published or changed in the last `days`, newest first, optionally for one briefing topic."""
    if config.offline():
        return []
    _load()
    cutoff = iso(utcnow() - timedelta(days=days))
    pages = [p for p in _pages.values() if _fresh_key(p) >= cutoff and (topic is None or topic in p["topics"])]
    return sorted(pages, key=_fresh_key, reverse=True)[:limit]


def recent_events(hours: float = 24) -> list[dict]:
    if config.offline():
        return []
    _load()
    cutoff = iso(utcnow() - timedelta(hours=hours))
    return [e for e in _events if e["at"] >= cutoff]


def status() -> dict:
    _load()
    now = utcnow()
    sources = []
    for s in SOURCES:
        run = _runs.get(s.id, {})
        pages = [p for p in _pages.values() if p["source"] == s.id]
        newest = max((_fresh_key(p) for p in pages), default=None)
        sources.append({"id": s.id, "name": s.name, "kind": s.kind, "url": s.url, "topics": list(s.topics),
                        "cadenceMinutes": round(s.cadence_minutes * SCALE), "pages": len(pages), "newest": newest,
                        "lastRun": run.get("last_run"), "nextDue": run.get("next_due"),
                        "status": run.get("status", "never_run"), "error": run.get("error")})
    week = iso(now - timedelta(days=7))
    return {"enabled": tavily_client.off_reason() is None, "note": tavily_client.off_reason(),
            "pages": len(_pages), "freshThisWeek": sum(1 for p in _pages.values() if _fresh_key(p) >= week),
            "sources": sources, "events": recent_events(72)[:30],
            "fresh": [{k: p[k] for k in ("url", "title", "site", "topics", "published", "last_changed")}
                      for p in fresh_pages(days=7, limit=12)]}


# ---- background refresher (started by main.py) ----------------------------------

async def _loop() -> None:
    while True:
        try:
            events = await run_due()
            if events:
                log.info("crawl: %d new or changed page(s)", len(events))
        except tavily_client.TavilyOff:
            return
        except Exception:  # noqa: BLE001
            log.exception("crawl tick failed")
        await asyncio.sleep(TICK)


def start() -> asyncio.Task | None:
    if tavily_client.off_reason() or os.environ.get("CRAWL_DISABLED"):
        return None
    return asyncio.create_task(_loop())


async def stop(task: asyncio.Task | None) -> None:
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
