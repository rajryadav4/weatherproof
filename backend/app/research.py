"""Tavily Research: a deep, cited preparedness report for where you are.

Uses Tavily's research endpoint (research() + get_research()), with the prompting practices from the Tavily
research guide: a clear goal, the place and time limits, what we already know (the active official alerts and
this point's hazard exposure, so the research does not repeat them), and the output we want. `mini` is the
default for these well-scoped questions; `pro` (multi-agent) is offered for the deep version.

Tasks run on Tavily's side. The app starts one, then polls GET /api/research/{id}. A finished report for the same
topic and area is reused for six hours.
"""

from __future__ import annotations

import time
from typing import Literal

from . import tavily_client

CACHE_SECONDS = 6 * 3600

Topic = Literal["earthquake", "heat", "smoke", "outage", "flood", "winter_storm"]

TOPICS: dict[str, dict] = {
    "earthquake": {"label": "Earthquake readiness",
                   "goal": "how ready this part of Seattle is for a major earthquake (Cascadia subduction or Seattle "
                           "Fault): liquefaction and landslide risk, unreinforced masonry buildings, bridges and "
                           "routes likely to close, and what households should prepare"},
    "heat": {"label": "Extreme heat plan",
             "goal": "how to get through an extreme heat event here: who is most at risk, how the City and King "
                     "County open cooling centers and announce them, transit and library options, and warning signs "
                     "of heat illness"},
    "smoke": {"label": "Wildfire smoke plan",
              "goal": "how to prepare for wildfire smoke here: how AQI forecasts are issued and where to check them, "
                      "clean-air centers, choosing and using air purifiers and masks, and protecting kids, older "
                      "people and people with asthma"},
    "outage": {"label": "Power outage plan",
               "goal": "how to prepare for a multi-day power outage here: Seattle City Light and Puget Sound Energy "
                       "outage reporting and restoration priorities, medical equipment users, food and water safety, "
                       "carbon monoxide risks and charging options"},
    "flood": {"label": "Flood and landslide risk",
              "goal": "flood and landslide risk here in heavy rain or atmospheric rivers: which areas flood, how "
                      "landslide warnings work, road closures that usually follow, and what to do before and during"},
    "winter_storm": {"label": "Snow and ice storm plan",
                     "goal": "how to prepare for a snow or ice storm here: which roads SDOT treats first, transit "
                             "snow routes, warming centers, burst pipes and staying safe during outages"},
}

_tasks: dict[tuple, tuple[float, str]] = {}   # (topic, area) -> (started, request_id)
_done: dict[str, dict] = {}                   # request_id -> finished result


def prompt(topic: str, lat: float, lng: float, known: list[str], area: str = "") -> str:
    place = f"{area} in Seattle, Washington" if area else "Seattle, Washington"
    facts = "\n".join(f"- {k}" for k in known) or "- No active official alerts right now."
    return (
        f"Research {TOPICS[topic]['goal']}. The person lives near {lat:.3f}, {lng:.3f} ({place}).\n"
        f"Use current official sources first: City of Seattle, King County, Washington State agencies, the National "
        f"Weather Service, USGS, utilities and the Red Cross. Prefer guidance from the last two years.\n"
        f"What we already know (do not repeat it, build on it):\n{facts}\n"
        f"Write a short, practical report in plain words with these sections: The risk here, Before it happens, "
        f"During it, Where to get help (with phone numbers and links when the sources give them), and Sources. "
        f"Cite every claim."
    )


async def start(topic: str, lat: float, lng: float, known: list[str], depth: Literal["mini", "pro"] = "mini",
                area: str = "") -> dict:
    key = (topic, depth, round(lat, 2), round(lng, 2))
    hit = _tasks.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return {"requestId": hit[1], "topic": topic, "label": TOPICS[topic]["label"], "reused": True}
    client = tavily_client.client()
    body = await client.research(input=prompt(topic, lat, lng, known, area), model=depth, citation_format="numbered")
    request_id = body["request_id"]
    _tasks[key] = (time.monotonic(), request_id)
    return {"requestId": request_id, "topic": topic, "label": TOPICS[topic]["label"], "reused": False}


async def get(request_id: str) -> dict:
    if request_id in _done:
        return _done[request_id]
    body = await tavily_client.client().get_research(request_id)
    status = body.get("status", "pending")
    result = {"requestId": request_id, "status": status}
    if status == "completed":
        content = body.get("content")
        result |= {"content": content if isinstance(content, str) else str(content),
                   "sources": [{"title": s.get("title") or s.get("url"), "url": s.get("url")}
                               for s in body.get("sources", []) if s.get("url")],
                   "responseTime": body.get("response_time")}
        _done[request_id] = result
    elif status == "failed":
        result["error"] = body.get("error") or "The research task failed."
    return result
