"""
BrandForge AI — WhatsApp Approval Center API Routes.

Implements:
- Brand approval configuration & primary approver status (read-only safe).
- Local-dev-only mock simulation endpoints (explicitly blocked in production).
- Authenticated RBAC + brand-scoped approval configuration and request endpoints.
- Persistent DB-backed webhook deduplication and bounded payload size enforcement.
- Protected/disabled Meta WhatsApp Cloud API webhook with X-Hub-Signature-256 verification.
"""

from datetime import datetime, timezone
import os
import json
import re
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import (
    BrandApprovalSettings,
    BrandApprover,
    BrandStrategy,
    ScheduledPost,
    User,
    WhatsAppApprovalEvent,
    WhatsAppApprovalRequest,
    WhatsAppWebhookEvent,
)
from app.schemas.approval import (
    ApprovalActionResultResponse,
    ApprovalEventResponse,
    ApprovalRequestCreate,
    ApprovalRequestResponse,
    BrandApprovalOverviewResponse,
    BrandApprovalSettingsUpdate,
    MockApprovalActionRequest,
    MockTestNotificationRequest,
    PrimaryApproverPublicResponse,
    PrimaryApproverUpsertRequest,
)
from app.services.approval_tokens import mask_phone_e164, validate_e164_phone
from app.services.auth import get_current_user
from app.services.authorization import (
    filter_by_accessible_brands,
    is_owner,
    require_brand_admin,
    require_brand_read,
    require_owner,
    require_resource_brand_access,
)
from app.services.brand_approval import (
    ApprovalNotificationService,
    ApprovalPolicyError,
    BrandApprovalService,
)
from app.services.crypto import is_production
from app.services.whatsapp_provider import (
    get_whatsapp_config,
    meta_whatsapp_provider,
    mock_whatsapp_provider,
    verify_meta_webhook_challenge,
    verify_meta_webhook_signature,
)

router = APIRouter()


_ALLOWED_LOCAL_DEV_ENVIRONMENTS = frozenset(
    {"development", "dev", "local", "test", "testing"}
)


def _require_local_dev_mode() -> None:
    """
    Fail-closed gate for mock-only simulation routes (/approvals/whatsapp/mock/*).
    Permits mock simulation only when ENVIRONMENT is explicitly set to a recognized
    local/test environment; blocks missing, unknown, staging, and production values.
    """
    env = os.getenv("ENVIRONMENT", "").strip().lower()
    if env not in _ALLOWED_LOCAL_DEV_ENVIRONMENTS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Mock simulation endpoints are only available in explicitly configured "
                "local development/test environments."
            ),
        )


def _to_approver_public(approver: Optional[BrandApprover]) -> Optional[PrimaryApproverPublicResponse]:
    if approver is None:
        return None
    return PrimaryApproverPublicResponse(
        id=approver.id,
        brand_id=approver.brand_id,
        display_name=approver.display_name,
        phone_masked=mask_phone_e164(approver.phone_number_e164),
        phone_verified=approver.phone_verified,
        is_primary=approver.is_primary,
        active=approver.active,
        created_at=approver.created_at,
        updated_at=approver.updated_at,
    )


def _build_brand_overview(db: Session, brand: BrandStrategy) -> BrandApprovalOverviewResponse:
    cfg = get_whatsapp_config()
    settings = db.execute(
        select(BrandApprovalSettings).where(BrandApprovalSettings.brand_id == brand.id)
    ).scalar_one_or_none()
    approver = BrandApprovalService.get_active_primary_approver(db, brand.id)
    pending_count = (
        db.execute(
            select(func.count(WhatsAppApprovalRequest.id)).where(
                WhatsAppApprovalRequest.brand_id == brand.id,
                WhatsAppApprovalRequest.status == "pending",
            )
        ).scalar()
        or 0
    )
    last_req = (
        db.execute(
            select(WhatsAppApprovalRequest)
            .where(WhatsAppApprovalRequest.brand_id == brand.id)
            .order_by(WhatsAppApprovalRequest.created_at.desc())
            .limit(1)
        ).scalar_one_or_none()
    )
    return BrandApprovalOverviewResponse(
        brand_id=brand.id,
        brand_name=brand.brand_name,
        approval_channel=settings.approval_channel if settings else "whatsapp",
        approval_policy=settings.approval_policy if settings else "primary",
        enabled=settings.enabled if settings else False,
        mock_mode=cfg["mock_mode"],
        primary_approver=_to_approver_public(approver),
        pending_request_count=int(pending_count),
        last_notification_status=last_req.delivery_status if last_req else None,
    )


