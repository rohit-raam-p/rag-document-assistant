"""ASGI middleware: request correlation ids.

Implemented as raw ASGI (rather than ``BaseHTTPMiddleware``) so the
``X-Request-ID`` header is attached to every response, including streaming
responses and errors, without buffering the response body.
"""

from __future__ import annotations

import logging
from time import perf_counter
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUEST_ID_HEADER = "X-Request-ID"

logger = logging.getLogger(__name__)


def get_request_id(request: Request) -> str:
    """Return the correlation id for ``request``, creating one if needed."""
    request_id = getattr(request.state, "request_id", None)
    if isinstance(request_id, str) and request_id:
        return request_id
    header_value = request.headers.get(REQUEST_ID_HEADER)
    if header_value:
        return header_value
    return str(uuid4())


class RequestIDMiddleware:
    """Assign/propagate a request id and emit one access log line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        incoming = Headers(scope=scope).get(REQUEST_ID_HEADER)
        request_id = incoming or str(uuid4())
        scope.setdefault("state", {})["request_id"] = request_id

        if scope["type"] == "websocket":
            await self.app(scope, receive, send)
            return

        started_at = perf_counter()

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
                logger.info(
                    "%s %s -> %s in %.1f ms (request_id=%s)",
                    scope.get("method", "?"),
                    scope.get("path", "?"),
                    message["status"],
                    (perf_counter() - started_at) * 1000,
                    request_id,
                )
            await send(message)

        await self.app(scope, receive, send_with_request_id)
