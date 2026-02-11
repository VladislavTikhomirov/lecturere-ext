# Document Ingestion Pipeline (`ingestion.py`)

## 1. Overview

The `ingestion.py` script is the entry point for adding documents into the RAG system's knowledge base. Its primary responsibility is to extract high-quality text from various file formats, process it into meaningful chunks, and store these chunks along with their vector embeddings and metadata in the LanceDB database.

This pipeline is designed to handle complex documents intelligently, ensuring that the context provided to the Language Model during the query phase is as clean and relevant as possible.

## 2. Supported File Formats

The pipeline currently supports the following file formats:
-   **`.pdf`**: Processed using a sophisticated layout-aware engine.
-   **`.pptx`**: Text is extracted from all shapes across all slides.
-   **`.txt`**: Plain text files are read directly.

## 3. Core Logic: `process_file()`

The main function, `process_file(file_path)`, acts as a dispatcher. It inspects the file extension and routes the document to the appropriate parsing function.

-   If the file is a `.pdf`, it is sent to the `parse_pdf_with_layout_analysis()` function.
-   For all other supported formats (`.pptx`, `.txt`), the text is extracted and then processed by the `chunk_text()` function.

## 4. PDF Processing: `parse_pdf_with_layout_analysis()`

This is the most advanced component of the ingestion pipeline, designed specifically to overcome the challenges of parsing complex PDFs like academic papers or financial reports.

### Why a Custom Parser?

Standard PDF text extraction often fails on multi-column layouts, mixes headers and footers with body content, and jumbles the natural reading order. This "dirty" text can severely degrade the quality of the RAG system's responses. By analyzing the document's spatial layout, we can reconstruct the text in a way that mirrors how a human would read it.

### Key Library: PyMuPDF (`fitz`)

We use `PyMuPDF` because it provides low-level access to document objects, including the text, font, size, and precise coordinates (bounding boxes) of every element on the page. This granular data is essential for layout analysis.

### The Parsing Workflow (XY-Cut)

1.  **Header/Footer Filtering**: For each page, the top and bottom 10% of the vertical space are designated as header/footer zones. Any text blocks falling within these margins are ignored.
2.  **Block Extraction**: Text is extracted as a dictionary of blocks, lines, and spans, each with its bounding box coordinates.
3.  **Font Analysis**: The script creates a histogram of all font sizes on the page. The most frequently occurring font size is assumed to be the **body text**. Any font size significantly larger than the body font is classified as a **header**.
4.  **Reading Order Sorting (Column Detection)**: To handle multi-column layouts, the page is vertically divided at its midpoint. Blocks on the left side are grouped and sorted top-to-bottom. Blocks on the right side are then separately sorted top-to-bottom. The final reading order is the sorted left column followed by the sorted right column.
5.  **Semantic Chunking**: The sorted blocks are grouped into semantic chunks. When a "header" block is encountered, it signals the start of a new topic. Any subsequent "body" text is appended to that header until a new header is found. This ensures that titles and section headings are kept with their corresponding content.
6.  **De-hyphenation**: A simple regex is used to find words that are hyphenated across lines and merge them, further cleaning the text.

The output is a list of clean, semantically complete text chunks.

## 5. Generic Processing: `chunk_text()`

For simpler formats like `.txt` and `.pptx`, where layout is less of an issue, a more straightforward approach is used. The `RecursiveCharacterTextSplitter` from the LangChain library splits the text.

-   **Strategy**: It uses a hierarchy of separators (`

`, `. `, ` `) to try and keep paragraphs and sentences intact.
-   **Sliding Window**: The `chunk_overlap` parameter ensures that context is maintained between consecutive chunks, which is crucial for semantic understanding.

## 6. Storage: `embed_and_store()`

After parsing and chunking, this function finalizes the ingestion process.

1.  **Graph Data Extraction**: For each text chunk, the `extract_graph_data()` function calls an Ollama model (`gemma3:4b`) to generate a concise `title` and a list of key `concepts`. This metadata is the foundation of the Graph RAG's capabilities.
2.  **Vector Embedding**: The `SentenceTransformer` model (`all-MiniLM-L6-v2`) converts each text chunk into a numerical vector embedding.
3.  **Database Interaction (LanceDB)**:
    -   It connects to the LanceDB database at `backend/lance.db`.
    -   To prevent duplicates, it first **deletes any existing data** associated with the same `source` filename.
    -   Finally, it **adds the new data** as a list of records, each containing the vector, the raw text, the source filename, and the extracted title and concepts.
