"""Cloud pipeline — exactly one generation call per text query.

Built for `LLM_MODE=cloud`:

  - Classifier is the embedding classifier (B5) — no cloud round-trip.
  - Retrieval is the shared persistent-graph path (no LLM call).
  - Cost guard caps context size + output tokens before the call.
  - Generation is a single streamed call that emits a delimited
    ``<reasoning>…</reasoning>`` preamble followed by the answer; the
    delimiter is parsed live and reasoning is surfaced as STATUS lines so
    the UX still shows the "thinking" beat without a second call.

If the cost guard refuses the query outright (base prompt > MAX_INPUT_TOKENS)
we yield a clear STATUS message and stop, rather than silently proceeding.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
from typing import AsyncGenerator, Dict, List, Optional

from core.generation import (
    _format_chunk_context, _format_relationship_context,
)
from core.llm import Purpose, get_provider
from core.retrieval.web_fallback import run_fallback_pipeline
from infrastructure.cache_manager import CacheManager
from infrastructure.cost_guard import (
    BudgetExceededError, CostBudget, apply as apply_cost_guard,
    log_decision as log_cost_decision,
)
from infrastructure.validation import filter_toxicity

from .base import (
    QueryPipeline,
    Tier,
    check_response,
    classify,
    fetch_correction_pairs,
    is_injection,
    select_context,
)

logger = logging.getLogger(__name__)

REASONING_OPEN = "<reasoning>"
REASONING_CLOSE = "</reasoning>"
# Matches a complete tag pair if it arrived in a single chunk.
_INLINE_REASONING_RE = re.compile(
    r"<reasoning>(.*?)</reasoning>", re.DOTALL | re.IGNORECASE
)


def _build_prompt(
    query: str,
    chunks: List[Dict],
    *,
    community_summaries: List[str],
    subject_name: Optional[str],
    correction_pairs: List[Dict],
    show_reasoning: bool,
) -> str:
    """Single-call prompt used by the cloud pipeline.

    Asks the model to (optionally) emit a `<reasoning>…</reasoning>` block
    before the answer. We parse the delimiter live during streaming.
    """
    chunk_ctx = _format_chunk_context(chunks)
    rel_ctx = _format_relationship_context(chunks)

    relationship_section = (
        f"\nKnown Entity Relationships (from the knowledge graph):\n{rel_ctx}\n"
        if rel_ctx else ""
    )
    community_section = ""
    if community_summaries:
        joined = "\n\n".join(
            f"Community {i+1}: {s}" for i, s in enumerate(community_summaries)
        )
        community_section = (
            f"\nHigh-Level Topic Summaries (broad graph context):\n{joined}\n"
        )

    subject_section = ""
    if subject_name:
        subject_section = (
            f"\nIMPORTANT — Academic Discipline Context: the student is "
            f"studying **{subject_name}**. Interpret everything strictly "
            f"within {subject_name}.\n"
        )

    correction_section = ""
    if correction_pairs:
        lines = []
        for i, pair in enumerate(correction_pairs, 1):
            q = pair.get("query_text", "")
            corrected = pair.get("correction") or pair.get("response_text", "")
            if q and corrected:
                lines.append(
                    f"Example {i} — past question:\n{q}\n"
                    f"User-approved answer:\n{corrected}"
                )
        if lines:
            correction_section = (
                "\nPast user-approved answers on similar questions "
                "(mirror this style and accuracy):\n"
                + "\n\n".join(lines) + "\n"
            )

    reasoning_instruction = ""
    if show_reasoning:
        reasoning_instruction = (
            "\nBefore your answer, emit a brief reasoning block wrapped in "
            f"{REASONING_OPEN}…{REASONING_CLOSE} tags — three to five short "
            "lines explaining how you'll use the context. After the closing "
            "tag, write the answer normally. Do not repeat the reasoning in "
            "the answer."
        )

    return (
        "You are a knowledgeable academic tutor helping a student study. "
        "Answer the student's question using the provided context as your "
        "primary source.\n"
        f"{subject_section}{correction_section}{reasoning_instruction}\n"
        "Guidelines:\n"
        "1. Ground your answer in the provided context.\n"
        "2. If context is partial, extract what you can and indicate gaps.\n"
        "3. Use entity relationships and topic summaries if provided.\n"
        "4. Be thorough and clear. Use examples when helpful.\n"
        "5. Only say you cannot answer if the context is completely unrelated.\n\n"
        f"Provided Context:\n---\n{chunk_ctx}\n---\n"
        f"{relationship_section}{community_section}\n"
        f"Student's Question: {query}\n\nAnswer:"
    )


class _ReasoningSplitter:
    """Stateful splitter that converts inline `<reasoning>` tags into STATUS lines.

    Streamed text is fed in piece-by-piece via :meth:`feed`, which yields
    ``(kind, text)`` tuples. ``kind`` is ``"status"`` for reasoning content
    and ``"answer"`` for everything outside the tag pair.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._inside = False  # currently inside <reasoning>…
        self._emitted_open = False  # already seen at least one open tag

    def feed(self, piece: str):
        self._buffer += piece
        while True:
            if not self._inside:
                # Look for opening tag
                idx = self._buffer.lower().find(REASONING_OPEN)
                if idx == -1:
                    # No tag yet. But the buffer might end mid-tag — keep
                    # the last len(REASONING_OPEN)-1 chars around just in
                    # case so we don't emit the prefix early.
                    if not self._emitted_open and len(self._buffer) > len(REASONING_OPEN):
                        out = self._buffer[: -len(REASONING_OPEN)]
                        self._buffer = self._buffer[-len(REASONING_OPEN):]
                        if out:
                            yield ("answer", out)
                    elif self._emitted_open:
                        out, self._buffer = self._buffer, ""
                        if out:
                            yield ("answer", out)
                    return
                # Emit anything before the open tag as answer
                pre = self._buffer[:idx]
                self._buffer = self._buffer[idx + len(REASONING_OPEN):]
                self._inside = True
                self._emitted_open = True
                if pre.strip():
                    yield ("answer", pre)
            else:
                idx = self._buffer.lower().find(REASONING_CLOSE)
                if idx == -1:
                    # Stream as-is; keep the last bit in case the close
                    # tag is straddling.
                    if len(self._buffer) > len(REASONING_CLOSE):
                        out = self._buffer[: -len(REASONING_CLOSE)]
                        self._buffer = self._buffer[-len(REASONING_CLOSE):]
                        if out:
                            yield ("status", out)
                    return
                inner = self._buffer[:idx]
                self._buffer = self._buffer[idx + len(REASONING_CLOSE):]
                self._inside = False
                if inner.strip():
                    yield ("status", inner)

    def flush(self):
        if self._buffer:
            kind = "status" if self._inside else "answer"
            out, self._buffer = self._buffer, ""
            yield (kind, out)


