"""Groq provider tests using mocked SDK responses."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from backend.app.core import groq_provider
from backend.app.core.config import Settings
from backend.app.core.groq_provider import (
    DEFAULT_GROQ_MODEL,
    GroqLLMProvider,
    GroqProviderError,
)
from backend.app.main import create_app
from rag_engine.interfaces import GraphDependencies, generate_node, get_rag_dependencies


class FakeCompletions:
    def __init__(self, content: str | None = "A mocked answer.") -> None:
        self.content = content
        self.call: dict | None = None

    def create(self, **kwargs):
        self.call = kwargs
        if self.content is None:
            choices = []
        else:
            choices = [SimpleNamespace(message=SimpleNamespace(content=self.content))]
        return SimpleNamespace(choices=choices)


class FakeGroqClient:
    def __init__(self, content: str | None = "A mocked answer.") -> None:
        self.completions = FakeCompletions(content)
        self.chat = SimpleNamespace(completions=self.completions)


def install_fake_groq(monkeypatch, client: FakeGroqClient) -> list[str]:
    api_keys: list[str] = []

    def make_client(*, api_key: str):
        api_keys.append(api_key)
        return client

    monkeypatch.setattr(groq_provider, "Groq", make_client)
    return api_keys


def test_generate_sends_prompts_and_returns_assistant_content(monkeypatch):
    fake_client = FakeGroqClient()
    api_keys = install_fake_groq(monkeypatch, fake_client)
    provider = GroqLLMProvider("test-key-not-a-credential", DEFAULT_GROQ_MODEL)

    answer = provider.generate("Question?", system_prompt="Use the document.")

    assert answer == "A mocked answer."
    assert api_keys == ["test-key-not-a-credential"]
    assert fake_client.completions.call == {
        "model": DEFAULT_GROQ_MODEL,
        "messages": [
            {"role": "system", "content": "Use the document."},
            {"role": "user", "content": "Question?"},
        ],
    }


def test_generate_rejects_response_without_choices(monkeypatch):
    install_fake_groq(monkeypatch, FakeGroqClient(content=None))
    provider = GroqLLMProvider("test-key-not-a-credential")

    with pytest.raises(GroqProviderError, match="without an assistant message"):
        provider.generate("Question?")


def test_generate_rejects_empty_assistant_content(monkeypatch):
    install_fake_groq(monkeypatch, FakeGroqClient(content="  "))
    provider = GroqLLMProvider("test-key-not-a-credential")

    with pytest.raises(GroqProviderError, match="empty assistant message"):
        provider.generate("Question?")


def test_generate_node_uses_provider_and_keeps_citations(monkeypatch):
    fake_client = FakeGroqClient()
    install_fake_groq(monkeypatch, fake_client)
    provider = GroqLLMProvider("test-key-not-a-credential")
    document_id = uuid4()
    deps = GraphDependencies(llm=provider)
    state = {
        "question": "Question?",
        "context": "[1] Text from the document.",
        "retrieved_chunks": [
            {
                "document_id": document_id,
                "page_number": 3,
                "chunk_index": 7,
                "content": "Text from the document.",
            }
        ],
        "status": "ok",
    }

    result = generate_node(state, deps)

    assert result["status"] == "ok"
    assert result["answer"] == "A mocked answer."
    assert result["sources"][0]["document_id"] == document_id
    assert result["sources"][0]["page_number"] == 3
    assert result["sources"][0]["chunk_index"] == 7


def test_app_lifespan_wires_configured_groq_model():
    settings = Settings(
        DATABASE_URL="postgresql://test:test@localhost/test",
        SECRET_KEY="injected-settings-secret",
        GROQ_API_KEY="test-key-not-a-credential",
        GROQ_MODEL="openai/gpt-oss-120b",
    )
    app = create_app(settings)

    with TestClient(app):
        dependencies = get_rag_dependencies()
        assert isinstance(dependencies.llm, GroqLLMProvider)
        assert dependencies.llm.model == settings.GROQ_MODEL
        assert dependencies.chunk_store is not None
        assert dependencies.documents is not None
        assert dependencies.retrieve_fn is not None


def test_app_without_groq_key_keeps_provider_unconfigured():
    settings = Settings(
        DATABASE_URL="postgresql://test:test@localhost/test",
        SECRET_KEY="injected-settings-secret",
        GROQ_API_KEY=None,
    )
    app = create_app(settings)

    with TestClient(app):
        assert get_rag_dependencies().llm is None
