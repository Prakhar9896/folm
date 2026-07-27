"""
Query Tools for LLM Function Calling.
These functions are wrapped as tools for the LLM to access the database
and vector store.
"""

import logging
import uuid
from datetime import datetime, timezone, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.file import File
from app.database.models.folder import Folder
from app.database.models.chunk import Chunk
from app.services.embedding_service import embed_texts
from app.services.qdrant_service import get_qdrant_service

logger = logging.getLogger(__name__)


def _normalize_folder_filter(stmt, folder_path: str):
    """
    Apply a folder-path prefix filter that works regardless of whether
    the database stores Windows backslash paths or forward-slash paths.
    Normalises both the stored path and the filter value to forward-slash
    for a case-insensitive LIKE comparison.
    """
    fp = folder_path.replace("\\", "/").rstrip("/") + "/"
    # Replace backslashes in the stored path with forward slashes at the SQL level
    normalised_path = func.replace(File.absolute_path, "\\", "/")
    return stmt.where(normalised_path.ilike(f"{fp}%"))


def search_semantic(query: str, limit: int = 5, db: Session = None) -> list[dict[str, Any]]:
    """
    Search document contents semantically using Qdrant vector similarity.
    Returns matched chunks along with their parent file names and paths.
    """
    if not db:
        raise ValueError("Database session required for semantic search")

    logger.info(f"[Tool: semantic_search] Query: {query!r}")
    try:
        # Embed user query
        vectors = embed_texts([query])
        if not vectors:
            return []
        query_vector = vectors[0]

        # Search Qdrant
        qdrant = get_qdrant_service()
        results = qdrant.search(query_vector, limit=limit)

        if not results:
            return []

        # Fetch Chunk and File metadata from Postgres
        chunk_ids = [uuid.UUID(r["chunk_id"]) for r in results]
        stmt = (
            select(Chunk)
            .join(File, Chunk.file_id == File.id)
            .where(Chunk.id.in_(chunk_ids))
        )
        chunks = {c.id: c for c in db.scalars(stmt).all()}

        # Format results preserving similarity order
        formatted = []
        for r in results:
            cid = uuid.UUID(r["chunk_id"])
            chunk = chunks.get(cid)
            if chunk and not chunk.file.is_deleted:
                formatted.append({
                    "score": r["score"],
                    "file_name": chunk.file.name,
                    "absolute_path": chunk.file.absolute_path,
                    "content": chunk.content,
                    "chunk_index": chunk.chunk_index,
                })
        return formatted

    except Exception as exc:
        logger.error(f"Error in search_semantic: {exc}", exc_info=True)
        return [{"error": str(exc)}]


def search_metadata(
    name_pattern: str | None = None,
    extension: str | None = None,
    folder_path: str | None = None,
    min_size: int | None = None,
    max_size: int | None = None,
    modified_after: str | None = None,
    modified_before: str | None = None,
    db: Session = None,
) -> list[dict[str, Any]]:
    """
    Search files by metadata properties (name, extension, size, modified dates).
    Optionally scoped to a specific folder via folder_path prefix matching.
    Returns file names, paths, sizes, and timestamps.
    """
    if not db:
        raise ValueError("Database session required for metadata search")

    logger.info(
        f"[Tool: search_metadata] name={name_pattern}, ext={extension}, "
        f"folder={folder_path}, size={min_size}-{max_size}, "
        f"mod={modified_after} to {modified_before}"
    )

    try:
        stmt = select(File).where(File.is_deleted == False)  # noqa: E712

        if folder_path:
            stmt = _normalize_folder_filter(stmt, folder_path)

        if name_pattern:
            stmt = stmt.where(File.name.ilike(f"%{name_pattern}%"))
        if extension:
            if isinstance(extension, list):
                ext_list = [ext.lower().strip().lstrip(".") for ext in extension if ext]
                if ext_list:
                    stmt = stmt.where(File.extension.in_(ext_list))
            else:
                stmt = stmt.where(File.extension == extension.lower().strip().lstrip("."))

        if min_size is not None:
            stmt = stmt.where(File.size >= min_size)
        if max_size is not None:
            stmt = stmt.where(File.size <= max_size)

        if modified_after:
            dt = datetime.fromisoformat(modified_after.replace("Z", "+00:00"))
            stmt = stmt.where(File.fs_modified_at >= dt)
        if modified_before:
            dt = datetime.fromisoformat(modified_before.replace("Z", "+00:00"))
            stmt = stmt.where(File.fs_modified_at <= dt)

        # Limit to prevent overloading context
        stmt = stmt.order_by(File.fs_modified_at.desc()).limit(30)
        files = db.scalars(stmt).all()

        return [
            {
                "file_name": f.name,
                "absolute_path": f.absolute_path,
                "size_bytes": f.size,
                "fs_modified_at": f.fs_modified_at.isoformat() if f.fs_modified_at else None,
                "fs_created_at": f.fs_created_at.isoformat() if f.fs_created_at else None,
                "accessed_at": f.accessed_at.isoformat() if f.accessed_at else None,
            }
            for f in files
        ]

    except Exception as exc:
        logger.error(f"Error in search_metadata: {exc}", exc_info=True)
        return [{"error": str(exc)}]


