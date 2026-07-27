import uuid

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.database.models.chunk import Chunk
from app.database.repositories.base import BaseRepository


class ChunkRepository(BaseRepository[Chunk]):

    def __init__(self, session: Session) -> None:
        super().__init__(session, Chunk)

    def get_by_file(self, file_id: uuid.UUID) -> list[Chunk]:
        """Return all chunks for a file in order."""
        stmt = (
            select(Chunk)
            .where(Chunk.file_id == file_id)
            .order_by(Chunk.chunk_index)
        )
        return list(self._session.scalars(stmt).all())

    def delete_by_file(self, file_id: uuid.UUID) -> None:
        """Delete all chunks for a file (used before re-extraction)."""
        self._session.execute(
            delete(Chunk).where(Chunk.file_id == file_id)
        )

    def count_total(self) -> int:
        """Total chunk count across all files."""
        return self._session.scalar(select(func.count()).select_from(Chunk)) or 0
