# Weatherproof

**Live, cited help for Seattle when the weather turns or disaster strikes: storms and heat, wildfire smoke, power
outages, road closures, earthquakes and floods, and where to get help.**

Built for the **Claude × Tavily Build Day (Seattle)**, track 3: **Ready for Anything**. Claude does the reasoning;
Tavily brings the live web.

<p align="center">
  <img src="docs/qr.png" alt="QR code to open Weatherproof" width="220" /><br/>
  <b>Scan to open Weatherproof</b>
</p>

| | |
|---|---|
| **Demo video** | https://youtu.be/Jx41N6jC2LE |
| **App** | https://rajryadav4.github.io/weatherproof/ |
| **API docs** | https://weatherproof-api.onrender.com/docs |
| **Code** | https://github.com/rajryadav4/weatherproof |

> The API runs on Render's free plan and sleeps when idle: the first visit after a quiet spell takes about a minute.

**In 30 seconds:** when a storm, outage or earthquake hits Seattle, the information is scattered across a dozen agency
sites, and none of it is about your street. Claude reads official alerts and the hazard maps at your exact address;
Tavily searches the web for what agencies don't publish (outages, road closures, open cooling centers). When disaster
hits, one tap walks you to the nearest safe place, turn by turn, out loud, and texts your family where you are. In six
languages.

---

## What it does

| Tab | What you get |
|---|---|
| **Ask Tavily** (home) | **Live updates from the web** at the top (what Tavily just found on official pages and in the news), then one conversation for every question: Ask, Check a rumor, Who runs it? (Entity), Lists and Deep research. Type or talk; answers can be read aloud. Claude checks the official datasets first (alerts, outlook, the hazard maps at your spot, the web monitor), then searches and reads the web, cites every source, and can hand you turn-by-turn directions to a safe place. The logo always comes back here. |
| **Now** | A one-glance briefing for where you are: a status card (All clear, Stay alert, Act now), then collapsible cards for storms and heat, wildfire and smoke, outages, road closures and where to get help. Each card shows one line (amber = something to know, green = quiet) and opens for the details and sources. **On the map now** pins outages, closures and storm damage from today's news. |
| **Alerts** | Official alerts that cover your location (NWS, USGS, FEMA, Seattle Fire 911), the 72-hour hazard outlook, block-level exposure, **Watching the web** (new reports found by Tavily Monitor), notifications and **Test an event near me**. |
| **Safe** | Nearest safe places for each hazard with **Navigate**, **Open help centers** (cooling and warming centers and shelters the web says are open now), and your **Safety list** of loved ones. |
| **Plan** | Saved households. Pin your home on the map or **Detect my location**; Weatherproof measures that exact spot (official hazard zones covering it, exposure scores, elevation, alerts, outlook), researches the neighborhood with Tavily, and Claude ranks the probable threats with evidence and writes your plan: meeting point, evacuation, go-bag, tailored to children, older adults, mobility and medical needs, pets and your home. Send it to your safety list. |
| **Sim** | A disaster simulator inside the app: six ready-made scenarios or your own (earthquake, tsunami, flood, wildfire, chemical leak, storm, heat, smoke, volcano). The danger zone and the safest way out are drawn on the main map, with **Navigate there**. |

And everywhere:

- **An event near you gets you to safety.** When a live alert covers you, or a fire or hazmat 911 call is near you, the app
  notifies you and shows what happened and the nearest safe place for that hazard (name, distance, walk time). Nothing
  starts on its own: **Take me to safety**, or a tap on the notification, draws the event's danger zone on the map and
  starts survival guidance to that place. **Test an event near me** (Alerts) and `POST /api/stream/test-event` (a TEST
  hurricane by default, or `{"hazard": "earthquake", "magnitude": 7.1}`, to every open app; on Render too with
  `LIVE_TEST_EVENTS=1`) run the same path. A TEST event finds where you are with GPS and is moved to about there (snapped to ~1 km,
  so your exact position never goes to the server), whatever place it was sent with; without GPS it uses the spot you set, or Pike Place. Real events are never moved. The backend attaches
  each event's scenario hint (`app/simulation/from_event.py`).
- **Survival mode.** When a severe official alert covers you, the app switches to a map-first screen: what to do now, the
  nearest suitable safe place, a walking route, spoken turn-by-turn directions, Call 911, and **Tell my people**, a ready
  text to everyone on your safety list with the alert and your location.
- **Navigation that follows you.** Every Navigate button gets a fresh GPS fix and plans from where you really are (no
  silent demo start; without GPS it asks you to set your spot). It re-plans when you are more than 40 m from the start,
  and re-routes by itself after 8 seconds off the route. A big next-turn card and a voice read each turn. If a reported
  road closure lies on the route, it offers **Detour around it** (Valhalla, with the closure excluded).
