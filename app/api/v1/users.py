"""
BrandForge AI — User & Role Management API Router (Phase 6C).
"""

import uuid
from typing import List

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import User
from app.schemas.auth import AuthMessageResponse, AuthUserResponse
from app.schemas.users import (
    AcceptInviteRequest,
    BootstrapOwnerRequest,
    BrandMembershipResponse,
    InviteUserRequest,
    InviteUserResponse,
    UserStatusUpdateRequest,
    UserWithMembershipsResponse,
)
from app.services.auth import (
    AuthError,
    create_session,
    get_current_user,
    set_auth_cookies,
    verify_csrf,
)
from app.services.authorization import (
    accept_invite,
    assign_brand_membership,
    bootstrap_owner_and_backfill_brands,
    get_memberships_map,
    invite_user,
    list_visible_users,
    remove_brand_membership,
    update_user_status,
)
from app.services.crypto import is_production

router = APIRouter()


def _parse_uuid(value: str, label: str) -> uuid.UUID:
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Invalid {label} format.")


@router.post("/bootstrap-owner", response_model=AuthUserResponse, status_code=status.HTTP_201_CREATED)
def bootstrap_owner(
    payload: BootstrapOwnerRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    try:
        owner = bootstrap_owner_and_backfill_brands(
            db,
            email=payload.email,
            password=payload.password,
            full_name=payload.full_name,
            request=request,
        )
        _session, access_jwt, raw_refresh = create_session(db, user=owner, request=request)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    set_auth_cookies(response, access_token=access_jwt, refresh_token=raw_refresh)
    return AuthUserResponse(
        id=owner.id,
        email=owner.email,
        full_name=owner.full_name,
        global_role=owner.global_role,
        is_active=owner.is_active,
        email_verified=owner.email_verified,
        created_at=owner.created_at,
    )


@router.get("", response_model=List[UserWithMembershipsResponse])
def list_users(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[UserWithMembershipsResponse]:
    users = list_visible_users(db, actor=current_user)
    mem_map = get_memberships_map(db, user_ids=[u.id for u in users])
    return [
        UserWithMembershipsResponse(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            global_role=u.global_role,
            is_active=u.is_active,
            email_verified=u.email_verified,
            created_at=u.created_at,
            memberships=[
                BrandMembershipResponse(
                    id=mem.id,
                    user_id=mem.user_id,
                    brand_id=mem.brand_id,
                    brand_name=b_name,
                    role=mem.role,
                    created_at=mem.created_at,
                )
                for mem, b_name in mem_map.get(u.id, [])
            ],
        )
        for u in users
    ]


@router.get("/me/memberships", response_model=List[BrandMembershipResponse])
def list_my_memberships(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[BrandMembershipResponse]:
    mem_map = get_memberships_map(db, user_ids=[current_user.id])
    return [
        BrandMembershipResponse(
            id=mem.id,
            user_id=mem.user_id,
            brand_id=mem.brand_id,
            brand_name=b_name,
            role=mem.role,
            created_at=mem.created_at,
        )
        for mem, b_name in mem_map.get(current_user.id, [])
    ]


@router.post("/invite", response_model=InviteUserResponse, status_code=status.HTTP_201_CREATED)
def invite_new_user(
    payload: InviteUserRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InviteUserResponse:
    verify_csrf(request)
    try:
        user, raw_invite, count = invite_user(
            db,
            actor=current_user,
            email=payload.email,
            full_name=payload.full_name,
            brand_assignments=[(a.brand_id, a.role) for a in payload.brand_assignments],
            request=request,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return InviteUserResponse(
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        invite_token=None if is_production() else raw_invite,
        memberships_created=count,
    )


@router.post("/accept-invite", response_model=AuthMessageResponse)
def accept_user_invite(
    payload: AcceptInviteRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    try:
        accept_invite(db, raw_token=payload.token, password=payload.password, request=request)
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    return AuthMessageResponse(message="Invitation accepted. You may now sign in.")


@router.put("/{user_id}/status", response_model=AuthUserResponse)
def update_user_account_status(
    user_id: str,
    payload: UserStatusUpdateRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    verify_csrf(request)
    parsed_user_id = _parse_uuid(user_id, "user_id")
    try:
        updated = update_user_status(
            db,
            actor=current_user,
            target_user_id=parsed_user_id,
            is_active=payload.is_active,
            global_role=payload.global_role,
            request=request,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return AuthUserResponse(
        id=updated.id,
        email=updated.email,
        full_name=updated.full_name,
        global_role=updated.global_role,
        is_active=updated.is_active,
        email_verified=updated.email_verified,
        created_at=updated.created_at,
    )


@router.put("/{user_id}/brands/{brand_id}", response_model=BrandMembershipResponse)
def upsert_user_brand_membership(
    user_id: str,
    brand_id: str,
    payload: dict,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BrandMembershipResponse:
    verify_csrf(request)
    parsed_user_id = _parse_uuid(user_id, "user_id")
    parsed_brand_id = _parse_uuid(brand_id, "brand_id")
    role = str((payload or {}).get("role", "")).strip().lower()
    try:
        mem = assign_brand_membership(
            db,
            actor=current_user,
            target_user_id=parsed_user_id,
            brand_id=parsed_brand_id,
            role=role,
            request=request,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return BrandMembershipResponse(
        id=mem.id,
        user_id=mem.user_id,
        brand_id=mem.brand_id,
        brand_name=None,
        role=mem.role,
        created_at=mem.created_at,
    )


@router.delete("/{user_id}/brands/{brand_id}", response_model=AuthMessageResponse)
def delete_user_brand_membership(
    user_id: str,
    brand_id: str,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthMessageResponse:
    verify_csrf(request)
    parsed_user_id = _parse_uuid(user_id, "user_id")
    parsed_brand_id = _parse_uuid(brand_id, "brand_id")
    try:
        remove_brand_membership(
            db,
            actor=current_user,
            target_user_id=parsed_user_id,
            brand_id=parsed_brand_id,
            request=request,
        )
    except AuthError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return AuthMessageResponse(message="Brand membership removed.")
