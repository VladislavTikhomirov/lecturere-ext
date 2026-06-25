import asyncio
import json
import logging
from typing import Dict, List

from core.llm import Purpose, get_provider

logger = logging.getLogger(__name__)


_EXTRACTION_PROMPT = """\
Analyze the following text chunk and extract structured information.
Return the output as a JSON object with three keys:
1. "title": A concise, descriptive title for this chunk.
2. "concepts": A list of the key concepts or entities mentioned.
3. "relationships": A list of objects, each with "source", "target",
   "relationship_type" (e.g. "related_to", "part_of", "causes"),
   and "confidence_score" (a float between 0 and 1).

Example:
{{
    "title": "The Discovery of Penicillin",
    "concepts": ["Alexander Fleming", "Penicillium rubens", "antibiotics"],
    "relationships": [
        {{
            "source": "Alexander Fleming",
            "target": "Penicillium rubens",
            "relationship_type": "discovered",
            "confidence_score": 0.95
        }}
    ]
}}

Text: "{chunk}"

JSON Output:
"""


def _empty() -> Dict:
    return {"title": "Untitled", "concepts": [], "relationships": []}


def _parse_response(raw: str) -> Dict:
    try:
        data = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return _empty()
    if "title" not in data or "concepts" not in data:
        return _empty()
    data.setdefault("relationships", [])
    for rel in data["relationships"]:
        rel.setdefault("confidence_score", 0.5)
        rel.setdefault("relationship_type", "related_to")
    return data


async def extract_graph_data_async(text_chunk: str) -> Dict:
    """Async entity extraction via the configured LLM provider."""
    prompt = _EXTRACTION_PROMPT.format(chunk=text_chunk)
    try:
        provider = get_provider(Purpose.EXTRACTION)
        raw = await provider.agenerate(prompt, json_mode=True)
        return _parse_response(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Entity extraction failed: %s", exc)
        return _empty()


async def extract_graph_data_batch(
    chunks: List[str],
    max_concurrency: int = 5,
) -> List[Dict]:
    """Concurrent extraction with bounded parallelism."""
    semaphore = asyncio.Semaphore(max_concurrency)

    async def _one(chunk: str) -> Dict:
        async with semaphore:
            return await extract_graph_data_async(chunk)

    return await asyncio.gather(*(_one(c) for c in chunks))


def extract_graph_data(text_chunk: str) -> Dict:
    """Synchronous wrapper for legacy callers."""
    prompt = _EXTRACTION_PROMPT.format(chunk=text_chunk)
    try:
        provider = get_provider(Purpose.EXTRACTION)
        raw = provider.generate(prompt, json_mode=True)
        return _parse_response(raw)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Entity extraction failed: %s", exc)
        return _empty()
