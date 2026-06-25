"""Subject-isolation guard.

Every storage path that holds per-subject data must be constructed via
:func:`subject_db_path` (LanceDB) or :func:`subject_graph_path` (persistent
igraph). The guard validates that the resulting path resolves *inside* the
per-subject directory we expect; anything else raises and the caller cannot
accidentally open a neighbour subject's data.
"""
from __future__ import annotations

import os
from typing import Union

_BACKEND_DIR = os.path.dirname(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
)
LANCE_DB_ROOT = os.path.join(_BACKEND_DIR, "lance_db")
GRAPH_ROOT = os.path.join(_BACKEND_DIR, "graphs")


class SubjectIsolationError(RuntimeError):
    """Raised when a caller asks for a path that would escape its subject."""


def _coerce_subject_id(subject_id: Union[int, str]) -> int:
    try:
        sid = int(subject_id)
    except (TypeError, ValueError) as exc:
        raise SubjectIsolationError(
            f"subject_id must be an integer, got {subject_id!r}"
        ) from exc
    if sid <= 0:
        raise SubjectIsolationError(
            f"subject_id must be positive, got {sid}"
        )
    return sid


def _assert_under(root: str, candidate: str) -> None:
    root_real = os.path.realpath(root)
    cand_real = os.path.realpath(candidate)
    common = os.path.commonpath([root_real, cand_real])
    if common != root_real:
        raise SubjectIsolationError(
            f"Resolved path escapes subject root: {cand_real} not under {root_real}"
        )


def subject_db_path(subject_id: Union[int, str]) -> str:
    """Return the LanceDB directory for *subject_id*. Creates the root if missing."""
    sid = _coerce_subject_id(subject_id)
    os.makedirs(LANCE_DB_ROOT, exist_ok=True)
    candidate = os.path.join(LANCE_DB_ROOT, f"{sid}.db")
    _assert_under(LANCE_DB_ROOT, candidate)
    return candidate


def subject_graph_path(subject_id: Union[int, str]) -> str:
    """Return the persistent-graph file path for *subject_id*."""
    sid = _coerce_subject_id(subject_id)
    os.makedirs(GRAPH_ROOT, exist_ok=True)
    candidate = os.path.join(GRAPH_ROOT, f"{sid}.pkl")
    _assert_under(GRAPH_ROOT, candidate)
    return candidate
