"""Addresses to coordinates with Photon (OpenStreetMap), for places found on the web (List rows).

Geocoding is not web search, so it stays with Photon: Tavily finds and reads the pages, Photon puts the
addresses they state on the map. Results are limited to the King County area and cached.
"""

from __future__ import annotations

import asyncio
import logging

import httpx

from . import config

log = logging.getLogger("weatherproof.geocode")

KING_COUNTY_BBOX = (-122.55, 47.08, -121.06, 47.79)   # west, south, east, north
_cache: dict[str, tuple[float, float] | None] = {}


def _inside(lng: float, lat: float) -> bool:
    w, s, e, n = KING_COUNTY_BBOX
    return w <= lng <= e and s <= lat <= n


async def geocode(client: httpx.AsyncClient, query: str) -> tuple[float, float] | None:
    """(lat, lng) for an address or place name in the Seattle area, or None."""
    key = query.strip().lower()
    if not key:
        return None
    if key in _cache:
        return _cache[key]
    q = query if "wa" in key or "seattle" in key else f"{query}, Seattle, WA"
    try:
        r = await client.get(f"{config.PHOTON_URL}/api", params={
            "q": q, "limit": 1, "lat": 47.61, "lon": -122.33, "bbox": ",".join(map(str, KING_COUNTY_BBOX))})
        r.raise_for_status()
        feats = r.json().get("features") or []
    except (httpx.HTTPError, ValueError) as exc:
        log.info("geocode failed for %r: %s", query, exc)
        return None  # not cached: try again next time
    point = None
    if feats:
        lng, lat = feats[0]["geometry"]["coordinates"][:2]
        point = (round(lat, 6), round(lng, 6)) if _inside(lng, lat) else None
    _cache[key] = point
    return point


async def geocode_rows(rows: list[dict]) -> None:
    """Add lat/lng to each row that states an address (in place). Never raises."""
    if config.offline():
        return
    sem = asyncio.Semaphore(3)  # be polite to the public Photon server
    async with httpx.AsyncClient(timeout=10, headers={"User-Agent": "Weatherproof/0.1"}) as client:
        async def one(row: dict):
            if not row.get("address"):
                return
            async with sem:
                point = await geocode(client, row["address"]) or await geocode(client, f"{row['name']} {row['address']}")
            if point:
                row["lat"], row["lng"] = point

        await asyncio.gather(*(one(r) for r in rows))
