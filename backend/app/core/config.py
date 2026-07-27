from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central configuration loaded from environment variables / .env file.
    All settings are typed and validated at startup.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # ── Database ──────────────────────────────────────────────────────────────
    database_url: str

    # ── Ollama ────────────────────────────────────────────────────────────────
    ollama_url: str = "http://localhost:11434/api/generate"
    ollama_embed_url: str = "http://localhost:11434/api/embed"
    ollama_model: str = "qwen3:8b"

    # ── Embeddings ────────────────────────────────────────────────────────────
    embedding_model: str = "bge-m3"
    embedding_batch_size: int = 64        # chunks per Ollama request
    embedding_dimension: int = 1024       # BGE-M3 dense vector size

    # ── Qdrant ────────────────────────────────────────────────────────────────
    qdrant_url: str = "http://localhost:6333"
    qdrant_collection: str = "folm_chunks"

    # ── App ───────────────────────────────────────────────────────────────────
    app_name: str = "Folm"
    debug: bool = False


# Single shared instance — import this everywhere
settings = Settings()
