"""Document endpoints (Phase 2: real database + RAG ingestion).

Contract: docs/api/API_CONTRACT.md.

Phase 2 action:
- POST /upload: insert document row, save PDF, call rag_engine.ingest_document,
  return DocumentResponse (status transitions processing -> completed/failed).
- GET /documents / GET /{id} / DELETE /{id}: real database CRUD via
  database.data_access, with 404 when not found.
"""

from __future__ import annotations

import logging
import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, UploadFile, status
from starlette.concurrency import run_in_threadpool

from ....core.config import Settings, get_settings
from ....schemas.common import ErrorResponse
from ....schemas.document import (
    DocumentDeleteResponse,
    DocumentListResponse,
    DocumentResponse,
    DocumentUploadRequest,
)
from database.data_access import (
    DatabaseNotConfiguredError,
    store_document,
    list_documents as db_list_documents,
    get_document as db_get_document,
    delete_document as db_delete_document,
    search_similar_chunks,
    update_document_status as db_update_document_status,
)
from ....errors import APIError
from rag_engine.interfaces import IngestionError, ingest_document

logger = logging.getLogger(__name__)

router = APIRouter()

# Read the upload stream in bounded pieces so an oversized file is rejected
# without buffering it fully in memory.
_UPLOAD_READ_CHUNK_BYTES = 1024 * 1024


def _managed_upload_path(document_id: UUID, file_path: str) -> Path | None:
    """Resolve a file only when it is a direct, UUID-prefixed child of uploads."""
    try:
        upload_root = (Path(tempfile.gettempdir()) / "uploads").resolve()
        supplied_path = Path(file_path)
        if supplied_path.is_symlink():
            return None
        resolved_path = supplied_path.resolve()
        relative_path = resolved_path.relative_to(upload_root)
    except (OSError, RuntimeError, ValueError):
        return None

    if len(relative_path.parts) != 1 or not resolved_path.name.startswith(
        f"{document_id}_"
    ):
        return None
    return resolved_path


async def _validate_upload(
    file: UploadFile, settings: Settings
) -> DocumentUploadRequest:
    """Validate type, extension and size of an uploaded file.

    Returns the validated metadata; raises ``APIError`` (400/413/415) otherwise.
    """
    if not file.filename:
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error="Upload is missing a filename",
            code="NO_FILE_PROVIDED",
            detail="Send the PDF as multipart/form-data using the 'file' field with a filename.",
        )

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in settings.ALLOWED_UPLOAD_CONTENT_TYPES:
        allowed = ", ".join(settings.ALLOWED_UPLOAD_CONTENT_TYPES)
        raise APIError(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            error="Unsupported file type",
            code="UNSUPPORTED_MEDIA_TYPE",
            detail=f"Received content type '{content_type or 'unknown'}'; allowed: {allowed}.",
        )

    filename = file.filename
    lowered = filename.lower()
    if not any(lowered.endswith(ext) for ext in settings.ALLOWED_UPLOAD_EXTENSIONS):
        allowed_ext = ", ".join(settings.ALLOWED_UPLOAD_EXTENSIONS)
        raise APIError(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            error="Unsupported file extension",
            code="UNSUPPORTED_MEDIA_TYPE",
            detail=f"'{filename}' is not an accepted file type; allowed extensions: {allowed_ext}.",
        )

    max_bytes = settings.max_upload_size_bytes
    size_bytes = 0
    while chunk := await file.read(_UPLOAD_READ_CHUNK_BYTES):
        size_bytes += len(chunk)
        if size_bytes > max_bytes:
            raise APIError(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                error="File too large",
                code="FILE_TOO_LARGE",
                detail=f"Maximum upload size is {settings.MAX_UPLOAD_SIZE_MB} MB.",
            )

    if size_bytes == 0:
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            error="Uploaded file is empty",
            code="EMPTY_FILE",
            detail="The uploaded file contains no bytes.",
        )

    # Rewind so the persistence layer can stream the file again later.
    await file.seek(0)
    return DocumentUploadRequest(
        filename=filename, content_type=content_type, size_bytes=size_bytes
    )


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload a PDF document",
    responses={
        400: {"model": ErrorResponse},
        413: {"model": ErrorResponse},
        415: {"model": ErrorResponse},
        501: {"model": ErrorResponse},
        502: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)
