"""Configuration for the RAG engine.

Why a stdlib dataclass instead of ``pydantic-settings``
-------------------------------------------------------
The backend owns request/response schemas and reads secrets through
``pydantic-settings`` (see ``AGENTS.md``). ``rag_engine`` is different: it holds
*no secrets* - only numeric tuning knobs and a model identifier - and it must be
importable in contexts that do not ship the backend dependency set (a standalone
ingestion worker, a QA test process, a notebook). Keeping this module
dependency-free means ``import rag_engine`` can never fail because of a missing
third-party package.

The public surface is deliberately the same shape a ``BaseSettings`` class
exposes (``RAGSettings`` + ``get_rag_settings()``), so the backend can swap in
``pydantic-settings`` later without touching call sites. All values are read
from ``RAG_*`` environment variables, so the backend's ``.env`` works unchanged.
"""

from __future__ import annotations

import os
from dataclasses import asdict, dataclass, field, fields
from functools import lru_cache
from typing import Any, Dict, Mapping, Optional

from rag_engine.embed import EMBEDDING_MODEL

#: Environment variable prefix (e.g. ``RAG_CHUNK_SIZE=512``).
ENV_PREFIX = "RAG_"

# ---------------------------------------------------------------------------
# Defaults - single place to change tuning for the whole project.
# ---------------------------------------------------------------------------
DEFAULT_CHUNK_SIZE = 512  # characters, see interfaces.chunk_text
DEFAULT_CHUNK_OVERLAP = 50  # characters carried over between chunks
DEFAULT_TOP_K = 10  # matches match_document_chunks(match_count)
DEFAULT_SIMILARITY_THRESHOLD = 0.25  # retains measured relevant lab-document matches
DEFAULT_MIN_CONTEXT_CHUNKS = 1  # below this -> status "no_context"
DEFAULT_MAX_CONTEXT_CHARS = 6000  # prompt budget for the assembled context
DEFAULT_MAX_SOURCES = 10  # citation cap returned to the API


class RAGConfigError(ValueError):
    """Raised when a RAG setting is present but invalid."""


@dataclass(frozen=True, slots=True)
class RAGSettings:
    """Immutable RAG tuning configuration.

    Attributes:
        chunk_size: Target chunk length in **characters** (not tokens). 512 chars
            is roughly 100-130 tokens for English prose, comfortably below the
            256-token limit of ``all-MiniLM-L6-v2``.
        chunk_overlap: Characters of overlap between neighbouring chunks. Must
            not exceed half of ``chunk_size`` to guarantee splitter progress.
        top_k: Maximum number of chunks returned by retrieval. Mirrors the
            ``match_count`` default of ``match_document_chunks``.
        similarity_threshold: Minimum cosine similarity (0-1) for a chunk to be
            considered relevant. Mirrors ``match_threshold``.
        min_context_chunks: Minimum usable chunks required before the graph is
            allowed to call the LLM; below this the ``fallback`` node answers.
        max_context_chars: Hard budget for the assembled context string so a
            large ``top_k`` cannot blow up the prompt.
        max_sources: Maximum number of citations returned to the API.
        embedding_model: Sentence-Transformers model identifier.
        llm_model: Optional model identifier for the answer-generation LLM. No
            credentials are stored here - the adapter resolves those from its own
            environment (see ``AGENTS.md``: no hardcoded secrets).
        llm_temperature: Sampling temperature for answer generation.
    """

    chunk_size: int = DEFAULT_CHUNK_SIZE
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP
    top_k: int = DEFAULT_TOP_K
    similarity_threshold: float = DEFAULT_SIMILARITY_THRESHOLD
    min_context_chunks: int = DEFAULT_MIN_CONTEXT_CHUNKS
    max_context_chars: int = DEFAULT_MAX_CONTEXT_CHARS
    max_sources: int = DEFAULT_MAX_SOURCES
    embedding_model: str = EMBEDDING_MODEL
    llm_model: Optional[str] = None
    llm_temperature: float = 0.0
    #: Extra knobs added by future phases; ignored by the current pipeline.
    extra: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.chunk_size < 64:
            raise RAGConfigError("chunk_size must be >= 64 characters")
        if self.chunk_overlap < 0:
            raise RAGConfigError("chunk_overlap must be >= 0")
        if self.chunk_overlap > self.chunk_size // 2:
            raise RAGConfigError(
                f"chunk_overlap ({self.chunk_overlap}) must not exceed half of "
                f"chunk_size ({self.chunk_size})"
            )
        if not 1 <= self.top_k <= 50:
            raise RAGConfigError("top_k must be between 1 and 50")
        if not 0.0 <= self.similarity_threshold <= 1.0:
            raise RAGConfigError("similarity_threshold must be between 0.0 and 1.0")
        if self.min_context_chunks < 1:
            raise RAGConfigError("min_context_chunks must be >= 1")
        if self.max_context_chars < 500:
            raise RAGConfigError("max_context_chars must be >= 500")
        if not 1 <= self.max_sources <= 50:
            raise RAGConfigError("max_sources must be between 1 and 50")
        if not 0.0 <= self.llm_temperature <= 2.0:
            raise RAGConfigError("llm_temperature must be between 0.0 and 2.0")

    # -- construction helpers ------------------------------------------------
    @classmethod
    def from_env(cls, environ: Optional[Mapping[str, str]] = None) -> "RAGSettings":
        """Build settings from ``RAG_*`` environment variables.

        Unknown ``RAG_*`` variables are collected into :attr:`extra` instead of
        raising, so the backend can share one ``.env`` across components.

        Args:
            environ: Mapping to read from; defaults to ``os.environ``.

        Returns:
            A validated :class:`RAGSettings` instance.

        Raises:
            RAGConfigError: If a variable cannot be coerced to its declared type
                or fails validation.
        """
        source = os.environ if environ is None else environ
        values: Dict[str, Any] = {}
        extras: Dict[str, str] = {}
        known = {f.name for f in fields(cls)} - {"extra"}

        for key, raw in source.items():
            if not key.startswith(ENV_PREFIX) or not raw:
                continue
            name = key[len(ENV_PREFIX) :].lower()
            if name not in known:
                extras[name] = raw
                continue
            values[name] = _coerce(name, raw)

        if extras:
            values["extra"] = extras
        return cls(**values)

    def to_dict(self) -> Dict[str, Any]:
        """Return a JSON-serialisable copy (safe for logs - no secrets)."""
        data = asdict(self)
        data["extra"] = dict(self.extra)
        return data


def _coerce(name: str, raw: str) -> Any:
    """Coerce a raw environment string to the annotation used by ``RAGSettings``."""
    annotations = {f.name: f.type for f in fields(RAGSettings)}
    annotation = str(annotations.get(name, "str"))

    if "int" in annotation and "float" not in annotation:
        try:
            return int(raw)
        except ValueError as exc:
            raise RAGConfigError(
                f"{ENV_PREFIX}{name.upper()} must be an integer"
            ) from exc
    if "float" in annotation:
        try:
            return float(raw)
        except ValueError as exc:
            raise RAGConfigError(
                f"{ENV_PREFIX}{name.upper()} must be a number"
            ) from exc
    return raw


@lru_cache(maxsize=1)
def get_rag_settings() -> RAGSettings:
    """Return the process-wide settings singleton.

    Cached because nodes read it on every request and ``os.environ`` parsing is
    not free. Tests that mutate the environment should call
    :func:`reset_rag_settings` first.
    """
    return RAGSettings.from_env()


def reset_rag_settings() -> None:
    """Clear the cached settings (test helper; also useful after env changes)."""
    get_rag_settings.cache_clear()
