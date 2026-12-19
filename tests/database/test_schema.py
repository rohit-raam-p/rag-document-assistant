"""Database schema and migration tests."""

import re

import sqlglot

import pytest


class TestMigrationParsing:
    """Migration SQL files should be parseable by sqlglot."""

    def test_up_migration_parses(self):
        """0001_initial.sql should parse without errors."""
        with open("database/migrations/0001_initial.sql", "r") as f:
            sql = f.read()
        # Should not raise
        parsed = sqlglot.parse_one(sql, dialect="postgres")
        assert parsed is not None

    def test_down_migration_parses(self):
        """0001_initial.down.sql should parse without errors."""
        with open("database/migrations/0001_initial.down.sql", "r") as f:
            sql = f.read()
        parsed = sqlglot.parse_one(sql, dialect="postgres")
        assert parsed is not None

    def test_completed_document_migrations_parse(self):
        for path in (
            "database/migrations/0002_completed_documents_only.sql",
            "database/migrations/0002_completed_documents_only.down.sql",
        ):
            with open(path, "r") as f:
                sql = f.read()
            assert sqlglot.parse_one(sql, dialect="postgres") is not None


class TestFunctions:
    """Database functions should be parseable."""

    def test_match_document_chunks_function(self):
        """match_document_chunks function parses."""
        with open("database/functions/match_document_chunks.sql", "r") as f:
            sql = f.read()
        parsed = sqlglot.parse_one(sql, dialect="postgres")
        assert parsed is not None
        # Verify it's a CREATE FUNCTION or similar
        assert "FUNCTION" in parsed.sql(dialect="postgres").upper()

    def test_match_document_chunks_multi_function(self):
        """The combined function source defines a PostgreSQL multi-scope search."""
        with open("database/functions/match_document_chunks.sql", "r") as f:
            sql = f.read()
        function = re.search(
            r"CREATE OR REPLACE FUNCTION public\.match_document_chunks_multi\s*"
            r"\((.*?)\)\s*RETURNS TABLE\s*\(.*?\)\s*LANGUAGE plpgsql.*?"
            r"AS \$\$(.*?)\$\$;",
            sql,
            flags=re.IGNORECASE | re.DOTALL,
        )
        assert function is not None

        signature, body = function.groups()
        assert re.search(r"query_embedding\s+VECTOR\(384\)", signature, re.IGNORECASE)
        assert re.search(r"p_document_ids\s+UUID\[\]", signature, re.IGNORECASE)

        query = body.split("RETURN QUERY", 1)[1].split(";", 1)[0]
        parsed = sqlglot.parse_one(query, dialect="postgres")
        normalized_query = parsed.sql(dialect="postgres").upper()
        assert "<=>" in normalized_query
        assert re.search(r"\bANY\s*\(\s*P_DOCUMENT_IDS\s*\)", normalized_query)

    def test_vector_search_functions_exclude_uncompleted_documents(self):
        for path in (
            "database/functions/match_document_chunks.sql",
            "database/migrations/0002_completed_documents_only.sql",
            "database/schema.sql",
        ):
            with open(path, "r") as f:
                sql = f.read()
            bodies = re.findall(
                r"CREATE OR REPLACE FUNCTION public\.match_document_chunks(?:_multi)?\s*"
                r"\(.*?\)\s*RETURNS TABLE\s*\(.*?\)\s*LANGUAGE plpgsql.*?"
                r"AS \$\$(.*?)\$\$;",
                sql,
                flags=re.IGNORECASE | re.DOTALL,
            )
            assert len(bodies) == 2, path
            for body in bodies:
                assert re.search(
                    r"JOIN public\.documents AS d ON d\.id = dc\.document_id",
                    body,
                    flags=re.IGNORECASE,
                )
                assert re.search(
                    r"d\.status\s*=\s*'completed'",
                    body,
                    flags=re.IGNORECASE,
                )


class TestSchema:
    """Schema-level verifications."""

    def test_vector_dimension_384(self):
        """Embedding column should be VECTOR(384)."""
        with open("database/schema.sql", "r") as f:
            sql = f.read()
        assert "VECTOR(384)" in sql

    def test_documents_table_has_status_check(self):
        """documents.status should have CHECK constraint."""
        with open("database/migrations/0001_initial.sql", "r") as f:
            sql = f.read()
        assert "status" in sql.lower()
        # Should contain the allowed statuses
        assert "uploaded" in sql.lower()

    def test_document_chunks_has_embedding(self):
        """document_chunks should have embedding column."""
        with open("database/schema.sql", "r") as f:
            sql = f.read()
        assert "embedding" in sql.lower()
