"""
BrandForge AI — LinkedIn Personal Profile OAuth 2.0 + OpenID Connect Service.

Implements the official 3-legged LinkedIn OAuth 2.0 flow for personal profiles:
1. Configuration & Redirect URI validation (never exposing credentials).
2. Authorization URL generation (https://www.linkedin.com/oauth/v2/authorization).
3. Authorization-code exchange (POST https://www.linkedin.com/oauth/v2/accessToken).
4. Member identity verification via OIDC UserInfo (GET https://api.linkedin.com/v2/userinfo).
5. Scope normalization & w_member_social permission checking.
6. Token expiry calculation and secret-safe error redaction.
"""

import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import httpx

from app.services.instagram_oauth import is_valid_http_url
from app.services.log_security import redact_sensitive_text, sanitize_exception_message

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

LINKEDIN_AUTH_URL = "https://www.linkedin.com/oauth/v2/authorization"
LINKEDIN_TOKEN_URL = "https://www.linkedin.com/oauth/v2/accessToken"
LINKEDIN_USERINFO_URL = "https://api.linkedin.com/v2/userinfo"

DEFAULT_LINKEDIN_PUBLISHING_MODE = "manual"
DEFAULT_LINKEDIN_REDIRECT_URI = "http://localhost:8000/api/v1/integrations/linkedin/callback"
DEFAULT_LINKEDIN_FRONTEND_REDIRECT_URL = "http://localhost:3000/integrations"
DEFAULT_LINKEDIN_SCOPES = "openid profile email w_member_social"
REQUIRED_LINKEDIN_MEMBER_PUBLISH_SCOPE = "w_member_social"
DEFAULT_LINKEDIN_API_VERSION = "202611"
_VERSION_PATTERN = re.compile(r"^\d{6}$")


def get_linkedin_publishing_mode() -> str:
    """
    Returns active LinkedIn publishing mode ('manual' or 'api').
    Defaults to 'manual' unless explicitly overridden to 'api' (or LINKEDIN_MANUAL_MODE=false).
    """
    raw_flag = os.getenv("LINKEDIN_MANUAL_MODE", "").strip().lower()
    if raw_flag in ("true", "1", "yes", "on", "manual", "enable", "enabled"):
        return "manual"
    if raw_flag in ("false", "0", "no", "off", "disable", "disabled", "api"):
        return "api"

    raw_mode = os.getenv("LINKEDIN_PUBLISHING_MODE", DEFAULT_LINKEDIN_PUBLISHING_MODE).strip().lower()
    if raw_mode in ("api", "oauth", "auto", "automated"):
        return "api"
    return "manual"


def is_linkedin_manual_mode() -> bool:
    """Returns True when LinkedIn operates in Manual Copy & Post mode (default)."""
    return get_linkedin_publishing_mode() == "manual"


class LinkedInOAuthError(ValueError):
    """Raised when LinkedIn OAuth configuration, token exchange, or verification fails."""


def get_linkedin_config() -> Tuple[str, str, str, str]:
    """
    Retrieves LinkedIn OAuth credentials and URLs from environment variables.
    Returns (client_id, client_secret, redirect_uri, frontend_redirect_url).
    """
    client_id = os.getenv("LINKEDIN_CLIENT_ID", "").strip()
    client_secret = os.getenv("LINKEDIN_CLIENT_SECRET", "").strip()
    redirect_uri = (
        os.getenv("LINKEDIN_REDIRECT_URI", "").strip()
        or DEFAULT_LINKEDIN_REDIRECT_URI
    )
    frontend_redirect_url = (
        os.getenv("LINKEDIN_FRONTEND_REDIRECT_URL", "").strip()
        or DEFAULT_LINKEDIN_FRONTEND_REDIRECT_URL
    )
    return client_id, client_secret, redirect_uri, frontend_redirect_url


def parse_linkedin_scopes(raw_scopes: Any) -> List[str]:
    """
    Normalizes LinkedIn OAuth scopes from space-delimited, comma-delimited,
    or list formats into an ordered deduplicated list of scope strings.
    """
    if not raw_scopes:
        return []
    items: List[str] = []
    if isinstance(raw_scopes, str):
        for token in re.split(r"[\s,]+", raw_scopes.strip()):
            if token:
                items.append(token)
    elif isinstance(raw_scopes, (list, tuple, set)):
        for entry in raw_scopes:
            if isinstance(entry, str) and entry.strip():
                items.append(entry.strip())

    seen = set()
    ordered: List[str] = []
    for scope in items:
        if scope not in seen:
            seen.add(scope)
            ordered.append(scope)
    return ordered


def get_linkedin_scopes() -> str:
    """Returns space-delimited LinkedIn OAuth scopes string."""
    raw = os.getenv("LINKEDIN_SCOPES", "").strip() or DEFAULT_LINKEDIN_SCOPES
    parsed = parse_linkedin_scopes(raw)
    return " ".join(parsed) if parsed else DEFAULT_LINKEDIN_SCOPES