def list_duplicates(
    folder_path: str | None = None,
    extension: str | None = None,
    db: Session = None,
) -> list[dict[str, Any]]:
    """
    Find duplicate files on the system by matching their content hash (SHA-256).
    Groups identical files together.

    Optional filters:
      - folder_path: restrict to files under this directory (prefix match).
      - extension: restrict to files with this extension (e.g. 'pdf').
    """
    if not db:
        raise ValueError("Database session required for duplicates check")

    logger.info(
        f"[Tool: list_duplicates] Finding duplicate groups "
        f"(folder={folder_path}, ext={extension})"
    )

    try:
        # Base filters applied to both the grouping query and the file fetch
        base_filters = [File.is_deleted == False, File.hash != None]  # noqa: E712

        if extension:
            ext_clean = extension.lower().strip().lstrip(".")
            base_filters.append(File.extension == ext_clean)

        # Group non-null hashes with count > 1
        dup_hashes_stmt = (
            select(File.hash, func.count(File.id).label("count"))
            .where(*base_filters)
        )
        if folder_path:
            fp = folder_path.replace("\\", "/").rstrip("/") + "/"
            normalised = func.replace(File.absolute_path, "\\", "/")
            dup_hashes_stmt = dup_hashes_stmt.where(normalised.ilike(f"{fp}%"))
        dup_hashes_stmt = (
            dup_hashes_stmt
            .group_by(File.hash)
            .having(func.count(File.id) > 1)
        )
        dup_groups = db.execute(dup_hashes_stmt).all()

        if not dup_groups:
            return []

        hashes = [row.hash for row in dup_groups]

        # Fetch all files that match these duplicate hashes (with same filters)
        files_stmt = (
            select(File)
            .where(File.hash.in_(hashes), *base_filters)
        )
        if folder_path:
            fp = folder_path.replace("\\", "/").rstrip("/") + "/"
            normalised = func.replace(File.absolute_path, "\\", "/")
            files_stmt = files_stmt.where(normalised.ilike(f"{fp}%"))
        files = db.scalars(files_stmt).all()

        # Group them in Python dict
        groups: dict[str, list[dict]] = {}
        for f in files:
            h = f.hash
            if h not in groups:
                groups[h] = []
            groups[h].append({
                "file_name": f.name,
                "absolute_path": f.absolute_path,
                "size_bytes": f.size,
                "fs_modified_at": f.fs_modified_at.isoformat() if f.fs_modified_at else None,
            })

        return [
            {
                "hash": h,
                "count": len(files_list),
                "files": files_list,
            }
            for h, files_list in groups.items()
        ]

    except Exception as exc:
        logger.error(f"Error in list_duplicates: {exc}", exc_info=True)
        return [{"error": str(exc)}]