class CloudPipeline(QueryPipeline):
    name = "cloud"

    async def run(  # type: ignore[override]
        self,
        query: str,
        subject_id: int,
        *,
        subject_name: Optional[str] = None,
        enable_cache: bool = False,
        enable_multi_hop: bool = False,
        photo_paths: Optional[List[str]] = None,
    ) -> AsyncGenerator[str, None]:
        logger.info("CloudPipeline: subject=%s", subject_id)
        show_reasoning = os.environ.get("CLOUD_SHOW_REASONING", "1") != "0"

        if is_injection(query):
            yield "I'm sorry, I cannot process this request."
            return

        has_photos = bool(photo_paths)
        tier = classify(query, has_photos)
        if enable_multi_hop and tier == Tier.SIMPLE:
            tier = Tier.COMPLEX

        if tier == Tier.IMAGE and has_photos:
            yield "STATUS: Image detected — analysing with vision model...\n"
            answer = await asyncio.to_thread(
                self._analyse_images_single_call, query, photo_paths, subject_name
            )
            yield "STATUS: Vision analysis complete.\n"
            yield answer
            return

        yield "STATUS: Checking cache...\n"
        cache = CacheManager(subject_id) if enable_cache else None
        if cache is not None:
            cached = cache.lookup(query)
            if cached is not None:
                yield "STATUS: Found cached answer, serving instantly.\n"
                yield cached
                return

        yield "STATUS: Searching knowledge base for relevant documents...\n"
        results, _, _ = await self._retrieve(query, subject_id)
        if results is None:
            logger.info("CloudPipeline: no local data, falling back to web")
            tavily_api_key = os.environ.get("TAVILY_API_KEY", "")
            async for chunk in run_fallback_pipeline(
                query, tavily_api_key,
                subject_id=subject_id, subject_name=subject_name,
            ):
                yield chunk
            return

        yield f"STATUS: Found {len(results)} candidate chunks from uploaded documents.\n"

        try:
            final_chunks, community_summaries = select_context(
                tier, results, subject_id
            )
        except Exception:
            logger.exception("Strategy dispatch failed; degrading to top-N")
            yield "STATUS: Graph strategy failed — falling back to top vector hits.\n"
            final_chunks, community_summaries = results[:5], []

        if community_summaries:
            yield (
                f"STATUS: Surfaced {len(community_summaries)} community summary "
                "as high-level context.\n"
            )

        yield f"STATUS: Query classified as {tier}.\n"

        correction_pairs = await fetch_correction_pairs(subject_id, query)

        # ---- Cost guard ----
        budget = CostBudget.from_env()
        # Build the prompt twice: once with chunks (to find the size), then
        # we let apply() drop chunks until it fits and we rebuild the
        # final prompt from the kept set.
        base_prompt = _build_prompt(
            query, [],
            community_summaries=community_summaries,
            subject_name=subject_name,
            correction_pairs=correction_pairs,
            show_reasoning=show_reasoning,
        )
        try:
            kept_chunks, est_tokens = apply_cost_guard(
                final_chunks, base_prompt, budget=budget,
            )
        except BudgetExceededError as exc:
            logger.warning("CloudPipeline: refusing query — %s", exc)
            yield (
                "STATUS: Query refused — prompt exceeds the configured "
                "input-token budget. Shorten the question or relax "
                "MAX_INPUT_TOKENS.\n"
            )
            return

        dropped = len(final_chunks) - len(kept_chunks)
        log_cost_decision(query, len(kept_chunks), dropped, est_tokens)
        if dropped:
            yield (
                f"STATUS: Cost guard kept {len(kept_chunks)} chunks "
                f"(dropped {dropped} to stay under the input-token budget).\n"
            )

        prompt = _build_prompt(
            query, kept_chunks,
            community_summaries=community_summaries,
            subject_name=subject_name,
            correction_pairs=correction_pairs,
            show_reasoning=show_reasoning,
        )

        # ---- Single streamed generation call ----
        provider = get_provider(Purpose.GENERATION)
        logger.info(
            "CloudPipeline: single call to %s (%s); ~%d input tokens; "
            "max_output=%d",
            type(provider).__name__, provider.model,
            est_tokens, budget.max_output_tokens,
        )

        emitted_status_header = False
        splitter = _ReasoningSplitter()
        answer_parts: List[str] = []
        source_texts = [c.get("text", "") for c in kept_chunks if c.get("text")]

        try:
            async for piece in provider.agenerate_stream(
                prompt,
                max_tokens=budget.max_output_tokens,
            ):
                for kind, text in splitter.feed(piece):
                    if kind == "status":
                        if not emitted_status_header:
                            yield "STATUS: Reasoning:\n"
                            emitted_status_header = True
                        for line in text.strip().split("\n"):
                            line = line.strip()
                            if line:
                                yield f"STATUS: {line}\n"
                    else:
                        clean = filter_toxicity(text)
                        answer_parts.append(clean)
                        yield clean
            for kind, text in splitter.flush():
                if kind == "status":
                    for line in text.strip().split("\n"):
                        line = line.strip()
                        if line:
                            yield f"STATUS: {line}\n"
                else:
                    clean = filter_toxicity(text)
                    answer_parts.append(clean)
                    yield clean
        except Exception as exc:
            logger.exception("CloudPipeline: generation failed")
            yield f"\n\nSTATUS: Generation failed: {exc}\n"
            return

        full_response = "".join(answer_parts)
        validation = check_response(query, full_response, source_texts)
        if cache is not None and validation["passed"]:
            cache.store(query, full_response)

    # ------------------------------------------------------------------
    # Image path — one vision call, bounded by the same guardrails.
    # ------------------------------------------------------------------

    @staticmethod
    def _analyse_images_single_call(
        query: str, photo_paths: List[str], subject_name: Optional[str]
    ) -> str:
        images: List[str] = []
        for p in photo_paths or []:
            if os.path.isfile(p):
                with open(p, "rb") as f:
                    images.append(base64.b64encode(f.read()).decode("utf-8"))
        if not images:
            return "I couldn't load the attached image(s). Please try uploading again."

        subject_ctx = ""
        if subject_name:
            subject_ctx = (
                f"\nThe student is studying **{subject_name}**. Interpret what "
                f"you see in the academic context of {subject_name}."
            )
        prompt = (
            f"You are an AI tutor helping a student with their studies.{subject_ctx}\n\n"
            f"The student has uploaded an image and asks: \"{query}\"\n\n"
            "Look at the image carefully and provide a detailed, helpful answer."
        )
        budget = CostBudget.from_env()
        try:
            provider = get_provider(Purpose.VISION)
            return provider.generate(
                prompt, images=images, max_tokens=budget.max_output_tokens,
            ) or "I wasn't able to analyze the image."
        except Exception as e:
            logger.warning("Vision analysis failed: %s", e)
            return f"Image analysis failed: {e}"
