"""
BrandForge AI — Isolated Automated Tests for Phase 6C User & Role Management.
"""

from unittest.mock import patch

import pytest
from alembic import command as alembic_command
from alembic.config import Config as AlembicConfig
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import BrandMembership, BrandStrategy, User
from app.main import app
from app.services.auth import CSRF_COOKIE

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_users_db(monkeypatch):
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

    app.dependency_overrides[get_db] = override_get_db
    try:
        yield db
    finally:
        client.cookies.clear()
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=engine)


def _create_brand(db, name: str) -> BrandStrategy:
    brand = BrandStrategy(
        brand_name=name,
        industry="SaaS",
        product_or_service="Platform",
        target_audience="Developers",
        geographic_market="Global",
        business_goals=["Growth"],
        competitors=[],
    )
    db.add(brand)
    db.commit()
    db.refresh(brand)
    return brand


def _login(email: str, password: str) -> str:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200
    return client.cookies.get(CSRF_COOKIE)


class TestPhase6CUserRoleManagement:
    def test_bootstrap_owner_backfills_existing_brands_and_blocks_second_bootstrap(
        self, isolated_users_db, monkeypatch
    ):
        b1 = _create_brand(isolated_users_db, "ExistingBrand1")
        b2 = _create_brand(isolated_users_db, "ExistingBrand2")

        # Production blocks bootstrap unless ALLOW_OWNER_BOOTSTRAP=true
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("ALLOW_OWNER_BOOTSTRAP", "false")
        blocked = client.post(
            "/api/v1/users/bootstrap-owner",
            json={
                "email": "owner@brandforge.ai",
                "password": "Owner!Passw0rd#2026",
                "full_name": "Founder",
            },
        )
        assert blocked.status_code == 403

        monkeypatch.setenv("ENVIRONMENT", "test")
        res = client.post(
            "/api/v1/users/bootstrap-owner",
            json={
                "email": "owner@brandforge.ai",
                "password": "Owner!Passw0rd#2026",
                "full_name": "Founder",
            },
        )
        assert res.status_code == 201
        assert res.json()["global_role"] == "owner"

        isolated_users_db.refresh(b1)
        isolated_users_db.refresh(b2)
        assert str(b1.owner_user_id) == res.json()["id"]
        assert str(b2.owner_user_id) == res.json()["id"]

        # Second bootstrap fails with 409
        res2 = client.post(
            "/api/v1/users/bootstrap-owner",
            json={
                "email": "attacker@brandforge.ai",
                "password": "Attack!Passw0rd#2026",
                "full_name": "Attacker",
            },
        )
        assert res2.status_code == 409

    def test_invite_accept_and_privilege_escalation_blocked(self, isolated_users_db):
        b_alpha = _create_brand(isolated_users_db, "AlphaBrand")
        b_beta = _create_brand(isolated_users_db, "BetaBrand")

        client.post(
            "/api/v1/users/bootstrap-owner",
            json={
                "email": "owner@brandforge.ai",
                "password": "Owner!Passw0rd#2026",
                "full_name": "Owner",
            },
        )
        owner_csrf = client.cookies.get(CSRF_COOKIE)

        # Owner invites Alice as Admin of AlphaBrand only
        inv_alice = client.post(
            "/api/v1/users/invite",
            headers={"X-CSRF-Token": owner_csrf},
            json={
                "email": "alice@brandforge.ai",
                "full_name": "Alice Admin",
                "brand_assignments": [{"brand_id": str(b_alpha.id), "role": "admin"}],
            },
        )
        assert inv_alice.status_code == 201
        alice_token = inv_alice.json()["invite_token"]
        assert alice_token is not None

        # Alice accepts invite
        acc = client.post(
            "/api/v1/users/accept-invite",
            json={"token": alice_token, "password": "Alice!Passw0rd#2026"},
        )
        assert acc.status_code == 200

        # Reusing invite token fails
        acc_reuse = client.post(
            "/api/v1/users/accept-invite",
            json={"token": alice_token, "password": "Alice!Passw0rd#2026"},
        )
        assert acc_reuse.status_code == 400

        # Log in as Alice (Admin of AlphaBrand)
        alice_csrf = _login("alice@brandforge.ai", "Alice!Passw0rd#2026")

        # Alice can invite Bob to AlphaBrand
        inv_bob = client.post(
            "/api/v1/users/invite",
            headers={"X-CSRF-Token": alice_csrf},
            json={
                "email": "bob@brandforge.ai",
                "full_name": "Bob Manager",
                "brand_assignments": [{"brand_id": str(b_alpha.id), "role": "brand_manager"}],
            },
        )
        assert inv_bob.status_code == 201
        bob_id = inv_bob.json()["user_id"]

        # Alice CANNOT assign Bob to BetaBrand (403)
        cross_assign = client.put(
            f"/api/v1/users/{bob_id}/brands/{b_beta.id}",
            headers={"X-CSRF-Token": alice_csrf},
            json={"role": "admin"},
        )
        assert cross_assign.status_code == 403

        # Alice CANNOT promote herself or Bob to global owner (403)
        escalate = client.put(
            f"/api/v1/users/{bob_id}/status",
            headers={"X-CSRF-Token": alice_csrf},
            json={"global_role": "owner"},
        )
        assert escalate.status_code == 403

        # Owner can deactivate Bob, immediately revoking his access
        bob_token = inv_bob.json()["invite_token"]
        client.post(
            "/api/v1/users/accept-invite",
            json={"token": bob_token, "password": "Bob!Passw0rd#2026"},
        )
        _login("bob@brandforge.ai", "Bob!Passw0rd#2026")
        assert client.get("/api/v1/users/me/memberships").status_code == 200

        owner_csrf = _login("owner@brandforge.ai", "Owner!Passw0rd#2026")
        deact = client.put(
            f"/api/v1/users/{bob_id}/status",
            headers={"X-CSRF-Token": owner_csrf},
            json={"is_active": False},
        )
        assert deact.status_code == 200
        assert deact.json()["is_active"] is False

        # Bob can no longer log in (403)
        bob_login = client.post(
            "/api/v1/auth/login",
            json={"email": "bob@brandforge.ai", "password": "Bob!Passw0rd#2026"},
        )
        assert bob_login.status_code == 403

    def test_alembic_phase6c_migration_upgrade_and_downgrade_isolated_sqlite(
        self, tmp_path, monkeypatch
    ):
        db_file = tmp_path / "alembic_users.db"
        iso_url = f"sqlite:///{db_file}"
        monkeypatch.setenv("DATABASE_URL", iso_url)

        cfg = AlembicConfig("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", iso_url)

        with patch("logging.config.fileConfig"):
            alembic_command.upgrade(cfg, "b2c3d4e5f6a7")
            alembic_command.upgrade(cfg, "c3d4e5f6a7b8")

            iso_engine = create_engine(iso_url)
            insp = inspect(iso_engine)
            assert "brand_memberships" in set(insp.get_table_names())
            bs_cols = {c["name"] for c in insp.get_columns("brand_strategies")}
            sa_cols = {c["name"] for c in insp.get_columns("social_accounts")}
            assert "owner_user_id" in bs_cols
            assert "strategy_id" in sa_cols

            alembic_command.downgrade(cfg, "b2c3d4e5f6a7")
            insp_after = inspect(iso_engine)
            assert "brand_memberships" not in set(insp_after.get_table_names())
            bs_cols_after = {c["name"] for c in insp_after.get_columns("brand_strategies")}
            sa_cols_after = {c["name"] for c in insp_after.get_columns("social_accounts")}
            assert "owner_user_id" not in bs_cols_after
            assert "strategy_id" not in sa_cols_after
            iso_engine.dispose()
