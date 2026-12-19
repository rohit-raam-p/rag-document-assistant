"""Chat ask endpoint tests (Phase 1 stubs)."""

from uuid import uuid4

from backend.app.api.v1.endpoints import chat as chat_endpoint


class TestChatAsk:
    """POST /api/v1/chat/ask stubs for Phase 1."""

    def test_ask_no_context_200(self, client):
        """Ask a question without docs → 200 no_context."""
        response = client.post(
            "/api/v1/chat/ask",
            json={"question": "What is the meaning of life?"},
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "no_context"
        assert "answer" in body
        assert "sources" in body
        assert body["sources"] == []

    def test_ask_blank_question(self, client):
        """Blank question → 422 validation error."""
        response = client.post(
            "/api/v1/chat/ask",
            json={"question": ""},
        )
        assert response.status_code == 422

    def test_ask_overlong_question(self, client):
        """Overlength question → 422."""
        response = client.post(
            "/api/v1/chat/ask",
            json={"question": "x" * 2001},
        )
        assert response.status_code == 422

    def test_ask_scoped_document_ids(self, client):
        """Ask with valid document_ids list → 200 (scoped, currently no_context)."""
        import uuid

        response = client.post(
            "/api/v1/chat/ask",
            json={
                "question": "Tell me about the document.",
                "document_ids": [str(uuid.uuid4())],
            },
        )
        # In Phase 1 stub, always no_context regardless of scope
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "no_context"

    def test_ask_empty_document_ids_normalized(self, client):
        """Empty document_ids list → normalized to None (full corpus)."""
        response = client.post(
            "/api/v1/chat/ask",
            json={
                "question": "Hello?",
                "document_ids": [],
            },
        )
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "no_context"

    def test_ask_without_document_scope_preserves_unscoped_search(
        self, client, monkeypatch
    ):
        received = {}

        async def fake_run_query_async(question, document_ids):
            received["question"] = question
            received["document_ids"] = document_ids
            return {"answer": "No context.", "status": "no_context", "sources": []}

        monkeypatch.setattr(chat_endpoint, "run_query_async", fake_run_query_async)
        response = client.post(
            "/api/v1/chat/ask",
            json={"question": "What is the aim of the experiment?"},
        )

        assert response.status_code == 200
        assert received["document_ids"] is None

    def test_ask_returns_graph_sources_as_api_sources(self, client, monkeypatch):
        document_id = uuid4()
        source = {
            "document_id": document_id,
            "document_filename": "source.pdf",
            "page_number": 2,
            "chunk_index": 4,
            "content": "Relevant retrieved passage.",
        }

        async def fake_run_query_async(_question, _document_ids):
            return {
                "answer": "Grounded answer [1].",
                "status": "ok",
                "sources": [source],
            }

        monkeypatch.setattr(chat_endpoint, "run_query_async", fake_run_query_async)
        response = client.post(
            "/api/v1/chat/ask", json={"question": "What does the source say?"}
        )

        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["sources"] == [
            {
                "document_id": str(document_id),
                "document_filename": "source.pdf",
                "page_number": 2,
                "chunk_index": 4,
                "content": "Relevant retrieved passage.",
            }
        ]
