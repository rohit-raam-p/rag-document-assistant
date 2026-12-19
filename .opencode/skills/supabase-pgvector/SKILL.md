# supabase-pgvector

## Purpose
Design PostgreSQL schema, enable pgvector, create migrations, and define the persistence/data-access layer. Use when modeling documents, chunks, embeddings, or writing SQL for persistence.

## When to use
- Creating or modifying SQL tables (documents, chunks, metadata).
- Enabling pgvector extension and defining embedding columns.
- Adding indexes for similarity search (IVFFlat/HNSW).
- Writing data-access functions used by the backend.
- Defining migration files.

## Recommended implementation patterns
- Schema: `documents` table (id, filename, content_type, size, uploaded_at, metadata JSONB); `document_chunks` table (id, document_id, chunk_index, text, page, embedding vector, metadata JSONB, foreign key to documents).
- Enable `vector` extension: `CREATE EXTENSION IF NOT EXISTS vector;`.
- Embedding column type `vector(<dimension>)` matching the Sentence Transformers model output (contract with `rag-engineer`).
- Index: `CREATE INDEX ON document_chunks USING ivfflat (embedding vector_cosine_ops)` or HNSW; choose based on dataset size.
- Migrations numbered `0001_initial.sql`, applied via migration tool; each migration reversible where practical.
- Data-access functions parameterized; never string-interpolate user input.

## Project conventions
- SQL lives in `database/migrations/` and `database/schema.sql`.
- Data-access layer in `database/` exposing functions like `store_document`, `store_chunks`, `search_similar_chunks`.
- No connection strings, passwords, or service-role keys in source; read from env.
- Table/column names documented in `docs/database/` contract shared with `backend` and `rag-engineer`.

## Common failure modes
- Embedding dimension mismatch between model output and `vector(N)` column; enforce at migration and runtime.
- Missing index causing slow similarity search on large chunk sets; add index and test query performance.
- Foreign key violations when storing chunks before document; insert document first, then chunks in transaction.
- Hardcoded credentials in migration or source files; scan and remove before commit.

## Verification requirements
- Migrations apply cleanly on a test PostgreSQL instance.
- `vector` extension enabled; embedding column stores/retrieves vectors of correct dimension.
- Similarity search query returns expected nearest neighbors with correct scores.
- Foreign key constraints and cascades behave correctly on document deletion.

## Security considerations
- Never commit `.env`, connection strings, service-role keys, or passwords.
- Use parameterized queries exclusively; prevent SQL injection.
- Restrict database permissions; application role should not be superuser.
- RLS (row-level security) policies considered if multi-tenant; document access model.
