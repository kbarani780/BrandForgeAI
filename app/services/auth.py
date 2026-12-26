"""
BrandForge AI — Authentication & Session Security Service (Phase 6B).

Implements:
- Argon2id password hashing via pwdlib.
- Short-lived HS256 JWT access tokens (with token_version revocation).
- Opaque rotating refresh sessions (SHA-256 hash-only DB storage + replay detection).
- Double-submit CSRF cookie + X-CSRF-Token verification.
- Progressive brute-force lockout and immutable AuthAuditLog entries.
"""

import hashlib
import hmac
import logging
import os
import secrets
import threading
import time
import uuid
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

import jwt
from fastapi import Depends, HTTPException, Request, Response, status
from pwdlib import PasswordHash
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import AuthAuditLog, AuthToken, User, UserSession
from app.services.crypto import is_production
from app.services.email_provider import build_verification_url, get_email_provider

logger = logging.getLogger(__name__)

ACCESS_TOKEN_COOKIE = "bf_access_token"
REFRESH_TOKEN_COOKIE = "bf_refresh_token"
CSRF_COOKIE = "bf_csrf_token"

ACCESS_TOKEN_TTL_MINUTES = 15
REFRESH_SESSION_TTL_DAYS = 14
AUTH_TOKEN_TTL_MINUTES = 60

MAX_FAILED_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15
MIN_JWT_SECRET_BYTES = 32

_password_hash = PasswordHash.recommended()
_DEV_EPHEMERAL_JWT_SECRET: Optional[str] = None
_RATE_LIMIT_LOCK = threading.Lock()
_RATE_LIMIT_BUCKETS: Dict[str, deque] = defaultdict(deque)


def check_auth_rate_limit(
    request: Optional[Request],
    *,
    bucket: str,
    max_attempts: int = 30,
    window_seconds: int = 60,
) -> None:
    """Thread-safe per-IP sliding-window rate limiter for public authentication routes."""
    if request is None:
        return
    host = request.client.host if (request.client and request.client.host) else "unknown"
    key = f"{bucket}:{host}"
    now = time.monotonic()
    cutoff = now - window_seconds
    with _RATE_LIMIT_LOCK:
        dq = _RATE_LIMIT_BUCKETS[key]
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= max_attempts:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Too many authentication requests. Please wait and try again.",
            )
        dq.append(now)


class AuthError(Exception):
    """Domain authentication error with explicit HTTP status code."""

    def __init__(self, message: str, status_code: int = 401) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


def hash_password(password: str) -> str:
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    return _password_hash.verify(password, password_hash)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def generate_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def is_public_signup_allowed() -> bool:
    return os.getenv("ALLOW_PUBLIC_SIGNUP", "false").strip().lower() in (
        "true",
        "1",
        "yes",
        "on",
    )


def get_jwt_secret() -> str:
    global _DEV_EPHEMERAL_JWT_SECRET
    secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if is_production():
        if len(secret) < MIN_JWT_SECRET_BYTES:
            raise RuntimeError(
                f"JWT_SECRET_KEY must be configured with at least {MIN_JWT_SECRET_BYTES} characters in production."
            )
        enc_secret = os.getenv("TOKEN_ENCRYPTION_SECRET", "").strip()
        if enc_secret and hmac.compare_digest(secret, enc_secret):
            raise RuntimeError(
                "JWT_SECRET_KEY must be distinct from TOKEN_ENCRYPTION_SECRET in production."
            )
        return secret

    if secret:
        return secret
    if _DEV_EPHEMERAL_JWT_SECRET is None:
        _DEV_EPHEMERAL_JWT_SECRET = secrets.token_urlsafe(48)
        logger.warning("JWT_SECRET_KEY is unset; using ephemeral development signing key.")
    return _DEV_EPHEMERAL_JWT_SECRET


def validate_jwt_config() -> None:
    """
    Validates JWT configuration at startup.
    Fails fast in production if JWT_SECRET_KEY is configured weakly or matches
    TOKEN_ENCRYPTION_SECRET; logs CRITICAL if unset (auth endpoints still fail closed).
    """
    if is_production():
        secret = os.getenv("JWT_SECRET_KEY", "").strip()
        if not secret:
            logger.critical(
                "JWT_SECRET_KEY is not configured in production; /api/v1/auth endpoints will fail closed."
            )
            return
        get_jwt_secret()


