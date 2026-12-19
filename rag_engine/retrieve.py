"""Semantic retrieval over document chunks.

Authoritative contract: docs/rag/RAG_WORKFLOW_CONTRACT.md.
Phase 2: implement retrieve_chunks() with query embedding, multi-document scope,
and proper error handling delegating to the ChunkStore SQL functions.
"""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from typing import Any, List, Optional, Sequence

from rag_engine.embed import EmbeddingError, embed_texts

_CANDIDATE_MULTIPLIER = 10
_MIN_CANDIDATE_COUNT = 100
_CANDIDATE_THRESHOLD_MARGIN = 0.10
_MIN_LEXICAL_COVERAGE = 0.50
_QUERY_STOPWORDS = frozenset(
    {
        "a",
        "all",
        "an",
        "and",
        "are",
        "as",
        "across",
        "be",
        "by",
        "does",
        "do",
        "documents",
        "documented",
        "each",
        "for",
        "from",
        "give",
        "how",
        "in",
        "is",
        "it",
        "me",
        "of",
        "on",
        "or",
        "source",
        "the",
        "their",
        "this",
        "to",
        "what",
        "which",
        "who",
        "with",
    }
)


class RetrievalError(RuntimeError):
    """Raised when retrieval (embedding + vector search) fails."""


def _normalize_query(query: str) -> str:
    """Strip and normalize the query string."""
    return query.strip()


def _query_terms(text: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", text).casefold()
    return {
        term
        for term in re.findall(r"[^\W_]+", normalized, flags=re.UNICODE)
        if term not in _QUERY_STOPWORDS
    }


def _lexical_coverage(
    candidate_terms: Sequence[set[str]],
    query_terms: set[str],
) -> list[float]:
    """Return IDF-weighted query-term coverage for each candidate chunk."""
    if not query_terms:
        return [0.0] * len(candidate_terms)

    document_frequency = Counter(term for terms in candidate_terms for term in terms)
    weights = {
        term: math.log((len(candidate_terms) + 1) / (document_frequency[term] + 1))
        + 1.0
        for term in query_terms
    }
    total_weight = sum(weights.values())
    return [
        sum(weight for term, weight in weights.items() if term in terms) / total_weight
        for terms in candidate_terms
    ]


def retrieve_chunks(
    query: str,
    document_ids: Optional[Sequence[str]] = None,
    top_k: int = 10,
    threshold: float = 0.25,
) -> list[dict]:
    """Retrieve the most similar chunks to a natural-language query.

    Args:
        query: User question or search string.
        document_ids: Optional scope. ``None`` → whole corpus; single UUID string →
            one-document search; sequence of UUIDs → multi-document search.
        top_k: Maximum number of chunks to return. Must be >= 1.
        threshold: Minimum cosine similarity (strict >) for semantic matches.
            A candidate just below it can be retained only when it also passes
            the lower candidate floor and has strong IDF-weighted term coverage.
            Must be in [0, 1].

    Returns:
        Up to ``top_k`` dicts ordered by combined vector and lexical relevance.
        Each dict retains its raw cosine ``similarity`` and has:
            ``id``, ``document_id``, ``content``, ``page_number``,
            ``chunk_index``, ``embedding_model``, ``similarity``.

    Raises:
        ValueError: If ``top_k < 1`` or ``threshold`` outside [0, 1].
        RetrievalError: If embedding or vector query fails.
    """
    # --- Validate arguments --------------------------------------------------
    if top_k < 1:
        raise ValueError(f"top_k must be >= 1, got {top_k}")
    if not (0 <= threshold <= 1):
        raise ValueError(f"threshold must be in [0, 1], got {threshold}")

    # --- Empty / degenerate queries ----------------------------------------
    normalized = _normalize_query(query)
    if not normalized:
        return []

    # --- Embed the query ---------------------------------------------------
    try:
        query_vector = embed_texts([normalized])[0]
    except Exception as exc:  # noqa: BLE001
        raise RetrievalError(f"Failed to embed query: {exc}") from exc

    # --- Delegate to the ChunkStore vector search --------------------------
    try:
        from database.data_access import search_similar_chunks

        terms = _query_terms(normalized)
        if not terms:
            return search_similar_chunks(
                query_embedding=query_vector,
                document_ids=document_ids,
                top_k=top_k,
                threshold=threshold,
            )

        candidate_threshold = max(0.0, threshold - _CANDIDATE_THRESHOLD_MARGIN)
        candidate_count = max(top_k * _CANDIDATE_MULTIPLIER, _MIN_CANDIDATE_COUNT)
        candidates = search_similar_chunks(
            query_embedding=query_vector,
            document_ids=document_ids,
            top_k=candidate_count,
            threshold=candidate_threshold,
        )

        candidate_terms = [
            _query_terms(str(candidate.get("content") or ""))
            for candidate in candidates
        ]
        coverages = _lexical_coverage(candidate_terms, terms)
        ranked = []
        for index, (candidate, coverage) in enumerate(zip(candidates, coverages)):
            similarity = float(candidate["similarity"])
            if similarity <= threshold and coverage < _MIN_LEXICAL_COVERAGE:
                continue
            ranked.append(
                (
                    similarity + coverage,
                    similarity,
                    -index,
                    candidate,
                )
            )
        ranked.sort(reverse=True, key=lambda item: item[:3])
        return [item[3] for item in ranked[:top_k]]
    except Exception as exc:  # noqa: BLE001
        raise RetrievalError(f"Vector search failed: {exc}") from exc
