import os
import time
from typing import AsyncGenerator, Dict, List, Optional

import ollama

from core.retrieval import vector_search, graph_traversal
from core.retrieval.web_fallback import run_fallback_pipeline
from infrastructure.cache_manager import CacheManager
from infrastructure.validation import (
    detect_prompt_injection,
    filter_toxicity,
    validate_response,
)


# ---------------------------------------------------------------------------
# Query complexity classification
# ---------------------------------------------------------------------------

class QueryComplexity:
    SIMPLE = "SIMPLE"           # Direct factual lookup  ->  vector search only
    MODERATE = "MODERATE"       # Needs context expansion ->  vector + graph
    COMPLEX = "COMPLEX"         # Multi-hop / analytical  ->  vector + graph + community
    WEB_REQUIRED = "WEB_REQUIRED"  # No local data         ->  web fallback


def classify_query(query: str) -> str:
    """
    Classifies a query's complexity to decide the retrieval strategy.

    Heuristics (intentionally lightweight — can be replaced with an LLM
    classifier later):
      - Questions with comparison / analytical keywords  ->  COMPLEX
      - Questions with relational / explanatory keywords ->  MODERATE
      - Everything else                                  ->  SIMPLE
    """
    q = query.lower()

    complex_signals = [
        "compare", "contrast", "difference between", "relationship between",
        "how does", "how do", "why does", "why do", "analyze", "evaluate",
        "implications", "trade-off", "pros and cons", "advantages and disadvantages",
    ]
    moderate_signals = [
        "explain", "describe", "what is the role", "how is", "related to",
        "in the context of", "overview of", "summarize", "elaborate",
    ]

    for signal in complex_signals:
        if signal in q:
            return QueryComplexity.COMPLEX

    for signal in moderate_signals:
        if signal in q:
            return QueryComplexity.MODERATE

    return QueryComplexity.SIMPLE


# ---------------------------------------------------------------------------
# Retrieval strategies
# ---------------------------------------------------------------------------

def _vector_only(query: str, results: List[Dict], top_k: int = 5) -> List[Dict]:
    """SIMPLE strategy: return the top-k vector-search hits directly."""
    return results[:top_k]


def _vector_plus_graph(
    query: str,
    results: List[Dict],
    top_k: int = 10,
) -> List[Dict]:
    """
    MODERATE strategy: vector search + graph neighbourhood expansion.

    Takes the top vector hits, extracts their ``graph_entity_ids``, and
    expands context through the chunk graph.
    """
    graph = graph_traversal.construct_igraph_from_chunks(results)

    if graph.ecount() == 0:
        return results[:top_k]

    # Dual-link bridge: vector hits -> entity IDs -> graph expansion
    entity_ids = vector_search.extract_entity_ids(results[:5])
    expanded = graph_traversal.expand_via_graph_entity_ids(
        graph, entity_ids, results, depth=1
    )

    # Merge with top vector hits, deduplicate by text
    seen_texts = set()
    merged: List[Dict] = []
    for chunk in results[:5] + expanded:
        text = chunk.get("text", "")
        if text not in seen_texts:
            seen_texts.add(text)
            merged.append(chunk)

    return merged[:top_k]


def _vector_graph_community(
    query: str,
    results: List[Dict],
) -> List[Dict]:
    """
    COMPLEX strategy: vector search + full graph community detection
    (Leiden algorithm) + dual-link expansion.
    """
    graph = graph_traversal.construct_igraph_from_chunks(results)

    if graph.ecount() == 0:
        return results[:5]

    partition = graph_traversal.detect_communities(graph)
    community_chunks = graph_traversal.select_community_chunks(results, partition)

    # Additionally expand via dual-link entity IDs
    entity_ids = vector_search.extract_entity_ids(results[:5])
    expanded = graph_traversal.expand_via_graph_entity_ids(
        graph, entity_ids, results, depth=1
    )

    # Merge community chunks with entity-expanded chunks
    seen_texts = set()
    merged: List[Dict] = []
    for chunk in community_chunks + expanded:
        text = chunk.get("text", "")
        if text not in seen_texts:
            seen_texts.add(text)
            merged.append(chunk)

    return merged


# ---------------------------------------------------------------------------
# Think-aloud reasoning (lightweight LLM introspection)
# ---------------------------------------------------------------------------

