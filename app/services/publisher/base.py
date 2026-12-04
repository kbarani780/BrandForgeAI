"""
BrandForge AI — Publishing Provider Base Architecture.

Defines the contract and response structures for platform-specific publishers.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional, Tuple

from app.database.models import ScheduledPost, SocialAccount


@dataclass
class PublishResult:
    """Outcome of an attempted social platform publication."""
    success: bool
    platform_post_id: Optional[str] = None
    platform_post_url: Optional[str] = None
    error_message: Optional[str] = None


class BasePlatformPublisher(ABC):
    """Abstract base adapter for social media platform publishing."""

    @abstractmethod
    def can_publish(self, account: Optional[SocialAccount]) -> Tuple[bool, Optional[str]]:
        """
        Validates account existence, active status, and token readiness.
        Returns (is_ready, failure_reason).
        """
        pass

    @abstractmethod
    async def publish(self, post: ScheduledPost, account: SocialAccount) -> PublishResult:
        """
        Executes actual publishing via the platform API.
        Must never claim success without platform API verification.
        """
        pass

