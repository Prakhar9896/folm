from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Integer, String
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins.uuid_mixin import UUIDMixin
from app.database.mixins.timestamp_mixin import TimestampMixin

if TYPE_CHECKING:
    from app.database.models.scan_root import ScanRoot


class ScanHistory(UUIDMixin, TimestampMixin, Base):
    """
    Records the statistics and outcome of every filesystem scan run.
    One record per scan invocation, linked to the scan root it processed.
    """

    __tablename__ = "scan_history"

    scan_root_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("scan_roots.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # ── Timing ────────────────────────────────────────────────────────────────
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── Statistics ────────────────────────────────────────────────────────────
    files_scanned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    folders_scanned: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    new_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    modified_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deleted_files: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # ── Status ────────────────────────────────────────────────────────────────
    # Possible values: "running" | "completed" | "failed"
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="running"
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    scan_root: Mapped["ScanRoot"] = relationship(
        "ScanRoot",
        back_populates="scan_histories",
    )

    def __repr__(self) -> str:
        return (
            f"<ScanHistory scan_root_id={self.scan_root_id} "
            f"status={self.status!r} started_at={self.started_at}>"
        )
