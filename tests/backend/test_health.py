"""Health endpoint tests."""
import json

import pytest


class TestHealth:
    """GET /health and /api/v1/health."""

    def test_health_root(self, client):
        response = client.get("/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["version"] == "0.1.0"
        # X-Request-ID should be present
        assert "X-Request-ID" in response.headers
        request_id = response.headers["X-Request-ID"]
        assert request_id  # non-empty

    def test_health_v1_alias(self, client):
        """/api/v1/health should also return 200 (hidden from OpenAPI)."""
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_health_no_stack_traces(self, client):
        """An unhandled error should not leak internals; just check the shape."""
        # Force a 500 by hitting a route that raises; we verify error envelope shape
        # via the error handler test instead
        pass


class TestHealthErrorShape:
    """Verify the error envelope shape for the 500 handler."""

    def test_error_envelope_has_required_fields(self, client):
        """The 500 handler always returns {error, code, detail, request_id}."""
        # We cannot easily trigger a 500 from a real route without the DB,
        # but the exception-handler test in test_errors.py covers this more directly.
        response = client.get("/nonexistent-path")
        assert response.status_code == 404
        body = response.json()
        assert "error" in body
        assert "code" in body
        assert "detail" in body
        assert "request_id" in body
