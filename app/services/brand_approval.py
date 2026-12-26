"""
BrandForge AI — Brand-Based WhatsApp Approval & Notification Services.

Implements the PRIMARY APPROVER policy:
- Each brand (BrandStrategy) has at most one active primary approver.
- Only that verified primary approver may approve, reject, or request changes.
- Approval requests bind a single post_id + brand_id + primary_approver_id + expiring token hash.
- Changing a brand's primary approver cancels all pending requests for that brand.
- Decisions transition posts via content_lifecycle.transition_post without auto-publishing.
"""

import hmac
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database.models import (
    BrandApprovalSettings,
    BrandApprover,
    BrandStrategy,
    ScheduledPost,
    WhatsAppApprovalEvent,
    WhatsAppApprovalRequest,
)
from app.services.approval_tokens import (
    ApprovalTokenService,
    mask_phone_e164,
    validate_e164_phone,
)
from app.services.content_lifecycle import (
    ApprovalStatus,
    ContentStatus,
    InvalidStateTransitionError,
    transition_post,
)
from app.services.whatsapp_provider import get_active_whatsapp_provider

logger = logging.getLogger(__name__)

ELIGIBLE_POST_STATUSES = {ContentStatus.DRAFT.value, ContentStatus.PENDING_APPROVAL.value}


class ApprovalPolicyError(Exception):
    """Domain error with explicit HTTP status code for safe API error mapping."""

    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def format_approval_message_preview(
    *,
    brand_name: str,
    post: ScheduledPost,
    tz_name: str = "Asia/Kolkata",
) -> str:
    """Formats a human-readable WhatsApp approval message preview without sensitive tokens."""
    if post.scheduled_time is not None:
        utc_dt = _utc_aware(post.scheduled_time)
        try:
            local_dt = utc_dt.astimezone(ZoneInfo(post.timezone or tz_name))
            tz_label = post.timezone or tz_name
        except Exception:
            local_dt = utc_dt.astimezone(ZoneInfo("Asia/Kolkata"))
            tz_label = "Asia/Kolkata"
        scheduled_str = f"{local_dt.strftime('%Y-%m-%d %H:%M')} ({tz_label})"
    else:
        scheduled_str = "Unscheduled Draft"

    caption = (post.content or "").strip()
    if len(caption) > 180:
        caption = caption[:177] + "..."

    return (
        "BrandForge AI — Post Approval Required\n\n"
        f"Brand: {brand_name}\n"
        f"Platform: {(post.platform or '').capitalize()}\n"
        f"Scheduled: {scheduled_str}\n\n"
        f"Post preview:\n{caption}\n\n"
        "Actions:\n"
        "1. Approve\n"
        "2. Reject\n"
        "3. Request Changes"
    )


