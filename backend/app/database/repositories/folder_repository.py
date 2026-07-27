import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database.models.folder import Folder
from app.database.repositories.base import BaseRepository


class FolderRepository(BaseRepository[Folder]):

    def __init__(self, session: Session) -> None:
        super().__init__(session, Folder)

    def get_by_path(self, path: str) -> Folder | None:
        """Look up a folder by its absolute filesystem path."""
        stmt = select(Folder).where(Folder.absolute_path == path)
        return self._session.scalars(stmt).first()

    def get_all_by_scan_root(self, scan_root_id: uuid.UUID) -> list[Folder]:
        """Return all folders (including deleted) under a scan root."""
        stmt = select(Folder).where(Folder.scan_root_id == scan_root_id)
        return list(self._session.scalars(stmt).all())

    def get_all_as_dict(self, scan_root_id: uuid.UUID) -> dict[str, Folder]:
        """
        Load ALL folders for a scan root into memory as {absolute_path: Folder}.
        Used for O(1) lookup during scan to avoid per-folder DB queries.
        """
        stmt = select(Folder).where(Folder.scan_root_id == scan_root_id)
        folders = self._session.scalars(stmt).all()
        return {f.absolute_path: f for f in folders}

    def mark_deleted(
        self,
        scan_root_id: uuid.UUID,
        seen_paths: set[str],
    ) -> int:
        """
        Mark all non-deleted folders in this scan_root whose paths are NOT
        in seen_paths as is_deleted=True.

        Returns the number of folders marked deleted.
        """
        stmt = select(Folder.id, Folder.absolute_path).where(
            Folder.scan_root_id == scan_root_id,
            Folder.is_deleted == False,  # noqa: E712
        )
        tracked = self._session.execute(stmt).all()
        to_delete = [row.id for row in tracked if row.absolute_path not in seen_paths]

        if to_delete:
            self._session.execute(
                update(Folder)
                .where(Folder.id.in_(to_delete))
                .values(is_deleted=True)
            )

        return len(to_delete)
