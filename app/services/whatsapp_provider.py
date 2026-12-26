"""
BrandForge AI — WhatsApp Notification Provider Adapter.

Implements:
- MockWhatsAppProvider: Local simulation with in-memory outbox (zero network calls).
- MetaWhatsAppProvider: Official Meta WhatsApp Cloud API (Graph API) integration with
  connection pooling, E.164 normalization, bounded retries, and zero credential logging.
- verify_meta_webhook_signature: Constant-time HMAC-SHA256 verification for X-Hub-Signature-256.
- verify_meta_webhook_challenge: Constant-time verify-token check for GET webhook setup.
"""

import hashlib
import hmac
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, List, Optional

import httpx

from app.services.approval_tokens import mask_phone_e164, validate_e164_phone
from app.services.log_security import sanitize_exception_message

logger = logging.getLogger(__name__)

DEFAULT_WHATSAPP_GRAPH_VERSION = "v21.0"
DEFAULT_WHATSAPP_TIMEOUT_SECONDS = 15.0
DEFAULT_WHATSAPP_MAX_RETRIES = 2

_SHARED_META_CLIENT_LOCK = threading.Lock()
_SHARED_META_CLIENTS: Dict[float, httpx.Client] = {}


@dataclass
class WhatsAppDeliveryResult:
    success: bool
    provider: str
    message_id: Optional[str] = None
    error: Optional[str] = None
    error_code: Optional[str] = None
    retries_used: int = 0


def _mask_identifier(value: str) -> Optional[str]:
    cleaned = (value or "").strip()
    if not cleaned:
        return None
    if len(cleaned) <= 4:
        return "*" * len(cleaned)
    return ("*" * (len(cleaned) - 4)) + cleaned[-4:]


def _parse_bounded_int(env_name: str, default: int, *, minimum: int = 0, maximum: int = 5) -> int:
    raw = (os.getenv(env_name, "") or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, min(maximum, int(raw)))
    except ValueError:
        return default


def _parse_bounded_float(env_name: str, default: float, *, minimum: float = 2.0, maximum: float = 60.0) -> float:
    raw = (os.getenv(env_name, "") or "").strip()
    if not raw:
        return default
    try:
        return max(minimum, min(maximum, float(raw)))
    except ValueError:
        return default


def _get_app_secret() -> str:
    return (
        os.getenv("WHATSAPP_APP_SECRET", "").strip()
        or os.getenv("WHATSAPP_META_APP_SECRET", "").strip()
    )


def get_whatsapp_config() -> Dict[str, Any]:
    """Returns non-secret WhatsApp provider configuration state."""
    provider = (os.getenv("WHATSAPP_PROVIDER", "mock") or "mock").strip().lower()
    enabled = (os.getenv("WHATSAPP_ENABLED", "false") or "false").strip().lower() in (
        "true",
        "1",
        "yes",
        "on",
    )
    webhook_receive_only = (
        os.getenv("WHATSAPP_WEBHOOK_RECEIVE_ONLY", "false") or "false"
    ).strip().lower() in (
        "true",
        "1",
        "yes",
        "on",
    )
    graph_version = (
        os.getenv("WHATSAPP_GRAPH_API_VERSION", DEFAULT_WHATSAPP_GRAPH_VERSION)
        or DEFAULT_WHATSAPP_GRAPH_VERSION
    ).strip()
    access_token_configured = bool((os.getenv("WHATSAPP_ACCESS_TOKEN", "") or "").strip())
    phone_number_id = (os.getenv("WHATSAPP_PHONE_NUMBER_ID", "") or "").strip()
    waba_id = (os.getenv("WHATSAPP_BUSINESS_ACCOUNT_ID", "") or "").strip()
    meta_secret_configured = bool(_get_app_secret())
    webhook_verify_token_configured = bool(
        (os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "") or "").strip()
    )

    return {
        "provider": provider,
        "enabled": enabled,
        "webhook_receive_only": webhook_receive_only,
        "mock_mode": provider == "mock" or not enabled,
        "graph_api_version": graph_version,
        "access_token_configured": access_token_configured,
        "phone_number_id_configured": bool(phone_number_id),
        "phone_number_id_masked": _mask_identifier(phone_number_id),
        "business_account_id_configured": bool(waba_id),
        "business_account_id_masked": _mask_identifier(waba_id),
        "meta_webhook_secret_configured": meta_secret_configured,
        "webhook_verify_token_configured": webhook_verify_token_configured,
        "ready_for_live_send": bool(
            provider == "meta"
            and enabled
            and access_token_configured
            and phone_number_id
            and meta_secret_configured
        ),
    }


