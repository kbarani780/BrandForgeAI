"""
BrandForge AI — Content & Calendar Schemas.

Pydantic schemas for scheduled posts, calendar items, and social account integrations.
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ScheduledPostBase(BaseModel):
    platform: str = Field(..., max_length=50, description="Platform: linkedin, instagram, facebook.")
    headline: Optional[str] = Field(default=None, max_length=255, description="Post headline or article title.")
    content: str = Field(..., min_length=5, description="Main post text / caption.")
    hashtags: List[str] = Field(default_factory=list, description="Associated hashtags.")
    call_to_action: Optional[str] = Field(default=None, max_length=255, description="CTA text.")
    media_urls: List[str] = Field(default_factory=list, description="Media URLs / asset links.")
    image_metadata: Optional[Dict[str, Any]] = Field(default=None, description="Image dimensions, format, visual style, and provider metadata.")
    timezone: Optional[str] = Field(default=None, max_length=100, description="User timezone used for scheduling.")
    scheduled_time: Optional[datetime] = Field(default=None, description="Target posting date and time (null for unscheduled drafts).")
    publish_mode: str = Field(default="auto", description="auto (automated dispatch) or manual (reminder / copy & post)")


class ScheduledPostCreate(ScheduledPostBase):
    brand_name: str = Field(..., min_length=1, max_length=255)
    automation_id: Optional[uuid.UUID] = Field(default=None)
    strategy_id: Optional[uuid.UUID] = Field(default=None)
    social_account_id: Optional[uuid.UUID] = Field(default=None, description="Explicit connected SocialAccount UUID.")
    status: str = Field(default="scheduled", description="draft, pending_approval, scheduled, published")
    approval_status: str = Field(default="approved", description="pending, approved, rejected")
    generate_image: Optional[bool] = Field(
        default=None,
        description="Optional override to auto-generate (True/None) or disable (False) AI image generation for this post.",
    )


class ScheduledPostUpdate(BaseModel):
    platform: Optional[str] = None
    headline: Optional[str] = None
    content: Optional[str] = None
    hashtags: Optional[List[str]] = None
    call_to_action: Optional[str] = None
    media_urls: Optional[List[str]] = None
    image_metadata: Optional[Dict[str, Any]] = None
    timezone: Optional[str] = None
    scheduled_time: Optional[datetime] = None
    publish_mode: Optional[str] = None
    social_account_id: Optional[uuid.UUID] = None
    status: Optional[str] = None
    approval_status: Optional[str] = None
    rejection_reason: Optional[str] = None


class PostApproveRequest(BaseModel):
    approved_by: Optional[str] = Field(default="Human Reviewer", description="Name/role of reviewer.")


class PostRejectRequest(BaseModel):
    rejection_reason: str = Field(..., min_length=2, max_length=500, description="Reason for rejection.")


class PostImproveRequest(BaseModel):
    focus: str = Field(
        default="all",
        description="Improvement focus: all, grammar, clarity, engagement, or brand_voice.",
    )
    brand_voice: Optional[str] = Field(default=None, max_length=255)
    custom_instruction: Optional[str] = Field(default=None, max_length=500)
    apply_changes: bool = Field(
        default=False,
        description="If true, persists improved fields directly onto the post.",
    )


class PostImproveResponse(BaseModel):
    post_id: uuid.UUID
    headline: Optional[str] = None
    content: str
    hashtags: List[str] = Field(default_factory=list)
    call_to_action: Optional[str] = None
    summary: str
    used_ai: bool = True
    applied: bool = False


class PostScheduleRequest(BaseModel):
    scheduled_time: datetime = Field(..., description="Target posting date and time.")
    timezone: Optional[str] = Field(default="Asia/Kolkata", description="User local timezone.")
    publish_mode: Optional[str] = Field(default=None, description="Optional override: auto or manual.")


class PostManualPublishRequest(BaseModel):
    platform_post_url: Optional[str] = Field(default=None, max_length=500, description="Optional URL to the live published post.")
    published_by: Optional[str] = Field(default="Self", max_length=100, description="Name or identifier of person who published.")
    manual_notes: Optional[str] = Field(default=None, description="Optional notes on the manual publication.")
    confirm_published: bool = Field(default=True, description="Explicit user confirmation that the post was published.")


class ScheduledPostResponse(ScheduledPostBase):
    id: uuid.UUID
    automation_id: Optional[uuid.UUID] = None
    strategy_id: Optional[uuid.UUID] = None
    social_account_id: Optional[uuid.UUID] = None
    brand_name: str
    status: str
    approval_status: str
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    rejection_reason: Optional[str] = None
    published_at: Optional[datetime] = None
    publication_method: Optional[str] = None
    manual_published_by: Optional[str] = None
    manual_notes: Optional[str] = None
    platform_post_id: Optional[str] = None
    platform_post_url: Optional[str] = None
    occurrence_key: Optional[str] = None
    retry_count: int = 0
    next_retry_at: Optional[datetime] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ContentStatsResponse(BaseModel):
    total_posts: int
    draft_posts: int
    pending_approvals: int
    scheduled_posts: int
    published_posts: int
    failed_posts: int
    upcoming_posts: List[ScheduledPostResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class SocialAccountResponse(BaseModel):
    id: uuid.UUID
    platform: str
    account_name: str
    account_id: str
    is_active: bool
    account_type: str = "professional"
    publishing_supported: bool = True
    verified_scopes: Optional[List[str]] = Field(default_factory=list)
    verification_status: Optional[str] = None
    missing_permissions: List[str] = Field(default_factory=list)
    token_type: Optional[str] = None
    verified_at: Optional[str] = None
    profile_url: Optional[str] = None
    avatar_url: Optional[str] = None
    strategy_id: Optional[uuid.UUID] = None
    token_expires_at: Optional[datetime] = None
    connected_at: datetime

    model_config = ConfigDict(from_attributes=True)

    @model_validator(mode="before")
    @classmethod
    def _extract_safe_verification_metadata(cls, data: Any) -> Any:
        if isinstance(data, dict):
            return data
        meta = getattr(data, "metadata_json", None)
        if not isinstance(meta, dict):
            return data
        return {
            "id": data.id,
            "platform": data.platform,
            "account_name": data.account_name,
            "account_id": data.account_id,
            "is_active": data.is_active,
            "account_type": data.account_type,
            "publishing_supported": data.publishing_supported,
            "verified_scopes": data.verified_scopes or [],
            "verification_status": meta.get("verification_status"),
            "missing_permissions": list(meta.get("missing_permissions") or []),
            "token_type": meta.get("token_type"),
            "verified_at": meta.get("verified_at"),
            "profile_url": data.profile_url,
            "avatar_url": data.avatar_url,
            "token_expires_at": data.token_expires_at,
            "connected_at": data.connected_at,
        }


class SocialAccountConnect(BaseModel):
    platform: str = Field(..., max_length=50, description="linkedin, instagram, facebook")
    account_name: str = Field(..., min_length=1, max_length=255)
    account_id: str = Field(..., min_length=1, max_length=255)
    access_token: str = Field(..., min_length=10, description="Access token to store securely.")
    account_type: Optional[str] = Field(default="professional", description="professional, creator, personal, member, page")
    publishing_supported: Optional[bool] = Field(default=True, description="Whether automated API publishing is supported.")
    verified_scopes: Optional[List[str]] = Field(default_factory=list, description="List of verified OAuth scopes.")
    profile_url: Optional[str] = None
    avatar_url: Optional[str] = None
    strategy_id: Optional[uuid.UUID] = None


class FacebookOAuthPageOption(BaseModel):
    page_id: str
    page_name: str
    profile_url: Optional[str] = None
    avatar_url: Optional[str] = None
    strategy_id: Optional[uuid.UUID] = None
    tasks: List[str] = Field(default_factory=list)
    eligible: bool = True
    ineligible_reason: Optional[str] = None


class FacebookOAuthPendingPagesResponse(BaseModel):
    session_id: str
    expires_at: str
    pages: List[FacebookOAuthPageOption] = Field(default_factory=list)


class FacebookOAuthSelectRequest(BaseModel):
    session_id: str = Field(..., min_length=16, max_length=255)
    page_id: str = Field(..., min_length=1, max_length=100)
    strategy_id: Optional[uuid.UUID] = None
