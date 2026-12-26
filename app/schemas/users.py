"""
BrandForge AI — User & Role Management Pydantic Schemas (Phase 6C).
"""

import uuid
from datetime import datetime
from typing import List, Optional

from pydantic import BaseModel, EmailStr, Field


class BrandRoleAssignment(BaseModel):
    brand_id: uuid.UUID
    role: str = Field(..., description="admin, brand_manager, or viewer")


class BootstrapOwnerRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=10, max_length=128)
    full_name: str = Field(default="BrandForge Owner", min_length=1, max_length=255)


class InviteUserRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=255)
    brand_assignments: List[BrandRoleAssignment] = Field(default_factory=list)


class InviteUserResponse(BaseModel):
    user_id: uuid.UUID
    email: str
    full_name: str
    invite_token: Optional[str] = Field(
        default=None,
        description="Returned only in local dev/test mode for automated verification; omitted in production.",
    )
    memberships_created: int = 0


class AcceptInviteRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)
    password: str = Field(..., min_length=10, max_length=128)


class UserStatusUpdateRequest(BaseModel):
    is_active: Optional[bool] = None
    global_role: Optional[str] = None


class BrandMembershipResponse(BaseModel):
    id: uuid.UUID
    user_id: uuid.UUID
    brand_id: uuid.UUID
    brand_name: Optional[str] = None
    role: str
    created_at: datetime


class UserWithMembershipsResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    global_role: str
    is_active: bool
    email_verified: bool
    created_at: datetime
    memberships: List[BrandMembershipResponse] = Field(default_factory=list)
