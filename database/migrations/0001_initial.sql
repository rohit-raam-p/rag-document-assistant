-- =============================================================================
-- Migration 0001_initial
-- RAG-Based Intelligent Document AI Assistant
-- Owner: database agent
-- Engine: Supabase PostgreSQL + pgvector
--
-- Creates:
--   * vector extension (pgvector)
--   * public.documents
--   * public.document_chunks  (embedding VECTOR(384))
--   * indexes: PKs, idx_document_chunks_document_id, idx_document_chunks_embedding
--   * public.set_updated_at() trigger function for documents.updated_at
--
-- Rollback: database/migrations/0001_initial.down.sql
--
-- Contract: docs/database/SCHEMA_CONTRACT.md  (authoritative)
-- Embedding dimension: 384 (sentence-transformers/all-MiniLM-L6-v2)
--
-- NOTES
--  * The `vector` type is intentionally NOT schema-qualified. Supabase installs
--    pgvector in the `extensions` schema, whereas a vanilla PostgreSQL install
--    puts it in `public`. Leaving it unqualified keeps this migration portable
--    across both; the migration role's search_path must include the extension
--    schema (true by default on Supabase).
--  * No credentials, connection strings, or secrets are stored in this file.
-- =============================================================================

BEGIN;

-- -----------------------------------------------------------------------------
-- Extension
-- -----------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS vector;

-- -----------------------------------------------------------------------------
-- Table: documents
-- One row per uploaded PDF.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.documents (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    filename    TEXT        NOT NULL,
    file_path   TEXT        NOT NULL,
    status      TEXT        NOT NULL DEFAULT 'uploaded',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),

    -- Enumerated status values from the schema contract. Relax this constraint
    -- (migration 000x) if the lifecycle gains new states.
    CONSTRAINT documents_status_check
        CHECK (status IN ('uploaded', 'processing', 'completed', 'failed'))
);

COMMENT ON TABLE  public.documents IS 'Uploaded source documents (one row per PDF).';
COMMENT ON COLUMN public.documents.status IS 'Lifecycle: uploaded | processing | completed | failed';
COMMENT ON COLUMN public.documents.file_path IS 'Storage path of the uploaded file; not a database connection string.';

-- -----------------------------------------------------------------------------
-- Table: document_chunks
-- Embedded text chunks; the retrieval unit for vector similarity search.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.document_chunks (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id     UUID        NOT NULL
                                REFERENCES public.documents (id)
                                ON DELETE CASCADE,
    content         TEXT        NOT NULL,
    page_number     INTEGER     NOT NULL,
    chunk_index     INTEGER     NOT NULL,
    embedding       VECTOR(384) NOT NULL,
    embedding_model TEXT        NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT document_chunks_page_number_check  CHECK (page_number  >= 1),
    CONSTRAINT document_chunks_chunk_index_check  CHECK (chunk_index  >= 0)
);

COMMENT ON TABLE  public.document_chunks IS 'Chunked + embedded text from documents. Retrieval unit for RAG.';
COMMENT ON COLUMN public.document_chunks.embedding IS 'pgvector embedding, dimension 384 (all-MiniLM-L6-v2). Must match rag_engine.';
COMMENT ON COLUMN public.document_chunks.embedding_model IS 'Model identifier actually used to produce the embedding.';
COMMENT ON COLUMN public.document_chunks.chunk_index IS 'Zero-based sequential index within the parent document.';

-- -----------------------------------------------------------------------------
-- Indexes
-- -----------------------------------------------------------------------------
-- Primary keys are created automatically with the tables:
--   documents_pkey        ON public.documents (id)
--   document_chunks_pkey  ON public.document_chunks (id)

-- FK lookup / scoped filtering by document.
CREATE INDEX IF NOT EXISTS idx_document_chunks_document_id
    ON public.document_chunks (document_id);

-- Approximate nearest-neighbour index for cosine similarity.
-- ivfflat requires the table to contain data before the index is built for it
-- to be useful; rebuilding after bulk ingestion is recommended (see schema.sql).
-- lists = 100 is pgvector's default and appropriate for a small Phase 1 corpus.
-- Query-time recall is controlled by: SET ivfflat.probes = <n>;
CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding
    ON public.document_chunks
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- -----------------------------------------------------------------------------
-- updated_at maintenance
-- Keeps documents.updated_at accurate without trusting application code.
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at := now();
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_documents_set_updated_at ON public.documents;
CREATE TRIGGER trg_documents_set_updated_at
    BEFORE UPDATE ON public.documents
    FOR EACH ROW
    EXECUTE FUNCTION public.set_updated_at();

-- -----------------------------------------------------------------------------
-- Row Level Security
-- Phase 1 is single-tenant and the backend connects with a privileged role, so
-- RLS stays disabled. Enable + add policies before exposing the database to any
-- untrusted client. See docs/database/SCHEMA_CONTRACT.md.
-- -----------------------------------------------------------------------------
ALTER TABLE public.documents        DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks  DISABLE ROW LEVEL SECURITY;

COMMIT;