class BrandApprovalService:
    """Manages per-brand primary approver settings, request validation, and decisions."""

    @staticmethod
    def get_brand_or_404(db: Session, brand_id: uuid.UUID) -> BrandStrategy:
        brand = db.get(BrandStrategy, brand_id)
        if not brand:
            raise ApprovalPolicyError("Brand strategy not found.", status_code=404)
        return brand

    @staticmethod
    def get_or_create_settings(
        db: Session,
        brand_id: uuid.UUID,
        *,
        commit: bool = True,
    ) -> BrandApprovalSettings:
        BrandApprovalService.get_brand_or_404(db, brand_id)
        stmt = select(BrandApprovalSettings).where(BrandApprovalSettings.brand_id == brand_id)
        settings = db.execute(stmt).scalar_one_or_none()
        if settings is None:
            settings = BrandApprovalSettings(
                brand_id=brand_id,
                approval_channel="whatsapp",
                approval_policy="primary",
                enabled=False,
            )
            try:
                with db.begin_nested():
                    db.add(settings)
                    db.flush()
            except IntegrityError:
                # Concurrent insert won the race; re-query the committed row
                settings = db.execute(stmt).scalar_one_or_none()
                if settings is None:
                    raise ApprovalPolicyError(
                        "Concurrent settings initialization conflict. Please retry.",
                        status_code=409,
                    )
            if commit:
                db.commit()
                db.refresh(settings)
        return settings

    @staticmethod
    def get_active_primary_approver(db: Session, brand_id: uuid.UUID) -> Optional[BrandApprover]:
        stmt = select(BrandApprover).where(
            BrandApprover.brand_id == brand_id,
            BrandApprover.is_primary == True,
            BrandApprover.active == True,
        )
        return db.execute(stmt).scalar_one_or_none()

    @staticmethod
    def set_primary_approver(
        db: Session,
        *,
        brand_id: uuid.UUID,
        display_name: str,
        phone_number_e164: str,
        phone_verified: bool = True,
        enabled: Optional[bool] = None,
    ) -> Tuple[BrandApprover, int]:
        """
        Designates a brand's single active primary approver, deactivating any previous
        primary approver and cancelling all outstanding pending requests for that brand.
        """
        # Lock the brand row (PostgreSQL) to serialize concurrent primary-approver updates
        brand = db.execute(
            select(BrandStrategy)
            .where(BrandStrategy.id == brand_id)
            .with_for_update()
        ).scalar_one_or_none()
        if not brand:
            raise ApprovalPolicyError("Brand strategy not found.", status_code=404)

        clean_name = (display_name or "").strip()
        if not clean_name:
            raise ApprovalPolicyError("Approver display_name is required.", status_code=422)
        try:
            clean_phone = validate_e164_phone(phone_number_e164)
        except ValueError as exc:
            raise ApprovalPolicyError(str(exc), status_code=422) from exc

        now = datetime.now(timezone.utc)
        settings = BrandApprovalService.get_or_create_settings(db, brand_id, commit=False)
        if enabled is not None:
            settings.enabled = enabled
            settings.updated_at = now
            db.add(settings)

        try:
            # Deactivate existing primary approvers for this brand
            db.execute(
                update(BrandApprover)
                .where(BrandApprover.brand_id == brand_id, BrandApprover.active == True)
                .values(active=False, is_primary=False, updated_at=now)
                .execution_options(synchronize_session=False)
            )

            new_approver = BrandApprover(
                brand_id=brand_id,
                display_name=clean_name,
                phone_number_e164=clean_phone,
                phone_verified=bool(phone_verified),
                is_primary=True,
                active=True,
            )
            db.add(new_approver)
            db.flush()

            # Invalidate all outstanding pending approval requests for this brand
            pending_reqs = list(
                db.execute(
                    select(WhatsAppApprovalRequest).where(
                        WhatsAppApprovalRequest.brand_id == brand_id,
                        WhatsAppApprovalRequest.status == "pending",
                    )
                )
                .scalars()
                .all()
            )
            cancelled_count = 0
            for req in pending_reqs:
                req.status = "cancelled"
                req.consumed_at = now
                req.updated_at = now
                db.add(req)
                db.add(
                    WhatsAppApprovalEvent(
                        request_id=req.id,
                        brand_id=brand_id,
                        post_id=req.post_id,
                        actor_approver_id=new_approver.id,
                        action="cancelled_approver_changed",
                        event_timestamp=now,
                        safe_metadata={"reason": "primary_approver_changed"},
                    )
                )
                cancelled_count += 1

            db.commit()
        except IntegrityError as exc:
            db.rollback()
            raise ApprovalPolicyError(
                "Concurrent primary approver update detected. Please retry.",
                status_code=409,
            ) from exc
        except Exception:
            db.rollback()
            raise

        db.refresh(new_approver)
        return new_approver, cancelled_count

    @staticmethod
    def toggle_approval_enabled(
        db: Session,
        *,
        brand_id: uuid.UUID,
        enabled: bool,
    ) -> BrandApprovalSettings:
        settings = BrandApprovalService.get_or_create_settings(db, brand_id, commit=False)
        settings.enabled = bool(enabled)
        settings.updated_at = datetime.now(timezone.utc)
        db.add(settings)
        db.commit()
        db.refresh(settings)
        return settings

    @staticmethod
    def process_decision(
        db: Session,
        *,
        raw_token: str,
        sender_phone_e164: str,
        action: str,
        reason: Optional[str] = None,
        now_utc: Optional[datetime] = None,
        via: str = "mock",
    ) -> Tuple[WhatsAppApprovalRequest, ScheduledPost]:
        """
        Validates and executes a one-time primary-approver decision (approve/reject/request_changes).
        Never trusts caller-supplied brand_id or approver_id; derives both from stored request
        and verified sender phone.
        """
        now = _utc_aware(now_utc or datetime.now(timezone.utc))
        clean_action = (action or "").strip().lower()
        if clean_action not in ("approve", "reject", "request_changes"):
            raise ApprovalPolicyError(
                "Invalid action. Must be 'approve', 'reject', or 'request_changes'.",
                status_code=422,
            )
        try:
            clean_sender = validate_e164_phone(sender_phone_e164)
        except ValueError as exc:
            raise ApprovalPolicyError(str(exc), status_code=422) from exc

        token_hash = ApprovalTokenService.hash_token(raw_token or "")
        req = db.execute(
            select(WhatsAppApprovalRequest).where(
                WhatsAppApprovalRequest.token_hash == token_hash
            )
        ).scalar_one_or_none()
        if req is None or not ApprovalTokenService.verify_token_hash(raw_token, req.token_hash):
            raise ApprovalPolicyError("Invalid approval token.", status_code=401)

        if req.status != "pending":
            raise ApprovalPolicyError(
                f"Approval request is already '{req.status}' and cannot be reused.",
                status_code=409,
            )

        if _utc_aware(req.expires_at) <= now:
            exp_res = db.execute(
                update(WhatsAppApprovalRequest)
                .where(
                    WhatsAppApprovalRequest.id == req.id,
                    WhatsAppApprovalRequest.status == "pending",
                )
                .values(status="expired", updated_at=now)
                .execution_options(synchronize_session=False)
            )
            if exp_res.rowcount == 1:
                db.add(
                    WhatsAppApprovalEvent(
                        request_id=req.id,
                        brand_id=req.brand_id,
                        post_id=req.post_id,
                        actor_approver_id=None,
                        action="expired",
                        event_timestamp=now,
                        safe_metadata={"via": via},
                    )
                )
                db.commit()
            else:
                db.rollback()
            raise ApprovalPolicyError("Approval request has expired.", status_code=409)

        # Resolve current active verified primary approver from the request's brand_id
        current_primary = BrandApprovalService.get_active_primary_approver(db, req.brand_id)
        if (
            current_primary is None
            or current_primary.id != req.primary_approver_id
            or not current_primary.active
            or not current_primary.phone_verified
        ):
            raise ApprovalPolicyError(
                "Unauthorized: brand has no matching active verified primary approver.",
                status_code=403,
            )

        if not hmac.compare_digest(current_primary.phone_number_e164, clean_sender):
            raise ApprovalPolicyError(
                "Unauthorized sender: only the brand's designated primary approver can act.",
                status_code=403,
            )

        post = db.execute(
            select(ScheduledPost)
            .where(ScheduledPost.id == req.post_id)
            .with_for_update()
        ).scalar_one_or_none()
        if post is None:
            raise ApprovalPolicyError("Associated post not found.", status_code=404)
        if post.strategy_id != req.brand_id:
            raise ApprovalPolicyError("Post brand mismatch.", status_code=409)
        if post.status not in ELIGIBLE_POST_STATUSES or post.approval_status != ApprovalStatus.PENDING.value:
            raise ApprovalPolicyError(
                f"Post is no longer eligible for approval (status='{post.status}', approval_status='{post.approval_status}').",
                status_code=409,
            )

        target_req_status = {
            "approve": "approved",
            "reject": "rejected",
            "request_changes": "changes_requested",
        }[clean_action]

        # Atomic one-time consumption lock to prevent concurrent duplicate decisions
        consume_res = db.execute(
            update(WhatsAppApprovalRequest)
            .where(
                WhatsAppApprovalRequest.id == req.id,
                WhatsAppApprovalRequest.status == "pending",
                WhatsAppApprovalRequest.consumed_at.is_(None),
            )
            .values(status=target_req_status, consumed_at=now, updated_at=now)
            .execution_options(synchronize_session=False)
        )
        if consume_res.rowcount == 0:
            db.rollback()
            raise ApprovalPolicyError(
                "Approval request was already consumed concurrently.",
                status_code=409,
            )

        try:
            suffix = " (WhatsApp Primary)"
            max_name_len = 100 - len(suffix)
            approver_label = f"{current_primary.display_name[:max_name_len]}{suffix}"
            if clean_action == "approve":
                target_post_status = (
                    ContentStatus.SCHEDULED.value
                    if post.scheduled_time is not None
                    else ContentStatus.APPROVED.value
                )
                transition_post(post, target_post_status, approved_by=approver_label)
            elif clean_action == "reject":
                rej_reason = (reason or "").strip() or "Rejected by brand primary approver via WhatsApp."
                transition_post(post, ContentStatus.REJECTED.value, rejection_reason=rej_reason)
            elif clean_action == "request_changes":
                transition_post(post, ContentStatus.DRAFT.value)
                post.approval_status = ApprovalStatus.PENDING.value
                post.rejection_reason = (reason or "").strip() or None

            db.add(post)
            db.add(
                WhatsAppApprovalEvent(
                    request_id=req.id,
                    brand_id=req.brand_id,
                    post_id=post.id,
                    actor_approver_id=current_primary.id,
                    action=target_req_status,
                    event_timestamp=now,
                    safe_metadata={
                        "via": via,
                        "approver_name": current_primary.display_name,
                        "approver_masked": mask_phone_e164(current_primary.phone_number_e164),
                        "post_status_after": post.status,
                        "note": (reason or "").strip()[:200] if reason else None,
                    },
                )
            )
            db.commit()
        except (InvalidStateTransitionError, ValueError) as exc:
            db.rollback()
            raise ApprovalPolicyError(str(exc), status_code=409) from exc
        except Exception:
            db.rollback()
            raise

        db.refresh(req)
        db.refresh(post)
        return req, post


