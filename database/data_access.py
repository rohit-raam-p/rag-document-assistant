"""Persistence / data-access interface for the document assistant.

This module provides the *interface* the `backend` and `rag_engine` layers code
against. Its SQL statements are parameterized, and the driver adapter uses
``psycopg`` for PostgreSQL access.

Contract
--------
Authoritative schema: ``docs/database/SCHEMA_CONTRACT.md``

    documents(
        id UUID PK, filename TEXT, file_path TEXT, status TEXT,
        created_at TIMESTAMPTZ, updated_at TIMESTAMPTZ
    )
    document_chunks(
        id UUID PK, document_id UUID FK->documents.id ON DELETE CASCADE,
        content TEXT, page_number INTEGER, chunk_index INTEGER,
        embedding VECTOR(384), embedding_model TEXT, created_at TIMESTAMPTZ
    )

``status`` is one of ``uploaded`` | ``processing`` | ``completed`` | ``failed``.

Rules honoured here
-------------------
* Parameterized queries only -- every user-supplied value is bound as a
  placeholder (``%s``). No SQL string interpolation anywhere in this module.
* No credentials in source. The connection URL is injected from validated
  backend settings (with a process-environment fallback) and never logged.
* The embedding dimension is validated against ``EMBEDDING_DIMENSION`` (384)
  before anything is sent to PostgreSQL, so a model mismatch fails fast and
  locally instead of as an opaque ``expected 384 dimensions`` DB error.
"""

from __future__ import annotations

import os
from typing import Any, Final, Iterable, Mapping, Sequence
from uuid import UUID

try:
    import psycopg
    from psycopg.rows import dict_row

    HASpsycopg = True
except ImportError:
    HASpsycopg = False

__all__ = [
    "EMBEDDING_DIMENSION",
    "EMBEDDING_MODEL_ID",
    "VALID_STATUSES",
    "DatabaseNotConfiguredError",
    "configure_database_url",
    "store_document",
    "store_chunks",
    "update_document_status",
    "search_similar_chunks",
    "get_document",
    "list_documents",
    "delete_document",
]

# --------------------------------------------------------------------------- #
# Contract constants (shared with rag-engineer + backend)
# --------------------------------------------------------------------------- #

#: Dimension of ``document_chunks.embedding`` (VECTOR(384)).
#: Must equal the output size of sentence-transformers/all-MiniLM-L6-v2.
EMBEDDING_DIMENSION: Final[int] = 384

#: Default value for ``document_chunks.embedding_model``.
EMBEDDING_MODEL_ID: Final[str] = "all-MiniLM-L6-v2"

#: Allowed values for ``documents.status`` (mirrors the CHECK constraint).
VALID_STATUSES: Final[frozenset[str]] = frozenset(
    {"uploaded", "processing", "completed", "failed"}
)

DEFAULT_TOP_K: Final[int] = 10
DEFAULT_THRESHOLD: Final[float] = 0.25
# The existing IVFFlat index is defined with lists=100. Probe all lists so the
# subsequent document_id filter does not discard the approximate candidate set.
IVFFLAT_PROBES: Final[int] = 100

#: Environment variable holding the PostgreSQL/Supabase connection string.
#: Never hardcode this value; it is intentionally absent from the source tree.
DATABASE_URL_ENV_VAR: Final[str] = "DATABASE_URL"
_configured_database_url: str | None = None


class DatabaseNotConfiguredError(RuntimeError):
    """Raised when the persistence driver or connection has not been wired yet."""


# --------------------------------------------------------------------------- #
# SQL statements -- parameterized, module-level constants
# --------------------------------------------------------------------------- #

_SQL_INSERT_DOCUMENT: Final[
    str
] = """
INSERT INTO public.documents (id, filename, file_path, status)
VALUES (%s, %s, %s, %s)
ON CONFLICT (id) DO UPDATE
    SET filename  = EXCLUDED.filename,
        file_path = EXCLUDED.file_path,
        status    = EXCLUDED.status
RETURNING id;
"""

_SQL_UPSERT_CHUNK: Final[
    str
] = """
INSERT INTO public.document_chunks
    (document_id, content, page_number, chunk_index, embedding, embedding_model)
VALUES (%s, %s, %s, %s, %s::vector, %s)
RETURNING id;
"""

_SQL_UPDATE_STATUS: Final[
    str
] = """
UPDATE public.documents
   SET status = %s
 WHERE id = %s
RETURNING id;
"""

