import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app import auth, overrides
from app.api import assets, chat, collections, documents, forms, system
from app.config import get_settings
from app.db import init_db


@asynccontextmanager
async def lifespan(_app: FastAPI):
    logging.basicConfig(level=logging.INFO)
    settings = get_settings()
    settings.assets_dir.mkdir(parents=True, exist_ok=True)
    settings.uploads_dir.mkdir(parents=True, exist_ok=True)
    if not settings.app_token:
        logging.getLogger("app").warning("APP_TOKEN not set: no access check (development only)")
    overrides.apply()
    await init_db()
    yield


app = FastAPI(title="Agribank Assistant", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def local_only(request: Request, call_next):
    """Only requests addressed to this machine (DNS rebinding guard), see app.auth."""
    if not auth.host_ok(request):
        return JSONResponse({"detail": "Forbidden host"}, status_code=403)
    return await call_next(request)


for r in (collections, documents, assets, chat, forms, system):
    app.include_router(r.router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/auth")
async def login(request: Request, token: str):
    return auth.login(request, token)


_static = get_settings().static_dir
if _static and _static.is_dir():
    # The frontend, built as static files (next build, output: "export"). Pages are plain
    # folders with index.html; anything unknown gets the app shell, which routes client-side.
    app.mount("/_next", StaticFiles(directory=_static / "_next"), name="next")

    # HEAD too: the frontend prefetches pages with HEAD requests.
    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    async def frontend(path: str):
        target = (_static / path).resolve()
        if target.is_relative_to(_static.resolve()):
            if target.is_file():
                return FileResponse(target)
            if (target / "index.html").is_file():
                return FileResponse(target / "index.html")
        return FileResponse(_static / "index.html")
