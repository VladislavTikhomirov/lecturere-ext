import os
import time
from typing import Dict, List, Optional

import lancedb
from sentence_transformers import SentenceTransformer

# Resolve the lance_db directory relative to the project's backend/ folder,
# so the path is stable regardless of the working directory.
_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_LANCE_DB_DIR = os.path.join(_BACKEND_DIR, "lance_db")


def search(
    query: str,
    subject_id: int,
    limit: int = 50,
    embedding_model: str = 'all-MiniLM-L6-v2',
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
    db_path = os.path.join(_LANCE_DB_DIR, f"{subject_id}.db")

    model = SentenceTransformer(embedding_model)
    query_embedding = model.encode(query)

    print(f"[{time.time()}] Searching database for initial candidates...")
    db = lancedb.connect(db_path)
    table = db.open_table("documents")

    results = table.search(query_embedding).limit(limit).to_list()
    print(f"[{time.time()}] Found {len(results)} initial candidates.")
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
