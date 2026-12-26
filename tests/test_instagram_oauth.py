"""
BrandForge AI — Automated Tests for Real Instagram OAuth Flow.

Tests:
- Authorization endpoint generates valid Instagram URL and CSRF state.
- Graceful handling of missing environment variables.
- State validation and single-use consumption to prevent CSRF and replay attacks.
- Stripping of `#_` from authorization code.
- Successful code exchange for short-lived and long-lived tokens with profile fetch.
- At-rest token encryption verification.
- Canceled authorization by user (`error=access_denied`).
- Upstream token exchange failure handling.
- Account disconnection and status update.
"""

from datetime import datetime, timedelta, timezone
import urllib.parse
import uuid
from unittest.mock import AsyncMock, patch
from cryptography.fernet import Fernet
import pytest
from fastapi.testclient import TestClient
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import OAuthState, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.crypto import decrypt_token, encrypt_token
from app.services.instagram_oauth import (
    DEFAULT_INSTAGRAM_FRONTEND_REDIRECT_URL,
    DEFAULT_INSTAGRAM_REDIRECT_URI,
    clean_authorization_code,
    generate_oauth_state,
    get_instagram_config,
    get_instagram_config_status,
    verify_and_consume_state,
)

client = TestClient(app, follow_redirects=False)

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_test_db():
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


@pytest.fixture
def mock_instagram_env(monkeypatch):
    monkeypatch.delenv("INSTAGRAM_CONFIG_ID", raising=False)
    monkeypatch.delenv("INSTAGRAM_SCOPES", raising=False)
    monkeypatch.setenv("INSTAGRAM_APP_ID", "123456789012345")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "super_secret_meta_app_secret_abc123")
    monkeypatch.setenv(
        "INSTAGRAM_REDIRECT_URI",
        "http://localhost:8000/api/v1/integrations/instagram/callback",
    )
    monkeypatch.setenv(
        "INSTAGRAM_FRONTEND_REDIRECT_URL",
        "http://localhost:3000/integrations",
    )
    monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", Fernet.generate_key().decode("utf-8"))


class TestCryptoAndState:
    def test_token_encryption_and_decryption(self):
        raw_token = "IGQVJ_test_secret_access_token_xyz987"
        encrypted = encrypt_token(raw_token)
        assert encrypted != raw_token
        assert raw_token not in encrypted

        decrypted = decrypt_token(encrypted)
        assert decrypted == raw_token

    def test_clean_authorization_code(self):
        assert clean_authorization_code("AQB123#_") == "AQB123"
        assert clean_authorization_code("AQB123") == "AQB123"
        assert clean_authorization_code("") == ""

    def test_state_generation_and_single_use(self, setup_test_db):
        state = generate_oauth_state(db=setup_test_db)
        assert len(state) >= 32
        row = setup_test_db.execute(
            select(OAuthState).where(OAuthState.state == state)
        ).scalars().first()
        assert row is not None
        assert row.platform == "instagram"

        # First verification succeeds and consumes state
        assert verify_and_consume_state(state, db=setup_test_db) is True
        row_after = setup_test_db.execute(
            select(OAuthState).where(OAuthState.state == state)
        ).scalars().first()
        assert row_after is None

        # Replay attempt fails
        assert verify_and_consume_state(state, db=setup_test_db) is False

    def test_expired_state_rejected(self, setup_test_db):
        state = generate_oauth_state(db=setup_test_db)
        row = setup_test_db.execute(
            select(OAuthState).where(OAuthState.state == state)
        ).scalars().first()
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        setup_test_db.add(row)
        setup_test_db.commit()
        assert verify_and_consume_state(state, db=setup_test_db) is False


