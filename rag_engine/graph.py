"""LangGraph query graph for the RAG pipeline.

Shape (from ``docs/rag/RAG_WORKFLOW_CONTRACT.md``)::

    START -> retrieve -> check_context -+-> generate -------+
                                        +-> fallback -------+-> format_response -> END

Why this shape
--------------
* ``check_context`` is a *guard* node rather than a branch inside ``retrieve``:
  it keeps retrieval and "is this enough?" separable, so the sufficiency policy
  (``min_context_chunks``, ``max_context_chars``) can change without touching
  retrieval, and both branches are observable in traces.
* ``fallback`` and ``generate`` both converge on ``format_response`` so there is
  exactly one place that guarantees the API response shape. That is why the graph
  cannot return a half-formed answer even when a node fails.
* Failures are carried in ``state["error"]`` + ``status="error"`` and routed
  through ``fallback`` instead of a separate error node: fewer nodes, and the user
  still gets a usable message. ``route_after_check_context`` sends any non-``ok``
  status to ``fallback``.
* No checkpointer: the flow is single-shot and stateless per request, so
  persisting state would only retain document text in memory longer than needed
  (see the security note in the langgraph skill).

Compilation
-----------
Compiled **once per process** by :func:`get_query_graph` (``lru_cache``). The
FastAPI lifespan should call
:func:`rag_engine.interfaces.configure_rag_engine` and then
``get_query_graph()`` during startup, so the first request pays neither the
compilation nor the model-load cost. The compiled graph captures the
dependencies it was built with; call :func:`reset_query_graph` to rebuild after
reconfiguration.

Phase 1 note
------------
``langgraph`` is imported lazily/defensively so that ``import rag_engine`` works
in environments without it (Phase 1 tooling). :func:`build_query_graph` raises a
clear ``RuntimeError`` if the package is missing; nothing else in the package
depends on LangGraph.
"""

from __future__ import annotations

import logging
from functools import lru_cache, partial
from typing import Any, Dict, List, Optional, Tuple, cast
from uuid import UUID

from rag_engine.interfaces import (
    GraphDependencies,
    check_context_node,
    fallback_node,
    format_response_node,
    generate_node,
    get_rag_dependencies,
    retrieve_node,
    route_after_check_context,
)
from rag_engine.state import RAGState, make_initial_state

logger = logging.getLogger(__name__)

try:  # pragma: no cover - exercised only when the dependency is installed
    from langgraph.graph import END, START, StateGraph

    LANGGRAPH_AVAILABLE = True
    _LANGGRAPH_IMPORT_ERROR: Optional[BaseException] = None
except ImportError as exc:  # pragma: no cover - Phase 1 environment
    END = "__end__"  # type: ignore[assignment]
    START = "__start__"  # type: ignore[assignment]
    StateGraph = None  # type: ignore[assignment]
    LANGGRAPH_AVAILABLE = False
    _LANGGRAPH_IMPORT_ERROR = exc

__all__ = [
    "NODE_RETRIEVE",
    "NODE_CHECK_CONTEXT",
    "NODE_GENERATE",
    "NODE_FALLBACK",
    "NODE_FORMAT_RESPONSE",
    "QUERY_GRAPH_NODE_NAMES",
    "QUERY_GRAPH_EDGES",
    "QUERY_GRAPH_CONDITIONAL_EDGES",
    "LANGGRAPH_AVAILABLE",
    "build_query_graph",
    "get_query_graph",
    "reset_query_graph",
    "run_query",
    "run_query_async",
]

# ---------------------------------------------------------------------------
# Node names - single source of truth for wiring and for tests
# ---------------------------------------------------------------------------
NODE_RETRIEVE = "retrieve"
NODE_CHECK_CONTEXT = "check_context"
NODE_GENERATE = "generate"
NODE_FALLBACK = "fallback"
NODE_FORMAT_RESPONSE = "format_response"

#: Node registry, in execution order for the happy path.
QUERY_GRAPH_NODE_NAMES: Tuple[str, ...] = (
    NODE_RETRIEVE,
    NODE_CHECK_CONTEXT,
    NODE_GENERATE,
    NODE_FALLBACK,
    NODE_FORMAT_RESPONSE,
)

#: Unconditional edges, declaratively (asserted by contract tests).
QUERY_GRAPH_EDGES: Tuple[Tuple[str, str], ...] = (
    (START, NODE_RETRIEVE),
    (NODE_RETRIEVE, NODE_CHECK_CONTEXT),
    (NODE_GENERATE, NODE_FORMAT_RESPONSE),
    (NODE_FALLBACK, NODE_FORMAT_RESPONSE),
    (NODE_FORMAT_RESPONSE, END),
)