def verify_meta_webhook_signature(
    payload_bytes: bytes,
    signature_header: Optional[str],
    app_secret: Optional[str] = None,
) -> bool:
    """
    Verifies Meta's X-Hub-Signature-256 header ('sha256=<hex>') using constant-time HMAC.
    Returns False if secret is missing, header is malformed, or signature does not match.
    """
    secret = (app_secret if app_secret is not None else _get_app_secret()).strip()
    if not secret or not signature_header:
        return False
    sig = signature_header.strip()
    if not sig.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        payload_bytes,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(sig, expected)


def verify_meta_webhook_challenge(
    *,
    mode: Optional[str],
    verify_token: Optional[str],
    expected_token: Optional[str] = None,
) -> bool:
    """Constant-time verification of Meta's GET webhook verification challenge."""
    expected = (
        expected_token
        if expected_token is not None
        else os.getenv("WHATSAPP_WEBHOOK_VERIFY_TOKEN", "")
    ).strip()
    if not expected or (mode or "").strip() != "subscribe" or not verify_token:
        return False
    return hmac.compare_digest(verify_token.strip(), expected)


def _get_shared_meta_client(timeout_seconds: float) -> httpx.Client:
    with _SHARED_META_CLIENT_LOCK:
        client = _SHARED_META_CLIENTS.get(timeout_seconds)
        if client is not None and not client.is_closed:
            return client
        client = httpx.Client(
            timeout=httpx.Timeout(timeout_seconds, connect=5.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
        )
        _SHARED_META_CLIENTS[timeout_seconds] = client
        return client


def _parse_retry_after_seconds(
    header_val: Optional[str],
    *,
    max_wait: float = 10.0,
) -> Optional[float]:
    """Parses HTTP Retry-After header (integer seconds or HTTP-date) clamped to [0, max_wait]."""
    raw = (header_val or "").strip()
    if not raw:
        return None
    try:
        secs = float(raw)
        if secs < 0:
            return 0.0
        return min(secs, max_wait)
    except ValueError:
        pass
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = (dt.astimezone(timezone.utc) - datetime.now(timezone.utc)).total_seconds()
        return max(0.0, min(delta, max_wait))
    except Exception:
        return None


def _classify_meta_api_error(
    status_code: Optional[int],
    body_json: Optional[Dict[str, Any]],
    raw_text: str,
) -> tuple[str, str, bool]:
    err_obj = body_json.get("error") if isinstance(body_json, dict) else None
    code = err_obj.get("code") if isinstance(err_obj, dict) else None
    msg = (err_obj.get("message") if isinstance(err_obj, dict) else "") or raw_text or ""
    low = msg.lower()

    if status_code == 401 or code == 190 or "access token" in low or "oauth" in low:
        return (
            "invalid_access_token",
            "Meta WhatsApp authentication failed. Verify WHATSAPP_ACCESS_TOKEN.",
            False,
        )
    if status_code == 403 or code in (10, 200) or "permission" in low:
        return (
            "permission_denied",
            "Meta WhatsApp token lacks required permissions (whatsapp_business_messaging).",
            False,
        )
    if status_code == 429 or code in (4, 17, 80007, 130429, 131056) or "rate limit" in low:
        return (
            "rate_limited",
            "Meta WhatsApp Cloud API rate limit reached. Retry shortly.",
            True,
        )
    if code in (131026, 131047, 132000, 132001) or (status_code == 400 and ("recipient" in low or "template" in low or "parameter" in low)):
        return (
            "invalid_request",
            f"Meta WhatsApp rejected the message payload (code={code or 400}).",
            False,
        )
    if status_code is not None and status_code >= 500:
        return (
            "upstream_error",
            f"Meta WhatsApp Cloud API returned HTTP {status_code}.",
            True,
        )
    return (
        "delivery_failed",
        f"Meta WhatsApp delivery failed (HTTP {status_code or 'unknown'}).",
        False,
    )


class MockWhatsAppProvider:
    """Local mock WhatsApp provider that records masked messages in memory without network calls."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._outbox: List[Dict[str, Any]] = []

    def send_approval_message(
        self,
        *,
        recipient_phone_e164: str,
        recipient_name: str,
        brand_name: str,
        request_id: str,
        message_preview: str,
        simulate_failure: bool = False,
        approval_token: Optional[str] = None,
    ) -> WhatsAppDeliveryResult:
        masked_phone = mask_phone_e164(recipient_phone_e164)
        now_iso = datetime.now(timezone.utc).isoformat()

        if simulate_failure:
            entry = {
                "id": str(uuid.uuid4()),
                "request_id": request_id,
                "brand_name": brand_name,
                "recipient_name": recipient_name,
                "recipient_masked": masked_phone,
                "message_preview": message_preview,
                "status": "failed",
                "error": "Simulated mock WhatsApp delivery failure.",
                "sent_at": now_iso,
            }
            with self._lock:
                self._outbox.append(entry)
            return WhatsAppDeliveryResult(
                success=False,
                provider="mock",
                message_id=None,
                error=entry["error"],
                error_code="simulated_failure",
            )

        msg_id = f"wamid.mock.{uuid.uuid4().hex[:16]}"
        entry = {
            "id": msg_id,
            "request_id": request_id,
            "brand_name": brand_name,
            "recipient_name": recipient_name,
            "recipient_masked": masked_phone,
            "message_preview": message_preview,
            "status": "sent",
            "error": None,
            "sent_at": now_iso,
        }
        with self._lock:
            self._outbox.append(entry)
        return WhatsAppDeliveryResult(
            success=True,
            provider="mock",
            message_id=msg_id,
            error=None,
        )

    def get_outbox(self, limit: int = 50) -> List[Dict[str, Any]]:
        with self._lock:
            return list(reversed(self._outbox[-limit:]))

    def clear_outbox(self) -> None:
        with self._lock:
            self._outbox.clear()


class MetaWhatsAppProvider:
    """
    Official Meta WhatsApp Cloud API provider using Graph API.
    Fails closed when WHATSAPP_PROVIDER != 'meta', WHATSAPP_ENABLED != true,
    or required Cloud API credentials are missing.
    """

    def send_approval_message(
        self,
        *,
        recipient_phone_e164: str,
        recipient_name: str = "Approver",
        brand_name: str = "BrandForge AI",
        request_id: str = "",
        message_preview: str = "",
        simulate_failure: bool = False,
        approval_token: Optional[str] = None,
        template_name: Optional[str] = None,
        language_code: str = "en",
        template_parameters: Optional[List[str]] = None,
        outside_customer_service_window: bool = False,
        client: Optional[httpx.Client] = None,
    ) -> WhatsAppDeliveryResult:
        cfg = get_whatsapp_config()
        if cfg["provider"] != "meta" or not cfg["enabled"]:
            return WhatsAppDeliveryResult(
                success=False,
                provider="meta",
                message_id=None,
                error="MetaWhatsAppProvider is disabled. Set WHATSAPP_PROVIDER=meta and WHATSAPP_ENABLED=true after Cloud API setup.",
                error_code="provider_disabled",
            )

        access_token = (os.getenv("WHATSAPP_ACCESS_TOKEN", "") or "").strip()
        phone_number_id = (os.getenv("WHATSAPP_PHONE_NUMBER_ID", "") or "").strip()
        if not access_token or not phone_number_id:
            return WhatsAppDeliveryResult(
                success=False,
                provider="meta",
                message_id=None,
                error="Missing WHATSAPP_ACCESS_TOKEN or WHATSAPP_PHONE_NUMBER_ID.",
                error_code="missing_credentials",
            )

        if simulate_failure:
            return WhatsAppDeliveryResult(
                success=False,
                provider="meta",
                message_id=None,
                error="Simulated Meta WhatsApp delivery failure.",
                error_code="simulated_failure",
            )

        try:
            normalized_e164 = validate_e164_phone(recipient_phone_e164)
        except ValueError as exc:
            return WhatsAppDeliveryResult(
                success=False,
                provider="meta",
                message_id=None,
                error=str(exc),
                error_code="invalid_recipient",
            )

        wa_to = normalized_e164.lstrip("+")
        graph_version = cfg["graph_api_version"]
        endpoint = f"https://graph.facebook.com/{graph_version}/{phone_number_id}/messages"
        timeout_seconds = _parse_bounded_float("WHATSAPP_TIMEOUT_SECONDS", DEFAULT_WHATSAPP_TIMEOUT_SECONDS)
        max_retries = _parse_bounded_int("WHATSAPP_MAX_RETRIES", DEFAULT_WHATSAPP_MAX_RETRIES, minimum=0, maximum=3)

        effective_template = (
            (template_name or os.getenv("WHATSAPP_APPROVAL_TEMPLATE_NAME", "")).strip() or None
        )
        if outside_customer_service_window and not effective_template:
            return WhatsAppDeliveryResult(
                success=False,
                provider="meta",
                message_id=None,
                error=(
                    "Business-initiated messages outside the 24-hour customer-service window "
                    "require an approved WhatsApp template."
                ),
                error_code="template_required_outside_window",
            )

        if effective_template:
            payload: Dict[str, Any] = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": wa_to,
                "type": "template",
                "template": {
                    "name": effective_template,
                    "language": {"code": language_code},
                    "components": [
                        {
                            "type": "body",
                            "parameters": [
                                {"type": "text", "text": str(p)[:1024]}
                                for p in (template_parameters or [brand_name, message_preview[:500]])
                            ],
                        }
                    ],
                },
            }
        elif approval_token:
            body_text = (message_preview or f"{brand_name}: Post approval required.").strip()[:1024]
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": wa_to,
                "type": "interactive",
                "interactive": {
                    "type": "button",
                    "body": {"text": body_text},
                    "action": {
                        "buttons": [
                            {
                                "type": "reply",
                                "reply": {"id": f"approve:{approval_token}"[:256], "title": "Approve"},
                            },
                            {
                                "type": "reply",
                                "reply": {"id": f"reject:{approval_token}"[:256], "title": "Reject"},
                            },
                            {
                                "type": "reply",
                                "reply": {"id": f"request_changes:{approval_token}"[:256], "title": "Request Changes"},
                            },
                        ]
                    },
                },
            }
        else:
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": wa_to,
                "type": "text",
                "text": {
                    "preview_url": False,
                    "body": (message_preview or f"BrandForge AI approval required for {brand_name}.").strip()[:4096],
                },
            }

        http = client if client is not None else _get_shared_meta_client(timeout_seconds)
        retries_used = 0
        last_error_code = "delivery_failed"
        last_error_msg = "Meta WhatsApp delivery failed."

        for attempt in range(max_retries + 1):
            retry_delay: Optional[float] = None
            try:
                resp = http.post(
                    endpoint,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=timeout_seconds,
                )
                body_json: Optional[Dict[str, Any]] = None
                try:
                    parsed = resp.json()
                    if isinstance(parsed, dict):
                        body_json = parsed
                except Exception:
                    body_json = None

                if resp.status_code in (200, 201) and body_json:
                    messages = body_json.get("messages") or []
                    msg_id = messages[0].get("id") if messages and isinstance(messages[0], dict) else None
                    if msg_id:
                        logger.info(
                            "Meta WhatsApp message sent: request_id=%s recipient=%s message_id=%s retries=%d",
                            request_id,
                            mask_phone_e164(normalized_e164),
                            msg_id,
                            retries_used,
                        )
                        return WhatsAppDeliveryResult(
                            success=True,
                            provider="meta",
                            message_id=str(msg_id),
                            retries_used=retries_used,
                        )
                    return WhatsAppDeliveryResult(
                        success=False,
                        provider="meta",
                        error="Meta WhatsApp response missing messages[0].id.",
                        error_code="invalid_response",
                        retries_used=retries_used,
                    )

                last_error_code, last_error_msg, retryable = _classify_meta_api_error(
                    resp.status_code,
                    body_json,
                    resp.text,
                )
                if resp.status_code == 429 and retryable:
                    retry_delay = _parse_retry_after_seconds(resp.headers.get("Retry-After"))
                logger.warning(
                    "Meta WhatsApp API error status=%s code=%s attempt=%d request_id=%s",
                    resp.status_code,
                    last_error_code,
                    attempt + 1,
                    request_id,
                )
            except (httpx.ConnectTimeout, httpx.ConnectError) as exc:
                # Safe to retry: connection was not established so Meta did not receive the POST.
                last_error_code = "connect_error"
                last_error_msg = "Failed to connect to Meta WhatsApp Cloud API."
                retryable = True
                logger.warning(
                    "Meta WhatsApp connect failure on attempt %d: %s",
                    attempt + 1,
                    sanitize_exception_message(exc),
                )
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                # Ambiguous delivery: non-idempotent POST may have reached Meta; do NOT retry to prevent duplicates.
                last_error_code = "ambiguous_timeout"
                last_error_msg = (
                    "Meta WhatsApp request timed out after transmission; automatic retry "
                    "suppressed to prevent duplicate message delivery."
                )
                retryable = False
                logger.warning(
                    "Meta WhatsApp ambiguous timeout on attempt %d: %s",
                    attempt + 1,
                    sanitize_exception_message(exc),
                )
            except Exception as exc:
                last_error_code = "delivery_failed"
                last_error_msg = "Unexpected error communicating with Meta WhatsApp Cloud API."
                retryable = False
                logger.warning(
                    "Meta WhatsApp unexpected error: %s",
                    sanitize_exception_message(exc),
                )

            if not retryable or attempt >= max_retries:
                break
            retries_used += 1
            backoff = min(2.0, 0.25 * (2 ** (retries_used - 1)))
            time.sleep(retry_delay if retry_delay is not None else backoff)

        return WhatsAppDeliveryResult(
            success=False,
            provider="meta",
            message_id=None,
            error=last_error_msg,
            error_code=last_error_code,
            retries_used=retries_used,
        )

    def test_connection(self, client: Optional[httpx.Client] = None) -> Dict[str, Any]:
        """Verifies Graph API connectivity for the configured Phone Number ID without sending messages."""
        cfg = get_whatsapp_config()
        if cfg["mock_mode"]:
            return {
                "ok": True,
                "mock_mode": True,
                "provider": cfg["provider"],
                "message": "WhatsApp Approval Center is in local MOCK MODE (no Meta API call made).",
            }
        access_token = (os.getenv("WHATSAPP_ACCESS_TOKEN", "") or "").strip()
        phone_number_id = (os.getenv("WHATSAPP_PHONE_NUMBER_ID", "") or "").strip()
        if not access_token or not phone_number_id:
            return {
                "ok": False,
                "mock_mode": False,
                "provider": "meta",
                "message": "Missing WHATSAPP_ACCESS_TOKEN or WHATSAPP_PHONE_NUMBER_ID.",
            }
        endpoint = (
            f"https://graph.facebook.com/{cfg['graph_api_version']}/{phone_number_id}"
            "?fields=id,display_phone_number,verified_name"
        )
        timeout_seconds = _parse_bounded_float("WHATSAPP_TIMEOUT_SECONDS", DEFAULT_WHATSAPP_TIMEOUT_SECONDS)
        http = client if client is not None else _get_shared_meta_client(timeout_seconds)
        try:
            resp = http.get(
                endpoint,
                headers={"Authorization": f"Bearer {access_token}"},
                timeout=timeout_seconds,
            )
            if resp.status_code == 200:
                data = resp.json() if resp.content else {}
                return {
                    "ok": True,
                    "mock_mode": False,
                    "provider": "meta",
                    "verified_name": data.get("verified_name"),
                    "display_phone_masked": mask_phone_e164(data.get("display_phone_number") or ""),
                    "message": "Connected to Meta WhatsApp Cloud API.",
                }
            _, err_msg, _ = _classify_meta_api_error(resp.status_code, None, resp.text)
            return {
                "ok": False,
                "mock_mode": False,
                "provider": "meta",
                "message": err_msg,
            }
        except Exception as exc:
            return {
                "ok": False,
                "mock_mode": False,
                "provider": "meta",
                "message": f"Connection failed: {sanitize_exception_message(exc)}",
            }


mock_whatsapp_provider = MockWhatsAppProvider()
meta_whatsapp_provider = MetaWhatsAppProvider()


def get_active_whatsapp_provider():
    """Returns MetaWhatsAppProvider when WHATSAPP_PROVIDER=meta and WHATSAPP_ENABLED=true; else MockWhatsAppProvider."""
    cfg = get_whatsapp_config()
    if cfg["provider"] == "meta" and cfg["enabled"]:
        return meta_whatsapp_provider
    return mock_whatsapp_provider


def validate_whatsapp_config() -> None:
    """
    Validates WhatsApp approval configuration during application startup.
    Fails fast if provider or token TTL configuration is invalid, or if Meta mode
    is enabled without a webhook app secret.
    """
    from app.services.approval_tokens import get_approval_token_ttl_minutes

    cfg = get_whatsapp_config()
    if cfg["provider"] not in ("mock", "meta"):
        raise RuntimeError(
            f"Unsupported WHATSAPP_PROVIDER '{cfg['provider']}'. Expected 'mock' or 'meta'."
        )
    if cfg["provider"] == "meta" and cfg["enabled"]:
        missing: List[str] = []
        if not cfg["meta_webhook_secret_configured"]:
            missing.append("WHATSAPP_APP_SECRET (or WHATSAPP_META_APP_SECRET)")
        if not cfg["access_token_configured"]:
            missing.append("WHATSAPP_ACCESS_TOKEN")
        if not cfg["phone_number_id_configured"]:
            missing.append("WHATSAPP_PHONE_NUMBER_ID")
        if not cfg["webhook_verify_token_configured"]:
            missing.append("WHATSAPP_WEBHOOK_VERIFY_TOKEN")
        if missing:
            raise RuntimeError(
                "Missing required Meta WhatsApp Cloud API configuration when WHATSAPP_PROVIDER=meta "
                f"and WHATSAPP_ENABLED=true: {', '.join(missing)}."
            )
    get_approval_token_ttl_minutes()
