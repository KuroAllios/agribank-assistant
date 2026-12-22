"""Which embedding model built the index, and its vector size.

Users pick their own embedding model, so the size is not known in advance and can change. It is
kept in data_dir/state.json:
- nothing indexed yet: the columns are resized to the current model on first use;
- the model changed after indexing: searches and new documents stop with a clear message until
  the user rebuilds the index (reindex()), which re-embeds every chunk and form.
"""

import json
import logging

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings

log = logging.getLogger(__name__)

DEFAULT_DIM = 1024  # Qwen3-Embedding-0.6B: the column size before any model was seen


class EmbeddingMismatch(RuntimeError):
    pass


def _state() -> dict:
    try:
        return json.loads(get_settings().state_file.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _save(**kv) -> None:
    path = get_settings().state_file
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**_state(), **kv}, ensure_ascii=False, indent=1))


def overrides() -> dict:
    """Settings changed on the settings page (model server, model choices)."""
    return _state().get("config", {})


def save_overrides(config: dict) -> None:
    _save(config=config)


def stored_dim() -> int:
    return int(_state().get("embedding_dim") or DEFAULT_DIM)


def stored_model() -> str:
    return _state().get("embedding_model", "")


async def _column_dim(session: AsyncSession) -> int:
    return int(
        await session.scalar(
            text(
                "SELECT atttypmod FROM pg_attribute WHERE attrelid = 'chunks'::regclass "
                "AND attname = 'embedding'"
            )
        )
    )


async def _indexed(session: AsyncSession) -> int:
    from app.models import Chunk

    return int(await session.scalar(select(func.count()).where(Chunk.embedding.is_not(None))))


async def _resize(session: AsyncSession, dim: int) -> None:
    from app.db import EMBEDDING_INDEX_DDL

    await session.execute(text("DROP INDEX IF EXISTS chunks_embedding_hnsw"))
    for table in ("chunks", "forms"):
        await session.execute(
            text(f"ALTER TABLE {table} ALTER COLUMN embedding TYPE halfvec({dim}) USING NULL")
        )
    await session.execute(text(EMBEDDING_INDEX_DDL))


async def ensure(session: AsyncSession, model: str, dim: int) -> None:
    """Call before storing or searching vectors from `model` (`dim` long)."""
    if stored_model() == model and stored_dim() == dim:
        return
    if stored_model() and await _indexed(session):
        raise EmbeddingMismatch(
            f"Chỉ mục được tạo bằng mô hình embedding “{stored_model()}”, hiện đang dùng "
            f"“{model}”. Vào Cài đặt → Lập chỉ mục lại."
        )
    if await _column_dim(session) != dim:
        log.info("embedding columns resized to %d (%s)", dim, model)
        await _resize(session, dim)
    await session.commit()
    _save(embedding_model=model, embedding_dim=dim)


def status(current_model: str) -> dict:
    return {
        "index_model": stored_model() or None,
        "index_dim": stored_dim(),
        "current_model": current_model or None,
        "reindex_needed": bool(
            stored_model() and current_model and stored_model() != current_model
        ),
    }


async def reindex(session: AsyncSession) -> int:
    """Re-embed every chunk and form with the current model. Returns the number of vectors."""
    from app import llm
    from app.forms import search as form_search
    from app.ingest.chunking import embedding_text
    from app.models import Chunk, Form

    model, dim = await llm.embedding_probe()
    if await _column_dim(session) != dim:
        await _resize(session, dim)
    else:
        await session.execute(text("UPDATE chunks SET embedding = NULL"))
        await session.execute(text("UPDATE forms SET embedding = NULL"))
    await session.commit()
    _save(embedding_model=model, embedding_dim=dim)

    done = 0
    batch = get_settings().embedding_batch_size * 4
    while True:
        chunks = (
            await session.scalars(select(Chunk).where(Chunk.embedding.is_(None)).limit(batch))
        ).all()
        if not chunks:
            break
        vectors = await llm.embed([embedding_text(c) for c in chunks])
        for c, v in zip(chunks, vectors, strict=True):
            c.embedding = v
        await session.commit()
        done += len(chunks)
    forms = (await session.scalars(select(Form))).all()
    if forms:
        await form_search.embed_forms(list(forms))
        await session.commit()
        done += len(forms)
    return done
