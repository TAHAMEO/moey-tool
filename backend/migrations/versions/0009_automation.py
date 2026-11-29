"""Full automation (trends, runs, picks) and the account each post goes out on

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-29 15:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0009'
down_revision: Union[str, None] = '0008'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    # Nullable: existing packages keep going to the platform's (default) account.
    op.add_column('output_packages', sa.Column('account_id', sa.Uuid(), nullable=True))
    op.create_foreign_key('output_packages_account_id_fkey', 'output_packages', 'social_accounts', ['account_id'], ['id'],
                          ondelete='SET NULL')
    op.create_table(
        'trend_signals',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('platform', sa.String(length=20), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('external_id', sa.String(length=200), nullable=False),
        sa.Column('title', sa.Text(), nullable=False, server_default=''),
        sa.Column('url', sa.Text(), nullable=True),
        sa.Column('channel', sa.String(length=300), nullable=True),
        sa.Column('region', sa.String(length=10), nullable=True),
        sa.Column('views', sa.Float(), nullable=True),
        sa.Column('likes', sa.Float(), nullable=True),
        sa.Column('comments', sa.Float(), nullable=True),
        sa.Column('velocity', sa.Float(), nullable=True),
        sa.Column('keywords', JSONB, nullable=False, server_default='[]'),
        sa.Column('license', sa.String(length=40), nullable=True),
        sa.Column('published_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('first_seen_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('scanned_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('platform', 'kind', 'external_id'),
    )
    op.create_table(
        'automation_runs',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('trigger', sa.String(length=20), nullable=False, server_default='schedule'),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='running'),
        sa.Column('summary', JSONB, nullable=False, server_default='{}'),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'automation_picks',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('run_id', sa.Uuid(), nullable=False),
        sa.Column('source_key', sa.String(length=300), nullable=False),
        sa.Column('topic', sa.String(length=120), nullable=False),
        sa.Column('rights', sa.String(length=20), nullable=False),
        sa.Column('score', sa.Float(), nullable=False, server_default='0'),
        sa.Column('reason', sa.Text(), nullable=False, server_default=''),
        sa.Column('project_id', sa.Uuid(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['run_id'], ['automation_runs.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_automation_picks_run_id', 'automation_picks', ['run_id'])
    op.create_index('ix_automation_picks_source_key', 'automation_picks', ['source_key'])


def downgrade() -> None:
    op.drop_index('ix_automation_picks_source_key', table_name='automation_picks')
    op.drop_index('ix_automation_picks_run_id', table_name='automation_picks')
    op.drop_table('automation_picks')
    op.drop_table('automation_runs')
    op.drop_table('trend_signals')
    op.drop_constraint('output_packages_account_id_fkey', 'output_packages', type_='foreignkey')
    op.drop_column('output_packages', 'account_id')
