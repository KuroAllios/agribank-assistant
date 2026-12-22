"""What the configured servers offer: chat and embedding models.

Chat answers come from a model server or a ChatGPT account (app.codex); embeddings always come
from a model server: the chat one, or a separate one (e.g. chat on ChatGPT, embeddings from
LM Studio or OpenRouter).

Works with any OpenAI-compatible server; LM Studio and Ollama also say what each model is:
- LM Studio  GET /api/v0/models   type llm | vlm | embeddings, state loaded | not-loaded
- Ollama     GET /api/tags        names (embedding models recognised by name)
- OpenRouter GET /models, /embeddings/models
- others     GET /v1/models       ids (embedding models recognised by name)
LM Studio loads a model on first request (JIT), so not-loaded models are usable, only slower to
start. Results are cached for a few seconds; the settings page asks for a fresh look.
"""

import re
import time
from dataclasses import asdict, dataclass, field

import httpx

from app.config import get_settings

_EMBED_NAME = re.compile(r"(?i)embed|bge|e5-|gte-|nomic|minilm|arctic")
_TTL = 15.0


@dataclass
class Model:
    id: str
    kind: str  # chat | embedding
    loaded: bool | None = None  # None: the server doesn't say
    context: int | None = None
    vision: bool = False


@dataclass
class Detected:
    server: str  # lmstudio | ollama | openai | none
    reachable: bool
    error: str = ""
    models: list[Model] = field(default_factory=list)

    def of(self, kind: str) -> list[Model]:
        # Loaded first: those answer without a load delay.
        return sorted(
            (m for m in self.models if m.kind == kind), key=lambda m: m.loaded is not True
        )

    def as_dict(self) -> dict:
        return asdict(self)


def _root(base_url: str) -> str:
    return re.sub(r"/v1/?$", "", base_url.rstrip("/"))


def _kind(name: str) -> str:
    return "embedding" if _EMBED_NAME.search(name) else "chat"


async def _lmstudio(client: httpx.AsyncClient, root: str) -> Detected | None:
    resp = await client.get(f"{root}/api/v0/models")
    if resp.status_code != 200 or "data" not in resp.json():
        return None
    models = [
        Model(
            id=m["id"],
            kind="embedding" if m.get("type") == "embeddings" else "chat",
            loaded=m.get("state") == "loaded",
            context=m.get("loaded_context_length") or m.get("max_context_length"),
            vision=m.get("type") == "vlm",
        )
        for m in resp.json()["data"]
    ]
    return Detected("lmstudio", True, models=models)


async def _ollama(client: httpx.AsyncClient, root: str) -> Detected | None:
    resp = await client.get(f"{root}/api/tags")
    if resp.status_code != 200 or "models" not in resp.json():
        return None
    models = [Model(id=m["name"], kind=_kind(m["name"])) for m in resp.json()["models"]]
    return Detected("ollama", True, models=models)


async def _openai(client: httpx.AsyncClient, base: str, key: str) -> Detected:
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    resp = await client.get(f"{base}/models", headers=headers)
    resp.raise_for_status()
    if "openrouter.ai" in base:
        return await _openrouter(client, base, headers, resp.json())
    models = [Model(id=m["id"], kind=_kind(m["id"])) for m in resp.json().get("data", [])]
    return Detected("openai", True, models=models)


async def _openrouter(client: httpx.AsyncClient, base: str, headers: dict, chat: dict) -> Detected:
    """OpenRouter lists chat models at /models and embedding models at /embeddings/models.
    Both lists are public, so the key is checked on its own (/key)."""
    if not headers:
        return Detected("openrouter", False, error="OpenRouter cần khóa API.")
    key_check = await client.get(f"{base}/key", headers=headers)
    if key_check.status_code in (401, 403):
        return Detected("openrouter", False, error="OpenRouter: khóa API sai hoặc đã bị thu hồi.")
    models = [
        Model(
            id=m["id"],
            kind="chat",
            context=m.get("context_length"),
            vision="image" in ((m.get("architecture") or {}).get("input_modalities") or []),
        )
        for m in chat.get("data", [])
    ]
    try:
        resp = await client.get(f"{base}/embeddings/models", headers=headers)
        resp.raise_for_status()
        models += [Model(id=m["id"], kind="embedding") for m in resp.json().get("data", [])]
    except (httpx.HTTPError, ValueError):
        pass
    return Detected("openrouter", True, models=models)


