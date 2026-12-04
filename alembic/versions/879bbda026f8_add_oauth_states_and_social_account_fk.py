"""add_oauth_states_and_social_account_fk

Revision ID: 879bbda026f8
Revises: 9153c8e14d25
Create Date: 2026-11-29 21:28:56.220662

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '879bbda026f8'
down_revision: Union[str, Sequence[str], None] = '9153c8e14d25'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add persistent oauth_states table and nullable social_account_id foreign keys."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    existing_tables = set(inspector.get_table_names())

    if 'oauth_states' not in existing_tables:
        op.create_table(
            'oauth_states',
            sa.Column('id', sa.Uuid(), nullable=False),
            sa.Column('state', sa.String(length=255), nullable=False),
            sa.Column('platform', sa.String(length=50), nullable=False),
            sa.Column('browser_binding_hash', sa.String(length=64), nullable=True),
            sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
            sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
        op.create_index(op.f('ix_oauth_states_id'), 'oauth_states', ['id'], unique=False)
        op.create_index(op.f('ix_oauth_states_state'), 'oauth_states', ['state'], unique=True)
        op.create_index(op.f('ix_oauth_states_platform'), 'oauth_states', ['platform'], unique=False)
        op.create_index(op.f('ix_oauth_states_expires_at'), 'oauth_states', ['expires_at'], unique=False)

    auto_cols = {c['name'] for c in inspector.get_columns('automations')}
    if 'social_account_id' not in auto_cols:
        with op.batch_alter_table('automations') as batch_op:
            batch_op.add_column(sa.Column('social_account_id', sa.Uuid(), nullable=True))
            batch_op.create_index(op.f('ix_automations_social_account_id'), ['social_account_id'], unique=False)
            batch_op.create_foreign_key(
                'fk_automations_social_account_id',
                'social_accounts',
                ['social_account_id'],
                ['id'],
                ondelete='SET NULL',
            )

    post_cols = {c['name'] for c in inspector.get_columns('scheduled_posts')}
    if 'social_account_id' not in post_cols:
        with op.batch_alter_table('scheduled_posts') as batch_op:
            batch_op.add_column(sa.Column('social_account_id', sa.Uuid(), nullable=True))
            batch_op.create_index(op.f('ix_scheduled_posts_social_account_id'), ['social_account_id'], unique=False)
            batch_op.create_foreign_key(
                'fk_scheduled_posts_social_account_id',
                'social_accounts',
                ['social_account_id'],
                ['id'],
                ondelete='SET NULL',
            )


def downgrade() -> None:
    """Remove social_account_id foreign keys and oauth_states table."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)

    post_cols = {c['name'] for c in inspector.get_columns('scheduled_posts')}
    if 'social_account_id' in post_cols:
        post_fks = {fk['name'] for fk in inspector.get_foreign_keys('scheduled_posts') if fk.get('name')}
        post_idx = {ix['name'] for ix in inspector.get_indexes('scheduled_posts') if ix.get('name')}
        with op.batch_alter_table('scheduled_posts') as batch_op:
            if 'fk_scheduled_posts_social_account_id' in post_fks:
                batch_op.drop_constraint('fk_scheduled_posts_social_account_id', type_='foreignkey')
            if op.f('ix_scheduled_posts_social_account_id') in post_idx:
                batch_op.drop_index(op.f('ix_scheduled_posts_social_account_id'))
            batch_op.drop_column('social_account_id')

    auto_cols = {c['name'] for c in inspector.get_columns('automations')}
    if 'social_account_id' in auto_cols:
        auto_fks = {fk['name'] for fk in inspector.get_foreign_keys('automations') if fk.get('name')}
        auto_idx = {ix['name'] for ix in inspector.get_indexes('automations') if ix.get('name')}
        with op.batch_alter_table('automations') as batch_op:
            if 'fk_automations_social_account_id' in auto_fks:
                batch_op.drop_constraint('fk_automations_social_account_id', type_='foreignkey')
            if op.f('ix_automations_social_account_id') in auto_idx:
                batch_op.drop_index(op.f('ix_automations_social_account_id'))
            batch_op.drop_column('social_account_id')

    if 'oauth_states' in set(inspector.get_table_names()):
        oauth_idx = {ix['name'] for ix in inspector.get_indexes('oauth_states') if ix.get('name')}
        for ix_name in (
            op.f('ix_oauth_states_expires_at'),
            op.f('ix_oauth_states_platform'),
            op.f('ix_oauth_states_state'),
            op.f('ix_oauth_states_id'),
        ):
            if ix_name in oauth_idx:
                op.drop_index(ix_name, table_name='oauth_states')
        op.drop_table('oauth_states')
