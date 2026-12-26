"""
BrandForge AI — Automated Tests for Universal Personal Branding & Manual Publishing.

Validates:
1. Complete functionality for users with ZERO connected social accounts.
2. Scheduling posts without connected accounts (scheduler retains manual/reminder schedules).
3. Manual publishing preparation copies formatted content without changing post status.
4. Explicit manual publication confirmation sets publication_method='manual' and audit fields.
5. Duplicate manual confirmation prevention.
6. Guardrails preventing manual publication of unapproved/draft/rejected posts.
7. Instagram Personal accounts: automated publishing blocked with clear guidance; manual publishing works.
8. Facebook personal profiles: automated publishing blocked with Page requirement notice; manual publishing works.
9. LinkedIn member authorization: checks w_member_social eligibility.
10. Existing automated publishing preserves functionality and sets publication_method='automated'.
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import BrandStrategy, ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.content_lifecycle import ApprovalStatus, ContentStatus
from app.services.crypto import encrypt_token
from app.services.publisher.base import PublishResult
from app.services.publisher.manager import publishing_manager
from app.services.scheduler import process_due_scheduled_posts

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


class TestUniversalPersonalBrandingWorkflow:
    """Test suite ensuring personal branding works for all users, with or without social accounts."""

    def test_users_with_zero_connected_accounts_can_create_and_manage_content(self, setup_test_db):
        # 1. Verify 0 accounts exist
        acc_count = setup_test_db.query(SocialAccount).count()
        assert acc_count == 0

        # 2. Create post directly in calendar without any connected account
        future_time = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        res = client.post(
            "/api/v1/content/posts",
            json={
                "brand_name": "Alex Chen (CS Student)",
                "platform": "linkedin",
                "headline": "Building in Public: Microservices vs Monoliths",
                "content": "Here are 3 key takeaways from my latest open source project build...",
                "hashtags": ["SoftwareEngineering", "BuildInPublic"],
                "call_to_action": "Let me know your thoughts!",
                "scheduled_time": future_time,
                "publish_mode": "manual",
                "status": "scheduled",
                "approval_status": "approved",
            },
        )
        assert res.status_code == 201
        data = res.json()
        assert data["brand_name"] == "Alex Chen (CS Student)"
        assert data["publish_mode"] == "manual"
        assert data["status"] == "scheduled"

        # 3. List posts
        list_res = client.get("/api/v1/content/posts")
        assert list_res.status_code == 200
        assert len(list_res.json()) == 1

        # 4. Get content stats
        stats_res = client.get("/api/v1/content/stats")
        assert stats_res.status_code == 200
        assert stats_res.json()["total_posts"] == 1
        assert stats_res.json()["scheduled_posts"] == 1

    @pytest.mark.anyio
    async def test_scheduling_without_connected_accounts_retains_scheduled_status(self, setup_test_db):
        # User schedules post for personal copy & post (publish_mode="manual")
        past_time = datetime.now(timezone.utc) - timedelta(minutes=5)
        post_manual = ScheduledPost(
            brand_name="Elena (Creator)",
            platform="instagram",
            content="5 UI/UX design tips for beginners...",
            scheduled_time=past_time,
            publish_mode="manual",
            status="scheduled",
        )
        # User schedules post with auto mode, but hasn't connected an account yet
        post_auto_no_acc = ScheduledPost(
            brand_name="Marcus (Consultant)",
            platform="linkedin",
            content="How we grew organic search traffic by 250%...",
            scheduled_time=past_time,
            publish_mode="auto",
            status="scheduled",
        )
        setup_test_db.add_all([post_manual, post_auto_no_acc])
        setup_test_db.commit()

        # Run scheduler sweep
        processed = await process_due_scheduled_posts(setup_test_db)
        # Neither should be sent to adapter (processed count == 0)
        assert processed == 0

        # Verify posts did NOT fail; they remain in 'scheduled' state cleanly
        setup_test_db.expire_all()
        reloaded_manual = setup_test_db.get(ScheduledPost, post_manual.id)
        reloaded_auto = setup_test_db.get(ScheduledPost, post_auto_no_acc.id)
        assert reloaded_manual.status == "scheduled"
        assert reloaded_manual.error_message is None
        assert reloaded_auto.status == "scheduled"
        assert reloaded_auto.error_message is None

    def test_manual_publishing_preparation_does_not_change_status(self, setup_test_db):
        post = ScheduledPost(
            brand_name="Maya (Senior PM)",
            platform="linkedin",
            headline="The Modern Product Spec",
            content="Why 1-page PRDs drive 10x faster engineering velocity than 40-page documents.",
            hashtags=["ProductManagement", "TechLeadership"],
            call_to_action="What format does your team use?",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="scheduled",
            approval_status="approved",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Call manual preparation endpoint
        res = client.get(f"/api/v1/content/posts/{post.id}/manual-prep")
        assert res.status_code == 200
        data = res.json()
        assert "The Modern Product Spec" in data["formatted_text"]
        assert "linkedin.com" in data["platform_url"]
        assert data["status"] == "scheduled"

        # Verify database status is STILL 'scheduled' and published_at is None
        setup_test_db.expire_all()
        db_post = setup_test_db.get(ScheduledPost, post.id)
        assert db_post.status == "scheduled"
        assert db_post.published_at is None
        assert db_post.publication_method is None

    def test_explicit_manual_publication_confirmation_flow(self, setup_test_db):
        post = ScheduledPost(
            brand_name="Maya (Senior PM)",
            platform="linkedin",
            content="Insights on leading engineering teams...",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=10),
            status="scheduled",
            approval_status="approved",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Confirm manual publication
        confirm_payload = {
            "confirm_published": True,
            "published_by": "Maya Patel",
            "platform_post_url": "https://www.linkedin.com/feed/update/urn:li:activity:999888",
            "manual_notes": "Published directly via LinkedIn web client",
        }
        res = client.post(f"/api/v1/content/posts/{post.id}/manual-publish", json=confirm_payload)
        assert res.status_code == 200
        data = res.json()
        assert data["status"] == "published"
        assert data["publication_method"] == "manual"
        assert data["manual_published_by"] == "Maya Patel"
        assert data["platform_post_url"] == "https://www.linkedin.com/feed/update/urn:li:activity:999888"
        assert data["published_at"] is not None
        assert data["platform_post_id"].startswith("manual_")

        # Verify DB persistence
        setup_test_db.expire_all()
        db_post = setup_test_db.get(ScheduledPost, post.id)
        assert db_post.status == "published"
        assert db_post.publication_method == "manual"
        assert db_post.manual_published_by == "Maya Patel"
        assert db_post.manual_notes == "Published directly via LinkedIn web client"

    def test_duplicate_manual_confirmation_prevented(self, setup_test_db):
        post = ScheduledPost(
            brand_name="David (Founder)",
            platform="facebook",
            content="Excited to announce our open source milestone!",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="published",
            published_at=datetime.now(timezone.utc),
            publication_method="manual",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Attempt to confirm manual publish again on an already published post
        res = client.post(
            f"/api/v1/content/posts/{post.id}/manual-publish",
            json={"confirm_published": True},
        )
        assert res.status_code == 400
        assert "already published" in res.json()["detail"].lower()
        assert "duplicate" in res.json()["detail"].lower()

    def test_manual_publish_blocked_on_unapproved_posts(self, setup_test_db):
        draft_post = ScheduledPost(
            brand_name="Brand A",
            platform="linkedin",
            content="Draft content not yet reviewed",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="draft",
        )
        pending_post = ScheduledPost(
            brand_name="Brand A",
            platform="linkedin",
            content="Pending content awaiting review",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="pending_approval",
        )
        rejected_post = ScheduledPost(
            brand_name="Brand A",
            platform="linkedin",
            content="Rejected content off-brand",
            scheduled_time=datetime.now(timezone.utc) + timedelta(days=1),
            status="rejected",
        )
        setup_test_db.add_all([draft_post, pending_post, rejected_post])
        setup_test_db.commit()

        for post in [draft_post, pending_post, rejected_post]:
            res = client.post(
                f"/api/v1/content/posts/{post.id}/manual-publish",
                json={"confirm_published": True},
            )
            assert res.status_code == 400
            assert "must be approved or scheduled" in res.json()["detail"].lower()

    @pytest.mark.anyio
    async def test_instagram_personal_account_guidance_and_manual_publish(self, setup_test_db):
        # Connect an Instagram personal account
        personal_acc = SocialAccount(
            platform="instagram",
            account_name="@creative_student",
            account_id="ig_pers_123",
            access_token=encrypt_token("mock_token"),
            account_type="personal",
            publishing_supported=False,
            is_active=True,
        )
        post = ScheduledPost(
            brand_name="Creative Student",
            platform="instagram",
            content="Weekly project highlights and learnings!",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add_all([personal_acc, post])
        setup_test_db.commit()

        # Attempt automated API publish -> blocked with clear explanation
        pub_res = await publishing_manager.publish_post(post, setup_test_db)
        assert pub_res.success is False
        assert "personal account" in pub_res.error_message.lower()
        assert "professional" in pub_res.error_message.lower()

        # User uses manual publish -> succeeds cleanly
        res = client.post(
            f"/api/v1/content/posts/{post.id}/manual-publish",
            json={"confirm_published": True, "published_by": "Creative Student"},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "published"
        assert res.json()["publication_method"] == "manual"

    @pytest.mark.anyio
    async def test_facebook_personal_profile_limitation_and_page_distinction(self, setup_test_db):
        # Connect Facebook personal profile (automated publishing disabled)
        personal_fb = SocialAccount(
            platform="facebook",
            account_name="John Doe (Personal Profile)",
            account_id="fb_profile_123",
            access_token=encrypt_token("mock_token"),
            account_type="personal",
            publishing_supported=False,
            is_active=True,
        )
        post = ScheduledPost(
            brand_name="John Doe",
            platform="facebook",
            content="Sharing my career transition journey!",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add_all([personal_fb, post])
        setup_test_db.commit()

        # Attempt automated API publish -> rejected with Facebook Page requirement notice
        pub_res = await publishing_manager.publish_post(post, setup_test_db)
        assert pub_res.success is False
        assert "facebook page" in pub_res.error_message.lower() or "personal" in pub_res.error_message.lower()

        # Manual publish confirmation succeeds
        res = client.post(
            f"/api/v1/content/posts/{post.id}/manual-publish",
            json={"confirm_published": True},
        )
        assert res.status_code == 200
        assert res.json()["status"] == "published"

    @pytest.mark.anyio
    async def test_linkedin_member_scopes_verification(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        # 1. Member with w_member_social scope verified
        eligible_member = SocialAccount(
            platform="linkedin",
            account_name="Maya Patel",
            account_id="urn:li:person:777888",
            access_token=encrypt_token("mock_token"),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["w_member_social", "r_liteprofile"],
            is_active=True,
        )
        setup_test_db.add(eligible_member)
        setup_test_db.commit()

        post = ScheduledPost(
            brand_name="Maya Patel",
            platform="linkedin",
            content="Testing LinkedIn individual member publishing...",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        # Mock adapter response
        adapter = publishing_manager.get_publisher("linkedin")
        fake_result = PublishResult(success=True, platform_post_id="urn:li:share:112233")
        monkeypatch.setattr(adapter, "publish", AsyncMock(return_value=fake_result))

        result = await publishing_manager.publish_post(post, setup_test_db)
        assert result.success is True
        assert result.platform_post_id == "urn:li:share:112233"

        setup_test_db.expire_all()
        reloaded = setup_test_db.get(ScheduledPost, post.id)
        assert reloaded.status == "published"
        assert reloaded.publication_method == "automated"

    @pytest.mark.anyio
    async def test_linkedin_member_without_w_member_social_blocked(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        # Member missing w_member_social scope
        ineligible_member = SocialAccount(
            platform="linkedin",
            account_name="Ineligible Member",
            account_id="urn:li:person:999000",
            access_token=encrypt_token("mock_token"),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["r_liteprofile"],  # missing w_member_social!
            is_active=True,
        )
        post = ScheduledPost(
            brand_name="Ineligible Member",
            platform="linkedin",
            content="This should not auto-publish without w_member_social",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add_all([ineligible_member, post])
        setup_test_db.commit()

        result = await publishing_manager.publish_post(post, setup_test_db)
        assert result.success is False
        assert "w_member_social" in result.error_message
