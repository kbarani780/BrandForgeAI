"""
BrandForge AI — Brand Strategy API Routes.

Exposes endpoints for:
- Triggering the autonomous multi-agent brand strategy engine and saving results.
- Listing saved brand strategy summaries with pagination.
- Retrieving complete saved strategy deliverables by UUID.
"""

import logging
import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from sqlalchemy import case, func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.agents import (
    AgentConfigurationError,
    AgentOutputValidationError,
    AgentProviderError,
    BrandStrategyOrchestrator,
)
from app.database import BrandStrategy, get_db
from app.database.models import BrandMembership, User
from app.services.auth import get_current_user
from app.services.authorization import (
    filter_by_accessible_brands,
    is_owner,
    require_brand_admin,
    require_brand_read,
)
from app.schemas.brand import (
    BrandBrief,
    BrandPersonaOutput,
    BrandStrategyReport,
    BrandStrategyResponse,
    BrandStrategyStats,
    BrandStrategySummary,
    CriticOutput,
    DeleteStrategyResponse,
    MarketResearchOutput,
    PositioningOutput,
)
from app.services.export_service import (
    export_to_json,
    export_to_markdown,
    export_to_pdf,
    get_export_filename,
)

logger = logging.getLogger(__name__)

router = APIRouter()


def get_orchestrator() -> BrandStrategyOrchestrator:
    """Dependency provider for BrandStrategyOrchestrator."""
    return BrandStrategyOrchestrator()


@router.post(
    "/strategy",
    response_model=BrandStrategyResponse,
    summary="Generate Comprehensive Brand Strategy",
    description=(
        "Executes the autonomous multi-agent pipeline: conducts market research, "
        "builds brand persona and voice, crafts positioning and messaging, conducts "
        "an independent executive quality audit, and persists the verified strategy to the database."
    ),
)
async def generate_brand_strategy(
    brief: BrandBrief,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BrandStrategyResponse:
    """
    Generate a full BrandStrategyReport from a BrandBrief and persist it to the database.
    """
    if not is_owner(current_user):
        has_admin = db.execute(
            select(BrandMembership.id).where(
                BrandMembership.user_id == current_user.id,
                BrandMembership.role == "admin",
            )
        ).first()
        if not has_admin:
            raise HTTPException(
                status_code=403,
                detail="Only Owners or Brand Admins can create new brand strategies.",
            )
    orchestrator = get_orchestrator()

    # Stage A: Multi-Agent AI Generation
    try:
        report: BrandStrategyReport = await orchestrator.generate_strategy(brief)
    except AgentConfigurationError as exc:
        logger.warning("Configuration error during strategy generation: %s", exc)
        raise HTTPException(
            status_code=503,
            detail=str(exc),
        ) from exc
    except (AgentProviderError, AgentOutputValidationError) as exc:
        logger.error("Agent execution error during strategy generation: %s", exc)
        raise HTTPException(
            status_code=502,
            detail="The AI strategy engine encountered an upstream provider or validation error.",
        ) from exc
    except Exception as exc:
        logger.error("Unexpected error in brand strategy endpoint: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="An unexpected internal error occurred during strategy generation.",
        ) from exc

    # Stage B: Database Persistence
    strategy_id = uuid.uuid4()
    critic_score = report.quality_review.overall_score if report.quality_review else None
    critic_approved = report.quality_review.approved if report.quality_review else None

    try:
        report_payload = report.model_dump(mode="json")

        db_record = BrandStrategy(
            id=strategy_id,
            brand_name=brief.brand_name,
            industry=brief.industry,
            product_or_service=brief.product_or_service,
            target_audience=brief.target_audience,
            geographic_market=brief.geographic_market,
            business_goals=brief.business_goals,
            competitors=brief.competitors,
            additional_context=brief.additional_context,
            strategy_report=report_payload,
            critic_score=critic_score,
            critic_approved=critic_approved,
            owner_user_id=current_user.id,
        )

        db.add(db_record)
        db.flush()
        if not is_owner(current_user):
            db.add(
                BrandMembership(
                    user_id=current_user.id,
                    brand_id=db_record.id,
                    role="admin",
                    created_by=current_user.id,
                )
            )
        db.commit()
        db.refresh(db_record)
        logger.info("Successfully persisted brand strategy record ID: %s", strategy_id)

    except SQLAlchemyError as exc:
        logger.error("Database persistence failed for strategy '%s': %s", brief.brand_name, exc)
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to persist generated brand strategy to the database.",
        ) from exc
    except Exception as exc:
        logger.error("Serialization or unexpected persistence error: %s", exc)
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to serialize and save the generated brand strategy.",
        ) from exc

    return BrandStrategyResponse(
        strategy_id=db_record.id,
        created_at=db_record.created_at,
        original_brief=report.original_brief,
        market_research=report.market_research,
        brand_persona=report.brand_persona,
        positioning=report.positioning,
        quality_review=report.quality_review,
    )


