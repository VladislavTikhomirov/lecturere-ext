import asyncio
import base64
import logging
import os
import time
from typing import AsyncGenerator, Dict, List, Optional

from core.llm import Purpose, get_provider
from core.retrieval import classifier as query_classifier
from core.retrieval import vector_search, graph_traversal
from core.retrieval.web_fallback import run_fallback_pipeline
from infrastructure.cache_manager import CacheManager
from infrastructure.feedback_loop import (
    get_correction_pairs,
    get_low_quality_chunks,
)
from infrastructure.persistent_graph import load_subject_graph
from infrastructure.validation import (
    detect_prompt_injection,
    filter_toxicity,
    validate_response,
)

logger = logging.getLogger(__name__)

# Bounds for blocking LLM calls so a hung model doesn't wedge the pipeline.
OLLAMA_TIMEOUT_SECONDS = 60
PIPELINE_TIMEOUT_SECONDS = 180


# ---------------------------------------------------------------------------
# Query complexity classification
# ---------------------------------------------------------------------------

class QueryComplexity:
    SIMPLE = "SIMPLE"           # Direct factual lookup  ->  vector search only
    MODERATE = "MODERATE"       # Needs context expansion ->  vector + graph
    COMPLEX = "COMPLEX"         # Multi-hop / analytical  ->  vector + graph + community
    IMAGE = "IMAGE"             # Image analysis          ->  vision model
    WEB_REQUIRED = "WEB_REQUIRED"  # No local data         ->  web fallback


# Keywords that hint the user is asking about an image/photo
_IMAGE_SIGNALS = [
    "image", "picture", "photo", "screenshot", "diagram",
    "what is this", "what does this show", "what do you see",
    "describe this", "what's in the", "look at",
    "this picture", "this image", "this photo", "this screenshot",
    "uploaded image", "uploaded photo", "attached",
]


def classify_query(query: str, has_photos: bool = False) -> str:
    """Classify a query's complexity. Delegates to :mod:`core.retrieval.classifier`."""
    # Image detection bypasses the semantic classifier — explicit signal wins.
    if has_photos:
        return QueryComplexity.IMAGE
    q_lower = query.lower()
    for signal in _IMAGE_SIGNALS:
        if signal in q_lower:
            return QueryComplexity.IMAGE
    return query_classifier.classify(query)


# ---------------------------------------------------------------------------
# Retrieval strategies
# ---------------------------------------------------------------------------

# Cached embedder for ranking correction pairs (B6).
_FEEDBACK_EMBEDDER = None


def _rank_correction_pairs(
    query: str, pairs: List[Dict], top_k: int = 3
) -> List[Dict]:
    """Return the *top_k* correction pairs most semantically similar to *query*.

    On embedding-model failure (offline tests, missing model) we return the
    first ``top_k`` entries as a safe fallback.
    """
    global _FEEDBACK_EMBEDDER
    if not pairs:
        return []
    try:
        if _FEEDBACK_EMBEDDER is None:
            from sentence_transformers import SentenceTransformer

            _FEEDBACK_EMBEDDER = SentenceTransformer("all-MiniLM-L6-v2")
        import numpy as np

        texts = [p.get("query_text", "") for p in pairs]
        embeddings = _FEEDBACK_EMBEDDER.encode(
            [query] + texts, normalize_embeddings=True
        )
        q_emb = embeddings[0]
        sims = embeddings[1:] @ q_emb
        order = np.argsort(-sims)[:top_k]
        return [pairs[int(i)] for i in order]
    except Exception as e:
        logger.warning("Could not rank correction pairs: %s", e)
        return pairs[:top_k]


def _is_community_summary(chunk: Dict) -> bool:
    return chunk.get("source") == "__community_summary__"


def _split_summaries(results: List[Dict]) -> tuple:
    """Partition results into (regular chunks, community summary chunks)."""
    regular: List[Dict] = []
    summaries: List[Dict] = []
    for r in results:
        (summaries if _is_community_summary(r) else regular).append(r)
    return regular, summaries


def _vector_only(query: str, results: List[Dict], top_k: int = 5) -> List[Dict]:
    """SIMPLE strategy: return the top-k vector-search hits directly."""
    regular, _ = _split_summaries(results)
    return regular[:top_k]


