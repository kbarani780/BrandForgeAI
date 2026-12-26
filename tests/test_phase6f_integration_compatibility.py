"""
BrandForge AI — Isolated Automated Tests for Phase 6F Integration & Background-Job Compatibility.
"""

from datetime import datetime, timedelta, timezone
import asyncio
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import (
    Automation,
    BrandMembership,
    BrandStrategy,
    ChatSession,
    MediaAsset,
    ScheduledPost,
    SocialAccount,
)
from app.main import app
from app.services.auth import register_user
from app.services.scheduler import process_due_automations, process_due_scheduled_posts

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app, follow_redirects=False)


@pytest.fixture(autouse=True)
def isolated_p6f_db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    client.cookies.clear()
    app.dependency_overrides.clear()
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_at_least_32_chars_long")
    monkeypatch.setenv("WHATSAPP_PROVIDER", "mock")
    monkeypatch.setenv("WHATSAPP_ENABLED", "false")
    monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "manual")

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield db
    finally:
        client.cookies.clear()
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=engine)


def _seed_brand(db, name: str) -> BrandStrategy:
    b = BrandStrategy(
        brand_name=name,
        industry="SaaS",
        product_or_service="Platform",
        target_audience="Developers",
        geographic_market="Global",
        business_goals=["Growth"],
        competitors=[],
    )
    db.add(b)
    db.commit()
    db.refresh(b)
    return b


def _login(email: str, password: str):
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200


