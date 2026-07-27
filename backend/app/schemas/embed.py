from pydantic import BaseModel


class EmbedTriggerRequest(BaseModel):
    pass  # no parameters — always embeds all pending files


class EmbedResultResponse(BaseModel):
    files_found: int
    files_embedded: int
    files_skipped: int      # no chunks (binary files)
    files_errored: int
    chunks_embedded: int
    total_vectors: int
    errors: list[str]


class EmbedStatsResponse(BaseModel):
    total_files: int
    indexed_files: int
    embedded_files: int
    pending_embedding: int
    total_vectors_in_qdrant: int
