# 02 — RAG Pipeline

## Overview

The retrieval-augmented generation pipeline is implemented in `backend/core/retrieval/router.py`. It classifies incoming queries by complexity and dispatches to the appropriate retrieval strategy before streaming an LLM-generated answer. The pipeline includes prompt injection detection, semantic caching, per-chunk toxicity filtering, and post-generation validation.

## Architecture

```
Query ──► Prompt Injection Check ──► Cache Lookup ──► Vector Search ──► Classify ──► Retrieve ──► Generate (stream) ──► Validate
              │ (reject)                │ (hit)          │ (empty)
              ▼                         ▼                ▼
           Reject                  Return cached     Web Fallback
```

## Pipeline Stages

### 1. Prompt Injection Detection

`detect_prompt_injection()` from `infrastructure/validation.py` checks the query against known injection patterns (e.g. "ignore previous instructions", "you are now", "jailbreak"). If detected, the pipeline yields a rejection message and stops.

### 2. Semantic Cache Lookup

When `enable_semantic_cache` is on, a `CacheManager` is instantiated for the subject. It searches LanceDB for a cached response to a semantically similar query (cosine similarity >= 0.92, within TTL). On a hit, the cached response is returned immediately.

### 3. Vector Search

`vector_search.search(query, subject_id)` queries the per-subject LanceDB table for relevant chunks. If no local data exists, the pipeline falls back to web search.

### 4. Query Classification

`classify_query()` categorizes the query using keyword heuristics:

| Complexity | Signals | Strategy |
|---|---|---|
| **SIMPLE** | Default / factual questions | Vector-only (top-k) |
| **MODERATE** | "explain", "describe", "summarize", etc. | Vector + graph neighbourhood expansion |
| **COMPLEX** | "compare", "analyze", "trade-off", etc. | Vector + graph + Leiden community detection |
| **WEB_REQUIRED** | No local data available | Tavily web search fallback |

When `enable_multi_hop` is on, SIMPLE queries are upgraded to COMPLEX.

### 5. Retrieval Strategies

#### SIMPLE — `_vector_only()`
Returns the top-k vector search results directly.

#### MODERATE — `_vector_plus_graph()`
1. Constructs an igraph from the vector search results
2. Extracts `graph_entity_ids` from the top 5 hits (dual-link bridge)
3. Expands context through the knowledge graph (depth=1)
4. Merges and deduplicates with the original vector hits

#### COMPLEX — `_vector_graph_community()`
1. Constructs an igraph from the vector search results
2. Runs Leiden community detection to identify topic clusters
3. Selects chunks from relevant communities
4. Additionally expands via dual-link entity IDs
5. Merges community chunks with entity-expanded chunks

### 6. LLM Generation (Streaming)

`generate_response()` from `backend/core/generation.py` streams the answer via Ollama. Each chunk passes through `filter_toxicity()` which replaces toxic words with `[redacted]` before being yielded.

### 7. Post-Generation Validation

After the full response is assembled, `validate_response()` runs:

- **Hallucination detection** — sentence-level semantic similarity against source chunks
- **Logical consistency** — contradictory statement detection
- **Source grounding** — verifies sentences are grounded in sources
- **Math/code validation** — balanced brackets, LaTeX syntax
- **Content safety** — harmful content pattern matching
- **Bias detection** — stereotyping pattern matching
- **PII detection** — emails, phone numbers, SSNs, credit cards, IP addresses
- **Relevance scoring** — semantic similarity between query and response
- **Prompt injection** — re-checks the response itself

Only responses that pass all checks are stored in the semantic cache.

### 8. Web Fallback

When no local data exists, `run_fallback_pipeline()` from `backend/core/retrieval/web_fallback.py` uses the Tavily API to search the web and streams an LLM answer from those results. Requires `TAVILY_API_KEY`.

## Feature Flags

Passed per-query via the `features` field in the request body:

```json
{
  "text": "What is machine learning?",
  "features": {
    "enable_semantic_cache": true,
    "enable_multi_hop": false
  }
}
```

| Flag | Default | Effect |
|---|---|---|
| `enable_semantic_cache` | `false` | Enables cache lookup/storage for the query |
| `enable_multi_hop` | `false` | Upgrades SIMPLE queries to COMPLEX |

## Semantic Cache (`backend/infrastructure/cache_manager.py`)

Per-subject semantic cache backed by LanceDB:

- **Lookup**: Encodes query, searches for nearest cached entry (L2 → cosine, threshold 0.92), checks TTL (default 3600s)
- **Store**: Encodes and stores query-response pair, deduplicates by query hash
- **Invalidate**: Drops entire cache table for a subject
- **Evict expired**: Removes entries older than TTL

## Graph Maintenance (`backend/infrastructure/graph_maintenance.py`)

`run_maintenance()` rebuilds community summaries for a subject:

1. Loads all chunks from LanceDB
2. Builds a concept co-occurrence graph (concepts as nodes, shared chunks as weighted edges)
3. Runs Leiden community detection
4. For each non-singleton community, generates an LLM summary (Ollama, `gemma:2b`)
5. Embeds and stores summaries as `__community_summary__` documents

Runs automatically after each document upload and can be triggered manually via the admin panel.

## Key Dependencies

- `igraph` + `leidenalg` — graph construction and community detection
- `sentence-transformers` (`all-MiniLM-L6-v2`) — embeddings and similarity
- `lancedb` — vector storage and search
- `ollama` — LLM generation
- `tavily-python` — web search fallback
