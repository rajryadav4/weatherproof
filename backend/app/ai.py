"""Shared helpers: one structured Claude call, languages, Photon geocoding, and Tavily searches with sources."""

from __future__ import annotations

import asyncio
import os
import time
from typing import TypeVar

import httpx
from pydantic import BaseModel

from . import config

MODEL = os.environ.get("BRIEFING_MODEL", "claude-opus-5-5")

# Seattle's most-spoken languages after English (City of Seattle language access list), plus English.
LANGUAGES = {
    "en": {"name": "English", "speech": "en-US"},
    "es": {"name": "Spanish", "speech": "es-US"},
    "zh": {"name": "Chinese (Simplified)", "speech": "zh-CN"},
    "vi": {"name": "Vietnamese", "speech": "vi-VN"},
    "so": {"name": "Somali", "speech": "so-SO"},
    "tl": {"name": "Tagalog", "speech": "fil-PH"},
}


def language_rule(lang: str | None) -> str:
    """A line for the system prompt. English adds nothing."""
    if not lang or lang == "en" or lang not in LANGUAGES:
        return ""
    return (f"\n\nWrite every sentence for the person in {LANGUAGES[lang]['name']}. Keep place names, street names, "
            "phone numbers and agency names as they are.")


class AIUnavailable(RuntimeError):
    pass


M = TypeVar("M", bound=BaseModel)


def parse(system: str, prompt: str, schema: type[M], effort: str = "medium", max_tokens: int = 16000) -> M:
    """One Claude call with structured output (validated against `schema`)."""
    import anthropic

    if config.offline():
        raise AIUnavailable("Claude is off in offline mode.")
    try:
        response = anthropic.Anthropic().beta.messages.parse(
            model=MODEL, max_tokens=max_tokens, betas=["server-side-fallback-2026-07-01"], fallbacks="default",
            output_config={"effort": effort}, system=system, messages=[{"role": "user", "content": prompt}],
            output_format=schema,
        )
    except TypeError as exc:
        raise AIUnavailable("No Claude credentials: set ANTHROPIC_API_KEY.") from exc
    except anthropic.AuthenticationError as exc:
        raise AIUnavailable("Claude credentials are missing or invalid.") from exc
    except anthropic.RateLimitError as exc:
        raise AIUnavailable("Claude is busy right now; try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        raise AIUnavailable(f"Claude API error {exc.status_code}.") from exc
    except anthropic.APIConnectionError as exc:
        raise AIUnavailable("Could not reach the Claude API.") from exc
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise AIUnavailable("Claude could not complete this.")
    return response.parsed_output


async def search_many(queries: list[dict], max_results: int = 5) -> list[dict]:
    """Tavily searches in parallel -> [{angle, title, url, content, published}], de-duplicated by URL."""
    from . import briefing

    key = briefing.tavily_key()
    if config.offline() or not key:
        raise AIUnavailable("Tavily is not configured: set TAVILY_API_KEY.")
    from tavily import AsyncTavilyClient

    client = AsyncTavilyClient(api_key=key)

    async def one(q: dict) -> list[dict]:
        try:
            body = await client.search(q["query"], topic=q.get("topic", "general"), time_range=q.get("time_range"),
                                       max_results=max_results, search_depth="basic")
        except Exception:  # noqa: BLE001 - one failed angle should not sink the rest
            return []
        return [{"angle": q.get("angle", ""), "title": r.get("title") or "", "url": r["url"],
                 "content": (r.get("content") or "")[:900], "published": r.get("published_date")}
                for r in body.get("results", []) if r.get("url")]

    seen, out = set(), []
    for batch in await asyncio.gather(*(one(q) for q in queries)):
        for r in batch:
            if r["url"] not in seen:
                seen.add(r["url"])
                out.append(r)
    return out


def numbered(sources: list[dict]) -> str:
    return "\n\n".join(f"[{i + 1}] {s['title']} ({s.get('published') or 'no date'})\n{s['url']}\n{s['content']}"
                       for i, s in enumerate(sources))


# ---- geocoding (Photon, OpenStreetMap data; free, no key) --------------------------------

SEATTLE_BBOX = (-122.46, 47.48, -122.22, 47.74)  # west, south, east, north
REGION_BBOX = (-122.55, 47.30, -121.90, 47.85)   # Seattle plus nearby King County
_geo_cache: dict[str, tuple[float, tuple[float, float] | None]] = {}


GEO_STATS = {"photon_fail": 0, "nominatim_fail": 0, "last_error": None}
_nominatim_lock = asyncio.Lock()
NOMINATIM_URL = os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org")


def _in_region(lat: float, lng: float) -> bool:
    w, s, e, n = REGION_BBOX
    return w <= lng <= e and s <= lat <= n


async def _photon(client: httpx.AsyncClient, q: str) -> tuple[float, float] | None:
    r = await client.get(f"{config.PHOTON_URL}/api", params={
        "q": q, "lat": 47.61, "lon": -122.33, "limit": 1, "bbox": ",".join(map(str, REGION_BBOX))})
    if r.status_code != 200:
        raise httpx.HTTPStatusError(f"photon {r.status_code}", request=r.request, response=r)
    feats = r.json().get("features", [])
    if feats:
        lng, lat = feats[0]["geometry"]["coordinates"][:2]
        if _in_region(lat, lng):
            return round(lat, 6), round(lng, 6)
    return None


async def _nominatim(client: httpx.AsyncClient, q: str) -> tuple[float, float] | None:
    """OpenStreetMap Nominatim: at most one request a second (its usage policy)."""
    w, s, e, n = REGION_BBOX
    async with _nominatim_lock:
        r = await client.get(f"{NOMINATIM_URL}/search", params={
            "q": q, "format": "jsonv2", "limit": 1, "viewbox": f"{w},{n},{e},{s}", "bounded": 1})
        await asyncio.sleep(1.1)
    if r.status_code != 200:
        raise httpx.HTTPStatusError(f"nominatim {r.status_code}", request=r.request, response=r)
    rows = r.json()
    if rows:
        lat, lng = float(rows[0]["lat"]), float(rows[0]["lon"])
        if _in_region(lat, lng):
            return round(lat, 6), round(lng, 6)
    return None


async def geocode(query: str, client: httpx.AsyncClient | None = None) -> tuple[float, float] | None:
    """(lat, lng) of a Seattle-area place or address, or None. Photon first, Nominatim if Photon fails. Cached a day."""
    q = " ".join(query.split())
    if not q or config.offline():
        return None
    hit = _geo_cache.get(q.lower())
    if hit and time.monotonic() - hit[0] < 86_400:
        return hit[1]
    full = q if "seattle" in q.lower() or "wa" in q.lower().replace(",", " ").split() else f"{q}, Seattle, WA"
    own = client is None
    client = client or httpx.AsyncClient(timeout=10, headers={"User-Agent": config.USER_AGENT})
    point, failed = None, False
    try:
        try:
            point = await _photon(client, full)
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            GEO_STATS["photon_fail"] += 1
            GEO_STATS["last_error"] = str(exc)[:120]
            failed = True
        if point is None:
            try:
                point = await _nominatim(client, full)
                failed = False
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                GEO_STATS["nominatim_fail"] += 1
                GEO_STATS["last_error"] = str(exc)[:120]
    finally:
        if own:
            await client.aclose()
    if point or not failed:
        _geo_cache[q.lower()] = (time.monotonic(), point)
    return point
