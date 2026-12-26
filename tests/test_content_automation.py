"""
BrandForge AI — Automated Tests for Phase 7 Content Automation & Scheduling.

Tests:
- Complete content lifecycle transitions (draft, pending_approval, approved, scheduled, publishing, published, failed, rejected).
- Enforcement of invalid transition prevention and immutability of published posts.
- Timezone conversions (Asia/Kolkata default to UTC and back).
- Rescheduling and future schedule validation.
- Background scheduler execution and atomic execution locks.
- Crash recovery of stuck 'publishing' posts after backend restart.
- Provider-based social publishing adapters (Instagram, LinkedIn, Facebook).
- Instagram media URL requirements and two-step container flow.
- Content stats aggregation endpoint.
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
from zoneinfo import ZoneInfo
import pytest
from fastapi.testclient import TestClient
import httpx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import Automation, AutomationExecution, ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.content_lifecycle import (
    ApprovalStatus,
    ContentStatus,
    InvalidStateTransitionError,
    can_transition,
    transition_post,
    validate_transition,
)
from app.services.crypto import encrypt_token
from app.services.publisher.base import PublishResult
from app.services.publisher.instagram import InstagramPublisher
from app.services.publisher.manager import publishing_manager
from app.services.scheduler import (
    DEFAULT_USER_TIMEZONE,
    process_due_automations,
    process_due_scheduled_posts,
    recover_stuck_publishing_posts,
    to_user_tz,
    to_utc,
)

client = TestClient(app)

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


class TestContentLifecycle:
    def test_valid_transitions(self):
        assert can_transition("draft", "pending_approval") is True
        assert can_transition("pending_approval", "approved") is True
        assert can_transition("approved", "scheduled") is True
        assert can_transition("scheduled", "publishing") is True
        assert can_transition("publishing", "published") is True
        assert can_transition("publishing", "failed") is True
        assert can_transition("failed", "scheduled") is True
        assert can_transition("pending_approval", "rejected") is True
        assert can_transition("rejected", "draft") is True

    def test_invalid_transitions_rejected(self):
        # Cannot jump from rejected directly to published
        assert can_transition("rejected", "published") is False
        with pytest.raises(InvalidStateTransitionError):
            validate_transition("rejected", "published")

        # Published is terminal
        assert can_transition("published", "draft") is False
        with pytest.raises(InvalidStateTransitionError):
            validate_transition("published", "draft")

    def test_rejection_requires_feedback_reason(self):
        post = ScheduledPost(
            brand_name="Test Brand",
            platform="instagram",
            content="Valid caption text here",
            scheduled_time=datetime.now(timezone.utc),
            status="pending_approval",
        )
        with pytest.raises(ValueError, match="feedback reason is required"):
            transition_post(post, "rejected", rejection_reason="")

        # Valid rejection with reason
        transition_post(post, "rejected", rejection_reason="Tone is too casual.")
        assert post.status == "rejected"
        assert post.approval_status == "rejected"
        assert post.rejection_reason == "Tone is too casual."


class TestTimezoneAndScheduling:
    def test_timezone_conversion_to_utc(self):
        # 10:00 AM in Asia/Kolkata (UTC+5:30) is 04:30 AM UTC
        kolkata_dt = datetime(2026, 12, 1, 10, 0, 0)
        utc_dt = to_utc(kolkata_dt, from_tz_name="Asia/Kolkata")
        assert utc_dt.tzinfo == timezone.utc
        assert utc_dt.hour == 4
        assert utc_dt.minute == 30

    def test_to_user_tz_conversion(self):
        utc_dt = datetime(2026, 12, 1, 4, 30, 0, tzinfo=timezone.utc)
        user_dt = to_user_tz(utc_dt, to_tz_name="Asia/Kolkata")
        assert user_dt.hour == 10
        assert user_dt.minute == 0

    def test_schedule_endpoint_validates_and_converts(self, setup_test_db):
        post = ScheduledPost(
            brand_name="Test Brand",
            platform="linkedin",
            content="Executive leadership insight",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="approved",
            approval_status="approved",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Schedule post with Asia/Kolkata time
        res = client.post(
            f"/api/v1/content/posts/{post.id}/schedule",
            json={
                "scheduled_time": "2027-12-15T15:30:00",
                "timezone": "Asia/Kolkata",
            },
        )
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "scheduled"
        # 15:30 IST is 10:00 UTC
        assert "2027-12-15T10:00:00" in data["scheduled_time"]


class TestBackgroundSchedulerAndRecovery:
    def test_crash_recovery_of_stuck_publishing_posts(self, setup_test_db):
        # Create a post stuck in 'publishing' from 10 minutes ago
        old_time = datetime.now(timezone.utc) - timedelta(minutes=10)
        stuck_post = ScheduledPost(
            brand_name="Recover Brand",
            platform="instagram",
            content="Content in flight",
            scheduled_time=old_time,
            status="publishing",
            updated_at=old_time,
        )
        setup_test_db.add(stuck_post)
        setup_test_db.commit()

        recovered = recover_stuck_publishing_posts(setup_test_db, timeout_minutes=5)
        assert recovered == 1

        setup_test_db.refresh(stuck_post)
        assert stuck_post.status == "failed"
        assert "interrupted by an unexpected backend restart" in stuck_post.error_message

    @pytest.mark.anyio
    async def test_scheduler_sweep_dispatches_due_post(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        # Create an account
        acc = SocialAccount(
            platform="linkedin",
            account_name="Nexus AI",
            account_id="urn:li:organization:777",
            access_token=encrypt_token("mock_token"),
            is_active=True,
        )
        setup_test_db.add(acc)

        # Create past-due scheduled post
        past_due = ScheduledPost(
            brand_name="Nexus AI",
            platform="linkedin",
            content="Scheduled post now due",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
            approval_status="approved",
        )
        setup_test_db.add(past_due)
        setup_test_db.commit()

        mock_res = PublishResult(
            success=True,
            platform_post_id="urn:li:share:112233",
            platform_post_url="https://linkedin.com/posts/urn:li:share:112233",
        )

        with patch(
            "app.services.publisher.linkedin.LinkedInPublisher.publish",
            new_callable=AsyncMock,
            return_value=mock_res,
        ):
            processed = await process_due_scheduled_posts(setup_test_db)
            assert processed == 1

            setup_test_db.refresh(past_due)
            assert past_due.status == "published"
            assert past_due.platform_post_id == "urn:li:share:112233"


class TestInstagramPublisherProvider:
    @pytest.mark.anyio
    async def test_instagram_requires_public_media_url(self):
        pub = InstagramPublisher()
        acc = SocialAccount(
            platform="instagram",
            account_name="@brand",
            account_id="178414",
            access_token=encrypt_token("IGQVJ_token"),
            is_active=True,
        )
        # Post without media URL
        post = ScheduledPost(
            brand_name="Brand",
            platform="instagram",
            content="Caption text without photo",
            media_urls=[],
            scheduled_time=datetime.now(timezone.utc),
            status="scheduled",
        )
        res = await pub.publish(post, acc)
        assert res.success is False
        assert "publicly accessible HTTP/HTTPS image URL" in res.error_message

    @pytest.mark.anyio
    async def test_instagram_two_step_publish_flow(self):
        pub = InstagramPublisher()
        acc = SocialAccount(
            platform="instagram",
            account_name="@brand",
            account_id="178414000",
            access_token=encrypt_token("IGQVJ_valid_token"),
            is_active=True,
        )
        post = ScheduledPost(
            brand_name="Brand",
            platform="instagram",
            content="Visual authority lesson",
            media_urls=["https://images.unsplash.com/photo-1557804506-669a67965ba0"],
            scheduled_time=datetime.now(timezone.utc),
            status="scheduled",
        )

        # Mock container creation, status check (FINISHED), media publish, and permalink lookup
        mock_container_resp = httpx.Response(200, json={"id": "container_999"})
        mock_status_resp = httpx.Response(200, json={"id": "container_999", "status_code": "FINISHED"})
        mock_publish_resp = httpx.Response(200, json={"id": "media_888"})
        mock_permalink_resp = httpx.Response(
            200,
            json={"id": "media_888", "permalink": "https://www.instagram.com/p/C9BrandForge888/"},
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        mock_client.post = AsyncMock(side_effect=[mock_container_resp, mock_publish_resp])
        mock_client.get = AsyncMock(side_effect=[mock_status_resp, mock_permalink_resp])

        res = await pub.publish(post, acc, client=mock_client, poll_interval_seconds=0.0)
        assert res.success is True
        assert res.platform_post_id == "media_888"
        assert res.platform_post_url == "https://www.instagram.com/p/C9BrandForge888/"


class TestContentStatsAndRetry:
    def test_content_stats_endpoint(self, setup_test_db):
        setup_test_db.add_all([
            ScheduledPost(brand_name="B", platform="linkedin", content="Content Draft 1", scheduled_time=datetime.now(timezone.utc), status="draft"),
            ScheduledPost(brand_name="B", platform="instagram", content="Content Pending 2", scheduled_time=datetime.now(timezone.utc), status="pending_approval"),
            ScheduledPost(brand_name="B", platform="facebook", content="Content Scheduled 3", scheduled_time=datetime.now(timezone.utc), status="scheduled"),
            ScheduledPost(brand_name="B", platform="linkedin", content="Content Published 4", scheduled_time=datetime.now(timezone.utc), status="published"),
            ScheduledPost(brand_name="B", platform="instagram", content="Content Failed 5", scheduled_time=datetime.now(timezone.utc), status="failed"),
        ])
        setup_test_db.commit()

        res = client.get("/api/v1/content/stats")
        assert res.status_code == 200
        stats = res.json()
        assert stats["total_posts"] == 5
        assert stats["draft_posts"] == 1
        assert stats["pending_approvals"] == 1
        assert stats["scheduled_posts"] == 1
        assert stats["published_posts"] == 1
        assert stats["failed_posts"] == 1

    def test_retry_failed_post_endpoint(self, setup_test_db):
        failed_post = ScheduledPost(
            brand_name="B",
            platform="linkedin",
            content="Failed post",
            scheduled_time=datetime.now(timezone.utc) + timedelta(hours=1),
            status="failed",
            error_message="Network timeout",
        )
        setup_test_db.add(failed_post)
        setup_test_db.commit()

        res = client.post(f"/api/v1/content/posts/{failed_post.id}/retry")
        assert res.status_code == 200
        assert res.json()["status"] == "scheduled"
        assert res.json()["error_message"] is None


class TestProductionReadinessAudit:
    def test_unapproved_posts_cannot_be_published_via_api(self, setup_test_db):
        # 1. Draft post
        draft_post = ScheduledPost(
            brand_name="Brand A",
            platform="linkedin",
            content="Draft post content here",
            scheduled_time=datetime.now(timezone.utc),
            status="draft",
        )
        # 2. Pending approval post
        pending_post = ScheduledPost(
            brand_name="Brand A",
            platform="linkedin",
            content="Pending approval content here",
            scheduled_time=datetime.now(timezone.utc),
            status="pending_approval",
        )
        # 3. Rejected post
        rejected_post = ScheduledPost(
            brand_name="Brand A",
            platform="linkedin",
            content="Rejected post content here",
            scheduled_time=datetime.now(timezone.utc),
            status="rejected",
            rejection_reason="Off brand tone",
        )
        setup_test_db.add_all([draft_post, pending_post, rejected_post])
        setup_test_db.commit()

        for post in [draft_post, pending_post, rejected_post]:
            res = client.post(f"/api/v1/content/posts/{post.id}/publish")
            assert res.status_code == 400
            assert "must be approved or scheduled" in res.json()["detail"]

    @pytest.mark.anyio
    async def test_publishing_atomic_lock_prevents_duplicate_run(self, setup_test_db):
        post = ScheduledPost(
            brand_name="Lock Brand",
            platform="linkedin",
            content="Atomic lock test content",
            scheduled_time=datetime.now(timezone.utc),
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Simulate Worker 1 acquiring the lock
        # By manually changing status to 'publishing'
        post.status = "publishing"
        setup_test_db.add(post)
        setup_test_db.commit()

        # Worker 2 attempts publish_post on the same post
        result = await publishing_manager.publish_post(post, setup_test_db)
        assert result.success is False
        assert "Cannot publish content with status 'publishing'" in result.error_message or "lock" in result.error_message.lower()

    def test_scheduler_disabled_flag(self, monkeypatch):
        from app.services.scheduler import BackgroundScheduler, is_scheduler_enabled

        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "false")
        assert is_scheduler_enabled() is False

        sched = BackgroundScheduler(interval_seconds=1)
        sched.start()
        # Should not start loop when disabled
        assert sched._running is False
        assert sched._task is None


class TestScheduledPublishingWorkflowE2E:
    """
    Focused end-to-end audit regression tests for the scheduled content publishing workflow:
    1. Scheduling approved post for future datetime & rejection of past dates
    2. UTC persistence in database & timezone conversions
    3. IST (Asia/Kolkata) display & date grouping
    4. Scheduler detection of due posts
    5. Clean status transitions during publishing (scheduled -> publishing -> published)
    6. Logging & error handling for adapter failures (scheduled -> publishing -> failed)
    7. Retry endpoint behavior (failed -> scheduled, clears error)
    8. Duplicate publishing prevention via atomic SQL CAS lock under concurrency
    9. Recovery of stuck publishing posts after server restart
    10. Proof of zero real outbound social media requests (all adapters mocked)
    """

    def _create_social_account(self, db, platform="linkedin"):
        acc = SocialAccount(
            platform=platform,
            account_name=f"Test Account {platform}",
            account_id=f"test_{platform}_id_123",
            access_token=encrypt_token("mock_access_token"),
            is_active=True,
        )
        db.add(acc)
        db.commit()
        return acc

    def test_schedule_future_time_and_past_rejection(self, setup_test_db):
        # 1. Create an approved post
        post = ScheduledPost(
            brand_name="Future Brand",
            platform="linkedin",
            content="Valid future scheduled content caption",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=2),
            status="approved",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Rejection of past date (>2 min in past)
        past_time = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
        res_past = client.post(
            f"/api/v1/content/posts/{post.id}/schedule",
            json={"scheduled_time": past_time},
        )
        assert res_past.status_code == 400
        assert "must be in the future" in res_past.json()["detail"].lower()

        # Acceptance of valid future date
        future_time = datetime.now(timezone.utc) + timedelta(days=5)
        res_future = client.post(
            f"/api/v1/content/posts/{post.id}/schedule",
            json={"scheduled_time": future_time.isoformat()},
        )
        assert res_future.status_code == 200
        data = res_future.json()
        assert data["status"] == "scheduled"

        # Verify UTC persistence in DB
        setup_test_db.expire_all()
        persisted = setup_test_db.query(ScheduledPost).filter_by(id=post.id).first()
        assert persisted.status == "scheduled"
        persisted_time = persisted.scheduled_time
        if persisted_time.tzinfo is None:
            persisted_time = persisted_time.replace(tzinfo=timezone.utc)
        assert abs((persisted_time - future_time).total_seconds()) < 2

    def test_timezone_conversion_ist_helpers(self):
        # Verify UTC <-> Asia/Kolkata conversions
        utc_dt = datetime(2026, 11, 23, 10, 0, 0, tzinfo=timezone.utc)
        ist_dt = to_user_tz(utc_dt, "Asia/Kolkata")
        # IST is UTC+5:30 -> 15:30
        assert ist_dt.hour == 15
        assert ist_dt.minute == 30

        # Convert back to UTC
        roundtrip_utc = to_utc(ist_dt)
        assert roundtrip_utc.hour == 10
        assert roundtrip_utc.minute == 0

    @pytest.mark.anyio
    async def test_due_post_scheduler_detection_and_success_flow(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        self._create_social_account(setup_test_db, platform="linkedin")

        # Create a post scheduled in the past (due for publishing)
        due_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        post = ScheduledPost(
            brand_name="Due Brand",
            platform="linkedin",
            content="This is due for automated publishing",
            scheduled_time=due_time,
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Mock publisher adapter to succeed
        fake_result = PublishResult(
            success=True,
            platform_post_id="urn:li:share:987654",
            platform_post_url="https://www.linkedin.com/feed/update/urn:li:share:987654",
        )
        mock_publish = AsyncMock(return_value=fake_result)
        adapter = publishing_manager.get_publisher("linkedin")
        monkeypatch.setattr(adapter, "publish", mock_publish)

        # Trigger background scheduler due post sweep
        processed_count = await process_due_scheduled_posts(setup_test_db)
        assert processed_count == 1
        mock_publish.assert_awaited_once()

        # Verify DB status transitions to published with confirmation fields
        setup_test_db.expire_all()
        updated_post = setup_test_db.query(ScheduledPost).filter_by(id=post.id).first()
        assert updated_post.status == "published"
        assert updated_post.published_at is not None
        assert updated_post.platform_post_id == "urn:li:share:987654"
        assert updated_post.platform_post_url == "https://www.linkedin.com/feed/update/urn:li:share:987654"
        assert updated_post.error_message is None

    @pytest.mark.anyio
    async def test_failure_transition_and_retry_endpoint(self, setup_test_db, monkeypatch):
        self._create_social_account(setup_test_db, platform="facebook")

        # Create due post
        post = ScheduledPost(
            brand_name="Retry Brand",
            platform="facebook",
            content="Post destined to fail initially then retry",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=2),
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Mock adapter to fail
        fail_result = PublishResult(
            success=False,
            error_message="Meta API Error: (#190) Invalid OAuth 2.0 Access Token",
        )
        mock_publish = AsyncMock(return_value=fail_result)
        adapter = publishing_manager.get_publisher("facebook")
        monkeypatch.setattr(adapter, "publish", mock_publish)

        # Scheduler processes due post -> fails
        await process_due_scheduled_posts(setup_test_db)

        setup_test_db.expire_all()
        failed_post = setup_test_db.query(ScheduledPost).filter_by(id=post.id).first()
        assert failed_post.status == "failed"
        assert "Invalid OAuth 2.0 Access Token" in failed_post.error_message
        assert failed_post.published_at is None

        # User invokes Retry endpoint
        retry_res = client.post(f"/api/v1/content/posts/{post.id}/retry")
        assert retry_res.status_code == 200
        retry_data = retry_res.json()
        assert retry_data["status"] == "scheduled"
        assert retry_data["error_message"] is None

        # Verify persisted state
        setup_test_db.expire_all()
        retried_post = setup_test_db.query(ScheduledPost).filter_by(id=post.id).first()
        assert retried_post.status == "scheduled"
        assert retried_post.error_message is None

    @pytest.mark.anyio
    async def test_unhandled_adapter_exception_trapped_and_marked_failed(self, setup_test_db, monkeypatch):
        self._create_social_account(setup_test_db, platform="instagram")

        # Create due post with media url for instagram
        post = ScheduledPost(
            brand_name="Crash Brand",
            platform="instagram",
            content="Testing adapter exception handling",
            media_urls=["https://images.unsplash.com/photo-test-crash.jpg"],
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Mock adapter to raise an unexpected runtime exception (e.g. connection pool exhaustion)
        mock_publish = AsyncMock(side_effect=ConnectionResetError("Remote server closed TCP connection"))
        adapter = publishing_manager.get_publisher("instagram")
        monkeypatch.setattr(adapter, "publish", mock_publish)

        # Run scheduler sweep - must not crash the entire process
        await process_due_scheduled_posts(setup_test_db)

        # Post must NOT be left in 'publishing' state
        setup_test_db.expire_all()
        post_after = setup_test_db.query(ScheduledPost).filter_by(id=post.id).first()
        assert post_after.status == "failed"
        assert "Remote server closed TCP connection" in post_after.error_message

    @pytest.mark.anyio
    async def test_concurrent_scheduler_execution_duplicate_prevention(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        self._create_social_account(setup_test_db, platform="linkedin")

        # Create due post
        post = ScheduledPost(
            brand_name="Race Brand",
            platform="linkedin",
            content="Atomic lock concurrency verification content",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=3),
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        call_count = 0
        async def slow_mock_publish(p, account=None, client=None):
            nonlocal call_count
            call_count += 1
            return PublishResult(success=True, platform_post_id="urn:li:race:1")

        adapter = publishing_manager.get_publisher("linkedin")
        monkeypatch.setattr(adapter, "publish", slow_mock_publish)

        # 1. Simulate Worker 1 acquiring the lock (post transitions to 'publishing')
        post.status = "publishing"
        setup_test_db.add(post)
        setup_test_db.commit()

        # Worker 2 attempts publish while Worker 1 is in-flight -> lock acquisition fails!
        res_concurrent = await publishing_manager.publish_post(post, setup_test_db)
        assert res_concurrent.success is False
        assert "lock" in res_concurrent.error_message.lower() or "Cannot publish" in res_concurrent.error_message

        # 2. Worker 1 finishes publishing
        post.status = "scheduled"  # Reset back to scheduled so we can test the full transition
        setup_test_db.add(post)
        setup_test_db.commit()

        res1 = await publishing_manager.publish_post(post, setup_test_db)
        assert res1.success is True

        # 3. Worker 3 attempts to publish after completion -> adapter is not re-invoked
        res3 = await publishing_manager.publish_post(post, setup_test_db)
        assert "already published" in (res3.error_message or "").lower()

        # The social publisher adapter must only have been invoked exactly once!
        assert call_count == 1

    def test_server_restart_recovery_sweep(self, setup_test_db):
        # Post got stuck in 'publishing' 10 minutes ago due to an abrupt power outage / SIGKILL
        stuck_post = ScheduledPost(
            brand_name="Crash Recovery Brand",
            platform="facebook",
            content="Stuck in publishing before restart",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=15),
            status="publishing",
            updated_at=datetime.now(timezone.utc) - timedelta(minutes=10),
        )
        setup_test_db.add(stuck_post)
        setup_test_db.commit()

        # Run crash recovery sweep with 5-minute timeout threshold
        recovered_count = recover_stuck_publishing_posts(setup_test_db, timeout_minutes=5)
        assert recovered_count == 1

        setup_test_db.expire_all()
        recovered_post = setup_test_db.query(ScheduledPost).filter_by(id=stuck_post.id).first()
        assert recovered_post.status == "failed"
        assert "unexpected backend restart" in recovered_post.error_message

    @pytest.mark.anyio
    async def test_zero_real_social_network_calls_during_publishing(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        self._create_social_account(setup_test_db, platform="linkedin")

        # Monkeypatch httpx.AsyncClient.post to block any real HTTP requests to external social APIs
        async def mock_forbidden_network(*args, **kwargs):
            url = str(args[0]) if args else str(kwargs.get("url", ""))
            raise AssertionError(f"Real external network call attempted during test to: {url}")

        monkeypatch.setattr(httpx.AsyncClient, "post", mock_forbidden_network)

        # Also mock the high-level adapter so tests succeed without network
        fake_result = PublishResult(success=True, platform_post_id="mock_test_123")
        mock_publish = AsyncMock(return_value=fake_result)
        adapter = publishing_manager.get_publisher("linkedin")
        monkeypatch.setattr(adapter, "publish", mock_publish)

        post = ScheduledPost(
            brand_name="Safe Brand",
            platform="linkedin",
            content="No real social post published here",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        result = await publishing_manager.publish_post(post, setup_test_db)
        assert result.success is True
        assert result.platform_post_id == "mock_test_123"


class TestAutomationCatchupProtection:
    """Deterministic regression tests for Phase 3B automation catch-up grace window."""

    def _make_automation(
        self,
        db,
        *,
        name: str = "Catchup Test Auto",
        status: str = "active",
        frequency: str = "daily",
        preferred_days=None,
        preferred_time: str = "09:00",
        tz: str = "UTC",
        next_execution_at: datetime,
    ) -> Automation:
        auto = Automation(
            brand_name="TestBrand",
            name=name,
            platform="linkedin",
            platforms=["linkedin"],
            status=status,
            frequency=frequency,
            preferred_days=preferred_days or [],
            preferred_time=preferred_time,
            timezone=tz,
            target_audience="Developers",
            next_execution_at=next_execution_at,
        )
        db.add(auto)
        db.commit()
        db.refresh(auto)
        return auto

    def test_config_default_and_validation(self, monkeypatch):
        from app.services.scheduler import (
            DEFAULT_AUTOMATION_CATCHUP_GRACE_MINUTES,
            get_automation_catchup_grace_minutes,
            validate_scheduler_config,
        )

        monkeypatch.delenv("AUTOMATION_CATCHUP_GRACE_MINUTES", raising=False)
        assert get_automation_catchup_grace_minutes() == DEFAULT_AUTOMATION_CATCHUP_GRACE_MINUTES == 15

        monkeypatch.setenv("AUTOMATION_CATCHUP_GRACE_MINUTES", "30")
        assert validate_scheduler_config() == 30

        for bad in ("0", "-5", "abc"):
            monkeypatch.setenv("AUTOMATION_CATCHUP_GRACE_MINUTES", bad)
            with pytest.raises(ValueError):
                get_automation_catchup_grace_minutes()

    def test_due_now_executes_normally(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        now = datetime(2026, 12, 17, 9, 0, 0, tzinfo=timezone.utc)
        auto = self._make_automation(setup_test_db, next_execution_at=now)

        called = []
        monkeypatch.setattr(sched_mod, "execute_automation", lambda aid, db, execution_type="scheduled": called.append(aid))

        count = process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        assert count == 1
        assert called == [auto.id]

    def test_five_minutes_late_executes_within_grace(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        now = datetime(2026, 12, 17, 9, 5, 0, tzinfo=timezone.utc)
        scheduled = datetime(2026, 12, 17, 9, 0, 0, tzinfo=timezone.utc)
        auto = self._make_automation(setup_test_db, next_execution_at=scheduled)

        called = []
        monkeypatch.setattr(sched_mod, "execute_automation", lambda aid, db, execution_type="scheduled": called.append(aid))

        count = process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        assert count == 1
        assert called == [auto.id]

    def test_exact_grace_boundary_executes(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        scheduled = datetime(2026, 12, 17, 9, 0, 0, tzinfo=timezone.utc)
        now = scheduled + timedelta(minutes=15)
        auto = self._make_automation(setup_test_db, next_execution_at=scheduled)

        called = []
        monkeypatch.setattr(sched_mod, "execute_automation", lambda aid, db, execution_type="scheduled": called.append(aid))

        count = process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        assert count == 1
        assert called == [auto.id]

    def test_sixteen_minutes_late_is_skipped_with_no_side_effects(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod
        from app.database.models import MediaAsset

        scheduled = datetime(2026, 12, 17, 9, 0, 0, tzinfo=timezone.utc)
        now = scheduled + timedelta(minutes=16)
        auto = self._make_automation(
            setup_test_db,
            frequency="daily",
            preferred_time="09:00",
            tz="UTC",
            next_execution_at=scheduled,
        )

        called = []
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: called.append(True))
        monkeypatch.setattr(httpx.AsyncClient, "post", AsyncMock(side_effect=AssertionError("No network allowed")))

        posts_before = setup_test_db.query(ScheduledPost).count()
        media_before = setup_test_db.query(MediaAsset).count()

        count = process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        assert count == 0
        assert called == []
        assert setup_test_db.query(ScheduledPost).count() == posts_before
        assert setup_test_db.query(MediaAsset).count() == media_before

        setup_test_db.refresh(auto)
        assert auto.status == "active"
        assert auto.next_execution_at.replace(tzinfo=timezone.utc) == datetime(2026, 12, 18, 9, 0, 0, tzinfo=timezone.utc)

        exec_row = (
            setup_test_db.query(AutomationExecution)
            .filter(AutomationExecution.automation_id == auto.id)
            .one()
        )
        assert exec_row.status == "skipped"
        assert exec_row.items_generated == 0
        assert exec_row.items_published == 0

    def test_daily_preserves_local_time_and_timezone(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        # 15:05 Asia/Kolkata = 09:35 UTC
        scheduled = datetime(2026, 12, 17, 9, 35, 0, tzinfo=timezone.utc)
        now = datetime(2026, 12, 17, 10, 5, 0, tzinfo=timezone.utc)
        auto = self._make_automation(
            setup_test_db,
            frequency="daily",
            preferred_time="15:05",
            tz="Asia/Kolkata",
            next_execution_at=scheduled,
        )
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: None)

        process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        setup_test_db.refresh(auto)
        assert auto.next_execution_at.replace(tzinfo=timezone.utc) == datetime(2026, 12, 18, 9, 35, 0, tzinfo=timezone.utc)

    def test_weekly_preserves_weekday_and_time(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        # 2026-12-14 is Monday; preferred_days=["monday"], 08:30 UTC
        scheduled = datetime(2026, 12, 14, 8, 30, 0, tzinfo=timezone.utc)
        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)  # Thursday (missed Monday)
        auto = self._make_automation(
            setup_test_db,
            frequency="weekly",
            preferred_days=["monday"],
            preferred_time="08:30",
            tz="UTC",
            next_execution_at=scheduled,
        )
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: None)

        process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        setup_test_db.refresh(auto)
        # Next Monday is 2026-12-21 at 08:30 UTC
        assert auto.next_execution_at.replace(tzinfo=timezone.utc) == datetime(2026, 12, 21, 8, 30, 0, tzinfo=timezone.utc)

    def test_dst_transition_preserves_local_wall_clock(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        # America/New_York spring forward: 2026-03-08 02:00 -> 03:00 (EST -5 -> EDT -4)
        # Missed 2026-03-07 09:00 EST (14:00 UTC); now is 2026-03-08 08:00 UTC (04:00 EDT)
        scheduled = datetime(2026, 3, 7, 14, 0, 0, tzinfo=timezone.utc)
        now = datetime(2026, 3, 8, 8, 0, 0, tzinfo=timezone.utc)
        auto = self._make_automation(
            setup_test_db,
            frequency="daily",
            preferred_time="09:00",
            tz="America/New_York",
            next_execution_at=scheduled,
        )
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: None)

        process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        setup_test_db.refresh(auto)
        # 2026-03-08 09:00 EDT = 13:00 UTC
        assert auto.next_execution_at.replace(tzinfo=timezone.utc) == datetime(2026, 3, 8, 13, 0, 0, tzinfo=timezone.utc)

    def test_multiple_missed_occurrences_fast_forward_once(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        # Missed 5 days ago
        scheduled = datetime(2026, 12, 12, 9, 0, 0, tzinfo=timezone.utc)
        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        auto = self._make_automation(
            setup_test_db,
            frequency="daily",
            preferred_time="09:00",
            tz="UTC",
            next_execution_at=scheduled,
        )
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: None)

        assert process_due_automations(setup_test_db, now_utc=now, grace_minutes=15) == 0
        # Second sweep at same time should do nothing (no repeated skip or loop)
        assert process_due_automations(setup_test_db, now_utc=now, grace_minutes=15) == 0

        setup_test_db.refresh(auto)
        assert auto.next_execution_at.replace(tzinfo=timezone.utc) == datetime(2026, 12, 18, 9, 0, 0, tzinfo=timezone.utc)
        assert setup_test_db.query(AutomationExecution).filter(AutomationExecution.automation_id == auto.id).count() == 1

    def test_paused_automation_not_processed(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        auto = self._make_automation(
            setup_test_db,
            status="paused",
            next_execution_at=now - timedelta(hours=2),
        )
        called = []
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: called.append(True))

        assert process_due_automations(setup_test_db, now_utc=now, grace_minutes=15) == 0
        assert called == []
        setup_test_db.refresh(auto)
        assert auto.status == "paused"
        assert setup_test_db.query(AutomationExecution).filter(AutomationExecution.automation_id == auto.id).count() == 0

    def test_concurrent_lock_prevents_duplicate_skip_or_execution(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        scheduled = datetime(2026, 12, 17, 8, 0, 0, tzinfo=timezone.utc)
        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        auto = self._make_automation(setup_test_db, next_execution_at=scheduled)

        # Simulate concurrent worker already advancing next_execution_at before our update commits
        orig_execute = setup_test_db.execute
        call_count = {"n": 0}

        def racing_execute(stmt, *args, **kwargs):
            res = orig_execute(stmt, *args, **kwargs)
            # After SELECT returns auto, simulate another worker advancing next_execution_at
            if call_count["n"] == 0:
                call_count["n"] += 1
                orig_execute(
                    Automation.__table__.update()
                    .where(Automation.id == auto.id)
                    .values(next_execution_at=datetime(2026, 12, 18, 8, 0, 0, tzinfo=timezone.utc))
                )
                setup_test_db.commit()
            return res

        monkeypatch.setattr(setup_test_db, "execute", racing_execute)
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: None)

        assert process_due_automations(setup_test_db, now_utc=now, grace_minutes=15) == 0
        assert setup_test_db.query(AutomationExecution).filter(AutomationExecution.automation_id == auto.id).count() == 0

    @pytest.mark.asyncio
    async def test_scheduled_post_publishing_continues_when_stale_automation_skipped(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod
        from app.services.publisher.base import PublishResult
        from app.services.publisher.manager import publishing_manager

        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        stale_auto = self._make_automation(
            setup_test_db,
            next_execution_at=now - timedelta(hours=3),
        )

        # Add an active Facebook account and a due approved scheduled post
        acc = SocialAccount(
            platform="facebook",
            account_name="Test Page",
            account_id="12345",
            access_token="encrypted_dummy_token",
            is_active=True,
            publishing_supported=True,
            account_type="page",
        )
        setup_test_db.add(acc)
        setup_test_db.flush()

        post = ScheduledPost(
            brand_name="TestBrand",
            platform="facebook",
            content="Approved scheduled post",
            scheduled_time=now - timedelta(minutes=2),
            status="scheduled",
            approval_status="approved",
            publish_mode="auto",
            social_account_id=acc.id,
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        mock_publish = AsyncMock(return_value=PublishResult(success=True, platform_post_id="fb_999"))
        monkeypatch.setattr(publishing_manager, "publish_post", mock_publish)
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: None)

        published = await process_due_scheduled_posts(setup_test_db)
        skipped_execs = process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)

        assert published == 1
        assert skipped_execs == 0
        mock_publish.assert_awaited_once()
        setup_test_db.refresh(stale_auto)
        assert stale_auto.next_execution_at.replace(tzinfo=timezone.utc) > now

    def test_exception_handling_and_rollback(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        auto = self._make_automation(setup_test_db, next_execution_at=now - timedelta(hours=2))

        monkeypatch.setattr(sched_mod, "calculate_next_execution", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("boom")))
        rollback_called = []
        orig_rollback = setup_test_db.rollback
        monkeypatch.setattr(setup_test_db, "rollback", lambda: (rollback_called.append(True), orig_rollback()))

        count = process_due_automations(setup_test_db, now_utc=now, grace_minutes=15)
        assert count == 0
        assert len(rollback_called) == 1
        setup_test_db.refresh(auto)
        assert auto.status == "active"

    def test_grace_minutes_argument_validation(self, setup_test_db):
        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        for invalid in (0, -1, True, "15"):
            with pytest.raises(ValueError):
                process_due_automations(setup_test_db, now_utc=now, grace_minutes=invalid)

    def test_stale_automation_past_end_date_clears_next_execution(self, setup_test_db, monkeypatch):
        from app.services import scheduler as sched_mod

        scheduled = datetime(2026, 12, 17, 8, 0, 0, tzinfo=timezone.utc)
        end_dt = datetime(2026, 12, 17, 9, 0, 0, tzinfo=timezone.utc)
        now = datetime(2026, 12, 17, 10, 0, 0, tzinfo=timezone.utc)
        auto = Automation(
            brand_name="TestBrand",
            name="Ended Auto",
            platform="linkedin",
            platforms=["linkedin"],
            status="active",
            frequency="daily",
            preferred_days=[],
            preferred_time="08:00",
            timezone="UTC",
            target_audience="Developers",
            end_date=end_dt,
            next_execution_at=scheduled,
        )
        setup_test_db.add(auto)
        setup_test_db.commit()
        setup_test_db.refresh(auto)

        called = []
        monkeypatch.setattr(sched_mod, "execute_automation", lambda *a, **kw: called.append(True))

        assert process_due_automations(setup_test_db, now_utc=now, grace_minutes=15) == 0
        assert process_due_automations(setup_test_db, now_utc=now, grace_minutes=15) == 0
        assert called == []

        setup_test_db.refresh(auto)
        assert auto.status == "active"
        assert auto.next_execution_at is None
        exec_rows = setup_test_db.query(AutomationExecution).filter(AutomationExecution.automation_id == auto.id).all()
        assert len(exec_rows) == 1
        assert exec_rows[0].status == "skipped"