def get_unused_folders(days: int = 365, db: Session = None) -> list[dict[str, Any]]:
    """
    Find folders that haven't been accessed (i.e. no files inside them accessed)
    for at least the specified number of days.
    """
    if not db:
        raise ValueError("Database session required for unused folders check")

    logger.info(f"[Tool: get_unused_folders] Checking folders unused for > {days} days")

    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)

        # Subquery to find the max accessed_at of files in each folder
        subq = (
            select(File.folder_id, func.max(File.accessed_at).label("last_access"))
            .where(File.is_deleted == False)  # noqa: E712
            .group_by(File.folder_id)
            .subquery()
        )

        # Query folders joining the subquery
        stmt = (
            select(Folder, subq.c.last_access)
            .join(subq, Folder.id == subq.c.folder_id)
            .where(Folder.is_deleted == False)  # noqa: E712
            .where(subq.c.last_access < cutoff)
            .order_by(subq.c.last_access.asc())
            .limit(20)
        )
        results = db.execute(stmt).all()

        return [
            {
                "folder_name": row.Folder.name,
                "absolute_path": row.Folder.absolute_path,
                "last_accessed_at": row.last_access.isoformat() if row.last_access else None,
            }
            for row in results
        ]

    except Exception as exc:
        logger.error(f"Error in get_unused_folders: {exc}", exc_info=True)
        return [{"error": str(exc)}]


def group_files(
    group_by: str = "extension",
    folder_path: str | None = None,
    extension: str | None = None,
    db: Session = None,
) -> list[dict[str, Any]]:
    """
    Group files by a chosen criterion and return summary counts + file lists.

    Supported group_by values:
      - 'extension': group by file extension (e.g. pdf, docx, py)
      - 'folder':    group by immediate parent folder
      - 'size':      group into size buckets (tiny/small/medium/large/huge)
      - 'month':     group by last-modified month (YYYY-MM)

    Optional filters:
      - folder_path: restrict to files under this directory.
      - extension: restrict to files with this extension.
    """
    if not db:
        raise ValueError("Database session required for group_files")

    VALID_GROUP_BY = {"extension", "folder", "size", "month"}
    if group_by not in VALID_GROUP_BY:
        return [{"error": f"Invalid group_by value '{group_by}'. Must be one of: {VALID_GROUP_BY}"}]

    logger.info(
        f"[Tool: group_files] group_by={group_by}, folder={folder_path}, ext={extension}"
    )

    try:
        stmt = select(File).where(File.is_deleted == False)  # noqa: E712

        if folder_path:
            stmt = _normalize_folder_filter(stmt, folder_path)
        if extension:
            ext_clean = extension.lower().strip().lstrip(".")
            stmt = stmt.where(File.extension == ext_clean)

        stmt = stmt.limit(500)  # cap to avoid overloading context
        files = db.scalars(stmt).all()

        if not files:
            return []

        # Build groups based on the chosen criterion
        groups: dict[str, list[dict]] = {}

        for f in files:
            if group_by == "extension":
                key = f.extension or "no_extension"
            elif group_by == "folder":
                # Extract immediate parent folder name from path
                parts = f.absolute_path.replace("\\", "/").rsplit("/", 1)
                key = parts[0] if len(parts) > 1 else "root"
            elif group_by == "size":
                size = f.size or 0
                if size < 1024:
                    key = "tiny (<1 KB)"
                elif size < 1024 * 1024:
                    key = "small (1 KB - 1 MB)"
                elif size < 10 * 1024 * 1024:
                    key = "medium (1 MB - 10 MB)"
                elif size < 100 * 1024 * 1024:
                    key = "large (10 MB - 100 MB)"
                else:
                    key = "huge (>100 MB)"
            elif group_by == "month":
                if f.fs_modified_at:
                    key = f.fs_modified_at.strftime("%Y-%m")
                else:
                    key = "unknown"
            else:
                key = "other"

            if key not in groups:
                groups[key] = []
            groups[key].append({
                "file_name": f.name,
                "absolute_path": f.absolute_path,
                "size_bytes": f.size,
                "extension": f.extension,
            })

        # Sort groups by count descending for readability
        return sorted(
            [
                {
                    "group": key,
                    "count": len(file_list),
                    "files": file_list[:10],  # limit per group to avoid huge payloads
                    "total_size_bytes": sum(fi.get("size_bytes") or 0 for fi in file_list),
                }
                for key, file_list in groups.items()
            ],
            key=lambda g: g["count"],
            reverse=True,
        )

    except Exception as exc:
        logger.error(f"Error in group_files: {exc}", exc_info=True)
        return [{"error": str(exc)}]


