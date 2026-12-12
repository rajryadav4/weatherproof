"""Tavily Monitor: the same searches on a cadence, with a saved baseline.

Each monitor is a fixed Tavily search. A result URL that was not in the previous snapshot is a change; a URL that drops
out is not (a page can fail to load). Searches send max_age_hours for the cadence, so cached copies older than the
interval are not returned. The first run only saves the baseline. Runs while the server is awake (the free Render plan
sleeps when idle), every MONITOR_MINUTES (default 30); set it to 0 to turn monitoring off.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone

from . import briefing, config

log = logging.getLogger(__name__)
MINUTES = int(os.environ.get("MONITOR_MINUTES", "30"))
MAX_EVENTS = 60

MONITORS = [
    {"key": "outages", "name": "Power outages", "query": "Seattle power outage Seattle City Light Puget Sound Energy"},
    {"key": "road_closures", "name": "Road closures", "query": "Seattle road closure SDOT WSDOT traffic"},
    {"key": "air_quality", "name": "Air quality and smoke", "query": "Seattle air quality wildfire smoke advisory"},
    {"key": "weather", "name": "Storm and heat warnings", "query": "Seattle weather warning wind storm heat advisory"},
]


def max_age_hours(minutes: int) -> int:
    """Tavily's rule: the cadence in hours, 0 under an hour, 720 above 30 days."""
    if minutes < 60:
        return 0
    return min(720, round(minutes / 60))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class MonitorStore:
    def __init__(self):
        self.snapshots: dict[str, set[str]] = {}
        self.events: list[dict] = []
        self.last_run: dict[str, str] = {}
        self.errors: dict[str, str] = {}

    def apply(self, key: str, name: str, results: list[dict]) -> list[dict]:
        """Compare one run with the snapshot, record new pages as events, and replace the snapshot."""
        urls = {r["url"] for r in results if r.get("url")}
        baseline = key not in self.snapshots
        new = [] if baseline else [r for r in results if r.get("url") and r["url"] not in self.snapshots[key]]
        self.snapshots[key] = urls if baseline else self.snapshots[key] | urls
        self.last_run[key] = now_iso()
        events = [{"id": f"{key}:{r['url']}", "monitor": key, "monitorName": name, "title": r.get("title") or r["url"],
                   "url": r["url"], "snippet": (r.get("content") or "")[:280], "published": r.get("published_date"),
                   "detectedAt": self.last_run[key]} for r in new]
        self.events = (events + self.events)[:MAX_EVENTS]
        return events

    def as_json(self) -> dict:
        return {
            "enabled": MINUTES > 0 and briefing.tavily_key() is not None and not config.offline(),
            "cadenceMinutes": MINUTES, "maxAgeHours": max_age_hours(MINUTES),
            "monitors": [{**{k: m[k] for k in ("key", "name", "query")}, "lastRun": self.last_run.get(m["key"]),
                          "baseline": len(self.snapshots.get(m["key"], ())), "error": self.errors.get(m["key"])}
                         for m in MONITORS],
            "events": self.events,
        }


STORE = MonitorStore()


async def run_once(store: MonitorStore = STORE, client=None) -> list[dict]:
    key = briefing.tavily_key()
    if not key:
        return []
    if client is None:
        from tavily import AsyncTavilyClient

        client = AsyncTavilyClient(api_key=key)
    found: list[dict] = []
    for m in MONITORS:
        try:
            body = await client.search(m["query"], topic="news", max_results=8, search_depth="basic",
                                       max_age_hours=max_age_hours(MINUTES))
        except Exception as exc:  # noqa: BLE001 - a refused run (e.g. 434) keeps the snapshot as it was
            store.errors[m["key"]] = type(exc).__name__
            continue
        store.errors.pop(m["key"], None)
        found += store.apply(m["key"], m["name"], body.get("results", []))
    if found:
        log.info("monitor: %d new pages: %s", len(found), json.dumps([e["title"] for e in found])[:300])
    return found


async def run_forever(store: MonitorStore = STORE) -> None:
    while True:
        try:
            await run_once(store)
        except Exception:  # noqa: BLE001 - keep the loop alive
            log.exception("monitor run failed")
        await asyncio.sleep(MINUTES * 60)


def start() -> asyncio.Task | None:
    if MINUTES <= 0 or config.offline() or not briefing.tavily_key():
        return None
    return asyncio.create_task(run_forever())


async def stop(task: asyncio.Task | None) -> None:
    if task:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
