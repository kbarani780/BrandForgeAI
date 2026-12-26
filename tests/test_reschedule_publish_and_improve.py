"""
Regression tests for:
- Rescheduling workflow, timezone handling (Asia/Kolkata), past-date & conflict validation
- Updating pending_approval/approved posts without false transition errors
- Publish Now safeguards (image in-flight/failed, Instagram media required, LinkedIn manual mode, timeout safety)
- AI post content improvement endpoint (/content/posts/{id}/improve)
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.crypto import encrypt_token
from app.services.publisher.instagram import InstagramPublisher


@pytest.fixture(name="test_db")
def fixture_test_db():
    engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture(name="client")
def fixture_client(test_db):
    def override_get_db():
        try:
            yield test_db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = make_test_owner
    yield TestClient(app)
    app.dependency_overrides.clear()


def _create_post(db, **overrides) -> ScheduledPost:
    defaults = {
        "brand_name": "Acme Brand",
        "platform": "instagram",
        "headline": "Launch Day",
        "content": "Discover our new workflow automation suite.",
        "hashtags": ["#BrandForge", "#Automation"],
        "call_to_action": "Try it today!",
        "media_urls": ["https://cdn.example.com/post.png"],
        "status": "scheduled",
        "approval_status": "approved",
        "publish_mode": "auto",
        "scheduled_time": datetime.now(timezone.utc) + timedelta(days=2),
        "timezone": "Asia/Kolkata",
    }
    defaults.update(overrides)
    post = ScheduledPost(**defaults)
    db.add(post)
    db.commit()
    db.refresh(post)
    return post


class TestRescheduleAndEditFixes:
    def test_reschedule_persists_ist_timezone_and_utc_time(self, client, test_db):
        post = _create_post(test_db, status="draft", approval_status="pending", scheduled_time=None)
        future_ist = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=3)).replace(
            hour=14, minute=30, second=0, microsecond=0
        )
        naive_ist_str = future_ist.strftime("%Y-%m-%dT%H:%M")

        resp = client.post(
            f"/api/v1/content/posts/{post.id}/schedule",
            json={"scheduled_time": naive_ist_str, "timezone": "Asia/Kolkata"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["status"] == "scheduled"
        assert data["timezone"] == "Asia/Kolkata"

        expected_utc = future_ist.astimezone(timezone.utc)
        returned_utc = datetime.fromisoformat(data["scheduled_time"].replace("Z", "+00:00"))
        if returned_utc.tzinfo is None:
            returned_utc = returned_utc.replace(tzinfo=timezone.utc)
        assert abs((returned_utc - expected_utc).total_seconds()) < 2

    def test_reschedule_rejects_past_date_invalid_tz_and_conflicts(self, client, test_db):
        post1 = _create_post(test_db)
        post2 = _create_post(test_db, scheduled_time=datetime.now(timezone.utc) + timedelta(days=4))

        past_ist = (datetime.now(ZoneInfo("Asia/Kolkata")) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M")
        r_past = client.post(
            f"/api/v1/content/posts/{post1.id}/schedule",
            json={"scheduled_time": past_ist, "timezone": "Asia/Kolkata"},
        )
        assert r_past.status_code == 400
        assert "future" in r_past.json()["detail"].lower()

        future_ist = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M")
        r_tz = client.post(
            f"/api/v1/content/posts/{post1.id}/schedule",
            json={"scheduled_time": future_ist, "timezone": "Mars/Phobos"},
        )
        assert r_tz.status_code == 400
        assert "timezone" in r_tz.json()["detail"].lower()

        # Schedule post1 at future_ist, then attempt duplicate schedule on post2 at same minute
        r_ok = client.post(
            f"/api/v1/content/posts/{post1.id}/schedule",
            json={"scheduled_time": future_ist, "timezone": "Asia/Kolkata"},
        )
        assert r_ok.status_code == 200

        r_dup = client.post(
            f"/api/v1/content/posts/{post2.id}/schedule",
            json={"scheduled_time": future_ist, "timezone": "Asia/Kolkata"},
        )
        assert r_dup.status_code == 409
        assert "already scheduled" in r_dup.json()["detail"].lower()

    def test_reschedule_blocks_publishing_and_published_posts(self, client, test_db):
        publishing_post = _create_post(test_db, status="publishing")
        published_post = _create_post(test_db, status="published")
        future_ist = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M")

        r_pub_ing = client.post(
            f"/api/v1/content/posts/{publishing_post.id}/schedule",
            json={"scheduled_time": future_ist, "timezone": "Asia/Kolkata"},
        )
        assert r_pub_ing.status_code == 409

        r_pub_ed = client.post(
            f"/api/v1/content/posts/{published_post.id}/schedule",
            json={"scheduled_time": future_ist, "timezone": "Asia/Kolkata"},
        )
        assert r_pub_ed.status_code == 400

    def test_update_pending_approval_and_approved_without_status_change_succeeds(self, client, test_db):
        pending_post = _create_post(test_db, status="pending_approval", approval_status="pending", scheduled_time=None)
        resp = client.put(
            f"/api/v1/content/posts/{pending_post.id}",
            json={
                "content": "Updated caption for pending approval post.",
                "status": "pending_approval",
            },
        )
        assert resp.status_code == 200, resp.text
        assert resp.json()["content"] == "Updated caption for pending approval post."

        approved_post = _create_post(test_db, status="approved", approval_status="approved", scheduled_time=None)
        resp2 = client.put(
            f"/api/v1/content/posts/{approved_post.id}",
            json={
                "headline": "Refined Headline",
                "status": "approved",
            },
        )
        assert resp2.status_code == 200, resp2.text
        assert resp2.json()["headline"] == "Refined Headline"


class TestPublishNowSafeguards:
    def test_publish_blocks_generating_or_failed_image_and_missing_instagram_media(self, client, test_db):
        ig_acc = SocialAccount(
            platform="instagram",
            account_name="Acme IG Biz",
            account_id="17841400000001",
            access_token=encrypt_token("ig_test_token_abcdef"),
            is_active=True,
            account_type="business",
            publishing_supported=True,
        )
        test_db.add(ig_acc)
        test_db.commit()
        test_db.refresh(ig_acc)

        generating_post = _create_post(
            test_db,
            media_urls=[],
            social_account_id=ig_acc.id,
            image_metadata={"status": "pending", "job_status": "pending"},
        )
        r_gen = client.post(f"/api/v1/content/posts/{generating_post.id}/publish")
        assert r_gen.status_code == 400
        assert "in progress" in r_gen.json()["detail"].lower()

        failed_img_post = _create_post(
            test_db,
            media_urls=[],
            social_account_id=ig_acc.id,
            image_metadata={"status": "failed", "job_status": "failed"},
        )
        r_fail = client.post(f"/api/v1/content/posts/{failed_img_post.id}/publish")
        assert r_fail.status_code == 400
        assert "image generation failed" in r_fail.json()["detail"].lower()

        no_media_ig = _create_post(test_db, media_urls=[], image_metadata=None, social_account_id=ig_acc.id)
        r_ig = client.post(f"/api/v1/content/posts/{no_media_ig.id}/publish")
        assert r_ig.status_code == 400
        assert "instagram" in r_ig.json()["detail"].lower()

    def test_publish_returns_409_when_already_publishing_and_respects_linkedin_manual(self, client, test_db):
        in_flight = _create_post(test_db, status="publishing")
        r_409 = client.post(f"/api/v1/content/posts/{in_flight.id}/publish")
        assert r_409.status_code == 409

        li_post = _create_post(test_db, platform="linkedin", publish_mode="manual")
        r_li = client.post(f"/api/v1/content/posts/{li_post.id}/publish")
        assert r_li.status_code == 400
        assert "manual" in r_li.json()["detail"].lower()

    @pytest.mark.asyncio
    async def test_instagram_media_publish_timeout_returns_uncertain_guidance(self, test_db):
        account = SocialAccount(
            platform="instagram",
            account_name="Acme IG",
            account_id="17841400000000",
            access_token=encrypt_token("ig_test_token_123456"),
            is_active=True,
            account_type="business",
            publishing_supported=True,
        )
        test_db.add(account)
        test_db.commit()
        test_db.refresh(account)

        post = _create_post(test_db, platform="instagram", social_account_id=account.id)
        publisher = InstagramPublisher()

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        container_resp = httpx.Response(200, json={"id": "creation_123"})
        status_resp = httpx.Response(200, json={"status_code": "FINISHED"})
        mock_client.post.side_effect = [
            container_resp,
            httpx.ReadTimeout("Timed out waiting for media_publish"),
        ]
        mock_client.get.return_value = status_resp

        result = await publisher.publish(post, account, client=mock_client)
        assert result.success is False
        assert "uncertain" in (result.error_message or "").lower()
        assert "duplicate" in (result.error_message or "").lower()


class TestImprovePostContentEndpoint:
    def test_improve_post_deterministic_fallback_and_published_guard(self, client, test_db):
        draft_post = _create_post(
            test_db,
            status="draft",
            approval_status="pending",
            content="Check out   our   new   release!\n\n\nIt saves time.",
            hashtags=["AI", "#Growth"],
        )
        with patch("app.services.content_generator.get_ai_provider_config", return_value=None):
            resp = client.post(
                f"/api/v1/content/posts/{draft_post.id}/improve",
                json={"focus": "grammar", "apply_changes": True},
            )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["applied"] is True
        assert data["hashtags"] == ["#AI", "#Growth"]
        assert "   " not in data["content"]

        published_post = _create_post(test_db, status="published")
        resp_pub = client.post(
            f"/api/v1/content/posts/{published_post.id}/improve",
            json={"focus": "all"},
        )
        assert resp_pub.status_code == 400


class TestPublicMediaUrlAccessibility:
    def test_is_public_https_url_blocks_private_and_internal_hosts(self):
        from app.services.image_generator import is_public_https_url

        assert is_public_https_url("https://cdn.example.com/media/123.png") is True
        assert is_public_https_url("http://cdn.example.com/media/123.png") is False
        assert is_public_https_url("https://localhost/media/123.png") is False
        assert is_public_https_url("https://127.0.0.1/media/123.png") is False
        assert is_public_https_url("https://192.168.1.10/media/123.png") is False
        assert is_public_https_url("https://10.0.0.5/media/123.png") is False
        assert is_public_https_url("https://172.16.0.12/media/123.png") is False
        assert is_public_https_url("https://169.254.169.254/latest/meta-data") is False
        assert is_public_https_url("https://media.internal/123.png") is False
        assert is_public_https_url("https://backend/api/v1/media/123") is False
        assert is_public_https_url("https://user:pass@cdn.example.com/123.png") is False

    @pytest.mark.asyncio
    async def test_verify_public_media_url_probes_reachability_and_content_type(self):
        from app.services.image_generator import verify_public_media_url

        def ok_handler(request: httpx.Request) -> httpx.Response:
            if request.method == "HEAD":
                return httpx.Response(405)
            return httpx.Response(206, headers={"content-type": "image/png"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)) as client:
            ok, err = await verify_public_media_url("https://cdn.example.com/ok.png", client=client)
            assert ok is True
            assert err is None

        def html_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(html_handler)) as client:
            ok, err = await verify_public_media_url("https://cdn.example.com/not-image", client=client)
            assert ok is False
            assert "image content type" in (err or "").lower()

        def not_found_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(not_found_handler)) as client:
            ok, err = await verify_public_media_url("https://cdn.example.com/missing.png", client=client)
            assert ok is False
            assert "404" in (err or "")

    @pytest.mark.asyncio
    async def test_facebook_and_instagram_reject_unreachable_media_before_meta_call(self, test_db):
        from app.services.publisher.facebook import FacebookPublisher

        fb_acc = SocialAccount(
            platform="facebook",
            account_name="Acme Page",
            account_id="123456789",
            access_token=encrypt_token("fb_test_token_123456"),
            is_active=True,
            account_type="page",
            publishing_supported=True,
            verified_scopes=["pages_manage_posts"],
        )
        ig_acc = SocialAccount(
            platform="instagram",
            account_name="Acme IG",
            account_id="17841400000099",
            access_token=encrypt_token("ig_test_token_123456"),
            is_active=True,
            account_type="business",
            publishing_supported=True,
        )
        test_db.add_all([fb_acc, ig_acc])
        test_db.commit()
        test_db.refresh(fb_acc)
        test_db.refresh(ig_acc)

        fb_post = _create_post(
            test_db,
            platform="facebook",
            social_account_id=fb_acc.id,
            media_urls=["https://cdn.example.com/dead.png"],
        )
        ig_post = _create_post(
            test_db,
            platform="instagram",
            social_account_id=ig_acc.id,
            media_urls=["https://cdn.example.com/dead.png"],
        )

        meta_called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal meta_called
            if "graph." in str(request.url):
                meta_called = True
            return httpx.Response(404)

        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            fb_res = await FacebookPublisher().publish(
                fb_post, fb_acc, client=client, verify_media_reachability=True
            )
            ig_res = await InstagramPublisher().publish(
                ig_post, ig_acc, client=client, verify_media_reachability=True
            )

        assert fb_res.success is False
        assert "404" in (fb_res.error_message or "")
        assert ig_res.success is False
        assert "404" in (ig_res.error_message or "")
        assert meta_called is False
