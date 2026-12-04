"""
BrandForge AI — Facebook Page Connection Verification Service.

Verifies a candidate Facebook Page ID and Page Access Token against Meta Graph API
before persisting encrypted credentials and marking the account publishing-ready.
Never logs or returns raw access tokens or App Secrets.
"""

import logging
import os
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.services.log_security import redact_sensitive_text, sanitize_exception_message

logger = logging.getLogger(__name__)

GRAPH_FACEBOOK_BASE = "https://graph.facebook.com"
GRAPH_FACEBOOK_VERSION = "v21.0"

REQUIRED_FACEBOOK_PAGE_PERMISSIONS: Tuple[str, ...] = (
    "pages_manage_posts",
    "pages_read_engagement",
    "pages_show_list",
)
REQUIRED_PAGE_TASKS: Tuple[str, ...] = ("CREATE_CONTENT", "MANAGE")


class FacebookVerificationError(ValueError):
    """Raised when Facebook Page token, identity, or permission verification fails."""


def get_facebook_app_credentials() -> Tuple[str, str]:
    """
    Retrieves Meta App ID and App Secret for token inspection (/debug_token),
    preferring FACEBOOK_APP_* and falling back to INSTAGRAM_APP_* for unified Meta apps.
    """
    app_id = (
        os.getenv("FACEBOOK_APP_ID", "").strip()
        or os.getenv("INSTAGRAM_APP_ID", "").strip()
    )
    app_secret = (
        os.getenv("FACEBOOK_APP_SECRET", "").strip()
        or os.getenv("INSTAGRAM_APP_SECRET", "").strip()
    )
    return app_id, app_secret


def get_facebook_config_status() -> Dict[str, Any]:
    """Safely reports Facebook integration configuration status without exposing secrets."""
    app_id, app_secret = get_facebook_app_credentials()
    return {
        "app_id_configured": bool(app_id),
        "app_secret_configured": bool(app_secret),
        "graph_api_version": GRAPH_FACEBOOK_VERSION,
        "required_permissions": list(REQUIRED_FACEBOOK_PAGE_PERMISSIONS),
    }


def _extract_graph_error(resp: httpx.Response, fallback: str) -> str:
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


def _extract_graph_error_details(resp: httpx.Response, fallback: str) -> Tuple[Optional[int], str]:
    msg = _extract_graph_error(resp, fallback)
    code: Optional[int] = None
    try:
        payload = resp.json()
        if isinstance(payload, dict) and isinstance(payload.get("error"), dict):
            raw_code = payload["error"].get("code")
            if isinstance(raw_code, int):
                code = raw_code
    except Exception:
        pass
    return code, msg


def _inspect_debug_scopes(debug_data: Dict[str, Any], page_id: str) -> Tuple[List[str], List[str]]:
    """
    Collects granted scopes from /debug_token and identifies scopes excluded by
    granular target_ids when Meta restricts a permission to specific Page IDs.
    Returns (granted_scopes, excluded_by_target_scopes).
    """
    granted: List[str] = []
    excluded_by_target: set[str] = set()

    raw_granular = debug_data.get("granular_scopes")
    if isinstance(raw_granular, list):
        for entry in raw_granular:
            if not isinstance(entry, dict):
                continue
            scope_name = entry.get("scope")
            if not isinstance(scope_name, str) or not scope_name.strip():
                continue
            scope_name = scope_name.strip()
            target_ids = entry.get("target_ids")
            if isinstance(target_ids, list) and len(target_ids) > 0:
                str_targets = {str(t).strip() for t in target_ids if t is not None}
                if page_id not in str_targets:
                    excluded_by_target.add(scope_name)
                    continue
            if scope_name not in granted:
                granted.append(scope_name)

    raw_scopes = debug_data.get("scopes")
    if isinstance(raw_scopes, list):
        for s in raw_scopes:
            if not isinstance(s, str) or not s.strip():
                continue
            s_clean = s.strip()
            if s_clean in excluded_by_target:
                continue
            if s_clean not in granted:
                granted.append(s_clean)

    return granted, sorted(excluded_by_target)


def _extract_debug_scopes(debug_data: Dict[str, Any], page_id: str) -> List[str]:
    """
    Collects granted scopes from /debug_token, enforcing granular target_ids
    when Meta restricts a permission to specific Page IDs.
    """
    granted, _ = _inspect_debug_scopes(debug_data, page_id)
    return granted


