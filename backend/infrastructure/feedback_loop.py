# infrastructure/feedback_loop.py
#
# Collects explicit and implicit user feedback on query responses, stores it
# in SQLite, and provides analytics to surface patterns that can be used to
# improve retrieval quality over time.

import time
import uuid
from typing import Any, Dict, List, Optional

import aiosqlite

from database import DB_PATH


# ------------------------------------------------------------------
# Schema bootstrap
# ------------------------------------------------------------------

async def ensure_feedback_tables(db_path: str = DB_PATH) -> None:
    """Create the feedback tables if they don't already exist."""
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute("""
            CREATE TABLE IF NOT EXISTS query_feedback (
                id TEXT PRIMARY KEY,
                subject_id INTEGER NOT NULL,
                query_text TEXT NOT NULL,
                response_text TEXT NOT NULL,
                rating INTEGER,
                comment TEXT,
                correction TEXT,
                feedback_type TEXT DEFAULT 'explicit',
                created_at REAL NOT NULL
            )
        """)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS retrieval_metrics (
                id TEXT PRIMARY KEY,
                feedback_id TEXT NOT NULL,
                chunk_source TEXT,
                chunk_text TEXT,
                was_relevant INTEGER,
                created_at REAL NOT NULL,
                FOREIGN KEY (feedback_id) REFERENCES query_feedback(id)
            )
        """)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_feedback_subject "
            "ON query_feedback(subject_id)"
        )
        await db.commit()


# ------------------------------------------------------------------
# Feedback collection
# ------------------------------------------------------------------

async def record_feedback(
    subject_id: int,
    query_text: str,
    response_text: str,
    rating: int,
    comment: Optional[str] = None,
    correction: Optional[str] = None,
    feedback_type: str = "explicit",
    db_path: str = DB_PATH,
) -> str:
    """
    Persist a feedback entry. Returns the generated feedback ID.

    Args:
        subject_id: The subject the query was made against.
        query_text: The original user query.
        response_text: The generated response.
        rating: Integer rating (e.g. 1-5, or thumbs-up=1 / thumbs-down=0).
        comment: Optional free-text comment from the user.
        correction: Optional corrected answer from the user.
        feedback_type: 'explicit' (user-submitted) or 'implicit' (inferred).
        db_path: Path to the SQLite database.
    """
    if rating is None or not (0 <= rating <= 5):
        raise ValueError("rating must be an integer between 0 and 5")

    feedback_id = str(uuid.uuid4())
    now = time.time()

    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute(
            """INSERT INTO query_feedback
               (id, subject_id, query_text, response_text, rating, comment,
                correction, feedback_type, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (feedback_id, subject_id, query_text, response_text, rating,
             comment, correction, feedback_type, now),
        )
        await db.commit()

    return feedback_id


async def record_chunk_relevance(
    feedback_id: str,
    chunk_source: str,
    chunk_text: str,
    was_relevant: bool,
    db_path: str = DB_PATH,
) -> None:
    """
    Record whether a specific retrieved chunk was relevant to the user's
    query. Builds a labelled dataset for future retrieval tuning.
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        await db.execute(
            """INSERT INTO retrieval_metrics
               (id, feedback_id, chunk_source, chunk_text, was_relevant, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (str(uuid.uuid4()), feedback_id, chunk_source, chunk_text,
             int(was_relevant), time.time()),
        )
        await db.commit()


# ------------------------------------------------------------------
# Analytics
# ------------------------------------------------------------------

async def get_feedback_summary(
    subject_id: int,
    low_rated_limit: int = 100,
    db_path: str = DB_PATH,
) -> Dict[str, Any]:
    """
    Returns an aggregated summary of feedback for a subject.

    Args:
        low_rated_limit: maximum number of low-rated entries to include in the
            ``low_rated_queries`` list. Does not affect the aggregate counts.
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row

        # Average rating
        cursor = await db.execute(
            "SELECT AVG(rating) as avg_rating, COUNT(*) as total "
            "FROM query_feedback WHERE subject_id = ?",
            (subject_id,),
        )
        row = await cursor.fetchone()
        avg_rating = row["avg_rating"] if row["avg_rating"] is not None else 0
        total = row["total"]

        # Rating distribution
        cursor = await db.execute(
            "SELECT rating, COUNT(*) as cnt FROM query_feedback "
            "WHERE subject_id = ? GROUP BY rating ORDER BY rating",
            (subject_id,),
        )
        distribution = {r["rating"]: r["cnt"] for r in await cursor.fetchall()}

        # Recent low-rated queries (for review)
        cursor = await db.execute(
            "SELECT query_text, response_text, rating, comment, correction "
            "FROM query_feedback WHERE subject_id = ? AND rating <= 2 "
            "ORDER BY created_at DESC LIMIT ?",
            (subject_id, low_rated_limit),
        )
        low_rated = [dict(r) for r in await cursor.fetchall()]

    return {
        "subject_id": subject_id,
        "total_feedback": total,
        "average_rating": round(avg_rating, 2),
        "rating_distribution": distribution,
        "low_rated_queries": low_rated,
    }


async def get_low_quality_chunks(
    subject_id: int,
    db_path: str = DB_PATH,
) -> List[Dict[str, Any]]:
    """
    Identifies chunks that were frequently marked as irrelevant, suggesting
    they may need re-indexing or removal.
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            """
            SELECT rm.chunk_source,
                   COUNT(*) as times_retrieved,
                   SUM(CASE WHEN rm.was_relevant = 0 THEN 1 ELSE 0 END) as times_irrelevant
            FROM retrieval_metrics rm
            JOIN query_feedback qf ON rm.feedback_id = qf.id
            WHERE qf.subject_id = ?
            GROUP BY rm.chunk_source
            HAVING times_irrelevant > times_retrieved / 2
            ORDER BY times_irrelevant DESC
            """,
            (subject_id,),
        )
        return [dict(r) for r in await cursor.fetchall()]


async def get_correction_pairs(
    subject_id: int,
    db_path: str = DB_PATH,
) -> List[Dict[str, str]]:
    """
    Returns query-correction pairs where users provided a corrected answer.
    These can be used for fine-tuning or as few-shot examples.
    """
    async with aiosqlite.connect(db_path) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        cursor = await db.execute(
            "SELECT query_text, response_text, correction FROM query_feedback "
            "WHERE subject_id = ? AND correction IS NOT NULL AND correction != '' "
            "ORDER BY created_at DESC",
            (subject_id,),
        )
        return [dict(r) for r in await cursor.fetchall()]
