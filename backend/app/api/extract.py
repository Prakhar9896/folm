from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.extract import (
    ExtractionResultResponse,
    ExtractionStatsResponse,
    ExtractionTriggerRequest,
)
from app.services.extraction_service import get_extraction_stats, trigger_extraction

router = APIRouter(prefix="/extract", tags=["Extract"])


@router.post(
    "/trigger",
    response_model=ExtractionResultResponse,
    summary="Run text extraction & chunking",
)
def run_extraction(
    body: ExtractionTriggerRequest,
    db: Session = Depends(get_db),
):
    """
    Extract text from all un-indexed files and split into chunks.

    - Supported: .txt .md .py .json .yaml .html .pdf .docx .pptx (and more)
    - Unsupported binary files (.exe .jpg .mp3 etc.) are marked indexed with no chunks
    - Extraction errors leave the file unindexed for retry

    Pass `file_ids` to process only specific files. Omit to process all pending.
    """
    stats = trigger_extraction(db=db, file_ids=body.file_ids)
    return ExtractionResultResponse(
        files_processed=stats.files_processed,
        chunks_created=stats.chunks_created,
        files_skipped=stats.files_skipped,
        files_errored=stats.files_errored,
        errors=stats.errors,
    )


@router.get(
    "/stats",
    response_model=ExtractionStatsResponse,
    summary="Extraction pipeline statistics",
)
def get_stats(db: Session = Depends(get_db)):
    """
    Return a snapshot of the extraction pipeline:
    - How many files are indexed vs pending
    - Total number of chunks stored
    """
    return get_extraction_stats(db=db)
