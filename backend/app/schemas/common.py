"""Shared response schemas."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    """Standard error envelope returned by every failing request.

    Shape is fixed by ``docs/api/API_CONTRACT.md``:
    ``{error, code, detail, request_id}``.
    """

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "error": "Document not found",
                "code": "DOCUMENT_NOT_FOUND",
                "detail": "No document with id '3f1c...' exists.",
                "request_id": "8f14e45f-ea2b-4c0e-9c1a-1a2b3c4d5e6f",
            }
        }
    )

    error: str = Field(..., description="Short, human-readable error summary.")
    code: str = Field(
        ..., description="Stable machine-readable error code (e.g. DOCUMENT_NOT_FOUND)."
    )
    detail: str = Field(
        ..., description="Non-sensitive context explaining the failure."
    )
    request_id: str = Field(
        ..., description="Correlation id, also returned in the X-Request-ID header."
    )
