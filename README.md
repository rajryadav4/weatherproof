# Weatherproof

**Up-to-date, city-wide help for storms, heat, wildfire smoke, outages and road closures, with where to get help.**

Weatherproof answers one question: *what is happening near me right now, and what should I do?*

- **Now: a live briefing.** Tavily searches the web for power outages, road closures, storm and heat news,
  wildfire smoke and open cooling or warming centers. Claude reads those results next to the official alerts and writes
  a short briefing with five sections. Every point links to its source, and a citation checker drops any source Claude
  did not actually receive.
- **Official alerts.** National Weather Service, USGS earthquakes, FEMA IPAWS and Seattle Fire 911 dispatches,
  refreshed in the background.
- **Hazard outlook.** Free NASA EONET, GDACS, NOAA, NWS, USGS and Open-Meteo feeds for what may be coming in the next
  72 hours, plus an exposure score for every Seattle block (tsunami, flood, earthquake, volcano).
- **Safe places.** 349 emergency hubs, shelters, hospitals and high ground, matched to the hazard.
- **Survival mode.** When a serious alert covers you, the app switches to a map-first screen that walks you to a
  suitable safe place.
- **Disaster simulator.** Drop an earthquake, flood, tsunami, wildfire or chemical leak on the map and watch the app
  route people to safety (`/simulator.html`).

Built for the Claude × Tavily Build Day (Seattle), **Ready for Anything** track.

## The Tavily stack

Every web search and every read of a web page goes through Tavily (see `docs/tavily-audit.md` for what uses
Tavily and what keeps its official API). The capabilities stack, and the crawler keeps the data current:

```
  Crawl ───┬─▶ Monitor ─┐   official pages kept current on a schedule (new posts, changed status pages)
           └─▶ List ────┤   open help centers ──▶ Safe places map, Entity profiles
  Search ───────────────┼─▶  Live briefing (Claude Opus, every point cited)
  Crawl (fresh pages) ──┘
  Crawl + Search ───────────▶ Rumor check (verdict on a claim, evidence for and against)
  Research                  a deep, cited preparedness report for your area
```

| Capability | What it does here | Code |
|---|---|---|
| **Crawl** | Keeps official pages current. Follows the City of Seattle alert blog, City Light, SDOT, WSDOT, the WA smoke blog and Public Health to their newest posts, re-reads status pages (City Light outages), and maps the Office of Emergency Management site. Incremental, batched Extract, per-source cadence and backoff, persisted. | `backend/app/crawler.py` |
| **Search** | Real-time search and clean page text. 7 focused searches (advanced depth, 10 results, chunks, `max_age_hours=0`, official domains *preferred*, not forced), then **Extract** reads the top official page per topic (basic, retried with advanced). Results are scored, deduplicated and marked official; the briefing counts independent sites, not results. | `backend/app/web_search.py` |
| **Monitor** | Watches sources and flags what changed: the crawler's new and changed official pages, plus search monitors on outage, closure, smoke/heat and shelter news (new URL = alert, `max_age_hours` = cadence). First run is the baseline; a 434 refusal keeps the snapshot. Changes feed the briefing. | `backend/app/monitor.py` |
| **List** | A current, structured list: open cooling/warming centers and shelters, and current road closures. Fixed inclusion rule, columns and cap; crawled official pages first, then 5 search angles and the list pages read in full; Claude pulls rows that each cite a source; rows merged by identity and geocoded onto the Safe places map; rebuilt in the background; says how it stopped and what it likely missed. | `backend/app/lists.py` |
| **Entity** | Profiles a person or organization. Identifies first (name + its own domain must agree, otherwise returns the candidates), then extracts the entity's own pages and fills each field with a source. Empty stays empty. | `backend/app/entity.py` |
| **Rumor check** | Fact-checks something people are saying ("the West Seattle Bridge is closed"). Evidence: active official alerts for your point, crawled official pages that match the claim, two searches (news + web, official domains preferred, `max_age_hours=0`) and Extract on the top official result. Claude gives a verdict (true, false, misleading, outdated, unverified) and quotes the evidence for and against. In code: uncited evidence is dropped, and true or false needs an official source or two independent sites, otherwise the verdict becomes unverified. | `backend/app/factcheck.py` |
| **Research** | Deep, cited research. Tavily `research()` (`mini`, or `pro` for multi-agent) with the place, official-sources-first direction and the alerts already active, so it builds on what we know. | `backend/app/research.py` |

