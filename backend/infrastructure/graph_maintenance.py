# infrastructure/graph_maintenance.py
#
# Periodic graph maintenance: community detection, LLM-based community
# summarisation, and storage of summaries back into the knowledge graph.

import json
import os
import time
from typing import Dict, List, Optional

import igraph as ig
import lancedb
import leidenalg
import ollama
from sentence_transformers import SentenceTransformer

SUMMARY_MODEL = "gemma:2b"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LANCE_DB_DIR = os.path.join(_BACKEND_DIR, "lance_db")


# ---------------------------------------------------------------------------
# 1. Build a full graph from all stored chunks for a subject
# ---------------------------------------------------------------------------

def _load_chunks(subject_id: int) -> List[Dict]:
    """Load every chunk from the LanceDB table for a subject."""
    db_path = os.path.join(_LANCE_DB_DIR, f"{subject_id}.db")
    db = lancedb.connect(db_path)
    table = db.open_table("documents")
    return table.to_pandas().to_dict("records")


def _build_full_graph(chunks: List[Dict]) -> ig.Graph:
    """
    Construct a concept-level graph across *all* chunks (not just a query
    window).  Nodes are unique concepts; edges connect concepts that co-occur
    in at least one chunk, weighted by co-occurrence count.
    """
    from collections import defaultdict

    concept_set: Dict[str, int] = {}
    concept_to_chunks: Dict[str, List[int]] = defaultdict(list)

    for idx, chunk in enumerate(chunks):
        raw_concepts = chunk.get("concepts")
        concepts = list(raw_concepts) if raw_concepts is not None and (not hasattr(raw_concepts, '__len__') or len(raw_concepts) > 0) else []
        for concept in concepts:
            if concept not in concept_set:
                concept_set[concept] = len(concept_set)
            concept_to_chunks[concept].append(idx)

    G = ig.Graph(n=len(concept_set), directed=False)
    G.vs["name"] = list(concept_set.keys())

    edge_weights: Dict[tuple, int] = defaultdict(int)
    for concept, chunk_indices in concept_to_chunks.items():
        ci = concept_set[concept]
        for other_concept, oci in concept_set.items():
            if ci >= oci:
                continue
            # Check if they share at least one chunk
            other_chunks = set(concept_to_chunks[other_concept])
            shared = set(chunk_indices) & other_chunks
            if shared:
                edge_weights[(ci, oci)] += len(shared)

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
    print(f"[graph_maintenance] Detected {len(communities)} communities.")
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


def summarise_community(
    community_text: str,
    model: str = SUMMARY_MODEL,
) -> str:
    """
    Asks an LLM to produce a concise summary of a community's content.
    """
    prompt = f"""Summarise the following collection of related text passages into
a single concise paragraph (3-5 sentences) that captures the main topic, key
entities, and their relationships.

Text:
{community_text[:6000]}

Summary:"""

    try:
        response = ollama.generate(model=model, prompt=prompt, stream=False)
        return response["response"].strip()
    except Exception as e:
        print(f"[graph_maintenance] Summary generation failed: {e}")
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

    model = SentenceTransformer(EMBEDDING_MODEL)
    embeddings = model.encode([s["summary"] for s in summaries])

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

    db_path = os.path.join(_LANCE_DB_DIR, f"{subject_id}.db")
    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    db = lancedb.connect(db_path)
    table_name = "documents"

    if table_name in db.table_names():
        table = db.open_table(table_name)
        # Remove old community summaries before inserting new ones
        table.delete("source = '__community_summary__'")
        table.add(data)
    else:
        db.create_table(table_name, data=data)

    print(
        f"[graph_maintenance] Stored {len(data)} community summaries for "
        f"subject {subject_id}."
    )


# ---------------------------------------------------------------------------
# 5. Main entry point — run the full maintenance cycle
# ---------------------------------------------------------------------------

def run_maintenance(subject_id: int) -> Dict:
    """
    Executes the full graph-maintenance cycle for a subject:

    1. Load all chunks from the vector store.
    2. Build a concept-level graph.
    3. Run Leiden community detection.
    4. Summarise each community via LLM.
    5. Store the summaries back for broad-level retrieval.

    Designed to be called periodically (e.g. via a cron job or after each
    ingestion batch).

    Returns:
        A status dict with counts.
    """
    print(f"[graph_maintenance] Starting maintenance for subject {subject_id}...")
    start = time.time()

    # 1. Load
    try:
        chunks = _load_chunks(subject_id)
    except Exception as e:
        print(f"[graph_maintenance] Could not load chunks: {e}")
        return {"status": "error", "detail": str(e)}

    if not chunks:
        return {"status": "skipped", "reason": "no chunks"}

    # 2. Build graph
    graph = _build_full_graph(chunks)
    print(
        f"[graph_maintenance] Graph: {graph.vcount()} concepts, "
        f"{graph.ecount()} edges."
    )

    # 3. Community detection
    communities = detect_communities(graph)

    # 4. Summarise
    summaries: List[Dict] = []
    for community in communities:
        if len(community) < 2:
            continue  # skip singleton communities
        text = _gather_community_text(community, graph, chunks)
        if not text.strip():
            continue
        summary = summarise_community(text)
        if summary:
            top_concepts = [graph.vs[i]["name"] for i in community[:10]]
            summaries.append(
                {"summary": summary, "top_concepts": top_concepts}
            )

    # 5. Store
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
    print(f"[graph_maintenance] Done: {result}")
    return result