def create_access_token(*, user: User, session_id: uuid.UUID, now_utc: Optional[datetime] = None) -> str:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    payload = {
        "sub": str(user.id),
        "sid": str(session_id),
        "tv": int(user.token_version),
        "role": user.global_role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=ACCESS_TOKEN_TTL_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm="HS256")


def decode_access_token(token: str) -> Dict[str, Any]:
    try:
        return jwt.decode(token, get_jwt_secret(), algorithms=["HS256"])
    except jwt.ExpiredSignatureError as exc:
        raise AuthError("Access token has expired.", status_code=401) from exc
    except jwt.InvalidTokenError as exc:
        raise AuthError("Invalid access token.", status_code=401) from exc


def _extract_ip_prefix(request: Optional[Request]) -> Optional[str]:
    if request is None or request.client is None or not request.client.host:
        return None
    host = request.client.host
    if "." in host:
        parts = host.split(".")
        return ".".join(parts[:3]) + ".0" if len(parts) == 4 else host
    return host[:24]


def _extract_ua_hash(request: Optional[Request]) -> Optional[str]:
    if request is None:
        return None
    ua = (request.headers.get("user-agent") or "").strip()
    return hash_token(ua) if ua else None


def record_auth_audit(
    db: Session,
    *,
    action: str,
    actor_user_id: Optional[uuid.UUID] = None,
    brand_id: Optional[uuid.UUID] = None,
    resource_type: Optional[str] = None,
    resource_id: Optional[str] = None,
    request: Optional[Request] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> None:
    db.add(
        AuthAuditLog(
            actor_user_id=actor_user_id,
            brand_id=brand_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            ip_prefix=_extract_ip_prefix(request),
            metadata_json=metadata or {},
        )
    )


def register_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    global_role: str = "member",
    email_verified: bool = False,
    request: Optional[Request] = None,
) -> User:
    clean_email = normalize_email(email)
    existing = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if existing is not None:
        raise AuthError("An account with this email already exists.", status_code=409)

    user = User(
        email=clean_email,
        password_hash=hash_password(password),
        full_name=full_name.strip(),
        global_role=global_role,
        is_active=True,
        email_verified=email_verified,
        token_version=1,
    )
    db.add(user)
    db.flush()
    record_auth_audit(
        db,
        action="user_registered",
        actor_user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        request=request,
        metadata={"global_role": global_role},
    )
    db.commit()
    db.refresh(user)
    return user


def _send_verification_email_safely(*, user: User, raw_token: str) -> None:
    try:
        verification_url = build_verification_url(raw_token)
        get_email_provider().send_verification_email(
            to_email=user.email,
            full_name=user.full_name,
            verification_url=verification_url,
        )
    except Exception as exc:
        logger.warning("Verification email delivery failed for user %s: %s", user.id, type(exc).__name__)


