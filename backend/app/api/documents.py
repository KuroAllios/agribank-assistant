"""Documents: upload, parse status, review (draft editing, page view, figure crops), approve."""

import asyncio
import hashlib
import io
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path

import pypdfium2 as pdfium
from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import access, jobs, storage
from app.auth import Principal, get_principal
from app.config import get_settings
from app.db import get_session
from app.ingest.chunking import chunk_markdown
from app.models import Asset, Chunk, Document
from app.parsing import office
from app.parsing.pipeline import SUPPORTED_EXTS
from app.parsing.types import png_bytes

router = APIRouter(prefix="/api", tags=["documents"])
PAGE_SCALE = 1.5


class DocumentSummary(BaseModel):
    id: uuid.UUID
    collection_id: uuid.UUID
    filename: str
    title: str
    status: str
    error: str | None
    size_bytes: int
    chunk_count: int
    pages: int | None = None
    warnings: int = 0
    reviewed_by: str | None
    reviewed_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AssetOut(BaseModel):
    id: uuid.UUID
    page: int | None
    bbox: list[float] | None
    width: int
    height: int
    caption: str
    inline: bool
    origin: str


class DocumentDetail(DocumentSummary):
    draft: str | None
    parse_report: dict
    assets: list[AssetOut]
    can_manage: bool
    has_preview: bool


class DraftIn(BaseModel):
    draft: str


class CropIn(BaseModel):
    page: int = Field(ge=1)
    bbox: list[float] = Field(min_length=4, max_length=4)  # [l, t, r, b] page fractions
    caption: str = ""


def _summary(doc: Document) -> dict:
    report = doc.parse_report or {}
    return {
        **{k: getattr(doc, k) for k in DocumentSummary.model_fields if hasattr(doc, k)},
        "pages": report.get("pages"),
        "warnings": len(report.get("warnings", [])),
    }


async def remove_document(session: AsyncSession, doc: Document) -> None:
    paths = (await session.scalars(select(Asset.path).where(Asset.document_id == doc.id))).all()
    await session.delete(doc)
    storage.remove_document_files(doc.id, list(paths))
    preview = _preview_cache(doc.id)
    preview.unlink(missing_ok=True)


