import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app import access
from app.auth import Principal, get_principal
from app.db import get_session
from app.models import Collection, Document

router = APIRouter(prefix="/api/collections", tags=["collections"])

Kind = Literal["docs", "manuals", "code"]


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = ""
    kind: Kind = "docs"
    allowed_groups: list[str] = []
    require_review: bool | None = None  # default: on for docs/manuals, off for code


class CollectionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    allowed_groups: list[str] | None = None
    require_review: bool | None = None


class CollectionOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    kind: str
    allowed_groups: list[str]
    require_review: bool
    created_by: str
    created_at: datetime
    document_count: int = 0
    can_manage: bool = False


async def _out(session: AsyncSession, c: Collection, principal: Principal) -> CollectionOut:
    count = await session.scalar(
        select(func.count()).select_from(Document).where(Document.collection_id == c.id)
    )
    return CollectionOut(
        **{k: getattr(c, k) for k in CollectionOut.model_fields if hasattr(c, k)},
        document_count=count or 0,
        can_manage=access.can_manage(c, principal),
    )


@router.get("", response_model=list[CollectionOut])
async def list_collections(
    principal: Principal = Depends(get_principal), session: AsyncSession = Depends(get_session)
):
    rows = await session.scalars(
        select(Collection).where(access.readable_filter(principal)).order_by(Collection.name)
    )
    return [await _out(session, c, principal) for c in rows]


@router.post("", response_model=CollectionOut, status_code=status.HTTP_201_CREATED)
async def create_collection(
    body: CollectionIn,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    require_review = body.require_review if body.require_review is not None else body.kind != "code"
    c = Collection(
        name=body.name.strip(),
        description=body.description,
        kind=body.kind,
        allowed_groups=body.allowed_groups,
        require_review=require_review,
        created_by=principal.sub,
    )
    session.add(c)
    try:
        await session.commit()
    except IntegrityError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Đã có bộ tài liệu cùng tên") from exc
    return await _out(session, c, principal)


@router.get("/{collection_id}", response_model=CollectionOut)
async def get_collection(
    collection_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    c = await access.get_collection(session, collection_id, principal)
    return await _out(session, c, principal)


@router.patch("/{collection_id}", response_model=CollectionOut)
async def update_collection(
    collection_id: uuid.UUID,
    body: CollectionPatch,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    c = await access.get_collection(session, collection_id, principal, manage=True)
    for field, value in body.model_dump(exclude_none=True).items():
        setattr(c, field, value)
    await session.commit()
    return await _out(session, c, principal)


@router.delete("/{collection_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_collection(
    collection_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    from app.api.documents import remove_document

    c = await access.get_collection(session, collection_id, principal, manage=True)
    docs = await session.scalars(select(Document).where(Document.collection_id == c.id))
    for doc in docs:
        await remove_document(session, doc)
    await session.delete(c)
    await session.commit()
