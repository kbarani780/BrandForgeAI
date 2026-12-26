"""add whatsapp webhook events deduplication table

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-18 15:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "d4e5f6a7b8c9"
down_revision: Union[str, Sequence[str], None] = "c3d4e5f6a7b8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "whatsapp_webhook_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("wamid", sa.String(length=255), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="meta"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="processing"),
        sa.Column("request_id", sa.Uuid(), nullable=True),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["request_id"],
            ["whatsapp_approval_requests.id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("wamid", name="uq_whatsapp_webhook_events_wamid"),
    )
    op.create_index("ix_whatsapp_webhook_events_id", "whatsapp_webhook_events", ["id"])
    op.create_index("ix_whatsapp_webhook_events_wamid", "whatsapp_webhook_events", ["wamid"])
    op.create_index("ix_whatsapp_webhook_events_request_id", "whatsapp_webhook_events", ["request_id"])


def downgrade() -> None:
    op.drop_table("whatsapp_webhook_events")
