"""
BrandForge AI — Configurable Image Generation & Media Asset Service.

Explicitly separates text generation (NVIDIA Nemotron) from image generation:
- Nemotron writes captions, hashtags, and brand-consistent visual prompts.
- Image generation uses a configurable provider interface (OpenAI Images or
  NVIDIA NIM GenAI endpoint) when IMAGE_API_KEY / provider credentials exist.
- When no image provider key is configured, returns an honest 'unavailable' status
  prompting the user to upload an image or pick an asset from the Content Library.
"""

from __future__ import annotations

import base64
import logging
import os
import re
import urllib.parse
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from sqlalchemy.orm import Session

from app.database.models import MediaAsset

logger = logging.getLogger(__name__)

DEFAULT_STORAGE_DIR = Path(__file__).resolve().parents[2] / "uploads" / "media"

PLATFORM_IMAGE_SPECS: Dict[str, Dict[str, Any]] = {
    "instagram": {
        "width": 1024,
        "height": 1024,
        "provider_size": "1024x1024",
        "aspect_ratio": "1:1",
        "format": "jpeg",
        "mime_type": "image/jpeg",
    },
    "linkedin": {
        "width": 1200,
        "height": 628,
        "provider_size": "1536x1024",
        "aspect_ratio": "1.91:1",
        "format": "png",
        "mime_type": "image/png",
    },
    "facebook": {
        "width": 1200,
        "height": 630,
        "provider_size": "1536x1024",
        "aspect_ratio": "1.91:1",
        "format": "png",
        "mime_type": "image/png",
    },
}


def get_platform_image_spec(platform: str) -> Dict[str, Any]:
    key = (platform or "instagram").strip().lower()
    return dict(
        PLATFORM_IMAGE_SPECS.get(
            key,
            {
                "width": 1024,
                "height": 1024,
                "provider_size": "1024x1024",
                "aspect_ratio": "1:1",
                "format": "png",
                "mime_type": "image/png",
            },
        )
    )


def get_media_storage_dir() -> Path:
    raw = os.getenv("MEDIA_STORAGE_DIR", "").strip()
    path = Path(raw) if raw else DEFAULT_STORAGE_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_public_https_url(url: Optional[str]) -> bool:
    """Returns True only if URL is a non-local HTTPS URL reachable by Meta/social crawlers."""
    cleaned = (url or "").strip()
    if not cleaned:
        return False
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        return False
    host = (parsed.hostname or "").lower()
    if not host or host in ("localhost", "127.0.0.1", "0.0.0.0", "::1"):
        return False
    if host.endswith(".local"):
        return False
    return True


def build_asset_access_urls(asset_id: uuid.UUID) -> Dict[str, Optional[str]]:
    """Builds relative preview URL and optional public HTTPS URL if MEDIA_PUBLIC_BASE_URL is set."""
    relative_url = f"/api/v1/media/{asset_id}"
    public_base = os.getenv("MEDIA_PUBLIC_BASE_URL", "").strip().rstrip("/")
    full_public = f"{public_base}{relative_url}" if public_base else None
    public_https = full_public if is_public_https_url(full_public) else None
    return {
        "preview_url": public_https or relative_url,
        "public_https_url": public_https,
    }


def get_image_provider_status() -> Dict[str, Any]:
    """Safe, secret-free inspection of configured image generation provider."""
    explicit_provider = os.getenv("IMAGE_PROVIDER", "").strip().lower()
    image_key = os.getenv("IMAGE_API_KEY", "").strip()
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    image_url = os.getenv("IMAGE_API_URL", "").strip()

    if explicit_provider in ("none", "disabled", "off"):
        provider = "none"
        configured = False
    elif explicit_provider == "nvidia_nim":
        provider = "nvidia_nim"
        configured = bool(image_key and image_url)
    elif explicit_provider == "openai":
        provider = "openai"
        configured = bool(image_key or openai_key)
    else:
        if openai_key or (image_key and not image_url):
            provider = "openai"
            configured = bool(image_key or openai_key)
        elif image_key and image_url:
            provider = "nvidia_nim"
            configured = True
        else:
            provider = "none"
            configured = False

    default_model = (
        os.getenv("IMAGE_MODEL", "").strip()
        or ("gpt-image-1" if provider == "openai" else ("configured-nim-model" if provider == "nvidia_nim" else None))
    )
    public_base = os.getenv("MEDIA_PUBLIC_BASE_URL", "").strip()

    return {
        "configured": configured,
        "provider": provider,
        "model": default_model if configured else None,
        "public_media_https_configured": is_public_https_url(public_base),
        "text_model_note": "NVIDIA Nemotron generates text & visual prompts only; image generation requires IMAGE_PROVIDER + IMAGE_API_KEY.",
    }


