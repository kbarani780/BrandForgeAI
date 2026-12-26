"""
BrandForge AI — Social Integrations API Router.

Endpoints for managing social platform connections (LinkedIn, Instagram, Facebook).
Implements real Instagram OAuth authorization flow and ensures tokens are encrypted at rest.
"""

import logging
import urllib.parse
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import SocialAccount, User
from app.services.auth import get_current_user
from app.services.authorization import (
    filter_by_accessible_brands,
    is_owner,
    require_brand_admin,
    require_resource_brand_access,
)
from app.schemas.content import (
    FacebookOAuthPendingPagesResponse,
    FacebookOAuthSelectRequest,
    SocialAccountConnect,
    SocialAccountResponse,
)
from app.services.crypto import encrypt_token
from app.services.facebook_oauth import (
    FacebookOAuthError,
    build_facebook_authorization_url,
    create_pending_page_session,
    delete_pending_page_session,
    exchange_facebook_code_for_token,
    fetch_authorized_facebook_pages,
    format_missing_facebook_config_message,
    get_facebook_config_id,
    get_facebook_oauth_config,
    get_facebook_oauth_config_status,
    get_pending_page_session,
    to_public_page_option,
)
from app.services.facebook_page import (
    FacebookVerificationError,
    verify_facebook_page_connection,
)
from app.services.log_security import redact_sensitive_text, sanitize_exception_message
from app.services.linkedin_oauth import (
    LinkedInOAuthError,
    REQUIRED_LINKEDIN_MEMBER_PUBLISH_SCOPE,
    build_linkedin_authorization_url,
    exchange_linkedin_code_for_token,
    fetch_linkedin_userinfo,
    format_missing_linkedin_config_message,
    get_linkedin_api_version,
    get_linkedin_config,
    get_linkedin_config_status,
    is_linkedin_manual_mode,
)
from app.services.instagram_oauth import (
    GRAPH_FACEBOOK_BASE,
    GRAPH_FACEBOOK_VERSION,
    build_authorization_url,
    clean_authorization_code,
    exchange_code_for_short_lived_token,
    exchange_for_long_lived_token,
    exchange_unified_code_for_token,
    extract_short_lived_token_payload,
    fetch_instagram_profile,
    fetch_unified_instagram_accounts,
    format_missing_config_message,
    get_instagram_config,
    get_instagram_config_id,
    get_instagram_config_status,
    is_unified_login_enabled,
    is_valid_http_url,
)
from app.services.oauth_state import (
    OAUTH_BINDING_COOKIE_NAME,
    OAUTH_BINDING_COOKIE_PATH,
    STATE_TTL_SECONDS,
    create_oauth_state,
    generate_browser_nonce,
    should_use_secure_cookie,
    verify_and_consume_state,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Integrations"])


def _redirect_with_cleared_oauth_cookie(url: str) -> RedirectResponse:
    response = RedirectResponse(url=url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    response.delete_cookie(
        key=OAUTH_BINDING_COOKIE_NAME,
        path=OAUTH_BINDING_COOKIE_PATH,
    )
    return response


def _can_safely_redirect_to_frontend(request: Request, frontend_url: str) -> bool:
    """
    Ensures frontend_url is an absolute http(s) URL that will not redirect
    back onto backend OAuth authorize or callback endpoints.
    """
    if not is_valid_http_url(frontend_url):
        return False

    parsed_target = urllib.parse.urlparse(frontend_url.strip())
    target_path = parsed_target.path.rstrip("/").lower()
    request_path = request.url.path.rstrip("/").lower()

    if target_path in (
        "/api/v1/integrations/instagram/authorize",
        "/api/v1/integrations/instagram/callback",
        "/api/v1/integrations/facebook/authorize",
        "/api/v1/integrations/facebook/callback",
        "/api/v1/integrations/linkedin/authorize",
        "/api/v1/integrations/linkedin/callback",
    ):
        return False

    if (
        target_path
        and target_path == request_path
        and parsed_target.netloc.lower() == request.url.netloc.lower()
    ):
        return False

    return True


def _get_callback_origin_redirect(request: Request, redirect_uri: str) -> Optional[str]:
    """
    Preserves HttpOnly browser-binding CSRF cookies across external HTTPS tunnel
    callbacks by redirecting /authorize onto the callback origin before minting state & cookie.
    """
    request_host = (
        request.headers.get("x-forwarded-host", "").split(",")[0].strip()
        or request.headers.get("host", "").strip()
        or request.url.netloc
    ).lower()
    parsed_redirect = urllib.parse.urlparse(redirect_uri.strip())
    redirect_host = parsed_redirect.netloc.lower()
    redirect_scheme = parsed_redirect.scheme.lower()
    local_hosts = ("localhost", "127.0.0.1")
    is_local_test_pair = request_host == "testserver" and (
        redirect_host in local_hosts or redirect_host.startswith(("localhost:", "127.0.0.1:"))
    )
    same_origin_callback = bool(
        redirect_host and (redirect_host == request_host or is_local_test_pair)
    )
    if not same_origin_callback and redirect_scheme in ("http", "https") and redirect_host:
        return urllib.parse.urlunparse(
            (redirect_scheme, parsed_redirect.netloc, request.url.path, "", "", "")
        )
    return None


def _safe_oauth_error_response(
    request: Request,
    frontend_url: str,
    message: str,
    missing_fields: Optional[List[str]] = None,
    clear_cookie: bool = False,
    platform: str = "instagram",
):
    """
    Redirects error details to the frontend integrations UI when safe, or returns
    a clear JSON 503 error if redirecting would cause an invalid or looping redirect.
    """
    if not _can_safely_redirect_to_frontend(request, frontend_url):
        logger.warning(
            "Unsafe or self-referential %s frontend redirect URL; returning JSON error instead of redirecting.",
            platform,
        )
        response = JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": message,
                "configured": False,
                "missing_fields": missing_fields or [],
            },
        )
        if clear_cookie:
            response.delete_cookie(
                key=OAUTH_BINDING_COOKIE_NAME,
                path=OAUTH_BINDING_COOKIE_PATH,
            )
        return response

    target_url = f"{frontend_url}?{platform}=error&message={urllib.parse.quote(message)}"
    if clear_cookie:
        return _redirect_with_cleared_oauth_cookie(target_url)
    return RedirectResponse(url=target_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)


