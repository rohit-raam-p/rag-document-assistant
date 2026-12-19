"""Chat / RAG question schemas.

Field names match ``RAGState`` in ``docs/rag/RAG_WORKFLOW_CONTRACT.md`` so the
LangGraph pipeline output can be mapped onto ``ChatAskResponse`` with no renames.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

ChatStatus = Literal["ok", "no_context", "error"]


class ChatAskRequest(BaseModel):
    """User question, optionally scoped to specific documents."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "question": "What are the main findings of the report?",
                "document_ids": None,
            }
        }
    )

    question: str = Field(
        ..., min_length=1, max_length=2000, description="Natural-language question."
    )
    document_ids: list[UUID] | None = Field(
        default=None,
        description="Optional list of document ids to restrict retrieval to.",
    )

    @field_validator("question")
    @classmethod
    def _require_visible_characters(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError(
                "question must contain at least one non-whitespace character"
            )
        return stripped

    @field_validator("document_ids")
    @classmethod
    def _reject_empty_scope(cls, value: list[UUID] | None) -> list[UUID] | None:
        # An empty list would silently mean "no documents" in SQL, which is never
        # what a client intends; treat it as "no filter" instead.
        if value is not None and len(value) == 0:
            return None
        return value


class CitationSource(BaseModel):
    """One retrieved chunk backing an answer."""

    model_config = ConfigDict(from_attributes=True)

    document_id: UUID
    document_filename: str
    page_number: int = Field(
        ..., ge=1, description="1-based page number in the source PDF."
    )
    chunk_index: int = Field(
        ..., ge=0, description="Sequential chunk index within the document."
    )
    content: str = Field(
        ..., description="Snippet of the chunk content shown to the user."
    )


class ChatAskResponse(BaseModel):
    """Answer plus citations, matching the RAG workflow's final state."""

    answer: str
    status: ChatStatus
    sources: list[CitationSource] = Field(default_factory=list)
