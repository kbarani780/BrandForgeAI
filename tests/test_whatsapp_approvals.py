"""
BrandForge AI — Isolated Automated Tests for Phase 5 Brand-Based WhatsApp Approval Center.

Covers all 28 required scenarios under the PRIMARY APPROVER policy:
- Primary approver resolution, verification, active status, and cross-brand isolation.
- Token generation, hashing, constant-time verification, expiry, replay, and rotation invalidation.
- State transitions (approve, reject, request_changes), preserving scheduled_time & publish_mode.
- MockWhatsAppProvider outbox + failure simulation, disabled MetaWhatsAppProvider, X-Hub-Signature-256.
- Production gate on mock simulation / config endpoints, and zero secret/raw-token leakage.
"""

import hashlib
import hmac
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import (
    BrandApprover,
    BrandStrategy,
    ScheduledPost,
    WhatsAppApprovalEvent,
    WhatsAppApprovalRequest,
)
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.approval_tokens import ApprovalTokenService, mask_phone_e164
from app.services.brand_approval import (
    ApprovalNotificationService,
    ApprovalPolicyError,
    BrandApprovalService,
)
from app.services.whatsapp_provider import (
    MetaWhatsAppProvider,
    mock_whatsapp_provider,
    validate_whatsapp_config,
    verify_meta_webhook_signature,
)

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    mock_whatsapp_provider.clear_outbox()
    monkeypatch.setenv("WHATSAPP_PROVIDER", "mock")
    monkeypatch.setenv("WHATSAPP_ENABLED", "false")
    monkeypatch.setenv("ENVIRONMENT", "development")

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = make_test_owner
    try:
        yield db
    finally:
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=engine)


def _create_brand(db, name: str) -> BrandStrategy:
    brand = BrandStrategy(
        brand_name=name,
        industry="SaaS",
        product_or_service="Platform",
        target_audience="Developers",
        geographic_market="Global",
        business_goals=["Growth"],
        competitors=[],
    )
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return brand


