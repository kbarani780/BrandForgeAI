"""
Minimal, temporary local WhatsApp webhook gateway for BrandForge AI.

Listens strictly on 127.0.0.1:8010 and forwards ONLY:
  - GET  /api/v1/approvals/whatsapp/webhook
  - POST /api/v1/approvals/whatsapp/webhook
to http://127.0.0.1:8000/api/v1/approvals/whatsapp/webhook.

All other paths (including /docs, /redoc, /openapi.json, /health, login,
dashboard, and other API routes) and all other HTTP methods are rejected.
"""

from __future__ import annotations

import logging
from typing import Dict, Optional

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response, status
from fastapi.responses import JSONResponse

GATEWAY_HOST = "127.0.0.1"
GATEWAY_PORT = 8010
WEBHOOK_PATH = "/api/v1/approvals/whatsapp/webhook"
DEFAULT_UPSTREAM_URL = "http://127.0.0.1:8000/api/v1/approvals/whatsapp/webhook"
MAX_WEBHOOK_PAYLOAD_BYTES = 256 * 1024  # 256 KB, matching backend limit
UPSTREAM_TIMEOUT_SECONDS = 15.0

logger = logging.getLogger("whatsapp_webhook_gateway")


async def _read_bounded_body(
    request: Request,
    max_bytes: int = MAX_WEBHOOK_PAYLOAD_BYTES,
) -> bytes:
    """Read request body up to max_bytes, raising HTTP 413 without buffering oversized payloads."""
    content_length = request.headers.get("content-length")
    if content_length is not None:
        try:
            if int(content_length) > max_bytes:
                raise HTTPException(
                    status_code=413,
                    detail="Webhook payload exceeds 256 KB limit.",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header.",
            )

    chunks = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail="Webhook payload exceeds 256 KB limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


def _select_forward_headers(request: Request) -> Dict[str, str]:
    """Allowlist only headers required by the WhatsApp webhook endpoint."""
    allowed = ("content-type", "x-hub-signature-256", "x-hub-signature")
    forwarded: Dict[str, str] = {}
    for name in allowed:
        val = request.headers.get(name)
        if val is not None:
            forwarded[name] = val
    return forwarded


def create_webhook_gateway_app(
    *,
    upstream_url: str = DEFAULT_UPSTREAM_URL,
    transport: Optional[httpx.AsyncBaseTransport] = None,
    max_payload_bytes: int = MAX_WEBHOOK_PAYLOAD_BYTES,
    timeout_seconds: float = UPSTREAM_TIMEOUT_SECONDS,
) -> FastAPI:
    """Build the isolated FastAPI webhook gateway with Swagger/OpenAPI disabled."""
    app = FastAPI(
        title="BrandForge AI WhatsApp Webhook Gateway",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.api_route(
        WEBHOOK_PATH,
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    )
    async def forward_whatsapp_webhook(request: Request) -> Response:
        if request.method not in ("GET", "POST"):
            return JSONResponse(
                status_code=status.HTTP_405_METHOD_NOT_ALLOWED,
                content={"detail": "Method not allowed."},
            )

        raw_body = b""
        if request.method == "POST":
            raw_body = await _read_bounded_body(request, max_bytes=max_payload_bytes)

        target_url = upstream_url
        if request.url.query:
            target_url = f"{upstream_url}?{request.url.query}"

        headers = _select_forward_headers(request)

        try:
            async with httpx.AsyncClient(
                timeout=timeout_seconds,
                transport=transport,
                follow_redirects=False,
            ) as client:
                upstream_resp = await client.request(
                    method=request.method,
                    url=target_url,
                    content=raw_body if request.method == "POST" else None,
                    headers=headers,
                )
        except httpx.TimeoutException:
            logger.warning("Upstream webhook request timed out (%s %s).", request.method, WEBHOOK_PATH)
            return JSONResponse(
                status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                content={"detail": "Upstream webhook timeout."},
            )
        except httpx.RequestError:
            logger.warning("Upstream webhook request failed (%s %s).", request.method, WEBHOOK_PATH)
            return JSONResponse(
                status_code=status.HTTP_502_BAD_GATEWAY,
                content={"detail": "Upstream webhook unavailable."},
            )

        logger.info(
            "Forwarded %s %s -> status=%d bytes=%d",
            request.method,
            WEBHOOK_PATH,
            upstream_resp.status_code,
            len(raw_body),
        )

        resp_headers: Dict[str, str] = {}
        content_type = upstream_resp.headers.get("content-type")
        if content_type:
            resp_headers["Content-Type"] = content_type

        return Response(
            content=upstream_resp.content,
            status_code=upstream_resp.status_code,
            headers=resp_headers,
        )

    @app.api_route("/{full_path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"])
    async def reject_all_other_paths(full_path: str) -> JSONResponse:  # noqa: ARG001
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"detail": "Not found."},
        )

    return app


app = create_webhook_gateway_app()


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    # access_log=False prevents uvicorn from logging query strings (such as hub.verify_token).
    uvicorn.run(
        app,
        host=GATEWAY_HOST,
        port=GATEWAY_PORT,
        access_log=False,
        log_level="info",
    )


if __name__ == "__main__":
    main()
