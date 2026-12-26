"""
BrandForge AI — Secret-Safe Logging & Exception Sanitization.

Prevents OAuth access tokens, app secrets, authorization codes, CSRF states,
cookies, and Bearer credentials from ever appearing in application or HTTP logs.
"""

import logging
import re
from typing import Any

_SENSITIVE_KV_PATTERN = re.compile(
    r"(?i)\b(access_token|client_secret|refresh_token|input_token|fb_exchange_token|openai_api_key|cloudflare_api_token|cloudflare_account_id|whatsapp_access_token|whatsapp_app_secret|whatsapp_meta_app_secret|whatsapp_webhook_verify_token|x-auth-key|api_key|code|state|browser_nonce|session_id)=([^&\s\"']+)"
)
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9_\-\.\|=]+")
_COOKIE_PATTERN = re.compile(r"(?i)\b(brandforge_oauth_binding)=([^;\s\"']+)")
_RAW_TOKEN_PATTERN = re.compile(
    r"\b(?:EAA|IGQVJ|IGAA|gAAAA)[A-Za-z0-9_\-=]{12,}|\bsk-(?:proj-|svcacct-|admin-)?[A-Za-z0-9_\-]{16,}\b|\bnvapi-[A-Za-z0-9_\-]{12,}\b"
)


def redact_sensitive_text(value: str) -> str:
    """Redacts known OAuth secrets, tokens, codes, and Bearer headers from text."""
    if not value:
        return value
    redacted = _SENSITIVE_KV_PATTERN.sub(r"\1=[REDACTED]", value)
    redacted = _BEARER_PATTERN.sub("Bearer [REDACTED]", redacted)
    redacted = _COOKIE_PATTERN.sub(r"\1=[REDACTED]", redacted)
    redacted = _RAW_TOKEN_PATTERN.sub("[REDACTED_TOKEN]", redacted)
    return redacted


def sanitize_exception_message(exc: Exception) -> str:
    """Returns a safe exception summary with credentials stripped."""
    return f"{type(exc).__name__}: {redact_sensitive_text(str(exc))}"


def _redact_arg(arg: Any) -> Any:
    if isinstance(arg, str):
        return redact_sensitive_text(arg)
    return arg


class SecretRedactionFilter(logging.Filter):
    """Logging filter that scrubs credentials from formatted log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.name == "uvicorn.access" and isinstance(record.args, tuple) and len(record.args) == 5:
            record.args = tuple(_redact_arg(v) for v in record.args)
        else:
            try:
                rendered = record.getMessage()
                record.msg = redact_sensitive_text(rendered)
                record.args = ()
            except Exception:
                if isinstance(record.msg, str):
                    record.msg = redact_sensitive_text(record.msg)
                if record.args:
                    if isinstance(record.args, dict):
                        record.args = {k: _redact_arg(v) for k, v in record.args.items()}
                    elif isinstance(record.args, tuple):
                        record.args = tuple(_redact_arg(v) for v in record.args)
        if record.exc_text:
            record.exc_text = redact_sensitive_text(record.exc_text)
        return True


def install_secret_redaction_logging() -> None:
    """
    Suppresses noisy HTTP client URL logs and installs SecretRedactionFilter
    idempotently across root, Uvicorn, and HTTP client loggers.
    """
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)

    target_logger_names = ("", "uvicorn", "uvicorn.access", "uvicorn.error", "httpx", "httpcore")
    for name in target_logger_names:
        target_logger = logging.getLogger(name)
        if not any(isinstance(f, SecretRedactionFilter) for f in target_logger.filters):
            target_logger.addFilter(SecretRedactionFilter())
        for handler in target_logger.handlers:
            if not any(isinstance(f, SecretRedactionFilter) for f in handler.filters):
                handler.addFilter(SecretRedactionFilter())
