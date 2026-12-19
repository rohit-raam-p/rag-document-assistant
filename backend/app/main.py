"""FastAPI application factory.

Design notes
------------
- **App factory** (``create_app``) so tests can build an app with injected
  settings without mutating process env.
- **Lazy module-level ``app``** (PEP 562 ``__getattr__``): ``uvicorn
  app.main:app`` still works, but ``import app.main`` does not require secrets to
  be present, which keeps unit tests and tooling import-safe.
- **Lifespan** validates configuration on startup and is the single place where
  the database pool / RAG graph will be created and released later.
- **Middleware order**: ``add_middleware`` wraps previously added middleware, so
  adding CORS first and the request-id middleware second makes request ids
  outermost — every response (including CORS preflights) carries ``X-Request-ID``.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from database.data_access import configure_database_url
from .api.v1.endpoints import health
from .api.v1.router import api_router
from .core.config import Settings, get_settings, validate_runtime_config
from .core.groq_provider import GroqLLMProvider
from .core.middleware import REQUEST_ID_HEADER, RequestIDMiddleware
from .core.rag_dependencies import configure_database_rag_dependencies
from .errors import register_exception_handlers

logger = logging.getLogger(__name__)

_DESCRIPTION = (
    "RAG-based intelligent document assistant: upload PDFs, ask questions, "
    "and receive answers with cited sources."
)


def _configure_logging(settings: Settings) -> None:
    level_name = settings.LOG_LEVEL.upper()
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        level = logging.INFO
    logging.basicConfig(
        level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("app").setLevel(level)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Startup/shutdown hook.

    Startup: configure logging, validate configuration against the contracts,
    then (future) verify database and RAG availability.
    Shutdown: (future) release the database pool and RAG resources.
    """
    settings: Settings = getattr(app.state, "settings", None) or get_settings()
    _configure_logging(settings)
    validate_runtime_config(settings)
    configure_database_url(settings.DATABASE_URL)
    llm = (
        GroqLLMProvider(settings.GROQ_API_KEY, settings.GROQ_MODEL)
        if settings.GROQ_API_KEY and settings.GROQ_API_KEY.strip()
        else None
    )
    configure_database_rag_dependencies(llm=llm)
    logger.info(
        "Starting %s v%s (environment=%s, embedding_model=%s, embedding_dimension=%d)",
        settings.PROJECT_NAME,
        settings.VERSION,
        settings.ENVIRONMENT,
        settings.EMBEDDING_MODEL,
        settings.EMBEDDING_DIMENSION,
    )
    # FUTURE (contract: docs/api/API_CONTRACT.md "verify DB and RAG service
    # availability on startup"): ping the database and build the compiled RAG
    # graph here, storing handles on app.state.
    yield
    logger.info("Shutting down %s v%s", settings.PROJECT_NAME, settings.VERSION)
    # FUTURE: close the database pool / release RAG resources here.


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build and configure the FastAPI application."""
    resolved = settings or get_settings()

    app = FastAPI(
        title=resolved.PROJECT_NAME,
        version=resolved.VERSION,
        description=_DESCRIPTION,
        lifespan=lifespan,
    )
    app.state.settings = resolved

    # Allow tests to inject settings without mutating process env:
    # all route dependencies (Depends(get_settings)) will use ``resolved``
    # instead of reading os‐env again.
    app.dependency_overrides[get_settings] = lambda: resolved

    # CORS: never combine wildcard origins with credentials (invalid per the CORS
    # spec and rejected by browsers); validate_runtime_config blocks "*" in prod.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved.BACKEND_CORS_ORIGINS,
        allow_credentials=not resolved.allow_all_origins,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=[REQUEST_ID_HEADER],
    )
    # Added last => outermost, so request ids cover CORS handling too.
    app.add_middleware(RequestIDMiddleware)

    register_exception_handlers(app)

    # Contract path is GET /health (docs/api/API_CONTRACT.md); the versioned
    # alias is exposed but hidden from OpenAPI to avoid duplicate operation ids.
    app.include_router(health.router)
    app.include_router(
        health.router, prefix=resolved.API_V1_STR, include_in_schema=False
    )
    app.include_router(api_router, prefix=resolved.API_V1_STR)

    return app


def __getattr__(name: str) -> FastAPI:
    """Create the module-level ``app`` lazily (PEP 562)."""
    if name == "app":
        instance = create_app()
        globals()["app"] = instance
        return instance
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