def _create_post(
    db,
    brand: BrandStrategy,
    *,
    status: str = "pending_approval",
    approval_status: str = "pending",
    publish_mode: str = "auto",
    scheduled_time: datetime | None = None,
) -> ScheduledPost:
    post = ScheduledPost(
        strategy_id=brand.id,
        brand_name=brand.brand_name,
        platform="instagram",
        content=f"Test post for {brand.brand_name}",
        status=status,
        approval_status=approval_status,
        publish_mode=publish_mode,
        scheduled_time=scheduled_time,
        timezone="Asia/Kolkata",
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


class TestWhatsAppPrimaryApproverPolicy:
    def test_1_brand_with_no_primary_approver_rejected(self, isolated_db):
        b = _create_brand(isolated_db, "NoApproverBrand")
        BrandApprovalService.toggle_approval_enabled(isolated_db, brand_id=b.id, enabled=True)
        post = _create_post(isolated_db, b)
        with pytest.raises(ApprovalPolicyError, match="no active primary approver"):
            ApprovalNotificationService.create_and_send_for_post(isolated_db, post_id=post.id)

    def test_2_brand_with_one_active_primary_approver_succeeds(self, isolated_db):
        b = _create_brand(isolated_db, "CareerLaunch")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919876543210",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        req, raw_token, is_dup = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )
        assert is_dup is False
        assert raw_token is not None
        assert req.status == "pending"
        assert req.delivery_status == "sent"
        assert req.token_hash != raw_token

    def test_3_invalid_or_unverified_phone_rejected(self, isolated_db):
        b = _create_brand(isolated_db, "PhoneCheckBrand")
        with pytest.raises(ApprovalPolicyError, match="E.164"):
            BrandApprovalService.set_primary_approver(
                isolated_db,
                brand_id=b.id,
                display_name="Bad Phone",
                phone_number_e164="9876543210",
                phone_verified=True,
                enabled=True,
            )

        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Unverified",
            phone_number_e164="+919876543210",
            phone_verified=False,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        with pytest.raises(ApprovalPolicyError, match="not verified"):
            ApprovalNotificationService.create_and_send_for_post(isolated_db, post_id=post.id)

    def test_4_inactive_primary_approver_rejected(self, isolated_db):
        b = _create_brand(isolated_db, "InactiveBrand")
        approver, _ = BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Deactivated",
            phone_number_e164="+919876543211",
            phone_verified=True,
            enabled=True,
        )
        approver.active = False
        isolated_db.add(approver)
        isolated_db.commit()

        post = _create_post(isolated_db, b)
        with pytest.raises(ApprovalPolicyError, match="no active primary approver"):
            ApprovalNotificationService.create_and_send_for_post(isolated_db, post_id=post.id)

    def test_5_and_6_two_brands_cross_brand_isolation(self, isolated_db):
        brand_a = _create_brand(isolated_db, "BrandA")
        brand_b = _create_brand(isolated_db, "BrandB")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=brand_a.id,
            display_name="Approver A",
            phone_number_e164="+919800000001",
            phone_verified=True,
            enabled=True,
        )
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=brand_b.id,
            display_name="Approver B",
            phone_number_e164="+919800000002",
            phone_verified=True,
            enabled=True,
        )
        post_b = _create_post(isolated_db, brand_b)
        _, token_b, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post_b.id
        )

        # Approver A tries to approve Brand B's post -> 403
        with pytest.raises(ApprovalPolicyError) as exc:
            BrandApprovalService.process_decision(
                isolated_db,
                raw_token=token_b,
                sender_phone_e164="+919800000001",
                action="approve",
            )
        assert exc.value.status_code == 403

    def test_7_20_21_22_valid_approval_preserves_schedule_and_publish_mode_no_publish(self, isolated_db):
        b = _create_brand(isolated_db, "SchedulePreserveBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919811111111",
            phone_verified=True,
            enabled=True,
        )
        sched = datetime(2026, 12, 20, 10, 30, 0, tzinfo=timezone.utc)
        post = _create_post(isolated_db, b, publish_mode="auto", scheduled_time=sched)
        _, token, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )

        with patch("app.services.publisher.manager.publishing_manager.publish_post") as mock_pub:
            req, updated_post = BrandApprovalService.process_decision(
                isolated_db,
                raw_token=token,
                sender_phone_e164="+919811111111",
                action="approve",
            )
            mock_pub.assert_not_called()

        assert req.status == "approved"
        assert updated_post.approval_status == "approved"
        assert updated_post.status == "scheduled"
        assert updated_post.publish_mode == "auto"
        assert updated_post.scheduled_time.replace(tzinfo=timezone.utc) == sched
        assert updated_post.published_at is None

    def test_8_valid_rejection(self, isolated_db):
        b = _create_brand(isolated_db, "RejectBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919822222222",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        _, token, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )
        req, updated_post = BrandApprovalService.process_decision(
            isolated_db,
            raw_token=token,
            sender_phone_e164="+919822222222",
            action="reject",
            reason="Off-brand tone",
        )
        assert req.status == "rejected"
        assert updated_post.status == "rejected"
        assert updated_post.approval_status == "rejected"
        assert updated_post.rejection_reason == "Off-brand tone"

    def test_9_request_changes_returns_to_draft_unapproved(self, isolated_db):
        b = _create_brand(isolated_db, "ChangesBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919833333333",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        _, token, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )
        req, updated_post = BrandApprovalService.process_decision(
            isolated_db,
            raw_token=token,
            sender_phone_e164="+919833333333",
            action="request_changes",
            reason="Shorten caption",
        )
        assert req.status == "changes_requested"
        assert updated_post.status == "draft"
        assert updated_post.approval_status == "pending"
        assert updated_post.published_at is None

    def test_10_11_12_expired_reused_and_invalid_tokens(self, isolated_db):
        b = _create_brand(isolated_db, "TokenBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919844444444",
            phone_verified=True,
            enabled=True,
        )
        post1 = _create_post(isolated_db, b)
        t0 = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        _, token1, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post1.id, now_utc=t0
        )

        # Invalid token -> 401
        with pytest.raises(ApprovalPolicyError) as bad_exc:
            BrandApprovalService.process_decision(
                isolated_db,
                raw_token="invalid_token_xyz_123456",
                sender_phone_e164="+919844444444",
                action="approve",
                now_utc=t0 + timedelta(minutes=5),
            )
        assert bad_exc.value.status_code == 401

        # Expired token -> 409
        with pytest.raises(ApprovalPolicyError) as exp_exc:
            BrandApprovalService.process_decision(
                isolated_db,
                raw_token=token1,
                sender_phone_e164="+919844444444",
                action="approve",
                now_utc=t0 + timedelta(minutes=61),
            )
        assert exp_exc.value.status_code == 409

        # Reused token -> 409
        post2 = _create_post(isolated_db, b)
        _, token2, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post2.id, now_utc=t0
        )
        BrandApprovalService.process_decision(
            isolated_db,
            raw_token=token2,
            sender_phone_e164="+919844444444",
            action="approve",
            now_utc=t0 + timedelta(minutes=5),
        )
        with pytest.raises(ApprovalPolicyError) as reuse_exc:
            BrandApprovalService.process_decision(
                isolated_db,
                raw_token=token2,
                sender_phone_e164="+919844444444",
                action="approve",
                now_utc=t0 + timedelta(minutes=6),
            )
        assert reuse_exc.value.status_code == 409

    def test_13_token_invalidated_when_primary_approver_changes(self, isolated_db):
        b = _create_brand(isolated_db, "RotateBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Old Approver",
            phone_number_e164="+919855555551",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        req, old_token, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )

        # Change primary approver
        _, cancelled = BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="New Approver",
            phone_number_e164="+919855555552",
            phone_verified=True,
            enabled=True,
        )
        assert cancelled == 1
        isolated_db.refresh(req)
        assert req.status == "cancelled"

        with pytest.raises(ApprovalPolicyError) as exc:
            BrandApprovalService.process_decision(
                isolated_db,
                raw_token=old_token,
                sender_phone_e164="+919855555551",
                action="approve",
            )
        assert exc.value.status_code == 409

    def test_14_duplicate_notification_prevention(self, isolated_db):
        b = _create_brand(isolated_db, "DedupBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919866666666",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        req1, tok1, dup1 = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )
        req2, tok2, dup2 = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )
        assert dup1 is False and tok1 is not None
        assert dup2 is True and tok2 is None
        assert req1.id == req2.id
        assert len(mock_whatsapp_provider.get_outbox()) == 1

    def test_15_16_concurrent_approval_and_duplicate_webhook_delivery(self, isolated_db):
        b = _create_brand(isolated_db, "RaceBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919877777777",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        _, token, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )

        # First delivery succeeds
        r1 = client.post(
            "/api/v1/approvals/whatsapp/mock/simulate",
            json={"token": token, "sender_phone_e164": "+919877777777", "action": "approve"},
        )
        assert r1.status_code == 200
        # Duplicate delivery is rejected with 409
        r2 = client.post(
            "/api/v1/approvals/whatsapp/mock/simulate",
            json={"token": token, "sender_phone_e164": "+919877777777", "action": "approve"},
        )
        assert r2.status_code == 409

    def test_17_18_19_ineligible_posts_rejected(self, isolated_db):
        b = _create_brand(isolated_db, "IneligibleBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919888888888",
            phone_verified=True,
            enabled=True,
        )
        for st, app_st in [
            ("approved", "approved"),
            ("rejected", "rejected"),
            ("published", "approved"),
        ]:
            post = _create_post(isolated_db, b, status=st, approval_status=app_st)
            with pytest.raises(ApprovalPolicyError) as exc:
                ApprovalNotificationService.create_and_send_for_post(isolated_db, post_id=post.id)
            assert exc.value.status_code == 409

    def test_23_24_25_mock_success_failure_and_meta_disabled(self, isolated_db):
        b = _create_brand(isolated_db, "ProviderBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919899999999",
            phone_verified=True,
            enabled=True,
        )
        p1 = _create_post(isolated_db, b)
        req1, _, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=p1.id, simulate_failure=False
        )
        assert req1.delivery_status == "sent"

        p2 = _create_post(isolated_db, b)
        req2, _, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=p2.id, simulate_failure=True
        )
        assert req2.delivery_status == "failed"

        meta_res = MetaWhatsAppProvider().send_approval_message(recipient_phone_e164="+919899999999")
        assert meta_res.success is False
        assert "disabled" in (meta_res.error or "").lower()

    def test_26_webhook_signature_verification_and_disabled_gate(self, isolated_db, monkeypatch):
        payload = json.dumps(
            {"token": "abc1234567890", "sender_phone_e164": "+919899999999", "action": "approve"}
        ).encode("utf-8")
        secret = "test_meta_webhook_secret"
        good_sig = "sha256=" + hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

        assert verify_meta_webhook_signature(payload, good_sig, app_secret=secret) is True
        assert verify_meta_webhook_signature(payload, "sha256=deadbeef", app_secret=secret) is False

        # In default mock mode, webhook returns 503
        res_disabled = client.post("/api/v1/approvals/whatsapp/webhook", content=payload)
        assert res_disabled.status_code == 503

        # When meta enabled, invalid signature returns 401
        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_META_APP_SECRET", secret)
        res_bad_sig = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=payload,
            headers={"X-Hub-Signature-256": "sha256=invalid"},
        )
        assert res_bad_sig.status_code == 401

    def test_27_28_production_gate_and_no_token_or_phone_leaks(self, isolated_db, monkeypatch):
        b = _create_brand(isolated_db, "SecretSafeBrand")
        phone = "+919812345678"
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164=phone,
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        req, raw_token, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )

        # Check API responses never leak raw_token, token_hash, or full phone number
        brands_res = client.get("/api/v1/approvals/brands").text
        reqs_res = client.get("/api/v1/approvals/whatsapp/requests").text
        events_res = client.get("/api/v1/approvals/whatsapp/events").text
        outbox_res = client.get("/api/v1/approvals/whatsapp/mock/outbox").text

        for body in (brands_res, reqs_res, events_res, outbox_res):
            assert raw_token not in body
            assert req.token_hash not in body
            assert phone not in body
        assert mask_phone_e164(phone) in brands_res

        # Production gate blocks mock simulation, while authenticated RBAC config mutations remain allowed
        monkeypatch.setenv("ENVIRONMENT", "production")
        sim_res = client.post(
            "/api/v1/approvals/whatsapp/mock/simulate",
            json={"token": raw_token, "sender_phone_e164": phone, "action": "approve"},
        )
        assert sim_res.status_code == 403
        cfg_res = client.put(
            f"/api/v1/approvals/brands/{b.id}/settings",
            json={"enabled": False},
        )
        assert cfg_res.status_code == 200
        assert cfg_res.json()["enabled"] is False


