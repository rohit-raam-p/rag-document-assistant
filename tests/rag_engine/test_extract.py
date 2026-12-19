"""PDF extraction error tests."""

import pytest

from rag_engine.extract import extract_text
from rag_engine.interfaces import IngestionError


def test_extract_text_missing_file_raises_ingestion_error(tmp_path):
    missing_file = tmp_path / "missing.pdf"

    with pytest.raises(IngestionError, match="File not found"):
        extract_text(str(missing_file))
