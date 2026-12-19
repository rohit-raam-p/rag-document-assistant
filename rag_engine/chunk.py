"""Sentence-aware character chunking.

Authoritative contract: docs/rag/RAG_WORKFLOW_CONTRACT.md.

Phase 2: implement chunk_text() with sentence-boundary awareness, document-wide
chunk indices, and configurable size/overlap.
"""

from __future__ import annotations

import re
from typing import List
from uuid import UUID

from rag_engine.state import TextChunk


def _split_by_sentence_boundary(
    text: str,
    max_chars: int,
    overlap: int = 0,
) -> List[str]:
    """Split *text* near sentence boundaries and repeat the configured overlap.

    Strategy (last 20 % of the window):
        1. Look for ``. ! ?`` or newline within the final ``max_chars // 5``.
        2. If found, split there.
        3. Else fall back to the last word boundary (space).
        4. If still nothing, hard cut at ``max_chars``.
    """
    if not text.strip():
        return []
    if len(text) <= max_chars:
        return [text]

    # Prefer sentence boundaries in the last fifth of the window
    fifth = max(1, max_chars // 5)

    # Search only within the chunk window so each recursive split makes progress.
    window = text[:max_chars]
    region = window[-fifth:]
    # Look for sentence-terminating punctuation or newline
    m = re.search(r"[.!?]\s*|\n", region)
    if m:
        # Split at the punctuation; include the punctuation mark
        split_pos = len(window) - fifth + m.end()
        next_start = max(1, split_pos - overlap) if overlap else split_pos
        return [text[:split_pos]] + _split_by_sentence_boundary(
            text[next_start:], max_chars, overlap
        )

    # No sentence boundary found in the fifth; fall back to last word boundary
    last_space = window.rfind(" ")
    if last_space > max_chars * 0.8:  # only if space is reasonably near the end
        next_start = max(1, last_space - overlap) if overlap else last_space + 1
        return [text[:last_space]] + _split_by_sentence_boundary(
            text[next_start:], max_chars, overlap
        )

    # Hard cut at max_chars
    next_start = max(1, max_chars - overlap) if overlap else max_chars
    return [window] + _split_by_sentence_boundary(text[next_start:], max_chars, overlap)


def chunk_text(
    text: str,
    document_id: UUID | str,
    page_number: int,
    chunk_size: int = 512,
    overlap: int = 50,
    *,
    start_index: int = 0,
) -> list[TextChunk]:
    """Split page text into overlapping, sentence-aware chunks.

    Args:
        text: Text of a single page (output of ``extract_text``).
        document_id: Parent document UUID (copied into every chunk).
        page_number: 1-based page number (coated into every chunk).
        chunk_size: Target chunk length in **characters**. Defaults to 512.
        overlap: Characters of the previous chunk repeated at the start of the
            next one. Defaults to 50.
        start_index: First ``chunk_index`` to emit. Keyword-only extension to the
            contract signature: ``document_chunks.chunk_index`` is sequential
            *within the document*, so an ingestion loop over pages must pass the
            running offset. Defaults to 0, so single-page use is unaffected.

    Returns:
        Chunks in reading order. ``chunk_index`` increments by one per chunk
        starting at ``start_index``. Empty list for empty/whitespace-only text.

    Raises:
        ValueError: If ``chunk_size < 64``, ``overlap < 0``, ``overlap`` is
            greater than half ``chunk_size``, or ``page_number < 1``.

    Chunking strategy (character budget, not tokens):
        * 512 characters of English prose is roughly 100–130 tokens, comfortably
          under the ``all-MiniLM-L6-v2`` 256‑token window; no tokenizer dependency
          needed in the ingestion path.
        * Splitting prefers sentence boundaries (``. ! ? / newline) in the last
          20 % of the window, falling back to a word boundary, then a hard cut —
          so chunks read coherently and rarely split mid‑sentence.
        * The configured overlap preserves context that straddles a boundary.
        * Chunks are never empty and never exceed ``chunk_size`` by more than the
          sentence-boundary tolerance (documented in Phase 2).
    """
    # --- Validate arguments --------------------------------------------------
    if chunk_size < 64:
        raise ValueError("chunk_size must be >= 64 characters")
    if overlap < 0:
        raise ValueError("overlap must be >= 0")
    if overlap > chunk_size // 2:
        raise ValueError(
            f"overlap ({overlap}) must not exceed half of chunk_size ({chunk_size})"
        )
    if page_number < 1:
        raise ValueError("page_number must be >= 1")

    # --- Degenerate cases --------------------------------------------------
    if not text or not text.strip():
        return []

    # --- Chunk via recursive sentence-boundary splits ----------------------
    chunks_list: list[list[str]] = _split_by_sentence_boundary(
        text, chunk_size, overlap
    )

    # Flatten the recursive result and filter out any empty strings
    flat_chunks: list[str] = []
    for piece in chunks_list:
        if piece and piece.strip():
            flat_chunks.append(piece)

    if not flat_chunks:
        return []

    # --- Assign document-wide chunk indices ---------------------------------
    # Assign sequential document-wide chunk indices in reading order.
    result: list[TextChunk] = []
    for idx, chunk_text in enumerate(flat_chunks, start=start_index):
        result.append(
            {
                "document_id": document_id,
                "content": chunk_text,
                "page_number": page_number,
                "chunk_index": idx,
            }
        )

    return result
