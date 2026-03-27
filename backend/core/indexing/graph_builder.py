import uuid
from collections import defaultdict
from typing import Dict, List, Tuple

import igraph as ig


def build_graph(
    chunks: List[str],
    all_graph_data: List[Dict],
) -> Tuple[ig.Graph, Dict[str, str]]:
    """
    Builds an igraph Graph from chunks and their extracted graph data.

    Nodes represent entities (concepts). Each node carries:
      - name: the canonical entity name
      - source_chunk_ids: list of chunk indices where the entity appears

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
    # --- Collect all unique entities and assign stable IDs ---
    entity_names: List[str] = []
    entity_set: set = set()
    for gd in all_graph_data:
        for concept in gd.get("concepts", []):
            if concept not in entity_set:
                entity_names.append(concept)
                entity_set.add(concept)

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
    G.vs["source_chunk_ids"] = [[] for _ in entity_names]

    # Track which chunks each entity appears in
    for chunk_idx, gd in enumerate(all_graph_data):
        for concept in gd.get("concepts", []):
            idx = name_to_idx.get(concept)
            if idx is not None:
                G.vs[idx]["source_chunk_ids"].append(chunk_idx)

    # --- Build edges from co-occurrence ---
    edge_data: Dict[Tuple[int, int], Dict] = defaultdict(
        lambda: {
            "weight": 0,
            "rel_types": [],
            "confidence_scores": [],
            "source_chunk_ids": [],
        }
    )

    for chunk_idx, gd in enumerate(all_graph_data):
        concepts = gd.get("concepts", [])
        relationships = gd.get("relationships", [])

        # Build a quick lookup of explicit relationships for this chunk
        rel_lookup: Dict[Tuple[str, str], Dict] = {}
        for rel in relationships:
            src, tgt = rel.get("source", ""), rel.get("target", "")
            if src in name_to_idx and tgt in name_to_idx:
                key = tuple(sorted((src, tgt)))
                rel_lookup[key] = rel

        # Create edges for every pair of co-occurring concepts
        for i in range(len(concepts)):
            for j in range(i + 1, len(concepts)):
                a, b = concepts[i], concepts[j]
                if a not in name_to_idx or b not in name_to_idx:
                    continue
                u, v = sorted((name_to_idx[a], name_to_idx[b]))
                pair_key = (u, v)

                edge_data[pair_key]["weight"] += 1
                edge_data[pair_key]["source_chunk_ids"].append(chunk_idx)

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

    # Add edges to the graph
    if edge_data:
        edges = list(edge_data.keys())
        G.add_edges(edges)

        for idx, (pair, data) in enumerate(edge_data.items()):
            G.es[idx]["weight"] = data["weight"]
            G.es[idx]["source_chunk_ids"] = data["source_chunk_ids"]

            # Most frequent relationship type
            if data["rel_types"]:
                G.es[idx]["relationship_type"] = max(
                    set(data["rel_types"]), key=data["rel_types"].count
                )
            else:
                G.es[idx]["relationship_type"] = "co_occurs"

            # Average confidence score
            if data["confidence_scores"]:
                G.es[idx]["confidence_score"] = sum(
                    data["confidence_scores"]
                ) / len(data["confidence_scores"])
            else:
                G.es[idx]["confidence_score"] = 0.5

    return G, entity_id_map
