# backend/ingestion.py

import os
import shutil
import re
from collections import defaultdict
from typing import Dict, Optional, List

# Parsers
import fitz  # PyMuPDF
import docx
from pptx import Presentation

# RAG components
import lancedb
import ollama
import json
from sentence_transformers import SentenceTransformer
from langchain_text_splitters import RecursiveCharacterTextSplitter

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
        print(f"⚠️ Warning: Failed to parse PDF {file_path}. Error: {e}")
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
        print(f"⚠️ Warning: Failed to parse DOCX {file_path}. Error: {e}")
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
        print(f"⚠️ Warning: Failed to parse PPTX {file_path}. Error: {e}")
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
        print(f"⚠️ Warning: Failed to parse TXT {file_path}. Error: {e}")
        return None

# --- Central Content Router ---

def process_document(input_data: str, source_type: str) -> Optional[Dict]:
    """
    Central router to process a document, either from a file path or web text.

    Args:
        input_data: The file path or the raw text from a web source.
        source_type: The type of the source ('file' or 'web_text').

    Returns:
        A dictionary in the standard format, or None if processing fails.
    """
    if source_type == 'web_text':
        print("Processing raw web text.")
        return {
            "source": "web_scrape",
            "type": "web",
            "content": input_data
        }
    
    if source_type == 'file':
        file_path = input_data
        print(f"Processing file: {file_path}")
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
            print(f"⚠️ Warning: Unsupported file type '{extension}' for file {file_path}.")
            return None
            
    print(f"⚠️ Warning: Unknown source_type '{source_type}'.")
    return None

# --- RAG Pipeline Components ---

def chunk_text(text: str) -> List[str]:
    """
    Splits text into chunks using a hierarchical and sliding window approach.
    """
    if not text or not text.strip():
        return []

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        length_function=len,
        separators=["\n\n", "\n", " ", ""],
    )
    return text_splitter.split_text(text)

def extract_graph_data(text_chunk: str, model: str = 'gemma:2b') -> Dict:
    """
    Uses an LLM to extract a title and key concepts from a text chunk.
    """
    prompt = f"""
    Analyze the following text chunk and generate a concise, descriptive title and a list of the key concepts or entities.
    Return the output as a JSON object with two keys: "title" and "concepts".
    Example: {{ "title": "The Discovery of Penicillin", "concepts": ["Alexander Fleming", "Penicillium rubens", "antibiotics"] }}

    Text: "{text_chunk}"

    JSON Output:
    """
    
    try:
        # print(f"Extracting graph data for chunk: {text_chunk[:50]}...")
        response = ollama.generate(model=model, prompt=prompt, format='json', stream=False)
        graph_data = json.loads(response['response'])

        if 'title' not in graph_data or 'concepts' not in graph_data:
            return {"title": "Untitled", "concepts": []}
        return graph_data
    except Exception:
        return {"title": "Untitled", "concepts": []}

def embed_and_store(chunks: List[str], document_source: str):
    """
    Generates embeddings for text chunks and stores them in LanceDB with metadata.
    """
    if not chunks:
        print("No chunks to embed and store.")
        return

    print(f"Extracting graph data for {len(chunks)} chunks...")
    all_graph_data = [extract_graph_data(chunk) for chunk in chunks]

    print("Generating embeddings for all chunks...")
    model = SentenceTransformer('all-MiniLM-L6-v2')
    embeddings = model.encode(chunks, show_progress_bar=True)
    
    data = [
        {"vector": e, "text": c, "source": document_source, "title": gd.get("title", "Untitled"), "concepts": gd.get("concepts", [])}
        for e, c, gd in zip(embeddings, chunks, all_graph_data)
    ]

    db = lancedb.connect("backend/lance.db")
    table_name = "documents"

    if table_name in db.table_names():
        table = db.open_table(table_name)
        print(f"Deleting old entries for {document_source}...")
        table.delete(f"source = '{document_source}'")
        print(f"Adding {len(data)} new chunks for {document_source}.")
        table.add(data)
    else:
        print(f"Creating new table '{table_name}' with {len(data)} chunks.")
        db.create_table(table_name, data=data)


def process_file(file_path: str) -> int:
    """
    High-level orchestrator for processing a single file.
    It uses the router to get content, chunks it, and stores embeddings.
    """
    print(f"--- Starting ingestion for {file_path} ---")
    
    # 1. Use the central router to get standardized document data
    document_data = process_document(file_path, source_type='file')

    if not document_data or not document_data.get('content', '').strip():
        print(f"No content extracted from {file_path}. Aborting ingestion.")
        return 0

    # 2. Chunk the extracted content
    chunks = chunk_text(document_data['content'])

    if not chunks:
        print(f"No text chunks were generated from {file_path}.")
        return 0
    print(f"Generated {len(chunks)} chunks.")

    # 3. Embed and store the chunks
    embed_and_store(chunks, document_data['source'])
    
    print(f"--- Finished ingestion for {file_path} ---")
    return len(chunks)
