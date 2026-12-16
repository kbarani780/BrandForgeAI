"""
BrandForge AI — Instagram Publishing Provider.

Implements real Instagram Graph API Content Publishing via verified container lifecycle:
1. POST /{ig-user-id}/media (create media container with image_url & caption)
2. Poll GET /{creation_id}?fields=status_code until FINISHED
3. POST /{ig-user-id}/media_publish (publish finished container)
4. GET /{media_id}?fields=id,permalink (retrieve actual Instagram permalink)
"""

import asyncio
import logging
import os
import time
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Tuple
import httpx

from app.database.models import ScheduledPost, SocialAccount
from app.services.crypto import decrypt_token
from app.services.image_generator import (
    is_media_reachability_check_enabled,
    is_public_https_url,
    validate_platform_image_dimensions,
    verify_public_media_url,
)
from app.services.log_security import redact_sensitive_text, sanitize_exception_message
from app.services.publisher.base import BasePlatformPublisher, PublishResult

logger = logging.getLogger(__name__)

GRAPH_BASE = "https://graph.instagram.com/v21.0"
UNIFIED_GRAPH_BASE = "https://graph.facebook.com/v21.0"
DEFAULT_POLL_INTERVAL_SECONDS = 2.0
DEFAULT_POLL_TIMEOUT_SECONDS = 60.0


def _parse_positive_float(env_name: str, default: float, *, minimum: float = 0.0) -> float:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return default
    try:
        parsed = float(raw)
        if parsed < minimum:
            return default
        return parsed
    except ValueError:
        return default


def get_instagram_polling_config(
    poll_interval_seconds: Optional[float] = None,
    poll_timeout_seconds: Optional[float] = None,
) -> Tuple[float, float]:
    """Resolves bounded container status polling interval and timeout settings."""
    interval = (
        poll_interval_seconds
        if poll_interval_seconds is not None and poll_interval_seconds >= 0.0
        else _parse_positive_float(
            "INSTAGRAM_CONTAINER_POLL_INTERVAL_SECONDS",
            DEFAULT_POLL_INTERVAL_SECONDS,
            minimum=0.0,
        )
    )
    timeout = (
        poll_timeout_seconds
        if poll_timeout_seconds is not None and poll_timeout_seconds > 0.0
        else _parse_positive_float(
            "INSTAGRAM_CONTAINER_POLL_TIMEOUT_SECONDS",
            DEFAULT_POLL_TIMEOUT_SECONDS,
            minimum=0.01,
        )
    )
    return interval, timeout


def _extract_meta_error_message(resp: httpx.Response) -> str:
    err_msg = resp.text
    try:
        err_json = resp.json()
        if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
            err_msg = err_json["error"].get("message", err_msg)
    except Exception:
        pass
    return redact_sensitive_text(str(err_msg))


def resolve_instagram_graph_base(account: SocialAccount) -> str:
    """Selects graph.facebook.com for Unified Login accounts or graph.instagram.com otherwise."""
    meta = getattr(account, "metadata_json", None)
    if isinstance(meta, dict):
        api_host = meta.get("api_host")
        if isinstance(api_host, str) and api_host.strip():
            return api_host.strip().rstrip("/")
        if meta.get("auth_mode") == "unified_login":
            return UNIFIED_GRAPH_BASE
    scopes = getattr(account, "verified_scopes", None) or []
    if any(s in scopes for s in ("instagram_basic", "instagram_content_publish")) and not any(
        s.startswith("instagram_business_") for s in scopes
    ):
        return UNIFIED_GRAPH_BASE
    return GRAPH_BASE


