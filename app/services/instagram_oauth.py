"""
BrandForge AI — Instagram OAuth Service.

Implements the official Instagram Basic Display / Instagram API OAuth authorization flow:
1. Cryptographically secure state generation & validation (CSRF defense).
2. Authorization URL construction for Meta / Instagram.
3. Short-lived User Access Token exchange (POST https://api.instagram.com/oauth/access_token).
4. Long-lived User Access Token exchange (GET https://graph.instagram.com/access_token).
5. User Profile retrieval (GET https://graph.instagram.com/me).
6. Long-lived token refresh (GET https://graph.instagram.com/refresh_access_token).
"""

import logging
import os
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import httpx
from sqlalchemy.orm import Session

from app.database.database import SessionLocal
from app.services.oauth_state import (
    STATE_TTL_SECONDS,
    create_oauth_state,
    verify_and_consume_state as consume_oauth_state,
)

logger = logging.getLogger(__name__)
# Suppress httpx/httpcore URL-level INFO logs so query-parameter tokens/secrets never hit app logs.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

INSTAGRAM_AUTH_URL = "https://www.instagram.com/oauth/authorize"
INSTAGRAM_TOKEN_URL = "https://api.instagram.com/oauth/access_token"
GRAPH_INSTAGRAM_BASE = "https://graph.instagram.com"
UNIFIED_LOGIN_AUTH_URL = "https://www.facebook.com/dialog/oauth"
GRAPH_FACEBOOK_BASE = "https://graph.facebook.com"
GRAPH_FACEBOOK_VERSION = "v21.0"


def parse_permissions_list(raw_permissions: Any) -> List[str]:
    """
    Normalizes Meta Business Login permissions from string ('a,b'),
    list of strings (['a', 'b']), or {'data': [{'permission': 'a'}]}.
    """
    if not raw_permissions:
        return []
    if isinstance(raw_permissions, str):
        return [p.strip() for p in raw_permissions.split(",") if p.strip()]
    if isinstance(raw_permissions, dict) and isinstance(raw_permissions.get("data"), list):
        raw_permissions = raw_permissions["data"]
    if isinstance(raw_permissions, list):
        scopes: List[str] = []
        for item in raw_permissions:
            if isinstance(item, str) and item.strip():
                scopes.append(item.strip())
            elif isinstance(item, dict):
                perm = item.get("permission") or item.get("scope")
                if isinstance(perm, str) and perm.strip():
                    scopes.append(perm.strip())
        return scopes
    return []


def extract_short_lived_token_payload(payload: Any) -> Tuple[Optional[str], Optional[str], List[str]]:
    """
    Normalizes Meta /oauth/access_token payloads across both:
    - Business Login format: {'data': [{'access_token': ..., 'user_id': ..., 'permissions': ...}]}
    - Flat format: {'access_token': ..., 'user_id': ..., 'permissions': ...}
    """
    if not isinstance(payload, dict):
        return None, None, []
    entry: Any = payload
    if isinstance(payload.get("data"), list) and len(payload["data"]) > 0 and isinstance(payload["data"][0], dict):
        entry = payload["data"][0]

    token = entry.get("access_token")
    raw_user_id = entry.get("user_id")
    user_id = str(raw_user_id).strip() if raw_user_id is not None and str(raw_user_id).strip() else None
    permissions = parse_permissions_list(entry.get("permissions"))
    return token, user_id, permissions


def generate_oauth_state(
    db: Optional[Session] = None,
    browser_nonce: Optional[str] = None,
) -> str:
    """
    Generates a cryptographically secure random state value bound to 'instagram'
    and persists it to the database for multi-worker and restart resilience.
    """
    if db is not None:
        return create_oauth_state(db, platform="instagram", browser_nonce=browser_nonce)

    local_db = SessionLocal()
    try:
        return create_oauth_state(local_db, platform="instagram", browser_nonce=browser_nonce)
    finally:
        local_db.close()


def verify_and_consume_state(
    state: Optional[str],
    db: Optional[Session] = None,
    browser_nonce: Optional[str] = None,
) -> bool:
    """
    Atomically validates and consumes a single-use Instagram OAuth state from the database.
    """
    if db is not None:
        return consume_oauth_state(
            db,
            platform="instagram",
            state=state,
            browser_nonce=browser_nonce,
        )

    local_db = SessionLocal()
    try:
        return consume_oauth_state(
            local_db,
            platform="instagram",
            state=state,
            browser_nonce=browser_nonce,
        )
    finally:
        local_db.close()


