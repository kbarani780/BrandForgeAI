"""
BrandForge AI — Facebook Login OAuth & Page Discovery Service.

Implements the server-side Facebook OAuth 2.0 flow for connecting Facebook Pages:
1. Configuration & Redirect URI validation (supports Facebook Login for Business
   config_id flow as well as standard Facebook Login scope flow).
2. Cryptographically secure authorization URL construction.
3. Authorization code exchange (with `#_` suffix cleanup and optional long-lived
   User token exchange via fb_exchange_token).
4. Token & granted-permission verification (pages_show_list, pages_read_engagement,
   pages_manage_posts).
5. Page discovery via Graph API /me/accounts (and /me/assigned_pages fallback for
   System User tokens).
6. Short-lived, single-use, Fernet-encrypted pending Page selection store so tokens
   are never exposed to the frontend or logged.
"""

import hashlib
import json
import logging
import os
import secrets
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import httpx

from app.services.crypto import decrypt_token, encrypt_token
from app.services.facebook_page import (
    GRAPH_FACEBOOK_BASE,
    GRAPH_FACEBOOK_VERSION,
    REQUIRED_FACEBOOK_PAGE_PERMISSIONS,
    REQUIRED_PAGE_TASKS,
    get_facebook_app_credentials,
)
from app.services.instagram_oauth import (
    clean_authorization_code,
    is_valid_http_url,
    parse_permissions_list,
)
from app.services.log_security import redact_sensitive_text, sanitize_exception_message

logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

FACEBOOK_OAUTH_DIALOG_URL = f"https://www.facebook.com/{GRAPH_FACEBOOK_VERSION}/dialog/oauth"
DEFAULT_FACEBOOK_REDIRECT_URI = "http://localhost:8000/api/v1/integrations/facebook/callback"
DEFAULT_FACEBOOK_FRONTEND_REDIRECT_URL = "http://localhost:3000/integrations"
DEFAULT_FACEBOOK_SCOPES = ",".join(REQUIRED_FACEBOOK_PAGE_PERMISSIONS)
PENDING_SESSION_TTL_SECONDS = 600  # 10 minutes
_PENDING_SESSION_DIR_ENV = "FACEBOOK_OAUTH_SESSION_DIR"


class FacebookOAuthError(ValueError):
    """Raised when Facebook OAuth configuration, exchange, or Page discovery fails."""


def get_facebook_oauth_config() -> Tuple[str, str, str, str]:
    """
    Retrieves Facebook OAuth credentials and URLs from environment variables.
    Falls back to INSTAGRAM_APP_ID / INSTAGRAM_APP_SECRET when sharing the same Meta App,
    and uses safe localhost defaults for callback/frontend URLs when unset.
    Returns (app_id, app_secret, redirect_uri, frontend_redirect_url).
    """
    app_id, app_secret = get_facebook_app_credentials()
    redirect_uri = (
        os.getenv("FACEBOOK_REDIRECT_URI", "").strip()
        or DEFAULT_FACEBOOK_REDIRECT_URI
    )
    frontend_redirect_url = (
        os.getenv("FACEBOOK_FRONTEND_REDIRECT_URL", "").strip()
        or os.getenv("INSTAGRAM_FRONTEND_REDIRECT_URL", "").strip()
        or DEFAULT_FACEBOOK_FRONTEND_REDIRECT_URL
    )
    return app_id, app_secret, redirect_uri, frontend_redirect_url


def get_facebook_config_id() -> str:
    """Returns optional Facebook Login for Business Configuration ID for Pages."""
    return os.getenv("FACEBOOK_CONFIG_ID", "").strip()


def get_facebook_scopes() -> str:
    """Returns requested Facebook OAuth scopes string."""
    return os.getenv("FACEBOOK_SCOPES", "").strip() or DEFAULT_FACEBOOK_SCOPES


