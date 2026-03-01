# backend/graphrag.py (optimized)

import lancedb
from sentence_transformers import SentenceTransformer
import ollama
import time
import igraph as ig
import leidenalg
from collections import defaultdict

# --- LLM and Context Formatting ---

def get_llm_response(query: str, search_results: list[dict]) -> str:
    """
    Generates a response from the LLM based on the query and structured search results.
    """
    context_parts = []
    for result in search_results:
        context_parts.append(f"Source Title: {result.get('title', 'Untitled')}\nContent: {result['text']}")
    
    context = "\n\n---\n\n".join(context_parts)
    
    prompt = f"""You are an academic assistant AI. Your task is to answer the user's question based *exclusively* on the provided context below. Do not use any external knowledge or prior training.

Follow these rules strictly:
1.  Base your entire answer on the provided context.
2.  If the context does not contain the information needed to answer the question, you MUST state: "Based on the provided documents, I cannot answer this question." Do not try to infer or guess.
3.  When possible, directly quote key phrases, definitions, or formulas from the context.

Provided Context:
---
{context}
---

Question: {query}

Answer:"""

    print(f"[{time.time()}] Generating response from Ollama...")
    response = ollama.generate(
        model='gemma3:4b',
        prompt=prompt,
        stream=True
    )
    
    for chunk in response:
        yield chunk['response']

# --- Optimized Graph Construction ---

def construct_igraph_from_chunks(chunks: list[dict]) -> ig.Graph:
    """
    Builds an igraph Graph from a list of chunks using an efficient
    inverted index approach. Nodes are chunk indices.
    """
    num_chunks = len(chunks)
    G = ig.Graph(n=num_chunks, directed=False)
    
    # Create an inverted index from concepts to chunk indices
    concept_to_chunks = defaultdict(list)
    for i, chunk in enumerate(chunks):
        # Ensure concepts are iterable and not None
        for concept in chunk.get('concepts') or []:
            concept_to_chunks[concept].append(i)

    # Use the inverted index to create edges
    edge_weights = defaultdict(int)
    for concept, chunk_indices in concept_to_chunks.items():
        # All chunks in chunk_indices share this concept, so form a clique
        for i in range(len(chunk_indices)):
            for j in range(i + 1, len(chunk_indices)):
                # Ensure edge is always in (min_index, max_index) order
                u, v = sorted((chunk_indices[i], chunk_indices[j]))
                edge_weights[(u, v)] += 1
    
    edges = list(edge_weights.keys())
    weights = list(edge_weights.values())
    
    if edges:
        G.add_edges(edges)
        G.es['weight'] = weights

    return G

# --- Web Fallback ---

def _web_fallback(query: str):
    """
    A fallback that simulates web search when no local documents are found.
    This function demonstrates the intended logic for the next development step.
    """
    yield "No local documents found. Falling back to web search for academic materials...\n\n"
    
    # Simulate calling a web search tool
    simulated_search_query = f"'{query}' site:.edu filetype:pdf dissertation OR research paper"
    yield f"**Step 1: Perform Web Search**\n   - Query: {simulated_search_query}\n\n"
    
    # Simulate finding a result
    simulated_url = "https://some-university.edu/paper.pdf"
    yield f"**Step 2: Find Relevant Document**\n   - Source: {simulated_url}\n\n"
    
    # Simulate calling a content fetching tool
    yield f"**Step 3: Fetch and Summarize Content**\n   - Fetching content from the URL...\n\n"
    
    # Simulate returning the final answer
    yield "**Step 4: Generate Answer**\n"
    yield f"   - Based on the online paper, the answer to '{query}' is...\n"
    yield "\n--- (This is a simulated response to demonstrate the web fallback feature) ---\n"


# --- Main RAG Pipeline ---

def query_and_get_answer(query: str):
    """
    Searches, builds a graph, finds communities using the leidenalg library, 
    and returns an answer from the LLM. Falls back to web search if no local data is found.
    """
    print(f"[{time.time()}] Starting OPTIMIZED query processing...")
    
    try:
        model = SentenceTransformer('all-MiniLM-L6-v2')
        
        print(f"[{time.time()}] Encoding query...")
        query_embedding = model.encode(query)
        print(f"[{time.time()}] Query encoded.")

        db = lancedb.connect("backend/lance.db")
        table = db.open_table("documents")

        # 1. Fetch a larger pool of candidates for graph construction
        print(f"[{time.time()}] Searching database for initial candidates...")
        results = table.search(query_embedding).limit(50).to_list()
        print(f"[{time.time()}] Found {len(results)} initial candidates.")
        
        if not results:
            print(f"[{time.time()}] No results from DB, falling back to web.")
            return _web_fallback(query)

        # 2. Construct the igraph from the retrieved chunks (Optimized)
        print(f"[{time.time()}] Constructing graph from chunks (optimized)...")
        graph = construct_igraph_from_chunks(results)
        print(f"[{time.time()}] Graph has {graph.vcount()} vertices and {graph.ecount()} edges.")
        
        if graph.ecount() == 0:
            print(f"[{time.time()}] Graph has no edges, falling back to top 5 results.")
            final_chunks = results[:5]
        else:
            # 3. Run Leiden algorithm using the leidenalg library (Optimized)
            print(f"[{time.time()}] Running Leiden algorithm (leidenalg) for community detection...")
            partition = leidenalg.find_partition(graph, leidenalg.ModularityVertexPartition, weights='weight')
            print(f"[{time.time()}] Found {len(partition)} communities.")

            # 4. Identify communities of the top seed chunks
            seed_indices = range(min(5, len(results))) # Top 5 chunks are seeds
            seed_communities = set()
            
            for seed_index in seed_indices:
                seed_communities.add(partition.membership[seed_index])
            
            print(f"[{time.time()}] Seed chunks belong to communities: {seed_communities}")

            # 5. Gather all chunks from the seed communities
            final_chunk_indices = set()
            for community_id in seed_communities:
                # Get all members of the community
                for member_index in partition[community_id]:
                    final_chunk_indices.add(member_index)
                
            final_chunks = [results[i] for i in sorted(list(final_chunk_indices))]
        
        print(f"[{time.time()}] Total unique chunks for context: {len(final_chunks)}")
        
        # 6. Generate response
        return get_llm_response(query, final_chunks)
        
    except (ValueError, FileNotFoundError) as e:
        if "was not found" in str(e) or isinstance(e, FileNotFoundError):
            print(f"ERROR: Database/table not found, falling back to web. Details: {e}")
            return _web_fallback(query)
        else:
            raise e