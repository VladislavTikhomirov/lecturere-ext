# core/generation.py
#
# Synthesises raw text chunks and graph relationships into a final prompt
# for the LLM, then streams the response.

import logging
import time
from typing import Dict, Generator, List, Optional

from core.llm import Purpose, get_provider

logger = logging.getLogger(__name__)


def _format_chunk_context(search_results: List[Dict]) -> str:
    """
    Formats retrieved text chunks into a numbered context block.
    """
    parts = []
    for i, result in enumerate(search_results, 1):
        title = result.get("title", "Untitled")
        text = result.get("text", "")
        parts.append(f"[{i}] Source Title: {title}\nContent: {text}")
    return "\n\n---\n\n".join(parts)


def _format_relationship_context(search_results: List[Dict]) -> str:
    """
    Extracts graph-relationship metadata carried on the chunks (if present)
    and formats it as supplementary structured context for the LLM.

    Relationships are attached per-chunk during the extraction pipeline (Phase
    2) as a ``relationships`` list of dicts with ``source``, ``target``,
    ``relationship_type``, and ``confidence_score``.
    """
    lines: List[str] = []
    seen = set()

    for result in search_results:
        for rel in result.get("relationships", []):
            src = rel.get("source", "?")
            tgt = rel.get("target", "?")
            rtype = rel.get("relationship_type", "related_to")
            conf = rel.get("confidence_score", "?")
            key = (src, tgt, rtype)
            if key not in seen:
                seen.add(key)
                lines.append(f"- {src}  --[{rtype}]-->  {tgt}  (confidence: {conf})")

    return "\n".join(lines) if lines else ""


def generate_response(
    query: str,
    search_results: List[Dict],
    community_summaries: Optional[List[str]] = None,
    subject_name: Optional[str] = None,
    correction_pairs: Optional[List[Dict[str, str]]] = None,
) -> Generator[str, None, None]:
    """
    Builds a context-rich prompt from text chunks, graph relationships, and
    optional community summaries, then streams the LLM answer.

    Args:
        query: The user's question.
        search_results: Retrieved chunks (may include ``relationships``
            metadata from the extraction pipeline).
        community_summaries: Optional high-level summaries produced by
            ``infrastructure.graph_maintenance`` for broad-level context.
        subject_name: The academic subject/discipline the student is studying.
        correction_pairs: Optional ``[{query_text, response_text, correction}]``
            entries from the feedback loop; injected as few-shot examples so
            the model can mimic the user-corrected style.

    Yields:
        Streamed response tokens.
    """
    chunk_ctx = _format_chunk_context(search_results)
    rel_ctx = _format_relationship_context(search_results)

    # Build the optional sections
    relationship_section = ""
    if rel_ctx:
        relationship_section = f"""
Known Entity Relationships (extracted from the knowledge graph):
{rel_ctx}
"""

    community_section = ""
    if community_summaries:
        joined = "\n\n".join(
            f"Community {i+1}: {s}" for i, s in enumerate(community_summaries)
        )
        community_section = f"""
High-Level Topic Summaries (broad context from the knowledge graph):
{joined}
"""

    subject_section = ""
    if subject_name:
        subject_section = f"""
IMPORTANT — Academic Discipline Context:
The student is studying **{subject_name}**. You MUST interpret their question and all terminology within the context of {subject_name}. Ambiguous terms should be understood as they would be used in {subject_name}. For example, "transformer" means a neural network architecture in Computer Science, an electrical device in Physics, and a shape-shifting robot franchise in Art/Media Studies. Always tailor your answer to a {subject_name} student.
"""

    correction_section = ""
    if correction_pairs:
        lines = []
        for i, pair in enumerate(correction_pairs, 1):
            q = pair.get("query_text", "")
            corrected = pair.get("correction") or pair.get("response_text", "")
            if q and corrected:
                lines.append(
                    f"Example {i} — past question:\n{q}\nUser-approved answer:\n{corrected}"
                )
        if lines:
            correction_section = (
                "\nPast user-approved answers on similar questions (mirror this "
                "style and accuracy):\n" + "\n\n".join(lines) + "\n"
            )

    prompt = f"""You are a knowledgeable academic tutor helping a student study. Answer the student's question using the provided context as your primary source.
{subject_section}{correction_section}
Guidelines:
1.  Ground your answer in the provided context. Refer to and quote relevant passages where helpful.
2.  If the context is partially relevant, extract what you can and clearly indicate what is covered vs. what isn't.
3.  Use the entity relationships and topic summaries (if provided) to give a more connected, structured answer.
4.  Be thorough and helpful — explain concepts clearly as a tutor would. Use examples when appropriate.
5.  Only say you cannot answer if the context is completely unrelated to the question.

Provided Context:
---
{chunk_ctx}
---
{relationship_section}{community_section}
Student's Question: {query}

Answer:"""

    provider = get_provider(Purpose.GENERATION)
    logger.info("Generating response via %s (%s)", type(provider).__name__, provider.model)
    yield from provider.generate_stream(prompt)


# ---------------------------------------------------------------------------
# Backward-compatible alias used by graphrag.py / router
# ---------------------------------------------------------------------------

def get_llm_response(
    query: str,
    search_results: List[Dict],
) -> Generator[str, None, None]:
    """Drop-in replacement for the old graphrag.get_llm_response."""
    return generate_response(query, search_results)
