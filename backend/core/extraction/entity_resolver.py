from difflib import SequenceMatcher
from typing import Dict, List, Tuple


def _normalise(name: str) -> str:
    """Lower-case, strip whitespace and common suffixes for comparison."""
    name = name.lower().strip()
    # Remove common corporate / academic suffixes
    for suffix in (" inc.", " inc", " llc", " ltd", " corp.", " corp", " co."):
        if name.endswith(suffix):
            name = name[: -len(suffix)].strip()
    return name


def _similarity(a: str, b: str) -> float:
    """Return a 0-1 similarity score between two strings."""
    return SequenceMatcher(None, _normalise(a), _normalise(b)).ratio()


def resolve_entities(
    entities: List[str],
    similarity_threshold: float = 0.85,
) -> Tuple[List[str], Dict[str, str]]:
    """
    Deduplicates a list of entity names by merging near-duplicates.

    For example, "Apple" and "Apple Inc." will be merged into one canonical
    name.  The canonical name is the longest variant (usually the most
    descriptive).

    Args:
        entities: Raw list of entity names (may contain duplicates / variants).
        similarity_threshold: Minimum similarity score to consider two names
            as referring to the same entity.

    Returns:
        A tuple of:
          - resolved: The deduplicated list of canonical entity names.
          - mapping: A dict mapping every original name to its canonical form.
    """
    if not entities:
        return [], {}

    # Group entities into clusters of near-duplicates
    clusters: List[List[str]] = []

    for entity in entities:
        merged = False
        for cluster in clusters:
            # Compare against the first (canonical) member of each cluster
            if _similarity(entity, cluster[0]) >= similarity_threshold:
                cluster.append(entity)
                merged = True
                break
        if not merged:
            clusters.append([entity])

    # Pick canonical name per cluster: longest variant (most descriptive)
    mapping: Dict[str, str] = {}
    resolved: List[str] = []

    for cluster in clusters:
        canonical = max(cluster, key=len)
        resolved.append(canonical)
        for variant in cluster:
            mapping[variant] = canonical

    return resolved, mapping


def resolve_entities_across_chunks(
    all_graph_data: List[Dict],
    similarity_threshold: float = 0.85,
) -> Tuple[List[Dict], Dict[str, str]]:
    """
    Resolves entities across all chunks and rewrites the graph data in-place
    so that every concept and relationship uses the canonical entity name.

    Args:
        all_graph_data: List of dicts produced by the entity extractor, each
            containing "concepts" and optionally "relationships".
        similarity_threshold: Threshold for merging entity names.

    Returns:
        A tuple of:
          - The updated graph-data list (same objects, mutated).
          - The global entity mapping.
    """
    # Collect every entity across all chunks
    all_entities: List[str] = []
    for gd in all_graph_data:
        all_entities.extend(gd.get("concepts", []))

    _, mapping = resolve_entities(all_entities, similarity_threshold)

    # Rewrite concepts and relationships using canonical names
    for gd in all_graph_data:
        gd["concepts"] = list(
            dict.fromkeys(mapping.get(c, c) for c in gd.get("concepts", []))
        )
        for rel in gd.get("relationships", []):
            rel["source"] = mapping.get(rel["source"], rel["source"])
            rel["target"] = mapping.get(rel["target"], rel["target"])

    return all_graph_data, mapping
