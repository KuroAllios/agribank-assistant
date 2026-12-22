"""Downloadable forms: everyone signed in can list and download; admins curate."""

import tempfile
import uuid
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi import Form as FormField
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import Principal, get_principal, require_admin
from app.db import get_session
from app.forms import search, service
from app.models import Form

router = APIRouter(prefix="/api", tags=["forms"])

_MAX_FORM_MB = 50


class FormOut(BaseModel):
    id: uuid.UUID
    code: str
    title: str
    description: str
    when_to_use: str
    topic: str
    filename: str
    size_bytes: int
    enabled: bool
    shared_file: bool  # the file holds other forms too (a bundle)
    updated_by: str
    updated_at: datetime


class FormPatch(BaseModel):
    code: str | None = Field(default=None, max_length=40)
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = None
    when_to_use: str | None = None
    topic: str | None = Field(default=None, max_length=100)
    enabled: bool | None = None


async def _out(session: AsyncSession, forms: list[Form]) -> list[dict]:
    counts = dict(
        (
            await session.execute(
                select(Form.sha256, func.count())
                .where(Form.sha256.in_({f.sha256 for f in forms}))
                .group_by(Form.sha256)
            )
        ).all()
    )
    return [
        {
            **{c: getattr(f, c) for c in FormOut.model_fields if hasattr(f, c)},
            "shared_file": counts.get(f.sha256, 1) > 1,
        }
        for f in forms
    ]


async def _get(session: AsyncSession, form_id: uuid.UUID) -> Form:
    form = await session.get(Form, form_id)
    if form is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy biểu mẫu")
    return form


@router.get("/forms", response_model=list[FormOut])
async def list_forms(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
):
    stmt = select(Form).order_by(Form.topic, Form.code, Form.title)
    if not principal.is_admin:
        stmt = stmt.where(Form.enabled)
    return await _out(session, list(await session.scalars(stmt)))


@router.get("/forms/{form_id}/download")
async def download_form(
    form_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    form = await _get(session, form_id)
    if not form.enabled and not principal.is_admin:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy biểu mẫu")
    path = service.abspath(form)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tệp biểu mẫu không còn trên máy chủ")
    return FileResponse(path, filename=form.filename)


@router.patch("/admin/forms/{form_id}", response_model=FormOut)
async def update_form(
    form_id: uuid.UUID,
    body: FormPatch,
    admin: Principal = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    form = await _get(session, form_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        setattr(form, k, v.strip() if isinstance(v, str) else v)
    if changes.keys() - {"enabled"}:
        await search.embed_forms([form])
    form.updated_by = admin.name or admin.sub
    await session.commit()
    await session.refresh(form)
    return (await _out(session, [form]))[0]


@router.post("/admin/forms", response_model=list[FormOut])
async def upload_form(
    file: UploadFile,
    topic: str = FormField(min_length=1, max_length=100),
    admin: Principal = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    """Add a form file. A .docx is split into the forms it holds, each with a drafted title and
    description to review; other types (PDF, Excel, .doc) become one form to describe by hand."""
    name = Path(file.filename or "bieu-mau").name
    if Path(name).suffix.lower() not in service.ALLOWED_EXTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Chỉ nhận tệp Word, Excel hoặc PDF")
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp) / "upload"
        size = 0
        with dest.open("wb") as f:
            while chunk := await file.read(1 << 20):
                size += len(chunk)
                if size > _MAX_FORM_MB * 1024 * 1024:
                    raise HTTPException(
                        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        f"Tệp vượt quá {_MAX_FORM_MB} MB",
                    )
                f.write(chunk)
        renamed = dest.with_name(name)
        dest.rename(renamed)
        forms = await service.import_file(
            session, renamed, name, topic.strip(), user=admin.name or admin.sub
        )
    if not forms:
        raise HTTPException(status.HTTP_409_CONFLICT, "Tệp này đã có trong danh sách biểu mẫu")
    await session.commit()
    return await _out(session, forms)


@router.delete("/admin/forms/{form_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_form(
    form_id: uuid.UUID,
    _: Principal = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    form = await _get(session, form_id)
    path = service.abspath(form)
    others = await session.scalar(
        select(func.count()).where(Form.sha256 == form.sha256, Form.id != form.id)
    )
    await session.delete(form)
    await session.commit()
    if not others:
        path.unlink(missing_ok=True)
