"""Pytest fixtures for backend tests."""

from typing import Generator

import pytest
from fastapi.testclient import TestClient

from backend.app.main import create_app


@pytest.fixture(autouse=True)
def settings_env(monkeypatch) -> None:
    """Provide test settings without leaking environment changes between tests."""
    monkeypatch.setenv(
        "DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/rag_assistant"
    )
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-do-not-use-in-prod")
    monkeypatch.setenv("BACKEND_CORS_ORIGINS", '["http://localhost:5173"]')


@pytest.fixture(autouse=True)
def no_context_rag_dependencies():
    """Keep chat endpoint tests independent of PostgreSQL and an LLM."""
    from rag_engine.graph import reset_query_graph
    from rag_engine.interfaces import configure_rag_engine, reset_rag_dependencies

    configure_rag_engine(retrieve_fn=lambda _query, **_kwargs: [])
    reset_query_graph()
    yield
    reset_query_graph()
    reset_rag_dependencies()


@pytest.fixture
def get_settings_cache():
    """Allow tests to clear the Settings cache between test modules."""
    from backend.app.core.config import get_settings, Settings

    yield
    get_settings.cache_clear()


@pytest.fixture
def client(settings_env, get_settings_cache) -> Generator[TestClient, None, None]:
    """Create a TestClient for the app with lifespan, using injected settings."""
    # Build the app with explicit settings (env is set by settings_env fixture)
    app = create_app()
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
