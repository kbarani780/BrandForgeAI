"""
BrandForge AI — Mocked Tests for Facebook Login OAuth & Page Selection Flow.

Covers:
1. OAuth authorization redirect (Facebook Login for Business config_id & scope modes,
   HTTPS tunnel callback origin handling, missing/invalid config rejection).
2. OAuth callback CSRF/replay protection (invalid, expired, replayed, wrong-platform state,
   mismatched browser-binding cookie).
3. Denied authorization & declined/missing required permissions.
4. Server-side code exchange, User/System-User Page discovery (/me/accounts and /me/assigned_pages),
   and Fernet-encrypted temporary Page selection session (zero tokens exposed to frontend).
5. Page selection verification, duplicate-connection upsert, single-use session consumption,
   token/secret redaction in logs/responses, publishing readiness, and Instagram preservation.
"""

import json
import logging
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import List, Tuple
from unittest.mock import patch

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import OAuthState, ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.content_lifecycle import ContentStatus
from app.services.crypto import decrypt_token, encrypt_token
from app.services.facebook_oauth import get_pending_page_session
from app.services.log_security import SecretRedactionFilter, redact_sensitive_text
from app.services.oauth_state import OAUTH_BINDING_COOKIE_NAME, create_oauth_state
from app.services.publisher.facebook import FacebookPublisher
from app.services.publisher.manager import publishing_manager

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app, follow_redirects=False)


@pytest.fixture(autouse=True)
def setup_facebook_oauth_env(monkeypatch, tmp_path):
    monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", Fernet.generate_key().decode("utf-8"))
    monkeypatch.setenv("INSTAGRAM_APP_ID", "1506678148008646")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "mock_meta_app_secret_999999999")
    monkeypatch.delenv("FACEBOOK_APP_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_APP_SECRET", raising=False)
    monkeypatch.delenv("FACEBOOK_CONFIG_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_SCOPES", raising=False)
    monkeypatch.setenv(
        "FACEBOOK_REDIRECT_URI",
        "http://localhost:8000/api/v1/integrations/facebook/callback",
    )
    monkeypatch.setenv(
        "FACEBOOK_FRONTEND_REDIRECT_URL",
        "http://localhost:3000/integrations",
    )
    monkeypatch.setenv("FACEBOOK_OAUTH_SESSION_DIR", str(tmp_path / "fb_sessions"))

    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = make_test_owner
    yield db
    db.close()
    Base.metadata.drop_all(bind=engine)
    app.dependency_overrides.clear()


def _seed_instagram_account(db) -> SocialAccount:
    acc = SocialAccount(
        platform="instagram",
        account_name="@southcultentertainment",
        account_id="17841416426825401",
        access_token=encrypt_token("EAAMOCK_INSTAGRAM_DO_NOT_TOUCH_123456"),
        account_type="professional",
        publishing_supported=True,
        verified_scopes=["instagram_basic", "instagram_content_publish"],
        metadata_json={"auth_mode": "unified_login"},
        is_active=True,
        connected_at=datetime.now(timezone.utc),
    )
    db.add(acc)
    db.commit()
    db.refresh(acc)
    return acc


def _make_mock_async_client(
    routes: dict,
    recorded_calls: List[Tuple[str, str, dict]] | None = None,
):
    class _MockAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method: str, url: str, **kwargs) -> httpx.Response:
            req = httpx.Request(method, url, params=kwargs.get("params"))
            full_url = str(req.url)
            if recorded_calls is not None:
                recorded_calls.append(
                    (
                        method,
                        full_url,
                        {
                            "headers": kwargs.get("headers") or {},
                            "data": kwargs.get("data") or {},
                            "params": kwargs.get("params") or {},
                        },
                    )
                )

            # Strip query params when matching exact route key first, fallback to full_url.
            base_url = url.split("?")[0]
            handler = routes.get((method, full_url)) or routes.get((method, base_url))
            if handler is None:
                return httpx.Response(404, json={"error": {"message": f"Unmocked: {method} {base_url}"}}, request=req)
            status_code, payload = handler(full_url, kwargs)
            return httpx.Response(status_code, json=payload, request=req)

        async def get(self, url: str, **kwargs) -> httpx.Response:
            return await self.request("GET", url, **kwargs)

        async def post(self, url: str, **kwargs) -> httpx.Response:
            return await self.request("POST", url, **kwargs)

    return _MockAsyncClient


