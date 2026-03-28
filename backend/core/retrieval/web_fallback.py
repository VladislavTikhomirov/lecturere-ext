# core/retrieval/web_fallback.py
#
# Web-search fallback pipeline.  Moved from backend/web_fallback.py with
# its import updated to use the new module path for the ingestion pipeline.

import asyncio
import json
import os
from typing import AsyncGenerator, List, Dict

import httpx
import ollama
from bs4 import BeautifulSoup
from tavily import TavilyClient

from ingestion import process_file

# --- Configuration ---
QUERY_EXPANSION_MODEL = 'gemma2:2b'
SYNTHESIS_MODEL = 'llama3.1:8b'
TAVILY_SEARCH_DEPTH = "advanced"

# --- 1. Query Expansion using a Lightweight LLM ---

async def expand_query(query: str) -> List[str]:
    """
    Uses a lightweight LLM to expand a user's query into multiple related
    search queries.
    """
    print(f"Expanding query: '{query}' using {QUERY_EXPANSION_MODEL}")

    prompt = f"""
    You are an expert search query optimizer. Your task is to expand a single user query
    into 3-5 related, effective search queries that can be used to find academic papers,
    dissertations, and high-quality technical articles on the web.

    Return your response as a JSON object with a single key "queries" which contains a list of strings.

    For example:
    User Query: "papers on transformers"
    {{
        "queries": [
            "transformer neural network architecture research papers",
            "self-attention mechanism in deep learning dissertation",
            "Vaswani et al 2017 Attention Is All You Need PDF",
            "transformer models in natural language processing review",
            "BERT and GPT architecture comparison"
        ]
    }}

    User Query: "{query}"
    """

    try:
        response = ollama.generate(
            model=QUERY_EXPANSION_MODEL,
            prompt=prompt,
            format='json',
            stream=False
        )
        data = json.loads(response['response'])
        expanded_queries = data.get("queries", [])
        print(f"  -> Expanded into: {expanded_queries}")
        return expanded_queries
    except Exception as e:
        print(f"  -> Error during query expansion: {e}")
        return [query]

# --- 2. Parallel Web Search using Tavily ---

async def search_tavily(search_queries: List[str], api_key: str) -> List[Dict]:
    """
    Performs a parallel web search for a list of queries using the Tavily API.
    """
    print(f"Performing parallel search for {len(search_queries)} queries...")
    tavily = TavilyClient(api_key=api_key)

    async def perform_search(q):
        try:
            print(f"  -> Searching for: '{q}'")
            response = tavily.search(query=q, search_depth=TAVILY_SEARCH_DEPTH)
            return response.get("results", [])
        except Exception as e:
            print(f"  -> Error searching for '{q}': {e}")
            return []

    tasks = [perform_search(q) for q in search_queries]
    results_list = await asyncio.gather(*tasks)

    all_results = []
    seen_urls = set()
    for sublist in results_list:
        for result in sublist:
            if result['url'] not in seen_urls:
                all_results.append(result)
                seen_urls.add(result['url'])

    print(f"  -> Found {len(all_results)} unique results.")
    return all_results

# --- 3. Content Extraction and Routing ---

async def fetch_and_parse(result: Dict) -> Dict:
    """
    Fetches content from a URL, routing to the PDF pipeline if necessary.
    """
    url = result['url']
    print(f"Fetching and parsing: {url}")

    if url.lower().endswith('.pdf'):
        download_path = f"uploads/{os.path.basename(url)}"
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, follow_redirects=True)
                response.raise_for_status()
                with open(download_path, "wb") as f:
                    f.write(response.content)

            print(f"  -> Downloaded PDF, processing with ingestion pipeline...")
            process_file(download_path)
            return {
                "source": url,
                "content": f"Successfully downloaded and ingested PDF from {url}. It is now available for direct queries."
            }
        except Exception as e:
            print(f"  -> Failed to process PDF {url}: {e}")
            return {"source": url, "content": ""}
    else:
        try:
            async with httpx.AsyncClient() as client:
                response = await client.get(url, follow_redirects=True, timeout=15.0)
                response.raise_for_status()

            soup = BeautifulSoup(response.text, 'html.parser')

            for script_or_style in soup(["script", "style"]):
                script_or_style.decompose()

            text = soup.get_text()
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            text = '\n'.join(chunk for chunk in chunks if chunk)

            print(f"  -> Extracted {len(text)} characters of text.")
            return {"source": url, "content": text}
        except Exception as e:
            print(f"  -> Failed to fetch or parse {url}: {e}")
            return {"source": url, "content": ""}