class InstagramPublisher(BasePlatformPublisher):
    """Publishing adapter for Instagram Professional accounts."""

    def can_publish(self, account: Optional[SocialAccount]) -> Tuple[bool, Optional[str]]:
        if not account or not account.is_active:
            return False, "Instagram account is not connected. Connect account in Integrations."

        acc_type = (getattr(account, "account_type", None) or "").lower()
        pub_supported = getattr(account, "publishing_supported", None)
        if acc_type == "personal" or pub_supported is False:
            return False, (
                "Meta Graph API automated publishing is not supported for Instagram Personal accounts. "
                "An eligible Professional (Creator or Business) account is required. "
                "Use manual copy & post for personal accounts."
            )

        if not account.access_token:
            return False, "Instagram access token is missing."

        if account.token_expires_at:
            expires_at = account.token_expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                return False, "Instagram access token has expired. Please re-authenticate."

        return True, None

    def format_caption(self, post: ScheduledPost) -> str:
        parts = []
        if post.headline and post.headline.strip():
            parts.append(post.headline.strip())
        if post.content and post.content.strip():
            parts.append(post.content.strip())
        if post.call_to_action and post.call_to_action.strip():
            parts.append(post.call_to_action.strip())
        if post.hashtags and len(post.hashtags) > 0:
            formatted_tags = [
                tag if tag.startswith("#") else f"#{tag}"
                for tag in post.hashtags
                if tag.strip()
            ]
            if formatted_tags:
                parts.append(" ".join(formatted_tags))
        return "\n\n".join(parts)

    async def _wait_for_container_finished(
        self,
        client: httpx.AsyncClient,
        graph_base: str,
        creation_id: str,
        auth_headers: Dict[str, str],
        poll_interval: float,
        poll_timeout: float,
    ) -> Tuple[bool, Optional[str]]:
        """
        Polls GET /{creation_id}?fields=status_code until FINISHED, failing safely
        on ERROR, EXPIRED, unexpected status, HTTP failure, or timeout.
        """
        status_url = f"{graph_base}/{creation_id}"
        deadline = time.monotonic() + poll_timeout

        while True:
            s_resp = await client.get(
                status_url,
                params={"fields": "status_code"},
                headers=auth_headers,
                timeout=15.0,
            )
            if not s_resp.is_success:
                err_msg = _extract_meta_error_message(s_resp)
                return (
                    False,
                    f"Instagram Container Status Check Failed (HTTP {s_resp.status_code}): {err_msg}",
                )

            status_data = s_resp.json()
            if not isinstance(status_data, dict):
                return (
                    False,
                    "Instagram container status check returned an invalid response payload.",
                )

            status_code = str(status_data.get("status_code") or "").strip().upper()
            if status_code == "FINISHED":
                return True, None

            if status_code == "ERROR":
                detail = redact_sensitive_text(str(status_data.get("status") or "")).strip()
                suffix = f" ({detail})" if detail else ""
                return (
                    False,
                    f"Instagram media container processing failed with status ERROR{suffix}. Container was not published.",
                )

            if status_code == "EXPIRED":
                return (
                    False,
                    "Instagram media container expired before publishing (status: EXPIRED). Container was not published.",
                )

            if status_code == "PUBLISHED":
                return (
                    False,
                    "Instagram media container is already marked PUBLISHED. Refusing duplicate publish attempt.",
                )

            if status_code != "IN_PROGRESS":
                return (
                    False,
                    f"Unexpected Instagram media container status '{status_code or 'UNKNOWN'}'. Container was not published.",
                )

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return (
                    False,
                    f"Timed out after {poll_timeout:.2f}s waiting for Instagram media container processing (last status: IN_PROGRESS). Container was not published.",
                )

            await asyncio.sleep(min(poll_interval, remaining))

    async def _fetch_media_permalink(
        self,
        client: httpx.AsyncClient,
        graph_base: str,
        media_id: str,
        auth_headers: Dict[str, str],
    ) -> Optional[str]:
        """
        Best-effort lookup of the actual Instagram permalink via GET /{media_id}?fields=id,permalink.
        Never synthesizes a fake URL and never fails an already-published post.
        """
        media_url = f"{graph_base}/{media_id}"
        try:
            resp = await client.get(
                media_url,
                params={"fields": "id,permalink"},
                headers=auth_headers,
                timeout=15.0,
            )
            if not resp.is_success:
                logger.warning(
                    "Published Instagram media ID %s, but permalink lookup returned HTTP %d.",
                    media_id,
                    resp.status_code,
                )
                return None
            payload = resp.json()
            if isinstance(payload, dict):
                permalink = payload.get("permalink")
                if isinstance(permalink, str) and permalink.strip():
                    return permalink.strip()
            logger.warning(
                "Published Instagram media ID %s, but permalink field was absent from Graph API response.",
                media_id,
            )
            return None
        except Exception as exc:
            logger.warning(
                "Published Instagram media ID %s, but permalink lookup raised %s.",
                media_id,
                sanitize_exception_message(exc),
            )
            return None

    async def publish(
        self,
        post: ScheduledPost,
        account: SocialAccount,
        client: Optional[httpx.AsyncClient] = None,
        *,
        poll_interval_seconds: Optional[float] = None,
        poll_timeout_seconds: Optional[float] = None,
        verify_media_reachability: Optional[bool] = None,
    ) -> PublishResult:
        can_pub, reason = self.can_publish(account)
        if not can_pub:
            return PublishResult(success=False, error_message=reason)

        try:
            raw_token = decrypt_token(account.access_token)
        except Exception as exc:
            logger.error("Failed to decrypt Instagram token: %s", sanitize_exception_message(exc))
            return PublishResult(success=False, error_message="Decryption error: invalid access token.")

        # Validate Media Requirements (public non-localhost HTTPS URL + image format/dimensions when recorded)
        media_url = None
        if post.media_urls and len(post.media_urls) > 0:
            candidate = post.media_urls[0].strip()
            if is_public_https_url(candidate):
                media_url = candidate

        if not media_url:
            return PublishResult(
                success=False,
                error_message=(
                    "Instagram requires a publicly accessible HTTP/HTTPS image URL "
                    "(non-localhost, non-private public HTTPS required for Meta crawlers). "
                    "Configure R2 public media hosting, MEDIA_PUBLIC_BASE_URL, or attach a valid public HTTPS image URL."
                ),
            )

        should_probe = (
            verify_media_reachability
            if verify_media_reachability is not None
            else (client is None and is_media_reachability_check_enabled())
        )
        if should_probe:
            reachable, reach_err = await verify_public_media_url(media_url, client=client)
            if not reachable:
                return PublishResult(
                    success=False,
                    error_message=reach_err or "Attached Instagram media URL is not publicly accessible.",
                )

        img_meta = getattr(post, "image_metadata", None)
        if isinstance(img_meta, dict) and isinstance(img_meta.get("dimensions"), dict):
            dims = img_meta["dimensions"]
            if dims.get("validated") is True and dims.get("format"):
                dim_ok, dim_err = validate_platform_image_dimensions(
                    "instagram",
                    dims.get("width"),
                    dims.get("height"),
                    str(dims.get("format")),
                )
                if not dim_ok:
                    return PublishResult(success=False, error_message=dim_err or "Image dimensions are invalid for Instagram.")

        caption = self.format_caption(post)
        user_id = account.account_id
        graph_base = resolve_instagram_graph_base(account)
        auth_headers = {"Authorization": f"Bearer {raw_token}"}
        poll_interval, poll_timeout = get_instagram_polling_config(
            poll_interval_seconds=poll_interval_seconds,
            poll_timeout_seconds=poll_timeout_seconds,
        )

        async def _execute(c: httpx.AsyncClient) -> PublishResult:
            # Step 1: Create Container
            container_url = f"{graph_base}/{user_id}/media"
            container_payload = {
                "image_url": media_url,
                "caption": caption,
            }
            try:
                c_resp = await c.post(
                    container_url,
                    data=container_payload,
                    headers=auth_headers,
                    timeout=25.0,
                )
                if not c_resp.is_success:
                    err_msg = _extract_meta_error_message(c_resp)
                    return PublishResult(
                        success=False,
                        error_message=f"Instagram Container Creation Failed (HTTP {c_resp.status_code}): {err_msg}",
                    )

                container_data = c_resp.json()
                creation_id = container_data.get("id")
                if not creation_id:
                    return PublishResult(
                        success=False,
                        error_message="Instagram did not return a valid container creation ID.",
                    )

                # Step 2: Poll Container Processing Status until FINISHED
                ready, poll_error = await self._wait_for_container_finished(
                    c,
                    graph_base,
                    str(creation_id),
                    auth_headers,
                    poll_interval,
                    poll_timeout,
                )
                if not ready:
                    return PublishResult(
                        success=False,
                        error_message=poll_error or "Instagram media container did not finish processing.",
                    )

                # Step 3: Publish Container
                publish_url = f"{graph_base}/{user_id}/media_publish"
                publish_payload = {
                    "creation_id": str(creation_id),
                }
                try:
                    p_resp = await c.post(
                        publish_url,
                        data=publish_payload,
                        headers=auth_headers,
                        timeout=25.0,
                    )
                except (httpx.TimeoutException, httpx.RequestError) as exc:
                    safe_err = sanitize_exception_message(exc)
                    logger.error("Uncertain Instagram media_publish result: %s", safe_err)
                    return PublishResult(
                        success=False,
                        error_message=(
                            "Instagram publish status is uncertain due to a network timeout or connection error "
                            f"({safe_err}). Check your Instagram account before retrying to avoid duplicate posts."
                        ),
                    )
                if not p_resp.is_success:
                    err_msg = _extract_meta_error_message(p_resp)
                    return PublishResult(
                        success=False,
                        error_message=f"Instagram Media Publish Failed (HTTP {p_resp.status_code}): {err_msg}",
                    )

                publish_data = p_resp.json()
                media_id = publish_data.get("id")
                if not media_id:
                    return PublishResult(
                        success=False,
                        error_message="Instagram did not return a confirmed media ID.",
                    )

                # Step 4: Retrieve actual Instagram permalink without risking published state
                media_id_str = str(media_id)
                permalink = await self._fetch_media_permalink(
                    c,
                    graph_base,
                    media_id_str,
                    auth_headers,
                )

                return PublishResult(
                    success=True,
                    platform_post_id=media_id_str,
                    platform_post_url=permalink,
                )

            except Exception as exc:
                safe_err = sanitize_exception_message(exc)
                logger.error("Unexpected error communicating with Instagram API: %s", safe_err)
                return PublishResult(
                    success=False,
                    error_message=f"Network error communicating with Instagram API: {safe_err}",
                )

        if client is not None:
            return await _execute(client)

        async with httpx.AsyncClient() as async_client:
            return await _execute(async_client)

