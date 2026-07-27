import uuid

from pydantic import BaseModel


class ExtractionTriggerRequest(BaseModel):
    file_ids: list[uuid.UUID] | None = None  # None = process all pending files


class ExtractionResultResponse(BaseModel):
    files_processed: int
    chunks_created: int
    files_skipped: int    # unsupported type
    files_errored: int    # extraction failed
    errors: list[str]


class ExtractionStatsResponse(BaseModel):
    total_files: int
    indexed_files: int
    pending_files: int
    total_chunks: int
