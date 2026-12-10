"""
BrandForge AI — Content & Calendar API Router.

Endpoints for managing scheduled posts, calendar workflows, editorial approvals,
lifecycle transitions, automated social publishing, and manual publishing confirmation.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.database.models import ScheduledPost, SocialAccount
from app.schemas.content import (
    ContentStatsResponse,
    PostApproveRequest,
    PostManualPublishRequest,
    PostRejectRequest,
    PostScheduleRequest,
    ScheduledPostCreate,
    ScheduledPostResponse,
    ScheduledPostUpdate,
)
from app.services.content_lifecycle import (
    ApprovalStatus,
    ContentStatus,
    InvalidStateTransitionError,
    transition_post,
    validate_transition,
)
from app.services.linkedin_oauth import is_linkedin_manual_mode
from app.services.publisher.manager import publishing_manager
from app.services.scheduler import to_utc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Content & Calendar"])


@router.get(
    "/content/stats",
    response_model=ContentStatsResponse,
    summary="Content Lifecycle Statistics",
    description="Aggregated counts of all content queue posts by lifecycle status.",
)
def get_content_stats(db: Session = Depends(get_db)) -> ContentStatsResponse:
    total_posts = db.scalar(select(func.count(ScheduledPost.id))) or 0
    draft_posts = (
        db.scalar(
            select(func.count(ScheduledPost.id)).where(
                ScheduledPost.status == ContentStatus.DRAFT.value
            )
        )
        or 0
    )
    pending_approvals = (
        db.scalar(
            select(func.count(ScheduledPost.id)).where(
                ScheduledPost.status != ContentStatus.DRAFT.value,
                or_(
                    ScheduledPost.status == ContentStatus.PENDING_APPROVAL.value,
                    ScheduledPost.approval_status == ApprovalStatus.PENDING.value,
                ),
            )
        )
        or 0
    )
    scheduled_posts = (
        db.scalar(
            select(func.count(ScheduledPost.id)).where(
                ScheduledPost.status == ContentStatus.SCHEDULED.value
            )
        )
        or 0
    )
    published_posts = (
        db.scalar(
            select(func.count(ScheduledPost.id)).where(
                ScheduledPost.status == ContentStatus.PUBLISHED.value
            )
        )
        or 0
    )
    failed_posts = (
        db.scalar(
            select(func.count(ScheduledPost.id)).where(
                ScheduledPost.status == ContentStatus.FAILED.value
            )
        )
        or 0
    )

    now = datetime.now(timezone.utc)
    stmt = (
        select(ScheduledPost)
        .where(
            ScheduledPost.status == ContentStatus.SCHEDULED.value,
            ScheduledPost.scheduled_time >= now,
        )
        .order_by(ScheduledPost.scheduled_time.asc())
        .limit(5)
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
    db: Session = Depends(get_db),
) -> List[ScheduledPostResponse]:
    stmt = select(ScheduledPost)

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
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    target_status = payload.status.lower().strip()
    target_approval = payload.approval_status.lower().strip()

    # Enforce approval guardrail on creation
    if target_status == ContentStatus.SCHEDULED.value and target_approval != ApprovalStatus.APPROVED.value:
        target_approval = ApprovalStatus.APPROVED.value

    if payload.social_account_id is not None and not db.get(SocialAccount, payload.social_account_id):
        raise HTTPException(status_code=404, detail="Selected social_account_id was not found.")

    if payload.status == ContentStatus.SCHEDULED.value and payload.scheduled_time is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="scheduled_time is required when creating a scheduled post.",
        )

    utc_scheduled = (
        to_utc(payload.scheduled_time, payload.timezone or "Asia/Kolkata")
        if payload.scheduled_time is not None
        else None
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
    return ScheduledPostResponse.model_validate(post)


@router.get(
    "/content/posts/{post_id}",
    response_model=ScheduledPostResponse,
    summary="Get Post Details",
)
def get_post(
    post_id: str,
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

    return ScheduledPostResponse.model_validate(post)


@router.put(
    "/content/posts/{post_id}",
    response_model=ScheduledPostResponse,
    summary="Update Post Content & Schedule",
)
def update_post(
    post_id: str,
    payload: ScheduledPostUpdate,
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot edit content or status of an already published post.",
        )

    update_data = payload.model_dump(exclude_unset=True)

    if "social_account_id" in update_data and update_data["social_account_id"] is not None:
        if not db.get(SocialAccount, update_data["social_account_id"]):
            raise HTTPException(status_code=404, detail="Selected social_account_id was not found.")

    # Validate status transition if requested
    if "status" in update_data and update_data["status"] is not None:
        target_status = update_data.pop("status").lower().strip()
        try:
            transition_post(post, target_status)
        except InvalidStateTransitionError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    if "scheduled_time" in update_data and update_data["scheduled_time"] is not None:
        raw_dt = update_data.pop("scheduled_time")
        post.scheduled_time = to_utc(raw_dt)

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
    db: Session = Depends(get_db),
):
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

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
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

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
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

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
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

    if post.status == ContentStatus.REJECTED.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot schedule rejected content. Please edit the post into draft status first.",
        )

    user_tz = payload.timezone or "Asia/Kolkata"
    utc_time = to_utc(payload.scheduled_time, from_tz_name=user_tz)

    now = datetime.now(timezone.utc)
    if utc_time < now - timedelta(minutes=2):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Scheduled time must be in the future.",
        )

    post.scheduled_time = utc_time
    if payload.publish_mode:
        post.publish_mode = payload.publish_mode.lower().strip()

    try:
        transition_post(post, ContentStatus.SCHEDULED.value)
    except InvalidStateTransitionError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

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
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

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
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

    if post.status == ContentStatus.PUBLISHED.value:
        return ScheduledPostResponse.model_validate(post)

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
    db: Session = Depends(get_db),
):
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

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
    db: Session = Depends(get_db),
) -> ScheduledPostResponse:
    try:
        parsed_id = uuid.UUID(post_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid post_id format.")

    post = db.get(ScheduledPost, parsed_id)
    if not post:
        raise HTTPException(status_code=404, detail="Post not found.")

    # Prevent duplicate confirmation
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
