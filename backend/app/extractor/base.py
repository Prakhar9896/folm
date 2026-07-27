"""
Base extractor interface.
Every concrete extractor implements can_handle() and extract().
"""

from abc import ABC, abstractmethod


class ExtractionError(Exception):
    """Raised when text extraction fails unrecoverably (corrupt file, wrong format, etc.)."""
    pass


class BaseExtractor(ABC):
    """Abstract base for all file-type extractors."""

    @abstractmethod
    def can_handle(self, extension: str, mime_type: str | None) -> bool:
        """
        Return True if this extractor supports the given file type.
        extension — lowercase, no leading dot (e.g. 'pdf', 'docx')
        mime_type — may be None if not detected
        """
        ...

    @abstractmethod
    def extract(self, path: str) -> str:
        """
        Read the file at path and return all extractable text.
        Returns an empty string if the file has no text content.
        Raises ExtractionError on unrecoverable failures.
        """
        ...
