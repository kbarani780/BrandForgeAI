"""
BrandForge AI — Image Generation & Media Asset Service.

Text (captions, CTAs, hashtags, visual concepts) comes from NVIDIA Nemotron. Images are
branded cards drawn locally by ``app.services.card_renderer`` — no third-party image API.
- Validates every uploaded or generated image's MIME type, magic signature, file size,
  and actual pixel dimensions before attaching it to any post or marking it ready.
- Optional public hosting (GetPronto) gives Instagram/Facebook the public HTTPS URL they require.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import ipaddress
import logging
import math
import os
import re
import threading
import struct
import time
import urllib.parse
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

import httpx
from sqlalchemy.orm import Session

from app.database.models import BrandStrategy, MediaAsset, ScheduledPost
from app.services.log_security import sanitize_exception_message

logger = logging.getLogger(__name__)

DEFAULT_STORAGE_DIR = Path(__file__).resolve().parents[2] / "uploads" / "media"
MAX_IMAGE_BYTES = 12 * 1024 * 1024  # 12 MB safety ceiling

LOCAL_CARD_PROVIDER = "local_card"
LOCAL_CARD_MODEL = "brandforge-card-v1"
LOCAL_CARD_FORMAT = "jpeg"

ALLOWED_IMAGE_OUTPUT_FORMATS = frozenset({"png", "jpeg", "webp"})
ALLOWED_IMAGE_MIME_TYPES = {
    "image/png": "png",
    "image/jpeg": "jpeg",
    "image/jpg": "jpeg",
    "image/webp": "webp",
}

PLATFORM_IMAGE_SPECS: Dict[str, Dict[str, Any]] = {
    "instagram": {
        "width": 1024,
        "height": 1024,
        "provider_size": "1024x1024",
        "aspect_ratio": "1:1",
        "format": "png",
        "mime_type": "image/png",
        "portrait_width": 1024,
        "portrait_height": 1280,
        "portrait_provider_size": "1024x1280",
        "portrait_aspect_ratio": "4:5",
    },
    "facebook": {
        "width": 1536,
        "height": 1024,
        "provider_size": "1536x1024",
        "aspect_ratio": "3:2",
        "format": "png",
        "mime_type": "image/png",
        "square_width": 1024,
        "square_height": 1024,
        "square_provider_size": "1024x1024",
        "square_aspect_ratio": "1:1",
    },
    "linkedin": {
        "width": 1536,
        "height": 1024,
        "provider_size": "1536x1024",
        "aspect_ratio": "3:2",
        "format": "png",
        "mime_type": "image/png",
        "square_width": 1024,
        "square_height": 1024,
        "square_provider_size": "1024x1024",
        "square_aspect_ratio": "1:1",
    },
}

_ACTIVE_POST_IMAGE_TASKS: Dict[str, asyncio.Task[Any]] = {}
_ACTIVE_POST_IMAGE_THREADS: Dict[str, threading.Thread] = {}


def is_image_auto_generate_enabled() -> bool:
    raw = os.getenv("IMAGE_AUTO_GENERATE", "true").strip().lower()
    return raw not in ("false", "0", "no", "off", "disabled")


def get_platform_image_spec(
    platform: str,
    *,
    aspect_variant: Optional[str] = None,
    output_format: Optional[str] = None,
) -> Dict[str, Any]:
    key = (platform or "instagram").strip().lower()
    base = dict(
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
    if aspect_variant == "portrait" and "portrait_width" in base:
        base["width"] = base["portrait_width"]
        base["height"] = base["portrait_height"]
        base["provider_size"] = base["portrait_provider_size"]
        base["aspect_ratio"] = base["portrait_aspect_ratio"]
    elif aspect_variant == "square" and "square_width" in base:
        base["width"] = base["square_width"]
        base["height"] = base["square_height"]
        base["provider_size"] = base["square_provider_size"]
        base["aspect_ratio"] = base["square_aspect_ratio"]

    fmt = (output_format or base.get("format") or "png").strip().lower()
    if fmt == "jpg":
        fmt = "jpeg"
    if fmt not in ALLOWED_IMAGE_OUTPUT_FORMATS:
        fmt = "png"
    base["format"] = fmt
    base["mime_type"] = f"image/{fmt}"
    return base


def get_media_storage_dir() -> Path:
    raw = os.getenv("MEDIA_STORAGE_DIR", "").strip()
    path = Path(raw) if raw else DEFAULT_STORAGE_DIR
    path.mkdir(parents=True, exist_ok=True)
    return path


def is_public_https_url(url: Optional[str]) -> bool:
    """Returns True only if URL is a genuinely public HTTPS URL reachable by Meta/social crawlers."""
    cleaned = (url or "").strip()
    if not cleaned:
        return False
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme.lower() != "https":
        return False
    if parsed.username or parsed.password:
        return False
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host in ("localhost", "localhost.localdomain", "127.0.0.1", "0.0.0.0", "::1"):
        return False
    blocked_suffixes = (".local", ".internal", ".localhost", ".lan", ".home", ".arpa")
    if any(host.endswith(suffix) for suffix in blocked_suffixes):
        return False

    try:
        ip_obj = ipaddress.ip_address(host)
        if (
            ip_obj.is_private
            or ip_obj.is_loopback
            or ip_obj.is_link_local
            or ip_obj.is_reserved
            or ip_obj.is_multicast
            or ip_obj.is_unspecified
        ):
            return False
        return True
    except ValueError:
        # Domain name: require at least one dot (blocks single-label internal hostnames like "backend")
        if "." not in host:
            return False
        return True


def is_media_reachability_check_enabled() -> bool:
    raw = os.getenv("VERIFY_MEDIA_URL_REACHABILITY", "true").strip().lower()
    return raw not in ("false", "0", "no", "off", "disabled")


async def verify_public_media_url(
    url: Optional[str],
    *,
    client: Optional[httpx.AsyncClient] = None,
    timeout_seconds: float = 8.0,
) -> Tuple[bool, Optional[str]]:
    """
    Verifies that a media URL is both a public HTTPS URL and genuinely reachable
    over the public internet, returning an image payload (HTTP 2xx/206 + image/*).
    """
    cleaned = (url or "").strip()
    if not is_public_https_url(cleaned):
        return (
            False,
            "Media URL is not a publicly reachable HTTPS URL. "
            "Private IPs, localhost, and internal hostnames cannot be fetched by Instagram or Facebook.",
        )

    async def _probe(c: httpx.AsyncClient) -> Tuple[bool, Optional[str]]:
        try:
            resp = await c.head(cleaned, timeout=timeout_seconds, follow_redirects=True)
            if resp.status_code in (405, 501):
                resp = await c.get(
                    cleaned,
                    headers={"Range": "bytes=0-0"},
                    timeout=timeout_seconds,
                    follow_redirects=True,
                )
            final_url = str(resp.url)
            if not is_public_https_url(final_url):
                return (
                    False,
                    "Media URL redirected to a non-public or non-HTTPS address, which Meta crawlers block.",
                )
            if resp.status_code not in (200, 206):
                return (
                    False,
                    f"Media URL returned HTTP {resp.status_code} and is not publicly accessible to Meta.",
                )
            content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
            if content_type and not content_type.startswith("image/"):
                return (
                    False,
                    f"Media URL returned '{content_type}' instead of an image content type.",
                )
            return True, None
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            return (
                False,
                f"Media URL could not be reached over public HTTPS ({sanitize_exception_message(exc)}).",
            )

    if client is not None:
        return await _probe(client)

    async with httpx.AsyncClient(follow_redirects=True, timeout=timeout_seconds) as probe_client:
        return await _probe(probe_client)


def build_asset_access_urls(
    asset_id: uuid.UUID,
    asset: Optional[MediaAsset] = None,
) -> Dict[str, Optional[str]]:
    """Builds preview URL and public HTTPS URL (preferring Get Pronto / remote public URL, falling back to MEDIA_PUBLIC_BASE_URL)."""
    relative_url = f"/api/v1/media/{asset_id}"
    if asset is not None:
        if (
            getattr(asset, "storage_provider", None) in ("getpronto",)
            and asset.public_url
            and is_public_https_url(asset.public_url)
        ):
            return {
                "preview_url": asset.public_url,
                "public_https_url": asset.public_url,
            }
        if (
            getattr(asset, "provider", None) == "external_url"
            and asset.public_url
            and is_public_https_url(asset.public_url)
        ):
            return {
                "preview_url": asset.public_url,
                "public_https_url": asset.public_url,
            }

    public_base = os.getenv("MEDIA_PUBLIC_BASE_URL", "").strip().rstrip("/")
    full_public = f"{public_base}{relative_url}" if public_base else None
    public_https = full_public if is_public_https_url(full_public) else None
    return {
        "preview_url": public_https or relative_url,
        "public_https_url": public_https,
    }


def _extract_png_dimensions(data: bytes) -> Optional[Tuple[int, int]]:
    if len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    if data[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", data[16:24])
    return (width, height) if width > 0 and height > 0 else None


def _extract_jpeg_dimensions(data: bytes) -> Optional[Tuple[int, int]]:
    if len(data) < 4 or not data.startswith(b"\xff\xd8"):
        return None
    idx = 2
    n = len(data)
    while idx + 3 < n:
        if data[idx] != 0xFF:
            idx += 1
            continue
        while idx < n and data[idx] == 0xFF:
            idx += 1
        if idx >= n:
            break
        marker = data[idx]
        idx += 1
        if marker in (0xD8, 0xD9) or (0xD0 <= marker <= 0xD7):
            continue
        if idx + 2 > n:
            break
        seg_len = struct.unpack(">H", data[idx : idx + 2])[0]
        if seg_len < 2 or idx + seg_len > n:
            break
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            if idx + 7 <= n:
                height, width = struct.unpack(">HH", data[idx + 3 : idx + 7])
                return (width, height) if width > 0 and height > 0 else None
            return None
        idx += seg_len
    return None


def _extract_webp_dimensions(data: bytes) -> Optional[Tuple[int, int]]:
    if len(data) < 20 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        return None
    chunk_type = data[12:16]
    if chunk_type == b"VP8X" and len(data) >= 30:
        w_minus_1 = int.from_bytes(data[24:27], "little")
        h_minus_1 = int.from_bytes(data[27:30], "little")
        return w_minus_1 + 1, h_minus_1 + 1
    if chunk_type == b"VP8 " and len(data) >= 30:
        if data[23:26] == b"\x9d\x01\x2a":
            raw_w, raw_h = struct.unpack("<HH", data[26:30])
            return raw_w & 0x3FFF, raw_h & 0x3FFF
    if chunk_type == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        bits = struct.unpack("<I", data[21:25])[0]
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return width, height
    return None


def detect_image_format_and_dimensions(data: bytes) -> Tuple[Optional[str], Optional[Tuple[int, int]]]:
    """Detects image MIME format purely from magic bytes and parses pixel dimensions."""
    if not data or len(data) < 12:
        return None, None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", _extract_png_dimensions(data)
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", _extract_jpeg_dimensions(data)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", _extract_webp_dimensions(data)
    return None, None


def compute_aspect_ratio_label(width: int, height: int) -> str:
    if width <= 0 or height <= 0:
        return "unknown"
    g = math.gcd(width, height)
    rw, rh = width // g, height // g
    if rw <= 20 and rh <= 20:
        return f"{rw}:{rh}"
    ratio = width / height
    if abs(ratio - 1.0) < 0.05:
        return "1:1"
    if abs(ratio - 0.8) < 0.05:
        return "4:5"
    if abs(ratio - 1.5) < 0.05:
        return "3:2"
    if abs(ratio - 1.91) < 0.08:
        return "1.91:1"
    return f"{ratio:.2f}:1"


def validate_platform_image_dimensions(
    platform: str, width: Optional[int], height: Optional[int], fmt: str
) -> Tuple[bool, Optional[str]]:
    """Checks that validated image bytes satisfy basic platform aspect/format bounds."""
    norm_fmt = (fmt or "").strip().lower()
    if norm_fmt == "jpg":
        norm_fmt = "jpeg"
    if norm_fmt not in ALLOWED_IMAGE_OUTPUT_FORMATS:
        return False, f"Unsupported image format '{fmt}'. Only PNG, JPEG, and WEBP are supported."
    if not width or not height or width < 1 or height < 1:
        return False, "Could not verify image pixel dimensions from binary header."

    ratio = width / height
    plat = (platform or "instagram").strip().lower()
    if plat == "instagram" and not (0.5 <= ratio <= 1.91):
        return False, f"Instagram image aspect ratio ({width}x{height}) is outside supported 4:5–1.91:1 bounds."
    if plat in ("facebook", "linkedin") and not (0.5 <= ratio <= 2.5):
        return False, f"{plat.title()} image aspect ratio ({width}x{height}) is outside supported bounds."
    return True, None


def validate_and_inspect_image_bytes(
    data: bytes,
    *,
    expected_mime: Optional[str] = None,
    platform: str = "instagram",
    max_bytes: int = MAX_IMAGE_BYTES,
) -> Dict[str, Any]:
    """
    Validates binary size, magic signature, MIME type, and actual pixel dimensions.
    Raises ValueError on any integrity or validation mismatch.
    """
    if not data:
        raise ValueError("Image payload is empty.")
    if len(data) > max_bytes:
        raise ValueError(f"Image exceeds the {max_bytes // (1024 * 1024)} MB size limit.")

    detected_mime, dims = detect_image_format_and_dimensions(data)
    if not detected_mime:
        raise ValueError("Binary payload does not match a valid PNG, JPEG, or WEBP image signature.")

    if expected_mime:
        norm_expected = "image/jpeg" if expected_mime.strip().lower() == "image/jpg" else expected_mime.strip().lower()
        if norm_expected != detected_mime:
            raise ValueError(
                f"Image header signature ({detected_mime}) does not match declared MIME type ({norm_expected})."
            )

    if dims is None:
        raise ValueError("Image file has invalid or unreadable pixel dimension headers.")

    width, height = dims
    fmt = ALLOWED_IMAGE_MIME_TYPES[detected_mime]
    plat_ok, plat_err = validate_platform_image_dimensions(platform, width, height, fmt)
    if not plat_ok:
        raise ValueError(plat_err or "Image dimensions are unsuitable for the target platform.")

    return {
        "mime_type": detected_mime,
        "format": fmt,
        "width": width,
        "height": height,
        "aspect_ratio": compute_aspect_ratio_label(width, height),
        "file_size_bytes": len(data),
        "validated": True,
    }


def get_image_provider_status() -> Dict[str, Any]:
    """Safe inspection of the image generator (local branded cards) and public media hosting."""
    explicit_provider = os.getenv("IMAGE_PROVIDER", "").strip().lower()
    disabled = explicit_provider in ("none", "disabled", "off")
    provider = "none" if disabled else LOCAL_CARD_PROVIDER
    configured = not disabled
    public_base = os.getenv("MEDIA_PUBLIC_BASE_URL", "").strip()

    from app.services.media_storage import get_media_storage_status

    storage_status = get_media_storage_status()
    return {
        "configured": configured,
        "available": configured,
        "provider": provider,
        "model": LOCAL_CARD_MODEL if configured else None,
        "quality": None,
        "output_format": LOCAL_CARD_FORMAT if configured else None,
        "timeout_seconds": 10.0,
        "auto_generate_enabled": is_image_auto_generate_enabled(),
        "max_retries": 0,
        "configuration_error": None,
        "public_media_https_configured": bool(
            is_public_https_url(public_base) or storage_status["storage_configured"]
        ),
        "storage_provider": storage_status["storage_provider"],
        "storage_configured": storage_status["storage_configured"],
        "storage_public_domain_configured": storage_status["storage_public_domain_configured"],
        "storage_configuration_error": storage_status["configuration_error"],
        "text_model_note": (
            "NVIDIA Nemotron writes captions and visual concepts. Images are branded cards drawn "
            "locally on the server (no third-party image API, no quota)."
        ),
    }


def extract_brand_visual_context(strategy: Optional[BrandStrategy]) -> Dict[str, Any]:
    """Safely extracts non-sensitive brand identity, audience, voice, and colors from BrandStrategy."""
    if strategy is None:
        return {}
    report = strategy.strategy_report if isinstance(strategy.strategy_report, dict) else {}
    persona = report.get("brand_persona") if isinstance(report.get("brand_persona"), dict) else {}
    positioning = report.get("positioning") if isinstance(report.get("positioning"), dict) else {}

    personality = persona.get("brand_personality") or []
    identity_parts = [
        persona.get("brand_archetype") or "",
        persona.get("mission") or "",
        ", ".join(str(p) for p in personality[:4]) if isinstance(personality, list) else "",
    ]
    colors = report.get("brand_colors") or persona.get("brand_colors") or []
    return {
        "brand_name": strategy.brand_name,
        "target_audience": strategy.target_audience,
        "brand_voice": str(persona.get("tone_of_voice") or "Professional & Editorial"),
        "brand_identity": "; ".join(part.strip() for part in identity_parts if isinstance(part, str) and part.strip()),
        "brand_colors": [str(c).strip() for c in colors if str(c).strip()] if isinstance(colors, list) else [],
        "campaign_context": (
            f"Industry: {strategy.industry}; Product: {strategy.product_or_service}"
            + (
                f"; Key messaging: {', '.join(str(m) for m in (positioning.get('messaging_pillars') or [])[:3])}"
                if positioning.get("messaging_pillars")
                else ""
            )
        ),
    }


def build_brand_visual_prompt(
    *,
    brand_name: str,
    platform: str,
    topic: str,
    brand_voice: str = "Modern & Editorial",
    visual_style: Optional[str] = None,
    brand_identity: Optional[str] = None,
    target_audience: Optional[str] = None,
    caption_context: Optional[str] = None,
    visual_concept: Optional[str] = None,
    brand_colors: Optional[List[str]] = None,
    campaign_context: Optional[str] = None,
    aspect_variant: Optional[str] = None,
) -> str:
    """
    Constructs a cohesive, platform-tailored social media image generation prompt
    combining brand identity, Nemotron's visual concept, caption context, and safety guardrails.
    """
    spec = get_platform_image_spec(platform, aspect_variant=aspect_variant)
    clean_topic = re.sub(r"\s+", " ", (topic or f"{brand_name} insight")).strip()[:260]
    clean_concept = re.sub(r"\s+", " ", (visual_concept or "")).strip()[:450]
    clean_caption = re.sub(r"\s+", " ", (caption_context or "")).strip()[:320]
    style = visual_style or f"clean editorial art direction matching a {brand_voice} brand personality"

    segments = [
        f"Design an original, high-craft {platform.title()} social creative ({spec['width']}x{spec['height']}, {spec['aspect_ratio']} aspect ratio) for the brand '{brand_name}'.",
        f"Core topic: {clean_topic}.",
    ]
    if clean_concept:
        segments.append(f"Visual concept direction: {clean_concept}.")
    elif clean_caption:
        segments.append(f"Post context for mood and subject: {clean_caption}.")

    if brand_identity:
        segments.append(f"Brand identity: {brand_identity[:260]}.")
    if target_audience:
        segments.append(f"Tailored visually for audience: {target_audience[:180]}.")
    if brand_colors:
        segments.append(f"Harmonized brand color palette: {', '.join(brand_colors[:5])}.")
    if campaign_context:
        segments.append(f"Campaign context: {campaign_context[:220]}.")

    segments.append(f"Visual style & lighting: {style}, crisp focal point, authentic composition.")
    segments.append(
        "Strict quality rules: avoid generic stock clichés, avoid random text or typography inside the image, "
        "no watermarks, no fabricated prices or promotional badges, no third-party copyrighted logos or protected characters."
    )
    return " ".join(segments)


@dataclass
class ImageGenerationResult:
    status: str  # generated | unavailable | failed | error | pending | processing
    provider: str
    asset_id: Optional[uuid.UUID] = None
    preview_url: Optional[str] = None
    public_https_url: Optional[str] = None
    dimensions: Dict[str, Any] = field(default_factory=dict)
    prompt: str = ""
    visual_style: str = ""
    message: str = ""
    model: Optional[str] = None
    error_code: Optional[str] = None
    job_id: Optional[str] = None
    job_status: Optional[str] = None
    retries_used: int = 0
    reused_existing: bool = False
    billable_api_call: bool = False
    storage_provider: str = "local"
    storage_key: Optional[str] = None
    public_upload_status: str = "local_only"
    public_uploaded_at: Optional[datetime] = None
    last_sync_error: Optional[str] = None
    card: Dict[str, Any] = field(default_factory=dict)

    def to_metadata(self) -> Dict[str, Any]:
        dims = dict(self.dimensions or {})
        validated = bool(dims.get("validated", False))
        platform_ready = bool(self.public_https_url and is_public_https_url(self.public_https_url) and validated)
        return {
            "status": self.status,
            "provider": self.provider,
            "model": self.model,
            "error_code": self.error_code,
            "job_id": self.job_id,
            "job_status": self.job_status or (
                "completed" if self.status == "generated" else ("failed" if self.status in ("failed", "error") else self.status)
            ),
            "asset_id": str(self.asset_id) if self.asset_id else None,
            "preview_url": self.preview_url,
            "public_https_url": self.public_https_url,
            "storage_provider": self.storage_provider,
            "storage_key": self.storage_key,
            "public_upload_status": self.public_upload_status,
            "public_uploaded_at": self.public_uploaded_at.isoformat() if self.public_uploaded_at else None,
            "last_sync_error": self.last_sync_error,
            "requires_public_https_for_auto_publish": True,
            "platform_ready_for_auto_publish": platform_ready,
            "dimensions": dims,
            "prompt": self.prompt,
            "visual_style": self.visual_style,
            "retries_used": self.retries_used,
            "reused_existing": self.reused_existing,
            "billable_api_call": self.billable_api_call,
            "message": self.message,
            **({"card": dict(self.card)} if self.card else {}),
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
    """
    Persists validated image bytes on local disk (fallback/cache) and, when Get Pronto
    is configured, uploads via presign->PUT->confirm with SHA-256 deduplication.
    """
    from sqlalchemy import select
    from app.services.media_storage import get_media_storage_config, upload_bytes_to_getpronto

    storage_dir = get_media_storage_dir()
    ext = Path(filename).suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        ext = ".jpg" if "jpeg" in mime_type else (".webp" if "webp" in mime_type else ".png")

    asset_id = uuid.uuid4()
    safe_disk_name = f"{asset_id.hex}{ext}"
    disk_path = storage_dir / safe_disk_name
    disk_path.write_bytes(data)

    content_sha256 = hashlib.sha256(data).hexdigest()
    local_urls = build_asset_access_urls(asset_id)
    now_utc = datetime.now(timezone.utc)

    storage_provider = "local"
    storage_key: Optional[str] = None
    public_upload_status = "public_ready" if local_urls["public_https_url"] else "local_only"
    public_uploaded_at: Optional[datetime] = now_utc if local_urls["public_https_url"] else None
    last_sync_error: Optional[str] = None
    public_url = local_urls["public_https_url"] or local_urls["preview_url"]

    storage_cfg = get_media_storage_config()
    if storage_cfg["configured"]:
        target_key = f"{storage_cfg['folder']}/{content_sha256}{ext}"
        # Duplicate upload protection: reuse existing Get Pronto object for identical image bytes
        existing_remote = db.execute(
            select(MediaAsset).where(
                MediaAsset.storage_key == target_key,
                MediaAsset.storage_provider == "getpronto",
                MediaAsset.public_upload_status == "public_ready",
                MediaAsset.public_url.is_not(None),
            )
        ).scalars().first()

        if existing_remote and is_public_https_url(existing_remote.public_url):
            storage_provider = "getpronto"
            storage_key = existing_remote.storage_key
            public_url = existing_remote.public_url
            public_upload_status = "public_ready"
            public_uploaded_at = existing_remote.public_uploaded_at or now_utc
        else:
            upload_res = upload_bytes_to_getpronto(
                filename=Path(filename).name[:255],
                data=data,
                content_type=mime_type,
                storage_key_hint=target_key,
            )
            if upload_res.ok and upload_res.public_url:
                storage_provider = "getpronto"
                storage_key = upload_res.storage_key
                public_url = upload_res.public_url
                public_upload_status = "public_ready"
                public_uploaded_at = now_utc
            else:
                storage_provider = "local"
                public_upload_status = "failed"
                last_sync_error = upload_res.error_message
                logger.warning("Get Pronto upload failed for asset %s; falling back to local storage: %s", asset_id, last_sync_error)
    elif storage_cfg["provider"] == "getpronto" and storage_cfg["config_error"]:
        public_upload_status = "failed"
        last_sync_error = storage_cfg["config_error"]

    asset = MediaAsset(
        id=asset_id,
        strategy_id=strategy_id,
        post_id=post_id,
        brand_name=brand_name,
        filename=Path(filename).name[:255],
        storage_path=str(disk_path),
        storage_provider=storage_provider,
        storage_key=storage_key,
        public_upload_status=public_upload_status,
        public_uploaded_at=public_uploaded_at,
        last_sync_error=last_sync_error,
        public_url=public_url,
        mime_type=mime_type,
        width=width,
        height=height,
        platform_target=platform_target,
        provider=provider,
        prompt=prompt,
        created_at=now_utc,
    )
    db.add(asset)
    db.commit()
    db.refresh(asset)
    return asset


@dataclass
class ProviderGenerateOutcome:
    ok: bool
    provider: str
    model: Optional[str] = None
    image_bytes: Optional[bytes] = None
    mime_type: str = "image/png"
    error_code: Optional[str] = None
    message: str = ""
    retries_used: int = 0
    billable_api_call: bool = False


class BaseImageProvider(ABC):
    provider_name: str = "none"

    @abstractmethod
    async def generate(
        self,
        *,
        prompt: str,
        size: str,
        platform: str,
        client: Optional[Any] = None,
        card: Optional[Dict[str, Any]] = None,
    ) -> ProviderGenerateOutcome:
        raise NotImplementedError


class LocalCardProvider(BaseImageProvider):
    """Draws a branded card locally with Pillow (no network, no API key, no quota)."""

    provider_name = LOCAL_CARD_PROVIDER

    async def generate(
        self,
        *,
        prompt: str,
        size: str,
        platform: str,
        client: Optional[Any] = None,
        card: Optional[Dict[str, Any]] = None,
    ) -> ProviderGenerateOutcome:
        from app.services.card_renderer import render_card

        ctx = card or {}
        width, height = (int(v) for v in size.split("x"))
        try:
            data, mime = await asyncio.to_thread(
                render_card,
                width=width,
                height=height,
                brand_name=str(ctx.get("brand_name") or "BrandForge"),
                headline=str(ctx.get("headline") or ""),
                kicker=ctx.get("kicker"),
                tagline=ctx.get("tagline"),
                brand_colors=ctx.get("brand_colors"),
                variant=ctx.get("variant"),
                fmt=LOCAL_CARD_FORMAT,
            )
        except Exception as exc:
            logger.warning("Local card rendering failed: %s", sanitize_exception_message(exc))
            return ProviderGenerateOutcome(
                ok=False,
                provider=self.provider_name,
                model=LOCAL_CARD_MODEL,
                error_code="render_error",
                message="Could not draw the branded card. Upload an image or retry.",
            )
        return ProviderGenerateOutcome(
            ok=True,
            provider=self.provider_name,
            model=LOCAL_CARD_MODEL,
            image_bytes=data,
            mime_type=mime,
        )


def _first_sentence(text: Optional[str], limit: int = 110) -> str:
    cleaned = re.sub(r"\s+", " ", re.sub(r"[#*_`>]+", "", text or "")).strip()
    m = re.search(r"(.+?[.!?])(\s|$)", cleaned)
    sentence = (m.group(1) if m else cleaned)
    return sentence[:limit].strip()


class ImageGenerationService:
    """Configurable image-generation service orchestrating providers, validation, storage, and idempotency."""

    def __init__(self) -> None:
        self._providers: Dict[str, BaseImageProvider] = {
            LOCAL_CARD_PROVIDER: LocalCardProvider(),
        }

    def get_provider(self, name: str) -> Optional[BaseImageProvider]:
        return self._providers.get((name or "").strip().lower())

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
        client: Optional[Any] = None,
        target_audience: Optional[str] = None,
        caption_context: Optional[str] = None,
        visual_concept: Optional[str] = None,
        brand_identity: Optional[str] = None,
        brand_colors: Optional[List[str]] = None,
        campaign_context: Optional[str] = None,
        prompt_override: Optional[str] = None,
        aspect_variant: Optional[str] = None,
        force_regenerate: bool = False,
        job_id: Optional[str] = None,
    ) -> ImageGenerationResult:
        status_info = get_image_provider_status()
        out_fmt = status_info.get("output_format") or "png"
        spec = get_platform_image_spec(platform, aspect_variant=aspect_variant, output_format=out_fmt)
        style_label = visual_style or f"{brand_voice} editorial"

        # Enrich brand context from BrandStrategy when available
        if strategy_id is not None and not brand_identity:
            strat = db.get(BrandStrategy, strategy_id)
            if strat is not None:
                s_ctx = extract_brand_visual_context(strat)
                target_audience = target_audience or s_ctx.get("target_audience")
                brand_identity = brand_identity or s_ctx.get("brand_identity")
                brand_colors = brand_colors or s_ctx.get("brand_colors")
                campaign_context = campaign_context or s_ctx.get("campaign_context")

        prompt = (
            prompt_override.strip()
            if prompt_override and prompt_override.strip()
            else build_brand_visual_prompt(
                brand_name=brand_name,
                platform=platform,
                topic=topic,
                brand_voice=brand_voice,
                visual_style=visual_style,
                brand_identity=brand_identity,
                target_audience=target_audience,
                caption_context=caption_context,
                visual_concept=visual_concept,
                brand_colors=brand_colors,
                campaign_context=campaign_context,
                aspect_variant=aspect_variant,
            )
        )

        # Duplicate / cost guard: reuse existing generated or attached asset unless explicit regeneration requested
        if post_id is not None and not force_regenerate:
            existing_post = db.get(ScheduledPost, post_id)
            if existing_post is not None and existing_post.media_urls:
                meta = existing_post.image_metadata if isinstance(existing_post.image_metadata, dict) else {}
                if meta.get("status") in ("generated", "attached"):
                    existing_asset_id = None
                    if meta.get("asset_id"):
                        try:
                            existing_asset_id = uuid.UUID(str(meta["asset_id"]))
                        except ValueError:
                            existing_asset_id = None
                    return ImageGenerationResult(
                        status=str(meta.get("status") or "attached"),
                        provider=str(meta.get("provider") or status_info["provider"]),
                        model=meta.get("model"),
                        asset_id=existing_asset_id,
                        preview_url=meta.get("preview_url") or existing_post.media_urls[0],
                        public_https_url=meta.get("public_https_url"),
                        dimensions=dict(meta.get("dimensions") or spec),
                        prompt=str(meta.get("prompt") or prompt),
                        visual_style=str(meta.get("visual_style") or style_label),
                        job_id=job_id or meta.get("job_id"),
                        job_status="completed",
                        reused_existing=True,
                        billable_api_call=False,
                        message="Post already has a valid image attached. Click Regenerate to replace it.",
                    )

        if not status_info["configured"]:
            err_code = "provider_disabled"
            msg = (
                "Image generation is turned off (IMAGE_PROVIDER=none). Remove that setting to draw branded "
                "cards automatically, upload an image manually, or pick an asset from the Content Library."
            )
            return ImageGenerationResult(
                status="unavailable",
                provider=status_info["provider"],
                model=status_info.get("model"),
                dimensions={
                    "width": spec["width"],
                    "height": spec["height"],
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": spec["format"],
                    "validated": False,
                },
                prompt=prompt,
                visual_style=style_label,
                error_code=err_code,
                job_id=job_id,
                job_status="unavailable",
                message=msg,
            )

        provider_impl = self.get_provider(status_info["provider"])
        if provider_impl is None:
            return ImageGenerationResult(
                status="unavailable",
                provider=status_info["provider"],
                dimensions={
                    "width": spec["width"],
                    "height": spec["height"],
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": spec["format"],
                    "validated": False,
                },
                prompt=prompt,
                visual_style=style_label,
                error_code="provider_disabled",
                job_id=job_id,
                job_status="unavailable",
                message="Image provider is disabled.",
            )

        prompt_digest = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:10]
        logger.info(
            "Starting image generation: provider=%s model=%s platform=%s size=%s prompt_sha=%s post_id=%s",
            status_info["provider"],
            status_info.get("model"),
            platform,
            spec["provider_size"],
            prompt_digest,
            post_id,
        )

        post_for_card = db.get(ScheduledPost, post_id) if post_id is not None else None
        stored_card = {}
        if post_for_card is not None and isinstance(post_for_card.image_metadata, dict):
            stored_card = dict(post_for_card.image_metadata.get("card") or {})
        card_ctx: Dict[str, Any] = {
            "brand_name": brand_name,
            "headline": stored_card.get("headline")
            or (post_for_card.headline if post_for_card is not None else None)
            or topic,
            "kicker": stored_card.get("kicker"),
            "tagline": stored_card.get("tagline")
            or (post_for_card.call_to_action if post_for_card is not None else None)
            or _first_sentence(caption_context),
            "brand_colors": brand_colors,
            "variant": str(post_id) if post_id is not None else None,
        }
        card_meta = {
            k: card_ctx[k] for k in ("headline", "kicker", "tagline") if card_ctx.get(k)
        }
        outcome = await provider_impl.generate(
            prompt=prompt,
            size=spec["provider_size"],
            platform=platform,
            client=client,
            card=card_ctx,
        )
        if not outcome.ok or not outcome.image_bytes:
            return ImageGenerationResult(
                status="failed",
                provider=outcome.provider,
                model=outcome.model,
                dimensions={
                    "width": spec["width"],
                    "height": spec["height"],
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": spec["format"],
                    "validated": False,
                },
                prompt=prompt,
                visual_style=style_label,
                error_code=outcome.error_code or "service_error",
                job_id=job_id,
                job_status="failed",
                retries_used=outcome.retries_used,
                billable_api_call=outcome.billable_api_call,
                card=card_meta,
                message=outcome.message,
            )

        # Validate returned image signature, MIME, size, and actual pixel dimensions before storing
        try:
            validated_info = validate_and_inspect_image_bytes(
                outcome.image_bytes,
                expected_mime=outcome.mime_type,
                platform=platform,
            )
        except ValueError as val_exc:
            logger.warning("Generated image failed validation: %s", val_exc)
            return ImageGenerationResult(
                status="failed",
                provider=outcome.provider,
                model=outcome.model,
                dimensions={
                    "width": spec["width"],
                    "height": spec["height"],
                    "aspect_ratio": spec["aspect_ratio"],
                    "format": spec["format"],
                    "validated": False,
                },
                prompt=prompt,
                visual_style=style_label,
                error_code="invalid_image",
                job_id=job_id,
                job_status="failed",
                retries_used=outcome.retries_used,
                billable_api_call=outcome.billable_api_call,
                card=card_meta,
                message=f"Generated image failed validation: {val_exc}",
            )

        ext = "jpg" if validated_info["format"] == "jpeg" else validated_info["format"]
        asset = save_media_asset_bytes(
            db,
            data=outcome.image_bytes,
            filename=f"{platform}-generated.{ext}",
            mime_type=validated_info["mime_type"],
            provider=outcome.provider,
            platform_target=platform,
            brand_name=brand_name,
            strategy_id=strategy_id,
            post_id=post_id,
            width=validated_info["width"],
            height=validated_info["height"],
            prompt=prompt,
        )
        urls = build_asset_access_urls(asset.id, asset=asset)
        hosting_note = ""
        if asset.public_upload_status == "failed" and asset.last_sync_error:
            hosting_note = f" Local image saved, but public media hosting failed: {asset.last_sync_error}"
        elif not urls["public_https_url"]:
            hosting_note = " Local image available; configure Get Pronto (MEDIA_STORAGE_PROVIDER=getpronto) or MEDIA_PUBLIC_BASE_URL for Instagram/Facebook auto-publishing."

        return ImageGenerationResult(
            status="generated",
            provider=outcome.provider,
            model=outcome.model,
            asset_id=asset.id,
            preview_url=urls["preview_url"],
            public_https_url=urls["public_https_url"],
            storage_provider=asset.storage_provider,
            storage_key=asset.storage_key,
            public_upload_status=asset.public_upload_status,
            public_uploaded_at=asset.public_uploaded_at,
            last_sync_error=asset.last_sync_error,
            dimensions={
                "width": validated_info["width"],
                "height": validated_info["height"],
                "aspect_ratio": validated_info["aspect_ratio"],
                "format": validated_info["format"],
                "file_size_bytes": validated_info["file_size_bytes"],
                "validated": True,
            },
            prompt=prompt,
            visual_style=style_label,
            job_id=job_id,
            job_status="completed",
            retries_used=outcome.retries_used,
            billable_api_call=outcome.billable_api_call,
                card=card_meta,
            message=(
                f"Image generated via {outcome.provider} ({outcome.model or 'default'}, "
                f"{validated_info['width']}x{validated_info['height']} {validated_info['format'].upper()})."
                + hosting_note
            ),
        )


image_generation_service = ImageGenerationService()


def build_pending_image_metadata(
    *,
    post: ScheduledPost,
    job_id: str,
    visual_concept: Optional[str] = None,
    brand_voice: str = "Professional & Editorial",
) -> Dict[str, Any]:
    """Builds persisted pending-job metadata attached to a post before async generation completes."""
    status_info = get_image_provider_status()
    spec = get_platform_image_spec(
        post.platform,
        output_format=status_info.get("output_format") or "png",
    )
    existing_meta = post.image_metadata if isinstance(post.image_metadata, dict) else {}
    concept = (
        visual_concept
        or str(existing_meta.get("prompt") or "")
        or build_brand_visual_prompt(
            brand_name=post.brand_name,
            platform=post.platform,
            topic=post.headline or post.content[:140],
            brand_voice=brand_voice,
            caption_context=post.content,
        )
    )
    return {
        "status": "pending",
        "provider": status_info["provider"],
        "model": status_info.get("model"),
        "error_code": None,
        "job_id": job_id,
        "job_status": "pending",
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
        "prompt": concept,
        "visual_style": f"{brand_voice} editorial",
        **({"card": dict(existing_meta["card"])} if isinstance(existing_meta.get("card"), dict) else {}),
        "retries_used": 0,
        "reused_existing": False,
        "billable_api_call": False,
        "message": "Queued for AI image generation...",
    }


async def run_post_image_job(
    post_id: uuid.UUID,
    *,
    job_id: str,
    session_factory: Optional[Any] = None,
    force_regenerate: bool = False,
    prompt_override: Optional[str] = None,
    visual_style: Optional[str] = None,
    brand_voice: str = "Professional & Editorial",
    client: Optional[Any] = None,
) -> Optional[ImageGenerationResult]:
    """
    Idempotent persisted background image job runner for a single ScheduledPost.
    Tracks pending -> processing -> completed/failed in ScheduledPost.image_metadata,
    never modifies caption/status/approval on failure, and skips stale/superseded jobs.
    """
    if session_factory is None:
        from app.database import SessionLocal

        session_factory = SessionLocal

    db: Session = session_factory()
    try:
        post = db.get(ScheduledPost, post_id)
        if post is None or post.status == "published":
            return None

        meta = dict(post.image_metadata or {}) if isinstance(post.image_metadata, dict) else {}
        current_job = meta.get("job_id")
        if current_job and str(current_job) != job_id:
            logger.info("Skipping superseded image job %s for post %s (active job=%s).", job_id, post_id, current_job)
            return None
        if not force_regenerate and post.media_urls and meta.get("status") in ("generated", "attached"):
            return None

        meta["job_id"] = job_id
        meta["job_status"] = "processing"
        meta["status"] = "processing"
        meta["message"] = "Generating AI visual creative..."
        post.image_metadata = meta
        post.updated_at = datetime.now(timezone.utc)
        db.add(post)
        db.commit()

        result = await image_generation_service.generate_for_post(
            db,
            brand_name=post.brand_name,
            platform=post.platform,
            topic=post.headline or post.content[:140],
            brand_voice=brand_voice,
            visual_style=visual_style,
            strategy_id=post.strategy_id,
            post_id=post.id,
            client=client,
            caption_context=post.content,
            visual_concept=str(meta.get("prompt") or "") or None,
            prompt_override=prompt_override,
            force_regenerate=force_regenerate,
            job_id=job_id,
        )

        db.refresh(post)
        latest_meta = dict(post.image_metadata or {}) if isinstance(post.image_metadata, dict) else {}
        if latest_meta.get("job_id") and str(latest_meta.get("job_id")) != job_id:
            # Post was replaced/manually uploaded while OpenAI was running; do not overwrite user's newer image
            return result

        if result.status == "generated" and (result.public_https_url or result.preview_url):
            post.media_urls = [result.public_https_url or result.preview_url]  # type: ignore[list-item]
        post.image_metadata = result.to_metadata()
        post.updated_at = datetime.now(timezone.utc)
        db.add(post)
        db.commit()
        return result
    except Exception as exc:
        logger.warning("Background image job %s failed for post %s: %s", job_id, post_id, sanitize_exception_message(exc))
        try:
            post = db.get(ScheduledPost, post_id)
            if post is not None:
                meta = dict(post.image_metadata or {}) if isinstance(post.image_metadata, dict) else {}
                if not meta.get("job_id") or str(meta.get("job_id")) == job_id:
                    meta["status"] = "failed"
                    meta["job_status"] = "failed"
                    meta["error_code"] = "service_error"
                    meta["message"] = "Image generation failed in background. Retry or upload an image manually."
                    post.image_metadata = meta
                    post.updated_at = datetime.now(timezone.utc)
                    db.add(post)
                    db.commit()
        except Exception:
            db.rollback()
        return None
    finally:
        db.close()


def schedule_post_image_generation(
    post_id: uuid.UUID,
    *,
    job_id: str,
    force_regenerate: bool = False,
    prompt_override: Optional[str] = None,
    visual_style: Optional[str] = None,
    brand_voice: str = "Professional & Editorial",
    session_factory: Optional[Any] = None,
) -> Optional[asyncio.Task[Any]]:
    """
    Schedules an idempotent async background task on the running FastAPI/worker event loop
    without creating duplicate concurrent tasks for the same post.
    """
    key = str(post_id)
    existing_task = _ACTIVE_POST_IMAGE_TASKS.get(key)
    if existing_task is not None and not existing_task.done() and not force_regenerate:
        return existing_task

    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        existing_thread = _ACTIVE_POST_IMAGE_THREADS.get(key)
        if existing_thread is not None and existing_thread.is_alive() and not force_regenerate:
            return None
        def _run_in_thread() -> None:
            try:
                asyncio.run(
                    run_post_image_job(
                        post_id,
                        job_id=job_id,
                        session_factory=session_factory,
                        force_regenerate=force_regenerate,
                        prompt_override=prompt_override,
                        visual_style=visual_style,
                        brand_voice=brand_voice,
                    )
                )
            finally:
                if _ACTIVE_POST_IMAGE_THREADS.get(key) is threading.current_thread():
                    _ACTIVE_POST_IMAGE_THREADS.pop(key, None)
        worker = threading.Thread(target=_run_in_thread, name=f'post-img-{key[:8]}', daemon=True)
        _ACTIVE_POST_IMAGE_THREADS[key] = worker
        worker.start()
        return None

    task = loop.create_task(
        run_post_image_job(
            post_id,
            job_id=job_id,
            session_factory=session_factory,
            force_regenerate=force_regenerate,
            prompt_override=prompt_override,
            visual_style=visual_style,
            brand_voice=brand_voice,
        )
    )
    _ACTIVE_POST_IMAGE_TASKS[key] = task

    def _cleanup(done_task: asyncio.Task[Any]) -> None:
        if _ACTIVE_POST_IMAGE_TASKS.get(key) is done_task:
            _ACTIVE_POST_IMAGE_TASKS.pop(key, None)

    task.add_done_callback(_cleanup)
    return task
