# core/generation.py
#
# Synthesises raw text chunks and graph relationships into a final prompt
# for the LLM, then streams the response.

import time
from typing import Dict, Generator, List, Optional

import ollama

DEFAULT_MODEL = "gemma3:12b"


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
    model: str = DEFAULT_MODEL,
    community_summaries: Optional[List[str]] = None,
    subject_name: Optional[str] = None,
) -> Generator[str, None, None]:
    """
    Builds a context-rich prompt from text chunks, graph relationships, and
    optional community summaries, then streams the LLM answer.

    Args:
        query: The user's question.
        search_results: Retrieved chunks (may include ``relationships``
            metadata from the extraction pipeline).
        model: The Ollama model to use for generation.
        community_summaries: Optional high-level summaries produced by
            ``infrastructure.graph_maintenance`` for broad-level context.
        subject_name: The academic subject/discipline the student is studying.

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

    prompt = f"""You are a knowledgeable academic tutor helping a student study. Answer the student's question using the provided context as your primary source.
{subject_section}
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

    print(f"[{time.time()}] Generating response from Ollama ({model})...")
    response = ollama.generate(model=model, prompt=prompt, stream=True)

    for chunk in response:
        yield chunk["response"]


# ---------------------------------------------------------------------------
# Backward-compatible alias used by graphrag.py / router
# ---------------------------------------------------------------------------

def get_llm_response(
    query: str,
    search_results: List[Dict],
) -> Generator[str, None, None]:
    """Drop-in replacement for the old graphrag.get_llm_response."""
    return generate_response(query, search_results)
