"""Embedding-similarity query classifier.

Replaces the keyword-list heuristic that mis-classified queries like
"difference between a list and a tuple" as COMPLEX. Each tier is anchored by
a small labelled set of example queries; at classify-time we embed the
incoming query and pick the tier whose nearest example is closest.

Falls back to a conservative SIMPLE label if the embedding model fails to
load (e.g. during offline tests). Embeddings are computed once at import
time so per-query overhead is one encode + cosine.
"""
from __future__ import annotations

import logging
from typing import Dict, List, Optional, Tuple

import numpy as np

logger = logging.getLogger(__name__)


SIMPLE = "SIMPLE"
MODERATE = "MODERATE"
COMPLEX = "COMPLEX"


# Labelled exemplars per tier. Keep these short and representative; the
# nearest-neighbour vote, not exhaustive coverage, is what matters.
_EXEMPLARS: Dict[str, List[str]] = {
    SIMPLE: [
        "what is a hash table",
        "define recursion",
        "when did world war two end",
        "who wrote hamlet",
        "what does HTTP stand for",
        "list the planets in the solar system",
        "what is the boiling point of water",
        "difference between a list and a tuple",
        "what's the syntax for a for loop in python",
        "give me the formula for kinetic energy",
    ],
    MODERATE: [
        "explain how a transformer model works",
        "describe the role of mitochondria in a cell",
        "summarize the causes of the french revolution",
        "what is the relationship between supply and demand",
        "overview of object-oriented programming",
        "explain the difference between TCP and UDP and when to use each",
        "describe gradient descent and how it minimises loss",
        "how is photosynthesis related to cellular respiration",
        "elaborate on the concept of recursion with a practical example",
        "explain the role of enzymes in metabolic pathways",
    ],
    COMPLEX: [
        "compare and contrast convolutional and recurrent neural networks for sequence modelling",
        "analyse the trade-offs between SQL and NoSQL databases in a high-throughput pipeline",
        "evaluate the implications of quantum supremacy for modern cryptography",
        "discuss the advantages and disadvantages of microservices over monoliths under scaling pressure",
        "how do CAP theorem trade-offs influence the design of distributed databases",
        "analyse the historical and economic causes of the great depression and their interplay",
        "evaluate the pros and cons of using transformers vs CNNs for image classification",
        "what are the deep implications of climate change on global food security",
        "compare keynesian and monetarist responses to economic recessions",
        "examine the trade-offs of static vs dynamic typing in large codebases",
    ],
}


class _EmbeddingClassifier:
    """Lazily builds the exemplar embedding matrix on first call."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2"):
        self._model_name = model_name
        self._model = None
        self._matrix: Optional[np.ndarray] = None
        self._labels: List[str] = []

    def _ensure_loaded(self) -> bool:
        if self._matrix is not None:
            return True
        try:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self._model_name)
            phrases: List[str] = []
            labels: List[str] = []
            for tier, examples in _EXEMPLARS.items():
                for ex in examples:
                    phrases.append(ex)
                    labels.append(tier)
            mat = self._model.encode(phrases, normalize_embeddings=True)
            self._matrix = np.asarray(mat, dtype=np.float32)
            self._labels = labels
            return True
        except Exception as exc:  # noqa: BLE001
            logger.warning("Classifier could not load embeddings: %s", exc)
            self._matrix = None
            return False

    def classify(self, query: str) -> str:
        if not self._ensure_loaded():
            return SIMPLE  # safe default
        embedding = self._model.encode([query], normalize_embeddings=True)[0]
        sims = self._matrix @ np.asarray(embedding, dtype=np.float32)
        best = int(np.argmax(sims))
        return self._labels[best]


_CLASSIFIER = _EmbeddingClassifier()


def classify(query: str) -> str:
    """Return SIMPLE / MODERATE / COMPLEX for ``query``.

    The router's image and web_required tiers are not handled here — those
    are decided by upstream signals (photo attachment, missing local data).
    """
    return _CLASSIFIER.classify(query)


def reset_for_tests() -> None:
    """Discard cached embeddings — used by unit tests with mocked models."""
    global _CLASSIFIER
    _CLASSIFIER = _EmbeddingClassifier()