class TestPhase6FIntegrationCompatibility:
    def test_oauth_authorize_scoping_and_cross_brand_account_isolation(
        self, isolated_p6f_db, monkeypatch
    ):
        monkeypatch.setenv("INSTAGRAM_APP_ID", "ig_test_app")
        monkeypatch.setenv("INSTAGRAM_APP_SECRET", "ig_test_secret")
        monkeypatch.setenv("INSTAGRAM_REDIRECT_URI", "http://localhost:8000/api/v1/integrations/instagram/callback")
        monkeypatch.setenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "http://localhost:3000/integrations")

        brand_a = _seed_brand(isolated_p6f_db, "OAuthBrandA")
        brand_b = _seed_brand(isolated_p6f_db, "OAuthBrandB")

        admin_a = register_user(
            isolated_p6f_db,
            email="admin_a@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="Admin A",
            email_verified=True,
        )
        viewer_a = register_user(
            isolated_p6f_db,
            email="viewer_a@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="Viewer A",
            email_verified=True,
        )
        isolated_p6f_db.add_all(
            [
                BrandMembership(user_id=admin_a.id, brand_id=brand_a.id, role="admin"),
                BrandMembership(user_id=viewer_a.id, brand_id=brand_a.id, role="viewer"),
            ]
        )
        isolated_p6f_db.commit()

        # Viewer cannot initiate OAuth
        _login("viewer_a@brandforge.ai", "Str0ng!Passw0rd#2026")
        assert (
            client.get(f"/api/v1/integrations/instagram/authorize?strategy_id={brand_a.id}").status_code
            == 403
        )

        # Admin A can initiate OAuth for Brand A, but NOT Brand B or unassigned
        _login("admin_a@brandforge.ai", "Str0ng!Passw0rd#2026")
        assert (
            client.get("/api/v1/integrations/instagram/authorize").status_code == 403
        )
        assert (
            client.get(f"/api/v1/integrations/instagram/authorize?strategy_id={brand_b.id}").status_code
            == 403
        )
        ok_auth = client.get(f"/api/v1/integrations/instagram/authorize?strategy_id={brand_a.id}")
        assert ok_auth.status_code == 307

        # Admin A connects an Instagram account scoped to Brand A
        acc_res = client.post(
            "/api/v1/integrations/accounts/connect",
            json={
                "strategy_id": str(brand_a.id),
                "platform": "instagram",
                "account_name": "BrandA IG",
                "account_id": "ig_brand_a_1",
                "access_token": "tok_brand_a_1234567890",
            },
        )
        assert acc_res.status_code == 201
        acc_a_id = acc_res.json()["id"]

        # Create Brand B account and verify Brand A Admin cannot attach it to a Brand A post or automation
        acc_b = SocialAccount(
            strategy_id=brand_b.id,
            platform="instagram",
            account_name="BrandB IG",
            account_id="ig_brand_b_1",
            access_token="enc",
        )
        isolated_p6f_db.add(acc_b)
        isolated_p6f_db.commit()
        isolated_p6f_db.refresh(acc_b)

        post_err = client.post(
            "/api/v1/content/posts",
            json={
                "brand_name": "OAuthBrandA",
                "strategy_id": str(brand_a.id),
                "social_account_id": str(acc_b.id),
                "platform": "instagram",
                "content": "Cross-brand social account attempt",
                "status": "draft",
                "approval_status": "pending",
            },
        )
        assert post_err.status_code == 403

        auto_err = client.post(
            "/api/v1/automations",
            json={
                "strategy_id": str(brand_a.id),
                "brand_name": "OAuthBrandA",
                "name": "CrossBrandAuto",
                "platform": "instagram",
                "platforms": ["instagram"],
                "social_account_id": str(acc_b.id),
                "target_audience": "Developers",
            },
        )
        assert auto_err.status_code == 403

        # Admin A can create a post using Brand A's own account
        post_ok = client.post(
            "/api/v1/content/posts",
            json={
                "brand_name": "OAuthBrandA",
                "strategy_id": str(brand_a.id),
                "social_account_id": acc_a_id,
                "platform": "instagram",
                "content": "Valid Brand A post",
                "status": "draft",
                "approval_status": "pending",
            },
        )
        assert post_ok.status_code == 201

    def test_background_scheduler_runs_without_browser_cookies_and_preserves_catchup(
        self, isolated_p6f_db, monkeypatch
    ):
        monkeypatch.setenv("AUTOMATION_CATCHUP_GRACE_MINUTES", "15")
        brand = _seed_brand(isolated_p6f_db, "SchedulerBrand")
        now = datetime.now(timezone.utc)

        # Stale automation (>15m overdue) is skipped and fast-forwarded without user cookies
        stale_auto = Automation(
            strategy_id=brand.id,
            brand_name=brand.brand_name,
            name="Stale Auto",
            platform="instagram",
            platforms=["instagram"],
            target_audience="Devs",
            status="active",
            frequency="daily",
            preferred_time="09:00",
            timezone="UTC",
            next_execution_at=now - timedelta(minutes=45),
        )
        isolated_p6f_db.add(stale_auto)
        isolated_p6f_db.commit()

        executed = process_due_automations(isolated_p6f_db)
        assert executed == 0
        isolated_p6f_db.refresh(stale_auto)
        assert stale_auto.next_execution_at.replace(tzinfo=timezone.utc) > now

        # Due scheduled post runs cleanly in system context without browser cookies
        acc = SocialAccount(
            strategy_id=brand.id,
            platform="instagram",
            account_name="Sched IG",
            account_id="sched_ig_1",
            access_token="enc",
            is_active=True,
            publishing_supported=True,
        )
        isolated_p6f_db.add(acc)
        isolated_p6f_db.flush()
        due_post = ScheduledPost(
            strategy_id=brand.id,
            social_account_id=acc.id,
            brand_name=brand.brand_name,
            platform="instagram",
            content="Due background post",
            status="scheduled",
            approval_status="approved",
            publish_mode="auto",
            scheduled_time=now - timedelta(minutes=1),
            timezone="UTC",
        )
        isolated_p6f_db.add(due_post)
        isolated_p6f_db.commit()

        async def _fake_publish(*args, **kwargs):
            return None

        with patch("app.services.scheduler.publishing_manager.publish_post", side_effect=_fake_publish) as mock_pub:
            processed = asyncio.run(process_due_scheduled_posts(isolated_p6f_db))
            assert processed == 1
            mock_pub.assert_called_once()

    def test_viewer_write_restrictions_and_linkedin_manual_publishing_boundary(
        self, isolated_p6f_db
    ):
        brand = _seed_brand(isolated_p6f_db, "PublishBrand")
        viewer = register_user(
            isolated_p6f_db,
            email="pub_viewer@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="Pub Viewer",
            email_verified=True,
        )
        mgr = register_user(
            isolated_p6f_db,
            email="pub_mgr@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="Pub Manager",
            email_verified=True,
        )
        isolated_p6f_db.add_all(
            [
                BrandMembership(user_id=viewer.id, brand_id=brand.id, role="viewer"),
                BrandMembership(user_id=mgr.id, brand_id=brand.id, role="brand_manager"),
            ]
        )
        li_post = ScheduledPost(
            strategy_id=brand.id,
            brand_name=brand.brand_name,
            platform="linkedin",
            content="LinkedIn manual workflow post",
            status="approved",
            approval_status="approved",
            publish_mode="manual",
            timezone="Asia/Kolkata",
        )
        isolated_p6f_db.add(li_post)
        isolated_p6f_db.commit()
        isolated_p6f_db.refresh(li_post)

        # Viewer can prepare manual publish (GET), but CANNOT confirm manual publish or publish
        _login("pub_viewer@brandforge.ai", "Str0ng!Passw0rd#2026")
        assert client.get(f"/api/v1/content/posts/{li_post.id}/manual-prep").status_code == 200
        assert (
            client.post(f"/api/v1/content/posts/{li_post.id}/manual-publish", json={}).status_code
            == 403
        )
        assert client.post(f"/api/v1/content/posts/{li_post.id}/publish").status_code == 403

        # Brand Manager can confirm LinkedIn manual publish
        _login("pub_mgr@brandforge.ai", "Str0ng!Passw0rd#2026")
        confirm_res = client.post(
            f"/api/v1/content/posts/{li_post.id}/manual-publish",
            json={"published_by": "Pub Manager"},
        )
        assert confirm_res.status_code == 200
        assert confirm_res.json()["status"] == "published"

    def test_whatsapp_production_gate_and_media_chat_isolation(
        self, isolated_p6f_db, monkeypatch
    ):
        brand_a = _seed_brand(isolated_p6f_db, "MediaChatA")
        brand_b = _seed_brand(isolated_p6f_db, "MediaChatB")

        mgr_a = register_user(
            isolated_p6f_db,
            email="mc_a@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="MC A",
            email_verified=True,
        )
        isolated_p6f_db.add(
            BrandMembership(user_id=mgr_a.id, brand_id=brand_a.id, role="brand_manager")
        )
        asset_b = MediaAsset(
            strategy_id=brand_b.id,
            brand_name="MediaChatB",
            filename="secret_b.png",
            storage_path="/tmp/secret_b.png",
        )
        chat_b = ChatSession(strategy_id=brand_b.id, brand_name="MediaChatB", title="B Chat")
        isolated_p6f_db.add_all([asset_b, chat_b])
        isolated_p6f_db.commit()

        _login("mc_a@brandforge.ai", "Str0ng!Passw0rd#2026")
        assert client.get(f"/api/v1/media/{asset_b.id}").status_code == 403
        assert client.get(f"/api/v1/chat/sessions/{chat_b.id}").status_code == 403

        # Meta webhook stays disabled (503) in mock mode
        assert client.post("/api/v1/approvals/whatsapp/webhook", json={}).status_code == 503

        # Mock endpoints blocked in production
        monkeypatch.setenv("ENVIRONMENT", "production")
        assert client.get("/api/v1/approvals/whatsapp/mock/outbox").status_code == 403
