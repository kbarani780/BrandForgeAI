"""
BrandForge AI — Isolated Automated Tests for Phase 6B Authentication Foundation.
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
from app.database.models import AuthAuditLog, AuthToken, User, UserSession
from app.main import app
from app.services.auth import (
    ACCESS_TOKEN_COOKIE,
    CSRF_COOKIE,
    REFRESH_TOKEN_COOKIE,
    AuthError,
    bootstrap_initial_owner,
    create_auth_token,
    hash_password,
    register_user,
    validate_jwt_config,
    verify_password,
)

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)


@pytest.fixture(autouse=True)
def isolated_auth_db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    client.cookies.clear()
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("ALLOW_PUBLIC_SIGNUP", "false")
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


class TestPhase6BAuthFoundation:
    def test_argon2_password_hashing_and_verification(self):
        pw = "Str0ng!Passw0rd#2026"
        hashed = hash_password(pw)
        assert hashed != pw
        assert hashed.startswith("$argon2")
        assert verify_password(pw, hashed) is True
        assert verify_password("wrong-password", hashed) is False

    def test_validate_jwt_config_fail_fast_in_production(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", "enc_secret_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")

        monkeypatch.setenv("JWT_SECRET_KEY", "")
        with pytest.raises(RuntimeError, match="JWT_SECRET_KEY"):
            from app.services.auth import get_jwt_secret
            get_jwt_secret()

        monkeypatch.setenv("JWT_SECRET_KEY", "too-short")
        with pytest.raises(RuntimeError, match="at least 32"):
            validate_jwt_config()

        monkeypatch.setenv("JWT_SECRET_KEY", "enc_secret_AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=")
        with pytest.raises(RuntimeError, match="distinct from TOKEN_ENCRYPTION_SECRET"):
            validate_jwt_config()

        monkeypatch.setenv("JWT_SECRET_KEY", "distinct_prod_jwt_secret_with_sufficient_entropy_1234")
        validate_jwt_config()

    def test_public_signup_disabled_by_default_and_enabled_via_flag(self, isolated_auth_db, monkeypatch):
        cfg_default = client.get("/api/v1/auth/config")
        assert cfg_default.status_code == 200
        assert cfg_default.json() == {"public_signup_enabled": False}

        payload = {
            "email": "user@example.com",
            "password": "Str0ng!Passw0rd#2026",
            "confirm_password": "Str0ng!Passw0rd#2026",
            "full_name": "Test User",
            "terms_accepted": True,
            "privacy_accepted": True,
        }
        res_blocked = client.post("/api/v1/auth/register", json=payload)
        assert res_blocked.status_code == 403

        monkeypatch.setenv("ALLOW_PUBLIC_SIGNUP", "true")
        cfg_enabled = client.get("/api/v1/auth/config")
        assert cfg_enabled.status_code == 200
        assert cfg_enabled.json() == {"public_signup_enabled": True}

        res_ok = client.post("/api/v1/auth/register", json=payload)
        assert res_ok.status_code == 201
        assert res_ok.json()["global_role"] == "member"

        res_dup = client.post("/api/v1/auth/register", json=payload)
        assert res_dup.status_code == 409

    def test_login_me_csrf_refresh_rotation_and_replay_detection(self, isolated_auth_db):
        register_user(
            isolated_auth_db,
            email="alice@example.com",
            password="Str0ng!Passw0rd#2026",
            full_name="Alice",
            email_verified=True,
        )

        # Unauthenticated /me fails with 401
        assert client.get("/api/v1/auth/me").status_code == 401

        # Login sets access, refresh, and csrf cookies
        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "alice@example.com", "password": "Str0ng!Passw0rd#2026"},
        )
        assert login_res.status_code == 200
        assert ACCESS_TOKEN_COOKIE in client.cookies
        assert REFRESH_TOKEN_COOKIE in client.cookies
        assert CSRF_COOKIE in client.cookies

        me_res = client.get("/api/v1/auth/me")
        assert me_res.status_code == 200
        assert me_res.json()["email"] == "alice@example.com"

        # Refresh without CSRF header -> 403
        assert client.post("/api/v1/auth/refresh").status_code == 403

        # Refresh with valid CSRF header rotates refresh token
        old_refresh = client.cookies.get(REFRESH_TOKEN_COOKIE)
        csrf = client.cookies.get(CSRF_COOKIE)
        ref_res = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
        assert ref_res.status_code == 200
        new_refresh = client.cookies.get(REFRESH_TOKEN_COOKIE)
        assert new_refresh != old_refresh

        # Logout with CSRF clears cookies and revokes session
        csrf2 = client.cookies.get(CSRF_COOKIE)
        out_res = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf2})
        assert out_res.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 401

        # Presenting revoked refresh token triggers replay detection -> 401
        client.cookies.set(REFRESH_TOKEN_COOKIE, old_refresh)
        client.cookies.set(CSRF_COOKIE, "csrf-replay-test")
        replay_res = client.post(
            "/api/v1/auth/refresh",
            headers={"X-CSRF-Token": "csrf-replay-test"},
        )
        assert replay_res.status_code == 401

    def test_brute_force_lockout_after_five_failures(self, isolated_auth_db):
        register_user(
            isolated_auth_db,
            email="locked@example.com",
            password="Str0ng!Passw0rd#2026",
            full_name="Locked User",
        )
        for _ in range(5):
            r = client.post(
                "/api/v1/auth/login",
                json={"email": "locked@example.com", "password": "WrongPassword123"},
            )
            assert r.status_code == 401

        locked_res = client.post(
            "/api/v1/auth/login",
            json={"email": "locked@example.com", "password": "Str0ng!Passw0rd#2026"},
        )
        assert locked_res.status_code == 429

    def test_password_reset_and_email_verification_invalidate_prior_jwt(self, isolated_auth_db):
        user = register_user(
            isolated_auth_db,
            email="reset@example.com",
            password="Old!Passw0rd#2026",
            full_name="Reset User",
        )
        # Unverified user cannot log in yet
        blocked_login = client.post(
            "/api/v1/auth/login",
            json={"email": "reset@example.com", "password": "Old!Passw0rd#2026"},
        )
        assert blocked_login.status_code == 403

        # Verify email
        verify_tok = create_auth_token(isolated_auth_db, user=user, purpose="email_verify")
        v_res = client.post("/api/v1/auth/email/verify", json={"token": verify_tok})
        assert v_res.status_code == 200
        isolated_auth_db.refresh(user)
        assert user.email_verified is True

        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "reset@example.com", "password": "Old!Passw0rd#2026"},
        )
        assert login_res.status_code == 200
        old_access = client.cookies.get(ACCESS_TOKEN_COOKIE)

        # Password reset bumps token_version and revokes prior JWT
        reset_tok = create_auth_token(isolated_auth_db, user=user, purpose="password_reset")
        r_res = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": reset_tok, "new_password": "New!Passw0rd#2026"},
        )
        assert r_res.status_code == 200

        # Old JWT is rejected immediately due to token_version bump
        client.cookies.set(ACCESS_TOKEN_COOKIE, old_access)
        assert client.get("/api/v1/auth/me").status_code == 401

        # Reusing reset token fails
        r_reuse = client.post(
            "/api/v1/auth/password-reset/confirm",
            json={"token": reset_tok, "new_password": "Another!Pass2026"},
        )
        assert r_reuse.status_code == 400

        # Audit logs recorded
        audits = isolated_auth_db.execute(select(AuthAuditLog)).scalars().all()
        assert len(audits) >= 3

    def test_bootstrap_initial_owner_only_when_empty(self, isolated_auth_db):
        owner = bootstrap_initial_owner(
            isolated_auth_db,
            email="owner@brandforge.ai",
            password="Owner!Passw0rd#2026",
            full_name="Founder",
        )
        assert owner.global_role == "owner"
        assert owner.email_verified is True

        with pytest.raises(AuthError) as exc:
            bootstrap_initial_owner(
                isolated_auth_db,
                email="second@brandforge.ai",
                password="Second!Passw0rd#2026",
            )
        assert exc.value.status_code == 409

    def test_alembic_auth_migration_upgrade_and_downgrade_isolated_sqlite(
        self, tmp_path, monkeypatch
    ):
        db_file = tmp_path / "alembic_auth.db"
        iso_url = f"sqlite:///{db_file}"
        monkeypatch.setenv("DATABASE_URL", iso_url)

        cfg = AlembicConfig("alembic.ini")
        cfg.set_main_option("sqlalchemy.url", iso_url)

        with patch("logging.config.fileConfig"):
            alembic_command.upgrade(cfg, "a1b2c3d4e5f6")
            alembic_command.upgrade(cfg, "b2c3d4e5f6a7")

            iso_engine = create_engine(iso_url)
            insp = inspect(iso_engine)
            tables = set(insp.get_table_names())
            assert {"users", "user_sessions", "auth_tokens", "auth_audit_logs"}.issubset(tables)

            alembic_command.downgrade(cfg, "a1b2c3d4e5f6")
            insp_after = inspect(iso_engine)
            tables_after = set(insp_after.get_table_names())
            assert "users" not in tables_after
            assert "user_sessions" not in tables_after
            assert "auth_tokens" not in tables_after
            assert "auth_audit_logs" not in tables_after
            assert "brand_approval_settings" in tables_after
            iso_engine.dispose()
