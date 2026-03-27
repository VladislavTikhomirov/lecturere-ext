from typing import List
from langchain_text_splitters import RecursiveCharacterTextSplitter


def chunk_text(text: str, chunk_size: int = 1000, chunk_overlap: int = 200) -> List[str]:
    """
    Splits a block of text into smaller, overlapping chunks for processing.

    Args:
        text: The raw text to split.
        chunk_size: The target size of each chunk in characters.
        chunk_overlap: The number of overlapping characters between chunks.

    Returns:
        A list of text chunks.
    """
    if not text or not text.strip():
        return []

    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        length_function=len,
        separators=["\n\n", "\n", " ", ""],
    )
    return text_splitter.split_text(text)
