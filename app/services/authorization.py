"""
BrandForge AI — Multi-Brand Authorization & User/Role Management Service (Phase 6C).
"""

import os
import secrets
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional, Sequence, Set, Tuple

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.database.models import (
    AuthToken,
    BrandMembership,
    BrandStrategy,
    User,
)
from app.services.auth import (
    AuthError,
    bootstrap_initial_owner,
    create_auth_token,
    get_current_user,
    hash_password,
    hash_token,
    normalize_email,
    record_auth_audit,
    revoke_all_user_sessions,
)
from app.services.crypto import is_production

BRAND_ROLES = ("admin", "brand_manager", "viewer")
GLOBAL_ROLES = ("owner", "member")


def _utc_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_owner(user: User) -> bool:
    return (user.global_role or "").strip().lower() == "owner"


def require_owner(current_user: User = Depends(get_current_user)) -> User:
    if not is_owner(current_user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Owner privileges are required for this action.",
        )
    return current_user


def get_user_brand_role(db: Session, user: User, brand_id: uuid.UUID) -> Optional[str]:
    if is_owner(user):
        return "owner"
    membership = db.execute(
        select(BrandMembership).where(
            BrandMembership.user_id == user.id,
            BrandMembership.brand_id == brand_id,
        )
    ).scalar_one_or_none()
    return membership.role if membership is not None else None


def require_brand_role(
    db: Session,
    user: User,
    brand_id: uuid.UUID,
    allowed_roles: Sequence[str],
) -> str:
    """
    Enforces brand-level access:
    - Global Owner is always authorized ('owner').
    - Otherwise, user must have a BrandMembership for brand_id with role in allowed_roles.
    """
    if is_owner(user):
        return "owner"
    role = get_user_brand_role(db, user, brand_id)
    if role is None or role not in allowed_roles:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access or modify this brand.",
        )
    return role


def list_accessible_brand_ids(db: Session, user: User) -> Optional[Set[uuid.UUID]]:
    """Returns None for global Owner (all brands), or the set of assigned brand_ids."""
    if is_owner(user):
        return None
    rows = db.execute(
        select(BrandMembership.brand_id).where(BrandMembership.user_id == user.id)
    ).scalars().all()
    return set(rows)


def require_brand_read(db: Session, user: User, brand_id: uuid.UUID) -> str:
    return require_brand_role(db, user, brand_id, ("admin", "brand_manager", "viewer"))


def require_brand_write(db: Session, user: User, brand_id: uuid.UUID) -> str:
    return require_brand_role(db, user, brand_id, ("admin", "brand_manager"))


def require_brand_admin(db: Session, user: User, brand_id: uuid.UUID) -> str:
    return require_brand_role(db, user, brand_id, ("admin",))


def require_resource_brand_access(
    db: Session,
    user: User,
    strategy_id: Optional[uuid.UUID],
    allowed_roles: Sequence[str],
) -> str:
    """
    Authorizes access to a child resource (post, automation, media, chat, social account).
    Unassigned/orphan resources (strategy_id is None) are restricted to the global Owner.
    """
    if is_owner(user):
        return "owner"
    if strategy_id is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the Owner can access unassigned resources.",
        )
    return require_brand_role(db, user, strategy_id, allowed_roles)


def filter_by_accessible_brands(stmt, strategy_id_col, db: Session, user: User):
    """Filters a SQLAlchemy select() statement to brands the user may access."""
    brand_ids = list_accessible_brand_ids(db, user)
    if brand_ids is None:
        return stmt
    if not brand_ids:
        return stmt.where(strategy_id_col.in_([]))
    return stmt.where(strategy_id_col.in_(brand_ids))


def is_owner_bootstrap_allowed() -> bool:
    if not is_production():
        return True
    return os.getenv("ALLOW_OWNER_BOOTSTRAP", "false").strip().lower() in (
        "true",
        "1",
        "yes",
        "on",
    )


def bootstrap_owner_and_backfill_brands(
    db: Session,
    *,
    email: str,
    password: str,
    full_name: str,
    request: Optional[Request] = None,
) -> User:
    if not is_owner_bootstrap_allowed():
        raise AuthError(
            "Owner bootstrap is disabled in production unless ALLOW_OWNER_BOOTSTRAP=true.",
            status_code=403,
        )
    owner = bootstrap_initial_owner(
        db,
        email=email,
        password=password,
        full_name=full_name,
    )
    # Assign existing unowned BrandStrategy rows to the initial Owner without altering content/posts
    brands = list(db.execute(select(BrandStrategy)).scalars().all())
    for brand in brands:
        if brand.owner_user_id is None:
            brand.owner_user_id = owner.id
            db.add(brand)
        existing_mem = db.execute(
            select(BrandMembership).where(
                BrandMembership.user_id == owner.id,
                BrandMembership.brand_id == brand.id,
            )
        ).scalar_one_or_none()
        if existing_mem is None:
            db.add(
                BrandMembership(
                    user_id=owner.id,
                    brand_id=brand.id,
                    role="admin",
                    created_by=owner.id,
                )
            )
    record_auth_audit(
        db,
        action="initial_owner_bootstrapped",
        actor_user_id=owner.id,
        resource_type="user",
        resource_id=str(owner.id),
        request=request,
        metadata={"backfilled_brands": len(brands)},
    )
    db.commit()
    db.refresh(owner)
    return owner


