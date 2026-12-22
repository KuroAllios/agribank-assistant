from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models import Base

# No client-side prepared statement cache: changing the embedding model resizes the vector
# columns (ALTER TABLE), and pooled connections, here and in the worker, would otherwise fail
# once each with "cached statement plan is invalid". The cost is negligible at this scale.
engine = create_async_engine(
    get_settings().database_url,
    pool_size=10,
    max_overflow=10,
    connect_args={"prepared_statement_cache_size": 0},
)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)

EMBEDDING_INDEX_DDL = (
    "CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw "
    "ON chunks USING hnsw (embedding halfvec_cosine_ops)"
)

# Indexes that SQLAlchemy metadata cannot express.
_EXTRA_DDL = [
    EMBEDDING_INDEX_DDL,
    "CREATE INDEX IF NOT EXISTS chunks_tsv_gin ON chunks USING gin (tsv)",
    "CREATE INDEX IF NOT EXISTS chunks_doc_ord ON chunks (document_id, ord)",
    "CREATE INDEX IF NOT EXISTS jobs_queue ON jobs (status, run_after)",
    # Columns added after tables existed (create_all does not alter tables).
    "ALTER TABLE messages ADD COLUMN IF NOT EXISTS forms JSONB NOT NULL DEFAULT '[]'",
]


async def init_db() -> None:
    """Create extensions, tables and indexes. Idempotent; safe on every start.

    Schema changes after the first release should move to Alembic migrations.
    """
    async with engine.begin() as conn:
        # Serialise concurrent starts (api + worker) so CREATE statements don't race.
        await conn.execute(text("SELECT pg_advisory_xact_lock(724001)"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        await conn.execute(text("CREATE EXTENSION IF NOT EXISTS unaccent"))
        await conn.run_sync(Base.metadata.create_all)
        for ddl in _EXTRA_DDL:
            await conn.execute(text(ddl))


async def get_session() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session
