# Import all models here so Alembic's autogenerate can discover them
# when it inspects Base.metadata.
from app.database.models.scan_root import ScanRoot
from app.database.models.folder import Folder
from app.database.models.file import File
from app.database.models.scan_history import ScanHistory
from app.database.models.chunk import Chunk

__all__ = [
    "ScanRoot",
    "Folder",
    "File",
    "ScanHistory",
    "Chunk",
]