def is_local(found: Detected, base: str) -> bool:
    """A model server on this PC (pick a model for the user) or a remote one (they choose)."""
    return (
        found.server in ("lmstudio", "ollama")
        or re.search(r"//(127\.0\.0\.1|localhost|\[::1\])[:/]", base + "/") is not None
    )


_cache: dict[tuple[str, str], tuple[float, Detected]] = {}


async def probe(base: str, key: str, fresh: bool = False) -> Detected:
    base = base.rstrip("/")
    hit = _cache.get((base, key))
    if not fresh and hit and time.monotonic() - hit[0] < _TTL:
        return hit[1]
    found: Detected | None = None
    try:
        async with httpx.AsyncClient(timeout=8) as client:
            for p in (_lmstudio, _ollama):
                try:
                    found = await p(client, _root(base))
                except (httpx.HTTPError, ValueError):
                    found = None
                if found:
                    break
            if not found:
                found = await _openai(client, base, key)
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        why = "khóa API sai hoặc thiếu" if code in (401, 403) else f"HTTP {code}"
        found = Detected("none", False, error=f"{base}: {why}")
    except httpx.HTTPError as exc:
        found = Detected("none", False, error=f"Không kết nối được {base}: {type(exc).__name__}")
    _cache[(base, key)] = (time.monotonic(), found)
    return found


async def _chatgpt(fresh: bool) -> Detected:
    from app import codex

    hit = _cache.get(("chatgpt", ""))
    if not fresh and hit and time.monotonic() - hit[0] < 300:
        return hit[1]
    try:
        found = Detected(
            "chatgpt",
            True,
            models=[
                Model(id=m["id"], kind="chat", context=m["context"], vision=m["vision"])
                for m in await codex.models()
            ],
        )
    except (codex.CodexError, httpx.HTTPError) as exc:
        found = Detected("chatgpt", False, error=str(exc))
    _cache[("chatgpt", "")] = (time.monotonic(), found)
    return found


async def detect(fresh: bool = False) -> Detected:
    """Where chat answers come from: the model server, or the ChatGPT account."""
    s = get_settings()
    if s.chat_provider == "chatgpt":
        return await _chatgpt(fresh)
    return await probe(s.llm_base_url, s.llm_api_key, fresh)


def embedding_server() -> tuple[str, str]:
    s = get_settings()
    if s.embedding_base_url:
        return s.embedding_base_url.rstrip("/"), s.embedding_api_key
    return s.llm_base_url.rstrip("/"), s.llm_api_key


async def detect_embedding(fresh: bool = False) -> Detected:
    s = get_settings()
    if s.chat_provider == "chatgpt" and not s.embedding_base_url:
        return Detected(
            "none", False, error="ChatGPT không có embedding: chọn máy chủ embedding riêng."
        )
    return await probe(*embedding_server(), fresh)


async def chat_model() -> str:
    """The chosen chat model; on this PC's model server, else the first (loaded) one."""
    s = get_settings()
    if s.chat_model:
        return s.chat_model
    found = await detect()
    models = found.of("chat")
    if found.server == "chatgpt" and models:
        return models[0].id
    if not models:
        raise RuntimeError(found.error or "Máy chủ mô hình chưa có mô hình hỏi đáp.")
    if not is_local(found, s.llm_base_url):
        raise RuntimeError("Chọn mô hình hỏi đáp trong Cài đặt.")
    return models[0].id


async def embedding_model() -> str:
    s = get_settings()
    if s.embedding_model:
        return s.embedding_model
    found = await detect_embedding()
    models = found.of("embedding")
    if not models:
        raise RuntimeError(
            found.error
            or "Máy chủ chưa có mô hình embedding (VD: Qwen3-Embedding-0.6B trong LM Studio)."
        )
    if not is_local(found, embedding_server()[0]):
        raise RuntimeError("Chọn mô hình embedding trong Cài đặt.")
    return models[0].id
