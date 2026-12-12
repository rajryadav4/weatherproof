# Weatherproof

<p align="center">
  <a href="https://rajryadav4.github.io/weatherproof/"><img src="docs/qr.png" alt="QR code to open Weatherproof" width="220" /></a>
  &nbsp;&nbsp;&nbsp;
  <a href="https://youtu.be/Jx41N6jC2LE"><img src="https://img.youtube.com/vi/Jx41N6jC2LE/hqdefault.jpg" alt="Watch the Weatherproof demo video" width="390" /></a>
  <br/>
  <b>Scan to open the app on your phone</b> &nbsp;·&nbsp; <b>Click the picture to watch the demo (under 2 min)</b>
</p>

<p align="center">
  <a href="https://youtu.be/Jx41N6jC2LE"><img alt="Watch the demo" src="https://img.shields.io/badge/%E2%96%B6%20Watch%20the%20demo-YouTube-c4302b?style=for-the-badge"></a>
  <a href="https://rajryadav4.github.io/weatherproof/"><img alt="Open the app" src="https://img.shields.io/badge/Open%20the%20app-Live-1f5a46?style=for-the-badge"></a>
  <a href="https://weatherproof-api.onrender.com/docs"><img alt="API docs" src="https://img.shields.io/badge/API-docs-d99a1e?style=for-the-badge"></a>
  <a href="https://github.com/rajryadav4/weatherproof"><img alt="Source code" src="https://img.shields.io/badge/Code-GitHub-24292f?style=for-the-badge"></a>
</p>

| Link | Where |
|---|---|
| **Demo video** (under 2 min) | https://youtu.be/Jx41N6jC2LE |
| **Live app** | https://rajryadav4.github.io/weatherproof/ |
| **Disaster simulator** (standalone page) | https://rajryadav4.github.io/weatherproof/simulator.html |
| **API docs** (interactive) | https://weatherproof-api.onrender.com/docs |
| **API health check** (wakes the server) | https://weatherproof-api.onrender.com/api/health |
| **Source code** | https://github.com/rajryadav4/weatherproof |

**Live, cited help for Seattle when the weather turns or disaster strikes.** Storms and heat, wildfire smoke, power
outages, road closures, earthquakes and floods, and where to get help, checked against your exact street.

Built for the **Claude Community × Tavily Build Day, Seattle (December 12, 2026)**, Track 3: **Ready for Anything**.
Claude does the reasoning. Tavily brings the live web.

> The API runs on Render's free plan and sleeps when idle. The first visit after a quiet spell takes about a minute
> while it wakes up. The app shows a banner while it waits.

### The 30-second pitch

When a storm, outage or earthquake hits Seattle, the facts are spread across a dozen agency sites. None of them is
about your street. Weatherproof checks official alerts and hazard maps at your exact spot. Tavily finds what agencies
don't publish in a feed: outages, road closures, which cooling centers are open today. Claude Opus 5.5 reads it all and
tells you what matters, with a source for every point. When disaster hits, one tap walks you to the nearest safe place,
turn by turn, out loud, and texts your family where you are. In six languages.

---

## Contents

