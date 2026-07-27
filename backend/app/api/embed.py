from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.embed import EmbedResultResponse, EmbedStatsResponse, EmbedTriggerRequest
from app.services.embed_pipeline_service import get_embedding_stats, trigger_embedding

router = APIRouter(prefix="/embed", tags=["Embed"])


@router.post(
    "/trigger",
    response_model=EmbedResultResponse,
    summary="Embed all un-embedded chunks into Qdrant",
)
def run_embedding(
    body: EmbedTriggerRequest,
    db: Session = Depends(get_db),
):
    """
    Generate BGE-M3 embeddings for all chunks that haven't been embedded yet
    and upsert them into the Qdrant vector database.

    Prerequisite: `ollama pull bge-m3` must have been run at least once.

    - Files with no chunks (images, executables, etc.) are marked embedded immediately
    - On embedding error, the file stays pending so it can be retried
    - Stale vectors are deleted before re-embedding modified files
    """
    stats = trigger_embedding(db=db)
    return EmbedResultResponse(
        files_found=stats.files_found,
        files_embedded=stats.files_embedded,
        files_skipped=stats.files_skipped,
        files_errored=stats.files_errored,
        chunks_embedded=stats.chunks_embedded,
        total_vectors=stats.total_vectors,
        errors=stats.errors,
    )


@router.get(
    "/stats",
    response_model=EmbedStatsResponse,
    summary="Embedding pipeline statistics",
)
def get_stats(db: Session = Depends(get_db)):
    """
    Return a snapshot of the embedding pipeline:
    - How many files are embedded vs pending
    - Total vector count in Qdrant
    """
    return get_embedding_stats(db=db)
