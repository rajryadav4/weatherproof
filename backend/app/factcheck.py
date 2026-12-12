"""Rumor check: is something people are saying about a Seattle emergency true right now?

The fact-checking pattern common to Tavily apps (claim -> evidence -> verdict with receipts), tuned for
emergencies, where rumors spread faster than official updates ("the West Seattle Bridge is closed",
"tap water is unsafe", "the Fremont library is a cooling center today").

1. Evidence. Official sources first, then the web:
   - official alerts that cover the point (NWS, USGS, FEMA, Seattle Fire), when a point is given;
   - official pages the crawler (crawler.py) read in the last 7 days that share words with the claim;
   - two Tavily searches: the claim as news (last week) and the claim on the general web, both with official
     domains *preferred* (not forced), `max_age_hours=0`, advanced depth with chunks;
   - Tavily Extract reads the top official result in full (basic, then advanced).
2. Claude Opus judges the claim against the numbered evidence: a verdict, the evidence for and against (each
   citing a source id and quoting it), and what to do.
3. Check, in code, not in the prompt:
   - evidence citing a source we did not supply is dropped;
   - "true" or "false" needs an official source, or two independent sites, taking that side; otherwise the
     verdict becomes "unverified" and says why. A thin answer is labeled thin, never bluffed.
Results are cached for 10 minutes per claim and area.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Literal

from pydantic import BaseModel, Field

from . import crawler, llm, tavily_client, web_search

CACHE_SECONDS = 600
MAX_SOURCES = 18
Verdict = Literal["true", "false", "misleading", "outdated", "unverified"]

STOP = set("a an and are at be been by can for from has have in is it its near now of on or right so that the "
           "there this to today was were will with seattle i we you my our people saying heard".split())


class Evidence(BaseModel):
    source_id: int
    stance: Literal["supports", "contradicts", "context"]
    quote: str = Field(description="A short quote or close paraphrase from that source, under 200 characters.")


class Judgment(BaseModel):
    claim: str = Field(description="The claim restated as one checkable sentence.")
    verdict: Verdict
    summary: str = Field(description="One or two plain sentences: what the sources say, and as of when.")
    evidence: list[Evidence]
    what_to_do: str = Field(description="One practical sentence: what to do or where to check for updates.")


SYSTEM = """You check a rumor about an emergency in Seattle against numbered sources. Rules:
- Judge only from the sources. Never use memory for current conditions.
- verdict: true (sources confirm it is happening now), false (sources say it is not, or official sources
  directly contradict it), misleading (partly true, or true somewhere else / for fewer people), outdated (it was
  true but has ended or changed), unverified (sources do not settle it).
- Official alerts and official pages outrank news; news outranks other web pages. Prefer the newest source.
  Silence is not contradiction: if no source mentions it, the verdict is unverified.
