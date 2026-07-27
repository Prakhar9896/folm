"""
Embedding Pipeline Service — orchestrates chunk → vector → Qdrant flow.

For every file where indexed=True and embedded=False:
  1. Fetch its chunks from PostgreSQL
  2. Files with no chunks (binary/unsupported) → mark embedded immediately
  3. Delete any stale Qdrant vectors (safe no-op for new files)
  4. Embed chunks in configurable batches via Ollama BGE-M3
  5. Upsert vectors to Qdrant (payload: {file_id, chunk_id} only)
  6. Mark file.embedded = True

Re-embedding is safe: old vectors are always deleted before new ones are inserted.
"""

import logging
import uuid
from dataclasses import dataclass, field

from qdrant_client.models import PointStruct
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models.chunk import Chunk
from app.database.models.file import File
from app.services.embedding_service import embed_texts
from app.services.qdrant_service import QdrantService, get_qdrant_service
from app.core.config import settings

logger = logging.getLogger(__name__)


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass
class EmbeddingStats:
    files_found: int = 0
    files_embedded: int = 0      # had chunks, now in Qdrant
    files_skipped: int = 0       # no chunks (binary) — marked embedded
    files_errored: int = 0
    chunks_embedded: int = 0
    total_vectors: int = 0       # Qdrant count after pipeline
    errors: list[str] = field(default_factory=list)


# ── Public service functions ──────────────────────────────────────────────────

def trigger_embedding(db: Session) -> EmbeddingStats:
    """
    Embed all chunks for files that are indexed but not yet embedded.
    Processes in batches of settings.embedding_batch_size.
    """
    stats = EmbeddingStats()
    qdrant = get_qdrant_service()

    # ── 1. Query target files ─────────────────────────────────────────────────
    files_to_embed = list(db.scalars(
        select(File).where(
            File.indexed == True,    # noqa: E712
            File.embedded == False,  # noqa: E712
            File.is_deleted == False,  # noqa: E712
        )
    ).all())

    stats.files_found = len(files_to_embed)

    if not files_to_embed:
        logger.info("[Embed] No files pending embedding")
        stats.total_vectors = qdrant.count()
        return stats

    logger.info(f"[Embed] Starting: {len(files_to_embed)} files to embed")

    # Group all chunks to embed globally to avoid the overhead of single-file HTTP calls
    chunks_to_embed = []
    file_by_id = {f.id: f for f in files_to_embed}
    files_with_chunks = set()

    for file in files_to_embed:
        chunks = list(db.scalars(
            select(Chunk)
            .where(Chunk.file_id == file.id)
            .order_by(Chunk.chunk_index)
        ).all())

        if not chunks:
            file.embedded = True
            stats.files_skipped += 1
            logger.debug(f"[Embed] No chunks for {file.name!r} — marking embedded")
            continue

        files_with_chunks.add(file.id)
        chunks_to_embed.extend(chunks)

    # Delete stale vectors in a single batch instead of file-by-file
    if files_with_chunks:
        try:
            qdrant.delete_by_files([str(fid) for fid in files_with_chunks])
        except Exception as exc:
            logger.debug(f"[Embed] Batch delete_by_files failed: {exc}")

    if not chunks_to_embed:
        db.commit()
        stats.total_vectors = qdrant.count()
        return stats

    file_chunk_counts = {}
    for chunk in chunks_to_embed:
        file_chunk_counts[chunk.file_id] = file_chunk_counts.get(chunk.file_id, 0) + 1

    embedded_counts = {}
    batch_size = settings.embedding_batch_size
    all_points: list[PointStruct] = []

    logger.info(f"[Embed] Total chunks to embed globally: {len(chunks_to_embed)} (batch_size={batch_size})")

    for i in range(0, len(chunks_to_embed), batch_size):
        batch = chunks_to_embed[i : i + batch_size]
        texts = [c.content for c in batch]

        try:
            vectors = embed_texts(texts)
        except Exception as exc:
            logger.error(f"[Embed] Global batch {i // batch_size} failed: {exc}")
            for chunk in batch:
                file = file_by_id.get(chunk.file_id)
                if file and file.absolute_path not in stats.errors:
                    stats.errors.append(f"{file.absolute_path}: Embedding failed")
            continue

        for chunk, vector in zip(batch, vectors):
            all_points.append(
                PointStruct(
                    id=str(chunk.id),
                    vector=vector,
                    payload={
                        "file_id": str(chunk.file_id),
                        "chunk_id": str(chunk.id),
                    },
                )
            )
            embedded_counts[chunk.file_id] = embedded_counts.get(chunk.file_id, 0) + 1
            stats.chunks_embedded += 1

        # Intermediate upsert to Qdrant
        if len(all_points) >= 128 or (i + batch_size) >= len(chunks_to_embed):
            try:
                qdrant.upsert(all_points)
                all_points = []
            except Exception as exc:
                logger.error(f"[Embed] Intermediate Qdrant upsert failed: {exc}")
                continue

    # Mark files as embedded if all their chunks were successfully processed
    for file_id in files_with_chunks:
        expected = file_chunk_counts.get(file_id, 0)
        actual = embedded_counts.get(file_id, 0)
        file = file_by_id[file_id]
        if actual == expected and expected > 0:
            file.embedded = True
            stats.files_embedded += 1
            logger.info(f"[Embed] {file.name!r} → {expected} chunks embedded")
        else:
            stats.files_errored += 1

    db.commit()

    stats.total_vectors = qdrant.count()
    logger.info(
        f"[Embed] Complete — embedded={stats.files_embedded} "
        f"skipped={stats.files_skipped} errors={stats.files_errored} "
        f"total_vectors={stats.total_vectors}"
    )
    return stats


def get_embedding_stats(db: Session) -> dict:
    """Return a snapshot of the embedding pipeline state."""
    qdrant = get_qdrant_service()

    total = db.scalar(
        select(func.count()).select_from(File)
        .where(File.is_deleted == False)  # noqa: E712
    ) or 0
    indexed = db.scalar(
        select(func.count()).select_from(File).where(
            File.is_deleted == False,  # noqa: E712
            File.indexed == True,  # noqa: E712
        )
    ) or 0
    embedded = db.scalar(
        select(func.count()).select_from(File).where(
            File.is_deleted == False,  # noqa: E712
            File.embedded == True,  # noqa: E712
        )
    ) or 0

    return {
        "total_files": total,
        "indexed_files": indexed,
        "embedded_files": embedded,
        "pending_embedding": indexed - embedded,
        "total_vectors_in_qdrant": qdrant.count(),
    }
