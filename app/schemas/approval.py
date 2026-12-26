"""
BrandForge AI — Pydantic Schemas for Brand-Based WhatsApp Approval Center.

All response schemas mask phone numbers and never expose raw tokens, token hashes,
or provider secrets.
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator

from app.services.approval_tokens import validate_e164_phone


class BrandApprovalSettingsUpdate(BaseModel):
    enabled: bool


class PrimaryApproverUpsertRequest(BaseModel):
    display_name: str = Field(..., min_length=1, max_length=255)
    phone_number_e164: str = Field(..., min_length=8, max_length=32)
    phone_verified: bool = True
    enabled: Optional[bool] = None

    @field_validator("phone_number_e164")
    @classmethod
    def check_e164(cls, value: str) -> str:
        return validate_e164_phone(value)


class PrimaryApproverPublicResponse(BaseModel):
    id: uuid.UUID
    brand_id: uuid.UUID
    display_name: str
    phone_masked: str
    phone_verified: bool
    is_primary: bool
    active: bool
    created_at: datetime
    updated_at: datetime


class BrandApprovalOverviewResponse(BaseModel):
    brand_id: uuid.UUID
    brand_name: str
    approval_channel: str
    approval_policy: str
    enabled: bool
    mock_mode: bool
    primary_approver: Optional[PrimaryApproverPublicResponse] = None
    pending_request_count: int = 0
    last_notification_status: Optional[str] = None


class ApprovalRequestCreate(BaseModel):
    post_id: uuid.UUID
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    simulate_failure: bool = False


class ApprovalRequestResponse(BaseModel):
    id: uuid.UUID
    brand_id: uuid.UUID
    post_id: uuid.UUID
    primary_approver_id: Optional[uuid.UUID] = None
    status: str
    delivery_status: str
    message_preview: Optional[str] = None
    expires_at: datetime
    consumed_at: Optional[datetime] = None
    created_at: datetime
    duplicate: bool = False


class ApprovalEventResponse(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    brand_id: uuid.UUID
    post_id: uuid.UUID
    actor_approver_id: Optional[uuid.UUID] = None
    action: str
    event_timestamp: datetime
    safe_metadata: Dict[str, Any] = Field(default_factory=dict)


class MockApprovalActionRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=256)
    sender_phone_e164: str = Field(..., min_length=8, max_length=32)
    action: str = Field(..., description="approve, reject, or request_changes")
    reason: Optional[str] = Field(default=None, max_length=500)

    @field_validator("sender_phone_e164")
    @classmethod
    def check_sender_e164(cls, value: str) -> str:
        return validate_e164_phone(value)


class MockTestNotificationRequest(BaseModel):
    brand_id: uuid.UUID
    simulate_failure: bool = False


class ApprovalActionResultResponse(BaseModel):
    request_id: uuid.UUID
    request_status: str
    post_id: uuid.UUID
    post_status: str
    post_approval_status: str
    consumed_at: Optional[datetime] = None
