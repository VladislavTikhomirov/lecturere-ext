# backend/ingestion.py
#
# Orchestrator for the document ingestion pipeline.
# Parsing logic lives here; extraction and indexing are delegated to core/.

import asyncio
import logging
import os
from typing import Dict, List, Optional

# Parsers
import fitz  # PyMuPDF
import docx
from pptx import Presentation

logger = logging.getLogger(__name__)

# New modular pipeline components
from core.extraction.chunking import chunk_text
from core.extraction.entity_extractor import (
    extract_graph_data,
    extract_graph_data_batch,
)
from core.extraction.entity_resolver import resolve_entities_across_chunks
from core.indexing.vector_indexer import embed_and_store
from infrastructure.persistent_graph import (
    chunk_count as _chunk_count,
    merge_chunks_into_graph,
)


# --- Unified Format Parsers ---

def _parse_pdf(file_path: str) -> Optional[Dict]:
    """Parses a .pdf file, returning text content in the standard format."""
    try:
        doc = fitz.open(file_path)
        content = ""
        for page in doc:
            content += page.get_text()
        doc.close()
        return {
            "source": os.path.basename(file_path),
            "type": ".pdf",
            "content": content
        }
    except Exception as e:
        logger.info(f"Warning: Failed to parse PDF {file_path}. Error: {e}")
        return None

def _parse_docx(file_path: str) -> Optional[Dict]:
    """Parses a .docx file, returning text content in the standard format."""
    try:
        doc = docx.Document(file_path)
        content = "\n".join([para.text for para in doc.paragraphs])
        return {
            "source": os.path.basename(file_path),
            "type": ".docx",
            "content": content
        }
    except Exception as e:
        logger.info(f"Warning: Failed to parse DOCX {file_path}. Error: {e}")
        return None

def _parse_pptx(file_path: str) -> Optional[Dict]:
    """Parses a .pptx file, returning text content in the standard format."""
    try:
        presentation = Presentation(file_path)
        content = ""
        for slide in presentation.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text"):
                    content += shape.text + "\n"
        return {
            "source": os.path.basename(file_path),
            "type": ".pptx",
            "content": content
        }
    except Exception as e:
        logger.info(f"Warning: Failed to parse PPTX {file_path}. Error: {e}")
        return None

def _parse_txt(file_path: str) -> Optional[Dict]:
    """Parses a .txt file, returning text content in the standard format."""
    try:
        with open(file_path, "r", encoding='utf-8') as f:
            content = f.read()
        return {
            "source": os.path.basename(file_path),
            "type": ".txt",
            "content": content
        }
    except Exception as e:
        logger.info(f"Warning: Failed to parse TXT {file_path}. Error: {e}")
        return None


# --- Central Content Router ---

def process_document(input_data: str, source_type: str) -> Optional[Dict]:
    """
    Central router to process a document, either from a file path or web text.
    """
    if source_type == 'web_text':
        logger.info("Processing raw web text.")
        return {
            "source": "web_scrape",
            "type": "web",
            "content": input_data
        }

    if source_type == 'file':
        file_path = input_data
        logger.info(f"Processing file: {file_path}")
        _, extension = os.path.splitext(file_path)
        extension = extension.lower()

        parser_map = {
            ".pdf": _parse_pdf,
            ".docx": _parse_docx,
            ".pptx": _parse_pptx,
            ".txt": _parse_txt,
        }

        parser = parser_map.get(extension)
        if parser:
            return parser(file_path)
        else:
            logger.info(f"Warning: Unsupported file type '{extension}' for file {file_path}.")
            return None

    logger.info(f"Warning: Unknown source_type '{source_type}'.")
    return None


# --- Pipeline Orchestrators ---

def process_file(file_path: str, subject_id: int) -> int:
    """
    Synchronous orchestrator for processing a single file.
    Uses the legacy synchronous entity extraction path.
    """
    logger.info(f"--- Starting ingestion for {file_path} in subject {subject_id} ---")

    document_data = process_document(file_path, source_type='file')

    if not document_data or not document_data.get('content', '').strip():
        logger.info(f"No content extracted from {file_path}. Aborting ingestion.")
        return 0

    chunks = chunk_text(document_data['content'])

    if not chunks:
        logger.info(f"No text chunks were generated from {file_path}.")
        return 0
    logger.info(f"Generated {len(chunks)} chunks.")

    # Extract entities (sync, one-by-one — legacy path)
    logger.info(f"Extracting graph data for {len(chunks)} chunks...")
    all_graph_data = [extract_graph_data(chunk) for chunk in chunks]

    # Resolve duplicate entities across chunks
    all_graph_data, _ = resolve_entities_across_chunks(all_graph_data)

    # Merge into the *persistent* subject graph (B3) instead of rebuilding.
    base = _chunk_count(subject_id)
    graph, entity_id_map = merge_chunks_into_graph(
        subject_id, all_graph_data, chunk_index_base=base
    )
    logger.info(
        "Persistent graph now: %d entities, %d edges.",
        graph.vcount(), graph.ecount(),
    )

    embed_and_store(
        chunks,
        all_graph_data,
        document_data['source'],
        subject_id,
        entity_id_map=entity_id_map,
    )

    logger.info(f"--- Finished ingestion for {file_path} ---")
    return len(chunks)


async def process_file_async(file_path: str, subject_id: int) -> int:
    """
    Async orchestrator that uses batched, concurrent LLM calls for entity
    extraction.  Preferred path for new code.
    """
    logger.info(f"--- Starting async ingestion for {file_path} in subject {subject_id} ---")

    document_data = process_document(file_path, source_type='file')

    if not document_data or not document_data.get('content', '').strip():
        logger.info(f"No content extracted from {file_path}. Aborting ingestion.")
        return 0

    chunks = chunk_text(document_data['content'])

    if not chunks:
        logger.info(f"No text chunks were generated from {file_path}.")
        return 0
    logger.info(f"Generated {len(chunks)} chunks.")

    # Extract entities concurrently via async batching
    logger.info(f"Extracting graph data (async) for {len(chunks)} chunks...")
    all_graph_data = await extract_graph_data_batch(chunks)

    # Resolve duplicate entities across chunks
    all_graph_data, _ = resolve_entities_across_chunks(all_graph_data)

    # Merge into the *persistent* subject graph (B3).
    base = _chunk_count(subject_id)
    graph, entity_id_map = merge_chunks_into_graph(
        subject_id, all_graph_data, chunk_index_base=base
    )
    logger.info(
        "Persistent graph now: %d entities, %d edges.",
        graph.vcount(), graph.ecount(),
    )

    embed_and_store(
        chunks,
        all_graph_data,
        document_data['source'],
        subject_id,
        entity_id_map=entity_id_map,
    )

    logger.info(f"--- Finished async ingestion for {file_path} ---")
    return len(chunks)