def invite_user(
    db: Session,
    *,
    actor: User,
    email: str,
    full_name: str,
    brand_assignments: Sequence[Tuple[uuid.UUID, str]],
    request: Optional[Request] = None,
) -> Tuple[User, str, int]:
    """
    Creates an unverified invited member account with a single-use invite token
    and assigns permitted brand memberships.
    Non-Owner Admins may only assign users to brands where they hold 'admin' role.
    """
    clean_email = normalize_email(email)
    if not clean_email:
        raise AuthError("Email is required.", status_code=422)

    # Validate all requested brand assignments before mutating
    validated_assignments: List[Tuple[uuid.UUID, str]] = []
    for brand_id, raw_role in brand_assignments:
        clean_role = (raw_role or "").strip().lower()
        if clean_role not in BRAND_ROLES:
            raise AuthError(
                f"Invalid brand role '{raw_role}'. Must be one of: {', '.join(BRAND_ROLES)}.",
                status_code=422,
            )
        brand = db.get(BrandStrategy, brand_id)
        if brand is None:
            raise AuthError("Target brand strategy not found.", status_code=404)
        require_brand_role(db, actor, brand_id, ("admin",))
        validated_assignments.append((brand_id, clean_role))

    if not is_owner(actor) and not validated_assignments:
        raise AuthError(
            "Brand Admins must specify at least one assigned brand when inviting a user.",
            status_code=403,
        )

    existing = db.execute(select(User).where(User.email == clean_email)).scalar_one_or_none()
    if existing is not None:
        raise AuthError("A user with this email already exists.", status_code=409)

    placeholder_pw = hash_password(secrets.token_urlsafe(32))
    user = User(
        email=clean_email,
        password_hash=placeholder_pw,
        full_name=full_name.strip(),
        global_role="member",
        is_active=True,
        email_verified=False,
        token_version=1,
    )
    db.add(user)
    db.flush()

    created_count = 0
    for brand_id, role in validated_assignments:
        db.add(
            BrandMembership(
                user_id=user.id,
                brand_id=brand_id,
                role=role,
                created_by=actor.id,
            )
        )
        created_count += 1

    record_auth_audit(
        db,
        action="user_invited",
        actor_user_id=actor.id,
        resource_type="user",
        resource_id=str(user.id),
        request=request,
        metadata={"brand_count": created_count},
    )
    db.commit()
    db.refresh(user)

    raw_invite = create_auth_token(db, user=user, purpose="invite")
    return user, raw_invite, created_count


def accept_invite(
    db: Session,
    *,
    raw_token: str,
    password: str,
    request: Optional[Request] = None,
    now_utc: Optional[datetime] = None,
) -> User:
    now = _utc_aware(now_utc or datetime.now(timezone.utc))
    token_digest = hash_token(raw_token or "")
    row = db.execute(
        select(AuthToken).where(
            AuthToken.token_hash == token_digest,
            AuthToken.purpose == "invite",
        )
    ).scalar_one_or_none()
    if row is None or row.consumed_at is not None or _utc_aware(row.expires_at) <= now:
        raise AuthError("Invalid or expired invitation token.", status_code=400)

    consume_res = db.execute(
        update(AuthToken)
        .where(AuthToken.id == row.id, AuthToken.consumed_at.is_(None))
        .values(consumed_at=now)
        .execution_options(synchronize_session=False)
    )
    if consume_res.rowcount == 0:
        db.rollback()
        raise AuthError("Invitation token has already been used.", status_code=400)

    user = db.get(User, row.user_id)
    if user is None or not user.is_active:
        db.rollback()
        raise AuthError("Invited user account is unavailable.", status_code=404)

    user.password_hash = hash_password(password)
    user.email_verified = True
    user.token_version = int(user.token_version or 1) + 1
    user.updated_at = now
    db.add(user)
    record_auth_audit(
        db,
        action="invite_accepted",
        actor_user_id=user.id,
        resource_type="user",
        resource_id=str(user.id),
        request=request,
    )
    db.commit()
    db.refresh(user)
    return user


