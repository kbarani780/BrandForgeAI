"""
BrandForge AI Schemas.
"""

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
from app.schemas.automation import (
    AutomationBase,
    AutomationCreate,
    AutomationExecutionResponse,
    AutomationResponse,
    AutomationStatsResponse,
    AutomationUpdate,
)
from app.schemas.content import (
    ContentStatsResponse,
    PostApproveRequest,
    PostRejectRequest,
    PostScheduleRequest,
    ScheduledPostBase,
    ScheduledPostCreate,
    ScheduledPostResponse,
    ScheduledPostUpdate,
    SocialAccountConnect,
    SocialAccountResponse,
)

__all__ = [
    "BrandBrief",
    "MarketResearchOutput",
    "BrandPersonaOutput",
    "PositioningOutput",
    "CriticOutput",
    "BrandStrategyReport",
    "BrandStrategyResponse",
    "BrandStrategyStats",
    "BrandStrategySummary",
    "DeleteStrategyResponse",
    "AutomationBase",
    "AutomationCreate",
    "AutomationUpdate",
    "AutomationResponse",
    "AutomationExecutionResponse",
    "AutomationStatsResponse",
    "ScheduledPostBase",
    "ScheduledPostCreate",
    "ScheduledPostUpdate",
    "ScheduledPostResponse",
    "PostApproveRequest",
    "PostRejectRequest",
    "PostScheduleRequest",
    "ContentStatsResponse",
    "SocialAccountResponse",
    "SocialAccountConnect",
]