def clean_authorization_code(code: str) -> str:
    """
    Instagram appends '#_' to the end of the authorization code in some browsers.
    This strips it cleanly.
    """
    if not code:
        return ""
    return code.split("#_")[0].strip()


DEFAULT_INSTAGRAM_REDIRECT_URI = "http://localhost:8000/api/v1/integrations/instagram/callback"
DEFAULT_INSTAGRAM_FRONTEND_REDIRECT_URL = "http://localhost:3000/integrations"
DEFAULT_INSTAGRAM_SCOPES = "instagram_business_basic,instagram_business_content_publish"


def is_valid_http_url(url: Optional[str]) -> bool:
    """Returns True if url is an absolute http(s) URL with a network host."""
    if not url or not isinstance(url, str):
        return False
    parsed = urllib.parse.urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)


def get_instagram_config() -> Tuple[str, str, str, str]:
    """
    Retrieves Instagram OAuth configuration from environment variables.
    Falls back to safe local defaults when redirect URLs are unset or empty strings
    (e.g., empty Docker Compose environment substitutions).
    Returns (app_id, app_secret, redirect_uri, frontend_redirect_url).
    """
    app_id = os.getenv("INSTAGRAM_APP_ID", "").strip()
    app_secret = os.getenv("INSTAGRAM_APP_SECRET", "").strip()
    redirect_uri = (
        os.getenv("INSTAGRAM_REDIRECT_URI", "").strip()
        or DEFAULT_INSTAGRAM_REDIRECT_URI
    )
    frontend_redirect_url = (
        os.getenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "").strip()
        or DEFAULT_INSTAGRAM_FRONTEND_REDIRECT_URL
    )

    return app_id, app_secret, redirect_uri, frontend_redirect_url


def get_instagram_config_id() -> str:
    """Returns Facebook Login for Business config_id for Instagram API with Unified Login."""
    return os.getenv("INSTAGRAM_CONFIG_ID", "").strip()


def is_unified_login_enabled() -> bool:
    """Returns True when Instagram API with Unified Login (config_id) is configured."""
    return bool(get_instagram_config_id())


def get_instagram_config_status() -> Dict[str, Any]:
    """
    Validates Instagram OAuth configuration and returns presence booleans
    without exposing secret credential values.
    """
    app_id, app_secret, redirect_uri, frontend_redirect_url = get_instagram_config()
    config_id = get_instagram_config_id()

    app_id_configured = bool(app_id)
    app_secret_configured = bool(app_secret)
    redirect_uri_configured = is_valid_http_url(redirect_uri)
    frontend_redirect_url_configured = is_valid_http_url(frontend_redirect_url)

    missing_fields: List[str] = []
    if not app_id_configured:
        missing_fields.append("INSTAGRAM_APP_ID")
    if not app_secret_configured:
        missing_fields.append("INSTAGRAM_APP_SECRET")
    if not redirect_uri_configured:
        missing_fields.append("INSTAGRAM_REDIRECT_URI")
    if not frontend_redirect_url_configured:
        missing_fields.append("INSTAGRAM_FRONTEND_REDIRECT_URL")

    return {
        "configured": len(missing_fields) == 0,
        "auth_mode": "unified_login" if config_id else "instagram_login",
        "config_id_configured": bool(config_id),
        "app_id_configured": app_id_configured,
        "app_secret_configured": app_secret_configured,
        "redirect_uri_configured": redirect_uri_configured,
        "frontend_redirect_url_configured": frontend_redirect_url_configured,
        "redirect_uri": redirect_uri if redirect_uri_configured else None,
        "frontend_redirect_url": (
            frontend_redirect_url if frontend_redirect_url_configured else None
        ),
        "missing_fields": missing_fields,
    }


def format_missing_config_message(missing_fields: List[str]) -> str:
    """Formats a user-friendly error message listing missing configuration keys."""
    if not missing_fields:
        return "Instagram OAuth configuration is valid."
    if len(missing_fields) == 1:
        joined = missing_fields[0]
    elif len(missing_fields) == 2:
        joined = f"{missing_fields[0]} and {missing_fields[1]}"
    else:
        joined = ", ".join(missing_fields[:-1]) + f", and {missing_fields[-1]}"
    return f"Instagram OAuth is not configured. Missing {joined}."


