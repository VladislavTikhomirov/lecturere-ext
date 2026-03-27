# backend/graphrag.py
#
# Thin orchestration layer.  All logic now lives in core/ and infrastructure/.
# This file preserves the public API consumed by api/routes.py.

from typing import AsyncGenerator, Generator, List, Dict

from core.generation import get_llm_response, generate_response
from core.retrieval.router import route_query


# --- Main entry point (used by api/routes.py) ---

async def stream_wrapper_optimized(query: str, subject_id: int) -> AsyncGenerator[str, None]:
    """
    Async generator that routes the query through the hybrid retrieval
    engine and streams the answer back.
    """
    async for chunk in route_query(query, subject_id):
        yield chunk