async def upload_document(
    file: Annotated[UploadFile, File(description="PDF document to ingest.")],
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentResponse:
    """Upload and ingest a PDF document.

    Steps:
        1. Validate file type/size.
        2. Insert a row into ``documents`` table (status = ``uploaded``).
        3. Save the PDF file to a temporary path.
        4. Call ``rag_engine.ingest_document(document_id, file_path)`` which
           extracts text, chunks, embeds, and persists to the database.
        5. Return the stored document (status will be ``completed`` or ``failed``
           after ingestion finishes).

    On success the document status transitions ``uploaded`` → ``processing`` →
    ``completed`` (or ``failed`` if ingestion errors out).
    """
    upload = await _validate_upload(file, settings)

    # Step 1: Insert document record with status 'uploaded'
    try:
        document_id = uuid4()
        upload_directory = os.path.join(tempfile.gettempdir(), "uploads")
        storage_filename = os.path.basename(
            upload.filename.replace("\\", os.sep).replace("/", os.sep)
        )
        file_path = os.path.join(upload_directory, f"{document_id}_{storage_filename}")
        os.makedirs(upload_directory, exist_ok=True)

        # Save the uploaded file to disk
        try:
            content = await file.read()
            with open(file_path, "wb") as f:
                f.write(content)
        except Exception as write_exc:
            # If we can't save the file, return an error rather than crashing
            raise APIError(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error="Could not save uploaded file",
                code="FILE_SAVE_FAILED",
                detail=f"Failed to write uploaded file: {write_exc}",
            ) from write_exc

        # Insert into documents table
        try:
            store_document(
                document_id=str(document_id),
                filename=upload.filename,
                file_path=file_path,
                status="uploaded",
            )
        except DatabaseNotConfiguredError:
            raise APIError(
                status_code=status.HTTP_501_NOT_IMPLEMENTED,
                error="Document upload is not available yet",
                code="NOT_IMPLEMENTED",
                detail="Database persistence is unavailable. Upload validation "
                "succeeded, but the document could not be stored.",
            ) from None

        # Step 2: Call rag_engine.ingest_document to extract, chunk, embed, and persist
        try:
            await run_in_threadpool(ingest_document, document_id, file_path)
        except IngestionError as exc:
            logger.warning("Document ingestion failed for %s: %s", document_id, exc)
            return DocumentResponse(
                id=document_id,
                filename=upload.filename,
                file_path=file_path,
                status="failed",
                created_at=datetime.now(),
                updated_at=datetime.now(),
            )
        except Exception as exc:
            # Generic error during ingestion
            try:
                if not db_update_document_status(str(document_id), "failed"):
                    logger.error("Could not mark document %s as failed", document_id)
            except Exception:
                logger.exception("Could not mark document %s as failed", document_id)
            raise APIError(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error="Document ingestion failed",
                code="INGESTION_FAILED",
                detail=f"Failed to ingest document: {exc}",
            ) from exc

        # Step 3: Return the document - status should now be 'completed' after successful ingestion
        return DocumentResponse(
            id=document_id,
            filename=upload.filename,
            file_path=file_path,
            status="completed",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

    except APIError:
        raise
    except Exception as exc:
        raise APIError(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            error="Unexpected error during upload",
            code="UPLOAD_ERROR",
            detail=f"Unexpected error: {exc}",
        ) from exc


@router.get(
    "",
    response_model=DocumentListResponse,
    status_code=status.HTTP_200_OK,
    summary="List documents",
    responses={501: {"model": ErrorResponse}},
)
async def list_documents(
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentListResponse:
    """List stored documents from the database.

    Returns all documents ordered by ``created_at DESC, id``.
    """
    try:
        rows = db_list_documents()
        # Convert rows to DocumentResponse models
        documents = []
        for row in rows:
            # row is a dict from psycopg with dict_row factory
            doc = DocumentResponse(
                id=UUID(str(row["id"])),
                filename=row["filename"],
                file_path=row["file_path"],
                status=row["status"],
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
            documents.append(doc)

        return DocumentListResponse(documents=documents, total=len(documents))
    except DatabaseNotConfiguredError:
        # Fallback stub behaviour when DB not wired
        return DocumentListResponse(documents=[], total=0)


@router.get(
    "/{document_id}",
    response_model=DocumentResponse,
    status_code=status.HTTP_200_OK,
    summary="Get a document",
    responses={404: {"model": ErrorResponse}},
)
async def get_document(
    document_id: UUID,
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentResponse:
    """Fetch one document by id.

    Returns the document row or raises 404 if not found.
    """
    try:
        row = db_get_document(str(document_id))
        if row is None:
            raise APIError(
                status_code=status.HTTP_404_NOT_FOUND,
                error="Document not found",
                code="DOCUMENT_NOT_FOUND",
                detail=f"No document with id '{document_id}' was found.",
            )
        return DocumentResponse(
            id=UUID(str(row["id"])),
            filename=row["filename"],
            file_path=row["file_path"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
    except DatabaseNotConfiguredError:
        # Fallback stub: always 404 when DB not wired
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            error="Document not found",
            code="DOCUMENT_NOT_FOUND",
            detail=f"No document with id '{document_id}' was found.",
        ) from None


@router.delete(
    "/{document_id}",
    response_model=DocumentDeleteResponse,
    status_code=status.HTTP_200_OK,
    summary="Delete a document",
    responses={404: {"model": ErrorResponse}},
)
async def delete_document(
    document_id: UUID,
    settings: Annotated[Settings, Depends(get_settings)],
) -> DocumentDeleteResponse:
    """Delete a document and its chunks (ON DELETE CASCADE via FK).

    The database FK ``document_chunks.document_id -> documents.id`` with
    ``ON DELETE CASCADE`` ensures chunks are removed atomically.
    """
    try:
        row = db_get_document(str(document_id))
        if row is None:
            raise APIError(
                status_code=status.HTTP_404_NOT_FOUND,
                error="Document not found",
                code="DOCUMENT_NOT_FOUND",
                detail=f"No document with id '{document_id}' was found.",
            )

        file_path = row.get("file_path")
        if not isinstance(file_path, str) or not file_path:
            raise APIError(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error="Could not safely remove document file",
                code="FILE_CLEANUP_UNSAFE_PATH",
                detail="The document storage path is invalid; no data was deleted.",
            )
        upload_path = _managed_upload_path(document_id, file_path)
        if upload_path is None:
            raise APIError(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error="Could not safely remove document file",
                code="FILE_CLEANUP_UNSAFE_PATH",
                detail="The document is outside managed upload storage; no data was deleted.",
            )
        if upload_path.exists() and not upload_path.is_file():
            raise APIError(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error="Could not safely remove document file",
                code="FILE_CLEANUP_UNSAFE_PATH",
                detail="The document path is not a file; no data was deleted.",
            )

        success = db_delete_document(str(document_id))
        if not success:
            raise APIError(
                status_code=status.HTTP_404_NOT_FOUND,
                error="Document not found",
                code="DOCUMENT_NOT_FOUND",
                detail=f"No document with id '{document_id}' was found.",
            )
        try:
            upload_path.unlink(missing_ok=True)
        except OSError as exc:
            logger.exception("Could not remove uploaded PDF for %s", document_id)
            raise APIError(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                error="Document was deleted but its PDF could not be removed",
                code="FILE_CLEANUP_FAILED",
                detail="The document record was deleted, but the uploaded file could not be removed.",
            ) from exc
        return DocumentDeleteResponse(
            id=document_id,
            deleted=True,
        )
    except DatabaseNotConfiguredError:
        # Fallback stub: always 404 when DB not wired
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            error="Document not found",
            code="DOCUMENT_NOT_FOUND",
            detail=f"No document with id '{document_id}' was found.",
        ) from None
