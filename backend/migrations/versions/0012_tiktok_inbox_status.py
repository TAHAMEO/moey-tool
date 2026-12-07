"""TikTok drafts are "in your TikTok inbox", not published

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-07 12:00:00
"""
from typing import Sequence, Union

from alembic import op

revision: str = '0012'
down_revision: Union[str, None] = '0011'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Drafts sent to a creator's TikTok inbox were recorded as published, although the creator still
    # has to post them from the TikTok app. They now have their own status; CLIPFORGE marks them
    # published once TikTok says they were posted.
    op.execute("""
        UPDATE publications SET status = 'in_inbox'
        WHERE platform = 'tiktok' AND status = 'published' AND (verification ->> 'draft') = 'true'
    """)
    op.execute("""
        UPDATE output_packages SET status = 'in_inbox'
        WHERE status = 'published'
          AND id IN (SELECT package_id FROM publications WHERE status = 'in_inbox')
    """)


def downgrade() -> None:
    op.execute("UPDATE output_packages SET status = 'published' WHERE status = 'in_inbox'")
    op.execute("UPDATE publications SET status = 'published' WHERE status = 'in_inbox'")
