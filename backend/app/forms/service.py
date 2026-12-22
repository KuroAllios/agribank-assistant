"""Importing form files: store the file, split it into forms, draft their descriptions."""

import hashlib
import json
import logging
import re
import shutil
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import llm, storage
from app.config import get_settings
from app.forms import extract, search
from app.models import Form

log = logging.getLogger(__name__)

ALLOWED_EXTS = {".docx", ".doc", ".xlsx", ".xls", ".pdf"}

_DRAFT_PROMPT = """Đây là một biểu mẫu nội bộ của Agribank.
Chủ đề: {topic}
Mã mẫu: {code}
Nội dung biểu mẫu:
---
{text}
---
Trả về JSON đúng định dạng sau, bằng tiếng Việt, không thêm gì khác:
{{"title": "tên ngắn gọn của biểu mẫu (không quá 15 từ)",
  "description": "1-2 câu: dùng để làm gì, ai lập, khi nào cần dùng, thuộc hệ thống nào"}}"""


async def draft(text: str, topic: str, code: str) -> dict:
    """A model's first title and description for a form; admins edit them afterwards."""
    if not text.strip():
        return {}
    msg = _DRAFT_PROMPT.format(topic=topic, code=code or "(không có)", text=text[:3500])
    out = "".join(
        [t async for t in llm.chat_stream([{"role": "user", "content": msg}], temperature=0.2)]
    )
    m = re.search(r"\{.*\}", out, re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except json.JSONDecodeError:
        data = {}
    return {k: str(data[k]).strip() for k in ("title", "description") if data.get(k)}


def _store(src: Path, filename: str) -> tuple[str, str, int]:
    """Copy into forms_dir, content-addressed. Returns (relative path, sha256, size)."""
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    rel = f"{digest[:2]}/{digest}/{storage.safe_filename(filename)}"
    dest = get_settings().forms_dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        shutil.copyfile(src, dest)
    return rel, digest, dest.stat().st_size


def abspath(form: Form) -> Path:
    base = get_settings().forms_dir.resolve()
    path = (base / form.path).resolve()
    if not path.is_relative_to(base):
        raise ValueError("Form path escapes the forms directory")
    return path


async def import_file(
    session: AsyncSession,
    src: Path,
    filename: str,
    topic: str,
    *,
    user: str = "",
    use_model: bool = True,
    drafts: dict[str, dict] | None = None,
) -> list[Form]:
    """Add the forms in one file. `drafts` (code or title -> {title, description}) skips the
    model, e.g. when re-importing descriptions written before. A file already imported (same
    content) is skipped."""
    rel, digest, size = _store(src, filename)
    if await session.scalar(select(Form.id).where(Form.sha256 == digest).limit(1)):
        return []
    forms: list[Form] = []
    for ft in extract.extract(src):
        d = (drafts or {}).get(ft.code or ft.title) or {}
        if not d and use_model:
            try:
                d = await draft(ft.text, topic, ft.code)
            except Exception:  # noqa: BLE001 - the extracted title is a fine fallback
                log.exception("form draft failed for %s %s", filename, ft.code)
        forms.append(
            Form(
                code=ft.code,
                title=(d.get("title") or ft.title or Path(filename).stem)[:300],
                description=d.get("description", ""),
                topic=topic,
                filename=filename,
                path=rel,
                sha256=digest,
                size_bytes=size,
                text=ft.text,
                updated_by=user,
            )
        )
    await search.embed_forms(forms)
    session.add_all(forms)
    await session.flush()
    return forms
