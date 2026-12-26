"""
BrandForge AI — Automated Tests for Personal Branding Automations & Content Engine.

Tests:
- Strategy to Automations conversion (6 personalized workflows)
- Idempotency of automation building
- Automation metrics calculation
- Automation listing, filtering, updating, toggling, and deletion
- Immediate manual execution ("Run Now") and log tracking
- Content Calendar post creation, listing, approval, and rejection
- Secure Social Account connection and publishing authorization check
"""

import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, BrandStrategy, get_db
from app.database.models import Automation, AutomationExecution, ScheduledPost, SocialAccount
from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.publisher.base import PublishResult

client = TestClient(app)

# In-memory SQLite engine for fast, isolated tests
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
def sample_strategy(setup_test_db):
    strategy = BrandStrategy(
        id=uuid.uuid4(),
        brand_name="Nexus AI",
        industry="Artificial Intelligence",
        product_or_service="Enterprise AI Workflows",
        target_audience="CTOs, VP of Engineering, Tech Founders",
        geographic_market="North America & Global",
        business_goals=["Lead generation", "Thought leadership"],
        competitors=["OldLegacy Inc"],
        strategy_report={
            "brand_persona": {
                "tone_of_voice": "Authoritative, visionary, highly analytical",
            },
            "positioning": {
                "content_pillars": ["AI Architecture", "Enterprise Security", "Team Productivity"],
            },
        },
        critic_score=9.2,
        critic_approved=True,
    )
    setup_test_db.add(strategy)
    setup_test_db.commit()
    setup_test_db.refresh(strategy)
    return strategy


class TestBuildAutomations:
    def test_build_automations_invalid_uuid(self):
        res = client.post("/api/v1/brand/strategy/invalid-id/build-automations")
        assert res.status_code == 400
        assert "Invalid strategy_id" in res.json()["detail"]

    def test_build_automations_not_found(self):
        random_id = str(uuid.uuid4())
        res = client.post(f"/api/v1/brand/strategy/{random_id}/build-automations")
        assert res.status_code == 404

    def test_build_automations_creates_six_workflows(self, sample_strategy):
        res = client.post(f"/api/v1/brand/strategy/{sample_strategy.id}/build-automations")
        assert res.status_code == 200
        data = res.json()
        assert len(data) == 6

        platforms = [a["platform"] for a in data]
        assert "linkedin" in platforms
        assert "instagram" in platforms
        assert "facebook" in platforms
        assert "multi-platform" in platforms
        assert "approval" in platforms
        assert "planning" in platforms

        # Check personalized fields
        linkedin_auto = next(a for a in data if a["platform"] == "linkedin")
        assert "Nexus AI" in linkedin_auto["name"]
        assert "CTOs" in linkedin_auto["target_audience"]
        assert linkedin_auto["approval_required"] is True
        assert linkedin_auto["status"] == "active"

        # Idempotency check: Calling again returns the exact same 6 records
        res_repeat = client.post(f"/api/v1/brand/strategy/{sample_strategy.id}/build-automations")
        assert res_repeat.status_code == 200
        repeat_data = res_repeat.json()
        assert len(repeat_data) == 6
        assert {a["id"] for a in repeat_data} == {a["id"] for a in data}


