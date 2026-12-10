"""
BrandForge AI — Media Assets & Image Generation API Router.

Supports:
- Safe image provider readiness inspection (never exposes API keys).
- Configurable image generation via ImageGenerationService (or honest unavailable guidance).
- Uploading image assets (base64 payload) safely into MEDIA_STORAGE_DIR.
- Registering verified public HTTPS image URLs into the Content Library.
- Listing, serving, attaching to posts, and deleting media assets.
"""

from __future__ import annotations

import base64
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import MediaAsset, ScheduledPost
from app.services.content_lifecycle import ContentStatus
from app.services.image_generator import (
    build_asset_access_urls,
    get_image_provider_status,
    get_media_storage_dir,
    get_platform_image_spec,
    image_generation_service,
    is_public_https_url,
    save_media_asset_bytes,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/media", tags=["Media & Content Library"])

MAX_IMAGE_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB limit
ALLOWED_MIME_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}


def _has_valid_image_magic(data: bytes, mime_type: str) -> bool:
    if len(data) < 12:
        return False
    if mime_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if mime_type in ("image/jpeg", "image/jpg"):
        return data.startswith(b"\xff\xd8\xff")
    if mime_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


class MediaAssetResponse(BaseModel):
    id: uuid.UUID
    strategy_id: Optional[uuid.UUID] = None
    post_id: Optional[uuid.UUID] = None
    brand_name: Optional[str] = None
    filename: str
    public_url: Optional[str] = None
    preview_url: str
    public_https_url: Optional[str] = None
    mime_type: str
    width: Optional[int] = None
    height: Optional[int] = None
    platform_target: Optional[str] = None
    provider: str
    prompt: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


def _to_asset_response(asset: MediaAsset) -> MediaAssetResponse:
    if asset.provider == "external_url" and asset.public_url:
        preview = asset.public_url
        pub_https = asset.public_url if is_public_https_url(asset.public_url) else None
    else:
        urls = build_asset_access_urls(asset.id)
        preview = urls["preview_url"] or f"/api/v1/media/{asset.id}"
        pub_https = urls["public_https_url"]
    return MediaAssetResponse(
        id=asset.id,
        strategy_id=asset.strategy_id,
        post_id=asset.post_id,
        brand_name=asset.brand_name,
        filename=asset.filename,
        public_url=asset.public_url,
        preview_url=preview,
        public_https_url=pub_https,
        mime_type=asset.mime_type,
        width=asset.width,
        height=asset.height,
        platform_target=asset.platform_target,
        provider=asset.provider,
        prompt=asset.prompt,
        created_at=asset.created_at,
    )


class MediaUploadRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    mime_type: str = Field(default="image/png", max_length=100)
    data_base64: Optional[str] = Field(
        default=None,
        description="Base64-encoded image bytes (optionally prefixed with a data URL header).",
    )
    external_url: Optional[str] = Field(
        default=None,
        description="Optional publicly accessible HTTPS image URL to register in the library.",
    )
    brand_name: Optional[str] = Field(default=None, max_length=255)
    platform_target: Optional[str] = Field(default=None, max_length=50)
    strategy_id: Optional[uuid.UUID] = None
    post_id: Optional[uuid.UUID] = None
    width: Optional[int] = None
    height: Optional[int] = None


class MediaGenerateRequest(BaseModel):
    brand_name: str = Field(..., min_length=1, max_length=255)
    platform: str = Field(default="instagram", max_length=50)
    topic: str = Field(..., min_length=2, max_length=500)
    brand_voice: str = Field(default="Professional & Modern", max_length=255)
    visual_style: Optional[str] = Field(default=None, max_length=255)
    strategy_id: Optional[uuid.UUID] = None
    post_id: Optional[uuid.UUID] = None


class MediaGenerateResponse(BaseModel):
    status: str
    provider: str
    asset: Optional[MediaAssetResponse] = None
    preview_url: Optional[str] = None
    public_https_url: Optional[str] = None
    dimensions: Dict[str, Any]
    prompt: str
    visual_style: str
    message: str


@router.get("/status", summary="Image Generation Provider Status")
def media_provider_status() -> Dict[str, Any]:
    return get_image_provider_status()