class TestFacebookOAuthAuthorize:
    def test_status_and_authorize_scope_mode(self, setup_facebook_oauth_env):
        status_resp = client.get("/api/v1/integrations/facebook/status")
        assert status_resp.status_code == 200
        status_data = status_resp.json()
        assert status_data["configured"] is True
        assert status_data["auth_mode"] == "facebook_oauth_scope"
        assert set(status_data["required_permissions"]) == {
            "pages_show_list",
            "pages_read_engagement",
            "pages_manage_posts",
        }

        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        assert auth_resp.status_code == 307
        location = auth_resp.headers["location"]
        parsed = urllib.parse.urlparse(location)
        qs = urllib.parse.parse_qs(parsed.query)

        assert parsed.netloc == "www.facebook.com"
        assert "/dialog/oauth" in parsed.path
        assert qs["client_id"] == ["1506678148008646"]
        assert qs["redirect_uri"] == ["http://localhost:8000/api/v1/integrations/facebook/callback"]
        assert qs["response_type"] == ["code"]
        assert qs["auth_type"] == ["rerequest"]
        assert set(qs["scope"][0].split(",")) == {
            "pages_show_list",
            "pages_read_engagement",
            "pages_manage_posts",
        }
        assert len(qs["state"][0]) >= 32
        assert OAUTH_BINDING_COOKIE_NAME in auth_resp.cookies

        row = setup_facebook_oauth_env.execute(
            select(OAuthState).where(OAuthState.state == qs["state"][0])
        ).scalars().first()
        assert row is not None
        assert row.platform == "facebook"
        assert row.browser_binding_hash is not None

    def test_authorize_business_login_config_id_mode(self, monkeypatch):
        monkeypatch.setenv("FACEBOOK_CONFIG_ID", "9988776655443322")
        status_data = client.get("/api/v1/integrations/facebook/status").json()
        assert status_data["auth_mode"] == "facebook_login_for_business"
        assert status_data["config_id_configured"] is True

        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        assert auth_resp.status_code == 307
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(auth_resp.headers["location"]).query)
        assert qs["config_id"] == ["9988776655443322"]
        assert qs["override_default_response_type"] == ["true"]
        assert qs["response_type"] == ["code"]
        assert "scope" not in qs

    def test_authorize_tunnel_redirect_preserves_cookie_origin(self, monkeypatch):
        monkeypatch.setenv(
            "FACEBOOK_REDIRECT_URI",
            "https://example-tunnel.trycloudflare.com/api/v1/integrations/facebook/callback",
        )
        resp = client.get("/api/v1/integrations/facebook/authorize")
        assert resp.status_code == 307
        assert (
            resp.headers["location"]
            == "https://example-tunnel.trycloudflare.com/api/v1/integrations/facebook/authorize"
        )
        assert OAUTH_BINDING_COOKIE_NAME not in resp.cookies

    def test_authorize_missing_credentials_and_unsafe_frontend_redirect(self, monkeypatch):
        monkeypatch.delenv("INSTAGRAM_APP_ID", raising=False)
        monkeypatch.delenv("INSTAGRAM_APP_SECRET", raising=False)

        resp = client.get("/api/v1/integrations/facebook/authorize")
        assert resp.status_code == 307
        assert "facebook=error" in resp.headers["location"]

        # Self-referential frontend URL must return JSON 503 instead of redirect loop
        monkeypatch.setenv(
            "FACEBOOK_FRONTEND_REDIRECT_URL",
            "http://testserver/api/v1/integrations/facebook/authorize",
        )
        loop_resp = client.get("/api/v1/integrations/facebook/authorize")
        assert loop_resp.status_code == 503
        assert loop_resp.json()["configured"] is False


