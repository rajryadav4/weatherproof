"""Turn a real event (an official alert or a Seattle Fire 911 call) into a simulator scenario hint.

The live stream (events.py) carries the hint; the app adds the user's own location as the origin (the server never
learns it) and opens the simulator with the scenario, so the user sees the danger zone and their way to safety.

  at="point"  the event has a place: an earthquake epicenter, a 911 call. The simulator puts the event there.
  at="user"   an area-wide alert (wind, heat, smoke, flood, winter, tsunami...): the event is put where the user is,
              because the alert covers that spot.

Only hazards the simulator models get a hint. A 911 call gets one only for fire and hazardous-materials types.
"""

from __future__ import annotations

import re

from ..hazard_taxonomy import HAZARDS

# Magnitude range the simulator accepts (routers/simulate.py SIZE_LIMITS), and the slider range the page shows.
QUAKE_MIN, QUAKE_MAX = 4.0, 9.0

# Seattle Fire call types -> hazard. Medical and other calls get no simulation.
INCIDENT_RULES: tuple[tuple[str, str, float], ...] = (
    (r"haz ?mat|chemical|gas leak|natural gas|fuel spill|radiolog", "hazmat", 400),
    (r"brush|grass|bark|wildland|vegetation|greenbelt", "wildfire", 300),
    (r"fire in (a )?(building|single family|multi|commercial|high rise)|building fire|working fire|"
     r"\d+(st|nd|rd|th)? alarm", "other", 300),
)


def incident_hazard(call_type: str | None) -> tuple[str, float] | None:
    """('hazmat', 400) for a hazmat call; None for calls the simulator should not model (e.g. aid responses)."""
    text = (call_type or "").lower()
    for pattern, hazard, size in INCIDENT_RULES:
        if re.search(pattern, text):
            return hazard, size
    return None


def for_alert(alert: dict) -> dict | None:
    """The scenario hint for an open alert, or None."""
    hazard = alert.get("hazard")
    if hazard not in HAZARDS or hazard == "crime":
        return None
    if hazard == "earthquake":
        point, mag = alert.get("point"), alert.get("magnitude")
        if not point or mag is None:
            return None
        return {"hazard": "earthquake", "at": "point", "lat": round(point[1], 5), "lng": round(point[0], 5),
                "size": round(min(QUAKE_MAX, max(QUAKE_MIN, float(mag))), 1), "realSize": mag}
    return {"hazard": hazard, "at": "user"}


def for_incident(call: dict) -> dict | None:
    found = incident_hazard(call.get("call_type"))
    if not found or call.get("lat") is None:
        return None
    hazard, size = found
    return {"hazard": hazard, "at": "point", "lat": round(call["lat"], 5), "lng": round(call["lng"], 5), "size": size}
