"""Chat through a ChatGPT subscription (the Codex endpoint), signed in with a device code.

Chat answers only: the Codex endpoint has no embeddings, so an embedding server is still needed.
Same flow as the Codex CLI and other apps: the user opens auth.openai.com/codex/device, enters a
short code, and we poll. Tokens are kept in <data_dir>/codex_oauth.json and refreshed before they
expire. Requests go to the Responses API at chatgpt.com/backend-api/codex (stream only, store off).
"""

import asyncio
import base64
import json
import logging
import time
from collections.abc import AsyncIterator
from pathlib import Path

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)

CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
TOKEN_URL = "https://auth.openai.com/oauth/token"
DEVICE_USERCODE_URL = "https://auth.openai.com/api/accounts/deviceauth/usercode"
DEVICE_TOKEN_URL = "https://auth.openai.com/api/accounts/deviceauth/token"
DEVICE_CALLBACK_URL = "https://auth.openai.com/deviceauth/callback"
DEVICE_VERIFICATION_URL = "https://auth.openai.com/codex/device"
BASE_URL = "https://chatgpt.com/backend-api/codex"
# Client attribution sent with every request (as in the Octop fork). Change here if it stops
# being accepted.
ORIGINATOR = "openclaw"
CLIENT_VERSION = "2026.6.9"
POLL_TIMEOUT_S = 15 * 60
EXPIRY_BUFFER_S = 5 * 60


class CodexError(RuntimeError):
    pass


# --- tokens ---


def _token_file() -> Path:
    return get_settings().data_dir / "codex_oauth.json"


def _jwt_payload(token: str) -> dict:
    try:
        part = token.split(".")[1]
        return json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4)))
    except (IndexError, ValueError):
        return {}


def _credentials(data: dict, previous: dict | None = None) -> dict:
    access = data["access_token"]
    payload = _jwt_payload(access)
    auth = payload.get("https://api.openai.com/auth") or {}
    return {
        "access": access,
        "refresh": data.get("refresh_token") or (previous or {}).get("refresh", ""),
        "expires": int(payload.get("exp") or time.time() + int(data.get("expires_in", 3600))),
        "account_id": auth.get("chatgpt_account_id") or (previous or {}).get("account_id", ""),
        "email": (payload.get("https://api.openai.com/profile") or {}).get("email", "")
        or (previous or {}).get("email", ""),
    }


def _load() -> dict | None:
    try:
        return json.loads(_token_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _save(cred: dict) -> None:
    path = _token_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cred), encoding="utf-8")


def logout() -> None:
    _token_file().unlink(missing_ok=True)
    _login.clear()


def account() -> dict | None:
    """Who is signed in, without secrets."""
    cred = _load()
    return {"email": cred.get("email", ""), "account_id": cred["account_id"]} if cred else None


_refresh_lock = asyncio.Lock()


async def _access() -> tuple[str, str]:
    cred = _load()
    if not cred:
        raise CodexError("Chưa đăng nhập tài khoản ChatGPT (Cài đặt → Hỏi đáp).")
    if time.time() < cred["expires"] - EXPIRY_BUFFER_S:
        return cred["access"], cred["account_id"]
    async with _refresh_lock:
        cred = _load() or cred
        if time.time() < cred["expires"] - EXPIRY_BUFFER_S:
            return cred["access"], cred["account_id"]
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                TOKEN_URL,
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": cred["refresh"],
                    "client_id": CLIENT_ID,
                },
            )
        if resp.status_code >= 400:
            raise CodexError(
                f"Phiên ChatGPT đã hết hạn: đăng nhập lại trong Cài đặt. (HTTP {resp.status_code})"
            )
        cred = _credentials(resp.json(), cred)
        _save(cred)
        return cred["access"], cred["account_id"]


def _headers(token: str, account_id: str) -> dict:
    h = {
        "Authorization": f"Bearer {token}",
        "originator": ORIGINATOR,
        "version": CLIENT_VERSION,
        "User-Agent": f"{ORIGINATOR}/{CLIENT_VERSION}",
    }
    if account_id:
        h["chatgpt-account-id"] = account_id
    return h


# --- device-code sign-in (one at a time) ---

_login: dict = {}


async def start_login() -> dict:
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(DEVICE_USERCODE_URL, json={"client_id": CLIENT_ID})
    if resp.status_code >= 400:
        raise CodexError(f"Không bắt đầu được đăng nhập ChatGPT (HTTP {resp.status_code}).")
    body = resp.json()
    device_auth_id = body.get("device_auth_id", "")
    user_code = body.get("user_code") or body.get("usercode") or ""
    if not device_auth_id or not user_code:
        raise CodexError("OpenAI trả về dữ liệu đăng nhập không hợp lệ.")
    _login.clear()
    _login.update(
        state="waiting",
        user_code=user_code,
        verification_url=DEVICE_VERIFICATION_URL,
        error="",
    )
    interval = float(body.get("interval") or 5)
    asyncio.get_running_loop().create_task(_poll(device_auth_id, user_code, interval))
    return login_state()


