"""
Embedding Service — calls Ollama's /api/embed endpoint to produce BGE-M3 vectors.

Design notes:
  - Uses httpx synchronous client (embedding runs in FastAPI threadpool)
  - Accepts a batch of texts → returns a batch of 1024-dim float vectors
  - BGE-M3 via Ollama already normalises output vectors (cosine-safe)
  - Timeout is generous (300s) for large batches on CPU
"""

import logging

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """
    Embed a list of text strings using BGE-M3 via the local Ollama instance.

    Returns a list of 1024-dimensional float vectors in the same order as input.
    Raises httpx.HTTPError on connection or server failure.
    """
    if not texts:
        return []

    payload = {
        "model": settings.embedding_model,
        "input": texts,
    }

    logger.debug(f"[Embed] Sending {len(texts)} texts to Ollama embed API")

    with httpx.Client(timeout=300.0) as client:
        response = client.post(settings.ollama_embed_url, json=payload)
        response.raise_for_status()
        data = response.json()

    embeddings: list[list[float]] = data["embeddings"]

    if len(embeddings) != len(texts):
        raise ValueError(
            f"Ollama returned {len(embeddings)} embeddings for {len(texts)} inputs"
        )

    logger.debug(f"[Embed] Received {len(embeddings)} vectors (dim={len(embeddings[0])})")
    return embeddings
