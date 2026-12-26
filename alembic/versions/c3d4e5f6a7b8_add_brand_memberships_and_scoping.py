"""add brand memberships and scoping

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-18 13:02:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "c3d4e5f6a7b8"
down_revision: Union[str, Sequence[str], None] = "b2c3d4e5f6a7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "brand_memberships",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("brand_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["brand_id"], ["brand_strategies.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("user_id", "brand_id", name="uq_brand_memberships_user_brand"),
    )
    op.create_index("ix_brand_memberships_id", "brand_memberships", ["id"])
    op.create_index("ix_brand_memberships_user_id", "brand_memberships", ["user_id"])
    op.create_index("ix_brand_memberships_brand_id", "brand_memberships", ["brand_id"])
    op.create_index("ix_brand_memberships_role", "brand_memberships", ["role"])

    with op.batch_alter_table("brand_strategies") as batch_op:
        batch_op.add_column(sa.Column("owner_user_id", sa.Uuid(), nullable=True))
        batch_op.create_index("ix_brand_strategies_owner_user_id", ["owner_user_id"])
        batch_op.create_foreign_key(
            "fk_brand_strategies_owner_user_id",
            "users",
            ["owner_user_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("social_accounts") as batch_op:
        batch_op.add_column(sa.Column("strategy_id", sa.Uuid(), nullable=True))
        batch_op.create_index("ix_social_accounts_strategy_id", ["strategy_id"])
        batch_op.create_foreign_key(
            "fk_social_accounts_strategy_id",
            "brand_strategies",
            ["strategy_id"],
            ["id"],
            ondelete="SET NULL",
        )


def downgrade() -> None:
    with op.batch_alter_table("social_accounts") as batch_op:
        batch_op.drop_constraint("fk_social_accounts_strategy_id", type_="foreignkey")
        batch_op.drop_index("ix_social_accounts_strategy_id")
        batch_op.drop_column("strategy_id")

    with op.batch_alter_table("brand_strategies") as batch_op:
        batch_op.drop_constraint("fk_brand_strategies_owner_user_id", type_="foreignkey")
        batch_op.drop_index("ix_brand_strategies_owner_user_id")
        batch_op.drop_column("owner_user_id")

    op.drop_table("brand_memberships")
