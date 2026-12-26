"""
BrandForge AI — Phase 1 Production Hardening & Render Readiness Tests.

Covers:
1. Managed PostgreSQL URL normalization (postgres://, postgresql:// -> postgresql+psycopg://).
2. Fail-fast DATABASE_URL enforcement in production (rejects unset or SQLite).
3. Database readiness endpoint (/health/ready): 200 when connected, 503 without leaking secrets when down.
4. Security headers middleware (including HSTS on HTTPS production requests and Cache-Control: no-store on /api/).
5. Public OpenAPI/Swagger endpoints (/docs, /redoc, /openapi.json) disabled in production.
6. Production OAuth URL hygiene check (rejecting localhost, HTTP, and trycloudflare.com in strict mode).
7. Dedicated background scheduler worker cycle and PostgreSQL advisory lock guard.
"""

import asyncio
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.database.database import (
    create_db_engine,
    normalize_database_url,
    validate_database_config,
)
from app.main import app, create_app, validate_oauth_callback_urls
from app.worker import SCHEDULER_ADVISORY_LOCK_ID, _advisory_sweep_lock, run_worker, run_worker_cycle


class TestDatabaseUrlAndPoolHardening:
    def test_normalize_render_postgres_schemes(self):
        assert (
            normalize_database_url("postgres://user:pass@dpg-123.render.com:5432/brandforge")
            == "postgresql+psycopg://user:pass@dpg-123.render.com:5432/brandforge"
        )
        assert (
            normalize_database_url("postgresql://user:pass@dpg-123.render.com:5432/brandforge")
            == "postgresql+psycopg://user:pass@dpg-123.render.com:5432/brandforge"
        )
        assert (
            normalize_database_url("postgresql+psycopg://user:pass@localhost:5432/brandforge")
            == "postgresql+psycopg://user:pass@localhost:5432/brandforge"
        )
        assert normalize_database_url("sqlite:///./brandforge.db") == "sqlite:///./brandforge.db"

    def test_production_requires_postgresql_database_url(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.delenv("DATABASE_URL", raising=False)

        with pytest.raises(RuntimeError, match="DATABASE_URL must be configured"):
            validate_database_config()

        monkeypatch.setenv("DATABASE_URL", "sqlite:///./brandforge.db")
        with pytest.raises(RuntimeError, match="must point to PostgreSQL"):
            validate_database_config()

        monkeypatch.setenv("DATABASE_URL", "postgres://brandforge:secret@dpg-host:5432/brandforge")
        normalized = validate_database_config()
        assert normalized == "postgresql+psycopg://brandforge:secret@dpg-host:5432/brandforge"

    def test_create_db_engine_applies_postgres_pool_settings(self, monkeypatch):
        monkeypatch.setenv("DB_POOL_SIZE", "8")
        monkeypatch.setenv("DB_MAX_OVERFLOW", "12")
        monkeypatch.setenv("DB_POOL_RECYCLE", "900")
        monkeypatch.setenv("DB_SSL_MODE", "require")
        eng = create_db_engine("postgresql://brandforge:pw@db.example.com:5432/brandforge")
        try:
            assert eng.dialect.name == "postgresql"
            assert eng.pool.size() == 8
        finally:
            eng.dispose()


class TestReadinessSecurityHeadersAndDocs:
    def test_health_ready_returns_200_on_healthy_db_and_503_on_failure(self):
        eng = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)

        def override_ok():
            db = TestingSession()
            try:
                yield db
            finally:
                db.close()

        app.dependency_overrides[get_db] = override_ok
        try:
            client = TestClient(app)
            ok_res = client.get("/health/ready")
            assert ok_res.status_code == 200
            assert ok_res.json() == {"status": "ready", "database": "connected"}

            # Simulate broken database connection with sensitive credential in exception text
            broken_db = MagicMock()
            broken_db.execute.side_effect = RuntimeError(
                "Connection failed to postgres://brandforge:SUPER_SECRET_DB_PASS@db:5432/brandforge"
            )
            app.dependency_overrides[get_db] = lambda: broken_db
            fail_res = client.get("/health/ready")
            assert fail_res.status_code == 503
            assert fail_res.json() == {"status": "not_ready", "database": "unavailable"}
            assert "SUPER_SECRET_DB_PASS" not in fail_res.text
        finally:
            app.dependency_overrides.clear()
            eng.dispose()

    def test_security_headers_and_disabled_docs_in_production(self, monkeypatch):
        prod_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", prod_key)
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://brandforge:pw@db.internal:5432/brandforge")
        monkeypatch.setenv("CORS_ORIGINS", "https://brand-forge-ai-weld.vercel.app")
        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "false")

        prod_app = create_app()
        from app.services.auth import get_current_user
        from tests.conftest import make_test_owner
        prod_app.dependency_overrides[get_current_user] = make_test_owner
        with TestClient(prod_app) as client:
            for doc_path in ("/docs", "/redoc", "/openapi.json"):
                assert client.get(doc_path).status_code == 404

            res = client.get("/api/v1/status", headers={"X-Forwarded-Proto": "https"})
            assert res.status_code == 200
            assert res.headers.get("x-content-type-options") == "nosniff"
            assert res.headers.get("x-frame-options") == "DENY"
            assert res.headers.get("referrer-policy") == "strict-origin-when-cross-origin"
            assert "camera=()" in res.headers.get("permissions-policy", "")
            assert res.headers.get("cache-control") == "no-store"
            assert "default-src 'none'" in res.headers.get("content-security-policy", "")
            assert "max-age=31536000" in res.headers.get("strict-transport-security", "")

    def test_web_service_disables_scheduler_in_production_configuration(self, monkeypatch):
        from app.services.scheduler import scheduler_service

        prod_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", prod_key)
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://brandforge:pw@db.internal:5432/brandforge")
        monkeypatch.setenv("CORS_ORIGINS", "https://brand-forge-ai-weld.vercel.app")
        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "false")

        scheduler_service.stop()
        prod_app = create_app()
        from app.services.auth import get_current_user
        from tests.conftest import make_test_owner
        prod_app.dependency_overrides[get_current_user] = make_test_owner
        with TestClient(prod_app) as client:
            assert client.get("/health").status_code == 200
            assert scheduler_service._running is False

    def test_docs_remain_enabled_in_development(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "development")
        dev_app = create_app(cors_origins=["http://localhost:3000"])
        client = TestClient(dev_app)
        assert client.get("/openapi.json").status_code == 200
        assert client.get("/docs").status_code == 200


