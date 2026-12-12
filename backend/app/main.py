"""Weatherproof API (FastAPI). Run from the repo root:

    .venv/bin/uvicorn --app-dir backend app.main:app --reload
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from dotenv import load_dotenv

from . import alerts_store, config, crawler, lists, monitor, outlook_store, privacy
from .routers import alerts, assistant, briefing, features, hazard, hazard_zones, live, outlook, safe_places, simulate, tavily

load_dotenv(config.REPO / ".env")  # TAVILY_API_KEY, ANTHROPIC_API_KEY and settings, if a .env exists
privacy.install()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Load the alerts and outlook snapshots; start their refreshers unless WEATHERPROOF_OFFLINE is set.
    refresher = alerts_store.start()
    outlook_refresher = outlook_store.start()
    crawl = crawler.start()      # Tavily Crawl: official pages, each source on its own cadence
    watcher = monitor.start()    # Tavily Monitor: news searches every MONITOR_CADENCE_MINUTES
    help_list = lists.start()    # Tavily List: rebuilds the help-centers list (needs Claude)
    try:
        yield
    finally:
        await lists.stop(help_list)
        await monitor.stop(watcher)
        await crawler.stop(crawl)
        await outlook_store.stop(outlook_refresher)
        await alerts_store.stop(refresher)


app = FastAPI(
    title="Weatherproof API",
    version="0.1.0",
    description="A live Claude + Tavily briefing (Tavily Crawl, Search, Monitor, List, Entity and Research), official alerts, hazard outlook, safe places, hazard zones and a disaster simulator for Seattle.",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins(),
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)
for module in (alerts, assistant, briefing, features, hazard, hazard_zones, live, outlook, safe_places, simulate, tavily):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok", "backendData": config.backend_data().exists()}