def get_facebook_oauth_config_status() -> Dict[str, Any]:
    """Safely reports Facebook OAuth configuration status without exposing secrets."""
    app_id, app_secret, redirect_uri, frontend_redirect_url = get_facebook_oauth_config()
    config_id = get_facebook_config_id()

    app_id_configured = bool(app_id)
    app_secret_configured = bool(app_secret)
    redirect_uri_configured = is_valid_http_url(redirect_uri)
    frontend_redirect_url_configured = is_valid_http_url(frontend_redirect_url)

    missing_fields: List[str] = []
    if not app_id_configured:
        missing_fields.append("FACEBOOK_APP_ID (or INSTAGRAM_APP_ID)")
    if not app_secret_configured:
        missing_fields.append("FACEBOOK_APP_SECRET (or INSTAGRAM_APP_SECRET)")
    if not redirect_uri_configured:
        missing_fields.append("FACEBOOK_REDIRECT_URI")
    if not frontend_redirect_url_configured:
        missing_fields.append("FACEBOOK_FRONTEND_REDIRECT_URL")

    return {
        "configured": len(missing_fields) == 0,
        "auth_mode": "facebook_login_for_business" if config_id else "facebook_oauth_scope",
        "config_id_configured": bool(config_id),
        "app_id_configured": app_id_configured,
        "app_secret_configured": app_secret_configured,
        "redirect_uri_configured": redirect_uri_configured,
        "frontend_redirect_url_configured": frontend_redirect_url_configured,
        "redirect_uri": redirect_uri if redirect_uri_configured else None,
        "frontend_redirect_url": (
            frontend_redirect_url if frontend_redirect_url_configured else None
        ),
        "graph_api_version": GRAPH_FACEBOOK_VERSION,
        "required_permissions": list(REQUIRED_FACEBOOK_PAGE_PERMISSIONS),
        "missing_fields": missing_fields,
    }


def format_missing_facebook_config_message(missing_fields: List[str]) -> str:
    """Formats a clear user-facing error for missing Facebook OAuth settings."""
    if not missing_fields:
        return "Facebook OAuth configuration is valid."
    if len(missing_fields) == 1:
        joined = missing_fields[0]
    elif len(missing_fields) == 2:
        joined = f"{missing_fields[0]} and {missing_fields[1]}"
    else:
        joined = ", ".join(missing_fields[:-1]) + f", and {missing_fields[-1]}"
    return f"Facebook OAuth is not configured. Missing {joined}."


def build_facebook_authorization_url(state: str) -> str:
    """
    Constructs the official Meta Facebook Login OAuth authorization URL.
    - When FACEBOOK_CONFIG_ID is set, uses Facebook Login for Business configuration
      mode (config_id + response_type=code + override_default_response_type=true)
      without conflicting scope parameters.
    - Otherwise uses standard scope-based Facebook OAuth requesting the required
      Page permissions with auth_type=rerequest.
    """
    if not state or not isinstance(state, str) or not state.strip():
        raise ValueError("A non-empty CSRF state token is required.")

    app_id, _, redirect_uri, _ = get_facebook_oauth_config()
    if not app_id:
        raise ValueError("Meta App ID (FACEBOOK_APP_ID / INSTAGRAM_APP_ID) is missing.")
    if not is_valid_http_url(redirect_uri):
        raise ValueError("FACEBOOK_REDIRECT_URI must be a valid http(s) URL.")

    config_id = get_facebook_config_id()
    if config_id:
        params = {
            "client_id": app_id,
            "config_id": config_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "override_default_response_type": "true",
            "state": state,
        }
        return f"{FACEBOOK_OAUTH_DIALOG_URL}?{urlencode(params)}"

    params = {
        "client_id": app_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": get_facebook_scopes(),
        "auth_type": "rerequest",
        "state": state,
    }
    return f"{FACEBOOK_OAUTH_DIALOG_URL}?{urlencode(params)}"


def _extract_graph_error_msg(resp: httpx.Response, fallback: str) -> str:
    msg = fallback
    try:
        payload = resp.json()
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            raw = payload["error"].get("message")
            if isinstance(raw, str) and raw.strip():
                msg = raw.strip()
    except Exception:
        pass
    return redact_sensitive_text(msg)


