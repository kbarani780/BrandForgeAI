"""
BrandForge AI — Social Publishing Manager.

Orchestrates multi-platform publishing adapters, validates connections,
enforces content lifecycle transitions, and prevents simulated publishing.
"""

import logging
from datetime import datetime, timezone
from typing import Dict, Optional
import httpx
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.database.models import ScheduledPost
from app.services.content_lifecycle import ContentStatus, transition_post
from app.services.linkedin_oauth import is_linkedin_manual_mode
from app.services.publisher.account_selector import resolve_publishing_account
from app.services.publisher.base import BasePlatformPublisher, PublishResult
from app.services.publisher.facebook import FacebookPublisher
from app.services.publisher.instagram import InstagramPublisher
from app.services.publisher.linkedin import LinkedInPublisher

logger = logging.getLogger(__name__)


class PublishingManager:
    """Central registry and dispatcher for social publishing providers."""

    def __init__(self) -> None:
        self._publishers: Dict[str, BasePlatformPublisher] = {
            "instagram": InstagramPublisher(),
            "linkedin": LinkedInPublisher(),
            "facebook": FacebookPublisher(),
        }

    def register_publisher(self, platform: str, publisher: BasePlatformPublisher) -> None:
        self._publishers[platform.lower().strip()] = publisher

    def get_publisher(self, platform: str) -> Optional[BasePlatformPublisher]:
        return self._publishers.get(platform.lower().strip())

    async def publish_post(
        self,
        post: ScheduledPost,
        db: Session,
        client: Optional[httpx.AsyncClient] = None,
    ) -> PublishResult:
        """
        Executes publication of a scheduled post through its dedicated provider:
        - Sets status to 'publishing'.
        - Validates active social account connection.
        - Invokes platform adapter.
        - Transitions to 'published' or 'failed' based strictly on verified API result.
        """
        if post.status == ContentStatus.PUBLISHED.value:
            return PublishResult(
                success=True,
                platform_post_id=post.platform_post_id,
                platform_post_url=post.platform_post_url,
                error_message="Post is already published.",
            )

        if (post.platform_post_id or "").strip():
            err_msg = (
                f"Refusing duplicate publish for post {post.id}: platform_post_id "
                f"'{post.platform_post_id}' is already recorded. Verify on platform instead of retrying."
            )
            logger.warning(err_msg)
            return PublishResult(
                success=False,
                platform_post_id=post.platform_post_id,
                platform_post_url=post.platform_post_url,
                error_message=err_msg,
            )

        # Enforce that only approved, scheduled, or previously failed posts can be dispatched
        publishable_statuses = {
            ContentStatus.SCHEDULED.value,
            ContentStatus.APPROVED.value,
            ContentStatus.FAILED.value,
        }
        if post.status not in publishable_statuses:
            err_msg = (
                f"Cannot publish content with status '{post.status}'. "
                "Post must be approved or scheduled before publishing."
            )
            logger.warning("Publishing halted for post %s: status is '%s'", post.id, post.status)
            return PublishResult(success=False, error_message=err_msg)

        approval_state = (getattr(post, "approval_status", "approved") or "").strip().lower()
        if approval_state != "approved":
            err_msg = (
                f"Cannot publish content with approval status '{post.approval_status}'. "
                "Post must be approved before publishing."
            )
            logger.warning("Publishing halted for post %s: approval_status is '%s'", post.id, post.approval_status)
            return PublishResult(success=False, error_message=err_msg)

        platform_key = (post.platform or "").lower().strip()
        if platform_key == "linkedin" and is_linkedin_manual_mode():
            err_msg = (
                "LinkedIn is in Manual Publishing Mode. Automatic LinkedIn publishing requires an approved "
                "LinkedIn Developer App. Use Copy Post and Open LinkedIn to publish manually."
            )
            logger.info("Automated publish skipped for LinkedIn post %s (manual mode active).", post.id)
            return PublishResult(success=False, error_message=err_msg)

        publisher = self.get_publisher(platform_key)
        if not publisher:
            err_msg = f"Unsupported platform '{post.platform}'. No publishing adapter registered."
            transition_post(post, ContentStatus.FAILED.value, error_message=err_msg)
            db.add(post)
            db.commit()
            return PublishResult(success=False, error_message=err_msg)

        # Acquire atomic database lock: transition from (scheduled/approved/failed) -> publishing
        # using an atomic SQL UPDATE query to eliminate race conditions between concurrent workers
        now = datetime.now(timezone.utc)
        lock_stmt = (
            update(ScheduledPost)
            .where(
                ScheduledPost.id == post.id,
                ScheduledPost.status.in_(list(publishable_statuses)),
                or_(ScheduledPost.platform_post_id.is_(None), ScheduledPost.platform_post_id == ""),
            )
            .values(
                status=ContentStatus.PUBLISHING.value,
                updated_at=now,
            )
        )
        lock_res = db.execute(lock_stmt)
        db.commit()

        if lock_res.rowcount == 0:
            db.refresh(post)
            err_msg = (
                f"Could not acquire publishing lock for post {post.id}. "
                f"Current status is '{post.status}' (already in flight or published)."
            )
            logger.warning(err_msg)
            return PublishResult(success=False, error_message=err_msg)

        db.refresh(post)

        # Deterministically resolve an eligible SocialAccount for this post
        resolution = resolve_publishing_account(post, db)
        account = resolution.account

        if not account:
            err_msg = resolution.error_message or (
                f"Platform account '{post.platform}' is not connected. "
                "Connect your account in Integrations before publishing."
            )
            transition_post(post, ContentStatus.FAILED.value, error_message=err_msg)
            db.add(post)
            db.commit()
            db.refresh(post)
            logger.warning("Publishing halted for post %s (%s): %s", post.id, post.platform, err_msg)
            return PublishResult(success=False, error_message=err_msg)

        if platform_key in ("instagram", "facebook"):
            img_meta = getattr(post, "image_metadata", None)
            if isinstance(img_meta, dict):
                img_state = str(img_meta.get("status") or "").strip().lower()
                img_job_state = str(img_meta.get("job_status") or "").strip().lower()
                if img_state in ("pending", "processing") or img_job_state in ("pending", "processing"):
                    err_msg = (
                        "Image generation is still in progress for this post. "
                        "Wait for the image to finish generating before publishing."
                    )
                    transition_post(post, ContentStatus.FAILED.value, error_message=err_msg)
                    db.add(post)
                    db.commit()
                    db.refresh(post)
                    return PublishResult(success=False, error_message=err_msg)
                if (img_state in ("failed", "error") or img_job_state in ("failed", "error")) and not post.media_urls:
                    err_msg = (
                        "Post image generation failed. Retry image generation or upload a valid image "
                        "before publishing."
                    )
                    transition_post(post, ContentStatus.FAILED.value, error_message=err_msg)
                    db.add(post)
                    db.commit()
                    db.refresh(post)
                    return PublishResult(success=False, error_message=err_msg)
                hosting_state = str(img_meta.get("public_upload_status") or "").strip().lower()
                if hosting_state == "uploading":
                    err_msg = (
                        "Image upload to public media hosting is still in progress. "
                        "Wait for the public HTTPS URL before publishing."
                    )
                    transition_post(post, ContentStatus.FAILED.value, error_message=err_msg)
                    db.add(post)
                    db.commit()
                    db.refresh(post)
                    return PublishResult(success=False, error_message=err_msg)
                if hosting_state == "failed" and not img_meta.get("public_https_url"):
                    host_err = str(img_meta.get("last_sync_error") or "Public media hosting failed.").strip()
                    err_msg = (
                        f"Public media hosting failed ({host_err}). "
                        "Retry public hosting upload or attach a valid public HTTPS image URL before publishing."
                    )
                    transition_post(post, ContentStatus.FAILED.value, error_message=err_msg)
                    db.add(post)
                    db.commit()
                    db.refresh(post)
                    return PublishResult(success=False, error_message=err_msg)

        # Execute publish via adapter
        try:
            result = await publisher.publish(post, account, client=client)
        except Exception as exc:
            logger.exception("Unexpected exception executing publish for post %s on %s: %s", post.id, post.platform, exc)
            result = PublishResult(
                success=False,
                error_message=f"Publishing execution error: {str(exc)}",
            )

        if result.success and result.platform_post_id:
            transition_post(
                post,
                ContentStatus.PUBLISHED.value,
                platform_post_id=result.platform_post_id,
                platform_post_url=result.platform_post_url,
            )
            post.publication_method = "automated"
            logger.info(
                "Post ID %s published successfully to %s. Media ID: %s",
                post.id,
                post.platform,
                result.platform_post_id,
            )
        else:
            transition_post(
                post,
                ContentStatus.FAILED.value,
                error_message=result.error_message or "Publishing failed with unknown platform error.",
            )
            logger.warning(
                "Post ID %s publishing failed on %s: %s",
                post.id,
                post.platform,
                result.error_message,
            )

        db.add(post)
        db.commit()
        db.refresh(post)
        return result


# Singleton manager instance
publishing_manager = PublishingManager()

