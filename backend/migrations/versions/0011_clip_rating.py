"""The owner's 👍 / 👎 on clips (learning/taste.py learns what they like from it)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-05 18:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = '0011'
down_revision: Union[str, None] = '0010'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Existing clips start unrated: nothing changes until the owner rates a clip.
    op.add_column('clips', sa.Column('rating', sa.SmallInteger(), nullable=True))
    op.add_column('clips', sa.Column('rating_reason', sa.String(length=40), nullable=True))
    op.add_column('clips', sa.Column('rated_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_clips_rated', 'clips', ['rated_at'], postgresql_where=sa.text('rating IS NOT NULL'))


def downgrade() -> None:
    op.drop_index('ix_clips_rated', table_name='clips')
    op.drop_column('clips', 'rated_at')
    op.drop_column('clips', 'rating_reason')
    op.drop_column('clips', 'rating')