def get_linkedin_api_version() -> str:
    """
    Returns active LinkedIn Marketing/Posts API version header in YYYYMM format.
    Falls back cleanly to DEFAULT_LINKEDIN_API_VERSION if unset or malformed.
    """
    raw = os.getenv("LINKEDIN_API_VERSION", "").strip()
    if raw and _VERSION_PATTERN.match(raw):
        return raw
    if raw:
        logger.warning(
            "Invalid LINKEDIN_API_VERSION '%s' (expected YYYYMM); falling back to %s.",
            raw,
            DEFAULT_LINKEDIN_API_VERSION,
        )
    return DEFAULT_LINKEDIN_API_VERSION


def get_linkedin_config_status() -> Dict[str, Any]:
    """
    Safely inspects LinkedIn OAuth environment readiness without returning secrets.
    """
    client_id, client_secret, redirect_uri, frontend_redirect_url = get_linkedin_config()

    client_id_ok = bool(client_id)
    client_secret_ok = bool(client_secret)
    redirect_ok = is_valid_http_url(redirect_uri)
    frontend_ok = is_valid_http_url(frontend_redirect_url)

    missing_fields: List[str] = []
    if not client_id_ok:
        missing_fields.append("LINKEDIN_CLIENT_ID")
    if not client_secret_ok:
        missing_fields.append("LINKEDIN_CLIENT_SECRET")
    if not redirect_ok:
        missing_fields.append("LINKEDIN_REDIRECT_URI")
    if not frontend_ok:
        missing_fields.append("LINKEDIN_FRONTEND_REDIRECT_URL")

    oauth_configured = len(missing_fields) == 0
    manual_mode = is_linkedin_manual_mode()

    return {
        "configured": (not manual_mode) and oauth_configured,
        "oauth_configured": oauth_configured,
        "oauth_enabled": not manual_mode,
        "manual_mode": manual_mode,
        "manual_publishing_available": True,
        "publishing_mode": get_linkedin_publishing_mode(),
        "auth_mode": "manual_publishing" if manual_mode else "oauth2_oidc",
        "status_label": "LinkedIn – Manual Publishing" if manual_mode else "LinkedIn OAuth 2.0",
        "status_message": (
            "LinkedIn is active in Manual Publishing Mode. Automatic LinkedIn publishing requires an approved LinkedIn Developer App."
            if manual_mode
            else None
        ),
        "client_id_configured": client_id_ok,
        "client_secret_configured": client_secret_ok,
        "redirect_uri_configured": redirect_ok,
        "frontend_redirect_url_configured": frontend_ok,
        "redirect_uri": redirect_uri if redirect_ok else None,
        "frontend_redirect_url": frontend_redirect_url if frontend_ok else None,
        "api_version": get_linkedin_api_version(),
        "scopes": parse_linkedin_scopes(get_linkedin_scopes()),
        "required_permissions": [REQUIRED_LINKEDIN_MEMBER_PUBLISH_SCOPE],
        "missing_fields": missing_fields,
    }


def format_missing_linkedin_config_message(missing_fields: List[str]) -> str:
    """Formats an actionable operator message listing missing LinkedIn configuration keys."""
    if not missing_fields:
        return "LinkedIn OAuth is not configured on the backend."
    joined = ", ".join(missing_fields)
    return (
        f"LinkedIn OAuth is not configured on the backend. Missing or invalid setting(s): {joined}. "
        "Add them to your backend .env file, ensure Sign In with LinkedIn using OpenID Connect and "
        "Share on LinkedIn products are enabled in the LinkedIn Developer Portal, and restart the backend."
    )


def compute_token_expiry(
    expires_in: Any,
    now: Optional[datetime] = None,
) -> Optional[datetime]:
    """Calculates UTC expiry timestamp from LinkedIn's expires_in seconds value."""
    if expires_in is None:
        return None
    try:
        seconds = int(expires_in)
    except (TypeError, ValueError):
        return None
    if seconds <= 0:
        return None
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    return ref + timedelta(seconds=seconds)


def build_linkedin_authorization_url(state: str) -> str:
    """
    Constructs the official LinkedIn OAuth 2.0 authorization redirect URL.
    """
    client_id, client_secret, redirect_uri, _ = get_linkedin_config()

    missing: List[str] = []
    if not client_id:
        missing.append("LINKEDIN_CLIENT_ID")
    if not client_secret:
        missing.append("LINKEDIN_CLIENT_SECRET")
    if not is_valid_http_url(redirect_uri):
        missing.append("LINKEDIN_REDIRECT_URI")

    if missing:
        raise LinkedInOAuthError(format_missing_linkedin_config_message(missing))

    if not state or not state.strip():
        raise LinkedInOAuthError("OAuth state parameter is required.")

    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "state": state.strip(),
        "scope": get_linkedin_scopes(),
    }
    return f"{LINKEDIN_AUTH_URL}?{urlencode(params)}"


def _extract_linkedin_error_detail(resp: httpx.Response) -> str:
    raw = resp.text
    try:
        payload = resp.json()
        if isinstance(payload, dict):
            desc = payload.get("error_description") or payload.get("message") or payload.get("error")
            if desc:
                return redact_sensitive_text(str(desc))
    except Exception:
        pass
    return redact_sensitive_text(raw[:300] if raw else f"HTTP {resp.status_code}")


