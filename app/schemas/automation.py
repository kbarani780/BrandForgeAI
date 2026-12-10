"""
BrandForge AI — Automation Schemas.

Pydantic schemas for automation configurations, runs, and dashboard stats.
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field


class AutomationBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=255, description="Name of the automation workflow.")
    platform: str = Field(..., max_length=50, description="Primary target platform (linkedin, instagram, facebook, multi-platform, planning, approval).")
    platforms: List[str] = Field(default_factory=list, description="Multi-platform targets for recurring scheduling.")
    description: Optional[str] = Field(default=None, description="Detailed description of the workflow purpose.")
    frequency: str = Field(default="weekly", description="Frequency: daily, weekdays, weekly, bi-weekly, monthly, custom.")
    preferred_days: List[str] = Field(default_factory=list, description="Days of week when execution/posting is active.")
    preferred_time: str = Field(default="09:00", description="Preferred time of day (HH:MM format).")
    timezone: str = Field(default="UTC", description="IANA Timezone string (e.g. Asia/Kolkata, America/New_York, UTC).")
    posts_per_day: int = Field(default=1, ge=1, le=10, description="Number of posts generated per scheduled day.")
    publish_mode: str = Field(default="manual", description="manual (human confirmation / review) or auto (if platform permits).")
    content_type: str = Field(default="Thought Leadership", description="Content focus/pillar.")
    brand_voice: str = Field(default="Professional & Authoritative", description="Tone and brand voice guidelines.")
    target_audience: str = Field(..., description="Target audience definition.")
    content_language: str = Field(default="English", description="Target language.")
    hashtag_preferences: List[str] = Field(default_factory=list, description="Preferred hashtags.")
    approval_required: bool = Field(default=True, description="Whether human review is required before publishing.")
    start_date: Optional[datetime] = Field(default=None, description="Start date for automation schedule.")
    end_date: Optional[datetime] = Field(default=None, description="Optional end date for recurring automation schedule.")


class AutomationCreate(AutomationBase):
    strategy_id: Optional[uuid.UUID] = Field(default=None, description="Linked BrandStrategy UUID.")
    social_account_id: Optional[uuid.UUID] = Field(default=None, description="Explicit connected SocialAccount UUID.")
    brand_name: str = Field(..., min_length=1, max_length=255, description="Brand name.")


class AutomationUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    platform: Optional[str] = Field(default=None, max_length=50)
    platforms: Optional[List[str]] = None
    description: Optional[str] = None
    status: Optional[str] = Field(default=None, description="active, paused, draft, completed")
    frequency: Optional[str] = None
    preferred_days: Optional[List[str]] = None
    preferred_time: Optional[str] = None
    timezone: Optional[str] = None
    posts_per_day: Optional[int] = Field(default=None, ge=1, le=10)
    publish_mode: Optional[str] = None
    content_type: Optional[str] = None
    brand_voice: Optional[str] = None
    target_audience: Optional[str] = None
    content_language: Optional[str] = None
    hashtag_preferences: Optional[List[str]] = None
    approval_required: Optional[bool] = None
    social_account_id: Optional[uuid.UUID] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None


class AutomationResponse(AutomationBase):
    id: uuid.UUID
    strategy_id: Optional[uuid.UUID] = None
    social_account_id: Optional[uuid.UUID] = None
    brand_name: str
    status: str
    retry_count: int = 0
    max_retries: int = 3
    next_execution_at: Optional[datetime] = None
    last_executed_at: Optional[datetime] = None
    created_at: datetime
    updated_at: datetime
    posts_count: int = 0
    executions_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class AutomationExecutionResponse(BaseModel):
    id: uuid.UUID
    automation_id: uuid.UUID
    status: str
    execution_type: str
    items_generated: int
    items_published: int
    logs: List[str]
    details: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    started_at: datetime
    completed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class AutomationStatsResponse(BaseModel):
    total_automations: int
    active_automations: int
    paused_automations: int
    posts_scheduled: int
    posts_published: int
    failed_tasks: int
    upcoming_posts_count: int
