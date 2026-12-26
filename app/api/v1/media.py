"""
BrandForge AI — Media Assets & Image Generation API Router.

Supports:
- Safe image provider readiness inspection (never exposes API keys).
- Configurable image generation via ImageGenerationService (local branded cards / None).
- Uploading image assets (base64 payload) with strict MIME, magic-byte, size & pixel-dimension validation.
- Registering verified public HTTPS image URLs into the Content Library.
- Listing, serving, attaching, replacing, regenerating, polling job status, and removing media assets.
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
from app.database.models import BrandStrategy, MediaAsset, ScheduledPost, User
from app.services.auth import get_current_user
from app.services.authorization import (
    filter_by_accessible_brands,
    require_resource_brand_access,
)
from app.services.content_lifecycle import ContentStatus
from app.services.image_generator import (
    MAX_IMAGE_BYTES,
    build_asset_access_urls,
    build_pending_image_metadata,
    extract_brand_visual_context,
    get_image_provider_status,
    get_media_storage_dir,
    get_platform_image_spec,
    image_generation_service,
    is_public_https_url,
    save_media_asset_bytes,
    schedule_post_image_generation,
    validate_and_inspect_image_bytes,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/media", tags=["Media & Content Library"])

ALLOWED_MIME_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}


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
    storage_provider: str = "local"
    storage_key: Optional[str] = None
    public_upload_status: str = "local_only"
    public_uploaded_at: Optional[datetime] = None
    last_sync_error: Optional[str] = None
    prompt: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


def _to_asset_response(asset: MediaAsset) -> MediaAssetResponse:
    urls = build_asset_access_urls(asset.id, asset=asset)
    if asset.provider == "external_url" and asset.public_url:
        preview = asset.public_url
        pub_https = asset.public_url if is_public_https_url(asset.public_url) else None
    else:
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
        storage_provider=getattr(asset, "storage_provider", "local") or "local",
        storage_key=getattr(asset, "storage_key", None),
        public_upload_status=getattr(asset, "public_upload_status", "local_only") or "local_only",
        public_uploaded_at=getattr(asset, "public_uploaded_at", None),
        last_sync_error=getattr(asset, "last_sync_error", None),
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
    target_audience: Optional[str] = Field(default=None, max_length=400)
    caption_context: Optional[str] = Field(default=None, max_length=2500)
    visual_concept: Optional[str] = Field(default=None, max_length=2500)
    brand_identity: Optional[str] = Field(default=None, max_length=1000)
    brand_colors: Optional[List[str]] = None
    campaign_context: Optional[str] = Field(default=None, max_length=1000)
    prompt_override: Optional[str] = Field(default=None, max_length=2500)
    aspect_variant: Optional[str] = Field(default=None, max_length=32)
    strategy_id: Optional[uuid.UUID] = None
    post_id: Optional[uuid.UUID] = None
    force_regenerate: bool = False
    async_mode: bool = False


class MediaGenerateResponse(BaseModel):
    status: str
    provider: str
    model: Optional[str] = None
    error_code: Optional[str] = None
    job_id: Optional[str] = None
    job_status: Optional[str] = None
    reused_existing: bool = False
    retries_used: int = 0
    asset: Optional[MediaAssetResponse] = None
    preview_url: Optional[str] = None
    public_https_url: Optional[str] = None
    storage_provider: str = "local"
    storage_key: Optional[str] = None
    public_upload_status: str = "local_only"
    public_uploaded_at: Optional[datetime] = None
    last_sync_error: Optional[str] = None
    dimensions: Dict[str, Any]
    prompt: str
    visual_style: str
    message: str


class PostImageGenerateRequest(BaseModel):
    prompt_override: Optional[str] = Field(default=None, max_length=1500)
    modification_request: Optional[str] = Field(default=None, max_length=600)
    visual_style: Optional[str] = Field(default=None, max_length=255)
    aspect_variant: Optional[str] = Field(default=None, max_length=32)
    force_regenerate: bool = False
    async_mode: bool = False


class PostImageStatusResponse(BaseModel):
    post_id: uuid.UUID
    platform: str
    status: str
    job_id: Optional[str] = None
    job_status: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    error_code: Optional[str] = None
    preview_url: Optional[str] = None
    public_https_url: Optional[str] = None
    storage_provider: Optional[str] = None
    storage_key: Optional[str] = None
    public_upload_status: Optional[str] = None
    public_uploaded_at: Optional[datetime] = None
    last_sync_error: Optional[str] = None
    platform_ready_for_auto_publish: bool = False
    dimensions: Dict[str, Any] = Field(default_factory=dict)
    prompt: Optional[str] = None
    message: Optional[str] = None
    media_urls: List[str] = Field(default_factory=list)


@router.get("/status", summary="Image Generation Provider Status")
def media_provider_status(
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    return get_image_provider_status()


@router.get("", response_model=List[MediaAssetResponse], summary="List Content Library Media Assets")
def list_media_assets(
    brand_name: Optional[str] = Query(default=None),
    platform_target: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[MediaAssetResponse]:
    stmt = filter_by_accessible_brands(select(MediaAsset), MediaAsset.strategy_id, db, current_user)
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MediaAssetResponse:
    require_resource_brand_access(db, current_user, payload.strategy_id, ("admin", "brand_manager"))
    if payload.post_id:
        post = db.get(ScheduledPost, payload.post_id)
        if not post:
            raise HTTPException(status_code=404, detail="Target post not found.")
        require_resource_brand_access(db, current_user, post.strategy_id, ("admin", "brand_manager"))
        if post.status == ContentStatus.PUBLISHED.value:
            raise HTTPException(status_code=400, detail="Cannot attach media to an already published post.")

    target_platform = payload.platform_target or "instagram"
    spec = get_platform_image_spec(target_platform)

    if payload.external_url:
        cleaned_url = payload.external_url.strip()
        if not is_public_https_url(cleaned_url):
            raise HTTPException(
                status_code=400,
                detail="External media URL must be a publicly reachable HTTPS URL.",
            )
        width = payload.width or spec["width"]
        height = payload.height or spec["height"]
        norm_ext_mime = payload.mime_type.lower().strip() or "image/jpeg"
        if norm_ext_mime == "image/jpg":
            norm_ext_mime = "image/jpeg"
        if norm_ext_mime not in ALLOWED_MIME_TYPES:
            raise HTTPException(
                status_code=400,
                detail="Unsupported image format. Only PNG, JPEG, and WEBP images are allowed.",
            )
        asset = MediaAsset(
            strategy_id=payload.strategy_id,
            post_id=payload.post_id,
            brand_name=payload.brand_name,
            filename=Path(payload.filename).name[:255],
            storage_path="",
            public_url=cleaned_url,
            mime_type=norm_ext_mime,
            width=width,
            height=height,
            platform_target=payload.platform_target,
            provider="external_url",
            storage_provider="external_url",
            public_upload_status="public_ready",
            public_uploaded_at=datetime.now(timezone.utc),
            created_at=datetime.now(timezone.utc),
        )
        db.add(asset)
        db.commit()
        db.refresh(asset)
        validated_flag = bool(width and height)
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

        try:
            validated_info = validate_and_inspect_image_bytes(
                binary,
                expected_mime=mime,
                platform=target_platform,
                max_bytes=min(MAX_IMAGE_BYTES, 8 * 1024 * 1024),
            )
        except ValueError as val_exc:
            raise HTTPException(status_code=400, detail=str(val_exc))

        asset = save_media_asset_bytes(
            db,
            data=binary,
            filename=payload.filename,
            mime_type=validated_info["mime_type"],
            provider="uploaded",
            platform_target=payload.platform_target,
            brand_name=payload.brand_name,
            strategy_id=payload.strategy_id,
            post_id=payload.post_id,
            width=validated_info["width"],
            height=validated_info["height"],
        )
        validated_flag = True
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
                "job_status": "completed",
                "job_id": None,
                "provider": asset.provider,
                "model": None,
                "error_code": None,
                "asset_id": str(asset.id),
                "preview_url": resp.preview_url,
                "public_https_url": resp.public_https_url,
                "storage_provider": resp.storage_provider,
                "storage_key": resp.storage_key,
                "public_upload_status": resp.public_upload_status,
                "public_uploaded_at": resp.public_uploaded_at.isoformat() if resp.public_uploaded_at else None,
                "last_sync_error": resp.last_sync_error,
                "requires_public_https_for_auto_publish": post.platform in ("instagram", "facebook"),
                "platform_ready_for_auto_publish": bool(resp.public_https_url and is_public_https_url(resp.public_https_url) and validated_flag),
                "dimensions": {
                    "width": asset.width,
                    "height": asset.height,
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": asset.mime_type.split("/")[-1],
                    "validated": validated_flag,
                },
                "message": "Custom image uploaded and attached.",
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
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MediaGenerateResponse:
    require_resource_brand_access(db, current_user, payload.strategy_id, ("admin", "brand_manager"))
    target_post: Optional[ScheduledPost] = None
    if payload.post_id:
        target_post = db.get(ScheduledPost, payload.post_id)
        if not target_post:
            raise HTTPException(status_code=404, detail="Target post not found.")
        require_resource_brand_access(db, current_user, target_post.strategy_id, ("admin", "brand_manager"))
        if target_post.status == ContentStatus.PUBLISHED.value:
            raise HTTPException(status_code=400, detail="Cannot replace image on a published post.")

    if payload.async_mode and target_post is not None:
        existing_meta = target_post.image_metadata if isinstance(target_post.image_metadata, dict) else {}
        if (
            not payload.force_regenerate
            and target_post.media_urls
            and existing_meta.get("status") in ("generated", "attached")
        ):
            result = await image_generation_service.generate_for_post(
                db,
                brand_name=payload.brand_name,
                platform=payload.platform,
                topic=payload.topic,
                brand_voice=payload.brand_voice,
                visual_style=payload.visual_style,
                strategy_id=payload.strategy_id or target_post.strategy_id,
                post_id=target_post.id,
                force_regenerate=False,
            )
            asset_resp = (
                _to_asset_response(db.get(MediaAsset, result.asset_id))
                if result.asset_id and db.get(MediaAsset, result.asset_id)
                else None
            )
            return MediaGenerateResponse(
                status=result.status,
                provider=result.provider,
                model=result.model,
                error_code=result.error_code,
                job_id=result.job_id,
                job_status=result.job_status,
                reused_existing=result.reused_existing,
                retries_used=result.retries_used,
                asset=asset_resp,
                preview_url=result.preview_url,
                public_https_url=result.public_https_url,
                dimensions=result.dimensions,
                prompt=result.prompt,
                visual_style=result.visual_style,
                message=result.message,
            )

        status_info = get_image_provider_status()
        if not status_info["configured"]:
            result = await image_generation_service.generate_for_post(
                db,
                brand_name=payload.brand_name,
                platform=payload.platform,
                topic=payload.topic,
                brand_voice=payload.brand_voice,
                visual_style=payload.visual_style,
                strategy_id=payload.strategy_id or target_post.strategy_id,
                post_id=target_post.id,
                force_regenerate=payload.force_regenerate,
            )
            target_post.image_metadata = result.to_metadata()
            target_post.updated_at = datetime.now(timezone.utc)
            db.add(target_post)
            db.commit()
            return MediaGenerateResponse(
                status=result.status,
                provider=result.provider,
                model=result.model,
                error_code=result.error_code,
                job_id=result.job_id,
                job_status=result.job_status,
                reused_existing=False,
                retries_used=0,
                asset=None,
                preview_url=None,
                public_https_url=None,
                dimensions=result.dimensions,
                prompt=result.prompt,
                visual_style=result.visual_style,
                message=result.message,
            )

        job_id = str(uuid.uuid4())
        pending_meta = build_pending_image_metadata(
            post=target_post,
            job_id=job_id,
            visual_concept=payload.prompt_override or payload.visual_concept,
            brand_voice=payload.brand_voice,
        )
        target_post.image_metadata = pending_meta
        target_post.updated_at = datetime.now(timezone.utc)
        db.add(target_post)
        db.commit()
        schedule_post_image_generation(
            target_post.id,
            job_id=job_id,
            force_regenerate=payload.force_regenerate,
            prompt_override=payload.prompt_override,
            visual_style=payload.visual_style,
            brand_voice=payload.brand_voice,
        )
        return MediaGenerateResponse(
            status="pending",
            provider=str(pending_meta.get("provider") or get_image_provider_status()["provider"]),
            model=pending_meta.get("model"),
            job_id=job_id,
            job_status="pending",
            reused_existing=False,
            retries_used=0,
            asset=None,
            preview_url=None,
            public_https_url=None,
            dimensions=dict(pending_meta.get("dimensions") or {}),
            prompt=str(pending_meta.get("prompt") or ""),
            visual_style=str(pending_meta.get("visual_style") or ""),
            message=str(pending_meta.get("message") or "Queued for AI image generation..."),
        )

    result = await image_generation_service.generate_for_post(
        db,
        brand_name=payload.brand_name,
        platform=payload.platform,
        topic=payload.topic,
        brand_voice=payload.brand_voice,
        visual_style=payload.visual_style,
        strategy_id=payload.strategy_id or (target_post.strategy_id if target_post else None),
        post_id=payload.post_id,
        target_audience=payload.target_audience,
        caption_context=payload.caption_context or (target_post.content if target_post else None),
        visual_concept=payload.visual_concept,
        brand_identity=payload.brand_identity,
        brand_colors=payload.brand_colors,
        campaign_context=payload.campaign_context,
        prompt_override=payload.prompt_override,
        aspect_variant=payload.aspect_variant,
        force_regenerate=payload.force_regenerate,
    )

    asset_resp: Optional[MediaAssetResponse] = None
    if result.asset_id:
        asset_row = db.get(MediaAsset, result.asset_id)
        if asset_row:
            asset_resp = _to_asset_response(asset_row)

    if target_post is not None and not result.reused_existing:
        if result.status == "generated" and (result.public_https_url or result.preview_url):
            target_post.media_urls = [result.public_https_url or result.preview_url]  # type: ignore[list-item]
        target_post.image_metadata = result.to_metadata()
        target_post.updated_at = datetime.now(timezone.utc)
        db.add(target_post)
        db.commit()

    return MediaGenerateResponse(
        status=result.status,
        provider=result.provider,
        model=result.model,
        error_code=result.error_code,
        job_id=result.job_id,
        job_status=result.job_status,
        reused_existing=result.reused_existing,
        retries_used=result.retries_used,
        asset=asset_resp,
        preview_url=result.preview_url,
        public_https_url=result.public_https_url,
        storage_provider=result.storage_provider,
        storage_key=result.storage_key,
        public_upload_status=result.public_upload_status,
        public_uploaded_at=result.public_uploaded_at,
        last_sync_error=result.last_sync_error,
        dimensions=result.dimensions,
        prompt=result.prompt,
        visual_style=result.visual_style,
        message=result.message,
    )


@router.post(
    "/posts/{post_id}/generate",
    response_model=MediaGenerateResponse,
    summary="Generate or Regenerate Image for a Post",
)
async def generate_image_for_specific_post(
    post_id: str,
    payload: PostImageGenerateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MediaGenerateResponse:
    try:
        parsed_post = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_post)
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found.")
    require_resource_brand_access(db, current_user, post.strategy_id, ("admin", "brand_manager"))
    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(status_code=400, detail="Cannot generate or replace image on a published post.")

    strat_ctx = (
        extract_brand_visual_context(db.get(BrandStrategy, post.strategy_id))
        if post.strategy_id
        else {}
    )
    existing_meta = post.image_metadata if isinstance(post.image_metadata, dict) else {}
    existing_concept = str(existing_meta.get("prompt") or "") or None
    effective_prompt_override = payload.prompt_override.strip() if payload.prompt_override and payload.prompt_override.strip() else None
    if payload.modification_request and payload.modification_request.strip():
        mod = payload.modification_request.strip()
        base_prompt = effective_prompt_override or existing_concept or f"{post.brand_name} {post.platform} visual for: {post.headline or post.content[:140]}"
        effective_prompt_override = f"{base_prompt}. Modification request: {mod}"

    effective_force = bool(
        payload.force_regenerate
        or effective_prompt_override
        or payload.aspect_variant
    )

    req = MediaGenerateRequest(
        brand_name=post.brand_name,
        platform=post.platform,
        topic=post.headline or post.content[:140],
        brand_voice=str(strat_ctx.get("brand_voice") or "Professional & Modern"),
        visual_style=payload.visual_style,
        target_audience=strat_ctx.get("target_audience"),
        caption_context=post.content,
        visual_concept=existing_concept,
        brand_identity=strat_ctx.get("brand_identity"),
        brand_colors=strat_ctx.get("brand_colors"),
        campaign_context=strat_ctx.get("campaign_context"),
        prompt_override=effective_prompt_override,
        aspect_variant=payload.aspect_variant,
        strategy_id=post.strategy_id,
        post_id=post.id,
        force_regenerate=effective_force,
        async_mode=payload.async_mode,
    )
    return await generate_media_asset(req, current_user=current_user, db=db)


@router.get(
    "/posts/{post_id}/image-status",
    response_model=PostImageStatusResponse,
    summary="Retrieve Post Image Generation Status",
)
def get_post_image_status(
    post_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostImageStatusResponse:
    try:
        parsed_post = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_post)
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found.")
    require_resource_brand_access(db, current_user, post.strategy_id, ("admin", "brand_manager", "viewer"))

    meta = post.image_metadata if isinstance(post.image_metadata, dict) else {}
    urls = list(post.media_urls or [])
    preview = str(meta.get("preview_url") or (urls[0] if urls else "")) or None
    public_https = str(meta.get("public_https_url") or "") or (
        preview if preview and is_public_https_url(preview) else None
    )

    return PostImageStatusResponse(
        post_id=post.id,
        platform=post.platform,
        status=str(meta.get("status") or ("attached" if urls else "unavailable")),
        job_id=meta.get("job_id"),
        job_status=meta.get("job_status"),
        provider=meta.get("provider"),
        model=meta.get("model"),
        error_code=meta.get("error_code"),
        preview_url=preview,
        public_https_url=public_https,
        storage_provider=meta.get("storage_provider"),
        storage_key=meta.get("storage_key"),
        public_upload_status=meta.get("public_upload_status") or ("public_ready" if public_https else ("local_only" if preview else None)),
        public_uploaded_at=meta.get("public_uploaded_at"),
        last_sync_error=meta.get("last_sync_error"),
        platform_ready_for_auto_publish=bool(meta.get("platform_ready_for_auto_publish", False)),
        dimensions=dict(meta.get("dimensions") or {}),
        prompt=meta.get("prompt"),
        message=meta.get("message"),
        media_urls=urls,
    )


@router.delete(
    "/posts/{post_id}/image",
    response_model=PostImageStatusResponse,
    summary="Remove Attached Image from Post",
)
def remove_post_image(
    post_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostImageStatusResponse:
    try:
        parsed_post = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_post)
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found.")
    require_resource_brand_access(db, current_user, post.strategy_id, ("admin", "brand_manager"))
    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(status_code=400, detail="Cannot remove media from an already published post.")

    existing_meta = dict(post.image_metadata or {}) if isinstance(post.image_metadata, dict) else {}
    existing_prompt = existing_meta.get("prompt")
    spec = get_platform_image_spec(post.platform)
    post.media_urls = []
    post.image_metadata = {
        "status": "removed",
        "job_status": "removed",
        "job_id": None,
        "provider": get_image_provider_status()["provider"],
        "model": None,
        "error_code": None,
        "asset_id": None,
        "preview_url": None,
        "public_https_url": None,
        "requires_public_https_for_auto_publish": post.platform in ("instagram", "facebook"),
        "platform_ready_for_auto_publish": False,
        "dimensions": {
            "width": spec["width"],
            "height": spec["height"],
            "aspect_ratio": spec["aspect_ratio"],
            "format": spec["format"],
            "validated": False,
        },
        "prompt": existing_prompt,
        "message": "Image removed from draft. Generate a new image, upload one, or choose from Content Library.",
    }
    post.updated_at = datetime.now(timezone.utc)
    db.add(post)
    db.commit()
    db.refresh(post)
    return get_post_image_status(str(post.id), db)


@router.post(
    "/{asset_id}/attach/{post_id}",
    response_model=MediaAssetResponse,
    summary="Attach Existing Content Library Asset to Post",
)
def attach_asset_to_post(
    asset_id: str,
    post_id: str,
    current_user: User = Depends(get_current_user),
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
    require_resource_brand_access(db, current_user, asset.strategy_id, ("admin", "brand_manager"))
    require_resource_brand_access(db, current_user, post.strategy_id, ("admin", "brand_manager"))
    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(status_code=400, detail="Cannot modify a published post.")

    resp = _to_asset_response(asset)
    chosen_url = resp.public_https_url or resp.preview_url
    spec = get_platform_image_spec(post.platform)
    validated_dims = bool(asset.width and asset.height)
    post.media_urls = [chosen_url]
    post.image_metadata = {
        "status": "attached",
        "job_status": "completed",
        "job_id": None,
        "provider": asset.provider,
        "model": None,
        "error_code": None,
        "asset_id": str(asset.id),
        "preview_url": resp.preview_url,
        "public_https_url": resp.public_https_url,
        "storage_provider": resp.storage_provider,
        "storage_key": resp.storage_key,
        "public_upload_status": resp.public_upload_status,
        "public_uploaded_at": resp.public_uploaded_at.isoformat() if resp.public_uploaded_at else None,
        "last_sync_error": resp.last_sync_error,
        "requires_public_https_for_auto_publish": post.platform in ("instagram", "facebook"),
        "platform_ready_for_auto_publish": bool(resp.public_https_url and is_public_https_url(resp.public_https_url) and validated_dims),
        "dimensions": {
            "width": asset.width or spec["width"],
            "height": asset.height or spec["height"],
            "aspect_ratio": spec["aspect_ratio"],
            "format": asset.mime_type.split("/")[-1],
            "validated": validated_dims,
        },
        "prompt": asset.prompt,
        "message": "Asset attached from Content Library.",
    }
    asset.post_id = post.id
    post.updated_at = datetime.now(timezone.utc)
    db.add(post)
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return _to_asset_response(asset)


@router.get("/{asset_id}", summary="Serve Stored Media Asset File")
def get_media_file(
    asset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        parsed_id = uuid.UUID(asset_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid asset_id format.")

    asset = db.get(MediaAsset, parsed_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    require_resource_brand_access(db, current_user, asset.strategy_id, ("admin", "brand_manager", "viewer"))
    if not asset.storage_path:
        raise HTTPException(status_code=404, detail="External asset has no local file bytes.")

    storage_root = get_media_storage_dir().resolve()
    file_path = Path(asset.storage_path).resolve()
    if storage_root not in file_path.parents or not file_path.is_file():
        raise HTTPException(status_code=404, detail="Stored media file could not be located.")

    return FileResponse(path=str(file_path), media_type=asset.mime_type, filename=asset.filename)


@router.delete("/{asset_id}", summary="Delete Media Asset")
def delete_media_asset(
    asset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        parsed_id = uuid.UUID(asset_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid asset_id format.")

    asset = db.get(MediaAsset, parsed_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    require_resource_brand_access(db, current_user, asset.strategy_id, ("admin", "brand_manager"))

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


def _sync_single_asset_to_getpronto(asset: MediaAsset, db: Session) -> MediaAsset:
    """
    Idempotently synchronizes an existing local MediaAsset to Get Pronto.
    Preserves existing asset ID, local file path, and post associations.
    """
    import hashlib
    from app.services.media_storage import get_media_storage_config, upload_bytes_to_getpronto

    if (
        asset.storage_provider == "getpronto"
        and asset.public_upload_status == "public_ready"
        and asset.public_url
        and is_public_https_url(asset.public_url)
    ):
        return asset

    cfg = get_media_storage_config()
    if not cfg["configured"]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=cfg["config_error"] or "Get Pronto public storage is not configured.",
        )

    if not asset.storage_path:
        asset.public_upload_status = "failed"
        asset.last_sync_error = "Asset has no local file path to upload."
        db.add(asset)
        db.commit()
        raise HTTPException(status_code=400, detail=asset.last_sync_error)

    storage_root = get_media_storage_dir().resolve()
    file_path = Path(asset.storage_path).resolve()
    if storage_root not in file_path.parents or not file_path.is_file():
        asset.public_upload_status = "failed"
        asset.last_sync_error = (
            "Original local file is missing on disk; historical image was not regenerated."
        )
        db.add(asset)
        db.commit()
        raise HTTPException(status_code=404, detail=asset.last_sync_error)

    data = file_path.read_bytes()
    ext = file_path.suffix.lower() or ".png"
    content_sha256 = hashlib.sha256(data).hexdigest()
    target_key = asset.storage_key or f"{cfg['folder']}/{content_sha256}{ext}"

    existing_remote = db.execute(
        select(MediaAsset).where(
            MediaAsset.id != asset.id,
            MediaAsset.storage_key == target_key,
            MediaAsset.storage_provider == "getpronto",
            MediaAsset.public_upload_status == "public_ready",
            MediaAsset.public_url.is_not(None),
        )
    ).scalars().first()

    now_utc = datetime.now(timezone.utc)
    if existing_remote and is_public_https_url(existing_remote.public_url):
        resolved_key = existing_remote.storage_key
        resolved_url = existing_remote.public_url
    else:
        upload_res = upload_bytes_to_getpronto(
            filename=asset.filename,
            data=data,
            content_type=asset.mime_type,
            storage_key_hint=target_key,
        )
        if not upload_res.ok or not upload_res.public_url:
            asset.public_upload_status = "failed"
            asset.last_sync_error = upload_res.error_message
            db.add(asset)
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=upload_res.error_message or "Failed to upload media asset to Get Pronto.",
            )
        resolved_key = upload_res.storage_key
        resolved_url = upload_res.public_url

    asset.storage_provider = "getpronto"
    asset.storage_key = resolved_key
    asset.public_url = resolved_url
    asset.public_upload_status = "public_ready"
    asset.public_uploaded_at = now_utc
    asset.last_sync_error = None
    db.add(asset)

    if asset.post_id:
        post = db.get(ScheduledPost, asset.post_id)
        if post and post.status != ContentStatus.PUBLISHED.value:
            post.media_urls = [resolved_url]
            meta = dict(post.image_metadata or {}) if isinstance(post.image_metadata, dict) else {}
            meta["preview_url"] = resolved_url
            meta["public_https_url"] = resolved_url
            meta["storage_provider"] = "getpronto"
            meta["storage_key"] = resolved_key
            meta["public_upload_status"] = "public_ready"
            meta["public_uploaded_at"] = now_utc.isoformat()
            meta["last_sync_error"] = None
            meta["platform_ready_for_auto_publish"] = bool(
                (meta.get("dimensions") or {}).get("validated", True)
            )
            post.image_metadata = meta
            post.updated_at = now_utc
            db.add(post)

    db.commit()
    db.refresh(asset)
    return asset


@router.post(
    "/{asset_id}/sync-public",
    response_model=MediaAssetResponse,
    summary="Upload Existing Local Media Asset to Get Pronto Public Hosting",
)
def sync_media_asset_to_public_storage(
    asset_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MediaAssetResponse:
    try:
        parsed_id = uuid.UUID(asset_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid asset_id format.")

    asset = db.get(MediaAsset, parsed_id)
    if not asset:
        raise HTTPException(status_code=404, detail="Media asset not found.")
    require_resource_brand_access(db, current_user, asset.strategy_id, ("admin", "brand_manager"))

    synced = _sync_single_asset_to_getpronto(asset, db)
    return _to_asset_response(synced)


class BatchSyncRequest(BaseModel):
    limit: int = Field(default=10, ge=1, le=50)
    asset_ids: Optional[List[uuid.UUID]] = None


@router.post(
    "/sync-public-batch",
    summary="Controlled Batch Sync of Local Media Assets to Get Pronto",
)
def sync_media_assets_batch(
    payload: Optional[BatchSyncRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    req = payload or BatchSyncRequest()
    stmt = filter_by_accessible_brands(
        select(MediaAsset).where(
            MediaAsset.public_upload_status.in_(["local_only", "failed", "pending"])
        ),
        MediaAsset.strategy_id,
        db,
        current_user,
    )
    if req.asset_ids:
        stmt = stmt.where(MediaAsset.id.in_(req.asset_ids))
    stmt = stmt.order_by(MediaAsset.created_at.asc()).limit(req.limit)
    candidates = list(db.execute(stmt).scalars().all())

    results: List[Dict[str, Any]] = []
    synced_count = 0
    failed_count = 0
    for asset in candidates:
        try:
            synced = _sync_single_asset_to_getpronto(asset, db)
            synced_count += 1
            results.append(
                {
                    "id": str(synced.id),
                    "status": "public_ready",
                    "public_url": synced.public_url,
                }
            )
        except HTTPException as exc:
            failed_count += 1
            results.append(
                {
                    "id": str(asset.id),
                    "status": "failed",
                    "error": exc.detail,
                }
            )

    return {
        "processed": len(candidates),
        "synced": synced_count,
        "failed": failed_count,
        "results": results,
    }
