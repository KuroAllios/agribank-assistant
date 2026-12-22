"""Settings changed on the settings page, kept in data_dir/state.json over the launch settings.

Both the API and the worker apply them: the worker re-reads them before each job, so a change
made in Settings (model server, embedding server, keys) reaches indexing without a restart.
"""

from urllib.parse import urlsplit

from app import embeddings
from app.config import get_settings

EDITABLE = (
    "chat_provider",
    "llm_base_url",
    "llm_api_key",
    "embedding_base_url",
    "embedding_api_key",
    "chat_model",
    "embedding_model",
    "ocr_model",
    "ocr_base_url",
    "docling_url",
    "docling_api_key",
)

URLS = ("llm_base_url", "embedding_base_url", "ocr_base_url")


def api_base(url: str) -> str:
    """OpenAI-compatible base URL: http://127.0.0.1:1234 means .../v1 (LM Studio, Ollama,
    llama.cpp). LM Studio answers unknown paths with 200 and an error body, so a missing /v1
    otherwise looks like an empty answer. URLs with a path (OpenRouter's /api/v1) are kept."""
    url = url.strip().rstrip("/")
    if url and urlsplit(url).path in ("", "/"):
        return url + "/v1"
    return url


# Values from the environment (the shell's launch settings), before any saved override.
_defaults: dict[str, str] = {}


def defaults() -> dict[str, str]:
    if not _defaults:
        s = get_settings()
        _defaults.update({k: getattr(s, k) for k in EDITABLE})
    return _defaults


def apply() -> None:
    s = get_settings()
    base = defaults()
    saved = embeddings.overrides()
    for k in EDITABLE:
        v = saved.get(k, base[k])
        setattr(s, k, api_base(v) if k in URLS else v)


def save(data: dict[str, str]) -> None:
    """Store only what differs from the launch settings (the add-on's port changes per launch)."""
    base = defaults()
    data = {k: api_base(v) if k in URLS else v for k, v in data.items()}
    embeddings.save_overrides({k: v for k, v in data.items() if v != base.get(k)})
    apply()
