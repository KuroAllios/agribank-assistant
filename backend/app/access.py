"""Who may read and manage collections and their documents."""

import uuid

from fastapi import HTTPException, status
from sqlalchemy import or_, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import Principal
from app.models import Asset, Collection, Document


def readable_filter(principal: Principal):
    if principal.is_admin:
        return true()
    return or_(
        Collection.allowed_groups == [],
        Collection.allowed_groups.overlap(sorted(principal.groups)),
        Collection.created_by == principal.sub,
    )


def can_read(collection: Collection, principal: Principal) -> bool:
    return (
        principal.is_admin
        or not collection.allowed_groups
        or bool(set(collection.allowed_groups) & principal.groups)
        or collection.created_by == principal.sub
    )


def can_manage(collection: Collection, principal: Principal) -> bool:
    return principal.is_admin or collection.created_by == principal.sub


async def get_collection(
    session: AsyncSession, collection_id: uuid.UUID, principal: Principal, *, manage: bool = False
) -> Collection:
    collection = await session.get(Collection, collection_id)
    if collection is None or not can_read(collection, principal):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy bộ tài liệu")
    if manage and not can_manage(collection, principal):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Chỉ người tạo hoặc quản trị viên được thực hiện"
        )
    return collection


async def get_document(
    session: AsyncSession, document_id: uuid.UUID, principal: Principal, *, manage: bool = False
) -> tuple[Document, Collection]:
    doc = await session.get(Document, document_id)
    if doc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy tài liệu")
    collection = await get_collection(session, doc.collection_id, principal, manage=manage)
    return doc, collection


async def get_asset(session: AsyncSession, asset_id: uuid.UUID, principal: Principal) -> Asset:
    asset = await session.get(Asset, asset_id)
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Không tìm thấy tệp")
    await get_document(session, asset.document_id, principal)
    return asset