@router.get("/collections/{collection_id}/documents", response_model=list[DocumentSummary])
async def list_documents(
    collection_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    await access.get_collection(session, collection_id, principal)
    docs = await session.scalars(
        select(Document)
        .where(Document.collection_id == collection_id)
        .order_by(Document.created_at.desc())
    )
    return [_summary(d) for d in docs]


@router.post(
    "/collections/{collection_id}/documents",
    response_model=list[DocumentSummary],
    status_code=status.HTTP_201_CREATED,
)
async def upload_documents(
    collection_id: uuid.UUID,
    files: list[UploadFile],
    scan: bool = Form(False),
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    await access.get_collection(session, collection_id, principal, manage=True)
    limit = get_settings().max_upload_mb * 1024 * 1024
    created = []
    for upload in files:
        name = Path(upload.filename or "file").name
        if Path(name).suffix.lower() not in SUPPORTED_EXTS:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST,
                f"{name}: unsupported type. Supported: {', '.join(sorted(SUPPORTED_EXTS))}",
            )
        doc = Document(
            id=uuid.uuid4(),
            collection_id=collection_id,
            filename=name,
            mime=upload.content_type or "",
            sha256="",
            uploaded_by=principal.sub,
        )
        dest = storage.upload_path(doc.id, name)
        digest, size = hashlib.sha256(), 0
        with dest.open("wb") as f:
            while chunk := await upload.read(1 << 20):
                size += len(chunk)
                if size > limit:
                    f.close()
                    storage.remove_document_files(doc.id, [])
                    raise HTTPException(
                        status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, f"{name} vượt dung lượng cho phép"
                    )
                digest.update(chunk)
                f.write(chunk)
        doc.sha256, doc.size_bytes = digest.hexdigest(), size
        doc.meta = {"path": str(dest), "scan": scan}
        session.add(doc)
        await jobs.enqueue(session, "parse", document_id=doc.id)
        created.append(doc)
    await session.commit()
    return [_summary(d) for d in created]


@router.get("/documents/{document_id}", response_model=DocumentDetail)
async def get_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, collection = await access.get_document(session, document_id, principal)
    assets = await session.scalars(
        select(Asset).where(Asset.document_id == doc.id).order_by(Asset.page, Asset.created_at)
    )
    return {
        **_summary(doc),
        "draft": doc.draft,
        "parse_report": doc.parse_report,
        "assets": [AssetOut.model_validate(a, from_attributes=True) for a in assets],
        "can_manage": access.can_manage(collection, principal),
        "has_preview": Path(doc.filename).suffix.lower() == ".pdf"
        or _preview_cache(doc.id).exists(),
    }


@router.put("/documents/{document_id}/draft", response_model=DocumentSummary)
async def save_draft(
    document_id: uuid.UUID,
    body: DraftIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, _ = await access.get_document(session, document_id, principal, manage=True)
    if doc.status in ("pending", "parsing"):
        raise HTTPException(status.HTTP_409_CONFLICT, "Tài liệu đang được phân tích")
    doc.draft = body.draft
    # Edited after approval: needs approval again; old chunks stay searchable meanwhile.
    if doc.status in ("ready", "failed"):
        doc.status = "review"
    await session.commit()
    return _summary(doc)


@router.post("/documents/{document_id}/approve", response_model=DocumentSummary)
async def approve(
    document_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, _ = await access.get_document(session, document_id, principal, manage=True)
    if not doc.draft:
        raise HTTPException(status.HTTP_409_CONFLICT, "Chưa có nội dung để duyệt")
    doc.reviewed_by = principal.name or principal.email or principal.sub
    doc.reviewed_at = datetime.now(UTC)
    doc.status = "indexing"
    await jobs.enqueue(session, "index", document_id=doc.id)
    await session.commit()
    return _summary(doc)


@router.post("/documents/{document_id}/reparse", response_model=DocumentSummary)
async def reparse(
    document_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, _ = await access.get_document(session, document_id, principal, manage=True)
    doc.status, doc.error = "pending", None
    await jobs.enqueue(session, "parse", document_id=doc.id)
    await session.commit()
    return _summary(doc)


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, _ = await access.get_document(session, document_id, principal, manage=True)
    await session.execute(delete(Chunk).where(Chunk.document_id == doc.id))
    await remove_document(session, doc)
    await session.commit()


@router.get("/documents/{document_id}/original")
async def original(
    document_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, _ = await access.get_document(session, document_id, principal)
    return FileResponse(doc.meta["path"], filename=doc.filename)


# --- Page view (source pane of the review editor) ---


def _preview_cache(document_id: uuid.UUID) -> Path:
    return get_settings().data_dir / "previews" / f"{document_id}.pdf"


async def _preview_pdf(doc: Document) -> Path:
    """The PDF shown in the source pane: the original, or a LibreOffice rendering."""
    src = Path(doc.meta["path"])
    if src.suffix.lower() == ".pdf":
        return src
    cached = _preview_cache(doc.id)
    if not cached.exists():
        try:
            out = await office.convert(src, "pdf", cached.parent / f"tmp-{doc.id}")
        except office.OfficeError as exc:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"Không có ảnh trang: {exc}") from exc
        out.replace(cached)
        out.parent.rmdir()
    return cached


# PDFium is not thread-safe: concurrent renders from asyncio.to_thread corrupt its heap
# and crash the process. Every PDFium call in this module runs under this lock.
_PDFIUM = threading.Lock()


def _page_count(path: Path) -> int:
    with _PDFIUM:
        return _page_count_unlocked(path)


def _page_count_unlocked(path: Path) -> int:
    pdf = pdfium.PdfDocument(str(path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def _render(path: Path, page: int, bbox: list[float] | None, scale: float) -> bytes:
    with _PDFIUM:
        return _render_unlocked(path, page, bbox, scale)


def _render_unlocked(path: Path, page: int, bbox: list[float] | None, scale: float) -> bytes:
    pdf = pdfium.PdfDocument(str(path))
    try:
        if not 1 <= page <= len(pdf):
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Không có trang này")
        p = pdf[page - 1]
        crop = (0, 0, 0, 0)
        if bbox is not None:
            w, h = p.get_size()
            left, top, right, bottom = (min(max(v, 0.0), 1.0) for v in bbox)
            crop = (left * w, (1 - bottom) * h, (1 - right) * w, top * h)
        img = p.render(scale=scale, crop=crop).to_pil()
        if bbox is None:
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="JPEG", quality=85)
            return buf.getvalue()
        return png_bytes(img)
    finally:
        pdf.close()


@router.get("/documents/{document_id}/pages")
async def page_info(
    document_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, _ = await access.get_document(session, document_id, principal)
    pdf = await _preview_pdf(doc)
    return {"pages": await asyncio.to_thread(_page_count, pdf)}


@router.get("/documents/{document_id}/pages/{page}")
async def page_image(
    document_id: uuid.UUID,
    page: int,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    doc, _ = await access.get_document(session, document_id, principal)
    pdf = await _preview_pdf(doc)
    data = await asyncio.to_thread(_render, pdf, page, None, PAGE_SCALE)
    return Response(
        data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"}
    )


@router.post("/documents/{document_id}/crops", response_model=AssetOut)
async def crop_figure(
    document_id: uuid.UUID,
    body: CropIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    """Cut a figure out of a page (missed or badly cropped screenshot)."""
    doc, _ = await access.get_document(session, document_id, principal, manage=True)
    left, top, right, bottom = body.bbox
    if right - left < 0.01 or bottom - top < 0.01:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Vùng chọn quá nhỏ")
    pdf = await _preview_pdf(doc)
    data = await asyncio.to_thread(_render, pdf, body.page, body.bbox, 2.0)
    from PIL import Image

    with Image.open(io.BytesIO(data)) as img:
        width, height = img.size
    asset = Asset(
        id=uuid.uuid4(),
        document_id=doc.id,
        path="",
        width=width,
        height=height,
        page=body.page,
        bbox=body.bbox,
        caption=body.caption,
        origin="manual",
    )
    asset.path = storage.write_asset(asset.id, data)
    session.add(asset)
    await session.commit()
    return AssetOut.model_validate(asset, from_attributes=True)


class ChunkPreview(BaseModel):
    title: str
    content: str
    meta: dict


@router.post("/documents/{document_id}/chunks/preview", response_model=list[ChunkPreview])
async def preview_chunks(
    document_id: uuid.UUID,
    body: DraftIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    await access.get_document(session, document_id, principal)
    s = get_settings()
    return [c.__dict__ for c in chunk_markdown(body.draft, s.chunk_max_chars, s.chunk_min_chars)]
