import uuid

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import access, storage
from app.auth import Principal, get_principal
from app.db import get_session

router = APIRouter(prefix="/api", tags=["assets"])


@router.get("/assets/{asset_id}")
async def get_asset(
    asset_id: uuid.UUID,
    principal: Principal = Depends(get_principal),
    session: AsyncSession = Depends(get_session),
):
    asset = await access.get_asset(session, asset_id, principal)
    return FileResponse(
        storage.asset_abspath(asset.path),
        media_type=asset.mime,
        headers={"Cache-Control": "private, max-age=86400, immutable"},
    )


@router.get("/me")
async def me(principal: Principal = Depends(get_principal)):
    return {
        "sub": principal.sub,
        "name": principal.name,
        "email": principal.email,
        "roles": sorted(principal.roles),
        "groups": sorted(principal.groups),
        "is_admin": principal.is_admin,
        "gateway_ui_url": None,
    }
