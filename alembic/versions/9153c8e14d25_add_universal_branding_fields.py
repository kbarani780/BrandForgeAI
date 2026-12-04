"""add_universal_branding_fields

Revision ID: 9153c8e14d25
Revises: 0a1bb263c35e
Create Date: 2026-11-25 21:37:50.492731

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '9153c8e14d25'
down_revision: Union[str, Sequence[str], None] = '0a1bb263c35e'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema to support universal personal branding and manual publishing."""
    json_col_type = sa.JSON().with_variant(postgresql.JSONB(), 'postgresql')

    # Add fields to scheduled_posts
    with op.batch_alter_table('scheduled_posts') as batch_op:
        batch_op.add_column(sa.Column('publish_mode', sa.String(length=50), nullable=False, server_default='auto'))
        batch_op.add_column(sa.Column('publication_method', sa.String(length=50), nullable=True))
        batch_op.add_column(sa.Column('manual_published_by', sa.String(length=100), nullable=True))
        batch_op.add_column(sa.Column('manual_notes', sa.Text(), nullable=True))

    # Add fields to social_accounts
    with op.batch_alter_table('social_accounts') as batch_op:
        batch_op.add_column(sa.Column('account_type', sa.String(length=50), nullable=False, server_default='professional'))
        batch_op.add_column(sa.Column('publishing_supported', sa.Boolean(), nullable=False, server_default='true'))
        batch_op.add_column(sa.Column('verified_scopes', json_col_type, nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('social_accounts') as batch_op:
        batch_op.drop_column('verified_scopes')
        batch_op.drop_column('publishing_supported')
        batch_op.drop_column('account_type')

    with op.batch_alter_table('scheduled_posts') as batch_op:
        batch_op.drop_column('manual_notes')
        batch_op.drop_column('manual_published_by')
        batch_op.drop_column('publication_method')
        batch_op.drop_column('publish_mode')
