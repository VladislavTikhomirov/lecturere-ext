"""One-command smoke test (C3).

Runs in-process — no need to boot the Node or FastAPI server. It uses an
ephemeral subject id well outside the user's normal range, ingests a small
fixed document, runs three canned queries, and cleans up after itself.

Exits non-zero if ingestion fails, retrieval returns no chunks, or any
canned query produces an empty / unstructured answer.
"""
from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_BACKEND = _HERE.parents[2]
sys.path.insert(0, str(_BACKEND))

from core.retrieval.isolation import (  # noqa: E402
    subject_db_path, subject_graph_path,
)
from core.retrieval.router import route_query  # noqa: E402
from ingestion import process_file_async  # noqa: E402

logger = logging.getLogger("smoke_test")

# Use a huge id so we don't collide with any real user subject.
SMOKE_SUBJECT_ID = 999_999
CANNED_QUERIES = [
    ("What does photosynthesis produce?", ["oxygen", "glucose"]),
    ("What are mitochondria?", ["mitochondria", "atp"]),
    ("What does Newton's second law say?", ["force", "mass", "acceleration"]),
]


async def _cleanup() -> None:
    lance_dir = subject_db_path(SMOKE_SUBJECT_ID)
    if os.path.exists(lance_dir):
        shutil.rmtree(lance_dir, ignore_errors=True)
    graph_file = subject_graph_path(SMOKE_SUBJECT_ID)
    for path in (graph_file, graph_file + ".entities.json"):
        if os.path.exists(path):
            try:
                os.remove(path)
            except OSError:
                pass


def _check(answer: str, must_contain: list) -> list:
    """Return list of substrings that were expected but missing (case-insensitive)."""
    lo = answer.lower()
    return [w for w in must_contain if w.lower() not in lo]


async def _run_query(query: str) -> str:
    parts: list = []
    async for chunk in route_query(
        query, SMOKE_SUBJECT_ID, subject_name="Biology", enable_cache=False
    ):
        if chunk.startswith("STATUS:"):
            continue
        parts.append(chunk)
    return "".join(parts)


async def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    try:
        await _cleanup()  # start clean

        sample = _HERE.parent / "sample.txt"
        if not sample.exists():
            print(f"FAIL: sample document missing at {sample}", file=sys.stderr)
            return 2

        print("[1/3] ingesting sample document...")
        chunks = await process_file_async(str(sample), SMOKE_SUBJECT_ID)
        if chunks <= 0:
            print("FAIL: ingestion returned 0 chunks", file=sys.stderr)
            return 2
        print(f"      ingested {chunks} chunk(s)")

        print("[2/3] running canned queries...")
        failures: list = []
        for i, (query, expected) in enumerate(CANNED_QUERIES, 1):
            print(f"      Q{i}: {query}")
            answer = await _run_query(query)
            if not answer.strip():
                failures.append(f"Q{i}: empty answer")
                continue
            missing = _check(answer, expected)
            if missing:
                failures.append(f"Q{i}: missing expected terms {missing}")

        print("[3/3] cleanup")
        await _cleanup()

        if failures:
            print("\nSMOKE TEST FAILED:")
            for f in failures:
                print(f"  - {f}")
            return 1

        print("\nSMOKE TEST PASSED")
        return 0

    except Exception as exc:
        await _cleanup()
        print(f"FAIL: smoke test crashed: {exc}", file=sys.stderr)
        logger.exception("smoke test crash")
        return 2


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