def build_brand_visual_prompt(
    *,
    brand_name: str,
    platform: str,
    topic: str,
    brand_voice: str = "Modern & Editorial",
    visual_style: Optional[str] = None,
) -> str:
    """Crafts a clean, brand-consistent visual prompt suitable for image providers."""
    spec = get_platform_image_spec(platform)
    style = visual_style or f"clean modern editorial photography and minimal graphic composition matching a {brand_voice} brand aesthetic"
    safe_topic = re.sub(r"\s+", " ", (topic or f"{brand_name} insight")).strip()[:240]
    return (
        f"Create a high-contrast, brand-consistent {platform.title()} post visual ({spec['aspect_ratio']}) "
        f"for '{brand_name}'. Theme: {safe_topic}. Visual style: {style}. "
        f"No watermarks, no cluttered text overlays, crisp studio lighting."
    )


@dataclass
class ImageGenerationResult:
    status: str  # generated | unavailable | error
    provider: str
    asset_id: Optional[uuid.UUID] = None
    preview_url: Optional[str] = None
    public_https_url: Optional[str] = None
    dimensions: Dict[str, Any] = field(default_factory=dict)
    prompt: str = ""
    visual_style: str = ""
    message: str = ""

    def to_metadata(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "provider": self.provider,
            "asset_id": str(self.asset_id) if self.asset_id else None,
            "preview_url": self.preview_url,
            "public_https_url": self.public_https_url,
            "requires_public_https_for_auto_publish": True,
            "dimensions": self.dimensions,
            "prompt": self.prompt,
            "visual_style": self.visual_style,
            "message": self.message,
        }


