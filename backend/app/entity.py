"""Tavily Entity: a profile of one organization or place (a shelter, a utility, an agency, a hospital).

Follows the tavily-entity skill:
1. Identify the entity first. The name is not the identity: search it, look for other organizations that use
   the same name, and accept one only when two identifiers agree (the name plus its own website domain). When
   more than one still fits, return the candidates and stop; never mix fields from two of them.
2. Read authoritative sources. Extract the entity's own pages (and an official profile) and fill each field from
   the page that owns the fact. A directory is only a lead. Every value cites a page we read; a field no page
   states stays empty and is listed under "unknown".
Claude Opus does the judging (step 1) and the reading (step 2); the citation checker drops any value whose
source id we did not supply.
"""

from __future__ import annotations

import asyncio
import time
from typing import Literal

from pydantic import BaseModel, Field

from . import llm, tavily_client

CACHE_SECONDS = 24 * 3600
FIELDS = ("website", "description", "operator", "address", "phone", "hours", "services", "eligibility",
          "accessibility")


class Candidate(BaseModel):
    name: str
    website: str
    differs_by: str = Field(description="What separates it from the other candidates.")


class Identification(BaseModel):
    status: Literal["identified", "ambiguous", "not_found"]
    name: str = Field(description="The entity's own name for itself, if identified.")
    entity_type: Literal["organization", "place", "agency", "company", "person"]
    identified_by: str = Field(description="The two identifiers that agree, e.g. the name plus its domain.")
    domain: str = Field(description="The entity's own website host, if identified, else empty.")
    read_urls: list[str] = Field(description="Up to 5 URLs from the results that own the facts: its own pages first.")
    candidates: list[Candidate] = Field(description="Only when ambiguous.")


class FieldValue(BaseModel):
    field: str
    value: str
    source_id: int


class Signal(BaseModel):
    date: str
    fact: str
    source_id: int


class Unknown(BaseModel):
    field: str
    tried: str


class Record(BaseModel):
    fields: list[FieldValue]
    recent_signals: list[Signal] = Field(description="At most five dated items, only if sources state them.")
    unknown: list[Unknown]


IDENTIFY = """You identify one entity from web search results. The name is not the identity.
- Accept an entity only when two identifiers agree: its name plus its own website domain (or an official
  profile it controls). One page mentioning the name is not identification.
- If more than one entity still fits (same name, different city, a product or place with that name), return
  status ambiguous with the candidates. Do not pick the one with more results.
- read_urls: the entity's own pages first, then an official government profile. A directory is only a lead.
- Use only the URLs in the results. Plain words."""

FILL = """You fill a profile of one identified entity from numbered sources. Rules:
- Fill a field only from a source that states it, and cite that source's id. A snippet is not enough for a
  number: prefer page text. The entity's own pages and official profiles outrank directories.
- Include a phone number or email only when a page shows it.
- A field no source states goes under unknown with what was tried. Never guess.
- When two authoritative pages disagree, keep the more direct one.
- Fields: """ + ", ".join(FIELDS) + """. Description is one or two sentences. Plain words, no markdown."""


_cache: dict[tuple, tuple[float, dict]] = {}


def _results_text(results: list[dict]) -> str:
    return "\n\n".join(f"- {r.get('title') or ''} | {r['url']}\n  {' '.join((r.get('content') or '').split())[:400]}"
                       for r in results)


async def profile(name: str, hint: str = "", website: str = "") -> dict:
    key = (name.strip().lower(), hint.strip().lower(), website.strip().lower())
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return {**hit[1], "cached": True}
    client = tavily_client.client()
    host = tavily_client.domain(website) if website else ""

    # 1. Search the name, with every identifier we have; look for collisions.
    queries = [f"{name} Seattle {hint}".strip(), f'"{name}"']
    if host:
        queries.append(f"{name} site:{host}")
    replies = await asyncio.gather(*(client.search(query=q, search_depth="advanced", max_results=10)
                                     for q in queries), return_exceptions=True)
    results, seen = [], set()
    for reply in replies:
        for r in ([] if isinstance(reply, BaseException) else reply.get("results", [])):
            if r.get("url") and r["url"] not in seen:
                seen.add(r["url"])
                results.append(r)
    if not results:
        return _done(key, {"status": "not_found", "query": name, "note": "Search returned nothing."})

    known = f"Known identifiers: {', '.join(filter(None, [hint, website])) or 'none'}."
    ident = await asyncio.to_thread(llm.parse, IDENTIFY,
                                    f"Entity: {name}\n{known}\n\nSearch results:\n{_results_text(results)}",
                                    Identification, effort="low")
    if ident.status != "identified":
        return _done(key, {"status": ident.status, "query": name,
                           "candidates": [c.model_dump() for c in ident.candidates], "model": llm.MODEL})

    # 2. Read the pages that own the facts (in one Extract call), then fill the record.
    urls = [u for u in ident.read_urls if u in seen][:5] or [r["url"] for r in results[:3]]
    pages: dict[str, str] = {}
    failed: list[str] = []
    try:
        body = await client.extract(urls=urls, extract_depth="advanced", format="text")
        pages = {p["url"]: " ".join((p.get("raw_content") or "").split())[:5000] for p in body.get("results", [])}
        failed = [f.get("url") for f in body.get("failed_results", [])]
    except Exception:  # noqa: BLE001 - fill from snippets instead
        failed = urls
    sources: list[dict] = []
    for url, text in pages.items():
        sources.append({"id": len(sources) + 1, "kind": "page", "title": url, "url": url, "text": text,
                        "site": tavily_client.domain(url)})
    for r in results:
        if r["url"] not in pages:
            sources.append({"id": len(sources) + 1, "kind": "snippet", "title": r.get("title") or r["url"],
                            "url": r["url"], "text": " ".join((r.get("content") or "").split())[:600],
                            "site": tavily_client.domain(r["url"])})
    record = await asyncio.to_thread(
        llm.parse, FILL, f"Entity: {ident.name} ({ident.entity_type}), identified by {ident.identified_by}.\n"
                         f"Today: {time.strftime('%Y-%m-%d')}\n\nSources:\n{llm.evidence(sources)}", Record)
    return _done(key, {"status": "identified", "query": name, **check(ident, record, sources), "pagesRead": list(pages),
                       "unreadPages": failed, "model": llm.MODEL})


def check(ident: Identification, record: Record, sources: list[dict]) -> dict:
    """Keep only values that cite a source we supplied; attach the source URL to each."""
    by_id = {s["id"]: s for s in sources}
    fields = [{"field": f.field, "value": f.value, "source": by_id[f.source_id]["url"]}
              for f in record.fields if f.source_id in by_id and f.value.strip()]
    filled = {f["field"] for f in fields}
    unknown = [u.model_dump() for u in record.unknown if u.field not in filled]
    dropped = [f.field for f in record.fields if f.source_id not in by_id]
    unknown += [{"field": f, "tried": "A value was offered without a source we supplied; removed."} for f in dropped]
    return {"name": ident.name, "type": ident.entity_type, "identifiedBy": ident.identified_by,
            "domain": ident.domain, "asOf": time.strftime("%Y-%m-%d"), "fields": fields,
            "signals": [{"date": s.date, "fact": s.fact, "source": by_id[s.source_id]["url"]}
                        for s in record.recent_signals[:5] if s.source_id in by_id],
            "unknown": unknown}


def _done(key: tuple, result: dict) -> dict:
    result = {**result, "cached": False}
    _cache[key] = (time.monotonic(), result)
    return result
