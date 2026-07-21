"""Abstract pipeline + the shared (mode-agnostic) steps.

A ``QueryPipeline`` is one async generator that streams strings back to the
SSE response. Mode-specific behaviour (how reasoning is surfaced, how many
LLM calls are spent) lives in subclasses. Retrieval, classification,
validation, and cache are *identical* across modes and are implemented as
plain functions below.
"""
from __future__ import annotations

import asyncio
import logging
import time
from abc import ABC, abstractmethod
from typing import AsyncGenerator, Dict, List, Optional, Tuple

from core.retrieval import vector_search, graph_traversal
from core.retrieval.classifier import classify as classify_query_complexity
from infrastructure.cache_manager import CacheManager
from infrastructure.feedback_loop import (
    get_correction_pairs,
    get_low_quality_chunks,
)
from infrastructure.validation import (
    detect_prompt_injection,
    validate_response,
)

logger = logging.getLogger(__name__)

PIPELINE_TIMEOUT_SECONDS = 180
OLLAMA_TIMEOUT_SECONDS = 60


# ---------------------------------------------------------------------------
# Complexity tiers
# ---------------------------------------------------------------------------

class Tier:
    SIMPLE = "SIMPLE"
    MODERATE = "MODERATE"
    COMPLEX = "COMPLEX"
    IMAGE = "IMAGE"


# Keywords that hint the user is asking about an image; image detection is
# the only signal that overrides the embedding classifier (an attached photo
# is also a hard override).
_IMAGE_SIGNALS = [
    "image", "picture", "photo", "screenshot", "diagram",
    "what is this", "what does this show", "what do you see",
    "describe this", "what's in the", "look at",
    "this picture", "this image", "this photo", "this screenshot",
    "uploaded image", "uploaded photo", "attached",
]


def classify(query: str, has_photos: bool) -> str:
    """Return the complexity tier for *query*. Mode-agnostic."""
    if has_photos:
        return Tier.IMAGE
    lo = query.lower()
    for signal in _IMAGE_SIGNALS:
        if signal in lo:
            return Tier.IMAGE
    return classify_query_complexity(query)


# ---------------------------------------------------------------------------
# Strategy dispatch (uses the persistent per-subject graph; see B4)
# ---------------------------------------------------------------------------

def _is_summary(chunk: Dict) -> bool:
    return chunk.get("source") == "__community_summary__"


def _split_summaries(results: List[Dict]) -> Tuple[List[Dict], List[Dict]]:
    regular: List[Dict] = []
    summaries: List[Dict] = []
    for r in results:
        (summaries if _is_summary(r) else regular).append(r)
    return regular, summaries


def select_context(
    tier: str, results: List[Dict], subject_id: int
) -> Tuple[List[Dict], List[str]]:
    """Pick chunks + (for COMPLEX) community summary texts."""
    regular, summary_chunks = _split_summaries(results)

    if tier == Tier.SIMPLE:
        return regular[:5], []

    entity_ids = vector_search.extract_entity_ids(regular[:5])
    depth = 1 if tier == Tier.MODERATE else 2
    expanded = graph_traversal.expand_via_persistent_graph(
        subject_id, entity_ids, regular, depth=depth
    )

    seen_texts: set = set()
    merged: List[Dict] = []
    for chunk in regular[:5] + expanded:
        text = chunk.get("text", "")
        if text not in seen_texts:
            seen_texts.add(text)
            merged.append(chunk)

    summary_texts: List[str] = []
    if tier == Tier.COMPLEX:
        for s in summary_chunks[:5]:
            text = s.get("text", "").strip()
            if text:
                summary_texts.append(text)

    return merged, summary_texts


# ---------------------------------------------------------------------------
# Feedback-loop hooks (B6) — async to honour aiosqlite
# ---------------------------------------------------------------------------

async def fetch_low_quality_sources(subject_id: int) -> List[str]:
    try:
        flagged = await get_low_quality_chunks(subject_id)
        return [row["chunk_source"] for row in flagged if row.get("chunk_source")]
    except Exception as e:
        logger.warning("Feedback low-quality lookup failed: %s", e)
        return []