def save_media_asset_bytes(
    db: Session,
    *,
    data: bytes,
    filename: str,
    mime_type: str,
    provider: str,
    platform_target: Optional[str] = None,
    brand_name: Optional[str] = None,
    strategy_id: Optional[uuid.UUID] = None,
    post_id: Optional[uuid.UUID] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    prompt: Optional[str] = None,
) -> MediaAsset:
    """Persists validated image bytes safely on disk and records MediaAsset in DB."""
    storage_dir = get_media_storage_dir()
    ext = Path(filename).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".jpg" if "jpeg" in mime_type else (".webp" if "webp" in mime_type else ".png")

    asset_id = uuid.uuid4()
    safe_disk_name = f"{asset_id.hex}{ext}"
    disk_path = storage_dir / safe_disk_name
    disk_path.write_bytes(data)

    urls = build_asset_access_urls(asset_id)
    asset = MediaAsset(
        id=asset_id,
        strategy_id=strategy_id,
        post_id=post_id,
        brand_name=brand_name,
        filename=Path(filename).name[:255],
        storage_path=str(disk_path),
        public_url=urls["public_https_url"] or urls["preview_url"],
        mime_type=mime_type,
        width=width,
        height=height,
        platform_target=platform_target,
        provider=provider,
        prompt=prompt,
        created_at=datetime.now(timezone.utc),
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return asset


class ImageGenerationService:
    """Configurable image-generation service supporting OpenAI Images and NVIDIA NIM GenAI."""

    async def generate_for_post(
        self,
        db: Session,
        *,
        brand_name: str,
        platform: str,
        topic: str,
        brand_voice: str = "Professional",
        visual_style: Optional[str] = None,
        strategy_id: Optional[uuid.UUID] = None,
        post_id: Optional[uuid.UUID] = None,
        client: Optional[httpx.AsyncClient] = None,
    ) -> ImageGenerationResult:
        spec = get_platform_image_spec(platform)
        prompt = build_brand_visual_prompt(
            brand_name=brand_name,
            platform=platform,
            topic=topic,
            brand_voice=brand_voice,
            visual_style=visual_style,
        )
        style_label = visual_style or f"{brand_voice} editorial"
        status_info = get_image_provider_status()

        if not status_info["configured"]:
            return ImageGenerationResult(
                status="unavailable",
                provider=status_info["provider"],
                dimensions={
                    "width": spec["width"],
                    "height": spec["height"],
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": spec["format"],
                },
                prompt=prompt,
                visual_style=style_label,
                message=(
                    "No image generation provider API key is configured. NVIDIA Nemotron generates "
                    "text and image prompts only. Upload an image or pick an existing asset from the "
                    "Content Library, or configure IMAGE_PROVIDER and IMAGE_API_KEY."
                ),
            )

        provider = status_info["provider"]
        api_key = os.getenv("IMAGE_API_KEY", "").strip() or os.getenv("OPENAI_API_KEY", "").strip()
        model = status_info["model"] or "gpt-image-1"

        try:
            image_bytes: Optional[bytes] = None
            mime_type = spec["mime_type"]

            owns_client = client is None
            http = client or httpx.AsyncClient(timeout=45.0)
            try:
                if provider == "openai":
                    endpoint = os.getenv(
                        "IMAGE_API_URL", "https://api.openai.com/v1/images/generations"
                    ).strip()
                    payload: Dict[str, Any] = {
                        "model": model,
                        "prompt": prompt,
                        "size": spec["provider_size"],
                        "n": 1,
                    }
                    if model.startswith("dall-e"):
                        payload["response_format"] = "b64_json"
                    resp = await http.post(
                        endpoint,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json=payload,
                    )
                    resp.raise_for_status()
                    body = resp.json()
                    item = (body.get("data") or [{}])[0]
                    if item.get("b64_json"):
                        image_bytes = base64.b64decode(item["b64_json"])
                        mime_type = "image/png"
                    elif item.get("url"):
                        dl = await http.get(item["url"])
                        dl.raise_for_status()
                        image_bytes = dl.content
                        mime_type = dl.headers.get("content-type", "image/png").split(";")[0]

                elif provider == "nvidia_nim":
                    endpoint = os.getenv("IMAGE_API_URL", "").strip()
                    resp = await http.post(
                        endpoint,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Accept": "application/json",
                            "Content-Type": "application/json",
                        },
                        json={
                            "prompt": prompt,
                            "width": spec["width"],
                            "height": spec["height"],
                        },
                    )
                    resp.raise_for_status()
                    body = resp.json()
                    artifacts = body.get("artifacts") or body.get("data") or []
                    first = artifacts[0] if artifacts else body
                    b64_data = first.get("base64") or first.get("b64_json") or first.get("image")
                    if b64_data:
                        image_bytes = base64.b64decode(b64_data)
                        mime_type = "image/jpeg" if spec["format"] == "jpeg" else "image/png"
            finally:
                if owns_client:
                    await http.aclose()

            if not image_bytes:
                return ImageGenerationResult(
                    status="error",
                    provider=provider,
                    dimensions={
                        "width": spec["width"],
                        "height": spec["height"],
                        "aspect_ratio": spec["aspect_ratio"],
                        "format": spec["format"],
                    },
                    prompt=prompt,
                    visual_style=style_label,
                    message="Image provider responded without image binary data. Please upload an image manually.",
                )

            ext = "jpg" if "jpeg" in mime_type else "png"
            asset = save_media_asset_bytes(
                db,
                data=image_bytes,
                filename=f"{platform}-generated.{ext}",
                mime_type=mime_type,
                provider=provider,
                platform_target=platform,
                brand_name=brand_name,
                strategy_id=strategy_id,
                post_id=post_id,
                width=spec["width"],
                height=spec["height"],
                prompt=prompt,
            )
            urls = build_asset_access_urls(asset.id)
            return ImageGenerationResult(
                status="generated",
                provider=provider,
                asset_id=asset.id,
                preview_url=urls["preview_url"],
                public_https_url=urls["public_https_url"],
                dimensions={
                    "width": spec["width"],
                    "height": spec["height"],
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": ext,
                },
                prompt=prompt,
                visual_style=style_label,
                message=(
                    f"Image generated via {provider} ({spec['width']}x{spec['height']})."
                    + (
                        ""
                        if urls["public_https_url"]
                        else " Note: Set MEDIA_PUBLIC_BASE_URL to an HTTPS origin before auto-publishing to Instagram/Facebook."
                    )
                ),
            )
        except Exception as exc:
            logger.warning("Image generation via %s failed: %s", provider, exc)
            return ImageGenerationResult(
                status="error",
                provider=provider,
                dimensions={
                    "width": spec["width"],
                    "height": spec["height"],
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": spec["format"],
                },
                prompt=prompt,
                visual_style=style_label,
                message=(
                    "Image generation failed against the configured provider. "
                    "You can upload a custom image or choose an existing asset from your Content Library."
                ),
            )


image_generation_service = ImageGenerationService()
