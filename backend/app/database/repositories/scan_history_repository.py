import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.scan_history import ScanHistory
from app.database.repositories.base import BaseRepository


class ScanHistoryRepository(BaseRepository[ScanHistory]):

    def __init__(self, session: Session) -> None:
        super().__init__(session, ScanHistory)

    def create(
        self,
        scan_root_id: uuid.UUID,
        started_at: datetime,
    ) -> ScanHistory:
        """Create a new scan history record with status='running'."""
        history = ScanHistory(
            scan_root_id=scan_root_id,
            started_at=started_at,
            status="running",
        )
        self._session.add(history)
        self._session.flush()
        return history

    def get_recent(self, limit: int = 20) -> list[ScanHistory]:
        """Return the most recent scan history entries across all roots."""
        stmt = (
            select(ScanHistory)
            .order_by(ScanHistory.started_at.desc())
            .limit(limit)
        )
        return list(self._session.scalars(stmt).all())

    def get_by_scan_root(self, scan_root_id: uuid.UUID) -> list[ScanHistory]:
        """Return all scan history for a specific scan root, newest first."""
        stmt = (
            select(ScanHistory)
            .where(ScanHistory.scan_root_id == scan_root_id)
            .order_by(ScanHistory.started_at.desc())
        )
        return list(self._session.scalars(stmt).all())
