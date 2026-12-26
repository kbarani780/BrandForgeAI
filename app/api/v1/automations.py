"""
BrandForge AI — Automations API Router.

Endpoints for managing brand growth automations, triggering runs,
and aggregating automation metrics.
"""

import logging
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import BrandStrategy, get_db
from app.database.models import Automation, AutomationExecution, ScheduledPost, SocialAccount, User
from app.services.auth import get_current_user
from app.services.authorization import (
    filter_by_accessible_brands,
    require_brand_write,
    require_resource_brand_access,
)
from app.schemas.automation import (
    AutomationCreate,
    AutomationExecutionResponse,
    AutomationResponse,
    AutomationStatsResponse,
    AutomationUpdate,
)
from app.services.automation_builder import build_automations_from_strategy
from app.services.automation_runner import calculate_next_execution, execute_automation, safe_zoneinfo

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Automations"])


def _to_automation_response(auto: Automation, db: Session) -> AutomationResponse:
    posts_count = db.scalar(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.automation_id == auto.id)
    ) or 0
    executions_count = db.scalar(
        select(func.count(AutomationExecution.id)).where(AutomationExecution.automation_id == auto.id)
    ) or 0

    resolved_platforms = list(getattr(auto, "platforms", None) or []) or ([auto.platform] if auto.platform else [])
    return AutomationResponse(
        id=auto.id,
        strategy_id=auto.strategy_id,
        social_account_id=auto.social_account_id,
        brand_name=auto.brand_name,
        name=auto.name,
        platform=auto.platform,
        platforms=resolved_platforms,
        description=auto.description,
        status=auto.status,
        frequency=auto.frequency,
        preferred_days=auto.preferred_days or [],
        preferred_time=auto.preferred_time,
        timezone=auto.timezone,
        posts_per_day=getattr(auto, "posts_per_day", 1) or 1,
        publish_mode=getattr(auto, "publish_mode", "manual") or "manual",
        retry_count=getattr(auto, "retry_count", 0) or 0,
        max_retries=getattr(auto, "max_retries", 3) or 3,
        content_type=auto.content_type,
        brand_voice=auto.brand_voice,
        target_audience=auto.target_audience,
        content_language=auto.content_language,
        hashtag_preferences=auto.hashtag_preferences or [],
        approval_required=auto.approval_required,
        start_date=auto.start_date,
        end_date=getattr(auto, "end_date", None),
        next_execution_at=auto.next_execution_at,
        last_executed_at=auto.last_executed_at,
        created_at=auto.created_at,
        updated_at=auto.updated_at,
        posts_count=posts_count,
        executions_count=executions_count,
    )


