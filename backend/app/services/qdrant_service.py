"""
Qdrant Service — manages the FOLM vector collection.

Design (per spec):
  - Payload contains ONLY identifiers: {file_id, chunk_id}
  - All metadata (name, path, content) stays in PostgreSQL
  - chunk.id (UUID) is used directly as the Qdrant point ID

Collection spec:
  - Name    : settings.qdrant_collection  (default: "folm_chunks")
  - Vectors : 1024-dim, Cosine distance   (BGE-M3 dense output)
"""

import logging

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    MatchValue,
    PointStruct,
    VectorParams,
)

from app.core.config import settings

logger = logging.getLogger(__name__)


class QdrantService:
    """Thin wrapper around QdrantClient scoped to FOLM's single collection."""

    def __init__(self) -> None:
        self._client = QdrantClient(url=settings.qdrant_url, timeout=60)
        self._collection = settings.qdrant_collection
        self._ensure_collection()

    # ── Collection lifecycle ──────────────────────────────────────────────────

    def _ensure_collection(self) -> None:
        """Create the collection if it does not already exist."""
        existing = {c.name for c in self._client.get_collections().collections}
        if self._collection not in existing:
            self._client.create_collection(
                collection_name=self._collection,
                vectors_config=VectorParams(
                    size=settings.embedding_dimension,
                    distance=Distance.COSINE,
                ),
            )
            logger.info(
                f"[Qdrant] Created collection '{self._collection}' "
                f"(dim={settings.embedding_dimension}, distance=COSINE)"
            )
        else:
            logger.debug(f"[Qdrant] Collection '{self._collection}' already exists")

    # ── Write operations ──────────────────────────────────────────────────────

    def upsert(self, points: list[PointStruct]) -> None:
        """Insert or update a batch of vector points."""
        if not points:
            return
        self._client.upsert(
            collection_name=self._collection,
            points=points,
            wait=True,
        )
        logger.debug(f"[Qdrant] Upserted {len(points)} points")

    def delete_by_file(self, file_id: str) -> None:
        """
        Delete all Qdrant points belonging to a specific file.
        Safe no-op if the file has no vectors (e.g. first-time embed).
        """
        self._client.delete(
            collection_name=self._collection,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(
                            key="file_id",
                            match=MatchValue(value=file_id),
                        )
                    ]
                )
            ),
            wait=True,
        )
        logger.debug(f"[Qdrant] Deleted points for file_id={file_id}")

    def delete_by_files(self, file_ids: list[str]) -> None:
        """
        Delete all Qdrant points belonging to a list of file IDs in a single batch.
        """
        if not file_ids:
            return
        from qdrant_client.models import MatchAny
        self._client.delete(
            collection_name=self._collection,
            points_selector=FilterSelector(
                filter=Filter(
                    must=[
                        FieldCondition(
                            key="file_id",
                            match=MatchAny(any=file_ids),
                        )
                    ]
                )
            ),
            wait=True,
        )
        logger.debug(f"[Qdrant] Deleted points for {len(file_ids)} files")

    # ── Read operations ───────────────────────────────────────────────────────

    def search(
        self,
        vector: list[float],
        limit: int = 10,
    ) -> list[dict]:
        """
        Semantic search — returns the top-k most similar chunks.
        Each result contains {score, file_id, chunk_id}.
        """
        results = self._client.query_points(
            collection_name=self._collection,
            query=vector,
            limit=limit,
            with_payload=True,
        ).points
        return [
            {
                "score": r.score,
                "file_id": r.payload.get("file_id"),
                "chunk_id": r.payload.get("chunk_id"),
            }
            for r in results
        ]


    def count(self) -> int:
        """Total number of vectors in the collection."""
        try:
            return self._client.count(collection_name=self._collection).count
        except Exception:
            return 0


# ── Singleton ─────────────────────────────────────────────────────────────────

_instance: QdrantService | None = None


def get_qdrant_service() -> QdrantService:
    """Return the shared QdrantService singleton (created on first call)."""
    global _instance
    if _instance is None:
        _instance = QdrantService()
    return _instance
