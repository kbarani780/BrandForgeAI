"""add_recurring_scheduling_media_and_chat

Revision ID: d7a9f2014c8b
Revises: c4e8a91d2b10
Create Date: 2026-12-08 23:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "d7a9f2014c8b"
down_revision: Union[str, Sequence[str], None] = "c4e8a91d2b10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add recurring schedule fields, post deduplication/retry metadata, media assets, and chat tables."""
    json_col_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    with op.batch_alter_table("automations") as batch_op:
        batch_op.add_column(
            sa.Column(
                "platforms",
                json_col_type,
                nullable=False,
                server_default=sa.text("'[]'"),
            )
        )
        batch_op.add_column(
            sa.Column("end_date", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "posts_per_day",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("1"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "publish_mode",
                sa.String(length=50),
                nullable=False,
                server_default=sa.text("'manual'"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "retry_count",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch_op.add_column(
            sa.Column(
                "max_retries",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("3"),
            )
        )

    with op.batch_alter_table("scheduled_posts") as batch_op:
        batch_op.add_column(
            sa.Column("image_metadata", json_col_type, nullable=True)
        )
        batch_op.add_column(
            sa.Column("timezone", sa.String(length=100), nullable=True)
        )
        batch_op.add_column(
            sa.Column("occurrence_key", sa.String(length=255), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "retry_count",
                sa.Integer(),
                nullable=False,
                server_default=sa.text("0"),
            )
        )
        batch_op.add_column(
            sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.create_index(
            "ix_scheduled_posts_occurrence_key",
            ["occurrence_key"],
            unique=True,
        )

    op.create_table(
        "media_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("strategy_id", sa.Uuid(), nullable=True),
        sa.Column("post_id", sa.Uuid(), nullable=True),
        sa.Column("brand_name", sa.String(length=255), nullable=True),
        sa.Column("filename", sa.String(length=255), nullable=False),
        sa.Column("storage_path", sa.String(length=500), nullable=False),
        sa.Column("public_url", sa.Text(), nullable=True),
        sa.Column("mime_type", sa.String(length=100), nullable=False, server_default="image/png"),
        sa.Column("width", sa.Integer(), nullable=True),
        sa.Column("height", sa.Integer(), nullable=True),
        sa.Column("platform_target", sa.String(length=50), nullable=True),
        sa.Column("provider", sa.String(length=50), nullable=False, server_default="uploaded"),
        sa.Column("prompt", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["strategy_id"], ["brand_strategies.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["post_id"], ["scheduled_posts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_media_assets_id"), "media_assets", ["id"], unique=False)
    op.create_index(op.f("ix_media_assets_strategy_id"), "media_assets", ["strategy_id"], unique=False)
    op.create_index(op.f("ix_media_assets_post_id"), "media_assets", ["post_id"], unique=False)
    op.create_index(op.f("ix_media_assets_brand_name"), "media_assets", ["brand_name"], unique=False)

    op.create_table(
        "chat_sessions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False, server_default="New Brand Workspace Chat"),
        sa.Column("strategy_id", sa.Uuid(), nullable=True),
        sa.Column("brand_name", sa.String(length=255), nullable=True),
        sa.Column("context_json", json_col_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["strategy_id"], ["brand_strategies.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_chat_sessions_id"), "chat_sessions", ["id"], unique=False)
    op.create_index(op.f("ix_chat_sessions_strategy_id"), "chat_sessions", ["strategy_id"], unique=False)
    op.create_index(op.f("ix_chat_sessions_brand_name"), "chat_sessions", ["brand_name"], unique=False)

    op.create_table(
        "chat_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("session_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=50), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("intent", sa.String(length=100), nullable=True),
        sa.Column("structured_payload", json_col_type, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["session_id"], ["chat_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_chat_messages_id"), "chat_messages", ["id"], unique=False)
    op.create_index(op.f("ix_chat_messages_session_id"), "chat_messages", ["session_id"], unique=False)


def downgrade() -> None:
    """Revert chat, media asset, scheduled post, and automation recurring schedule schema additions."""
    op.drop_index(op.f("ix_chat_messages_session_id"), table_name="chat_messages")
    op.drop_index(op.f("ix_chat_messages_id"), table_name="chat_messages")
    op.drop_table("chat_messages")

    op.drop_index(op.f("ix_chat_sessions_brand_name"), table_name="chat_sessions")
    op.drop_index(op.f("ix_chat_sessions_strategy_id"), table_name="chat_sessions")
    op.drop_index(op.f("ix_chat_sessions_id"), table_name="chat_sessions")
    op.drop_table("chat_sessions")

    op.drop_index(op.f("ix_media_assets_brand_name"), table_name="media_assets")
    op.drop_index(op.f("ix_media_assets_post_id"), table_name="media_assets")
    op.drop_index(op.f("ix_media_assets_strategy_id"), table_name="media_assets")
    op.drop_index(op.f("ix_media_assets_id"), table_name="media_assets")
    op.drop_table("media_assets")

    with op.batch_alter_table("scheduled_posts") as batch_op:
        batch_op.drop_index("ix_scheduled_posts_occurrence_key")
        batch_op.drop_column("next_retry_at")
        batch_op.drop_column("retry_count")
        batch_op.drop_column("occurrence_key")
        batch_op.drop_column("timezone")
        batch_op.drop_column("image_metadata")

    with op.batch_alter_table("automations") as batch_op:
        batch_op.drop_column("max_retries")
        batch_op.drop_column("retry_count")
        batch_op.drop_column("publish_mode")
        batch_op.drop_column("posts_per_day")
        batch_op.drop_column("end_date")
        batch_op.drop_column("platforms")