async def exchange_linkedin_code_for_token(
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Exchanges a single-use LinkedIn authorization code server-side for an access token,
    expiry metadata, optional refresh token, and granted scopes.
    """
    cleaned_code = (code or "").strip()
    if not cleaned_code:
        raise LinkedInOAuthError("Missing authorization code from LinkedIn.")

    client_id, client_secret, redirect_uri, _ = get_linkedin_config()
    if not client_id or not client_secret or not is_valid_http_url(redirect_uri):
        raise LinkedInOAuthError(
            format_missing_linkedin_config_message(get_linkedin_config_status()["missing_fields"])
        )

    form_data = {
        "grant_type": "authorization_code",
        "code": cleaned_code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret,
    }
    headers = {"Content-Type": "application/x-www-form-urlencoded"}

    async def _post(c: httpx.AsyncClient) -> Dict[str, Any]:
        try:
            resp = await c.post(LINKEDIN_TOKEN_URL, data=form_data, headers=headers, timeout=20.0)
        except Exception as exc:
            raise LinkedInOAuthError(
                f"Network error exchanging LinkedIn authorization code: {sanitize_exception_message(exc)}"
            ) from exc

        if not resp.is_success:
            detail = _extract_linkedin_error_detail(resp)
            raise LinkedInOAuthError(
                f"LinkedIn token exchange failed (HTTP {resp.status_code}): {detail}"
            )

        try:
            payload = resp.json()
        except Exception as exc:
            raise LinkedInOAuthError("LinkedIn returned non-JSON token exchange response.") from exc

        if not isinstance(payload, dict):
            raise LinkedInOAuthError("Unexpected response structure from LinkedIn token endpoint.")

        access_token = str(payload.get("access_token") or "").strip()
        if not access_token:
            raise LinkedInOAuthError("LinkedIn token response did not include an access_token.")

        expires_in = payload.get("expires_in")
        expires_at = compute_token_expiry(expires_in)
        refresh_token = str(payload.get("refresh_token") or "").strip() or None
        granted_scopes = parse_linkedin_scopes(payload.get("scope"))

        return {
            "access_token": access_token,
            "expires_in": expires_in,
            "token_expires_at": expires_at,
            "refresh_token": refresh_token,
            "refresh_token_expires_in": payload.get("refresh_token_expires_in"),
            "granted_scopes": granted_scopes,
            "token_type": str(payload.get("token_type") or "Bearer").strip(),
        }

    if client is not None:
        return await _post(client)

    async with httpx.AsyncClient() as async_client:
        return await _post(async_client)


async def fetch_linkedin_userinfo(
    access_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Retrieves the authenticated member's verified OIDC profile from LinkedIn /v2/userinfo
    and constructs the canonical person URN (`urn:li:person:<sub>`).
    """
    token = (access_token or "").strip()
    if not token:
        raise LinkedInOAuthError("LinkedIn access token is required to verify member identity.")

    headers = {"Authorization": f"Bearer {token}"}

    async def _get(c: httpx.AsyncClient) -> Dict[str, Any]:
        try:
            resp = await c.get(LINKEDIN_USERINFO_URL, headers=headers, timeout=15.0)
        except Exception as exc:
            raise LinkedInOAuthError(
                f"Network error verifying LinkedIn member profile: {sanitize_exception_message(exc)}"
            ) from exc

        if not resp.is_success:
            detail = _extract_linkedin_error_detail(resp)
            raise LinkedInOAuthError(
                f"LinkedIn profile verification failed (HTTP {resp.status_code}): {detail}"
            )

        try:
            profile = resp.json()
        except Exception as exc:
            raise LinkedInOAuthError("LinkedIn userinfo endpoint returned invalid JSON.") from exc

        if not isinstance(profile, dict):
            raise LinkedInOAuthError("Unexpected response structure from LinkedIn userinfo endpoint.")

        raw_sub = str(profile.get("sub") or "").strip()
        if not raw_sub:
            raise LinkedInOAuthError(
                "LinkedIn OIDC userinfo response is missing required member subject ('sub')."
            )

        sub = raw_sub[len("urn:li:person:") :] if raw_sub.startswith("urn:li:person:") else raw_sub
        member_urn = f"urn:li:person:{sub}"

        given = str(profile.get("given_name") or "").strip()
        family = str(profile.get("family_name") or "").strip()
        full_name = str(profile.get("name") or "").strip() or " ".join(
            part for part in (given, family) if part
        ).strip()
        if not full_name:
            full_name = f"LinkedIn Member ({sub})"

        picture = str(profile.get("picture") or "").strip() or None
        email = str(profile.get("email") or "").strip() or None
        email_verified = profile.get("email_verified")

        return {
            "sub": sub,
            "member_urn": member_urn,
            "name": full_name,
            "given_name": given or None,
            "family_name": family or None,
            "picture": picture,
            "email": email,
            "email_verified": bool(email_verified) if email_verified is not None else None,
            "locale": profile.get("locale"),
        }

    if client is not None:
        return await _get(client)

    async with httpx.AsyncClient() as async_client:
        return await _get(async_client)
