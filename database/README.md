# database/ — Supabase PostgreSQL + pgvector persistence layer

Owner: `database` agent. Authoritative contract: `docs/database/SCHEMA_CONTRACT.md`.

## Files

| Path | Purpose |
|---|---|
| `migrations/0001_initial.sql` | Up migration: `vector` extension, `documents`, `document_chunks`, indexes, `updated_at` trigger |
| `migrations/0001_initial.down.sql` | Rollback of `0001_initial` (leaves the `vector` extension in place) |
| `migrations/0002_completed_documents_only.sql` | Updates both search functions to exclude non-completed documents; no table or index changes |
| `migrations/0002_completed_documents_only.down.sql` | Restores the prior search-function behavior |
| `functions/match_document_chunks.sql` | `match_document_chunks` (contract) + `match_document_chunks_multi` (additive, UUID[] scope) |
| `schema.sql` | Consolidated final state — documentation/reference, idempotent |
| `data_access.py` | Parameterized Python persistence interface used by `backend` and `rag_engine` |

## Applying

Applied in order against the target database, using a connection string from
the environment (never committed):

```bash
# vanilla PostgreSQL / local test instance
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/migrations/0001_initial.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/functions/match_document_chunks.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/migrations/0002_completed_documents_only.sql

# rollback
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/migrations/0002_completed_documents_only.down.sql
psql "$DATABASE_URL" -v ON_ERROR_STOP=1 -f database/migrations/0001_initial.down.sql
```

On Supabase, apply the three up files in the same order. The migrations are
transactional, and the functions use `CREATE OR REPLACE`.

## Contract summary (for `backend` and `rag_engine`)

**Embedding dimension: 384** (`sentence-transformers/all-MiniLM-L6-v2`).
`document_chunks.embedding` is `VECTOR(384)` — any other length is rejected by
PostgreSQL, and `data_access.py` validates it client-side first.
`embedding_model` stores the model identifier, default `all-MiniLM-L6-v2`.

### `documents`
| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK, `DEFAULT gen_random_uuid()` — caller may supply its own |
| `filename` | TEXT | NOT NULL |
| `file_path` | TEXT | NOT NULL |
| `status` | TEXT | NOT NULL, DEFAULT `'uploaded'`; CHECK in (`uploaded`, `processing`, `completed`, `failed`) |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT `now()` |
| `updated_at` | TIMESTAMPTZ | NOT NULL, DEFAULT `now()`, maintained by `trg_documents_set_updated_at` |

### `document_chunks`
| Column | Type | Notes |
|---|---|---|
| `id` | UUID | PK, `DEFAULT gen_random_uuid()` |
| `document_id` | UUID | NOT NULL, FK → `documents(id)` **ON DELETE CASCADE** |
| `content` | TEXT | NOT NULL |
| `page_number` | INTEGER | NOT NULL, CHECK `>= 1` (1-based) |
| `chunk_index` | INTEGER | NOT NULL, CHECK `>= 0` (0-based, sequential per document) |
| `embedding` | VECTOR(384) | NOT NULL |
| `embedding_model` | TEXT | NOT NULL |
| `created_at` | TIMESTAMPTZ | NOT NULL, DEFAULT `now()` |

### Indexes
- `documents_pkey`, `document_chunks_pkey` (automatic)
- `idx_document_chunks_document_id` on `document_chunks(document_id)`
- `idx_document_chunks_embedding` — `ivfflat (embedding vector_cosine_ops)`, `lists = 100`

### Functions
- `match_document_chunks(query_embedding VECTOR(384), match_threshold FLOAT DEFAULT 0.5, match_count INT DEFAULT 10, p_document_id UUID DEFAULT NULL)`
  → `id, document_id, content, page_number, chunk_index, embedding_model, similarity`
  where `similarity = 1 - (embedding <=> query_embedding)` (cosine), rows with
  `similarity <= match_threshold` filtered out, and only chunks whose parent
  document status is `completed` are returned.
- `match_document_chunks_multi(query_embedding VECTOR(384), p_document_ids UUID[], match_threshold FLOAT DEFAULT 0.5, match_count INT DEFAULT 10)`
  — same completed-document filter and result shape, with array scope. Exists because the API accepts
  `document_ids: List[UUID]`; `NULL` array = whole corpus.

### `data_access.py`
`store_document`, `store_chunks`, `update_document_status`,
`search_similar_chunks`, `get_document`, `list_documents`, `delete_document`.
Chunk batches are validated before writing and inserted on one connection so
an insert failure rolls back the batch. The connection string comes from
validated backend settings or the `DATABASE_URL` environment variable; it is
never logged.

## Operational notes
- **ivfflat requires data.** On an empty table the index has no centroids and
  every search degenerates to a sequential scan. Rebuild after bulk ingestion
  (`REINDEX INDEX public.idx_document_chunks_embedding;`) and tune recall with
  `SET ivfflat.probes = <n>;` (default 1). HNSW is the alternative if recall
  matters more than the contract's mandated index type.
- **Scoped search.** With `p_document_id` set, ivfflat may return fewer than
  `match_count` rows for a filtered search — expected ANN behaviour. Exact
  filtering can be forced with `SET ivfflat.probes = 100`.
- **Insert order.** Insert the `documents` row before its `document_chunks`
  (FK). Deletion of a document cascades to its chunks.
- **RLS** is intentionally disabled (single-tenant Phase 1, privileged backend
  role). Enable it with policies before any untrusted client gets direct DB
  access.
- **No unique `(document_id, chunk_index)`** constraint in `0001`, to stay
  faithful to the authoritative contract; see the note at the end of
  `schema.sql` if idempotent re-ingestion is needed later.
