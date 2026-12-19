# langgraph-workflows

## Purpose
Design and implement LangGraph state graphs for RAG ingestion and query flows. Use when adding stateful, multi-step orchestration with checkpoints, conditional branching, or human-in-the-loop nodes.

## When to use
- Creating the ingestion graph (extract -> chunk -> embed -> store).
- Creating the query graph (embed -> retrieve -> answer).
- Adding conditional edges (e.g., rerank if score low, rewrite query if no results).
- Adding checkpoints or interruption/resume points.
- Handling errors and retries within graph nodes.

## Recommended implementation patterns
- Typed state using `TypedDict` with required and optional keys; nodes receive and return partial state updates.
- One function per node with signature `def node(state: State) -> dict`.
- Conditional edges via `add_conditional_edges` with a routing function returning the next node name.
- Checkpointer (e.g., `MemorySister`/Postgres checkpointer) for persistence and resume.
- Error node or try/except inside nodes; set `state["error"]` and route to an error handler.
- Keep graph definition separate from business logic (nodes call `rag_engine` functions).

## Project conventions
- Graphs live in `rag_engine/graph.py` (ingestion and query graphs).
- State schema defined in `rag_engine/state.py`.
- Graph compiled once at app startup (lifespan), reused across requests.
- Node names are verb phrases: `extract_text`, `chunk_document`, `embed_chunks`, `store_chunks`, `retrieve_chunks`, `generate_answer`.

## Common failure modes
- State key typos causing silent `None` returns; validate state keys at graph entry.
- Checkpointer not configured causing state loss on resume; configure at compile time.
- Conditional edge returning unknown node name; validate routing function exhaustively.
- Long-running graph blocking the request thread; run graph in background or stream updates.

## Verification requirements
- Ingestion graph processes a sample document end-to-end and stores chunks.
- Query graph returns an answer with cited chunks.
- Conditional routing reaches expected nodes for both success and no-results paths.
- Graph resumes correctly after an interruption (if checkpointer used).

## Security considerations
- Do not store raw document text or embeddings in checkpointer state longer than needed.
- Validate node inputs to prevent injection via state.
- Avoid logging full state (may contain document content); log only metadata/IDs.
