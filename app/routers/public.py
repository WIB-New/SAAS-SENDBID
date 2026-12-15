"""
StorageHub — Public files router (avatars only, no auth required)
GET /v1/public/avatars/{file_id}

NOTE: In production this is served by Nginx directly from disk.
This route exists for development/testing only.
IMPORTANT: Nginx MUST NOT serve /kyc/ or /receipts/ paths publicly.
"""
import aiofiles
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app import models
from app.config import settings
from app.database import get_db
from app.ratelimit import global_limit
from app.utils.audit import log_access

router = APIRouter(tags=["public"])


async def _get_valid_share(db: AsyncSession, token: str) -> models.ShareLink:
    result = await db.execute(
        select(models.ShareLink).where(models.ShareLink.token == token)
    )
    link = result.scalar_one_or_none()
    if not link or not link.is_active:
        raise HTTPException(status_code=404, detail="Share link not found")
    if link.expires_at:
        exp = link.expires_at if link.expires_at.tzinfo else link.expires_at.replace(tzinfo=timezone.utc)
        if datetime.now(timezone.utc) > exp:
            raise HTTPException(status_code=410, detail="Share link has expired")
    result = await db.execute(
        select(models.StoredFile).where(
            models.StoredFile.id == link.file_id,
            models.StoredFile.is_deleted == False,
        )
    )
    stored_file = result.scalar_one_or_none()
    if not stored_file:
        raise HTTPException(status_code=410, detail="File no longer exists")
    link._file = stored_file  # type: ignore[attr-defined]
    return link


@router.get("/v1/public/avatars/{file_id}", dependencies=[Depends(global_limit)])
async def serve_public_avatar(file_id: str, db: AsyncSession = Depends(get_db)):
    """
    Serve a public avatar file (no authentication required).
    Lookup direct en base : seuls les fichiers enregistrés en catégorie
    'avatars' et non supprimés sont servis — avec leur vrai type MIME.
    """
    result = await db.execute(
        select(models.StoredFile).where(
            models.StoredFile.id == file_id,
            models.StoredFile.category == "avatars",
            models.StoredFile.is_deleted == False,
        )
    )
    stored_file = result.scalar_one_or_none()
    if not stored_file:
        raise HTTPException(status_code=404, detail="Avatar not found")

    from app.utils.backends import get_storage_backend, LocalBackend
    backend = get_storage_backend()

    if isinstance(backend, LocalBackend):
        abs_path = settings.upload_path / stored_file.stored_path
        # Sécurité : le chemin doit rester strictement dans le dossier avatars
        avatars_root = settings.upload_path / "avatars"
        try:
            abs_path.resolve().relative_to(avatars_root.resolve())
        except ValueError:
            raise HTTPException(status_code=403, detail="Access denied")

        if not abs_path.exists():
            raise HTTPException(status_code=404, detail="Avatar not found on disk")

        async def file_iterator():
            async with aiofiles.open(abs_path, "rb") as f:
                while chunk := await f.read(65536):
                    yield chunk
    else:
        if not await backend.exists(stored_file.stored_path):
            raise HTTPException(status_code=404, detail="Avatar not found in storage")

        async def file_iterator():
            yield await backend.read(stored_file.stored_path)

    return StreamingResponse(
        file_iterator(),
        media_type=stored_file.mime_type,
        headers={
            "Cache-Control": "public, max-age=31536000, immutable",
            "Content-Length": str(stored_file.size_bytes),
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/v1/public/share/{token}", dependencies=[Depends(global_limit)],
            summary="Métadonnées d'un lien de partage")
async def share_info(token: str, db: AsyncSession = Depends(get_db)):
    link = await _get_valid_share(db, token)
    f = link._file
    return {
        "filename":    f.original_filename or f.id,
        "size_bytes":  f.size_bytes,
        "mime_type":   f.mime_type,
        "category":    f.category,
        "expires_at":  link.expires_at,
        "downloads":   link.downloads,
    }


@router.get("/v1/public/share/{token}/download", dependencies=[Depends(global_limit)],
            summary="Télécharger via un lien de partage")
async def share_download(token: str, request: Request, db: AsyncSession = Depends(get_db)):
    link = await _get_valid_share(db, token)
    stored_file = link._file

    link.downloads += 1
    await db.commit()

    await log_access(
        db, stored_file.id, "share_link", "share_link", "download_share",
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        details=f"token={token[:14]}…",
    )

    from app.routers.files import _stream_response
    return await _stream_response(stored_file)
