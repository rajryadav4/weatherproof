"""Tavily Extract and Research.

Extract reads the useful part of a page (reranked by a query) instead of the search snippet. Research runs Tavily's
multi-step research agent and returns a cited report; it takes a minute or more, so it is started here and polled.
"""

from __future__ import annotations

import os

from . import briefing, config

RESEARCH_MODEL = os.environ.get("RESEARCH_MODEL", "mini")  # mini | pro | auto


class TavilyUnavailable(RuntimeError):
    pass


def _client():
    key = briefing.tavily_key()
    if config.offline():
        raise TavilyUnavailable("Tavily is off in offline mode.")
    if not key:
        raise TavilyUnavailable("Tavily is not configured: set TAVILY_API_KEY.")
    from tavily import AsyncTavilyClient

    return AsyncTavilyClient(api_key=key)


async def extract(urls: list[str], query: str | None = None, chunks: int = 3) -> dict[str, str]:
    """{url: the page text most relevant to `query`}. Pages that fail to load are left out."""
    urls = [u for u in dict.fromkeys(urls) if u.startswith(("http://", "https://"))][:10]
    if not urls:
        return {}
    kwargs = {"query": query, "chunks_per_source": chunks} if query else {}
    body = await _client().extract(urls=urls, extract_depth="basic", format="text", **kwargs)
    return {r["url"]: (r.get("raw_content") or "")[:2500] for r in body.get("results", []) if r.get("url")}


async def start_research(question: str) -> str:
    body = await _client().research(input=question, model=RESEARCH_MODEL, citation_format="numbered")
    request_id = body.get("request_id")
    if not request_id:
        raise TavilyUnavailable("Tavily did not start the research.")
    return request_id


async def get_research(request_id: str) -> dict:
    body = await _client().get_research(request_id)
    sources = [{"title": s.get("title") or s.get("url"), "url": s.get("url")} for s in body.get("sources") or []
               if s.get("url")]
    return {"id": request_id, "status": body.get("status"), "report": body.get("content") if isinstance(body.get("content"), str) else None,
            "sources": sources[:20], "error": body.get("error")}
