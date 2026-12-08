"""
BrandForge AI — LinkedIn Publishing Provider.

Implements text publishing via LinkedIn's versioned Posts API
(POST https://api.linkedin.com/rest/posts).
Note: Currently supports text-only commentary posts; attached media_urls are not uploaded.
"""

import logging
from datetime import datetime, timezone
from typing import Optional, Tuple
import httpx

from app.database.models import ScheduledPost, SocialAccount
from app.services.crypto import decrypt_token
from app.services.linkedin_oauth import get_linkedin_api_version, is_linkedin_manual_mode
from app.services.log_security import redact_sensitive_text, sanitize_exception_message
from app.services.publisher.base import BasePlatformPublisher, PublishResult

logger = logging.getLogger(__name__)

LINKEDIN_POSTS_URL = "https://api.linkedin.com/rest/posts"


def _extract_linkedin_api_error(resp: httpx.Response) -> str:
    err_msg = resp.text
    try:
        err_json = resp.json()
        if isinstance(err_json, dict):
            err_msg = err_json.get("message") or err_json.get("error_description") or err_msg
    except Exception:
        pass
    return redact_sensitive_text(str(err_msg or f"HTTP {resp.status_code}"))


class LinkedInPublisher(BasePlatformPublisher):
    """Publishing adapter for LinkedIn personal profiles and organization pages."""

    SUPPORTED_MEMBER_TYPES = {"member"}
    SUPPORTED_ORG_TYPES = {"organization", "page"}

    def can_publish(self, account: Optional[SocialAccount]) -> Tuple[bool, Optional[str]]:
        if is_linkedin_manual_mode():
            return False, (
                "LinkedIn is in Manual Publishing Mode. Automatic publishing requires an approved "
                "LinkedIn Developer App. Use Copy Post and Open LinkedIn to publish manually."
            )

        if not account or not account.is_active:
            return False, "LinkedIn account is not connected. Connect account in Integrations."

        if not getattr(account, "publishing_supported", True):
            return False, (
                "Automated publishing is not approved or enabled for this LinkedIn account. "
                "Use manual copy & post for your content."
            )

        if not account.access_token:
            return False, "LinkedIn access token is missing."

        if account.token_expires_at:
            expires_at = account.token_expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                return False, "LinkedIn access token has expired. Please re-authenticate."

        acc_type = (getattr(account, "account_type", None) or "").strip().lower()
        account_id = (account.account_id or "").strip()
        raw_scopes = getattr(account, "verified_scopes", None) or []
        scopes = {s.strip() for s in raw_scopes if isinstance(s, str) and s.strip()}

        if acc_type in self.SUPPORTED_MEMBER_TYPES:
            if account_id.startswith("urn:li:organization:"):
                return False, (
                    "LinkedIn account configuration mismatch: member account type cannot use an organization URN."
                )
            if "w_member_social" not in scopes:
                return False, (
                    "LinkedIn member account lacks verified 'w_member_social' permission. "
                    "Automated publishing requires approved member social publishing. Use manual copy & post."
                )
            return True, None

        if acc_type in self.SUPPORTED_ORG_TYPES:
            if account_id.startswith("urn:li:person:"):
                return False, (
                    "LinkedIn account configuration mismatch: organization account type cannot use a person URN."
                )
            if "w_organization_social" not in scopes:
                return False, (
                    "LinkedIn organization account lacks verified 'w_organization_social' permission. "
                    "Automated publishing requires approved organization publishing. Use manual copy & post."
                )
            return True, None

        return False, (
            f"Unsupported LinkedIn account type '{acc_type or 'unknown'}'. "
            "Supported types for automated publishing are 'member' and 'organization'/'page'. "
            "Use manual copy & post."
        )

    def format_text(self, post: ScheduledPost) -> str:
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

    async def publish(
        self,
        post: ScheduledPost,
        account: SocialAccount,
        client: Optional[httpx.AsyncClient] = None,
    ) -> PublishResult:
        can_pub, reason = self.can_publish(account)
        if not can_pub:
            return PublishResult(success=False, error_message=reason)

        try:
            raw_token = decrypt_token(account.access_token)
        except Exception as exc:
            logger.error("Failed to decrypt LinkedIn token: %s", sanitize_exception_message(exc))
            return PublishResult(success=False, error_message="Decryption error: invalid access token.")

        author_urn = account.account_id.strip()
        if not author_urn.startswith("urn:li:"):
            acc_type = (getattr(account, "account_type", None) or "").strip().lower()
            prefix = "organization" if acc_type in self.SUPPORTED_ORG_TYPES else "person"
            author_urn = f"urn:li:{prefix}:{author_urn}"

        full_text = self.format_text(post)
        if not full_text:
            return PublishResult(
                success=False,
                error_message="Cannot publish an empty LinkedIn post. Provide content before publishing.",
            )

        if getattr(post, "media_urls", None):
            logger.info(
                "LinkedIn post %s includes media_urls, but LinkedInPublisher supports text-only commentary posts; media files will not be uploaded.",
                post.id,
            )

        api_version = get_linkedin_api_version()
        payload = {
            "author": author_urn,
            "commentary": full_text,
            "visibility": "PUBLIC",
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }

        headers = {
            "Authorization": f"Bearer {raw_token}",
            "Content-Type": "application/json",
            "Linkedin-Version": api_version,
            "X-Restli-Protocol-Version": "2.0.0",
        }

        async def _execute(c: httpx.AsyncClient) -> PublishResult:
            try:
                resp = await c.post(LINKEDIN_POSTS_URL, json=payload, headers=headers, timeout=25.0)
                if not resp.is_success:
                    err_msg = _extract_linkedin_api_error(resp)
                    if resp.status_code == 401:
                        return PublishResult(
                            success=False,
                            error_message="LinkedIn API Error (HTTP 401): Access token expired or revoked. Please reconnect LinkedIn in Integrations.",
                        )
                    if resp.status_code == 403:
                        return PublishResult(
                            success=False,
                            error_message=(
                                "LinkedIn API Error (HTTP 403): Missing or unapproved 'w_member_social' publishing permission. "
                                f"{err_msg}"
                            ),
                        )
                    if resp.status_code == 426:
                        return PublishResult(
                            success=False,
                            error_message=(
                                f"LinkedIn API Error (HTTP 426): API version '{api_version}' is sunset or unsupported. "
                                "Update LINKEDIN_API_VERSION to an active YYYYMM version."
                            ),
                        )
                    if resp.status_code == 429:
                        return PublishResult(
                            success=False,
                            error_message="LinkedIn API rate limit exceeded (HTTP 429). Please retry later without sending duplicate requests.",
                        )
                    return PublishResult(
                        success=False,
                        error_message=f"LinkedIn API Error (HTTP {resp.status_code}): {err_msg}",
                    )

                post_id = str(resp.headers.get("x-restli-id") or "").strip()
                if not post_id:
                    try:
                        data = resp.json()
                        if isinstance(data, dict):
                            post_id = str(data.get("id") or "").strip()
                    except Exception:
                        pass

                if not post_id:
                    return PublishResult(
                        success=False,
                        error_message="LinkedIn API did not return a confirmed post ID in the x-restli-id header.",
                    )

                return PublishResult(
                    success=True,
                    platform_post_id=post_id,
                    platform_post_url=f"https://www.linkedin.com/feed/update/{post_id}",
                )

            except (httpx.TimeoutException, httpx.RequestError) as exc:
                safe_err = sanitize_exception_message(exc)
                logger.error("Uncertain LinkedIn API publish result: %s", safe_err)
                return PublishResult(
                    success=False,
                    error_message=(
                        "LinkedIn publish status is uncertain due to a network timeout or connection error "
                        f"({safe_err}). Check your LinkedIn profile before retrying to avoid duplicate posts."
                    ),
                )
            except Exception as exc:
                safe_err = sanitize_exception_message(exc)
                logger.error("Unexpected error communicating with LinkedIn API: %s", safe_err)
                return PublishResult(
                    success=False,
                    error_message=f"Network error communicating with LinkedIn API: {safe_err}",
                )

        if client is not None:
            return await _execute(client)

        async with httpx.AsyncClient() as async_client:
            return await _execute(async_client)