class TestAutomationManagement:
    def test_get_automation_stats(self, sample_strategy, setup_test_db):
        client.post(f"/api/v1/brand/strategy/{sample_strategy.id}/build-automations")

        res = client.get("/api/v1/automations/stats")
        assert res.status_code == 200
        stats = res.json()
        assert stats["total_automations"] == 6
        assert stats["active_automations"] == 6
        assert stats["paused_automations"] == 0
        assert stats["posts_scheduled"] == 0

    def test_list_and_filter_automations(self, sample_strategy):
        client.post(f"/api/v1/brand/strategy/{sample_strategy.id}/build-automations")

        # All
        res = client.get("/api/v1/automations")
        assert res.status_code == 200
        assert len(res.json()) == 6

        # By platform
        res_li = client.get("/api/v1/automations?platform=linkedin")
        assert res_li.status_code == 200
        assert len(res_li.json()) == 1
        assert res_li.json()[0]["platform"] == "linkedin"

        # By strategy_id
        res_strat = client.get(f"/api/v1/automations?strategy_id={sample_strategy.id}")
        assert res_strat.status_code == 200
        assert len(res_strat.json()) == 6

    def test_toggle_and_update_automation(self, sample_strategy):
        create_res = client.post(f"/api/v1/brand/strategy/{sample_strategy.id}/build-automations")
        auto_id = create_res.json()[0]["id"]

        # Toggle to paused
        toggle_res = client.post(f"/api/v1/automations/{auto_id}/toggle")
        assert toggle_res.status_code == 200
        assert toggle_res.json()["status"] == "paused"

        # Toggle back to active
        toggle_res2 = client.post(f"/api/v1/automations/{auto_id}/toggle")
        assert toggle_res2.status_code == 200
        assert toggle_res2.json()["status"] == "active"

        # Update frequency and preferred_time
        update_res = client.put(
            f"/api/v1/automations/{auto_id}",
            json={
                "frequency": "daily",
                "preferred_time": "11:15",
                "brand_voice": "Direct, assertive, visionary",
            },
        )
        assert update_res.status_code == 200
        updated = update_res.json()
        assert updated["frequency"] == "daily"
        assert updated["preferred_time"] == "11:15"
        assert updated["brand_voice"] == "Direct, assertive, visionary"

    def test_run_automation_now_and_executions(self, sample_strategy):
        create_res = client.post(f"/api/v1/brand/strategy/{sample_strategy.id}/build-automations")
        linkedin_auto = next(a for a in create_res.json() if a["platform"] == "linkedin")
        auto_id = linkedin_auto["id"]

        # Trigger Run Now
        run_res = client.post(f"/api/v1/automations/{auto_id}/run")
        assert run_res.status_code == 200
        exec_data = run_res.json()
        assert exec_data["status"] == "success"
        assert exec_data["items_generated"] >= 1
        assert len(exec_data["logs"]) >= 1

        # Check execution history
        hist_res = client.get(f"/api/v1/automations/{auto_id}/executions")
        assert hist_res.status_code == 200
        history = hist_res.json()
        assert len(history) == 1
        assert history[0]["id"] == exec_data["id"]

        # Verify post was added to scheduled posts with pending approval
        posts_res = client.get(f"/api/v1/content/posts?automation_id={auto_id}")
        assert posts_res.status_code == 200
        posts = posts_res.json()
        assert len(posts) == 1
        assert posts[0]["platform"] == "linkedin"
        assert posts[0]["status"] == "pending_approval"
        assert posts[0]["approval_status"] == "pending"

    def test_delete_automation(self, sample_strategy):
        create_res = client.post(f"/api/v1/brand/strategy/{sample_strategy.id}/build-automations")
        auto_id = create_res.json()[0]["id"]

        del_res = client.delete(f"/api/v1/automations/{auto_id}")
        assert del_res.status_code == 200

        get_res = client.get(f"/api/v1/automations/{auto_id}")
        assert get_res.status_code == 404


class TestContentCalendarAndApprovals:
    def test_manual_post_crud(self, sample_strategy):
        post_payload = {
            "brand_name": sample_strategy.brand_name,
            "platform": "linkedin",
            "headline": "Why Multi-Agent Systems Outperform Monoliths",
            "content": "Specialized agents with defined contracts ensure consistent brand fidelity across channels.",
            "hashtags": ["#AI", "#SoftwareEngineering"],
            "call_to_action": "Read the full case study at our blog.",
            "media_urls": [],
            "scheduled_time": (datetime.now(timezone.utc) + timedelta(days=3)).isoformat(),
            "status": "pending_approval",
            "approval_status": "pending",
        }

        # Create
        create_res = client.post("/api/v1/content/posts", json=post_payload)
        assert create_res.status_code == 201
        post_data = create_res.json()
        post_id = post_data["id"]
        assert post_data["status"] == "pending_approval"

        # List
        list_res = client.get("/api/v1/content/posts?platform=linkedin")
        assert list_res.status_code == 200
        assert len(list_res.json()) >= 1

        # Approve
        approve_res = client.post(
            f"/api/v1/content/posts/{post_id}/approve",
            json={"approved_by": "Senior Editor"},
        )
        assert approve_res.status_code == 200
        approved = approve_res.json()
        assert approved["status"] == "scheduled"
        assert approved["approval_status"] == "approved"
        assert approved["approved_by"] == "Senior Editor"

        # Reject
        reject_res = client.post(
            f"/api/v1/content/posts/{post_id}/reject",
            json={"rejection_reason": "Tone too aggressive for our audience"},
        )
        assert reject_res.status_code == 200
        rejected = reject_res.json()
        assert rejected["status"] == "rejected"
        assert rejected["rejection_reason"] == "Tone too aggressive for our audience"

        # Delete
        del_res = client.delete(f"/api/v1/content/posts/{post_id}")
        assert del_res.status_code == 200
        assert client.get(f"/api/v1/content/posts/{post_id}").status_code == 404


