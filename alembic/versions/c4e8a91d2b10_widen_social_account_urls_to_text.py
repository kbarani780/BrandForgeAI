"""widen_social_account_urls_to_text

Revision ID: c4e8a91d2b10
Revises: 879bbda026f8
Create Date: 2026-12-04 21:08:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4e8a91d2b10'
down_revision: Union[str, Sequence[str], None] = '879bbda026f8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Widen social_accounts URL columns from VARCHAR(500) to TEXT for long Meta CDN URLs."""
    with op.batch_alter_table('social_accounts') as batch_op:
        batch_op.alter_column(
            'profile_url',
            existing_type=sa.String(length=500),
            type_=sa.Text(),
            existing_nullable=True,
        )
        batch_op.alter_column(
            'avatar_url',
            existing_type=sa.String(length=500),
            type_=sa.Text(),
            existing_nullable=True,
        )


def downgrade() -> None:
    """Revert social_accounts URL columns back to VARCHAR(500)."""
    with op.batch_alter_table('social_accounts') as batch_op:
        batch_op.alter_column(
            'avatar_url',
            existing_type=sa.Text(),
            type_=sa.String(length=500),
            existing_nullable=True,
        )
        batch_op.alter_column(
            'profile_url',
            existing_type=sa.Text(),
            type_=sa.String(length=500),
            existing_nullable=True,
        )