class TestInstagramAuthorizeEndpoint:
    def test_empty_env_vars_fall_back_to_safe_defaults(self, monkeypatch):
        monkeypatch.setenv("INSTAGRAM_APP_ID", "")
        monkeypatch.setenv("INSTAGRAM_APP_SECRET", "")
        monkeypatch.setenv("INSTAGRAM_REDIRECT_URI", "")
        monkeypatch.setenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "")
        monkeypatch.setenv("INSTAGRAM_SCOPES", "")

        app_id, app_secret, redirect_uri, frontend_url = get_instagram_config()
        assert app_id == ""
        assert app_secret == ""
        assert redirect_uri == DEFAULT_INSTAGRAM_REDIRECT_URI
        assert frontend_url == DEFAULT_INSTAGRAM_FRONTEND_REDIRECT_URL

        status_data = get_instagram_config_status()
        assert status_data["configured"] is False
        assert status_data["app_id_configured"] is False
        assert status_data["app_secret_configured"] is False
        assert status_data["redirect_uri_configured"] is True
        assert status_data["frontend_redirect_url_configured"] is True
        assert "INSTAGRAM_APP_ID" in status_data["missing_fields"]
        assert "INSTAGRAM_APP_SECRET" in status_data["missing_fields"]

    def test_status_endpoints_report_presence_without_exposing_secrets(self, mock_instagram_env):
        res = client.get("/api/v1/integrations/instagram/status")
        assert res.status_code == 200
        data = res.json()
        assert data["configured"] is True
        assert data["app_id_configured"] is True
        assert data["app_secret_configured"] is True
        assert data["missing_fields"] == []
        assert "123456789012345" not in res.text
        assert "super_secret_meta_app_secret_abc123" not in res.text

        app_status = client.get("/api/v1/status")
        assert app_status.status_code == 200
        app_data = app_status.json()
        assert app_data["instagram"]["app_id_configured"] is True
        assert app_data["instagram"]["app_secret_configured"] is True
        assert "123456789012345" not in app_status.text
        assert "super_secret_meta_app_secret_abc123" not in app_status.text

    def test_authorize_missing_env_redirects_with_error(self, monkeypatch):
        monkeypatch.delenv("INSTAGRAM_APP_ID", raising=False)
        monkeypatch.setenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "")
        res = client.get("/api/v1/integrations/instagram/authorize")
        assert res.status_code == 307
        loc = res.headers["location"]
        assert loc.startswith("http://localhost:3000/integrations")
        assert "instagram=error" in loc
        assert "INSTAGRAM_APP_ID" in urllib.parse.unquote(loc)

    def test_authorize_missing_app_secret_redirects_with_error(self, monkeypatch):
        monkeypatch.setenv("INSTAGRAM_APP_ID", "123456789012345")
        monkeypatch.setenv("INSTAGRAM_APP_SECRET", "")
        monkeypatch.setenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "http://localhost:3000/integrations")
        res = client.get("/api/v1/integrations/instagram/authorize")
        assert res.status_code == 307
        loc = res.headers["location"]
        assert loc.startswith("http://localhost:3000/integrations")
        assert "instagram=error" in loc
        assert "INSTAGRAM_APP_SECRET" in urllib.parse.unquote(loc)

    def test_authorize_prevents_self_redirect_loop_when_frontend_url_invalid(self, monkeypatch):
        monkeypatch.delenv("INSTAGRAM_APP_ID", raising=False)
        monkeypatch.setenv(
            "INSTAGRAM_FRONTEND_REDIRECT_URL",
            "http://localhost:8000/api/v1/integrations/instagram/authorize",
        )
        res = client.get("/api/v1/integrations/instagram/authorize")
        assert res.status_code == 503
        data = res.json()
        assert data["configured"] is False
        assert "INSTAGRAM_APP_ID" in data["detail"]
        assert "INSTAGRAM_APP_ID" in data["missing_fields"]

    def test_authorize_success_redirects_to_meta(self, mock_instagram_env, setup_test_db):
        res = client.get("/api/v1/integrations/instagram/authorize")
        assert res.status_code == 307
        loc = res.headers["location"]

        assert loc.startswith("https://www.instagram.com/oauth/authorize?")
        parsed = urllib.parse.urlparse(loc)
        qs = urllib.parse.parse_qs(parsed.query)

        assert qs["client_id"] == ["123456789012345"]
        assert qs["redirect_uri"] == ["http://localhost:8000/api/v1/integrations/instagram/callback"]
        assert qs["response_type"] == ["code"]
        assert "instagram_business_basic" in qs["scope"][0]
        assert "instagram_business_content_publish" in qs["scope"][0]
        assert "state" in qs

        # State is stored in persistent DB store with browser-binding cookie
        state_val = qs["state"][0]
        row = setup_test_db.execute(
            select(OAuthState).where(OAuthState.state == state_val)
        ).scalars().first()
        assert row is not None
        assert row.platform == "instagram"
        assert row.browser_binding_hash is not None
        set_cookie = res.headers.get("set-cookie", "").lower()
        assert "brandforge_oauth_binding=" in set_cookie
        assert "httponly" in set_cookie
        assert "samesite=lax" in set_cookie


