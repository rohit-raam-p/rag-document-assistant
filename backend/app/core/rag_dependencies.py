"""Adapters from database access functions to the RAG dependency protocols."""

from __future__ import annotations

from typing import Sequence
from uuid import UUID

from database import data_access
from rag_engine.interfaces import (
    GraphDependencies,
    LLMProvider,
    configure_rag_engine,
    get_rag_dependencies,
)
from rag_engine.retrieve import retrieve_chunks as retrieve_pgvector_chunks
from rag_engine.state import DocumentStatus, EmbeddedChunk, RetrievedChunk


class DatabaseChunkStore:
    """Thin RAG adapter over the existing chunk persistence/search functions."""

    def store_chunks(self, chunks: Sequence[EmbeddedChunk]) -> None:
        data_access.store_chunks(list(chunks))

    def search_similar_chunks(
        self,
        query_embedding: Sequence[float],
        document_ids: Sequence[UUID] | None = None,
        top_k: int = 10,
        threshold: float = 0.5,
    ) -> list[RetrievedChunk]:
        return data_access.search_similar_chunks(
            query_embedding, document_ids, top_k, threshold
        )


class DatabaseDocumentRegistry:
    """Thin RAG adapter over document status and lookup operations."""

    def update_status(self, document_id: UUID, status: DocumentStatus) -> bool:
        return data_access.update_document_status(document_id, status)

    def get_filenames(self, document_ids: Sequence[UUID]) -> dict[UUID, str]:
        filenames: dict[UUID, str] = {}
        for document_id in document_ids:
            row = data_access.get_document(document_id)
            if row is not None:
                filenames[document_id] = row["filename"]
        return filenames


def configure_database_rag_dependencies(
    llm: LLMProvider | None = None,
) -> GraphDependencies:
    """Fill missing database collaborators without replacing existing overrides."""
    dependencies = get_rag_dependencies()
    if (
        dependencies.chunk_store is not None
        and dependencies.documents is not None
        and dependencies.retrieve_fn is not None
        and (llm is None or dependencies.llm is llm)
    ):
        return dependencies

    return configure_rag_engine(
        chunk_store=dependencies.chunk_store or DatabaseChunkStore(),
        documents=dependencies.documents or DatabaseDocumentRegistry(),
        llm=llm if llm is not None else dependencies.llm,
        document_lookup=dependencies.document_lookup,
        retrieve_fn=dependencies.retrieve_fn or retrieve_pgvector_chunks,
        settings=dependencies.settings,
    )
