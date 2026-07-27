"""
Filesystem Scanner — Pure metadata collection. No DB, no AI.

Responsibilities:
  - Traverse directories recursively
  - Collect per-file and per-folder metadata from the OS
  - Return structured results to the scan service

Non-responsibilities (enforced):
  - Does NOT touch the database
  - Does NOT generate embeddings
  - Does NOT call the LLM

Pipeline position:
  Filesystem → Scanner → ScanResult → ScanService → Database
"""

import ctypes
import hashlib
import logging
import mimetypes
import os
import platform
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger(__name__)

_IS_WINDOWS = platform.system() == "Windows"

# Windows file attribute constants
_FILE_ATTRIBUTE_HIDDEN = 0x2
_FILE_ATTRIBUTE_SYSTEM = 0x4


# ── Data Structures ───────────────────────────────────────────────────────────

@dataclass
class FolderMetadata:
    name: str
    absolute_path: str
    parent_path: str | None  # None only for the scan root itself


@dataclass
class FileMetadata:
    name: str
    extension: str | None          # lowercase, no leading dot, e.g. "pdf"
    absolute_path: str
    folder_path: str               # absolute_path of the containing folder
    size: int | None               # bytes
    mime_type: str | None
    hash: str | None               # SHA-256 hex digest
    fs_created_at: datetime | None # ctime (creation on Windows, metadata on Unix)
    fs_modified_at: datetime | None
    accessed_at: datetime | None
    is_hidden: bool
    is_system: bool


@dataclass
class ScanResult:
    root_path: str
    folders: list[FolderMetadata] = field(default_factory=list)
    files: list[FileMetadata] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


# ── Internal helpers ──────────────────────────────────────────────────────────

def _ts_to_utc(ts: float) -> datetime:
    """Convert a POSIX timestamp (float) to a timezone-aware UTC datetime."""
    return datetime.fromtimestamp(ts, tz=timezone.utc)


def _win_attributes(path: str) -> int:
    """Return Windows file attributes bitmask, or 0 on failure."""
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(path)
        return attrs if attrs != -1 else 0
    except Exception:
        return 0


def _is_hidden(path: str, name: str) -> bool:
    if _IS_WINDOWS:
        return bool(_win_attributes(path) & _FILE_ATTRIBUTE_HIDDEN)
    return name.startswith(".")


def _is_system(path: str) -> bool:
    if _IS_WINDOWS:
        return bool(_win_attributes(path) & _FILE_ATTRIBUTE_SYSTEM)
    return False


def _hash_file(path: str) -> str | None:
    """
    Compute SHA-256 digest of a file's contents.
    Reads in 64 KB chunks to handle arbitrarily large files.
    Returns None if the file cannot be read.
    """
    try:
        sha256 = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65_536), b""):
                sha256.update(chunk)
        return sha256.hexdigest()
    except OSError as exc:
        logger.debug(f"Cannot hash {path!r}: {exc}")
        return None


def _mime_type(path: str) -> str | None:
    mime, _ = mimetypes.guess_type(path, strict=False)
    return mime


def _collect_file(
    file_path: str, 
    folder_path: str, 
    existing_files: dict | None = None
) -> FileMetadata | None:
    """
    Gather all metadata for a single file.
    Returns None if the file is inaccessible.
    """
    try:
        stat = os.stat(file_path)
    except OSError as exc:
        logger.warning(f"Cannot stat {file_path!r}: {exc}")
        return None

    name = os.path.basename(file_path)
    _, raw_ext = os.path.splitext(name)
    extension = raw_ext.lstrip(".").lower() or None

    mtime = _ts_to_utc(stat.st_mtime)
    size = stat.st_size

    # Check if we can reuse the existing hash from DB
    file_hash = None
    if existing_files and file_path in existing_files:
        db_hash, db_mtime, db_size = existing_files[file_path]
        # Check mtime tolerance (1 second) and size match
        if db_mtime and abs((db_mtime - mtime).total_seconds()) <= 1.0 and db_size == size:
            file_hash = db_hash

    if file_hash is None:
        file_hash = _hash_file(file_path)

    return FileMetadata(
        name=name,
        extension=extension,
        absolute_path=file_path,
        folder_path=folder_path,
        size=size,
        mime_type=_mime_type(file_path),
        hash=file_hash,
        fs_created_at=_ts_to_utc(stat.st_ctime),   # creation time on Windows
        fs_modified_at=mtime,
        accessed_at=_ts_to_utc(stat.st_atime),
        is_hidden=_is_hidden(file_path, name),
        is_system=_is_system(file_path),
    )


# ── Public API ────────────────────────────────────────────────────────────────

def scan_directory(root_path: str, existing_files: dict | None = None) -> ScanResult:
    """
    Recursively traverse root_path and collect metadata for every
    folder and file found.

    Folders are guaranteed to appear in top-down order (parents before
    children), so the scan service can safely resolve parent IDs as it
    processes the list.

    Errors (permission denied, missing paths) are collected in
    ScanResult.errors and never raise exceptions.
    """
    result = ScanResult(root_path=root_path)

    root = Path(root_path).resolve()
    if not root.exists():
        result.errors.append(f"Root path does not exist: {root_path}")
        return result
    if not root.is_dir():
        result.errors.append(f"Root path is not a directory: {root_path}")
        return result

    # Add the root folder itself (parent_path=None)
    result.folders.append(
        FolderMetadata(
            name=root.name,
            absolute_path=str(root),
            parent_path=None,
        )
    )

    def _on_error(exc: OSError) -> None:
        result.errors.append(str(exc))
        logger.warning(f"Scanner error: {exc}")

    EXCLUDE_DIRS = {
        ".git", "node_modules", "venv", ".venv", "__pycache__", 
        "target", "dist", "build", ".next", ".astro", ".idea", 
        ".vscode", "storage", ".qdrant"
    }

    for dirpath, dirnames, filenames in os.walk(
        str(root), topdown=True, onerror=_on_error
    ):
        # Prune excluded directories in-place so os.walk does not descend into them
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        # Collect sub-folders (encountered while visiting their parent)
        for dirname in dirnames:
            folder_abs = os.path.join(dirpath, dirname)
            result.folders.append(
                FolderMetadata(
                    name=dirname,
                    absolute_path=folder_abs,
                    parent_path=dirpath,
                )
            )

        # Collect files in the current directory
        for filename in filenames:
            file_path = os.path.join(dirpath, filename)
            meta = _collect_file(file_path, dirpath, existing_files)
            if meta:
                result.files.append(meta)
            else:
                result.errors.append(f"Skipped: {file_path}")

    logger.info(
        f"Scan traversal complete: {root_path} | "
        f"folders={len(result.folders)} files={len(result.files)} "
        f"errors={len(result.errors)}"
    )
    return result
