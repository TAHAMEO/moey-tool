"""Clip Doctor: posted Shorts that got stuck, what was found and their new versions

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-27 02:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0013'
down_revision: Union[str, None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    op.create_table(
        'checkups',
        sa.Column('id', sa.Uuid(), nullable=False),
        sa.Column('platform', sa.String(length=20), nullable=False),
        sa.Column('external_id', sa.String(length=200), nullable=False),
        sa.Column('account_id', sa.Uuid(), nullable=True),
        sa.Column('url', sa.Text(), nullable=True),
        sa.Column('title', sa.String(length=300), nullable=False),
        sa.Column('posted_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('duration_s', sa.Float(), nullable=False),
        sa.Column('state', sa.String(length=20), nullable=False),
        *(sa.Column(name, JSONB, nullable=False) for name in ('numbers', 'curve', 'seconds', 'finding', 'cure', 'result')),
        sa.Column('clip_id', sa.Uuid(), nullable=True),
        sa.Column('project_id', sa.Uuid(), nullable=True),
        sa.Column('new_clip_id', sa.Uuid(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['account_id'], ['social_accounts.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['clip_id'], ['clips.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['new_clip_id'], ['clips.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('platform', 'external_id'),
    )
    op.create_index('ix_checkups_state', 'checkups', ['state'])
    op.create_index('ix_checkups_project_id', 'checkups', ['project_id'])


def downgrade() -> None:
    op.drop_table('checkups')
