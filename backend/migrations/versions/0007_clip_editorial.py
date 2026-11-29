"""Editorial timelines on clips (CLIPFORGE 2.0, Stage 2)

Revision ID: 0007
Revises: 0006
Create Date: 2026-11-28 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = '0007'
down_revision: Union[str, None] = '0006'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Nullable, no default: existing clips keep rendering exactly as before (no timeline).
    op.add_column('clips', sa.Column('editorial', postgresql.JSONB(astext_type=sa.Text()), nullable=True))


def downgrade() -> None:
    op.drop_column('clips', 'editorial')