Endpoints: `GET /api/tavily/status`, `GET /api/crawl`, `POST /api/crawl/run`, `GET /api/help-centers/live`, `GET /api/monitor`, `POST /api/monitor/run`, `GET /api/lists/{help-centers|road-closures}`,
`POST /api/entity`, `POST /api/rumor-check`, `POST /api/research`, `GET /api/research/{id}`. In the app, the **Tavily** tab shows all of them, and
the briefing shows which capabilities fed it. Check the Claude path with `backend/scripts/check_llm.py`.

## Live updates (push)

Tavily and the official feeds only answer when asked, so the backend does the asking (alert feeds every 1 to 5 minutes, the
Tavily crawler and monitors on their own schedules) and **pushes** what changed to every open app over Server-Sent
Events: `GET /api/stream`.

| Event | From | When |
|---|---|---|
| `alert` | NWS, USGS, FEMA IPAWS (Washington only) | a new alert, or one that ended |
| `incident` | Seattle Fire 911 | a new dispatch |
| `page` | Tavily Crawl | a new official post or a changed status page |
| `news` | Tavily Monitor | a new matching news or agency page |
| `list` | Tavily List | the help-centers list was rebuilt |

The app filters by your location (coordinates never go into the stream URL). An alert covering you refreshes Alerts
at once, shows a toast and, if you allow it, a system notification while the app is in the background. News and pages
show in the Live feed on the Tavily tab, and the briefing offers an update when something new would change it.
Reconnects resume with `Last-Event-ID`; `GET /api/stream/recent` lists the last events.

**An event happening near you starts its simulation.** When a live alert covers you (an earthquake, flood, storm, smoke,
heat...) or a fire or hazmat 911 call is near you, the app sends a notification and shows "Happening near you" with a
10-second countdown, then opens the simulator with that event (`simulator.html#h=...&live=1`): the epicenter or call
location and size from the real event, you as the starting point, the danger zone and your safest way out. "Not now"
stops it; the auto-start can be turned off on the Tavily tab, where "Test an event near me" runs a pretend earthquake
through the same path (marked TEST, never sent anywhere). The backend attaches the scenario hint
(`app/simulation/from_event.py`); your location never leaves the browser.

## How the briefing works

```
POST /api/briefing {lat, lng}
  ├─ official alerts + Seattle Fire 911 near the point   (NWS, USGS, FEMA, Seattle Fire)
  ├─ hazard outlook near the point                       (NASA, NOAA, GDACS, ...)
  ├─ Tavily Search: 7 searches in parallel              (outages, road closures, storms/heat, smoke, help)
  │    └─ Tavily Extract: top official page per topic    (clean page text)
  ├─ Tavily Monitor: changes on watched sources, last 24 h
  ├─ Tavily List: open help centers (if built in the last hour)
  └─ Claude Opus (claude-opus-5-5, structured output)  ->  {status, headline, sections[], sources[], stack[]}
       └─ citation checker: keeps only source ids we supplied
```

Answers are cached for 10 minutes per area to save credits. Without a Tavily key the briefing still works from official
data only, and says so.

## Run it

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

Open http://localhost:5173. Long-press or right-click the map to set your location. API docs are at
http://localhost:8000/docs.

### Data

The backend reads hazard zones, safe places and the exposure grid from `data/backend/` (not committed). Build them with:

```bash
.venv/bin/python backend/scripts/build_safe_places.py
.venv/bin/python backend/scripts/build_hazard_zones.py
.venv/bin/python backend/scripts/build_outlook_grid.py
```

The optional alert-text classifier is trained with `backend/ml/hazard/train_hazard_model.py`.

## Tests

```bash
cd backend && ../.venv/bin/python -m pytest -q     # 290 tests, no network
cd frontend && npm test
```

## Limits

Weatherproof is a decision aid. It does not replace 911 or official emergency alerts. The briefing is an AI summary of
official feeds and news; web results can be late or wrong, so every point shows where it came from.

## Credits

Built on the alerts, hazard and safe-places work from our earlier CrimeRadar team project. Map data © OpenStreetMap
contributors; alerts and forecasts from NWS, USGS, FEMA, NOAA, NASA and the City of Seattle.
