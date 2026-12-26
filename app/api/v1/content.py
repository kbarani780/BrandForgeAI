"""
BrandForge AI — Content & Calendar API Router.

Endpoints for managing scheduled posts, calendar workflows, editorial approvals,
lifecycle transitions, automated social publishing, and manual publishing confirmation.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import BrandStrategy, ScheduledPost, SocialAccount, User
from app.services.auth import get_current_user
from app.services.authorization import (
    filter_by_accessible_brands,
    require_resource_brand_access,
)
from app.schemas.content import (
    ContentStatsResponse,
    PostApproveRequest,
    PostImproveRequest,
    PostImproveResponse,
    PostManualPublishRequest,
    PostRejectRequest,
    PostScheduleRequest,
    ScheduledPostCreate,
    ScheduledPostResponse,
    ScheduledPostUpdate,
)
from app.services.content_generator import improve_post_content
from app.services.content_lifecycle import (
    ApprovalStatus,
    ContentStatus,
    InvalidStateTransitionError,
    transition_post,
    validate_transition,
)
from app.services.image_generator import (
    build_pending_image_metadata,
    get_image_provider_status,
    is_image_auto_generate_enabled,
    schedule_post_image_generation,
)
from app.services.linkedin_oauth import is_linkedin_manual_mode
from app.services.publisher.manager import publishing_manager
from app.services.scheduler import to_utc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Content & Calendar"])


def _get_authorized_post(
    db: Session,
    current_user: User,
    post_id: str,
    allowed_roles: tuple[str, ...],
) -> ScheduledPost:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")
    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")
    require_resource_brand_access(db, current_user, post.strategy_id, allowed_roles)
    return post


@router.get(
    "/content/stats",
    response_model=ContentStatsResponse,
    summary="Content Lifecycle Statistics",
    description="Aggregated counts of all content queue posts by lifecycle status.",
)
def get_content_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ContentStatsResponse:
    def _count(stmt):
        return db.scalar(filter_by_accessible_brands(stmt, ScheduledPost.strategy_id, db, current_user)) or 0

    total_posts = _count(select(func.count(ScheduledPost.id)))
    draft_posts = _count(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.status == ContentStatus.DRAFT.value)
    )
    pending_approvals = _count(
        select(func.count(ScheduledPost.id)).where(
            ScheduledPost.status != ContentStatus.DRAFT.value,
            or_(
                ScheduledPost.status == ContentStatus.PENDING_APPROVAL.value,
                ScheduledPost.approval_status == ApprovalStatus.PENDING.value,
            ),
        )
    )
    scheduled_posts = _count(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.status == ContentStatus.SCHEDULED.value)
    )
    published_posts = _count(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.status == ContentStatus.PUBLISHED.value)
    )
    failed_posts = _count(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.status == ContentStatus.FAILED.value)
    )

    now = datetime.now(timezone.utc)
    stmt = filter_by_accessible_brands(
        select(ScheduledPost)
        .where(
            ScheduledPost.status == ContentStatus.SCHEDULED.value,
            ScheduledPost.scheduled_time >= now,
        )
        .order_by(ScheduledPost.scheduled_time.asc())
        .limit(5),
        ScheduledPost.strategy_id,
        db,
        current_user,
    )
    upcoming = db.execute(stmt).scalars().all()

    return ContentStatsResponse(
        total_posts=total_posts,
        draft_posts=draft_posts,
        pending_approvals=pending_approvals,
        scheduled_posts=scheduled_posts,
        published_posts=published_posts,
        failed_posts=failed_posts,
        upcoming_posts=[ScheduledPostResponse.model_validate(p) for p in upcoming],
    )


@router.get(
    "/content/posts",
    response_model=List[ScheduledPostResponse],
    summary="List Scheduled Posts",
    description="Lists queued content with optional platform and status filters.",
)
def list_posts(
    platform: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    approval_status: Optional[str] = Query(default=None),
    brand_name: Optional[str] = Query(default=None),
    automation_id: Optional[str] = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ScheduledPostResponse]:
    stmt = filter_by_accessible_brands(select(ScheduledPost), ScheduledPost.strategy_id, db, current_user)

    if platform:
        stmt = stmt.where(func.lower(ScheduledPost.platform) == platform.lower().strip())
    if status:
        stmt = stmt.where(func.lower(ScheduledPost.status) == status.lower().strip())
    if approval_status:
        stmt = stmt.where(func.lower(ScheduledPost.approval_status) == approval_status.lower().strip())
    if brand_name:
        stmt = stmt.where(func.lower(ScheduledPost.brand_name) == brand_name.lower().strip())
    if automation_id:
        try:
            stmt = stmt.where(ScheduledPost.automation_id == uuid.UUID(automation_id))
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid automation_id format.")

    stmt = stmt.order_by(
        ScheduledPost.scheduled_time.asc().nulls_last(),
        ScheduledPost.created_at.desc(),
    ).offset(skip).limit(limit)
    posts = db.execute(stmt).scalars().all()
    return [ScheduledPostResponse.model_validate(p) for p in posts]


@router.post(
    "/content/posts",
    response_model=ScheduledPostResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Scheduled Post",
)
def create_post(
    payload: ScheduledPostCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    require_resource_brand_access(db, current_user, payload.strategy_id, ("admin", "brand_manager"))
    target_status = payload.status.lower().strip()
    target_approval = payload.approval_status.lower().strip()

    # Enforce approval guardrail on creation
    if target_status == ContentStatus.SCHEDULED.value and target_approval != ApprovalStatus.APPROVED.value:
        target_approval = ApprovalStatus.APPROVED.value

    if payload.social_account_id is not None:
        sa = db.get(SocialAccount, payload.social_account_id)
        if not sa:
            raise HTTPException(status_code=404, detail="Selected social_account_id was not found.")
        require_resource_brand_access(db, current_user, sa.strategy_id, ("admin", "brand_manager"))
        if payload.strategy_id is not None and sa.strategy_id is not None and sa.strategy_id != payload.strategy_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Selected social_account_id belongs to a different brand.",
            )
    if payload.strategy_id is not None and not db.get(BrandStrategy, payload.strategy_id):
        raise HTTPException(status_code=404, detail="Selected strategy_id was not found.")

    if payload.status == ContentStatus.SCHEDULED.value and payload.scheduled_time is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="scheduled_time is required when creating a scheduled post.",
        )

    if payload.timezone:
        try:
            ZoneInfo(payload.timezone)
        except (ZoneInfoNotFoundError, KeyError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid timezone '{payload.timezone}'. Use a valid IANA timezone such as 'Asia/Kolkata'.",
            )

    utc_scheduled = (
        to_utc(payload.scheduled_time, payload.timezone or "Asia/Kolkata")
        if payload.scheduled_time is not None
        else None
    )
    if target_status == ContentStatus.SCHEDULED.value and utc_scheduled is not None:
        if utc_scheduled < datetime.now(timezone.utc) - timedelta(minutes=2):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Scheduled time must be in the future.",
            )
    normalized_platform = payload.platform.lower().strip()
    effective_publish_mode = (
        "manual"
        if (normalized_platform == "linkedin" and is_linkedin_manual_mode())
        else (payload.publish_mode or "auto").lower().strip()
    )

    post = ScheduledPost(
        brand_name=payload.brand_name,
        platform=normalized_platform,
        headline=payload.headline,
        content=payload.content,
        hashtags=payload.hashtags,
        call_to_action=payload.call_to_action,
        media_urls=payload.media_urls,
        image_metadata=payload.image_metadata,
        timezone=payload.timezone,
        scheduled_time=utc_scheduled,
        publish_mode=effective_publish_mode,
        automation_id=payload.automation_id,
        strategy_id=payload.strategy_id,
        social_account_id=payload.social_account_id,
        status=target_status,
        approval_status=target_approval,
    )
    db.add(post)
    db.commit()
    db.refresh(post)

    # Auto-generate image in background if eligible and not explicitly disabled
    img_status = get_image_provider_status()
    should_auto = (
        payload.generate_image is True
        or (payload.generate_image is None and is_image_auto_generate_enabled())
    )
    if (
        should_auto
        and img_status["configured"]
        and not post.media_urls
        and post.status != ContentStatus.PUBLISHED.value
    ):
        job_id = str(uuid.uuid4())
        post.image_metadata = build_pending_image_metadata(post=post, job_id=job_id)
        db.add(post)
        db.commit()
        db.refresh(post)
        schedule_post_image_generation(post.id, job_id=job_id)

    return ScheduledPostResponse.model_validate(post)


@router.get(
    "/content/posts/{post_id}",
    response_model=ScheduledPostResponse,
    summary="Get Post Details",
)
def get_post(
    post_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager", "viewer"))
    return ScheduledPostResponse.model_validate(post)


@router.put(
    "/content/posts/{post_id}",
    response_model=ScheduledPostResponse,
    summary="Update Post Content & Schedule",
)
def update_post(
    post_id: str,
    payload: ScheduledPostUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    if post.social_account_id is not None:
        sa = db.get(SocialAccount, post.social_account_id)
        if sa is not None:
            require_resource_brand_access(db, current_user, sa.strategy_id, ("admin", "brand_manager"))
            if post.strategy_id is not None and sa.strategy_id is not None and sa.strategy_id != post.strategy_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Post's linked social account belongs to a different brand.",
                )

    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot edit content or status of an already published post.",
        )
    if post.status == ContentStatus.PUBLISHING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Post is currently being published. Wait for publishing to finish before editing.",
        )

    update_data = payload.model_dump(exclude_unset=True)

    if "social_account_id" in update_data and update_data["social_account_id"] is not None:
        if not db.get(SocialAccount, update_data["social_account_id"]):
            raise HTTPException(status_code=404, detail="Selected social_account_id was not found.")

    if "timezone" in update_data and update_data["timezone"]:
        try:
            ZoneInfo(update_data["timezone"])
        except (ZoneInfoNotFoundError, KeyError):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid timezone '{update_data['timezone']}'. Use a valid IANA timezone such as 'Asia/Kolkata'.",
            )

    # Validate status transition if requested and actually changing
    if "status" in update_data and update_data["status"] is not None:
        target_status = update_data.pop("status").lower().strip()
        if target_status != (post.status or "").lower().strip():
            try:
                transition_post(post, target_status)
            except InvalidStateTransitionError as exc:
                raise HTTPException(status_code=400, detail=str(exc))

    if "scheduled_time" in update_data:
        raw_dt = update_data.pop("scheduled_time")
        if raw_dt is None:
            post.scheduled_time = None
        else:
            effective_tz = update_data.get("timezone") or post.timezone or "Asia/Kolkata"
            utc_dt = to_utc(raw_dt, from_tz_name=effective_tz)
            if post.status == ContentStatus.SCHEDULED.value and utc_dt < datetime.now(timezone.utc) - timedelta(minutes=2):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Scheduled time must be in the future.",
                )
            post.scheduled_time = utc_dt

    if "publish_mode" in update_data and update_data["publish_mode"] is not None:
        requested_mode = update_data.pop("publish_mode").lower().strip()
        target_platform = (update_data.get("platform") or post.platform or "").lower().strip()
        post.publish_mode = (
            "manual"
            if (target_platform == "linkedin" and is_linkedin_manual_mode())
            else requested_mode
        )
    elif (update_data.get("platform") or post.platform or "").lower().strip() == "linkedin" and is_linkedin_manual_mode():
        post.publish_mode = "manual"

    for field, val in update_data.items():
        setattr(post, field, val)

    post.updated_at = datetime.now(timezone.utc)
    db.add(post)
    db.commit()
    db.refresh(post)
    return ScheduledPostResponse.model_validate(post)



@router.delete(
    "/content/posts/{post_id}",
    summary="Delete Post",
)
def delete_post(
    post_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))
    parsed_id = post.id

    db.delete(post)
    db.commit()
    return {"message": "Post successfully deleted", "id": str(parsed_id)}


@router.post(
    "/content/posts/{post_id}/approve",
    response_model=ScheduledPostResponse,
    summary="Approve Pending Post",
)
def approve_post(
    post_id: str,
    payload: Optional[PostApproveRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    approver = payload.approved_by if payload else "Editorial Team"
    try:
        transition_post(post, ContentStatus.SCHEDULED.value, approved_by=approver)
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db.add(post)
    db.commit()
    db.refresh(post)
    return ScheduledPostResponse.model_validate(post)



@router.post(
    "/content/posts/{post_id}/reject",
    response_model=ScheduledPostResponse,
    summary="Reject Post with Reason",
)
def reject_post(
    post_id: str,
    payload: PostRejectRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    try:
        transition_post(
            post,
            ContentStatus.REJECTED.value,
            rejection_reason=payload.rejection_reason,
        )
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db.add(post)
    db.commit()
    db.refresh(post)
    return ScheduledPostResponse.model_validate(post)



@router.post(
    "/content/posts/{post_id}/schedule",
    response_model=ScheduledPostResponse,
    summary="Schedule or Reschedule Post",
    description="Sets a verified future timestamp and transitions content to scheduled state.",
)
def schedule_post(
    post_id: str,
    payload: PostScheduleRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    if post.social_account_id is not None:
        sa = db.get(SocialAccount, post.social_account_id)
        if sa is not None:
            require_resource_brand_access(db, current_user, sa.strategy_id, ("admin", "brand_manager"))
            if post.strategy_id is not None and sa.strategy_id is not None and sa.strategy_id != post.strategy_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Post's linked social account belongs to a different brand.",
                )

    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot reschedule an already published post.",
        )

    if post.status == ContentStatus.PUBLISHING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot reschedule while post is currently publishing. Wait for publishing to finish.",
        )

    if post.status == ContentStatus.REJECTED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot schedule rejected content. Please edit the post into draft status first.",
        )

    user_tz = (payload.timezone or post.timezone or "Asia/Kolkata").strip()
    try:
        ZoneInfo(user_tz)
    except (ZoneInfoNotFoundError, KeyError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid timezone '{user_tz}'. Use a valid IANA timezone such as 'Asia/Kolkata'.",
        )

    utc_time = to_utc(payload.scheduled_time, from_tz_name=user_tz)

    now = datetime.now(timezone.utc)
    if utc_time < now - timedelta(minutes=2):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Scheduled time must be in the future.",
        )

    # Prevent duplicate scheduling of another post on the same brand & platform at the same minute
    window_start = utc_time - timedelta(seconds=59)
    window_end = utc_time + timedelta(seconds=59)
    conflict_stmt = select(ScheduledPost).where(
        ScheduledPost.id != post.id,
        func.lower(ScheduledPost.brand_name) == (post.brand_name or "").lower(),
        func.lower(ScheduledPost.platform) == (post.platform or "").lower(),
        ScheduledPost.status == ContentStatus.SCHEDULED.value,
        ScheduledPost.scheduled_time >= window_start,
        ScheduledPost.scheduled_time <= window_end,
    )
    conflicting = db.execute(conflict_stmt).scalars().first()
    if conflicting is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Another {post.platform} post for {post.brand_name} is already scheduled at that time. "
                "Please choose a different time slot at least 1 minute apart."
            ),
        )

    try:
        transition_post(post, ContentStatus.SCHEDULED.value)
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    post.scheduled_time = utc_time
    post.timezone = user_tz
    if (post.platform or "").lower().strip() == "linkedin" and is_linkedin_manual_mode():
        post.publish_mode = "manual"
    elif payload.publish_mode:
        post.publish_mode = payload.publish_mode.lower().strip()

    db.add(post)
    db.commit()
    db.refresh(post)
    return ScheduledPostResponse.model_validate(post)



@router.post(
    "/content/posts/{post_id}/retry",
    response_model=ScheduledPostResponse,
    summary="Retry Failed Post",
    description="Resets a failed post back into the scheduled queue.",
)
def retry_failed_post(
    post_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    if post.status != ContentStatus.FAILED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Only failed posts can be retried. Current status is '{post.status}'.",
        )

    if (post.platform_post_id or "").strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Cannot automatically retry post because platform_post_id '{post.platform_post_id}' "
                "is already recorded. Verify on the platform to avoid duplicate publishing."
            ),
        )

    try:
        transition_post(post, ContentStatus.SCHEDULED.value)
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    db.add(post)
    db.commit()
    db.refresh(post)
    return ScheduledPostResponse.model_validate(post)



@router.post(
    "/content/posts/{post_id}/publish",
    response_model=ScheduledPostResponse,
    summary="Publish Post via Dedicated Platform Adapter",
    description="Executes publication through the provider-based publishing architecture. Never simulates success.",
)
async def publish_post_endpoint(
    post_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    if post.social_account_id is not None:
        sa = db.get(SocialAccount, post.social_account_id)
        if sa is not None:
            require_resource_brand_access(db, current_user, sa.strategy_id, ("admin", "brand_manager"))
            if post.strategy_id is not None and sa.strategy_id is not None and sa.strategy_id != post.strategy_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Post's linked social account belongs to a different brand.",
                )

    if post.status == ContentStatus.PUBLISHED.value:
        return ScheduledPostResponse.model_validate(post)

    if post.status == ContentStatus.PUBLISHING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Post is already being published. Please wait for the current attempt to finish.",
        )

    if post.status in (ContentStatus.DRAFT.value, ContentStatus.PENDING_APPROVAL.value, ContentStatus.REJECTED.value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot publish post in '{post.status}' state. Content must be approved or scheduled first.",
        )

    result = await publishing_manager.publish_post(post, db)

    if not result.success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=result.error_message or "Publishing failed. Platform rejected the request.",
        )

    return ScheduledPostResponse.model_validate(post)


@router.get(
    "/content/posts/{post_id}/manual-prep",
    summary="Prepare Manual Publishing",
    description="Formats caption and hashtags and provides destination platform URL. Never modifies publication status.",
)
def prepare_manual_publish(
    post_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager", "viewer"))

    parts = []
    if post.headline and post.headline.strip():
        parts.append(post.headline.strip())
    if post.content and post.content.strip():
        parts.append(post.content.strip())
    if post.call_to_action and post.call_to_action.strip():
        parts.append(post.call_to_action.strip())
    if post.hashtags:
        formatted_tags = [
            tag if tag.startswith("#") else f"#{tag}"
            for tag in post.hashtags
            if tag and tag.strip()
        ]
        if formatted_tags:
            parts.append(" ".join(formatted_tags))

    formatted_text = "\n\n".join(parts)

    platform_urls = {
        "linkedin": "https://www.linkedin.com/feed/",
        "instagram": "https://www.instagram.com/",
        "facebook": "https://www.facebook.com/",
    }
    target_url = platform_urls.get(post.platform.lower().strip(), "https://www.linkedin.com/feed/")

    return {
        "id": str(post.id),
        "platform": post.platform,
        "status": post.status,
        "formatted_text": formatted_text,
        "headline": post.headline,
        "content": post.content,
        "hashtags": post.hashtags or [],
        "call_to_action": post.call_to_action,
        "media_urls": post.media_urls or [],
        "platform_url": target_url,
        "message": "Content prepared for manual copy. Status remains unchanged until explicit user confirmation.",
    }


@router.post(
    "/content/posts/{post_id}/manual-publish",
    response_model=ScheduledPostResponse,
    summary="Confirm Manual Publication",
    description="Explicitly records that the user has manually published this post. Prevents duplicate manual confirmation.",
)
def confirm_manual_publish(
    post_id: str,
    payload: Optional[PostManualPublishRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    # Prevent duplicate confirmation
    if post.social_account_id is not None:
        sa = db.get(SocialAccount, post.social_account_id)
        if sa is not None:
            require_resource_brand_access(db, current_user, sa.strategy_id, ("admin", "brand_manager"))
            if post.strategy_id is not None and sa.strategy_id is not None and sa.strategy_id != post.strategy_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Post's linked social account belongs to a different brand.",
                )

    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Post is already published. Duplicate manual confirmation is prevented.",
        )

    # Validate state: can only confirm approved, scheduled, or failed posts
    if post.status in (ContentStatus.DRAFT.value, ContentStatus.PENDING_APPROVAL.value, ContentStatus.REJECTED.value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Cannot publish post in '{post.status}' state. Content must be approved or scheduled first.",
        )

    if payload and not payload.confirm_published:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation is required to mark post as manually published.",
        )

    try:
        transition_post(post, ContentStatus.PUBLISHED.value)
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    now = datetime.now(timezone.utc)
    post.published_at = now
    post.publication_method = "manual"
    post.publish_mode = "manual"
    post.manual_published_by = payload.published_by if (payload and payload.published_by) else "Self"
    post.manual_notes = payload.manual_notes if payload else None
    post.platform_post_url = payload.platform_post_url if (payload and payload.platform_post_url) else None
    post.platform_post_id = f"manual_{uuid.uuid4().hex[:10]}"
    post.error_message = None
    post.updated_at = now

    db.add(post)
    db.commit()
    db.refresh(post)
    return ScheduledPostResponse.model_validate(post)



@router.post(
    "/content/posts/{post_id}/improve",
    response_model=PostImproveResponse,
    summary="Improve Post Content with AI",
    description="Improves grammar, clarity, engagement, hashtags, and brand voice for an unpublished post.",
)
async def improve_post_endpoint(
    post_id: str,
    payload: Optional[PostImproveRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PostImproveResponse:
    post = _get_authorized_post(db, current_user, post_id, ("admin", "brand_manager"))

    if post.social_account_id is not None:
        sa = db.get(SocialAccount, post.social_account_id)
        if sa is not None:
            require_resource_brand_access(db, current_user, sa.strategy_id, ("admin", "brand_manager"))
            if post.strategy_id is not None and sa.strategy_id is not None and sa.strategy_id != post.strategy_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Post's linked social account belongs to a different brand.",
                )

    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot modify content of an already published post.",
        )

    req = payload or PostImproveRequest()
    improved = await improve_post_content(
        brand_name=post.brand_name,
        platform=post.platform,
        headline=post.headline,
        content=post.content,
        hashtags=post.hashtags or [],
        call_to_action=post.call_to_action,
        focus=req.focus,
        brand_voice=req.brand_voice or "Professional & Authoritative",
        custom_instruction=req.custom_instruction,
    )

    applied = False
    if req.apply_changes:
        post.headline = improved["headline"]
        post.content = improved["content"]
        post.hashtags = improved["hashtags"]
        post.call_to_action = improved["call_to_action"]
        post.updated_at = datetime.now(timezone.utc)
        db.add(post)
        db.commit()
        db.refresh(post)
        applied = True

    return PostImproveResponse(
        post_id=post.id,
        headline=improved["headline"],
        content=improved["content"],
        hashtags=improved["hashtags"],
        call_to_action=improved["call_to_action"],
        summary=improved["summary"],
        used_ai=bool(improved.get("used_ai", False)),
        applied=applied,
    )
