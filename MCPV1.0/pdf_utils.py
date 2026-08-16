"""
PDF text extraction helper.

v0.1 uses `pypdf` (pure-Python, no system dependencies) for a "good enough"
best-effort text extraction. This works well for text-based PDFs but will
produce poor or empty results for scanned/image-only PDFs, since it does
not perform OCR.

To extend later:
  - Swap in `pdfplumber` for better layout-aware extraction and table support.
  - Add OCR (e.g. `pytesseract` + `pdf2image`) for scanned documents.
  - Cache extracted text alongside the PDF to avoid re-parsing on every call
    (this module intentionally does NOT cache; caching is handled by the
    caller in server.py so it can key on file mtime).
"""
from pathlib import Path


def extract_pdf_text(path: Path) -> str:
    """Best-effort extraction of plain text from a PDF file.

    Args:
        path: Absolute path to the PDF file (already sandbox-validated by
            the caller -- this function does no path safety checks itself).

    Returns:
        The extracted text, with a "--- Page N ---" separator between
        pages, or a bracketed "[...]" message describing why extraction
        was not possible (missing dependency, corrupt file, no text, etc).
        Errors are returned as strings rather than raised, so a single
        unreadable PDF does not crash a batch operation like search_docs.
    """
    try:
        from pypdf import PdfReader
    except ImportError:
        return (
            "[PDF extraction unavailable: the optional 'pypdf' package is not "
            "installed. Run: pip install pypdf]"
        )

    try:
        reader = PdfReader(str(path))
    except Exception as e:
        return f"[Error opening PDF '{path.name}': {e}]"

    if getattr(reader, "is_encrypted", False):
        try:
            reader.decrypt("")  # try an empty password, common for "locked but not really" PDFs
        except Exception:
            return f"[Error: PDF '{path.name}' is password-protected and could not be opened.]"

    text_parts = []
    for i, page in enumerate(reader.pages):
        try:
            text = page.extract_text() or ""
        except Exception as e:
            text = f"[Error extracting page {i + 1}: {e}]"
        if text.strip():
            text_parts.append(f"--- Page {i + 1} ---\n{text.strip()}")

    if not text_parts:
        return (
            f"[No extractable text found in '{path.name}'. It may be a scanned "
            "image PDF, which requires OCR (not yet supported in v0.1).]"
        )

    return "\n\n".join(text_parts)