- **Map layers.** Base map or satellite, light or dark, and switches for **Live web finds** (help centers, road closures,
  outages and storm reports Tavily found, with source links), **Unsafe areas** (every official flood, tsunami, landslide,
  liquefaction and lahar zone in view), **Alert areas** and **Safe places**.
- **Suggestions near you.** A road closure within 1.5 km, or an outage, storm or smoke report within 2.5 km, brings a
  heads-up with the nearest help center and a Navigate button.
- **Calamity notifications.** A phone or desktop notification when a new official alert covers your location or the web
  monitors find something new (while the app is open, including in a background tab).
- **Six languages.** Briefings, Ask, help centers, plans and voice in English, Español, 中文, Tiếng Việt, Soomaali and
  Tagalog, Seattle's most-spoken languages (picker at the top right).
- **Your position stays on your device in event simulations.** The simulator link carries no position (only `p=1` and
  a one-time key; the app keeps the position in this browser, `lib/simOrigin.ts`). The server gets only the event
  (`POST /api/simulate/zones`, which refuses an `origin` field) and returns the zones, the guidance for each status and
  the safe places around the event; the browser decides your status, the place to go and the route
  (`simulator/private.ts`, same rules as `POST /api/simulate`). Only the public routing service sees the route's end
  points. Area alerts (wind, heat, smoke) are simulated around you, snapped to about 1 km.

---

## How Claude and Tavily work together

**Claude:** `claude-opus-5-5` (Claude Opus 5.5) through the official Anthropic Python SDK, with server-side refusal
fallback.