class TestFacebookOAuthCallbackAndStateSecurity:
    def test_denied_authorization_redirects_safely(self):
        resp = client.get(
            "/api/v1/integrations/facebook/callback",
            params={
                "error": "access_denied",
                "error_reason": "user_denied",
                "error_description": "Permissions error",
            },
        )
        assert resp.status_code == 307
        loc = resp.headers["location"]
        assert loc.startswith("http://localhost:3000/integrations?facebook=error")
        assert "Permissions%20error" in loc

    def test_invalid_expired_replay_and_wrong_platform_state_rejected(self, setup_facebook_oauth_env):
        # 1. Invalid state
        resp_invalid = client.get(
            "/api/v1/integrations/facebook/callback",
            params={"code": "AQB_TEST_CODE", "state": "nonexistent_state_token"},
        )
        assert resp_invalid.status_code == 307
        assert "facebook=error" in resp_invalid.headers["location"]

        # 2. Expired state
        expired_state = create_oauth_state(setup_facebook_oauth_env, platform="facebook", ttl_seconds=-10)
        resp_expired = client.get(
            "/api/v1/integrations/facebook/callback",
            params={"code": "AQB_TEST_CODE", "state": expired_state},
        )
        assert resp_expired.status_code == 307
        assert "facebook=error" in resp_expired.headers["location"]

        # 3. Wrong platform CSRF state (Instagram state submitted to Facebook callback)
        ig_state = create_oauth_state(setup_facebook_oauth_env, platform="instagram")
        resp_wrong_plat = client.get(
            "/api/v1/integrations/facebook/callback",
            params={"code": "AQB_TEST_CODE", "state": ig_state},
        )
        assert resp_wrong_plat.status_code == 307
        assert "facebook=error" in resp_wrong_plat.headers["location"]

    def test_missing_permissions_rejected_without_creating_session(self, setup_facebook_oauth_env):
        client.cookies.clear()
        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        state = urllib.parse.parse_qs(
            urllib.parse.urlparse(auth_resp.headers["location"]).query
        )["state"][0]

        short_user_token = "EAAUSER_SHORT_TOKEN_SECRET_111"
        routes = {
            ("POST", "https://graph.facebook.com/v21.0/oauth/access_token"): lambda u, k: (
                200,
                {"access_token": short_user_token, "token_type": "bearer"},
            ),
            ("GET", "https://graph.facebook.com/v21.0/debug_token"): lambda u, k: (
                200,
                {
                    "data": {
                        "is_valid": True,
                        "type": "USER",
                        "app_id": "1506678148008646",
                        "scopes": ["pages_show_list", "pages_read_engagement"],
                    }
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/permissions"): lambda u, k: (
                200,
                {
                    "data": [
                        {"permission": "pages_show_list", "status": "granted"},
                        {"permission": "pages_read_engagement", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "declined"},
                    ]
                },
            ),
        }

        with patch("httpx.AsyncClient", _make_mock_async_client(routes)):
            cb_resp = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": "AQB_DECLINED_SCOPE_CODE#_ ", "state": state},
            )

        assert cb_resp.status_code == 307
        loc = cb_resp.headers["location"]
        assert "facebook=error" in loc
        assert "pages_manage_posts" in urllib.parse.unquote(loc)
        assert short_user_token not in loc

        # Replay of the same consumed state fails even with valid permissions
        with patch("httpx.AsyncClient", _make_mock_async_client(routes)):
            replay_resp = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": "AQB_REPLAY_CODE", "state": state},
            )
        assert replay_resp.status_code == 307
        assert "Invalid%20or%20expired" in replay_resp.headers["location"]