class TestInstagramCallbackEndpoint:
    def test_callback_user_denied(self, mock_instagram_env):
        res = client.get(
            "/api/v1/integrations/instagram/callback?error=access_denied&error_reason=user_denied&error_description=The+user+denied+your+request."
        )
        assert res.status_code == 307
        loc = res.headers["location"]
        assert "http://localhost:3000/integrations" in loc
        assert "instagram=error" in loc
        assert "The user denied your request" in urllib.parse.unquote(loc)

    def test_callback_invalid_state_rejected(self, mock_instagram_env):
        res = client.get(
            "/api/v1/integrations/instagram/callback?code=AQB_code&state=invalid_or_fake_state"
        )
        assert res.status_code == 307
        loc = res.headers["location"]
        assert "instagram=error" in loc
        assert "Invalid or expired authorization state" in urllib.parse.unquote(loc)

    def test_callback_missing_code(self, mock_instagram_env, setup_test_db):
        valid_state = generate_oauth_state(db=setup_test_db)
        res = client.get(
            f"/api/v1/integrations/instagram/callback?state={valid_state}"
        )
        assert res.status_code == 307
        loc = res.headers["location"]
        assert "instagram=error" in loc
        assert "Missing authorization code" in urllib.parse.unquote(loc)

    @pytest.mark.anyio
    async def test_callback_success_token_exchange_and_persistence(
        self, mock_instagram_env, setup_test_db
    ):
        valid_state = generate_oauth_state(db=setup_test_db)

        short_lived_response = {
            "access_token": "IGQVJ_short_lived_mock_token_123",
            "user_id": 17841405793187218,
        }
        long_lived_response = {
            "access_token": "IGQVJ_long_lived_mock_token_456_secure",
            "token_type": "bearer",
            "expires_in": 5184000,
        }
        profile_response = {
            "id": "17841405793187218",
            "username": "brandforge_official",
            "account_type": "BUSINESS",
        }

        with patch(
            "app.api.v1.integrations.exchange_code_for_short_lived_token",
            new_callable=AsyncMock,
            return_value=short_lived_response,
        ) as mock_short, patch(
            "app.api.v1.integrations.exchange_for_long_lived_token",
            new_callable=AsyncMock,
            return_value=long_lived_response,
        ) as mock_long, patch(
            "app.api.v1.integrations.fetch_instagram_profile",
            new_callable=AsyncMock,
            return_value=profile_response,
        ) as mock_profile:

            res = client.get(
                f"/api/v1/integrations/instagram/callback?code=AQB_valid_code_123%23_&state={valid_state}"
            )

            assert res.status_code == 307
            loc = res.headers["location"]
            assert "instagram=success" in loc
            assert "@brandforge_official" in urllib.parse.unquote(loc)

            # Check that code was cleaned of '#_'
            mock_short.assert_awaited_once_with("AQB_valid_code_123")
            mock_long.assert_awaited_once_with("IGQVJ_short_lived_mock_token_123")
            mock_profile.assert_awaited_once_with("IGQVJ_long_lived_mock_token_456_secure")

            # Check database persistence
            stmt = select(SocialAccount).where(
                SocialAccount.platform == "instagram",
                SocialAccount.account_id == "17841405793187218",
            )
            account = setup_test_db.execute(stmt).scalars().first()
            assert account is not None
            assert account.account_name == "@brandforge_official"
            assert account.is_active is True
            assert account.profile_url == "https://instagram.com/brandforge_official"
            assert account.token_expires_at is not None

            # Verify token was encrypted at rest (not plaintext)
            assert account.access_token != "IGQVJ_long_lived_mock_token_456_secure"
            decrypted = decrypt_token(account.access_token)
            assert decrypted == "IGQVJ_long_lived_mock_token_456_secure"

    @pytest.mark.anyio
    async def test_callback_business_login_data_array_and_permissions(
        self, mock_instagram_env, setup_test_db
    ):
        valid_state = generate_oauth_state(db=setup_test_db)

        short_lived_response = {
            "data": [
                {
                    "access_token": "IGAA_short_lived_token",
                    "user_id": "1020304050",
                    "permissions": "instagram_business_basic,instagram_business_content_publish",
                }
            ]
        }
        long_lived_response = {
            "access_token": "IGAA_long_lived_token",
            "token_type": "bearer",
            "expires_in": 5183944,
        }
        profile_response = {
            "id": "1020304050",
            "user_id": "17841409999888777",
            "username": "brandforge_biz",
            "account_type": "MEDIA_CREATOR",
        }

        with patch(
            "app.api.v1.integrations.exchange_code_for_short_lived_token",
            new_callable=AsyncMock,
            return_value=short_lived_response,
        ), patch(
            "app.api.v1.integrations.exchange_for_long_lived_token",
            new_callable=AsyncMock,
            return_value=long_lived_response,
        ), patch(
            "app.api.v1.integrations.fetch_instagram_profile",
            new_callable=AsyncMock,
            return_value=profile_response,
        ):
            res = client.get(
                f"/api/v1/integrations/instagram/callback?code=AQBx_code%23_&state={valid_state}"
            )
            assert res.status_code == 307
            assert "instagram=success" in res.headers["location"]

            stmt = select(SocialAccount).where(
                SocialAccount.platform == "instagram",
                SocialAccount.account_id == "17841409999888777",
            )
            account = setup_test_db.execute(stmt).scalars().first()
            assert account is not None
            assert account.account_type == "professional"
            assert account.publishing_supported is True
            assert account.verified_scopes == [
                "instagram_business_basic",
                "instagram_business_content_publish",
            ]

    @pytest.mark.anyio
    async def test_callback_without_publish_permission_disables_auto_publish(
        self, mock_instagram_env, setup_test_db
    ):
        valid_state = generate_oauth_state(db=setup_test_db)

        short_lived_response = {
            "data": [
                {
                    "access_token": "IGAA_short_lived_token",
                    "user_id": "1020304050",
                    "permissions": "instagram_business_basic",
                }
            ]
        }
        long_lived_response = {
            "access_token": "IGAA_long_lived_token",
            "token_type": "bearer",
            "expires_in": 5183944,
        }
        profile_response = {
            "user_id": "17841409999888778",
            "username": "brandforge_readonly",
            "account_type": "BUSINESS",
        }

        with patch(
            "app.api.v1.integrations.exchange_code_for_short_lived_token",
            new_callable=AsyncMock,
            return_value=short_lived_response,
        ), patch(
            "app.api.v1.integrations.exchange_for_long_lived_token",
            new_callable=AsyncMock,
            return_value=long_lived_response,
        ), patch(
            "app.api.v1.integrations.fetch_instagram_profile",
            new_callable=AsyncMock,
            return_value=profile_response,
        ):
            res = client.get(
                f"/api/v1/integrations/instagram/callback?code=AQBx_code&state={valid_state}"
            )
            assert res.status_code == 307
            stmt = select(SocialAccount).where(
                SocialAccount.platform == "instagram",
                SocialAccount.account_id == "17841409999888778",
            )
            account = setup_test_db.execute(stmt).scalars().first()
            assert account is not None
            assert account.verified_scopes == ["instagram_business_basic"]
            assert account.publishing_supported is False

    @pytest.mark.anyio
    async def test_callback_token_exchange_failure(self, mock_instagram_env, setup_test_db):
        valid_state = generate_oauth_state(db=setup_test_db)

        with patch(
            "app.api.v1.integrations.exchange_code_for_short_lived_token",
            new_callable=AsyncMock,
            side_effect=httpx.HTTPStatusError("Bad Request", request=None, response=None),
        ):
            res = client.get(
                f"/api/v1/integrations/instagram/callback?code=bad_code&state={valid_state}"
            )
            assert res.status_code == 307
            loc = res.headers["location"]
            assert "instagram=error" in loc
            assert "Failed to exchange authorization code" in urllib.parse.unquote(loc)

            # Ensure nothing was marked connected in DB
            stmt = select(SocialAccount).where(SocialAccount.platform == "instagram")
            count = len(setup_test_db.execute(stmt).scalars().all())
            assert count == 0

    def test_disconnect_instagram_account(self, mock_instagram_env, setup_test_db):
        account = SocialAccount(
            platform="instagram",
            account_id="17841405793187218",
            account_name="@brandforge_official",
            access_token=encrypt_token("IGQVJ_mock"),
            is_active=True,
        )
        setup_test_db.add(account)
        setup_test_db.commit()
        setup_test_db.refresh(account)

        disc_res = client.post(f"/api/v1/integrations/accounts/{account.id}/disconnect")
        assert disc_res.status_code == 200
        data = disc_res.json()
        assert "Successfully disconnected instagram account" in data["message"]

        # Check DB updated
        setup_test_db.refresh(account)
        assert account.is_active is False


