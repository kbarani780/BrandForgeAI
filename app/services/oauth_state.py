"""
BrandForge AI — Persistent OAuth State Service.

Provides database-backed, single-use, platform-scoped OAuth CSRF state management
with optional HttpOnly SameSite=Lax browser-binding cookie verification.
Safe across multiple backend workers and application restarts.
"""

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Request
from sqlalchemy import delete, func, or_
from sqlalchemy.orm import Session

from app.database.models import OAuthState

logger = logging.getLogger(__name__)

STATE_TTL_SECONDS = 600  # 10 minutes validity
OAUTH_BINDING_COOKIE_NAME = "brandforge_oauth_binding"
OAUTH_BINDING_COOKIE_PATH = "/api/v1/integrations"


def hash_browser_nonce(nonce: str) -> str:
    """Computes a SHA-256 hex digest of a browser-binding nonce."""
    return hashlib.sha256(nonce.encode("utf-8")).hexdigest()


def generate_browser_nonce() -> str:
    """Generates a cryptographically secure random browser-binding nonce."""
    return secrets.token_urlsafe(32)


def should_use_secure_cookie(request: Request) -> bool:
    """
    Determines whether the Secure cookie flag should be set based on the incoming request scheme.
    Avoids breaking local HTTP development while enforcing Secure on HTTPS deployments.
    """
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if forwarded_proto == "https":
        return True
    return request.url.scheme.lower() == "https"


def cleanup_expired_states(db: Session, now: Optional[datetime] = None) -> int:
    """Deletes expired OAuth state records and returns the count removed."""
    cutoff = now or datetime.now(timezone.utc)
    stmt = delete(OAuthState).where(OAuthState.expires_at <= cutoff)
    res = db.execute(stmt, execution_options={"synchronize_session": False})
    db.commit()
    return int(res.rowcount or 0)


def create_oauth_state(
    db: Session,
    platform: str,
    browser_nonce: Optional[str] = None,
    ttl_seconds: int = STATE_TTL_SECONDS,
) -> str:
    """
    Generates a cryptographically secure random OAuth state bound to a platform
    (and optionally a browser-binding nonce), persists it to the database, and
    cleans up any expired records.
    """
    platform_key = (platform or "").strip().lower()
    if not platform_key:
        raise ValueError("Platform is required when creating an OAuth state.")

    now = datetime.now(timezone.utc)
    cleanup_expired_states(db, now=now)

    state = secrets.token_urlsafe(32)
    binding_hash = hash_browser_nonce(browser_nonce) if browser_nonce else None
    record = OAuthState(
        state=state,
        platform=platform_key,
        browser_binding_hash=binding_hash,
        expires_at=now + timedelta(seconds=ttl_seconds),
        created_at=now,
    )
    db.add(record)
    db.commit()
    return state


def verify_and_consume_state(
    db: Session,
    platform: str,
    state: Optional[str],
    browser_nonce: Optional[str] = None,
) -> bool:
    """
    Atomically validates and consumes a single-use OAuth state in one SQL DELETE.
    Rejects missing, expired, replayed, wrong-platform, or mismatched browser-bound states.
    """
    if not state or not isinstance(state, str):
        return False

    platform_key = (platform or "").strip().lower()
    if not platform_key:
        return False

    now = datetime.now(timezone.utc)
    conditions = [
        OAuthState.state == state,
        func.lower(OAuthState.platform) == platform_key,
        OAuthState.expires_at > now,
    ]

    if browser_nonce:
        expected_hash = hash_browser_nonce(browser_nonce)
        conditions.append(
            or_(
                OAuthState.browser_binding_hash == expected_hash,
                OAuthState.browser_binding_hash.is_(None),
            )
        )
    else:
        conditions.append(OAuthState.browser_binding_hash.is_(None))

    stmt = delete(OAuthState).where(*conditions)
    res = db.execute(stmt, execution_options={"synchronize_session": False})
    db.commit()
    return (res.rowcount or 0) == 1
