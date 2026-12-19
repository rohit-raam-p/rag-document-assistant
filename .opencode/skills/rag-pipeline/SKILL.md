# rag-pipeline

## Purpose
Build the retrieval-augmented generation pipeline: PDF text extraction (PyMuPDF), chunking, embeddings (Sentence Transformers), vector retrieval, and LangChain/LangGraph orchestration. Use when implementing document ingestion or query answering.

## When to use
- Extracting text from uploaded PDFs.
- Chunking documents for embedding and retrieval.
- Generating or querying embeddings.
- Building or modifying the ingestion/query LangGraph state graphs.
- Integrating retrieval with the backend API.

## Recommended implementation patterns
- PyMuPDF (`fitz`) for text extraction; iterate pages, concatenate text with page metadata.
- Chunking by token/character budget with sentence-boundary awareness; configurable size and overlap; preserve page/section metadata per chunk.
- Sentence Transformers for embeddings; cache the model instance; expose a function `embed_texts(texts) -> List[List[float]]`.
- Retrieval: vector similarity search over pgvector; optional hybrid (keyword + vector) and reranking.
- LangGraph state graph with typed state (`TypedDict`) for ingestion (extract -> chunk -> embed -> store) and query (embed -> retrieve -> answer) flows.
- Clear separation: extraction layer, chunking layer, embedding layer, retrieval layer, orchestration layer.

## Project conventions
- Code lives in `rag_engine/` with modules: `extract.py`, `chunk.py`, `embed.py`, `retrieve.py`, `graph.py`.
- Embedding dimension must match the database schema contract (defined by `database` agent).
- Chunk metadata includes: document_id, page, chunk_index, text, source_file.
- Retrieval interface returns chunks with similarity scores and metadata for citation.

## Common failure modes
- PyMuPDF returns empty text for scanned/image PDFs; add OCR fallback or surface a clear error.
- Embedding dimension mismatch with pgvector column; enforce dimension check at startup.
- Large PDFs blocking the event loop; run extraction/chunking in a thread pool or background task.
- LangGraph state mutation bugs; use immutable state updates and typed state.

## Verification requirements
- Extraction returns non-empty text with page metadata for a sample PDF.
- Chunks respect size/overlap bounds and preserve metadata.
- Embedding output dimension matches the database contract.
- Retrieval returns relevant top-k chunks for a known query.
- LangGraph ingestion and query graphs run end-to-end without unhandled exceptions.

## Security considerations
- Do not log document contents or embeddings in plaintext logs.
- Validate uploaded file type and size before extraction (PDF only, size limit).
- Sanitize extracted text before returning in API responses (avoid injection via metadata).
- No API keys or credentials in source; embedding model loaded from local cache or env-configured hub.