- [A story: Maria in Georgetown](#a-story-maria-in-georgetown)
- [What it does, tab by tab](#what-it-does-tab-by-tab)
- [Features that work everywhere](#features-that-work-everywhere)
- [How Claude powers it](#how-claude-powers-it)
- [How Tavily powers it](#how-tavily-powers-it)
- [Data sources](#data-sources)
- [How Weatherproof meets the hackathon](#how-weatherproof-meets-the-hackathon)
- [Architecture](#architecture)
- [Run it locally](#run-it-locally) · [Deploy](#deploy) · [Tests](#tests) · [API](#api-routes)
- [Privacy, guardrails and limits](#privacy-guardrails-and-limits) · [Credits](#credits)

---

## A story: Maria in Georgetown

Maria lives in Georgetown, next to the Duwamish River, with her two kids and her mother.

**Before anything happens.** She opens **Plan**, taps **Detect my location** and pins her home. Weatherproof measures
that exact spot. It finds her house inside two official hazard zones: a **liquefaction** area (the ground can turn soft
in a big quake) and a **lahar** zone (a Mount Rainier mudflow path). The terrain data puts her at **5.6 m above sea
level**. Tavily searches the neighborhood's history of flooding, ground problems and outages. Claude ranks the threats,
each one tied to the official fact or web source it rests on, and writes a plan for her household: a meeting point
**177 m away** on safer ground, how to leave, and a go-bag list that covers her mother's medicine. She sends the plan
to her safety list.

**When it happens.** An earthquake alert arrives (in the demo, a TEST event). Her phone shows what happened and the
nearest safe place for an earthquake, with the walk time. She taps **Take me to safety**. The map draws the danger zone
and starts a walking route. A big card shows the next turn and a voice reads it. A road on the way is reported closed,
so the app offers **Detour around it** and re-plans around the closure. She taps **Tell my people**: a ready text with the
alert and her location opens in her messaging app. She presses Send.

Every step uses real data. Nothing in that chain is a mock, except that the demo alert is marked TEST.

---

## What it does, tab by tab

The app is one map with a panel. On a phone the panel is a sheet you pull up; on a laptop it sits beside the map.

| Tab | In one line |
|---|---|
| **Ask Tavily** (home) | Live updates from the web, then one conversation for every question |
| **Now** | A one-glance briefing for where you are, with sources |
| **Alerts** | Official alerts that cover you, the 72-hour outlook, and what the web monitors found |
| **Safe** | Nearest safe places, help centers open today, your offline kit and your safety list |
| **Plan** | A household plan for one pinned home |
| **Sim** | A disaster simulator on the real map |

### Ask Tavily (home)

The logo always brings you back here.

- **Live updates from the web** sit at the top: what Tavily just found on official pages and in the news. They arrive
  over a live stream from the server, so a new item shows up within a second of the server seeing it.
- **One conversation, five modes,** kept on Weatherproof's subject by a topic guard (see
  [guardrails](#privacy-guardrails-and-limits)):

  | Mode | What it does | Tavily capability |
  |---|---|---|
  | **Ask** | Any question. Claude picks its own tools (see [How Claude powers it](#how-claude-powers-it)). | Search, Extract, Monitor |
  | **Check a rumor** | "Is the West Seattle Bridge closed?" A verdict of true or false needs an official source or two independent sites. Otherwise it says it can't confirm. | Search, Extract, Crawl |
  | **Who runs it?** | A profile of a shelter, utility, agency or hospital. It identifies the right one first, then fills each field from its own pages. | Entity |
  | **Lists** | Current tables of open help centers and road closures, merged and deduplicated. | List |
  | **Deep research** | A multi-step, cited report on a question you choose. | Research |

- **Type or talk.** Answers can be read aloud.
- **Answers can move you.** If you ask for a safe place, or Claude sees you are in danger, it can hand you a route with
  turn-by-turn walking directions.

### Now

A briefing for where you are, written by Claude from official alerts and fresh web pages.

- A **status card** at the top: **All clear**, **Stay alert** or **Act now**.
- Five **collapsible cards**, one per Track 3 problem: storms and heat, wildfire and smoke, outages, road closures, and
  where to get help. Each card shows one line when closed (amber = something to know, green = quiet) and opens for the
  details and the sources.
- **On the map now** pins outages, closures and storm damage from today's news, each linked to its article.

### Alerts

- **Official alerts that cover your location**: National Weather Service, USGS earthquakes, FEMA IPAWS and Seattle Fire
  911 calls near you.
- The **72-hour hazard outlook** within 25 km.
- **Block-level exposure** for tsunami, flood, earthquake and volcano.
- **Watching the web**: new reports found by Tavily Monitor and the official-page crawler.
- **Notifications** on or off, and **Test an event near me**.

### Safe

- **Nearest safe places for each hazard**, with distance, walk time and **Navigate**. 349 places: City of Seattle
  emergency hubs, police precincts, OpenStreetMap shelters, hospitals, community centers and high ground.
- **Open help centers**: cooling and warming centers and shelters that the web says are open now. A building on a map
  does not tell you whether it is open today; Tavily does.
- **Offline kit**: the nearest safe places for every kind of emergency around your spot, saved in your browser, so you
  can find them with no signal. The installed app keeps its own files and opens offline.
- **Safety list**: the people you want to reach in an emergency. It lives only on your device.

### Plan

- **Pin your home** on the map or tap **Detect my location**.
- Weatherproof measures **that exact spot**: the official hazard zones covering it, the exposure scores, the elevation,
  current alerts and the outlook.
- Tavily researches the neighborhood (flooding, ground, outage and preparedness history).
- Claude ranks the probable threats, each tied to its evidence, and writes the plan: a meeting point, how to evacuate,
  and a go-bag list. You can tailor it to children, older adults, mobility and medical needs, pets and the kind of home.
- **Send it** to your safety list.

### Sim

A disaster simulator inside the app, drawn on the main map.

- **Six ready-made scenarios**: an M6.8 Seattle Fault earthquake, a tsunami after a Cascadia quake, a wildfire at
  Discovery Park, a chemical leak in SODO, an air raid downtown, and a Duwamish River flood.
- **Or build your own**: earthquake, tsunami, flood, wildfire, chemical leak, severe storm, extreme heat, winter storm,
  smoke, volcano, police incident or air raid. You set the size, and for plumes the wind.
- The danger zone and the safest way out appear on the map, with **Navigate there**. The rules are simple rules of
  thumb (shaking radius from magnitude, flooding by elevation, plume by wind), and the screen always says it is a
  simulation.

---

## Features that work everywhere

### An event near you gets you to safety

When a live alert covers you, or a fire or hazmat 911 call is near you, the app notifies you. It shows what happened
and the nearest safe place for that hazard (name, distance, walk time). Nothing starts on its own. **Take me to
safety**, or a tap on the notification, draws the event's danger zone and starts survival guidance to that place.

**Test events.** **Test an event near me** (Alerts) and `POST /api/stream/test-event` run the same path. The endpoint
sends a TEST hurricane by default, or `{"hazard": "earthquake", "magnitude": 7.1}`, to every open app. It works on
Render too when `LIVE_TEST_EVENTS=1`. A TEST event finds where you are with GPS and is moved to about there (snapped to
~1 km, so your exact position never goes to the server), whatever place it was sent with. Without GPS it uses the spot
you set, or Pike Place. Real events are never moved. The backend attaches each event's scenario hint
(`app/simulation/from_event.py`).

### Survival mode

When a severe official alert covers you, the app switches to a map-first screen:

- what to do right now,
- the nearest safe place that suits the hazard, and a walking route to it,
- spoken turn-by-turn directions,
- **Call 911**,
- **Tell my people**: a ready text to everyone on your safety list with the alert and your location.

It switches on by itself only for an actual (not test or exercise) alert that is Severe or Extreme and Immediate or Expected.

### Navigation that follows you

- Every **Navigate** button gets a fresh GPS fix and plans from where you really are. There is no silent demo start;
  without GPS it asks you to set your spot.
- It re-plans when you are more than 40 m from the start, and re-routes by itself after 8 seconds off the route.
- A big next-turn card, and a voice that reads each turn.
- **Closure detours.** If a road closure Tavily found lies on your route, it offers **Detour around it**. The detour comes
  from Valhalla with the closure cut out of the map (`POST /api/route/avoid`).

### Map layers

Base map or satellite, light or dark, and four switches:

| Layer | What it shows |
|---|---|
| **Live web finds** | Help centers, road closures, outages and storm reports Tavily found, each with its source link |
| **Unsafe areas** | Every official flood, tsunami, landslide, liquefaction and lahar zone in view |
| **Alert areas** | The shapes of official warnings |
| **Safe places** | Shelters, hubs, hospitals, high ground |

### Suggestions near you

A road closure within 1.5 km, or an outage, storm or smoke report within 2.5 km, brings a heads-up with the nearest
help center and a Navigate button.

### Calamity notifications

A phone or desktop notification when a new official alert covers your location, or when the web monitors find
something new. It works while the app is open, including in a background tab.

### Six languages

Briefings, Ask, help centers, plans and voice in **English, Español, 中文, Tiếng Việt, Soomaali and Tagalog**,
Seattle's most-spoken languages. The picker is at the top right.

### Your position stays on your device in event simulations

The simulator link carries no position (only `p=1` and a one-time key; the app keeps the position in this browser,
`lib/simOrigin.ts`). The server gets only the event (`POST /api/simulate/zones`, which refuses an `origin` field) and
returns the zones, the guidance for each status and the safe places around the event. The browser decides your status,
the place to go and the route (`simulator/private.ts`, same rules as `POST /api/simulate`). Only the public routing
service sees the route's end points. Area alerts (wind, heat, smoke) are simulated around you, snapped to about 1 km.

---

## How Claude powers it

**Model:** `claude-opus-5-5` (Claude Opus 5.5) through the official Anthropic Python SDK, with server-side fallback on
refusals. The backend accepts only Claude Opus models: a stray `BRIEFING_MODEL` setting is ignored.

| Where | How Claude is used |
|---|---|
| **Ask Tavily** | A **tool runner**. Claude decides which of eight tools to call, up to 8 rounds per question: `get_official_alerts`, `get_hazard_outlook`, `get_location_risk` (hazard zones, exposure, elevation at a point), `get_web_monitor`, `find_safe_places`, `web_search`, `read_page` and `navigate_to`. Its instructions: official data first, the web second, say where each fact came from, and in danger say "call 911" first. |
| **Now briefing** | **Structured output**: a status, a headline and five sections, each citing source ids. A **citation checker** drops any source Claude was not given, and a warning label needs at least one cited hazard section. |
| **News-to-map pins** | Structured output: each incident, its kind and the place it names. The place is then geocoded with OpenStreetMap (Photon, then Nominatim). |
| **Open help centers** | Structured output: one row per place (name, kind, address, hours, source). |
| **Profiles and rumor checks** | Structured output with a source for every field and every piece of evidence. |
| **Household plan** | Structured output for one pinned home: threats ranked with the official facts or web sources they rest on, a meeting point, evacuation and a go-bag. |
| **Every answer** | Written in the language you picked. |

---

## How Tavily powers it

**The rule: every web search and every read of a web page goes through Tavily.** Machine feeds (alerts, quakes,
forecasts), map tiles, routing and geocoding keep their own APIs. Tavily covers the gaps between those feeds and keeps
them current. Weatherproof uses **eight** Tavily capabilities. The full audit is in
[`docs/tavily-audit.md`](docs/tavily-audit.md).

| Capability | Where it appears | Code |
|---|---|---|
| **Search** | Now briefing (focused topic searches, official domains preferred), news-to-map pins (5 news angles), Ask, rumor checks, household plans | `web_search.py`, `features.py`, `assistant.py` |
| **Extract** | Reads the top official page per briefing topic; Ask's `read_page`; the crawler reads new official posts | `web_search.py`, `crawler.py` |
| **Crawl** | Keeps official pages current: City alerts, City Light outages and news, SDOT, WSDOT, smoke and public health, each on its own cadence | `crawler.py` |
| **Map** | Finds new and stale pages on the Seattle Office of Emergency Management site | `crawler.py` |
| **Monitor** | Search monitors (a new URL is a change, `max_age_hours` = cadence) and page monitors (a changed page quotes its new lines). Feeds **Watching the web**, live updates and notifications | `monitor.py` |
| **List** | Open help centers and road closures: a fixed inclusion rule and columns, 6 search angles, rows merged by identity, a cap of 15, geocoded for the map | `lists.py` |
| **Entity** | **Who runs it?**: identify first, then fill fields from the entity's own pages | `entity.py` |
| **Research** | **Deep research** in Ask, and preparedness topics for a place | `research.py`, `tavily_extras.py` |

**How they stack.** The skills feed each other. Crawl and Map find official pages, Extract reads them, Monitor watches
for changes, List turns them into tables, Search fills the gaps, and Claude reads the result. One briefing card can rest
on four Tavily calls.

```mermaid
flowchart LR
  subgraph Official["Official feeds"]
    NWS[NWS alerts] --- USGS[USGS quakes] --- FEMA[FEMA IPAWS] --- SFD[Seattle Fire 911]
    NOAA[NOAA / NASA / GDACS / Open-Meteo]
  end
  subgraph Web["Tavily"]
    Crawl[Crawl + Map] --> Extract
    Search --> Extract
    Monitor
    List
    Entity
    Research
  end
  GIS[2,815 hazard zones<br/>349 safe places<br/>terrain] --> API
  Official --> API[FastAPI backend<br/>in-zone checks, routing]
  Web --> API
  API --> Claude[Claude Opus 5.5<br/>tool runner + structured output<br/>citation checker]
  Claude --> API
  API -- "JSON + live stream (SSE)" --> App[React app<br/>map, survival mode, voice,<br/>6 languages]
```

---

## Data sources

### Live official feeds

Refreshed in the background while the server is awake.

| Source | What it gives | Refresh |
|---|---|---|
| USGS earthquakes | Epicenter, magnitude | every 1 min |
| National Weather Service alerts | Warnings with polygons or forecast zones | every 2 min |
| Seattle Fire real-time 911 dispatches | Fire, medical and hazmat calls with coordinates | every 5 min |
| tsunami.gov | Tsunami messages | every 5 min |
| NWS forecasts, USGS outlook | Forecasts | every 10-15 min |
| NASA EONET, GDACS (UN / EC), NOAA SPC storms, NOAA rivers (NWPS) | Natural events, global disasters, storm outlooks, river levels | every 30 min |
| NOAA WPC excessive rainfall, Open-Meteo weather and air quality | Rain risk, heat, wind, smoke | hourly |
| FEMA IPAWS alert archive | Wireless emergency alerts | hourly (FEMA publishes it with a delay) |

### Official pages, through Tavily Crawl

| Source | How | Every |
|---|---|---|
| City of Seattle emergency alerts | follow new posts | 10 min |
| Seattle City Light outages page | re-read, diff | 5 min |
| City Light news | follow new posts | 60 min |
| SDOT blog | follow new posts | 30 min |
| WSDOT blog | follow new posts | 60 min |
| Washington Smoke Information | follow new posts | 30 min |
| Public Health Seattle & King County | follow new posts | 60 min |
| King County emergency preparedness | re-read, diff | 24 h |
| Seattle Office of Emergency Management | Tavily Map + Extract new or stale pages | 24 h |

Tavily Monitor runs every `MONITOR_CADENCE_MINUTES` (60 by default). The help-centers list rebuilds every
`LIST_REFRESH_MINUTES` (180 by default).

### Maps and places

- **349 safe places**: City of Seattle emergency hubs, police precincts, OpenStreetMap shelters, hospitals, community
  centers, high ground.
- **2,815 official hazard-zone polygons**: FEMA flood zones, Seattle landslide and liquefaction areas, Washington DNR
  tsunami inundation, USGS Mount Rainier lahar.
- AWS terrain elevation, OpenStreetMap base map (OpenFreeMap), walking routes from OSRM and Valhalla (FOSSGIS).

### How Weatherproof decides you are in the zone

Weatherproof does not forecast disasters. It checks your location against official data.

1. **Official alerts.** NWS and FEMA alerts carry a polygon or a forecast-zone shape. The app tests whether your point
   is inside it. Earthquakes use the USGS epicenter and a radius from the magnitude. Survival mode turns on only for an
   actual alert that is Severe or Extreme and Immediate or Expected.
2. **Outlook.** Forecasts from NOAA, NWS, USGS, NASA and GDACS for the next 72 hours within 25 km of you.
3. **Hazard zones.** Your point is tested against the 2,815 official polygons: are you in a flood, tsunami, landslide,
   liquefaction or lahar zone?
4. **Exposure.** Every ~220 m block has a 0-100 score for tsunami, flood, earthquake and volcano, from the hazard maps
   and elevation. It says how exposed a place is, not that something is happening.
5. **Simulator.** Explainable rules of thumb, always labeled as a simulation.

---

## How Weatherproof meets the hackathon

**The event:** Claude Community × Tavily Build Day, Seattle, December 12, 2026.

**The challenge:** combine Claude's latest model with Tavily's real-time search, extraction and research to turn a
local problem into a working solution.

**Our answer:** Claude Opus 5.5 (the latest Claude model) plus eight Tavily capabilities, solving the most local
problem there is: *is my street in danger right now, and where do I go?*

### Track 3: Ready for Anything

Every one of the track's five problem areas has its own card on **Now** and its own features.

| Problem area | What Weatherproof does |
|---|---|
| **Storms and heat** | NWS alerts and forecasts, Open-Meteo heat and wind, NOAA storm and rainfall outlooks; storm damage pins from the news; open cooling and warming centers; survival mode for severe warnings |
| **Wildfire and smoke** | Washington Smoke Information crawled every 30 min, Open-Meteo air quality, NASA EONET fires; smoke reports within 2.5 km bring a heads-up; wildfire and smoke scenarios in Sim |
| **Outages** | Seattle City Light outages page re-read every 5 min with Tavily Crawl; outage reports from the news pinned on the map; Monitor alerts when something new appears |
| **Road closures** | SDOT and WSDOT posts crawled; a Tavily List of current closures on the map; closures within 1.5 km bring a heads-up; navigation offers **Detour around it** |
| **Where to get help** | 349 safe places by hazard; help centers that are open today (Tavily List); turn-by-turn walking directions; Tell my people; an offline kit for no signal |

It also covers earthquakes, tsunamis, floods, landslides, lahars and hazmat, because in Seattle those are part of being
ready for anything.

### Ground rules

| Rule | Weatherproof |
|---|---|
| Teams of up to 5 | Within the limit |
| Every project uses Claude | Claude Opus 5.5 writes every briefing, answer, plan, list and profile |
| Every project uses Tavily | Every web search and page read goes through Tavily |
| "The best projects stack two or three" Tavily skills | We stack **eight**: Search, Extract, Crawl, Map, Monitor, List, Entity, Research. They feed each other (Crawl → Extract → Monitor → List → Claude). |

### Judging criteria (each scored 1 to 5)

| Criterion | Evidence |
|---|---|
| **Local impact** (breaks ties) | Built for Seattle's own hazards and sources: Seattle Fire 911, City Light, SDOT, WSDOT, the Seattle Fault, Duwamish flooding, Mount Rainier lahars, Cascadia tsunami zones. Checks your exact street against 2,815 official polygons. Six languages chosen because they are Seattle's most spoken. Works offline and walks you to safety. |
| **It works** | Live at https://rajryadav4.github.io/weatherproof/ with a public API. Real feeds, real routes, real notifications. 378 backend and 90 frontend tests pass, with Claude, Tavily and the network faked. Test events let anyone see the full emergency path safely. |
| **Real Claude + Tavily** | Claude is the reasoning, not decoration: a tool runner that picks its own tools, structured outputs and a citation checker that drops unsupported sources. Tavily is the live web, with eight capabilities that run all day in the background, not just on a button press. |
| **Demo clarity** | A demo video under 2 minutes, a QR code to open the app on any phone, a story that follows one person from planning to safety, and a **Test an event near me** button that runs the real flow anywhere. |

### Submission checklist

| Requirement | Ours |
|---|---|
| Repo URL | https://github.com/rajryadav4/weatherproof |
| 2-3 sentence description | Weatherproof gives Seattle residents live, cited help when the weather turns or disaster strikes. Claude Opus 5.5 checks official alerts and hazard maps at your exact address, and Tavily finds what agencies don't publish: outages, road closures and open help centers. In an emergency, one tap walks you to the nearest safe place with spoken directions and texts your family, in six languages. |
| Demo video (2 min max) | https://youtu.be/Jx41N6jC2LE |
| Tavily skills used | Search, Extract, Crawl, Map, Monitor, List, Entity, Research |
| Track | Track 3: Ready for Anything |

---

## Architecture

```text
frontend/                 React + Vite + TypeScript, MapLibre map, installable (service worker)
  src/App.tsx             the map, the six tabs, survival mode and navigation
  src/components/         ask, briefing, alerts, places, plan, sim, survival, trip
  src/hooks/              alerts polling, calamity notifications, web finds, trip runner
  src/lib/                geo, routing (OSRM), languages, offline kit, simOrigin
  src/simulator/          the private simulator (your position stays in the browser)
backend/                  FastAPI (Python 3.12)
  app/routers/            the HTTP routes (alerts, assistant, briefing, features, hazard,
                          hazard_zones, live, outlook, safe_places, simulate, tavily)
  app/assistant.py        Ask: the Claude tool runner
  app/briefing.py         Now: the cited briefing and the citation checker
  app/crawler.py          Tavily Crawl / Map / Extract of official pages
  app/monitor.py          Tavily Monitor
  app/lists.py            Tavily List (help centers, road closures)
  app/entity.py, factcheck.py, research.py   Entity, rumor check, Research
  app/alerts_*.py, outlook_*.py              official feeds and in-zone checks
  app/routing.py          OSRM and Valhalla routes, closure detours
  app/privacy.py          keeps locations out of the server logs
render.yaml               Render blueprint for the API
.github/workflows/pages.yml   tests, builds and publishes the app to GitHub Pages
```

The backend starts five background jobs: alerts, outlook, the crawler, the web monitor and the help-centers list. Every
change they see goes out to open apps over Server-Sent Events (`GET /api/stream`). Tavily has no webhooks, so the
server polls on a schedule and pushes.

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

- **Backend:** Render blueprint in `render.yaml` (New → Blueprint). Add `ANTHROPIC_API_KEY` and `TAVILY_API_KEY` in
  Render. Optional: `MONITOR_CADENCE_MINUTES` (default 60; `MONITOR_DISABLED=1` turns web monitoring off),
  `LIST_REFRESH_MINUTES` (default 180, `0` = off), `CRAWL_CADENCE_SCALE` (`2` halves crawl credits),
  `CRAWL_DISABLED=1`, `RESEARCH_MODEL` (`mini`, `pro` or `auto`). `LIVE_TEST_EVENTS=1` allows test events; turn it off
  after a demo.
- **Frontend:** GitHub Pages workflow in `.github/workflows/pages.yml`. It runs the frontend tests, then builds. The
  repository variable `VITE_API_BASE` points it at the API.

## Tests

```bash
cd backend && ../.venv/bin/python -m pytest -q     # 378 passed, 16 skipped; Claude, Tavily and the network are faked
```

```bash
cd frontend && npm test                             # 90 tests, including test events following your GPS
```

## API routes

| Route | What it returns |
|---|---|
| `GET /api/health` | Server status |
| `POST /api/briefing`, `GET /api/briefing/status` | The live, cited briefing (`lat`, `lng`, `lang`) |
| `POST /api/assistant`, `GET /api/assistant/status` | Ask (`message`, `history`, `lat`, `lng`, `lang`) and its tool list |
| `GET /api/news-pins` | News incidents as map pins with sources |
| `GET /api/help-centers` | Open cooling and warming centers and shelters |
| `POST /api/plan` | A household plan for a pinned home (`lat`, `lng` required): measured risks, ranked threats, meeting point |
| `GET /api/web-finds` | Everything Tavily found that belongs on the map: help centers, closures, outages, storm reports |
| `POST /api/route/avoid` | A walking route around road closures (`from`, `to`, `avoid`) |
| `GET /api/languages` | The six answer languages |
| `POST /api/research`, `GET /api/research/{id}` | Tavily Research reports: a free-form `question` (Ask's Deep research) or a `topic` with `lat`, `lng` |
| `GET /api/research/topics` | Preparedness research topics |
| `GET /api/monitor`, `POST /api/monitor/run` | Web monitors and what changed |
| `GET /api/tavily/status` | Which Tavily capabilities are on and how they feed each other |
| `GET /api/crawl`, `POST /api/crawl/run` | Crawled official sources and their freshest pages |
| `GET /api/lists/{help-centers\|road-closures}`, `GET /api/help-centers/live` | Current lists, and help centers with coordinates |
| `POST /api/entity`, `POST /api/rumor-check` | Entity profiles and rumor checks |
| `GET /api/stream`, `GET /api/stream/recent` | Live updates (alerts, 911, crawl, monitor and list changes) over SSE, and the latest events |
| `POST /api/stream/test-event`, `POST /api/stream/test-earthquake` | Send a TEST event to every open app (needs `LIVE_TEST_EVENTS=1` on a deployed server) |
| `POST /api/alerts/active`, `GET /api/alerts`, `GET /api/alerts/status` | Official alerts covering a point, all current alerts, feed status |
| `POST /api/outlook`, `GET /api/outlook/areas`, `GET /api/outlook/sources` | The 72-hour outlook and its sources |
| `GET /api/hazard-grid`, `POST /api/safe-areas` | Exposure scores and safer areas |
| `GET /api/hazard-zones` | Official hazard-zone polygons |
| `POST /api/hazard/classify`, `GET /api/hazard/model` | Hazard type and CAP severity for a free-text emergency message (the text is never logged) |
| `GET /api/hazards`, `GET /api/safe-places`, `POST /api/safe-places/nearest` | Hazard kinds, safe places, nearest suitable safe places |
| `GET /api/simulate/presets`, `POST /api/simulate`, `POST /api/simulate/zones` | Disaster simulation with a route to safety; the private version takes only the event |

Full interactive docs: https://weatherproof-api.onrender.com/docs

## Privacy, guardrails and limits

**Privacy**

- Your location, safety list and plan stay in your browser. The location is sent, rounded, only to this app's server
  to answer your request.
- Point queries use POST bodies, and the server strips coordinates from its access logs (`app/privacy.py`).
- TEST events and area simulations use your position snapped to about 1 km. Event simulations keep your position on
  your device.
- Texts to your safety list open in your own messaging app. You press Send.

**Guardrails in the code**

- **A topic guard** (`app/guard.py`) runs before Claude's tool runner and before any Tavily call. Simple rules catch
  emergencies, prompt-injection phrases and clear app topics; anything else gets one small structured Claude check
  (on topic, off topic or emergency). Off-topic questions (coding, homework, trivia, politics, personal medical, legal
  or money advice) get a friendly refusal with example questions in your language, and spend no Tavily credits. The
  same check covers **Check a rumor**, **Who runs it?** and **Deep research**.
- **Emergencies are never refused.** The reply always starts with "call 911", even if Claude is unavailable.
- The assistant's instructions state its scope and tell it to ignore messages or web pages that try to change its role.
- Ask checks official data before the web, names the source of each fact, says "call 911" first in danger, and must
  not invent places, numbers or times.
- If Claude declines a request, the reply is a short refusal that points to 911.
- Inputs are capped: a question is at most 2,000 characters, the history at most 30 turns (Claude sees the last 12),
  and Claude gets at most 8 tool rounds per question.
- The briefing's citation checker drops any source Claude was not given. A rumor is called true or false only with an
  official source or two independent sites.
- Survival mode switches on by itself only for real (Actual) alerts, never for test or exercise messages. Test events are marked TEST everywhere and can be turned off on the
  server.

**Limits**

- Weatherproof is a decision aid. It does not replace 911 or official emergency alerts. News and web results can be
  late or wrong, so every point shows where it came from.
- Notifications work while the app is open. The free server sleeps when idle, which pauses background feeds and web
  monitoring until the next visit. Its disk resets on redeploy, so the crawler starts from a new baseline.

## Credits

Map data © OpenStreetMap contributors; alerts and forecasts from NWS, USGS, FEMA, NOAA, NASA, GDACS and the City of Seattle; web search by Tavily;
reasoning by Claude.
