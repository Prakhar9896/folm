"""
Extractor registry.
Maps file extension / MIME type to the appropriate extractor.
Order matters — more specific extractors are checked before the catch-all TextExtractor.
"""

from app.extractor.base import BaseExtractor
from app.extractor.docx_extractor import DocxExtractor
from app.extractor.pdf_extractor import PDFExtractor
from app.extractor.pptx_extractor import PptxExtractor
from app.extractor.text_extractor import TextExtractor

# Priority order: specific formats first, plain text last
_EXTRACTORS: list[BaseExtractor] = [
    PDFExtractor(),
    DocxExtractor(),
    PptxExtractor(),
    TextExtractor(),   # most permissive — must be last
]


def get_extractor(extension: str, mime_type: str | None) -> BaseExtractor | None:
    """
    Return the first extractor that can handle the given file type.
    Returns None for binary formats with no text content (images, executables, etc.).
    """
    ext = (extension or "").lower().lstrip(".")
    for extractor in _EXTRACTORS:
        if extractor.can_handle(ext, mime_type):
            return extractor
    return None
