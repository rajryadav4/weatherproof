"""Claude Opus, with structured output, for every piece of writing in the app (briefing, list rows, profiles).

BRIEFING_MODEL can pick another Opus release; anything else is ignored so a stray setting cannot silently
downgrade the writer. Credentials: ANTHROPIC_API_KEY or an `ant auth login` profile.
"""

from __future__ import annotations

import logging
import os
from typing import TypeVar

from pydantic import BaseModel

log = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"


def _opus(name: str | None) -> str:
    if name and name.startswith("claude-opus-"):
        return name
    if name:
        log.warning("BRIEFING_MODEL=%s is not a Claude Opus model; using %s", name, DEFAULT_MODEL)
    return DEFAULT_MODEL


MODEL = _opus(os.environ.get("BRIEFING_MODEL"))
EFFORT = os.environ.get("BRIEFING_EFFORT", "medium")

T = TypeVar("T", bound=BaseModel)


class LLMUnavailable(RuntimeError):
    """Claude cannot be reached or declines; routers turn it into a 503."""


def parse(system: str, prompt: str, schema: type[T], *, effort: str | None = None, max_tokens: int = 16000) -> T:
    """One Claude Opus call that returns `schema`. Blocking: call it with asyncio.to_thread."""
    import anthropic

    try:
        response = anthropic.Anthropic().beta.messages.parse(
            model=MODEL,
            max_tokens=max_tokens,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": effort or EFFORT},
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_format=schema,
        )
    except TypeError as exc:  # the SDK found no credentials at all
        raise LLMUnavailable("No Claude credentials: set ANTHROPIC_API_KEY in .env (or run `ant auth login`).") from exc
    except anthropic.AuthenticationError as exc:
        raise LLMUnavailable("Claude credentials are missing or invalid (set ANTHROPIC_API_KEY or run "
                             "`ant auth login`).") from exc
    except anthropic.RateLimitError as exc:
        raise LLMUnavailable("Claude is rate limited right now; try again in a minute.") from exc
    except anthropic.APIStatusError as exc:
        raise LLMUnavailable(f"Claude API error {exc.status_code}.") from exc
    except anthropic.APIConnectionError as exc:
        raise LLMUnavailable("Could not reach the Claude API.") from exc
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise LLMUnavailable("Claude could not write this answer.")
    return response.parsed_output


def evidence(sources: list[dict]) -> str:
    """Numbered sources as Claude reads them: [id] (kind, site, date) title / text."""
    def head(s: dict) -> str:
        meta = [s["kind"]] + [str(s[k]) for k in ("site", "topic", "published") if s.get(k)]
        return f"[{s['id']}] ({', '.join(meta)}) {s['title']}"

    return "\n\n".join(f"{head(s)}\n{s['text']}" for s in sources) or "No sources were found."
