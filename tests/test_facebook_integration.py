"""
BrandForge AI — Mocked Tests for Facebook Pages Integration & Publishing.

Covers:
1. Valid Page Access Token verification (debug_token, /me, /{page_id}, /{page_id}/published_posts).
2. Rejection of invalid/expired tokens, USER/SYSTEM_USER tokens, wrong Page IDs, missing permissions, granular Page exclusions, insufficient Page tasks, and failed verification.
3. Encrypted token storage and zero token/secret leakage in logs or API responses.
4. Facebook Page publishing workflow (Authorization header, permalink lookup, status update).
5. Failure handling, uncertain network timeout protection (no blind retry), duplicate-publish protection.
6. Unapproved content blocking and safe disconnect preserving Instagram accounts.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import List, Tuple

from cryptography.fernet import Fernet
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.content_lifecycle import ContentStatus
from app.services.crypto import decrypt_token, encrypt_token
from app.services.log_security import SecretRedactionFilter
from app.services.publisher.facebook import FacebookPublisher
from app.services.publisher.manager import publishing_manager

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)


@pytest.fixture(autouse=True)
def setup_facebook_test_env(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", Fernet.generate_key().decode("utf-8"))
    monkeypatch.setenv("INSTAGRAM_APP_ID", "1506678148008646")
    monkeypatch.setenv("INSTAGRAM_APP_SECRET", "mock_meta_app_secret_000000000000")
    monkeypatch.delenv("FACEBOOK_APP_ID", raising=False)
    monkeypatch.delenv("FACEBOOK_APP_SECRET", raising=False)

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


def _install_mock_async_transport(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    real_async_client = httpx.AsyncClient

    def _patched_async_client(*args, **kwargs):
        kwargs["transport"] = transport
        return real_async_client(*args, **kwargs)

    monkeypatch.setattr("app.services.facebook_page.httpx.AsyncClient", _patched_async_client)


def _valid_fb_connect_payload(page_id: str = "1467515493105802", token: str = "EAA_mock_fb_page_token_secret_12345"):
    return {
        "platform": "facebook",
        "account_name": "Taromeka",
        "account_id": page_id,
        "access_token": token,
        "account_type": "page",
        "publishing_supported": True,
    }


class TestFacebookPageConnectionVerification:
    def test_valid_page_token_verifies_encrypts_and_persists(self, setup_facebook_test_env, monkeypatch, caplog):
        caplog.set_level(logging.INFO)
        raw_token = "EAA_valid_page_token_secret_987654"
        page_id = "1467515493105802"
        calls: List[Tuple[str, str]] = []

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append((request.method, request.url.path))
            if request.url.path.endswith("/debug_token"):
                assert request.headers.get("authorization") == "Bearer 1506678148008646|mock_meta_app_secret_000000000000"
                assert request.url.params.get("input_token") == raw_token
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "app_id": "1506678148008646",
                            "type": "PAGE",
                            "profile_id": page_id,
                            "is_valid": True,
                            "expires_at": 0,
                            "scopes": ["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
                        }
                    },
                )
            if request.url.path.endswith("/me"):
                assert request.headers.get("authorization") == f"Bearer {raw_token}"
                return httpx.Response(200, json={"id": page_id, "name": "Taromeka"})
            if request.url.path.endswith(f"/{page_id}"):
                return httpx.Response(
                    200,
                    json={"id": page_id, "name": "Taromeka", "link": "https://www.facebook.com/TaromekaOfficial"},
                )
            if request.url.path.endswith(f"/{page_id}/published_posts"):
                return httpx.Response(200, json={"data": []})
            raise AssertionError(f"Unexpected URL: {request.url}")

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(page_id=page_id, token=raw_token),
        )
        assert res.status_code == 201
        body = res.json()
        assert body["platform"] == "facebook"
        assert body["account_name"] == "Taromeka"
        assert body["account_id"] == page_id
        assert body["account_type"] == "page"
        assert body["publishing_supported"] is True
        assert body["verification_status"] == "verified"
        assert body["token_type"] == "PAGE"
        assert body["missing_permissions"] == []
        assert set(body["verified_scopes"]) == {"pages_manage_posts", "pages_read_engagement", "pages_show_list"}
        assert "access_token" not in body
        assert "refresh_token" not in body
        assert raw_token not in res.text

        # Verify encrypted storage in DB
        stored = setup_facebook_test_env.execute(
            select(SocialAccount).where(SocialAccount.platform == "facebook")
        ).scalars().first()
        assert stored is not None
        assert stored.access_token != raw_token
        assert decrypt_token(stored.access_token) == raw_token
        assert stored.metadata_json["verification_status"] == "verified"

        # Verify /integrations/accounts and /integrations/facebook/status leak nothing
        list_res = client.get("/api/v1/integrations/accounts")
        assert list_res.status_code == 200
        assert raw_token not in list_res.text
        assert "mock_meta_app_secret" not in list_res.text

        status_res = client.get("/api/v1/integrations/facebook/status")
        assert status_res.status_code == 200
        assert status_res.json()["app_id_configured"] is True
        assert status_res.json()["app_secret_configured"] is True
        assert raw_token not in status_res.text
        assert "mock_meta_app_secret" not in status_res.text

        # Verify no secret or token leaked into logs
        assert raw_token not in caplog.text
        assert "mock_meta_app_secret" not in caplog.text
        assert len(calls) == 4

    def test_invalid_token_rejected_and_not_saved(self, setup_facebook_test_env, monkeypatch, caplog):
        raw_token = "EAA_invalid_token_should_never_leak_111"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"data": {"is_valid": False, "error": {"message": f"Invalid OAuth access token {raw_token}"}}},
            )

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(token=raw_token),
        )
        assert res.status_code == 400
        assert "invalid or expired" in res.json()["detail"].lower()
        assert raw_token not in res.text
        assert raw_token not in caplog.text

        count = setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count()
        assert count == 0

    def test_user_token_rejected_not_page_token(self, setup_facebook_test_env, monkeypatch):
        raw_token = "EAA_user_access_token_not_page_222"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "app_id": "1506678148008646",
                        "type": "USER",
                        "is_valid": True,
                        "scopes": ["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
                    }
                },
            )

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(token=raw_token),
        )
        assert res.status_code == 400
        assert "not a facebook page access token" in res.json()["detail"].lower()
        assert setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count() == 0

    def test_missing_permissions_rejected(self, setup_facebook_test_env, monkeypatch):
        raw_token = "EAA_missing_perm_page_token_333"
        page_id = "1467515493105802"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "app_id": "1506678148008646",
                        "type": "PAGE",
                        "profile_id": page_id,
                        "is_valid": True,
                        "scopes": ["pages_show_list"],
                    }
                },
            )

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(page_id=page_id, token=raw_token),
        )
        assert res.status_code == 400
        detail = res.json()["detail"]
        assert "pages_manage_posts" in detail
        assert "pages_read_engagement" in detail
        assert setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count() == 0

    def test_wrong_page_id_rejected(self, setup_facebook_test_env, monkeypatch):
        raw_token = "EAA_other_page_token_444"
        entered_page_id = "1467515493105802"
        actual_page_id = "9999999999999999"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "app_id": "1506678148008646",
                        "type": "PAGE",
                        "profile_id": actual_page_id,
                        "is_valid": True,
                        "scopes": ["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
                    }
                },
            )

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(page_id=entered_page_id, token=raw_token),
        )
        assert res.status_code == 400
        assert "wrong page id" in res.json()["detail"].lower()
        assert setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count() == 0

    def test_insufficient_page_access_rejected(self, setup_facebook_test_env, monkeypatch):
        raw_token = "EAA_insufficient_access_token_555"
        page_id = "1467515493105802"

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/debug_token"):
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "app_id": "1506678148008646",
                            "type": "PAGE",
                            "profile_id": page_id,
                            "is_valid": True,
                            "scopes": ["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
                        }
                    },
                )
            if request.url.path.endswith("/me"):
                return httpx.Response(200, json={"id": page_id, "name": "Taromeka"})
            if request.url.path.endswith(f"/{page_id}"):
                return httpx.Response(200, json={"id": page_id, "name": "Taromeka"})
            if request.url.path.endswith(f"/{page_id}/published_posts"):
                return httpx.Response(
                    403,
                    json={"error": {"message": "(#200) Subject does not have permission to perform this action on the Page"}},
                )
            raise AssertionError(f"Unexpected URL: {request.url}")

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(page_id=page_id, token=raw_token),
        )
        assert res.status_code == 400
        assert "insufficient page access" in res.json()["detail"].lower()
        assert setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count() == 0

    def test_system_user_token_rejected_as_wrong_token_type(self, setup_facebook_test_env, monkeypatch):
        raw_token = "EAASYS_WRONG_TOKEN_TYPE_666"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "app_id": "1506678148008646",
                        "type": "SYSTEM_USER",
                        "is_valid": True,
                        "scopes": ["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
                    }
                },
            )

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(token=raw_token),
        )
        assert res.status_code == 400
        detail = res.json()["detail"].lower()
        assert "system_user" in detail
        assert "not a facebook page access token" in detail
        assert raw_token not in res.text
        assert setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count() == 0

    def test_granular_scope_wrong_page_asset_rejected(self, setup_facebook_test_env, monkeypatch):
        raw_token = "EAAPAGE_GRANULAR_OTHER_ASSET_777"
        requested_page_id = "1467515493105802"
        authorized_other_page_id = "9999999999999999"

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "data": {
                        "app_id": "1506678148008646",
                        "type": "PAGE",
                        "profile_id": requested_page_id,
                        "is_valid": True,
                        "scopes": ["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
                        "granular_scopes": [
                            {"scope": "pages_read_engagement", "target_ids": [authorized_other_page_id]},
                            {"scope": "pages_manage_posts", "target_ids": [authorized_other_page_id]},
                            {"scope": "pages_show_list", "target_ids": [requested_page_id]},
                        ],
                    }
                },
            )

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(page_id=requested_page_id, token=raw_token),
        )
        assert res.status_code == 400
        detail = res.json()["detail"]
        assert "granular asset access" in detail.lower()
        assert "pages_read_engagement" in detail
        assert "pages_manage_posts" in detail
        assert raw_token not in res.text
        assert setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count() == 0

    def test_published_posts_error_10_fails_verification_with_diagnostic(self, setup_facebook_test_env, monkeypatch):
        raw_token = "EAAPAGE_ERR10_PUBLISHED_POSTS_888"
        page_id = "1467515493105802"

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.path.endswith("/debug_token"):
                return httpx.Response(
                    200,
                    json={
                        "data": {
                            "app_id": "1506678148008646",
                            "type": "PAGE",
                            "profile_id": page_id,
                            "is_valid": True,
                            "scopes": ["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
                        }
                    },
                )
            if request.url.path.endswith("/me"):
                return httpx.Response(200, json={"id": page_id, "name": "Taromeka"})
            if request.url.path.endswith(f"/{page_id}"):
                return httpx.Response(200, json={"id": page_id, "name": "Taromeka"})
            if request.url.path.endswith(f"/{page_id}/published_posts"):
                return httpx.Response(
                    400,
                    json={
                        "error": {
                            "code": 10,
                            "type": "OAuthException",
                            "message": "(#10) This endpoint requires the 'pages_read_engagement' permission or the 'Page Public Content Access' feature.",
                        }
                    },
                )
            raise AssertionError(f"Unexpected URL: {request.url}")

        _install_mock_async_transport(monkeypatch, handler)

        res = client.post(
            "/api/v1/integrations/accounts/connect",
            json=_valid_fb_connect_payload(page_id=page_id, token=raw_token),
        )
        assert res.status_code == 400
        detail = res.json()["detail"]
        assert "pages_read_engagement" in detail
        assert f"/{page_id}/published_posts" in detail
        assert raw_token not in res.text
        assert setup_facebook_test_env.query(SocialAccount).filter(SocialAccount.platform == "facebook").count() == 0


class TestFacebookPublishingWorkflow:
    def _create_verified_fb_account(self, db, raw_token: str = "EAA_fb_publish_token_777") -> SocialAccount:
        acc = SocialAccount(
            platform="facebook",
            account_name="Taromeka",
            account_id="1467515493105802",
            access_token=encrypt_token(raw_token),
            account_type="page",
            publishing_supported=True,
            verified_scopes=["pages_manage_posts", "pages_read_engagement", "pages_show_list"],
            metadata_json={
                "auth_mode": "page_token",
                "api_host": "https://graph.facebook.com/v21.0",
                "verification_status": "verified",
                "token_type": "PAGE",
            },
            is_active=True,
        )
        db.add(acc)
        db.commit()
        db.refresh(acc)
        return acc

    @pytest.mark.anyio
    async def test_mocked_facebook_publishing_saves_post_id_permalink_and_blocks_duplicate(
        self, setup_facebook_test_env, monkeypatch
    ):
        raw_token = "EAA_fb_publish_token_secret_888"
        acc = self._create_verified_fb_account(setup_facebook_test_env, raw_token=raw_token)
        post = ScheduledPost(
            brand_name="BrandForge AI",
            platform="facebook",
            headline="Launch Update",
            content="Automated Facebook Page publishing verification.",
            hashtags=["BrandForgeAI"],
            scheduled_time=datetime.now(timezone.utc) + timedelta(minutes=5),
            status=ContentStatus.SCHEDULED.value,
            approval_status="approved",
            publish_mode="auto",
            social_account_id=acc.id,
        )
        setup_facebook_test_env.add(post)
        setup_facebook_test_env.commit()
        setup_facebook_test_env.refresh(post)

        publish_calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal publish_calls
            assert request.headers.get("authorization") == f"Bearer {raw_token}"
            assert "access_token" not in request.url.params
            if request.method == "POST" and request.url.path.endswith("/1467515493105802/feed"):
                publish_calls += 1
                assert b"access_token=" not in request.content
                return httpx.Response(200, json={"id": "1467515493105802_999001"})
            if request.method == "GET" and request.url.path.endswith("/1467515493105802_999001"):
                return httpx.Response(
                    200,
                    json={
                        "id": "1467515493105802_999001",
                        "permalink_url": "https://www.facebook.com/1467515493105802/posts/999001",
                    },
                )
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")

        transport = httpx.MockTransport(handler)
        real_async_client = httpx.AsyncClient
        monkeypatch.setattr(
            "app.services.publisher.facebook.httpx.AsyncClient",
            lambda *a, **kw: real_async_client(*a, transport=transport, **kw),
        )

        res1 = await publishing_manager.publish_post(post, setup_facebook_test_env)
        assert res1.success is True
        assert res1.platform_post_id == "1467515493105802_999001"
        assert res1.platform_post_url == "https://www.facebook.com/1467515493105802/posts/999001"
        assert publish_calls == 1

        setup_facebook_test_env.refresh(post)
        assert post.status == "published"
        assert post.publication_method == "automated"
        assert post.platform_post_id == "1467515493105802_999001"

        # Duplicate publish attempt must be refused without calling Meta again
        res2 = await publishing_manager.publish_post(post, setup_facebook_test_env)
        assert res2.error_message == "Post is already published."
        assert publish_calls == 1

    @pytest.mark.anyio
    async def test_failed_and_uncertain_timeout_publishing_never_retries(
        self, setup_facebook_test_env, monkeypatch, caplog
    ):
        raw_token = "EAA_fb_fail_token_secret_999"
        acc = self._create_verified_fb_account(setup_facebook_test_env, raw_token=raw_token)
        post = ScheduledPost(
            brand_name="BrandForge AI",
            platform="facebook",
            content="Timeout test post",
            scheduled_time=datetime.now(timezone.utc) + timedelta(minutes=5),
            status=ContentStatus.SCHEDULED.value,
            approval_status="approved",
            publish_mode="auto",
            social_account_id=acc.id,
        )
        setup_facebook_test_env.add(post)
        setup_facebook_test_env.commit()
        setup_facebook_test_env.refresh(post)

        # Attach SecretRedactionFilter to capture logs safely
        logger = logging.getLogger("app.services.publisher.facebook")
        flt = SecretRedactionFilter()
        logger.addFilter(flt)

        post_attempts = 0

        def timeout_handler(request: httpx.Request) -> httpx.Response:
            nonlocal post_attempts
            post_attempts += 1
            raise httpx.ReadTimeout(f"Read timed out calling {request.url}?access_token={raw_token}")

        transport = httpx.MockTransport(timeout_handler)
        real_async_client = httpx.AsyncClient
        monkeypatch.setattr(
            "app.services.publisher.facebook.httpx.AsyncClient",
            lambda *a, **kw: real_async_client(*a, transport=transport, **kw),
        )

        res = await publishing_manager.publish_post(post, setup_facebook_test_env)
        assert res.success is False
        assert post_attempts == 1  # Never blindly retries
        assert "uncertain" in (res.error_message or "").lower()
        assert raw_token not in (res.error_message or "")
        assert raw_token not in caplog.text

        setup_facebook_test_env.refresh(post)
        assert post.status == "failed"
        assert post.platform_post_id is None

    @pytest.mark.anyio
    async def test_unapproved_content_blocked_and_safe_disconnect_preserves_instagram(
        self, setup_facebook_test_env
    ):
        ig_acc = SocialAccount(
            platform="instagram",
            account_name="@southcultentertainment",
            account_id="17841416426825401",
            access_token=encrypt_token("EAA_ig_keep_intact"),
            account_type="professional",
            publishing_supported=True,
            is_active=True,
        )
        fb_acc = self._create_verified_fb_account(setup_facebook_test_env)
        setup_facebook_test_env.add(ig_acc)
        setup_facebook_test_env.commit()

        unapproved = ScheduledPost(
            brand_name="BrandForge AI",
            platform="facebook",
            content="Unapproved Facebook post",
            scheduled_time=datetime.now(timezone.utc) + timedelta(minutes=5),
            status=ContentStatus.SCHEDULED.value,
            approval_status="pending",
            publish_mode="auto",
            social_account_id=fb_acc.id,
        )
        setup_facebook_test_env.add(unapproved)
        setup_facebook_test_env.commit()

        res_unapproved = await publishing_manager.publish_post(unapproved, setup_facebook_test_env)
        assert res_unapproved.success is False
        assert "approved" in (res_unapproved.error_message or "").lower()

        api_unapproved = client.post(f"/api/v1/content/posts/{unapproved.id}/publish")
        assert api_unapproved.status_code == 400
        assert "approved" in api_unapproved.json()["detail"].lower()

        # Disconnect Facebook safely -> Instagram stays active & untouched
        disc = client.post(f"/api/v1/integrations/accounts/{fb_acc.id}/disconnect")
        assert disc.status_code == 200

        setup_facebook_test_env.refresh(fb_acc)
        setup_facebook_test_env.refresh(ig_acc)
        assert fb_acc.is_active is False
        assert fb_acc.access_token == ""
        assert ig_acc.is_active is True
        assert decrypt_token(ig_acc.access_token) == "EAA_ig_keep_intact"