def _get_authorized_automation(
    db: Session,
    current_user: User,
    automation_id: str,
    allowed_roles: tuple[str, ...],
) -> Automation:
    try:
        parsed_id = uuid.UUID(automation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid automation_id format.")
    auto = db.get(Automation, parsed_id)
    if not auto:
        raise HTTPException(status_code=404, detail="Automation not found.")
    require_resource_brand_access(db, current_user, auto.strategy_id, allowed_roles)
    return auto


@router.post(
    "/automations",
    response_model=AutomationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Recurring Automation Workflow",
    description="Creates a user-configured recurring content automation with timezone, platform(s), frequency, and safety mode.",
)
def create_automation(
    payload: AutomationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    require_resource_brand_access(db, current_user, payload.strategy_id, ("admin", "brand_manager"))
    if payload.strategy_id is not None and not db.get(BrandStrategy, payload.strategy_id):
        raise HTTPException(status_code=404, detail="Selected strategy_id was not found.")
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

    tz_name = (payload.timezone or "UTC").strip() or "UTC"
    safe_zoneinfo(tz_name)  # normalizes / logs safely

    normalized_platforms = [
        p.strip().lower() for p in (payload.platforms or []) if p and p.strip()
    ]
    primary_platform = (payload.platform or "").strip().lower()
    if not normalized_platforms and primary_platform and primary_platform != "multi-platform":
        normalized_platforms = [primary_platform]
    if len(normalized_platforms) > 1 and primary_platform not in ("multi-platform", "planning", "approval"):
        primary_platform = normalized_platforms[0]

    publish_mode = (payload.publish_mode or "manual").strip().lower()
    if publish_mode not in ("auto", "manual"):
        raise HTTPException(status_code=400, detail="publish_mode must be 'auto' or 'manual'.")

    auto = Automation(
        strategy_id=payload.strategy_id,
        social_account_id=payload.social_account_id,
        brand_name=payload.brand_name.strip(),
        name=payload.name.strip(),
        platform=primary_platform or "instagram",
        platforms=normalized_platforms,
        description=payload.description,
        status="active",
        frequency=(payload.frequency or "daily").strip().lower(),
        preferred_days=payload.preferred_days,
        preferred_time=payload.preferred_time,
        timezone=tz_name,
        posts_per_day=payload.posts_per_day,
        publish_mode=publish_mode,
        content_type=payload.content_type,
        brand_voice=payload.brand_voice,
        target_audience=payload.target_audience,
        content_language=payload.content_language,
        hashtag_preferences=payload.hashtag_preferences,
        approval_required=payload.approval_required,
        start_date=payload.start_date,
        end_date=payload.end_date,
    )
    auto.next_execution_at = calculate_next_execution(auto)
    db.add(auto)
    db.commit()
    db.refresh(auto)
    return _to_automation_response(auto, db)


@router.post(
    "/brand/strategy/{strategy_id}/build-automations",
    response_model=List[AutomationResponse],
    summary="Build Automations from Brand Strategy",
    description="Transforms a saved brand strategy report into 6 persistent, customizable automation workflows.",
)
def build_automations_endpoint(
    strategy_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AutomationResponse]:
    try:
        parsed_uuid = uuid.UUID(strategy_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid strategy_id UUID format.")
    require_brand_write(db, current_user, parsed_uuid)

    strategy = db.get(BrandStrategy, parsed_uuid)
    if not strategy:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Brand strategy with ID '{strategy_id}' not found.",
        )

    automations = build_automations_from_strategy(strategy, db)
    return [_to_automation_response(a, db) for a in automations]


@router.get(
    "/automations/stats",
    response_model=AutomationStatsResponse,
    summary="Get Automation Center Analytics",
    description="Calculates real-time automation and content publishing metrics directly from the database.",
)
def get_automation_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationStatsResponse:
    total_automations = db.scalar(
        filter_by_accessible_brands(select(func.count(Automation.id)), Automation.strategy_id, db, current_user)
    ) or 0
    active_automations = db.scalar(
        filter_by_accessible_brands(
            select(func.count(Automation.id)).where(Automation.status == "active"),
            Automation.strategy_id,
            db,
            current_user,
        )
    ) or 0
    paused_automations = db.scalar(
        filter_by_accessible_brands(
            select(func.count(Automation.id)).where(Automation.status == "paused"),
            Automation.strategy_id,
            db,
            current_user,
        )
    ) or 0

    posts_scheduled = db.scalar(
        filter_by_accessible_brands(
            select(func.count(ScheduledPost.id)).where(ScheduledPost.status == "scheduled"),
            ScheduledPost.strategy_id,
            db,
            current_user,
        )
    ) or 0
    posts_published = db.scalar(
        filter_by_accessible_brands(
            select(func.count(ScheduledPost.id)).where(ScheduledPost.status == "published"),
            ScheduledPost.strategy_id,
            db,
            current_user,
        )
    ) or 0
    failed_exec_stmt = (
        select(func.count(AutomationExecution.id))
        .join(Automation, Automation.id == AutomationExecution.automation_id)
        .where(AutomationExecution.status == "failed")
    )
    failed_tasks = db.scalar(
        filter_by_accessible_brands(failed_exec_stmt, Automation.strategy_id, db, current_user)
    ) or 0

    upcoming_posts_count = db.scalar(
        filter_by_accessible_brands(
            select(func.count(ScheduledPost.id)).where(
                ScheduledPost.status.in_(["scheduled", "pending_approval", "draft"])
            ),
            ScheduledPost.strategy_id,
            db,
            current_user,
        )
    ) or 0

    return AutomationStatsResponse(
        total_automations=total_automations,
        active_automations=active_automations,
        paused_automations=paused_automations,
        posts_scheduled=posts_scheduled,
        posts_published=posts_published,
        failed_tasks=failed_tasks,
        upcoming_posts_count=upcoming_posts_count,
    )


@router.get(
    "/automations",
    response_model=List[AutomationResponse],
    summary="List Automations",
    description="Retrieves automation workflows with optional filtering by platform, status, or strategy ID.",
)
def list_automations(
    strategy_id: Optional[str] = Query(default=None),
    platform: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AutomationResponse]:
    query = filter_by_accessible_brands(select(Automation), Automation.strategy_id, db, current_user)

    if strategy_id:
        try:
            parsed = uuid.UUID(strategy_id)
            query = query.where(Automation.strategy_id == parsed)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid strategy_id UUID format.")

    if platform and platform.strip():
        query = query.where(func.lower(Automation.platform) == platform.strip().lower())

    if status_filter and status_filter.strip():
        query = query.where(func.lower(Automation.status) == status_filter.strip().lower())

    query = query.order_by(Automation.created_at.desc())
    records = db.execute(query).scalars().all()
    return [_to_automation_response(r, db) for r in records]


@router.get(
    "/automations/{automation_id}",
    response_model=AutomationResponse,
    summary="Get Automation Details",
)
def get_automation(
    automation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    auto = _get_authorized_automation(db, current_user, automation_id, ("admin", "brand_manager", "viewer"))
    return _to_automation_response(auto, db)


@router.put(
    "/automations/{automation_id}",
    response_model=AutomationResponse,
    summary="Update Automation Configuration",
)
def update_automation(
    automation_id: str,
    payload: AutomationUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    auto = _get_authorized_automation(db, current_user, automation_id, ("admin", "brand_manager"))

    update_data = payload.model_dump(exclude_unset=True)
    if "social_account_id" in update_data and update_data["social_account_id"] is not None:
        if not db.get(SocialAccount, update_data["social_account_id"]):
            raise HTTPException(status_code=404, detail="Selected social_account_id was not found.")
    if "publish_mode" in update_data and update_data["publish_mode"] is not None:
        pm = update_data["publish_mode"].strip().lower()
        if pm not in ("auto", "manual"):
            raise HTTPException(status_code=400, detail="publish_mode must be 'auto' or 'manual'.")
        update_data["publish_mode"] = pm
    for field, val in update_data.items():
        setattr(auto, field, val)

    schedule_fields = {"frequency", "preferred_days", "preferred_time", "timezone", "start_date", "end_date", "status"}
    if schedule_fields.intersection(update_data.keys()) and auto.status == "active":
        auto.next_execution_at = calculate_next_execution(auto)

    db.add(auto)
    db.commit()
    db.refresh(auto)
    return _to_automation_response(auto, db)


@router.post(
    "/automations/{automation_id}/toggle",
    response_model=AutomationResponse,
    summary="Toggle Automation Status",
    description="Toggles automation status between 'active' and 'paused'.",
)
def toggle_automation(
    automation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationResponse:
    auto = _get_authorized_automation(db, current_user, automation_id, ("admin", "brand_manager"))

    auto.status = "paused" if auto.status == "active" else "active"
    if auto.status == "active":
        auto.next_execution_at = calculate_next_execution(auto)
    db.add(auto)
    db.commit()
    db.refresh(auto)
    return _to_automation_response(auto, db)


@router.post(
    "/automations/{automation_id}/run",
    response_model=AutomationExecutionResponse,
    summary="Run Automation Immediately",
    description="Manually triggers immediate execution of the automation workflow.",
)
def run_automation_now(
    automation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AutomationExecutionResponse:
    auto = _get_authorized_automation(db, current_user, automation_id, ("admin", "brand_manager"))
    parsed_id = auto.id

    execution = execute_automation(parsed_id, db, execution_type="manual")
    return AutomationExecutionResponse.model_validate(execution)


@router.get(
    "/automations/{automation_id}/executions",
    response_model=List[AutomationExecutionResponse],
    summary="Get Automation Execution History",
)
def get_automation_executions(
    automation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[AutomationExecutionResponse]:
    auto = _get_authorized_automation(db, current_user, automation_id, ("admin", "brand_manager", "viewer"))
    parsed_id = auto.id

    stmt = (
        select(AutomationExecution)
        .where(AutomationExecution.automation_id == parsed_id)
        .order_by(AutomationExecution.started_at.desc())
        .limit(50)
    )
    records = db.execute(stmt).scalars().all()
    return [AutomationExecutionResponse.model_validate(r) for r in records]


@router.delete(
    "/automations/{automation_id}",
    summary="Delete Automation Workflow",
)
def delete_automation(
    automation_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    auto = _get_authorized_automation(db, current_user, automation_id, ("admin", "brand_manager"))
    parsed_id = auto.id

    db.delete(auto)
    db.commit()
    return {"message": "Automation successfully deleted", "id": str(parsed_id)}

