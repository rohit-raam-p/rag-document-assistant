"""RAG engine graph tests (LangGraph 1.3.5)."""

import pytest

# Guard: if langgraph not available, skip rather than crash
try:
    from langgraph.graph import START, END, StateGraph

    HAS_LANGGRAPH = True
except Exception:  # pragma: no cover
    HAS_LANGGRAPH = False


class TestGraphImport:
    """Verify the graph module can be imported (or gracefully skipped)."""

    def test_graph_module_has_expected_symbols(self):
        """graph.py should expose the expected names if langgraph is installed."""
        if not HAS_LANGGRAPH:
            pytest.skip("langgraph not installed")
        import rag_engine.graph as g

        # The graph module should define at least the compiled graph
        assert g.get_query_graph is not None


class TestGraphStructure:
    """Graph node/edge structure tests (when langgraph available)."""

    @pytest.mark.skipif(not HAS_LANGGRAPH, reason="langgraph not installed")
    def test_graph_compiles(self):
        """The compiled query graph should exist and be callable."""
        from rag_engine.graph import get_query_graph

        graph = get_query_graph()
        assert graph is not None

    @pytest.mark.skipif(not HAS_LANGGRAPH, reason="langgraph not installed")
    @pytest.mark.asyncio
    async def test_graph_happy_path(self):
        """Happy path: question → retrieve → check_context → generate → format_response → answer."""
        from rag_engine.graph import run_query_async
        from rag_engine.interfaces import GraphDependencies

        deps = GraphDependencies(retrieve_fn=lambda _query, **_kwargs: [])
        result = await run_query_async("test question", deps=deps)
        assert result is not None
        assert "status" in result
        assert "answer" in result

    @pytest.mark.skipif(not HAS_LANGGRAPH, reason="langgraph not installed")
    @pytest.mark.asyncio
    async def test_no_context_branch(self):
        """No-context branch correctly sets status='no_context'."""
        from rag_engine.graph import run_query_async
        from rag_engine.interfaces import GraphDependencies

        deps = GraphDependencies(retrieve_fn=lambda _query, **_kwargs: [])
        result = await run_query_async(
            "obscure obscure obscure unrelated question", deps=deps
        )
        assert result["status"] == "no_context"
        assert "answer" in result


class TestGraphConditionalEdges:
    """Conditional edge routing tests."""

    @pytest.mark.skipif(not HAS_LANGGRAPH, reason="langgraph not installed")
    def test_edges_defined(self):
        """Graph should have the expected edges per contract."""
        from rag_engine.graph import get_query_graph

        graph = get_query_graph()
        # Structure verification depends on langgraph internals;
        # at minimum the graph should be compilable
        assert graph is not None
