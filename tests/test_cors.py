"""
BrandForge AI — Configurable CORS Unit and Integration Tests.

Validates:
1. Parsing of multiple comma-separated origins.
2. Trimming of whitespace around origin entries.
3. Filtering of empty entries (e.g. trailing commas, double commas).
4. Safe localhost development defaults when CORS_ORIGINS is not set.
5. Production configuration enforcement (fails fast when unset or empty in production).
6. Prohibition of wildcard origin '*' with credentials enabled.
7. Actual HTTP preflight (OPTIONS) and simple request (GET) CORS response headers for allowed origins.
8. Actual rejection of disallowed origins (omission of Access-Control-Allow-Origin header).
9. Verification of allowed methods, headers, and exposed headers.
"""

import os
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.main import (
    DEFAULT_DEV_CORS_ORIGINS,
    app,
    create_app,
    get_cors_origins,
    parse_cors_origins,
    validate_cors_config,
)


class TestCORSConfiguration:
    """Tests for parsing, resolution, and validation of CORS_ORIGINS."""

    def test_parse_cors_origins_multiple_comma_separated(self):
        raw = "http://localhost:3000,http://127.0.0.1:3000,https://app.brandforge.ai"
        parsed = parse_cors_origins(raw)
        assert parsed == [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "https://app.brandforge.ai",
        ]

    def test_parse_cors_origins_whitespace_trimming(self):
        raw = "   http://localhost:3000  ,   https://app.brandforge.ai   "
        parsed = parse_cors_origins(raw)
        assert parsed == [
            "http://localhost:3000",
            "https://app.brandforge.ai",
        ]

    def test_parse_cors_origins_empty_values(self):
        assert parse_cors_origins("") == []
        assert parse_cors_origins("   ") == []
        assert parse_cors_origins(None) == []
        # Trailing, leading, and consecutive commas
        assert parse_cors_origins(",,https://a.com, ,https://b.com,,") == [
            "https://a.com",
            "https://b.com",
        ]

    def test_development_defaults_when_unset(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "development")
        monkeypatch.delenv("CORS_ORIGINS", raising=False)

        origins = get_cors_origins()
        assert origins == DEFAULT_DEV_CORS_ORIGINS
        assert "http://localhost:3000" in origins
        assert "http://127.0.0.1:3000" in origins

    def test_production_missing_cors_origins_raises_runtime_error(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.delenv("CORS_ORIGINS", raising=False)

        with pytest.raises(RuntimeError) as exc_info:
            get_cors_origins()
        assert "CORS_ORIGINS must be configured when ENVIRONMENT=production" in str(exc_info.value)

        with pytest.raises(RuntimeError) as exc_info:
            validate_cors_config()
        assert "CORS_ORIGINS must be configured when ENVIRONMENT=production" in str(exc_info.value)

    def test_production_empty_cors_origins_raises_runtime_error(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("CORS_ORIGINS", "   ,   , ")

        with pytest.raises(RuntimeError) as exc_info:
            get_cors_origins()
        assert "CORS_ORIGINS must be configured with at least one valid origin" in str(exc_info.value)

    def test_production_valid_cors_origins_succeeds(self, monkeypatch):
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv(
            "CORS_ORIGINS",
            "https://app.brandforge.ai, https://portal.brandforge.ai",
        )

        origins = get_cors_origins()
        assert origins == [
            "https://app.brandforge.ai",
            "https://portal.brandforge.ai",
        ]

    def test_wildcard_origin_with_credentials_prohibited(self, monkeypatch):
        monkeypatch.setenv("CORS_ORIGINS", "https://app.brandforge.ai, *")

        with pytest.raises(RuntimeError) as exc_info:
            get_cors_origins()
        assert "Wildcard origin '*' cannot be used in CORS_ORIGINS" in str(exc_info.value)


class TestCORSHeadersExecution:
    """Verifies actual HTTP response headers for preflight and standard cross-origin requests."""

    def test_default_development_allowed_origins_preflight(self):
        client = TestClient(app)

        # Test localhost:3000
        res1 = client.options(
            "/health",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Content-Type",
            },
        )
        assert res1.status_code == 200
        assert res1.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert res1.headers.get("access-control-allow-credentials") == "true"
        assert "GET" in res1.headers.get("access-control-allow-methods", "")
        assert "OPTIONS" in res1.headers.get("access-control-allow-methods", "")
        assert "Content-Type" in res1.headers.get("access-control-allow-headers", "")

        # Test 127.0.0.1:3000
        res2 = client.options(
            "/health",
            headers={
                "Origin": "http://127.0.0.1:3000",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert res2.status_code == 200
        assert res2.headers.get("access-control-allow-origin") == "http://127.0.0.1:3000"

    def test_default_development_disallowed_origin(self):
        client = TestClient(app)

        res = client.options(
            "/health",
            headers={
                "Origin": "https://malicious-external-site.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        # For disallowed origin, Starlette CORSMiddleware omits access-control-allow-origin
        assert res.headers.get("access-control-allow-origin") is None

    def test_custom_comma_separated_origins_in_app(self, monkeypatch):
        monkeypatch.setenv(
            "CORS_ORIGINS",
            "  https://client.brandforge.ai  ,  https://admin.brandforge.ai  ",
        )
        test_app = create_app()
        client = TestClient(test_app)

        # Allowed origin 1
        res1 = client.get("/health", headers={"Origin": "https://client.brandforge.ai"})
        assert res1.status_code == 200
        assert res1.headers.get("access-control-allow-origin") == "https://client.brandforge.ai"
        assert res1.headers.get("access-control-allow-credentials") == "true"

        # Allowed origin 2
        res2 = client.get("/health", headers={"Origin": "https://admin.brandforge.ai"})
        assert res2.status_code == 200
        assert res2.headers.get("access-control-allow-origin") == "https://admin.brandforge.ai"

        # Disallowed origin (localhost is no longer allowed when custom CORS_ORIGINS is set)
        res3 = client.get("/health", headers={"Origin": "http://localhost:3000"})
        assert res3.headers.get("access-control-allow-origin") is None

        # Disallowed random domain
        res4 = client.get("/health", headers={"Origin": "https://random-attacker.org"})
        assert res4.headers.get("access-control-allow-origin") is None

    def test_production_cors_execution(self, monkeypatch):
        prod_key = Fernet.generate_key().decode("utf-8")
        monkeypatch.setenv("ENVIRONMENT", "production")
        monkeypatch.setenv("TOKEN_ENCRYPTION_SECRET", prod_key)
        monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://brandforge:testpass@db.internal:5432/brandforge")
        monkeypatch.setenv("CORS_ORIGINS", "https://production.brandforge.ai")
        monkeypatch.setenv("ENABLE_BACKGROUND_SCHEDULER", "false")

        prod_app = create_app()
        with TestClient(prod_app) as client:
            # Preflight from configured production origin
            res = client.options(
                "/api/v1/brand/strategies",
                headers={
                    "Origin": "https://production.brandforge.ai",
                    "Access-Control-Request-Method": "POST",
                    "Access-Control-Request-Headers": "Authorization, Content-Type",
                },
            )
            assert res.status_code == 200
            assert res.headers.get("access-control-allow-origin") == "https://production.brandforge.ai"
            assert res.headers.get("access-control-allow-credentials") == "true"

            # Actual request returns expose-headers
            res_get = client.get(
                "/health",
                headers={"Origin": "https://production.brandforge.ai"},
            )
            assert res_get.status_code == 200
            assert res_get.headers.get("access-control-allow-origin") == "https://production.brandforge.ai"
            assert "Content-Disposition" in res_get.headers.get("access-control-expose-headers", "")

            # Request from unconfigured origin
            res_bad = client.get(
                "/health",
                headers={"Origin": "https://other-domain.com"},
            )
            assert res_bad.headers.get("access-control-allow-origin") is None