def assign_brand_membership(
    db: Session,
    *,
    actor: User,
    target_user_id: uuid.UUID,
    brand_id: uuid.UUID,
    role: str,
    request: Optional[Request] = None,
) -> BrandMembership:
    clean_role = (role or "").strip().lower()
    if clean_role not in BRAND_ROLES:
        raise AuthError(
            f"Invalid brand role '{role}'. Must be one of: {', '.join(BRAND_ROLES)}.",
            status_code=422,
        )

    require_brand_role(db, actor, brand_id, ("admin",))

    target_user = db.get(User, target_user_id)
    if target_user is None:
        raise AuthError("Target user not found.", status_code=404)
    brand = db.get(BrandStrategy, brand_id)
    if brand is None:
        raise AuthError("Brand strategy not found.", status_code=404)

    membership = db.execute(
        select(BrandMembership).where(
            BrandMembership.user_id == target_user_id,
            BrandMembership.brand_id == brand_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        membership = BrandMembership(
            user_id=target_user_id,
            brand_id=brand_id,
            role=clean_role,
            created_by=actor.id,
        )
    else:
        membership.role = clean_role
        membership.updated_at = datetime.now(timezone.utc)
    db.add(membership)
    record_auth_audit(
        db,
        action="brand_membership_assigned",
        actor_user_id=actor.id,
        brand_id=brand_id,
        resource_type="brand_membership",
        resource_id=str(target_user_id),
        request=request,
        metadata={"role": clean_role},
    )
    db.commit()
    db.refresh(membership)
    return membership


def remove_brand_membership(
    db: Session,
    *,
    actor: User,
    target_user_id: uuid.UUID,
    brand_id: uuid.UUID,
    request: Optional[Request] = None,
) -> None:
    require_brand_role(db, actor, brand_id, ("admin",))
    membership = db.execute(
        select(BrandMembership).where(
            BrandMembership.user_id == target_user_id,
            BrandMembership.brand_id == brand_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise AuthError("Brand membership not found.", status_code=404)
    db.delete(membership)
    record_auth_audit(
        db,
        action="brand_membership_removed",
        actor_user_id=actor.id,
        brand_id=brand_id,
        resource_type="brand_membership",
        resource_id=str(target_user_id),
        request=request,
    )
    db.commit()


def update_user_status(
    db: Session,
    *,
    actor: User,
    target_user_id: uuid.UUID,
    is_active: Optional[bool] = None,
    global_role: Optional[str] = None,
    request: Optional[Request] = None,
) -> User:
    if not is_owner(actor):
        raise AuthError("Only the Owner can modify user status or global roles.", status_code=403)

    target = db.get(User, target_user_id)
    if target is None:
        raise AuthError("User not found.", status_code=404)

    if target.id == actor.id and is_active is False:
        raise AuthError("Owner cannot deactivate their own account.", status_code=400)

    if global_role is not None:
        clean_global = global_role.strip().lower()
        if clean_global not in GLOBAL_ROLES:
            raise AuthError("Invalid global_role. Must be 'owner' or 'member'.", status_code=422)
        target.global_role = clean_global

    if is_active is not None:
        target.is_active = bool(is_active)
        if not target.is_active:
            target.token_version = int(target.token_version or 1) + 1
            revoke_all_user_sessions(db, user_id=target.id)

    target.updated_at = datetime.now(timezone.utc)
    db.add(target)
    record_auth_audit(
        db,
        action="user_status_updated",
        actor_user_id=actor.id,
        resource_type="user",
        resource_id=str(target.id),
        request=request,
        metadata={"is_active": target.is_active, "global_role": target.global_role},
    )
    db.commit()
    db.refresh(target)
    return target


def list_visible_users(db: Session, *, actor: User) -> List[User]:
    if is_owner(actor):
        return list(db.execute(select(User).order_by(User.created_at.asc())).scalars().all())

    admin_brand_ids = list(
        db.execute(
            select(BrandMembership.brand_id).where(
                BrandMembership.user_id == actor.id,
                BrandMembership.role == "admin",
            )
        ).scalars().all()
    )
    if not admin_brand_ids:
        return [actor]

    visible_user_ids = set(
        db.execute(
            select(BrandMembership.user_id).where(BrandMembership.brand_id.in_(admin_brand_ids))
        ).scalars().all()
    )
    visible_user_ids.add(actor.id)
    return list(
        db.execute(
            select(User).where(User.id.in_(visible_user_ids)).order_by(User.created_at.asc())
        ).scalars().all()
    )


def get_memberships_map(
    db: Session,
    *,
    user_ids: Sequence[uuid.UUID],
) -> Dict[uuid.UUID, List[Tuple[BrandMembership, Optional[str]]]]:
    if not user_ids:
        return {}
    rows = db.execute(
        select(BrandMembership, BrandStrategy.brand_name)
        .outerjoin(BrandStrategy, BrandStrategy.id == BrandMembership.brand_id)
        .where(BrandMembership.user_id.in_(user_ids))
        .order_by(BrandMembership.created_at.asc())
    ).all()
    result: Dict[uuid.UUID, List[Tuple[BrandMembership, Optional[str]]]] = {uid: [] for uid in user_ids}
    for mem, brand_name in rows:
        result.setdefault(mem.user_id, []).append((mem, brand_name))
    return result
