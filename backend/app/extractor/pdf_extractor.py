"""
PDF extractor using PyMuPDF (fitz).
Extracts text page-by-page, labelling each with [Page N] for LLM context.
"""

import logging

import fitz  # PyMuPDF

from app.extractor.base import BaseExtractor, ExtractionError

logger = logging.getLogger(__name__)


class PDFExtractor(BaseExtractor):

    def can_handle(self, extension: str, mime_type: str | None) -> bool:
        return extension == "pdf" or mime_type == "application/pdf"

    def extract(self, path: str) -> str:
        try:
            doc = fitz.open(path)
        except Exception as exc:
            raise ExtractionError(f"Cannot open PDF: {path}: {exc}") from exc

        pages: list[str] = []
        try:
            for i, page in enumerate(doc, start=1):
                text = page.get_text("text")  # plain text, preserves layout
                if text.strip():
                    pages.append(f"[Page {i}]\n{text.strip()}")
        except Exception as exc:
            raise ExtractionError(f"PDF read error: {path}: {exc}") from exc
        finally:
            doc.close()

        if not pages:
            logger.debug(f"PDF has no extractable text (scanned/image-only?): {path}")
            return ""

        return "\n\n".join(pages)