def login_state() -> dict:
    acct = account()
    if acct and _login.get("state") != "waiting":
        return {"state": "signed_in", **acct}
    return {k: _login.get(k, "") for k in ("state", "user_code", "verification_url", "error")}


async def _poll(device_auth_id: str, user_code: str, interval: float) -> None:
    deadline = time.monotonic() + POLL_TIMEOUT_S
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            while time.monotonic() < deadline and _login.get("user_code") == user_code:
                await asyncio.sleep(interval)
                resp = await client.post(
                    DEVICE_TOKEN_URL,
                    json={"device_auth_id": device_auth_id, "user_code": user_code},
                )
                if resp.status_code in (403, 404):
                    continue  # not approved yet
                resp.raise_for_status()
                data = resp.json()
                if not (data.get("authorization_code") and data.get("code_verifier")):
                    continue
                tok = await client.post(
                    TOKEN_URL,
                    data={
                        "grant_type": "authorization_code",
                        "client_id": CLIENT_ID,
                        "code": data["authorization_code"],
                        "code_verifier": data["code_verifier"],
                        "redirect_uri": DEVICE_CALLBACK_URL,
                    },
                )
                tok.raise_for_status()
                _save(_credentials(tok.json()))
                _login.update(state="signed_in")
                return
        if _login.get("user_code") == user_code:
            _login.update(state="error", error="Hết thời gian chờ: bắt đầu đăng nhập lại.")
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        log.warning("ChatGPT sign-in failed: %s", exc)
        _login.update(state="error", error=f"Đăng nhập thất bại: {type(exc).__name__}")


# --- models and chat ---


async def models() -> list[dict]:
    """The account's models: [{id, name, context, vision}]."""
    token, account_id = await _access()
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(
            f"{BASE_URL}/models",
            headers=_headers(token, account_id),
            params={"client_version": CLIENT_VERSION},
        )
    if resp.status_code >= 400:
        raise CodexError(f"Không lấy được danh sách mô hình ChatGPT (HTTP {resp.status_code}).")
    out, seen = [], set()
    for m in resp.json().get("models", []):
        slug = (m.get("slug") or "").strip()
        if not slug or slug in seen or m.get("visibility", "list") != "list":
            continue
        seen.add(slug)
        out.append(
            {
                "id": slug,
                "name": (m.get("display_name") or slug).strip(),
                "context": m.get("context_window"),
                "vision": "image" in (m.get("input_modalities") or []),
            }
        )
    return out


def _text(content) -> str:
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") for p in content or [] if isinstance(p, dict))


def _payload(messages: list[dict], model: str) -> dict:
    """Chat-completions messages as a Responses request: system text becomes `instructions`."""
    system = "\n\n".join(_text(m["content"]) for m in messages if m["role"] == "system")
    items = [
        {"role": m["role"], "content": _text(m["content"])}
        for m in messages
        if m["role"] in ("user", "assistant")
    ]
    return {
        "model": model,
        "instructions": system or "You are a helpful assistant.",
        "input": items,
        "stream": True,
        "store": False,
    }


async def stream(messages: list[dict], model: str) -> AsyncIterator[str]:
    token, account_id = await _access()
    headers = {**_headers(token, account_id), "Accept": "text/event-stream"}
    async with httpx.AsyncClient(timeout=httpx.Timeout(300, connect=15)) as client:
        async with client.stream(
            "POST", f"{BASE_URL}/responses", headers=headers, json=_payload(messages, model)
        ) as resp:
            if resp.status_code >= 400:
                body = (await resp.aread()).decode(errors="replace")[:300]
                raise CodexError(f"ChatGPT từ chối yêu cầu (HTTP {resp.status_code}): {body}")
            async for line in resp.aiter_lines():
                if not line.startswith("data: "):
                    continue
                data = line[6:]
                if data == "[DONE]":
                    break
                try:
                    event = json.loads(data)
                except ValueError:
                    continue
                kind = event.get("type", "")
                if kind == "response.output_text.delta":
                    yield event.get("delta", "")
                elif kind in ("response.failed", "error"):
                    err = (event.get("response") or {}).get("error") or event.get("error") or {}
                    raise CodexError(f"ChatGPT báo lỗi: {err.get('message') or kind}")


async def complete(messages: list[dict], model: str) -> str:
    return "".join([t async for t in stream(messages, model)])