class ApprovalNotificationService:
    """Creates expiring one-time approval requests and dispatches mock WhatsApp previews."""

    @staticmethod
    def create_and_send_for_post(
        db: Session,
        *,
        post_id: uuid.UUID,
        idempotency_key: Optional[str] = None,
        simulate_failure: bool = False,
        now_utc: Optional[datetime] = None,
    ) -> Tuple[WhatsAppApprovalRequest, Optional[str], bool]:
        """
        Creates an approval request for an eligible post and sends it via the configured
        WhatsApp provider (mock by default).
        Returns (request, raw_token_if_newly_created_else_None, is_duplicate).
        """
        now = _utc_aware(now_utc or datetime.now(timezone.utc))
        post = db.get(ScheduledPost, post_id)
        if post is None:
            raise ApprovalPolicyError("Post not found.", status_code=404)
        if post.strategy_id is None:
            raise ApprovalPolicyError(
                "Post is not linked to a brand (strategy_id is missing).",
                status_code=400,
            )

        brand = BrandApprovalService.get_brand_or_404(db, post.strategy_id)
        if post.status not in ELIGIBLE_POST_STATUSES or post.approval_status != ApprovalStatus.PENDING.value:
            raise ApprovalPolicyError(
                f"Post is not eligible for approval (status='{post.status}', approval_status='{post.approval_status}').",
                status_code=409,
            )

        settings = BrandApprovalService.get_or_create_settings(db, brand.id, commit=False)
        if not settings.enabled:
            raise ApprovalPolicyError(
                "WhatsApp approval is disabled for this brand.",
                status_code=400,
            )

        approver = BrandApprovalService.get_active_primary_approver(db, brand.id)
        if approver is None:
            raise ApprovalPolicyError(
                "Brand has no active primary approver configured.",
                status_code=400,
            )
        if not approver.phone_verified:
            raise ApprovalPolicyError(
                "Brand primary approver phone number is not verified.",
                status_code=400,
            )
        try:
            validate_e164_phone(approver.phone_number_e164)
        except ValueError as exc:
            raise ApprovalPolicyError(str(exc), status_code=422) from exc

        # Idempotency check by key or active non-expired pending request for same post+approver
        if idempotency_key:
            existing_by_key = db.execute(
                select(WhatsAppApprovalRequest).where(
                    WhatsAppApprovalRequest.idempotency_key == idempotency_key
                )
            ).scalar_one_or_none()
            if existing_by_key is not None:
                return existing_by_key, None, True

        existing_pending = db.execute(
            select(WhatsAppApprovalRequest).where(
                WhatsAppApprovalRequest.post_id == post.id,
                WhatsAppApprovalRequest.primary_approver_id == approver.id,
                WhatsAppApprovalRequest.status == "pending",
                WhatsAppApprovalRequest.expires_at > now,
            )
        ).scalar_one_or_none()
        if existing_pending is not None:
            return existing_pending, None, True

        raw_token = ApprovalTokenService.generate_raw_token()
        token_hash = ApprovalTokenService.hash_token(raw_token)
        expires_at = ApprovalTokenService.compute_expiry(now_utc=now)
        preview = format_approval_message_preview(brand_name=brand.brand_name, post=post)

        req = WhatsAppApprovalRequest(
            brand_id=brand.id,
            post_id=post.id,
            primary_approver_id=approver.id,
            status="pending",
            token_hash=token_hash,
            expires_at=expires_at,
            idempotency_key=idempotency_key,
            message_preview=preview,
            delivery_status="pending",
        )
        db.add(req)
        db.flush()

        db.add(
            WhatsAppApprovalEvent(
                request_id=req.id,
                brand_id=brand.id,
                post_id=post.id,
                actor_approver_id=approver.id,
                action="request_created",
                event_timestamp=now,
                safe_metadata={
                    "approver_masked": mask_phone_e164(approver.phone_number_e164),
                    "expires_at": expires_at.isoformat(),
                },
            )
        )

        provider = get_active_whatsapp_provider()
        delivery = provider.send_approval_message(
            recipient_phone_e164=approver.phone_number_e164,
            recipient_name=approver.display_name,
            brand_name=brand.brand_name,
            request_id=str(req.id),
            message_preview=preview,
            simulate_failure=simulate_failure,
            approval_token=raw_token,
        )

        req.delivery_status = "sent" if delivery.success else "failed"
        db.add(req)
        db.add(
            WhatsAppApprovalEvent(
                request_id=req.id,
                brand_id=brand.id,
                post_id=post.id,
                actor_approver_id=approver.id,
                action="notification_sent" if delivery.success else "notification_failed",
                event_timestamp=datetime.now(timezone.utc),
                safe_metadata={
                    "provider": delivery.provider,
                    "message_id": delivery.message_id,
                    "error": delivery.error,
                    "recipient_masked": mask_phone_e164(approver.phone_number_e164),
                },
            )
        )
        db.commit()
        db.refresh(req)
        return req, raw_token, False
