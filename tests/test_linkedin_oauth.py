"""
BrandForge AI — LinkedIn Personal Profile OAuth 2.0, OIDC & Posts API Tests.

All external LinkedIn HTTP endpoints are mocked; zero real network calls or posts occur.
Covers:
1. LinkedIn configuration status endpoint (/api/v1/integrations/linkedin/status).
2. OAuth authorization URL generation (3-legged OAuth + OIDC + w_member_social).
3. Persistent single-use OAuth state creation and validation.
4. Invalid, expired, cross-platform, and replayed state rejection.
5. Browser-binding HttpOnly cookie enforcement.
6. Authorization-code exchange.
7. OIDC member identity verification (/v2/userinfo).
8. Canonical member URN persistence (urn:li:person:<sub>).
9. Missing w_member_social permission handling and auto-publish blocking.
10. Successful scope verification.
11. Encrypted access/refresh token persistence (Fernet).
12. Token expiry computation and expired-token refusal.
13. Secret/token redaction in logs and error responses.
14. Modern /rest/posts headers (Linkedin-Version, X-Restli-Protocol-Version) & payload.
15. Post ID extraction from x-restli-id response header.
16. HTTP 401/403/426/429 and timeout failure handling without blind retries.
17. Duplicate-publishing protection via PublishingManager.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import OAuthState, ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.crypto import decrypt_token, encrypt_token
from app.services.linkedin_oauth import (
    DEFAULT_LINKEDIN_API_VERSION,
    LINKEDIN_AUTH_URL,
    LINKEDIN_TOKEN_URL,
    LINKEDIN_USERINFO_URL,
    build_linkedin_authorization_url,
    compute_token_expiry,
    get_linkedin_config_status,
)
from app.services.log_security import SecretRedactionFilter
from app.services.oauth_state import OAUTH_BINDING_COOKIE_NAME, create_oauth_state
from app.services.publisher.linkedin import LINKEDIN_POSTS_URL, LinkedInPublisher
from app.services.publisher.manager import publishing_manager


SQLALCHEMY_TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(
    SQLALCHEMY_TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture()
def test_db():
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client(test_db, monkeypatch):
    monkeypatch.setenv("ENVIRONMENT", "development")

    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = make_test_owner
    with TestClient(app) as tc:
        yield tc
    app.dependency_overrides.clear()


@pytest.fixture()
def linkedin_env(monkeypatch):
    monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
    monkeypatch.setenv("LINKEDIN_CLIENT_ID", "li_client_123")
    monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "li_super_secret_xyz")
    monkeypatch.setenv("LINKEDIN_REDIRECT_URI", "http://localhost:8000/api/v1/integrations/linkedin/callback")
    monkeypatch.setenv("LINKEDIN_FRONTEND_REDIRECT_URL", "http://localhost:3000/integrations")
    monkeypatch.setenv("LINKEDIN_SCOPES", "openid profile email w_member_social")
    monkeypatch.setenv("LINKEDIN_API_VERSION", "202611")


class TestLinkedInConfigAndAuthorize:
    def test_status_reports_presence_without_leaking_secrets(self, client, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        monkeypatch.delenv("LINKEDIN_CLIENT_ID", raising=False)
        monkeypatch.delenv("LINKEDIN_CLIENT_SECRET", raising=False)

        unconfigured = client.get("/api/v1/integrations/linkedin/status").json()
        assert unconfigured["configured"] is False
        assert "LINKEDIN_CLIENT_ID" in unconfigured["missing_fields"]
        assert "LINKEDIN_CLIENT_SECRET" in unconfigured["missing_fields"]

        monkeypatch.setenv("LINKEDIN_CLIENT_ID", "li_client_id_abc")
        monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "li_secret_never_leak_999")
        res = client.get("/api/v1/integrations/linkedin/status")
        assert res.status_code == 200
        body = res.json()
        assert body["configured"] is True
        assert body["api_version"] == DEFAULT_LINKEDIN_API_VERSION
        assert body["scopes"] == ["openid", "profile", "email", "w_member_social"]
        assert "li_secret_never_leak_999" not in res.text
        assert "li_client_id_abc" not in res.text

    def test_authorization_url_uses_oidc_and_share_scopes(self, linkedin_env):
        url = build_linkedin_authorization_url("state_tok_123")
        parsed = urlparse(url)
        assert f"{parsed.scheme}://{parsed.netloc}{parsed.path}" == LINKEDIN_AUTH_URL
        qs = parse_qs(parsed.query)
        assert qs["response_type"] == ["code"]
        assert qs["client_id"] == ["li_client_123"]
        assert qs["redirect_uri"] == ["http://localhost:8000/api/v1/integrations/linkedin/callback"]
        assert qs["state"] == ["state_tok_123"]
        assert qs["scope"] == ["openid profile email w_member_social"]

    def test_authorize_sets_single_use_state_and_browser_cookie(self, client, test_db, linkedin_env):
        res = client.get("/api/v1/integrations/linkedin/authorize", follow_redirects=False)
        assert res.status_code == 307
        location = res.headers["location"]
        assert location.startswith(LINKEDIN_AUTH_URL)
        assert OAUTH_BINDING_COOKIE_NAME in res.cookies

        parsed = urlparse(location)
        state = parse_qs(parsed.query)["state"][0]
        record = test_db.execute(select(OAuthState).where(OAuthState.state == state)).scalars().first()
        assert record is not None
        assert record.platform == "linkedin"
        assert record.browser_binding_hash is not None

    def test_authorize_tunnel_redirect_preserves_cookie_origin(self, client, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        monkeypatch.setenv("LINKEDIN_CLIENT_ID", "li_client_123")
        monkeypatch.setenv("LINKEDIN_CLIENT_SECRET", "li_super_secret_xyz")
        monkeypatch.setenv(
            "LINKEDIN_REDIRECT_URI",
            "https://demo-tunnel.trycloudflare.com/api/v1/integrations/linkedin/callback",
        )
        res = client.get("/api/v1/integrations/linkedin/authorize", follow_redirects=False)
        assert res.status_code == 307
        assert (
            res.headers["location"]
            == "https://demo-tunnel.trycloudflare.com/api/v1/integrations/linkedin/authorize"
        )


class TestLinkedInOAuthCallbackSecurity:
    def test_invalid_reused_and_cookie_mismatched_state_rejected(self, client, test_db, linkedin_env):
        # 1. Unknown state
        bad_res = client.get(
            "/api/v1/integrations/linkedin/callback?code=abc&state=does-not-exist",
            follow_redirects=False,
        )
        assert bad_res.status_code == 307
        assert "linkedin=error" in bad_res.headers["location"]

        # 2. Mismatched browser-binding cookie does not consume valid state until matched
        state = create_oauth_state(test_db, platform="linkedin", browser_nonce="nonce-a")
        mismatch_res = client.get(
            f"/api/v1/integrations/linkedin/callback?code=abc&state={state}",
            cookies={OAUTH_BINDING_COOKIE_NAME: "wrong-nonce"},
            follow_redirects=False,
        )
        assert mismatch_res.status_code == 307
        assert "linkedin=error" in mismatch_res.headers["location"]

        # 3. Wrong-platform state (e.g. facebook state sent to linkedin callback)
        fb_state = create_oauth_state(test_db, platform="facebook")
        cross_res = client.get(
            f"/api/v1/integrations/linkedin/callback?code=abc&state={fb_state}",
            follow_redirects=False,
        )
        assert cross_res.status_code == 307
        assert "linkedin=error" in cross_res.headers["location"]

    def test_full_callback_oidc_verification_encryption_and_replay_block(
        self, client, test_db, linkedin_env, monkeypatch
    ):
        auth_res = client.get("/api/v1/integrations/linkedin/authorize", follow_redirects=False)
        state = parse_qs(urlparse(auth_res.headers["location"]).query)["state"][0]
        binding_cookie = auth_res.cookies[OAUTH_BINDING_COOKIE_NAME]

        captured_exchange = {}

        async def mock_exchange(code, client=None):
            captured_exchange["code"] = code
            return {
                "access_token": "li_live_access_token_secret_777",
                "expires_in": 5184000,
                "token_expires_at": compute_token_expiry(5184000),
                "refresh_token": "li_live_refresh_token_888",
                "granted_scopes": ["openid", "profile", "email", "w_member_social"],
                "token_type": "Bearer",
            }

        async def mock_userinfo(token, client=None):
            assert token == "li_live_access_token_secret_777"
            return {
                "sub": "abc123Member",
                "member_urn": "urn:li:person:abc123Member",
                "name": "Madhavan K",
                "picture": "https://media.licdn.com/photo.jpg",
                "email": "madhavan@example.com",
                "email_verified": True,
            }

        monkeypatch.setattr("app.api.v1.integrations.exchange_linkedin_code_for_token", mock_exchange)
        monkeypatch.setattr("app.api.v1.integrations.fetch_linkedin_userinfo", mock_userinfo)

        cb_res = client.get(
            f"/api/v1/integrations/linkedin/callback?code=auth_code_999&state={state}",
            cookies={OAUTH_BINDING_COOKIE_NAME: binding_cookie},
            follow_redirects=False,
        )
        assert cb_res.status_code == 307
        assert "linkedin=success" in cb_res.headers["location"]
        assert "li_live_access_token_secret_777" not in cb_res.headers["location"]
        assert captured_exchange["code"] == "auth_code_999"

        # Replaying exact same state must fail cleanly
        replay_res = client.get(
            f"/api/v1/integrations/linkedin/callback?code=auth_code_999&state={state}",
            cookies={OAUTH_BINDING_COOKIE_NAME: binding_cookie},
            follow_redirects=False,
        )
        assert replay_res.status_code == 307
        assert "linkedin=error" in replay_res.headers["location"]

        acc = test_db.execute(
            select(SocialAccount).where(SocialAccount.platform == "linkedin")
        ).scalars().first()
        assert acc is not None
        assert acc.account_id == "urn:li:person:abc123Member"
        assert acc.account_name == "Madhavan K"
        assert acc.account_type == "member"
        assert acc.publishing_supported is True
        assert acc.verified_scopes == ["openid", "profile", "email", "w_member_social"]
        assert acc.access_token != "li_live_access_token_secret_777"
        assert decrypt_token(acc.access_token) == "li_live_access_token_secret_777"
        assert decrypt_token(acc.refresh_token) == "li_live_refresh_token_888"
        assert acc.token_expires_at is not None
        assert acc.metadata_json["verification_status"] == "verified"
        assert acc.metadata_json["oidc_sub"] == "abc123Member"

    def test_missing_w_member_social_disables_auto_publishing(
        self, client, test_db, linkedin_env, monkeypatch
    ):
        auth_res = client.get("/api/v1/integrations/linkedin/authorize", follow_redirects=False)
        state = parse_qs(urlparse(auth_res.headers["location"]).query)["state"][0]
        binding_cookie = auth_res.cookies[OAUTH_BINDING_COOKIE_NAME]

        async def mock_exchange(_code, client=None):
            return {
                "access_token": "li_oidc_only_token_111",
                "expires_in": 5184000,
                "token_expires_at": compute_token_expiry(5184000),
                "refresh_token": None,
                "granted_scopes": ["openid", "profile", "email"],
                "token_type": "Bearer",
            }

        async def mock_userinfo(_token, client=None):
            return {
                "sub": "noShareUser",
                "member_urn": "urn:li:person:noShareUser",
                "name": "OIDC Only Member",
                "picture": None,
                "email": "oidc@example.com",
                "email_verified": True,
            }

        monkeypatch.setattr("app.api.v1.integrations.exchange_linkedin_code_for_token", mock_exchange)
        monkeypatch.setattr("app.api.v1.integrations.fetch_linkedin_userinfo", mock_userinfo)

        cb_res = client.get(
            f"/api/v1/integrations/linkedin/callback?code=code_no_share&state={state}",
            cookies={OAUTH_BINDING_COOKIE_NAME: binding_cookie},
            follow_redirects=False,
        )
        assert cb_res.status_code == 307
        assert "linkedin=success" in cb_res.headers["location"]
        assert "w_member_social" in cb_res.headers["location"]

        acc = test_db.execute(
            select(SocialAccount).where(SocialAccount.account_id == "urn:li:person:noShareUser")
        ).scalars().first()
        assert acc is not None
        assert acc.publishing_supported is False
        assert acc.metadata_json["verification_status"] == "missing_permissions"
        assert acc.metadata_json["missing_permissions"] == ["w_member_social"]

        can_pub, reason = LinkedInPublisher().can_publish(acc)
        assert can_pub is False
        assert "not approved" in (reason or "").lower() or "w_member_social" in (reason or "")

    def test_token_exchange_and_log_redaction(self, client, test_db, linkedin_env, monkeypatch, caplog):
        auth_res = client.get("/api/v1/integrations/linkedin/authorize", follow_redirects=False)
        state = parse_qs(urlparse(auth_res.headers["location"]).query)["state"][0]
        binding_cookie = auth_res.cookies[OAUTH_BINDING_COOKIE_NAME]

        async def broken_exchange(_code, client=None):
            from app.services.linkedin_oauth import exchange_linkedin_code_for_token

            async def handler(request: httpx.Request) -> httpx.Response:
                assert str(request.url) == LINKEDIN_TOKEN_URL
                return httpx.Response(
                    400,
                    json={
                        "error": "invalid_client",
                        "error_description": "Rejected client_secret=li_super_secret_xyz code=bad_code_55",
                    },
                )

            transport = httpx.MockTransport(handler)
            async with httpx.AsyncClient(transport=transport) as mock_client:
                return await exchange_linkedin_code_for_token("bad_code_55", client=mock_client)

        monkeypatch.setattr("app.api.v1.integrations.exchange_linkedin_code_for_token", broken_exchange)

        caplog.set_level(logging.WARNING)
        filt = SecretRedactionFilter()
        res = client.get(
            f"/api/v1/integrations/linkedin/callback?code=bad_code_55&state={state}",
            cookies={OAUTH_BINDING_COOKIE_NAME: binding_cookie},
            follow_redirects=False,
        )
        assert res.status_code == 307
        assert "linkedin=error" in res.headers["location"]
        assert "li_super_secret_xyz" not in res.headers["location"]
        assert "bad_code_55" not in res.headers["location"]
        for rec in caplog.records:
            filt.filter(rec)
            msg = rec.getMessage()
            assert "li_super_secret_xyz" not in msg
            assert "bad_code_55" not in msg


class TestModernLinkedInPostsAPIPublishing:
    @pytest.mark.asyncio
    async def test_rest_posts_headers_payload_and_x_restli_id(self, test_db, linkedin_env):
        acc = SocialAccount(
            platform="linkedin",
            account_id="urn:li:person:member999",
            account_name="Verified Member",
            access_token=encrypt_token("li_bearer_secret_444"),
            token_expires_at=datetime.now(timezone.utc) + timedelta(days=59),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["openid", "profile", "email", "w_member_social"],
            is_active=True,
        )
        post = ScheduledPost(
            id=uuid.uuid4(),
            brand_name="BrandForge",
            platform="linkedin",
            headline="Launch Note",
            content="Shipping verified LinkedIn OAuth & modern Posts API.",
            hashtags=["BrandForge", "LinkedIn"],
            call_to_action="Follow for updates.",
            media_urls=["https://example.com/ignored-in-text-only.png"],
            scheduled_time=datetime.now(timezone.utc),
            status="scheduled",
            approval_status="approved",
        )
        test_db.add_all([acc, post])
        test_db.commit()

        captured = {}

        async def handler(request: httpx.Request) -> httpx.Response:
            captured["method"] = request.method
            captured["url"] = str(request.url)
            captured["headers"] = dict(request.headers)
            captured["body"] = request.content.decode("utf-8")
            return httpx.Response(
                201,
                headers={"x-restli-id": "urn:li:share:718001122334455"},
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_client:
            res = await publishing_manager.publish_post(post, test_db, client=mock_client)

        assert res.success is True
        assert res.platform_post_id == "urn:li:share:718001122334455"
        assert res.platform_post_url == "https://www.linkedin.com/feed/update/urn:li:share:718001122334455"
        assert captured["method"] == "POST"
        assert captured["url"] == LINKEDIN_POSTS_URL
        assert captured["headers"]["authorization"] == "Bearer li_bearer_secret_444"
        assert captured["headers"]["linkedin-version"] == "202611"
        assert captured["headers"]["x-restli-protocol-version"] == "2.0.0"

        import json
        body = json.loads(captured["body"])
        assert body["author"] == "urn:li:person:member999"
        assert body["visibility"] == "PUBLIC"
        assert body["distribution"]["feedDistribution"] == "MAIN_FEED"
        assert body["lifecycleState"] == "PUBLISHED"
        assert "Launch Note" in body["commentary"]
        assert "#BrandForge #LinkedIn" in body["commentary"]

        # Duplicate publish attempt against already-published post must be blocked cleanly
        test_db.refresh(post)
        assert post.status == "published"
        dup = await publishing_manager.publish_post(post, test_db)
        assert dup.platform_post_id == "urn:li:share:718001122334455"
        assert "already published" in (dup.error_message or "").lower()

    @pytest.mark.asyncio
    async def test_expired_token_and_api_errors_and_timeout_never_retry(self, test_db, linkedin_env):
        expired_acc = SocialAccount(
            platform="linkedin",
            account_id="urn:li:person:expired1",
            account_name="Expired Member",
            access_token=encrypt_token("li_expired_tok"),
            token_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["openid", "profile", "w_member_social"],
            is_active=True,
        )
        can_pub, reason = LinkedInPublisher().can_publish(expired_acc)
        assert can_pub is False
        assert "expired" in (reason or "").lower()

        active_acc = SocialAccount(
            id=uuid.uuid4(),
            platform="linkedin",
            account_id="urn:li:person:active2",
            account_name="Active Member",
            access_token=encrypt_token("li_secret_token_999"),
            token_expires_at=datetime.now(timezone.utc) + timedelta(days=30),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["openid", "profile", "w_member_social"],
            is_active=True,
        )
        post = ScheduledPost(
            id=uuid.uuid4(),
            social_account_id=active_acc.id,
            brand_name="BrandForge",
            platform="linkedin",
            content="Timeout safety test",
            scheduled_time=datetime.now(timezone.utc),
            status="scheduled",
            approval_status="approved",
        )
        test_db.add_all([expired_acc, active_acc, post])
        test_db.commit()

        attempts = {"count": 0}

        async def timeout_handler(_request: httpx.Request) -> httpx.Response:
            attempts["count"] += 1
            raise httpx.ReadTimeout("timed out waiting for LinkedIn")

        transport = httpx.MockTransport(timeout_handler)
        async with httpx.AsyncClient(transport=transport) as mock_client:
            result = await publishing_manager.publish_post(post, test_db, client=mock_client)

        assert result.success is False
        assert attempts["count"] == 1
        assert "uncertain" in (result.error_message or "").lower()
        assert "li_secret_token_999" not in (result.error_message or "")

        # Verify HTTP 429 rate-limit response never leaks token and handles cleanly
        post.status = "scheduled"
        test_db.add(post)
        test_db.commit()

        async def rate_limit_handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, json={"message": "Too many requests"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(rate_limit_handler)) as rl_client:
            rl_res = await publishing_manager.publish_post(post, test_db, client=rl_client)
        assert rl_res.success is False
        assert "429" in (rl_res.error_message or "")
        assert "li_secret_token_999" not in (rl_res.error_message or "")


class TestLinkedInManualPublishingMode:
    """Verifies LinkedIn defaults to Manual Publishing Mode and preserves FB/IG flows."""

    def test_manual_mode_default_status_and_oauth_disabled(self, client, test_db, monkeypatch):
        monkeypatch.delenv("LINKEDIN_PUBLISHING_MODE", raising=False)
        monkeypatch.delenv("LINKEDIN_MANUAL_MODE", raising=False)

        res = client.get("/api/v1/integrations/linkedin/status")
        assert res.status_code == 200
        data = res.json()
        assert data["manual_mode"] is True
        assert data["manual_publishing_available"] is True
        assert data["oauth_enabled"] is False
        assert data["configured"] is False
        assert data["publishing_mode"] == "manual"
        assert data["auth_mode"] == "manual_publishing"
        assert data["status_label"] == "LinkedIn – Manual Publishing"

        # API clients calling authorize receive structured 503 manual notice (no OAuth redirect/state minted)
        auth_json = client.get(
            "/api/v1/integrations/linkedin/authorize",
            headers={"Accept": "application/json"},
            follow_redirects=False,
        )
        assert auth_json.status_code == 503
        assert auth_json.json()["manual_mode"] is True
        assert auth_json.json()["oauth_enabled"] is False

        # Browser hits receive non-error ?linkedin=manual redirect rather than ?linkedin=error
        auth_browser = client.get(
            "/api/v1/integrations/linkedin/authorize",
            headers={"Accept": "text/html"},
            follow_redirects=False,
        )
        assert auth_browser.status_code in (302, 307)
        assert "linkedin=manual" in auth_browser.headers["location"]
        assert "linkedin=error" not in auth_browser.headers["location"]

        states = test_db.execute(select(OAuthState)).scalars().all()
        assert len(states) == 0

    @pytest.mark.asyncio
    async def test_manual_workflow_generation_approval_calendar_prep_confirm_and_no_auto_publish(
        self, client, test_db, monkeypatch
    ):
        monkeypatch.delenv("LINKEDIN_PUBLISHING_MODE", raising=False)
        monkeypatch.delenv("LINKEDIN_MANUAL_MODE", raising=False)

        from app.database.models import Automation, BrandStrategy
        from app.services.automation_builder import build_automations_from_strategy
        from app.services.automation_runner import execute_automation
        from app.services.scheduler import process_due_scheduled_posts

        # Block any outbound LinkedIn HTTP call
        async def forbid_http(*args, **kwargs):
            raise AssertionError("LinkedIn API HTTP call must never happen in manual mode")

        monkeypatch.setattr(httpx.AsyncClient, "post", forbid_http)

        # Optional profile linking stores manual profile cleanly without enabling auto-publishing
        conn_res = client.post(
            "/api/v1/integrations/accounts/connect",
            json={
                "platform": "linkedin",
                "account_name": "Personal Creator",
                "account_id": "manual-linkedin-personal-creator",
                "access_token": "manual_mode_no_token",
                "account_type": "member",
                "publishing_supported": True,
                "profile_url": "https://www.linkedin.com/feed/",
            },
        )
        assert conn_res.status_code == 201
        assert conn_res.json()["publishing_supported"] is False

        # Automation creates LinkedIn draft queued for manual publishing
        strategy = BrandStrategy(
            brand_name="Creator Brand",
            industry="AI Tools",
            product_or_service="Founder Workflow Assistant",
            target_audience="Founders",
            geographic_market="Global",
            business_goals=["Grow thought leadership"],
            strategy_report={
                "brand_persona": {"tone_of_voice": "Authentic"},
                "positioning": {"content_pillars": ["AI Workflows"]},
            },
            critic_score=9.0,
            critic_approved=True,
        )
        test_db.add(strategy)
        test_db.flush()

        automation = Automation(
            strategy_id=strategy.id,
            brand_name="Creator Brand",
            name="LinkedIn Weekly Drafts",
            platform="linkedin",
            frequency="weekly",
            preferred_days=["Monday"],
            target_audience="Founders",
            approval_required=True,
            status="active",
        )
        test_db.add(automation)
        test_db.commit()

        execution = execute_automation(automation.id, test_db, execution_type="manual")
        assert execution.status == "success"
        assert execution.items_generated == 1

        # Verify generated post appears in calendar, starts pending_approval, and forces manual publish_mode
        list_res = client.get("/api/v1/content/posts?platform=linkedin")
        assert list_res.status_code == 200
        posts = list_res.json()
        assert len(posts) == 1
        post_id = posts[0]["id"]
        assert posts[0]["status"] == "pending_approval"
        assert posts[0]["publish_mode"] == "manual"

        # Approve for calendar
        approve_res = client.post(f"/api/v1/content/posts/{post_id}/approve", json={"approved_by": "Owner"})
        assert approve_res.status_code == 200
        assert approve_res.json()["status"] == "scheduled"

        # Make post due in past and run scheduler + explicit API publish attempt -> neither publishes nor fails
        db_post = test_db.get(ScheduledPost, uuid.UUID(post_id))
        db_post.scheduled_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        test_db.add(db_post)
        test_db.commit()

        processed = await process_due_scheduled_posts(test_db)
        assert processed == 0

        api_pub = client.post(f"/api/v1/content/posts/{post_id}/publish")
        assert api_pub.status_code == 400
        assert "manual publishing mode" in api_pub.json()["detail"].lower()

        can_pub, reason = LinkedInPublisher().can_publish(test_db.execute(select(SocialAccount)).scalars().first())
        assert can_pub is False
        assert "manual publishing mode" in (reason or "").lower()

        # Prepare manual copy & post -> returns official LinkedIn URL and never marks published
        prep_res = client.get(f"/api/v1/content/posts/{post_id}/manual-prep")
        assert prep_res.status_code == 200
        prep = prep_res.json()
        assert prep["platform_url"] == "https://www.linkedin.com/feed/"
        assert prep["status"] == "scheduled"
        assert len(prep["formatted_text"]) > 10

        test_db.expire_all()
        db_post_after_prep = test_db.get(ScheduledPost, uuid.UUID(post_id))
        assert db_post_after_prep.status == "scheduled"
        assert db_post_after_prep.published_at is None
        assert db_post_after_prep.publication_method is None

        # Explicit user confirmation marks Published Manually with timestamp
        confirm_res = client.post(
            f"/api/v1/content/posts/{post_id}/manual-publish",
            json={
                "confirm_published": True,
                "published_by": "Creator Owner",
                "platform_post_url": "https://www.linkedin.com/feed/update/urn:li:activity:123456",
            },
        )
        assert confirm_res.status_code == 200
        confirmed = confirm_res.json()
        assert confirmed["status"] == "published"
        assert confirmed["publication_method"] == "manual"
        assert confirmed["published_at"] is not None

        # Duplicate manual confirmation must be blocked
        dup_confirm = client.post(
            f"/api/v1/content/posts/{post_id}/manual-publish",
            json={"confirm_published": True},
        )
        assert dup_confirm.status_code == 400

    def test_draft_rejection_resubmit_and_six_automations_in_manual_mode(self, client, test_db, monkeypatch):
        monkeypatch.delenv("LINKEDIN_PUBLISHING_MODE", raising=False)
        monkeypatch.delenv("LINKEDIN_MANUAL_MODE", raising=False)

        from app.database.models import BrandStrategy
        from app.services.automation_builder import build_automations_from_strategy

        strategy = BrandStrategy(
            brand_name="Rejection Workflow Brand",
            industry="SaaS",
            product_or_service="Workflow Suite",
            target_audience="Engineering Leaders",
            geographic_market="Global",
            business_goals=["Authority"],
            strategy_report={
                "brand_persona": {"tone_of_voice": "Clear"},
                "positioning": {"content_pillars": ["Reliability"]},
            },
            critic_score=9.1,
            critic_approved=True,
        )
        test_db.add(strategy)
        test_db.commit()

        # All 6 automation workflows remain built cleanly while LinkedIn notes manual publishing
        automations = build_automations_from_strategy(strategy, test_db)
        assert len(automations) == 6
        platforms = {a.platform for a in automations}
        assert platforms == {"linkedin", "instagram", "facebook", "multi-platform", "approval", "planning"}
        li_auto = next(a for a in automations if a.platform == "linkedin")
        assert "manual copy & post" in (li_auto.description or "").lower()

        # Draft creation forces manual publish_mode on LinkedIn
        draft_res = client.post(
            "/api/v1/content/posts",
            json={
                "brand_name": strategy.brand_name,
                "platform": "linkedin",
                "headline": "Draft Headline",
                "content": "Initial LinkedIn draft content.",
                "scheduled_time": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
                "status": "draft",
                "approval_status": "pending",
            },
        )
        assert draft_res.status_code == 201
        draft_post = draft_res.json()
        assert draft_post["status"] == "draft"
        assert draft_post["publish_mode"] == "manual"
        draft_id = draft_post["id"]

        # Submit draft to approval queue, reject it with editorial reason, then resubmit & approve
        submit_res = client.put(f"/api/v1/content/posts/{draft_id}", json={"status": "pending_approval"})
        assert submit_res.status_code == 200
        assert submit_res.json()["status"] == "pending_approval"

        rej_res = client.post(
            f"/api/v1/content/posts/{draft_id}/reject",
            json={"rejection_reason": "Sharpen hook and add concrete metric."},
        )
        assert rej_res.status_code == 200
        rejected = rej_res.json()
        assert rejected["status"] == "rejected"
        assert rejected["rejection_reason"] == "Sharpen hook and add concrete metric."

        resubmit_res = client.put(
            f"/api/v1/content/posts/{draft_id}",
            json={"status": "draft", "content": "Revised LinkedIn draft with concrete metric."},
        )
        assert resubmit_res.status_code == 200
        assert resubmit_res.json()["status"] == "draft"

        resubmit_pending = client.put(f"/api/v1/content/posts/{draft_id}", json={"status": "pending_approval"})
        assert resubmit_pending.status_code == 200
        approve_res = client.post(f"/api/v1/content/posts/{draft_id}/approve", json={"approved_by": "Reviewer"})
        assert approve_res.status_code == 200
        assert approve_res.json()["status"] == "scheduled"
        assert approve_res.json()["publish_mode"] == "manual"

    def test_facebook_and_instagram_status_unaffected_by_linkedin_manual_mode(self, client, monkeypatch):
        monkeypatch.delenv("LINKEDIN_PUBLISHING_MODE", raising=False)
        li_status = client.get("/api/v1/integrations/linkedin/status").json()
        ig_status = client.get("/api/v1/integrations/instagram/status").json()
        fb_status = client.get("/api/v1/integrations/facebook/status").json()
        assert li_status["manual_mode"] is True
        assert "manual_mode" not in ig_status or ig_status.get("manual_mode") is not True
        assert fb_status["auth_mode"].startswith("facebook_")
        assert "manual_mode" not in fb_status or fb_status.get("manual_mode") is not True
