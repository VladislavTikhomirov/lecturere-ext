import os
import shutil
import re
from collections import defaultdict
import fitz  # PyMuPDF
from pptx import Presentation
import lancedb
import ollama
from sentence_transformers import SentenceTransformer
from langchain.text_splitter import RecursiveCharacterTextSplitter

def parse_pdf_with_layout_analysis(file_path: str) -> list[str]:
    """
    Extracts text from a PDF using layout analysis to handle columns,
    headers, and footers, and groups text into semantic chunks.
    This is a purely Pythonic solution using PyMuPDF (fitz).
    """
    doc = fitz.open(file_path)
    chunks = []
    print(f"Starting layout-aware parsing for PDF: {os.path.basename(file_path)}")

    for page_num, page in enumerate(doc):
        # 1. Define header/footer margins (e.g., top/bottom 10%)
        page_rect = page.rect
        header_margin = page_rect.y1 * 0.10
        footer_margin = page_rect.y1 * 0.90

        # 2. Extract text blocks and filter out headers/footers
        try:
            # Using 'dict' gives us blocks, lines, spans, and their bboxes
            blocks = page.get_text("dict", flags=fitz.TEXTFLAGS_INHIBIT_SPACES)["blocks"]
        except Exception:
            continue  # Skip pages with no text

        # Filter by vertical position
        filtered_blocks = [
            b for b in blocks
            if b.get('type') == 0 and  # 0 indicates a text block
               b['bbox'][1] > header_margin and
               b['bbox'][3] < footer_margin
        ]

        if not filtered_blocks:
            continue

        # 3. Analyze font sizes to distinguish headers from body text
        font_counts = defaultdict(int)
        for b in filtered_blocks:
            for line in b.get("lines", []):
                for span in line.get("spans", []):
                    font_counts[round(span["size"])] += 1
        
        if not font_counts:
            continue
            
        # The most frequent font size is likely the body text
        body_font_size = max(font_counts, key=font_counts.get)
        # Headers are assumed to be any font size larger than the body text
        header_font_sizes = {size for size in font_counts if size > body_font_size}

        # 4. Sort blocks by reading order (XY-Cut logic)
        # This simple version assumes a two-column layout is possible
        page_midpoint = page_rect.width / 2
        
        left_col = sorted(
            [b for b in filtered_blocks if b['bbox'][0] < page_midpoint],
            key=lambda b: (b['bbox'][1], b['bbox'][0]) # Sort by Y then X
        )
        right_col = sorted(
            [b for b in filtered_blocks if b['bbox'][0] >= page_midpoint],
            key=lambda b: (b['bbox'][1], b['bbox'][0]) # Sort by Y then X
        )
        
        sorted_blocks = left_col + right_col

        # 5. Group into semantic chunks (Header + Body)
        current_chunk_text = ""
        current_header = ""
        
        for block in sorted_blocks:
            block_text = ""
            is_header_block = False
            for line in block.get("lines", []):
                # Check if the majority of the line is a header font
                span_sizes = [round(span["size"]) for span in line.get("spans", [])]
                if any(s in header_font_sizes for s in span_sizes):
                    is_header_block = True
                
                # Reconstruct line text, handling de-hyphenation
                line_text = "".join(span["text"] for span in line.get("spans", []))
                # A simple check for hyphenation
                if line_text.endswith('-'):
                    block_text += line_text[:-1]
                else:
                    block_text += line_text + " "
            block_text = block_text.strip() + "\n"

            if is_header_block:
                # If a new header is found, the previous chunk is complete
                if current_chunk_text:
                    chunks.append((current_header + current_chunk_text).strip())
                    current_chunk_text = ""
                current_header = block_text
            else:
                current_chunk_text += block_text

        # Add the last processed chunk
        if current_chunk_text or current_header:
            chunks.append((current_header + current_chunk_text).strip())
            
    doc.close()
    print(f"Finished parsing PDF. Found {len(chunks)} semantic chunks.")
    return chunks

