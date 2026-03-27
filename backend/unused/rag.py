import lancedb
from sentence_transformers import SentenceTransformer
import ollama
import time
import networkx as nx
import random
import math
from collections import defaultdict
import itertools

# --- LLM and Context Formatting ---

def get_llm_response(query: str, search_results: list[dict]) -> str:
    """
    Generates a response from the LLM based on the query and structured search results.
    """
    context_parts = []
    for result in search_results:
        context_parts.append(f"Source Title: {result.get('title', 'Untitled')}\nContent: {result['text']}")
    
    context = "\n\n---\n\n".join(context_parts)
    
    prompt = f"""
Use the following context to answer the question at the end. Each context section is a chunk of a larger document, prefixed by its title.
If you don't know the answer, just say that you don't know, don't try to make up an answer.

Context:
{context}

Question: {query}

Helpful Answer:"""

    print(f"[{time.time()}] Generating response from Ollama...")
    response = ollama.generate(
        model='gemma3:4b',
        prompt=prompt,
        stream=True
    )
    
    for chunk in response:
        yield chunk['response']

# --- Graph Construction ---

def construct_graph_from_chunks(chunks: list[dict]) -> nx.Graph:
    """
    Builds a NetworkX graph from a list of chunks.
    Nodes are chunk indices, and edges are based on shared concepts.
    """
    G = nx.Graph()
    
    # Add nodes
    for i in range(len(chunks)):
        G.add_node(i, data=chunks[i])

    # Add edges based on shared concepts
    for i in range(len(chunks)):
        for j in range(i + 1, len(chunks)):
            concepts_i = set(chunks[i].get('concepts', []))
            concepts_j = set(chunks[j].get('concepts', []))
            
            shared_concepts = concepts_i.intersection(concepts_j)
            if shared_concepts:
                # Weight edge by number of shared concepts
                weight = len(shared_concepts)
                G.add_edge(i, j, weight=weight)
                
    return G

# --- Leiden Algorithm Implementation (based on pseudo-code) ---

def singleton_partition(G: nx.Graph) -> list[set]:
    """Assigns each node to its own community."""
    return [{node} for node in G.nodes()]

def get_community(node: int, partition: list[set]) -> set:
    """Finds the community a node belongs to."""
    for community in partition:
        if node in community:
            return community
    return None

def calculate_modularity_delta(G: nx.Graph, node: int, target_community: set, current_partition: list[set], m: float) -> float:
    """
    Calculates the change in modularity if a node is moved to a target community.
    This is a simplified modularity calculation for the Leiden algorithm.
    """
    current_community = get_community(node, current_partition)
    
    # Links inside target community
    k_i_in = sum(G[node][neighbor]['weight'] for neighbor in G.neighbors(node) if neighbor in target_community)
    
    # Sum of degrees in target community
    sum_tot = sum(d for n, d in G.degree(weight='weight') if n in target_community)
    
    # Degree of the node
    k_i = G.degree(node, weight='weight')
    
    delta_q = (k_i_in / m) - (sum_tot * k_i) / (2 * m * m)
    return delta_q

def move_nodes_fast(G: nx.Graph, partition: list[set]) -> list[set]:
    """Corresponds to the MoveNodesFast function in the pseudo-code."""
    m = G.size(weight='weight')
    if m == 0:
        return partition

    node_queue = list(G.nodes())
    random.shuffle(node_queue)
    
    visited = set()

    while node_queue:
        node = node_queue.pop(0)
        
        current_community = get_community(node, partition)
        
        best_community = current_community
        max_delta = 0

        # Consider moving to neighboring communities
        neighboring_communities = {get_community(n, partition) for n in G.neighbors(node)}
        
        for comm in neighboring_communities:
            if comm != current_community:
                delta = calculate_modularity_delta(G, node, comm, partition, m)
                if delta > max_delta:
                    max_delta = delta
                    best_community = comm
        
        # If a move increases modularity, perform the move
        if best_community != current_community and max_delta > 0:
            current_community.remove(node)
            best_community.add(node)
            
            # Add neighbors to the queue
            for neighbor in G.neighbors(node):
                if neighbor not in visited:
                    node_queue.append(neighbor)
                    visited.add(neighbor)
                    
    # Clean up empty communities
    return [c for c in partition if c]

