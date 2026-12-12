"""Check the Claude (LLM) path locally: credentials, the Opus model, structured output, and a full live briefing.

From the repo root, after putting ANTHROPIC_API_KEY in .env:

    .venv/bin/python backend/scripts/check_llm.py            # credentials + one small structured call
    .venv/bin/python backend/scripts/check_llm.py --briefing # also a full live briefing for downtown Seattle

Never prints the key. Exit code 0 only when every step passed.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dotenv import load_dotenv  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from app import config  # noqa: E402

load_dotenv(config.REPO / ".env")
os.environ.pop("WEATHERPROOF_OFFLINE", None)

from app import briefing, llm, tavily_client  # noqa: E402


class Ping(BaseModel):
    ok: bool
    city: str


def step(name: str, fn):
    t = time.monotonic()
    try:
        detail = fn()
    except Exception as exc:  # noqa: BLE001
        print(f"FAIL  {name}: {exc}")
        return False
    print(f"ok    {name} ({time.monotonic() - t:.1f}s){': ' + detail if detail else ''}")
    return True


def check_key():
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise RuntimeError("ANTHROPIC_API_KEY is empty: add it to .env (this file is git-ignored)")
    return f"key set ({len(key)} chars), model {llm.MODEL}"


def check_parse():
    out = llm.parse("Answer in the schema.", "Is Seattle a city? Give its name.", Ping, effort="low", max_tokens=2000)
    if not out.ok or "seattle" not in out.city.lower():
        raise RuntimeError(f"unexpected answer: {out}")
    return f"structured output parsed: {out.model_dump()}"


def check_briefing():
    from app.routers.briefing import live_briefing
    from app.routers.alerts import Location
    from fastapi import Response

    briefing._cache.clear()
    result = asyncio.run(live_briefing(Location(lat=47.6097, lng=-122.3422), Response()))
    cited = sum(len(s["sources"]) for s in result["sections"])
    used = [s["capability"] for s in result.get("stack", []) if s["used"]]
    print(f"      headline: {result['headline']}")
    return (f"status {result['status']}, {len(result['sections'])} sections, {cited} citations, "
            f"{result['droppedCitations']} dropped, Tavily: {', '.join(used) or 'none'}, model {result['model']}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--briefing", action="store_true", help="also build a full live briefing")
    args = ap.parse_args()
    ok = step("Claude credentials", check_key) and step("Claude Opus structured call", check_parse)
    print(f"info  Tavily: {tavily_client.off_reason() or 'on'}")
    if ok and args.briefing:
        ok = step("live briefing (Tavily + Claude)", check_briefing)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
