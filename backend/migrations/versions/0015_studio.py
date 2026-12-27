"""Projects edited by hand (videos, pictures, thumbnails) with their earlier versions

Revision ID: 0015
Revises: 0014
Create Date: 2026-12-27 22:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0015'
down_revision: Union[str, None] = '0014'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'studio_projects',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('kind', sa.String(10), nullable=False),
        sa.Column('title', sa.String(200), nullable=False),
        sa.Column('doc', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('clip_id', sa.UUID(), nullable=True),
        sa.Column('cover', sa.String(8), nullable=True),
        sa.Column('by_hand', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('preview_asset_id', sa.UUID(), nullable=True),
        sa.Column('result_asset_id', sa.UUID(), nullable=True),
        sa.Column('info', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['clip_id'], ['clips.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['preview_asset_id'], ['media_assets.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['result_asset_id'], ['media_assets.id'], ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_studio_projects_clip_id'), 'studio_projects', ['clip_id'])
    op.create_table(
        'studio_versions',
        sa.Column('id', sa.UUID(), nullable=False),
        sa.Column('studio_id', sa.UUID(), nullable=False),
        sa.Column('doc', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column('label', sa.String(80), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['studio_id'], ['studio_projects.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(op.f('ix_studio_versions_studio_id'), 'studio_versions', ['studio_id'])


def downgrade() -> None:
    op.drop_table('studio_versions')
    op.drop_table('studio_projects')