async def _exchange_for_long_lived_user_token(
    client: httpx.AsyncClient,
    app_id: str,
    app_secret: str,
    short_lived_token: str,
) -> Tuple[str, Optional[int]]:
    """
    Upgrades a short-lived User Access Token to a 60-day long-lived User Access Token.
    Long-lived User tokens also mint non-expiring Page Access Tokens via /me/accounts.
    """
    url = f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}/oauth/access_token"
    try:
        resp = await client.post(
            url,
            data={
                "grant_type": "fb_exchange_token",
                "client_id": app_id,
                "client_secret": app_secret,
                "fb_exchange_token": short_lived_token,
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            timeout=15.0,
        )
        if resp.is_success:
            payload = resp.json()
            if isinstance(payload, dict) and isinstance(payload.get("access_token"), str):
                token = payload["access_token"].strip()
                if token:
                    return token, payload.get("expires_in")
    except Exception as exc:
        logger.warning(
            "Long-lived Facebook User token exchange failed; continuing with initial token: %s",
            sanitize_exception_message(exc),
        )
    return short_lived_token, None


async def _inspect_user_or_system_token(
    client: httpx.AsyncClient,
    app_id: str,
    app_secret: str,
    access_token: str,
) -> Tuple[str, List[str], List[str], Dict[str, List[str]]]:
    """
    Verifies an OAuth User or Business Integration System User token via /debug_token
    (and /me/permissions fallback) and confirms all required Page permissions were granted.
    Returns (token_type, granted_scopes, declined_scopes, granular_target_map).
    """
    base = f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}"
    try:
        dbg_resp = await client.get(
            f"{base}/debug_token",
            params={"input_token": access_token},
            headers={"Authorization": f"Bearer {app_id}|{app_secret}"},
            timeout=15.0,
        )
    except Exception as exc:
        raise FacebookOAuthError(
            f"Unable to inspect Facebook OAuth token with Meta ({sanitize_exception_message(exc)})."
        )

    if not dbg_resp.is_success:
        err = _extract_graph_error_msg(dbg_resp, f"HTTP {dbg_resp.status_code}")
        raise FacebookOAuthError(f"Facebook token inspection failed: {err}")

    dbg_payload = dbg_resp.json()
    dbg_data = dbg_payload.get("data") if isinstance(dbg_payload, dict) else None
    if not isinstance(dbg_data, dict) or dbg_data.get("is_valid") is not True:
        raise FacebookOAuthError("Facebook OAuth returned an invalid or expired token. Please try connecting again.")

    dbg_app_id = dbg_data.get("app_id")
    if dbg_app_id is not None and str(dbg_app_id).strip() and str(dbg_app_id).strip() != app_id:
        raise FacebookOAuthError("Returned Facebook token does not match the configured Meta App ID.")

    token_type = str(dbg_data.get("type") or "USER").strip().upper()
    granted_scopes: List[str] = []
    for s in parse_permissions_list(dbg_data.get("scopes")):
        if s not in granted_scopes:
            granted_scopes.append(s)

    granular_target_map: Dict[str, List[str]] = {}
    raw_granular = dbg_data.get("granular_scopes")
    if isinstance(raw_granular, list):
        for item in raw_granular:
            if isinstance(item, dict):
                sc = item.get("scope")
                if isinstance(sc, str) and sc.strip():
                    sc_clean = sc.strip()
                    if sc_clean not in granted_scopes:
                        granted_scopes.append(sc_clean)
                    raw_targets = item.get("target_ids")
                    if isinstance(raw_targets, list) and len(raw_targets) > 0:
                        cleaned_targets = [str(t).strip() for t in raw_targets if t is not None and str(t).strip()]
                        if cleaned_targets:
                            granular_target_map[sc_clean] = cleaned_targets

    declined_scopes: List[str] = []
    try:
        perms_resp = await client.get(
            f"{base}/me/permissions",
            headers={"Authorization": f"Bearer {access_token}"},
            timeout=15.0,
        )
        if perms_resp.is_success:
            perms_payload = perms_resp.json()
            if isinstance(perms_payload, dict) and isinstance(perms_payload.get("data"), list):
                for entry in perms_payload["data"]:
                    if not isinstance(entry, dict):
                        continue
                    perm = entry.get("permission")
                    perm_status = str(entry.get("status") or "").strip().lower()
                    if not isinstance(perm, str) or not perm.strip():
                        continue
                    perm_clean = perm.strip()
                    if perm_status == "granted":
                        if perm_clean not in granted_scopes:
                            granted_scopes.append(perm_clean)
                    elif perm_status == "declined":
                        if perm_clean in granted_scopes:
                            granted_scopes.remove(perm_clean)
                        if perm_clean not in declined_scopes:
                            declined_scopes.append(perm_clean)
    except Exception as exc:
        logger.warning(
            "Could not query /me/permissions during Facebook OAuth: %s",
            sanitize_exception_message(exc),
        )

    missing = [p for p in REQUIRED_FACEBOOK_PAGE_PERMISSIONS if p not in granted_scopes]
    if missing:
        declined_required = [p for p in missing if p in declined_scopes]
        detail_suffix = (
            f" (declined: {', '.join(declined_required)})"
            if declined_required
            else ""
        )
        raise FacebookOAuthError(
            "Facebook authorization did not grant all required permissions: "
            f"{', '.join(missing)}{detail_suffix}. Please approve all requested Page permissions when connecting."
        )

    return token_type, granted_scopes, declined_scopes, granular_target_map


