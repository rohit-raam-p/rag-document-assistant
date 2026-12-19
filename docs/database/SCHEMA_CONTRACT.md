# Database Schema Contract

**Owner:** database agent<br>
**Status:** Authoritative for Phase 1<br>
**Engine:** Supabase PostgreSQL + pgvector<br>
**Embedding dimension:** 384 (sentence-transformers/all-MiniLM-L6-v2)

## Extensions
```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

## Tables

### documents
| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PRIMARY KEY, gen_random_uuid() | Document identifier |
| filename | TEXT | NOT NULL | Original uploaded filename |
| file_path | TEXT | NOT NULL | Storage path |
| status | TEXT | NOT NULL DEFAULT 'uploaded' | uploaded \| processing \| completed \| failed |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | Creation timestamp |
| updated_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | Last update timestamp |

### document_chunks
| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| id | UUID | PRIMARY KEY, gen_random_uuid() | Chunk identifier |
| document_id | UUID | NOT NULL, FK -> documents.id ON DELETE CASCADE | Parent document |
| content | TEXT | NOT NULL | Chunk text content |
| page_number | INTEGER | NOT NULL | Page number in source PDF |
| chunk_index | INTEGER | NOT NULL | Sequential index within document |
| embedding | VECTOR(384) | NOT NULL | Embedding vector |
| embedding_model | TEXT | NOT NULL | Model identifier used |
| created_at | TIMESTAMPTZ | NOT NULL DEFAULT now() | Creation timestamp |

### Indexes
- `documents_pkey` on `documents(id)` (automatic)
- `document_chunks_pkey` on `document_chunks(id)` (automatic)
- `idx_document_chunks_document_id` on `document_chunks(document_id)` — FK lookup
- `idx_document_chunks_embedding` on `document_chunks` USING ivfflat (embedding vector_cosine_ops) — similarity search

## Functions

### match_document_chunks
```sql
CREATE OR REPLACE FUNCTION match_document_chunks(
    query_embedding VECTOR(384),
    match_threshold FLOAT DEFAULT 0.5,
    match_count INT DEFAULT 10,
    p_document_id UUID DEFAULT NULL
)
RETURNS TABLE (
    id UUID,
    document_id UUID,
    content TEXT,
    page_number INTEGER,
    chunk_index INTEGER,
    embedding_model TEXT,
    similarity FLOAT
)
LANGUAGE plpgsql
AS $$
BEGIN
    RETURN QUERY
    SELECT
        dc.id,
        dc.document_id,
        dc.content,
        dc.page_number,
        dc.chunk_index,
        dc.embedding_model,
        1 - (dc.embedding <=> query_embedding) AS similarity
    FROM document_chunks dc
    WHERE (p_document_id IS NULL OR dc.document_id = p_document_id)
      AND 1 - (dc.embedding <=> query_embedding) > match_threshold
    ORDER BY dc.embedding <=> query_embedding
    LIMIT match_count;
END;
$$;
```

## Implementation Notes
- Migrations numbered and reversible (e.g., `0001_initial.sql`)
- Parameterized queries only; no string interpolation
- No connection strings, passwords, or service-role keys in source
- Embedding dimension must match `rag_engine` contract (384)
