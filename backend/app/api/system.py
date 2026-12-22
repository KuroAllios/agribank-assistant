"""Settings page: model server, chosen models, index state, rebuild."""

import asyncio
import logging
import webbrowser

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import codex, embeddings, local_models
from app.auth import Principal, get_principal
from app.config import get_settings
from app.db import SessionLocal
from app.parsing import docling_client

router = APIRouter(prefix="/api/system", tags=["system"])
log = logging.getLogger(__name__)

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

SECRETS = ("llm_api_key", "embedding_api_key", "docling_api_key")
MASK = "••••"

_reindex: dict = {"running": False, "done": 0, "error": ""}


def _shown(k: str, v: str) -> str:
    """API keys go to the page masked; a masked value sent back means "unchanged"."""
    return (MASK + v[-4:] if len(v) > 8 else MASK) if k in SECRETS and v else v


async def _resolve(fn) -> tuple[str, str]:
    try:
        return await fn(), ""
    except RuntimeError as exc:
        return "", str(exc)


@router.get("/status")
async def status(fresh: bool = False, _: Principal = Depends(get_principal)):
    s = get_settings()
    found = await local_models.detect(fresh=fresh)
    efound = await local_models.detect_embedding(fresh=fresh)
    chat, chat_error = await _resolve(local_models.chat_model) if found.reachable else ("", "")
    embed, embed_error = (
        await _resolve(local_models.embedding_model) if efound.reachable else ("", "")
    )
    return {
        "config": {k: _shown(k, getattr(s, k)) for k in EDITABLE},
        "llm_base_url": s.llm_base_url,
        "server": found.as_dict(),
        "embedding_server": efound.as_dict(),
        "chatgpt": codex.login_state(),
        "chat_model": chat,
        "chat_error": chat_error,
        "embedding_model": embed,
        "embedding_error": embed_error,
        "index": embeddings.status(embed),
        "reindex": _reindex,
        "parsing": {
            "docling_url": s.docling_url,
            "docling_error": await docling_client.health(),
            "ocr": s.ocr_model or "docling",
        },
    }


async def _run_reindex() -> None:
    _reindex.update(running=True, done=0, error="")
    try:
        async with SessionLocal() as session:
            _reindex["done"] = await embeddings.reindex(session)
    except Exception as exc:  # noqa: BLE001 - shown on the settings page
        log.exception("reindex failed")
        _reindex["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        _reindex["running"] = False


class ConfigIn(BaseModel):
    chat_provider: str = Field("server", pattern=r"^(server|chatgpt)$")
    llm_base_url: str = Field(min_length=1, max_length=300, pattern=r"^https?://")
    llm_api_key: str = ""
    embedding_base_url: str = Field("", max_length=300, pattern=r"^(https?://.*)?$")
    embedding_api_key: str = ""
    chat_model: str = ""
    embedding_model: str = ""
    ocr_model: str = ""
    ocr_base_url: str = ""
    docling_url: str = Field("", max_length=300, pattern=r"^(https?://.*)?$")
    docling_api_key: str = ""


# Values from the environment (the shell's launch settings), before any saved override.
_defaults: dict[str, str] = {}


def apply_overrides() -> None:
    s = get_settings()
    if not _defaults:
        _defaults.update({k: getattr(s, k) for k in EDITABLE})
    saved = embeddings.overrides()
    for k in EDITABLE:
        setattr(s, k, saved.get(k, _defaults[k]))


@router.put("/config")
async def set_config(body: ConfigIn, _: Principal = Depends(get_principal)):
    s = get_settings()
    data = {k: v.strip() for k, v in body.model_dump().items()}
    for k in SECRETS:
        if data.get(k, "").startswith(MASK):
            data[k] = getattr(s, k)
    # Keep only what differs from the launch settings: the add-on's address changes per launch.
    embeddings.save_overrides({k: v for k, v in data.items() if v != _defaults.get(k)})
    apply_overrides()
    await local_models.detect(fresh=True)
    return {k: _shown(k, v) for k, v in data.items()}


@router.post("/chatgpt/login")
async def chatgpt_login(_: Principal = Depends(get_principal)):
    try:
        state = await codex.start_login()
    except codex.CodexError as exc:
        raise HTTPException(502, str(exc)) from exc
    # The API runs on the user's PC: open the page in their browser (the app window cannot).
    await asyncio.to_thread(webbrowser.open, state["verification_url"])
    return state


@router.get("/chatgpt")
async def chatgpt_state(_: Principal = Depends(get_principal)):
    return codex.login_state()


@router.post("/chatgpt/logout")
async def chatgpt_logout(_: Principal = Depends(get_principal)):
    codex.logout()
    return codex.login_state()


@router.post("/reindex", status_code=202)
async def reindex(_: Principal = Depends(get_principal)):
    if not _reindex["running"]:
        asyncio.get_running_loop().create_task(_run_reindex())
    return _reindex