class TestPhase5BHardening:
    def test_fail_closed_environment_gate_blocks_missing_staging_unknown_prod(
        self, isolated_db, monkeypatch
    ):
        b = _create_brand(isolated_db, "GateBrand")
        post = _create_post(isolated_db, b)

        for env_val in ("", "staging", "unknown", "prod", "production", "LIVE"):
            monkeypatch.setenv("ENVIRONMENT", env_val)
            assert client.get("/api/v1/approvals/whatsapp/mock/outbox").status_code == 403
            assert (
                client.post(
                    "/api/v1/approvals/whatsapp/mock/test-notification",
                    json={"brand_id": str(b.id)},
                ).status_code
                == 403
            )
            assert (
                client.post(
                    "/api/v1/approvals/whatsapp/mock/simulate",
                    json={
                        "token": "dummy_token_1234567890",
                        "sender_phone_e164": "+919812345678",
                        "action": "approve",
                    },
                ).status_code
                == 403
            )

        # Authenticated Owner/Brand Admin can manage legitimate operations in production
        monkeypatch.setenv("ENVIRONMENT", "production")
        assert (
            client.put(
                f"/api/v1/approvals/brands/{b.id}/settings",
                json={"enabled": True},
            ).status_code
            == 200
        )
        assert (
            client.put(
                f"/api/v1/approvals/brands/{b.id}/primary-approver",
                json={
                    "display_name": "Priya",
                    "phone_number_e164": "+919812345678",
                    "phone_verified": True,
                },
            ).status_code
            == 200
        )
        assert (
            client.post(
                "/api/v1/approvals/whatsapp/requests",
                json={"post_id": str(post.id)},
            ).status_code
            == 201
        )

        # Explicitly recognized local/test environments permit configuration and mock routes
        for allowed_env in ("development", "local", "test"):
            monkeypatch.setenv("ENVIRONMENT", allowed_env)
            res = client.put(
                f"/api/v1/approvals/brands/{b.id}/settings",
                json={"enabled": True},
            )
            assert res.status_code == 200
            assert client.get("/api/v1/approvals/whatsapp/mock/outbox").status_code == 200

    def test_startup_whatsapp_config_validation(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_PROVIDER", "invalid_provider")
        with pytest.raises(RuntimeError, match="Unsupported WHATSAPP_PROVIDER"):
            validate_whatsapp_config()

        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_META_APP_SECRET", "")
        with pytest.raises(RuntimeError, match="WHATSAPP_META_APP_SECRET"):
            validate_whatsapp_config()

        monkeypatch.setenv("WHATSAPP_PROVIDER", "mock")
        monkeypatch.setenv("WHATSAPP_ENABLED", "false")
        monkeypatch.setenv("WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES", "0")
        with pytest.raises(ValueError, match="positive integer"):
            validate_whatsapp_config()

        monkeypatch.setenv("WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES", "60")
        validate_whatsapp_config()

    def test_missing_or_invalid_strategy_id_and_brand_mismatch(self, isolated_db):
        b1 = _create_brand(isolated_db, "BrandOne")
        b2 = _create_brand(isolated_db, "BrandTwo")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b1.id,
            display_name="Approver One",
            phone_number_e164="+919811100001",
            phone_verified=True,
            enabled=True,
        )

        # Post with missing strategy_id -> 400
        orphan_post = ScheduledPost(
            strategy_id=None,
            brand_name="OrphanBrand",
            platform="instagram",
            content="Orphan post",
            status="pending_approval",
            approval_status="pending",
            publish_mode="manual",
            timezone="Asia/Kolkata",
        )
        isolated_db.add(orphan_post)
        isolated_db.commit()
        isolated_db.refresh(orphan_post)

        with pytest.raises(ApprovalPolicyError) as exc:
            ApprovalNotificationService.create_and_send_for_post(
                isolated_db, post_id=orphan_post.id
            )
        assert exc.value.status_code == 400

        # Post brand mismatch during decision -> 409
        p1 = _create_post(isolated_db, b1)
        _, tok1, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=p1.id
        )
        p1.strategy_id = b2.id
        isolated_db.add(p1)
        isolated_db.commit()

        with pytest.raises(ApprovalPolicyError) as mismatch_exc:
            BrandApprovalService.process_decision(
                isolated_db,
                raw_token=tok1,
                sender_phone_e164="+919811100001",
                action="approve",
            )
        assert mismatch_exc.value.status_code == 409

        # Invalid UUID and non-existent brand_id -> 400 / 404
        assert client.get("/api/v1/approvals/brands/not-a-uuid/settings").status_code == 400
        assert (
            client.get(
                "/api/v1/approvals/brands/00000000-0000-0000-0000-000000000000/settings"
            ).status_code
            == 404
        )

        # create_post rejects non-existent strategy_id -> 404
        create_res = client.post(
            "/api/v1/content/",
            json={
                "brand_name": "GhostBrand",
                "platform": "instagram",
                "content": "Test content",
                "strategy_id": "00000000-0000-0000-0000-000000000000",
                "status": "draft",
                "approval_status": "pending",
            },
        )
        assert create_res.status_code == 404

    def test_approved_by_truncates_safely_within_100_chars(self, isolated_db):
        b = _create_brand(isolated_db, "LongNameBrand")
        long_name = "A" * 180
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name=long_name,
            phone_number_e164="+919811100002",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(isolated_db, b)
        _, token, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=post.id
        )
        _, updated_post = BrandApprovalService.process_decision(
            isolated_db,
            raw_token=token,
            sender_phone_e164="+919811100002",
            action="approve",
        )
        assert updated_post.approved_by is not None
        assert len(updated_post.approved_by) <= 100
        assert updated_post.approved_by.endswith("(WhatsApp Primary)")

    def test_one_active_primary_constraint_and_conflict_handling(self, isolated_db):
        b = _create_brand(isolated_db, "ConstraintBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="First",
            phone_number_e164="+919811100003",
            phone_verified=True,
            enabled=True,
        )

        # Direct DB insert of a second active primary approver must violate partial unique index
        dup = BrandApprover(
            brand_id=b.id,
            display_name="Second",
            phone_number_e164="+919811100004",
            phone_verified=True,
            is_primary=True,
            active=True,
        )
        isolated_db.add(dup)
        with pytest.raises(IntegrityError):
            isolated_db.commit()
        isolated_db.rollback()

        # Service layer converts IntegrityError into 409 ApprovalPolicyError
        with patch.object(
            isolated_db,
            "commit",
            side_effect=IntegrityError("INSERT", {}, Exception("unique violation")),
        ):
            with pytest.raises(ApprovalPolicyError) as exc:
                BrandApprovalService.set_primary_approver(
                    isolated_db,
                    brand_id=b.id,
                    display_name="Concurrent",
                    phone_number_e164="+919811100005",
                    phone_verified=True,
                    enabled=True,
                )
            assert exc.value.status_code == 409

    def test_concurrent_approval_and_rejection_only_one_succeeds(self, tmp_path):
        db_file = tmp_path / "concurrent_decisions.db"
        file_engine = create_engine(
            f"sqlite:///{db_file}",
            connect_args={"check_same_thread": False, "timeout": 15},
        )
        Base.metadata.create_all(bind=file_engine)
        SessionFactory = sessionmaker(autocommit=False, autoflush=False, bind=file_engine)

        setup_db = SessionFactory()
        b = _create_brand(setup_db, "ConcurrentRaceBrand")
        BrandApprovalService.set_primary_approver(
            setup_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919811100006",
            phone_verified=True,
            enabled=True,
        )
        post = _create_post(setup_db, b)
        _, token, _ = ApprovalNotificationService.create_and_send_for_post(
            setup_db, post_id=post.id
        )
        post_id = post.id
        setup_db.close()

        def worker(action: str):
            session = SessionFactory()
            try:
                BrandApprovalService.process_decision(
                    session,
                    raw_token=token,
                    sender_phone_e164="+919811100006",
                    action=action,
                    reason="Concurrent test",
                )
                return ("ok", action)
            except ApprovalPolicyError as exc:
                return ("err", exc.status_code)
            finally:
                session.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(worker, "approve")
            f2 = pool.submit(worker, "reject")
            results = [f1.result(), f2.result()]

        ok_results = [r for r in results if r[0] == "ok"]
        err_results = [r for r in results if r[0] == "err"]
        assert len(ok_results) == 1
        assert len(err_results) == 1
        assert err_results[0][1] == 409

        verify_db = SessionFactory()
        final_post = verify_db.get(ScheduledPost, post_id)
        assert final_post is not None
        assert final_post.published_at is None
        verify_db.close()
        file_engine.dispose()

    def test_expired_and_reused_tokens_via_http_endpoints(self, isolated_db):
        b = _create_brand(isolated_db, "HttpTokenBrand")
        BrandApprovalService.set_primary_approver(
            isolated_db,
            brand_id=b.id,
            display_name="Priya",
            phone_number_e164="+919811100007",
            phone_verified=True,
            enabled=True,
        )
        p1 = _create_post(isolated_db, b)
        _, token1, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=p1.id
        )
        r1 = client.post(
            "/api/v1/approvals/whatsapp/mock/simulate",
            json={
                "token": token1,
                "sender_phone_e164": "+919811100007",
                "action": "approve",
            },
        )
        assert r1.status_code == 200
        # Reused token via HTTP -> 409
        r2 = client.post(
            "/api/v1/approvals/whatsapp/mock/simulate",
            json={
                "token": token1,
                "sender_phone_e164": "+919811100007",
                "action": "reject",
                "reason": "Too late",
            },
        )
        assert r2.status_code == 409

        # Expired token via HTTP -> 409
        p2 = _create_post(isolated_db, b)
        past = datetime.now(timezone.utc) - timedelta(hours=3)
        _, token2, _ = ApprovalNotificationService.create_and_send_for_post(
            isolated_db, post_id=p2.id, now_utc=past
        )
        r_exp = client.post(
            "/api/v1/approvals/whatsapp/mock/simulate",
            json={
                "token": token2,
                "sender_phone_e164": "+919811100007",
                "action": "approve",
            },
        )
        assert r_exp.status_code == 409

    def test_alembic_migration_upgrade_and_downgrade_isolated_sqlite(
        self, tmp_path, monkeypatch
    ):
        db_file = tmp_path / "alembic_iso.db"
        iso_url = f"sqlite:///{db_file}"
        monkeypatch.setenv("DATABASE_URL", iso_url)

        cfg = AlembicConfig("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", iso_url)

        # Upgrade to parent revision f2c4d6e8a9b0, then to Phase 5 revision a1b2c3d4e5f6
        alembic_command.upgrade(cfg, "f2c4d6e8a9b0")
        alembic_command.upgrade(cfg, "a1b2c3d4e5f6")

        iso_engine = create_engine(iso_url)
        insp = inspect(iso_engine)
        tables = set(insp.get_table_names())
        assert {
            "brand_approval_settings",
            "brand_approvers",
            "whatsapp_approval_requests",
            "whatsapp_approval_events",
        }.issubset(tables)

        approver_indexes = {idx["name"] for idx in insp.get_indexes("brand_approvers")}
        assert "ix_brand_approvers_one_active_primary_per_brand" in approver_indexes

        # Downgrade back to parent revision cleanly
        alembic_command.downgrade(cfg, "f2c4d6e8a9b0")
        insp_after = inspect(iso_engine)
        tables_after = set(insp_after.get_table_names())
        assert "brand_approval_settings" not in tables_after
        assert "brand_approvers" not in tables_after
        assert "whatsapp_approval_requests" not in tables_after
        assert "whatsapp_approval_events" not in tables_after
        assert "scheduled_posts" in tables_after
        assert "brand_strategies" in tables_after
        iso_engine.dispose()
