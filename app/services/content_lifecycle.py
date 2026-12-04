"""
BrandForge AI — Content Lifecycle Management.

Defines the complete content lifecycle states, validated state transitions,
and guardrails preventing illegal or invalid status changes.

Supported Lifecycle States:
- draft: Initial draft post created manually or by automation.
- pending_approval: Content queued for human review.
- approved: Content verified by editor/reviewer.
- scheduled: Approved content queued with a verified future publishing timestamp.
- publishing: Content currently in transit to social platform API.
- published: Content successfully confirmed and published by live platform API.
- failed: Publishing attempt rejected by platform API or account disconnected.
- rejected: Content declined by editor with required feedback reason.
"""

import logging
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional, Set

from app.database.models import ScheduledPost

logger = logging.getLogger(__name__)


class ContentStatus(str, Enum):
    DRAFT = "draft"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    SCHEDULED = "scheduled"
    PUBLISHING = "publishing"
    PUBLISHED = "published"
    FAILED = "failed"
    REJECTED = "rejected"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


# Strict state transition matrix
VALID_TRANSITIONS: Dict[str, Set[str]] = {
    ContentStatus.DRAFT.value: {
        ContentStatus.DRAFT.value,
        ContentStatus.PENDING_APPROVAL.value,
        ContentStatus.APPROVED.value,
        ContentStatus.SCHEDULED.value,
    },
    ContentStatus.PENDING_APPROVAL.value: {
        ContentStatus.APPROVED.value,
        ContentStatus.REJECTED.value,
        ContentStatus.DRAFT.value,
        ContentStatus.SCHEDULED.value,
    },
    ContentStatus.APPROVED.value: {
        ContentStatus.SCHEDULED.value,
        ContentStatus.DRAFT.value,
        ContentStatus.PUBLISHING.value,
        ContentStatus.REJECTED.value,
        ContentStatus.PUBLISHED.value,  # Direct manual publish
    },
    ContentStatus.SCHEDULED.value: {
        ContentStatus.PUBLISHING.value,
        ContentStatus.DRAFT.value,
        ContentStatus.PENDING_APPROVAL.value,
        ContentStatus.REJECTED.value,
        ContentStatus.SCHEDULED.value,  # Rescheduling
        ContentStatus.PUBLISHED.value,  # Manual publishing confirmation
    },
    ContentStatus.PUBLISHING.value: {
        ContentStatus.PUBLISHED.value,
        ContentStatus.FAILED.value,
        ContentStatus.SCHEDULED.value,  # Crash recovery
    },
    ContentStatus.FAILED.value: {
        ContentStatus.SCHEDULED.value,  # Retry
        ContentStatus.DRAFT.value,
        ContentStatus.PUBLISHING.value,
        ContentStatus.PUBLISHED.value,  # Manual publishing fallback
    },
    ContentStatus.REJECTED.value: {
        ContentStatus.DRAFT.value,  # Edit and resubmit
    },
    ContentStatus.PUBLISHED.value: set(),  # Terminal state
}


class InvalidStateTransitionError(ValueError):
    """Raised when an illegal content lifecycle transition is attempted."""
    pass


def can_transition(current_status: str, target_status: str) -> bool:
    """Checks whether transitioning from current_status to target_status is valid."""
    curr = current_status.lower().strip()
    target = target_status.lower().strip()
    allowed = VALID_TRANSITIONS.get(curr, set())
    return target in allowed


def validate_transition(current_status: str, target_status: str) -> None:
    """
    Validates that transition is allowed according to the lifecycle matrix.
    Raises InvalidStateTransitionError if not allowed.
    """
    curr = current_status.lower().strip()
    target = target_status.lower().strip()

    if curr == ContentStatus.PUBLISHED.value:
        raise InvalidStateTransitionError(
            "Cannot modify status of an already published post. Published status is permanent."
        )

    if not can_transition(curr, target):
        allowed_list = sorted(list(VALID_TRANSITIONS.get(curr, [])))
        allowed_str = ", ".join(allowed_list) if allowed_list else "None"
        raise InvalidStateTransitionError(
            f"Illegal status transition from '{curr}' to '{target}'. "
            f"Allowed next states from '{curr}': [{allowed_str}]."
        )


def transition_post(
    post: ScheduledPost,
    target_status: str,
    *,
    approved_by: Optional[str] = None,
    rejection_reason: Optional[str] = None,
    error_message: Optional[str] = None,
    platform_post_id: Optional[str] = None,
    platform_post_url: Optional[str] = None,
) -> ScheduledPost:
    """
    Applies validated status transition and updates lifecycle metadata fields.
    """
    target = target_status.lower().strip()
    validate_transition(post.status, target)

    if target == ContentStatus.REJECTED.value:
        if not rejection_reason or not rejection_reason.strip():
            raise ValueError("A feedback reason is required when rejecting content.")

    now = datetime.now(timezone.utc)
    post.status = target

    if target == ContentStatus.APPROVED.value:
        post.approval_status = ApprovalStatus.APPROVED.value
        post.approved_by = approved_by or post.approved_by or "Editor"
        post.approved_at = now
        post.rejection_reason = None

    elif target == ContentStatus.SCHEDULED.value:
        # If moving to scheduled, ensure approval status is approved
        if post.approval_status != ApprovalStatus.APPROVED.value:
            post.approval_status = ApprovalStatus.APPROVED.value
            post.approved_by = approved_by or post.approved_by or "Auto-Approved"
            post.approved_at = now
        post.rejection_reason = None
        post.error_message = None

    elif target == ContentStatus.REJECTED.value:
        if not rejection_reason or not rejection_reason.strip():
            raise ValueError("A feedback reason is required when rejecting content.")
        post.approval_status = ApprovalStatus.REJECTED.value
        post.rejection_reason = rejection_reason.strip()

    elif target == ContentStatus.PUBLISHED.value:
        post.published_at = now
        post.platform_post_id = platform_post_id
        post.platform_post_url = platform_post_url
        post.error_message = None

    elif target == ContentStatus.FAILED.value:
        post.error_message = error_message or "Publishing failed."

    elif target == ContentStatus.DRAFT.value:
        # Reset rejection reason when moving back to draft for editing
        post.rejection_reason = None
        post.error_message = None

    post.updated_at = now
    return post
