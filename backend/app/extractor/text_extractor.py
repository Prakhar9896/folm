"""
Plain-text extractor.
Handles any file whose content is human-readable text.
Tries multiple encodings to handle files from different locales.
"""

import logging

from app.extractor.base import BaseExtractor, ExtractionError

logger = logging.getLogger(__name__)

# Extensions that are always plain text
_TEXT_EXTENSIONS: frozenset[str] = frozenset({
    "txt", "md", "rst", "log", "csv", "tsv",
    # Code
    "py", "js", "ts", "jsx", "tsx", "mjs", "cjs",
    "java", "c", "cpp", "h", "hpp", "cs", "go",
    "rs", "kt", "swift", "rb", "php", "r", "m",
    "scala", "lua", "pl", "ex", "exs", "hs",
    # Config / data
    "json", "yaml", "yml", "toml", "ini", "cfg", "env",
    "xml", "html", "htm", "css", "scss", "sass", "less",
    "sql", "graphql", "proto",
    # Shell
    "sh", "bash", "zsh", "fish", "bat", "ps1", "psm1",
    # Docs
    "tex", "bib", "srt", "vtt", "nfo",
})

_ENCODINGS = ("utf-8", "utf-8-sig", "latin-1", "cp1252", "cp1251")


class TextExtractor(BaseExtractor):

    def can_handle(self, extension: str, mime_type: str | None) -> bool:
        if extension in _TEXT_EXTENSIONS:
            return True
        # Accept any MIME type that starts with text/ (e.g. text/plain, text/html)
        if mime_type and mime_type.startswith("text/"):
            return True
        return False

    def extract(self, path: str) -> str:
        for encoding in _ENCODINGS:
            try:
                with open(path, "r", encoding=encoding, errors="strict") as fh:
                    return fh.read()
            except UnicodeDecodeError:
                continue
            except OSError as exc:
                raise ExtractionError(f"Cannot read file: {path}: {exc}") from exc

        raise ExtractionError(
            f"Could not decode {path!r} with any supported encoding: {_ENCODINGS}"
        )
