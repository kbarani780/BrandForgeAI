"""
BrandForge AI — Comprehensive Security Tests for Public Self-Registration,
Email Verification, RBAC Isolation, and Session Security.
"""

from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import (
    AuthAuditLog,
    AuthToken,
    BrandMembership,
    BrandStrategy,
    ScheduledPost,
    User,
    UserSession,
)
from app.main import app
from app.services.auth import (
    ACCESS_TOKEN_COOKIE,
    CSRF_COOKIE,
    REFRESH_TOKEN_COOKIE,
    _RATE_LIMIT_BUCKETS,
    hash_token,
)

TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
client = TestClient(app)


def _valid_payload(**overrides):
    data = {
        "full_name": "Jane Doe",
        "email": "Jane.Doe@Example.COM",
        "password": "Str0ng!Passw0rd#2026",
        "confirm_password": "Str0ng!Passw0rd#2026",
        "terms_accepted": True,
        "privacy_accepted": True,
    }
    data.update(overrides)
    return data


@pytest.fixture(autouse=True)
def isolated_reg_db(monkeypatch):
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    client.cookies.clear()
    _RATE_LIMIT_BUCKETS.clear()
    monkeypatch.setenv("ENVIRONMENT", "test")
    monkeypatch.setenv("ALLOW_PUBLIC_SIGNUP", "true")
    monkeypatch.setenv("EMAIL_PROVIDER", "mock")
    monkeypatch.setenv("APP_PUBLIC_URL", "http://localhost:3000")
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
        _RATE_LIMIT_BUCKETS.clear()
        app.dependency_overrides.clear()
        db.close()
        Base.metadata.drop_all(bind=engine)


class TestPublicRegistrationValidation:
    def test_valid_registration_creates_unverified_member_and_hashed_token(self, isolated_reg_db):
        captured_urls = []
        with patch("app.services.email_provider.MockEmailProvider.send_verification_email") as mock_send:
            mock_send.side_effect = lambda **kw: captured_urls.append(kw["verification_url"]) or True
            res = client.post("/api/v1/auth/register", json=_valid_payload())

        assert res.status_code == 201
        body = res.json()
        assert body["email"] == "jane.doe@example.com"
        assert body["full_name"] == "Jane Doe"
        assert body["global_role"] == "member"
        assert body["email_verified"] is False
        assert body["is_active"] is True
        assert ACCESS_TOKEN_COOKIE not in res.cookies
        assert REFRESH_TOKEN_COOKIE not in res.cookies

        user = isolated_reg_db.execute(
            select(User).where(User.email == "jane.doe@example.com")
        ).scalar_one()
        assert user.password_hash.startswith("$argon2")
        assert user.password_hash != "Str0ng!Passw0rd#2026"
        assert user.email_verified is False

        tokens = isolated_reg_db.execute(
            select(AuthToken).where(AuthToken.user_id == user.id, AuthToken.purpose == "email_verify")
        ).scalars().all()
        assert len(tokens) == 1
        assert len(captured_urls) == 1
        raw_token = captured_urls[0].split("token=")[-1]
        assert tokens[0].token_hash == hash_token(raw_token)
        assert tokens[0].token_hash != raw_token

        memberships = isolated_reg_db.execute(
            select(BrandMembership).where(BrandMembership.user_id == user.id)
        ).scalars().all()
        assert memberships == []

        audit = isolated_reg_db.execute(
            select(AuthAuditLog).where(AuthAuditLog.actor_user_id == user.id)
        ).scalar_one()
        assert audit.action == "user_registered"
        assert audit.metadata_json.get("terms_accepted") is True
        assert audit.metadata_json.get("privacy_accepted") is True

    def test_invalid_email_rejected(self):
        res = client.post("/api/v1/auth/register", json=_valid_payload(email="not-an-email"))
        assert res.status_code == 422

    def test_duplicate_email_rejected_case_insensitively(self):
        assert client.post("/api/v1/auth/register", json=_valid_payload()).status_code == 201
        dup = client.post(
            "/api/v1/auth/register",
            json=_valid_payload(email="jane.doe@example.com"),
        )
        assert dup.status_code == 409

    @pytest.mark.parametrize(
        "weak_pw",
        [
            "Short1!",
            "alllowercase123!",
            "ALLUPPERCASE123!",
            "NoDigitsHere!@#",
            "NoSpecialChars123",
        ],
    )
    def test_weak_passwords_rejected(self, weak_pw):
        res = client.post(
            "/api/v1/auth/register",
            json=_valid_payload(password=weak_pw, confirm_password=weak_pw),
        )
        assert res.status_code == 422

    def test_password_mismatch_rejected(self):
        res = client.post(
            "/api/v1/auth/register",
            json=_valid_payload(confirm_password="Different!Passw0rd#2026"),
        )
        assert res.status_code == 422

    def test_missing_terms_or_privacy_acceptance_rejected(self):
        r1 = client.post("/api/v1/auth/register", json=_valid_payload(terms_accepted=False))
        assert r1.status_code == 422
        r2 = client.post("/api/v1/auth/register", json=_valid_payload(privacy_accepted=False))
        assert r2.status_code == 422

    def test_public_registration_disabled_rejected(self, monkeypatch):
        monkeypatch.setenv("ALLOW_PUBLIC_SIGNUP", "false")
        cfg = client.get("/api/v1/auth/config")
        assert cfg.status_code == 200
        assert cfg.json() == {"public_signup_enabled": False}

        res = client.post("/api/v1/auth/register", json=_valid_payload())
        assert res.status_code == 403

    def test_malformed_and_oversized_payload_rejected(self):
        malformed = client.post(
            "/api/v1/auth/register",
            content="{bad-json",
            headers={"Content-Type": "application/json"},
        )
        assert malformed.status_code == 422

        oversized = client.post(
            "/api/v1/auth/register",
            json=_valid_payload(full_name="A" * 20000),
        )
        assert oversized.status_code == 413


