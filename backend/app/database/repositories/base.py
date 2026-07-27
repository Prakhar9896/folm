from typing import Generic, TypeVar
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.base import Base

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """
    Generic repository providing basic CRUD operations.
    All concrete repositories inherit from this.
    """

    def __init__(self, session: Session, model: type[ModelT]) -> None:
        self._session = session
        self._model = model

    def get(self, id: uuid.UUID) -> ModelT | None:
        """Fetch a single record by primary key. Returns None if not found."""
        return self._session.get(self._model, id)

    def get_all(self) -> list[ModelT]:
        """Fetch all records for this model."""
        stmt = select(self._model)
        return list(self._session.scalars(stmt).all())

    def add(self, instance: ModelT) -> ModelT:
        """Stage a new record for insertion (does not commit)."""
        self._session.add(instance)
        return instance

    def add_all(self, instances: list[ModelT]) -> None:
        """Stage multiple new records for insertion (does not commit)."""
        self._session.add_all(instances)

    def delete(self, instance: ModelT) -> None:
        """Stage a record for deletion (does not commit)."""
        self._session.delete(instance)
