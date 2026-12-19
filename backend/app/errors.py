"""Centralised error types and exception handlers.

Every failure returns the project-wide envelope defined in
``docs/api/API_CONTRACT.md``::

    {"error": str, "code": str, "detail": str, "request_id": str}

Design notes:
- ``APIError`` is the single way application code raises a shaped error, so
  handlers never have to guess intent from a status code.
- Unhandled exceptions are logged with the request id and returned as a generic
  500 with no stack trace or internal path, per the security guidance in the
  ``fastapi-development`` skill.
- Every error response repeats the ``X-Request-ID`` header so clients can
  correlate the body with server logs.
"""

from __future__ import annotations

import logging
from typing import Mapping

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .core.middleware import REQUEST_ID_HEADER, get_request_id
from .schemas.common import ErrorResponse

logger = logging.getLogger(__name__)


class APIError(Exception):
    """Application error that maps 1:1 onto the standard error payload."""

    def __init__(
        self,
        *,
        status_code: int,
        error: str,
        code: str,
        detail: str,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.error = error
        self.code = code
        self.detail = detail
        self.headers: dict[str, str] = dict(headers or {})


def build_error_response(
    *,
    status_code: int,
    error: str,
    code: str,
    detail: str,
    request_id: str,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Render the standard error envelope as a ``JSONResponse``."""
    payload = ErrorResponse(
        error=error, code=code, detail=detail, request_id=request_id
    )
    response_headers = {REQUEST_ID_HEADER: request_id}
    if headers:
        response_headers.update(headers)
    return JSONResponse(
        status_code=status_code,
        content=payload.model_dump(mode="json"),
        headers=response_headers,
    )


async def api_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, APIError)  # registered only for APIError
    request_id = get_request_id(request)
    if exc.status_code >= 500:
        logger.error(
            "api error %s: %s (request_id=%s)", exc.code, exc.detail, request_id
        )
    else:
        logger.info(
            "api error %s: %s (request_id=%s)", exc.code, exc.detail, request_id
        )
    return build_error_response(
        status_code=exc.status_code,
        error=exc.error,
        code=exc.code,
        detail=exc.detail,
        request_id=request_id,
        headers=exc.headers,
    )


async def validation_exception_handler(
    request: Request, exc: Exception
) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # registered only for that type
    request_id = get_request_id(request)
    messages: list[str] = []
    for error in exc.errors():
        location = (
            ".".join(str(part) for part in error.get("loc", ()) if part != "body")
            or "body"
        )
        messages.append(f"{location}: {error.get('msg', 'invalid value')}")
    detail = "; ".join(messages) or "Request payload failed validation."
    logger.info("validation error: %s (request_id=%s)", detail, request_id)
    return build_error_response(
        status_code=422,
        error="Request validation failed",
        code="VALIDATION_ERROR",
        detail=detail,
        request_id=request_id,
    )


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # registered only for that type
    request_id = get_request_id(request)
    detail = exc.detail if isinstance(exc.detail, str) else "Request failed."
    headers = getattr(exc, "headers", None)
    return build_error_response(
        status_code=exc.status_code,
        error=detail,
        code=f"HTTP_{exc.status_code}",
        detail=detail,
        request_id=request_id,
        headers=headers,
    )


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = get_request_id(request)
    logger.exception(
        "unhandled error on %s %s (request_id=%s)",
        request.method,
        request.url.path,
        request_id,
    )
    return build_error_response(
        status_code=500,
        error="Internal server error",
        code="INTERNAL_SERVER_ERROR",
        detail="An unexpected error occurred. Quote the request id when reporting this.",
        request_id=request_id,
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach all handlers to ``app``."""
    app.add_exception_handler(APIError, api_error_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(Exception, unhandled_exception_handler)