| Feature | Claude | Tavily |
|---|---|---|
| Now briefing | Structured output: status, headline, five cited sections. A citation checker drops any source Claude was not given. | **Search** (focused topic searches, official domains preferred) + **Extract** (reads the top official page per topic), plus **Crawl** pages, **Monitor** changes and the **List** of help centers |
| News-to-map pins | Structured output: each incident, its kind and the place it names. Places are geocoded with OpenStreetMap (Photon, then Nominatim). | **Search** (5 news angles) |
| Ask Tavily | Tool runner: Claude decides which tools to call: official alerts, hazard outlook, the hazard maps at a location, the web monitor, safe places, web search, read page, navigate. Official data first, the web second. | **Search** + **Extract**, **Monitor** |
| Deep dive | | **Research** (multi-step, cited report) |
| Watching the web | | **Monitor**: search monitors (a new URL is a change, `max_age_hours` = cadence) and page monitors (a changed page quotes its new lines), plus the crawler's new official posts |
| Official pages | | **Crawl** / **Map**: City alerts, City Light, SDOT, WSDOT, smoke and public health pages kept current, each on its own cadence |
| Profiles, rumor check | Structured output with a source per field / per piece of evidence | **Entity** (identify first, then fill fields from the entity's own pages) and **Search** + **Extract** for rumor checks |
| Open help centers | Structured output: one row per place (name, kind, address, hours, source) | **List** pattern: a fixed inclusion rule and columns, 6 search angles, rows merged by identity, a cap of 15 |
| Household plan | Structured output for one pinned home: threats ranked with the official facts or web sources they rest on, meeting point, evacuation, go-bag | **Search** (the neighborhood's flooding, ground, outage and preparedness history) |
| Live web finds on the map | | **List** (help centers, road closures) + **Search** news pins, geocoded (Photon, then Nominatim) |

Tavily capabilities in use: **Search, Extract, Crawl, Map, Monitor, List, Entity and Research.** See `docs/tavily-audit.md` for where each is used and why.

---

## Data

**Live official feeds** (refreshed in the background while the server is awake)

| Source | Refresh |
|---|---|
| USGS earthquakes | every 1 min |
| National Weather Service alerts | every 2 min |
| Seattle Fire real-time 911 dispatches | every 5 min |
| tsunami.gov | every 5 min |
| NWS forecasts, USGS outlook | every 10-15 min |
| NASA EONET, GDACS (UN / EC), NOAA SPC storms, NOAA rivers (NWPS) | every 30 min |
| NOAA WPC excessive rainfall, Open-Meteo weather and air quality | hourly |
| FEMA IPAWS alert archive | hourly (FEMA publishes it with a delay) |

**Maps and places:** 349 safe places (City of Seattle emergency hubs, police precincts, OpenStreetMap shelters, hospitals,
community centers, high ground); 2,815 official hazard-zone polygons (FEMA flood zones, Seattle landslide and
liquefaction areas, Washington DNR tsunami inundation, USGS Mount Rainier lahar); AWS terrain elevation; OpenStreetMap
base map (OpenFreeMap); walking routes from OSRM and Valhalla (FOSSGIS).

**Web:** Tavily (news, city and county pages). **AI:** Claude Opus 5.5.

### How Weatherproof decides you are in the zone

Weatherproof does not forecast disasters itself; it checks your location against official data.

1. **Official alerts:** NWS and FEMA alerts carry a polygon or forecast-zone shape; the app tests whether your point is
   inside it. Earthquakes use the USGS epicenter and a radius from the magnitude. Survival mode turns on only for an
   alert that is Severe or Extreme, Immediate or Expected, and an actual (not test) message.
2. **Outlook:** forecasts from NOAA, NWS, USGS, NASA and GDACS for the next 72 hours within 25 km of you.
3. **Exposure:** every ~220 m block has a 0-100 score for tsunami, flood, earthquake and volcano from official hazard maps
   and elevation. It says how exposed a place is, not that something is happening.
4. **Simulator:** explainable rules of thumb (shaking radius from magnitude, flooding by elevation, plume by wind),
   always labeled as a simulation.

---

## Run it locally

You need Python 3.12 and Node 20+.

```bash
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements.txt
cp .env.example .env        # add ANTHROPIC_API_KEY and TAVILY_API_KEY
.venv/bin/uvicorn --app-dir backend app.main:app --port 8000
```

In another terminal:

```bash
cd frontend && npm install && npm run dev
```

Open http://localhost:5173. Long-press or right-click the map to set your location.

## Deploy

- **Backend:** Render blueprint in `render.yaml` (New → Blueprint). Add `ANTHROPIC_API_KEY` and `TAVILY_API_KEY` in Render.
  Optional: `MONITOR_MINUTES` (default 30, `0` turns web monitoring off), `RESEARCH_MODEL` (`mini`, `pro` or `auto`).
- **Frontend:** GitHub Pages workflow in `.github/workflows/pages.yml`. The repository variable `VITE_API_BASE` points it
  at the API.

## Tests

```bash
cd backend && ../.venv/bin/python -m pytest -q     # 360+ tests; Claude, Tavily and the network are faked
cd frontend && npm test                             # 89 tests, including test events following your GPS
```

## API (main routes)

| Route | What it returns |
|---|---|
| `POST /api/briefing` | The live, cited briefing (`lat`, `lng`, `lang`) |
| `POST /api/assistant` | Ask Weatherproof (`message`, `history`, `lat`, `lng`, `lang`) |
| `GET /api/news-pins` | News incidents as map pins with sources |
| `GET /api/help-centers` | Open cooling and warming centers and shelters |
| `POST /api/plan` | A household plan for a pinned home (`lat`, `lng` required): measured risks, ranked threats, meeting point |
| `GET /api/web-finds` | Everything Tavily found that belongs on the map: help centers, closures, outages, storm reports |
| `POST /api/route/avoid` | A walking route around road closures (`from`, `to`, `avoid`) |
| `GET /api/languages` | The six answer languages |
| `POST /api/research`, `GET /api/research/{id}` | Tavily Research reports: a free-form `question` (Ask's Deep dive) or a `topic` with `lat`, `lng` |
| `GET /api/research/topics` | Preparedness research topics |
| `GET /api/monitor`, `POST /api/monitor/run` | Web monitors and what changed |
| `GET /api/tavily/status` | Which Tavily capabilities are on and how they feed each other |
| `GET /api/crawl`, `POST /api/crawl/run` | Crawled official sources and their freshest pages |
| `GET /api/lists/{help-centers\|road-closures}`, `GET /api/help-centers/live` | Current lists, and help centers with coordinates |
| `POST /api/entity`, `POST /api/rumor-check` | Entity profiles and rumor checks |
| `GET /api/stream` | Live updates (alerts, 911, crawl, monitor and list changes) over SSE |
| `POST /api/alerts/active` | Official alerts covering a point |
| `POST /api/outlook`, `GET /api/hazard-grid`, `POST /api/safe-areas` | Outlook, exposure and safer areas |
| `POST /api/safe-places/nearest` | Nearest suitable safe places |
| `POST /api/simulate` | Disaster simulation with a route to safety |

Full interactive docs: https://weatherproof-api.onrender.com/docs

## Privacy and limits

- Your location, safety list and plan stay in your browser. The location is sent, rounded, only to this app's server to
  answer your request. Texts to your safety list open in your own messaging app; you press Send.
- Weatherproof is a decision aid. It does not replace 911 or official emergency alerts. News and web results can be late
  or wrong, so every point shows where it came from.
- Notifications work while the app is open. The free server sleeps when idle, which pauses background feeds and web
  monitoring until the next visit.

## Credits

Map data © OpenStreetMap contributors; alerts and forecasts from NWS, USGS, FEMA, NOAA, NASA, GDACS and the City of Seattle; web search by Tavily;
reasoning by Claude.
