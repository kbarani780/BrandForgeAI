"""
BrandForge AI — Public Media Storage Service (Get Pronto + Local Fallback).

Implements the verified Get Pronto REST workflow:
1. POST {GETPRONTO_BASE_URL}/upload/presign (Authorization: ApiKey <secret>)
   JSON: {filename, mimetype, size, customFilename?, folderName?}
   Response: {uploadUrl, pendingUploadId}
2. PUT {uploadUrl} with binary image bytes and Content-Type
3. POST {GETPRONTO_BASE_URL}/upload/confirm (Authorization: ApiKey <secret>)
   JSON: {pendingUploadId}
   Response: {file: {id, secureUrl, rawUrl, ...}}
4. Unauthenticated HTTP reachability & image MIME verification on secureUrl/rawUrl
   before marking public_upload_status='public_ready'.

Security & Cost Protection:
- Never logs API keys, Authorization headers, or signed uploadUrl values.
- Never blindly repeats presign-confirm on uncertain upload/confirm timeouts.
- Preserves local persistent disk storage as fallback and development mode.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import httpx

from app.services.log_security import redact_sensitive_text, sanitize_exception_message

logger = logging.getLogger(__name__)

DEFAULT_GETPRONTO_BASE_URL = "https://api.getpronto.io/v1"
DEFAULT_GETPRONTO_FOLDER = "brandforge"
DEFAULT_GETPRONTO_TIMEOUT_SECONDS = 25.0
MAX_UPLOAD_BYTES = 12 * 1024 * 1024  # 12 MB
SUPPORTED_UPLOAD_MIME_TYPES = frozenset({"image/png", "image/jpeg", "image/webp"})


def _is_public_https_domain(url: Optional[str]) -> bool:
    from app.services.image_generator import is_public_https_url

    return is_public_https_url(url)


def get_media_storage_config() -> Dict[str, Any]:
    """Reads Get Pronto / local media storage configuration from environment variables."""
    provider_raw = os.getenv("MEDIA_STORAGE_PROVIDER", "local").strip().lower()
    api_key = os.getenv("GETPRONTO_API_KEY", "").strip()
    base_url = (
        os.getenv("GETPRONTO_BASE_URL", DEFAULT_GETPRONTO_BASE_URL).strip().rstrip("/")
        or DEFAULT_GETPRONTO_BASE_URL
    )
    folder = (
        os.getenv("GETPRONTO_FOLDER", DEFAULT_GETPRONTO_FOLDER).strip().strip("/")
        or DEFAULT_GETPRONTO_FOLDER
    )

    if provider_raw in ("getpronto", "get_pronto", "pronto"):
        requested_provider = "getpronto"
    elif provider_raw in ("local", ""):
        requested_provider = "local"
    else:
        requested_provider = provider_raw

    config_error: Optional[str] = None
    if requested_provider == "getpronto":
        if not api_key:
            config_error = "GETPRONTO_API_KEY is not configured in backend environment."
        elif not base_url.startswith("https://"):
            config_error = "GETPRONTO_BASE_URL must be an HTTPS URL (e.g. https://api.getpronto.io/v1)."
    elif requested_provider != "local":
        config_error = (
            f"Unsupported MEDIA_STORAGE_PROVIDER='{requested_provider}'. "
            "Use 'getpronto' or 'local'."
        )

    configured = requested_provider == "getpronto" and config_error is None
    return {
        "provider": requested_provider,
        "configured": configured,
        "api_key": api_key,
        "base_url": base_url,
        "folder": folder,
        "config_error": config_error,
    }


def get_media_storage_status() -> Dict[str, Any]:
    """Returns safe, secret-free storage status metadata for API & UI diagnostics."""
    cfg = get_media_storage_config()
    return {
        "storage_provider": cfg["provider"],
        "storage_configured": cfg["configured"],
        "storage_public_domain_configured": cfg["configured"],
        "storage_folder": cfg["folder"] if cfg["provider"] == "getpronto" else None,
        "configuration_error": cfg["config_error"],
        "free_plan_limits": {
            "storage_gb": 5,
            "monthly_bandwidth_gb": 10,
            "monthly_transformations": 2500,
        },
    }


@dataclass
class PublicUploadResult:
    ok: bool
    storage_provider: str
    storage_key: Optional[str] = None
    public_url: Optional[str] = None
    error_message: Optional[str] = None
    uncertain: bool = False


def _classify_getpronto_http_error(status_code: int, raw_body: str, stage: str) -> str:
    safe_body = redact_sensitive_text((raw_body or "").strip())[:240]
    low = safe_body.lower()
    if status_code in (401, 403):
        return (
            f"Get Pronto {stage} rejected credentials (HTTP {status_code}). "
            "Verify GETPRONTO_API_KEY and account permissions."
        )
    if status_code == 402 or "quota" in low or "limit exceeded" in low or "storage limit" in low:
        return (
            f"Get Pronto free-plan quota or bandwidth limit exceeded during {stage} (HTTP {status_code}). "
            "Local storage preserved; no automatic upgrade performed."
        )
    if status_code == 429 or "rate limit" in low:
        return (
            f"Get Pronto rate limit reached during {stage} (HTTP 429). "
            "Wait briefly and click Retry Upload."
        )
    if status_code == 413:
        return "Image file exceeds Get Pronto maximum allowed upload size."
    if status_code in (400, 415, 422):
        return f"Get Pronto rejected upload during {stage} (HTTP {status_code}): {safe_body or 'invalid request'}"
    return f"Get Pronto {stage} failed (HTTP {status_code}){f': {safe_body}' if safe_body else '.'}"


def _verify_public_url_unauthenticated(
    client: httpx.Client,
    public_url: str,
    timeout_seconds: float = 10.0,
) -> Tuple[bool, Optional[str]]:
    """
    Verifies without any Authorization header that the returned Get Pronto URL
    is genuinely reachable over public HTTPS and serves an image payload.
    """
    if not _is_public_https_domain(public_url):
        return (
            False,
            "Get Pronto returned a non-HTTPS or non-public URL, which Instagram and Facebook reject.",
        )
    try:
        resp = client.head(public_url, timeout=timeout_seconds, follow_redirects=True)
        if resp.status_code in (405, 501):
            resp = client.get(
                public_url,
                headers={"Range": "bytes=0-0"},
                timeout=timeout_seconds,
                follow_redirects=True,
            )
        final_url = str(resp.url)
        if not _is_public_https_domain(final_url):
            return (
                False,
                "Get Pronto public URL redirected to a non-public or non-HTTPS destination.",
            )
        if resp.status_code not in (200, 206):
            return (
                False,
                f"Get Pronto public URL returned HTTP {resp.status_code} on unauthenticated check.",
            )
        content_type = (resp.headers.get("content-type") or "").split(";")[0].strip().lower()
        if content_type and not content_type.startswith("image/"):
            return (
                False,
                f"Get Pronto public URL returned '{content_type}' instead of an image content type.",
            )
        return True, None
    except (httpx.TimeoutException, httpx.RequestError) as exc:
        return (
            False,
            f"Unauthenticated verification of Get Pronto public URL failed ({sanitize_exception_message(exc)}).",
        )


def upload_bytes_to_getpronto(
    *,
    filename: str,
    data: bytes,
    content_type: str,
    storage_key_hint: Optional[str] = None,
    client: Optional[httpx.Client] = None,
    timeout_seconds: float = DEFAULT_GETPRONTO_TIMEOUT_SECONDS,
) -> PublicUploadResult:
    """
    Executes the verified Get Pronto upload workflow:
      1. POST /upload/presign (Authorization: ApiKey <secret>)
      2. PUT uploadUrl with binary bytes & Content-Type
      3. POST /upload/confirm (Authorization: ApiKey <secret>)
      4. Unauthenticated GET/HEAD verification of file.secureUrl / file.rawUrl
    Never logs API keys, Authorization headers, or signed uploadUrl values.
    """
    cfg = get_media_storage_config()
    if not cfg["configured"]:
        return PublicUploadResult(
            ok=False,
            storage_provider="local",
            error_message=cfg["config_error"] or "Get Pronto media hosting is not configured.",
        )

    norm_mime = (content_type or "").lower().strip()
    if norm_mime == "image/jpg":
        norm_mime = "image/jpeg"
    if norm_mime not in SUPPORTED_UPLOAD_MIME_TYPES:
        return PublicUploadResult(
            ok=False,
            storage_provider="local",
            error_message=f"Unsupported image format '{content_type}'. Only PNG, JPEG, and WEBP are supported.",
        )

    if not data or len(data) > MAX_UPLOAD_BYTES:
        return PublicUploadResult(
            ok=False,
            storage_provider="local",
            error_message=f"Image size ({len(data)} bytes) is empty or exceeds the {MAX_UPLOAD_BYTES // (1024 * 1024)} MB limit.",
        )

    base_url = cfg["base_url"]
    auth_headers = {
        "Authorization": f"ApiKey {cfg['api_key']}",
        "Accept": "application/json",
    }

    def _run(c: httpx.Client) -> PublicUploadResult:
        # Step 1: POST /upload/presign
        presign_payload: Dict[str, Any] = {
            "filename": filename,
            "mimetype": norm_mime,
            "size": len(data),
            "folderName": cfg["folder"],
        }
        if storage_key_hint:
            presign_payload["customFilename"] = storage_key_hint.rsplit("/", 1)[-1]

        presign_data: Optional[Dict[str, Any]] = None
        last_err: Optional[str] = None
        for attempt in range(2):
            try:
                p_resp = c.post(
                    f"{base_url}/upload/presign",
                    json=presign_payload,
                    headers=auth_headers,
                    timeout=timeout_seconds,
                )
                if p_resp.is_success:
                    parsed = p_resp.json()
                    if isinstance(parsed, dict):
                        presign_data = (
                            parsed.get("data")
                            if isinstance(parsed.get("data"), dict) and "uploadUrl" in parsed["data"]
                            else parsed
                        )
                        break
                    last_err = "Get Pronto presign returned an invalid JSON payload."
                    break
                last_err = _classify_getpronto_http_error(p_resp.status_code, p_resp.text, "presign")
                if p_resp.status_code < 500 or attempt == 1:
                    return PublicUploadResult(ok=False, storage_provider="local", error_message=last_err)
            except (httpx.TimeoutException, httpx.RequestError) as exc:
                last_err = f"Get Pronto presign network error ({sanitize_exception_message(exc)})."
                if attempt == 1:
                    return PublicUploadResult(ok=False, storage_provider="local", error_message=last_err)

        if not presign_data:
            return PublicUploadResult(
                ok=False,
                storage_provider="local",
                error_message=last_err or "Get Pronto presign failed.",
            )

        upload_url = str(presign_data.get("uploadUrl") or "").strip()
        pending_upload_id = str(presign_data.get("pendingUploadId") or "").strip()

        if not upload_url or not pending_upload_id:
            return PublicUploadResult(
                ok=False,
                storage_provider="local",
                error_message="Get Pronto presign response was missing 'uploadUrl' or 'pendingUploadId'.",
            )

        # Step 2: PUT binary image bytes to uploadUrl (no Authorization header; never log upload_url)
        try:
            u_resp = c.put(
                upload_url,
                content=data,
                headers={"Content-Type": norm_mime},
                timeout=timeout_seconds,
            )
            if not u_resp.is_success:
                return PublicUploadResult(
                    ok=False,
                    storage_provider="local",
                    error_message=_classify_getpronto_http_error(u_resp.status_code, u_resp.text, "binary upload"),
                )
        except (httpx.TimeoutException, httpx.RequestError):
            return PublicUploadResult(
                ok=False,
                storage_provider="local",
                uncertain=True,
                error_message=(
                    "Get Pronto binary upload timed out or encountered a network error. "
                    "Local image preserved; retry safely."
                ),
            )

        # Step 3: POST /upload/confirm
        try:
            c_resp = c.post(
                f"{base_url}/upload/confirm",
                json={"pendingUploadId": pending_upload_id},
                headers=auth_headers,
                timeout=timeout_seconds,
            )
            if not c_resp.is_success:
                return PublicUploadResult(
                    ok=False,
                    storage_provider="local",
                    error_message=_classify_getpronto_http_error(c_resp.status_code, c_resp.text, "confirmation"),
                )
            confirm_raw = c_resp.json()
            if not isinstance(confirm_raw, dict):
                return PublicUploadResult(
                    ok=False,
                    storage_provider="local",
                    error_message="Get Pronto confirmation returned an invalid response payload.",
                )
        except (httpx.TimeoutException, httpx.RequestError) as exc:
            return PublicUploadResult(
                ok=False,
                storage_provider="local",
                uncertain=True,
                error_message=(
                    "Get Pronto upload confirmation timed out "
                    f"({sanitize_exception_message(exc)}). Local image preserved; verify before retrying."
                ),
            )

        confirm_body = (
            confirm_raw.get("data")
            if isinstance(confirm_raw.get("data"), dict) and "file" in confirm_raw["data"]
            else confirm_raw
        )
        file_obj = confirm_body.get("file") if isinstance(confirm_body.get("file"), dict) else {}
        secure_url = str(file_obj.get("secureUrl") or "").strip()
        raw_url = str(file_obj.get("rawUrl") or "").strip()
        public_url = secure_url or raw_url
        file_id = str(file_obj.get("id") or pending_upload_id).strip()
        storage_key = storage_key_hint or file_id

        if not public_url or not _is_public_https_domain(public_url):
            return PublicUploadResult(
                ok=False,
                storage_provider="local",
                error_message="Get Pronto confirmation did not return a valid public HTTPS secureUrl or rawUrl.",
            )

        # Step 4: Unauthenticated reachability & image MIME verification
        verified, verify_err = _verify_public_url_unauthenticated(c, public_url)
        if not verified:
            return PublicUploadResult(
                ok=False,
                storage_provider="local",
                storage_key=storage_key,
                error_message=verify_err or "Get Pronto public URL failed unauthenticated reachability verification.",
            )

        return PublicUploadResult(
            ok=True,
            storage_provider="getpronto",
            storage_key=storage_key,
            public_url=public_url,
        )

    if client is not None:
        return _run(client)

    with httpx.Client(timeout=timeout_seconds) as sync_client:
        return _run(sync_client)
