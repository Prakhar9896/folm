"""
Extraction Service — Orchestrates text extraction and chunking pipeline.

For every un-indexed file:
  1. Look up the appropriate extractor via the registry
  2. Extract raw text from disk
  3. Chunk the text (paragraph-aware, overlapping)
  4. Delete any stale chunks (from a previous extraction)
  5. Bulk-insert new Chunk records
  6. Mark file.indexed = True

Files whose type is not supported (images, executables, etc.) are also
marked indexed=True so they are never retried.

Files that raise ExtractionError stay indexed=False so they can be retried
after the user fixes the file or after a bug fix is deployed.
"""

import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.chunker.chunker import chunk_text
from app.database.models.chunk import Chunk
from app.database.models.file import File
from app.database.repositories.chunk_repository import ChunkRepository
from app.extractor.base import ExtractionError
from app.extractor.registry import get_extractor

logger = logging.getLogger(__name__)


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass
class ExtractionStats:
    files_processed: int = 0    # text extracted + chunks written
    chunks_created: int = 0
    files_skipped: int = 0      # unsupported type — marked indexed, no chunks
    files_errored: int = 0      # extraction failed — stays unindexed
    errors: list[str] = field(default_factory=list)


# ── Public service functions ──────────────────────────────────────────────────

def trigger_extraction(
    db: Session,
    file_ids: list[uuid.UUID] | None = None,
) -> ExtractionStats:
    """
    Run text extraction and chunking on all un-indexed files.

    If file_ids is provided, only those specific files are processed.
    Otherwise every file with indexed=False and is_deleted=False is targeted.
    """
    stats = ExtractionStats()
    chunk_repo = ChunkRepository(db)

    # ── Query target files ────────────────────────────────────────────────────
    stmt = select(File).where(
        File.indexed == False,   # noqa: E712
        File.is_deleted == False,  # noqa: E712
    )
    if file_ids:
        stmt = stmt.where(File.id.in_(file_ids))

    files = list(db.scalars(stmt).all())
    logger.info(f"[Extraction] Starting: {len(files)} files to process")

    for file in files:
        extractor = get_extractor(file.extension or "", file.mime_type)

        # ── Unsupported type (image, exe, video, …) ───────────────────────────
        if extractor is None:
            file.indexed = True
            stats.files_skipped += 1
            logger.debug(f"[Extraction] Skipped (unsupported): {file.name!r}")
            continue

        # ── Extract ───────────────────────────────────────────────────────────
        try:
            raw_text = extractor.extract(file.absolute_path)
            if raw_text:
                raw_text = raw_text.replace("\x00", "")
        except ExtractionError as exc:
            logger.warning(f"[Extraction] Failed: {file.absolute_path!r}: {exc}")
            stats.files_errored += 1
            stats.errors.append(f"{file.absolute_path}: {exc}")
            continue  # leave indexed=False — allow retry
        except Exception as exc:
            logger.error(
                f"[Extraction] Unexpected error: {file.absolute_path!r}: {exc}",
                exc_info=True,
            )
            stats.files_errored += 1
            stats.errors.append(f"{file.absolute_path}: {exc}")
            continue

        # ── Chunk ─────────────────────────────────────────────────────────────
        chunks_data = chunk_text(raw_text)

        # ── Write to DB ───────────────────────────────────────────────────────
        chunk_repo.delete_by_file(file.id)  # clear any stale chunks

        for cd in chunks_data:
            db.add(Chunk(
                id=uuid.uuid4(),
                file_id=file.id,
                chunk_index=cd.chunk_index,
                content=cd.content,
                char_start=cd.char_start,
                char_end=cd.char_end,
                token_count=cd.token_count,
            ))

        file.indexed = True
        stats.files_processed += 1
        stats.chunks_created += len(chunks_data)

        logger.info(
            f"[Extraction] {file.name!r} → {len(chunks_data)} chunks "
            f"({len(raw_text):,} chars)"
        )

    db.commit()

    logger.info(
        f"[Extraction] Complete — "
        f"processed={stats.files_processed} chunks={stats.chunks_created} "
        f"skipped={stats.files_skipped} errors={stats.files_errored}"
    )
    return stats


def get_extraction_stats(db: Session) -> dict:
    """Return a snapshot of the extraction pipeline state."""
    total = db.scalar(
        select(func.count()).select_from(File).where(File.is_deleted == False)  # noqa: E712
    ) or 0
    indexed = db.scalar(
        select(func.count()).select_from(File).where(
            File.is_deleted == False,  # noqa: E712
            File.indexed == True,  # noqa: E712
        )
    ) or 0
    total_chunks = db.scalar(select(func.count()).select_from(Chunk)) or 0

    return {
        "total_files": total,
        "indexed_files": indexed,
        "pending_files": total - indexed,
        "total_chunks": total_chunks,
    }