class TestProductionOAuthUrlValidation:
    def test_strict_oauth_url_validation_flags_unstable_urls(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("STRICT_PRODUCTION_OAUTH_URLS", "true")
        monkeypatch.setenv("FACEBOOK_REDIRECT_URI", "https://temp-host.trycloudflare.com/api/v1/integrations/facebook/callback")
        monkeypatch.setenv("INSTAGRAM_REDIRECT_URI", "https://brandforge-api.onrender.com/api/v1/integrations/instagram/callback")
        monkeypatch.setenv("FACEBOOK_FRONTEND_REDIRECT_URL", "https://brand-forge-ai-weld.vercel.app/integrations")
        monkeypatch.setenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "https://brand-forge-ai-weld.vercel.app/integrations")

        with pytest.raises(RuntimeError, match="trycloudflare.com"):
            validate_oauth_callback_urls()

    def test_strict_oauth_url_validation_accepts_permanent_https_urls(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("STRICT_PRODUCTION_OAUTH_URLS", "true")
        monkeypatch.setenv("FACEBOOK_REDIRECT_URI", "https://brandforge-api.onrender.com/api/v1/integrations/facebook/callback")
        monkeypatch.setenv("INSTAGRAM_REDIRECT_URI", "https://brandforge-api.onrender.com/api/v1/integrations/instagram/callback")
        monkeypatch.setenv("FACEBOOK_FRONTEND_REDIRECT_URL", "https://brand-forge-ai-weld.vercel.app/integrations")
        monkeypatch.setenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "https://brand-forge-ai-weld.vercel.app/integrations")

        assert validate_oauth_callback_urls() == []


