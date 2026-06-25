import logging
import time
from typing import Dict, List, Optional

import lancedb
from sentence_transformers import SentenceTransformer

from core.retrieval.isolation import subject_db_path

logger = logging.getLogger(__name__)


# B6 hook — chunk sources the feedback loop has marked as low quality. The
# router injects this set per-query (or it can be set globally for testing).
_LOW_QUALITY_FILTER: set = set()


def set_low_quality_filter(sources: List[str]) -> None:
    """Replace the active low-quality chunk-source filter."""
    global _LOW_QUALITY_FILTER
    _LOW_QUALITY_FILTER = set(sources or [])


def search(
    query: str,
    subject_id: int,
    limit: int = 50,
    embedding_model: str = 'all-MiniLM-L6-v2',
    low_quality_sources: Optional[List[str]] = None,
) -> List[Dict]:
    """
    Performs a vector similarity search against the LanceDB store for a given
    subject.

    Each returned result carries the ``graph_entity_ids`` field written by the
    indexing pipeline, enabling the caller to expand context via the knowledge
    graph.

    Args:
        query: The natural-language query string.
        subject_id: The subject / namespace to search within.
        limit: Maximum number of candidate chunks to return.
        embedding_model: SentenceTransformer model name used for encoding.

    Returns:
        A list of result dicts (LanceDB rows), or an empty list when the
        database or table does not exist.

    Raises:
        ValueError: Re-raised for errors unrelated to missing tables.
    """
    db_path = subject_db_path(subject_id)

    model = SentenceTransformer(embedding_model)
    query_embedding = model.encode(query)

    logger.info("Searching subject %s for initial candidates...", subject_id)
    db = lancedb.connect(db_path)
    table = db.open_table("documents")

    results = table.search(query_embedding).limit(limit).to_list()

    # Demote / drop chunks flagged by the feedback loop as repeatedly irrelevant.
    blocked = set(low_quality_sources or _LOW_QUALITY_FILTER)
    if blocked:
        results = [r for r in results if r.get("source") not in blocked]

    logger.info("Found %d candidate(s) for subject %s.", len(results), subject_id)
    return results


def extract_entity_ids(results: List[Dict]) -> List[str]:
    """
    Extracts the unique ``graph_entity_ids`` from a list of vector-search
    results.  These IDs can be handed to ``graph_traversal`` to expand the
    retrieval context via the knowledge graph.

    Args:
        results: Vector-search result dicts containing a
            ``graph_entity_ids`` field.

    Returns:
        A deduplicated list of entity-id strings.
    """
    seen = set()
    ids: List[str] = []
    for result in results:
        for eid in result.get("graph_entity_ids", []):
            if eid not in seen:
                seen.add(eid)
                ids.append(eid)
    return ids