# Single-document scope (or whole corpus when p_document_id is NULL).
_SQL_MATCH_ONE: Final[
    str
] = """
SELECT id, document_id, content, page_number, chunk_index,
       embedding_model, similarity
  FROM public.match_document_chunks(
       %s::vector, %s, %s, %s
  );
"""

# Multi-document scope (UUID[]); added because the API accepts document_ids.
_SQL_MATCH_MANY: Final[
    str
] = """
SELECT id, document_id, content, page_number, chunk_index,
       embedding_model, similarity
  FROM public.match_document_chunks_multi(
       %s::vector, %s::uuid[], %s, %s
  );
"""

_SQL_GET_DOCUMENT: Final[
    str
] = """
SELECT id, filename, file_path, status, created_at, updated_at
  FROM public.documents
 WHERE id = %s;
"""

_SQL_LIST_DOCUMENTS: Final[
    str
] = """
SELECT id, filename, file_path, status, created_at, updated_at
  FROM public.documents
 ORDER BY created_at DESC, id;
"""

_SQL_DELETE_DOCUMENT: Final[
    str
] = """
DELETE FROM public.documents
 WHERE id = %s
RETURNING id;
"""

#: Column order of every ``documents`` row selected above.
_DOCUMENT_COLUMNS: Final[tuple[str, ...]] = (
    "id",
    "filename",
    "file_path",
    "status",
    "created_at",
    "updated_at",
)

#: Column order returned by the ``match_document_chunks*`` functions.
_CHUNK_COLUMNS: Final[tuple[str, ...]] = (
    "id",
    "document_id",
    "content",
    "page_number",
    "chunk_index",
    "embedding_model",
    "similarity",
)


# --------------------------------------------------------------------------- #
# Driver adapter
# --------------------------------------------------------------------------- #


def configure_database_url(database_url: str | None) -> None:
    """Set the connection URL supplied by validated backend settings.

    Passing ``None`` clears the explicit configuration and restores the
    process-environment fallback. The URL is held only in memory and is never
    logged.
    """
    global _configured_database_url
    if database_url is None:
        _configured_database_url = None
        return
    value = database_url.strip()
    if not value:
        raise ValueError("database_url must not be empty")
    _configured_database_url = value


def get_database_url() -> str:
    """Return the configured connection string or its environment fallback.

    Raises:
        DatabaseNotConfiguredError: if ``DATABASE_URL`` is unset or empty.

    The value is never logged or echoed.
    """
    dsn = _configured_database_url or os.environ.get(DATABASE_URL_ENV_VAR, "").strip()
    if not dsn:
        raise DatabaseNotConfiguredError(
            f"{DATABASE_URL_ENV_VAR} is not set; configure the database "
            "connection in the environment (never in source)."
        )
    return dsn


def _get_conn():
    """Return a psycopg connection using the configured database URL."""
    dsn = get_database_url()
    if not HASpsycopg:
        raise DatabaseNotConfiguredError(
            "psycopg is not installed. Install with: pip install psycopg[binary]."
        )
    return psycopg.connect(dsn, row_factory=dict_row)


def _fetch_all(
    sql: str,
    params: Sequence[Any],
    *,
    ivfflat_probes: int | None = None,
) -> list[dict[str, Any]]:
    """Execute a SELECT and return rows as mappings keyed by column name."""
    if not HASpsycopg:
        raise DatabaseNotConfiguredError(
            "psycopg is not installed. Install with: pip install psycopg[binary]."
        )
    with _get_conn() as conn:
        with conn.cursor() as cur:
            if ivfflat_probes is not None:
                cur.execute(
                    "SELECT set_config('ivfflat.probes', %s, true)",
                    (str(ivfflat_probes),),
                )
            cur.execute(sql, params)
            return cur.fetchall()


def _execute(sql: str, params: Sequence[Any]) -> int:
    """Execute a statement and return the number of affected rows."""
    if not HASpsycopg:
        raise DatabaseNotConfiguredError(
            "psycopg is not installed. Install with: pip install psycopg[binary]."
        )
    with _get_conn() as conn:
        with conn.cursor() as cur:
            result = cur.execute(sql, params)
            return result.rowcount


# --------------------------------------------------------------------------- #
# Validation helpers
# --------------------------------------------------------------------------- #


