"""Reindex a subject from disk (C4).

Reads the ``documents`` table for the subject, deletes the existing LanceDB
table + persistent graph, then re-runs ``process_file_async`` on each
on-disk source file. Finally re-runs graph maintenance so community
summaries are refreshed.

Usage:
    python -m tools.reindex --subject 7
    python -m tools.reindex --subject 7 --dry-run
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import os
import shutil
import sys
from pathlib import Path

_HERE = Path(__file__).resolve()
_BACKEND = _HERE.parents[2]
sys.path.insert(0, str(_BACKEND))

import aiosqlite  # noqa: E402

from core.retrieval.isolation import (  # noqa: E402
    subject_db_path, subject_graph_path,
)
from database import DB_PATH  # noqa: E402
from infrastructure.graph_maintenance import run_maintenance_async  # noqa: E402
from ingestion import process_file_async  # noqa: E402

logger = logging.getLogger("reindex")


async def _fetch_documents(subject_id: int) -> list:
    async with aiosqlite.connect(DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        cur = await db.execute(
            "SELECT id, file_name, file_path FROM documents WHERE subject_id = ?",
            (subject_id,),
        )
        rows = await cur.fetchall()
        await cur.close()
        return [dict(r) for r in rows]


def _wipe(subject_id: int) -> None:
    lance_dir = subject_db_path(subject_id)
    if os.path.exists(lance_dir):
        logger.info("Removing LanceDB at %s", lance_dir)
        shutil.rmtree(lance_dir, ignore_errors=True)
    graph_file = subject_graph_path(subject_id)
    for path in (graph_file, graph_file + ".entities.json"):
        if os.path.exists(path):
            logger.info("Removing %s", path)
            try:
                os.remove(path)
            except OSError as exc:
                logger.warning("Could not remove %s: %s", path, exc)


async def reindex(subject_id: int, dry_run: bool) -> int:
    docs = await _fetch_documents(subject_id)
    if not docs:
        print(f"No documents found in DB for subject {subject_id}")
        return 1

    missing = [d for d in docs if not os.path.exists(d["file_path"])]
    if missing:
        print("Some source files are missing on disk:")
        for d in missing:
            print(f"  - {d['file_path']}")
        if not dry_run:
            print("Aborting before any destructive changes were made.")
            return 1

    print(f"Subject {subject_id}: {len(docs)} document(s) to re-ingest")
    for d in docs:
        print(f"  - {d['file_name']} ({d['file_path']})")

    if dry_run:
        print("\nDry run — no changes made.")
        return 0

    _wipe(subject_id)

    total_chunks = 0
    for d in docs:
        print(f"Ingesting {d['file_name']}...")
        try:
            n = await process_file_async(d["file_path"], subject_id)
            total_chunks += n
            print(f"  ✓ {n} chunk(s)")
        except Exception as exc:
            print(f"  ✗ failed: {exc}")
            logger.exception("Ingest failure for %s", d["file_path"])

    print(f"Total chunks: {total_chunks}")
    print("Refreshing community summaries...")
    result = await run_maintenance_async(subject_id)
    print(f"Maintenance: {result}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Rebuild a subject's vectors and persistent graph from "
                    "its on-disk source documents.",
    )
    parser.add_argument("--subject", type=int, required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    return asyncio.run(reindex(args.subject, args.dry_run))


if __name__ == "__main__":
    raise SystemExit(main())
