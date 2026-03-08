# RAG Query Pipelines

## 1. Overview

The Retrieval-Augmented Generation (RAG) pipelines are the core of the query-answering system. When a user submits a query, these pipelines are responsible for searching the knowledge base (LanceDB), retrieving relevant information, structuring it intelligently, and using it to generate a high-quality answer with a Large Language Model (LLM).

This project contains two distinct RAG implementations, providing a classic trade-off between a self-contained, complex algorithm and a high-performance, library-driven approach.

1.  **Original Implementation**: `backend/rag.py`
2.  **Optimized Implementation**: `backend/graphrag.py`

Both pipelines implement a **Graph RAG** methodology, which goes beyond simple vector search to produce more contextually complete answers.

## 2. The Graph RAG Methodology

A standard RAG system performs a vector search for chunks similar to the user's query and uses those chunks as context. A Graph RAG adds a powerful second layer of analysis:

1.  **Initial Retrieval**: Fetch a large set of candidate chunks using vector similarity.
2.  **Dynamic Graph Construction**: Build a graph where the chunks are nodes and edges represent shared themes or concepts.
3.  **Community Detection**: Analyze the graph's structure to find "communities"—dense clusters of nodes that are highly related to each other.
4.  **Context Expansion**: Use the top search results as "seeds" to identify relevant communities. The final context is expanded to include **all** chunks from these communities, not just the initial search results.
5.  **Augmented Generation**: The LLM uses this richer, more comprehensive context to formulate its answer.

This approach uncovers relevant information that might have been ranked lower in the initial vector search but is thematically crucial to the topic, resulting in more thorough and accurate answers.

## 3. Original Implementation (`rag.py`)

This file contains a complete, from-scratch implementation of the Graph RAG pipeline.

### Architecture

-   **Graph Library**: `networkx`, a pure-Python graph library.
-   **Community Detection**: A custom, simplified implementation of the **Leiden algorithm**, written manually in Python. This includes helper functions for modularity calculation, node moving, and graph aggregation.
-   **LLM Model**: `gemma3:4b` via Ollama.

### Workflow

1.  **Search**: Fetches the top 50 candidate chunks from LanceDB via vector search.
2.  **Construct Graph**: Builds a `networkx` graph where edge weights are determined by the number of shared concepts between chunks.
3.  **Run Leiden**: Executes the manual Leiden algorithm on the graph to partition it into communities.
4.  **Expand Context**: Identifies the communities of the top 5 "seed" chunks and gathers all chunks from those communities.
5.  **Generate Response**: Sends the expanded context to the Ollama LLM for the final answer.

### Analysis

-   **Pros**: Fully self-contained, with no dependencies on specialized graph algorithm libraries. It serves as an excellent, clear demonstration of the Graph RAG logic.
-   **Cons**: The manual Python implementation of the Leiden algorithm is computationally intensive and significantly slower than optimized alternatives. The `networkx` library is also less performant for heavy numerical computation compared to `igraph`.

## 4. Optimized Implementation (`graphrag.py`)

This file provides a high-performance, production-ready version of the Graph RAG pipeline.

### Architecture

-   **Graph Library**: `python-igraph`, a Python wrapper for the highly-performant C/C++ `igraph` library, designed for speed.
-   **Community Detection**: `leidenalg`, a wrapper for the reference C++ implementation of the Leiden algorithm. This is the standard for fast and accurate community detection.
-   **LLM Model**: `gemma3:4b` via Ollama.

### Key Optimizations & Features

1.  **Efficient Graph Construction**: The nested-loop graph creation is replaced with a much faster **inverted index** approach. It first maps each concept to the chunks containing it and then uses this index to create the graph edges, reducing the complexity from O(n²) to being proportional to the number of concepts.
2.  **High-Speed Community Detection**: The entire manual Leiden implementation is replaced with a single call to `leidenalg.find_partition()`. This offloads the heavy computation to a battle-tested, optimized C++ library, resulting in a dramatic speedup.
3.  **Web Fallback Mechanism**: If a search of the local LanceDB yields no results, or if the database doesn't exist, the pipeline automatically triggers a fallback (`web_fallback.py`). This fallback uses the **Tavily Search API** to perform a web search, retrieves the most relevant online sources, and uses that content to answer the user's query. This ensures the system can still provide helpful answers even when no local documents are relevant. This requires a `TAVILY_API_KEY` to be set in the environment.

### Workflow

The workflow is conceptually the same as the original, but the underlying execution is far more efficient and resilient:
1.  **Search**: Fetches the top 50 candidates from LanceDB.
2.  **Web Fallback**: If no candidates are found, it triggers the web search pipeline and returns the result.
3.  **Construct Graph**: Builds an `igraph.Graph` using the fast inverted index method.
4.  **Run Leiden**: Executes `leidenalg.find_partition()` on the graph.
5.  **Expand Context**: Gathers chunks from seed communities.
6.  **Generate Response**: Sends context to the LLM.

### Analysis

-   **Pros**: Significantly faster and more scalable. Includes a resilient web fallback for more comprehensive answers. Code is simpler and more maintainable by abstracting away the complex algorithm into a dedicated library. This is the recommended implementation for any practical use.
-   **Cons**: Adds `leidenalg`, `python-igraph`, and `tavily-python` as project dependencies.
