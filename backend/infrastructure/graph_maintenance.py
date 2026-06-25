# infrastructure/graph_maintenance.py
#
# Periodic graph maintenance: community detection, LLM-based community
# summarisation, and storage of summaries back into the knowledge graph.

import asyncio
import logging
import os
import time
from collections import defaultdict
from itertools import combinations
from typing import Dict, List

import igraph as ig
import lancedb
import leidenalg
from sentence_transformers import SentenceTransformer

from core.llm import Purpose, get_provider

logger = logging.getLogger(__name__)

from core.retrieval.isolation import subject_db_path

EMBEDDING_MODEL = "all-MiniLM-L6-v2"
OLLAMA_TIMEOUT_SECONDS = 60

# Load the embedding model once at import time so we don't pay the model-load
# cost on every maintenance run.
_embedding_model: SentenceTransformer = SentenceTransformer(EMBEDDING_MODEL)


# ---------------------------------------------------------------------------
# 1. Build a full graph from all stored chunks for a subject
# ---------------------------------------------------------------------------

def _load_chunks(subject_id: int) -> List[Dict]:
    """Load every chunk from the LanceDB table for a subject."""
    db = lancedb.connect(subject_db_path(subject_id))
    table = db.open_table("documents")
    return table.to_pandas().to_dict("records")


def _build_full_graph(chunks: List[Dict]) -> ig.Graph:
    """
    Construct a concept-level graph across *all* chunks (not just a query
    window).  Nodes are unique concepts; edges connect concepts that co-occur
    in the same chunk, weighted by co-occurrence count.

    Complexity is bounded by the sum of pairs *within each chunk*, not by the
    cross-product of every concept against every other concept.
    """
    concept_set: Dict[str, int] = {}
    edge_weights: Dict[tuple, int] = defaultdict(int)

    for chunk in chunks:
        raw_concepts = chunk.get("concepts")
        if raw_concepts is None:
            continue
        try:
            concept_list = list(raw_concepts)
        except TypeError:
            continue
        # Deduplicate concepts within a chunk so a repeated concept doesn't
        # inflate its own pair count.
        unique = []
        seen = set()
        for c in concept_list:
            if c in seen:
                continue
            seen.add(c)
            unique.append(c)
            if c not in concept_set:
                concept_set[c] = len(concept_set)

        for a, b in combinations(unique, 2):
            ai, bi = concept_set[a], concept_set[b]
            key = (ai, bi) if ai < bi else (bi, ai)
            edge_weights[key] += 1

    G = ig.Graph(n=len(concept_set), directed=False)
    G.vs["name"] = list(concept_set.keys())

    if edge_weights:
        edges = list(edge_weights.keys())
        weights = list(edge_weights.values())
        G.add_edges(edges)
        G.es["weight"] = weights

    return G


# ---------------------------------------------------------------------------
# 2. Community detection (Leiden / Louvain)
# ---------------------------------------------------------------------------

def detect_communities(graph: ig.Graph) -> List[List[int]]:
    """
    Runs the Leiden algorithm on the full concept graph and returns a list
    of communities, where each community is a list of vertex indices.
    """
    if graph.ecount() == 0:
        return [[i] for i in range(graph.vcount())]

    partition = leidenalg.find_partition(
        graph,
        leidenalg.ModularityVertexPartition,
        weights="weight",
    )
    communities = [list(members) for members in partition]
    logger.info("Detected %d communities.", len(communities))
    return communities


# ---------------------------------------------------------------------------
# 3. LLM-based community summarisation
# ---------------------------------------------------------------------------

def _gather_community_text(
    community_indices: List[int],
    graph: ig.Graph,
    chunks: List[Dict],
) -> str:
    """
    For a community of concept-nodes, find all chunks that mention at least
    one concept in the community and concatenate representative text.
    """
    community_concepts = {graph.vs[i]["name"] for i in community_indices}

    relevant_texts: List[str] = []
    for chunk in chunks:
        raw_c = chunk.get("concepts")
        chunk_concepts = set(raw_c) if raw_c is not None and (not hasattr(raw_c, '__len__') or len(raw_c) > 0) else set()
        if chunk_concepts & community_concepts:
            relevant_texts.append(chunk.get("text", "")[:500])
        if len(relevant_texts) >= 20:
            break

    return "\n\n".join(relevant_texts)


