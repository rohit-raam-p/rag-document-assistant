"""Unit tests for PDF ingestion orchestration."""

from uuid import uuid4

import pytest

import rag_engine.ingest as ingest
from rag_engine.config import RAGSettings
from rag_engine.interfaces import (
    IngestionError,
    configure_rag_engine,
    ingest_document,
    reset_rag_dependencies,
)


class FakeDocuments:
    def __init__(self):
        self.statuses = []

    def update_status(self, document_id, status):
        self.statuses.append((document_id, status))
        return True


class FakeChunkStore:
    def __init__(self):
        self.chunks = None
        self.error = None
        self.persist_before_error = False

    def store_chunks(self, chunks):
        if self.error is not None:
            if self.persist_before_error:
                self.chunks = list(chunks[:1])
            raise self.error
        self.chunks = list(chunks)


@pytest.fixture
def ingestion_dependencies(monkeypatch):
    documents = FakeDocuments()
    chunk_store = FakeChunkStore()
    configure_rag_engine(
        chunk_store=chunk_store,
        documents=documents,
        settings=RAGSettings(chunk_size=64, chunk_overlap=0),
    )
    monkeypatch.setattr(
        ingest,
        "extract_text",
        lambda _path: [
            {"page_number": 1, "text": "Text from page one."},
            {"page_number": 2, "text": "Text from page two."},
        ],
    )
    monkeypatch.setattr(
        ingest,
        "embed_texts",
        lambda texts: [[float(index)] + [0.0] * 383 for index, _ in enumerate(texts)],
    )
    yield documents, chunk_store
    reset_rag_dependencies()


def test_ingestion_persists_page_metadata_and_document_wide_indices(
    ingestion_dependencies,
):
    documents, chunk_store = ingestion_dependencies
    document_id = uuid4()

    result = ingest_document(document_id, "stored.pdf")

    assert result == 2
    assert documents.statuses == [
        (document_id, "processing"),
        (document_id, "completed"),
    ]
    assert [
        (
            chunk["document_id"],
            chunk["page_number"],
            chunk["chunk_index"],
            chunk["content"],
        )
        for chunk in chunk_store.chunks
    ] == [
        (document_id, 1, 0, "Text from page one."),
        (document_id, 2, 1, "Text from page two."),
    ]
    assert all(len(chunk["embedding"]) == 384 for chunk in chunk_store.chunks)
    assert all(
        chunk["embedding_model"] == ingest.EMBEDDING_MODEL
        for chunk in chunk_store.chunks
    )


def test_real_pdf_ingestion_with_mocked_embedding_and_database(
    ingestion_dependencies, monkeypatch, tmp_path
):
    _, chunk_store = ingestion_dependencies
    import fitz
    from rag_engine.extract import extract_text as extract_pdf_text

    pdf_path = tmp_path / "ingestion-test.pdf"
    pdf = fitz.open()
    page = pdf.new_page()
    page.insert_text(
        (72, 72),
        "A real PDF page is extracted, chunked, embedded, and persisted. " * 3,
    )
    pdf.save(pdf_path)
    pdf.close()
    monkeypatch.setattr(ingest, "extract_text", extract_pdf_text)
    document_id = uuid4()

    count = ingest_document(document_id, str(pdf_path))

    assert count > 0
    assert chunk_store.chunks
    assert all(chunk["document_id"] == document_id for chunk in chunk_store.chunks)
    assert "real PDF page is extracted" in chunk_store.chunks[0]["content"]


def test_empty_extracted_pages_mark_document_failed(
    ingestion_dependencies, monkeypatch
):
    documents, _ = ingestion_dependencies
    monkeypatch.setattr(
        ingest, "extract_text", lambda _path: [{"page_number": 1, "text": "  "}]
    )
    document_id = uuid4()

    with pytest.raises(IngestionError, match="no usable text chunks"):
        ingest_document(document_id, "stored.pdf")

    assert documents.statuses == [
        (document_id, "processing"),
        (document_id, "failed"),
    ]


@pytest.mark.parametrize(
    ("stage", "failure"),
    [
        ("extraction", RuntimeError("PDF extraction failed")),
        ("chunking", ValueError("chunking failed")),
        ("embedding", RuntimeError("embedding failed")),
        ("persistence", RuntimeError("database write failed")),
    ],
)
def test_pipeline_failures_preserve_cause_and_mark_document_failed(
    ingestion_dependencies, monkeypatch, stage, failure
):
    documents, chunk_store = ingestion_dependencies

    def fail(*_args, **_kwargs):
        raise failure

    if stage == "extraction":
        monkeypatch.setattr(ingest, "extract_text", fail)
    elif stage == "chunking":
        monkeypatch.setattr(ingest, "chunk_text", fail)
    elif stage == "embedding":
        monkeypatch.setattr(ingest, "embed_texts", fail)
    else:
        chunk_store.error = failure

    document_id = uuid4()
    with pytest.raises(IngestionError) as error:
        ingest_document(document_id, "stored.pdf")

    assert error.value.__cause__ is failure
    assert documents.statuses == [
        (document_id, "processing"),
        (document_id, "failed"),
    ]
    assert not any(status == "completed" for _, status in documents.statuses)


def test_partially_persisted_chunks_leave_document_failed(ingestion_dependencies):
    documents, chunk_store = ingestion_dependencies
    chunk_store.error = RuntimeError("second chunk insert failed")
    chunk_store.persist_before_error = True
    document_id = uuid4()

    with pytest.raises(IngestionError, match="second chunk insert failed"):
        ingest_document(document_id, "stored.pdf")

    assert len(chunk_store.chunks) == 1
    assert documents.statuses == [
        (document_id, "processing"),
        (document_id, "failed"),
    ]


def test_interface_ingestion_entry_point_delegates_to_pipeline(ingestion_dependencies):
    _, chunk_store = ingestion_dependencies
    document_id = uuid4()

    assert ingest_document(document_id, "stored.pdf") == 2
    assert len(chunk_store.chunks) == 2
