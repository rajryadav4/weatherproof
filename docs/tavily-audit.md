# Where Tavily is used, and where it is not

Rule: **every web search and every read of a web page goes through Tavily.** Structured machine feeds, map tiles,
routing and geocoding are not web search, so they keep their own APIs. Tavily's job is to cover the gaps between those
feeds and to keep them current.

## Feature by feature

| Feature | Data today | Tavily? | Why |
|---|---|---|---|
| Live briefing: web evidence | Tavily Search + Extract | **Tavily** | Already Tavily (`web_search.py`). |
| Live briefing: official pages | Was: none | **Tavily Crawl (new)** | Fresh official posts per topic from the crawler (`crawler.py`). |
| What changed (Monitor) | Was: Tavily Extract of 4 index pages | **Tavily Crawl + Search** | The crawler follows each index to its new posts and reads them in full, so a change is the post itself, not a changed menu. Monitor keeps 4 search watches for news from sites we do not crawl. |
| Help centers, road closures (List) | Tavily Search + Extract | **Tavily, crawl-first** | Crawled official pages go in first; rows are geocoded and refreshed in the background. |
| Safe places: open help centers | Was: OSM + City GIS only | **Tavily List (new section)** | OSM/GIS say where a building is, not whether it is open today. Tavily-sourced open centers now show on Safe places. |
| Profiles (Entity), Research | Tavily | **Tavily** | Already Tavily. |
| Rumor check | Tavily Search + Extract, crawled pages, official alerts | **Tavily (new)** | Fact-checks a claim; true/false needs an official source or two independent sites (`factcheck.py`). |
| NWS alerts, USGS quakes, FEMA IPAWS | Official APIs (CAP, GeoJSON) | Keep | Real-time, polygons and coordinates, machine-readable. A web page about the same alert is slower and less exact. |
| Seattle Fire 911, SPD calls | data.seattle.gov (Socrata) | Keep | Structured records with coordinates, minutes old. |
| Hazard outlook (NOAA, NASA EONET, GDACS, SPC, WPC, tsunami.gov, Open-Meteo, NWPS) | Official APIs and feeds | Keep | Forecast numbers and geometries. Tavily returns pages, not grids. |
| Safe-place geometry (OSM Overpass, City GIS) | Build script | Keep | Building locations and kinds. Tavily adds which are open now (above). |
| Hazard zones, terrain, exposure grid | ArcGIS/FEMA layers, terrain tiles | Keep | GIS polygons and elevation. |
| Map tiles, routing, place search | OpenFreeMap, OSRM/Valhalla, Photon | Keep | Not web search. Photon also geocodes the addresses Tavily finds (`geocode.py`). |
| Leftover `/api/assistant` client code | None (no backend) | Remove later | Dead code from the earlier project. |

## The crawler (`backend/app/crawler.py`)

| Source | How | Every |
|---|---|---|
| City of Seattle emergency alerts (alert.seattle.gov) | follow new posts | 10 min |
| Seattle City Light outages page | re-read, diff | 5 min |
| City Light news (powerlines.seattle.gov) | follow new posts | 60 min |
| SDOT blog | follow new posts | 30 min |
| WSDOT blog | follow new posts | 60 min |
| Washington Smoke Information | follow new posts | 30 min |
| Public Health Seattle & King County | follow new posts | 60 min |
| King County emergency preparedness | re-read, diff | 24 h |
| Seattle Office of Emergency Management | Tavily Map + Extract new/stale pages | 24 h |

How it stays up to date without wasting credits:
- **feed**: read the index page (Extract, markdown), follow the links to dated posts from the last 21 days, and read
  only the posts it has not seen (newest first, at most 6 per run).
- **page**: re-read a status page every run and quote the new lines when its text changes.
- **site**: Tavily Map with instructions finds pages, and only new pages or pages older than a week are read again.
- Extract runs in batches of up to 20 URLs, `basic` first and `advanced` only for the pages that failed. A refused
  (434) or failed run keeps the last copy and backs off. The first run is a baseline with no change events.
  Dead links are dropped and posts older than 60 days are pruned. State lives in `data/backend/crawl/state.json`.
- Cost at the default schedule: about 450 to 550 basic Extract credits a day (the 5-minute outage page is about 290 of them). `CRAWL_CADENCE_SCALE=2` halves it, and
  `CRAWL_DISABLED=1` turns the crawler off.

## Hosting note

The Render free plan sleeps when idle and loses its disk on redeploy, so the crawler starts again from a new baseline
after a redeploy. For an always-current crawl, run the API on a plan that stays awake (or call
`POST /api/crawl/run` from a scheduled job) and keep `data/backend/crawl/` on a persistent disk.

## Real time

Tavily has no webhooks or subscriptions (request/response only; streaming exists for Research). Weatherproof polls on a
schedule and pushes every change to the app over Server-Sent Events (`GET /api/stream`, see the README), so a new
official alert, 911 call, crawled page or news item reaches open apps within a second of the server seeing it.