def summarise_community(community_text: str) -> str:
    """
    Asks an LLM to produce a concise summary of a community's content.
    Bounded by ``OLLAMA_TIMEOUT_SECONDS``. Provider is selected per
    ``LLM_MODE``.
    """
    prompt = f"""Summarise the following collection of related text passages into
a single concise paragraph (3-5 sentences) that captures the main topic, key
entities, and their relationships.

Text:
{community_text[:6000]}

Summary:"""

    try:
        provider = get_provider(Purpose.SUMMARY)
        return provider.generate(prompt, timeout=OLLAMA_TIMEOUT_SECONDS).strip()
    except Exception as e:
        logger.warning("Summary generation failed: %s", e)
        return ""


# ---------------------------------------------------------------------------
# 4. Store summaries back into the vector store
# ---------------------------------------------------------------------------

def _store_summaries(
    summaries: List[Dict],
    subject_id: int,
) -> None:
    """
    Stores community summaries as special documents in LanceDB so they can
    be retrieved during broad-level queries.
    """
    if not summaries:
        return

    embeddings = _embedding_model.encode([s["summary"] for s in summaries])

    data = []
    for emb, s in zip(embeddings, summaries):
        data.append(
            {
                "vector": emb,
                "text": s["summary"],
                "source": "__community_summary__",
                "title": f"Community: {', '.join(s['top_concepts'][:5])}",
                "concepts": s["top_concepts"],
                "graph_entity_ids": [],
                "chunk_index": -1,
            }
        )

    db = lancedb.connect(subject_db_path(subject_id))
    table_name = "documents"

    if table_name in db.table_names():
        table = db.open_table(table_name)
        # Remove old community summaries before inserting new ones
        table.delete("source = '__community_summary__'")
        table.add(data)
    else:
        db.create_table(table_name, data=data)

    logger.info(
        "Stored %d community summaries for subject %s.", len(data), subject_id
    )


# ---------------------------------------------------------------------------
# 5. Main entry point — run the full maintenance cycle
# ---------------------------------------------------------------------------

def _run_maintenance_sync(subject_id: int) -> Dict:
    logger.info("Starting maintenance for subject %s...", subject_id)
    start = time.time()

    try:
        chunks = _load_chunks(subject_id)
    except Exception as e:
        logger.warning("Could not load chunks: %s", e)
        return {"status": "error", "detail": str(e)}

    if not chunks:
        return {"status": "skipped", "reason": "no chunks"}

    graph = _build_full_graph(chunks)
    logger.info(
        "Graph: %d concepts, %d edges.", graph.vcount(), graph.ecount()
    )

    communities = detect_communities(graph)

    summaries: List[Dict] = []
    for community in communities:
        if len(community) < 2:
            continue
        try:
            text = _gather_community_text(community, graph, chunks)
            if not text.strip():
                continue
            summary = summarise_community(text)
            if summary:
                top_concepts = [graph.vs[i]["name"] for i in community[:10]]
                summaries.append(
                    {"summary": summary, "top_concepts": top_concepts}
                )
        except Exception as e:
            logger.warning(
                "Skipping community of size %d due to error: %s",
                len(community), e,
            )
            continue

    _store_summaries(summaries, subject_id)

    elapsed = round(time.time() - start, 2)
    result = {
        "status": "ok",
        "concepts": graph.vcount(),
        "edges": graph.ecount(),
        "communities": len(communities),
        "summaries_generated": len(summaries),
        "elapsed_seconds": elapsed,
    }
    logger.info("Maintenance done: %s", result)
    return result


async def run_maintenance_async(subject_id: int) -> Dict:
    """Run the full maintenance cycle without blocking the event loop."""
    return await asyncio.to_thread(_run_maintenance_sync, subject_id)


def run_maintenance(subject_id: int) -> Dict:
    """
    Executes the full graph-maintenance cycle for a subject.

    Designed to be called periodically (e.g. via a cron job or after each
    ingestion batch). Callers running inside an async event loop should use
    :func:`run_maintenance_async` to keep the loop responsive.
    """
    return _run_maintenance_sync(subject_id)
