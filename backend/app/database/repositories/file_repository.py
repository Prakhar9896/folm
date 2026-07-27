import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.database.models.file import File
from app.database.models.folder import Folder
from app.database.repositories.base import BaseRepository


class FileRepository(BaseRepository[File]):

    def __init__(self, session: Session) -> None:
        super().__init__(session, File)

    def get_by_path(self, path: str) -> File | None:
        """Look up a file by its absolute filesystem path."""
        stmt = select(File).where(File.absolute_path == path)
        return self._session.scalars(stmt).first()

    def get_all_as_dict(self, scan_root_id: uuid.UUID) -> dict[str, File]:
        """
        Load ALL files under a scan root into memory as {absolute_path: File}.
        Joins through Folder to filter by scan_root_id.
        Used for O(1) lookup during scan to avoid per-file DB queries.
        """
        stmt = (
            select(File)
            .join(Folder, File.folder_id == Folder.id)
            .where(Folder.scan_root_id == scan_root_id)
        )
        files = self._session.scalars(stmt).all()
        return {f.absolute_path: f for f in files}

    def mark_deleted(
        self,
        scan_root_id: uuid.UUID,
        seen_paths: set[str],
    ) -> int:
        """
        Mark all non-deleted files under this scan_root whose paths are NOT
        in seen_paths as is_deleted=True.

        Returns the number of files marked deleted.
        """
        stmt = (
            select(File.id, File.absolute_path)
            .join(Folder, File.folder_id == Folder.id)
            .where(Folder.scan_root_id == scan_root_id)
            .where(File.is_deleted == False)  # noqa: E712
        )
        tracked = self._session.execute(stmt).all()
        to_delete = [row.id for row in tracked if row.absolute_path not in seen_paths]

        if to_delete:
            self._session.execute(
                update(File)
                .where(File.id.in_(to_delete))
                .values(is_deleted=True)
            )

        return len(to_delete)
