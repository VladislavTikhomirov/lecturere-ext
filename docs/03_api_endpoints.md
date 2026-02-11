# Backend API Endpoints (`main.py`)

## 1. Overview

The `main.py` script creates the web server that exposes the RAG system's functionality via a RESTful API. It allows users to upload documents for processing and to query the system for answers.

-   **Framework**: The API is built using **FastAPI**, a modern, high-performance Python web framework.
-   **CORS**: It is configured with a permissive CORS (Cross-Origin Resource Sharing) policy (`allow_origins=["*"]`) to allow web frontends from any domain to interact with it during development. For production, this should be restricted to a specific domain.

## 2. API Endpoints

### `POST /uploadfile/`

This endpoint is used to upload a new document into the system for ingestion.

-   **Request Body**: `multipart/form-data` containing the file.
-   **Workflow**:
    1.  The uploaded file is saved to the `backend/uploads/` directory.
    2.  The file path is passed to the `process_file()` function from the `ingestion` module.
    3.  The ingestion pipeline proceeds to parse the document, chunk the text, generate embeddings and metadata, and store everything in the LanceDB database.
-   **Successful Response** (`200 OK`): A JSON object confirming the upload and processing.
    ```json
    {
      "filename": "my_document.pdf",
      "log": "File processed and stored successfully",
      "chunk_count": 125
    }
    ```

### `POST /query/`

This endpoint runs a query against the **original** Graph RAG implementation (`rag.py`).

-   **Request Body**: A JSON object with a `query` field.
    ```json
    {
      "query": "What is the XY-Cut algorithm?"
    }
    ```
-   **Workflow**:
    1.  The query string is passed to the `query_and_get_answer()` function from `rag.py`.
    2.  The RAG pipeline executes its full workflow: search, graph construction (manual), community detection (manual), context expansion, and LLM generation.
-   **Response**: A `StreamingResponse` (`text/event-stream`). The answer from the LLM is streamed back token by token as it is generated, allowing a frontend to display the response in real-time.

### `POST /query/optimized`

This endpoint runs a query against the **optimized** Graph RAG implementation (`graphrag.py`). This is the **recommended endpoint** for all practical use cases due to its superior performance.

-   **Request Body**: A JSON object with a `query` field.
    ```json
    {
      "query": "What is the XY-Cut algorithm?"
    }
    ```
-   **Workflow**:
    1.  The query string is passed to the `query_and_get_answer_optimized()` function from `graphrag.py`.
    2.  The optimized RAG pipeline executes its workflow, using `igraph` and `leidenalg` for high-speed processing.
-   **Response**: A `StreamingResponse` (`text/event-stream`), identical in format to the `/query/` endpoint, streaming the answer as it is generated.
