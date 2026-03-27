import asyncio
import json
from typing import Dict, List

import ollama


async def extract_graph_data_async(text_chunk: str, model: str = 'gemma:2b') -> Dict:
    """
    Extracts a title, key entities, and relationships from a single text chunk
    using an LLM call. Runs the synchronous ollama call in a thread executor
    so it can be awaited.

    Returns:
        A dict with keys: "title", "concepts" (entities), and "relationships".
        Each relationship has "source", "target", "relationship_type", and
        "confidence_score".
    """
    prompt = f"""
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

    Text: "{text_chunk}"

    JSON Output:
    """

    def _call_ollama():
        try:
            response = ollama.generate(
                model=model, prompt=prompt, format='json', stream=False
            )
            graph_data = json.loads(response['response'])

            if 'title' not in graph_data or 'concepts' not in graph_data:
                return {"title": "Untitled", "concepts": [], "relationships": []}

            # Ensure relationships key exists
            if 'relationships' not in graph_data:
                graph_data['relationships'] = []

            # Normalise each relationship
            for rel in graph_data['relationships']:
                rel.setdefault('confidence_score', 0.5)
                rel.setdefault('relationship_type', 'related_to')

            return graph_data
        except Exception:
            return {"title": "Untitled", "concepts": [], "relationships": []}

    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(None, _call_ollama)


async def extract_graph_data_batch(
    chunks: List[str],
    model: str = 'gemma:2b',
    max_concurrency: int = 5,
) -> List[Dict]:
    """
    Extracts graph data from multiple text chunks concurrently using asyncio
    batching with a semaphore to limit parallel LLM calls.

    Args:
        chunks: The list of text chunks to process.
        model: The ollama model to use for extraction.
        max_concurrency: Maximum number of concurrent LLM calls.

    Returns:
        A list of extracted graph-data dicts, one per chunk (order preserved).
    """
    semaphore = asyncio.Semaphore(max_concurrency)

    async def _extract_with_limit(chunk: str) -> Dict:
        async with semaphore:
            return await extract_graph_data_async(chunk, model=model)

    tasks = [_extract_with_limit(chunk) for chunk in chunks]
    return await asyncio.gather(*tasks)


def extract_graph_data(text_chunk: str, model: str = 'gemma:2b') -> Dict:
    """
    Synchronous wrapper kept for backward compatibility with the existing
    ingestion pipeline.
    """
    prompt = f"""
    Analyze the following text chunk and generate a concise, descriptive title and a list of the key concepts or entities.
    Return the output as a JSON object with two keys: "title" and "concepts".
    Example: {{ "title": "The Discovery of Penicillin", "concepts": ["Alexander Fleming", "Penicillium rubens", "antibiotics"] }}

    Text: "{text_chunk}"

    JSON Output:
    """

    try:
        response = ollama.generate(
            model=model, prompt=prompt, format='json', stream=False
        )
        graph_data = json.loads(response['response'])

        if 'title' not in graph_data or 'concepts' not in graph_data:
            return {"title": "Untitled", "concepts": []}
        return graph_data
    except Exception:
        return {"title": "Untitled", "concepts": []}
