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
from app.database.models import Automation, AutomationExecution, ScheduledPost, SocialAccount
from app.schemas.automation import (
    AutomationExecutionResponse,
    AutomationResponse,
    AutomationStatsResponse,
    AutomationUpdate,
)
from app.services.automation_builder import build_automations_from_strategy
from app.services.automation_runner import execute_automation

logger = logging.getLogger(__name__)

router = APIRouter(prefix="", tags=["Automations"])


def _to_automation_response(auto: Automation, db: Session) -> AutomationResponse:
    posts_count = db.scalar(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.automation_id == auto.id)
    ) or 0
    executions_count = db.scalar(
        select(func.count(AutomationExecution.id)).where(AutomationExecution.automation_id == auto.id)
    ) or 0

    return AutomationResponse(
        id=auto.id,
        strategy_id=auto.strategy_id,
        social_account_id=auto.social_account_id,
        brand_name=auto.brand_name,
        name=auto.name,
        platform=auto.platform,
        description=auto.description,
        status=auto.status,
        frequency=auto.frequency,
        preferred_days=auto.preferred_days or [],
        preferred_time=auto.preferred_time,
        timezone=auto.timezone,
        content_type=auto.content_type,
        brand_voice=auto.brand_voice,
        target_audience=auto.target_audience,
        content_language=auto.content_language,
        hashtag_preferences=auto.hashtag_preferences or [],
        approval_required=auto.approval_required,
        start_date=auto.start_date,
        next_execution_at=auto.next_execution_at,
        last_executed_at=auto.last_executed_at,
        created_at=auto.created_at,
        updated_at=auto.updated_at,
        posts_count=posts_count,
        executions_count=executions_count,
    )


@router.post(
    "/brand/strategy/{strategy_id}/build-automations",
    response_model=List[AutomationResponse],
    summary="Build Automations from Brand Strategy",
    description="Transforms a saved brand strategy report into 6 persistent, customizable automation workflows.",
)
def build_automations_endpoint(
    strategy_id: str,
    db: Session = Depends(get_db),
) -> List[AutomationResponse]:
    try:
        parsed_uuid = uuid.UUID(strategy_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid strategy_id UUID format.")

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
    db: Session = Depends(get_db),
) -> AutomationStatsResponse:
    total_automations = db.scalar(select(func.count(Automation.id))) or 0
    active_automations = db.scalar(
        select(func.count(Automation.id)).where(Automation.status == "active")
    ) or 0
    paused_automations = db.scalar(
        select(func.count(Automation.id)).where(Automation.status == "paused")
    ) or 0

    posts_scheduled = db.scalar(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.status == "scheduled")
    ) or 0
    posts_published = db.scalar(
        select(func.count(ScheduledPost.id)).where(ScheduledPost.status == "published")
    ) or 0
    failed_tasks = db.scalar(
        select(func.count(AutomationExecution.id)).where(AutomationExecution.status == "failed")
    ) or 0

    upcoming_posts_count = db.scalar(
        select(func.count(ScheduledPost.id)).where(
            ScheduledPost.status.in_(["scheduled", "pending_approval", "draft"])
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
    db: Session = Depends(get_db),
) -> List[AutomationResponse]:
    query = select(Automation)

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
    db: Session = Depends(get_db),
) -> AutomationResponse:
    try:
        parsed_id = uuid.UUID(automation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid automation_id format.")

    auto = db.get(Automation, parsed_id)
    if not auto:
        raise HTTPException(status_code=404, detail="Automation not found.")

    return _to_automation_response(auto, db)


@router.put(
    "/automations/{automation_id}",
    response_model=AutomationResponse,
    summary="Update Automation Configuration",
)
def update_automation(
    automation_id: str,
    payload: AutomationUpdate,
    db: Session = Depends(get_db),
) -> AutomationResponse:
    try:
        parsed_id = uuid.UUID(automation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid automation_id format.")

    auto = db.get(Automation, parsed_id)
    if not auto:
        raise HTTPException(status_code=404, detail="Automation not found.")

    update_data = payload.model_dump(exclude_unset=True)
    if "social_account_id" in update_data and update_data["social_account_id"] is not None:
        if not db.get(SocialAccount, update_data["social_account_id"]):
            raise HTTPException(status_code=404, detail="Selected social_account_id was not found.")
    for field, val in update_data.items():
        setattr(auto, field, val)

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
    db: Session = Depends(get_db),
) -> AutomationResponse:
    try:
        parsed_id = uuid.UUID(automation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid automation_id format.")

    auto = db.get(Automation, parsed_id)
    if not auto:
        raise HTTPException(status_code=404, detail="Automation not found.")

    auto.status = "paused" if auto.status == "active" else "active"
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
    db: Session = Depends(get_db),
) -> AutomationExecutionResponse:
    try:
        parsed_id = uuid.UUID(automation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid automation_id format.")

    auto = db.get(Automation, parsed_id)
    if not auto:
        raise HTTPException(status_code=404, detail="Automation not found.")

    execution = execute_automation(parsed_id, db, execution_type="manual")
    return AutomationExecutionResponse.model_validate(execution)


@router.get(
    "/automations/{automation_id}/executions",
    response_model=List[AutomationExecutionResponse],
    summary="Get Automation Execution History",
)
def get_automation_executions(
    automation_id: str,
    db: Session = Depends(get_db),
) -> List[AutomationExecutionResponse]:
    try:
        parsed_id = uuid.UUID(automation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid automation_id format.")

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
    db: Session = Depends(get_db),
):
    try:
        parsed_id = uuid.UUID(automation_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid automation_id format.")

    auto = db.get(Automation, parsed_id)
    if not auto:
        raise HTTPException(status_code=404, detail="Automation not found.")

    db.delete(auto)
    db.commit()
    return {"message": "Automation successfully deleted", "id": str(parsed_id)}