async def exchange_facebook_code_for_token(
    code: str,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Exchanges a Facebook OAuth authorization code for an access token server-side,
    upgrades short-lived User tokens when applicable, and verifies granted scopes.
    """
    app_id, app_secret, redirect_uri, _ = get_facebook_oauth_config()
    if not app_id or not app_secret:
        raise FacebookOAuthError("Meta App credentials are missing on the backend.")

    cleaned_code = clean_authorization_code(code)
    if not cleaned_code:
        raise FacebookOAuthError("Missing authorization code from Facebook.")

    token_url = f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}/oauth/access_token"
    form_data = {
        "client_id": app_id,
        "client_secret": app_secret,
        "redirect_uri": redirect_uri,
        "code": cleaned_code,
    }

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        try:
            resp = await c.post(
                token_url,
                data=form_data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                timeout=15.0,
            )
        except Exception as exc:
            raise FacebookOAuthError(
                f"Failed to contact Meta token exchange endpoint ({sanitize_exception_message(exc)})."
            )

        if not resp.is_success:
            err = _extract_graph_error_msg(resp, f"HTTP {resp.status_code}")
            logger.error("Facebook OAuth token exchange failed (HTTP %d): %s", resp.status_code, err)
            raise FacebookOAuthError(
                f"Failed to exchange Facebook authorization code: {err}"
            )

        payload = resp.json()
        raw_token = payload.get("access_token") if isinstance(payload, dict) else None
        if not isinstance(raw_token, str) or not raw_token.strip():
            raise FacebookOAuthError("Meta token exchange did not return an access token.")

        access_token = raw_token.strip()
        token_type, granted_scopes, declined_scopes, granular_target_map = await _inspect_user_or_system_token(
            c, app_id, app_secret, access_token
        )

        # Upgrade standard User tokens to long-lived User tokens so /me/accounts emits durable Page tokens.
        if token_type == "USER":
            upgraded_token, _ = await _exchange_for_long_lived_user_token(
                c, app_id, app_secret, access_token
            )
            access_token = upgraded_token

        return {
            "access_token": access_token,
            "token_type": token_type,
            "granted_scopes": granted_scopes,
            "declined_scopes": declined_scopes,
            "granular_target_map": granular_target_map,
        }

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)


def _normalize_page_record(raw: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    raw_id = raw.get("id")
    page_id = str(raw_id).strip() if raw_id is not None else ""
    if not page_id or not page_id.isdigit():
        return None

    page_name = str(raw.get("name") or f"Facebook Page ({page_id})").strip()
    page_token = raw.get("access_token")
    clean_page_token = page_token.strip() if isinstance(page_token, str) and page_token.strip() else None

    raw_tasks = raw.get("tasks")
    tasks: List[str] = []
    if isinstance(raw_tasks, list):
        tasks = [str(t).strip().upper() for t in raw_tasks if str(t).strip()]

    raw_link = raw.get("link")
    profile_url = (
        str(raw_link).strip()
        if isinstance(raw_link, str) and raw_link.strip()
        else f"https://www.facebook.com/{page_id}"
    )

    avatar_url: Optional[str] = None
    picture = raw.get("picture")
    if isinstance(picture, dict):
        pic_data = picture.get("data")
        if isinstance(pic_data, dict) and isinstance(pic_data.get("url"), str):
            avatar_url = pic_data["url"].strip() or None

    eligible = True
    ineligible_reason: Optional[str] = None
    if not clean_page_token:
        eligible = False
        ineligible_reason = "Meta did not return a Page Access Token for this Page."
    elif tasks and not any(t in tasks for t in REQUIRED_PAGE_TASKS):
        eligible = False
        ineligible_reason = "Account lacks CREATE_CONTENT or MANAGE task access on this Page."

    return {
        "page_id": page_id,
        "page_name": page_name,
        "access_token": clean_page_token,
        "tasks": tasks,
        "profile_url": profile_url,
        "avatar_url": avatar_url,
        "eligible": eligible,
        "ineligible_reason": ineligible_reason,
    }


async def fetch_authorized_facebook_pages(
    access_token: str,
    token_type: str = "USER",
    granular_target_map: Optional[Dict[str, List[str]]] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> List[Dict[str, Any]]:
    """
    Discovers Facebook Pages accessible to the authorized User or System User token.
    Uses GET /me/accounts (and /me/assigned_pages fallback for SYSTEM_USER tokens).
    Returns normalized Page dicts (including server-side Page Access Tokens).
    """
    base = f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}"
    auth_headers = {"Authorization": f"Bearer {access_token}"}
    fields = "id,name,access_token,tasks,link,picture{url}"

    async def _fetch_paginated(c: httpx.AsyncClient, endpoint: str) -> List[Dict[str, Any]]:
        collected: List[Dict[str, Any]] = []
        next_url: Optional[str] = f"{base}/{endpoint}"
        next_params: Optional[Dict[str, str]] = {"fields": fields, "limit": "100"}
        hops = 0

        while next_url and hops < 5:
            hops += 1
            resp = await c.get(next_url, params=next_params, headers=auth_headers, timeout=15.0)
            if not resp.is_success:
                err = _extract_graph_error_msg(resp, f"HTTP {resp.status_code}")
                raise FacebookOAuthError(f"Failed to retrieve Facebook Pages from Meta: {err}")

            payload = resp.json()
            data_list = payload.get("data") if isinstance(payload, dict) else None
            if isinstance(data_list, list):
                for item in data_list:
                    if isinstance(item, dict):
                        collected.append(item)

            paging = payload.get("paging") if isinstance(payload, dict) else None
            candidate_next = paging.get("next") if isinstance(paging, dict) else None
            if isinstance(candidate_next, str) and candidate_next.startswith("https://graph.facebook.com/"):
                next_url = candidate_next
                next_params = None  # paging.next already includes query params
            else:
                next_url = None

        return collected

    async def _execute(c: httpx.AsyncClient) -> List[Dict[str, Any]]:
        raw_pages: List[Dict[str, Any]] = []
        accounts_error: Optional[FacebookOAuthError] = None
        try:
            raw_pages = await _fetch_paginated(c, "me/accounts")
        except FacebookOAuthError as exc:
            if token_type != "SYSTEM_USER":
                raise
            accounts_error = exc

        if not raw_pages and token_type == "SYSTEM_USER":
            try:
                raw_pages = await _fetch_paginated(c, "me/assigned_pages")
            except FacebookOAuthError as assigned_exc:
                if accounts_error is not None:
                    raise assigned_exc
                raw_pages = []
            if not raw_pages and accounts_error is not None:
                raise accounts_error

        pages: List[Dict[str, Any]] = []
        seen_ids: set[str] = set()
        for raw in raw_pages:
            # For assigned_pages responses that omit access_token, attempt direct Page field lookup.
            if isinstance(raw, dict) and raw.get("id") and not raw.get("access_token"):
                pid = str(raw["id"]).strip()
                if pid.isdigit():
                    try:
                        p_resp = await c.get(
                            f"{base}/{pid}",
                            params={"fields": fields},
                            headers=auth_headers,
                            timeout=15.0,
                        )
                        if p_resp.is_success and isinstance(p_resp.json(), dict):
                            raw = p_resp.json()
                    except Exception:
                        pass

            normalized = _normalize_page_record(raw)
            if normalized and normalized["page_id"] not in seen_ids:
                if normalized["eligible"] and granular_target_map:
                    excluded_perms = [
                        perm
                        for perm in REQUIRED_FACEBOOK_PAGE_PERMISSIONS
                        if granular_target_map.get(perm)
                        and normalized["page_id"] not in granular_target_map[perm]
                    ]
                    if excluded_perms:
                        normalized["eligible"] = False
                        normalized["ineligible_reason"] = (
                            "Page asset is excluded from granular OAuth permission access for: "
                            f"{', '.join(excluded_perms)}. Select this Page during authorization and retry."
                        )
                seen_ids.add(normalized["page_id"])
                pages.append(normalized)

        if not pages:
            raise FacebookOAuthError(
                "No Facebook Pages were returned for this account. Ensure you administer at least one "
                "Facebook Page and granted Page access during authorization."
            )

        return pages

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)


# ---------------------------------------------------------------------------
# Short-lived, Single-use, Fernet-encrypted Pending Page Selection Store
# ---------------------------------------------------------------------------

def _get_pending_sessions_dir() -> Path:
    configured = os.getenv(_PENDING_SESSION_DIR_ENV, "").strip()
    base = Path(configured) if configured else Path(tempfile.gettempdir()) / "brandforge_fb_oauth_sessions"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _session_file_path(session_id: str) -> Path:
    digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()
    return _get_pending_sessions_dir() / f"{digest}.enc"


def cleanup_expired_pending_sessions(now: Optional[datetime] = None) -> int:
    """Removes expired pending OAuth Page selection files."""
    cutoff = now or datetime.now(timezone.utc)
    removed = 0
    sessions_dir = _get_pending_sessions_dir()
    for path in sessions_dir.glob("*.enc"):
        try:
            encrypted = path.read_text(encoding="utf-8")
            data = json.loads(decrypt_token(encrypted))
            exp_raw = data.get("expires_at")
            exp_dt = datetime.fromisoformat(exp_raw) if isinstance(exp_raw, str) else None
            if exp_dt is None or exp_dt <= cutoff:
                path.unlink(missing_ok=True)
                removed += 1
        except Exception:
            path.unlink(missing_ok=True)
            removed += 1
    return removed


def create_pending_page_session(
    pages: List[Dict[str, Any]],
    granted_scopes: List[str],
    token_type: str,
    ttl_seconds: int = PENDING_SESSION_TTL_SECONDS,
) -> str:
    """
    Encrypts discovered Page records (including candidate Page Access Tokens) with Fernet
    under an unguessable opaque session_id for 10 minutes so tokens never leave the backend.
    """
    now = datetime.now(timezone.utc)
    cleanup_expired_pending_sessions(now=now)

    session_id = secrets.token_urlsafe(32)
    expires_at = now + timedelta(seconds=ttl_seconds)
    payload = {
        "session_id": session_id,
        "created_at": now.isoformat(),
        "expires_at": expires_at.isoformat(),
        "token_type": token_type,
        "granted_scopes": list(granted_scopes),
        "pages": pages,
    }
    encrypted = encrypt_token(json.dumps(payload))
    path = _session_file_path(session_id)
    path.write_text(encrypted, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return session_id


def to_public_page_option(page: Dict[str, Any]) -> Dict[str, Any]:
    """Strips access_token from a discovered Page record before sending to the frontend."""
    return {
        "page_id": page["page_id"],
        "page_name": page["page_name"],
        "profile_url": page.get("profile_url"),
        "avatar_url": page.get("avatar_url"),
        "tasks": list(page.get("tasks") or []),
        "eligible": bool(page.get("eligible", False)),
        "ineligible_reason": page.get("ineligible_reason"),
    }


def get_pending_page_session(session_id: Optional[str]) -> Optional[Dict[str, Any]]:
    """
    Loads and decrypts an active pending OAuth Page selection session.
    Deletes and returns None if missing, invalid, tampered, or expired.
    """
    if not session_id or not isinstance(session_id, str) or len(session_id.strip()) < 16:
        return None

    clean_id = session_id.strip()
    path = _session_file_path(clean_id)
    if not path.exists():
        return None

    try:
        encrypted = path.read_text(encoding="utf-8")
        data = json.loads(decrypt_token(encrypted))
    except Exception:
        path.unlink(missing_ok=True)
        return None

    if not isinstance(data, dict) or data.get("session_id") != clean_id:
        path.unlink(missing_ok=True)
        return None

    exp_raw = data.get("expires_at")
    try:
        exp_dt = datetime.fromisoformat(exp_raw)
        if exp_dt.tzinfo is None:
            exp_dt = exp_dt.replace(tzinfo=timezone.utc)
    except Exception:
        path.unlink(missing_ok=True)
        return None

    if exp_dt <= datetime.now(timezone.utc):
        path.unlink(missing_ok=True)
        return None

    return data


def delete_pending_page_session(session_id: Optional[str]) -> bool:
    """Deletes a pending Page selection session (single-use consumption or cancel)."""
    if not session_id or not isinstance(session_id, str) or len(session_id.strip()) < 16:
        return False
    path = _session_file_path(session_id.strip())
    if path.exists():
        path.unlink(missing_ok=True)
        return True
    return False