async def verify_facebook_page_connection(
    page_id: str,
    page_access_token: str,
    expected_page_name: Optional[str] = None,
    expected_page_tasks: Optional[List[str]] = None,
    client: Optional[httpx.AsyncClient] = None,
) -> Dict[str, Any]:
    """
    Verifies a Facebook Page Access Token and Page ID via Meta Graph API v21.0:
    1. Validates token via GET /debug_token (is_valid, type == PAGE, app_id, profile_id, expiry, scopes).
    2. Confirms token identity via GET /me?fields=id,name matches the requested Page ID.
    3. Confirms Page metadata via GET /{page_id}?fields=id,name,link and validates Page tasks if available.
    4. Confirms Page-owned content read access via GET /{page_id}/published_posts?fields=id&limit=1.
    """
    clean_page_id = (page_id or "").strip()
    clean_token = (page_access_token or "").strip()

    if not clean_page_id or not clean_page_id.isdigit():
        raise FacebookVerificationError(
            "Invalid Facebook Page ID. Enter the numeric Facebook Page ID (for example, 1467515493105802), not a placeholder."
        )
    if not clean_token or len(clean_token) < 10:
        raise FacebookVerificationError(
            "Invalid Facebook Page Access Token. Provide a valid Page Access Token generated from Meta."
        )

    app_id, app_secret = get_facebook_app_credentials()
    if not app_id or not app_secret:
        raise FacebookVerificationError(
            "Meta App credentials (INSTAGRAM_APP_ID/INSTAGRAM_APP_SECRET or FACEBOOK_APP_ID/FACEBOOK_APP_SECRET) "
            "must be configured on the server to verify Facebook Page tokens."
        )

    base = f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}"
    auth_headers = {"Authorization": f"Bearer {clean_token}"}

    async def _execute(c: httpx.AsyncClient) -> Dict[str, Any]:
        granted_scopes: List[str] = []
        token_type = "PAGE"
        expires_at_dt: Optional[datetime] = None

        # 1. Token inspection via /debug_token (requires Meta App credentials)
        try:
            dbg_resp = await c.get(
                f"{base}/debug_token",
                params={"input_token": clean_token},
                headers={"Authorization": f"Bearer {app_id}|{app_secret}"},
                timeout=15.0,
            )
        except Exception as exc:
            raise FacebookVerificationError(
                f"Unable to verify Facebook token with Meta ({sanitize_exception_message(exc)})."
            )

        if not dbg_resp.is_success:
            err = _extract_graph_error(dbg_resp, f"HTTP {dbg_resp.status_code}")
            raise FacebookVerificationError(
                f"Facebook token verification failed: {err}"
            )

        dbg_payload = dbg_resp.json()
        dbg_data = dbg_payload.get("data") if isinstance(dbg_payload, dict) else None
        if not isinstance(dbg_data, dict) or dbg_data.get("is_valid") is not True:
            err_detail = ""
            if isinstance(dbg_data, dict) and isinstance(dbg_data.get("error"), dict):
                raw_msg = dbg_data["error"].get("message")
                if isinstance(raw_msg, str) and raw_msg.strip():
                    err_detail = f" ({redact_sensitive_text(raw_msg.strip())})"
            raise FacebookVerificationError(
                f"Facebook access token is invalid or expired{err_detail}. Generate a fresh Page Access Token."
            )

        raw_type = str(dbg_data.get("type") or "").strip().upper()
        if raw_type != "PAGE":
            raise FacebookVerificationError(
                f"Provided token is a '{raw_type or 'UNKNOWN'}' token, not a Facebook Page Access Token. "
                "A Page Access Token for the target Page is required for Page endpoints and publishing."
            )
        token_type = raw_type

        dbg_app_id = dbg_data.get("app_id")
        if dbg_app_id is not None and str(dbg_app_id).strip() and str(dbg_app_id).strip() != app_id:
            raise FacebookVerificationError(
                f"Token was issued for Meta App ID {dbg_app_id}, which does not match BrandForge AI ({app_id})."
            )

        profile_id = dbg_data.get("profile_id")
        if profile_id is not None and str(profile_id).strip() and str(profile_id).strip() != clean_page_id:
            raise FacebookVerificationError(
                f"Wrong Page ID: token belongs to Facebook Page ID {profile_id}, not {clean_page_id}."
            )

        raw_exp = dbg_data.get("expires_at")
        if isinstance(raw_exp, (int, float)) and raw_exp > 0:
            exp_dt = datetime.fromtimestamp(raw_exp, tz=timezone.utc)
            if exp_dt <= datetime.now(timezone.utc):
                raise FacebookVerificationError(
                    "Facebook Page Access Token has expired. Generate a new Page Access Token."
                )
            expires_at_dt = exp_dt

        granted_scopes, excluded_scopes = _inspect_debug_scopes(dbg_data, clean_page_id)
        missing = [p for p in REQUIRED_FACEBOOK_PAGE_PERMISSIONS if p not in granted_scopes]
        if missing:
            excluded_missing = [p for p in missing if p in excluded_scopes]
            if excluded_missing:
                raise FacebookVerificationError(
                    f"Facebook Page Access Token lacks granular asset access for Page {clean_page_id} "
                    f"on permissions: {', '.join(excluded_missing)}. "
                    "Select this Page in the Facebook Login for Business asset prompt and re-authorize."
                )
            raise FacebookVerificationError(
                "Facebook Page Access Token is missing required permissions: "
                f"{', '.join(missing)}. Re-authorize and approve all required Page permissions."
            )

        # 2. Confirm token identity (/me must resolve to the exact Page ID for a Page Access Token)
        try:
            me_resp = await c.get(
                f"{base}/me",
                params={"fields": "id,name"},
                headers=auth_headers,
                timeout=15.0,
            )
        except Exception as exc:
            raise FacebookVerificationError(
                f"Failed to verify Facebook Page identity ({sanitize_exception_message(exc)})."
            )

        if not me_resp.is_success:
            err = _extract_graph_error(me_resp, f"HTTP {me_resp.status_code}")
            raise FacebookVerificationError(
                f"Facebook Page token was rejected by Meta Graph API: {err}"
            )

        me_data = me_resp.json()
        me_id = str(me_data.get("id") or "").strip() if isinstance(me_data, dict) else ""
        if not me_id:
            raise FacebookVerificationError("Meta Graph API did not return a valid identity for this token.")
        if me_id != clean_page_id:
            raise FacebookVerificationError(
                f"Token identity mismatch: token resolves to ID {me_id}, not Page ID {clean_page_id}. "
                "Use a Page Access Token specifically issued for the target Page."
            )

        # 3. Verify Page details (id, name, link)
        try:
            page_resp = await c.get(
                f"{base}/{clean_page_id}",
                params={"fields": "id,name,link"},
                headers=auth_headers,
                timeout=15.0,
            )
        except Exception as exc:
            raise FacebookVerificationError(
                f"Failed to query Facebook Page details ({sanitize_exception_message(exc)})."
            )

        if not page_resp.is_success:
            err = _extract_graph_error(page_resp, f"HTTP {page_resp.status_code}")
            raise FacebookVerificationError(
                f"Could not verify Facebook Page {clean_page_id}: {err}"
            )

        page_data = page_resp.json()
        if not isinstance(page_data, dict) or str(page_data.get("id") or "").strip() != clean_page_id:
            raise FacebookVerificationError(
                f"Meta Graph API returned a different Page than requested ({clean_page_id})."
            )

        raw_tasks = page_data.get("tasks")
        page_tasks: List[str] = []
        if isinstance(raw_tasks, list):
            page_tasks = [str(t).strip().upper() for t in raw_tasks if str(t).strip()]
        elif isinstance(expected_page_tasks, list):
            page_tasks = [str(t).strip().upper() for t in expected_page_tasks if str(t).strip()]

        if page_tasks and not any(task in page_tasks for task in REQUIRED_PAGE_TASKS):
            raise FacebookVerificationError(
                f"Insufficient Page tasks for Facebook Page {clean_page_id}: "
                f"found [{', '.join(page_tasks)}], but CREATE_CONTENT or MANAGE task access is required."
            )

        # 4. Minimal read-only check on /{page_id}/published_posts to confirm Page-authored
        # content access under pages_read_engagement without requesting visitor feed data
        # (/{page_id}/feed can trigger Meta #10 without Page Public Content Access / pages_read_user_content).
        try:
            posts_resp = await c.get(
                f"{base}/{clean_page_id}/published_posts",
                params={"fields": "id", "limit": "1"},
                headers=auth_headers,
                timeout=15.0,
            )
        except Exception as exc:
            raise FacebookVerificationError(
                f"Failed to verify Facebook Page published_posts access ({sanitize_exception_message(exc)})."
            )

        if not posts_resp.is_success:
            err_code, err = _extract_graph_error_details(posts_resp, f"HTTP {posts_resp.status_code}")
            if err_code == 10 or "pages_read_engagement" in err:
                raise FacebookVerificationError(
                    f"Insufficient Page access for Facebook Page {clean_page_id}: "
                    f"Meta Graph API rejected GET /{clean_page_id}/published_posts ({err}). "
                    "Confirm pages_read_engagement is granted to the Page asset and re-authorize."
                )
            raise FacebookVerificationError(
                f"Insufficient Page access for Facebook Page {clean_page_id}: {err}"
            )

        verified_name = str(page_data.get("name") or me_data.get("name") or expected_page_name or f"Facebook Page ({clean_page_id})").strip()
        page_link = page_data.get("link")
        verified_url = (
            str(page_link).strip()
            if isinstance(page_link, str) and page_link.strip()
            else f"https://www.facebook.com/{clean_page_id}"
        )

        return {
            "page_id": clean_page_id,
            "page_name": verified_name,
            "profile_url": verified_url,
            "verified_scopes": granted_scopes,
            "missing_permissions": [],
            "page_tasks": page_tasks,
            "token_type": token_type,
            "token_expires_at": expires_at_dt,
            "publishing_supported": True,
            "verification_status": "verified",
        }

    if client is not None:
        return await _execute(client)

    async with httpx.AsyncClient() as async_client:
        return await _execute(async_client)