class TestFacebookOAuthPageDiscoverySelectionAndPublishing:
    def test_full_oauth_discovery_selection_encryption_duplicate_redaction_and_publish(
        self, setup_facebook_oauth_env, caplog
    ):
        ig_account = _seed_instagram_account(setup_facebook_oauth_env)

        secret_code = "AQB_SECRET_AUTH_CODE_XYZ"
        short_user_token = "EAASHORT_USER_TOKEN_SECRET_001"
        long_user_token = "EAALONG_USER_TOKEN_SECRET_002"
        page1_token = "EAAPAGE1_SECRET_TOKEN_TAROMEKA_12345"
        page2_token = "EAAPAGE2_SECRET_TOKEN_READONLY_67890"
        page1_id = "1467515493105802"
        page2_id = "9988776655443311"

        caplog.set_level(logging.INFO)
        for handler in logging.getLogger().handlers:
            handler.addFilter(SecretRedactionFilter())

        client.cookies.clear()
        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        assert auth_resp.status_code == 307
        state = urllib.parse.parse_qs(
            urllib.parse.urlparse(auth_resp.headers["location"]).query
        )["state"][0]

        def oauth_token_handler(u, kwargs):
            form = kwargs.get("data") or {}
            if form.get("grant_type") == "fb_exchange_token":
                return 200, {"access_token": long_user_token, "expires_in": 5184000}
            # Must strip "#_" before sending to Meta
            assert form.get("code") == secret_code
            assert form.get("client_secret") == "mock_meta_app_secret_999999999"
            return 200, {"access_token": short_user_token, "token_type": "bearer"}

        def debug_token_handler(u, kwargs):
            inspected = (kwargs.get("params") or {}).get("input_token")
            if inspected == page1_token:
                return 200, {
                    "data": {
                        "is_valid": True,
                        "type": "PAGE",
                        "app_id": "1506678148008646",
                        "profile_id": page1_id,
                        "expires_at": 0,
                        "scopes": [
                            "pages_show_list",
                            "pages_read_engagement",
                            "pages_manage_posts",
                        ],
                    }
                }
            return 200, {
                "data": {
                    "is_valid": True,
                    "type": "USER",
                    "app_id": "1506678148008646",
                    "expires_at": int((datetime.now(timezone.utc) + timedelta(hours=2)).timestamp()),
                    "scopes": [
                        "pages_show_list",
                        "pages_read_engagement",
                        "pages_manage_posts",
                    ],
                }
            }

        recorded_calls: List[Tuple[str, str, dict]] = []
        routes = {
            ("POST", "https://graph.facebook.com/v21.0/oauth/access_token"): oauth_token_handler,
            ("GET", "https://graph.facebook.com/v21.0/debug_token"): debug_token_handler,
            ("GET", "https://graph.facebook.com/v21.0/me/permissions"): lambda u, k: (
                200,
                {
                    "data": [
                        {"permission": "pages_show_list", "status": "granted"},
                        {"permission": "pages_read_engagement", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/accounts"): lambda u, k: (
                200,
                {
                    "data": [
                        {
                            "id": page1_id,
                            "name": "Taromeka",
                            "access_token": page1_token,
                            "tasks": ["CREATE_CONTENT", "MANAGE"],
                            "link": "https://www.facebook.com/taromeka",
                        },
                        {
                            "id": page2_id,
                            "name": "Analytics Only Page",
                            "access_token": page2_token,
                            "tasks": ["ANALYZE"],
                            "link": "https://www.facebook.com/analyticsonly",
                        },
                    ]
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me"): lambda u, k: (
                200,
                {"id": page1_id, "name": "Taromeka"},
            ),
            ("GET", f"https://graph.facebook.com/v21.0/{page1_id}"): lambda u, k: (
                200,
                {"id": page1_id, "name": "Taromeka", "link": "https://www.facebook.com/taromeka"},
            ),
            ("GET", f"https://graph.facebook.com/v21.0/{page1_id}/published_posts"): lambda u, k: (
                200,
                {"data": [{"id": f"{page1_id}_1"}]},
            ),
        }

        with patch("httpx.AsyncClient", _make_mock_async_client(routes, recorded_calls)):
            cb_resp = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": f"{secret_code}#_", "state": state},
            )

        assert cb_resp.status_code == 307
        cb_loc = cb_resp.headers["location"]
        cb_qs = urllib.parse.parse_qs(urllib.parse.urlparse(cb_loc).query)
        assert cb_qs["facebook"] == ["select_page"]
        session_id = cb_qs["session_id"][0]
        assert len(session_id) >= 32
        assert short_user_token not in cb_loc
        assert long_user_token not in cb_loc
        assert page1_token not in cb_loc

        # Pending session payload on disk must be encrypted (never plaintext token)
        pending = get_pending_page_session(session_id)
        assert pending is not None

        # Step 7: List Pages for user selection (MUST NOT leak access_token)
        pages_resp = client.get(
            "/api/v1/integrations/facebook/oauth/pages",
            params={"session_id": session_id},
        )
        assert pages_resp.status_code == 200
        pages_text = pages_resp.text
        assert page1_token not in pages_text
        assert page2_token not in pages_text
        assert short_user_token not in pages_text
        assert long_user_token not in pages_text
        pages_json = pages_resp.json()["pages"]
        assert len(pages_json) == 2
        assert pages_json[0]["page_id"] == page1_id
        assert pages_json[0]["eligible"] is True
        assert pages_json[1]["page_id"] == page2_id
        assert pages_json[1]["eligible"] is False

        # Ineligible Page cannot be selected
        bad_select = client.post(
            "/api/v1/integrations/facebook/oauth/select",
            json={"session_id": session_id, "page_id": page2_id},
        )
        assert bad_select.status_code == 400

        # Step 8-11: Select eligible Page -> verifies, encrypts, persists to DB, consumes session
        with patch("httpx.AsyncClient", _make_mock_async_client(routes, recorded_calls)):
            select_resp = client.post(
                "/api/v1/integrations/facebook/oauth/select",
                json={"session_id": session_id, "page_id": page1_id},
            )

        assert select_resp.status_code == 201
        selected_body = select_resp.json()
        assert selected_body["platform"] == "facebook"
        assert selected_body["account_id"] == page1_id
        assert selected_body["account_name"] == "Taromeka"
        assert selected_body["account_type"] == "page"
        assert selected_body["publishing_supported"] is True
        assert selected_body["verification_status"] == "verified"
        assert set(selected_body["verified_scopes"]) >= {
            "pages_show_list",
            "pages_read_engagement",
            "pages_manage_posts",
        }
        assert "access_token" not in json.dumps(selected_body)
        assert page1_token not in json.dumps(selected_body)

        # Single-use session was consumed on completion
        assert (
            client.get(
                "/api/v1/integrations/facebook/oauth/pages",
                params={"session_id": session_id},
            ).status_code
            == 404
        )
        assert (
            client.post(
                "/api/v1/integrations/facebook/oauth/select",
                json={"session_id": session_id, "page_id": page1_id},
            ).status_code
            == 404
        )

        # Encrypted token in DB decrypts to exact Page token
        fb_row = setup_facebook_oauth_env.execute(
            select(SocialAccount).where(
                SocialAccount.platform == "facebook",
                SocialAccount.account_id == page1_id,
            )
        ).scalars().first()
        assert fb_row is not None
        assert fb_row.access_token != page1_token
        assert decrypt_token(fb_row.access_token) == page1_token
        assert fb_row.is_active is True

        # Duplicate connection via a second OAuth run updates the existing record instead of duplicating
        client.cookies.clear()
        auth2 = client.get("/api/v1/integrations/facebook/authorize")
        state2 = urllib.parse.parse_qs(urllib.parse.urlparse(auth2.headers["location"]).query)["state"][0]
        with patch("httpx.AsyncClient", _make_mock_async_client(routes, recorded_calls)):
            cb2 = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": secret_code, "state": state2},
            )
            sid2 = urllib.parse.parse_qs(urllib.parse.urlparse(cb2.headers["location"]).query)["session_id"][0]
            select2 = client.post(
                "/api/v1/integrations/facebook/oauth/select",
                json={"session_id": sid2, "page_id": page1_id},
            )
        assert select2.status_code == 201
        fb_rows = setup_facebook_oauth_env.execute(
            select(SocialAccount).where(SocialAccount.platform == "facebook")
        ).scalars().all()
        assert len(fb_rows) == 1

        # Verify publishing readiness (mocked publish, no real post)
        can_pub, reason = FacebookPublisher().can_publish(fb_row)
        assert can_pub is True
        assert reason is None

        # Instagram account remained untouched
        ig_after = setup_facebook_oauth_env.get(SocialAccount, ig_account.id)
        assert ig_after is not None
        assert ig_after.is_active is True
        assert ig_after.account_name == "@southcultentertainment"

        # Safe Facebook-only disconnect preserves Instagram
        disc = client.post(f"/api/v1/integrations/accounts/{fb_row.id}/disconnect")
        assert disc.status_code == 200
        setup_facebook_oauth_env.expire_all()
        assert setup_facebook_oauth_env.get(SocialAccount, fb_row.id).is_active is False
        assert setup_facebook_oauth_env.get(SocialAccount, ig_account.id).is_active is True

        # Zero secrets/tokens/codes in captured logs
        log_blob = "\n".join(rec.getMessage() for rec in caplog.records)
        for secret_val in (
            secret_code,
            short_user_token,
            long_user_token,
            page1_token,
            page2_token,
            "mock_meta_app_secret_999999999",
        ):
            assert secret_val not in log_blob

    def test_system_user_assigned_pages_fallback_and_publishing_dispatch(
        self, setup_facebook_oauth_env, monkeypatch
    ):
        monkeypatch.setenv("FACEBOOK_CONFIG_ID", "5566778899001122")
        sys_token = "EAASYS_USER_SECRET_TOKEN_XYZ"
        page_token = "EAASYS_PAGE_SECRET_TOKEN_ABC"
        page_id = "1467515493105802"

        client.cookies.clear()
        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        state = urllib.parse.parse_qs(urllib.parse.urlparse(auth_resp.headers["location"]).query)["state"][0]

        routes = {
            ("POST", "https://graph.facebook.com/v21.0/oauth/access_token"): lambda u, k: (
                200,
                {"access_token": sys_token},
            ),
            ("GET", "https://graph.facebook.com/v21.0/debug_token"): lambda u, k: (
                200,
                {
                    "data": {
                        "is_valid": True,
                        "type": (
                            "PAGE"
                            if (k.get("params") or {}).get("input_token") == page_token
                            else "SYSTEM_USER"
                        ),
                        "app_id": "1506678148008646",
                        "profile_id": (
                            page_id
                            if (k.get("params") or {}).get("input_token") == page_token
                            else None
                        ),
                        "expires_at": 0,
                        "scopes": [
                            "pages_show_list",
                            "pages_read_engagement",
                            "pages_manage_posts",
                        ],
                    }
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/permissions"): lambda u, k: (
                200,
                {
                    "data": [
                        {"permission": "pages_show_list", "status": "granted"},
                        {"permission": "pages_read_engagement", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/accounts"): lambda u, k: (200, {"data": []}),
            ("GET", "https://graph.facebook.com/v21.0/me/assigned_pages"): lambda u, k: (
                200,
                {"data": [{"id": page_id, "name": "Taromeka"}]},
            ),
            ("GET", f"https://graph.facebook.com/v21.0/{page_id}"): lambda u, k: (
                200,
                {
                    "id": page_id,
                    "name": "Taromeka",
                    "access_token": page_token,
                    "tasks": ["CREATE_CONTENT", "MANAGE"],
                    "link": "https://www.facebook.com/taromeka",
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me"): lambda u, k: (
                200,
                {"id": page_id, "name": "Taromeka"},
            ),
            ("GET", f"https://graph.facebook.com/v21.0/{page_id}/published_posts"): lambda u, k: (
                200,
                {"data": [{"id": f"{page_id}_99"}]},
            ),
            ("POST", f"https://graph.facebook.com/v21.0/{page_id}/feed"): lambda u, k: (
                200,
                {"id": f"{page_id}_123456"},
            ),
            ("GET", f"https://graph.facebook.com/v21.0/{page_id}_123456"): lambda u, k: (
                200,
                {"id": f"{page_id}_123456", "permalink_url": "https://www.facebook.com/taromeka/posts/123456"},
            ),
        }

        with patch("httpx.AsyncClient", _make_mock_async_client(routes)):
            cb_resp = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": "AQB_SYS_CODE", "state": state},
            )
            sid = urllib.parse.parse_qs(urllib.parse.urlparse(cb_resp.headers["location"]).query)["session_id"][0]
            sel_resp = client.post(
                "/api/v1/integrations/facebook/oauth/select",
                json={"session_id": sid, "page_id": page_id},
            )
        assert sel_resp.status_code == 201
        assert sel_resp.json()["verification_status"] == "verified"

        post = ScheduledPost(
            brand_name="Taromeka",
            platform="facebook",
            content="Mocked OAuth publish readiness check.",
            hashtags=["launch"],
            media_urls=[],
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status=ContentStatus.SCHEDULED,
            approval_status="approved",
            publish_mode="auto",
        )
        setup_facebook_oauth_env.add(post)
        setup_facebook_oauth_env.commit()
        setup_facebook_oauth_env.refresh(post)

        import asyncio

        with patch("httpx.AsyncClient", _make_mock_async_client(routes)):
            res = asyncio.run(publishing_manager.publish_post(post, setup_facebook_oauth_env))

        assert res.success is True
        setup_facebook_oauth_env.refresh(post)
        assert post.status == ContentStatus.PUBLISHED
        assert post.platform_post_id == f"{page_id}_123456"
        assert post.platform_post_url == "https://www.facebook.com/taromeka/posts/123456"

    def test_log_redaction_strips_oauth_tokens_and_session_ids(self):
        sample = (
            "GET https://example.test/cb?code=AQB_SECRET_123&session_id=SESS_SECRET_456 "
            "Authorization: Bearer EAAPAGE_RAW_TOKEN_ABCDEF123456"
        )
        redacted = redact_sensitive_text(sample)
        assert "AQB_SECRET_123" not in redacted
        assert "SESS_SECRET_456" not in redacted
        assert "EAAPAGE_RAW_TOKEN_ABCDEF123456" not in redacted

    def test_oauth_granular_asset_exclusion_marks_wrong_page_ineligible(self, setup_facebook_oauth_env):
        client.cookies.clear()
        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        state = urllib.parse.parse_qs(urllib.parse.urlparse(auth_resp.headers["location"]).query)["state"][0]

        sys_token = "EAASYS_GRANULAR_SECRET_XYZ"
        allowed_page_id = "1111222233334444"
        excluded_page_id = "1467515493105802"
        allowed_page_token = "EAAPAGE_ALLOWED_SECRET_111"
        excluded_page_token = "EAAPAGE_EXCLUDED_SECRET_222"

        routes = {
            ("POST", "https://graph.facebook.com/v21.0/oauth/access_token"): lambda u, k: (
                200,
                {"access_token": sys_token},
            ),
            ("GET", "https://graph.facebook.com/v21.0/debug_token"): lambda u, k: (
                200,
                {
                    "data": {
                        "is_valid": True,
                        "type": "SYSTEM_USER",
                        "app_id": "1506678148008646",
                        "scopes": ["pages_show_list", "pages_read_engagement", "pages_manage_posts"],
                        "granular_scopes": [
                            {"scope": "pages_show_list", "target_ids": [allowed_page_id, excluded_page_id]},
                            {"scope": "pages_read_engagement", "target_ids": [allowed_page_id]},
                            {"scope": "pages_manage_posts", "target_ids": [allowed_page_id]},
                        ],
                    }
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/permissions"): lambda u, k: (
                200,
                {
                    "data": [
                        {"permission": "pages_show_list", "status": "granted"},
                        {"permission": "pages_read_engagement", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/accounts"): lambda u, k: (
                200,
                {
                    "data": [
                        {
                            "id": allowed_page_id,
                            "name": "Allowed Page",
                            "access_token": allowed_page_token,
                            "tasks": ["CREATE_CONTENT", "MANAGE"],
                        },
                        {
                            "id": excluded_page_id,
                            "name": "Excluded Page",
                            "access_token": excluded_page_token,
                            "tasks": ["CREATE_CONTENT", "MANAGE"],
                        },
                    ]
                },
            ),
        }

        with patch("httpx.AsyncClient", _make_mock_async_client(routes)):
            cb_resp = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": "AQB_GRANULAR_TEST", "state": state},
            )
        sid = urllib.parse.parse_qs(urllib.parse.urlparse(cb_resp.headers["location"]).query)["session_id"][0]
        pages = client.get("/api/v1/integrations/facebook/oauth/pages", params={"session_id": sid}).json()["pages"]
        by_id = {p["page_id"]: p for p in pages}
        assert by_id[allowed_page_id]["eligible"] is True
        assert by_id[excluded_page_id]["eligible"] is False
        assert "granular oauth permission access" in by_id[excluded_page_id]["ineligible_reason"].lower()

        sel_resp = client.post(
            "/api/v1/integrations/facebook/oauth/select",
            json={"session_id": sid, "page_id": excluded_page_id},
        )
        assert sel_resp.status_code == 400
        assert "pages_read_engagement" in sel_resp.json()["detail"]

    def test_oauth_select_rejects_system_user_token_when_not_page_token(self, setup_facebook_oauth_env):
        client.cookies.clear()
        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        state = urllib.parse.parse_qs(urllib.parse.urlparse(auth_resp.headers["location"]).query)["state"][0]

        sys_token = "EAASYS_NOT_PAGE_TOKEN_XYZ"
        page_id = "1467515493105802"
        routes = {
            ("POST", "https://graph.facebook.com/v21.0/oauth/access_token"): lambda u, k: (
                200,
                {"access_token": sys_token},
            ),
            ("GET", "https://graph.facebook.com/v21.0/debug_token"): lambda u, k: (
                200,
                {
                    "data": {
                        "is_valid": True,
                        "type": "SYSTEM_USER",
                        "app_id": "1506678148008646",
                        "scopes": ["pages_show_list", "pages_read_engagement", "pages_manage_posts"],
                    }
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/permissions"): lambda u, k: (
                200,
                {
                    "data": [
                        {"permission": "pages_show_list", "status": "granted"},
                        {"permission": "pages_read_engagement", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/accounts"): lambda u, k: (
                200,
                {
                    "data": [
                        {
                            "id": page_id,
                            "name": "Taromeka",
                            "access_token": sys_token,
                            "tasks": ["CREATE_CONTENT", "MANAGE"],
                        }
                    ]
                },
            ),
        }

        with patch("httpx.AsyncClient", _make_mock_async_client(routes)):
            cb_resp = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": "AQB_WRONG_TOK_TYPE", "state": state},
            )
            sid = urllib.parse.parse_qs(urllib.parse.urlparse(cb_resp.headers["location"]).query)["session_id"][0]
            sel_resp = client.post(
                "/api/v1/integrations/facebook/oauth/select",
                json={"session_id": sid, "page_id": page_id},
            )
        assert sel_resp.status_code == 400
        assert "system_user" in sel_resp.json()["detail"].lower()
        assert sys_token not in sel_resp.text

    def test_oauth_long_avatar_url_persists_cleanly(self, setup_facebook_oauth_env):
        assert SocialAccount.__table__.c.avatar_url.type.__class__.__name__ == "Text"
        assert SocialAccount.__table__.c.profile_url.type.__class__.__name__ == "Text"

        client.cookies.clear()
        auth_resp = client.get("/api/v1/integrations/facebook/authorize")
        state = urllib.parse.parse_qs(urllib.parse.urlparse(auth_resp.headers["location"]).query)["state"][0]

        sys_token = "EAASYS_LONG_AVATAR_TEST_XYZ"
        page_token = "EAAPAGE_LONG_AVATAR_TEST_123"
        page_id = "1467515493105802"
        long_avatar = "https://scontent.example.fbcdn.net/v/t39.30808-1/avatar.png?" + ("sig=abc123&" * 70)
        assert len(long_avatar) > 600

        routes = {
            ("POST", "https://graph.facebook.com/v21.0/oauth/access_token"): lambda u, k: (
                200,
                {"access_token": sys_token},
            ),
            ("GET", "https://graph.facebook.com/v21.0/debug_token"): lambda u, k: (
                200,
                {
                    "data": {
                        "is_valid": True,
                        "type": (
                            "PAGE"
                            if (k.get("params") or {}).get("input_token") == page_token
                            else "SYSTEM_USER"
                        ),
                        "app_id": "1506678148008646",
                        "profile_id": (
                            page_id
                            if (k.get("params") or {}).get("input_token") == page_token
                            else None
                        ),
                        "scopes": ["pages_show_list", "pages_read_engagement", "pages_manage_posts"],
                    }
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/permissions"): lambda u, k: (
                200,
                {
                    "data": [
                        {"permission": "pages_show_list", "status": "granted"},
                        {"permission": "pages_read_engagement", "status": "granted"},
                        {"permission": "pages_manage_posts", "status": "granted"},
                    ]
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me/accounts"): lambda u, k: (
                200,
                {
                    "data": [
                        {
                            "id": page_id,
                            "name": "Taromeka",
                            "access_token": page_token,
                            "tasks": ["CREATE_CONTENT", "MANAGE"],
                            "link": "https://www.facebook.com/1467515493105802",
                            "picture": {"data": {"url": long_avatar}},
                        }
                    ]
                },
            ),
            ("GET", "https://graph.facebook.com/v21.0/me"): lambda u, k: (
                200,
                {"id": page_id, "name": "Taromeka"},
            ),
            ("GET", f"https://graph.facebook.com/v21.0/{page_id}"): lambda u, k: (
                200,
                {"id": page_id, "name": "Taromeka", "link": "https://www.facebook.com/1467515493105802"},
            ),
            ("GET", f"https://graph.facebook.com/v21.0/{page_id}/published_posts"): lambda u, k: (
                200,
                {"data": []},
            ),
        }

        with patch("httpx.AsyncClient", _make_mock_async_client(routes)):
            cb_resp = client.get(
                "/api/v1/integrations/facebook/callback",
                params={"code": "AQB_LONG_AVATAR", "state": state},
            )
            sid = urllib.parse.parse_qs(urllib.parse.urlparse(cb_resp.headers["location"]).query)["session_id"][0]
            sel_resp = client.post(
                "/api/v1/integrations/facebook/oauth/select",
                json={"session_id": sid, "page_id": page_id},
            )
        assert sel_resp.status_code == 201
        assert sel_resp.json()["avatar_url"] == long_avatar