class TestEmailVerificationWorkflow:
    def _register_and_capture_token(self, email="verify.me@example.com"):
        captured = []
        with patch("app.services.email_provider.MockEmailProvider.send_verification_email") as mock_send:
            mock_send.side_effect = lambda **kw: captured.append(kw["verification_url"]) or True
            res = client.post("/api/v1/auth/register", json=_valid_payload(email=email))
        assert res.status_code == 201
        return captured[0].split("token=")[-1]

    def test_unverified_login_blocked_and_verified_login_allowed(self):
        raw_token = self._register_and_capture_token()

        # Wrong password still returns 401 (does not leak unverified status)
        wrong_pw = client.post(
            "/api/v1/auth/login",
            json={"email": "verify.me@example.com", "password": "Wrong!Password#123"},
        )
        assert wrong_pw.status_code == 401

        # Correct password on unverified account is blocked with 403 and sets no cookies
        unverified_login = client.post(
            "/api/v1/auth/login",
            json={"email": "verify.me@example.com", "password": "Str0ng!Passw0rd#2026"},
        )
        assert unverified_login.status_code == 403
        assert ACCESS_TOKEN_COOKIE not in unverified_login.cookies

        # Verify email
        verify_res = client.post("/api/v1/auth/email/verify", json={"token": raw_token})
        assert verify_res.status_code == 200

        # Reusing the same token fails
        reuse_res = client.post("/api/v1/auth/email/verify", json={"token": raw_token})
        assert reuse_res.status_code == 400

        # Verified login succeeds
        ok_login = client.post(
            "/api/v1/auth/login",
            json={"email": "verify.me@example.com", "password": "Str0ng!Passw0rd#2026"},
        )
        assert ok_login.status_code == 200
        assert client.get("/api/v1/auth/me").status_code == 200

    def test_invalid_and_expired_verification_tokens_rejected(self, isolated_reg_db):
        raw_token = self._register_and_capture_token()

        invalid_res = client.post(
            "/api/v1/auth/email/verify",
            json={"token": "invalid_token_value_that_does_not_exist"},
        )
        assert invalid_res.status_code == 400

        tok_row = isolated_reg_db.execute(
            select(AuthToken).where(AuthToken.token_hash == hash_token(raw_token))
        ).scalar_one()
        tok_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        isolated_reg_db.add(tok_row)
        isolated_reg_db.commit()

        expired_res = client.post("/api/v1/auth/email/verify", json={"token": raw_token})
        assert expired_res.status_code == 400

    def test_resend_verification_invalidates_old_token_and_prevents_enumeration(self):
        old_token = self._register_and_capture_token()

        captured_new = []
        with patch("app.services.email_provider.MockEmailProvider.send_verification_email") as mock_send:
            mock_send.side_effect = lambda **kw: captured_new.append(kw["verification_url"]) or True
            resend_ok = client.post(
                "/api/v1/auth/email/resend-verification",
                json={"email": "verify.me@example.com"},
            )
            resend_unknown = client.post(
                "/api/v1/auth/email/resend-verification",
                json={"email": "nobody@example.com"},
            )

        assert resend_ok.status_code == 200
        assert resend_unknown.status_code == 200
        assert resend_ok.json() == resend_unknown.json()

        new_token = captured_new[0].split("token=")[-1]
        assert new_token != old_token

        # Old token must no longer work
        assert client.post("/api/v1/auth/email/verify", json={"token": old_token}).status_code == 400
        # New token works
        assert client.post("/api/v1/auth/email/verify", json={"token": new_token}).status_code == 200