def delete_files_from_disk_and_db(paths: list[str], db: Session) -> dict:
    """
    Physically delete files from the disk, clean up their records from the
    database, and remove their vector entries from Qdrant.
    """
    import os
    from app.services.qdrant_service import get_qdrant_service

    logger.info(f"[Tool: delete_files] Deleting {len(paths)} files")
    deleted = []
    errors = []

    # 1. Fetch File records from DB to get their UUIDs
    files = db.query(File).filter(File.absolute_path.in_(paths)).all()
    file_ids = [str(f.id) for f in files]

    # 2. Delete Qdrant vectors in batch
    if file_ids:
        try:
            qdrant = get_qdrant_service()
            qdrant.delete_by_files(file_ids)
            logger.info(f"[Tool: delete_files] Deleted vectors for {len(file_ids)} files")
        except Exception as exc:
            logger.error(f"Failed to delete Qdrant vectors: {exc}", exc_info=True)

    # 3. Delete files from disk and PostgreSQL database
    for f in files:
        path = f.absolute_path
        try:
            # Delete physically from disk if exists
            if os.path.exists(path):
                os.remove(path)
                logger.info(f"[Tool: delete_files] Deleted physical file: {path}")

            # Delete from Database (chunks cascade delete automatically)
            db.delete(f)
            deleted.append(path)
        except Exception as exc:
            logger.error(f"Failed to delete file {path}: {exc}", exc_info=True)
            errors.append({"path": path, "error": str(exc)})

    db.commit()
    return {"deleted": deleted, "errors": errors}


def group_files_on_disk_and_db(paths: list[str], target_folder: str, db: Session) -> dict:
    """
    Natively group files by moving them to the target folder on disk,
    and updating their paths/folders in the database.
    """
    import os
    import shutil
    import uuid
    from app.database.models.file import File
    from app.database.models.folder import Folder

    logger.info(f"[Tool: group_files_natively] Moving {len(paths)} files to {target_folder}")
    moved = []
    errors = []

    # Ensure target folder exists on disk
    try:
        os.makedirs(target_folder, exist_ok=True)
    except Exception as exc:
        logger.error(f"Failed to create target folder {target_folder}: {exc}", exc_info=True)
        return {"moved": [], "errors": [{"path": target_folder, "error": f"Failed to create folder: {exc}"}]}

    # Resolve or create the Folder record in the database
    norm_target = os.path.abspath(target_folder).replace("\\", "/")
    folder_rec = db.query(Folder).filter(Folder.absolute_path.ilike(norm_target)).first()

    if not folder_rec:
        # We need a scan_root_id. Let's find it from the first file
        first_file = db.query(File).filter(File.absolute_path.in_(paths)).first()
        if first_file and first_file.folder:
            scan_root_id = first_file.folder.scan_root_id
            
            # Determine parent folder if any
            parent_path = os.path.dirname(norm_target).replace("\\", "/")
            parent_folder = db.query(Folder).filter(Folder.absolute_path.ilike(parent_path)).first()
            parent_id = parent_folder.id if parent_folder else None

            # Create the folder record
            folder_rec = Folder(
                id=uuid.uuid4(),
                scan_root_id=scan_root_id,
                parent_folder_id=parent_id,
                name=os.path.basename(norm_target),
                absolute_path=norm_target,
            )
            db.add(folder_rec)
            db.flush()

    # Move files and update database
    for path in paths:
        if not os.path.exists(path):
            errors.append({"path": path, "error": "File does not exist on disk."})
            continue

        filename = os.path.basename(path)
        dest_path = os.path.join(target_folder, filename)

        try:
            # Move physically
            shutil.move(path, dest_path)
            logger.info(f"Moved on disk: {path} -> {dest_path}")

            # Update DB record
            file_rec = db.query(File).filter(File.absolute_path == path).first()
            if file_rec:
                file_rec.absolute_path = dest_path.replace("\\", "/")
                if folder_rec:
                    file_rec.folder_id = folder_rec.id
                # Reset pipeline states to re-index/re-embed at new path
                file_rec.indexed = False
                file_rec.embedded = False
            
            moved.append({"src": path, "dest": dest_path})
        except Exception as exc:
            logger.error(f"Failed to move file {path} to {dest_path}: {exc}", exc_info=True)
            errors.append({"path": path, "error": str(exc)})

    db.commit()
    return {"moved": moved, "errors": errors}
