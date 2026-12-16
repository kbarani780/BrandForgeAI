"""
BrandForge AI — Facebook Publishing Provider.

Implements publishing to Facebook Pages via Meta Graph API (POST /{page-id}/feed).
"""

import logging
from datetime import datetime, timezone
from typing import Optional, Tuple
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

FB_GRAPH_BASE = "https://graph.facebook.com/v21.0"


def _extract_facebook_error_message(resp: httpx.Response) -> str:
    err_msg = resp.text
    try:
        err_json = resp.json()
        if isinstance(err_json, dict) and isinstance(err_json.get("error"), dict):
            err_msg = err_json["error"].get("message", err_msg)
    except Exception:
        pass
    return redact_sensitive_text(str(err_msg))


class FacebookPublisher(BasePlatformPublisher):
    """Publishing adapter for Facebook Pages."""

    def can_publish(self, account: Optional[SocialAccount]) -> Tuple[bool, Optional[str]]:
        if not account or not account.is_active:
            return False, "Facebook account is not connected. Connect account in Integrations."

        acc_type = (getattr(account, "account_type", None) or "").lower()
        pub_supported = getattr(account, "publishing_supported", None)
        if acc_type == "personal" or pub_supported is False:
            return False, (
                "Meta Graph API does not support automated publishing to personal Facebook profiles. "
                "Only eligible Facebook Pages are supported. "
                "Use manual copy & post for personal profiles."
            )

        if not account.access_token:
            return False, "Facebook access token is missing."

        if account.token_expires_at:
            expires_at = account.token_expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                return False, "Facebook access token has expired. Please re-authenticate."

        meta = getattr(account, "metadata_json", None) or {}
        if isinstance(meta, dict):
            verification_status = str(meta.get("verification_status") or "").strip().lower()
            if verification_status in ("unverified", "failed"):
                return False, "Facebook Page connection is not verified. Re-verify your Page Access Token in Integrations."

        raw_scopes = getattr(account, "verified_scopes", None) or []
        scopes = {s.strip() for s in raw_scopes if isinstance(s, str) and s.strip()}
        if (isinstance(meta, dict) and meta.get("auth_mode") == "page_token") or scopes:
            if "pages_manage_posts" not in scopes:
                return False, (
                    "Facebook Page lacks verified 'pages_manage_posts' permission. "
                    "Re-verify your Page Access Token in Integrations."
                )

        return True, None

    def format_message(self, post: ScheduledPost) -> str:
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

    async def _fetch_post_permalink(
        self,
        client: httpx.AsyncClient,
        post_id: str,
        auth_headers: dict,
    ) -> Optional[str]:
        """Best-effort permalink lookup without risking an already-published post."""
        try:
            resp = await client.get(
                f"{FB_GRAPH_BASE}/{post_id}",
                params={"fields": "id,permalink_url"},
                headers=auth_headers,
                timeout=15.0,
            )
            if resp.is_success:
                payload = resp.json()
                if isinstance(payload, dict):
                    link = payload.get("permalink_url")
                    if isinstance(link, str) and link.strip():
                        return link.strip()
        except Exception as exc:
            logger.warning(
                "Published Facebook post %s, but permalink lookup failed: %s",
                post_id,
                sanitize_exception_message(exc),
            )
        return None

    async def publish(
        self,
        post: ScheduledPost,
        account: SocialAccount,
        client: Optional[httpx.AsyncClient] = None,
        *,
        verify_media_reachability: Optional[bool] = None,
    ) -> PublishResult:
        can_pub, reason = self.can_publish(account)
        if not can_pub:
            return PublishResult(success=False, error_message=reason)

        try:
            raw_token = decrypt_token(account.access_token)
        except Exception as exc:
            logger.error("Failed to decrypt Facebook token: %s", sanitize_exception_message(exc))
            return PublishResult(success=False, error_message="Decryption error: invalid access token.")

        page_id = account.account_id
        message = self.format_message(post)
        auth_headers = {"Authorization": f"Bearer {raw_token}"}

        url = f"{FB_GRAPH_BASE}/{page_id}/feed"
        data = {
            "message": message,
        }

        # If a media URL is attached, enforce public HTTPS URL & format/dimension compatibility
        if post.media_urls and len(post.media_urls) > 0:
            first_media = post.media_urls[0].strip()
            if first_media and not is_public_https_url(first_media):
                return PublishResult(
                    success=False,
                    error_message=(
                        "Attached Facebook media is local-only and not reachable over public HTTPS. "
                        "Configure MEDIA_PUBLIC_BASE_URL or attach a public HTTPS image URL."
                    ),
                )
            img_meta = getattr(post, "image_metadata", None)
            if isinstance(img_meta, dict) and isinstance(img_meta.get("dimensions"), dict):
                dims = img_meta["dimensions"]
                if dims.get("validated") is True and dims.get("format"):
                    dim_ok, dim_err = validate_platform_image_dimensions(
                        "facebook",
                        dims.get("width"),
                        dims.get("height"),
                        str(dims.get("format")),
                    )
                    if not dim_ok:
                        return PublishResult(success=False, error_message=dim_err or "Image dimensions are invalid for Facebook.")
            if first_media:
                should_probe = (
                    verify_media_reachability
                    if verify_media_reachability is not None
                    else (client is None and is_media_reachability_check_enabled())
                )
                if should_probe:
                    reachable, reach_err = await verify_public_media_url(first_media, client=client)
                    if not reachable:
                        return PublishResult(
                            success=False,
                            error_message=reach_err or "Attached Facebook media URL is not publicly accessible.",
                        )
                data["link"] = first_media

        async def _execute(c: httpx.AsyncClient) -> PublishResult:
            try:
                resp = await c.post(url, data=data, headers=auth_headers, timeout=25.0)
                if not resp.is_success:
                    err_msg = _extract_facebook_error_message(resp)
                    return PublishResult(
                        success=False,
                        error_message=f"Facebook API Error (HTTP {resp.status_code}): {err_msg}",
                    )

                data_res = resp.json()
                post_id = data_res.get("id") if isinstance(data_res, dict) else None
                if not post_id:
                    return PublishResult(
                        success=False,
                        error_message="Facebook API did not return a confirmed post ID.",
                    )

                post_id_str = str(post_id)
                permalink = await self._fetch_post_permalink(c, post_id_str, auth_headers)

                return PublishResult(
                    success=True,
                    platform_post_id=post_id_str,
                    platform_post_url=permalink or f"https://www.facebook.com/{post_id_str}",
                )

            except (httpx.TimeoutException, httpx.RequestError) as exc:
                safe_err = sanitize_exception_message(exc)
                logger.error("Uncertain Facebook API publish result: %s", safe_err)
                return PublishResult(
                    success=False,
                    error_message=(
                        "Facebook publish status is uncertain due to a network timeout or connection error "
                        f"({safe_err}). Check your Facebook Page before retrying to avoid duplicate posts."
                    ),
                )
            except Exception as exc:
                safe_err = sanitize_exception_message(exc)
                logger.error("Unexpected error communicating with Facebook API: %s", safe_err)
                return PublishResult(
                    success=False,
                    error_message=f"Network error communicating with Facebook API: {safe_err}",
                )

        if client is not None:
            return await _execute(client)

        async with httpx.AsyncClient() as async_client:
            return await _execute(async_client)