def aggregate_graph(G: nx.Graph, partition: list[set]) -> tuple[nx.Graph, dict]:
    """Creates an aggregate graph based on a partition."""
    agg_G = nx.Graph()
    community_map = {node: i for i, comm in enumerate(partition) for node in comm}
    
    for i, comm in enumerate(partition):
        agg_G.add_node(i, data=comm)

    for u, v, data in G.edges(data=True):
        c_u = community_map[u]
        c_v = community_map[v]
        weight = data.get('weight', 1.0)
        
        if c_u == c_v:
            if agg_G.has_edge(c_u, c_u):
                agg_G[c_u][c_u]['weight'] += weight
            else:
                agg_G.add_edge(c_u, c_u, weight=weight)
        else:
            if agg_G.has_edge(c_u, c_v):
                agg_G[c_u][c_v]['weight'] += weight
            else:
                agg_G.add_edge(c_u, c_v, weight=weight)
                
    return agg_G, community_map

def leiden(G: nx.Graph, max_iter: int = 10) -> list[set]:
    """
    A simplified implementation of the Leiden algorithm for community detection.
    """
    partition = singleton_partition(G)
    
    for _ in range(max_iter):
        # Phase 1: Move nodes
        partition = move_nodes_fast(G, partition)
        
        # Phase 2: Aggregate the graph
        if len(partition) == G.number_of_nodes():
            break # No improvement
            
        agg_G, community_map = aggregate_graph(G, partition)
        
        # Recurse on aggregated graph
        agg_partition = leiden(agg_G)
        
        # Refine partition
        new_partition_map = defaultdict(set)
        for agg_node, comm in zip(agg_G.nodes(), agg_partition):
            original_nodes = G.nodes()
            for node in original_nodes:
                if community_map.get(node) in comm:
                    new_partition_map[frozenset(comm)].add(node)
        
        partition = list(new_partition_map.values())

    return partition

# --- Main RAG Pipeline ---

def query_and_get_answer(query: str):
    """
    Searches, builds a graph, finds communities, and returns an answer from the LLM.
    """
    print(f"[{time.time()}] Starting query processing...")
    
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
            def empty_stream():
                yield "No relevant documents found to answer the question."
            return empty_stream()

        # 2. Construct the graph from the retrieved chunks
        print(f"[{time.time()}] Constructing graph from chunks...")
        graph = construct_graph_from_chunks(results)
        print(f"[{time.time()}] Graph has {graph.number_of_nodes()} nodes and {graph.number_of_edges()} edges.")
        
        # 3. Run Leiden algorithm to find communities
        print(f"[{time.time()}] Running Leiden algorithm for community detection...")
        communities = leiden(graph)
        print(f"[{time.time()}] Found {len(communities)} communities.")

        # 4. Identify communities of the top seed chunks
        seed_indices = range(min(5, len(results))) # Top 5 chunks are seeds
        seed_communities = set()
        
        for seed_index in seed_indices:
            for i, community in enumerate(communities):
                if seed_index in community:
                    seed_communities.add(i)
        
        print(f"[{time.time()}] Seed chunks belong to communities: {seed_communities}")

        # 5. Gather all chunks from the seed communities
        final_chunk_indices = set()
        for community_index in seed_communities:
            final_chunk_indices.update(communities[community_index])
            
        final_chunks = [results[i] for i in sorted(list(final_chunk_indices))]
        
        print(f"[{time.time()}] Total unique chunks for context: {len(final_chunks)}")
        
        # 6. Generate response
        return get_llm_response(query, final_chunks)
        
    except ValueError as e:
        if "was not found" in str(e):
            print(f"ERROR: The 'documents' table was not found.")
            def error_stream():
                yield "No documents have been uploaded yet. Please upload a file first."
            return error_stream()
        else:
            raise e
