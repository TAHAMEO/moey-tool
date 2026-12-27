"""Clip Doctor's background work (0.8.8): looking through the channel once a day, and comparing old with new.
Both only read from YouTube."""

from __future__ import annotations

from ..db.base import session_scope
from ..doctor import service
from ..jobs.registry import JobContext, handler


@handler("doctor.scan", queue="default", needs_secrets=True)
def scan_job(ctx: JobContext) -> dict:
    ctx.progress(0.1, label="Looking through your channel", stage="doctor")
    with session_scope() as db:
        result = service.scan(db)
    ctx.progress(0.8, label="Comparing old and new", stage="doctor")
    with session_scope() as db:
        result["compared"] = service.compare_due(db)
    return result
