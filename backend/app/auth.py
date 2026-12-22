"""Local access: one person on their own PC.

The desktop shell starts the API with a random APP_TOKEN and opens the window at
/auth?token=... ; that sets an HttpOnly, SameSite=Strict cookie and every API call must carry it.
So other programs and web pages on the PC cannot use the API (a page can make the browser send
requests to 127.0.0.1, but not with this cookie). Requests must also name this machine in
the Host header, which defeats DNS rebinding. Without APP_TOKEN (development) every request is
the local user.
"""

import getpass
import hmac
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_session
from app.models import User

COOKIE = "ab_session"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}


@dataclass(frozen=True)
class Principal:
    sub: str
    email: str | None = None
    name: str | None = None
    roles: frozenset[str] = field(default_factory=frozenset)
    groups: frozenset[str] = field(default_factory=frozenset)

    @property
    def is_admin(self) -> bool:
        return True  # the person at this PC manages everything


def _local_name() -> str:
    try:
        return getpass.getuser()
    except Exception:  # noqa: BLE001
        return "Người dùng"


LOCAL = Principal(sub="local", name=_local_name())


def host_ok(request: Request) -> bool:
    host = (request.headers.get("host") or "").rsplit(":", 1)[0].lower()
    return host in LOCAL_HOSTS


def token_ok(request: Request) -> bool:
    token = get_settings().app_token
    if not token:
        return True
    given = request.cookies.get(COOKIE, "")
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        given = header[7:].strip()
    return bool(given) and hmac.compare_digest(given, token)


def login(request: Request, token: str) -> RedirectResponse:
    """The shell's first page: swap the launch token for the session cookie."""
    expected = get_settings().app_token
    if not expected or not hmac.compare_digest(token, expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Mở ứng dụng từ biểu tượng trên máy.")
    resp = RedirectResponse("/", status_code=303)
    resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", path="/")
    return resp


async def get_principal(
    request: Request, session: AsyncSession = Depends(get_session)
) -> Principal:
    if not host_ok(request) or not token_ok(request):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Mở ứng dụng từ biểu tượng trên máy.")
    stmt = insert(User).values(id=LOCAL.sub, email=None, name=LOCAL.name)
    stmt = stmt.on_conflict_do_update(
        index_elements=[User.id], set_={"name": LOCAL.name, "last_seen_at": func.now()}
    )
    await session.execute(stmt)
    await session.commit()
    return LOCAL


def require_admin(principal: Principal = Depends(get_principal)) -> Principal:
    return principal
