"""
PowerPoint extractor using python-pptx.
Extracts text from every text frame on every slide.
Each slide is prefixed with [Slide N] so the LLM knows which content
belongs to which slide (e.g. "summarise slide 3 of that deck").
"""

import logging

from pptx import Presentation
from pptx.util import Pt

from app.extractor.base import BaseExtractor, ExtractionError

logger = logging.getLogger(__name__)


class PptxExtractor(BaseExtractor):

    def can_handle(self, extension: str, mime_type: str | None) -> bool:
        return extension in ("pptx", "ppt") or mime_type in (
            "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            "application/vnd.ms-powerpoint",
        )

    def extract(self, path: str) -> str:
        try:
            prs = Presentation(path)
        except Exception as exc:
            raise ExtractionError(f"Cannot open PPTX: {path}: {exc}") from exc

        slides: list[str] = []
        try:
            for i, slide in enumerate(prs.slides, start=1):
                texts: list[str] = []

                for shape in slide.shapes:
                    if not shape.has_text_frame:
                        continue
                    for para in shape.text_frame.paragraphs:
                        line = para.text.strip()
                        if line:
                            texts.append(line)

                # Also grab slide notes if present
                if slide.has_notes_slide:
                    notes_text = slide.notes_slide.notes_text_frame.text.strip()
                    if notes_text:
                        texts.append(f"[Notes] {notes_text}")

                if texts:
                    slides.append(f"[Slide {i}]\n" + "\n".join(texts))

        except Exception as exc:
            raise ExtractionError(f"PPTX read error: {path}: {exc}") from exc

        return "\n\n".join(slides)
