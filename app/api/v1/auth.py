"""
BrandForge AI — Authentication API Router (Phase 6B).
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import User
from app.schemas.auth import (
    AuthMessageResponse,
    AuthUserResponse,
    EmailVerifyRequest,
    LoginRequest,
    PasswordResetConfirmRequest,
    PasswordResetRequest,
    RegisterRequest,
    ResendVerificationRequest,
)
from app.services.auth import (
    REFRESH_TOKEN_COOKIE,
    AuthError,
    authenticate_user,
    check_auth_rate_limit,
    clear_auth_cookies,
    consume_email_verify_token,
    consume_password_reset_token,
    create_auth_token,
    create_session,
    get_current_user,
    is_public_signup_allowed,
    normalize_email,
    register_public_user,
    resend_email_verification,
    revoke_session_by_refresh_token,
    rotate_refresh_session,
    set_auth_cookies,
    verify_csrf,
)

router = APIRouter()

MAX_AUTH_BODY_BYTES = 16_384


async def _enforce_auth_payload_limit(request: Request) -> None:
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_AUTH_BODY_BYTES:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail="Request payload is too large.",
                )
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid Content-Length header.",
            )
    body = await request.body()
    if len(body) > MAX_AUTH_BODY_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Request payload is too large.",
        )


def _to_user_response(user: User) -> AuthUserResponse:
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        global_role=user.global_role,
        is_active=user.is_active,
        email_verified=user.email_verified,
        created_at=user.created_at,
    )


@router.get("/config")
def get_auth_public_config() -> dict:
    """Returns non-secret public authentication capabilities (e.g. whether public signup is enabled)."""
    return {
        "public_signup_enabled": is_public_signup_allowed(),
    }


@router.post(
    "/register",
    response_model=AuthUserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(_enforce_auth_payload_limit)],
)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    check_auth_rate_limit(request, bucket="register", max_attempts=20, window_seconds=60)
    if not is_public_signup_allowed():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Public registration is disabled. Contact an Owner or Admin for an invitation.",
        )
    try:
        user = register_public_user(
            db,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            terms_accepted=payload.terms_accepted,
            privacy_accepted=payload.privacy_accepted,
            request=request,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return _to_user_response(user)


@router.post("/login", response_model=AuthUserResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    check_auth_rate_limit(request, bucket="login", max_attempts=30, window_seconds=60)
    try:
        user = authenticate_user(
            db,
            email=payload.email,
            password=payload.password,
            request=request,
        )
        _session, access_jwt, raw_refresh = create_session(db, user=user, request=request)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    set_auth_cookies(response, access_token=access_jwt, refresh_token=raw_refresh)
    return _to_user_response(user)


@router.post("/refresh", response_model=AuthUserResponse)
def refresh_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    verify_csrf(request)
    raw_refresh = request.cookies.get(REFRESH_TOKEN_COOKIE)
    if not raw_refresh:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh session cookie is missing.",
        )
    try:
        user, _session, access_jwt, new_refresh = rotate_refresh_session(
            db,
            raw_refresh_token=raw_refresh,
            request=request,
        )
    except AuthError as exc:
        clear_auth_cookies(response)
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    set_auth_cookies(response, access_token=access_jwt, refresh_token=new_refresh)
    return _to_user_response(user)


@router.post("/logout", response_model=AuthMessageResponse)
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    verify_csrf(request)
    raw_refresh = request.cookies.get(REFRESH_TOKEN_COOKIE)
    revoke_session_by_refresh_token(db, raw_refresh_token=raw_refresh, request=request)
    clear_auth_cookies(response)
    return AuthMessageResponse(message="Signed out successfully.")


@router.get("/me", response_model=AuthUserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> AuthUserResponse:
    return _to_user_response(current_user)


@router.post("/password-reset/request", response_model=AuthMessageResponse)
def request_password_reset(
    payload: PasswordResetRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    check_auth_rate_limit(request, bucket="pw_reset_req", max_attempts=15, window_seconds=60)
    user = db.execute(
        select(User).where(User.email == normalize_email(payload.email))
    ).scalar_one_or_none()
    if user is not None and user.is_active:
        # Token is persisted as SHA-256 hash; delivery will integrate with email provider in a later phase.
        create_auth_token(db, user=user, purpose="password_reset")
    return AuthMessageResponse(
        message="If an account matches that email, password reset instructions have been issued."
    )


@router.post("/password-reset/confirm", response_model=AuthMessageResponse)
def confirm_password_reset(
    payload: PasswordResetConfirmRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    check_auth_rate_limit(request, bucket="pw_reset_confirm", max_attempts=20, window_seconds=60)
    try:
        consume_password_reset_token(
            db,
            raw_token=payload.token,
            new_password=payload.new_password,
            request=request,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AuthMessageResponse(message="Password has been reset successfully.")


@router.post(
    "/email/verify",
    response_model=AuthMessageResponse,
    dependencies=[Depends(_enforce_auth_payload_limit)],
)
def verify_email(
    payload: EmailVerifyRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    check_auth_rate_limit(request, bucket="email_verify", max_attempts=20, window_seconds=60)
    try:
        consume_email_verify_token(db, raw_token=payload.token, request=request)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AuthMessageResponse(message="Email verified successfully.")


@router.post(
    "/email/resend-verification",
    response_model=AuthMessageResponse,
    dependencies=[Depends(_enforce_auth_payload_limit)],
)
def resend_verification(
    payload: ResendVerificationRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    check_auth_rate_limit(request, bucket="resend_verify", max_attempts=10, window_seconds=60)
    resend_email_verification(db, email=payload.email, request=request)
    return AuthMessageResponse(
        message="If an unverified account matches that email, a new verification link has been sent."
    )
