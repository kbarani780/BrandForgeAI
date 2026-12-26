"""
BrandForge AI — Approval Token & Phone Validation Service.

Provides cryptographically secure one-time approval tokens, SHA-256 hashing,
constant-time verification, E.164 phone validation, and phone masking.
Never embeds PII, post content, or phone numbers inside tokens.
"""

import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

DEFAULT_APPROVAL_TOKEN_TTL_MINUTES = 60
_E164_PATTERN = re.compile(r"^\+[1-9]\d{6,14}$")


def get_approval_token_ttl_minutes() -> int:
    """Returns configured approval token TTL in minutes (positive int, default 60)."""
    raw = os.getenv(
        "WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES",
        str(DEFAULT_APPROVAL_TOKEN_TTL_MINUTES),
    ).strip()
    if not raw:
        return DEFAULT_APPROVAL_TOKEN_TTL_MINUTES
    try:
        val = int(raw)
    except ValueError as exc:
        raise ValueError(
            f"WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES must be a positive integer, got '{raw}'."
        ) from exc
    if val <= 0:
        raise ValueError(
            f"WHATSAPP_APPROVAL_TOKEN_TTL_MINUTES must be a positive integer, got {val}."
        )
    return val


def validate_e164_phone(phone: str) -> str:
    """Validates and normalizes an E.164 phone number (e.g. +919876543210)."""
    cleaned = (phone or "").strip()
    if not _E164_PATTERN.match(cleaned):
        raise ValueError(
            "Phone number must be in valid E.164 format (e.g. '+919876543210')."
        )
    return cleaned


def mask_phone_e164(phone: str) -> str:
    """Masks middle digits of an E.164 phone number for safe UI/outbox display."""
    cleaned = (phone or "").strip()
    if len(cleaned) <= 6:
        return "***"
    return f"{cleaned[:3]}{'*' * (len(cleaned) - 7)}{cleaned[-4:]}"


class ApprovalTokenService:
    """Cryptographically secure one-time token generator and constant-time verifier."""

    @staticmethod
    def generate_raw_token() -> str:
        """Generates a URL-safe 256-bit random token with zero embedded PII."""
        return secrets.token_urlsafe(32)

    @staticmethod
    def hash_token(raw_token: str) -> str:
        """Returns SHA-256 hex digest of the raw token for database storage."""
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @staticmethod
    def verify_token_hash(raw_token: str, stored_hash: str) -> bool:
        """Performs constant-time comparison between a raw token and stored SHA-256 hash."""
        if not raw_token or not stored_hash:
            return False
        candidate_hash = ApprovalTokenService.hash_token(raw_token)
        return hmac.compare_digest(candidate_hash, stored_hash)

    @staticmethod
    def compute_expiry(now_utc: datetime | None = None, ttl_minutes: int | None = None) -> datetime:
        """Computes UTC expiry timestamp for a newly issued approval token."""
        now = now_utc or datetime.now(timezone.utc)
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        ttl = ttl_minutes if ttl_minutes is not None else get_approval_token_ttl_minutes()
        return now + timedelta(minutes=ttl)