def _as_uuid(value: UUID | str) -> UUID:
    """Coerce to ``UUID``; raise ``ValueError`` for malformed input."""
    if isinstance(value, UUID):
        return value
    try:
        return UUID(str(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"Invalid UUID: {value!r}") from exc


def _as_uuid_list(values: Iterable[UUID | str]) -> list[UUID]:
    return [_as_uuid(value) for value in values]


def _validate_status(status: str) -> str:
    if status not in VALID_STATUSES:
        raise ValueError(
            f"Invalid document status {status!r}; "
            f"expected one of {sorted(VALID_STATUSES)}"
        )
    return status


def _validate_embedding(embedding: Sequence[float]) -> list[float]:
    """Validate dimension and element type before hitting the database."""
    if isinstance(embedding, (str, bytes)):
        raise TypeError("embedding must be a sequence of floats, not text")
    vector = [float(component) for component in embedding]
    if len(vector) != EMBEDDING_DIMENSION:
        raise ValueError(
            f"Embedding dimension mismatch: got {len(vector)}, "
            f"expected {EMBEDDING_DIMENSION} (document_chunks.embedding VECTOR"
            f"({EMBEDDING_DIMENSION}))."
        )
    return vector


def _to_vector_literal(vector: Sequence[float]) -> str:
    """Render a validated vector as a pgvector literal.

    Only used with a bound ``%s::vector`` parameter -- the string is produced
    from floats validated by :func:`_validate_embedding`, never from raw input.
    """
    return "[" + ",".join(repr(float(component)) for component in vector) + "]"


def _row_to_dict(row: Any, columns: Sequence[str]) -> dict[str, Any]:
    """Normalize a driver row (mapping or positional) into a dict."""
    if isinstance(row, Mapping):
        return {column: row[column] for column in columns}
    return dict(zip(columns, row))


# --------------------------------------------------------------------------- #
# Public interface
# --------------------------------------------------------------------------- #


def store_document(
    document_id: UUID | str,
    filename: str,
    file_path: str,
    status: str = "uploaded",
) -> None:
    """Insert (or re-register) a document row.

    Must be called before :func:`store_chunks` for the same ``document_id``:
    ``document_chunks.document_id`` is a foreign key.

    Args:
        document_id: Primary key; generated by the backend/caller.
        filename: Original uploaded filename.
        file_path: Storage path of the uploaded file.
        status: One of ``uploaded`` | ``processing`` | ``completed`` | ``failed``.

    Raises:
        ValueError: invalid UUID, empty filename/file_path, or invalid status.
    """
    doc_uuid = _as_uuid(document_id)
    if not str(filename).strip():
        raise ValueError("filename must be a non-empty string")
    if not str(file_path).strip():
        raise ValueError("file_path must be a non-empty string")

    _execute(
        _SQL_INSERT_DOCUMENT,
        (str(doc_uuid), str(filename), str(file_path), _validate_status(status)),
    )


def store_chunks(chunks: list[dict]) -> None:
    """Bulk-insert embedded chunks.

    Each mapping must provide:
        ``document_id``, ``content``, ``page_number``, ``chunk_index``,
        ``embedding`` (384 floats), ``embedding_model``.

    Every chunk is validated before the first statement is sent. The complete
    batch is then written on one connection so any failed insert rolls back all
    chunk inserts.

    Raises:
        ValueError: missing key, empty content, bad page/index, wrong dimension.
        TypeError: embedding is not a sequence of floats.
    """
    required = (
        "document_id",
        "content",
        "page_number",
        "chunk_index",
        "embedding",
        "embedding_model",
    )
    rows: list[tuple[Any, ...]] = []

    for position, chunk in enumerate(chunks):
        missing = [key for key in required if key not in chunk]
        if missing:
            raise ValueError(f"chunk[{position}] missing keys: {missing}")

        content = chunk["content"]
        if not isinstance(content, str) or not content.strip():
            raise ValueError(f"chunk[{position}].content must be a non-empty string")

        page_number = int(chunk["page_number"])
        chunk_index = int(chunk["chunk_index"])
        if page_number < 1:
            raise ValueError(f"chunk[{position}].page_number must be >= 1")
        if chunk_index < 0:
            raise ValueError(f"chunk[{position}].chunk_index must be >= 0")

        embedding_model = chunk["embedding_model"]
        if not isinstance(embedding_model, str) or not embedding_model.strip():
            raise ValueError(
                f"chunk[{position}].embedding_model must be a non-empty string"
            )

        vector = _validate_embedding(chunk["embedding"])

        rows.append(
            (
                str(_as_uuid(chunk["document_id"])),
                content,
                page_number,
                chunk_index,
                _to_vector_literal(vector),
                embedding_model,
            )
        )

    if not rows:
        return

    if not HASpsycopg:
        raise DatabaseNotConfiguredError(
            "psycopg is not installed. Install with: pip install psycopg[binary]."
        )
    with _get_conn() as conn:
        with conn.cursor() as cur:
            for row in rows:
                cur.execute(_SQL_UPSERT_CHUNK, row)


def update_document_status(document_id: UUID | str, status: str) -> bool:
    """Set ``documents.status`` (used by ingestion to mark completed/failed).

    Returns:
        True if a row was updated, False if the document does not exist.
    """
    doc_uuid = _as_uuid(document_id)
    return _execute(_SQL_UPDATE_STATUS, (_validate_status(status), str(doc_uuid))) > 0


def search_similar_chunks(
    query_embedding: Sequence[float],
    document_ids: Sequence[UUID | str] | None = None,
    top_k: int = DEFAULT_TOP_K,
    threshold: float = DEFAULT_THRESHOLD,
) -> list[dict]:
    """Cosine-similarity search over ``document_chunks``.

    Args:
        query_embedding: 384-dimensional query vector.
        document_ids: Optional scope. ``None`` searches the whole corpus, a
            single id uses ``match_document_chunks``, and multiple ids use
            ``match_document_chunks_multi``. An empty sequence is a filter that
            matches nothing and returns ``[]`` without querying.
        top_k: Maximum number of chunks returned (``match_count``).
        threshold: Minimum cosine similarity, exclusive (``match_threshold``).

    Returns:
        Chunks ordered by descending similarity, each a dict with keys
        ``id``, ``document_id``, ``content``, ``page_number``, ``chunk_index``,
        ``embedding_model``, ``similarity``. ``id``/``document_id`` are
        :class:`uuid.UUID`; ``similarity`` is a float.

    Raises:
        ValueError: wrong embedding dimension, non-positive ``top_k``, or
            ``threshold`` outside ``[-1.0, 1.0]``.
    """
    vector = _to_vector_literal(_validate_embedding(query_embedding))

    if top_k < 1:
        raise ValueError("top_k must be >= 1")
    if not -1.0 <= threshold <= 1.0:
        raise ValueError("threshold must be between -1.0 and 1.0")

    if document_ids is not None:
        scoped = _as_uuid_list(document_ids)
        if not scoped:
            # An explicit empty scope must not silently widen to the whole corpus.
            return []
        if len(scoped) == 1:
            sql = _SQL_MATCH_ONE
            params: tuple[Any, ...] = (
                vector,
                float(threshold),
                int(top_k),
                str(scoped[0]),
            )
        else:
            sql = _SQL_MATCH_MANY
            params = (
                vector,
                [str(doc_id) for doc_id in scoped],
                float(threshold),
                int(top_k),
            )
    else:
        sql = _SQL_MATCH_ONE
        params = (vector, float(threshold), int(top_k), None)

    rows = _fetch_all(sql, params, ivfflat_probes=IVFFLAT_PROBES)
    results: list[dict] = []
    for row in rows:
        record = _row_to_dict(row, _CHUNK_COLUMNS)
        record["id"] = _as_uuid(record["id"])
        record["document_id"] = _as_uuid(record["document_id"])
        record["similarity"] = float(record["similarity"])
        results.append(record)
    return results


def get_document(document_id: UUID | str) -> dict | None:
    """Fetch one document, or ``None`` when it does not exist."""
    doc_uuid = _as_uuid(document_id)
    rows = _fetch_all(_SQL_GET_DOCUMENT, (str(doc_uuid),))
    if not rows:
        return None
    record = _row_to_dict(rows[0], _DOCUMENT_COLUMNS)
    record["id"] = _as_uuid(record["id"])
    return record


def list_documents() -> list[dict]:
    """List all documents, newest first."""
    results: list[dict] = []
    for row in _fetch_all(_SQL_LIST_DOCUMENTS, ()):
        record = _row_to_dict(row, _DOCUMENT_COLUMNS)
        record["id"] = _as_uuid(record["id"])
        results.append(record)
    return results


def delete_document(document_id: UUID | str) -> bool:
    """Delete a document and (via ``ON DELETE CASCADE``) all of its chunks.

    Returns:
        True if the document existed and was deleted, False otherwise.
    """
    doc_uuid = _as_uuid(document_id)
    return _execute(_SQL_DELETE_DOCUMENT, (str(doc_uuid),)) > 0
