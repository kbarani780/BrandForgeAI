"""add whatsapp approval tables

Revision ID: a1b2c3d4e5f6
Revises: f2c4d6e8a9b0
Create Date: 2026-12-17 16:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "a1b2c3d4e5f6"
down_revision: Union[str, Sequence[str], None] = "f2c4d6e8a9b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "brand_approval_settings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("approval_channel", sa.String(length=50), nullable=False, server_default="whatsapp"),
        sa.Column("approval_policy", sa.String(length=50), nullable=False, server_default="primary"),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["brand_id"], ["brand_strategies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("brand_id"),
    )
    op.create_index("ix_brand_approval_settings_id", "brand_approval_settings", ["id"])
    op.create_index("ix_brand_approval_settings_brand_id", "brand_approval_settings", ["brand_id"])

    op.create_table(
        "brand_approvers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("display_name", sa.String(length=255), nullable=False),
        sa.Column("phone_number_e164", sa.String(length=32), nullable=False),
        sa.Column("phone_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_primary", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["brand_id"], ["brand_strategies.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_brand_approvers_id", "brand_approvers", ["id"])
    op.create_index("ix_brand_approvers_brand_id", "brand_approvers", ["brand_id"])
    op.create_index(
        "ix_brand_approvers_one_active_primary_per_brand",
        "brand_approvers",
        ["brand_id"],
        unique=True,
        postgresql_where=sa.text("is_primary = true AND active = true"),
        sqlite_where=sa.text("is_primary = 1 AND active = 1"),
    )

    op.create_table(
        "whatsapp_approval_requests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("primary_approver_id", sa.Uuid(), nullable=True),
        sa.Column("status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("message_preview", sa.Text(), nullable=True),
        sa.Column("delivery_status", sa.String(length=50), nullable=False, server_default="pending"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["brand_id"], ["brand_strategies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["scheduled_posts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["primary_approver_id"], ["brand_approvers.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash"),
        sa.UniqueConstraint("idempotency_key"),
    )
    op.create_index("ix_whatsapp_approval_requests_id", "whatsapp_approval_requests", ["id"])
    op.create_index("ix_whatsapp_approval_requests_brand_id", "whatsapp_approval_requests", ["brand_id"])
    op.create_index("ix_whatsapp_approval_requests_post_id", "whatsapp_approval_requests", ["post_id"])
    op.create_index("ix_whatsapp_approval_requests_primary_approver_id", "whatsapp_approval_requests", ["primary_approver_id"])
    op.create_index("ix_whatsapp_approval_requests_status", "whatsapp_approval_requests", ["status"])
    op.create_index("ix_whatsapp_approval_requests_token_hash", "whatsapp_approval_requests", ["token_hash"])
    op.create_index("ix_whatsapp_approval_requests_idempotency_key", "whatsapp_approval_requests", ["idempotency_key"])

    op.create_table(
        "whatsapp_approval_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("actor_approver_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("event_timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "safe_metadata",
            sa.JSON().with_variant(postgresql.JSONB(), "postgresql"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["request_id"], ["whatsapp_approval_requests.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["brand_id"], ["brand_strategies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["scheduled_posts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_approver_id"], ["brand_approvers.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_whatsapp_approval_events_id", "whatsapp_approval_events", ["id"])
    op.create_index("ix_whatsapp_approval_events_request_id", "whatsapp_approval_events", ["request_id"])
    op.create_index("ix_whatsapp_approval_events_brand_id", "whatsapp_approval_events", ["brand_id"])
    op.create_index("ix_whatsapp_approval_events_post_id", "whatsapp_approval_events", ["post_id"])
    op.create_index("ix_whatsapp_approval_events_actor_approver_id", "whatsapp_approval_events", ["actor_approver_id"])
    op.create_index("ix_whatsapp_approval_events_action", "whatsapp_approval_events", ["action"])


def downgrade() -> None:
    op.drop_table("whatsapp_approval_events")
    op.drop_table("whatsapp_approval_requests")
    op.drop_table("brand_approvers")
    op.drop_table("brand_approval_settings")
