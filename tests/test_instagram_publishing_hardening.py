"""
BrandForge AI — Mocked Tests for Hardened Instagram Publishing & Secret-Safe Logging.

Covers:
1. Container processing transitions (IN_PROGRESS -> FINISHED) and configurable polling.
2. Successful polling, publishing, and actual permalink retrieval.
3. Container ERROR and HTTP failure handling (never publishes unfinished containers).
4. Bounded timeout handling when container stays IN_PROGRESS.
5. EXPIRED container handling (never publishes expired containers).
6. Permalink retrieval failure after successful publishing preserves published state & media ID.
7. Duplicate publishing prevention after successful publish.
8. Secret-safe logging (no access_token, client_secret, Bearer, code, or cookie leaks).
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import List, Tuple

from cryptography.fernet import Fernet
import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.database.models import ScheduledPost, SocialAccount
from app.services.content_lifecycle import ContentStatus
from app.services.crypto import encrypt_token
from app.services.log_security import SecretRedactionFilter, redact_sensitive_text, sanitize_exception_message
from app.services.publisher.instagram import InstagramPublisher
from app.services.publisher.manager import publishing_manager

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture
def db_session(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", Fernet.generate_key().decode("utf-8"))
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


def _create_ig_account(db, raw_token: str = "EAA_secret_test_token_1234567890") -> SocialAccount:
    acc = SocialAccount(
        platform="instagram",
        account_name="@brandforge_pro",
        account_id="17841400000001",
        access_token=encrypt_token(raw_token),
        account_type="professional",
        publishing_supported=True,
        verified_scopes=["instagram_basic", "instagram_content_publish"],
        metadata_json={
            "auth_mode": "unified_login",
            "api_host": "https://graph.facebook.com/v21.0",
        },
        is_active=True,
    )
    db.add(acc)
    db.commit()
    db.refresh(acc)
    return acc


def _create_ig_post(db, account_id=None) -> ScheduledPost:
    post = ScheduledPost(
        brand_name="BrandForge AI",
        platform="instagram",
        content="Testing BrandForge AI automated Instagram publishing.",
        hashtags=["#BrandForgeAI", "#AutomationTest"],
        media_urls=["https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?w=1080&fm=jpg"],
        scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
        status=ContentStatus.SCHEDULED.value,
        approval_status="approved",
        publish_mode="auto",
        social_account_id=account_id,
    )
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


class TestInstagramContainerPollingAndPermalink:
    @pytest.mark.anyio
    async def test_container_transitions_in_progress_to_finished_then_publishes_with_permalink(
        self, db_session, monkeypatch
    ):
        monkeypatch.setenv("INSTAGRAM_CONTAINER_POLL_INTERVAL_SECONDS", "0.0")
        monkeypatch.setenv("INSTAGRAM_CONTAINER_POLL_TIMEOUT_SECONDS", "2.0")

        raw_token = "EAA_live_like_mock_token_xyz987654"
        acc = _create_ig_account(db_session, raw_token=raw_token)
        post = _create_ig_post(db_session, account_id=acc.id)

        calls: List[Tuple[str, str]] = []
        status_sequence = iter(["IN_PROGRESS", "IN_PROGRESS", "FINISHED"])

        def handler(request: httpx.Request) -> httpx.Response:
            calls.append((request.method, request.url.path))
            # Verify bearer auth is used and token is never passed in query string
            assert request.headers.get("authorization") == f"Bearer {raw_token}"
            assert "access_token" not in request.url.params

            if request.method == "POST" and request.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "creation_101"})
            if request.method == "GET" and request.url.path.endswith("/creation_101"):
                assert request.url.params.get("fields") == "status_code"
                return httpx.Response(200, json={"id": "creation_101", "status_code": next(status_sequence)})
            if request.method == "POST" and request.url.path.endswith("/media_publish"):
                return httpx.Response(200, json={"id": "17900000000000888"})
            if request.method == "GET" and request.url.path.endswith("/17900000000000888"):
                assert request.url.params.get("fields") == "id,permalink"
                return httpx.Response(
                    200,
                    json={
                        "id": "17900000000000888",
                        "permalink": "https://www.instagram.com/p/DRealShortCode1/",
                    },
                )
            return httpx.Response(404, json={"error": {"message": "Unexpected path"}})

        pub = InstagramPublisher()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            res = await pub.publish(post, acc, client=mock_client)

        assert res.success is True
        assert res.platform_post_id == "17900000000000888"
        assert res.platform_post_url == "https://www.instagram.com/p/DRealShortCode1/"
        assert calls == [
            ("POST", "/v21.0/17841400000001/media"),
            ("GET", "/v21.0/creation_101"),
            ("GET", "/v21.0/creation_101"),
            ("GET", "/v21.0/creation_101"),
            ("POST", "/v21.0/17841400000001/media_publish"),
            ("GET", "/v21.0/17900000000000888"),
        ]

    @pytest.mark.anyio
    async def test_container_error_aborts_without_publishing(self, db_session):
        acc = _create_ig_account(db_session)
        post = _create_ig_post(db_session, account_id=acc.id)
        publish_called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal publish_called
            if request.method == "POST" and request.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "creation_err"})
            if request.method == "GET" and request.url.path.endswith("/creation_err"):
                return httpx.Response(200, json={"id": "creation_err", "status_code": "ERROR", "status": "Invalid aspect ratio"})
            if request.method == "POST" and request.url.path.endswith("/media_publish"):
                publish_called = True
                return httpx.Response(200, json={"id": "should_never_happen"})
            return httpx.Response(404)

        pub = InstagramPublisher()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            res = await pub.publish(
                post,
                acc,
                client=mock_client,
                poll_interval_seconds=0.0,
                poll_timeout_seconds=1.0,
            )

        assert res.success is False
        assert publish_called is False
        assert "ERROR" in (res.error_message or "")
        assert "not published" in (res.error_message or "").lower()

    @pytest.mark.anyio
    async def test_container_status_http_failure_aborts_without_publishing(self, db_session):
        acc = _create_ig_account(db_session)
        post = _create_ig_post(db_session, account_id=acc.id)
        publish_called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal publish_called
            if request.method == "POST" and request.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "creation_http_err"})
            if request.method == "GET" and request.url.path.endswith("/creation_http_err"):
                return httpx.Response(500, json={"error": {"message": "Meta temporary failure"}})
            if request.method == "POST" and request.url.path.endswith("/media_publish"):
                publish_called = True
                return httpx.Response(200, json={"id": "should_never_happen"})
            return httpx.Response(404)

        pub = InstagramPublisher()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            res = await pub.publish(
                post,
                acc,
                client=mock_client,
                poll_interval_seconds=0.0,
                poll_timeout_seconds=1.0,
            )

        assert res.success is False
        assert publish_called is False
        assert "Container Status Check Failed" in (res.error_message or "")

    @pytest.mark.anyio
    async def test_container_expired_aborts_without_publishing(self, db_session):
        acc = _create_ig_account(db_session)
        post = _create_ig_post(db_session, account_id=acc.id)
        publish_called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal publish_called
            if request.method == "POST" and request.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "creation_exp"})
            if request.method == "GET" and request.url.path.endswith("/creation_exp"):
                return httpx.Response(200, json={"id": "creation_exp", "status_code": "EXPIRED"})
            if request.method == "POST" and request.url.path.endswith("/media_publish"):
                publish_called = True
                return httpx.Response(200, json={"id": "should_never_happen"})
            return httpx.Response(404)

        pub = InstagramPublisher()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            res = await pub.publish(
                post,
                acc,
                client=mock_client,
                poll_interval_seconds=0.0,
                poll_timeout_seconds=1.0,
            )

        assert res.success is False
        assert publish_called is False
        assert "EXPIRED" in (res.error_message or "")

    @pytest.mark.anyio
    async def test_container_polling_timeout_aborts_without_publishing(self, db_session):
        acc = _create_ig_account(db_session)
        post = _create_ig_post(db_session, account_id=acc.id)
        publish_called = False
        poll_count = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal publish_called, poll_count
            if request.method == "POST" and request.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "creation_slow"})
            if request.method == "GET" and request.url.path.endswith("/creation_slow"):
                poll_count += 1
                return httpx.Response(200, json={"id": "creation_slow", "status_code": "IN_PROGRESS"})
            if request.method == "POST" and request.url.path.endswith("/media_publish"):
                publish_called = True
                return httpx.Response(200, json={"id": "should_never_happen"})
            return httpx.Response(404)

        pub = InstagramPublisher()
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            res = await pub.publish(
                post,
                acc,
                client=mock_client,
                poll_interval_seconds=0.02,
                poll_timeout_seconds=0.05,
            )

        assert res.success is False
        assert publish_called is False
        assert poll_count >= 1
        assert "Timed out" in (res.error_message or "")

    @pytest.mark.anyio
    async def test_permalink_lookup_failure_still_marks_post_published_and_prevents_duplicates(
        self, db_session, monkeypatch
    ):
        monkeypatch.setenv("INSTAGRAM_CONTAINER_POLL_INTERVAL_SECONDS", "0.0")
        monkeypatch.setenv("INSTAGRAM_CONTAINER_POLL_TIMEOUT_SECONDS", "1.0")

        acc = _create_ig_account(db_session)
        post = _create_ig_post(db_session, account_id=acc.id)
        publish_calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal publish_calls
            if request.method == "POST" and request.url.path.endswith("/media"):
                return httpx.Response(200, json={"id": "creation_ok"})
            if request.method == "GET" and request.url.path.endswith("/creation_ok"):
                return httpx.Response(200, json={"id": "creation_ok", "status_code": "FINISHED"})
            if request.method == "POST" and request.url.path.endswith("/media_publish"):
                publish_calls += 1
                return httpx.Response(200, json={"id": "179888777666"})
            if request.method == "GET" and request.url.path.endswith("/179888777666"):
                # Simulate temporary Graph API error when retrieving permalink
                return httpx.Response(500, json={"error": {"message": "Permalink unavailable"}})
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            first_result = await publishing_manager.publish_post(post, db_session, client=mock_client)
            second_result = await publishing_manager.publish_post(post, db_session, client=mock_client)

        db_session.refresh(post)
        assert first_result.success is True
        assert first_result.platform_post_id == "179888777666"
        # Never fabricate instagram.com/p/{numeric_media_id}
        assert first_result.platform_post_url is None
        assert post.status == ContentStatus.PUBLISHED.value
        assert post.publication_method == "automated"
        assert post.published_at is not None
        assert post.platform_post_id == "179888777666"
        assert post.platform_post_url is None

        # Duplicate publish attempt must not hit Instagram API again
        assert publish_calls == 1
        assert "already published" in (second_result.error_message or "").lower()

    @pytest.mark.anyio
    async def test_failed_post_with_existing_platform_post_id_refuses_duplicate_retry(self, db_session):
        acc = _create_ig_account(db_session)
        post = ScheduledPost(
            brand_name="BrandForge AI",
            platform="instagram",
            content="Partial recovery guard test post.",
            media_urls=["https://images.unsplash.com/photo-1618005182384-a83a8bd57fbe?w=1080&fm=jpg"],
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status=ContentStatus.FAILED.value,
            approval_status="approved",
            publish_mode="auto",
            platform_post_id="179999888777",
            social_account_id=acc.id,
        )
        db_session.add(post)
        db_session.commit()
        db_session.refresh(post)

        called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(200, json={"id": "should_never_call"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as mock_client:
            res = await publishing_manager.publish_post(post, db_session, client=mock_client)

        assert res.success is False
        assert called is False
        assert "duplicate publish" in (res.error_message or "").lower()
        assert "179999888777" in (res.error_message or "")


class TestSecretSafeLogging:
    def test_redaction_filter_scrubs_tokens_secrets_codes_cookies_and_bearer(self, caplog):
        test_logger = logging.getLogger("brandforge.security.test")
        test_logger.addFilter(SecretRedactionFilter())

        raw_token = "EAABwzLixnjYBAK_secret_access_token_abcdef"
        raw_secret = "super_meta_app_secret_987654"
        raw_code = "AQB_auth_code_secret_12345"
        raw_cookie = "browser_nonce_cookie_secret_999"

        with caplog.at_level(logging.INFO, logger="brandforge.security.test"):
            test_logger.info(
                'GET /api/v1/integrations/instagram/callback?code=%s&state=xyz&access_token=%s&client_secret=%s',
                raw_code,
                raw_token,
                raw_secret,
            )
            test_logger.info(
                '%s - "%s %s HTTP/%s" %d',
                "172.19.0.1:59432",
                "GET",
                f"/api/v1/integrations/instagram/callback?code={raw_code}&state=state_secret_999&next=https%3A%2F%2Flocalhost",
                "1.1",
                307,
            )
            test_logger.info("Headers Authorization: Bearer %s Cookie: brandforge_oauth_binding=%s", raw_token, raw_cookie)

        joined = "\n".join(rec.getMessage() for rec in caplog.records)
        assert raw_token not in joined
        assert raw_secret not in joined
        assert raw_code not in joined
        assert raw_cookie not in joined
        assert "state_secret_999" not in joined
        assert "access_token=[REDACTED]" in joined
        assert "client_secret=[REDACTED]" in joined
        assert "code=[REDACTED]" in joined
        assert "state=[REDACTED]" in joined
        assert "Bearer [REDACTED]" in joined
        assert "brandforge_oauth_binding=[REDACTED]" in joined

    def test_uvicorn_access_formatter_compatibility(self):
        from uvicorn.logging import AccessFormatter

        record = logging.LogRecord(
            name="uvicorn.access",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg='%s - "%s %s HTTP/%s" %d',
            args=(
                "172.19.0.1:59432",
                "GET",
                "/api/v1/integrations/instagram/callback?code=AQB_secret_code_123&state=csrf_state_456",
                "1.1",
                307,
            ),
            exc_info=None,
        )
        assert SecretRedactionFilter().filter(record) is True
        formatted = AccessFormatter('%(levelprefix)s %(client_addr)s - "%(request_line)s" %(status_code)s').format(record)
        assert "AQB_secret_code_123" not in formatted
        assert "csrf_state_456" not in formatted
        assert "code=[REDACTED]" in formatted
        assert "state=[REDACTED]" in formatted

    def test_sanitize_exception_message_strips_credentials(self):
        exc = RuntimeError(
            "Request failed for https://graph.facebook.com/v21.0/me?access_token=EAA_top_secret_token_999999&client_secret=my_secret"
        )
        safe = sanitize_exception_message(exc)
        assert "EAA_top_secret_token_999999" not in safe
        assert "my_secret" not in safe
        assert "access_token=[REDACTED]" in safe
        assert "client_secret=[REDACTED]" in safe

    @pytest.mark.anyio
    async def test_instagram_publisher_never_logs_decrypted_token_on_network_exception(
        self, db_session, caplog
    ):
        raw_token = "EAA_never_appear_in_logs_1234567890"
        acc = _create_ig_account(db_session, raw_token=raw_token)
        post = _create_ig_post(db_session, account_id=acc.id)

        def failing_handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(
                f"Failed connecting with Authorization Bearer {raw_token} and ?access_token={raw_token}",
                request=request,
            )

        pub = InstagramPublisher()
        with caplog.at_level(logging.DEBUG):
            async with httpx.AsyncClient(transport=httpx.MockTransport(failing_handler)) as mock_client:
                res = await pub.publish(post, acc, client=mock_client)

        assert res.success is False
        assert raw_token not in (res.error_message or "")
        all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
        assert raw_token not in all_logs
        assert redact_sensitive_text(raw_token) == "[REDACTED_TOKEN]"