async def fetch_correction_pairs(subject_id: int, query: str) -> List[Dict]:
    try:
        all_pairs = await get_correction_pairs(subject_id)
    except Exception as e:
        logger.warning("Correction-pair lookup failed: %s", e)
        return []
    if not all_pairs:
        return []
    return await asyncio.to_thread(_rank_pairs, query, all_pairs, 3)


_EMB = None


def _rank_pairs(query: str, pairs: List[Dict], top_k: int) -> List[Dict]:
    global _EMB
    try:
        if _EMB is None:
            from sentence_transformers import SentenceTransformer
            _EMB = SentenceTransformer("all-MiniLM-L6-v2")
        import numpy as np
        texts = [p.get("query_text", "") for p in pairs]
        embeddings = _EMB.encode([query] + texts, normalize_embeddings=True)
        sims = embeddings[1:] @ embeddings[0]
        order = np.argsort(-sims)[:top_k]
        return [pairs[int(i)] for i in order]
    except Exception as e:
        logger.warning("Could not rank correction pairs: %s", e)
        return pairs[:top_k]


# ---------------------------------------------------------------------------
# Search (synchronous, dispatched via asyncio.to_thread by callers)
# ---------------------------------------------------------------------------

def run_search(query: str, subject_id: int, low_quality_sources: List[str]) -> List[Dict]:
    return vector_search.search(
        query, subject_id, low_quality_sources=low_quality_sources
    )


# ---------------------------------------------------------------------------
# Validation (heuristic, no LLM call)
# ---------------------------------------------------------------------------

def check_response(query: str, response: str, source_texts: List[str]) -> Dict:
    return validate_response(query, response, source_texts)


def is_injection(query: str) -> bool:
    return bool(detect_prompt_injection(query))


# ---------------------------------------------------------------------------
# Pipeline base class
# ---------------------------------------------------------------------------

class QueryPipeline(ABC):
    """One async generator yielding STATUS lines + answer chunks."""

    name: str = "base"

    @abstractmethod
    async def run(
        self,
        query: str,
        subject_id: int,
        *,
        subject_name: Optional[str] = None,
        enable_cache: bool = False,
        enable_multi_hop: bool = False,
        photo_paths: Optional[List[str]] = None,
    ) -> AsyncGenerator[str, None]:
        """Yield STATUS lines (`STATUS: ...\\n`) and answer text fragments."""
        if False:
            yield ""  # pragma: no cover — make the type checker happy

    async def stream_with_timeout(
        self,
        query: str,
        subject_id: int,
        **kwargs,
    ) -> AsyncGenerator[str, None]:
        """Wrap :meth:`run` with the global pipeline timeout."""
        inner = self.run(query, subject_id, **kwargs).__aiter__()
        start = time.monotonic()
        try:
            while True:
                remaining = PIPELINE_TIMEOUT_SECONDS - (time.monotonic() - start)
                if remaining <= 0:
                    yield "STATUS: Pipeline timed out — please try again.\n"
                    return
                try:
                    chunk = await asyncio.wait_for(
                        inner.__anext__(), timeout=remaining
                    )
                except StopAsyncIteration:
                    return
                yield chunk
        except asyncio.TimeoutError:
            yield "STATUS: Pipeline timed out — please try again.\n"
        except Exception:
            logger.exception("%s pipeline: unhandled error", self.name)
            yield "STATUS: An internal error occurred. Please try again.\n"

    # ------------------------------------------------------------------
    # Shared helpers reused by concrete pipelines
    # ------------------------------------------------------------------

    async def _retrieve(
        self,
        query: str,
        subject_id: int,
    ) -> Tuple[Optional[List[Dict]], List[str], List[str]]:
        """Run feedback lookup + vector search.

        Returns ``(results | None, low_quality_sources, correction_pairs)``.
        ``results is None`` means we should fall back to the web pipeline.
        """
        low_quality_sources = await fetch_low_quality_sources(subject_id)
        if low_quality_sources:
            logger.info(
                "%s: demoting %d low-quality source(s)",
                self.name, len(low_quality_sources),
            )

        def _search():
            return run_search(query, subject_id, low_quality_sources)

        try:
            results = await asyncio.to_thread(_search)
            if not results:
                raise ValueError("empty results")
            return results, low_quality_sources, []  # correction pairs added later
        except (ValueError, FileNotFoundError):
            return None, low_quality_sources, []
