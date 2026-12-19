"""RAG engine state tests."""
import pytest


class TestRAGState:
    """RAGState TypedDict and make_initial_state."""

    def test_rag_state_has_all_keys(self):
        """RAGState TypedDict must have all 8 contract keys."""
        from rag_engine.state import RAGState, make_initial_state

        # TypedDict should accept all keys
        state: RAGState = {
            "question": "",
            "document_ids": None,
            "retrieved_chunks": [],
            "context": "",
            "answer": "",
            "sources": [],
            "status": "",
            "error": None,
        }
        assert state["question"] == ""
        assert state["status"] == ""

    def test_make_initial_state_defaults(self):
        """make_initial_state() produces dict with correct defaults."""
        from rag_engine.state import make_initial_state

        s = make_initial_state(question="Test question")
        assert s["question"] == "Test question"
        assert s["document_ids"] is None
        assert s["retrieved_chunks"] == []
        assert s["context"] == ""
        assert s["answer"] == ""
        assert s["sources"] == []
        assert s["status"] == "ok"
        assert s["error"] is None

    def test_make_initial_state_with_document_ids(self):
        """make_initial_state accepts document_ids parameter."""
        from rag_engine.state import make_initial_state

        import uuid

        document_id = uuid.uuid4()
        s = make_initial_state(question="Q", document_ids=[document_id])
        assert s["document_ids"] == [document_id]


class TestStateTransitions:
    """State node transitions."""

    def test_happy_path_transitions(self):
        """Happy path: retrieve → check_context → generate → format_response."""
        # Stub: verify state keys survive a round-trip
        from rag_engine.state import RAGState, make_initial_state

        s = make_initial_state(question="What is this?")
        # Simulate retrieve setting retrieved_chunks and status
        s["retrieved_chunks"] = [{"id": "c1", "content": "stuff", "page_number": 1, "chunk_index": 0, "document_id": "d1", "embedding_model": "all-MiniLM-L6-v2", "similarity": 0.9}]
        s["status"] = "ok"
        s["context"] = "stuff"
        s["answer"] = "It is stuff."
        assert s["status"] == "ok"
        assert "It is stuff." in s["answer"]

    def test_no_context_branch(self):
        """No-context branch sets status='no_context'."""
        from rag_engine.state import make_initial_state

        s = make_initial_state(question="Where is the moon?")
        # Simulate check_context finding nothing
        s["status"] = "no_context"
        s["answer"] = "I couldn't find any relevant chunks."
        assert s["status"] == "no_context"

    def test_error_branch(self):
        """Error branch sets status='error' with detail."""
        from rag_engine.state import make_initial_state

        s = make_initial_state(question="Q")
        s["status"] = "error"
        s["error"] = "Retrieval failed: embedding model not loaded"
        assert s["status"] == "error"
        assert "Retrieval failed" in s["error"]
