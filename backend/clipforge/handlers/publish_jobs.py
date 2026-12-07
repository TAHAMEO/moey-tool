"""Publishing jobs (default queue: they need OAuth tokens)."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

from ..db.base import session_scope
from ..db.models import Clip, OutputPackage
from ..ingestion.urls import display_name
from ..jobs.registry import JobContext, PermanentError, RetryableError, handler
from ..publishing import schedule, service

#: What a post held back by a limit waits for (shown on the clip).
WAIT_LABELS = {"quota": "Waiting for the platform's limit to reset", "daily_limit": "Waiting for tomorrow (daily limit)",
               "upload_limit": "Waiting: YouTube channel upload limit", "ig_limit": "Waiting: Instagram 24-hour limit"}


_platform_locks: dict[str, threading.Lock] = {}
_platform_locks_guard = threading.Lock()


@contextmanager
def one_post_per_platform(ctx: JobContext, package_id: uuid.UUID) -> Iterator[None]:
    """Posts run side by side (jobs/worker.py), but only one per platform at a time: posts to
    different platforms go out together at their minute, while two to the same platform never
    refresh its sign-in or count its daily limit at the same moment."""
    with session_scope() as db:
        package = db.get(OutputPackage, package_id)
        platform = package.platform if package is not None else ""
    with _platform_locks_guard:
        lock = _platform_locks.setdefault(platform, threading.Lock())
    if not lock.acquire(blocking=False):
        waiting = f"Waiting for the {display_name(platform)} post before it"
        ctx.progress(None, label=waiting, stage="publish", message=waiting)
        while not lock.acquire(timeout=2):
            ctx.check()  # cancelled or paused while it waits
    try:
        yield
    finally:
        lock.release()


@handler("workflow.publish", queue="default", needs_secrets=True, parallel=True)  # waits for its minute
def publish_job(ctx: JobContext) -> dict:
    package_id = uuid.UUID(ctx.payload["package_id"])
    with one_post_per_platform(ctx, package_id):
        return _publish(ctx, package_id)


def _publish(ctx: JobContext, package_id: uuid.UUID) -> dict:
    ctx.progress(0.05, label="Publishing", stage="publish")
    try:
        result = service.publish(package_id, on_progress=lambda f: ctx.progress(0.1 + 0.8 * f, label="Uploading"),
                                 cancelled=ctx.cancelled)
    except service.PublishError as exc:
        if exc.code == "on_hold":
            # Publishing is on hold: the post keeps its time; the schedule check re-queues it when publishing resumes.
            return {"_label": "On hold", "on_hold": True, "message": str(exc)}
        if exc.code == "unscheduled":
            return {"_label": "Schedule cancelled", "message": str(exc)}
        if exc.reschedule_at is not None:
            with session_scope() as db:
                package = db.get(OutputPackage, package_id)
                if package.status != "scheduled":
                    package.status = "scheduled"  # held back by a daily limit or quota (no owner-chosen time)
                job = schedule.ensure_job(db, package, user_id=ctx.user_id, exclude=ctx.job_id,
                                          not_before=exc.reschedule_at)
                if job is not None and exc.code in WAIT_LABELS:
                    job.status_label = WAIT_LABELS[exc.code]  # what the next try waits for
                schedule.refresh_project_status(db, db.get(Clip, package.clip_id).project_id)
                forced = package.force
            label = "Waiting for the limit to reset" if forced else "Scheduled"
            return {"_label": label, "scheduled_at": exc.reschedule_at.isoformat(), "reason": str(exc), "force": forced}
        if exc.retryable:
            raise RetryableError(str(exc)) from exc
        with session_scope() as db:
            package = db.get(OutputPackage, package_id)
            if package is not None and exc.code not in ("draft_only",):
                package.status = "missed" if exc.code == "missed" else "failed"
                schedule.refresh_project_status(db, db.get(Clip, package.clip_id).project_id)
        label = "Missed its time" if exc.code == "missed" else "Not published"
        raise PermanentError(str(exc), code=exc.code, label=label) from exc
    if result.get("scheduled_at"):
        return {"_label": "Scheduled", **result}
    if result.get("status") == schedule.IN_INBOX:  # a TikTok draft: the creator posts it from the app
        label = "Already in your TikTok inbox" if result.get("duplicate") else "In your TikTok inbox"
    else:
        label = "Already published" if result.get("duplicate") else "Published"
    return {"_label": label, **result}


@handler("account.test", queue="default", needs_secrets=True, parallel=True)  # an upload
def account_test_job(ctx: JobContext) -> dict:
    """Settings → Accounts → Test → "Test upload": one test video, never posted (publishing/account_test.py)."""
    from ..publishing import account_test

    ctx.progress(0.05, label="Testing the account", stage="publish")
    result = account_test.run(uuid.UUID(ctx.payload["account_id"]), "upload",
                              on_step=lambda label: ctx.event(label, stage="publish"), cancelled=ctx.cancelled)
    return {"_label": "Working" if result["ok"] else "Not working", **result}