#: Conditional edges: source -> (router, {branch label: target node}).
QUERY_GRAPH_CONDITIONAL_EDGES: Dict[str, Tuple[Any, Dict[str, str]]] = {
    NODE_CHECK_CONTEXT: (
        route_after_check_context,
        {NODE_GENERATE: NODE_GENERATE, NODE_FALLBACK: NODE_FALLBACK},
    )
}


def build_query_graph(deps: Optional[GraphDependencies] = None) -> Any:
    """Compile the query graph.

    Args:
        deps: Dependencies injected into every node. When omitted, the
            process-wide collaborators installed by
            :func:`rag_engine.interfaces.configure_rag_engine` are used (call
            that first in the FastAPI lifespan).

    Returns:
        A compiled LangGraph runnable whose input/output state is
        :class:`~rag_engine.state.RAGState`.

    Raises:
        RuntimeError: If ``langgraph`` is not installed.

    Phase 2:
        ``configure_rag_engine(chunk_store=..., documents=..., llm=...)`` in the
        lifespan is all that changes here - no wiring edit needed.
    """
    if StateGraph is None:  # pragma: no cover - Phase 1 environment
        raise RuntimeError(
            "langgraph is not installed. Install the RAG dependencies "
            "(`pip install langgraph`) to build the query graph."
        ) from _LANGGRAPH_IMPORT_ERROR

    resolved = deps if deps is not None else get_rag_dependencies()
    graph = StateGraph(RAGState)

    # Nodes are bound to their dependencies here (partial) so the node functions
    # themselves stay pure and directly unit-testable.
    graph.add_node(NODE_RETRIEVE, partial(retrieve_node, deps=resolved))
    graph.add_node(NODE_CHECK_CONTEXT, partial(check_context_node, deps=resolved))
    graph.add_node(NODE_GENERATE, partial(generate_node, deps=resolved))
    graph.add_node(NODE_FALLBACK, partial(fallback_node, deps=resolved))
    graph.add_node(NODE_FORMAT_RESPONSE, partial(format_response_node, deps=resolved))

    for source, target in QUERY_GRAPH_EDGES:
        graph.add_edge(source, target)

    for source, (router, branches) in QUERY_GRAPH_CONDITIONAL_EDGES.items():
        graph.add_conditional_edges(source, router, branches)

    logger.info("RAG query graph compiled with %d nodes", len(QUERY_GRAPH_NODE_NAMES))
    return graph.compile()


@lru_cache(maxsize=1)
def get_query_graph() -> Any:
    """Return the process-wide compiled graph (build once, reuse per request).

    Call this from the FastAPI lifespan so compilation happens at startup. It is
    safe to call from request handlers too - the result is cached.
    """
    return build_query_graph()


def reset_query_graph() -> None:
    """Drop the cached graph (test helper, and for hot-reloading dependencies)."""
    get_query_graph.cache_clear()


def run_query(
    question: str,
    document_ids: Optional[List[UUID]] = None,
    deps: Optional[GraphDependencies] = None,
) -> RAGState:
    """Answer ``question`` end to end (synchronous).

    Convenience wrapper for the backend's ``POST /api/v1/chat/ask`` handler.

    Args:
        question: User question.
        document_ids: Optional scope filter; ``None`` searches all documents.
        deps: Optional dependency override. When omitted the cached production
            graph is used; when provided a graph is compiled on the fly (tests).

    Returns:
        A complete :class:`~rag_engine.state.RAGState`; ``answer``, ``status`` and
        ``sources`` always match ``ChatAskResponse``.

    Blocking:
        Nodes are synchronous (embedding + DB + LLM are blocking calls), so
        FastAPI handlers should use :func:`run_query_async` or
        ``run_in_threadpool(run_query, ...)`` - never call this directly on the
        event loop.
    """
    graph = get_query_graph() if deps is None else build_query_graph(deps)
    initial = make_initial_state(question, document_ids)
    result = graph.invoke(initial)
    return cast(RAGState, {**initial, **result})


async def run_query_async(
    question: str,
    document_ids: Optional[List[UUID]] = None,
    deps: Optional[GraphDependencies] = None,
) -> RAGState:
    """Async variant of :func:`run_query` for FastAPI request handlers.

    ``ainvoke`` runs synchronous nodes in a worker thread, so the event loop is
    never blocked by PDF/embedding/LLM work.
    """
    graph = get_query_graph() if deps is None else build_query_graph(deps)
    initial = make_initial_state(question, document_ids)
    result = await graph.ainvoke(initial)
    return cast(RAGState, {**initial, **result})
