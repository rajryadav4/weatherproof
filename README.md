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
| **App** | https://rajryadav4.github.io/weatherproof/ |
| **API docs** | https://weatherproof-api.onrender.com/docs |
| **Code** | https://github.com/rajryadav4/weatherproof |

> The API runs on Render's free plan and sleeps when idle: the first visit after a quiet spell takes about a minute.

---

## What it does

| Tab | What you get |
|---|---|
| **Now** | A live briefing for where you are, in five sections (storms and heat, wildfire and smoke, outages, road closures, where to get help). Every point links its source. Below it, **On the map now**: outages, closures and storm damage from today's news, pinned on the map. |
| **Ask** | Type or talk. Claude answers with live tools (official alerts, the hazard outlook, safe places, Tavily web search and page reading) and can hand you turn-by-turn directions to a safe place. **Deep dive** switches to a cited Tavily Research report. Answers can be read aloud. |
| **Alerts** | Official alerts that cover your location (NWS, USGS, FEMA, Seattle Fire 911), the 72-hour hazard outlook, block-level exposure, and **Watching the web**: new outage, closure, smoke and warning reports found by Tavily Monitor. |
| **Safe** | Nearest safe places for each hazard with **Navigate**, **Open help centers** (cooling and warming centers and shelters the web says are open now), and your **Safety list** of loved ones. |
| **Plan** | A household emergency plan written by Claude for your family: children, older adults, mobility and medical needs, pets, your home. Meeting point from real safe places. Send it to your safety list. |
| **Tavily** | Every Tavily capability in one place: the crawler's official sources and freshest pages, web monitors and what changed, current lists (help centers, road closures), entity profiles, rumor check and deep research reports by topic. |
| **Sim** | A disaster simulator: drop an earthquake, tsunami, flood, wildfire, chemical leak or storm on the map and watch Weatherproof route you out of the danger zone. |

And everywhere:

- **Survival mode.** When a severe official alert covers you, the app switches to a map-first screen: what to do now, the
  nearest suitable safe place, a walking route, spoken turn-by-turn directions, and **Tell my people**, a ready text to
  everyone on your safety list with the alert and your location.
- **Navigation.** Turn-by-turn walking directions to any safe place, help center or meeting point, with a big next-turn
  card and voice ("In 140 m, turn right").
- **Calamity notifications.** A phone or desktop notification when a new official alert covers your location or the web
  monitors find something new (while the app is open, including in a background tab).
- **Six languages.** Briefings, Ask, help centers, plans and voice in English, Español, 中文, Tiếng Việt, Soomaali and
  Tagalog, Seattle's most-spoken languages.
- **An event near you starts its simulation.** When a live alert covers you (earthquake, flood, storm, smoke, heat...)
  or a fire or hazmat 911 call is near you, the app notifies you and shows "Happening near you" with a 10-second
  countdown, then opens the simulator with that event (`simulator.html#h=...&live=1`): the real epicenter or call
  location and size, you as the starting point, the danger zone and your safest way out. "Not now" stops it; auto-start
  can be turned off under Alerts → Notifications, where "Test an event near me" runs a pretend hurricane through the
  same path (marked TEST). `POST /api/stream/test-event` pushes a TEST hurricane (`{"category": 1-5}`, the default) or
  earthquake (`{"hazard": "earthquake", "magnitude": 7.1}`) to every open app from this machine (or anywhere with
  `LIVE_TEST_EVENTS=1`).
- **Where the Tavily features live.** **Now** shows the live Tavily updates (live feed, what changed by Monitor, official
  pages kept current by Crawl) under the briefing. **Ask Tavily** holds every question to the web in one conversation:
  Ask, Check a rumor, Who runs it? (Entity), Lists and Deep research. **Alerts** holds notifications. The backend attaches the scenario hint (`app/simulation/from_event.py`).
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
| Ask | Tool runner: Claude decides which tools to call (alerts, outlook, safe places, web search, read page, navigate) | **Search** + **Extract** |
| Deep dive | | **Research** (multi-step, cited report) |
| Watching the web | | **Monitor**: search monitors (a new URL is a change, `max_age_hours` = cadence) and page monitors (a changed page quotes its new lines), plus the crawler's new official posts |
| Official pages | | **Crawl** / **Map**: City alerts, City Light, SDOT, WSDOT, smoke and public health pages kept current, each on its own cadence |
| Profiles, rumor check | Structured output with a source per field / per piece of evidence | **Entity** (identify first, then fill fields from the entity's own pages) and **Search** + **Extract** for rumor checks |
| Open help centers | Structured output: one row per place (name, kind, address, hours, source) | **List** pattern: a fixed inclusion rule and columns, 6 search angles, rows merged by identity, a cap of 15 |
| Household plan | Structured output, tailored to the household, using real nearby safe places | |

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
cd backend && ../.venv/bin/python -m pytest -q     # 300+ tests; Claude, Tavily and the network are faked
cd frontend && npm test
```

## API (main routes)

| Route | What it returns |
|---|---|
| `POST /api/briefing` | The live, cited briefing (`lat`, `lng`, `lang`) |
| `POST /api/assistant` | Ask Weatherproof (`message`, `history`, `lat`, `lng`, `lang`) |
| `GET /api/news-pins` | News incidents as map pins with sources |
| `GET /api/help-centers` | Open cooling and warming centers and shelters |
| `POST /api/plan` | A household emergency plan |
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