def _vector_plus_graph(
    query: str,
    results: List[Dict],
    subject_id: int,
    top_k: int = 10,
) -> List[Dict]:
    """Local tier (B4): vector hits + entity-id bridge into the **persistent** graph."""
    regular, _ = _split_summaries(results)

    entity_ids = vector_search.extract_entity_ids(regular[:5])
    expanded = graph_traversal.expand_via_persistent_graph(
        subject_id, entity_ids, regular, depth=1
    )

    seen_texts = set()
    merged: List[Dict] = []
    for chunk in regular[:5] + expanded:
        text = chunk.get("text", "")
        if text not in seen_texts:
            seen_texts.add(text)
            merged.append(chunk)
    return merged[:top_k]


def _vector_graph_community(
    query: str,
    results: List[Dict],
    subject_id: int,
) -> tuple:
    """Global tier (B4): persistent graph expansion + community summary surfacing.

    Returns ``(context_chunks, community_summary_strings)`` — summaries are
    handed to generation as a dedicated high-level context block.
    """
    regular, summary_chunks = _split_summaries(results)

    entity_ids = vector_search.extract_entity_ids(regular[:5])
    expanded = graph_traversal.expand_via_persistent_graph(
        subject_id, entity_ids, regular, depth=2
    )

    seen_texts = set()
    merged: List[Dict] = []
    for chunk in regular[:5] + expanded:
        text = chunk.get("text", "")
        if text not in seen_texts:
            seen_texts.add(text)
            merged.append(chunk)

    summary_texts = []
    for s in summary_chunks[:5]:
        text = s.get("text", "").strip()
        if text:
            summary_texts.append(text)

    return merged, summary_texts


# ---------------------------------------------------------------------------
# Think-aloud reasoning (lightweight LLM introspection)
# ---------------------------------------------------------------------------

def _think_aloud(query: str, chunks: List[Dict], subject_name: Optional[str] = None) -> str:
    """
    Asks a lightweight LLM to briefly reason about the query and the
    retrieved context — producing a visible "thought train" for the user.
    """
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
        subject_ctx = f"""
IMPORTANT: The user is studying **{subject_name}**. Interpret their question strictly within the context of {subject_name}. For example, "transformer" means very different things in Art (Transformers franchise/robots), Physics (electrical device), and Computer Science (neural network architecture). Always answer from the perspective of {subject_name}."""

    prompt = f"""You are an internal reasoning module. Think step-by-step about how to answer the user's question given the retrieved context. Be concise — 3 to 5 short bullet points.
{subject_ctx}

Format each thought as a single line starting with a dash (-).

User question: "{query}"
Subject/discipline: {subject_name or "unknown"}

Retrieved from sources: {source_list}
Key concepts found: {concept_list}
Number of context chunks: {len(chunks)}

Think through:
- What the user is really asking, given they are studying {subject_name or "this subject"}
- Which retrieved concepts are most relevant
- What approach to take when answering
- Any gaps in the context"""

    try:
        provider = get_provider(Purpose.THINKING)
        return provider.generate(prompt, timeout=OLLAMA_TIMEOUT_SECONDS)
    except Exception as e:
        logger.warning("Think-aloud failed (non-fatal): %s", e)
        return ""


# ---------------------------------------------------------------------------
# Vision analysis (image queries)
# ---------------------------------------------------------------------------

def _load_images_as_base64(photo_paths: List[str]) -> List[str]:
    """Read image files from disk and return base64-encoded strings."""
    images = []
    for p in photo_paths:
        if os.path.isfile(p):
            with open(p, "rb") as f:
                images.append(base64.b64encode(f.read()).decode("utf-8"))
    return images


