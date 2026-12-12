"""Index jobs by last change, for the live job stream

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-11 12:00:00
"""
from typing import Sequence, Union

from alembic import op

revision: str = '0013'
down_revision: Union[str, None] = '0012'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # GET /api/jobs/stream asks once a second which jobs changed (jobs.updated_at): without an index
    # that read would scan every job ever run.
    op.create_index("ix_jobs_updated", "jobs", ["updated_at"])


def downgrade() -> None:
    op.drop_index("ix_jobs_updated", table_name="jobs")
