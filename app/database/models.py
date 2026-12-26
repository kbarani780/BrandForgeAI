"""
BrandForge AI — Database Models.

Contains entity models for:
- BrandStrategy: Core synthesized brand strategy report and brief.
- Automation: Brand growth automation configurations.
- AutomationExecution: Execution logs and run histories.
- ScheduledPost: Content queue items for calendar and publishing.
- SocialAccount: Connected publishing social media accounts.
"""

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    JSON,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

# Portable JSON type: native JSONB on PostgreSQL, standard JSON on SQLite
PortableJSON = JSON().with_variant(JSONB, "postgresql")


class BrandStrategy(Base):
    """
    Persisted record of an autonomous brand strategy run.
    """

    __tablename__ = "brand_strategies"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    brand_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    industry: Mapped[str] = mapped_column(String(255), nullable=False)
    product_or_service: Mapped[str] = mapped_column(Text, nullable=False)
    target_audience: Mapped[str] = mapped_column(Text, nullable=False)
    geographic_market: Mapped[str] = mapped_column(String(255), nullable=False)
    business_goals: Mapped[List[str]] = mapped_column(PortableJSON, nullable=False)
    competitors: Mapped[List[str]] = mapped_column(PortableJSON, default=list, nullable=False)
    additional_context: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    strategy_report: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        PortableJSON,
        nullable=True,
        doc="Complete synthesized BrandStrategyReport payload stored as JSON.",
    )
    owner_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    critic_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    critic_approved: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    automations: Mapped[List["Automation"]] = relationship(
        "Automation",
        back_populates="strategy",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<BrandStrategy id={self.id} brand_name='{self.brand_name}'>"


class Automation(Base):
    """
    Configured social media and brand growth automation workflow.
    """

    __tablename__ = "automations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    strategy_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    brand_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    platform: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # platforms: linkedin, instagram, facebook, multi-platform, planning, approval
    platforms: Mapped[List[str]] = mapped_column(
        PortableJSON,
        default=list,
        server_default=text("'[]'"),
        nullable=False,
    )
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(50), default="active", nullable=False, index=True)
    # status: active, paused, draft, completed
    frequency: Mapped[str] = mapped_column(String(50), default="weekly", nullable=False)
    # frequency: daily, weekdays, weekly, bi-weekly, monthly, custom
    preferred_days: Mapped[List[str]] = mapped_column(PortableJSON, default=list, nullable=False)
    preferred_time: Mapped[str] = mapped_column(String(20), default="09:00", nullable=False)
    timezone: Mapped[str] = mapped_column(String(100), default="UTC", nullable=False)
    posts_per_day: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    publish_mode: Mapped[str] = mapped_column(String(50), default="manual", server_default="manual", nullable=False)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    max_retries: Mapped[int] = mapped_column(Integer, default=3, server_default="3", nullable=False)
    content_type: Mapped[str] = mapped_column(String(100), default="Thought Leadership", nullable=False)
    brand_voice: Mapped[str] = mapped_column(String(255), default="Professional & Authoritative", nullable=False)
    target_audience: Mapped[str] = mapped_column(Text, nullable=False)
    content_language: Mapped[str] = mapped_column(String(50), default="English", nullable=False)
    hashtag_preferences: Mapped[List[str]] = mapped_column(PortableJSON, default=list, nullable=False)
    approval_required: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    social_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("social_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    start_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    end_date: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    next_execution_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_executed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    strategy: Mapped[Optional["BrandStrategy"]] = relationship(
        "BrandStrategy",
        back_populates="automations",
    )
    social_account: Mapped[Optional["SocialAccount"]] = relationship("SocialAccount")
    executions: Mapped[List["AutomationExecution"]] = relationship(
        "AutomationExecution",
        back_populates="automation",
        cascade="all, delete-orphan",
        order_by="desc(AutomationExecution.started_at)",
    )
    posts: Mapped[List["ScheduledPost"]] = relationship(
        "ScheduledPost",
        back_populates="automation",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return f"<Automation id={self.id} name='{self.name}' platform='{self.platform}' status='{self.status}'>"


class AutomationExecution(Base):
    """
    Execution trace for an automation run (e.g. daily content generation, sync).
    """

    __tablename__ = "automation_executions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    automation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("automations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(50), default="running", nullable=False, index=True)
    # status: running, success, failed, partial
    execution_type: Mapped[str] = mapped_column(String(50), default="manual", nullable=False)
    # type: manual, scheduled
    items_generated: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    items_published: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    logs: Mapped[List[str]] = mapped_column(PortableJSON, default=list, nullable=False)
    details: Mapped[Optional[Dict[str, Any]]] = mapped_column(PortableJSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    automation: Mapped["Automation"] = relationship("Automation", back_populates="executions")

    def __repr__(self) -> str:
        return f"<AutomationExecution id={self.id} status='{self.status}'>"


class ScheduledPost(Base):
    """
    Scheduled or published social media content created by automations or manual input.
    """

    __tablename__ = "scheduled_posts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    automation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("automations.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    strategy_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    social_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("social_accounts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    brand_name: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    platform: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # platform: linkedin, instagram, facebook
    headline: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    hashtags: Mapped[List[str]] = mapped_column(PortableJSON, default=list, nullable=False)
    call_to_action: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    media_urls: Mapped[List[str]] = mapped_column(PortableJSON, default=list, nullable=False)
    image_metadata: Mapped[Optional[Dict[str, Any]]] = mapped_column(PortableJSON, nullable=True)
    timezone: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    occurrence_key: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, unique=True, index=True)

    scheduled_time: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    status: Mapped[str] = mapped_column(String(50), default="scheduled", nullable=False, index=True)
    # status: draft, pending_approval, scheduled, published, rejected, failed
    approval_status: Mapped[str] = mapped_column(String(50), default="approved", nullable=False, index=True)
    # approval_status: pending, approved, rejected
    approved_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    platform_post_id: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    platform_post_url: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    publish_mode: Mapped[str] = mapped_column(String(50), default="auto", server_default="auto", nullable=False)
    # publish_mode: auto, manual
    publication_method: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    # publication_method: automated, manual
    manual_published_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    manual_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    automation: Mapped[Optional["Automation"]] = relationship("Automation", back_populates="posts")
    strategy: Mapped[Optional["BrandStrategy"]] = relationship("BrandStrategy")
    social_account: Mapped[Optional["SocialAccount"]] = relationship("SocialAccount")

    def __repr__(self) -> str:
        return f"<ScheduledPost id={self.id} platform='{self.platform}' status='{self.status}'>"


class SocialAccount(Base):
    """
    Connected social media account for publishing integrations.
    """

    __tablename__ = "social_accounts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    strategy_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    platform: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    # platform: linkedin, instagram, facebook
    account_name: Mapped[str] = mapped_column(String(255), nullable=False)
    account_id: Mapped[str] = mapped_column(String(255), nullable=False)
    access_token: Mapped[str] = mapped_column(Text, nullable=False)
    refresh_token: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    token_expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    account_type: Mapped[str] = mapped_column(String(50), default="professional", server_default="professional", nullable=False)
    # account_type: professional, creator, personal, member, page
    publishing_supported: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    verified_scopes: Mapped[Optional[List[str]]] = mapped_column(PortableJSON, default=list, nullable=True)
    profile_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    avatar_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(PortableJSON, nullable=True)

    connected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    def __repr__(self) -> str:
        return f"<SocialAccount id={self.id} platform='{self.platform}' account_name='{self.account_name}'>"


class OAuthState(Base):
    """
    Persistent, single-use OAuth CSRF state record shared across backend workers and restarts.
    """

    __tablename__ = "oauth_states"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    state: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    platform: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    browser_binding_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    def __repr__(self) -> str:
        return f"<OAuthState platform='{self.platform}' expires_at={self.expires_at}>"


class MediaAsset(Base):
    """
    Stored image or visual asset uploaded by a user or generated by an image provider.
    """

    __tablename__ = "media_assets"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    strategy_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    post_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("scheduled_posts.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    brand_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(500), nullable=False)
    storage_provider: Mapped[str] = mapped_column(
        String(50), default="local", server_default="local", nullable=False
    )
    storage_key: Mapped[Optional[str]] = mapped_column(String(500), nullable=True, index=True)
    public_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    public_upload_status: Mapped[str] = mapped_column(
        String(50), default="local_only", server_default="local_only", nullable=False
    )
    public_uploaded_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_sync_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    mime_type: Mapped[str] = mapped_column(String(100), default="image/png", nullable=False)
    width: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    height: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    platform_target: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    provider: Mapped[str] = mapped_column(String(50), default="uploaded", nullable=False)
    prompt: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    def __repr__(self) -> str:
        return f"<MediaAsset id={self.id} filename='{self.filename}' provider='{self.provider}'>"


class ChatSession(Base):
    """
    Conversational AI workspace session bound optionally to a BrandStrategy.
    """

    __tablename__ = "chat_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(255), default="New Brand Workspace Chat", nullable=False)
    strategy_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    brand_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True, index=True)
    context_json: Mapped[Optional[Dict[str, Any]]] = mapped_column(PortableJSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    messages: Mapped[List["ChatMessage"]] = relationship(
        "ChatMessage",
        back_populates="session",
        cascade="all, delete-orphan",
        order_by="asc(ChatMessage.created_at)",
    )

    def __repr__(self) -> str:
        return f"<ChatSession id={self.id} title='{self.title}'>"


class ChatMessage(Base):
    """
    Individual message and optional structured UI payload within a ChatSession.
    """

    __tablename__ = "chat_messages"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    session_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("chat_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(50), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    intent: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    structured_payload: Mapped[Optional[Dict[str, Any]]] = mapped_column(PortableJSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


    session: Mapped["ChatSession"] = relationship("ChatSession", back_populates="messages")

    def __repr__(self) -> str:
        return f"<ChatMessage id={self.id} role='{self.role}' intent='{self.intent}'>"



class BrandApprovalSettings(Base):
    """Per-brand WhatsApp approval configuration (Primary Approver policy)."""

    __tablename__ = "brand_approval_settings"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    approval_channel: Mapped[str] = mapped_column(String(50), default="whatsapp", nullable=False)
    approval_policy: Mapped[str] = mapped_column(String(50), default="primary", nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )



class BrandApprover(Base):
    """Brand-designated WhatsApp approver. At most one active primary approver per brand."""

    __tablename__ = "brand_approvers"
    __table_args__ = (
        Index(
            "ix_brand_approvers_one_active_primary_per_brand",
            "brand_id",
            unique=True,
            sqlite_where=text("is_primary = 1 AND active = 1"),
            postgresql_where=text("is_primary = true AND active = true"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    phone_number_e164: Mapped[str] = mapped_column(String(32), nullable=False)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )



class WhatsAppApprovalRequest(Base):
    """Expiring one-time WhatsApp approval request bound to a single post and primary approver."""

    __tablename__ = "whatsapp_approval_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("scheduled_posts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    primary_approver_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_approvers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False, index=True)
    # status: pending, approved, rejected, changes_requested, expired, cancelled
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, unique=True, index=True)
    message_preview: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    delivery_status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )



class WhatsAppApprovalEvent(Base):
    """Immutable audit log of WhatsApp approval lifecycle events."""

    __tablename__ = "whatsapp_approval_events"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    request_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("whatsapp_approval_requests.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    post_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("scheduled_posts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    actor_approver_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_approvers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    event_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    safe_metadata: Mapped[Dict[str, Any]] = mapped_column(PortableJSON, default=dict, nullable=False)


class User(Base):
    """Application user account for authentication and multi-brand authorization."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(255), nullable=False)
    global_role: Mapped[str] = mapped_column(
        String(32), default="member", server_default="member", nullable=False
    )
    # global_role: owner, member
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true", nullable=False)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    token_version: Mapped[int] = mapped_column(Integer, default=1, server_default="1", nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    locked_until: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )



class UserSession(Base):
    """Opaque rotating refresh-session record (stores SHA-256 hash only)."""

    __tablename__ = "user_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    refresh_token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    user_agent_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    ip_prefix: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )



class AuthToken(Base):
    """Single-use expiring token for email verification, password reset, or invites (hash-only)."""

    __tablename__ = "auth_tokens"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    purpose: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # purpose: email_verify, password_reset, invite
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )



class AuthAuditLog(Base):
    """Immutable audit log for authentication and authorization-sensitive events."""

    __tablename__ = "auth_audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    brand_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource_type: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    resource_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    ip_prefix: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    metadata_json: Mapped[Dict[str, Any]] = mapped_column(PortableJSON, default=dict, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class BrandMembership(Base):
    """Per-brand role assignment (admin, brand_manager, viewer) for a User."""

    __tablename__ = "brand_memberships"
    __table_args__ = (
        UniqueConstraint("user_id", "brand_id", name="uq_brand_memberships_user_brand"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    brand_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("brand_strategies.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    # role: admin, brand_manager, viewer
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class WhatsAppWebhookEvent(Base):
    """Persistent deduplication and audit record for incoming Meta WhatsApp webhook messages (wamid)."""

    __tablename__ = "whatsapp_webhook_events"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
        index=True,
    )
    wamid: Mapped[str] = mapped_column(String(255), nullable=False, unique=True, index=True)
    provider: Mapped[str] = mapped_column(String(32), default="meta", server_default="meta", nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="processing", server_default="processing", nullable=False)
    # status: processing, processed, rejected, ignored
    request_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("whatsapp_approval_requests.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    error_message: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone.utc), nullable=True)


