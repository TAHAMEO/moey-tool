"""Durable job queue on PostgreSQL.

* Claims use ``SELECT … FOR UPDATE SKIP LOCKED`` so any number of workers can
  compete safely.
* A claimed job holds a time-limited lease renewed by heartbeats. If a worker
  dies, the lease expires and the job is re-queued; handlers resume from their
  saved checkpoint (LangGraph checkpoints for workflows, per-chunk records
  for media work), so nothing restarts from scratch.
* Failures are retried with exponential backoff up to ``max_attempts``; failed
  jobs are never silently discarded — they stay inspectable and retryable.
* Parent/child: a workflow waits (status ``waiting``) on children grouped by
  ``wait_group``; when every child in the group is terminal the parent is
  re-queued with the children's outcomes as its ``resume_value``.

Redis only carries wake-up signals; without it workers poll.
"""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from collections.abc import Collection
from datetime import timedelta
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from ..db.base import session_scope, utcnow
from ..db.models import Job, JobEvent, Project
from ..security.redact import public_error
from ..services import redis_client

log = logging.getLogger(__name__)

ACTIVE = ("queued", "running", "waiting", "paused")
TERMINAL = ("completed", "failed", "cancelled")
SYSTEM_TYPES_IGNORING_PAUSE = ("maintenance.", "analytics.", "learning.")


def _signal(queue: str) -> None:
    redis_client.publish(f"cf:queue:{queue}", "1")


def _progress_event(job: Job) -> None:
    redis_client.publish(
        "cf:jobs",
        json.dumps({"id": str(job.id), "status": job.status, "label": job.status_label, "progress": job.progress,
                    "project_id": str(job.project_id) if job.project_id else None}),
    )


# ---------------------------------------------------------------- enqueue
def enqueue(
    db: Session,
    job_type: str,
    payload: dict[str, Any] | None = None,
    *,
    queue: str = "default",
    priority: int = 100,
    dedupe_key: str | None = None,
    parent_id: uuid.UUID | None = None,
    wait_group: str | None = None,
    project_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    run_after=None,
    max_attempts: int = 3,
    status_label: str = "Queued",
) -> Job:
    """Create a job (or return the active job with the same ``dedupe_key``)."""
    if dedupe_key:
        existing = db.execute(
            select(Job).where(Job.dedupe_key == dedupe_key, Job.status.in_(ACTIVE))
        ).scalar_one_or_none()
        if existing is not None:
            return existing
    job = Job(
        type=job_type,
        queue=queue,
        payload=payload or {},
        priority=priority,
        dedupe_key=dedupe_key,
        parent_id=parent_id,
        wait_group=wait_group,
        project_id=project_id,
        user_id=user_id,
        run_after=run_after or utcnow(),
        max_attempts=max_attempts,
        status_label=status_label,
    )
    db.add(job)
    db.flush()
    db.add(JobEvent(job_id=job.id, message=f"Queued {job_type}", stage="queued"))
    _signal(queue)
    return job


def ensure_child(db: Session, parent: Job | uuid.UUID, key: str, job_type: str, payload: dict[str, Any], *,
                 queue: str = "default", wait_group: str, max_attempts: int = 3, priority: int = 90,
                 status_label: str = "Queued") -> Job:
    """Idempotently create the child identified by ``key`` under ``parent``.

    Re-executing a workflow node (which LangGraph does on resume) must not
    spawn duplicate children, so children are looked up by (parent, key).
    """
    parent_id = parent.id if isinstance(parent, Job) else parent
    parent_row = db.get(Job, parent_id)
    existing = db.execute(
        select(Job).where(Job.parent_id == parent_id, Job.payload["child_key"].astext == key)
    ).scalars().first()
    if existing is not None:
        return existing
    return enqueue(
        db, job_type, {**payload, "child_key": key}, queue=queue, parent_id=parent_id, wait_group=wait_group,
        project_id=parent_row.project_id if parent_row else None,
        user_id=parent_row.user_id if parent_row else None, max_attempts=max_attempts, priority=priority,
        status_label=status_label,
    )


