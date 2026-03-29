# infrastructure/cache_manager.py
#
# Semantic cache for RAG queries. Caches query embeddings alongside their
# generated responses so that semantically similar repeat queries can be
# served instantly without hitting the LLM.

import hashlib
import json
import os
import time
from typing import Dict, List, Optional, Tuple

import lancedb
import numpy as np
from sentence_transformers import SentenceTransformer

CACHE_TABLE = "_query_cache"
EMBEDDING_MODEL = "all-MiniLM-L6-v2"
DEFAULT_TTL = 3600  # seconds

_BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_LANCE_DB_DIR = os.path.join(_BACKEND_DIR, "lance_db")


class CacheManager:
    """
    A semantic query cache backed by LanceDB.

    Workflow:
      1. Before running the full retrieval pipeline, call ``lookup()``.
         If a semantically similar query was answered recently, the cached
         response is returned immediately.
      2. After generating a fresh response, call ``store()`` to cache it
         for future use.
    """

    def __init__(
        self,
        subject_id: int,
        ttl: int = DEFAULT_TTL,
        similarity_threshold: float = 0.92,
        embedding_model: str = EMBEDDING_MODEL,
    ):
        self.subject_id = subject_id
        self.ttl = ttl
        self.similarity_threshold = similarity_threshold
        self._model = SentenceTransformer(embedding_model)

        self._db_path = os.path.join(_LANCE_DB_DIR, f"{subject_id}.db")
        os.makedirs(os.path.dirname(self._db_path), exist_ok=True)
        self._db = lancedb.connect(self._db_path)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def lookup(self, query: str) -> Optional[str]:
        """
        Search the cache for a semantically similar query.

        Returns the cached response string if a close-enough match is found
        within the TTL window, otherwise ``None``.
        """
        if CACHE_TABLE not in self._db.table_names():
            return None

        query_embedding = self._model.encode(query)
        table = self._db.open_table(CACHE_TABLE)

        try:
            results = table.search(query_embedding).limit(1).to_list()
        except Exception:
            return None

        if not results:
            return None

        best = results[0]

        # Check similarity (LanceDB returns _distance; lower = closer)
        distance = best.get("_distance", float("inf"))
        # Convert L2 distance to approximate cosine similarity
        similarity = 1 - (distance / 2)

        if similarity < self.similarity_threshold:
            return None

        # Check TTL
        cached_at = best.get("cached_at", 0)
        if time.time() - cached_at > self.ttl:
            return None

        print(f"[cache] HIT for query (similarity={similarity:.3f})")
        return best.get("response", None)

    def store(self, query: str, response: str) -> None:
        """
        Store a query-response pair in the cache.
        """
        query_embedding = self._model.encode(query)

        record = {
            "vector": query_embedding,
            "query_text": query,
            "response": response,
            "query_hash": _hash(query),
            "cached_at": time.time(),
        }

        if CACHE_TABLE in self._db.table_names():
            table = self._db.open_table(CACHE_TABLE)
            # Remove exact duplicate queries before inserting
            try:
                table.delete(f"query_hash = '{_hash(query)}'")
            except Exception:
                pass
            table.add([record])
        else:
            self._db.create_table(CACHE_TABLE, data=[record])

        print(f"[cache] STORED response for query")

    def invalidate(self, query: Optional[str] = None) -> int:
        """
        Invalidate cache entries.

        If *query* is given, only the exact match is removed. Otherwise the
        entire cache table is dropped.

        Returns the number of entries removed (approximate).
        """
        if CACHE_TABLE not in self._db.table_names():
            return 0

        table = self._db.open_table(CACHE_TABLE)

        if query is not None:
            try:
                table.delete(f"query_hash = '{_hash(query)}'")
            except Exception:
                pass
            return 1

        self._db.drop_table(CACHE_TABLE)
        print("[cache] Full cache invalidated")
        return -1  # unknown count

    def evict_expired(self) -> int:
        """
        Remove all entries older than the TTL.  Returns count removed.
        """
        if CACHE_TABLE not in self._db.table_names():
            return 0

        cutoff = time.time() - self.ttl
        table = self._db.open_table(CACHE_TABLE)
        try:
            table.delete(f"cached_at < {cutoff}")
        except Exception:
            return 0
        print(f"[cache] Evicted entries older than {self.ttl}s")
        return -1


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