def build_authorization_url(state: str) -> str:
    """
    Constructs the official Meta/Instagram OAuth authorization URL.
    Uses Instagram API with Unified Login (Facebook Login for Business + config_id)
    when INSTAGRAM_CONFIG_ID is set, otherwise uses Business Login for Instagram.
    """
    app_id, _, redirect_uri, _ = get_instagram_config()
    if not app_id:
        raise ValueError("INSTAGRAM_APP_ID environment variable is missing.")

    config_id = get_instagram_config_id()
    if config_id:
        params = {
            "client_id": app_id,
            "config_id": config_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "override_default_response_type": "true",
            "state": state,
            "prompt": "login",
        }
        return f"{UNIFIED_LOGIN_AUTH_URL}?{urlencode(params)}"

    scopes = os.getenv("INSTAGRAM_SCOPES", "").strip() or DEFAULT_INSTAGRAM_SCOPES

    params = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": scopes,
        "state": state,
    }
    return f"{INSTAGRAM_AUTH_URL}?{urlencode(params)}"


async def exchange_code_for_short_lived_token(
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Exchanges an authorization code for a short-lived Instagram User Access Token.
    Endpoint: POST https://api.instagram.com/oauth/access_token
    """
    app_id, app_secret, redirect_uri, _ = get_instagram_config()
    if not app_id or not app_secret:
        raise ValueError("Instagram credentials (APP_ID or APP_SECRET) are missing.")

    cleaned_code = clean_authorization_code(code)
    data = {
        "client_id": app_id,
        "client_secret": app_secret,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
        "code": cleaned_code,
    }

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        resp = await c.post(
            INSTAGRAM_TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15.0,
        )
        if not resp.is_success:
            logger.error("Instagram token exchange returned HTTP %d", resp.status_code)
            raise httpx.HTTPStatusError(
                f"Instagram token exchange failed with HTTP {resp.status_code}",
                request=httpx.Request("POST", INSTAGRAM_TOKEN_URL),
                response=resp,
            )
        return resp.json()

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)


async def exchange_for_long_lived_token(
    short_lived_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Exchanges a short-lived User Access Token for a long-lived (60-day) User Access Token.
    Endpoint: GET https://graph.instagram.com/access_token
    """
    _, app_secret, _, _ = get_instagram_config()
    params = {
        "grant_type": "ig_exchange_token",
        "client_secret": app_secret,
        "access_token": short_lived_token,
    }

    url = f"{GRAPH_INSTAGRAM_BASE}/access_token"

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        resp = await c.get(url, params=params, timeout=15.0)
        if not resp.is_success:
            logger.warning(
                "Long-lived token exchange failed with HTTP %d. Will fall back to short-lived token.",
                resp.status_code,
            )
            return {}
        return resp.json()

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)


async def fetch_instagram_profile(
    access_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Retrieves user profile details (user_id, id, username, account_type) for the authorized user.
    Endpoint: GET https://graph.instagram.com/v21.0/me
    """
    url = f"{GRAPH_INSTAGRAM_BASE}/v21.0/me"
    params = {
        "fields": "user_id,id,username,account_type",
    }
    headers = {"Authorization": f"Bearer {access_token}"}

    def _unwrap(payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            return {}
        data_list = payload.get("data")
        if isinstance(data_list, list) and len(data_list) > 0 and isinstance(data_list[0], dict):
            return data_list[0]
        return payload

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        resp = await c.get(url, params=params, headers=headers, timeout=15.0)
        if not resp.is_success:
            # Try unversioned endpoint
            alt_url = f"{GRAPH_INSTAGRAM_BASE}/me"
            alt_resp = await c.get(alt_url, params=params, headers=headers, timeout=15.0)
            if not alt_resp.is_success:
                logger.warning("Could not fetch Instagram profile info: HTTP %d", alt_resp.status_code)
                return {}
            return _unwrap(alt_resp.json())
        return _unwrap(resp.json())

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)


async def refresh_long_lived_token(
    long_lived_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Refreshes an unexpired long-lived access token, resetting its validity for another 60 days.
    Endpoint: GET https://graph.instagram.com/refresh_access_token
    """
    url = f"{GRAPH_INSTAGRAM_BASE}/refresh_access_token"
    params = {
        "grant_type": "ig_refresh_token",
        "access_token": long_lived_token,
    }

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        resp = await c.get(url, params=params, timeout=15.0)
        if not resp.is_success:
            raise httpx.HTTPStatusError(
                f"Token refresh failed with HTTP {resp.status_code}",
                request=httpx.Request("GET", url),
                response=resp,
            )
        return resp.json()

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)