@router.get(
    "/integrations/instagram/status",
    summary="Instagram OAuth Configuration Status",
    description="Safely reports whether Instagram OAuth configuration variables are present without exposing secret values.",
)
def instagram_config_status(current_user: User = Depends(get_current_user)):
    return get_instagram_config_status()


@router.get(
    "/integrations/instagram/authorize",
    summary="Initiate Instagram OAuth Flow",
    description="Generates persistent CSRF state and redirects user browser to official Instagram OAuth authorization URL.",
)
def instagram_authorize(
    request: Request,
    strategy_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if strategy_id is not None:
        require_brand_admin(db, current_user, strategy_id)
    elif not is_owner(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brand Admins must specify strategy_id when initiating OAuth.",
        )
    config_status = get_instagram_config_status()
    _, _, redirect_uri, frontend_url = get_instagram_config()

    if not config_status["app_id_configured"] or not config_status["app_secret_configured"]:
        missing_creds = [
            field
            for field in config_status["missing_fields"]
            if field in ("INSTAGRAM_APP_ID", "INSTAGRAM_APP_SECRET")
        ]
        error_msg = format_missing_config_message(missing_creds)
        logger.warning("Instagram authorize rejected: %s", error_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            error_msg,
            missing_fields=missing_creds,
        )

    if not config_status["redirect_uri_configured"]:
        error_msg = format_missing_config_message(["INSTAGRAM_REDIRECT_URI"])
        logger.warning("Instagram authorize rejected: %s", error_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            error_msg,
            missing_fields=["INSTAGRAM_REDIRECT_URI"],
        )

    tunnel_redirect = _get_callback_origin_redirect(request, redirect_uri)
    if tunnel_redirect:
        return RedirectResponse(url=tunnel_redirect, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    browser_nonce = generate_browser_nonce()
    state = create_oauth_state(db, platform="instagram", browser_nonce=browser_nonce)
    try:
        auth_url = build_authorization_url(state)
        response = RedirectResponse(url=auth_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
        response.set_cookie(
            key=OAUTH_BINDING_COOKIE_NAME,
            value=browser_nonce,
            max_age=STATE_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=should_use_secure_cookie(request),
            path=OAUTH_BINDING_COOKIE_PATH,
        )
        return response
    except Exception as exc:
        logger.error("Failed to construct Instagram authorization URL: %s", exc)
        return _safe_oauth_error_response(request, frontend_url, str(exc))


@router.get(
    "/integrations/instagram/callback",
    summary="Instagram OAuth Callback",
    description="Handles authorization code callback, validates CSRF state, exchanges tokens, and links account.",
)
async def instagram_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    error_reason: Optional[str] = Query(default=None),
    error_description: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    _, _, _, frontend_url = get_instagram_config()

    # 1. Handle user cancellation or provider error
    if error:
        logger.info("Instagram OAuth returned error: %s (%s)", error, error_description)
        msg = error_description or error_reason or "Authorization was canceled or denied."
        return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

    # 2. Validate and consume CSRF state (with browser-binding cookie check when present)
    browser_nonce = request.cookies.get(OAUTH_BINDING_COOKIE_NAME)
    if not verify_and_consume_state(
        db,
        platform="instagram",
        state=state,
        browser_nonce=browser_nonce,
    ):
        logger.warning("Instagram OAuth state verification failed.")
        msg = "Invalid or expired authorization state. Please try connecting again."
        return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

    # 3. Check authorization code
    if not code:
        msg = "Missing authorization code from Instagram."
        return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

    cleaned_code = clean_authorization_code(code)

    if is_unified_login_enabled():
        try:
            unified_token_data = await exchange_unified_code_for_token(cleaned_code)
        except Exception as exc:
            logger.error("Unified Login token exchange failed (%s)", type(exc).__name__)
            msg = "Failed to exchange authorization code with Meta. Please verify credentials and redirect URI."
            return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

        final_token = (
            unified_token_data.get("access_token")
            if isinstance(unified_token_data, dict)
            else None
        )
        if not final_token:
            msg = "Incomplete response received from Meta token exchange."
            return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

        expires_in_raw = unified_token_data.get("expires_in") if isinstance(unified_token_data, dict) else None
        expires_at = (
            datetime.now(timezone.utc) + timedelta(seconds=int(expires_in_raw))
            if expires_in_raw
            else None
        )

        try:
            unified_info = await fetch_unified_instagram_accounts(final_token)
        except Exception as exc:
            logger.error("Failed to query Unified Login Instagram accounts: %s", sanitize_exception_message(exc))
            msg = "Failed to fetch assigned Instagram accounts from Meta."
            return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

        assigned_accounts = unified_info.get("accounts") or []
        granted_scopes = unified_info.get("granted_scopes") or []
        client_business_id = unified_info.get("client_business_id")

        if not assigned_accounts:
            msg = "No Instagram professional account was shared during authorization. Please select your Instagram account and try again."
            return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

        has_publish_scope = (
            not granted_scopes
            or "instagram_content_publish" in granted_scopes
            or "instagram_business_content_publish" in granted_scopes
        )
        encrypted_token = encrypt_token(final_token)
        now = datetime.now(timezone.utc)
        account_meta = {
            "auth_mode": "unified_login",
            "api_host": f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}",
            "client_business_id": client_business_id,
            "config_id": get_instagram_config_id(),
        }

        connected_names: List[str] = []
        for ig_acc in assigned_accounts:
            account_str_id = str(ig_acc["id"])
            username = (ig_acc.get("username") or "").strip()
            display_name = f"@{username}" if username else f"Instagram ({account_str_id})"
            profile_link = f"https://instagram.com/{username}" if username else None
            avatar_url = ig_acc.get("profile_picture_url")

            stmt = select(SocialAccount).where(
                SocialAccount.platform == "instagram",
                SocialAccount.account_id == account_str_id,
            )
            existing_account = db.execute(stmt).scalars().first()
            if existing_account:
                existing_account.account_name = display_name
                existing_account.access_token = encrypted_token
                existing_account.token_expires_at = expires_at
                existing_account.profile_url = profile_link or existing_account.profile_url
                existing_account.avatar_url = avatar_url or existing_account.avatar_url
                existing_account.is_active = True
                existing_account.account_type = "professional"
                existing_account.publishing_supported = has_publish_scope
                existing_account.verified_scopes = granted_scopes
                existing_account.metadata_json = account_meta
                existing_account.updated_at = now
                db.add(existing_account)
            else:
                new_account = SocialAccount(
                    platform="instagram",
                    account_id=account_str_id,
                    account_name=display_name,
                    access_token=encrypted_token,
                    token_expires_at=expires_at,
                    profile_url=profile_link,
                    avatar_url=avatar_url,
                    account_type="professional",
                    publishing_supported=has_publish_scope,
                    verified_scopes=granted_scopes,
                    metadata_json=account_meta,
                    is_active=True,
                    connected_at=now,
                )
                db.add(new_account)
            connected_names.append(display_name)

        db.commit()
        logger.info("Successfully connected Instagram account(s) via Unified Login: %s", ", ".join(connected_names))
        summary_names = ", ".join(connected_names)
        success_msg = urllib.parse.quote(
            f"Successfully connected Instagram Professional account {summary_names} via Meta Unified Login!"
        )
        return _redirect_with_cleared_oauth_cookie(
            f"{frontend_url}?instagram=success&message={success_msg}"
        )

    # 4. Exchange code for short-lived token (Standalone Instagram Login)
    try:
        short_token_data = await exchange_code_for_short_lived_token(cleaned_code)
    except Exception as exc:
        logger.error("Instagram token exchange failed (%s)", type(exc).__name__)
        msg = "Failed to exchange authorization code with Instagram. Please verify credentials."
        return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

    short_token, user_id, granted_scopes = extract_short_lived_token_payload(short_token_data)

    if not short_token or not user_id:
        logger.error(
            "Instagram token exchange returned invalid payload with keys: %s",
            sorted(short_token_data.keys()) if isinstance(short_token_data, dict) else type(short_token_data).__name__,
        )
        msg = "Incomplete response received from Instagram token exchange."
        return _safe_oauth_error_response(request, frontend_url, msg, clear_cookie=True)

    # 5. Exchange short-lived token for long-lived token (60-day)
    final_token = short_token
    expires_in_seconds = 3600  # Default 1 hr for short-lived

    try:
        long_token_data = await exchange_for_long_lived_token(short_token)
        if long_token_data and "access_token" in long_token_data:
            final_token = long_token_data["access_token"]
            expires_in_seconds = long_token_data.get("expires_in", 5184000)
    except Exception as exc:
        logger.warning("Could not obtain long-lived Instagram token; falling back to short-lived: %s", exc)

    # 6. Retrieve User Profile Details (user_id, username, account_type)
    username = ""
    raw_account_type = "BUSINESS"
    profile_data = {}
    try:
        profile_data = await fetch_instagram_profile(final_token)
        username = profile_data.get("username", "")
        raw_account_type = (profile_data.get("account_type") or "BUSINESS").upper()
    except Exception as exc:
        logger.warning("Could not fetch Instagram profile info: %s", exc)

    is_personal = raw_account_type == "PERSONAL"
    has_publish_scope = (
        not granted_scopes
        or "instagram_business_content_publish" in granted_scopes
        or "instagram_content_publish" in granted_scopes
    )
    ig_account_type = "personal" if is_personal else "professional"
    ig_publishing_supported = (not is_personal) and has_publish_scope

    # 7. Persist to Database with Encrypted Token
    ig_user_id = profile_data.get("user_id") or user_id
    account_str_id = str(ig_user_id)
    display_name = f"@{username}" if username else f"Instagram ({account_str_id})"
    profile_link = f"https://instagram.com/{username}" if username else None
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=expires_in_seconds)
    encrypted_token = encrypt_token(final_token)
    account_meta = {
        "auth_mode": "instagram_login",
        "api_host": "https://graph.instagram.com/v21.0",
    }

    stmt = select(SocialAccount).where(
        SocialAccount.platform == "instagram",
        SocialAccount.account_id == account_str_id,
    )
    existing_account = db.execute(stmt).scalars().first()
    now = datetime.now(timezone.utc)

    if existing_account:
        existing_account.account_name = display_name
        existing_account.access_token = encrypted_token
        existing_account.token_expires_at = expires_at
        existing_account.profile_url = profile_link or existing_account.profile_url
        existing_account.is_active = True
        existing_account.account_type = ig_account_type
        existing_account.publishing_supported = ig_publishing_supported
        existing_account.verified_scopes = granted_scopes
        existing_account.metadata_json = account_meta
        existing_account.updated_at = now
        db.add(existing_account)
    else:
        new_account = SocialAccount(
            platform="instagram",
            account_id=account_str_id,
            account_name=display_name,
            access_token=encrypted_token,
            token_expires_at=expires_at,
            profile_url=profile_link,
            account_type=ig_account_type,
            publishing_supported=ig_publishing_supported,
            verified_scopes=granted_scopes,
            metadata_json=account_meta,
            is_active=True,
            connected_at=now,
        )
        db.add(new_account)

    db.commit()
    logger.info("Successfully connected and verified Instagram account ID: %s", account_str_id)

    if is_personal:
        success_msg = urllib.parse.quote(
            f"Connected Instagram personal account {display_name}. Content creation and manual publishing enabled; official API auto-publishing requires a Professional account."
        )
    else:
        success_msg = urllib.parse.quote(f"Successfully connected Instagram Professional account {display_name}!")
    return _redirect_with_cleared_oauth_cookie(
        f"{frontend_url}?instagram=success&message={success_msg}"
    )


@router.get(
    "/integrations/accounts",
    response_model=List[SocialAccountResponse],
    summary="List Connected Social Accounts",
    description="Lists all active and inactive social accounts without exposing tokens.",
)
def list_accounts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[SocialAccountResponse]:
    stmt = filter_by_accessible_brands(
        select(SocialAccount).order_by(SocialAccount.connected_at.desc()),
        SocialAccount.strategy_id,
        db,
        current_user,
    )
    records = db.execute(stmt).scalars().all()
    return [SocialAccountResponse.model_validate(r) for r in records]


@router.get(
    "/integrations/facebook/status",
    summary="Facebook OAuth & Pages Integration Status",
    description="Safely reports Facebook OAuth configuration status and required permissions without exposing secrets.",
)
def facebook_config_status(current_user: User = Depends(get_current_user)):
    return get_facebook_oauth_config_status()


@router.get(
    "/integrations/facebook/authorize",
    summary="Initiate Facebook OAuth Flow",
    description="Generates persistent single-use CSRF state and redirects user browser to Meta's Facebook authorization screen.",
)
def facebook_authorize(
    request: Request,
    strategy_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if strategy_id is not None:
        require_brand_admin(db, current_user, strategy_id)
    elif not is_owner(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brand Admins must specify strategy_id when initiating OAuth.",
        )
    config_status = get_facebook_oauth_config_status()
    _, _, redirect_uri, frontend_url = get_facebook_oauth_config()

    if not config_status["app_id_configured"] or not config_status["app_secret_configured"]:
        missing_creds = [
            field
            for field in config_status["missing_fields"]
            if "APP_ID" in field or "APP_SECRET" in field
        ]
        error_msg = format_missing_facebook_config_message(missing_creds)
        logger.warning("Facebook authorize rejected: %s", error_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            error_msg,
            missing_fields=missing_creds,
            platform="facebook",
        )

    if not config_status["redirect_uri_configured"]:
        error_msg = format_missing_facebook_config_message(["FACEBOOK_REDIRECT_URI"])
        logger.warning("Facebook authorize rejected: %s", error_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            error_msg,
            missing_fields=["FACEBOOK_REDIRECT_URI"],
            platform="facebook",
        )

    tunnel_redirect = _get_callback_origin_redirect(request, redirect_uri)
    if tunnel_redirect:
        return RedirectResponse(url=tunnel_redirect, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    browser_nonce = generate_browser_nonce()
    state = create_oauth_state(db, platform="facebook", browser_nonce=browser_nonce)
    try:
        auth_url = build_facebook_authorization_url(state)
        response = RedirectResponse(url=auth_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
        response.set_cookie(
            key=OAUTH_BINDING_COOKIE_NAME,
            value=browser_nonce,
            max_age=STATE_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=should_use_secure_cookie(request),
            path=OAUTH_BINDING_COOKIE_PATH,
        )
        return response
    except Exception as exc:
        logger.error("Failed to construct Facebook authorization URL: %s", sanitize_exception_message(exc))
        return _safe_oauth_error_response(
            request,
            frontend_url,
            redact_sensitive_text(str(exc)),
            platform="facebook",
        )


@router.get(
    "/integrations/facebook/callback",
    summary="Facebook OAuth Callback",
    description="Validates CSRF state, exchanges authorization code server-side, discovers available Pages, and starts encrypted Page selection.",
)
async def facebook_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    error_reason: Optional[str] = Query(default=None),
    error_description: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    _, _, _, frontend_url = get_facebook_oauth_config()

    if error:
        logger.info("Facebook OAuth returned error: %s", error)
        msg = redact_sensitive_text(
            error_description or error_reason or "Facebook authorization was canceled or denied."
        )
        return _safe_oauth_error_response(
            request,
            frontend_url,
            msg,
            clear_cookie=True,
            platform="facebook",
        )

    browser_nonce = request.cookies.get(OAUTH_BINDING_COOKIE_NAME)
    if not verify_and_consume_state(
        db,
        platform="facebook",
        state=state,
        browser_nonce=browser_nonce,
    ):
        logger.warning("Facebook OAuth state verification failed.")
        msg = "Invalid or expired Facebook authorization state. Please try connecting again."
        return _safe_oauth_error_response(
            request,
            frontend_url,
            msg,
            clear_cookie=True,
            platform="facebook",
        )

    if not code:
        return _safe_oauth_error_response(
            request,
            frontend_url,
            "Missing authorization code from Facebook.",
            clear_cookie=True,
            platform="facebook",
        )

    try:
        token_result = await exchange_facebook_code_for_token(code)
        pages = await fetch_authorized_facebook_pages(
            access_token=token_result["access_token"],
            token_type=token_result["token_type"],
            granular_target_map=token_result.get("granular_target_map"),
        )
    except FacebookOAuthError as exc:
        safe_msg = redact_sensitive_text(str(exc))
        logger.warning("Facebook OAuth exchange/discovery failed: %s", safe_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            safe_msg,
            clear_cookie=True,
            platform="facebook",
        )
    except Exception as exc:
        logger.error("Unexpected Facebook OAuth callback failure: %s", sanitize_exception_message(exc))
        return _safe_oauth_error_response(
            request,
            frontend_url,
            "Failed to complete Facebook authorization. Verify Meta app settings and try again.",
            clear_cookie=True,
            platform="facebook",
        )

    session_id = create_pending_page_session(
        pages=pages,
        granted_scopes=token_result["granted_scopes"],
        token_type=token_result["token_type"],
    )
    target_url = (
        f"{frontend_url}?facebook=select_page&session_id={urllib.parse.quote(session_id)}"
    )
    return _redirect_with_cleared_oauth_cookie(target_url)


@router.get(
    "/integrations/facebook/oauth/pages",
    response_model=FacebookOAuthPendingPagesResponse,
    summary="List Discovered Facebook Pages for Pending OAuth Session",
    description="Returns non-sensitive Page metadata for an active OAuth Page selection session without exposing tokens.",
)
def get_facebook_oauth_pending_pages(
    session_id: str = Query(..., min_length=16, max_length=255),
    current_user: User = Depends(get_current_user),
) -> FacebookOAuthPendingPagesResponse:
    session_data = get_pending_page_session(session_id)
    if not session_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Facebook Page selection session was not found or has expired. Click Connect Facebook to authorize again.",
        )

    public_pages = [to_public_page_option(p) for p in session_data.get("pages") or []]
    return FacebookOAuthPendingPagesResponse(
        session_id=session_data["session_id"],
        expires_at=session_data["expires_at"],
        pages=public_pages,
    )


@router.post(
    "/integrations/facebook/oauth/select",
    response_model=SocialAccountResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Verify & Connect Selected Facebook Page",
    description="Retrieves the selected Page's token server-side, verifies it against Meta Graph API, encrypts it with Fernet, and saves it.",
)
async def select_facebook_oauth_page(
    payload: FacebookOAuthSelectRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SocialAccountResponse:
    if payload.strategy_id is not None:
        require_brand_admin(db, current_user, payload.strategy_id)
    elif not is_owner(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brand Admins must specify strategy_id when connecting a Facebook Page.",
        )
    session_data = get_pending_page_session(payload.session_id)
    if not session_data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Facebook Page selection session was not found or has expired. Please authorize again.",
        )

    target_page_id = payload.page_id.strip()
    pages = session_data.get("pages") or []
    candidate = next((p for p in pages if p.get("page_id") == target_page_id), None)
    if not candidate:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Selected Facebook Page was not found in your authorized Page list.",
        )

    if not candidate.get("eligible") or not candidate.get("access_token"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=candidate.get("ineligible_reason")
            or "Selected Facebook Page is not eligible for automated publishing.",
        )

    try:
        verified = await verify_facebook_page_connection(
            page_id=candidate["page_id"],
            page_access_token=candidate["access_token"],
            expected_page_name=candidate.get("page_name"),
            expected_page_tasks=candidate.get("tasks"),
        )
    except FacebookVerificationError as exc:
        safe_err = redact_sensitive_text(str(exc))
        logger.warning("Selected Facebook Page verification failed: %s", safe_err)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=safe_err,
        )

    now = datetime.now(timezone.utc)
    verified_page_id = verified["page_id"]
    verified_page_name = verified["page_name"]
    profile_url = candidate.get("profile_url") or verified["profile_url"]
    avatar_url = candidate.get("avatar_url")
    encrypted_token = encrypt_token(candidate["access_token"])

    config_id = get_facebook_config_id()
    account_meta = {
        "auth_mode": "oauth_business" if config_id else "oauth_page",
        "api_host": f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}",
        "verification_status": verified["verification_status"],
        "token_type": verified["token_type"],
        "page_tasks": verified["page_tasks"] or candidate.get("tasks") or [],
        "verified_at": now.isoformat(),
        "missing_permissions": verified["missing_permissions"],
    }
    if config_id:
        account_meta["config_id"] = config_id

    # Upsert strictly for platform='facebook' and this verified Page ID; never touch Instagram.
    stmt = select(SocialAccount).where(
        func.lower(SocialAccount.platform) == "facebook",
        SocialAccount.account_id == verified_page_id,
    )
    existing = db.execute(stmt).scalars().first()

    if existing:
        existing.account_name = verified_page_name
        existing.access_token = encrypted_token
        existing.token_expires_at = verified["token_expires_at"]
        existing.profile_url = profile_url
        existing.avatar_url = avatar_url or existing.avatar_url
        existing.account_type = "page"
        existing.publishing_supported = True
        existing.verified_scopes = verified["verified_scopes"]
        existing.metadata_json = account_meta
        existing.is_active = True
        existing.updated_at = now
        db.add(existing)
        db.commit()
        db.refresh(existing)
        saved_account = existing
    else:
        saved_account = SocialAccount(
            platform="facebook",
            account_name=verified_page_name,
            account_id=verified_page_id,
            access_token=encrypted_token,
            token_expires_at=verified["token_expires_at"],
            account_type="page",
            publishing_supported=True,
            verified_scopes=verified["verified_scopes"],
            metadata_json=account_meta,
            profile_url=profile_url,
            avatar_url=avatar_url,
            is_active=True,
            connected_at=now,
        )
        db.add(saved_account)
        db.commit()
        db.refresh(saved_account)

    # Consume pending selection session immediately so it cannot be replayed.
    delete_pending_page_session(payload.session_id)
    logger.info("Connected and verified Facebook Page ID: %s", verified_page_id)
    return SocialAccountResponse.model_validate(saved_account)


