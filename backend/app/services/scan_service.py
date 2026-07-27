"""
Scan Service — Orchestrates the full scan pipeline.

Responsibilities:
  1. Ensure a ScanRoot exists for the given path
  2. Create a ScanHistory record (status=running)
  3. Call the scanner (pure filesystem traversal)
  4. Bulk-load existing DB state into memory
  5. Upsert folders (top-down, parents before children)
  6. Upsert files (detect new vs modified)
  7. Mark deleted (anything in DB not seen on disk)
  8. Finalise ScanHistory (status=completed / failed)

Design notes:
  - All DB reads for existing state are done in ONE bulk query each (O(1) lookup via dict).
  - Folders are flushed before files to satisfy FK constraints.
  - A single db.commit() closes the transaction on success.
  - On failure, db.rollback() undoes scan data; history is updated to "failed".
"""

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy.orm import Session

from app.database.models.file import File
from app.database.models.folder import Folder
from app.database.models.scan_history import ScanHistory
from app.database.repositories import (
    FileRepository,
    FolderRepository,
    ScanHistoryRepository,
    ScanRootRepository,
)
from app.scanner.scanner import FileMetadata, ScanResult, scan_directory

logger = logging.getLogger(__name__)


# ── Public service functions ──────────────────────────────────────────────────

def create_scan_root(path: str, display_name: str | None, db: Session):
    """
    Register a new scan root.
    Idempotent — returns existing root if path is already registered.
    """
    repo = ScanRootRepository(db)
    existing = repo.get_by_path(path)
    if existing:
        return existing
    root = repo.create(path=path, display_name=display_name or Path(path).name)
    db.commit()
    db.refresh(root)
    return root


def list_scan_roots(db: Session):
    """Return all registered scan roots."""
    return ScanRootRepository(db).get_all()


def list_history(limit: int, db: Session):
    """Return the most recent scan history entries."""
    return ScanHistoryRepository(db).get_recent(limit=limit)