async def exchange_unified_code_for_token(
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Exchanges an authorization code for a Business Integration System User Access Token
    under Instagram API with Unified Login (Facebook Login for Business).
    Endpoint: POST https://graph.facebook.com/v21.0/oauth/access_token
    """
    app_id, app_secret, redirect_uri, _ = get_instagram_config()
    if not app_id or not app_secret:
        raise ValueError("Instagram credentials (APP_ID or APP_SECRET) are missing.")

    cleaned_code = clean_authorization_code(code)
    url = f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}/oauth/access_token"
    form_data = {
        "client_id": app_id,
        "client_secret": app_secret,
        "redirect_uri": redirect_uri,
        "code": cleaned_code,
    }

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        resp = await c.post(
            url,
            data=form_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15.0,
        )
        if not resp.is_success:
            logger.error("Unified Login token exchange returned HTTP %d", resp.status_code)
            raise httpx.HTTPStatusError(
                f"Unified Login token exchange failed with HTTP {resp.status_code}",
                request=httpx.Request("POST", url),
                response=resp,
            )
        return resp.json()

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)


async def fetch_unified_instagram_accounts(
    access_token: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Retrieves assigned Instagram professional accounts, client_business_id, and granted
    permissions for an Instagram API with Unified Login Business Integration System User
    Access Token (BISU / SUAT).
    """
    base = f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}"
    auth_headers = {"Authorization": f"Bearer {access_token}"}
    app_id, app_secret, _, _ = get_instagram_config()

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        accounts_resp = await c.get(
            f"{base}/me/assigned_instagram_accounts",
            params={"fields": "id,username"},
            headers=auth_headers,
            timeout=15.0,
        )
        accounts: List[Dict[str, Any]] = []
        if accounts_resp.is_success:
            accounts_payload = accounts_resp.json()
            if isinstance(accounts_payload, dict) and isinstance(accounts_payload.get("data"), list):
                accounts = [a for a in accounts_payload["data"] if isinstance(a, dict) and a.get("id")]
        else:
            logger.warning(
                "Could not fetch assigned_instagram_accounts: HTTP %d",
                accounts_resp.status_code,
            )

        client_business_id: Optional[str] = None
        me_resp = await c.get(
            f"{base}/me",
            params={"fields": "client_business_id"},
            headers=auth_headers,
            timeout=15.0,
        )
        if me_resp.is_success:
            me_payload = me_resp.json()
            if isinstance(me_payload, dict) and me_payload.get("client_business_id"):
                client_business_id = str(me_payload["client_business_id"])

        granted_scopes: List[str] = []
        # Prefer /debug_token with App Access Token for Business Integration System User tokens.
        if app_id and app_secret:
            debug_resp = await c.get(
                f"{base}/debug_token",
                params={"input_token": access_token},
                headers={"Authorization": f"Bearer {app_id}|{app_secret}"},
                timeout=15.0,
            )
            if debug_resp.is_success:
                debug_payload = debug_resp.json()
                debug_data = debug_payload.get("data") if isinstance(debug_payload, dict) else None
                if isinstance(debug_data, dict) and debug_data.get("is_valid") is not False:
                    raw_scopes = debug_data.get("scopes")
                    if isinstance(raw_scopes, list):
                        for s in raw_scopes:
                            if isinstance(s, str) and s.strip() and s.strip() not in granted_scopes:
                                granted_scopes.append(s.strip())
                    raw_granular = debug_data.get("granular_scopes")
                    if isinstance(raw_granular, list):
                        for item in raw_granular:
                            if isinstance(item, dict):
                                sc = item.get("scope")
                                if isinstance(sc, str) and sc.strip() and sc.strip() not in granted_scopes:
                                    granted_scopes.append(sc.strip())

        if not granted_scopes:
            perms_resp = await c.get(
                f"{base}/me/permissions",
                headers=auth_headers,
                timeout=15.0,
            )
            if perms_resp.is_success:
                perms_payload = perms_resp.json()
                if isinstance(perms_payload, dict) and isinstance(perms_payload.get("data"), list):
                    for item in perms_payload["data"]:
                        if (
                            isinstance(item, dict)
                            and item.get("status") == "granted"
                            and isinstance(item.get("permission"), str)
                        ):
                            perm_name = item["permission"].strip()
                            if perm_name and perm_name not in granted_scopes:
                                granted_scopes.append(perm_name)

        return {
            "accounts": accounts,
            "client_business_id": client_business_id,
            "granted_scopes": granted_scopes,
        }

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)