def _analyse_images(
    query: str,
    photo_paths: List[str],
    subject_name: Optional[str] = None,
) -> str:
    """
    Use a vision-capable LLM to describe / answer questions about images.
    Returns the full response text.
    """
    images_b64 = _load_images_as_base64(photo_paths)
    if not images_b64:
        return "I couldn't load the attached image(s). Please try uploading again."

    subject_ctx = ""
    if subject_name:
        subject_ctx = (
            f"\nThe student is studying **{subject_name}**. Interpret everything "
            f"you see in the image within the academic context of {subject_name}."
        )

    prompt = (
        f"You are an AI tutor helping a student with their studies.{subject_ctx}\n\n"
        f"The student has uploaded an image and asks: \"{query}\"\n\n"
        "Look at the image carefully and provide a detailed, helpful answer. "
        "If the image contains text, diagrams, equations, or charts, describe and explain them. "
        "If it's a photo, describe what you see and how it relates to the student's question."
    )

    try:
        provider = get_provider(Purpose.VISION)
        result = provider.generate(
            prompt, images=images_b64, timeout=OLLAMA_TIMEOUT_SECONDS
        )
        return result or "I wasn't able to analyze the image."
    except Exception as e:
        logger.warning("Vision analysis failed: %s", e)
        return f"Image analysis failed: {e}"


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

async def _route_query_inner(
    query: str,
    subject_id: int,
    subject_name: Optional[str],
    enable_cache: bool,
    enable_multi_hop: bool,
    photo_paths: Optional[List[str]],
) -> AsyncGenerator[str, None]:
    logger.info("Router: starting query processing for subject %s", subject_id)

    # --- Prompt injection check ---
    if detect_prompt_injection(query):
        logger.info("Router: prompt injection detected, rejecting query")
        yield "I'm sorry, I cannot process this request."
        return

    # --- Classify once and reuse downstream ---
    has_photos = bool(photo_paths)
    complexity = classify_query(query, has_photos=has_photos)
    if enable_multi_hop and complexity == QueryComplexity.SIMPLE:
        complexity = QueryComplexity.COMPLEX

    if complexity == QueryComplexity.IMAGE and has_photos:
        yield "STATUS: Image detected — analysing with vision model...\n"
        logger.info("Router: IMAGE query with %d photo(s)", len(photo_paths))
        answer = await asyncio.to_thread(
            _analyse_images, query, photo_paths, subject_name
        )
        yield "STATUS: Vision analysis complete.\n"
        yield answer
        return

    # --- Semantic cache lookup ---
    yield "STATUS: Checking cache...\n"
    cache = CacheManager(subject_id) if enable_cache else None
    if cache is not None:
        cached = cache.lookup(query)
        if cached is not None:
            logger.info("Router: serving from cache")
            yield "STATUS: Found cached answer, serving instantly.\n"
            yield cached
            return

    # --- Feedback-loop signals (B6) ---
    low_quality_sources: List[str] = []
    try:
        flagged = await get_low_quality_chunks(subject_id)
        low_quality_sources = [
            row["chunk_source"] for row in flagged if row.get("chunk_source")
        ]
        if low_quality_sources:
            logger.info(
                "Router: demoting %d low-quality source(s) flagged by feedback",
                len(low_quality_sources),
            )
    except Exception as e:
        logger.warning("Feedback low-quality lookup failed: %s", e)

    # --- Vector search ---
    yield "STATUS: Searching knowledge base for relevant documents...\n"
    try:
        def _run_search():
            return vector_search.search(
                query, subject_id, low_quality_sources=low_quality_sources
            )
        results = await asyncio.to_thread(_run_search)
        if not results:
            raise ValueError("empty results")
    except (ValueError, FileNotFoundError) as e:
        if (
            "was not found" in str(e)
            or isinstance(e, FileNotFoundError)
            or "empty results" in str(e)
        ):
            logger.info("Router: no local data, falling back to web.")
            tavily_api_key = os.environ.get("TAVILY_API_KEY", "")
            async for chunk in run_fallback_pipeline(
                query, tavily_api_key, subject_id=subject_id, subject_name=subject_name
            ):
                yield chunk
            return
        raise

    yield f"STATUS: Found {len(results)} candidate chunks from uploaded documents.\n"

    logger.info(
        "Router: query classified as %s (multi_hop=%s)",
        complexity, enable_multi_hop,
    )
    strategy_desc = {
        QueryComplexity.SIMPLE: "Direct lookup — using top vector search results.",
        QueryComplexity.MODERATE: "Moderate complexity — expanding context via knowledge graph neighbours.",
        QueryComplexity.COMPLEX: "Complex query — running community detection and multi-hop graph expansion.",
    }
    yield f"STATUS: Query classified as {complexity}. {strategy_desc.get(complexity, '')}\n"

    # --- Strategy dispatch with graceful degradation ---
    community_summaries: List[str] = []
    try:
        if complexity == QueryComplexity.SIMPLE:
            final_chunks = _vector_only(query, results)
        elif complexity == QueryComplexity.MODERATE:
            final_chunks = _vector_plus_graph(query, results, subject_id)
        else:  # COMPLEX — global tier surfaces community summaries
            final_chunks, community_summaries = _vector_graph_community(
                query, results, subject_id
            )
    except Exception as e:
        logger.exception("Strategy dispatch failed; degrading to top-N vector results")
        yield "STATUS: Graph strategy failed — falling back to top vector hits.\n"
        regular_only, _ = _split_summaries(results)
        final_chunks = regular_only[:5]

    if community_summaries:
        yield (
            f"STATUS: Surfaced {len(community_summaries)} community summary "
            "as high-level context.\n"
        )

    logger.info("Router: %d chunks selected for context", len(final_chunks))
    yield f"STATUS: Selected {len(final_chunks)} chunks as context for the answer.\n"

    # --- Think aloud (moved off the event loop) ---
    yield "STATUS: Thinking through the question...\n"
    reasoning = await asyncio.to_thread(
        _think_aloud, query, final_chunks, subject_name
    )
    if reasoning:
        for line in reasoning.strip().split("\n"):
            line = line.strip()
            if line:
                yield f"STATUS: {line}\n"

    # --- Generate answer ---
    yield "STATUS: Writing answer...\n"
    from core.generation import generate_response

    source_texts = [c.get("text", "") for c in final_chunks if c.get("text")]

    # B6: pull recent correction pairs for this subject and surface the closest
    # matches to the LLM as few-shot examples. Keeps the wiring simple: rank
    # by embedded cosine similarity to the current query, take the top 3.
    correction_pairs: List[Dict] = []
    try:
        all_pairs = await get_correction_pairs(subject_id)
        if all_pairs:
            correction_pairs = await asyncio.to_thread(
                _rank_correction_pairs, query, all_pairs, 3
            )
    except Exception as e:
        logger.warning("Correction-pair lookup failed: %s", e)

    # generate_response is a blocking generator; pull it off the loop one chunk
    # at a time so the SSE stream stays responsive.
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
        clean_chunk = filter_toxicity(chunk)
        response_parts.append(clean_chunk)
        yield clean_chunk

    # --- Post-generation validation ---
    full_response = "".join(response_parts)
    validation = validate_response(query, full_response, source_texts)
    logger.info(
        "Router: validation passed=%s, checks=%s",
        validation["passed"], validation["checks"],
    )

    # Only cache responses that pass validation
    if cache is not None and validation["passed"]:
        cache.store(query, full_response)


