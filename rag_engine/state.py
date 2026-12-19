"""Typed state and payload shapes for the RAG pipeline.

Authoritative contract: ``docs/rag/RAG_WORKFLOW_CONTRACT.md``.
Database counterpart:   ``docs/database/SCHEMA_CONTRACT.md``.

All payloads are :class:`typing.TypedDict` subclasses, i.e. plain ``dict``
objects at runtime. That is deliberate: the backend can pass them straight into
Pydantic models (``CitationSource``, ``ChatAskResponse``) and LangGraph can
serialise them without an adapter layer.

Phase 1 scope: types only. No pipeline behaviour lives in this module.
"""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional, TypedDict
from uuid import UUID

# ---------------------------------------------------------------------------
# Status values
# ---------------------------------------------------------------------------
#: Answer produced from retrieved context.
STATUS_OK: Literal["ok"] = "ok"
#: Retrieval succeeded but returned nothing usable; ``fallback`` answered.
STATUS_NO_CONTEXT: Literal["no_context"] = "no_context"
#: Something failed (retrieval, generation, misconfiguration); see ``error``.
STATUS_ERROR: Literal["error"] = "error"

#: Allowed values of :data:`RAGState.status` (mirrors ``ChatAskResponse.status``).
RAGStatus = Literal["ok", "no_context", "error"]

#: Allowed values of ``documents.status`` (owned by the database contract).
DocumentStatus = Literal["uploaded", "processing", "completed", "failed"]


# ---------------------------------------------------------------------------
# Ingestion payloads
# ---------------------------------------------------------------------------
class ExtractedPage(TypedDict):
    """One page of text produced by :func:`rag_engine.interfaces.extract_text`.

    ``page_number`` is 1-based to match what a user sees in a PDF viewer and
    what the API returns in ``CitationSource.page_number``.
    """

    page_number: int
    text: str


class TextChunk(TypedDict):
    """A chunk of text before embedding.

    ``chunk_index`` is sequential **within the whole document** (not per page),
    matching ``document_chunks.chunk_index`` in the schema contract.
    """

    document_id: UUID
    content: str
    page_number: int
    chunk_index: int


class EmbeddedChunk(TypedDict):
    """A chunk plus its embedding, ready to be written to ``document_chunks``.

    ``embedding`` must have exactly ``EMBEDDING_DIMENSION`` (384) elements to
    match ``document_chunks.embedding VECTOR(384)``.
    """

    document_id: UUID
    content: str
    page_number: int
    chunk_index: int
    embedding: List[float]
    embedding_model: str


# ---------------------------------------------------------------------------
# Retrieval payloads
# ---------------------------------------------------------------------------
class RetrievedChunk(TypedDict):
    """A chunk returned by :func:`rag_engine.interfaces.retrieve_chunks`.

    Field names are identical to the ``match_document_chunks`` return table in
    ``docs/database/SCHEMA_CONTRACT.md`` so the row can be used as-is.
    """

    id: UUID
    document_id: UUID
    content: str
    page_number: int
    chunk_index: int
    embedding_model: str
    similarity: float


class CitationSource(TypedDict):
    """Citation returned to the API (``docs/api/API_CONTRACT.md``).

    ``document_filename`` is resolved through a
    :class:`rag_engine.interfaces.DocumentLookup`; it is ``""`` when no lookup is
    wired in (see the contract note in ``docs/rag/RAG_WORKFLOW_CONTRACT.md``).
    """

    document_id: UUID
    document_filename: str
    page_number: int
    chunk_index: int
    content: str


# ---------------------------------------------------------------------------
# Graph state
# ---------------------------------------------------------------------------
class RAGState(TypedDict, total=False):
    """LangGraph state for the query flow.

    ``total=False`` because LangGraph nodes return *partial* updates: a node only
    emits the keys it owns (see the node table in the workflow contract), and the
    graph merges the update into the running state. Making every key optional is
    also what allows the state to be validated at graph entry without forcing
    callers to supply derived values.

    Key ownership:
        ``question``, ``document_ids``  -> supplied by the caller (backend)
        ``retrieved_chunks``            -> ``retrieve_node``
        ``status``, ``context``         -> ``check_context_node``
        ``answer``, ``sources``         -> ``generate_node`` / ``fallback_node``
        ``answer``, ``sources``, ``status`` -> ``format_response_node``
        ``error``                       -> any node that fails
    """

    question: str
    document_ids: Optional[List[UUID]]
    retrieved_chunks: List[RetrievedChunk]
    context: str
    answer: str
    sources: List[CitationSource]
    status: RAGStatus
    error: Optional[str]


def make_initial_state(
    question: str,
    document_ids: Optional[List[UUID]] = None,
) -> Dict[str, Any]:
    """Build a fully-shaped initial :class:`RAGState` for ``graph.invoke``.

    Every key is pre-populated so that (a) LangGraph never has to deal with
    missing keys and (b) a partially-executed graph still returns a
    serialisable object to the API layer. ``status`` starts as ``"ok"`` and is
    overwritten by ``check_context_node``/``fallback_node``.

    Args:
        question: Raw user question. Not stripped here - validation happens in
            ``retrieve_node`` so that one code path owns input validation.
        document_ids: Optional scope filter; ``None`` means "all documents".

    Returns:
        A dict with all :class:`RAGState` keys present.
    """
    return {
        "question": question,
        "document_ids": list(document_ids) if document_ids is not None else None,
        "retrieved_chunks": [],
        "context": "",
        "answer": "",
        "sources": [],
        "status": STATUS_OK,
        "error": None,
    }
