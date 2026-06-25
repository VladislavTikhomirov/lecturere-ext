"""Per-subject persistent knowledge graph (B3).

We keep one igraph per subject on disk. New ingests merge their freshly
extracted concepts and relationships into the existing graph instead of
rebuilding from scratch. Entity UUIDs are stable across merges so vector
chunks indexed in earlier ingestions remain joinable.

Storage: ``backend/graphs/{subject_id}.pkl`` (pickled igraph) plus a JSON
sidecar with the ``name → entity_uuid`` map (so a vector chunk written for
document A can still resolve its UUIDs after we've ingested document B).
"""
from __future__ import annotations

import json
import logging
import os
import pickle
import uuid
from typing import Dict, List, Optional, Tuple

import igraph as ig

from core.retrieval.isolation import subject_graph_path

logger = logging.getLogger(__name__)


def _sidecar(path: str) -> str:
    return path + ".entities.json"


def load_subject_graph(subject_id: int) -> Tuple[ig.Graph, Dict[str, str]]:
    """Return ``(graph, entity_id_map)`` for *subject_id*; empty if absent."""
    path = subject_graph_path(subject_id)
    sidecar = _sidecar(path)
    if not (os.path.exists(path) and os.path.exists(sidecar)):
        return ig.Graph(directed=False), {}
    try:
        with open(path, "rb") as f:
            graph = pickle.load(f)
        with open(sidecar, "r") as f:
            entity_id_map = json.load(f)
        return graph, entity_id_map
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to load persistent graph for %s: %s", subject_id, exc)
        return ig.Graph(directed=False), {}


def save_subject_graph(
    subject_id: int,
    graph: ig.Graph,
    entity_id_map: Dict[str, str],
) -> None:
    path = subject_graph_path(subject_id)
    sidecar = _sidecar(path)
    tmp = path + ".tmp"
    tmp_side = sidecar + ".tmp"
    try:
        with open(tmp, "wb") as f:
            pickle.dump(graph, f)
        with open(tmp_side, "w") as f:
            json.dump(entity_id_map, f)
        os.replace(tmp, path)
        os.replace(tmp_side, sidecar)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Failed to save persistent graph for %s: %s", subject_id, exc)


def _normalise(name: str) -> str:
    return name.strip().lower() if isinstance(name, str) else ""


def _idx_for(graph: ig.Graph, name: str) -> int:
    """Vertex index for ``name``, creating the vertex if missing."""
    if "name" not in graph.vs.attributes() or graph.vcount() == 0:
        graph.add_vertex(name=name, source_chunk_ids=[], entity_id="")
        return graph.vcount() - 1
    for i, vname in enumerate(graph.vs["name"]):
        if vname == name:
            return i
    graph.add_vertex(name=name, source_chunk_ids=[], entity_id="")
    return graph.vcount() - 1


def _find_edge(graph: ig.Graph, u: int, v: int) -> int:
    try:
        return graph.get_eid(u, v, directed=False, error=False)
    except Exception:
        return -1


def merge_chunks_into_graph(
    subject_id: int,
    new_graph_data: List[Dict],
    chunk_index_base: int = 0,
) -> Tuple[ig.Graph, Dict[str, str]]:
    """Merge *new_graph_data* (one dict per new chunk) into the subject graph.

    - Existing entities keep their UUID and accumulate ``source_chunk_ids``.
    - New entities receive a fresh UUID.
    - Edges accumulate weights and relationship metadata. Chunk indices in the
      merged graph are *offset* by ``chunk_index_base`` so subsequent ingests
      don't collide.

    Returns ``(graph, entity_id_map)`` after persisting.
    """
    graph, entity_id_map = load_subject_graph(subject_id)

    # Ensure attribute placeholders exist.
    if "source_chunk_ids" not in graph.vs.attributes():
        graph.vs["source_chunk_ids"] = [[] for _ in range(graph.vcount())]
    if "entity_id" not in graph.vs.attributes():
        graph.vs["entity_id"] = ["" for _ in range(graph.vcount())]

    # First pass — add new vertices, refresh UUID map.
    for chunk_offset, gd in enumerate(new_graph_data):
        chunk_idx = chunk_index_base + chunk_offset
        for raw in (gd.get("concepts") or []):
            n = _normalise(raw)
            if not n:
                continue
            if n not in entity_id_map:
                entity_id_map[n] = str(uuid.uuid4())
            idx = _idx_for(graph, n)
            graph.vs[idx]["entity_id"] = entity_id_map[n]
            existing = list(graph.vs[idx]["source_chunk_ids"] or [])
            if chunk_idx not in existing:
                existing.append(chunk_idx)
            graph.vs[idx]["source_chunk_ids"] = existing

    # Second pass — edges from co-occurrence (deduped per chunk).
    for chunk_offset, gd in enumerate(new_graph_data):
        chunk_idx = chunk_index_base + chunk_offset
        raw_concepts = [_normalise(c) for c in (gd.get("concepts") or [])]
        unique_concepts = []
        seen = set()
        for c in raw_concepts:
            if c and c not in seen and c in entity_id_map:
                seen.add(c)
                unique_concepts.append(c)

        # Build a quick lookup of explicit relationships for this chunk.
        rel_lookup: Dict[Tuple[str, str], Dict] = {}
        for rel in (gd.get("relationships") or []):
            src = _normalise(rel.get("source", ""))
            tgt = _normalise(rel.get("target", ""))
            if src in entity_id_map and tgt in entity_id_map:
                rel_lookup[tuple(sorted((src, tgt)))] = rel

        for i in range(len(unique_concepts)):
            for j in range(i + 1, len(unique_concepts)):
                a, b = unique_concepts[i], unique_concepts[j]
                ai = _idx_for(graph, a)
                bi = _idx_for(graph, b)
                u, v = (ai, bi) if ai < bi else (bi, ai)
                rel = rel_lookup.get(tuple(sorted((a, b))))
                rtype = rel.get("relationship_type", "co_occurs") if rel else "co_occurs"
                conf = rel.get("confidence_score", 0.5) if rel else 0.5

                eid = _find_edge(graph, u, v)
                if eid == -1:
                    graph.add_edge(
                        u, v,
                        weight=1,
                        relationship_type=rtype,
                        confidence_score=float(conf),
                        source_chunk_ids=[chunk_idx],
                    )
                else:
                    edge = graph.es[eid]
                    edge["weight"] = int(edge["weight"]) + 1
                    chunks_so_far = list(edge["source_chunk_ids"] or [])
                    if chunk_idx not in chunks_so_far:
                        chunks_so_far.append(chunk_idx)
                    edge["source_chunk_ids"] = chunks_so_far
                    # Running average for confidence; prefer explicit type.
                    prev_conf = float(edge["confidence_score"] or 0.5)
                    edge["confidence_score"] = (prev_conf + float(conf)) / 2
                    if rel:
                        edge["relationship_type"] = rtype

    save_subject_graph(subject_id, graph, entity_id_map)
    return graph, entity_id_map


def chunk_count(subject_id: int) -> int:
    """Return the highest chunk index recorded in the persisted graph + 1.

    Used by the ingest pipeline to choose ``chunk_index_base`` for newly
    ingested chunks so indices stay monotone across ingests.
    """
    graph, _ = load_subject_graph(subject_id)
    if graph.vcount() == 0:
        return 0
    max_idx = -1
    if "source_chunk_ids" in graph.vs.attributes():
        for lst in graph.vs["source_chunk_ids"]:
            if lst:
                m = max(lst)
                if m > max_idx:
                    max_idx = m
    return max_idx + 1
