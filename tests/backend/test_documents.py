"""Document endpoint tests (Phase 2: real database + RAG ingestion).

Contract: docs/api/API_CONTRACT.md.

Phase 2 action:
- POST /upload: validates file, inserts document row, calls rag_engine.ingest_document,
  returns DocumentResponse (status transitions processing -> completed/failed).
- GET /documents, GET /{id}, DELETE /{id}: real database CRUD via
  database.data_access, with 404 when not found.
"""

from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from fastapi import UploadFile

from backend.app.api.v1.endpoints import documents as document_endpoint
from backend.app.core.config import get_settings


@pytest.fixture(autouse=True)
def isolate_upload_tests(monkeypatch, tmp_path):
    monkeypatch.setattr(document_endpoint.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(document_endpoint, "db_list_documents", lambda: [])
    monkeypatch.setattr(document_endpoint, "db_get_document", lambda *_args: None)
    monkeypatch.setattr(document_endpoint, "db_delete_document", lambda *_args: False)
    monkeypatch.setattr(
        document_endpoint, "db_update_document_status", lambda *_args: False
    )


@pytest.fixture
def mock_upload_pipeline(monkeypatch):
    calls = {}
    monkeypatch.setattr(
        document_endpoint,
        "store_document",
        lambda **kwargs: calls.update(stored=kwargs),
    )

    def ingest(document_id, file_path):
        calls["ingested"] = (document_id, file_path)
        with open(file_path, "rb") as uploaded_file:
            calls["content"] = uploaded_file.read()
        return 1

    monkeypatch.setattr(document_endpoint, "ingest_document", ingest)
    return calls


class TestDocuments:
    """Document CRUD and upload tests for Phase 2."""

    def test_document_endpoints_accept_uuid_objects(self, client, monkeypatch):
        """Rows returned by psycopg may already contain UUID objects."""
        document_id = uuid4()
        now = datetime.now(timezone.utc)
        row = {
            "id": document_id,
            "filename": "uuid-row.pdf",
            "file_path": "uploads/uuid-row.pdf",
            "status": "completed",
            "created_at": now,
            "updated_at": now,
        }
        monkeypatch.setattr(
            document_endpoint, "db_get_document", lambda _document_id: row
        )
        response = client.get(f"/api/v1/documents/{document_id}")
        assert response.status_code == 200
        assert response.json()["id"] == str(document_id)
        assert response.json()["status"] == "completed"

        monkeypatch.setattr(document_endpoint, "db_list_documents", lambda: [row])
        response = client.get("/api/v1/documents")
        assert response.status_code == 200
        assert response.json()["documents"][0]["id"] == str(document_id)

    def test_list_empty(self, client):
        """GET /api/v1/documents returns 200 with empty list."""
        response = client.get("/api/v1/documents")
        assert response.status_code == 200
        body = response.json()
        assert body["documents"] == []
        assert body["total"] == 0

    def test_get_by_uuid_not_found(self, client):
        """GET /api/v1/documents/{invalid} returns 422 or 404."""
        response = client.get("/api/v1/documents/not-a-uuid")
        # FastAPI validates UUID path params → 422 if wrong format
        assert response.status_code in (422, 404)

    def test_get_by_valid_uuid_not_found(self, client):
        """GET /api/v1/documents/{valid-UUID} → 404 DOCUMENT_NOT_FOUND."""
        import uuid

        fake = str(uuid.uuid4())
        response = client.get(f"/api/v1/documents/{fake}")
        assert response.status_code == 404

    def test_delete_by_valid_uuid_not_found(self, client):
        """DELETE /api/v1/documents/{valid-UUID} → 404 DOCUMENT_NOT_FOUND."""
        import uuid

        fake = str(uuid.uuid4())
        response = client.delete(f"/api/v1/documents/{fake}")
        assert response.status_code == 404

    def test_delete_removes_pdf_from_managed_upload_directory(
        self, client, monkeypatch, tmp_path
    ):
        document_id = uuid4()
        upload_directory = tmp_path / "uploads"
        upload_directory.mkdir()
        pdf_path = upload_directory / f"{document_id}_source.pdf"
        pdf_path.write_bytes(b"%PDF-1.7")
        monkeypatch.setattr(
            document_endpoint,
            "db_get_document",
            lambda _document_id: {"file_path": str(pdf_path)},
        )
        monkeypatch.setattr(
            document_endpoint, "db_delete_document", lambda _document_id: True
        )

        response = client.delete(f"/api/v1/documents/{document_id}")

        assert response.status_code == 200
        assert not pdf_path.exists()

    def test_delete_refuses_file_outside_managed_upload_directory(
        self, client, monkeypatch, tmp_path
    ):
        document_id = uuid4()
        outside_pdf = tmp_path / f"{document_id}_source.pdf"
        outside_pdf.write_bytes(b"%PDF-1.7")
        monkeypatch.setattr(
            document_endpoint,
            "db_get_document",
            lambda _document_id: {"file_path": str(outside_pdf)},
        )
        monkeypatch.setattr(
            document_endpoint,
            "db_delete_document",
            lambda *_args: pytest.fail("unsafe file paths must not delete the row"),
        )

        response = client.delete(f"/api/v1/documents/{document_id}")

        assert response.status_code == 500
        assert response.json()["code"] == "FILE_CLEANUP_UNSAFE_PATH"
        assert outside_pdf.exists()

    def test_upload_wrong_content_type(self, client):
        """POST /api/v1/documents/upload with non-PDF content → 415."""
        fake_pdf = BytesIO(b"%PDF-1a fake content")
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.txt", fake_pdf, "text/plain")},
        )
        assert response.status_code == 415

    def test_upload_wrong_extension(self, client):
        """POST /api/v1/documents/upload with .txt extension → 415."""
        fake_pdf = BytesIO(b"%PDF-1a fake content")
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.pdf.txt", fake_pdf, "application/pdf")},
        )
        assert response.status_code == 415

    @pytest.mark.asyncio
    async def test_upload_empty_filename(self):
        """POST /api/v1/documents/upload with empty filename → 400."""
        from backend.app.api.v1.endpoints.documents import _validate_upload
        from backend.app.core.config import Settings
        from backend.app.errors import APIError

        upload = UploadFile(filename="", file=BytesIO(b"pdf bytes"))
        with pytest.raises(APIError) as error:
            await _validate_upload(upload, Settings())

        assert error.value.status_code == 400

    def test_upload_too_large(self, client):
        """POST /api/v1/documents/upload over MAX_UPLOAD_SIZE_MB → 413."""
        from backend.app.core.config import get_settings

        big_data = b"x" * (get_settings().max_upload_size_bytes + 1)
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("huge.pdf", big_data, "application/pdf")},
        )
        assert response.status_code == 413

    def test_upload_valid_pdf_returns_201(self, client, mock_upload_pipeline):
        """POST /api/v1/documents/upload with valid PDF → 201 CREATED.

        Phase 2: upload validates file, inserts document record, calls
        rag_engine.ingest_document, and returns the stored document with
        status='completed' (or 'failed' if ingestion errors out).
        """
        fake_pdf = BytesIO(b"%PDF-1.7 mocked upload")
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.pdf", fake_pdf, "application/pdf")},
        )
        # Phase 2: successful upload returns 201 with DocumentResponse
        assert response.status_code == 201
        body = response.json()
        # Verify DocumentResponse structure
        assert "id" in body
        assert "filename" in body
        assert "file_path" in body
        assert "status" in body
        assert "created_at" in body
        assert "updated_at" in body
        assert body["status"] == "completed"
        # Verify id is a valid UUID
        UUID(body["id"])
        assert mock_upload_pipeline["content"] == b"%PDF-1.7 mocked upload"
        assert mock_upload_pipeline["ingested"][0] == UUID(body["id"])

    def test_upload_filename_cannot_escape_managed_directory(
        self, client, mock_upload_pipeline, tmp_path
    ):
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("../outside.pdf", b"%PDF-1.7", "application/pdf")},
        )

        assert response.status_code == 201
        stored_path = Path(mock_upload_pipeline["ingested"][1])
        assert stored_path.parent == tmp_path / "uploads"
        assert stored_path.name.startswith(f"{response.json()['id']}_")

    def test_upload_valid_pdf_successful_ingestion(self, client, mock_upload_pipeline):
        """POST /api/v1/documents/upload with valid PDF → document status 'completed'.

        Phase 2: after successful ingestion, document status should be 'completed'.
        The test verifies the upload endpoint returns the document with completed status.
        """
        fake_pdf = BytesIO(b"%PDF-1.7 mocked upload")
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.pdf", fake_pdf, "application/pdf")},
        )
        assert response.status_code == 201
        body = response.json()
        # After successful ingestion, status should be 'completed'
        assert body["status"] == "completed"
        # Verify all required fields present
        assert body["filename"] == "test.pdf"
        assert body["file_path"] is not None
        assert UUID(body["id"]) is not None

    def test_upload_runs_real_ingestion_with_mocked_database(self, client, monkeypatch):
        import fitz

        from backend.app.api.v1.endpoints import documents as endpoint
        from rag_engine.config import RAGSettings
        from rag_engine.ingest import EMBEDDING_MODEL
        from rag_engine.interfaces import configure_rag_engine

        class FakeDocuments:
            def __init__(self):
                self.statuses = []

            def update_status(self, document_id, status):
                self.statuses.append((document_id, status))
                return True

        class FakeChunkStore:
            def __init__(self):
                self.chunks = []

            def store_chunks(self, chunks):
                self.chunks.extend(chunks)

        documents = FakeDocuments()
        chunk_store = FakeChunkStore()
        configure_rag_engine(
            documents=documents,
            chunk_store=chunk_store,
            settings=RAGSettings(chunk_size=128, chunk_overlap=0),
        )
        monkeypatch.setattr(
            endpoint,
            "store_document",
            lambda **_kwargs: None,
        )
        monkeypatch.setattr(
            "rag_engine.ingest.embed_texts",
            lambda texts: [[0.0] * 384 for _ in texts],
        )

        pdf = fitz.open()
        page = pdf.new_page()
        page.insert_text(
            (72, 72), "This PDF travels through the upload and ingestion pipeline."
        )
        pdf_bytes = pdf.tobytes()
        pdf.close()

        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("real.pdf", pdf_bytes, "application/pdf")},
        )

        assert response.status_code == 201
        assert response.json()["status"] == "completed"
        assert documents.statuses == [
            (UUID(response.json()["id"]), "processing"),
            (UUID(response.json()["id"]), "completed"),
        ]
        assert len(chunk_store.chunks) == 1
        assert chunk_store.chunks[0]["document_id"] == UUID(response.json()["id"])
        assert "upload and ingestion pipeline" in chunk_store.chunks[0]["content"]
        assert chunk_store.chunks[0]["embedding_model"] == EMBEDDING_MODEL

    def test_upload_db_unavailable_501(self, monkeypatch, client):
        """POST /api/v1/documents/upload when DB not configured → 501.

        Phase 2: if psycopg is not installed or DATABASE_URL is not set,
        the upload endpoint gracefully returns 501 rather than crashing.
        """
        from database.data_access import DatabaseNotConfiguredError

        def mock_store_document(document_id, filename, file_path, status):
            raise DatabaseNotConfiguredError("psycopg not installed")

        monkeypatch.setattr(document_endpoint, "store_document", mock_store_document)
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.pdf", b"%PDF-1.7", "application/pdf")},
        )

        assert response.status_code == 501
        assert response.json()["code"] == "NOT_IMPLEMENTED"

    def test_upload_ingestion_failure_returns_failed(self, monkeypatch, client):
        """POST /api/v1/documents/upload with ingestion failure → status='failed'.

        Phase 2: if rag_engine.ingest_document raises IngestionError,
        the document remains registered with status 'failed'.
        """
        # This test verifies the ingestion error path in the upload endpoint.
        # The code in documents.py already handles IngestionError by
        # returning DocumentResponse with status='failed'.
        # Full integration would require a real PDF and ingestion pipeline.
        from rag_engine.interfaces import IngestionError

        monkeypatch.setattr(document_endpoint, "store_document", lambda **_kwargs: None)

        def fail_ingestion(_document_id, _file_path):
            raise IngestionError("unusable PDF")

        monkeypatch.setattr(document_endpoint, "ingest_document", fail_ingestion)
        monkeypatch.setattr(
            document_endpoint,
            "db_delete_document",
            lambda *_args: pytest.fail("failed documents must not be deleted"),
        )
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("test.pdf", b"%PDF-1.7", "application/pdf")},
        )

        assert response.status_code == 201
        assert response.json()["status"] == "failed"


class TestUploadValidation:
    """Upload validation edge cases."""

    def test_upload_accepted_file_types(self, client, mock_upload_pipeline):
        """Only PDF files with correct MIME type and extension are accepted."""
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("accepted.pdf", b"%PDF-1.7", "application/pdf")},
        )
        assert response.status_code == 201

    def test_upload_respects_size_limit(self, client):
        """Files exceeding MAX_UPLOAD_SIZE_MB are rejected with 413."""
        data = b"x" * (get_settings().max_upload_size_bytes + 1)
        response = client.post(
            "/api/v1/documents/upload",
            files={"file": ("too-large.pdf", data, "application/pdf")},
        )
        assert response.status_code == 413
