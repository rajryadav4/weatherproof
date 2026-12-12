"""One place to get a Tavily client, shared by Search, Monitor, List, Entity and Research.

Keys: TAVILY_API_KEY, or the key `tvly login --api-key` saved in ~/.tavily/config.json.
Optional: TAVILY_PROJECT, so Tavily usage from this app is tracked under one project.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import config


class TavilyOff(RuntimeError):
    """Tavily cannot be used right now (offline mode or no key). The message says why, in plain words."""


def tavily_key() -> str | None:
    """TAVILY_API_KEY, else the key `tvly login --api-key` saved in ~/.tavily/config.json."""
    key = os.environ.get("TAVILY_API_KEY")
    if key:
        return key
    path = Path.home() / ".tavily" / "config.json"
    try:
        return _find_key(json.loads(path.read_text()))
    except (OSError, ValueError):
        return None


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


def off_reason() -> str | None:
    """None when Tavily can be used, else why not."""
    if config.offline():
        return "Tavily is off (offline mode)."
    if not tavily_key():
        return "Tavily is off: set TAVILY_API_KEY."
    return None


def client():
    """An AsyncTavilyClient, or TavilyOff."""
    reason = off_reason()
    if reason:
        raise TavilyOff(reason)
    from tavily import AsyncTavilyClient

    return AsyncTavilyClient(api_key=tavily_key(), project_id=os.environ.get("TAVILY_PROJECT") or None)


def domain(url: str) -> str:
    from urllib.parse import urlsplit

    host = (urlsplit(url).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def max_age_hours(cadence_minutes: float) -> int:
    """tavily-monitor: max_age_hours is the cadence in hours; 0 under an hour, 720 over 30 days."""
    if cadence_minutes < 60:
        return 0
    return min(720, int(cadence_minutes // 60))
