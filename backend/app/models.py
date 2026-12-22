import uuid
from datetime import datetime

from pgvector.sqlalchemy import HALFVEC
from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.config import get_settings

EMBEDDING_DIM = get_settings().embedding_dim


class Base(DeclarativeBase):
    # Fetch server-generated values (updated_at) in the same statement, so they are never
    # lazy-loaded after a commit (which async sessions cannot do).
    __mapper_args__ = {"eager_defaults": True}


def _uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def _now() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(255), primary_key=True)  # OIDC "sub"
    email: Mapped[str | None] = mapped_column(String(320))
    name: Mapped[str | None] = mapped_column(String(255))
    created_at: Mapped[datetime] = _now()
    last_seen_at: Mapped[datetime] = _now()


class Collection(Base):
    """A searchable knowledge base: a codebase, a documentation set, or sysadmin manuals."""

    __tablename__ = "collections"

    id: Mapped[uuid.UUID] = _uuid_pk()
    name: Mapped[str] = mapped_column(String(200), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # code | docs | manuals: selects chunking and answer behaviour.
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="docs")
    # Groups allowed to read (from the server edition; unused here: one local user).
    allowed_groups: Mapped[list[str]] = mapped_column(
        ARRAY(String(255)), nullable=False, default=list
    )
    # Parsed documents wait for a reviewer before they are indexed.
    require_review: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = _now()


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[uuid.UUID] = _uuid_pk()
    collection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True, nullable=False
    )
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    mime: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # pending | parsing | review | indexing | ready | failed
    status: Mapped[str] = mapped_column(String(20), default="pending", nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # The reviewable Markdown (figures as asset:<uuid>, tables marked <!--table:tN-->).
    draft: Mapped[str | None] = mapped_column(Text)
    # route, pages, warnings, tables (page + bbox per table key), seconds ...
    parse_report: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    reviewed_by: Mapped[str | None] = mapped_column(String(255))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Chunk(Base):
    __tablename__ = "chunks"

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    collection_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("collections.id", ondelete="CASCADE"), index=True, nullable=False
    )
    ord: Mapped[int] = mapped_column(Integer, nullable=False)
    # Heading path for docs ("Install > Network"), file path for code.
    title: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Markdown shown to the LLM and the user; figures are ![alt](asset:<uuid>).
    content: Mapped[str] = mapped_column(Text, nullable=False)
    # page_start/page_end, file, line_start/line_end, language, asset_ids ...
    meta: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # halfvec: HNSW indexes plain vectors only up to 2000 dims; Qwen3-Embedding-4B is 2560.
    embedding: Mapped[list[float] | None] = mapped_column(HALFVEC(EMBEDDING_DIM))
    tsv: Mapped[str | None] = mapped_column(TSVECTOR)


class Asset(Base):
    """An image extracted from a document (figure, screenshot, scanned page)."""

    __tablename__ = "assets"

    id: Mapped[uuid.UUID] = _uuid_pk()
    document_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("documents.id", ondelete="CASCADE"), index=True, nullable=False
    )
    path: Mapped[str] = mapped_column(String(500), nullable=False)
    mime: Mapped[str] = mapped_column(String(50), default="image/png", nullable=False)
    width: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    height: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer)
    # [left, top, right, bottom] page fractions, top-left origin; None for Word images.
    bbox: Mapped[list | None] = mapped_column(JSONB)
    caption: Mapped[str] = mapped_column(Text, default="", nullable=False)
    inline: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # docling | embedded | vlm | table_fallback | manual
    origin: Mapped[str] = mapped_column(String(30), default="docling", nullable=False)
    ocr_text: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class Job(Base):
    """Postgres-backed work queue (claimed with FOR UPDATE SKIP LOCKED)."""

    __tablename__ = "jobs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    kind: Mapped[str] = mapped_column(String(50), nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    # queued | running | done | failed
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True, nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    error: Mapped[str | None] = mapped_column(Text)
    run_after: Mapped[datetime] = _now()
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = _uuid_pk()
    user_id: Mapped[str] = mapped_column(String(255), index=True, nullable=False)
    title: Mapped[str] = mapped_column(String(300), default="New chat", nullable=False)
    collection_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), default=list, nullable=False
    )
    model: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = _uuid_pk()
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), index=True, nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)  # user | assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    sources: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    # Forms the answer recommends (app.forms): [{id, code, title, filename}].
    forms: Mapped[list] = mapped_column(JSONB, default=list, server_default="[]", nullable=False)
    created_at: Mapped[datetime] = _now()


class Form(Base):
    """A downloadable form people fill in (account requests, hand-over records...).

    One file can hold several forms (a "bundle" such as IPCAS CSUS/01-10): each form is a row and
    they share the file. Title, description and when_to_use are drafted by a model on upload and
    edited by admins; they are what search and the chat model see.
    """

    __tablename__ = "forms"

    id: Mapped[uuid.UUID] = _uuid_pk()
    code: Mapped[str] = mapped_column(String(40), default="", nullable=False)  # "AD-01", "CSUS/03"
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    when_to_use: Mapped[str] = mapped_column(Text, default="", nullable=False)
    topic: Mapped[str] = mapped_column(String(100), default="", nullable=False)  # "IPCAS"
    filename: Mapped[str] = mapped_column(String(300), nullable=False)  # as downloaded
    path: Mapped[str] = mapped_column(String(500), nullable=False)  # under forms_dir
    sha256: Mapped[str] = mapped_column(String(64), index=True, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)  # extracted, for drafts
    embedding: Mapped[list[float] | None] = mapped_column(HALFVEC(EMBEDDING_DIM))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    updated_by: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
