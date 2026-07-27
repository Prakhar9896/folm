"""
DOCX extractor using python-docx.
Extracts paragraph text in document order, preserving headings and body text.
"""

import logging

from docx import Document
from docx.oxml.ns import qn

from app.extractor.base import BaseExtractor, ExtractionError

logger = logging.getLogger(__name__)


class DocxExtractor(BaseExtractor):

    def can_handle(self, extension: str, mime_type: str | None) -> bool:
        return extension == "docx" or mime_type in (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            "application/msword",
        )

    def extract(self, path: str) -> str:
        try:
            doc = Document(path)
        except Exception as exc:
            raise ExtractionError(f"Cannot open DOCX: {path}: {exc}") from exc

        try:
            paragraphs = [
                para.text.strip()
                for para in doc.paragraphs
                if para.text.strip()
            ]
            # Also extract text from tables
            for table in doc.tables:
                for row in table.rows:
                    row_text = " | ".join(
                        cell.text.strip() for cell in row.cells if cell.text.strip()
                    )
                    if row_text:
                        paragraphs.append(row_text)
        except Exception as exc:
            raise ExtractionError(f"DOCX read error: {path}: {exc}") from exc

        return "\n\n".join(paragraphs)
