"""Cost guardrails for cloud LLM calls (Stage C / C2).

The cloud pipeline can fire multiple chunks of context + a streamed answer
against a paid API. Without bounds, one runaway loop or one huge PDF can
produce a surprise bill. This module enforces:

  - ``MAX_CONTEXT_CHUNKS`` — hard cap on number of retrieved chunks handed
    to generation.
  - ``MAX_INPUT_TOKENS`` — cap on the full prompt (system + chunks + query).
    If the budget is exceeded, the **lowest-ranked chunks are dropped** until
    we're under budget. If still over after dropping everything except the
    query, we raise so the caller can refuse cleanly.
  - ``MAX_OUTPUT_TOKENS`` — cap returned to the LLM call site so it can pass
    ``max_tokens`` straight through to the provider.

Token counting uses a 4-characters-per-token heuristic. Not exact, but
deliberately conservative — we use it as a *budget*, not a meter. If you
need precise accounting, swap in ``tiktoken`` / Anthropic's tokeniser here.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Tuple

logger = logging.getLogger(__name__)


# 4 chars per token is a conservative-ish heuristic across English text and
# code (real ratio is ~3.5-4.5 for Latin scripts).
_CHARS_PER_TOKEN = 4


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        v = int(raw)
        return v if v > 0 else default
    except ValueError:
        logger.warning("%s=%r is not an integer; using default %d", name, raw, default)
        return default


@dataclass(frozen=True)
class CostBudget:
    max_context_chunks: int
    max_input_tokens: int
    max_output_tokens: int

    @classmethod
    def from_env(cls) -> "CostBudget":
        return cls(
            max_context_chunks=_env_int("MAX_CONTEXT_CHUNKS", 12),
            max_input_tokens=_env_int("MAX_INPUT_TOKENS", 8000),
            max_output_tokens=_env_int("MAX_OUTPUT_TOKENS", 1024),
        )


class BudgetExceededError(RuntimeError):
    """Raised when no amount of truncation will get a query under budget."""


def estimate_tokens(text: str) -> int:
    """Conservative token count: ``ceil(len(text) / 4)``."""
    if not text:
        return 0
    return (len(text) + _CHARS_PER_TOKEN - 1) // _CHARS_PER_TOKEN


def _chunk_token_cost(chunk: Dict) -> int:
    """Tokens contributed by one retrieved chunk when formatted in a prompt."""
    text = chunk.get("text", "") or ""
    title = chunk.get("title", "") or ""
    # Match the rough format used in core.generation._format_chunk_context.
    return estimate_tokens(f"[N] Source Title: {title}\nContent: {text}")


def apply(
    chunks: List[Dict],
    base_prompt_text: str,
    *,
    budget: Optional[CostBudget] = None,
) -> Tuple[List[Dict], int]:
    """Trim ``chunks`` to stay within ``budget``.

    *base_prompt_text* is the non-chunk portion of the prompt (system
    instructions, query, etc.) — we count its tokens up front and only spend
    what's left on chunks.

    Returns ``(kept_chunks, estimated_input_tokens)``. Raises
    :class:`BudgetExceededError` if even zero chunks would exceed
    ``max_input_tokens`` (i.e. the base prompt alone is too big).
    """
    budget = budget or CostBudget.from_env()

    base_cost = estimate_tokens(base_prompt_text)
    if base_cost > budget.max_input_tokens:
        raise BudgetExceededError(
            f"base prompt is {base_cost} tokens, over budget of "
            f"{budget.max_input_tokens} before any context is added"
        )

    capped = chunks[: budget.max_context_chunks]
    if len(chunks) > budget.max_context_chunks:
        logger.info(
            "cost_guard: capping %d chunks -> %d (MAX_CONTEXT_CHUNKS)",
            len(chunks), budget.max_context_chunks,
        )

    # Drop lowest-ranked chunks until we fit. Vector results are already
    # ordered best-first, and graph expansion preserves that order, so the
    # tail is the cheapest to lose.
    kept: List[Dict] = list(capped)
    while kept:
        running = base_cost + sum(_chunk_token_cost(c) for c in kept)
        if running <= budget.max_input_tokens:
            return kept, running
        kept.pop()  # drop the lowest-ranked remaining chunk

    # Nothing left and we're still over => base prompt was right at the edge.
    # We already validated base_cost above so this is unreachable, but guard
    # it explicitly so a future refactor can't quietly create the bug.
    raise BudgetExceededError(
        "even with zero context chunks the prompt exceeds MAX_INPUT_TOKENS"
    )


def log_decision(query: str, kept: int, dropped: int, est_tokens: int) -> None:
    logger.info(
        "cost_guard: query=%r kept=%d chunks dropped=%d est_input_tokens=%d",
        (query[:60] + "...") if len(query) > 60 else query, kept, dropped, est_tokens,
    )
