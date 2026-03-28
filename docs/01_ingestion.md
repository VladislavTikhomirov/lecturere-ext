# 01 — Ingestion Pipeline

## Overview

The ingestion pipeline converts uploaded documents (PDF, DOCX, PPTX, TXT) into chunked, embedded, and graph-indexed data stored in LanceDB. After ingestion, graph maintenance automatically runs to update community summaries.

## Entry Points

| Function | Location | Description |
|---|---|---|
| `process_file_async()` | `backend/ingestion.py` | **Primary path.** Async orchestrator with batched LLM calls for entity extraction. Used by the API route. |
| `process_file()` | `backend/ingestion.py` | Legacy synchronous path. Extracts entities one-by-one. |
| `process_document()` | `backend/ingestion.py` | Central content router — dispatches to format-specific parsers or handles raw web text. |

## Pipeline Steps

```
Upload ──► Parse ──► Chunk ──► Extract Entities ──► Resolve Entities ──► Build Graph ──► Embed & Store
                                                                                             │
                                                                                      Graph Maintenance
```

### 1. Parsing (`backend/ingestion.py`)

Format-specific parsers extract raw text:

- `.pdf` — PyMuPDF (`fitz`)
- `.docx` — `python-docx`
- `.pptx` — `python-pptx`
- `.txt` — plain file read
- `web_text` — passthrough for scraped content

Each parser returns: `{ source, type, content }`.

### 2. Chunking (`backend/core/extraction/chunking.py`)

Raw text is split into overlapping chunks using `RecursiveCharacterTextSplitter` with a hierarchy of separators to preserve paragraph and sentence boundaries.

### 3. Entity Extraction (`backend/core/extraction/entity_extractor.py`)

Each chunk is processed by an LLM to extract structured graph data (entities, relationships, concepts).

- **Async batch path** (`extract_graph_data_batch`): Processes all chunks concurrently. Used by `process_file_async()`.
- **Sync path** (`extract_graph_data`): One-by-one. Used by `process_file()`.

### 4. Entity Resolution (`backend/core/extraction/entity_resolver.py`)

`resolve_entities_across_chunks()` deduplicates entities that refer to the same concept across chunks (e.g. "ML" and "machine learning").

### 5. Graph Building (`backend/core/indexing/graph_builder.py`)

`build_graph()` constructs an igraph knowledge graph from chunks and extracted graph data. Returns the graph and an `entity_id_map` linking entity names to vertex IDs.

### 6. Embedding & Storage (`backend/core/indexing/vector_indexer.py`)

`embed_and_store()` generates vector embeddings via `sentence-transformers` (`all-MiniLM-L6-v2`) and writes to a per-subject LanceDB table at `backend/lance_db/{subject_id}.db`. Each record includes:

- `vector` — the embedding
- `text` — chunk text
- `source` — source filename
- `concepts` — extracted concept names
- `graph_entity_ids` — vertex IDs linking to the knowledge graph (dual-link)

### 7. Post-Ingestion Graph Maintenance

After ingestion, the API route automatically calls `run_maintenance(subject_id)` which:

1. Loads all chunks for the subject
2. Builds a concept-level co-occurrence graph
3. Runs Leiden community detection
4. Generates LLM summaries for each community
5. Stores summaries back into LanceDB as `__community_summary__` documents

See [02_rag_pipelines.md](02_rag_pipelines.md) for how these are used during retrieval.

## Database Records

When a file is uploaded via the API, a record is inserted into the shared SQLite database:

```sql
INSERT INTO documents (subject_id, file_name, file_path) VALUES (?, ?, ?)
```

The SQLite `documents` table tracks metadata; the actual embeddings and graph data live in LanceDB.

## File Storage

Uploaded files are saved to `uploads/` in both the website server and backend.
