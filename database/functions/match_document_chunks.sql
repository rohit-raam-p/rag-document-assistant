-- =============================================================================
-- Function: public.match_document_chunks
-- Vector similarity search over chunks from completed documents only.
--
-- Contract: docs/database/SCHEMA_CONTRACT.md (authoritative signature).
--   query_embedding  VECTOR(384)  -- must match the column dimension exactly
--   match_threshold  FLOAT = 0.5  -- minimum cosine similarity (strict >)
--   match_count      INT   = 10   -- max rows returned
--   p_document_id    UUID  = NULL -- optional single-document scope
--
-- Similarity metric: cosine, expressed as 1 - cosine_distance
--   cosine_distance = embedding <=> query_embedding   (pgvector `<=>` operator)
--
-- Design notes
--  * STABLE (not VOLATILE): the function only reads, which lets the planner
--    inline/optimise it and avoids spurious snapshot churn.
--  * search_path is pinned to defeat search_path-hijacking on SECURITY DEFINER
--    style attack paths (Supabase linter: function_search_path_mutable).
--    A non-existent schema in search_path is silently ignored, so this works
--    on vanilla PostgreSQL (`public`) and Supabase (`extensions`) alike.
--  * `dc.` aliasing is required: RETURNS TABLE column names would otherwise be
--    ambiguous with the table's own column names.
--  * The predicate `1 - (embedding <=> q) > threshold` is logically identical to
--    `embedding <=> q < 1 - threshold`, which is the index-friendly form.
-- =============================================================================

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

-- Argument types are intentionally omitted: both function names are unique in
-- public, and spelling out `VECTOR` here would make this statement depend on
-- the pgvector schema being on the migration role's search_path (Supabase uses
-- `extensions`, vanilla PostgreSQL uses `public`).
COMMENT ON FUNCTION public.match_document_chunks
    IS 'Cosine similarity search over completed document chunks; optional single-document scope.';


-- =============================================================================
-- Function: public.match_document_chunks_multi
-- ADDITIVE EXTENSION (not in the original contract).
--
-- Why: docs/api/API_CONTRACT.md exposes `ChatAskRequest.document_ids:
-- Optional[List[UUID]]` (multi-document scope), and
-- database.data_access.search_similar_chunks() accepts `document_ids`.
-- match_document_chunks() only scopes to ONE document. Rather than change the
-- authoritative contract function, this sibling accepts an array.
--
-- Passing NULL for p_document_ids searches the whole corpus, preserving the
-- same semantics as match_document_chunks(p_document_id => NULL).
-- =============================================================================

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

COMMENT ON FUNCTION public.match_document_chunks_multi
    IS 'Cosine similarity search over completed document chunks; optional multi-document scope (UUID[]).';
