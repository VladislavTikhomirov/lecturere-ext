import logging
from typing import Dict, List, Optional

import lancedb
from sentence_transformers import SentenceTransformer

from core.retrieval.isolation import subject_db_path

logger = logging.getLogger(__name__)


def embed_and_store(
    chunks: List[str],
    all_graph_data: List[Dict],
    document_source: str,
    subject_id: int,
    entity_id_map: Optional[Dict[str, str]] = None,
    embedding_model: str = 'all-MiniLM-L6-v2',
) -> None:
    """
    Generates embeddings for text chunks and stores them in LanceDB.

    Each stored record includes dual-link metadata:
      - graph_entity_ids: list of stable entity UUIDs extracted from this chunk,
        allowing a vector-search hit to be linked back to the knowledge graph.

    Args:
        chunks: The text chunks to embed.
        all_graph_data: Parallel list of extracted graph data per chunk.
        document_source: Identifier for the source document.
        subject_id: The subject / namespace the document belongs to.
        entity_id_map: Mapping from entity name to UUID (produced by
            graph_builder.build_graph). If None, graph_entity_ids will be empty.
        embedding_model: The SentenceTransformer model name to use.
    """
    if not chunks:
        logger.info("No chunks to embed and store.")
        return

    entity_id_map = entity_id_map or {}

    logger.info("Generating embeddings for all chunks...")
    model = SentenceTransformer(embedding_model)
    embeddings = model.encode(chunks, show_progress_bar=True)

    data = []
    for idx, (embedding, chunk, gd) in enumerate(
        zip(embeddings, chunks, all_graph_data)
    ):
        # Resolve concept names to their graph entity UUIDs
        graph_entity_ids = [
            entity_id_map[c]
            for c in gd.get("concepts", [])
            if c in entity_id_map
        ]

        data.append(
            {
                "vector": embedding,
                "text": chunk,
                "source": document_source,
                "title": gd.get("title", "Untitled"),
                "concepts": gd.get("concepts", []),
                "graph_entity_ids": graph_entity_ids,
                "chunk_index": idx,
            }
        )

    db_path = subject_db_path(subject_id)
    db = lancedb.connect(db_path)
    table_name = "documents"

    if table_name in db.table_names():
        table = db.open_table(table_name)
        logger.info(f"Deleting old entries for {document_source}...")
        table.delete(f"source = '{document_source}'")
        logger.info(f"Adding {len(data)} new chunks for {document_source}.")
        table.add(data)
    else:
        logger.info(f"Creating new table '{table_name}' with {len(data)} chunks.")
        db.create_table(table_name, data=data)
