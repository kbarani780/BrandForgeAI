"""add r2 public media hosting fields

Revision ID: f2c4d6e8a9b0
Revises: e1b2c3d4f5a6
Create Date: 2026-12-16 16:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "f2c4d6e8a9b0"
down_revision: Union[str, Sequence[str], None] = "e1b2c3d4f5a6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "media_assets",
        sa.Column("storage_provider", sa.String(length=50), server_default="local", nullable=False),
    )
    op.add_column(
        "media_assets",
        sa.Column("storage_key", sa.String(length=500), nullable=True),
    )
    op.add_column(
        "media_assets",
        sa.Column("public_upload_status", sa.String(length=50), server_default="local_only", nullable=False),
    )
    op.add_column(
        "media_assets",
        sa.Column("public_uploaded_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "media_assets",
        sa.Column("last_sync_error", sa.Text(), nullable=True),
    )
    op.create_index("ix_media_assets_storage_key", "media_assets", ["storage_key"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_media_assets_storage_key", table_name="media_assets")
    op.drop_column("media_assets", "last_sync_error")
    op.drop_column("media_assets", "public_uploaded_at")
    op.drop_column("media_assets", "public_upload_status")
    op.drop_column("media_assets", "storage_key")
    op.drop_column("media_assets", "storage_provider")
