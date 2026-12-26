"""
BrandForge AI — Phase 1 Shared Security & Publishing Foundation Tests.

Covers:
1. Persistent DB-backed OAuth state (creation, expiry, platform mismatch, replay, browser cookie binding).
2. OAuth state survival across simulated application restarts and multiple workers.
3. Concurrent attempts to consume the same OAuth state (atomic single-use).
4. Secure account disconnection (token clearing, audit preservation, response redaction, exclusion).
5. LinkedIn publishing authorization safeguards (empty scopes rejected, member vs org permissions, unsupported types).
6. Deterministic account selection (explicit social_account_id, unambiguous single account, safe ambiguity refusal).
7. Scheduler fairness (manual and unconnected posts never starve eligible automatic posts; UTC & concurrency preserved).
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
import urllib.parse

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.models import Automation, OAuthState, ScheduledPost, SocialAccount
from app.main import app, create_app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner
from app.services.crypto import encrypt_token
from app.services.oauth_state import (
    OAUTH_BINDING_COOKIE_NAME,
    cleanup_expired_states,
    create_oauth_state,
    verify_and_consume_state,
)
from app.services.publisher.account_selector import resolve_publishing_account
from app.services.publisher.base import PublishResult
from app.services.publisher.linkedin import LinkedInPublisher
from app.services.publisher.manager import publishing_manager
from app.services.scheduler import process_due_scheduled_posts


TEST_DB_URL = "sqlite:///:memory:"
engine = create_engine(
    TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


@pytest.fixture(autouse=True)
def setup_test_db(monkeypatch):
    monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", Fernet.generate_key().decode("utf-8"))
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


class TestPersistentOAuthState:
    def test_state_creation_platform_mismatch_expiry_and_replay(self, setup_test_db):
        state = create_oauth_state(setup_test_db, platform="instagram")
        assert len(state) >= 32

        # Wrong platform must be rejected without consuming valid state
        assert verify_and_consume_state(setup_test_db, platform="linkedin", state=state) is False
        assert verify_and_consume_state(setup_test_db, platform="facebook", state=state) is False

        # Valid platform succeeds once and consumes state
        assert verify_and_consume_state(setup_test_db, platform="instagram", state=state) is True
        # Replay fails
        assert verify_and_consume_state(setup_test_db, platform="instagram", state=state) is False

        # Expired state fails and cleanup removes it
        expired_state = create_oauth_state(setup_test_db, platform="instagram", ttl_seconds=-10)
        assert verify_and_consume_state(setup_test_db, platform="instagram", state=expired_state) is False
        removed = cleanup_expired_states(setup_test_db)
        assert removed >= 1

    def test_oauth_state_survives_application_restart(self, tmp_path: Path, monkeypatch):
        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "false")
        monkeypatch.setenv("CORS_ORIGINS", "http://localhost:3000")
        db_file = tmp_path / "restart_state.db"
        db_url = f"sqlite:///{db_file}"

        # Worker / Process 1
        engine1 = create_engine(db_url, connect_args={"check_same_thread": False})
        Base.metadata.create_all(bind=engine1)
        Session1 = sessionmaker(autocommit=False, autoflush=False, bind=engine1)
        app1 = create_app()

        def get_db_1():
            s = Session1()
            try:
                yield s
            finally:
                s.close()

        app1.dependency_overrides[get_db] = get_db_1
        with Session1() as s1:
            state = create_oauth_state(s1, platform="instagram")
        engine1.dispose()

        # Worker / Process 2 (fresh app + fresh DB engine after restart)
        engine2 = create_engine(db_url, connect_args={"check_same_thread": False})
        Session2 = sessionmaker(autocommit=False, autoflush=False, bind=engine2)
        app2 = create_app()

        def get_db_2():
            s = Session2()
            try:
                yield s
            finally:
                s.close()

        app2.dependency_overrides[get_db] = get_db_2
        with Session2() as s2:
            assert verify_and_consume_state(s2, platform="instagram", state=state) is True
            assert verify_and_consume_state(s2, platform="instagram", state=state) is False
        engine2.dispose()

    def test_concurrent_state_consumption_allows_only_one_winner(self, tmp_path: Path):
        db_file = tmp_path / "concurrent_state.db"
        db_url = f"sqlite:///{db_file}"
        conc_engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False, "timeout": 30},
        )
        Base.metadata.create_all(bind=conc_engine)
        ConcSession = sessionmaker(autocommit=False, autoflush=False, bind=conc_engine)

        with ConcSession() as s:
            shared_state = create_oauth_state(s, platform="instagram")

        def attempt_consume(_idx: int) -> bool:
            with ConcSession() as thread_db:
                return verify_and_consume_state(thread_db, platform="instagram", state=shared_state)

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt_consume, range(8)))

        conc_engine.dispose()
        assert sum(1 for ok in results if ok) == 1

    def test_browser_binding_cookie_blocks_cross_browser_callback(self, monkeypatch, setup_test_db):
        monkeypatch.delenv("INSTAGRAM_CONFIG_ID", raising=False)
        monkeypatch.setenv("INSTAGRAM_APP_ID", "123456789")
        monkeypatch.setenv("INSTAGRAM_APP_SECRET", "mock_secret")
        monkeypatch.setenv("INSTAGRAM_REDIRECT_URI", "http://localhost:8000/api/v1/integrations/instagram/callback")
        monkeypatch.setenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "http://localhost:3000/integrations")

        browser_a = TestClient(app, follow_redirects=False)
        browser_b = TestClient(app, follow_redirects=False)

        auth_res = browser_a.get("/api/v1/integrations/instagram/authorize")
        assert auth_res.status_code == 307
        parsed = urllib.parse.urlparse(auth_res.headers["location"])
        state = urllib.parse.parse_qs(parsed.query)["state"][0]
        assert OAUTH_BINDING_COOKIE_NAME in auth_res.cookies

        # Browser B (missing binding cookie) cannot consume Browser A's state
        res_b = browser_b.get(f"/api/v1/integrations/instagram/callback?code=fake_code&state={state}")
        assert res_b.status_code == 307
        assert "instagram=error" in res_b.headers["location"]

        # State is still intact for Browser A with the matching cookie
        row = setup_test_db.execute(select(OAuthState).where(OAuthState.state == state)).scalars().first()
        assert row is not None

        with patch(
            "app.api.v1.integrations.exchange_code_for_short_lived_token",
            new_callable=AsyncMock,
            return_value={"access_token": "short_tok", "user_id": "178414001"},
        ), patch(
            "app.api.v1.integrations.exchange_for_long_lived_token",
            new_callable=AsyncMock,
            return_value={"access_token": "long_tok", "expires_in": 5184000},
        ), patch(
            "app.api.v1.integrations.fetch_instagram_profile",
            new_callable=AsyncMock,
            return_value={"id": "178414001", "username": "bound_user", "account_type": "BUSINESS"},
        ):
            res_a = browser_a.get(f"/api/v1/integrations/instagram/callback?code=valid_code&state={state}")
            assert res_a.status_code == 307
            assert "instagram=success" in res_a.headers["location"]


class TestSecureAccountDisconnection:
    @pytest.mark.anyio
    async def test_disconnect_clears_tokens_preserves_audit_and_excludes_from_publishing(self, setup_test_db):
        client = TestClient(app)
        acc = SocialAccount(
            platform="facebook",
            account_name="Brand Page",
            account_id="page_12345",
            access_token=encrypt_token("super_secret_fb_token"),
            refresh_token=encrypt_token("super_secret_refresh_token"),
            account_type="page",
            publishing_supported=True,
            profile_url="https://facebook.com/brandpage",
            is_active=True,
        )
        setup_test_db.add(acc)
        setup_test_db.commit()
        setup_test_db.refresh(acc)

        # List accounts must never expose access_token or refresh_token
        list_res = client.get("/api/v1/integrations/accounts")
        assert list_res.status_code == 200
        accounts_json = list_res.json()
        assert len(accounts_json) == 1
        assert "access_token" not in accounts_json[0]
        assert "refresh_token" not in accounts_json[0]

        # Disconnect wipes tokens and preserves non-secret audit info
        disc_res = client.post(f"/api/v1/integrations/accounts/{acc.id}/disconnect")
        assert disc_res.status_code == 200

        setup_test_db.expire_all()
        reloaded = setup_test_db.get(SocialAccount, acc.id)
        assert reloaded.is_active is False
        assert reloaded.access_token == ""
        assert reloaded.refresh_token is None
        assert reloaded.account_name == "Brand Page"
        assert reloaded.account_id == "page_12345"
        assert reloaded.profile_url == "https://facebook.com/brandpage"

        # Disconnected account cannot be selected (neither implicitly nor via explicit ID)
        post = ScheduledPost(
            brand_name="Brand",
            platform="facebook",
            content="Should not publish to disconnected account",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            social_account_id=acc.id,
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        resolution = resolve_publishing_account(post, setup_test_db)
        assert resolution.account is None
        pub_res = await publishing_manager.publish_post(post, setup_test_db)
        assert pub_res.success is False
        assert "disconnected" in (pub_res.error_message or "").lower()


class TestLinkedInAuthorizationSafeguards:
    def test_empty_or_missing_scopes_rejected(self, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        pub = LinkedInPublisher()
        for scopes in ([], None):
            member_acc = SocialAccount(
                platform="linkedin",
                account_name="Member",
                account_id="urn:li:person:101",
                access_token=encrypt_token("tok"),
                account_type="member",
                publishing_supported=True,
                verified_scopes=scopes,
                is_active=True,
            )
            ok, msg = pub.can_publish(member_acc)
            assert ok is False
            assert "w_member_social" in (msg or "")

    def test_member_vs_organization_scopes_and_unsupported_types(self, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        pub = LinkedInPublisher()

        # Member with w_member_social -> allowed
        valid_member = SocialAccount(
            platform="linkedin",
            account_name="Member",
            account_id="urn:li:person:101",
            access_token=encrypt_token("tok"),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["openid", "profile", "w_member_social"],
            is_active=True,
        )
        assert pub.can_publish(valid_member) == (True, None)

        # Organization missing w_organization_social -> rejected even if w_member_social is present
        org_missing_scope = SocialAccount(
            platform="linkedin",
            account_name="Org Page",
            account_id="urn:li:organization:202",
            access_token=encrypt_token("tok"),
            account_type="organization",
            publishing_supported=True,
            verified_scopes=["w_member_social"],
            is_active=True,
        )
        ok, msg = pub.can_publish(org_missing_scope)
        assert ok is False
        assert "w_organization_social" in (msg or "")

        # Organization with w_organization_social -> allowed
        valid_org = SocialAccount(
            platform="linkedin",
            account_name="Org Page",
            account_id="urn:li:organization:202",
            access_token=encrypt_token("tok"),
            account_type="page",
            publishing_supported=True,
            verified_scopes=["w_organization_social"],
            is_active=True,
        )
        assert pub.can_publish(valid_org) == (True, None)

        # Unsupported account types rejected
        for bad_type in ("personal", "professional", "creator", "unknown"):
            bad_acc = SocialAccount(
                platform="linkedin",
                account_name="Unsupported",
                account_id="urn:li:person:303",
                access_token=encrypt_token("tok"),
                account_type=bad_type,
                publishing_supported=True,
                verified_scopes=["w_member_social", "w_organization_social"],
                is_active=True,
            )
            ok, msg = pub.can_publish(bad_acc)
            assert ok is False
            assert "unsupported" in (msg or "").lower()


class TestDeterministicAccountSelection:
    @pytest.mark.anyio
    async def test_ambiguous_accounts_fail_safely_while_explicit_id_succeeds(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        acc1 = SocialAccount(
            platform="linkedin",
            account_name="Member Profile",
            account_id="urn:li:person:111",
            access_token=encrypt_token("tok1"),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["w_member_social"],
            is_active=True,
        )
        acc2 = SocialAccount(
            platform="linkedin",
            account_name="Company Page",
            account_id="urn:li:organization:222",
            access_token=encrypt_token("tok2"),
            account_type="organization",
            publishing_supported=True,
            verified_scopes=["w_organization_social"],
            is_active=True,
        )
        setup_test_db.add_all([acc1, acc2])
        setup_test_db.commit()

        # Post without social_account_id is ambiguous and must fail safely without calling adapter
        ambiguous_post = ScheduledPost(
            brand_name="Brand",
            platform="linkedin",
            content="Ambiguous target post",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add(ambiguous_post)
        setup_test_db.commit()

        adapter = publishing_manager.get_publisher("linkedin")
        mock_pub = AsyncMock(return_value=PublishResult(success=True, platform_post_id="urn:li:share:1"))
        monkeypatch.setattr(adapter, "publish", mock_pub)

        res_ambiguous = await publishing_manager.publish_post(ambiguous_post, setup_test_db)
        assert res_ambiguous.success is False
        assert "ambiguous" in (res_ambiguous.error_message or "").lower()
        assert ambiguous_post.status == "failed"
        mock_pub.assert_not_awaited()

        # Post with explicit social_account_id targets that exact account
        explicit_post = ScheduledPost(
            brand_name="Brand",
            platform="linkedin",
            content="Targeted post to company page",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            social_account_id=acc2.id,
            status="scheduled",
        )
        setup_test_db.add(explicit_post)
        setup_test_db.commit()

        res_explicit = await publishing_manager.publish_post(explicit_post, setup_test_db)
        assert res_explicit.success is True
        mock_pub.assert_awaited_once()
        called_account = mock_pub.await_args.args[1]
        assert called_account.id == acc2.id

    def test_automation_social_account_inherited_by_selector(self, setup_test_db):
        acc = SocialAccount(
            platform="facebook",
            account_name="Selected FB Page",
            account_id="fb_page_99",
            access_token=encrypt_token("tok_fb"),
            account_type="page",
            publishing_supported=True,
            is_active=True,
        )
        other_acc = SocialAccount(
            platform="facebook",
            account_name="Other FB Page",
            account_id="fb_page_100",
            access_token=encrypt_token("tok_fb_2"),
            account_type="page",
            publishing_supported=True,
            is_active=True,
        )
        setup_test_db.add_all([acc, other_acc])
        setup_test_db.commit()

        auto = Automation(
            brand_name="Brand",
            name="FB Auto",
            platform="facebook",
            target_audience="Developers",
            social_account_id=acc.id,
        )
        setup_test_db.add(auto)
        setup_test_db.commit()

        post = ScheduledPost(
            brand_name="Brand",
            platform="facebook",
            automation_id=auto.id,
            content="Automation post inheriting account",
            scheduled_time=datetime.now(timezone.utc),
            status="scheduled",
        )
        setup_test_db.add(post)
        setup_test_db.commit()

        resolution = resolve_publishing_account(post, setup_test_db)
        assert resolution.account is not None
        assert resolution.account.id == acc.id


class TestSchedulerFairnessAndConcurrency:
    @pytest.mark.anyio
    async def test_manual_and_unconnected_posts_do_not_starve_eligible_auto_posts(
        self, setup_test_db, monkeypatch
    ):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        # Connected eligible LinkedIn account; NO Facebook account connected
        li_acc = SocialAccount(
            platform="linkedin",
            account_name="Eligible LinkedIn",
            account_id="urn:li:person:555",
            access_token=encrypt_token("tok_li"),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["w_member_social"],
            is_active=True,
        )
        setup_test_db.add(li_acc)

        base_time = datetime.now(timezone.utc) - timedelta(hours=2)

        # Create 25 older due manual-mode posts on LinkedIn
        for idx in range(25):
            setup_test_db.add(
                ScheduledPost(
                    brand_name="Brand",
                    platform="linkedin",
                    content=f"Manual reminder post #{idx}",
                    scheduled_time=base_time + timedelta(seconds=idx),
                    publish_mode="manual",
                    status="scheduled",
                )
            )

        # Create 25 older due auto-mode posts on unconnected Facebook platform
        for idx in range(25):
            setup_test_db.add(
                ScheduledPost(
                    brand_name="Brand",
                    platform="facebook",
                    content=f"Unconnected FB auto post #{idx}",
                    scheduled_time=base_time + timedelta(minutes=1, seconds=idx),
                    publish_mode="auto",
                    status="scheduled",
                )
            )

        # Create 1 newer eligible auto-mode post on LinkedIn
        eligible_post = ScheduledPost(
            brand_name="Brand",
            platform="linkedin",
            content="Eligible automatic post that must not be starved",
            scheduled_time=datetime.now(timezone.utc) - timedelta(seconds=5),
            publish_mode="auto",
            status="scheduled",
        )
        setup_test_db.add(eligible_post)
        setup_test_db.commit()

        adapter = publishing_manager.get_publisher("linkedin")
        mock_pub = AsyncMock(
            return_value=PublishResult(
                success=True,
                platform_post_id="urn:li:share:fair1",
                platform_post_url="https://www.linkedin.com/feed/update/urn:li:share:fair1",
            )
        )
        monkeypatch.setattr(adapter, "publish", mock_pub)

        # Also verify no real HTTP requests leak
        async def forbid_http(*args, **kwargs):
            raise AssertionError("Real external HTTP call attempted during test")

        monkeypatch.setattr(httpx.AsyncClient, "post", forbid_http)

        processed = await process_due_scheduled_posts(setup_test_db)
        assert processed == 1
        mock_pub.assert_awaited_once()

        setup_test_db.expire_all()
        reloaded = setup_test_db.get(ScheduledPost, eligible_post.id)
        assert reloaded.status == "published"
        assert reloaded.platform_post_id == "urn:li:share:fair1"

    @pytest.mark.anyio
    async def test_atomic_lock_prevents_concurrent_duplicate_publish(self, setup_test_db, monkeypatch):
        monkeypatch.setenv("LINKEDIN_PUBLISHING_MODE", "api")
        acc = SocialAccount(
            platform="linkedin",
            account_name="Lock Account",
            account_id="urn:li:person:888",
            access_token=encrypt_token("tok_lock"),
            account_type="member",
            publishing_supported=True,
            verified_scopes=["w_member_social"],
            is_active=True,
        )
        post = ScheduledPost(
            brand_name="Lock Brand",
            platform="linkedin",
            content="Atomic CAS check",
            scheduled_time=datetime.now(timezone.utc) - timedelta(minutes=1),
            status="scheduled",
        )
        setup_test_db.add_all([acc, post])
        setup_test_db.commit()

        adapter = publishing_manager.get_publisher("linkedin")
        mock_pub = AsyncMock(return_value=PublishResult(success=True, platform_post_id="urn:li:share:once"))
        monkeypatch.setattr(adapter, "publish", mock_pub)

        first = await publishing_manager.publish_post(post, setup_test_db)
        second = await publishing_manager.publish_post(post, setup_test_db)

        assert first.success is True
        assert second.success is True
        assert "already published" in (second.error_message or "").lower()
        assert mock_pub.await_count == 1
