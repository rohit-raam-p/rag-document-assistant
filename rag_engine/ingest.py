"""Orchestration for ingesting a stored PDF into the vector store."""

from __future__ import annotations

import logging
from uuid import UUID

from rag_engine.chunk import chunk_text
from rag_engine.embed import (
    EMBEDDING_MODEL,
    embed_texts,
    validate_embeddings,
)
from rag_engine.extract import extract_text
from rag_engine.interfaces import IngestionError, get_rag_dependencies

logger = logging.getLogger(__name__)


def ingest_document(document_id: UUID | str, file_path: str) -> int:
    """Extract, chunk, embed, and persist one document.

    Status transitions are owned here so callers cannot report completion before
    every chunk has been stored.
    """
    try:
        doc_id = document_id if isinstance(document_id, UUID) else UUID(document_id)
    except (ValueError, TypeError, AttributeError) as exc:
        raise IngestionError(f"Invalid document ID: {document_id!r}") from exc

    dependencies = get_rag_dependencies()
    documents = dependencies.documents

    try:
        if documents is None:
            raise IngestionError("Document status persistence is not configured.")
        if dependencies.chunk_store is None:
            raise IngestionError("Chunk persistence is not configured.")
        if not documents.update_status(doc_id, "processing"):
            raise IngestionError(f"Document {doc_id} does not exist.")

        settings = dependencies.resolved_settings()
        pages = extract_text(file_path)
        chunks = []
        next_chunk_index = 0
        for page in pages:
            page_chunks = chunk_text(
                page["text"],
                doc_id,
                page["page_number"],
                settings.chunk_size,
                settings.chunk_overlap,
                start_index=next_chunk_index,
            )
            chunks.extend(page_chunks)
            next_chunk_index += len(page_chunks)

        if not chunks:
            raise IngestionError(
                f"PDF for document {doc_id} contains no usable text chunks."
            )

        embeddings = embed_texts([chunk["content"] for chunk in chunks])
        validate_embeddings(embeddings, expected_count=len(chunks))
        embedded_chunks = [
            {
                **chunk,
                "embedding": embedding,
                "embedding_model": EMBEDDING_MODEL,
            }
            for chunk, embedding in zip(chunks, embeddings)
        ]

        dependencies.chunk_store.store_chunks(embedded_chunks)
        if not documents.update_status(doc_id, "completed"):
            raise IngestionError(f"Could not mark document {doc_id} as completed.")

        logger.info("Ingested document %s with %d chunks", doc_id, len(chunks))
        return len(chunks)
    except Exception as exc:
        if documents is not None:
            try:
                if not documents.update_status(doc_id, "failed"):
                    logger.error("Could not mark document %s as failed", doc_id)
            except Exception:
                logger.exception("Could not mark document %s as failed", doc_id)

        if isinstance(exc, IngestionError):
            raise
        raise IngestionError(f"Failed to ingest document {doc_id}: {exc}") from exc
