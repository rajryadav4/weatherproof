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

Weatherproof uses all five Tavily capabilities, and they stack: three of them feed one briefing that Claude Opus
writes, and the list feeds the profiles.

```
  Search ──┐  real-time search + Extract for clean official page text
  Monitor ─┼─▶  Live briefing (Claude Opus, every point cited)
  List ────┘  open help centers
  List ──────▶  Entity     tap a help center: a sourced profile of who runs it
  Research              a deep, cited preparedness report for your area
```

| Capability | What it does here | Code |
|---|---|---|
| **Search** | Real-time search and clean page text. 7 focused searches (advanced depth, 10 results, chunks, `max_age_hours=0`, official domains *preferred*, not forced), then **Extract** reads the top official page per topic (basic, retried with advanced). Results are scored, deduplicated and marked official; the briefing counts independent sites, not results. | `backend/app/web_search.py` |
| **Monitor** | Watches sources and flags what changed. Extract monitors on the City of Seattle alert blog, City Light outages, SDOT closures and the WA smoke blog (hash of page text, alert quotes the new lines); search monitors on outage and closure news (new URL = alert, `max_age_hours` = cadence). First run is the baseline; a 434 refusal keeps the snapshot. Changes feed the briefing. | `backend/app/monitor.py` |
| **List** | A current, structured list: open cooling/warming centers and shelters, and current road closures. Fixed inclusion rule, columns and cap; 5 search angles plus the list pages read in full; Claude pulls rows that each cite a source; rows merged by identity; says how it stopped and what it likely missed. | `backend/app/lists.py` |
| **Entity** | Profiles a person or organization. Identifies first (name + its own domain must agree, otherwise returns the candidates), then extracts the entity's own pages and fills each field with a source. Empty stays empty. | `backend/app/entity.py` |
| **Research** | Deep, cited research. Tavily `research()` (`mini`, or `pro` for multi-agent) with the place, official-sources-first direction and the alerts already active, so it builds on what we know. | `backend/app/research.py` |

Endpoints: `GET /api/tavily/status`, `GET /api/monitor`, `POST /api/monitor/run`, `GET /api/lists/{help-centers|road-closures}`,
`POST /api/entity`, `POST /api/research`, `GET /api/research/{id}`. In the app, the **Tavily** tab shows all five, and
the briefing shows which capabilities fed it.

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
