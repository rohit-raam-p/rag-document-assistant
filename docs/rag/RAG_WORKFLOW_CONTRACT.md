# RAG Workflow Contract

**Owner:** rag-engineer agent<br>
**Status:** Authoritative for Phase 1 (interface design only)<br>
**Framework:** LangChain + LangGraph<br>
**Embedding model:** sentence-transformers/all-MiniLM-L6-v2 (384 dims)

## Typed State Schema

```python
from typing import TypedDict, List, Optional
from uuid import UUID

class RAGState(TypedDict, total=False):
    question: str                    # User question
    document_ids: Optional[List[UUID]]  # Optional scope filter
    retrieved_chunks: List[dict]     # Chunks from retrieval
    context: str                     # Assembled context string
    answer: str                      # Generated answer
    sources: List[dict]              # Citation sources
    status: str                      # "ok" | "no_context" | "error"
    error: Optional[str]             # Error message if any
```

## Nodes

| Node | Purpose | Input State Keys | Output State Keys |
|------|---------|------------------|-------------------|
| retrieve | Vector similarity search over document_chunks | question, document_ids | retrieved_chunks |
| check_context | Determine if retrieved chunks are sufficient | retrieved_chunks | status, context |
| generate | Generate answer from context via LLM | question, context | answer, sources |
| fallback | Handle insufficient context case | question | answer, status |
| format_response | Finalize response shape | answer, sources, status | answer, sources, status |

## Edges
- `retrieve` -> `check_context` (always)
- `check_context` -> `generate` (if context sufficient)
- `check_context` -> `fallback` (if no context)
- `generate` -> `format_response` (always)
- `fallback` -> `format_response` (always)
- `format_response` -> END

## Interfaces

### Retrieval interface (used by backend)
```python
def retrieve_chunks(
    query: str,
    document_ids: Optional[List[UUID]] = None,
    top_k: int = 10,
    threshold: float = 0.25
) -> List[dict]:
    ...
```

Returns a list of chunk dicts with keys: id, document_id, content, page_number,
chunk_index, embedding_model, similarity. Results are ranked using vector
similarity plus IDF-weighted query-term coverage. The configured similarity
threshold remains the semantic filter; lexical rescue is limited to candidates
above a lower vector floor that also have strong query-term coverage.

### Ingestion interface (used by backend upload)
```python
def ingest_document(
    document_id: UUID,
    file_path: str
) -> int:
    ...
```

Returns number of chunks ingested. Sets document status to completed/failed.

## Implementation Notes
- LangGraph compiled once at app startup (lifespan), reused across requests
- State is immutable; nodes return partial state updates
- PDF ingestion uses extraction -> page-aware chunking -> embeddings -> chunk persistence
- The ingestion path does not require or configure an external LLM
- Embedding dimension 384 must match database contract
- Context passage numbers and API source order are identical; deduplication
  happens before numbering, and no later citation normalization reorders them.
- Async request handlers use `run_query_async()` so synchronous graph nodes run
  through LangGraph's async execution rather than blocking the event loop.
