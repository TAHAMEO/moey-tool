"""Force publish (per package) and what used the YouTube quota each day

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-03 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0010'
down_revision: Union[str, None] = '0009'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

JSONB = postgresql.JSONB(astext_type=sa.Text())


def upgrade() -> None:
    # Existing packages keep publishing as before (not forced).
    op.add_column('output_packages', sa.Column('force', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('platform_quota_usage', sa.Column('operations', JSONB, nullable=False, server_default='{}'))
    op.add_column('platform_quota_usage', sa.Column('exhausted', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column('platform_quota_usage', 'exhausted')
    op.drop_column('platform_quota_usage', 'operations')
    op.drop_column('output_packages', 'force')
