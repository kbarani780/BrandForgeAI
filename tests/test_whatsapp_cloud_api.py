"""
Automated tests for Meta WhatsApp Cloud API integration (Phases 3-9).
All network calls are mocked with httpx.MockTransport; zero real WhatsApp messages are sent.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import BrandStrategy, ScheduledPost, User
from app.main import app
from app.services.auth import get_current_user
from app.services.brand_approval import ApprovalNotificationService, BrandApprovalService
from app.services.whatsapp_provider import (
    MetaWhatsAppProvider,
    get_whatsapp_config,
    mock_whatsapp_provider,
)
from tests.conftest import make_test_owner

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
    monkeypatch.setenv("ENVIRONMENT", "development")
    monkeypatch.setenv("WHATSAPP_PROVIDER", "mock")
    monkeypatch.setenv("WHATSAPP_ENABLED", "false")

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


def _seed_brand_and_post(db, name: str = "CareerLaunch", *, scheduled_time=None):
    brand = BrandStrategy(
        brand_name=name,
        industry="EdTech",
        product_or_service="Career platform",
        target_audience="Students",
        geographic_market="India",
        business_goals=["Growth"],
        competitors=[],
    )
    db.add(brand)
    db.commit()
    db.refresh(brand)

    post = ScheduledPost(
        strategy_id=brand.id,
        brand_name=brand.brand_name,
        platform="instagram",
        content=f"Ready for review: {name}",
        status="pending_approval",
        approval_status="pending",
        publish_mode="auto",
        scheduled_time=scheduled_time,
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return brand, post


def _sign(body: bytes, secret: str) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


class TestMetaWhatsAppProvider:
    def test_mocked_send_success_and_auth_headers(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "meta-secret-token-123")
        monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "10987654321")
        monkeypatch.setenv("WHATSAPP_GRAPH_API_VERSION", "v21.0")

        captured = {}

        def handler(request: httpx.Request) -> httpx.Response:
            captured["url"] = str(request.url)
            captured["auth"] = request.headers.get("authorization")
            captured["body"] = json.loads(request.content.decode("utf-8"))
            return httpx.Response(200, json={"messages": [{"id": "wamid.HBgMOTE5ODc2NTQzMjEw"}]})

        provider = MetaWhatsAppProvider()
        with httpx.Client(transport=httpx.MockTransport(handler)) as mock_client:
            res = provider.send_approval_message(
                recipient_phone_e164="+919876543210",
                recipient_name="Priya",
                brand_name="CareerLaunch",
                request_id="req-1",
                message_preview="Approve CareerLaunch post",
                approval_token="tok_1234567890abcdef",
                client=mock_client,
            )

        assert res.success is True
        assert res.provider == "meta"
        assert res.message_id == "wamid.HBgMOTE5ODc2NTQzMjEw"
        assert captured["url"] == "https://graph.facebook.com/v21.0/10987654321/messages"
        assert captured["auth"] == "Bearer meta-secret-token-123"
        assert captured["body"]["to"] == "919876543210"
        assert captured["body"]["type"] == "interactive"

    def test_invalid_recipient_rejected_before_network(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "meta-secret-token-123")
        monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "10987654321")

        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(200, json={})

        with httpx.Client(transport=httpx.MockTransport(handler)) as mock_client:
            res = MetaWhatsAppProvider().send_approval_message(
                recipient_phone_e164="not-a-phone",
                client=mock_client,
            )
        assert res.success is False
        assert res.error_code == "invalid_recipient"
        assert calls == 0

    def test_auth_failure_no_retry_and_rate_limit_retries_bounded(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "bad-token")
        monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "10987654321")
        monkeypatch.setenv("WHATSAPP_MAX_RETRIES", "2")

        auth_calls = 0

        def auth_fail(request: httpx.Request) -> httpx.Response:
            nonlocal auth_calls
            auth_calls += 1
            return httpx.Response(401, json={"error": {"code": 190, "message": "Invalid OAuth access token"}})

        with httpx.Client(transport=httpx.MockTransport(auth_fail)) as mock_client:
            res = MetaWhatsAppProvider().send_approval_message(
                recipient_phone_e164="+919876543210",
                client=mock_client,
            )
        assert res.success is False
        assert res.error_code == "invalid_access_token"
        assert res.retries_used == 0
        assert auth_calls == 1

        rl_calls = 0

        def rl_then_ok(request: httpx.Request) -> httpx.Response:
            nonlocal rl_calls
            rl_calls += 1
            if rl_calls < 3:
                return httpx.Response(429, json={"error": {"code": 130429, "message": "Rate limit hit"}})
            return httpx.Response(200, json={"messages": [{"id": "wamid.ok.after.retry"}]})

        with httpx.Client(transport=httpx.MockTransport(rl_then_ok)) as mock_client:
            res2 = MetaWhatsAppProvider().send_approval_message(
                recipient_phone_e164="+919876543210",
                client=mock_client,
            )
        assert res2.success is True
        assert res2.retries_used == 2
        assert rl_calls == 3


class TestWebhookVerificationAndWorkflow:
    def test_get_webhook_challenge_verification(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "verify_token_abc_123")

        ok = client.get(
            "/api/v1/approvals/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "verify_token_abc_123", "hub.challenge": "998877"},
        )
        assert ok.status_code == 200
        assert ok.text == "998877"

        bad = client.get(
            "/api/v1/approvals/whatsapp/webhook",
            params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "998877"},
        )
        assert bad.status_code == 403

    def test_interactive_approve_duplicate_wamid_and_no_auto_publish(self, isolated_db, monkeypatch):
        db = isolated_db
        secret = "meta_app_secret_xyz"
        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)
        monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "tok-123")
        monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "10987654321")

        brand, post = _seed_brand_and_post(db, "CareerLaunch")
        BrandApprovalService.set_primary_approver(
            db,
            brand_id=brand.id,
            display_name="Primary Approver",
            phone_number_e164="+919876543210",
            phone_verified=True,
            enabled=True,
        )

        # Create request in mock mode then test webhook processing in meta mode
        monkeypatch.setenv("WHATSAPP_PROVIDER", "mock")
        monkeypatch.setenv("WHATSAPP_ENABLED", "false")
        req, raw_token, _ = ApprovalNotificationService.create_and_send_for_post(db, post_id=post.id)
        assert raw_token is not None

        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")

        envelope = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid.unique.001",
                                        "from": "919876543210",
                                        "type": "interactive",
                                        "interactive": {
                                            "type": "button_reply",
                                            "button_reply": {"id": f"approve:{raw_token}", "title": "Approve"},
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        body = json.dumps(envelope).encode("utf-8")

        # Invalid signature -> 401
        bad_sig = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": "sha256=invalid"},
        )
        assert bad_sig.status_code == 401

        # Valid signature -> processes approval without auto-publishing
        ok = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": _sign(body, secret)},
        )
        assert ok.status_code == 200
        res_json = ok.json()
        assert res_json["processed"][0]["request_status"] == "approved"
        assert res_json["processed"][0]["post_status"] == "approved"  # Never auto-published!

        # Duplicate wamid -> skipped
        dup = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": _sign(body, secret)},
        )
        assert dup.status_code == 200
        assert dup.json()["duplicates_skipped"] == 1

    def test_reject_request_changes_expired_reused_unauthorized_and_unsupported_events(self, isolated_db, monkeypatch):
        db = isolated_db
        secret = "meta_app_secret_xyz"
        brand_a, post_a = _seed_brand_and_post(db, "BrandA")
        brand_b, post_b = _seed_brand_and_post(db, "BrandB")

        BrandApprovalService.set_primary_approver(
            db, brand_id=brand_a.id, display_name="Approver A", phone_number_e164="+919800000001", phone_verified=True, enabled=True
        )
        BrandApprovalService.set_primary_approver(
            db, brand_id=brand_b.id, display_name="Approver B", phone_number_e164="+919800000002", phone_verified=True, enabled=True
        )

        _, tok_a, _ = ApprovalNotificationService.create_and_send_for_post(db, post_id=post_a.id)
        req_b, tok_b, _ = ApprovalNotificationService.create_and_send_for_post(db, post_id=post_b.id)

        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)

        # 1. Cross-brand unauthorized approver (Approver B tries to approve Brand A)
        cross_env = {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": {"messages": [{"id": "wamid.cross.1", "from": "919800000002", "type": "text", "text": {"body": f"APPROVE {tok_a}"}}]}}]}],
        }
        cross_bytes = json.dumps(cross_env).encode("utf-8")
        res_cross = client.post("/api/v1/approvals/whatsapp/webhook", content=cross_bytes, headers={"X-Hub-Signature-256": _sign(cross_bytes, secret)})
        assert res_cross.status_code == 200
        assert res_cross.json()["processed"][0]["status"] == "rejected"

        # 2. Valid request_changes by Approver A
        chg_env = {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": {"messages": [{"id": "wamid.chg.1", "from": "919800000001", "type": "text", "text": {"body": f"CHANGES {tok_a} Tighten CTA"}}]}}]}],
        }
        chg_bytes = json.dumps(chg_env).encode("utf-8")
        res_chg = client.post("/api/v1/approvals/whatsapp/webhook", content=chg_bytes, headers={"X-Hub-Signature-256": _sign(chg_bytes, secret)})
        assert res_chg.status_code == 200
        assert res_chg.json()["processed"][0]["request_status"] == "changes_requested"

        # 3. Reuse same token with new wamid -> rejected
        reuse_env = {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": {"messages": [{"id": "wamid.reuse.1", "from": "919800000001", "type": "text", "text": {"body": f"APPROVE {tok_a}"}}]}}]}],
        }
        reuse_bytes = json.dumps(reuse_env).encode("utf-8")
        res_reuse = client.post("/api/v1/approvals/whatsapp/webhook", content=reuse_bytes, headers={"X-Hub-Signature-256": _sign(reuse_bytes, secret)})
        assert res_reuse.json()["processed"][0]["status"] == "rejected"

        # 4. Expired token -> rejected
        req_b.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.add(req_b)
        db.commit()
        exp_env = {
            "object": "whatsapp_business_account",
            "entry": [{"changes": [{"value": {"messages": [{"id": "wamid.exp.1", "from": "919800000002", "type": "text", "text": {"body": f"REJECT {tok_b}"}}]}}]}],
        }
        exp_bytes = json.dumps(exp_env).encode("utf-8")
        res_exp = client.post("/api/v1/approvals/whatsapp/webhook", content=exp_bytes, headers={"X-Hub-Signature-256": _sign(exp_bytes, secret)})
        assert res_exp.json()["processed"][0]["status"] == "rejected"

        # 5. Unsupported event (status receipt) -> safely ignored
        st_env = {"object": "whatsapp_business_account", "entry": [{"changes": [{"value": {"statuses": [{"id": "wamid.1", "status": "delivered"}]}}]}]}
        st_bytes = json.dumps(st_env).encode("utf-8")
        res_st = client.post("/api/v1/approvals/whatsapp/webhook", content=st_bytes, headers={"X-Hub-Signature-256": _sign(st_bytes, secret)})
        assert res_st.status_code == 200
        assert res_st.json()["ignored"] == 1

    def test_status_never_leaks_secrets_and_test_connection_is_owner_only(self, monkeypatch):
        monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "super-secret-access-token")
        monkeypatch.setenv("WHATSAPP_APP_SECRET", "super-secret-app-secret")
        monkeypatch.setenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "super-secret-verify-token")
        monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "123456789012")
        monkeypatch.setenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "998877665544")

        res = client.get("/api/v1/approvals/whatsapp/status")
        assert res.status_code == 200
        body = res.json()
        assert body["mock_mode"] is True
        assert body["phone_number_id_masked"] == "********9012"
        assert body["business_account_id_masked"] == "********5544"
        assert body["can_manage_global"] is True
        raw = json.dumps(body)
        assert "super-secret-access-token" not in raw
        assert "super-secret-app-secret" not in raw
        assert "super-secret-verify-token" not in raw

        # Non-owner cannot call test-connection
        def _member_user():
            return User(
                email="member@example.com",
                full_name="Member",
                password_hash="x",
                global_role="member",
                is_active=True,
                email_verified=True,
            )

        app.dependency_overrides[get_current_user] = _member_user
        forbidden = client.post("/api/v1/approvals/whatsapp/test-connection")
        assert forbidden.status_code == 403

    def test_oversized_webhook_payload_returns_413_and_concurrent_wamid_dedup(self, isolated_db, monkeypatch, tmp_path):
        from concurrent.futures import ThreadPoolExecutor

        secret = "meta_app_secret_xyz"
        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)

        # 1. Oversized payload > 256 KB rejected with 413
        oversized = b"{" + (b"x" * (257 * 1024)) + b"}"
        res_413 = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=oversized,
            headers={"X-Hub-Signature-256": _sign(oversized, secret)},
        )
        assert res_413.status_code == 413

        # 2. Concurrent duplicate wamid deliveries -> only 1 processes, others skipped
        conc_engine = create_engine(
            f"sqlite:///{tmp_path / 'concurrent_wamid.db'}",
            connect_args={"check_same_thread": False, "timeout": 15},
        )
        Base.metadata.create_all(bind=conc_engine)
        ConcSession = sessionmaker(autocommit=False, autoflush=False, bind=conc_engine)

        conc_db = ConcSession()
        brand, post = _seed_brand_and_post(conc_db, "ConcurrentBrand")
        BrandApprovalService.set_primary_approver(
            conc_db,
            brand_id=brand.id,
            display_name="Approver",
            phone_number_e164="+919811112222",
            phone_verified=True,
            enabled=True,
        )
        monkeypatch.setenv("WHATSAPP_PROVIDER", "mock")
        monkeypatch.setenv("WHATSAPP_ENABLED", "false")
        _, raw_token, _ = ApprovalNotificationService.create_and_send_for_post(conc_db, post_id=post.id)
        conc_db.close()

        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        env = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "changes": [
                        {
                            "value": {
                                "messages": [
                                    {
                                        "id": "wamid.concurrent.999",
                                        "from": "919811112222",
                                        "type": "interactive",
                                        "interactive": {
                                            "type": "button_reply",
                                            "button_reply": {"id": f"approve:{raw_token}", "title": "Approve"},
                                        },
                                    }
                                ]
                            }
                        }
                    ]
                }
            ],
        }
        body = json.dumps(env).encode("utf-8")
        sig = _sign(body, secret)

        def _per_request_db():
            s = ConcSession()
            try:
                yield s
            finally:
                s.close()

        app.dependency_overrides[get_db] = _per_request_db

        def _send():
            return client.post(
                "/api/v1/approvals/whatsapp/webhook",
                content=body,
                headers={"X-Hub-Signature-256": sig},
            )

        with ThreadPoolExecutor(max_workers=4) as pool:
            responses = list(pool.map(lambda _: _send(), range(4)))

        conc_engine.dispose()

        assert all(r.status_code == 200 for r in responses)
        processed_counts = [len(r.json().get("processed") or []) for r in responses]
        dup_counts = [r.json().get("duplicates_skipped", 0) for r in responses]
        assert sum(processed_counts) == 1
        assert sum(dup_counts) == 3

    def test_retry_after_ambiguous_timeout_outside_window_config_and_test_connection(self, monkeypatch):
        from unittest.mock import patch
        from app.services.whatsapp_provider import validate_whatsapp_config

        # 1. validate_whatsapp_config fails fast on missing credentials when meta+enabled
        monkeypatch.setenv("WHATSAPP_PROVIDER", "meta")
        monkeypatch.setenv("WHATSAPP_ENABLED", "true")
        monkeypatch.delenv("WHATSAPP_ACCESS_TOKEN", raising=False)
        monkeypatch.delenv("WHATSAPP_PHONE_NUMBER_ID", raising=False)
        monkeypatch.delenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", raising=False)
        monkeypatch.setenv("WHATSAPP_APP_SECRET", "sec")
        with pytest.raises(RuntimeError, match="WHATSAPP_ACCESS_TOKEN"):
            validate_whatsapp_config()

        monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "tok-valid")
        monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "10987654321")
        monkeypatch.setenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "verify-tok")
        validate_whatsapp_config()

        # 2. outside_customer_service_window=True without template fails closed
        monkeypatch.delenv("WHATSAPP_APPROVAL_TEMPLATE_NAME", raising=False)
        res_win = MetaWhatsAppProvider().send_approval_message(
            recipient_phone_e164="+919876543210",
            outside_customer_service_window=True,
        )
        assert res_win.success is False
        assert res_win.error_code == "template_required_outside_window"

        # 3. Retry-After honored on 429
        monkeypatch.setenv("WHATSAPP_MAX_RETRIES", "1")
        calls = 0

        def rl_handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(
                    429,
                    headers={"Retry-After": "1.5"},
                    json={"error": {"code": 130429, "message": "Rate limit"}},
                )
            return httpx.Response(200, json={"messages": [{"id": "wamid.retry.after"}]})

        with patch("app.services.whatsapp_provider.time.sleep") as mock_sleep:
            with httpx.Client(transport=httpx.MockTransport(rl_handler)) as c:
                res_rl = MetaWhatsAppProvider().send_approval_message(
                    recipient_phone_e164="+919876543210",
                    client=c,
                )
        assert res_rl.success is True
        mock_sleep.assert_called_once_with(1.5)

        # 4. Ambiguous ReadTimeout does NOT retry
        to_calls = 0

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            nonlocal to_calls
            to_calls += 1
            raise httpx.ReadTimeout("read timed out", request=request)

        with httpx.Client(transport=httpx.MockTransport(timeout_handler)) as c:
            res_to = MetaWhatsAppProvider().send_approval_message(
                recipient_phone_e164="+919876543210",
                client=c,
            )
        assert res_to.success is False
        assert res_to.error_code == "ambiguous_timeout"
        assert res_to.retries_used == 0
        assert to_calls == 1

        # 5. test_connection() 200 and 401
        with httpx.Client(
            transport=httpx.MockTransport(
                lambda req: httpx.Response(200, json={"verified_name": "BrandForge", "display_phone_number": "+919876543210"})
            )
        ) as c:
            ok_conn = MetaWhatsAppProvider().test_connection(client=c)
        assert ok_conn["ok"] is True
        assert ok_conn["verified_name"] == "BrandForge"

        with httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(401, json={"error": {"code": 190}}))
        ) as c:
            bad_conn = MetaWhatsAppProvider().test_connection(client=c)
        assert bad_conn["ok"] is False

    def test_webhook_receive_only_accepts_signed_inbound_while_outbound_remains_mock(
        self, isolated_db, monkeypatch
    ):
        db_session = isolated_db
        from app.database.models import WhatsAppWebhookEvent
        from app.services.whatsapp_provider import MockWhatsAppProvider, get_active_whatsapp_provider

        secret = "receive_only_test_secret_123"
        monkeypatch.setenv("WHATSAPP_PROVIDER", "mock")
        monkeypatch.setenv("WHATSAPP_ENABLED", "false")
        monkeypatch.setenv("WHATSAPP_WEBHOOK_RECEIVE_ONLY", "true")
        monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)

        # Outbound provider MUST remain MockWhatsAppProvider
        assert isinstance(get_active_whatsapp_provider(), MockWhatsAppProvider)

        sample_meta_test = {
            "object": "whatsapp_business_account",
            "entry": [
                {
                    "id": "0",
                    "changes": [
                        {
                            "field": "messages",
                            "value": {
                                "messaging_product": "whatsapp",
                                "metadata": {"display_phone_number": "16505551111", "phone_number_id": "123456123"},
                                "contacts": [{"profile": {"name": "test user name"}, "wa_id": "16315551181"}],
                                "messages": [
                                    {
                                        "from": "16315551181",
                                        "id": "ABGGFlA5Fpa",
                                        "timestamp": "1504902988",
                                        "text": {"body": "this is a text message"},
                                        "type": "text",
                                    }
                                ],
                            },
                        }
                    ],
                }
            ],
        }
        body = json.dumps(sample_meta_test).encode("utf-8")

        # Invalid signature still rejected with 401
        bad_resp = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": "sha256=deadbeef"},
        )
        assert bad_resp.status_code == 401

        # Valid signature accepted, recorded in whatsapp_webhook_events, safely ignored
        ok_resp = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": _sign(body, secret)},
        )
        assert ok_resp.status_code == 200
        assert ok_resp.json()["ignored"] == 1

        ev = db_session.query(WhatsAppWebhookEvent).filter_by(wamid="ABGGFlA5Fpa").one()
        assert ev.status == "ignored"
        assert ev.error_message == "unsupported_message"

        # Duplicate wamid skipped
        dup_resp = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": _sign(body, secret)},
        )
        assert dup_resp.status_code == 200
        assert dup_resp.json()["duplicates_skipped"] == 1

        # Disabling receive-only restores 503
        monkeypatch.setenv("WHATSAPP_WEBHOOK_RECEIVE_ONLY", "false")
        off_resp = client.post(
            "/api/v1/approvals/whatsapp/webhook",
            content=body,
            headers={"X-Hub-Signature-256": _sign(body, secret)},
        )
        assert off_resp.status_code == 503
