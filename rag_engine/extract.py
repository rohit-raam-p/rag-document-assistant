"""PDF text extraction with PyMuPDF.

Authoritative contract: docs/rag/RAG_WORKFLOW_CONTRACT.md.
Phase 2: implement PyMuPDF extraction, page boundaries, and error handling.
"""

from __future__ import annotations

import os

import fitz  # PyMuPDF

from rag_engine.interfaces import IngestionError


def extract_text(file_path: str) -> list[dict]:
    """Extract page-level text from a PDF with PyMuPDF.

    Args:
        file_path: Path to an existing PDF on local disk.
            Callers (backend) are responsible for validating content type and size
            *before* calling.

    Returns:
        One dict per page (in page order) with keys:
            - ``page_number``: 1-based
            - ``text``: extracted text (may be ``""`` for pages without a text layer)

    Raises:
        IngestionError: If the file is missing, not a PDF, encrypted, or yields
            no extractable text at all (scanned/image-only PDF - OCR is out of
            scope; fail loudly rather than silently ingesting nothing).

    Phase 2 notes:
        * ``fitz.open`` + ``page.get_text("text")``; close the document in a
          ``finally`` block.
        * CPU-bound: the caller must run this in a thread pool
          (``starlette.concurrency.run_in_threadpool``) - never on the event loop.
        * Do not log page text (``docs/rag`` security note).
    """
    if not os.path.isfile(file_path):
        raise IngestionError(f"File not found: {file_path}")

    # Validate that the file has a .pdf extension or valid PDF header
    lower = file_path.lower()
    if not lower.endswith(".pdf"):
        raise IngestionError(f"Not a PDF file: {file_path}")

    doc = None
    try:
        doc = fitz.open(file_path)
        # Check if the document has any text at all
        total_text = ""
        for page_num in range(len(doc)):
            page = doc[page_num]
            total_text += page.get_text("text")

        if not total_text.strip():
            # No extractable text at all — this is typical for scanned/image-only PDFs
            raise IngestionError(
                f"No extractable text in PDF: {file_path}. "
                "This PDF appears to be scanned or image-only; OCR is out of scope."
            )

        # Extract per-page text
        pages = []
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text("text")
            pages.append({"page_number": page_num + 1, "text": text})

        return pages

    except Exception as exc:
        raise IngestionError(
            f"Failed to extract text from PDF {file_path}: {exc}"
        ) from exc
    finally:
        if doc is not None:
            doc.close()
