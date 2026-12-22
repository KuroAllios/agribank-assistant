"""Document jobs: parse (file -> draft) and index (approved draft -> chunks)."""

import asyncio
import logging
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import cast, delete, func, literal_column, select
from sqlalchemy.dialects.postgresql import REGCONFIG
from sqlalchemy.ext.asyncio import AsyncSession

from app import jobs, llm, storage
from app.config import get_settings
from app.ingest.chunking import chunk_markdown, embedding_text, search_text
from app.models import Asset, Chunk, Collection, Document
from app.parsing import pipeline
from app.parsing.types import ParseResult, Picture, png_bytes

log = logging.getLogger(__name__)
PICTURE_REF = re.compile(r"\(picture:(p\d+)\)")


def tsvector(title: str, body: str):
    """Title words weigh A, body words D: a match in a heading outranks a passing mention."""
    cfg = cast("simple", REGCONFIG)
    a, d = literal_column("'A'::\"char\""), literal_column("'D'::\"char\"")
    return func.setweight(func.to_tsvector(cfg, func.unaccent(title)), a).op("||")(
        func.setweight(func.to_tsvector(cfg, func.unaccent(body)), d)
    )


def _store_pictures(doc: Document, pictures: list[Picture]) -> list[Asset]:
    assets = []
    for pic in pictures:
        asset_id = uuid.uuid4()
        rel = storage.write_asset(asset_id, png_bytes(pic.image))
        assets.append(
            Asset(
                id=asset_id,
                document_id=doc.id,
                path=rel,
                mime="image/png",
                width=pic.image.width,
                height=pic.image.height,
                page=pic.page,
                bbox=pic.bbox,
                caption=pic.caption,
                inline=pic.inline,
                origin=pic.origin,
            )
        )
    return assets


def _report(result: ParseResult, key_to_asset: dict[str, str]) -> dict:
    return {
        "route": result.route,
        "pages": result.pages,
        "seconds": result.seconds,
        "toc_entries": result.toc_entries,
        "figures": sum(not p.inline for p in result.pictures),
        "icons": sum(p.inline for p in result.pictures),
        "tables": [t.__dict__ for t in result.tables],
        "warnings": [
            {**w.__dict__, "ref": key_to_asset.get(w.ref, w.ref) if w.ref else None}
            for w in result.warnings
        ],
    }


async def _delete_assets(session: AsyncSession, doc: Document) -> None:
    paths = (await session.scalars(select(Asset.path).where(Asset.document_id == doc.id))).all()
    await session.execute(delete(Asset).where(Asset.document_id == doc.id))
    for rel in paths:
        try:
            storage.asset_abspath(rel).unlink(missing_ok=True)
        except ValueError:
            pass


async def parse(session: AsyncSession, document_id: uuid.UUID) -> None:
    doc = await session.get(Document, document_id)
    if doc is None:
        return
    doc.status, doc.error = "parsing", None
    await session.commit()

    try:
        result = await pipeline.parse_file(
            Path(doc.meta["path"]), doc.filename, scan=bool(doc.meta.get("scan"))
        )
    except Exception as exc:  # noqa: BLE001 - any failure is shown on the document
        log.exception("parse failed for %s", doc.filename)
        doc.status, doc.error = "failed", f"{type(exc).__name__}: {exc}"
        await session.commit()
        return

    await _delete_assets(session, doc)
    assets = await asyncio.to_thread(_store_pictures, doc, result.pictures)
    session.add_all(assets)
    key_to_asset = {p.key: str(a.id) for p, a in zip(result.pictures, assets, strict=True)}
    doc.draft = PICTURE_REF.sub(lambda m: f"(asset:{key_to_asset[m.group(1)]})", result.markdown)
    doc.title = result.title or Path(doc.filename).stem
    doc.parse_report = _report(result, key_to_asset)
    doc.reviewed_by = doc.reviewed_at = None

    collection = await session.get(Collection, doc.collection_id)
    if collection is not None and collection.require_review:
        doc.status = "review"
    else:
        doc.status = "indexing"
        await jobs.enqueue(session, "index", document_id=doc.id)
    await session.commit()


async def index(session: AsyncSession, document_id: uuid.UUID) -> None:
    doc = await session.get(Document, document_id)
    if doc is None or not doc.draft:
        return
    s = get_settings()
    doc.status, doc.error = "indexing", None
    await session.commit()
    try:
        drafts = chunk_markdown(doc.draft, s.chunk_max_chars, s.chunk_min_chars)
        vectors = await llm.embed([embedding_text(c) for c in drafts]) if drafts else []
    except Exception as exc:  # noqa: BLE001
        log.exception("index failed for %s", doc.filename)
        doc.status, doc.error = "failed", f"Indexing failed: {type(exc).__name__}: {exc}"
        await session.commit()
        return

    # Swap chunks in one transaction: search never sees a half-indexed document.
    await session.execute(delete(Chunk).where(Chunk.document_id == doc.id))
    for i, (c, vec) in enumerate(zip(drafts, vectors, strict=True)):
        session.add(
            Chunk(
                document_id=doc.id,
                collection_id=doc.collection_id,
                ord=i,
                title=c.title,
                content=c.content,
                meta=c.meta,
                embedding=vec,
                tsv=tsvector(c.title, search_text(c)),
            )
        )
    doc.chunk_count = len(drafts)
    doc.status = "ready"
    if doc.reviewed_at is None and doc.reviewed_by is None:
        doc.meta = {**doc.meta, "indexed_unreviewed": True}
    doc.updated_at = datetime.now(UTC)
    await session.commit()


HANDLERS = {"parse": parse, "index": index}