@router.delete(
    "/integrations/facebook/oauth/session",
    summary="Cancel Pending Facebook OAuth Page Selection Session",
)
def cancel_facebook_oauth_session(
    session_id: str = Query(..., min_length=16, max_length=255),
    current_user: User = Depends(get_current_user),
):
    delete_pending_page_session(session_id)
    return {"cleared": True}


def _linkedin_manual_mode_response(request: Request, frontend_url: str):
    """Returns a non-failing manual-publishing notice when LinkedIn OAuth is disabled in manual mode."""
    msg = (
        "LinkedIn is in Manual Publishing Mode. Automatic LinkedIn publishing and OAuth "
        "require an approved LinkedIn Developer App. Use Copy Post and Open LinkedIn instead."
    )
    accepts_json = "application/json" in request.headers.get("accept", "").lower()
    if accepts_json or not _can_safely_redirect_to_frontend(request, frontend_url):
        response = JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "detail": msg,
                "configured": False,
                "oauth_enabled": False,
                "manual_mode": True,
                "auth_mode": "manual_publishing",
            },
        )
        response.delete_cookie(
            key=OAUTH_BINDING_COOKIE_NAME,
            path=OAUTH_BINDING_COOKIE_PATH,
        )
        return response
    return _redirect_with_cleared_oauth_cookie(
        f"{frontend_url}?linkedin=manual&message={urllib.parse.quote(msg)}"
    )


