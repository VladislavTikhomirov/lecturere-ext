# Document Ingestion Pipeline (`ingestion.py`)

## 1. Overview

The `ingestion.py` script is the entry point for adding documents into the RAG system's knowledge base. Its primary responsibility is to extract text from various file formats, process it into meaningful chunks, and store these chunks along with their vector embeddings and metadata in the LanceDB database.

## 2. Supported File Formats

The pipeline currently supports the following file formats:
-   **`.pdf`**: Text is extracted from each page.
-   **`.docx`**: Text is extracted from all paragraphs.
-   **`.pptx`**: Text is extracted from all shapes across all slides.
-   **`.txt`**: Plain text files are read directly.

## 3. Core Logic: `process_document()` and `process_file()`

The `process_document()` function acts as a central router. It inspects the file extension and routes the document to the appropriate parsing function (e.g., `_parse_pdf`, `_parse_docx`).

The `process_file(file_path)` function is a high-level orchestrator that takes a file path, calls `process_document` to get the content, and then manages the subsequent chunking and storage process.

## 4. Text Extraction

For all supported formats, the text is extracted in a straightforward manner:
-   **PDFs (`_parse_pdf`)**: The `PyMuPDF` library (`fitz`) is used to open the PDF, and the text from each page is concatenated to form the document's content.
-   **Word Documents (`_parse_docx`)**: The `python-docx` library is used to extract text from all paragraphs.
-   **PowerPoint Presentations (`_parse_pptx`)**: The `python-pptx` library extracts text from all shapes within every slide.
-   **Text Files (`_parse_txt`)**: The file is read directly.

This approach prioritizes simplicity and speed, providing a clean baseline of text for the chunking process.

## 5. Chunking: `chunk_text()`

For all file types, the extracted text is processed by the `chunk_text()` function. It uses the `RecursiveCharacterTextSplitter` from the LangChain library to split the text.

-   **Strategy**: It uses a hierarchy of separators (`

`, `. `, ` `) to try and keep paragraphs and sentences intact.
-   **Sliding Window**: The `chunk_overlap` parameter ensures that context is maintained between consecutive chunks, which is crucial for semantic understanding.

## 6. Storage and Metadata Generation: `embed_and_store()`

After parsing and chunking, this function finalizes the ingestion process.

1.  **Graph Data Extraction**: For each text chunk, the `extract_graph_data()` function calls an Ollama model (`gemma:2b`) to generate a concise `title` and a list of key `concepts`. This metadata is the foundation of the Graph RAG's capabilities.
2.  **Vector Embedding**: The `SentenceTransformer` model (`all-MiniLM-L6-v2`) converts each text chunk into a numerical vector embedding.
3.  **Database Interaction (LanceDB)**:
    -   It connects to the LanceDB database at `backend/lance.db`.
    -   To prevent duplicates, it first **deletes any existing data** associated with the same `source` filename.
    -   Finally, it **adds the new data** as a list of records, each containing the vector, the raw text, the source filename, and the extracted title and concepts.