# ------------------------------------------------------------------ claim
def claim(worker_id: str, queues: list[str], lease_seconds: int, *, paused: bool = False,
          types: Collection[str] | None = None, exclude_types: Collection[str] | None = None) -> Job | None:
    """Take the next due job: lowest priority number first, then the oldest. ``types`` and
    ``exclude_types`` limit which job types are taken (the worker's lanes, jobs/worker.py)."""
    with session_scope() as db:
        now = utcnow()
        query = (
            select(Job)
            .where(Job.queue.in_(queues), Job.status == "queued", Job.run_after <= now)
            .order_by(Job.priority, Job.created_at)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if types is not None:
            query = query.where(Job.type.in_(list(types)))
        if exclude_types:
            query = query.where(Job.type.not_in(list(exclude_types)))
        if paused:
            query = query.where(or_(*[Job.type.startswith(p) for p in SYSTEM_TYPES_IGNORING_PAUSE]))
        job = db.execute(query).scalar_one_or_none()
        if job is None:
            return None
        job.status = "running"
        job.locked_by = worker_id
        job.attempts += 1
        job.lease_expires_at = now + timedelta(seconds=lease_seconds)
        job.heartbeat_at = now
        job.started_at = job.started_at or now
        if job.status_label in ("Queued", "Retrying"):
            job.status_label = "Starting"
        db.add(JobEvent(job_id=job.id, message=f"Started by {worker_id} (attempt {job.attempts})", stage="running"))
        db.flush()
        db.expunge(job)
        return job


def heartbeat(job_id: uuid.UUID, worker_id: str, lease_seconds: int) -> dict[str, bool]:
    """Renew the lease. Returns flags telling the worker to stop."""
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None or job.locked_by != worker_id or job.status != "running":
            # The lease lapsed and the job was handed on (or deleted): stop working on it, but leave
            # its status alone. It is not this worker's to finish, and nobody cancelled it.
            return {"lost": True, "cancel": False, "pause": False}
        job.heartbeat_at = utcnow()
        job.lease_expires_at = job.heartbeat_at + timedelta(seconds=lease_seconds)
        return {"lost": False, "cancel": job.cancel_requested,
                "pause": bool((job.checkpoint or {}).get("pause_requested"))}


def control_flags(job_ids: Collection[uuid.UUID], worker_id: str) -> dict[uuid.UUID, dict[str, bool]]:
    """What the owner asked of these running jobs (Stop, Pause, keep the download), in one small query.
    The worker asks every second, so a stop is noticed within about a second instead of at the next
    heartbeat (10 s). "lost": the job is no longer this worker's (see :func:`heartbeat`)."""
    ids = list(job_ids)
    if not ids:
        return {}
    with session_scope() as db:
        rows = db.execute(select(Job.id, Job.status, Job.locked_by, Job.cancel_requested, Job.checkpoint)
                          .where(Job.id.in_(ids))).all()
    flags: dict[uuid.UUID, dict[str, bool]] = {
        job_id: {"lost": True, "cancel": False, "pause": False, "keep": False} for job_id in ids}
    for job_id, status, locked_by, cancel_requested, checkpoint in rows:
        checkpoint = checkpoint or {}
        lost = status != "running" or locked_by != worker_id
        flags[job_id] = {"lost": lost, "cancel": bool(cancel_requested) and not lost,
                         "pause": bool(checkpoint.get("pause_requested")) and not lost,
                         "keep": bool(checkpoint.get("keep_partial"))}
    return flags


# --------------------------------------------------------------- progress
#: Pure progress updates (a number and live figures, nothing else) are written at most once a second, or
#: sooner when the number moved by 1% or more (0.8): FFmpeg reports about twice a second, downloads many
#: times a second, and each write was a database transaction. A new label, a stage, a message, the start
#: (0) and the end (100%) are always written; a download repeats its label with every update, and the
#: same label again is no news.
PROGRESS_MIN_INTERVAL_S = 1.0
PROGRESS_MIN_STEP = 0.01
_clock = time.monotonic
_last_progress: dict[uuid.UUID, tuple[float, float, str | None]] = {}  # job -> (when, progress, label)
_last_lock = threading.Lock()


def _throttled(job_id: uuid.UUID, progress: float | None, label: str | None = None) -> bool:
    """True when this progress update can be skipped: an earlier one was written moments ago and it
    brings nothing new but a slightly larger number (and live figures)."""
    now = _clock()
    value = -1.0 if progress is None else max(0.0, min(1.0, float(progress)))
    with _last_lock:
        last = _last_progress.get(job_id)
        if (last is not None and (label is None or label == last[2]) and 0.0 < value < 1.0
                and now - last[0] < PROGRESS_MIN_INTERVAL_S and abs(value - last[1]) < PROGRESS_MIN_STEP):
            return True
        if len(_last_progress) > 2000:
            _last_progress.clear()
        _last_progress[job_id] = (now, value if value >= 0 else (last[1] if last else 0.0),
                                  label if label is not None else (last[2] if last else None))
    return False


def set_progress(job_id: uuid.UUID, *, progress: float | None = None, label: str | None = None,
                 stage: str | None = None, message: str | None = None, data: dict | None = None,
                 detail: dict | None = None) -> None:
    """``detail``: live figures for the step that is running (for a download: bytes done and in
    total, speed, time left), shown on the job card and replaced by each update."""
    if not (stage or message or data) and _throttled(job_id, progress, label):
        return
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is None:
            return
        if progress is not None:
            job.progress = max(0.0, min(1.0, float(progress)))
        if detail is not None:
            job.checkpoint = {**(job.checkpoint or {}), "detail": detail}
        if label:
            job.status_label = label
        if stage:
            job.stage = stage
        if message:
            db.add(JobEvent(job_id=job_id, message=message, stage=stage or job.stage, data=data or {}))
        _progress_event(job)


def add_event(db: Session, job_id: uuid.UUID, message: str, *, level: str = "info", stage: str | None = None,
              data: dict | None = None) -> None:
    db.add(JobEvent(job_id=job_id, message=message, level=level, stage=stage, data=data or {}))


def save_checkpoint(job_id: uuid.UUID, checkpoint: dict[str, Any]) -> None:
    with session_scope() as db:
        job = db.get(Job, job_id)
        if job is not None:
            job.checkpoint = {**(job.checkpoint or {}), **checkpoint}


# ------------------------------------------------------------ transitions
def _for_transition(db: Session, job_id: uuid.UUID, worker_id: str | None) -> Job | None:
    """The job, locked, if ``worker_id`` (None: any caller) may still change its status.

    A worker's lease can lapse while it is still running (the PC slept, the database was
    unreachable): the job is then re-queued and may already run on another worker. The first
    worker's late result must not complete, fail, re-queue or cancel the job it no longer holds.
    """
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None or worker_id is None:
        return job
    if job.locked_by != worker_id or job.status != "running":
        log.warning("Job %s is no longer held by %s (now %s, held by %s); its outcome was dropped",
                    job_id, worker_id, job.status, job.locked_by)
        return None
    return job


def complete(job_id: uuid.UUID, result: dict[str, Any] | None = None, *, label: str = "Completed",
             worker_id: str | None = None) -> None:
    with session_scope() as db:
        job = _for_transition(db, job_id, worker_id)
        if job is None or job.status in TERMINAL:
            return
        job.status = "completed"
        job.status_label = label
        job.result = result or {}
        job.progress = 1.0
        job.finished_at = utcnow()
        job.locked_by = None
        job.lease_expires_at = None
        job.resume_value = None
        db.add(JobEvent(job_id=job_id, message=f"Completed: {label}", stage="completed"))
        _progress_event(job)
        _after_terminal(db, job)


def fail(job_id: uuid.UUID, error: dict[str, Any], *, retryable: bool, label: str = "Failed",
         worker_id: str | None = None) -> str:
    """Record a failure; re-queue with backoff when allowed. Returns new status ("lost": not ours)."""
    with session_scope() as db:
        job = _for_transition(db, job_id, worker_id)
        if job is None:
            return "lost" if worker_id is not None else "missing"
        job.error = error
        job.locked_by = None
        job.lease_expires_at = None
        _clear_interruptions(job)  # the worker was alive to report it
        if retryable and job.attempts < job.max_attempts and not job.cancel_requested:
            delay = min(600, 10 * (3 ** (job.attempts - 1)))
            job.status = "queued"
            job.status_label = "Retrying"
            job.run_after = utcnow() + timedelta(seconds=delay)
            db.add(JobEvent(job_id=job_id, level="warning", stage="retry",
                            message=f"Attempt {job.attempts} failed ({error.get('message', '')[:200]}); retrying in {delay}s"))
            _signal(job.queue)
            return "queued"
        _fail_row(db, job, error, label)
        return "failed"


def _fail_row(db: Session, job: Job, error: dict[str, Any], label: str) -> None:
    job.error = error
    job.status = "failed"
    job.status_label = label
    job.finished_at = utcnow()
    job.locked_by = None
    job.lease_expires_at = None
    db.add(JobEvent(job_id=job.id, level="error", stage="failed", message=error.get("message", "Failed")[:2000],
                    data={k: v for k, v in error.items() if k != "message"}))
    _progress_event(job)
    _after_terminal(db, job)


def _clear_interruptions(job: Job) -> None:
    """The job reached a point where its worker was alive: earlier interruptions are history."""
    if (job.checkpoint or {}).get("interruptions"):
        job.checkpoint = {k: v for k, v in job.checkpoint.items() if k != "interruptions"}


def mark_waiting(job_id: uuid.UUID, *, label: str, info: dict[str, Any] | None = None,
                 worker_id: str | None = None) -> None:
    """Workflow suspended (waiting for children or for human approval)."""
    with session_scope() as db:
        job = _for_transition(db, job_id, worker_id)
        if job is None:
            return
        _clear_interruptions(job)
        job.status = "waiting"
        job.status_label = label
        job.locked_by = None
        job.lease_expires_at = None
        job.resume_value = None
        # A suspension is a successful stop, not a failed attempt: resuming must
        # not eat into the retry budget of later stages.
        job.attempts = max(0, job.attempts - 1)
        job.checkpoint = {**(job.checkpoint or {}), "waiting": info or {}}
        db.add(JobEvent(job_id=job_id, message=f"Waiting: {label}", stage="waiting", data=info or {}))
        group = (info or {}).get("wait_group")
        if job.checkpoint.get("pause_requested") and (info or {}).get("type") != "approval":
            # Pause was pressed while the workflow was busy: it pauses now, with the steps it just started.
            _pause_waiting(db, job)
            _progress_event(job)
            return
        _progress_event(job)
        # Children may already have finished before the parent suspended.
        if group:
            _maybe_resume_parent(db, job, group)


def mark_paused(job_id: uuid.UUID, label: str = "Paused", *, worker_id: str | None = None) -> None:
    with session_scope() as db:
        job = _for_transition(db, job_id, worker_id)
        if job is None:
            return
        _clear_interruptions(job)
        job.status = "paused"
        job.status_label = label
        job.locked_by = None
        job.lease_expires_at = None
        job.attempts = max(0, job.attempts - 1)  # pausing is not a failed attempt
        checkpoint = dict(job.checkpoint or {})
        checkpoint.pop("pause_requested", None)
        job.checkpoint = checkpoint
        db.add(JobEvent(job_id=job_id, message="Paused", stage="paused"))
        _progress_event(job)


def mark_cancelled(job_id: uuid.UUID, reason: str | None = None, *, worker_id: str | None = None) -> None:
    """``reason``: None keeps what the owner was told when they pressed Stop (see :func:`cancel`)."""
    with session_scope() as db:
        job = _for_transition(db, job_id, worker_id)
        if job is None or job.status in TERMINAL:
            return
        _cancel_row(db, job, reason or (job.checkpoint or {}).get("stop_reason") or "Stopped")


def _cancel_row(db: Session, job: Job, reason: str) -> None:
    job.status = "cancelled"
    job.status_label = "Stopped"
    job.finished_at = utcnow()
    job.locked_by = None
    job.lease_expires_at = None
    job.error = {"message": reason}
    db.add(JobEvent(job_id=job.id, level="warning", message=reason, stage="cancelled"))
    _progress_event(job)
    for child in db.execute(select(Job).where(Job.parent_id == job.id, Job.status.in_(ACTIVE))).scalars():
        if child.status == "running":
            child.cancel_requested = True
        else:
            _cancel_row(db, child, f"Parent cancelled: {reason}")


def _after_terminal(db: Session, job: Job) -> None:
    if job.parent_id is None or job.wait_group is None:
        return
    parent = db.execute(select(Job).where(Job.id == job.parent_id).with_for_update()).scalar_one_or_none()
    if parent is not None:
        _maybe_resume_parent(db, parent, job.wait_group)


def _maybe_resume_parent(db: Session, parent: Job, group: str) -> None:
    if parent.status != "waiting":
        return
    waiting_for = (parent.checkpoint or {}).get("waiting", {}).get("wait_group")
    if waiting_for != group:
        return
    children = db.execute(select(Job).where(Job.parent_id == parent.id, Job.wait_group == group)).scalars().all()
    if not children or any(child.status not in TERMINAL for child in children):
        return
    parent.resume_value = {
        "children": {
            child.payload.get("child_key", str(child.id)): {
                "job_id": str(child.id), "status": child.status, "result": child.result, "error": child.error,
            }
            for child in children
        }
    }
    parent.status = "queued"
    parent.status_label = parent.status_label or "Resuming"
    parent.run_after = utcnow()
    db.add(JobEvent(job_id=parent.id, message=f"All '{group}' steps finished; resuming", stage="resume"))
    _signal(parent.queue)


def resume_with(db: Session, job_id: uuid.UUID, value: Any, *, label: str = "Resuming") -> Job:
    """Resume a waiting workflow with an explicit value (e.g., human approval)."""
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one()
    if job.status not in ("waiting", "paused"):
        raise ValueError(f"Job is {job.status}, not waiting")
    job.resume_value = value
    job.status = "queued"
    job.status_label = label
    job.run_after = utcnow()
    db.add(JobEvent(job_id=job.id, message=label, stage="resume"))
    _signal(job.queue)
    return job


# ---------------------------------------------------------- user actions
def _note(job: Job, **values: Any) -> None:
    job.checkpoint = {**(job.checkpoint or {}), **values}


def _active_children(db: Session, job: Job) -> list[Job]:
    return list(db.execute(select(Job).where(Job.parent_id == job.id, Job.status.in_(ACTIVE))
                           .with_for_update()).scalars())


def cancel(db: Session, job_id: uuid.UUID, reason: str = "Stopped", *, keep_partial: bool = False) -> Job:
    """Stop a job and the steps it waits for (Stop on a job card, in chat, Stop all).

    A job that isn't running stops at once. A running one is asked to stop and does within about a
    second (the worker reads stop requests every second; downloads and FFmpeg check them as they go),
    and is then "cancelled", not "failed". Its partial files are removed, unless ``keep_partial``: then
    a download keeps what it has, and Start again (:func:`retry`) continues it."""
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one()
    if job.status in TERMINAL:
        return job
    children = _active_children(db, job)
    for row in (job, *children):
        _note(row, keep_partial=keep_partial, stop_reason=reason)
    if job.status == "running":
        job.cancel_requested = True
        db.add(JobEvent(job_id=job.id, level="warning", message="Stop requested", stage="cancel"))
        for child in children:
            if child.status == "running":
                child.cancel_requested = True
            else:
                _cancel_row(db, child, f"Parent cancelled: {reason}")
    else:
        _cancel_row(db, job, reason)  # its children too (a running one is asked to stop)
    return job


def _pause_children(db: Session, job: Job) -> None:
    for child in _active_children(db, job):
        if child.status == "queued":
            child.status, child.status_label = "paused", "Paused"
        elif child.status == "running":
            _note(child, pause_requested=True)  # at its next check (a download at once)
        elif child.status == "waiting":
            _pause_waiting(db, child)


def _pause_waiting(db: Session, job: Job) -> None:
    """A workflow waiting for its steps pauses now; the steps pause too."""
    job.status, job.status_label = "paused", "Paused"
    checkpoint = dict(job.checkpoint or {})
    checkpoint.pop("pause_requested", None)
    job.checkpoint = {**checkpoint, "paused_while_waiting": True}
    db.add(JobEvent(job_id=job.id, message="Paused", stage="paused"))
    _pause_children(db, job)


def pause(db: Session, job_id: uuid.UUID) -> Job:
    """Pause a job and the steps it waits for. Resume (:func:`unpause`) continues from the checkpoint:
    a download from what it has, transcription from its next part, rendering from the next clip."""
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one()
    if job.status in TERMINAL or job.status == "paused":
        return job
    if job.status == "waiting" and ((job.checkpoint or {}).get("waiting") or {}).get("type") == "approval":
        raise ValueError("This video is waiting for your approval; nothing is running that could be paused.")
    if job.status == "queued":
        job.status, job.status_label = "paused", "Paused"
        db.add(JobEvent(job_id=job.id, message="Paused", stage="paused"))
    elif job.status == "running":
        _note(job, pause_requested=True)  # takes effect at its next check
        db.add(JobEvent(job_id=job.id, message="Pause requested", stage="pause"))
        _pause_children(db, job)
    else:  # waiting for its steps
        _pause_waiting(db, job)
    _progress_event(job)
    return job


def unpause(db: Session, job_id: uuid.UUID) -> Job:
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one()
    checkpoint = dict(job.checkpoint or {})
    checkpoint.pop("pause_requested", None)
    was_waiting = checkpoint.pop("paused_while_waiting", None)
    job.checkpoint = checkpoint
    _unpause_children(db, job)
    if job.status == "paused":
        waiting = checkpoint.get("waiting") or {}
        if was_waiting and waiting.get("wait_group"):
            # Back to waiting for its steps; if they all finished meanwhile, it carries on now.
            job.status, job.status_label = "waiting", waiting.get("label") or "Working"
            _maybe_resume_parent(db, job, waiting["wait_group"])
        else:
            job.status = "queued"
            job.status_label = "Resuming"
            job.run_after = utcnow()
            _signal(job.queue)
    db.add(JobEvent(job_id=job.id, message="Resumed by user", stage="resume"))
    _progress_event(job)
    return job


def _unpause_children(db: Session, job: Job) -> None:
    for child in _active_children(db, job):
        checkpoint = dict(child.checkpoint or {})
        checkpoint.pop("pause_requested", None)
        was_waiting = checkpoint.pop("paused_while_waiting", None)
        child.checkpoint = checkpoint
        _unpause_children(db, child)
        if child.status != "paused":
            continue
        waiting = checkpoint.get("waiting") or {}
        if was_waiting and waiting.get("wait_group"):
            child.status, child.status_label = "waiting", waiting.get("label") or "Working"
            _maybe_resume_parent(db, child, waiting["wait_group"])
        else:
            child.status, child.status_label, child.run_after = "queued", "Resuming", utcnow()
            _signal(child.queue)


def retry(db: Session, job_id: uuid.UUID) -> Job:
    """Retry a failed job, or Start again a stopped one: from its last checkpoint (a download kept with
    "Keep what's downloaded" continues), re-running only the steps that did not finish."""
    job = db.execute(select(Job).where(Job.id == job_id).with_for_update()).scalar_one()
    if job.status not in ("failed", "cancelled"):
        raise ValueError("Only failed or stopped jobs can be started again")
    if (job.checkpoint or {}).get("replaced_by"):
        raise ValueError("This run was replaced by a changed one; start that one again instead.")
    job.status = "queued"
    job.status_label = "Retrying"
    job.cancel_requested = False
    _clear_interruptions(job)
    job.max_attempts = job.attempts + 2  # this manual retry plus one automatic retry
    job.run_after = utcnow()
    job.finished_at = None
    job.error = None
    job.resume_value = None  # the outcome it failed on is stale now; fresh results resume it
    db.add(JobEvent(job_id=job.id, message="Retry requested; resuming from last checkpoint", stage="retry"))
    if job.parent_id is None and job.project_id is not None:
        project = db.get(Project, job.project_id)
        if project is not None and project.status in ("failed", "cancelled"):
            project.status, project.status_label = "running", "Retrying"
    # Failed/cancelled children are re-run too; completed children are kept,
    # so a retried workflow never repeats work that already succeeded.
    for child in db.execute(select(Job).where(Job.parent_id == job.id, Job.status.in_(("failed", "cancelled")))).scalars():
        child.status = "queued"
        child.status_label = "Retrying"
        child.cancel_requested = False
        child.max_attempts = child.attempts + 2
        child.run_after = utcnow()
        child.finished_at = None
        child.error = None
        db.add(JobEvent(job_id=child.id, message="Re-queued by parent retry", stage="retry"))
        _signal(child.queue)
    # A failed child re-run should be able to resume its waiting parent again.
    if job.parent_id:
        parent = db.get(Job, job.parent_id)
        if parent is not None and parent.status == "failed":
            parent.status = "waiting"
            parent.status_label = "Waiting for retried step"
            parent.finished_at = None
    _signal(job.queue)
    return job


def cancel_all_active(db: Session, *, reason: str) -> int:
    count = 0
    for job in db.execute(select(Job).where(Job.status.in_(ACTIVE), Job.parent_id.is_(None))).scalars():
        cancel(db, job.id, reason)
        count += 1
    db.execute(update(Job).where(Job.status.in_(("queued", "waiting", "paused"))).values(
        status="cancelled", status_label="Stopped", finished_at=utcnow(), error={"message": reason}))
    return count


def recover_stale(lease_grace_seconds: int = 0) -> int:
    """Re-queue running jobs whose worker stopped heart-beating.

    A job whose worker stops every time it runs it (a crash or out-of-memory in that step) would
    otherwise be re-queued forever, taking a worker down with it each time. After
    ``job_max_interruptions`` interruptions in a row it fails instead, with a reason, and waits
    for Retry. An interruption is not a failed attempt: the retry budget is kept for real errors.
    """
    from ..config import get_settings

    limit = get_settings().job_max_interruptions
    recovered = 0
    with session_scope() as db:
        cutoff = utcnow() - timedelta(seconds=lease_grace_seconds)
        stale = db.execute(
            select(Job).where(Job.status == "running", Job.lease_expires_at < cutoff).with_for_update(skip_locked=True)
        ).scalars().all()
        for job in stale:
            if job.cancel_requested:
                _cancel_row(db, job, "Cancelled (worker stopped)")
                continue
            interruptions = int((job.checkpoint or {}).get("interruptions") or 0) + 1
            if interruptions >= limit:
                _fail_row(db, job, {
                    "message": f"The worker stopped while running this step {interruptions} times in a row (it may "
                               "have crashed or run out of memory), so it was not started again. Press Retry to try "
                               "once more.",
                    "code": "worker_stopped", "interruptions": interruptions,
                }, "Stopped: the worker kept stopping")
                log.error("Job %s (%s) interrupted %d times in a row; failed instead of re-queued",
                          job.id, job.type, interruptions)
                continue
            job.checkpoint = {**(job.checkpoint or {}), "interruptions": interruptions}
            job.attempts = max(0, job.attempts - 1)  # the next claim counts it again
            job.status = "queued"
            job.status_label = "Resuming after interruption"
            job.locked_by = None
            job.lease_expires_at = None
            job.run_after = utcnow()
            db.add(JobEvent(job_id=job.id, level="warning", stage="recovery",
                            message="Worker stopped responding; job re-queued and will resume from its last checkpoint"))
            _signal(job.queue)
            recovered += 1
    if recovered:
        log.warning("Recovered %d stale job(s)", recovered)
    return recovered


def job_summary(job: Job) -> dict[str, Any]:
    return {
        "id": str(job.id),
        "type": job.type,
        "queue": job.queue,
        "status": job.status,
        "label": job.status_label,
        "stage": job.stage,
        "progress": round(job.progress, 3),
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "error": public_error(job.error),  # the message and code: never the traceback or a folder
        "project_id": str(job.project_id) if job.project_id else None,
        "parent_id": str(job.parent_id) if job.parent_id else None,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "waiting": (job.checkpoint or {}).get("waiting"),
        "detail": (job.checkpoint or {}).get("detail") if job.status == "running" else None,
        "pause_requested": bool((job.checkpoint or {}).get("pause_requested")) and job.status in ("running", "waiting"),
        # "Change…" started a new run for the same video: cards follow it.
        "replaced_by": (job.checkpoint or {}).get("replaced_by"),
        # (0.8) A failed job's "What to do": plain steps and where to fix it.
        "fix": _fix_for(job) if job.status == "failed" else None,
    }


def _fix_for(job: Job) -> dict[str, Any] | None:
    from ..services.daily_report import fix_for_job  # imported here: the report imports this module

    try:
        return fix_for_job(job)
    except Exception:  # advice is extra: never fail a job listing over it
        log.exception("No fix for job %s", job.id)
        return None