class TestIntegrationsAndPublishing:
    def test_publishing_blocked_without_connected_account(self, sample_strategy, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        post_payload = {
            "brand_name": sample_strategy.brand_name,
            "platform": "linkedin",
            "headline": "Announcing our new release",
            "content": "Excited to share our latest breakthroughs.",
            "scheduled_time": datetime.now(timezone.utc).isoformat(),
            "status": "scheduled",
            "approval_status": "approved",
        }
        res = client.post("/api/v1/content/posts", json=post_payload)
        post_id = res.json()["id"]

        # Attempt to publish without connected LinkedIn account
        pub_res = client.post(f"/api/v1/content/posts/{post_id}/publish")
        assert pub_res.status_code == 400
        assert "not connected" in pub_res.json()["detail"]
        assert "Integrations" in pub_res.json()["detail"]

    def test_connect_account_and_publish_post(self, sample_strategy, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        # 1. Connect LinkedIn account securely
        conn_payload = {
            "platform": "linkedin",
            "account_name": "Nexus AI Official",
            "account_id": "urn:li:organization:123456",
            "access_token": "secure_mock_token_abc123xyz789",
            "profile_url": "https://linkedin.com/company/nexus-ai",
        }
        conn_res = client.post("/api/v1/integrations/accounts/connect", json=conn_payload)
        assert conn_res.status_code == 201
        acc_data = conn_res.json()
        assert acc_data["platform"] == "linkedin"
        assert acc_data["account_name"] == "Nexus AI Official"
        assert "access_token" not in acc_data  # Tokens are never leaked to client

        # 2. Verify account appears in list
        list_res = client.get("/api/v1/integrations/accounts")
        assert list_res.status_code == 200
        assert len(list_res.json()) >= 1
        assert list_res.json()[0]["is_active"] is True

        # 3. Create scheduled post
        post_payload = {
            "brand_name": sample_strategy.brand_name,
            "platform": "linkedin",
            "headline": "Announcing our new release",
            "content": "Excited to share our latest breakthroughs with the world.",
            "scheduled_time": datetime.now(timezone.utc).isoformat(),
            "status": "scheduled",
            "approval_status": "approved",
        }
        res = client.post("/api/v1/content/posts", json=post_payload)
        post_id = res.json()["id"]

        # 4. Now publishing succeeds via dedicated publisher
        mock_publish_result = PublishResult(
            success=True,
            platform_post_id="urn:li:share:987654",
            platform_post_url="https://linkedin.com/posts/urn:li:share:987654",
        )
        with patch(
            "app.services.publisher.linkedin.LinkedInPublisher.publish",
            new_callable=AsyncMock,
            return_value=mock_publish_result,
        ):
            pub_res = client.post(f"/api/v1/content/posts/{post_id}/publish")
            assert pub_res.status_code == 200
            published = pub_res.json()
            assert published["status"] == "published"
            assert published["published_at"] is not None
            assert published["platform_post_id"] == "urn:li:share:987654"
            assert "linkedin.com/posts/" in published["platform_post_url"]

        # 5. Disconnect account
        disc_res = client.post(f"/api/v1/integrations/accounts/{acc_data['id']}/disconnect")
        assert disc_res.status_code == 200