def trigger_scan(path: str, db: Session) -> ScanHistory:
    """
    Run a full filesystem scan on the given path and persist all metadata.

    This function is synchronous and blocking — FastAPI will run it in a
    thread pool automatically since the route handler is not async.
    """
    scan_root_repo = ScanRootRepository(db)
    folder_repo = FolderRepository(db)
    file_repo = FileRepository(db)
    history_repo = ScanHistoryRepository(db)

    # ── 1. Ensure scan root exists ────────────────────────────────────────────
    scan_root = scan_root_repo.get_by_path(path)
    if not scan_root:
        scan_root = scan_root_repo.create(
            path=path, display_name=Path(path).name
        )
        db.flush()

    # ── 2. Create scan history record ─────────────────────────────────────────
    started_at = datetime.now(timezone.utc)
    history = history_repo.create(
        scan_root_id=scan_root.id, started_at=started_at
    )
    db.commit()
    history_id = history.id  # safe reference before any potential rollback
    try:
        # ── 4. Bulk-load existing DB state into memory ────────────────────────
        # One query each → O(1) dict lookup for every folder/file
        existing_folders = folder_repo.get_all_as_dict(scan_root.id)
        existing_files = file_repo.get_all_as_dict(scan_root.id)

        # Create a cache of paths -> (hash, mtime, size) to avoid hashing unchanged files
        existing_files_cache = {
            path: (f.hash, f.fs_modified_at, f.size)
            for path, f in existing_files.items()
        }

        # ── 3. Filesystem traversal (optimized with cache) ────────────────────
        result: ScanResult = scan_directory(path, existing_files=existing_files_cache)

        # ── 5. Process folders (top-down — parents guaranteed before children) ─
        folder_id_by_path: dict[str, uuid.UUID] = {}
        new_folders = 0

        for fm in result.folders:
            if fm.absolute_path in existing_folders:
                # Already known — restore if soft-deleted
                f = existing_folders[fm.absolute_path]
                if f.is_deleted:
                    f.is_deleted = False
                folder_id_by_path[fm.absolute_path] = f.id
            else:
                # New folder — resolve parent from already-processed map
                parent_id = (
                    folder_id_by_path.get(fm.parent_path)
                    if fm.parent_path
                    else None
                )
                new_id = uuid.uuid4()
                db.add(
                    Folder(
                        id=new_id,
                        scan_root_id=scan_root.id,
                        parent_folder_id=parent_id,
                        name=fm.name,
                        absolute_path=fm.absolute_path,
                    )
                )
                folder_id_by_path[fm.absolute_path] = new_id
                new_folders += 1

        # Flush folders before files to satisfy FK constraints
        db.flush()

        # ── 6. Process files ──────────────────────────────────────────────────
        seen_file_paths: set[str] = set()
        new_files = 0
        modified_files = 0

        for fm in result.files:
            seen_file_paths.add(fm.absolute_path)

            folder_id = folder_id_by_path.get(fm.folder_path)
            if not folder_id:
                logger.warning(f"No folder record for file: {fm.absolute_path}")
                continue

            if fm.absolute_path in existing_files:
                existing = existing_files[fm.absolute_path]
                if _mtime_changed(existing.fs_modified_at, fm.fs_modified_at) or existing.is_deleted:
                    _update_file(existing, fm, folder_id)
                    modified_files += 1
            else:
                db.add(_build_file(fm, folder_id))
                new_files += 1

        # ── 7. Mark deleted (in DB but not seen on disk) ──────────────────────
        seen_folder_paths = {fm.absolute_path for fm in result.folders}
        deleted_folders = folder_repo.mark_deleted(scan_root.id, seen_folder_paths)
        deleted_files = file_repo.mark_deleted(scan_root.id, seen_file_paths)

        # ── 8. Finalise ───────────────────────────────────────────────────────
        scan_root.last_scan = datetime.now(timezone.utc)

        history.finished_at = datetime.now(timezone.utc)
        history.status = "completed"
        history.files_scanned = len(result.files)
        history.folders_scanned = len(result.folders)
        history.new_files = new_files
        history.modified_files = modified_files
        history.deleted_files = deleted_files

        db.commit()
        db.refresh(history)

        logger.info(
            f"[Scan complete] path={path!r} "
            f"new={new_files} modified={modified_files} "
            f"deleted={deleted_files} errors={len(result.errors)}"
        )

        return history

    except Exception as exc:
        db.rollback()
        # Re-fetch history (it was committed before the try block)
        failed = db.get(ScanHistory, history_id)
        if failed:
            failed.finished_at = datetime.now(timezone.utc)
            failed.status = "failed"
            db.commit()
        logger.error(f"[Scan failed] path={path!r}: {exc}", exc_info=True)
        raise


# ── Private helpers ───────────────────────────────────────────────────────────

def _mtime_changed(stored: datetime | None, current: datetime) -> bool:
    """
    Return True if the filesystem mtime has changed since the last scan.
    Uses a 1-second tolerance to absorb any floating-point rounding.
    """
    if stored is None:
        return True
    return abs((stored - current).total_seconds()) > 1.0


def _build_file(fm: FileMetadata, folder_id: uuid.UUID) -> File:
    """Construct a new File ORM object from scanner metadata."""
    return File(
        id=uuid.uuid4(),
        folder_id=folder_id,
        name=fm.name,
        extension=fm.extension,
        absolute_path=fm.absolute_path,
        size=fm.size,
        mime_type=fm.mime_type,
        hash=fm.hash,
        fs_created_at=fm.fs_created_at,
        fs_modified_at=fm.fs_modified_at,
        accessed_at=fm.accessed_at,
        is_hidden=fm.is_hidden,
        is_system=fm.is_system,
    )


def _update_file(existing: File, fm: FileMetadata, folder_id: uuid.UUID) -> None:
    """
    Update an existing File ORM object with fresh metadata.
    Also resets pipeline flags so the file gets re-indexed and re-embedded.
    """
    existing.folder_id = folder_id
    existing.size = fm.size
    existing.mime_type = fm.mime_type
    existing.hash = fm.hash
    existing.fs_created_at = fm.fs_created_at
    existing.fs_modified_at = fm.fs_modified_at
    existing.accessed_at = fm.accessed_at
    existing.is_hidden = fm.is_hidden
    existing.is_system = fm.is_system
    existing.is_deleted = False
    # Reset pipeline state — content has changed
    existing.indexed = False
    existing.embedded = False