@router.get(
    "/strategies",
    response_model=List[BrandStrategySummary],
    summary="List Saved Brand Strategies",
    description="Retrieve paginated summary records of previously saved brand strategies with optional search, filtering, and sorting.",
)
def list_brand_strategies(
    skip: int = Query(default=0, ge=0, description="Number of records to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of records to return (max: 100)."),
    search: Optional[str] = Query(default=None, description="Search brand names, case-insensitively."),
    industry: Optional[str] = Query(default=None, description="Filter by industry."),
    approved: Optional[bool] = Query(default=None, description="Filter by critic approval status."),
    sort_by: str = Query(default="created_at", pattern="^(created_at|critic_score)$", description="Sort field."),
    sort_order: str = Query(default="desc", pattern="^(asc|desc)$", description="Sort order ('asc' or 'desc')."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[BrandStrategySummary]:
    """
    List brand strategies with pagination, search, filters, and custom ordering.
    Returns summaries only without the heavy JSON report payload.
    """
    try:
        query = filter_by_accessible_brands(select(BrandStrategy), BrandStrategy.id, db, current_user)

        # 1. Case-insensitive brand name search
        if search and search.strip():
            query = query.where(BrandStrategy.brand_name.ilike(f"%{search.strip()}%"))

        # 2. Industry filter (case-insensitive)
        if industry and industry.strip():
            query = query.where(func.lower(BrandStrategy.industry) == industry.strip().lower())

        # 3. Approval filter
        if approved is not None:
            query = query.where(BrandStrategy.critic_approved == approved)

        # 4. Sorting
        if sort_by == "critic_score":
            if sort_order == "asc":
                query = query.order_by(BrandStrategy.critic_score.asc().nulls_last())
            else:
                query = query.order_by(BrandStrategy.critic_score.desc().nulls_last())
        else:
            if sort_order == "asc":
                query = query.order_by(BrandStrategy.created_at.asc())
            else:
                query = query.order_by(BrandStrategy.created_at.desc())

        # 5. Pagination
        query = query.offset(skip).limit(limit)

        records = db.execute(query).scalars().all()
        return [
            BrandStrategySummary(
                strategy_id=r.id,
                brand_name=r.brand_name,
                industry=r.industry,
                geographic_market=r.geographic_market,
                critic_score=r.critic_score,
                critic_approved=r.critic_approved,
                created_at=r.created_at,
            )
            for r in records
        ]
    except SQLAlchemyError as exc:
        logger.error("Database error while listing brand strategies: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve brand strategies from the database.",
        ) from exc


@router.get(
    "/industries",
    response_model=List[str],
    summary="List Distinct Strategy Industries",
    description="Retrieve all unique industry names currently present in saved strategies.",
)
def list_industries(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[str]:
    """
    Retrieve distinct industries from the database for populating filter controls.
    """
    try:
        stmt = filter_by_accessible_brands(
            select(BrandStrategy.industry).distinct().order_by(BrandStrategy.industry.asc()),
            BrandStrategy.id,
            db,
            current_user,
        )
        return list(db.execute(stmt).scalars().all())
    except SQLAlchemyError as exc:
        logger.error("Database error while listing industries: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve industries from the database.",
        ) from exc


@router.get(
    "/stats",
    response_model=BrandStrategyStats,
    summary="Get Brand Strategy Analytics and Metrics",
    description="Calculates aggregate dashboard metrics across all saved brand strategies directly via database queries.",
)
def get_brand_strategy_stats(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BrandStrategyStats:
    """
    Compute aggregate platform statistics directly from the database:
    - total_strategies
    - approved_strategies
    - average_critic_score
    - approval_rate
    """
    try:
        stmt = filter_by_accessible_brands(
            select(
                func.count(BrandStrategy.id).label("total_strategies"),
                func.count(case((BrandStrategy.critic_approved == True, 1))).label("approved_strategies"),
                func.avg(BrandStrategy.critic_score).label("avg_critic_score"),
            ),
            BrandStrategy.id,
            db,
            current_user,
        )
        row = db.execute(stmt).one()

        total_strategies = int(row.total_strategies or 0)
        approved_strategies = int(row.approved_strategies or 0)
        avg_critic_score = (
            round(float(row.avg_critic_score), 2)
            if row.avg_critic_score is not None
            else None
        )
        approval_rate = (
            round((approved_strategies / total_strategies) * 100.0, 1)
            if total_strategies > 0
            else 0.0
        )

        return BrandStrategyStats(
            total_strategies=total_strategies,
            approved_strategies=approved_strategies,
            average_critic_score=avg_critic_score,
            approval_rate=approval_rate,
        )
    except SQLAlchemyError as exc:
        logger.error("Database error while computing brand strategy statistics: %s", exc)
        raise HTTPException(
            status_code=500,
            detail="Failed to retrieve brand strategy statistics from the database.",
        ) from exc


@router.get(
    "/strategy/{strategy_id}",
    response_model=BrandStrategyResponse,
    summary="Retrieve Brand Strategy by ID",
    description="Retrieve the complete saved brand strategy deliverables by its unique UUID.",
)
def get_brand_strategy(
    strategy_id: uuid.UUID = Path(..., description="Unique database UUID identifier of the strategy."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BrandStrategyResponse:
    """
    Retrieve one complete brand strategy report by UUID without invoking AI agents.
    """
    require_brand_read(db, current_user, strategy_id)
    try:
        record = db.get(BrandStrategy, strategy_id)
    except SQLAlchemyError as exc:
        logger.error("Database error while retrieving brand strategy ID %s: %s", strategy_id, exc)
        raise HTTPException(
            status_code=500,
            detail="Database error while fetching brand strategy.",
        ) from exc

    if not record:
        raise HTTPException(
            status_code=404,
            detail=f"Brand strategy with ID '{strategy_id}' not found.",
        )

    report_payload = record.strategy_report or {}

    # Reconstruct original brief
    original_brief_data = report_payload.get("original_brief")
    if original_brief_data:
        original_brief = BrandBrief.model_validate(original_brief_data)
    else:
        original_brief = BrandBrief(
            brand_name=record.brand_name,
            industry=record.industry,
            product_or_service=record.product_or_service,
            target_audience=record.target_audience,
            geographic_market=record.geographic_market,
            business_goals=record.business_goals,
            competitors=record.competitors,
            additional_context=record.additional_context,
        )

    # Reconstruct agent deliverables
    market_research = (
        MarketResearchOutput.model_validate(report_payload["market_research"])
        if report_payload.get("market_research")
        else None
    )
    brand_persona = (
        BrandPersonaOutput.model_validate(report_payload["brand_persona"])
        if report_payload.get("brand_persona")
        else None
    )
    positioning = (
        PositioningOutput.model_validate(report_payload["positioning"])
        if report_payload.get("positioning")
        else None
    )
    quality_review = (
        CriticOutput.model_validate(report_payload["quality_review"])
        if report_payload.get("quality_review")
        else None
    )

    return BrandStrategyResponse(
        strategy_id=record.id,
        created_at=record.created_at,
        original_brief=original_brief,
        market_research=market_research,
        brand_persona=brand_persona,
        positioning=positioning,
        quality_review=quality_review,
    )


# ---------------------------------------------------------------------------
# Document Export Endpoints (JSON, Markdown, PDF)
# ---------------------------------------------------------------------------

@router.get(
    "/strategy/{strategy_id}/export/json",
    summary="Export Brand Strategy Report as JSON",
    description="Download the complete saved brand strategy report as formatted JSON.",
)
def export_brand_strategy_json(
    strategy_id: uuid.UUID = Path(..., description="Unique database UUID identifier of the strategy."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    strategy = get_brand_strategy(strategy_id=strategy_id, current_user=current_user, db=db)
    filename = get_export_filename(strategy.original_brief.brand_name, strategy.strategy_id, "json")
    content = export_to_json(strategy)
    return Response(
        content=content,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get(
    "/strategy/{strategy_id}/export/markdown",
    summary="Export Brand Strategy Report as Markdown",
    description="Download the complete saved brand strategy report formatted as Markdown.",
)
def export_brand_strategy_markdown(
    strategy_id: uuid.UUID = Path(..., description="Unique database UUID identifier of the strategy."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    strategy = get_brand_strategy(strategy_id=strategy_id, current_user=current_user, db=db)
    filename = get_export_filename(strategy.original_brief.brand_name, strategy.strategy_id, "md")
    content = export_to_markdown(strategy)
    return Response(
        content=content.encode("utf-8"),
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.get(
    "/strategy/{strategy_id}/export/pdf",
    summary="Export Brand Strategy Report as PDF",
    description="Download the complete saved brand strategy report as a styled PDF document.",
)
def export_brand_strategy_pdf(
    strategy_id: uuid.UUID = Path(..., description="Unique database UUID identifier of the strategy."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    strategy = get_brand_strategy(strategy_id=strategy_id, current_user=current_user, db=db)
    filename = get_export_filename(strategy.original_brief.brand_name, strategy.strategy_id, "pdf")
    try:
        content = export_to_pdf(strategy)
    except Exception as exc:
        logger.error("PDF generation failed for strategy %s: %s", strategy_id, exc)
        raise HTTPException(
            status_code=500,
            detail="Failed to render strategy report as PDF.",
        ) from exc
    return Response(
        content=content,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Access-Control-Expose-Headers": "Content-Disposition",
        },
    )


@router.delete(
    "/strategy/{strategy_id}",
    response_model=DeleteStrategyResponse,
    summary="Delete Brand Strategy by ID",
    description="Permanently delete a saved brand strategy by its unique UUID.",
)
def delete_brand_strategy(
    strategy_id: uuid.UUID = Path(..., description="Unique database UUID identifier of the strategy to delete."),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DeleteStrategyResponse:
    """
    Permanently delete one brand strategy record by UUID without invoking AI agents.
    """
    require_brand_admin(db, current_user, strategy_id)
    try:
        record = db.get(BrandStrategy, strategy_id)
    except SQLAlchemyError as exc:
        logger.error("Database error while fetching strategy for deletion ID %s: %s", strategy_id, exc)
        raise HTTPException(
            status_code=500,
            detail="Database error while accessing strategy for deletion.",
        ) from exc

    if not record:
        raise HTTPException(
            status_code=404,
            detail=f"Brand strategy with ID '{strategy_id}' not found.",
        )

    try:
        db.delete(record)
        db.commit()
        logger.info("Successfully deleted brand strategy ID: %s", strategy_id)
        return DeleteStrategyResponse(
            success=True,
            message=f"Brand strategy '{strategy_id}' was deleted successfully.",
            strategy_id=strategy_id,
        )
    except SQLAlchemyError as exc:
        logger.error("Database error while committing strategy deletion ID %s: %s", strategy_id, exc)
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to delete brand strategy from the database.",
        ) from exc
