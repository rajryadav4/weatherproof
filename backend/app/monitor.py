"""Tavily Monitor: watch official pages and searches on a cadence and flag what changed.

Follows the tavily-monitor skill:
- Two kinds. A *search* monitor watches a topic whose pages are not known yet; a new result URL that was not in
  the previous snapshot is the alert. An *extract* monitor watches known pages; a changed hash of the page text
  is the alert, and the alert quotes the lines that are new, not the whole page.
- The query and URLs never change. A changed definition is a new monitor with a new baseline (its id includes a
  hash of the definition).
- Search monitors send `max_age_hours` set to the cadence, on every run, so Tavily never returns a cached copy
  older than the last check.
- The first run is the baseline: it raises no alerts.
- A URL missing from this run is not an alert (it may just not have been fetched). A page that cannot be read
  keeps its last snapshot. A run refused with 434 did not complete, and the snapshot is left as it was.

Each monitor keeps monitor.json and snapshot.json under backend_data()/monitors/{id}/, so a restart keeps the
baseline. Recent changes feed the live briefing (briefing.py).

Official pages are watched by the crawler (crawler.py), which follows each index to its new posts and reads them
in full; its new and changed pages are reported here too, so "what changed" is one list. The search monitors
below catch what no crawled site publishes (news, other agencies).
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone

from . import config, crawler, events, tavily_client

log = logging.getLogger("weatherproof.monitor")

CADENCE_MINUTES = int(os.environ.get("MONITOR_CADENCE_MINUTES", "60"))
KEEP_CHANGES = timedelta(days=2)
MAX_CHANGES = 30
MIN_LINE = 25  # shorter new lines (menus, dates) are not worth an alert


@dataclass(frozen=True)
class Monitor:
    name: str                      # sentence case, 3 to 6 words
    kind: str                      # "search" | "extract"
    topic: str                     # the briefing topic it feeds
    alert_when: str                # the change rule, one sentence
    query: str = ""                # search only
    urls: tuple[str, ...] = ()     # extract only
    news: bool = True
    domains: tuple[str, ...] = field(default=())

    @property
    def id(self) -> str:
        slug = re.sub(r"[^a-z0-9]+", "-", self.name.lower()).strip("-")
        digest = hashlib.sha256(json.dumps([self.kind, self.query, self.urls, self.domains]).encode()).hexdigest()[:8]
        return f"{slug}-{digest}"


MONITORS: list[Monitor] = [
    Monitor("Seattle power outage news", "search", "outages",
            "A news or agency page about a Seattle-area power outage appears that was not there last check.",
            query="Seattle power outage Seattle City Light Puget Sound Energy",
            domains=("seattle.gov", "pse.com", "kingcounty.gov")),
    Monitor("Seattle road closure news", "search", "road_closures",
            "A news or agency page about a Seattle road closure appears that was not there last check.",
            query="Seattle road closure SDOT WSDOT", domains=("seattle.gov", "wsdot.wa.gov")),
    Monitor("Seattle smoke and heat news", "search", "wildfire_smoke",
            "A news or agency page about Seattle-area smoke, heat or air quality appears that was not there last check.",
            query="Seattle air quality smoke heat advisory", domains=("seattle.gov", "kingcounty.gov", "pscleanair.gov")),
    Monitor("Seattle shelter and help news", "search", "where_to_get_help",
            "A page about a Seattle-area cooling center, warming center or shelter opening appears.",
            query="Seattle cooling center warming center shelter open", news=False,
            domains=("seattle.gov", "kingcounty.gov", "kcrha.org")),
]

_state: dict[str, dict] = {}   # monitor id -> {"snapshot": {...}, "changes": [...], "status": ..., "error": ...}
_lock = asyncio.Lock()


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def folder(m: Monitor):
    return config.backend_data() / "monitors" / m.id


# ---- pure change rules (tested without the network) ----------------------------

MIN_SCORE = 0.4  # weaker matches are mostly off-topic (a police blotter post in "outage news")


def search_items(body: dict) -> list[dict]:
    return [{"url": r["url"], "title": (r.get("title") or "").strip(), "snippet": " ".join((r.get("content") or "").split())[:300]}
            for r in body.get("results", []) if r.get("url") and (r.get("score") is None or r["score"] >= MIN_SCORE)]


def diff_search(previous: dict | None, items: list[dict]) -> list[dict]:
    """New URLs since the previous snapshot. No previous snapshot = baseline = no alerts."""
    if previous is None:
        return []
    seen = {i["url"] for i in previous.get("items", [])}
    return [{"url": i["url"], "title": i["title"] or tavily_client.domain(i["url"]), "excerpt": i["snippet"]}
            for i in items if i["url"] not in seen]


def page_lines(text: str) -> list[str]:
    """Page text as meaningful lines: markdown links and images dropped, whitespace collapsed."""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    lines = (" ".join(line.split()).strip("#*|- ") for line in text.splitlines())
    return [line for line in lines if line]


def page_entry(url: str, text: str) -> dict:
    lines = page_lines(text)
    return {"url": url, "sha256": hashlib.sha256("\n".join(lines).encode()).hexdigest(), "lines": lines[:400],
            "excerpt": " ".join(lines)[:300]}


def diff_pages(previous: dict | None, pages: list[dict]) -> list[dict]:
    """Changed pages since the previous snapshot, quoting the lines that are new."""
    if previous is None:
        return []
    before = {p["url"]: p for p in previous.get("pages", [])}
    out = []
    for p in pages:
        old = before.get(p["url"])
        if not old or old["sha256"] == p["sha256"]:
            continue
        old_lines = set(old.get("lines", []))
        added = [line for line in p["lines"] if line not in old_lines and len(line) >= MIN_LINE]
        if added:
            out.append({"url": p["url"], "title": tavily_client.domain(p["url"]), "excerpt": " / ".join(added[:4])[:600]})
    return out


# ---- running ---------------------------------------------------------------------

def _load(m: Monitor) -> dict:
    if m.id in _state:
        return _state[m.id]
    st = {"snapshot": None, "changes": [], "status": "never_run", "error": None}
    with contextlib.suppress(OSError, ValueError):
        st["snapshot"] = json.loads((folder(m) / "snapshot.json").read_text())
        st["changes"] = st["snapshot"].get("changes", [])
        st["status"] = "ok"
    _state[m.id] = st
    return st


def _save(m: Monitor, st: dict) -> None:
    try:
        d = folder(m)
        d.mkdir(parents=True, exist_ok=True)
        definition = {**asdict(m), "id": m.id, "cadence_minutes": CADENCE_MINUTES,
                      "max_age_hours": tavily_client.max_age_hours(CADENCE_MINUTES) if m.kind == "search" else None}
        (d / "monitor.json").write_text(json.dumps(definition, indent=1))
        (d / "snapshot.json").write_text(json.dumps({**st["snapshot"], "changes": st["changes"]}, indent=1))
    except OSError as exc:  # a read-only disk should not stop the monitor
        log.warning("could not save monitor %s: %s", m.id, exc)


async def run_one(m: Monitor, client) -> list[dict]:
    """Run one monitor, update its snapshot and return the new changes."""
    st = _load(m)
    previous = st["snapshot"]
    now = utcnow().isoformat(timespec="seconds")
    try:
        if m.kind == "search":
            params = {"query": m.query, "search_depth": "advanced", "max_results": 10,
                      "topic": "news" if m.news else "general", "time_range": "week",
                      "max_age_hours": tavily_client.max_age_hours(CADENCE_MINUTES)}
            if m.domains:
                params |= {"include_domains": list(m.domains), "include_domains_mode": "prefer"}
            items = search_items(await client.search(**params))
            found = diff_search(previous, items)
            snapshot = {"ran_at": now, "kind": "search", "query": m.query, "items": items}
        else:
            body = await client.extract(urls=list(m.urls), extract_depth="basic", format="markdown")
            failed = {f.get("url") for f in body.get("failed_results", [])}
            if failed:  # retry the unread pages once with advanced extraction (JavaScript pages, tables)
                retry = await client.extract(urls=sorted(failed), extract_depth="advanced", format="markdown")
                body["results"] = body.get("results", []) + retry.get("results", [])
                failed = {f.get("url") for f in retry.get("failed_results", [])}
            pages = [page_entry(r["url"], r.get("raw_content") or "") for r in body.get("results", [])
                     if (r.get("raw_content") or "").strip()]
            found = diff_pages(previous, pages)
            kept = {p["url"] for p in pages}
            for old in (previous or {}).get("pages", []):  # a page that could not be read keeps its last snapshot
                if old["url"] not in kept:
                    pages.append(old)
            snapshot = {"ran_at": now, "kind": "extract", "urls": list(m.urls), "pages": pages}
            st["error"] = f"Could not read: {', '.join(sorted(failed))}" if failed else None
    except Exception as exc:  # noqa: BLE001 - the run did not complete: keep the snapshot as it was
        refused = "434" in str(exc)
        st["status"] = "refused" if refused else "failed"
        st["error"] = "Tavily refused the search (434); the snapshot was kept." if refused else f"Run failed: {exc}"[:200]
        return []

    changes = [{**c, "at": now, "monitor": m.name, "monitorId": m.id, "topic": m.topic,
                "site": tavily_client.domain(c["url"]), "kind": m.kind} for c in found]
    cutoff = (utcnow() - KEEP_CHANGES).isoformat(timespec="seconds")
    st["changes"] = ([*changes, *st["changes"]])[:MAX_CHANGES]
    st["changes"] = [c for c in st["changes"] if c["at"] >= cutoff]
    st["status"] = "baseline" if previous is None else "ok"
    st["snapshot"] = snapshot
    _save(m, st)
    return changes


async def run_all() -> dict:
    """Run every monitor in parallel. Returns {"changes": [...], "error": str|None}."""
    client = tavily_client.client()
    async with _lock:
        found = await asyncio.gather(*(run_one(m, client) for m in MONITORS))
    changes = [c for batch in found for c in batch]
    for c in changes:  # push to every open app (GET /api/stream)
        events.publish("news", {k: c.get(k) for k in ("url", "title", "excerpt", "monitor", "topic", "site")})
    return {"changes": changes}


def crawl_changes(hours: float) -> list[dict]:
    """The crawler's new and changed official pages, in the same shape as monitor changes."""
    return [{"url": e["url"], "title": e["title"], "excerpt": e.get("excerpt", ""), "at": e["at"],
             "monitor": e["sourceName"], "monitorId": e["source"], "topic": (e.get("topics") or ["storms_heat"])[0],
             "site": e["site"], "kind": "crawl"} for e in crawler.recent_events(hours)]