- evidence: every source that takes a side, plus at most two for context. Cite its id, quote it briefly.
- what_to_do: practical and safe. If life is at risk, say to call 911. Plain words, no markdown."""


def keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9][a-z0-9'-]+", text.lower()) if w not in STOP and len(w) > 2}


def crawled_matches(claim: str, limit: int = 4) -> list[dict]:
    """Crawled official pages from the last week that share at least two words with the claim."""
    words = keywords(claim)
    need = min(2, len(words))
    if not need:
        return []
    scored = []
    for p in crawler.fresh_pages(None, days=7, limit=60):
        hits = len(words & keywords(f"{p['title']} {p['text']}"))
        if hits >= need:
            scored.append((hits, p))
    return [p for _, p in sorted(scored, key=lambda x: -x[0])[:limit]]


def search_params(claim: str, news: bool) -> dict:
    params = {"query": claim if "seattle" in claim.lower() else f"{claim} Seattle", "search_depth": "advanced",
              "max_results": 10, "max_age_hours": 0, "chunks_per_source": 3,
              "include_domains": web_search.ALL_OFFICIAL, "include_domains_mode": "prefer"}
    if news:
        params |= {"topic": "news", "time_range": "week"}
    else:
        params |= {"topic": "general", "time_range": "month", "country": "united states"}
    return params


def number_sources(alerts: list[dict], crawled: list[dict], web: list[dict]) -> list[dict]:
    sources: list[dict] = []

    def add(kind: str, title: str, url: str | None, text: str, published: str | None, site: str = "", official=True):
        if len(sources) < MAX_SOURCES:
            sources.append({"id": len(sources) + 1, "kind": kind, "title": title, "url": url, "text": text,
                            "published": published, "site": site or (tavily_client.domain(url) if url else ""),
                            "official": official})

    for a in alerts[:6]:
        add("official_alert", f"{a.get('sender') or a.get('source')}: {a['event']}", a.get("url"),
            " ".join(filter(None, [a.get("headline"), a.get("description"), a.get("instruction")]))[:900],
            a.get("effective"), site=a.get("sender") or a.get("source") or "")
    seen = set()
    for p in crawled:
        seen.add(p["url"])
        add("official_web", p["title"], p["url"], p["text"][:1500], p.get("published") or p.get("last_changed"),
            p.get("site", ""))
    for r in web:
        if r["url"] in seen:
            continue
        seen.add(r["url"])
        add("official_web" if r["official"] else "web", r["title"], r["url"], r["content"], r.get("published"),
            r.get("domain", ""), r["official"])
    return sources


async def gather_web(client, claim: str) -> tuple[list[dict], list[str]]:
    """Both searches, cleaned and ranked official-first, with the top official page read in full."""
    replies = await asyncio.gather(*(client.search(**search_params(claim, news)) for news in (True, False)),
                                   return_exceptions=True)
    notes = []
    raw = [("claim", r) for r in replies if not isinstance(r, BaseException)]
    if len(raw) < len(replies):
        notes.append("One web search failed.")
    best: dict[str, dict] = {}
    for _, body in raw:
        for r in body.get("results", []):
            url, score = r.get("url"), r.get("score")
            if not url or (score is not None and score < web_search.MIN_SCORE):
                continue
            if url not in best or (score or 0) > (best[url]["score"] or 0):
                best[url] = {"topic": "claim", "title": (r.get("title") or "").strip() or tavily_client.domain(url),
                             "url": url, "domain": tavily_client.domain(url), "official": web_search.is_official(url),
                             "content": " ".join((r.get("content") or "").split())[:web_search.CONTENT_CHARS],
                             "published": r.get("published_date"), "score": score}
    results = sorted(best.values(), key=lambda i: (not i["official"], -(i["score"] or 0)))[:12]
    top = next((r for r in results if r["official"]), None)
    if top:
        for depth in ("basic", "advanced"):
            try:
                body = await client.extract(urls=[top["url"]], extract_depth=depth, format="text", query=claim,
                                            chunks_per_source=3)
            except Exception:  # noqa: BLE001 - keep the snippet
                continue
            pages = body.get("results") or []
            if pages and (pages[0].get("raw_content") or "").strip():
                top["content"], top["read"] = " ".join(pages[0]["raw_content"].split())[:web_search.PAGE_CHARS], True
                break
        else:
            notes.append(f"Could not read {top['domain']} in full; its snippet was used.")
    return results, notes


def check(judgment: Judgment, sources: list[dict]) -> dict:
    """Drop uncited evidence; hold "true"/"false" to an official source or two independent sites."""
    by_id = {s["id"]: s for s in sources}
    evidence = [{"stance": e.stance, "quote": e.quote, "title": by_id[e.source_id]["title"],
                 "url": by_id[e.source_id]["url"], "site": by_id[e.source_id]["site"],
                 "official": by_id[e.source_id]["official"], "kind": by_id[e.source_id]["kind"],
                 "published": by_id[e.source_id]["published"]}
                for e in judgment.evidence if e.source_id in by_id]
    dropped = len(judgment.evidence) - len(evidence)
    verdict, note = judgment.verdict, None
    side = {"true": "supports", "false": "contradicts"}.get(verdict)
    if side:
        backing = [e for e in evidence if e["stance"] == side]
        sites = {e["site"] for e in backing}
        if not any(e["official"] for e in backing) and len(sites) < 2:
            verdict = "unverified"
            note = (f"Claude leaned “{judgment.verdict}”, but only {len(sites)} non-official site backs that, "
                    "so it is marked unverified.")
    taking_side = {e["site"] for e in evidence if e["stance"] != "context"}
    return {"claim": judgment.claim, "verdict": verdict, "summary": judgment.summary, "whatToDo": judgment.what_to_do,
            "evidence": evidence, "downgraded": note, "droppedEvidence": dropped,
            "grounding": {"independentSites": len(taking_side),
                          "official": sum(1 for e in evidence if e["official"] and e["stance"] != "context"),
                          "sourcesRead": len(sources)}}


_cache: dict[tuple, tuple[float, dict]] = {}


async def check_claim(claim: str, alerts: list[dict] | None = None, area_key: str = "") -> dict:
    claim = " ".join(claim.split())
    key = (claim.lower(), area_key)
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < CACHE_SECONDS:
        return {**hit[1], "cached": True}
    client = tavily_client.client()
    crawled = crawled_matches(claim)
    web, notes = await gather_web(client, claim)
    sources = number_sources(alerts or [], crawled, web)
    if not sources:
        result = {"claim": claim, "verdict": "unverified", "summary": "No official alert, official page or web "
                  "source mentions this.", "whatToDo": "Check alert.seattle.gov and local news, and call 911 if "
                  "anyone is in danger.", "evidence": [], "downgraded": None, "droppedEvidence": 0,
                  "grounding": {"independentSites": 0, "official": 0, "sourcesRead": 0}}
    else:
        prompt = (f"Rumor: {claim}\nNow: {time.strftime('%Y-%m-%d %H:%M')} (Seattle)\n\n"
                  f"Sources:\n{llm.evidence(sources)}")
        judgment = await asyncio.to_thread(llm.parse, SYSTEM, prompt, Judgment, effort="low", max_tokens=4000)
        result = check(judgment, sources)
    result |= {"query": claim, "asOf": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "note": " ".join(notes) or None,
               "stack": {"alerts": len(alerts or []), "crawled": len(crawled), "web": len(web)}, "model": llm.MODEL,
               "cached": False}
    _cache[key] = (time.monotonic(), result)
    return result
