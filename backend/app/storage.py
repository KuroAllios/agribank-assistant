"""Files on the shared data volume: original uploads and extracted images."""

import hashlib
import re
import uuid
from pathlib import Path

from app.config import get_settings

_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str) -> str:
    name = Path(name.replace("\\", "/")).name
    cleaned = _SAFE_RE.sub("_", name).strip("._")
    return cleaned[:200] or "file"


def upload_path(document_id: uuid.UUID, filename: str) -> Path:
    d = get_settings().uploads_dir / str(document_id)
    d.mkdir(parents=True, exist_ok=True)
    return d / safe_filename(filename)


def asset_relpath(asset_id: uuid.UUID, ext: str = "png") -> str:
    s = str(asset_id)
    return f"{s[:2]}/{s}.{ext}"


def write_asset(asset_id: uuid.UUID, data: bytes, ext: str = "png") -> str:
    rel = asset_relpath(asset_id, ext)
    path = get_settings().assets_dir / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return rel


def asset_abspath(rel: str) -> Path:
    base = get_settings().assets_dir.resolve()
    path = (base / rel).resolve()
    if not path.is_relative_to(base):
        raise ValueError("Asset path escapes the asset directory")
    return path


def remove_document_files(document_id: uuid.UUID, asset_paths: list[str]) -> None:
    for rel in asset_paths:
        try:
            asset_abspath(rel).unlink(missing_ok=True)
        except ValueError:
            pass
    folder = get_settings().uploads_dir / str(document_id)
    if folder.is_dir():
        for p in folder.iterdir():
            p.unlink(missing_ok=True)
        folder.rmdir()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()