def recent_changes(hours: float = 24) -> list[dict]:
    """Changes across all monitors and the crawler in the last `hours`, newest first. Survives a restart."""
    if config.offline():
        return []
    cutoff = (utcnow() - timedelta(hours=hours)).isoformat(timespec="seconds")
    out = [c for m in MONITORS for c in _load(m)["changes"] if c["at"] >= cutoff] + crawl_changes(hours)
    return sorted(out, key=lambda c: c["at"], reverse=True)


def status() -> dict:
    monitors = []
    for m in MONITORS:
        st = _load(m)
        snap = st["snapshot"] or {}
        monitors.append({
            "id": m.id, "name": m.name, "kind": m.kind, "topic": m.topic, "alertWhen": m.alert_when,
            "query": m.query or None, "urls": list(m.urls), "status": st["status"], "error": st["error"],
            "lastRun": snap.get("ran_at"), "changes": st["changes"][:5],
            "watching": len(snap.get("items") or snap.get("pages") or []),
            "maxAgeHours": tavily_client.max_age_hours(CADENCE_MINUTES) if m.kind == "search" else None,
            # Fields the app's useMonitor hook reads.
            "key": m.id, "baseline": len(snap.get("items") or snap.get("pages") or []),
        })
    changes = recent_changes(48)
    return {"cadenceMinutes": CADENCE_MINUTES, "enabled": tavily_client.off_reason() is None,
            "note": tavily_client.off_reason(), "monitors": monitors, "changes": changes,
            "maxAgeHours": tavily_client.max_age_hours(CADENCE_MINUTES), "events": [event(c) for c in changes]}


def event(change: dict) -> dict:
    """A change in the app's MonitorEvent shape. The id is stable per monitor and URL, so the app announces a page once."""
    source = change.get("monitorId") or change.get("source") or "crawl"
    return {"id": hashlib.sha256(f"{source}|{change['url']}".encode()).hexdigest()[:16],
            "monitor": source, "monitorName": change.get("monitor") or "Official pages",
            "title": change.get("title") or tavily_client.domain(change["url"]), "url": change["url"],
            "snippet": change.get("excerpt", ""), "published": change.get("published"), "detectedAt": change["at"]}


# ---- background refresher (started by main.py) -----------------------------------

async def _loop() -> None:
    while True:
        try:
            result = await run_all()
            if result["changes"]:
                log.info("monitor: %d change(s)", len(result["changes"]))
        except tavily_client.TavilyOff:
            return
        except Exception:  # noqa: BLE001
            log.exception("monitor run failed")
        await asyncio.sleep(CADENCE_MINUTES * 60)


def start() -> asyncio.Task | None:
    if tavily_client.off_reason() or os.environ.get("MONITOR_DISABLED"):
        return None
    return asyncio.create_task(_loop())


async def stop(task: asyncio.Task | None) -> None:
    if task:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