async def route_query(
    query: str,
    subject_id: int,
    subject_name: Optional[str] = None,
    enable_cache: bool = False,
    enable_multi_hop: bool = False,
    photo_paths: Optional[List[str]] = None,
) -> AsyncGenerator[str, None]:
    """
    End-to-end retrieval router.

    Wraps the inner pipeline with a hard timeout so a hung downstream call
    can't pin the stream open indefinitely. On timeout / fatal failure we
    yield a STATUS message and stop instead of raising into the SSE response.
    """
    inner = _route_query_inner(
        query,
        subject_id,
        subject_name=subject_name,
        enable_cache=enable_cache,
        enable_multi_hop=enable_multi_hop,
        photo_paths=photo_paths,
    )
    start = time.monotonic()
    try:
        while True:
            remaining = PIPELINE_TIMEOUT_SECONDS - (time.monotonic() - start)
            if remaining <= 0:
                yield "STATUS: Pipeline timed out — please try again.\n"
                return
            try:
                chunk = await asyncio.wait_for(inner.__anext__(), timeout=remaining)
            except StopAsyncIteration:
                return
            yield chunk
    except asyncio.TimeoutError:
        yield "STATUS: Pipeline timed out — please try again.\n"
    except Exception:
        logger.exception("route_query: unhandled error")
        yield "STATUS: An internal error occurred. Please try again.\n"
