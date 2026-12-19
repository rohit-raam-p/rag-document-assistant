"""Public interfaces of the RAG engine.

Authoritative contract: ``docs/rag/RAG_WORKFLOW_CONTRACT.md``.

Implementation scope
--------------------
PDF extraction, chunking, and embedding live in their focused modules.
``rag_engine.ingest`` orchestrates those operations and persists through the
injected database protocols. Query graph nodes delegate external work to the
same dependency container; an LLM is not needed for document ingestion.

Layering
--------
::

    extract_text() -> chunk_text() -> embed_texts() -> ChunkStore.insert_chunks()
                                                              (database agent)

    question -> embed_texts() -> ChunkStore.match_chunks() -> RetrievedChunk[]
                                                              (database agent)

    rag_engine.graph.run_query()  ->  LangGraph(RAGState)  ->  answer + sources

Dependency inversion
--------------------
``rag_engine`` never imports ``database`` or ``backend``. It depends on the small
protocols defined here (:class:`ChunkStore`, :class:`DocumentRegistry`,
:class:`DocumentLookup`, :class:`LLMProvider`) which the database/backend layers
implement as thin adapters over ``database.data_access`` and inject once at
startup via :func:`configure_rag_engine` (FastAPI lifespan) or per call via
:class:`GraphDependencies` (tests).

Conventions
-----------
* Payloads are ``TypedDict``s from :mod:`rag_engine.state` - plain dicts at
  runtime, so they cross the API boundary without adapters.
* All identifiers are ``uuid.UUID``. Values arriving as strings (JSON/psycopg
  edge cases) are coerced with :func:`_coerce_uuid`.
* Functions raise on *unexpected* failure and return empty results for the
  *expected* empty case (no matches). The graph converts exceptions into
  ``status="error"`` so the API never sees a traceback.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from typing import (
    Any,
    Callable,
    Dict,
    List,
    Optional,
    Protocol,
    Sequence,
    runtime_checkable,
)
from uuid import UUID

from rag_engine.config import RAGSettings, get_rag_settings
from rag_engine.embed import EmbeddingError, embed_texts  # noqa: F401 - re-exported
from rag_engine.state import (
    CitationSource,
    DocumentStatus,
    EmbeddedChunk,
    ExtractedPage,
    RAGState,
    RetrievedChunk,
    STATUS_ERROR,
    STATUS_NO_CONTEXT,
    STATUS_OK,
    TextChunk,
)

logger = logging.getLogger(__name__)

__all__ = [
    # exceptions
    "RAGError",
    "IngestionError",
    "RetrievalError",
    "EmbeddingError",
    # protocols / dependency injection
    "LLMProvider",
    "DocumentLookup",
    "DocumentRegistry",
    "ChunkStore",
    "GraphDependencies",
    "configure_rag_engine",
    "get_rag_dependencies",
    "reset_rag_dependencies",
    # ingestion
    "extract_text",
    "chunk_text",
    "ingest_document",
    # retrieval
    "retrieve_chunks",
    "embed_texts",
    # prompt / response helpers
    "build_prompt",
    "build_context",
    "build_sources",
    "normalize_sources",
    "route_after_check_context",
    # graph nodes
    "retrieve_node",
    "check_context_node",
    "generate_node",
    "fallback_node",
    "format_response_node",
    "FALLBACK_ANSWER",
    "ERROR_ANSWER",
    "SYSTEM_PROMPT",
]

#: Answer returned when retrieval found nothing usable.
FALLBACK_ANSWER = (
    "I could not find relevant information in the provided documents to answer "
    "that question. Try rephrasing it, or upload a document that covers this topic."
)

#: Answer returned when the pipeline failed unexpectedly.
ERROR_ANSWER = (
    "I could not answer that question because of an internal error. "
    "Please try again."
)

#: System prompt for the answer-generation LLM (Phase 2 uses it verbatim).
SYSTEM_PROMPT = (
    "You are a document assistant. Answer using ONLY the numbered context "
    "passages. Cite every factual claim with its passage marker [n]. Address "
    "every part of a multi-part question when evidence is available. If sources "
    "conflict about the same entity and attribute, disclose each value and cite "
    "its source separately; do not choose one or treat unrelated entities as a "
    "conflict. Keep facts attached to the person, organization, or facility "
    "named in their passage; do not combine details across entities unless the "
    "context explicitly links them. If a question is ambiguous, state that the "
    "link is not established. Report differing names as separate source "
    "descriptions unless the context establishes they refer to the same entity. "
    "Distinguish documented prerequisite relationships from inferred pathways, "
    "and label any inference explicitly. Do not claim that all "
    "documents were checked unless the supplied context establishes that. If "
    "the context does not support an answer, say so; never infer a "
    "residency-specific rate from a generic tuition range or invent facts, page "
    "numbers, or citations."
)

#: Return type of a LangGraph node: a *partial* ``RAGState`` update.
NodeUpdate = Dict[str, Any]

#: Signature of the retrieval callable injected into :class:`GraphDependencies`.
RetrieveFn = Callable[..., List[RetrievedChunk]]


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------
class RAGError(RuntimeError):
    """Base class for RAG pipeline failures.

    The backend maps this to ``{error, code, detail, request_id}`` with HTTP 500
    (or 422 for :class:`IngestionError` caused by an unusable upload).
    """


class IngestionError(RAGError):
    """Raised when a document cannot be turned into stored chunks.

    Typical causes: unsupported/corrupt file, encrypted PDF, or a scanned PDF
    with no extractable text (OCR is out of scope - surface the error instead).
    """


class RetrievalError(RAGError):
    """Raised when the vector search itself fails (DB down, bad vector, ...).

    "No chunks matched" is **not** an error: :func:`retrieve_chunks` returns an
    empty list in that case.
    """


# ---------------------------------------------------------------------------
# Protocols implemented by other layers (dependency inversion)
# ---------------------------------------------------------------------------
@runtime_checkable
class LLMProvider(Protocol):
    """Answer-generation model, implemented by the backend/LLM adapter.

    Kept as a protocol so Phase 1 needs no LLM SDK and tests can inject a fake.
    """

    def generate(self, prompt: str, *, system_prompt: Optional[str] = None) -> str:
        """Return the completion for ``prompt``.

        Args:
            prompt: Fully rendered user prompt (see :func:`build_prompt`).
            system_prompt: Optional system instruction (:data:`SYSTEM_PROMPT`).

        Returns:
            The answer text. An empty string is allowed and is normalised to
            :data:`ERROR_ANSWER` by ``format_response_node``.
        """
        ...


@runtime_checkable
class DocumentLookup(Protocol):
    """Resolves ``document_id -> filename`` for citations.

    Needed because the ``match_document_chunks*`` functions return chunk rows only
    (no ``filename`` column). This is the narrow, node-facing view of
    :class:`DocumentRegistry`; a batch method avoids N+1 queries when a single
    answer cites several documents.
    """

    def get_filenames(self, document_ids: Sequence[UUID]) -> Dict[UUID, str]:
        """Return a mapping for the documents that exist; omit unknown ids.

        The Phase 2 adapter implements this over
        ``database.data_access.get_document`` (one call per unique id - typically
        1-3) or ``list_documents()``.
        """
        ...


@runtime_checkable
class DocumentRegistry(DocumentLookup, Protocol):
    """``documents`` table operations needed by ingestion.

    Method names mirror ``database.data_access.update_document_status`` so the
    Phase 2 adapter stays a pass-through.
    """

    def update_status(self, document_id: UUID, status: DocumentStatus) -> bool:
        """Set ``documents.status``; return ``False`` if the row is missing."""
        ...


@runtime_checkable
class ChunkStore(Protocol):
    """Persistence + vector-search port for ``document_chunks``.

    ``rag_engine`` owns extraction/chunking/embedding; the ``database`` agent owns
    SQL. Method names, argument names and defaults mirror ``database.data_access``
    (``store_chunks``, ``search_similar_chunks``) on purpose, so the Phase 2
    adapter is a few lines of pass-through and no SQL lives in this package.
    """

    def store_chunks(self, chunks: Sequence[EmbeddedChunk]) -> None:
        """Insert or upsert embedded chunks.

        Args:
            chunks: Rows with keys ``document_id``, ``content``, ``page_number``,
                ``chunk_index``, ``embedding`` (384 floats) and
                ``embedding_model`` - exactly the ``document_chunks`` columns.
        """
        ...

    def search_similar_chunks(
        self,
        query_embedding: Sequence[float],
        document_ids: Optional[Sequence[UUID]] = None,
        top_k: int = 10,
        threshold: float = 0.25,
    ) -> List[RetrievedChunk]:
        """Cosine-similarity search over ``document_chunks``.

        Args:
            query_embedding: 384-dim query vector.
            document_ids: Scope filter. ``None`` searches the whole corpus; a
                single id uses ``match_document_chunks``; several ids use
                ``match_document_chunks_multi``; an empty sequence matches nothing.
            top_k: Maximum number of chunks to return.
            threshold: Exclusive minimum cosine similarity.

        Returns:
            Chunks ordered by descending ``similarity``.
        """
        ...


@dataclass(frozen=True, slots=True)
class GraphDependencies:
    """Collaborators injected into the graph and the pipeline functions.

    Injected explicitly (FastAPI lifespan -> :func:`configure_rag_engine`) instead
    of being imported from the database/backend packages, so the graph is a pure
    function of its inputs and every node is unit-testable with fakes.

    Attributes:
        retrieve_fn: Retrieval implementation. Defaults to
            :func:`retrieve_chunks` (resolved lazily at call time so tests can
            monkeypatch it).
        llm: Answer-generation provider. ``None`` in Phase 1, which makes
            ``generate_node`` return ``status="error"`` instead of crashing.
        document_lookup: Filename resolver for citations. ``None`` leaves
            ``CitationSource.document_filename`` as ``""``.
        chunk_store: Chunk persistence + vector search. Required by ingestion
            and database-backed retrieval.
        documents: ``documents`` table operations used by ingestion (status
            transitions). Also satisfies :class:`DocumentLookup`.
        settings: Optional settings override; defaults to
            :func:`rag_engine.config.get_rag_settings`.
    """

    retrieve_fn: Optional[RetrieveFn] = None
    llm: Optional[LLMProvider] = None
    document_lookup: Optional[DocumentLookup] = None
    chunk_store: Optional[ChunkStore] = None
    documents: Optional[DocumentRegistry] = None
    settings: Optional[RAGSettings] = None
    extra: Dict[str, Any] = field(default_factory=dict)

    def resolved_settings(self) -> RAGSettings:
        """Return ``settings`` or the process-wide singleton."""
        return self.settings if self.settings is not None else get_rag_settings()

    def resolved_document_lookup(self) -> Optional[DocumentLookup]:
        """Return ``document_lookup``, falling back to ``documents``."""
        if self.document_lookup is not None:
            return self.document_lookup
        return self.documents


#: Process-wide collaborators, replaced by :func:`configure_rag_engine`.
_default_dependencies: GraphDependencies = GraphDependencies()


def get_rag_dependencies() -> GraphDependencies:
    """Return the collaborators configured for this process (startup wiring)."""
    return _default_dependencies


def configure_rag_engine(
    *,
    chunk_store: Optional[ChunkStore] = None,
    documents: Optional[DocumentRegistry] = None,
    llm: Optional[LLMProvider] = None,
    document_lookup: Optional[DocumentLookup] = None,
    retrieve_fn: Optional[RetrieveFn] = None,
    settings: Optional[RAGSettings] = None,
) -> GraphDependencies:
    """Register the process-wide RAG collaborators.

    Call once from the FastAPI lifespan, *before* ``graph.get_query_graph()``
    compiles the graph (the compiled graph captures the dependencies it was built
    with; use ``graph.reset_query_graph()`` if you reconfigure afterwards).

    Args:
        chunk_store: Adapter over ``database.data_access.store_chunks`` and
            ``search_similar_chunks``.
        documents: Adapter over the ``documents`` table (also used for citation
            filenames when ``document_lookup`` is omitted).
        llm: Answer-generation provider.
        document_lookup: Optional override for filename resolution.
        retrieve_fn: Optional override for retrieval (tests).
        settings: Optional settings override.

    Returns:
        The installed :class:`GraphDependencies`.
    """
    global _default_dependencies
    _default_dependencies = GraphDependencies(
        retrieve_fn=retrieve_fn,
        llm=llm,
        document_lookup=document_lookup,
        chunk_store=chunk_store,
        documents=documents,
        settings=settings,
    )
    logger.info(
        "RAG dependencies configured (chunk_store=%s, documents=%s, llm=%s)",
        chunk_store is not None,
        documents is not None,
        llm is not None,
    )
    return _default_dependencies


def reset_rag_dependencies() -> None:
    """Restore unconfigured defaults (test helper)."""
    global _default_dependencies
    _default_dependencies = GraphDependencies()


# ---------------------------------------------------------------------------
# Ingestion layer
# ---------------------------------------------------------------------------
def extract_text(file_path: str) -> List[ExtractedPage]:
    """Extract page-level text from a PDF with PyMuPDF.

    Args:
        file_path: Path to an existing PDF on local disk. Callers (backend) are
            responsible for validating content type and size *before* calling.

    Returns:
        One :class:`~rag_engine.state.ExtractedPage` per page, in page order,
        with 1-based ``page_number``. Pages without a text layer are returned
        with ``text=""`` so that page numbering is never shifted.

    Raises:
        IngestionError: If the file is missing, not a PDF, encrypted, or yields
            no extractable text at all (scanned/image-only PDF - OCR is out of
            scope; fail loudly rather than silently ingesting nothing).

    Phase 2 notes:
        * ``fitz.open`` + ``page.get_text("text")``; close the document in a
          ``finally`` block.
        * CPU-bound: the caller must run this in a thread pool
          (``starlette.concurrency.run_in_threadpool``) - never on the event loop.
        * Do not log page text (``docs/rag`` security note).
    """
    from rag_engine.extract import extract_text as extract_pdf_text

    return extract_pdf_text(file_path)


def chunk_text(
    text: str,
    document_id: UUID,
    page_number: int,
    chunk_size: int = 512,
    overlap: int = 50,
    *,
    start_index: int = 0,
) -> List[TextChunk]:
    """Split page text into overlapping, sentence-aware chunks.

    Args:
        text: Text of a single page (output of :func:`extract_text`).
        document_id: Parent document; copied into every chunk.
        page_number: 1-based page number; copied into every chunk.
        chunk_size: Target chunk length in **characters**. Defaults to the
            contract value (512); callers should pass ``settings.chunk_size``.
        overlap: Characters of the previous chunk repeated at the start of the
            next one. Defaults to the contract value (50).
        start_index: First ``chunk_index`` to emit. Keyword-only extension to the
            contract signature: ``document_chunks.chunk_index`` is sequential
            *within the document*, so an ingestion loop over pages must pass the
            running offset. Defaults to 0, so single-page use is unaffected.

    Returns:
        Chunks in reading order. ``chunk_index`` increments by one per chunk
        starting at ``start_index``. Empty list for empty/whitespace-only text.

    Raises:
        ValueError: If ``chunk_size < 64``, ``overlap < 0``, ``overlap >=
            chunk_size``, or ``page_number < 1``.

    Chunking strategy (why characters, and why 512/50):
        * The embedding model truncates at 256 tokens. 512 characters of English
          prose is ~100-130 tokens, so a chunk always fits the model window with
          headroom, and no tokenizer dependency is needed in the ingestion path.
        * Splitting prefers sentence boundaries (``.``/``!``/``?``/newline) in the
          last 20% of the window, falling back to a word boundary, then a hard
          cut - so chunks read coherently and rarely split mid-sentence.
        * 50 characters (~10% of a chunk) of overlap preserves context that
          straddles a boundary, at the cost of ~10% redundant storage.
        * Chunks are never empty and never exceed ``chunk_size`` by more than the
          sentence-boundary tolerance (documented in Phase 2).
    """
    from rag_engine.chunk import chunk_text as chunk_page_text

    return chunk_page_text(
        text,
        document_id,
        page_number,
        chunk_size,
        overlap,
        start_index=start_index,
    )


def ingest_document(document_id: UUID, file_path: str) -> int:
    """Run the full ingestion pipeline for one uploaded PDF.

    Steps: :func:`extract_text` -> :func:`chunk_text` (per page, carrying the
    ``chunk_index`` offset) -> :func:`embed_texts` -> ``ChunkStore.store_chunks``.

    Args:
        document_id: Row id in ``documents`` (must already exist - the ingestion
            path is called after the backend stores the upload).
        file_path: Path to the stored PDF.

    Returns:
        Number of chunks written to ``document_chunks``.

    Raises:
        IngestionError: If extraction yields nothing, embeddings have the wrong
            dimension, or the store write fails.

    Collaborators (see :func:`configure_rag_engine`):
        ``ChunkStore.store_chunks`` and ``DocumentRegistry.update_status``, both
        backed by ``database.data_access``. Status transitions
        (``processing`` -> ``completed`` / ``failed``) are performed here through
        the registry port, per the workflow contract ("sets document status to
        completed/failed"); ``database.data_access.update_document_status``
        already exists for exactly this.

    Implementation notes:
        * Status transitions (``processing`` -> ``completed`` / ``failed``) are
          made through the injected document registry.
        * CPU-bound end to end; run in a thread pool / background task
          (``starlette.concurrency.run_in_threadpool``) - never on the event loop.
        * Never log chunk text or vectors - log ``document_id`` and counts only.
    """
    from rag_engine.ingest import ingest_document as run_ingestion

    return run_ingestion(document_id, file_path)


# ---------------------------------------------------------------------------
# Retrieval layer
# ---------------------------------------------------------------------------
def retrieve_chunks(
    query: str,
    document_ids: Optional[List[UUID]] = None,
    top_k: int = 10,
    threshold: float = 0.25,
) -> List[RetrievedChunk]:
    """Embed ``query`` and return the most similar stored chunks.

    Args:
        query: User question. Stripped; an empty query returns ``[]``.
        document_ids: Optional scope filter. ``None`` searches all documents.
        top_k: Maximum number of chunks to return (``match_count``).
        threshold: Minimum cosine similarity in ``[0, 1]`` (``match_threshold``).

    Returns:
        Chunks ordered by descending ``similarity``, each with keys ``id``,
        ``document_id``, ``content``, ``page_number``, ``chunk_index``,
        ``embedding_model``, ``similarity`` (identical to the
        ``match_document_chunks*`` return table). Empty list when nothing clears
        ``threshold`` - that is a normal outcome, not an error.

    Raises:
        RetrievalError: If embedding or the vector query fails.
        ValueError: If ``top_k < 1`` or ``threshold`` is outside ``[0, 1]``.

    Phase 2 implementation:
        ``embed_texts([query])[0]`` then
        ``ChunkStore.search_similar_chunks(vector, document_ids, top_k, threshold)``
        (``database.data_access.search_similar_chunks`` handles multi-document
        scope internally: ``match_document_chunks`` for one id,
        ``match_document_chunks_multi`` for several).
    """
    from rag_engine.retrieve import retrieve_chunks as retrieve_pgvector_chunks

    return retrieve_pgvector_chunks(query, document_ids, top_k, threshold)


# ---------------------------------------------------------------------------
# Prompt / response helpers (pure functions - implemented in Phase 1)
# ---------------------------------------------------------------------------
def build_prompt(question: str, context: str) -> str:
    """Render the user prompt for :meth:`LLMProvider.generate`.

    The numbered passages match the ``[n]`` citation markers the system prompt
    asks for, so the LLM's references line up with ``sources[n-1]``.

    Args:
        question: User question.
        context: Output of :func:`build_context`.

    Returns:
        A prompt string. When ``context`` is empty the model is told so, which
        keeps behaviour predictable if this is ever called on the fallback path.
    """
    context_block = context.strip() or "(no relevant passages were found)"
    return (
        f"Context passages:\n{context_block}\n\n"
        f"Question: {question.strip()}\n\n"
        "Answer using only the passages above and cite them as [n]."
    )


def build_context(
    chunks: Sequence[RetrievedChunk],
    *,
    max_chars: Optional[int] = None,
    max_sources: Optional[int] = None,
) -> str:
    """Assemble numbered context passages from retrieved chunks.

    Args:
        chunks: Chunks in the order they should be cited (already ranked).
        max_chars: Optional character budget. Passages are added until the next
            one would exceed the budget; at least one passage is always kept so a
            single oversized chunk cannot produce an empty context.
        max_sources: Optional maximum number of numbered passages.

    Returns:
        Passages joined by blank lines, each prefixed with its citation number and
        metadata (document id, page, chunk index). Empty string for no chunks.
    """
    selected = _select_context_chunks(
        chunks,
        max_chars=max_chars,
        max_sources=max_sources,
    )
    return "\n\n".join(
        _render_context_block(position, chunk)
        for position, chunk in enumerate(selected, start=1)
    )


def _unique_citable_chunks(
    chunks: Sequence[RetrievedChunk],
) -> List[RetrievedChunk]:
    """Keep the first valid occurrence of each source chunk, preserving rank."""
    unique: List[RetrievedChunk] = []
    seen: set[tuple[UUID, int, int]] = set()
    for chunk in chunks:
        document_id = _coerce_uuid(chunk.get("document_id"))
        page_number = _as_int(chunk.get("page_number"))
        chunk_index = _as_int(chunk.get("chunk_index"))
        content = (chunk.get("content") or "").strip()
        if document_id is None or page_number < 1 or chunk_index < 0 or not content:
            continue

        key = (document_id, page_number, chunk_index)
        if key in seen:
            continue
        seen.add(key)
        unique.append(
            {
                **chunk,
                "document_id": document_id,
                "page_number": page_number,
                "chunk_index": chunk_index,
                "content": content,
            }
        )
    return unique


def _render_context_block(position: int, chunk: RetrievedChunk) -> str:
    return (
        f"[{position}] document={chunk['document_id']} "
        f"page={chunk['page_number']} "
        f"chunk={chunk['chunk_index']}\n{chunk['content']}"
    )


def _select_context_chunks(
    chunks: Sequence[RetrievedChunk],
    *,
    max_chars: Optional[int] = None,
    max_sources: Optional[int] = None,
) -> List[RetrievedChunk]:
    """Select the exact deduplicated chunks that can be numbered in the prompt."""
    selected: List[RetrievedChunk] = []
    total = 0
    for chunk in _unique_citable_chunks(chunks):
        if max_sources is not None and len(selected) >= max_sources:
            break
        block = _render_context_block(len(selected) + 1, chunk)
        if max_chars is not None and selected and total + len(block) > max_chars:
            break
        selected.append(chunk)
        total += len(block) + 2
    return selected


def build_sources(
    chunks: Sequence[RetrievedChunk],
    document_lookup: Optional[DocumentLookup] = None,
) -> List[CitationSource]:
    """Convert retrieved chunks into API citations.

    Args:
        chunks: Retrieved chunks in citation order.
        document_lookup: Optional resolver for filenames. If it is ``None`` or
            raises, ``document_filename`` is ``""`` and the citation is still
            returned - losing a filename must not lose the answer.

    Returns:
        Citations with the keys required by ``CitationSource`` in the API
        contract, preserving the first occurrence of each retrieved chunk.
    """
    chunks = _unique_citable_chunks(chunks)
    filenames: Dict[UUID, str] = {}
    if document_lookup is not None:
        candidates = (_coerce_uuid(c.get("document_id")) for c in chunks)
        ids = list(dict.fromkeys(uid for uid in candidates if uid is not None))
        if ids:
            try:
                filenames = document_lookup.get_filenames(ids)
            except Exception as exc:  # noqa: BLE001 - citations degrade gracefully
                logger.warning(
                    "filename lookup failed (%s); citations omit filenames",
                    type(exc).__name__,
                )
                filenames = {}

    sources: List[CitationSource] = []
    for chunk in chunks:
        document_id = _coerce_uuid(chunk.get("document_id"))
        if document_id is None:
            continue
        sources.append(
            CitationSource(
                document_id=document_id,
                document_filename=str(filenames.get(document_id, "")),
                page_number=_as_int(chunk.get("page_number")),
                chunk_index=_as_int(chunk.get("chunk_index")),
                content=(chunk.get("content") or "").strip(),
            )
        )
    return sources


def normalize_sources(
    sources: Sequence[CitationSource],
    *,
    limit: int = 10,
) -> List[CitationSource]:
    """Deduplicate and cap citations without changing passage order.

    The source order is significant: the LLM's ``[n]`` markers refer to the
    numbered context passages, so sorting citations independently would attach
    markers to the wrong document or page.

    Args:
        sources: Citations produced by :func:`build_sources`.
        limit: Maximum number of citations to return.

    Returns:
        At most ``limit`` well-formed citations; malformed entries are dropped.
    """
    unique: List[CitationSource] = []
    seen: set[tuple[UUID, int, int]] = set()
    for source in sources:
        document_id = _coerce_uuid(source.get("document_id"))
        if document_id is None or not (source.get("content") or "").strip():
            continue
        page_number = _as_int(source.get("page_number"))
        chunk_index = _as_int(source.get("chunk_index"))
        key = (document_id, page_number, chunk_index)
        if page_number < 1 or chunk_index < 0 or key in seen:
            continue
        seen.add(key)
        unique.append(
            CitationSource(
                document_id=document_id,
                document_filename=str(source.get("document_filename") or ""),
                page_number=page_number,
                chunk_index=chunk_index,
                content=(source.get("content") or "").strip(),
            )
        )
    return unique[: max(limit, 0)]


def route_after_check_context(state: RAGState) -> str:
    """Conditional edge: choose ``"generate"`` or ``"fallback"``.

    Returns:
        ``"generate"`` only when a context string was assembled and the status is
        ``"ok"``. Any error, empty context, or unexpected status goes to
        ``"fallback"``, which always produces a user-facing answer.

    The mapping is exhaustive by construction (two possible return values, both
    registered in ``graph.py``), which is the failure mode the langgraph skill
    warns about.
    """
    if state.get("status") == STATUS_OK and (state.get("context") or "").strip():
        return "generate"
    return "fallback"


# ---------------------------------------------------------------------------
# LangGraph nodes (state shaping + routing only)
# ---------------------------------------------------------------------------
def retrieve_node(
    state: RAGState,
    deps: Optional[GraphDependencies] = None,
) -> NodeUpdate:
    """Node ``retrieve``: ``question``, ``document_ids`` -> ``retrieved_chunks``.

    Args:
        state: Running graph state.
        deps: Injected dependencies; defaults to
            :func:`get_rag_dependencies` (startup-configured production wiring).

    Returns:
        ``{"retrieved_chunks": [...], "status": "ok", "error": None}``, or an
        ``status="error"`` update if the question is empty or retrieval raised.
        Failures are captured here - not re-raised - because a graph node must
        never propagate an exception into the API layer.
    """
    resolved = deps if deps is not None else get_rag_dependencies()
    settings = resolved.resolved_settings()

    question = (state.get("question") or "").strip()
    if not question:
        return {
            "retrieved_chunks": [],
            "status": STATUS_ERROR,
            "error": "question must not be empty",
        }

    retrieve_fn = resolved.retrieve_fn or retrieve_chunks
    try:
        chunks = retrieve_fn(
            question,
            document_ids=state.get("document_ids"),
            top_k=settings.top_k,
            threshold=settings.similarity_threshold,
        )
    except Exception as exc:  # noqa: BLE001 - contract: node returns status=error
        logger.warning("retrieval failed: %s: %s", type(exc).__name__, exc)
        return {
            "retrieved_chunks": [],
            "status": STATUS_ERROR,
            "error": f"retrieval failed: {exc}",
        }

    return {
        "retrieved_chunks": list(chunks or []),
        "status": STATUS_OK,
        "error": None,
    }


def check_context_node(
    state: RAGState,
    deps: Optional[GraphDependencies] = None,
) -> NodeUpdate:
    """Node ``check_context``: ``retrieved_chunks`` -> ``status``, ``context``.

    Sufficiency rule: at least ``settings.min_context_chunks`` chunks with
    non-blank content, and a non-empty context after applying the
    ``settings.max_context_chars`` budget.

    Returns:
        ``{"context": str, "status": "ok"|"no_context"}``, or ``{}`` when an
        earlier node already failed (the failure and its ``error`` are preserved
        and routing sends it to ``fallback``).
    """
    if state.get("status") == STATUS_ERROR:
        return {}

    resolved = deps if deps is not None else get_rag_dependencies()
    settings = resolved.resolved_settings()

    chunks = [
        chunk
        for chunk in (state.get("retrieved_chunks") or [])
        if (chunk.get("content") or "").strip()
    ]
    if len(chunks) < settings.min_context_chunks:
        return {"context": "", "status": STATUS_NO_CONTEXT}

    context_chunks = _select_context_chunks(
        chunks,
        max_chars=settings.max_context_chars,
        max_sources=settings.max_sources,
    )
    context = build_context(context_chunks)
    if not context.strip():
        return {"context": "", "status": STATUS_NO_CONTEXT}
    return {"context": context, "status": STATUS_OK}


def generate_node(
    state: RAGState,
    deps: Optional[GraphDependencies] = None,
) -> NodeUpdate:
    """Node ``generate``: ``question``, ``context`` -> ``answer``, ``sources``.

    Sources are derived from the same chunks that produced the context, so every
    ``[n]`` marker in the prompt has a matching citation.

    Returns:
        ``{"answer": str, "sources": [...], "status": "ok", "error": None}``, or an
        ``status="error"`` update when no LLM provider is configured (Phase 1) or
        the provider raises.
    """
    if state.get("status") == STATUS_ERROR:
        return {}

    resolved = deps if deps is not None else get_rag_dependencies()
    settings = resolved.resolved_settings()
    chunks = _select_context_chunks(
        state.get("retrieved_chunks") or [],
        max_chars=settings.max_context_chars,
        max_sources=settings.max_sources,
    )
    sources = build_sources(chunks, resolved.resolved_document_lookup())

    llm = resolved.llm
    if llm is None:
        return {
            "answer": "",
            "sources": sources,
            "status": STATUS_ERROR,
            "error": "LLM provider is not configured (wired at startup in Phase 2)",
        }

    prompt = build_prompt(state.get("question") or "", state.get("context") or "")
    try:
        answer = llm.generate(prompt, system_prompt=SYSTEM_PROMPT)
    except Exception as exc:  # noqa: BLE001 - contract: node returns status=error
        logger.warning("generation failed: %s: %s", type(exc).__name__, exc)
        return {
            "answer": "",
            "sources": sources,
            "status": STATUS_ERROR,
            "error": f"generation failed: {exc}",
        }

    return {
        "answer": (answer or "").strip(),
        "sources": sources,
        "status": STATUS_OK,
        "error": None,
    }


def fallback_node(
    state: RAGState,
    deps: Optional[GraphDependencies] = None,
) -> NodeUpdate:
    """Node ``fallback``: ``question`` -> ``answer``, ``status``.

    Answers without the LLM. The distinction matters for observability and for
    the API: ``no_context`` is a legitimate "not in the documents" result, while
    ``error`` means the pipeline broke.

    Returns:
        ``{"answer": str, "sources": [], "status": "no_context"|"error"}``.
    """
    if state.get("status") == STATUS_ERROR:
        return {
            "answer": ERROR_ANSWER,
            "sources": [],
            "status": STATUS_ERROR,
        }
    return {
        "answer": FALLBACK_ANSWER,
        "sources": [],
        "status": STATUS_NO_CONTEXT,
    }


def format_response_node(
    state: RAGState,
    deps: Optional[GraphDependencies] = None,
) -> NodeUpdate:
    """Node ``format_response``: final normalisation before returning to the API.

    Guarantees the shape required by ``ChatAskResponse``:
        * ``status`` is one of ``"ok" | "no_context" | "error"`` (unknown values
          become ``"error"`` so a bad state can never leak a new enum value),
        * ``answer`` is a non-empty string,
        * ``sources`` is a deduplicated list capped at ``settings.max_sources``.

    Returns:
        ``{"answer": str, "sources": [...], "status": str, "error": str|None}``.
    """
    resolved = deps if deps is not None else get_rag_dependencies()
    settings = resolved.resolved_settings()

    status = state.get("status")
    if status not in (STATUS_OK, STATUS_NO_CONTEXT, STATUS_ERROR):
        logger.warning("unexpected graph status %r; coercing to error", status)
        status = STATUS_ERROR

    answer = (state.get("answer") or "").strip()
    if not answer:
        answer = ERROR_ANSWER if status == STATUS_ERROR else FALLBACK_ANSWER

    sources = normalize_sources(state.get("sources") or [], limit=settings.max_sources)
    return {
        "answer": answer,
        "sources": sources,
        "status": status,
        "error": state.get("error"),
    }


# ---------------------------------------------------------------------------
# Small internal helpers
# ---------------------------------------------------------------------------
def _coerce_uuid(value: Any) -> Optional[UUID]:
    """Return ``value`` as a :class:`uuid.UUID`, or ``None`` if that is impossible.

    Needed because chunk payloads can arrive from JSON/psycopg with string ids;
    a bad id drops one citation instead of failing the whole response.
    """
    if value is None:
        return None
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError, TypeError):
        return None


def _as_int(value: Any, default: int = 0) -> int:
    """Best-effort integer coercion for page/chunk numbers."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default
