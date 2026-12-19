-- =============================================================================
-- Migration 0001_initial  (ROLLBACK / DOWN)
-- Reverses database/migrations/0001_initial.sql
--
-- The `vector` extension is deliberately NOT dropped: other schemas/objects in
-- the database may depend on it, and dropping a shared extension is not a
-- reversible, safe operation. Drop it manually if this database is dedicated.
-- =============================================================================

BEGIN;

-- Functions that are NOT triggers: drop them first (they have no runtime
-- dependency on table order, and we must remove non-trigger functions before
-- the tables that own the triggers).
DROP FUNCTION IF EXISTS public.match_document_chunks_multi;
DROP FUNCTION IF EXISTS public.match_document_chunks;

-- Tables: document_chunks cascades from documents, but drop children explicitly
-- so the rollback works even if the FK was altered.  Dropping the tables
-- also removes the trigger trg_documents_set_updated_at that references
-- public.set_updated_at(), allowing the function to be dropped afterwards.
DROP TABLE IF EXISTS public.document_chunks;
DROP TABLE IF EXISTS public.documents;

-- Function that owned the trigger: now safe to drop since the trigger is gone.
DROP FUNCTION IF EXISTS public.set_updated_at();

-- DROP EXTENSION IF EXISTS vector;   -- intentionally left manual

COMMIT;
