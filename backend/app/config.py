from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """All configuration comes from environment variables (see .env.example)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Storage (the desktop shell sets these to its own Postgres and data folder) ---
    database_url: str = "postgresql+asyncpg://agribank:agribank@127.0.0.1:55432/agribank"
    data_dir: Path = Path("./data")
    max_upload_mb: int = 512

    # --- Local access ---
    # Launch token from the desktop shell: exchanged once for a cookie (app.auth). Empty in
    # development: every request is the local user.
    app_token: str = ""
    # Serve the built frontend from this folder (static export); empty in development.
    static_dir: Path | None = None

    # --- Models: the user's own OpenAI-compatible server (LM Studio, Ollama, llama.cpp) ---
    llm_base_url: str = "http://127.0.0.1:1234/v1"
    llm_api_key: str = ""
    chat_provider: str = "server"  # server | chatgpt (chat answers only; see app.codex)
    # Embeddings from another server (empty: the chat server). Required with chatgpt.
    embedding_base_url: str = ""
    embedding_api_key: str = ""
    # Empty: detected from the server (app.local_models): a loaded chat model, an embedding model.
    chat_model: str = ""
    embedding_model: str = ""
    embedding_batch_size: int = 16
    # Qwen3-Embedding wants an instruction on queries only; documents are embedded as-is.
    embedding_query_prefix: str = (
        "Instruct: Given a question from a developer or system administrator, retrieve "
        "the documentation, manual steps or source code that answer it\nQuery: "
    )
    embedding_document_prefix: str = ""

    # --- Document parsing ---
    # The Docling service: the add-on on this PC (the shell sets it), a shared machine, or any
    # docling-serve. Empty: documents cannot be read.
    docling_url: str = ""
    docling_api_key: str = ""
    docling_timeout_s: int = 1800
    # Scans uploaded with "Tài liệu scan": Docling's VLM pipeline with this model (dots.ocr) on
    # OCR_BASE_URL, or on the chat server when it runs on this PC.
    ocr_model: str = ""
    ocr_base_url: str = ""
    ocr_dpi: int = 200
    ocr_max_workers: int = 4
    # LibreOffice binary for .doc/.rtf/.odt/.ppt/.xls conversion, when installed.
    soffice_bin: str = "soffice"
    # Optional Jina/Cohere-compatible rerank endpoint.
    rerank_url: str | None = None
    rerank_model: str | None = None

    # --- RAG ---
    retrieval_top_k: int = 8
    retrieval_candidates: int = 40
    chunk_max_chars: int = 2400
    chunk_min_chars: int = 400
    # Character budget for retrieved context + history sent to the (small) LLM.
    context_char_budget: int = 24000
    history_messages: int = 8

    # Downloadable forms offered in answers (app.forms). Candidates: an exact code match, else
    # the closest descriptions above FORM_MIN_SCORE (cosine) and within FORM_MARGIN of the best.
    form_min_score: float = 0.40
    form_margin: float = 0.05
    form_max_candidates: int = 3
    # Router said no form is needed: still offer one above this (it missed "User IPCAS bị khóa").
    form_force_score: float = 0.70
    # Model for the routing call (app.rag.router); empty = the chat model.
    router_model: str = ""

    @property
    def state_file(self) -> Path:
        return self.data_dir / "state.json"

    @property
    def embedding_dim(self) -> int:
        """Vector size of the index, fixed when it was built (app.embeddings)."""
        from app import embeddings

        return embeddings.stored_dim()

    @property
    def forms_dir(self) -> Path:
        return self.data_dir / "forms"

    @property
    def assets_dir(self) -> Path:
        return self.data_dir / "assets"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"


@lru_cache
def get_settings() -> Settings:
    return Settings()
