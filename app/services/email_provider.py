"""
BrandForge AI — Email Delivery Provider Abstraction.

Supports:
- 'mock' (default): Safe no-op provider for local development/testing without SMTP credentials.
  Never logs raw verification tokens in production.
- 'smtp': Standard SMTP delivery using configured environment variables.
"""

import logging
import os
import smtplib
import urllib.parse
from email.message import EmailMessage
from typing import Protocol

from app.services.crypto import is_production

logger = logging.getLogger(__name__)

DEFAULT_APP_PUBLIC_URL = "http://localhost:3000"


def get_public_app_url() -> str:
    """Returns the configured public frontend URL for verification links."""
    raw = os.getenv("APP_PUBLIC_URL", "").strip() or DEFAULT_APP_PUBLIC_URL
    cleaned = raw.rstrip("/")
    parsed = urllib.parse.urlparse(cleaned)
    host = (parsed.hostname or "").lower()
    if is_production() and host.endswith(".trycloudflare.com"):
        logger.error(
            "APP_PUBLIC_URL must not use an ephemeral Cloudflare Quick Tunnel in production; "
            "falling back to default."
        )
        return DEFAULT_APP_PUBLIC_URL
    return cleaned


def build_verification_url(raw_token: str) -> str:
    """Builds the email verification link using the configured public application URL."""
    base_url = get_public_app_url()
    encoded_token = urllib.parse.quote(raw_token, safe="")
    return f"{base_url}/verify-email?token={encoded_token}"


class EmailProvider(Protocol):
    """Protocol for transactional email delivery providers."""

    def send_verification_email(
        self,
        *,
        to_email: str,
        full_name: str,
        verification_url: str,
    ) -> bool:
        ...


class MockEmailProvider:
    """Safe mock email provider used when no SMTP provider is configured."""

    def send_verification_email(
        self,
        *,
        to_email: str,
        full_name: str,
        verification_url: str,
    ) -> bool:
        if is_production():
            logger.info(
                "EMAIL_PROVIDER=mock in production; verification email delivery skipped "
                "(configure EMAIL_PROVIDER=smtp to send verification emails)."
            )
        else:
            logger.info(
                "MockEmailProvider: verification email prepared (no external SMTP configured)."
            )
        return False


class SmtpEmailProvider:
    """SMTP email provider using explicit environment configuration."""

    def __init__(self) -> None:
        self.host = os.getenv("SMTP_HOST", "").strip()
        self.port = int(os.getenv("SMTP_PORT", "587").strip() or "587")
        self.username = os.getenv("SMTP_USERNAME", "").strip()
        self.password = os.getenv("SMTP_PASSWORD", "").strip()
        self.use_tls = os.getenv("SMTP_USE_TLS", "true").strip().lower() in (
            "true",
            "1",
            "yes",
            "on",
        )
        self.sender = os.getenv("EMAIL_FROM", "noreply@brandforge.ai").strip()

    def send_verification_email(
        self,
        *,
        to_email: str,
        full_name: str,
        verification_url: str,
    ) -> bool:
        if not self.host:
            logger.warning("EMAIL_PROVIDER=smtp configured but SMTP_HOST is empty; skipping send.")
            return False

        msg = EmailMessage()
        msg["Subject"] = "Verify your BrandForge AI account"
        msg["From"] = self.sender
        msg["To"] = to_email
        safe_name = (full_name or "there").strip()
        msg.set_content(
            f"Hello {safe_name},\n\n"
            "Thank you for registering with BrandForge AI.\n"
            "Please verify your email address by opening the link below:\n\n"
            f"{verification_url}\n\n"
            "This link is single-use and expires in 60 minutes.\n"
            "If you did not create this account, you can safely ignore this email.\n"
        )

        with smtplib.SMTP(self.host, self.port, timeout=15) as server:
            if self.use_tls:
                server.starttls()
            if self.username and self.password:
                server.login(self.username, self.password)
            server.send_message(msg)
        return True


def get_email_provider() -> EmailProvider:
    """Returns the configured email provider ('mock' by default, or 'smtp')."""
    provider_name = os.getenv("EMAIL_PROVIDER", "mock").strip().lower()
    if provider_name == "smtp":
        return SmtpEmailProvider()
    return MockEmailProvider()