@router.get("/approvals/brands", response_model=List[BrandApprovalOverviewResponse])
def list_brand_approvals(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[BrandApprovalOverviewResponse]:
    stmt = filter_by_accessible_brands(
        select(BrandStrategy).order_by(BrandStrategy.created_at.asc()),
        BrandStrategy.id,
        db,
        current_user,
    )
    brands = list(db.execute(stmt).scalars().all())
    return [_build_brand_overview(db, b) for b in brands]


@router.get("/approvals/brands/{brand_id}/settings", response_model=BrandApprovalOverviewResponse)
def get_brand_approval_settings(
    brand_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BrandApprovalOverviewResponse:
    try:
        parsed_id = uuid.UUID(brand_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid brand_id format.")
    require_brand_read(db, current_user, parsed_id)
    try:
        brand = BrandApprovalService.get_brand_or_404(db, parsed_id)
    except ApprovalPolicyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return _build_brand_overview(db, brand)


@router.put("/approvals/brands/{brand_id}/settings", response_model=BrandApprovalOverviewResponse)
def update_brand_approval_settings(
    brand_id: str,
    payload: BrandApprovalSettingsUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BrandApprovalOverviewResponse:
    try:
        parsed_id = uuid.UUID(brand_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid brand_id format.")
    require_brand_admin(db, current_user, parsed_id)
    try:
        brand = BrandApprovalService.get_brand_or_404(db, parsed_id)
        BrandApprovalService.toggle_approval_enabled(db, brand_id=parsed_id, enabled=payload.enabled)
    except ApprovalPolicyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return _build_brand_overview(db, brand)


@router.put(
    "/approvals/brands/{brand_id}/primary-approver",
    response_model=BrandApprovalOverviewResponse,
)
def set_brand_primary_approver(
    brand_id: str,
    payload: PrimaryApproverUpsertRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BrandApprovalOverviewResponse:
    try:
        parsed_id = uuid.UUID(brand_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid brand_id format.")
    require_brand_admin(db, current_user, parsed_id)
    try:
        brand = BrandApprovalService.get_brand_or_404(db, parsed_id)
        BrandApprovalService.set_primary_approver(
            db,
            brand_id=parsed_id,
            display_name=payload.display_name,
            phone_number_e164=payload.phone_number_e164,
            phone_verified=payload.phone_verified,
            enabled=payload.enabled,
        )
    except ApprovalPolicyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return _build_brand_overview(db, brand)


@router.post(
    "/approvals/whatsapp/requests",
    response_model=ApprovalRequestResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_whatsapp_approval_request(
    payload: ApprovalRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApprovalRequestResponse:
    post = db.get(ScheduledPost, payload.post_id)
    if post is not None:
        require_resource_brand_access(db, current_user, post.strategy_id, ("admin", "brand_manager"))
    try:
        req, _raw_token, is_dup = ApprovalNotificationService.create_and_send_for_post(
            db,
            post_id=payload.post_id,
            idempotency_key=payload.idempotency_key,
            simulate_failure=payload.simulate_failure,
        )
    except ApprovalPolicyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return ApprovalRequestResponse(
        id=req.id,
        brand_id=req.brand_id,
        post_id=req.post_id,
        primary_approver_id=req.primary_approver_id,
        status=req.status,
        delivery_status=req.delivery_status,
        message_preview=req.message_preview,
        expires_at=req.expires_at,
        consumed_at=req.consumed_at,
        created_at=req.created_at,
        duplicate=is_dup,
    )


@router.get("/approvals/whatsapp/requests", response_model=List[ApprovalRequestResponse])
def list_whatsapp_approval_requests(
    brand_id: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ApprovalRequestResponse]:
    stmt = filter_by_accessible_brands(
        select(WhatsAppApprovalRequest).order_by(WhatsAppApprovalRequest.created_at.desc()),
        WhatsAppApprovalRequest.brand_id,
        db,
        current_user,
    )
    if brand_id:
        try:
            parsed_bid = uuid.UUID(brand_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid brand_id format.")
        require_brand_read(db, current_user, parsed_bid)
        stmt = stmt.where(WhatsAppApprovalRequest.brand_id == parsed_bid)
    if status_filter:
        stmt = stmt.where(WhatsAppApprovalRequest.status == status_filter.strip().lower())
    rows = list(db.execute(stmt.limit(limit)).scalars().all())
    return [
        ApprovalRequestResponse(
            id=r.id,
            brand_id=r.brand_id,
            post_id=r.post_id,
            primary_approver_id=r.primary_approver_id,
            status=r.status,
            delivery_status=r.delivery_status,
            message_preview=r.message_preview,
            expires_at=r.expires_at,
            consumed_at=r.consumed_at,
            created_at=r.created_at,
            duplicate=False,
        )
        for r in rows
    ]


@router.get("/approvals/whatsapp/events", response_model=List[ApprovalEventResponse])
def list_whatsapp_approval_events(
    brand_id: Optional[str] = Query(default=None),
    request_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ApprovalEventResponse]:
    stmt = filter_by_accessible_brands(
        select(WhatsAppApprovalEvent).order_by(WhatsAppApprovalEvent.event_timestamp.desc()),
        WhatsAppApprovalEvent.brand_id,
        db,
        current_user,
    )
    if brand_id:
        try:
            parsed_bid = uuid.UUID(brand_id)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid brand_id format.")
        require_brand_read(db, current_user, parsed_bid)
        stmt = stmt.where(WhatsAppApprovalEvent.brand_id == parsed_bid)
    if request_id:
        try:
            stmt = stmt.where(WhatsAppApprovalEvent.request_id == uuid.UUID(request_id))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid request_id format.")
    rows = list(db.execute(stmt.limit(limit)).scalars().all())
    return [
        ApprovalEventResponse(
            id=e.id,
            request_id=e.request_id,
            brand_id=e.brand_id,
            post_id=e.post_id,
            actor_approver_id=e.actor_approver_id,
            action=e.action,
            event_timestamp=e.event_timestamp,
            safe_metadata=e.safe_metadata or {},
        )
        for e in rows
    ]


@router.get("/approvals/whatsapp/mock/outbox")
def get_mock_whatsapp_outbox(
    limit: int = Query(default=20, ge=1, le=100),
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    _require_local_dev_mode()
    cfg = get_whatsapp_config()
    return {
        "mock_mode": cfg["mock_mode"],
        "provider": cfg["provider"],
        "messages": mock_whatsapp_provider.get_outbox(limit=limit),
    }


@router.post("/approvals/whatsapp/mock/test-notification")
def send_mock_test_notification(
    payload: MockTestNotificationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _require_local_dev_mode()
    require_brand_admin(db, current_user, payload.brand_id)
    try:
        brand = BrandApprovalService.get_brand_or_404(db, payload.brand_id)
    except ApprovalPolicyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    approver = BrandApprovalService.get_active_primary_approver(db, brand.id)
    if approver is None:
        raise HTTPException(status_code=400, detail="Brand has no active primary approver configured.")
    if not approver.phone_verified:
        raise HTTPException(status_code=400, detail="Primary approver phone number is not verified.")

    dummy_post = ScheduledPost(
        brand_name=brand.brand_name,
        platform="instagram",
        content="[MOCK PREVIEW] Sample BrandForge AI post awaiting primary approver review.",
        timezone="Asia/Kolkata",
    )
    from app.services.brand_approval import format_approval_message_preview

    preview = format_approval_message_preview(brand_name=brand.brand_name, post=dummy_post)
    delivery = mock_whatsapp_provider.send_approval_message(
        recipient_phone_e164=approver.phone_number_e164,
        recipient_name=approver.display_name,
        brand_name=brand.brand_name,
        request_id="mock-test-preview",
        message_preview=preview,
        simulate_failure=payload.simulate_failure,
    )
    return {
        "mock_mode": True,
        "delivery_success": delivery.success,
        "delivery_status": "sent" if delivery.success else "failed",
        "recipient_masked": mask_phone_e164(approver.phone_number_e164),
        "message_preview": preview,
        "error": delivery.error,
    }


@router.post("/approvals/whatsapp/mock/simulate", response_model=ApprovalActionResultResponse)
def simulate_mock_whatsapp_action(
    payload: MockApprovalActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ApprovalActionResultResponse:
    _require_local_dev_mode()
    cfg = get_whatsapp_config()
    if cfg["provider"] != "mock":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Mock simulation is disabled when WHATSAPP_PROVIDER is not 'mock'.",
        )
    try:
        req, post = BrandApprovalService.process_decision(
            db,
            raw_token=payload.token,
            sender_phone_e164=payload.sender_phone_e164,
            action=payload.action,
            reason=payload.reason,
            via="mock_simulation",
        )
    except ApprovalPolicyError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return ApprovalActionResultResponse(
        request_id=req.id,
        request_status=req.status,
        post_id=post.id,
        post_status=post.status,
        post_approval_status=post.approval_status,
        consumed_at=req.consumed_at,
    )


MAX_WEBHOOK_PAYLOAD_BYTES = 256 * 1024


async def _read_bounded_webhook_body(
    request: Request, max_bytes: int = MAX_WEBHOOK_PAYLOAD_BYTES
) -> bytes:
    """Read webhook request body up to max_bytes, raising HTTP 413 without parsing oversized payloads."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                raise HTTPException(
                    status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                    detail="Webhook payload exceeds 256 KB limit.",
                )
        except ValueError:
            pass

    chunks: List[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Webhook payload exceeds 256 KB limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _claim_webhook_wamid(db: Session, wamid: str) -> Optional[WhatsAppWebhookEvent]:
    """
    Transactionally claim a WhatsApp message ID (wamid) in whatsapp_webhook_events.
    Returns the newly inserted WhatsAppWebhookEvent if claimed, or None if duplicate.
    """
    if not wamid:
        return None
    event = WhatsAppWebhookEvent(
        wamid=wamid,
        provider="meta",
        status="processing",
    )
    try:
        with db.begin_nested():
            db.add(event)
            db.flush()
        db.commit()
        return event
    except IntegrityError:
        db.rollback()
        return None


def _finalize_webhook_wamid(
    db: Session,
    wamid: str,
    *,
    event_status: str,
    request_id: Optional[uuid.UUID] = None,
    error_message: Optional[str] = None,
) -> None:
    if not wamid:
        return
    event = db.scalar(
        select(WhatsAppWebhookEvent).where(WhatsAppWebhookEvent.wamid == wamid)
    )
    if event is None:
        return
    event.status = event_status
    event.request_id = request_id
    event.error_message = error_message
    event.processed_at = datetime.now(timezone.utc)
    db.add(event)
    db.commit()


def _parse_meta_action_from_message(msg: Dict[str, Any]) -> Optional[tuple[str, str, Optional[str]]]:
    """
    Extracts (action, raw_token, reason) from an incoming Meta Cloud API message object.
    Supports interactive button_reply ('<action>:<token>') and text commands ('APPROVE <token>').
    """
    msg_type = (msg.get("type") or "").strip().lower()
    if msg_type == "interactive":
        interactive = msg.get("interactive") or {}
        btn = interactive.get("button_reply") or interactive.get("list_reply") or {}
        reply_id = str(btn.get("id") or "").strip()
        if ":" in reply_id:
            act_part, tok_part = reply_id.split(":", 1)
            act_norm = act_part.strip().lower()
            if act_norm in ("approve", "reject", "request_changes") and len(tok_part.strip()) >= 10:
                return act_norm, tok_part.strip(), None
        return None

    if msg_type == "text":
        body = str((msg.get("text") or {}).get("body") or "").strip()
        m = re.match(r"^(approve|reject|request_changes|changes)\s+([A-Za-z0-9_\-]{10,256})(?:\s+(.+))?$", body, re.IGNORECASE)
        if m:
            raw_act = m.group(1).lower()
            act_norm = "request_changes" if raw_act == "changes" else raw_act
            tok = m.group(2).strip()
            reason = m.group(3).strip()[:500] if m.group(3) else None
            return act_norm, tok, reason
    return None


@router.get("/approvals/whatsapp/status")
def get_whatsapp_integration_status(
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Returns non-secret global WhatsApp Cloud API / mock status for Settings UI."""
    cfg = get_whatsapp_config()
    cfg["can_manage_global"] = is_owner(current_user)
    return cfg


@router.post("/approvals/whatsapp/test-connection")
def test_whatsapp_cloud_connection(
    current_user: User = Depends(require_owner),
) -> Dict[str, Any]:
    """Owner-only connectivity check against Meta Graph API (safe no-op in mock mode)."""
    return meta_whatsapp_provider.test_connection()


@router.get("/approvals/whatsapp/webhook")
def verify_whatsapp_meta_webhook(
    hub_mode: Optional[str] = Query(default=None, alias="hub.mode"),
    hub_verify_token: Optional[str] = Query(default=None, alias="hub.verify_token"),
    hub_challenge: Optional[str] = Query(default=None, alias="hub.challenge"),
) -> PlainTextResponse:
    """Meta WhatsApp Cloud API webhook verification endpoint (GET challenge)."""
    if not verify_meta_webhook_challenge(mode=hub_mode, verify_token=hub_verify_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Webhook verification failed: invalid mode or verify token.",
        )
    return PlainTextResponse(content=hub_challenge or "", status_code=status.HTTP_200_OK)


@router.post("/approvals/whatsapp/webhook")
async def whatsapp_meta_webhook(
    request: Request,
    x_hub_signature_256: Optional[str] = Header(default=None, alias="X-Hub-Signature-256"),
    db: Session = Depends(get_db),
) -> Any:
    cfg = get_whatsapp_config()
    if (cfg["provider"] != "meta" or not cfg["enabled"]) and not cfg.get("webhook_receive_only", False):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Meta WhatsApp Cloud API webhook is disabled in local/mock mode.",
        )

    raw_body = await _read_bounded_webhook_body(request)
    if not verify_meta_webhook_signature(raw_body, x_hub_signature_256):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing X-Hub-Signature-256.",
        )

    try:
        data = json.loads(raw_body.decode("utf-8"))
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid WhatsApp webhook JSON payload.")

    # Support direct structured decision payload (backward-compatible)
    if isinstance(data, dict) and "token" in data and "sender_phone_e164" in data and "action" in data:
        try:
            parsed = MockApprovalActionRequest.model_validate(data)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid WhatsApp webhook payload.")
        try:
            req, post = BrandApprovalService.process_decision(
                db,
                raw_token=parsed.token,
                sender_phone_e164=parsed.sender_phone_e164,
                action=parsed.action,
                reason=parsed.reason,
                via="meta_webhook",
            )
        except ApprovalPolicyError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.message)
        return ApprovalActionResultResponse(
            request_id=req.id,
            request_status=req.status,
            post_id=post.id,
            post_status=post.status,
            post_approval_status=post.approval_status,
            consumed_at=req.consumed_at,
        )

    # Official Meta WhatsApp Cloud API webhook envelope
    if not isinstance(data, dict) or data.get("object") != "whatsapp_business_account":
        return {"status": "ignored", "reason": "unsupported_object", "processed": []}

    processed_results: List[Dict[str, Any]] = []
    ignored_count = 0
    duplicate_count = 0

    for entry in data.get("entry") or []:
        if not isinstance(entry, dict):
            continue
        for change in entry.get("changes") or []:
            if not isinstance(change, dict):
                continue
            value = change.get("value") or {}
            if not isinstance(value, dict):
                continue
            messages = value.get("messages") or []
            if not messages:
                ignored_count += len(value.get("statuses") or []) or 1
                continue

            for msg in messages:
                if not isinstance(msg, dict):
                    ignored_count += 1
                    continue
                wamid = str(msg.get("id") or "").strip()
                if not wamid:
                    ignored_count += 1
                    continue
                claimed = _claim_webhook_wamid(db, wamid)
                if claimed is None:
                    duplicate_count += 1
                    continue

                raw_from = str(msg.get("from") or "").strip()
                try:
                    sender_e164 = validate_e164_phone("+" + raw_from.lstrip("+"))
                except ValueError:
                    _finalize_webhook_wamid(db, wamid, event_status="ignored", error_message="invalid_phone")
                    ignored_count += 1
                    continue

                parsed_cmd = _parse_meta_action_from_message(msg)
                if parsed_cmd is None:
                    _finalize_webhook_wamid(db, wamid, event_status="ignored", error_message="unsupported_message")
                    ignored_count += 1
                    continue

                action, raw_token, reason = parsed_cmd
                try:
                    req, post = BrandApprovalService.process_decision(
                        db,
                        raw_token=raw_token,
                        sender_phone_e164=sender_e164,
                        action=action,
                        reason=reason,
                        via="meta_webhook",
                    )
                    _finalize_webhook_wamid(
                        db,
                        wamid,
                        event_status="processed",
                        request_id=req.id,
                    )
                    processed_results.append(
                        {
                            "wamid": wamid,
                            "request_id": str(req.id),
                            "request_status": req.status,
                            "post_id": str(post.id),
                            "post_status": post.status,
                        }
                    )
                except ApprovalPolicyError as exc:
                    db.rollback()
                    _finalize_webhook_wamid(
                        db,
                        wamid,
                        event_status="rejected",
                        error_message=exc.message,
                    )
                    processed_results.append(
                        {
                            "wamid": wamid,
                            "status": "rejected",
                            "error": exc.message,
                        }
                    )

    return {
        "status": "ok",
        "processed": processed_results,
        "duplicates_skipped": duplicate_count,
        "ignored": ignored_count,
    }
