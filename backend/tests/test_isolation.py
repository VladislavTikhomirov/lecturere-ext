"""B1: structural per-subject isolation test.

Issues a query against subject A and confirms no path belonging to subject B
is ever opened by LanceDB. Also exercises the path-guard's escape rejection.
"""
from __future__ import annotations

import os
import sys
import pytest

# Make sure the backend package is importable when tests are run from the
# repository root.
_HERE = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_HERE)
sys.path.insert(0, _BACKEND)

from core.retrieval.isolation import (  # noqa: E402
    LANCE_DB_ROOT,
    SubjectIsolationError,
    subject_db_path,
    subject_graph_path,
)


# ---------------------------------------------------------------------------
# Path-guard unit tests
# ---------------------------------------------------------------------------

def test_db_path_for_valid_subject():
    path = subject_db_path(42)
    assert path == os.path.join(LANCE_DB_ROOT, "42.db")


def test_graph_path_for_valid_subject():
    assert subject_graph_path(3).endswith("/3.pkl")


@pytest.mark.parametrize(
    "bad",
    ["../etc/passwd", "1/../2", "abc", 0, -1, "0", "-5", None],
)
def test_guard_rejects_bad_subject_ids(bad):
    with pytest.raises(SubjectIsolationError):
        subject_db_path(bad)


# ---------------------------------------------------------------------------
# Behavioural isolation test
#
# We patch lancedb.connect to (a) record every opened path and (b) return a
# minimal fake table object so search() can run end-to-end without real data.
# The assertion is: no path containing "<other_subject>.db" was opened.
# ---------------------------------------------------------------------------

class _FakeTable:
    def __init__(self):
        self._chunks = []

    def search(self, _embedding):
        return self

    def limit(self, _n):
        return self

    def to_list(self):
        return []


class _FakeDB:
    def __init__(self):
        self._tables = {"documents": _FakeTable()}

    def open_table(self, name):
        return self._tables[name]

    def table_names(self):
        return list(self._tables)

    def create_table(self, *_args, **_kwargs):
        return _FakeTable()

    def drop_table(self, _name):
        pass


def test_query_against_subject_a_does_not_open_subject_b(monkeypatch):
    opened: list[str] = []

    def fake_connect(path, *_args, **_kwargs):
        opened.append(str(path))
        return _FakeDB()

    # Patch BOTH lancedb itself and the alias bound into vector_search.
    import lancedb

    monkeypatch.setattr(lancedb, "connect", fake_connect)

    from core.retrieval import vector_search

    monkeypatch.setattr(vector_search.lancedb, "connect", fake_connect)

    # Avoid loading the real embedding model — return a fake encoder.
    class _FakeModel:
        def encode(self, _text):
            import numpy as np
            return np.zeros(384, dtype="float32")

    monkeypatch.setattr(
        vector_search, "SentenceTransformer", lambda *_a, **_k: _FakeModel()
    )

    subject_a = 1001
    subject_b = 1002

    vector_search.search("anything", subject_a, limit=5)

    assert opened, "vector_search did not open any database"
    for path in opened:
        assert f"{subject_b}.db" not in path, (
            f"isolation breach: query for subject {subject_a} touched "
            f"subject {subject_b}'s data ({path})"
        )
        assert f"{subject_a}.db" in path, (
            f"unexpected path opened: {path}"
        )
