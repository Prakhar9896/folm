import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


# ── Scan Root ─────────────────────────────────────────────────────────────────

class ScanRootCreate(BaseModel):
    path: str
    display_name: str | None = None


class ScanRootRead(BaseModel):
    id: uuid.UUID
    path: str
    display_name: str | None
    enabled: bool
    last_scan: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ── Scan Trigger ──────────────────────────────────────────────────────────────

class ScanTriggerRequest(BaseModel):
    path: str


# ── Scan History ──────────────────────────────────────────────────────────────

class ScanHistoryRead(BaseModel):
    id: uuid.UUID
    scan_root_id: uuid.UUID
    started_at: datetime
    finished_at: datetime | None
    files_scanned: int
    folders_scanned: int
    new_files: int
    modified_files: int
    deleted_files: int
    status: str

    model_config = ConfigDict(from_attributes=True)
