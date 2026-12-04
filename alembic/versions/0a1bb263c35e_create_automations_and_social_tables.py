"""create_automations_and_social_tables

Revision ID: 0a1bb263c35e
Revises: 32aa5ca712a5
Create Date: 2026-11-17 12:52:28.991301

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = '0a1bb263c35e'
down_revision: Union[str, Sequence[str], None] = '32aa5ca712a5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema to include automations, executions, scheduled posts, and social accounts."""
    json_col_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), 'postgresql')

    # 1. automations table
    op.create_table(
        'automations',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('strategy_id', sa.Uuid(), nullable=True),
        sa.Column('brand_name', sa.String(length=255), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('platform', sa.String(length=50), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='active'),
        sa.Column('frequency', sa.String(length=50), nullable=False, server_default='weekly'),
        sa.Column('preferred_days', json_col_type, nullable=False),
        sa.Column('preferred_time', sa.String(length=20), nullable=False, server_default='09:00'),
        sa.Column('timezone', sa.String(length=100), nullable=False, server_default='UTC'),
        sa.Column('content_type', sa.String(length=100), nullable=False, server_default='Thought Leadership'),
        sa.Column('brand_voice', sa.String(length=255), nullable=False, server_default='Professional & Authoritative'),
        sa.Column('target_audience', sa.Text(), nullable=False),
        sa.Column('content_language', sa.String(length=50), nullable=False, server_default='English'),
        sa.Column('hashtag_preferences', json_col_type, nullable=False),
        sa.Column('approval_required', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('start_date', sa.DateTime(timezone=True), nullable=True),
        sa.Column('next_execution_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('last_executed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['strategy_id'], ['brand_strategies.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_automations_id'), 'automations', ['id'], unique=False)
    op.create_index(op.f('ix_automations_strategy_id'), 'automations', ['strategy_id'], unique=False)
    op.create_index(op.f('ix_automations_brand_name'), 'automations', ['brand_name'], unique=False)
    op.create_index(op.f('ix_automations_platform'), 'automations', ['platform'], unique=False)
    op.create_index(op.f('ix_automations_status'), 'automations', ['status'], unique=False)

    # 2. automation_executions table
    op.create_table(
        'automation_executions',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('automation_id', sa.Uuid(), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='running'),
        sa.Column('execution_type', sa.String(length=50), nullable=False, server_default='manual'),
        sa.Column('items_generated', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('items_published', sa.Integer(), nullable=False, server_default='0'),
        sa.Column('logs', json_col_type, nullable=False),
        sa.Column('details', json_col_type, nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['automation_id'], ['automations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_automation_executions_id'), 'automation_executions', ['id'], unique=False)
    op.create_index(op.f('ix_automation_executions_automation_id'), 'automation_executions', ['automation_id'], unique=False)
    op.create_index(op.f('ix_automation_executions_status'), 'automation_executions', ['status'], unique=False)

    # 3. scheduled_posts table
    op.create_table(
        'scheduled_posts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('automation_id', sa.Uuid(), nullable=True),
        sa.Column('strategy_id', sa.Uuid(), nullable=True),
        sa.Column('brand_name', sa.String(length=255), nullable=False),
        sa.Column('platform', sa.String(length=50), nullable=False),
        sa.Column('headline', sa.String(length=255), nullable=True),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('hashtags', json_col_type, nullable=False),
        sa.Column('call_to_action', sa.String(length=255), nullable=True),
        sa.Column('media_urls', json_col_type, nullable=False),
        sa.Column('scheduled_time', sa.DateTime(timezone=True), nullable=False),
        sa.Column('status', sa.String(length=50), nullable=False, server_default='scheduled'),
        sa.Column('approval_status', sa.String(length=50), nullable=False, server_default='approved'),
        sa.Column('approved_by', sa.String(length=100), nullable=True),
        sa.Column('approved_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('rejection_reason', sa.Text(), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('platform_post_id', sa.String(length=255), nullable=True),
        sa.Column('platform_post_url', sa.String(length=500), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['automation_id'], ['automations.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['strategy_id'], ['brand_strategies.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_scheduled_posts_id'), 'scheduled_posts', ['id'], unique=False)
    op.create_index(op.f('ix_scheduled_posts_automation_id'), 'scheduled_posts', ['automation_id'], unique=False)
    op.create_index(op.f('ix_scheduled_posts_strategy_id'), 'scheduled_posts', ['strategy_id'], unique=False)
    op.create_index(op.f('ix_scheduled_posts_brand_name'), 'scheduled_posts', ['brand_name'], unique=False)
    op.create_index(op.f('ix_scheduled_posts_platform'), 'scheduled_posts', ['platform'], unique=False)
    op.create_index(op.f('ix_scheduled_posts_scheduled_time'), 'scheduled_posts', ['scheduled_time'], unique=False)
    op.create_index(op.f('ix_scheduled_posts_status'), 'scheduled_posts', ['status'], unique=False)
    op.create_index(op.f('ix_scheduled_posts_approval_status'), 'scheduled_posts', ['approval_status'], unique=False)

    # 4. social_accounts table
    op.create_table(
        'social_accounts',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('platform', sa.String(length=50), nullable=False),
        sa.Column('account_name', sa.String(length=255), nullable=False),
        sa.Column('account_id', sa.String(length=255), nullable=False),
        sa.Column('access_token', sa.Text(), nullable=False),
        sa.Column('refresh_token', sa.Text(), nullable=True),
        sa.Column('token_expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('profile_url', sa.String(length=500), nullable=True),
        sa.Column('avatar_url', sa.String(length=500), nullable=True),
        sa.Column('metadata_json', json_col_type, nullable=True),
        sa.Column('connected_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_social_accounts_id'), 'social_accounts', ['id'], unique=False)
    op.create_index(op.f('ix_social_accounts_platform'), 'social_accounts', ['platform'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index(op.f('ix_social_accounts_platform'), table_name='social_accounts')
    op.drop_index(op.f('ix_social_accounts_id'), table_name='social_accounts')
    op.drop_table('social_accounts')

    op.drop_index(op.f('ix_scheduled_posts_approval_status'), table_name='scheduled_posts')
    op.drop_index(op.f('ix_scheduled_posts_status'), table_name='scheduled_posts')
    op.drop_index(op.f('ix_scheduled_posts_scheduled_time'), table_name='scheduled_posts')
    op.drop_index(op.f('ix_scheduled_posts_platform'), table_name='scheduled_posts')
    op.drop_index(op.f('ix_scheduled_posts_brand_name'), table_name='scheduled_posts')
    op.drop_index(op.f('ix_scheduled_posts_strategy_id'), table_name='scheduled_posts')
    op.drop_index(op.f('ix_scheduled_posts_automation_id'), table_name='scheduled_posts')
    op.drop_index(op.f('ix_scheduled_posts_id'), table_name='scheduled_posts')
    op.drop_table('scheduled_posts')

    op.drop_index(op.f('ix_automation_executions_status'), table_name='automation_executions')
    op.drop_index(op.f('ix_automation_executions_automation_id'), table_name='automation_executions')
    op.drop_index(op.f('ix_automation_executions_id'), table_name='automation_executions')
    op.drop_table('automation_executions')

    op.drop_index(op.f('ix_automations_status'), table_name='automations')
    op.drop_index(op.f('ix_automations_platform'), table_name='automations')
    op.drop_index(op.f('ix_automations_brand_name'), table_name='automations')
    op.drop_index(op.f('ix_automations_strategy_id'), table_name='automations')
    op.drop_index(op.f('ix_automations_id'), table_name='automations')
    op.drop_table('automations')
