"""Document schemas.

Column names mirror ``documents`` in ``docs/database/SCHEMA_CONTRACT.md`` so that
database rows can be validated straight into ``DocumentResponse`` (hence
``from_attributes=True``) once the persistence layer is wired.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class DocumentStatus(str, Enum):
    """Lifecycle states allowed by the database contract."""

    UPLOADED = "uploaded"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class DocumentUploadRequest(BaseModel):
    """Validated metadata for a single multipart upload.

    FastAPI parses ``multipart/form-data`` with ``UploadFile``; this model carries
    the validated metadata (filename, content type, measured size) from the
    endpoint to the ingestion layer so validation lives in exactly one place.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "filename": "research-paper.pdf",
                "content_type": "application/pdf",
                "size_bytes": 524288,
            }
        }
    )

    filename: str = Field(
        ..., min_length=1, max_length=255, description="Original client filename."
    )
    content_type: str = Field(
        ..., min_length=1, description="MIME type reported by the client."
    )
    size_bytes: int = Field(
        ..., ge=1, description="Size of the uploaded file in bytes."
    )


class DocumentResponse(BaseModel):
    """A stored document, matching the ``documents`` table."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    filename: str
    file_path: str
    status: DocumentStatus
    created_at: datetime
    updated_at: datetime


class DocumentListResponse(BaseModel):
    """Pageless list of documents (contract shape)."""

    documents: list[DocumentResponse] = Field(default_factory=list)
    total: int = Field(
        default=0, ge=0, description="Total number of documents known to the service."
    )


class DocumentDeleteResponse(BaseModel):
    """Result of a delete request."""

    id: UUID
    deleted: bool
