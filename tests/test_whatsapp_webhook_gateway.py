"""Tests for the isolated local WhatsApp webhook gateway (scripts/whatsapp_webhook_gateway.py)."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging

import httpx
import pytest
from fastapi.testclient import TestClient

from scripts.whatsapp_webhook_gateway import (
    DEFAULT_UPSTREAM_URL,
    GATEWAY_HOST,
    GATEWAY_PORT,
    MAX_WEBHOOK_PAYLOAD_BYTES,
    WEBHOOK_PATH,
    create_webhook_gateway_app,
)


def _sign_payload(secret: str, body: bytes) -> str:
    digest = hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def test_gateway_defaults_are_loopback_only() -> None:
    assert GATEWAY_HOST == "127.0.0.1"
    assert GATEWAY_PORT == 8010
    assert DEFAULT_UPSTREAM_URL == "http://127.0.0.1:8000/api/v1/approvals/whatsapp/webhook"
    assert MAX_WEBHOOK_PAYLOAD_BYTES == 256 * 1024


def test_get_webhook_forwards_query_params_and_preserves_challenge() -> None:
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["headers"] = dict(request.headers)
        if request.url.params.get("hub.verify_token") == "expected-verify-token":
            return httpx.Response(
                200,
                content=request.url.params.get("hub.challenge", "").encode("utf-8"),
                headers={"Content-Type": "text/plain; charset=utf-8"},
            )
        return httpx.Response(403, json={"detail": "Webhook verification failed."})

    gw_app = create_webhook_gateway_app(transport=httpx.MockTransport(handler))
    client = TestClient(gw_app)

    resp = client.get(
        WEBHOOK_PATH,
        params={
            "hub.mode": "subscribe",
            "hub.verify_token": "expected-verify-token",
            "hub.challenge": "1234567890",
        },
        headers={"Authorization": "Bearer should-not-forward", "Cookie": "session=secret"},
    )
    assert resp.status_code == 200
    assert resp.text == "1234567890"
    assert captured["method"] == "GET"
    assert captured["url"].startswith(DEFAULT_UPSTREAM_URL)
    assert "hub.mode=subscribe" in captured["url"]
    assert "hub.verify_token=expected-verify-token" in captured["url"]
    assert "hub.challenge=1234567890" in captured["url"]
    assert "authorization" not in captured["headers"]
    assert "cookie" not in captured["headers"]

    bad_resp = client.get(
        WEBHOOK_PATH,
        params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "abc"},
    )
    assert bad_resp.status_code == 403


def test_post_webhook_forwards_exact_bytes_and_preserves_hmac_signature() -> None:
    app_secret = "test_meta_app_secret_12345"
    raw_payload = json.dumps(
        {
            "object": "whatsapp_business_account",
            "entry": [{"id": "waba-1", "changes": []}],
        },
        separators=(",", ":"),
    ).encode("utf-8")
    valid_sig = _sign_payload(app_secret, raw_payload)

    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["method"] = request.method
        captured["url"] = str(request.url)
        captured["body"] = request.content
        captured["headers"] = dict(request.headers)
        sig = request.headers.get("x-hub-signature-256", "")
        expected = _sign_payload(app_secret, request.content)
        if not hmac.compare_digest(sig, expected):
            return httpx.Response(401, json={"detail": "Invalid signature"})
        return httpx.Response(200, json={"status": "ok"})

    gw_app = create_webhook_gateway_app(transport=httpx.MockTransport(handler))
    client = TestClient(gw_app)

    resp = client.post(
        WEBHOOK_PATH,
        content=raw_payload,
        headers={
            "Content-Type": "application/json",
            "X-Hub-Signature-256": valid_sig,
            "Authorization": "Bearer secret-jwt",
            "Cookie": "refresh_token=secret",
        },
    )
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
    assert captured["method"] == "POST"
    assert captured["url"] == DEFAULT_UPSTREAM_URL
    assert captured["body"] == raw_payload
    assert captured["headers"]["x-hub-signature-256"] == valid_sig
    assert captured["headers"]["content-type"] == "application/json"
    assert "authorization" not in captured["headers"]
    assert "cookie" not in captured["headers"]


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/health",
        "/api/v1/health",
        "/api/v1/auth/login",
        "/api/v1/approvals/whatsapp/status",
        "/api/v1/approvals/whatsapp/test-connection",
        "/api/v1/approvals/whatsapp/webhook/extra",
        "/login",
        "/settings",
    ],
)
def test_rejects_every_other_path_without_forwarding(path: str) -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:  # noqa: ARG001
        nonlocal called
        called = True
        return httpx.Response(200)

    gw_app = create_webhook_gateway_app(transport=httpx.MockTransport(handler))
    client = TestClient(gw_app)

    for method in ("GET", "POST"):
        resp = client.request(method, path)
        assert resp.status_code == 404
        assert called is False


@pytest.mark.parametrize("method", ["PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
def test_rejects_disallowed_methods_on_webhook_path(method: str) -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:  # noqa: ARG001
        nonlocal called
        called = True
        return httpx.Response(200)

    gw_app = create_webhook_gateway_app(transport=httpx.MockTransport(handler))
    client = TestClient(gw_app)

    resp = client.request(method, WEBHOOK_PATH)
    assert resp.status_code == 405
    assert called is False


def test_rejects_oversized_payload_without_forwarding() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:  # noqa: ARG001
        nonlocal called
        called = True
        return httpx.Response(200)

    gw_app = create_webhook_gateway_app(
        transport=httpx.MockTransport(handler),
        max_payload_bytes=1024,
    )
    client = TestClient(gw_app)

    oversized = b"x" * 1025
    resp = client.post(WEBHOOK_PATH, content=oversized)
    assert resp.status_code == 413
    assert called is False


def test_upstream_errors_return_safe_gateway_responses() -> None:
    def timeout_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out", request=request)

    def connect_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client_timeout = TestClient(
        create_webhook_gateway_app(transport=httpx.MockTransport(timeout_handler))
    )
    resp_timeout = client_timeout.post(WEBHOOK_PATH, content=b"{}")
    assert resp_timeout.status_code == 504
    assert resp_timeout.json() == {"detail": "Upstream webhook timeout."}

    client_connect = TestClient(
        create_webhook_gateway_app(transport=httpx.MockTransport(connect_handler))
    )
    resp_connect = client_connect.get(WEBHOOK_PATH)
    assert resp_connect.status_code == 502
    assert resp_connect.json() == {"detail": "Upstream webhook unavailable."}


def test_gateway_logs_never_contain_secrets_or_message_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret_verify_token = "SUPER_SECRET_VERIFY_TOKEN_XYZ"
    secret_sig = "sha256=deadbeefcafebabe1234567890"
    sensitive_body = b'{"message":"Private user phone +15551234567 secret body"}'

    def handler(request: httpx.Request) -> httpx.Response:  # noqa: ARG001
        return httpx.Response(200, content=b"ok")

    gw_app = create_webhook_gateway_app(transport=httpx.MockTransport(handler))
    client = TestClient(gw_app)

    with caplog.at_level(logging.INFO, logger="whatsapp_webhook_gateway"):
        client.get(
            WEBHOOK_PATH,
            params={"hub.mode": "subscribe", "hub.verify_token": secret_verify_token, "hub.challenge": "999"},
        )
        client.post(
            WEBHOOK_PATH,
            content=sensitive_body,
            headers={"X-Hub-Signature-256": secret_sig, "Content-Type": "application/json"},
        )

    combined_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert secret_verify_token not in combined_logs
    assert secret_sig not in combined_logs
    assert "+15551234567" not in combined_logs
    assert "Private user phone" not in combined_logs
