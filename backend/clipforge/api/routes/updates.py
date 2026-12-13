"""In-app updates (0.8): is a newer CLIPFORGE out, and the yt-dlp updater (services/updates.py)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...db.models import Job
from ...jobs import queue
from ...security.audit import audit
from ...services import app_settings, updates
from ..deps import Principal, admin, client_ip, viewer

router = APIRouter(prefix="/updates", tags=["updates"])


def _job(db: Session) -> dict[str, Any] | None:
    """The latest yt-dlp update: running, or how the last one ended."""
    job = db.execute(select(Job).where(Job.type == updates.UPDATE_JOB).order_by(Job.created_at.desc())).scalars().first()
    if job is None:
        return None
    summary = queue.job_summary(job)
    return {k: summary[k] for k in ("id", "status", "label", "progress", "error", "finished_at", "fix")}


def _status(db: Session) -> dict[str, Any]:
    enabled = app_settings.get_section(db, "updates").check_for_updates
    return {**updates.status(enabled=enabled), "job": _job(db)}


@router.get("")
def get_updates(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """What the version notice and Settings show. Only reads what the last check found (no network)."""
    return _status(db)


@router.post("/check")
def check_now(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(admin)) -> dict:
    """Check now (asks GitHub and PyPI once, whether or not daily checks are on)."""
    updates.check(force=True)
    return _status(db)


@router.post("/downloader")
def update_downloader(request: Request, db: Session = Depends(get_db, scope="function"),
                      principal: Principal = Depends(admin)) -> dict:
    """Start updating yt-dlp (one update at a time). The media worker does it; GET /updates follows it."""
    job = queue.enqueue(db, updates.UPDATE_JOB, {}, queue="media", user_id=principal.id, priority=50,
                        dedupe_key=updates.UPDATE_JOB, max_attempts=1, status_label="Updating the downloader")
    audit(db, "updates.downloader", user_id=principal.id, target_type="job", target_id=job.id, ip=client_ip(request))
    db.flush()
    return _status(db)


@router.post("/downloader/built-in")
def use_built_in(request: Request, db: Session = Depends(get_db, scope="function"),
                 principal: Principal = Depends(admin)) -> dict:
    """Use the yt-dlp that came with CLIPFORGE again (the next download picks it up)."""
    if updates.drop_updated(reason="the owner chose the built-in version"):
        audit(db, "updates.downloader_built_in", user_id=principal.id, target_type="settings", target_id="downloader",
              ip=client_ip(request))
    return _status(db)