THINKING_MODEL = "gemma2:2b"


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
        response = ollama.generate(
            model=THINKING_MODEL,
            prompt=prompt,
            stream=False,
        )
        return response.get("response", "")
    except Exception as e:
        print(f"Think-aloud failed (non-fatal): {e}")
        return ""


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------

async def route_query(
    query: str,
    subject_id: int,
    subject_name: Optional[str] = None,
    enable_cache: bool = False,
    enable_multi_hop: bool = False,
) -> AsyncGenerator[str, None]:
    """
    End-to-end retrieval router.

    1. Attempt vector search against the local store.
    2. Classify the query's complexity.
    3. Dispatch to the appropriate retrieval strategy.
    4. If no local data exists, fall back to web search.
    5. Stream the LLM-generated answer.
    """
    print(f"[{time.time()}] Router: starting query processing for subject {subject_id}...")

    # --- Prompt injection check ---
    if detect_prompt_injection(query):
        print(f"[{time.time()}] Router: prompt injection detected, rejecting query")
        yield "I'm sorry, I cannot process this request."
        return

    # --- Semantic cache lookup ---
    yield "STATUS: Checking cache...\n"
    cache = CacheManager(subject_id) if enable_cache else None
    if cache is not None:
        cached = cache.lookup(query)
        if cached is not None:
            print(f"[{time.time()}] Router: serving from cache")
            yield "STATUS: Found cached answer, serving instantly.\n"
            yield cached
            return

    # --- Vector search ---
    yield "STATUS: Searching knowledge base for relevant documents...\n"
    try:
        results = vector_search.search(query, subject_id)
        if not results:
            raise ValueError("empty results")
    except (ValueError, FileNotFoundError) as e:
        if "was not found" in str(e) or isinstance(e, FileNotFoundError) or "empty results" in str(e):
            print(f"[{time.time()}] Router: no local data, falling back to web.")
            tavily_api_key = os.environ.get("TAVILY_API_KEY", "")
            async for chunk in run_fallback_pipeline(query, tavily_api_key, subject_id=subject_id, subject_name=subject_name):
                yield chunk
            return
        raise

    yield f"STATUS: Found {len(results)} candidate chunks from uploaded documents.\n"

    # --- Classify & dispatch ---
    complexity = classify_query(query)
    if enable_multi_hop and complexity == QueryComplexity.SIMPLE:
        complexity = QueryComplexity.COMPLEX
    print(f"[{time.time()}] Router: query classified as {complexity} (multi_hop={enable_multi_hop})")

    strategy_desc = {
        QueryComplexity.SIMPLE: "Direct lookup — using top vector search results.",
        QueryComplexity.MODERATE: "Moderate complexity — expanding context via knowledge graph neighbours.",
        QueryComplexity.COMPLEX: "Complex query — running community detection and multi-hop graph expansion.",
    }
    yield f"STATUS: Query classified as {complexity}. {strategy_desc.get(complexity, '')}\n"

    if complexity == QueryComplexity.SIMPLE:
        final_chunks = _vector_only(query, results)
    elif complexity == QueryComplexity.MODERATE:
        final_chunks = _vector_plus_graph(query, results)
    else:  # COMPLEX
        final_chunks = _vector_graph_community(query, results)

    print(f"[{time.time()}] Router: {len(final_chunks)} chunks selected for context")
    yield f"STATUS: Selected {len(final_chunks)} chunks as context for the answer.\n"

    # --- Think aloud: stream the LLM's reasoning before the answer ---
    yield "STATUS: Thinking through the question...\n"
    reasoning = _think_aloud(query, final_chunks, subject_name=subject_name)
    if reasoning:
        for line in reasoning.strip().split("\n"):
            line = line.strip()
            if line:
                yield f"STATUS: {line}\n"

    # --- Generate answer ---
    yield "STATUS: Writing answer...\n"
    from core.generation import generate_response

    source_texts = [c.get("text", "") for c in final_chunks if c.get("text")]

    response_parts: List[str] = []
    for chunk in generate_response(query, final_chunks, subject_name=subject_name):
        clean_chunk = filter_toxicity(chunk)
        response_parts.append(clean_chunk)
        yield clean_chunk

    # --- Post-generation validation ---
    full_response = "".join(response_parts)
    validation = validate_response(query, full_response, source_texts)
    print(f"[{time.time()}] Router: validation passed={validation['passed']}, checks={validation['checks']}")

    # Only cache responses that pass validation
    if cache is not None and validation["passed"]:
        cache.store(query, full_response)
