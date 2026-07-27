from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base
from app.database.mixins.uuid_mixin import UUIDMixin
from app.database.mixins.timestamp_mixin import TimestampMixin

if TYPE_CHECKING:
    from app.database.models.folder import Folder
    from app.database.models.scan_history import ScanHistory


class ScanRoot(UUIDMixin, TimestampMixin, Base):
    """
    Represents a top-level directory the user has chosen to monitor.
    Everything FOLM knows about the filesystem flows from scan roots.
    """

    __tablename__ = "scan_roots"

    path: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    display_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_scan: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── Relationships ─────────────────────────────────────────────────────────
    folders: Mapped[list["Folder"]] = relationship(
        "Folder",
        back_populates="scan_root",
        cascade="all, delete-orphan",
    )
    scan_histories: Mapped[list["ScanHistory"]] = relationship(
        "ScanHistory",
        back_populates="scan_root",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<ScanRoot path={self.path!r} enabled={self.enabled}>"
