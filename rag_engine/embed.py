"""Embedding layer (Phase 2: lazy-loaded cached model).

Model: ``sentence-transformers/all-MiniLM-L6-v2``.
Output dimension: 384 (matches ``document_chunks.embedding VECTOR(384)``).
"""

from __future__ import annotations

import math
import os
from functools import lru_cache
from typing import Any, List, Optional, Sequence

# ---------------------------------------------------------------------------
# Constants — kept in sync with the database contract and rag_engine.config
# ---------------------------------------------------------------------------
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSION = 384

#: Whether vectors are L2-normalised before storage. ``True`` makes cosine
#: similarity (``<=>`` in pgvector) equivalent to a dot product and keeps
#: similarity scores inside ``[0, 1]`` for the ``threshold`` parameter.
NORMALIZE_EMBEDDINGS = True

#: Maximum input length of the underlying transformer, in tokens. Chunks larger
#: than this are silently truncated by the tokenizer, which is why chunking is
#: budgeted in characters (512 chars ~ 100-130 tokens).
EMBEDDING_MAX_TOKENS = 256


# ---------------------------------------------------------------------------
# EmbeddingError
# ---------------------------------------------------------------------------
class EmbeddingError(RuntimeError):
    """Raised when the embedding model is unavailable or returns bad vectors."""


# ---------------------------------------------------------------------------
# Model loading (cached per process)
# ---------------------------------------------------------------------------

try:  # pragma: no cover - exercised when sentence-transformers is installed
    from sentence_transformers import SentenceTransformer
    SENTENCE_TRANSFORMERS_AVAILABLE = True
except ImportError:  # pragma: no cover - Phase 1 environment
    SENTENCE_TRANSFORMERS_AVAILABLE = False


@lru_cache(maxsize=1)
def _load_model(model_name: str = EMBEDDING_MODEL) -> Any:
    """Load and cache the Sentence-Transformers model.

    Returns a ``SentenceTransformer`` instance that is safe to call repeatedly.
    """
    if not SENTENCE_TRANSFORMERS_AVAILABLE:
        raise EmbeddingModelLoadError(
            "sentence-transformers is not installed. "
            "Install with: pip install sentence-transformers"
        )
    try:
        model = SentenceTransformer(model_name)
        return model
    except Exception as exc:  # noqa: BLE001
        raise EmbeddingModelLoadError(
            f"Failed to load model '{model_name}': {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def get_embedding_dimension() -> int:
    """Return the embedding dimension required by the vector store (384)."""
    return EMBEDDING_DIMENSION


def embed_texts(texts: Sequence[str]) -> List[List[float]]:
    """Embed ``texts`` into 384-dimensional vectors using the cached model.

    Args:
        texts: Texts to embed. An empty sequence returns ``[]`` (no model load).

    Returns:
        One ``List[float]`` per input text, each of length
        :data:`EMBEDDING_DIMENSION`, in the same order as ``texts``.

    Raises:
        EmbeddingError: If the model is unavailable, or if the produced vectors
            do not have :data:`EMBEDDING_DIMENSION` elements.
        ValueError: If ``texts`` contains a non-string entry.

    Contract:
        * Deterministic: identical input yields identical output.
        * Batching: embed in batches (32-64) internally for throughput.
        * Empty/whitespace strings are still embedded (the model returns a valid
          vector); callers should filter them out earlier.
    """
    if not SENTENCE_TRANSFORMERS_AVAILABLE:
        raise EmbeddingError(
            "sentence-transformers is not installed. "
            "Install with: pip install sentence-transformers"
        )

    if not texts:
        return []

    # Validate that all entries are strings
    for i, text in enumerate(texts):
        if not isinstance(text, str):
            raise ValueError(
                f"texts[{i}] is not a string; embed_texts requires a Sequence[str]"
            )

    model = _load_model()  # cached

    # Batch embedding for throughput (32-64)
    batch_size = 32
    vectors: List[List[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        try:
            batch_vectors = model.encode(batch).tolist()
        except Exception as exc:  # noqa: BLE001
            raise EmbeddingError(
                f"Embedding failed for batch starting at index {i}: {exc}"
            ) from exc
        # Ensure each vector has exactly EMBEDDING_DIMENSION elements
        for vec in batch_vectors:
            if len(vec) != EMBEDDING_DIMENSION:
                raise EmbeddingError(
                    f"Embedding dimension mismatch: got {len(vec)}, "
                    f"expected {EMBEDDING_DIMENSION}"
                )
        vectors.extend(batch_vectors)

    return vectors


def validate_embeddings(
    vectors: Sequence[Sequence[float]],
    expected_count: Optional[int] = None,
) -> None:
    """Assert that ``vectors`` are usable by the vector store.

    Cheap, dependency-free guard used by the ingestion path and by tests before
    anything is written to ``document_chunks``.

    Args:
        vectors: Vectors produced by :func:`embed_texts`.
        expected_count: If given, the number of vectors that must be present.

    Raises:
        EmbeddingError: If the count or any dimension is wrong, or if a value is
            NaN/infinite.
    """
    if expected_count is not None and len(vectors) != expected_count:
        raise EmbeddingError(
            f"expected {expected_count} embeddings, got {len(vectors)}"
        )
    for index, vector in enumerate(vectors):
        if len(vector) != EMBEDDING_DIMENSION:
            raise EmbeddingError(
                f"embedding {index} has dimension {len(vector)}, "
                f"expected {EMBEDDING_DIMENSION} "
                f"(must match document_chunks.embedding VECTOR({EMBEDDING_DIMENSION}))"
            )
        for value in vector:
            if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise EmbeddingError(
                    f"embedding {index} contains a non-finite or non-numeric value"
                )
