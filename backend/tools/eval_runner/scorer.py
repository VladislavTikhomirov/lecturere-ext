"""Scoring helpers for the eval harness.

Three signals per example:
  - source_recall: fraction of ``expected_sources`` that appeared in the
    retrieved chunks. Recall (not Jaccard) because expected_sources is a
    minimum bar — extra retrievals are fine.
  - answer_similarity: cosine similarity between embedded actual and
    expected answers.
  - tier_match: whether the classifier picked the expected complexity tier
    (None if not specified in the dataset).
"""
from __future__ import annotations

import logging
from typing import Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)


_embedder = None


def _get_embedder():
    global _embedder
    if _embedder is None:
        from sentence_transformers import SentenceTransformer

        _embedder = SentenceTransformer("all-MiniLM-L6-v2")
    return _embedder


def source_recall(retrieved_sources: Iterable[str], expected: Iterable[str]) -> float:
    """Fraction of *expected* source filenames that appear in *retrieved*."""
    expected_set = {s.strip() for s in expected if s and s.strip()}
    if not expected_set:
        return 1.0  # nothing to find = trivially satisfied
    retrieved_set = {s.strip() for s in retrieved_sources if s}
    found = sum(1 for s in expected_set if s in retrieved_set)
    return found / len(expected_set)


def answer_similarity(actual: str, expected: str) -> float:
    """Cosine similarity in [-1, 1]. Returns 0.0 if either side is empty."""
    if not actual.strip() or not expected.strip():
        return 0.0
    try:
        import numpy as np

        model = _get_embedder()
        embeddings = model.encode([actual, expected], normalize_embeddings=True)
        return float(np.dot(embeddings[0], embeddings[1]))
    except Exception as exc:
        logger.warning("Could not compute answer similarity: %s", exc)
        return 0.0


def tier_match(actual_tier: Optional[str], expected_tier: Optional[str]) -> Optional[bool]:
    if not expected_tier:
        return None
    if not actual_tier:
        return False
    return actual_tier.strip().upper() == expected_tier.strip().upper()