class TestInstagramUnifiedLogin:
    def test_unified_login_authorize_and_tunnel_state(
        self, mock_instagram_env, monkeypatch, setup_test_db
    ):
        monkeypatch.setenv("INSTAGRAM_CONFIG_ID", "2251632666237044")
        monkeypatch.setenv(
            "INSTAGRAM_REDIRECT_URI",
            "https://tunnel-test.trycloudflare.com/api/v1/integrations/instagram/callback",
        )

        status_res = client.get("/api/v1/integrations/instagram/status")
        assert status_res.status_code == 200
        assert status_res.json()["auth_mode"] == "unified_login"
        assert status_res.json()["config_id_configured"] is True

        # Request on a different host redirects to the callback origin BEFORE minting state/cookie,
        # so HttpOnly browser-binding cookie protection is preserved across tunnels.
        hop_res = client.get("/api/v1/integrations/instagram/authorize")
        assert hop_res.status_code == 307
        assert (
            hop_res.headers["location"]
            == "https://tunnel-test.trycloudflare.com/api/v1/integrations/instagram/authorize"
        )
        assert setup_test_db.execute(select(OAuthState)).scalars().all() == []

        # Request arriving on the callback origin mints browser-bound state + Secure HttpOnly cookie.
        res = client.get(
            "/api/v1/integrations/instagram/authorize",
            headers={
                "host": "tunnel-test.trycloudflare.com",
                "x-forwarded-proto": "https",
            },
        )
        assert res.status_code == 307
        loc = res.headers["location"]
        assert loc.startswith("https://www.facebook.com/dialog/oauth?")
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(loc).query)
        assert qs["client_id"] == ["123456789012345"]
        assert qs["config_id"] == ["2251632666237044"]
        assert qs["prompt"] == ["login"]
        assert qs["redirect_uri"] == [
            "https://tunnel-test.trycloudflare.com/api/v1/integrations/instagram/callback"
        ]

        row = setup_test_db.execute(
            select(OAuthState).where(OAuthState.state == qs["state"][0])
        ).scalars().first()
        assert row is not None
        assert row.browser_binding_hash is not None
        set_cookie = res.headers.get("set-cookie", "").lower()
        assert "brandforge_oauth_binding=" in set_cookie
        assert "httponly" in set_cookie
        assert "samesite=lax" in set_cookie
        assert "secure" in set_cookie

    @pytest.mark.anyio
    async def test_fetch_unified_instagram_accounts_uses_debug_token_and_safe_fields(
        self, mock_instagram_env, monkeypatch
    ):
        from app.services.instagram_oauth import fetch_unified_instagram_accounts

        monkeypatch.setenv("INSTAGRAM_CONFIG_ID", "2251632666237044")
        seen_requests = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen_requests.append(request)
            if request.url.path.endswith("/me/assigned_instagram_accounts"):
                assert request.url.params.get("fields") == "id,username"
                assert "access_token" not in request.url.params
                assert request.headers.get("authorization") == "Bearer SUAT_TEST"
                return httpx.Response(
                    200,
                    json={"data": [{"id": "178414001", "username": "unified_acct"}]},
                )
            if request.url.path.endswith("/me"):
                assert request.url.params.get("fields") == "client_business_id"
                return httpx.Response(200, json={"client_business_id": "999888777", "id": "sys1"})
            if request.url.path.endswith("/debug_token"):
                assert request.headers.get("authorization") == "Bearer 123456789012345|super_secret_meta_app_secret_abc123"
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "is_valid": True,
                            "type": "SYSTEM_USER",
                            "scopes": ["instagram_basic"],
                            "granular_scopes": [
                                {"scope": "instagram_content_publish", "target_ids": ["178414001"]}
                            ],
                        }
                    },
                )
            raise AssertionError(f"Unexpected request path: {request.url.path}")

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as mock_client:
            result = await fetch_unified_instagram_accounts("SUAT_TEST", client=mock_client)

        assert result["accounts"] == [{"id": "178414001", "username": "unified_acct"}]
        assert result["client_business_id"] == "999888777"
        assert result["granted_scopes"] == ["instagram_basic", "instagram_content_publish"]
        assert len(seen_requests) == 3

    @pytest.mark.anyio
    async def test_unified_login_callback_saves_assigned_account_and_metadata(
        self, mock_instagram_env, monkeypatch, setup_test_db
    ):
        monkeypatch.setenv("INSTAGRAM_CONFIG_ID", "2251632666237044")
        valid_state = generate_oauth_state(db=setup_test_db)

        with patch(
            "app.api.v1.integrations.exchange_unified_code_for_token",
            new_callable=AsyncMock,
            return_value={"access_token": "EAA_suat_token_123", "token_type": "bearer"},
        ) as mock_exchange, patch(
            "app.api.v1.integrations.fetch_unified_instagram_accounts",
            new_callable=AsyncMock,
            return_value={
                "accounts": [
                    {
                        "id": "17841409999000111",
                        "username": "brandforge_unified",
                        "profile_picture_url": "https://cdn.example.com/pfp.jpg",
                    }
                ],
                "client_business_id": "1691298479050749",
                "granted_scopes": [
                    "instagram_basic",
                    "instagram_content_publish",
                    "instagram_manage_messages",
                ],
            },
        ) as mock_fetch:
            res = client.get(
                f"/api/v1/integrations/instagram/callback?code=AQB_unified%23_&state={valid_state}"
            )
            assert res.status_code == 307
            assert "instagram=success" in res.headers["location"]
            mock_exchange.assert_awaited_once_with("AQB_unified")
            mock_fetch.assert_awaited_once_with("EAA_suat_token_123")

            account = setup_test_db.execute(
                select(SocialAccount).where(
                    SocialAccount.platform == "instagram",
                    SocialAccount.account_id == "17841409999000111",
                )
            ).scalars().first()
            assert account is not None
            assert account.account_name == "@brandforge_unified"
            assert account.account_type == "professional"
            assert account.publishing_supported is True
            assert account.verified_scopes == [
                "instagram_basic",
                "instagram_content_publish",
                "instagram_manage_messages",
            ]
            assert account.metadata_json["auth_mode"] == "unified_login"
            assert account.metadata_json["api_host"] == "https://graph.facebook.com/v21.0"
            assert account.metadata_json["client_business_id"] == "1691298479050749"
            assert decrypt_token(account.access_token) == "EAA_suat_token_123"

            # Verify /integrations/accounts response does not expose access_token
            list_res = client.get("/api/v1/integrations/accounts")
            assert list_res.status_code == 200
            assert "EAA_suat_token_123" not in list_res.text
            assert account.access_token not in list_res.text

    def test_instagram_publisher_uses_unified_graph_host(self):
        from app.services.publisher.instagram import resolve_instagram_graph_base

        unified_acc = SocialAccount(
            platform="instagram",
            account_id="17841409999000111",
            account_name="@brandforge_unified",
            access_token="enc",
            metadata_json={"auth_mode": "unified_login", "api_host": "https://graph.facebook.com/v21.0"},
        )
        legacy_acc = SocialAccount(
            platform="instagram",
            account_id="17841405793187218",
            account_name="@brandforge_official",
            access_token="enc",
        )
        assert resolve_instagram_graph_base(unified_acc) == "https://graph.facebook.com/v21.0"
        assert resolve_instagram_graph_base(legacy_acc) == "https://graph.instagram.com/v21.0"