# --- 4. Final Synthesis using a Large LLM ---

async def synthesize_answer(query: str, contexts: List[Dict]) -> AsyncGenerator[str, None]:
    """
    Generates a final answer using a large LLM based on the retrieved web context.
    """
    print(f"Synthesizing answer for '{query}' using {SYNTHESIS_MODEL}...")

    context_parts = []
    for ctx in contexts:
        source = ctx.get('source', 'Unknown Source')
        content = ctx.get('content', '').strip()
        if content:
            context_parts.append(f"Source: {source}\nContent: {content[:4000]}")
        else:
            context_parts.append(f"Source: {source}\nContent: [Content could not be fetched, was empty, or was irrelevant]")

    context_str = "\n\n---\n\n".join(context_parts)

    prompt = f"""
    You are an academic research assistant. Your task is to answer the user's query based *exclusively*
    on the provided web context below.

    Follow these rules strictly:
    1. Base your entire answer on the provided context. Do not use any external knowledge.
    2. If the context is insufficient to answer the query, state that you cannot provide a definitive answer with the given information.
    3. After your main answer, create a "References" section and list the URL of every source that was checked.

    Example Response:
    The Transformer architecture, introduced by Vaswani et al., relies on a self-attention mechanism that allows it to weigh the importance of different words in the input sequence. This enables parallel processing of tokens, a significant advantage over recurrent models...

    References:
    - https://arxiv.org/pdf/1706.03762.pdf
    - https://en.wikipedia.org/wiki/Transformer_(machine_learning_model)
    - https://example.com/some-other-source [Content could not be fetched]
    ---
    Provided Context:
    {context_str}
    ---

    Query: {query}

    Answer:
    """

    try:
        response_stream = ollama.generate(
            model=SYNTHESIS_MODEL,
            prompt=prompt,
            stream=True
        )

        for chunk in response_stream:
            yield chunk['response']

    except Exception as e:
        yield f"\n\nAn error occurred during final synthesis: {e}"

# --- Main Pipeline Orchestrator ---

async def run_fallback_pipeline(initial_query: str, tavily_api_key: str) -> AsyncGenerator[str, None]:
    """
    Executes the full web-search fallback pipeline.
    """
    if not tavily_api_key or tavily_api_key.startswith("YOUR_"):
        yield "Tavily API key is not configured. Please set it to enable the web fallback feature."
        return

    yield "STATUS: No local results found. Starting web fallback...\n"
    yield "STATUS: Expanding query...\n"
    expanded_queries = await expand_query(initial_query)

    yield f"STATUS: Searching web for {len(expanded_queries)} queries...\n"
    search_results = await search_tavily(expanded_queries, tavily_api_key)

    if not search_results:
        yield "STATUS: Web search did not return any results.\n"
        return

    yield f"STATUS: Fetching and parsing {len(search_results)} sources...\n"
    fetch_tasks = [fetch_and_parse(result) for result in search_results]
    contexts = await asyncio.gather(*fetch_tasks)

    yield "STATUS: Synthesizing final answer...\n\n"
    final_answer_stream = synthesize_answer(initial_query, contexts)

    async for chunk in final_answer_stream:
        yield chunk
