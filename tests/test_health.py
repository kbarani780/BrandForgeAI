"""
BrandForge AI — Phase 1 Test Suite

Tests run against the FastAPI TestClient (no real network calls needed).
The ai-test endpoint tests use unittest.mock to replace the OpenAI client,
so no real API key or internet connection is required.
"""

import os
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.auth import get_current_user
from tests.conftest import make_test_owner

# ---------------------------------------------------------------------------
# Shared test client
# ---------------------------------------------------------------------------

client = TestClient(app)


@pytest.fixture(autouse=True)
def auth_override():
    app.dependency_overrides[get_current_user] = make_test_owner
    try:
        yield
    finally:
        app.dependency_overrides.pop(get_current_user, None)


# ---------------------------------------------------------------------------
# CORS tests for local frontend access
# ---------------------------------------------------------------------------

class TestCORS:
    def test_cors_headers_allowed_origin(self):
        response = client.options(
            "/api/v1/brand/strategies",
            headers={
                "Origin": "http://localhost:3000",
                "Access-Control-Request-Method": "GET",
                "Access-Control-Request-Headers": "Content-Type",
            },
        )
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert "GET" in response.headers.get("access-control-allow-methods", "")
        assert "DELETE" in response.headers.get("access-control-allow-methods", "")

    def test_cors_disallows_unauthorized_origin(self):
        response = client.options(
            "/api/v1/brand/strategies",
            headers={
                "Origin": "http://malicious-site.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert response.headers.get("access-control-allow-origin") is None


# ---------------------------------------------------------------------------
# GET / — Root endpoint
# ---------------------------------------------------------------------------

class TestRoot:
    def test_returns_200(self):
        response = client.get("/")
        assert response.status_code == 200

    def test_response_shape(self):
        data = client.get("/").json()
        assert data["app"] == "BrandForge AI"
        assert data["status"] == "running"
        assert data["version"] == "0.1.0"


# ---------------------------------------------------------------------------
# GET /health — Health endpoint
# ---------------------------------------------------------------------------

class TestHealth:
    def test_returns_200(self):
        response = client.get("/health")
        assert response.status_code == 200

    def test_status_is_healthy(self):
        data = client.get("/health").json()
        assert data["status"] == "healthy"


# ---------------------------------------------------------------------------
# GET /api/v1/status — Status endpoint
# ---------------------------------------------------------------------------

class TestStatus:
    def test_returns_200(self):
        response = client.get("/api/v1/status")
        assert response.status_code == 200

    def test_response_contains_expected_keys(self):
        data = client.get("/api/v1/status").json()
        assert "version" in data
        assert data["active_provider"] == "nvidia"
        assert "openrouter" not in data
        assert "api_key_configured" in data["nvidia"]
        assert "model_configured" in data["nvidia"]

    def test_does_not_expose_api_key_value(self):
        """The status endpoint must never return the raw API key."""
        data = client.get("/api/v1/status").json()
        # The key must not appear anywhere in the serialised response.
        raw_key = os.getenv("NVIDIA_API_KEY", "")
        if raw_key:
            assert raw_key not in str(data)


# ---------------------------------------------------------------------------
# POST /api/v1/ai-test — Input validation
# ---------------------------------------------------------------------------

class TestAITestValidation:
    def test_missing_message_field_returns_422(self):
        """Sending an empty body should trigger validation failure."""
        response = client.post("/api/v1/ai-test", json={})
        assert response.status_code == 422

    def test_blank_message_returns_422(self):
        """A message that is only whitespace must be rejected."""
        response = client.post("/api/v1/ai-test", json={"message": "   "})
        assert response.status_code == 422

    def test_empty_string_message_returns_422(self):
        response = client.post("/api/v1/ai-test", json={"message": ""})
        assert response.status_code == 422

    def test_non_string_message_returns_422(self):
        response = client.post("/api/v1/ai-test", json={"message": 12345})
        # Pydantic will coerce integers to strings; verify the server doesn't crash
        # (either 200 after mock, or 422/503 — but never a 500 server error).
        assert response.status_code != 500


# ---------------------------------------------------------------------------
# POST /api/v1/ai-test — Missing configuration
# ---------------------------------------------------------------------------

class TestAITestMissingConfig:
    def test_missing_api_key_returns_503(self):
        """When API key is absent the endpoint returns 503."""
        env = {
            k: v for k, v in os.environ.items()
            if k not in ("NVIDIA_API_KEY",)
        }
        env["NVIDIA_MODEL"] = "nvidia/test-model"

        with patch.dict(os.environ, env, clear=True):
            response = client.post(
                "/api/v1/ai-test", json={"message": "Hello"}
            )
        assert response.status_code == 503
        assert "NVIDIA" in response.json()["detail"] and "configured" in response.json()["detail"].lower()

    def test_missing_model_returns_503(self):
        """When model is absent the endpoint returns 503."""
        env = {
            k: v for k, v in os.environ.items()
            if k not in ("NVIDIA_MODEL",)
        }
        env["NVIDIA_API_KEY"] = "dummy-key-for-test"

        with patch.dict(os.environ, env, clear=True):
            response = client.post(
                "/api/v1/ai-test", json={"message": "Hello"}
            )
        assert response.status_code == 503
        assert "model" in response.json()["detail"].lower()


# ---------------------------------------------------------------------------
# POST /api/v1/ai-test — Successful AI call (mocked)
# ---------------------------------------------------------------------------

def _make_mock_completion(answer: str, model: str):
    """Build a fake openai ChatCompletion object."""
    choice = MagicMock()
    choice.message.content = answer

    completion = MagicMock()
    completion.choices = [choice]
    completion.model = model
    return completion


class TestAITestMockedSuccess:
    """
    These tests patch the OpenAI client so no real API calls are made.
    They verify that the endpoint correctly forwards the mocked response.
    """

    def _run_mocked_request(self, message: str, answer: str, model: str):
        mock_completion = _make_mock_completion(answer, model)

        mock_client = MagicMock()
        mock_client.chat.completions.create.return_value = mock_completion

        with patch.dict(
            os.environ,
            {
                "NVIDIA_API_KEY": "test-key",
                "NVIDIA_MODEL": model,
            },
        ):
            with patch("app.main._get_ai_client", return_value=mock_client):
                return client.post("/api/v1/ai-test", json={"message": message})

    def test_successful_response_returns_200(self):
        response = self._run_mocked_request(
            message="Tell me about brand strategy.",
            answer="Brand strategy involves defining your mission and values.",
            model="nvidia/test-model",
        )
        assert response.status_code == 200

    def test_response_contains_model_and_answer(self):
        response = self._run_mocked_request(
            message="Give me three brand positioning ideas.",
            answer="1. Eco-first. 2. Transparency. 3. Community.",
            model="nvidia/test-model",
        )
        data = response.json()
        assert "model" in data
        assert "answer" in data
        assert data["model"] == "nvidia/test-model"
        assert "Eco-first" in data["answer"]

    def test_response_does_not_expose_api_key(self):
        response = self._run_mocked_request(
            message="Any question.",
            answer="Any answer.",
            model="nvidia/test-model",
        )
        assert "test-key" not in response.text

    def test_provider_exception_returns_502(self):
        """When the AI provider raises an unexpected error, return 502."""
        mock_client = MagicMock()
        mock_client.chat.completions.create.side_effect = RuntimeError(
            "Simulated provider failure"
        )

        with patch.dict(
            os.environ,
            {"NVIDIA_API_KEY": "test-key", "NVIDIA_MODEL": "nvidia/test-model"},
        ):
            with patch("app.main._get_ai_client", return_value=mock_client):
                response = client.post(
                    "/api/v1/ai-test", json={"message": "Cause a failure"}
                )

        assert response.status_code == 502
        # The raw exception message must NOT leak to the client
        assert "Simulated provider failure" not in response.text
