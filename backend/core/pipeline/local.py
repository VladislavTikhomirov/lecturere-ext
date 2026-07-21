"""Local pipeline — preserves the multi-call experience.

Behaviour mirrors what `core.retrieval.router._route_query_inner` did
pre-Stage-D: separate think-aloud Ollama call streamed as STATUS lines,
followed by a streamed generation call. Compute is free on Ollama so there
is no incentive to collapse calls.
"""
from __future__ import annotations

import asyncio
import base64
import logging
import os
from typing import AsyncGenerator, Dict, List, Optional

from core.llm import Purpose, get_provider
from core.retrieval.web_fallback import run_fallback_pipeline
from infrastructure.cache_manager import CacheManager
from infrastructure.validation import filter_toxicity

from .base import (
    OLLAMA_TIMEOUT_SECONDS,
    QueryPipeline,
    Tier,
    check_response,
    classify,
    fetch_correction_pairs,
    is_injection,
    select_context,
)

logger = logging.getLogger(__name__)


def _load_images_as_base64(photo_paths: List[str]) -> List[str]:
    images: List[str] = []
    for p in photo_paths or []:
        if os.path.isfile(p):
            with open(p, "rb") as f:
                images.append(base64.b64encode(f.read()).decode("utf-8"))
    return images


class LocalPipeline(QueryPipeline):
    name = "local"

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
        logger.info("LocalPipeline: subject=%s", subject_id)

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
                self._analyse_images, query, photo_paths, subject_name
            )
            yield "STATUS: Vision analysis complete.\n"
            yield answer
            return

        # --- Semantic cache ---
        yield "STATUS: Checking cache...\n"
        cache = CacheManager(subject_id) if enable_cache else None
        if cache is not None:
            cached = cache.lookup(query)
            if cached is not None:
                yield "STATUS: Found cached answer, serving instantly.\n"
                yield cached
                return

        # --- Retrieval (shared) ---
        yield "STATUS: Searching knowledge base for relevant documents...\n"
        results, _, _ = await self._retrieve(query, subject_id)
        if results is None:
            logger.info("LocalPipeline: no local data, falling back to web")
            tavily_api_key = os.environ.get("TAVILY_API_KEY", "")
            async for chunk in run_fallback_pipeline(
                query, tavily_api_key,
                subject_id=subject_id, subject_name=subject_name,
            ):
                yield chunk
            return

        yield f"STATUS: Found {len(results)} candidate chunks from uploaded documents.\n"

        # --- Strategy dispatch (shared) ---
        try:
            final_chunks, community_summaries = select_context(tier, results, subject_id)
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
        yield f"STATUS: Selected {len(final_chunks)} chunks as context for the answer.\n"

        # --- Separate think-aloud call (the UX feature for local mode) ---
        yield "STATUS: Thinking through the question...\n"
        reasoning = await asyncio.to_thread(
            self._think_aloud, query, final_chunks, subject_name
        )
        if reasoning:
            for line in reasoning.strip().split("\n"):
                line = line.strip()
                if line:
                    yield f"STATUS: {line}\n"

        # --- Generate (streamed) ---
        correction_pairs = await fetch_correction_pairs(subject_id, query)

        from core.generation import generate_response

        yield "STATUS: Writing answer...\n"
        source_texts = [c.get("text", "") for c in final_chunks if c.get("text")]
        response_parts: List[str] = []
        gen_iter = generate_response(
            query,
            final_chunks,
            community_summaries=community_summaries,
            subject_name=subject_name,
            correction_pairs=correction_pairs,
        )

        def _next_chunk(it):
            try:
                return next(it)
            except StopIteration:
                return None

        while True:
            chunk = await asyncio.to_thread(_next_chunk, gen_iter)
            if chunk is None:
                break
            clean = filter_toxicity(chunk)
            response_parts.append(clean)
            yield clean

        full_response = "".join(response_parts)
        validation = check_response(query, full_response, source_texts)
        if cache is not None and validation["passed"]:
            cache.store(query, full_response)

    # ------------------------------------------------------------------
    # Sub-calls (kept here so the cloud pipeline doesn't inherit them).
    # ------------------------------------------------------------------

    @staticmethod
    def _think_aloud(query: str, chunks: List[Dict], subject_name: Optional[str]) -> str:
        sources = set()
        concepts = set()
        for c in chunks[:5]:
            sources.add(c.get("source", "unknown"))
            for concept in c.get("concepts", [])[:3]:
                concepts.add(concept)
        source_list = ", ".join(sources) if sources else "none"
        concept_list = ", ".join(list(concepts)[:10]) if concepts else "none"
        subject_ctx = ""
        if subject_name:
            subject_ctx = (
                f"\nIMPORTANT: the student is studying **{subject_name}**. "
                f"Interpret the question strictly within {subject_name}."
            )
        prompt = (
            "You are an internal reasoning module. Think step-by-step about "
            "how to answer the user's question given the retrieved context. "
            "Be concise — 3 to 5 short bullet points, each starting with a dash.\n"
            f"{subject_ctx}\n\n"
            f"User question: \"{query}\"\n"
            f"Retrieved sources: {source_list}\n"
            f"Key concepts found: {concept_list}\n"
            f"Number of context chunks: {len(chunks)}\n\n"
            "Think through:\n"
            "- What the user is really asking\n"
            "- Which retrieved concepts are most relevant\n"
            "- Approach to answering\n"
            "- Gaps in the context"
        )
        try:
            provider = get_provider(Purpose.THINKING)
            return provider.generate(prompt, timeout=OLLAMA_TIMEOUT_SECONDS)
        except Exception as e:
            logger.warning("Think-aloud failed (non-fatal): %s", e)
            return ""

    @staticmethod
    def _analyse_images(
        query: str, photo_paths: List[str], subject_name: Optional[str]
    ) -> str:
        images = _load_images_as_base64(photo_paths)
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
        try:
            provider = get_provider(Purpose.VISION)
            result = provider.generate(
                prompt, images=images, timeout=OLLAMA_TIMEOUT_SECONDS
            )
            return result or "I wasn't able to analyze the image."
        except Exception as e:
            logger.warning("Vision analysis failed: %s", e)
            return f"Image analysis failed: {e}"
