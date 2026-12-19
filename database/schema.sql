-- =============================================================================
-- Consolidated Schema — RAG-Based Intelligent Document AI Assistant
-- =============================================================================
-- This file documents the FINAL intended database state after all migrations.
-- It is idempotent and may be applied to a fresh database for reference or
-- local development. The authoritative, ordered source of truth is:
--
--     database/migrations/0001_initial.sql
--
-- Authoritative contract: docs/database/SCHEMA_CONTRACT.md
-- Engine:                 Supabase PostgreSQL + pgvector
-- Embedding dimension:    384  (sentence-transformers/all-MiniLM-L6-v2)
-- Embedding model id:     "all-MiniLM-L6-v2" (stored per chunk in
--                         document_chunks.embedding_model)
--
-- TABLE / COLUMN CONTRACT SUMMARY (shared with backend + rag-engineer)
--   documents(id UUID PK, filename TEXT, file_path TEXT, status TEXT,
--             created_at TIMESTAMPTZ, updated_at TIMESTAMPTZ)
--   document_chunks(id UUID PK, document_id UUID FK->documents.id ON DELETE
--             CASCADE, content TEXT, page_number INTEGER, chunk_index INTEGER,
--             embedding VECTOR(384), embedding_model TEXT, created_at TIMESTAMPTZ)
--
--   status values: 'uploaded' | 'processing' | 'completed' | 'failed'
-- =============================================================================

-- -----------------------------------------------------------------------------
-- Extension
-- -----------------------------------------------------------------------------
CREATE EXTENSION IF NOT EXISTS vector;

-- -----------------------------------------------------------------------------
-- Table: documents
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.documents (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    filename    TEXT        NOT NULL,
    file_path   TEXT        NOT NULL,
    status      TEXT        NOT NULL DEFAULT 'uploaded',
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),

    CONSTRAINT documents_status_check
        CHECK (status IN ('uploaded', 'processing', 'completed', 'failed'))
);

COMMENT ON TABLE  public.documents IS 'Uploaded source documents (one row per PDF).';
COMMENT ON COLUMN public.documents.status IS 'Lifecycle: uploaded | processing | completed | failed';

-- -----------------------------------------------------------------------------
-- Table: document_chunks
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
-- Automatic: documents_pkey ON public.documents(id)
--            document_chunks_pkey ON public.document_chunks(id)

CREATE INDEX IF NOT EXISTS idx_document_chunks_document_id
    ON public.document_chunks (document_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_embedding
    ON public.document_chunks
    USING ivfflat (embedding vector_cosine_ops)
    WITH (lists = 100);

-- -----------------------------------------------------------------------------
-- updated_at trigger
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
-- Functions (body of record lives in database/functions/match_document_chunks.sql;
-- applied by migration tooling, duplicated here for completeness).
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.match_document_chunks(
    query_embedding VECTOR(384),
    match_threshold FLOAT DEFAULT 0.5,
    match_count     INT   DEFAULT 10,
    p_document_id   UUID  DEFAULT NULL
)
RETURNS TABLE (
    id              UUID,
    document_id     UUID,
    content         TEXT,
    page_number     INTEGER,
    chunk_index     INTEGER,
    embedding_model TEXT,
    similarity      FLOAT
)
LANGUAGE plpgsql
STABLE
SET search_path = public, extensions, pg_temp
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
        (1 - (dc.embedding <=> query_embedding))::FLOAT AS similarity
    FROM public.document_chunks AS dc
    JOIN public.documents AS d ON d.id = dc.document_id
    WHERE (p_document_id IS NULL OR dc.document_id = p_document_id)
      AND d.status = 'completed'
      AND 1 - (dc.embedding <=> query_embedding) > match_threshold
    ORDER BY dc.embedding <=> query_embedding
    LIMIT match_count;
END;
$$;

CREATE OR REPLACE FUNCTION public.match_document_chunks_multi(
    query_embedding VECTOR(384),
    p_document_ids  UUID[],
    match_threshold FLOAT DEFAULT 0.5,
    match_count     INT   DEFAULT 10
)
RETURNS TABLE (
    id              UUID,
    document_id     UUID,
    content         TEXT,
    page_number     INTEGER,
    chunk_index     INTEGER,
    embedding_model TEXT,
    similarity      FLOAT
)
LANGUAGE plpgsql
STABLE
SET search_path = public, extensions, pg_temp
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
        (1 - (dc.embedding <=> query_embedding))::FLOAT AS similarity
    FROM public.document_chunks AS dc
    JOIN public.documents AS d ON d.id = dc.document_id
    WHERE (p_document_ids IS NULL OR dc.document_id = ANY (p_document_ids))
      AND d.status = 'completed'
      AND 1 - (dc.embedding <=> query_embedding) > match_threshold
    ORDER BY dc.embedding <=> query_embedding
    LIMIT match_count;
END;
$$;

-- -----------------------------------------------------------------------------
-- Row Level Security
-- Phase 1 is single-tenant; backend uses a privileged role. Enable + add
-- policies before exposing the database to untrusted clients.
-- -----------------------------------------------------------------------------
ALTER TABLE public.documents        DISABLE ROW LEVEL SECURITY;
ALTER TABLE public.document_chunks  DISABLE ROW LEVEL SECURITY;

-- -----------------------------------------------------------------------------
-- OPERATIONAL / OPTIONAL NOTES (not applied by default)
-- -----------------------------------------------------------------------------
-- * IVFFlat is approximate. After bulk ingestion, rebuild the index for good
--   clustering, and tune recall at query time:
--       REINDEX INDEX public.idx_document_chunks_embedding;
--       SET ivfflat.probes = 10;
--   On an empty table the index has no centroids and scans everything; that is
--   expected and harmless for Phase 1.
-- * HNSW alternative (better recall on small/medium corpora, no training step):
--       CREATE INDEX idx_document_chunks_embedding_hnsw
--           ON public.document_chunks
--           USING hnsw (embedding vector_cosine_ops);
--   HNSW is NOT used here because the schema contract mandates ivfflat.
-- * Ingestion idempotency (recommended for a future migration):
--       ALTER TABLE public.document_chunks
--           ADD CONSTRAINT document_chunks_document_id_chunk_index_key
--           UNIQUE (document_id, chunk_index);
--   Not added in 0001 to stay faithful to the authoritative contract.
-- =============================================================================
