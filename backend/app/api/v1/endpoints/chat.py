"""Chat endpoint (Phase 2: real LangGraph pipeline invocation).

Contract: docs/api/API_CONTRACT.md and docs/rag/RAG_WORKFLOW_CONTRACT.md.

Phase 2 action:
- POST /ask: validates question, invokes the compiled LangGraph pipeline
  (retrieve -> check_context -> generate|fallback -> format_response),
  returns ChatAskResponse(answer, status, sources).
"""

from __future__ import annotations

import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from ....core.config import Settings, get_settings
from ....schemas.chat import ChatAskRequest, ChatAskResponse, ChatStatus
from ....schemas.common import ErrorResponse
from rag_engine.graph import run_query_async

logger = logging.getLogger(__name__)

router = APIRouter()


async def _run_query_graph(
    question: str,
    document_ids: list[UUID] | None,
) -> ChatAskResponse:
    """Invoke LangGraph asynchronously and map its final state to the API model.

    The graph shape is::

        START -> retrieve -> check_context -> {generate, fallback} -> format_response -> END

    Returns a dict compatible with ``ChatAskResponse`` mapping:
        ``answer``, ``status``, and ``sources`` (with ``citations`` accepted as
        a compatibility fallback).
    """
    try:
        result = await run_query_async(question, document_ids)
        # The compiled graph's final state uses sources; accept citations as a
        # compatibility fallback for older graph implementations.
        # Map the graph output onto ChatAskResponse
        sources = result.get("sources")
        if sources is None:
            sources = result.get("citations", [])
        # Ensure sources is a list
        if sources is None:
            sources = []
        return ChatAskResponse(
            answer=result.get("answer", ""),
            status=result.get("status", "error"),
            sources=sources,
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Error running query graph")
        # Return a no-context / error response rather than propagating the exception
        return ChatAskResponse(
            answer="",
            status="error",
            sources=[],
        )


@router.post(
    "/ask",
    response_model=ChatAskResponse,
    status_code=status.HTTP_200_OK,
    summary="Ask a question about ingested documents",
    responses={422: {"model": ErrorResponse}},
)
async def ask_question(
    payload: ChatAskRequest,
    settings: Annotated[Settings, Depends(get_settings)],
) -> ChatAskResponse:
    """Answer a question with citations using the LangGraph RAG pipeline.

    Steps:
        1. Validate ``question`` (min 1 char, max 2000, whitespace-only rejected).
        2. Invoke the compiled LangGraph pipeline via ``run_query_graph``.
        3. Return ``ChatAskResponse(answer, status, sources)``.

    ``no_context`` is set by the pipeline when retrieval returns nothing usable.
    ``error`` is set when any pipeline node fails.
    """
    # The ChatAskRequest validator already ensures question has non-whitespace chars
    # and document_ids is either None or a non-empty list of UUIDs.

    scope_count = len(payload.document_ids or [])
    logger.info(
        "chat question received (chars=%d, scoped_documents=%d)",
        len(payload.question),
        scope_count,
    )

    # Run the LangGraph pipeline
    result = await _run_query_graph(payload.question, payload.document_ids)

    return result