class TestDedicatedWorkerAndEntrypoint:
    def test_worker_cycle_runs_cleanly_on_isolated_db(self):
        eng = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=eng)
        TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=eng)
        try:
            recovered, published, automations = asyncio.run(
                run_worker_cycle(session_factory=TestingSession, run_recovery=True)
            )
            assert (recovered, published, automations) == (0, 0, 0)
        finally:
            Base.metadata.drop_all(bind=eng)
            eng.dispose()

    def test_postgres_advisory_lock_skips_when_already_held(self, monkeypatch):
        import app.worker as worker_mod

        lock_conn = MagicMock()
        lock_conn.execute.return_value.scalar.return_value = False
        raw_conn = MagicMock()
        raw_conn.execution_options.return_value = lock_conn

        fake_engine = MagicMock()
        fake_engine.dialect.name = "postgresql"
        fake_engine.connect.return_value = raw_conn

        fake_db = MagicMock()
        fake_db.bind = fake_engine
        fake_db.get_bind.return_value = fake_engine

        sweep_mock = MagicMock()
        monkeypatch.setattr(worker_mod, "process_due_scheduled_posts", sweep_mock)

        recovered, published, automations = asyncio.run(
            run_worker_cycle(session_factory=lambda: fake_db, run_recovery=True)
        )
        assert (recovered, published, automations) == (0, 0, 0)
        sweep_mock.assert_not_called()
        raw_conn.execution_options.assert_called_once_with(isolation_level="AUTOCOMMIT")
        assert lock_conn.execute.call_count == 1
        assert lock_conn.execute.call_args.args[1] == {"lock_id": SCHEDULER_ADVISORY_LOCK_ID}
        lock_conn.close.assert_called_once()

    def test_advisory_lock_pinned_autocommit_connection_survives_orm_commits(self, monkeypatch):
        import app.worker as worker_mod

        # Simulate PostgreSQL session-level advisory lock state per dedicated connection ID
        held_locks: dict[int, int] = {}
        conn_counter = {"n": 0}

        class FakePGConn:
            def __init__(self) -> None:
                conn_counter["n"] += 1
                self.pid = conn_counter["n"]
                self.autocommit = False
                self.closed = False
                self.invalidated = False

            def execution_options(self, **kwargs):
                if kwargs.get("isolation_level") == "AUTOCOMMIT":
                    self.autocommit = True
                return self

            def execute(self, stmt, params=None):
                sql = str(stmt)
                lock_id = params["lock_id"]
                res = MagicMock()
                if "pg_try_advisory_lock" in sql:
                    owner = held_locks.get(lock_id)
                    if owner is None or owner == self.pid:
                        held_locks[lock_id] = self.pid
                        res.scalar.return_value = True
                    else:
                        res.scalar.return_value = False
                elif "pg_advisory_unlock" in sql:
                    if held_locks.get(lock_id) == self.pid:
                        held_locks.pop(lock_id, None)
                        res.scalar.return_value = True
                    else:
                        res.scalar.return_value = False
                return res

            def invalidate(self):
                self.invalidated = True
                # Dropping socket releases session-level advisory lock
                for lid, owner in list(held_locks.items()):
                    if owner == self.pid:
                        held_locks.pop(lid, None)

            def close(self):
                self.closed = True

        created_conns: list[FakePGConn] = []
        fake_engine = MagicMock()
        fake_engine.dialect.name = "postgresql"

        def make_conn():
            c = FakePGConn()
            created_conns.append(c)
            return c

        fake_engine.connect.side_effect = make_conn

        orm_commits = {"count": 0}
        fake_db = MagicMock()
        fake_db.bind = fake_engine
        fake_db.get_bind.return_value = fake_engine
        fake_db.commit.side_effect = lambda: orm_commits.__setitem__("count", orm_commits["count"] + 1)

        second_worker_acq: list[bool] = []

        async def fake_publish(db, **_kwargs):
            # ORM commits inside sweep must NOT touch or release the dedicated advisory lock
            db.commit()
            db.commit()
            with _advisory_sweep_lock(fake_engine) as second_acq:
                second_worker_acq.append(second_acq)
            return 1

        monkeypatch.setattr(worker_mod, "recover_stuck_publishing_posts", lambda db, timeout_minutes=5: 0)
        monkeypatch.setattr(worker_mod, "process_due_scheduled_posts", fake_publish)
        monkeypatch.setattr(worker_mod, "process_due_automations", lambda db: 0)

        recovered, published, automations = asyncio.run(
            run_worker_cycle(session_factory=lambda: fake_db, run_recovery=False)
        )
        assert (recovered, published, automations) == (0, 1, 0)
        assert orm_commits["count"] == 2
        assert second_worker_acq == [False]
        assert held_locks == {}
        assert created_conns[0].autocommit is True
        assert all(c.closed for c in created_conns)
        assert all(not c.invalidated for c in created_conns)

    def test_advisory_lock_releases_on_worker_exception_and_rolls_back_orm(self, monkeypatch):
        import app.worker as worker_mod

        executed_sql: list[str] = []
        lock_conn = MagicMock()

        def fake_exec(stmt, params=None):
            executed_sql.append(str(stmt))
            res = MagicMock()
            res.scalar.return_value = True
            return res

        lock_conn.execute.side_effect = fake_exec
        raw_conn = MagicMock()
        raw_conn.execution_options.return_value = lock_conn

        fake_engine = MagicMock()
        fake_engine.dialect.name = "postgresql"
        fake_engine.connect.return_value = raw_conn

        fake_db = MagicMock()
        fake_db.bind = fake_engine
        fake_db.get_bind.return_value = fake_engine

        async def boom(_db):
            raise RuntimeError("simulated database query failure")

        monkeypatch.setattr(worker_mod, "process_due_scheduled_posts", boom)

        with pytest.raises(RuntimeError, match="simulated database query failure"):
            asyncio.run(run_worker_cycle(session_factory=lambda: fake_db, run_recovery=False))

        assert len(executed_sql) == 2
        assert "pg_try_advisory_lock" in executed_sql[0]
        assert "pg_advisory_unlock" in executed_sql[1]
        fake_db.rollback.assert_called_once()
        fake_db.close.assert_called_once()
        lock_conn.invalidate.assert_not_called()
        lock_conn.close.assert_called_once()

    def test_advisory_lock_invalidates_connection_when_unlock_fails(self):
        lock_conn = MagicMock()
        call_idx = {"n": 0}

        def fake_exec(_stmt, _params=None):
            call_idx["n"] += 1
            if call_idx["n"] == 1:
                res = MagicMock()
                res.scalar.return_value = True
                return res
            raise ConnectionError("lost postgresql connection")

        lock_conn.execute.side_effect = fake_exec
        raw_conn = MagicMock()
        raw_conn.execution_options.return_value = lock_conn

        fake_engine = MagicMock()
        fake_engine.dialect.name = "postgresql"
        fake_engine.connect.return_value = raw_conn

        with _advisory_sweep_lock(fake_engine) as acquired:
            assert acquired is True

        lock_conn.invalidate.assert_called_once()
        lock_conn.close.assert_called_once()

    def test_worker_exits_when_scheduler_disabled(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "development")
        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "false")
        asyncio.run(run_worker())

    def test_worker_enabled_configuration_executes_sweep_and_stops_cleanly(self, monkeypatch):
        import app.worker as worker_mod

        prod_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", prod_key)
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://brandforge:pw@db.internal:5432/brandforge")
        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "true")
        monkeypatch.setenv("SCHEDULER_INTERVAL_SECONDS", "5")

        stop_event = asyncio.Event()
        cycles: list[bool] = []

        async def fake_cycle(*_args, run_recovery: bool = False, **_kwargs):
            cycles.append(run_recovery)
            stop_event.set()
            return 0, 0, 0

        monkeypatch.setattr(worker_mod, "run_worker_cycle", fake_cycle)
        asyncio.run(run_worker(stop_event=stop_event))
        assert cycles == [True]

    def test_docker_entrypoint_uses_lf_and_safe_proxy_default(self):
        raw = Path("docker-entrypoint.sh").read_bytes()
        assert b"\r\n" not in raw
        assert b"RUN_MIGRATIONS_ON_STARTUP" in raw
        assert b"--proxy-headers" in raw
        assert b'--forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}"' in raw
        assert b'FORWARDED_ALLOW_IPS:-*}' not in raw

    def test_render_blueprint_shared_secrets_and_scoped_proxy_trust(self):
        import yaml

        blueprint = yaml.safe_load(Path("render.yaml").read_text(encoding="utf-8"))
        groups = {g["name"]: g for g in blueprint.get("envVarGroups", [])}
        assert "brandforge-shared-secrets" in groups

        shared_vars = {item["key"]: item for item in groups["brandforge-shared-secrets"]["envVars"]}
        expected_shared = {
            "TOKEN_ENCRYPTION_SECRET",
            "NVIDIA_API_KEY",
            "INSTAGRAM_APP_ID",
            "INSTAGRAM_APP_SECRET",
            "FACEBOOK_APP_ID",
            "FACEBOOK_APP_SECRET",
            "LINKEDIN_CLIENT_SECRET",
        }
        assert set(shared_vars.keys()) == expected_shared
        for key in expected_shared:
            assert shared_vars[key].get("sync") is False

        services = {svc["name"]: svc for svc in blueprint["services"]}
        for svc_name in ("brandforge-api", "brandforge-worker"):
            env_list = services[svc_name]["envVars"]
            assert {"fromGroup": "brandforge-shared-secrets"} in env_list
            svc_keys = {entry["key"] for entry in env_list if "key" in entry}
            assert svc_keys.isdisjoint(expected_shared)
            db_refs = [entry for entry in env_list if entry.get("key") == "DATABASE_URL"]
            assert db_refs == [{"key": "DATABASE_URL", "fromDatabase": {"name": "brandforge-db", "property": "connectionString"}}]

        api_env = {e["key"]: e for e in services["brandforge-api"]["envVars"] if "key" in e}
        worker_env = {e["key"]: e for e in services["brandforge-worker"]["envVars"] if "key" in e}
        assert api_env["FORWARDED_ALLOW_IPS"]["value"] == "*"
        assert "FORWARDED_ALLOW_IPS" not in worker_env
