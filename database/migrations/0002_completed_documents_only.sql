-- Migration 0002_completed_documents_only
-- Restrict vector search to successfully completed documents.
-- This changes function behavior only; it does not alter tables or indexes.

BEGIN;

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

COMMIT;