class TestRegistrationRBACAndSessionSecurity:
    def test_cannot_escalate_role_or_assign_brand_at_registration(self, isolated_reg_db):
        brand = BrandStrategy(
            brand_name="ProtectedBrand",
            industry="SaaS",
            product_or_service="Platform",
            target_audience="B2B",
            geographic_market="Global",
            business_goals=["Growth"],
            competitors=[],
        )
        isolated_reg_db.add(brand)
        isolated_reg_db.commit()
        isolated_reg_db.refresh(brand)

        for extra_fields in (
            {"global_role": "owner"},
            {"global_role": "admin"},
            {"role": "admin"},
            {"brand_id": str(brand.id)},
            {"user_id": "00000000-0000-0000-0000-000000000001"},
            {"email_verified": True},
        ):
            r = client.post("/api/v1/auth/register", json=_valid_payload(**extra_fields))
            assert r.status_code == 422

    def test_new_verified_user_cannot_access_existing_brands_or_resources(self, isolated_reg_db):
        brand = BrandStrategy(
            brand_name="SecretBrand",
            industry="Fintech",
            product_or_service="Platform",
            target_audience="Enterprise",
            geographic_market="Global",
            business_goals=["Scale"],
            competitors=[],
        )
        isolated_reg_db.add(brand)
        isolated_reg_db.flush()
        post = ScheduledPost(
            strategy_id=brand.id,
            brand_name="SecretBrand",
            platform="linkedin",
            content="Confidential post",
            status="draft",
            timezone="UTC",
        )
        isolated_reg_db.add(post)
        isolated_reg_db.commit()
        isolated_reg_db.refresh(brand)
        isolated_reg_db.refresh(post)

        captured = []
        with patch("app.services.email_provider.MockEmailProvider.send_verification_email") as mock_send:
            mock_send.side_effect = lambda **kw: captured.append(kw["verification_url"]) or True
            assert client.post("/api/v1/auth/register", json=_valid_payload()).status_code == 201
        token = captured[0].split("token=")[-1]
        assert client.post("/api/v1/auth/email/verify", json={"token": token}).status_code == 200

        login_res = client.post(
            "/api/v1/auth/login",
            json={"email": "jane.doe@example.com", "password": "Str0ng!Passw0rd#2026"},
        )
        assert login_res.status_code == 200

        # Cookie security flags
        set_cookies = login_res.headers.get_list("set-cookie")
        access_hdr = [c for c in set_cookies if f"{ACCESS_TOKEN_COOKIE}=" in c][0]
        refresh_hdr = [c for c in set_cookies if f"{REFRESH_TOKEN_COOKIE}=" in c][0]
        assert "HttpOnly" in access_hdr
        assert "HttpOnly" in refresh_hdr
        assert "SameSite=lax" in access_hdr

        # Zero brand access & cannot see other users or invite users
        assert client.get("/api/v1/brand/strategies").json() == []
        assert client.get(f"/api/v1/brand/strategy/{brand.id}").status_code == 403
        assert client.get(f"/api/v1/content/posts/{post.id}").status_code == 403
        visible_users = client.get("/api/v1/users")
        assert visible_users.status_code == 200
        assert [u["email"] for u in visible_users.json()] == ["jane.doe@example.com"]
        csrf = client.cookies.get(CSRF_COOKIE)
        invite_attempt = client.post(
            "/api/v1/users/invite",
            headers={"X-CSRF-Token": csrf},
            json={"email": "x@example.com", "full_name": "X", "brand_assignments": []},
        )
        assert invite_attempt.status_code == 403

        # Expired refresh session is rejected
        session = isolated_reg_db.execute(select(UserSession)).scalar_one()
        session.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        isolated_reg_db.add(session)
        isolated_reg_db.commit()

        csrf = client.cookies.get(CSRF_COOKIE)
        expired_refresh = client.post("/api/v1/auth/refresh", headers={"X-CSRF-Token": csrf})
        assert expired_refresh.status_code == 401