@router.get("", response_model=List[MediaAssetResponse], summary="List Content Library Media Assets")
def list_media_assets(
    brand_name: Optional[str] = Query(default=None),
    platform_target: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> List[MediaAssetResponse]:
    stmt = select(MediaAsset)
    if brand_name and brand_name.strip():
        stmt = stmt.where(func.lower(MediaAsset.brand_name) == brand_name.strip().lower())
    if platform_target and platform_target.strip():
        stmt = stmt.where(func.lower(MediaAsset.platform_target) == platform_target.strip().lower())
    stmt = stmt.order_by(MediaAsset.created_at.desc()).limit(limit)
    assets = db.execute(stmt).scalars().all()
    return [_to_asset_response(a) for a in assets]


@router.post(
    "/upload",
    response_model=MediaAssetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload Image or Register External HTTPS Asset",
)
def upload_media_asset(
    payload: MediaUploadRequest,
    db: Session = Depends(get_db),
) -> MediaAssetResponse:
    if payload.post_id:
        post = db.get(ScheduledPost, payload.post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Target post not found.")
        if post.status == ContentStatus.PUBLISHED.value:
            raise HTTPException(status_code=400, detail="Cannot attach media to an already published post.")

    spec = get_platform_image_spec(payload.platform_target or "instagram")
    width = payload.width or spec["width"]
    height = payload.height or spec["height"]

    if payload.external_url:
        cleaned_url = payload.external_url.strip()
        if not is_public_https_url(cleaned_url):
            raise HTTPException(
                status_code=400,
                detail="External media URL must be a publicly reachable HTTPS URL.",
            )
        asset = MediaAsset(
            strategy_id=payload.strategy_id,
            post_id=payload.post_id,
            brand_name=payload.brand_name,
            filename=Path(payload.filename).name[:255],
            storage_path="",
            public_url=cleaned_url,
            mime_type=payload.mime_type.lower().strip() or "image/jpeg",
            width=width,
            height=height,
            platform_target=payload.platform_target,
            provider="external_url",
            created_at=datetime.now(timezone.utc),
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)
    elif payload.data_base64:
        mime = payload.mime_type.lower().strip()
        raw_b64 = payload.data_base64.strip()
        if raw_b64.startswith("data:") and ";base64," in raw_b64:
            header, raw_b64 = raw_b64.split(";base64,", 1)
            mime_from_header = header[5:].split(";", 1)[0].lower().strip()
            if mime_from_header in ALLOWED_MIME_TYPES:
                mime = mime_from_header

        if mime not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=400,
                detail="Unsupported image format. Only PNG, JPEG, and WEBP images are allowed.",
            )
        try:
            binary = base64.b64decode(raw_b64, validate=True)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid base64 image payload.")

        if len(binary) > MAX_IMAGE_UPLOAD_BYTES:
            raise HTTPException(
                status_code=400,
                detail="Uploaded image exceeds the 8 MB size limit.",
            )
        if not _has_valid_image_magic(binary, mime):
            raise HTTPException(
                status_code=400,
                detail="File contents do not match a valid PNG, JPEG, or WEBP image signature.",
            )

        normalized_mime = "image/jpeg" if mime == "image/jpg" else mime
        asset = save_media_asset_bytes(
            db,
            data=binary,
            filename=payload.filename,
            mime_type=normalized_mime,
            provider="uploaded",
            platform_target=payload.platform_target,
            brand_name=payload.brand_name,
            strategy_id=payload.strategy_id,
            post_id=payload.post_id,
            width=width,
            height=height,
        )
    else:
        raise HTTPException(
            status_code=400,
            detail="Provide either base64 image data or an external public HTTPS URL.",
        )

    if payload.post_id:
        post = db.get(ScheduledPost, payload.post_id)
        if post:
            resp = _to_asset_response(asset)
            chosen_url = resp.public_https_url or resp.preview_url
            post.media_urls = [chosen_url]
            post.image_metadata = {
                "status": "attached",
                "provider": asset.provider,
                "asset_id": str(asset.id),
                "preview_url": resp.preview_url,
                "public_https_url": resp.public_https_url,
                "dimensions": {
                    "width": asset.width,
                    "height": asset.height,
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": asset.mime_type.split("/")[-1],
                },
            }
            post.updated_at = datetime.now(timezone.utc)
            db.add(post)
            db.commit()

    return _to_asset_response(asset)


@router.post(
    "/generate",
    response_model=MediaGenerateResponse,
    summary="Generate Image via Configured Provider",
)
async def generate_media_asset(
    payload: MediaGenerateRequest,
    db: Session = Depends(get_db),
) -> MediaGenerateResponse:
    target_post: Optional[ScheduledPost] = None
    if payload.post_id:
        target_post = db.get(ScheduledPost, payload.post_id)
        if not target_post:
            raise HTTPException(status_code=404, detail="Target post not found.")
        if target_post.status == ContentStatus.PUBLISHED.value:
            raise HTTPException(status_code=400, detail="Cannot replace image on a published post.")

    result = await image_generation_service.generate_for_post(
        db,
        brand_name=payload.brand_name,
        platform=payload.platform,
        topic=payload.topic,
        brand_voice=payload.brand_voice,
        visual_style=payload.visual_style,
        strategy_id=payload.strategy_id,
        post_id=payload.post_id,
    )

    asset_resp: Optional[MediaAssetResponse] = None
    if result.asset_id:
        asset_row = db.get(MediaAsset, result.asset_id)
        if asset_row:
            asset_resp = _to_asset_response(asset_row)

    if target_post is not None:
        if result.status == "generated" and (result.public_https_url or result.preview_url):
            target_post.media_urls = [result.public_https_url or result.preview_url]  # type: ignore[list-item]
        target_post.image_metadata = result.to_metadata()
        target_post.updated_at = datetime.now(timezone.utc)
        db.add(target_post)
        db.commit()

    return MediaGenerateResponse(
        status=result.status,
        provider=result.provider,
        asset=asset_resp,
        preview_url=result.preview_url,
        public_https_url=result.public_https_url,
        dimensions=result.dimensions,
        prompt=result.prompt,
        visual_style=result.visual_style,
        message=result.message,
    )


@router.post(
    "/{asset_id}/attach/{post_id}",
    response_model=MediaAssetResponse,
    summary="Attach Existing Content Library Asset to Post",
)
def attach_asset_to_post(
    asset_id: str,
    post_id: str,
    db: Session = Depends(get_db),
) -> MediaAssetResponse:
    try:
        parsed_asset = uuid.UUID(asset_id)
        parsed_post = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid UUID format.")

    asset = db.get(MediaAsset, parsed_asset)
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    post = db.get(ScheduledPost, parsed_post)
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found.")
    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(status_code=400, detail="Cannot modify a published post.")

    resp = _to_asset_response(asset)
    chosen_url = resp.public_https_url or resp.preview_url
    spec = get_platform_image_spec(post.platform)
    post.media_urls = [chosen_url]
    post.image_metadata = {
        "status": "attached",
        "provider": asset.provider,
        "asset_id": str(asset.id),
        "preview_url": resp.preview_url,
        "public_https_url": resp.public_https_url,
        "dimensions": {
            "width": asset.width or spec["width"],
            "height": asset.height or spec["height"],
            "aspect_ratio": spec["aspect_ratio"],
            "format": asset.mime_type.split("/")[-1],
        },
    }
    asset.post_id = post.id
    post.updated_at = datetime.now(timezone.utc)
    db.add(post)
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return _to_asset_response(asset)


@router.get("/{asset_id}", summary="Serve Stored Media Asset File")
def get_media_file(asset_id: str, db: Session = Depends(get_db)):
    try:
        parsed_id = uuid.UUID(asset_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid asset_id format.")

    asset = db.get(MediaAsset, parsed_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    if not asset.storage_path:
        raise HTTPException(status_code=404, detail="External asset has no local file bytes.")

    storage_root = get_media_storage_dir().resolve()
    file_path = Path(asset.storage_path).resolve()
    if storage_root not in file_path.parents or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Stored media file could not be located.")

    return FileResponse(path=str(file_path), media_type=asset.mime_type, filename=asset.filename)


@router.delete("/{asset_id}", summary="Delete Media Asset")
def delete_media_asset(asset_id: str, db: Session = Depends(get_db)):
    try:
        parsed_id = uuid.UUID(asset_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid asset_id format.")

    asset = db.get(MediaAsset, parsed_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")

    if asset.storage_path:
        storage_root = get_media_storage_dir().resolve()
        file_path = Path(asset.storage_path).resolve()
        if storage_root in file_path.parents and file_path.is_file():
            try:
                file_path.unlink()
            except OSError:
                logger.warning("Could not delete file on disk for asset %s", asset.id)

    db.delete(asset)
    db.commit()
    return {"message": "Media asset deleted", "id": str(parsed_id)}
