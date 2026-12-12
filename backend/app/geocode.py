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
    """(lat, lng) for an address or place name in the Seattle area, or None.

    Uses the shared geocoder (app.ai.geocode): Photon first, then OpenStreetMap Nominatim, because the public Photon
    server refuses connections from some cloud hosts (Render), which left every list row off the map."""
    from . import ai

    point = await ai.geocode(query, client)
    if point and _inside(point[1], point[0]):
        return point
    return None


async def geocode_rows(rows: list[dict]) -> None:
    """Add lat/lng to each row that states an address (in place). Never raises."""
    if config.offline():
        return
    sem = asyncio.Semaphore(3)  # be polite to the public Photon server
    async with httpx.AsyncClient(timeout=10, headers={"User-Agent": config.USER_AGENT}) as client:
        async def one(row: dict):
            async with sem:
                point = None
                if row.get("address"):
                    point = await geocode(client, row["address"]) or await geocode(client, f"{row['name']} {row['address']}")
                if not point and row.get("name"):
                    point = await geocode(client, row["name"])
            if point:
                row["lat"], row["lng"] = point

        await asyncio.gather(*(one(r) for r in rows))