@router.get(
    "/integrations/linkedin/status",
    summary="LinkedIn OAuth Configuration Status",
    description="Safely reports LinkedIn Manual Publishing Mode and OAuth configuration status without exposing secrets.",
)
def linkedin_config_status(current_user: User = Depends(get_current_user)):
    return get_linkedin_config_status()


@router.get(
    "/integrations/linkedin/authorize",
    summary="Initiate LinkedIn OAuth Flow",
    description="Generates persistent single-use CSRF state and redirects user browser to LinkedIn OAuth 2.0 authorization when OAuth API mode is enabled.",
)
def linkedin_authorize(
    request: Request,
    strategy_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if strategy_id is not None:
        require_brand_admin(db, current_user, strategy_id)
    elif not is_owner(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Brand Admins must specify strategy_id when initiating OAuth.",
        )
    config_status = get_linkedin_config_status()
    _, _, redirect_uri, frontend_url = get_linkedin_config()

    if is_linkedin_manual_mode():
        logger.info("LinkedIn authorize skipped: LinkedIn Manual Publishing Mode is active.")
        return _linkedin_manual_mode_response(request, frontend_url)

    if not config_status["client_id_configured"] or not config_status["client_secret_configured"]:
        missing_creds = [
            field
            for field in config_status["missing_fields"]
            if field in ("LINKEDIN_CLIENT_ID", "LINKEDIN_CLIENT_SECRET")
        ]
        error_msg = format_missing_linkedin_config_message(missing_creds)
        logger.warning("LinkedIn authorize rejected: %s", error_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            error_msg,
            missing_fields=missing_creds,
            platform="linkedin",
        )

    if not config_status["redirect_uri_configured"]:
        error_msg = format_missing_linkedin_config_message(["LINKEDIN_REDIRECT_URI"])
        logger.warning("LinkedIn authorize rejected: %s", error_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            error_msg,
            missing_fields=["LINKEDIN_REDIRECT_URI"],
            platform="linkedin",
        )

    tunnel_redirect = _get_callback_origin_redirect(request, redirect_uri)
    if tunnel_redirect:
        return RedirectResponse(url=tunnel_redirect, status_code=status.HTTP_307_TEMPORARY_REDIRECT)

    browser_nonce = generate_browser_nonce()
    state = create_oauth_state(db, platform="linkedin", browser_nonce=browser_nonce)
    try:
        auth_url = build_linkedin_authorization_url(state)
        response = RedirectResponse(url=auth_url, status_code=status.HTTP_307_TEMPORARY_REDIRECT)
        response.set_cookie(
            key=OAUTH_BINDING_COOKIE_NAME,
            value=browser_nonce,
            max_age=STATE_TTL_SECONDS,
            httponly=True,
            samesite="lax",
            secure=should_use_secure_cookie(request),
            path=OAUTH_BINDING_COOKIE_PATH,
        )
        return response
    except Exception as exc:
        logger.error("Failed to construct LinkedIn authorization URL: %s", sanitize_exception_message(exc))
        return _safe_oauth_error_response(
            request,
            frontend_url,
            redact_sensitive_text(str(exc)),
            platform="linkedin",
        )


@router.get(
    "/integrations/linkedin/callback",
    summary="LinkedIn OAuth Callback",
    description="Validates CSRF state, exchanges authorization code, verifies OIDC userinfo and scopes, and stores encrypted tokens.",
)
async def linkedin_callback(
    request: Request,
    code: Optional[str] = Query(default=None),
    state: Optional[str] = Query(default=None),
    error: Optional[str] = Query(default=None),
    error_description: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    _, _, _, frontend_url = get_linkedin_config()

    if is_linkedin_manual_mode():
        logger.info("LinkedIn callback ignored: LinkedIn Manual Publishing Mode is active.")
        return _linkedin_manual_mode_response(request, frontend_url)

    if error:
        logger.info("LinkedIn OAuth returned error: %s", error)
        msg = redact_sensitive_text(
            error_description or "LinkedIn authorization was canceled or denied."
        )
        return _safe_oauth_error_response(
            request,
            frontend_url,
            msg,
            clear_cookie=True,
            platform="linkedin",
        )

    browser_nonce = request.cookies.get(OAUTH_BINDING_COOKIE_NAME)
    if not verify_and_consume_state(
        db,
        platform="linkedin",
        state=state,
        browser_nonce=browser_nonce,
    ):
        logger.warning("LinkedIn OAuth state verification failed.")
        return _safe_oauth_error_response(
            request,
            frontend_url,
            "Invalid or expired LinkedIn authorization state. Please try connecting again.",
            clear_cookie=True,
            platform="linkedin",
        )

    if not code:
        return _safe_oauth_error_response(
            request,
            frontend_url,
            "Missing authorization code from LinkedIn.",
            clear_cookie=True,
            platform="linkedin",
        )

    try:
        token_result = await exchange_linkedin_code_for_token(code)
        userinfo = await fetch_linkedin_userinfo(token_result["access_token"])
    except LinkedInOAuthError as exc:
        safe_msg = redact_sensitive_text(str(exc))
        logger.warning("LinkedIn OAuth exchange/verification failed: %s", safe_msg)
        return _safe_oauth_error_response(
            request,
            frontend_url,
            safe_msg,
            clear_cookie=True,
            platform="linkedin",
        )
    except Exception as exc:
        logger.error("Unexpected LinkedIn OAuth callback failure: %s", sanitize_exception_message(exc))
        return _safe_oauth_error_response(
            request,
            frontend_url,
            "Failed to complete LinkedIn authorization. Verify your LinkedIn Developer App configuration and try again.",
            clear_cookie=True,
            platform="linkedin",
        )

    granted_scopes = list(token_result.get("granted_scopes") or [])
    has_publish_scope = REQUIRED_LINKEDIN_MEMBER_PUBLISH_SCOPE in granted_scopes
    missing_permissions = [] if has_publish_scope else [REQUIRED_LINKEDIN_MEMBER_PUBLISH_SCOPE]
    verification_status = "verified" if has_publish_scope else "missing_permissions"

    member_urn = userinfo["member_urn"]
    display_name = userinfo["name"]
    avatar_url = userinfo.get("picture")
    profile_link = "https://www.linkedin.com/feed/"
    expires_at = token_result.get("token_expires_at")
    encrypted_token = encrypt_token(token_result["access_token"])
    encrypted_refresh = (
        encrypt_token(token_result["refresh_token"])
        if token_result.get("refresh_token")
        else None
    )
    now = datetime.now(timezone.utc)

    account_meta = {
        "auth_mode": "oauth2_oidc",
        "api_version": get_linkedin_api_version(),
        "oidc_sub": userinfo["sub"],
        "email": userinfo.get("email"),
        "email_verified": userinfo.get("email_verified"),
        "token_type": token_result.get("token_type", "Bearer"),
        "verification_status": verification_status,
        "missing_permissions": missing_permissions,
        "verified_at": now.isoformat(),
        "text_only_publishing": True,
    }

    stmt = select(SocialAccount).where(
        func.lower(SocialAccount.platform) == "linkedin",
        SocialAccount.account_id == member_urn,
    )
    existing = db.execute(stmt).scalars().first()
    if existing:
        existing.account_name = display_name
        existing.access_token = encrypted_token
        existing.refresh_token = encrypted_refresh
        existing.token_expires_at = expires_at
        existing.profile_url = profile_link or existing.profile_url
        existing.avatar_url = avatar_url or existing.avatar_url
        existing.account_type = "member"
        existing.publishing_supported = has_publish_scope
        existing.verified_scopes = granted_scopes
        existing.metadata_json = account_meta
        existing.is_active = True
        existing.updated_at = now
        db.add(existing)
    else:
        new_account = SocialAccount(
            platform="linkedin",
            account_id=member_urn,
            account_name=display_name,
            access_token=encrypted_token,
            refresh_token=encrypted_refresh,
            token_expires_at=expires_at,
            profile_url=profile_link,
            avatar_url=avatar_url,
            account_type="member",
            publishing_supported=has_publish_scope,
            verified_scopes=granted_scopes,
            metadata_json=account_meta,
            is_active=True,
            connected_at=now,
        )
        db.add(new_account)

    db.commit()
    logger.info(
        "Connected LinkedIn member account %s (publishing_supported=%s).",
        member_urn,
        has_publish_scope,
    )

    if has_publish_scope:
        success_msg = urllib.parse.quote(
            f'Connected LinkedIn personal profile "{display_name}" — verified for automated text publishing!'
        )
    else:
        success_msg = urllib.parse.quote(
            f'Connected LinkedIn profile "{display_name}", but w_member_social was not granted. Enable "Share on LinkedIn" and reconnect for automated publishing.'
        )

    return _redirect_with_cleared_oauth_cookie(
        f"{frontend_url}?linkedin=success&message={success_msg}"
    )


@router.post(
    "/integrations/accounts/connect",
    response_model=SocialAccountResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Connect Social Media Account",
    description="Securely links a social platform account (verifies Facebook Page tokens against Meta Graph API and stores encrypted tokens).",
)
async def connect_account(
    payload: SocialAccountConnect,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SocialAccountResponse:
    if payload.strategy_id is not None:
        require_brand_admin(db, current_user, payload.strategy_id)
    elif not is_owner(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Owner can directly connect unassigned social accounts.",
        )
    platform_key = payload.platform.strip().lower()
    now = datetime.now(timezone.utc)
    acc_type = (payload.account_type or "professional").strip().lower()
    account_id = payload.account_id.strip()
    account_name = payload.account_name.strip()
    profile_url = payload.profile_url
    can_pub = payload.publishing_supported if payload.publishing_supported is not None else (acc_type != "personal")
    scopes = list(payload.verified_scopes or [])
    token_expires_at: Optional[datetime] = None
    account_meta: Optional[dict] = None

    if platform_key == "facebook":
        if acc_type == "personal":
            can_pub = False
            account_meta = {
                "auth_mode": "manual_personal",
                "verification_status": "manual_only",
                "missing_permissions": [],
            }
        else:
            try:
                verified = await verify_facebook_page_connection(
                    page_id=account_id,
                    page_access_token=payload.access_token,
                    expected_page_name=account_name,
                )
            except FacebookVerificationError as exc:
                logger.warning(
                    "Facebook Page connection verification failed: %s",
                    redact_sensitive_text(str(exc)),
                )
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=redact_sensitive_text(str(exc)),
                )

            acc_type = "page"
            account_id = verified["page_id"]
            account_name = verified["page_name"]
            profile_url = profile_url or verified["profile_url"]
            can_pub = True
            scopes = verified["verified_scopes"]
            token_expires_at = verified["token_expires_at"]
            account_meta = {
                "auth_mode": "page_token",
                "api_host": f"{GRAPH_FACEBOOK_BASE}/{GRAPH_FACEBOOK_VERSION}",
                "verification_status": verified["verification_status"],
                "token_type": verified["token_type"],
                "page_tasks": verified["page_tasks"],
                "verified_at": now.isoformat(),
                "missing_permissions": verified["missing_permissions"],
            }
    elif platform_key == "linkedin" and is_linkedin_manual_mode():
        can_pub = False
        if acc_type not in ("member", "personal"):
            acc_type = "member"
        account_meta = {
            "auth_mode": "manual_publishing",
            "verification_status": "manual_only",
            "missing_permissions": [],
        }

    # Check for existing account on platform
    stmt = select(SocialAccount).where(
        func.lower(SocialAccount.platform) == platform_key,
        SocialAccount.account_id == account_id,
    )
    existing = db.execute(stmt).scalars().first()

    encrypted_token = encrypt_token(payload.access_token)

    if existing:
        require_resource_brand_access(db, current_user, existing.strategy_id, ("admin",))
        if payload.strategy_id is not None and existing.strategy_id is not None and existing.strategy_id != payload.strategy_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This social account is already connected to a different brand.",
            )
        if payload.strategy_id is not None and existing.strategy_id is None:
            existing.strategy_id = payload.strategy_id
        existing.account_name = account_name
        existing.access_token = encrypted_token
        existing.token_expires_at = token_expires_at
        existing.profile_url = profile_url
        existing.avatar_url = payload.avatar_url
        existing.account_type = acc_type
        existing.publishing_supported = can_pub
        existing.verified_scopes = scopes
        if account_meta is not None:
            existing.metadata_json = account_meta
        existing.is_active = True
        existing.updated_at = now
        db.add(existing)
        db.commit()
        db.refresh(existing)
        return SocialAccountResponse.model_validate(existing)

    account = SocialAccount(
        strategy_id=payload.strategy_id,
        platform=platform_key,
        account_name=account_name,
        account_id=account_id,
        access_token=encrypted_token,
        token_expires_at=token_expires_at,
        account_type=acc_type,
        publishing_supported=can_pub,
        verified_scopes=scopes,
        metadata_json=account_meta,
        profile_url=profile_url,
        avatar_url=payload.avatar_url,
        is_active=True,
        connected_at=now,
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return SocialAccountResponse.model_validate(account)


@router.post(
    "/integrations/accounts/{account_id}/disconnect",
    summary="Disconnect Social Account",
)
def disconnect_account(
    account_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        parsed_id = uuid.UUID(account_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid account_id format.")

    account = db.get(SocialAccount, parsed_id)
    if not account:
        raise HTTPException(status_code=404, detail="Social account not found.")
    require_resource_brand_access(db, current_user, account.strategy_id, ("admin",))

    account.access_token = ""
    account.refresh_token = None
    account.is_active = False
    account.updated_at = datetime.now(timezone.utc)
    db.add(account)
    db.commit()
    return {"message": f"Successfully disconnected {account.platform} account", "id": str(parsed_id)}
