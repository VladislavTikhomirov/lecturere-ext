from pypdf import PdfReader
from pptx import Presentation
import os
import nltk
import lancedb
from sentence_transformers import SentenceTransformer

# Download the 'punkt' tokenizer if not already present
try:
    nltk.data.find('tokenizers/punkt')
except LookupError:
    nltk.download('punkt')

def chunk_text(text: str) -> list[str]:
    """
    Splits text into chunks based on paragraphs.
    """
    # Simple chunking by paragraph
    return [p.strip() for p in text.split("\n\n") if p.strip()]

def embed_and_store(chunks: list[str]):
    """
    Generates embeddings for text chunks and stores them in LanceDB.
    """
    if not chunks:
        print("No chunks to embed and store.")
        return

    model = SentenceTransformer('all-MiniLM-L6-v2')
    embeddings = model.encode(chunks)
    data = [{"vector": e, "text": c} for e, c in zip(embeddings, chunks)]

    db = lancedb.connect("backend/lance.db")
    table_name = "documents"

    if table_name not in db.table_names():
        # Table does not exist, create it
        db.create_table(table_name, data=data)
    else:
        # Table exists, open it and add data
        table = db.open_table(table_name)
        table.add(data)


def process_file(file_path: str) -> int:
    """
    Extracts text from a file, chunks it, and stores embeddings.
    """
    _, extension = os.path.splitext(file_path)
    text = ""

    if extension == ".pdf":
        reader = PdfReader(file_path)
        for page in reader.pages:
            text += page.extract_text() or ""
    elif extension == ".pptx":
        presentation = Presentation(file_path)
        for slide in presentation.slides:
            for shape in slide.shapes:
                if hasattr(shape, "text"):
                    text += shape.text or ""
    elif extension == ".txt":
        with open(file_path, "r") as f:
            text = f.read()
    else:
        # For now, we'll just log that the file type is not supported.
        print(f"Unsupported file type: {extension}")
        return 0

    chunks = chunk_text(text)
    embed_and_store(chunks)
    
    return len(chunks)