def chunk_text(text: str) -> list[str]:
    """
    Splits text into chunks using a hierarchical and sliding window approach.
    It prioritizes splitting by paragraphs, then sentences, to keep context.
    (Used for non-PDF files like .txt and .pptx)
    """
    if not text:
        return []

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=200,
        length_function=len,
        is_separator_regex=True,
        separators=[r"\n\n", r"(?<=[.!?])\s+", r"\n", " ", ""],
    )
    return text_splitter.split_text(text)

def extract_graph_data(text_chunk: str, model: str = 'gemma3:4b') -> dict:
    """
    Uses an LLM to extract a title and key concepts from a text chunk.
    """
    prompt = f"""
    Analyze the following text chunk and generate a concise, descriptive title and a list of the key concepts or entities.
    Return the output as a JSON object with two keys: "title" and "concepts".
    For example:
    {{
      "title": "The Discovery of Penicillin",
      "concepts": ["Alexander Fleming", "Penicillium rubens", "antibiotics", "medical history"]
    }}

    Text: "{text_chunk}"

    JSON Output:
    """
    
    try:
        print(f"Extracting graph data for chunk: {text_chunk[:50]}...")
        response = ollama.generate(
            model=model,
            prompt=prompt,
            format='json',
            stream=False
        )
        import json
        graph_data = json.loads(response['response'])

        if 'title' not in graph_data or 'concepts' not in graph_data:
            print("  -> Error: JSON output is missing 'title' or 'concepts'.")
            return {"title": "Untitled", "concepts": []}

        print(f"  -> Title: {graph_data.get('title')}")
        print(f"  -> Concepts: {graph_data.get('concepts')}")
        return graph_data
    except Exception as e:
        print(f"Error extracting graph data: {e}")
        return {"title": "Untitled", "concepts": []}

def embed_and_store(chunks: list[str], file_path: str):
    """
    Generates embeddings for text chunks and stores them in LanceDB along with graph data.
    """
    if not chunks:
        print("No chunks to embed and store.")
        return

    print(f"Starting graph data extraction for {len(chunks)} chunks...")
    all_graph_data = [extract_graph_data(chunk) for chunk in chunks]
    print("Finished graph data extraction.")

    print("Generating embeddings for all chunks...")
    model = SentenceTransformer('all-MiniLM-L6-v2')
    embeddings = model.encode(chunks)
    print("Finished generating embeddings.")
    
    file_name = os.path.basename(file_path)
    data = [
        {
            "vector": e, "text": c, "source": file_name, 
            "title": gd.get("title", "Untitled"), "concepts": gd.get("concepts", [])
        }
        for e, c, gd in zip(embeddings, chunks, all_graph_data)
    ]

    db_path = "backend/lance.db"
    db = lancedb.connect(db_path)
    table_name = "documents"

    if table_name in db.table_names():
        table = db.open_table(table_name)
        print(f"Deleting old entries for {file_name}...")
        table.delete(f"source = '{file_name}'")
        print(f"Adding {len(data)} new chunks for {file_name}.")
        table.add(data)
    else:
        print(f"Creating new table '{table_name}' with {len(data)} chunks.")
        db.create_table(table_name, data=data)


def process_file(file_path: str) -> int:
    """
    Extracts text from a file, chunks it, and stores embeddings.
    It uses layout-aware parsing for PDFs and simpler methods for other types.
    """
    _, extension = os.path.splitext(file_path)
    chunks = []

    if extension == ".pdf":
        chunks = parse_pdf_with_layout_analysis(file_path)
    else:
        text = ""
        if extension == ".pptx":
            presentation = Presentation(file_path)
            for slide in presentation.slides:
                for shape in slide.shapes:
                    if hasattr(shape, "text"):
                        text += shape.text or ""
        elif extension == ".txt":
            with open(file_path, "r", encoding='utf-8') as f:
                text = f.read()
        else:
            print(f"Unsupported file type: {extension}")
            return 0
        
        chunks = chunk_text(text)

    if not chunks:
        print(f"No text chunks were generated from the file: {os.path.basename(file_path)}")
        return 0

    embed_and_store(chunks, file_path)
    
    return len(chunks)
