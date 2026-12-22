"""Settings page: model server, chosen models, index state, rebuild."""

import asyncio
import io
import json
import logging
import os
import platform
import re
import sys
import webbrowser
import zipfile
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import codex, embeddings, local_models, overrides
from app.auth import Principal, get_principal
from app.config import get_settings
from app.db import SessionLocal
from app.parsing import docling_client

router = APIRouter(prefix="/api/system", tags=["system"])
log = logging.getLogger(__name__)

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
        "config": {k: _shown(k, getattr(s, k)) for k in overrides.EDITABLE},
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


@router.put("/config")
async def set_config(body: ConfigIn, _: Principal = Depends(get_principal)):
    s = get_settings()
    data = {k: v.strip() for k, v in body.model_dump().items()}
    for k in SECRETS:
        if data.get(k, "").startswith(MASK):
            data[k] = getattr(s, k)
    overrides.save(data)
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


# --- Log export: one zip the user can send when something goes wrong ---------------------------

LOG_TAIL = 2 * 1024 * 1024  # last 2 MB of each log
_TOKEN_RE = re.compile(r"(sk-[A-Za-z0-9_-]{8,}|Bearer\s+[A-Za-z0-9._-]{8,})")


def _secrets() -> list[str]:
    s = get_settings()
    found = [getattr(s, k) for k in SECRETS] + [os.environ.get("APP_TOKEN", "")]
    found.append(urlsplit(s.database_url).password or "")
    return [v for v in found if len(v) >= 6]


def _scrub(text: str, secrets: list[str]) -> str:
    for v in secrets:
        text = text.replace(v, MASK)
    return _TOKEN_RE.sub(MASK, text)


def _log_dir() -> Path:
    """Logs sit beside the data folder (data/files -> data/logs) in the installed app."""
    s = get_settings()
    for d in (s.data_dir.parent / "logs", s.data_dir / "logs"):
        if d.is_dir():
            return d
    return s.data_dir.parent / "logs"


def _tail(path: Path) -> str:
    with path.open("rb") as f:
        f.seek(max(0, path.stat().st_size - LOG_TAIL))
        return f.read().decode("utf-8", errors="replace")


@router.get("/logs")
async def export_logs(p: Principal = Depends(get_principal)):
    secrets = _secrets()
    try:
        state = await status(fresh=False, _=p)
    except Exception as exc:  # noqa: BLE001 - the export must work when the app is broken
        state = {"error": f"{type(exc).__name__}: {exc}"}
    # Model lists are long and say nothing about the error.
    for k in ("server", "embedding_server"):
        if isinstance(state.get(k), dict):
            state[k] = {a: b for a, b in state[k].items() if not isinstance(b, list)}
    info = {
        "time": datetime.now().astimezone().isoformat(timespec="seconds"),
        "app_version": os.environ.get("APP_VERSION", ""),
        "os": platform.platform(),
        "python": sys.version.split()[0],
        "status": state,
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "info.json",
            _scrub(json.dumps(info, ensure_ascii=False, indent=2, default=str), secrets),
        )
        logs = _log_dir()
        for f in sorted(logs.glob("*.log")) if logs.is_dir() else []:
            z.writestr(f"logs/{f.name}", _scrub(_tail(f), secrets))
    name = f"nhat-ky-{datetime.now():%Y%m%d-%H%M}.zip"
    return Response(
        buf.getvalue(),
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )
