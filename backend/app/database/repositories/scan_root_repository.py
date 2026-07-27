from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models.scan_root import ScanRoot
from app.database.repositories.base import BaseRepository


class ScanRootRepository(BaseRepository[ScanRoot]):

    def __init__(self, session: Session) -> None:
        super().__init__(session, ScanRoot)

    def get_by_path(self, path: str) -> ScanRoot | None:
        """Look up a scan root by its exact filesystem path."""
        stmt = select(ScanRoot).where(ScanRoot.path == path)
        return self._session.scalars(stmt).first()

    def get_all_enabled(self) -> list[ScanRoot]:
        """Return all enabled scan roots."""
        stmt = select(ScanRoot).where(ScanRoot.enabled == True)  # noqa: E712
        return list(self._session.scalars(stmt).all())

    def create(self, path: str, display_name: str | None = None) -> ScanRoot:
        """Create and stage a new scan root (does not commit)."""
        root = ScanRoot(path=path, display_name=display_name)
        self._session.add(root)
        self._session.flush()  # flush to generate PK
        return root

    def update_last_scan(self, scan_root: ScanRoot, timestamp: datetime) -> None:
        """Set the last_scan timestamp on a scan root."""
        scan_root.last_scan = timestamp