def register_public_user(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    terms_accepted: bool,
    privacy_accepted: bool,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> User:
    """
    Creates an unverified lowest-privilege ('member') account and a single-use
    email verification token in one atomic database transaction.
    """
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    clean_email = normalize_email(email)
    existing = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if existing is not None:
        raise AuthError("An account with this email already exists.", status_code=409)

    raw_verify_token = generate_opaque_token()
    try:
        user = User(
            email=clean_email,
            password_hash=hash_password(password),
            full_name=full_name.strip(),
            global_role="member",
            is_active=True,
            email_verified=False,
            token_version=1,
        )
        db.add(user)
        db.flush()

        db.add(
            AuthToken(
                user_id=user.id,
                purpose="email_verify",
                token_hash=hash_token(raw_verify_token),
                expires_at=now + timedelta(minutes=AUTH_TOKEN_TTL_MINUTES),
            )
        )
        record_auth_audit(
            db,
            action="user_registered",
            actor_user_id=user.id,
            resource_type="user",
            resource_id=str(user.id),
            request=request,
            metadata={
                "global_role": "member",
                "terms_accepted": bool(terms_accepted),
                "privacy_accepted": bool(privacy_accepted),
            },
        )
        db.commit()
        db.refresh(user)
    except Exception:
        db.rollback()
        raise

    _send_verification_email_safely(user=user, raw_token=raw_verify_token)
    return user


def resend_email_verification(
    db: Session,
    *,
    email: str,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> Optional[str]:
    """
    Issues a fresh single-use email verification token for an active unverified account,
    expiring any prior unconsumed verification tokens. Returns None if no eligible
    account exists (callers must return a generic response to prevent enumeration).
    """
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    clean_email = normalize_email(email)
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if user is None or not user.is_active or user.email_verified:
        return None

    raw_verify_token = generate_opaque_token()
    try:
        db.execute(
            update(AuthToken)
            .where(
                AuthToken.user_id == user.id,
                AuthToken.purpose == "email_verify",
                AuthToken.consumed_at.is_(None),
            )
            .values(consumed_at=now)
            .execution_options(synchronize_session=False)
        )
        db.add(
            AuthToken(
                user_id=user.id,
                purpose="email_verify",
                token_hash=hash_token(raw_verify_token),
                expires_at=now + timedelta(minutes=AUTH_TOKEN_TTL_MINUTES),
            )
        )
        record_auth_audit(
            db,
            action="email_verification_resent",
            actor_user_id=user.id,
            resource_type="user",
            resource_id=str(user.id),
            request=request,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    _send_verification_email_safely(user=user, raw_token=raw_verify_token)
    return raw_verify_token


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> User:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    clean_email = normalize_email(email)
    user = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()

    if user is None:
        record_auth_audit(
            db,
            action="login_failed_unknown_email",
            request=request,
        )
        db.commit()
        raise AuthError("Invalid email or password.", status_code=401)

    if not user.is_active:
        record_auth_audit(
            db,
            action="login_failed_inactive",
            actor_user_id=user.id,
            request=request,
        )
        db.commit()
        raise AuthError("Account is disabled.", status_code=403)

    if user.locked_until is not None and _utc_aware(user.locked_until) > now:
        record_auth_audit(
            db,
            action="login_blocked_locked",
            actor_user_id=user.id,
            request=request,
        )
        db.commit()
        raise AuthError(
            "Too many failed login attempts. Please try again later.",
            status_code=429,
        )

    if not verify_password(password, user.password_hash):
        user.failed_login_attempts = int(user.failed_login_attempts or 0) + 1
        if user.failed_login_attempts >= MAX_FAILED_LOGIN_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=LOCKOUT_MINUTES)
        user.updated_at = now
        db.add(user)
        record_auth_audit(
            db,
            action="login_failed_bad_password",
            actor_user_id=user.id,
            request=request,
            metadata={"failed_attempts": user.failed_login_attempts},
        )
        db.commit()
        raise AuthError("Invalid email or password.", status_code=401)

    if not user.email_verified:
        record_auth_audit(
            db,
            action="login_blocked_unverified",
            actor_user_id=user.id,
            request=request,
        )
        db.commit()
        raise AuthError(
            "Please verify your email address before signing in.",
            status_code=403,
        )

    user.failed_login_attempts = 0
    user.locked_until = None
    user.updated_at = now
    db.add(user)
    record_auth_audit(
        db,
        action="login_success",
        actor_user_id=user.id,
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


def create_session(
    db: Session,
    *,
    user: User,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> Tuple[UserSession, str, str]:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    raw_refresh = generate_opaque_token()
    session = UserSession(
        user_id=user.id,
        refresh_token_hash=hash_token(raw_refresh),
        expires_at=now + timedelta(days=REFRESH_SESSION_TTL_DAYS),
        user_agent_hash=_extract_ua_hash(request),
        ip_prefix=_extract_ip_prefix(request),
    )
    db.add(session)
    db.flush()
    access_jwt = create_access_token(user=user, session_id=session.id, now_utc=now)
    db.commit()
    db.refresh(session)
    return session, access_jwt, raw_refresh


def rotate_refresh_session(
    db: Session,
    *,
    raw_refresh_token: str,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> Tuple[User, UserSession, str, str]:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    token_digest = hash_token(raw_refresh_token or "")
    session = db.execute(
        select(UserSession).where(UserSession.refresh_token_hash == token_digest)
    ).scalar_one_or_none()

    if session is None:
        raise AuthError("Invalid refresh session.", status_code=401)

    # Replay detection: if a previously revoked/rotated session token is presented, revoke all user sessions
    if session.revoked_at is not None:
        revoke_all_user_sessions(db, user_id=session.user_id, now_utc=now)
        record_auth_audit(
            db,
            action="refresh_token_replay_detected",
            actor_user_id=session.user_id,
            resource_type="user_session",
            resource_id=str(session.id),
            request=request,
        )
        db.commit()
        raise AuthError("Refresh session was revoked. Please sign in again.", status_code=401)

    if _utc_aware(session.expires_at) <= now:
        session.revoked_at = now
        db.add(session)
        db.commit()
        raise AuthError("Refresh session has expired.", status_code=401)

    user = db.get(User, session.user_id)
    if user is None or not user.is_active:
        raise AuthError("User account is inactive or missing.", status_code=401)

    # Atomic single-use rotation
    new_raw_refresh = generate_opaque_token()
    new_hash = hash_token(new_raw_refresh)
    res = db.execute(
        update(UserSession)
        .where(UserSession.id == session.id, UserSession.revoked_at.is_(None))
        .values(
            refresh_token_hash=new_hash,
            expires_at=now + timedelta(days=REFRESH_SESSION_TTL_DAYS),
            updated_at=now,
        )
        .execution_options(synchronize_session=False)
    )
    if res.rowcount == 0:
        db.rollback()
        raise AuthError("Refresh session was concurrently rotated.", status_code=401)

    access_jwt = create_access_token(user=user, session_id=session.id, now_utc=now)
    db.commit()
    db.refresh(session)
    return user, session, access_jwt, new_raw_refresh


def revoke_session_by_refresh_token(
    db: Session,
    *,
    raw_refresh_token: Optional[str],
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> None:
    if not raw_refresh_token:
        return
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    token_digest = hash_token(raw_refresh_token)
    session = db.execute(
        select(UserSession).where(UserSession.refresh_token_hash == token_digest)
    ).scalar_one_or_none()
    if session is not None and session.revoked_at is None:
        session.revoked_at = now
        session.updated_at = now
        db.add(session)
        record_auth_audit(
            db,
            action="logout",
            actor_user_id=session.user_id,
            resource_type="user_session",
            resource_id=str(session.id),
            request=request,
        )
        db.commit()


def revoke_all_user_sessions(
    db: Session,
    *,
    user_id: uuid.UUID,
    now_utc: Optional[datetime] = None,
) -> None:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now, updated_at=now)
        .execution_options(synchronize_session=False)
    )


def create_auth_token(
    db: Session,
    *,
    user: User,
    purpose: str,
    now_utc: Optional[datetime] = None,
) -> str:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    raw_token = generate_opaque_token()
    row = AuthToken(
        user_id=user.id,
        purpose=purpose,
        token_hash=hash_token(raw_token),
        expires_at=now + timedelta(minutes=AUTH_TOKEN_TTL_MINUTES),
    )
    db.add(row)
    db.commit()
    return raw_token


def consume_password_reset_token(
    db: Session,
    *,
    raw_token: str,
    new_password: str,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> User:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    token_digest = hash_token(raw_token or "")
    row = db.execute(
        select(AuthToken).where(
            AuthToken.token_hash == token_digest,
            AuthToken.purpose == "password_reset",
        )
    ).scalar_one_or_none()
    if row is None or row.consumed_at is not None or _utc_aware(row.expires_at) <= now:
        raise AuthError("Invalid or expired password reset token.", status_code=400)

    consume_res = db.execute(
        update(AuthToken)
        .where(AuthToken.id == row.id, AuthToken.consumed_at.is_(None))
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if consume_res.rowcount == 0:
        db.rollback()
        raise AuthError("Password reset token was already used.", status_code=400)

    user = db.get(User, row.user_id)
    if user is None:
        db.rollback()
        raise AuthError("User not found.", status_code=404)

    user.password_hash = hash_password(new_password)
    user.token_version = int(user.token_version or 1) + 1
    user.failed_login_attempts = 0
    user.locked_until = None
    user.updated_at = now
    db.add(user)
    revoke_all_user_sessions(db, user_id=user.id, now_utc=now)
    record_auth_audit(
        db,
        action="password_reset_confirmed",
        actor_user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


def consume_email_verify_token(
    db: Session,
    *,
    raw_token: str,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> User:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    token_digest = hash_token(raw_token or "")
    row = db.execute(
        select(AuthToken).where(
            AuthToken.token_hash == token_digest,
            AuthToken.purpose == "email_verify",
        )
    ).scalar_one_or_none()
    if (
        row is None
        or not hmac.compare_digest(row.token_hash, token_digest)
        or row.consumed_at is not None
        or _utc_aware(row.expires_at) <= now
    ):
        raise AuthError("Invalid or expired email verification token.", status_code=400)

    consume_res = db.execute(
        update(AuthToken)
        .where(AuthToken.id == row.id, AuthToken.consumed_at.is_(None))
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if consume_res.rowcount == 0:
        db.rollback()
        raise AuthError("Email verification token was already used.", status_code=400)

    user = db.get(User, row.user_id)
    if user is None:
        db.rollback()
        raise AuthError("User not found.", status_code=404)

    # Expire any other outstanding verification tokens for this user
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == "email_verify",
            AuthToken.consumed_at.is_(None),
        )
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )

    user.email_verified = True
    user.updated_at = now
    db.add(user)
    record_auth_audit(
        db,
        action="email_verified",
        actor_user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


def set_auth_cookies(
    response: Response,
    *,
    access_token: str,
    refresh_token: str,
) -> str:
    secure = is_production()
    csrf_token = generate_opaque_token()
    response.set_cookie(
        key=ACCESS_TOKEN_COOKIE,
        value=access_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=ACCESS_TOKEN_TTL_MINUTES * 60,
    )
    response.set_cookie(
        key=REFRESH_TOKEN_COOKIE,
        value=refresh_token,
        httponly=True,
        secure=secure,
        samesite="lax",
        path="/api/v1/auth",
        max_age=REFRESH_SESSION_TTL_DAYS * 86400,
    )
    response.set_cookie(
        key=CSRF_COOKIE,
        value=csrf_token,
        httponly=False,
        secure=secure,
        samesite="lax",
        path="/",
        max_age=REFRESH_SESSION_TTL_DAYS * 86400,
    )
    return csrf_token


def clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key=ACCESS_TOKEN_COOKIE, path="/")
    response.delete_cookie(key=REFRESH_TOKEN_COOKIE, path="/api/v1/auth")
    response.delete_cookie(key=CSRF_COOKIE, path="/")


def verify_csrf(request: Request) -> None:
    """Double-submit CSRF check for cookie-authenticated state-changing requests."""
    cookie_val = request.cookies.get(CSRF_COOKIE, "")
    header_val = request.headers.get("X-CSRF-Token", "")
    if not cookie_val or not header_val or not hmac.compare_digest(cookie_val, header_val):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(ACCESS_TOKEN_COOKIE)
    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        payload = decode_access_token(token)
        user_id = uuid.UUID(str(payload["sub"]))
        token_version = int(payload["tv"])
    except (AuthError, KeyError, ValueError) as exc:
        msg = exc.message if isinstance(exc, AuthError) else "Invalid authentication token."
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=msg)

    user = db.get(User, user_id)
    if (
        user is None
        or not user.is_active
        or not user.email_verified
        or int(user.token_version) != token_version
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session is no longer valid.",
        )
    return user


def bootstrap_initial_owner(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str = "BrandForge Owner",
) -> User:
    """Creates the initial Owner account only when zero users exist in the database."""
    user_count = db.execute(select(func.count(User.id))).scalar() or 0
    if user_count > 0:
        raise AuthError("Initial owner bootstrap is only permitted when no users exist.", status_code=409)
    user = register_user(
        db,
        email=email,
        password=password,
        full_name=full_name,
        global_role="owner",
    )
    user.email_verified = True
    db.add(user)
    db.commit()
    db.refresh(user)
    return user
