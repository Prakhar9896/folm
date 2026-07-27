from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins.uuid_mixin import UUIDMixin
from app.database.mixins.timestamp_mixin import TimestampMixin

if TYPE_CHECKING:
    from app.database.models.folder import Folder
    from app.database.models.chunk import Chunk


class File(UUIDMixin, TimestampMixin, Base):
    """
    Represents every discovered file under a scan root.

    Timestamp naming convention:
      - created_at / updated_at  → DB record timestamps   (from TimestampMixin)
      - fs_created_at            → filesystem creation time
      - fs_modified_at           → filesystem last-modified time
      - accessed_at              → filesystem last-accessed time
    """

    __tablename__ = "files"

    folder_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("folders.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # ── Identity ──────────────────────────────────────────────────────────────
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    extension: Mapped[str | None] = mapped_column(String(64), nullable=True)
    absolute_path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)

    # ── Filesystem metadata ───────────────────────────────────────────────────
    size: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mime_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    hash: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)

    # ── Filesystem timestamps (distinct from DB record timestamps) ────────────
    fs_created_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    fs_modified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    accessed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── Flags ─────────────────────────────────────────────────────────────────
    is_hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_system: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # ── Pipeline state ────────────────────────────────────────────────────────
    indexed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    embedded: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # ── Relationships ─────────────────────────────────────────────────────────
    folder: Mapped["Folder"] = relationship(
        "Folder",
        back_populates="files",
    )
    chunks: Mapped[list["Chunk"]] = relationship(
        "Chunk",
        back_populates="file",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<File name={self.name!r} path={self.absolute_path!r}>"
