import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Set

import igraph as ig
import leidenalg
from sentence_transformers import CrossEncoder


# ---------------------------------------------------------------------------
# Graph construction (query-time graph built from retrieved chunks)
# ---------------------------------------------------------------------------

def construct_igraph_from_chunks(chunks: List[Dict]) -> ig.Graph:
    """
    Builds an igraph Graph from a list of retrieved chunks using an inverted
    index on shared concepts.  Nodes are chunk indices.
    """
    num_chunks = len(chunks)
    G = ig.Graph(n=num_chunks, directed=False)

    concept_to_chunks: Dict[str, List[int]] = defaultdict(list)
    for i, chunk in enumerate(chunks):
        for concept in chunk.get('concepts') or []:
            concept_to_chunks[concept].append(i)

    edge_weights: Dict[tuple, int] = defaultdict(int)
    for concept, chunk_indices in concept_to_chunks.items():
        for i in range(len(chunk_indices)):
            for j in range(i + 1, len(chunk_indices)):
                u, v = sorted((chunk_indices[i], chunk_indices[j]))
                edge_weights[(u, v)] += 1

    edges = list(edge_weights.keys())
    weights = list(edge_weights.values())

    if edges:
        G.add_edges(edges)
        G.es['weight'] = weights

    return G


# ---------------------------------------------------------------------------
# Community detection
# ---------------------------------------------------------------------------

def detect_communities(graph: ig.Graph) -> "leidenalg.VertexPartition":
    """
    Runs the Leiden algorithm on the graph and returns the partition.
    """
    print(f"[{time.time()}] Running Leiden algorithm for community detection...")
    partition = leidenalg.find_partition(
        graph, leidenalg.ModularityVertexPartition, weights='weight'
    )
    print(f"[{time.time()}] Found {len(partition)} communities.")
    return partition


def select_community_chunks(
    results: List[Dict],
    partition: "leidenalg.VertexPartition",
    num_seeds: int = 5,
) -> List[Dict]:
    """
    Given Leiden communities, selects all chunks that belong to the same
    communities as the top *num_seeds* seed chunks (the highest-ranked vector
    search hits).
    """
    seed_indices = range(min(num_seeds, len(results)))
    seed_communities: Set[int] = set()

    for seed_index in seed_indices:
        seed_communities.add(partition.membership[seed_index])

    print(f"[{time.time()}] Seed chunks belong to communities: {seed_communities}")

    final_chunk_indices: Set[int] = set()
    for community_id in seed_communities:
        for member_index in partition[community_id]:
            final_chunk_indices.add(member_index)

    return [results[i] for i in sorted(final_chunk_indices)]


# ---------------------------------------------------------------------------
# Neighborhood traversal
# ---------------------------------------------------------------------------

def neighborhood_search(
    graph: ig.Graph,
    seed_nodes: List[int],
    depth: int = 2,
) -> List[int]:
    """
    Returns the *depth*-hop neighborhood of *seed_nodes* in the graph.
    """
    neighborhood = set(seed_nodes)
    for _ in range(depth):
        new_nodes: Set[int] = set()
        for node in neighborhood:
            new_nodes.update(graph.neighbors(node))
        neighborhood.update(new_nodes)
    return list(neighborhood)


def multi_hop_traversal(
    graph: ig.Graph,
    start_nodes: List[int],
    depth: int = 3,
    relationship_types: Optional[List[str]] = None,
) -> Set[int]:
    """
    Multi-hop traversal from a set of start nodes.
    """
    return set(neighborhood_search(graph, start_nodes, depth))


def expand_context_with_neighborhood(
    graph: ig.Graph,
    nodes: Set[int],
    chunks: List[Dict],
    depth: int = 1,
) -> List[Dict]:
    """
    Expands the context by including the neighbors of the given nodes.
    """
    expanded_nodes = set(nodes)
    for _ in range(depth):
        new_nodes: Set[int] = set()
        for node in expanded_nodes:
            new_nodes.update(graph.neighbors(node))
        expanded_nodes.update(new_nodes)

    return [chunks[i] for i in sorted(expanded_nodes) if i < len(chunks)]


# ---------------------------------------------------------------------------
# Dual-link expansion  (Phase 3 Req 2)
# ---------------------------------------------------------------------------

def expand_via_graph_entity_ids(
    graph: ig.Graph,
    entity_ids: List[str],
    all_results: List[Dict],
    depth: int = 1,
) -> List[Dict]:
    """
    Takes a list of ``graph_entity_ids`` (extracted from vector-search hits)
    and finds nodes in the query-time chunk graph whose chunks reference those
    entities.  It then expands the neighbourhood and returns the additional
    chunks.

    This is the bridge that links the vector index back to the knowledge graph:
      vector hit  ->  graph_entity_ids  ->  graph nodes  ->  neighbourhood

    Args:
        graph: The query-time chunk graph built by
            ``construct_igraph_from_chunks``.
        entity_ids: Entity UUIDs pulled from the top vector-search results.
        all_results: The full list of retrieved chunks (graph nodes correspond
            to indices in this list).
        depth: How many hops to expand.

    Returns:
        The expanded list of context chunks (may include duplicates removed by
        the caller).
    """
    if not entity_ids:
        return []

    entity_id_set = set(entity_ids)

    # Find chunk indices that contain at least one of the target entities
    seed_nodes: List[int] = []
    for idx, chunk in enumerate(all_results):
        chunk_eids = set(chunk.get("graph_entity_ids", []))
        if chunk_eids & entity_id_set:
            seed_nodes.append(idx)

    if not seed_nodes:
        return []

    expanded_indices = neighborhood_search(graph, seed_nodes, depth)
    return [all_results[i] for i in expanded_indices if i < len(all_results)]


# ---------------------------------------------------------------------------
# Reranking / fusion helpers
# ---------------------------------------------------------------------------

def rerank_with_cross_encoder(
    query: str,
    results: List[Dict],
    model_name: str = 'cross-encoder/ms-marco-MiniLM-L-6-v2',
) -> List[Dict]:
    """
    Reranks results using a cross-encoder model.
    """
    model = CrossEncoder(model_name)
    pairs = [(query, result['text']) for result in results]
    scores = model.predict(pairs)

    for result, score in zip(results, scores):
        result['score'] = float(score)

    return sorted(results, key=lambda x: x['score'], reverse=True)


def reciprocal_rank_fusion(
    results_list: List[List[Any]],
    k: int = 60,
) -> List[Any]:
    """
    Combines multiple ranked lists using Reciprocal Rank Fusion.
    """
    fused_scores: Dict[Any, float] = defaultdict(float)
    for results in results_list:
        for i, result in enumerate(results):
            rank = i + 1
            fused_scores[result] += 1 / (k + rank)

    reranked = sorted(fused_scores.items(), key=lambda item: item[1], reverse=True)
    return [item[0] for item in reranked]
