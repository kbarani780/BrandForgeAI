"""make scheduled_time nullable for drafts

Revision ID: e1b2c3d4f5a6
Revises: d7a9f2014c8b
Create Date: 2026-12-10 21:42:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e1b2c3d4f5a6"
down_revision: Union[str, Sequence[str], None] = "d7a9f2014c8b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("scheduled_posts", schema=None) as batch_op:
        batch_op.alter_column(
            "scheduled_time",
            existing_type=sa.DateTime(timezone=True),
            nullable=True,
        )


def downgrade() -> None:
    with op.batch_alter_table("scheduled_posts", schema=None) as batch_op:
        batch_op.alter_column(
            "scheduled_time",
            existing_type=sa.DateTime(timezone=True),
            nullable=False,
        )
