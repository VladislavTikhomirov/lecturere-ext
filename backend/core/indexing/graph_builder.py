import uuid
from collections import defaultdict
from typing import Dict, List, Tuple

import igraph as ig


def _normalise(name: str) -> str:
    """Canonical form for entity names so casing doesn't create duplicates."""
    return name.strip().lower() if isinstance(name, str) else ""


def build_graph(
    chunks: List[str],
    all_graph_data: List[Dict],
) -> Tuple[ig.Graph, Dict[str, str]]:
    """
    Builds an igraph Graph from chunks and their extracted graph data.

    Nodes represent entities (concepts). Each node carries:
      - name: the canonical (normalised) entity name
      - source_chunk_ids: list of distinct chunk indices where the entity appears

    Edges connect entities that co-occur in the same chunk. Each edge carries:
      - weight: number of chunks where the pair co-occurs
      - relationship_type: the most frequent relationship label
      - confidence_score: average confidence across occurrences
      - source_chunk_ids: list of chunk indices that produced the edge

    Args:
        chunks: The original text chunks (used for generating chunk IDs).
        all_graph_data: List of dicts with "concepts" and "relationships" per chunk.

    Returns:
        A tuple of (graph, entity_id_map) where entity_id_map maps each
        canonical entity name to a stable UUID string.
    """
    # --- Collect all unique entities (normalised) and assign stable IDs ---
    entity_names: List[str] = []
    entity_set: set = set()
    for gd in all_graph_data:
        for concept in gd.get("concepts", []) or []:
            n = _normalise(concept)
            if not n or n in entity_set:
                continue
            entity_names.append(n)
            entity_set.add(n)

    if not entity_names:
        # Nothing to graph — return an empty graph cleanly.
        return ig.Graph(directed=False), {}

    entity_id_map: Dict[str, str] = {
        name: str(uuid.uuid4()) for name in entity_names
    }
    name_to_idx: Dict[str, int] = {
        name: idx for idx, name in enumerate(entity_names)
    }

    # --- Build the graph ---
    G = ig.Graph(n=len(entity_names), directed=False)
    G.vs["name"] = entity_names
    G.vs["entity_id"] = [entity_id_map[n] for n in entity_names]

    # Track which chunks each entity appears in (deduplicated per node).
    per_node_chunks: List[set] = [set() for _ in entity_names]
    for chunk_idx, gd in enumerate(all_graph_data):
        for concept in gd.get("concepts", []) or []:
            n = _normalise(concept)
            idx = name_to_idx.get(n)
            if idx is not None:
                per_node_chunks[idx].add(chunk_idx)
    G.vs["source_chunk_ids"] = [sorted(s) for s in per_node_chunks]

    # --- Build edges from co-occurrence ---
    edge_data: Dict[Tuple[int, int], Dict] = defaultdict(
        lambda: {
            "weight": 0,
            "rel_types": [],
            "confidence_scores": [],
            "source_chunk_ids": set(),
        }
    )

    for chunk_idx, gd in enumerate(all_graph_data):
        raw_concepts = gd.get("concepts", []) or []
        concepts = [_normalise(c) for c in raw_concepts]
        concepts = [c for c in concepts if c in name_to_idx]
        relationships = gd.get("relationships", []) or []

        # Build a quick lookup of explicit relationships for this chunk
        rel_lookup: Dict[Tuple[str, str], Dict] = {}
        for rel in relationships:
            src = _normalise(rel.get("source", ""))
            tgt = _normalise(rel.get("target", ""))
            if src in name_to_idx and tgt in name_to_idx:
                key = tuple(sorted((src, tgt)))
                rel_lookup[key] = rel

        # Create edges for every pair of co-occurring concepts (deduped within chunk)
        unique_concepts = list(dict.fromkeys(concepts))
        for i in range(len(unique_concepts)):
            for j in range(i + 1, len(unique_concepts)):
                a, b = unique_concepts[i], unique_concepts[j]
                u, v = sorted((name_to_idx[a], name_to_idx[b]))
                pair_key = (u, v)

                edge_data[pair_key]["weight"] += 1
                edge_data[pair_key]["source_chunk_ids"].add(chunk_idx)

                # Check for an explicit relationship
                rel_key = tuple(sorted((a, b)))
                if rel_key in rel_lookup:
                    rel = rel_lookup[rel_key]
                    edge_data[pair_key]["rel_types"].append(
                        rel.get("relationship_type", "related_to")
                    )
                    edge_data[pair_key]["confidence_scores"].append(
                        rel.get("confidence_score", 0.5)
                    )
                else:
                    edge_data[pair_key]["rel_types"].append("co_occurs")
                    edge_data[pair_key]["confidence_scores"].append(0.5)

    # Add edges to the graph and assign attributes as whole lists in the same
    # order as the edges. Assigning per-index breaks once igraph re-sorts edges.
    if edge_data:
        edges = list(edge_data.keys())
        G.add_edges(edges)

        weights = [edge_data[k]["weight"] for k in edges]
        source_chunk_lists = [sorted(edge_data[k]["source_chunk_ids"]) for k in edges]
        rel_types = []
        confidences = []
        for k in edges:
            rt = edge_data[k]["rel_types"]
            cs = edge_data[k]["confidence_scores"]
            rel_types.append(
                max(set(rt), key=rt.count) if rt else "co_occurs"
            )
            confidences.append(sum(cs) / len(cs) if cs else 0.5)

        G.es["weight"] = weights
        G.es["source_chunk_ids"] = source_chunk_lists
        G.es["relationship_type"] = rel_types
        G.es["confidence_score"] = confidences

    return G, entity_id_map
