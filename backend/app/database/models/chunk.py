from __future__ import annotations

import uuid
from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins.timestamp_mixin import TimestampMixin
from app.database.mixins.uuid_mixin import UUIDMixin

if TYPE_CHECKING:
    from app.database.models.file import File


class Chunk(UUIDMixin, TimestampMixin, Base):
    """
    A single text segment extracted from a file.

    One file produces many ordered chunks. Chunks are the unit of input
    for the embedding pipeline (Phase 4).

    chunk_index  — 0-based position within the file
    char_start   — character offset of this chunk in the original extracted text
    char_end     — character offset end
    token_count  — estimated token count (len / 4); used to stay within model limits
    """

    __tablename__ = "chunks"

    file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    char_start: Mapped[int] = mapped_column(Integer, nullable=False)
    char_end: Mapped[int] = mapped_column(Integer, nullable=False)
    token_count: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # ── Relationships ─────────────────────────────────────────────────────────
    file: Mapped["File"] = relationship("File", back_populates="chunks")

    def __repr__(self) -> str:
        return (
            f"<Chunk file_id={self.file_id} "
            f"index={self.chunk_index} chars={self.char_start}-{self.char_end}>"
        )
