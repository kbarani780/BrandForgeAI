"""
BrandForge AI — Isolated Automated Tests for Phase 6D Brand-Level Authorization & Anti-IDOR.
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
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

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_rbac_db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    client.cookies.clear()
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("JWT_SECRET_KEY", "test_jwt_secret_key_that_is_at_least_32_chars_long")

    def override_get_db():
        try:
            yield db
        finally:
            pass

    app.dependency_overrides.clear()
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


class TestPhase6DBrandAuthorization:
    def test_unauthenticated_requests_rejected_across_all_business_routers(self, isolated_rbac_db):
        b = _seed_brand(isolated_rbac_db, "LockedBrand")
        endpoints = [
            ("GET", "/api/v1/status"),
            ("POST", "/api/v1/ai-test"),
            ("GET", "/api/v1/brand/strategies"),
            ("GET", f"/api/v1/brand/strategy/{b.id}"),
            ("DELETE", f"/api/v1/brand/strategy/{b.id}"),
            ("GET", "/api/v1/content/stats"),
            ("GET", "/api/v1/content/posts"),
            ("GET", "/api/v1/automations/stats"),
            ("GET", "/api/v1/automations"),
            ("GET", "/api/v1/chat/sessions"),
            ("GET", "/api/v1/media/status"),
            ("GET", "/api/v1/media"),
            ("GET", "/api/v1/integrations/accounts"),
            ("GET", "/api/v1/integrations/instagram/status"),
            ("GET", "/api/v1/approvals/brands"),
            ("GET", f"/api/v1/approvals/brands/{b.id}/settings"),
        ]
        for method, path in endpoints:
            res = client.request(method, path)
            assert res.status_code == 401, f"{method} {path} returned {res.status_code} instead of 401"

    def test_cross_brand_idor_and_list_isolation(self, isolated_rbac_db):
        brand_a = _seed_brand(isolated_rbac_db, "BrandA")
        brand_b = _seed_brand(isolated_rbac_db, "BrandB")

        post_a = ScheduledPost(
            strategy_id=brand_a.id,
            brand_name="BrandA",
            platform="instagram",
            content="Post A",
            status="pending_approval",
            approval_status="pending",
            publish_mode="manual",
        )
        post_b = ScheduledPost(
            strategy_id=brand_b.id,
            brand_name="BrandB",
            platform="instagram",
            content="Post B",
            status="pending_approval",
            approval_status="pending",
            publish_mode="manual",
        )
        auto_b = Automation(
            strategy_id=brand_b.id,
            brand_name="BrandB",
            name="Auto B",
            platform="instagram",
            platforms=["instagram"],
            target_audience="Devs",
        )
        chat_b = ChatSession(strategy_id=brand_b.id, brand_name="BrandB", title="Secret Chat B")
        media_b = MediaAsset(
            strategy_id=brand_b.id,
            brand_name="BrandB",
            filename="b.png",
            storage_path="/tmp/b.png",
        )
        acc_b = SocialAccount(
            strategy_id=brand_b.id,
            platform="instagram",
            account_name="IG_B",
            account_id="ig_b_1",
            access_token="enc",
        )
        isolated_rbac_db.add_all([post_a, post_b, auto_b, chat_b, media_b, acc_b])

        mgr_a = register_user(
            isolated_rbac_db,
            email="mgr_a@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="Manager A",
            email_verified=True,
        )
        isolated_rbac_db.add(
            BrandMembership(user_id=mgr_a.id, brand_id=brand_a.id, role="brand_manager")
        )
        isolated_rbac_db.commit()

        _login("mgr_a@brandforge.ai", "Str0ng!Passw0rd#2026")

        # List endpoints only return Brand A data
        strats = client.get("/api/v1/brand/strategies").json()
        assert [s["brand_name"] for s in strats] == ["BrandA"]

        posts = client.get("/api/v1/content/posts").json()
        assert [p["content"] for p in posts] == ["Post A"]

        assert client.get("/api/v1/automations").json() == []
        assert client.get("/api/v1/chat/sessions").json() == []
        assert client.get("/api/v1/media").json() == []
        assert client.get("/api/v1/integrations/accounts").json() == []

        # Direct ID access to Brand B resources is blocked with 403
        assert client.get(f"/api/v1/brand/strategy/{brand_b.id}").status_code == 403
        assert client.get(f"/api/v1/content/posts/{post_b.id}").status_code == 403
        assert client.post(f"/api/v1/content/posts/{post_b.id}/approve").status_code == 403
        assert client.get(f"/api/v1/automations/{auto_b.id}").status_code == 403
        assert client.get(f"/api/v1/chat/sessions/{chat_b.id}").status_code == 403
        assert client.delete(f"/api/v1/media/{media_b.id}").status_code == 403
        assert client.post(f"/api/v1/integrations/accounts/{acc_b.id}/disconnect").status_code == 403
        assert client.get(f"/api/v1/approvals/brands/{brand_b.id}/settings").status_code == 403

        # Brand Manager cannot delete Brand A strategy or set Brand A primary approver (admin-only)
        assert client.delete(f"/api/v1/brand/strategy/{brand_a.id}").status_code == 403
        assert (
            client.put(
                f"/api/v1/approvals/brands/{brand_a.id}/primary-approver",
                json={
                    "display_name": "Priya",
                    "phone_number_e164": "+919800000001",
                    "phone_verified": True,
                },
            ).status_code
            == 403
        )

    def test_viewer_read_only_and_admin_privileges(self, isolated_rbac_db):
        brand_a = _seed_brand(isolated_rbac_db, "ViewerBrand")
        post_a = ScheduledPost(
            strategy_id=brand_a.id,
            brand_name="ViewerBrand",
            platform="instagram",
            content="Viewer test post",
            status="pending_approval",
            approval_status="pending",
            publish_mode="manual",
        )
        isolated_rbac_db.add(post_a)

        viewer = register_user(
            isolated_rbac_db,
            email="viewer@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="Viewer",
            email_verified=True,
        )
        admin = register_user(
            isolated_rbac_db,
            email="admin@brandforge.ai",
            password="Str0ng!Passw0rd#2026",
            full_name="Admin",
            email_verified=True,
        )
        isolated_rbac_db.add_all(
            [
                BrandMembership(user_id=viewer.id, brand_id=brand_a.id, role="viewer"),
                BrandMembership(user_id=admin.id, brand_id=brand_a.id, role="admin"),
            ]
        )
        isolated_rbac_db.commit()

        _login("viewer@brandforge.ai", "Str0ng!Passw0rd#2026")
        assert client.get(f"/api/v1/brand/strategy/{brand_a.id}").status_code == 200
        assert client.get(f"/api/v1/content/posts/{post_a.id}").status_code == 200
        assert client.get(f"/api/v1/approvals/brands/{brand_a.id}/settings").status_code == 200
        assert client.post(f"/api/v1/content/posts/{post_a.id}/approve").status_code == 403
        assert (
            client.post(
                "/api/v1/chat/sessions",
                json={"strategy_id": str(brand_a.id)},
            ).status_code
            == 403
        )

        # Admin can configure primary approver on assigned brand
        _login("admin@brandforge.ai", "Str0ng!Passw0rd#2026")
        res = client.put(
            f"/api/v1/approvals/brands/{brand_a.id}/primary-approver",
            json={
                "display_name": "Priya",
                "phone_number_e164": "+919800000001",
                "phone_verified": True,
            },
        )
        assert res.status_code == 200
