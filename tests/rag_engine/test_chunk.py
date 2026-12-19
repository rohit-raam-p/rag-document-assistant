import pytest
from uuid import uuid4

from rag_engine.chunk import chunk_text
from rag_engine.config import RAGConfigError, RAGSettings


def test_configured_overlap_is_repeated_at_chunk_boundaries():
    text = "abcdefgh " * 40

    chunks = chunk_text(
        text,
        document_id=uuid4(),
        page_number=1,
        chunk_size=64,
        overlap=12,
    )

    assert len(chunks) > 1
    for previous, current in zip(chunks, chunks[1:]):
        assert previous["content"][-12:] == current["content"][:12]


def test_chunk_overlap_must_not_exceed_half_the_chunk_size():
    with pytest.raises(ValueError, match="must not exceed half"):
        chunk_text(
            "x" * 100,
            document_id=uuid4(),
            page_number=1,
            chunk_size=64,
            overlap=33,
        )

    with pytest.raises(RAGConfigError, match="must not exceed half"):
        RAGSettings(chunk_size=64, chunk_overlap=33)
