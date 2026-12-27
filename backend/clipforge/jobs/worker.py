"""Durable worker process.

Run one or more workers per queue. ``default`` workers hold the master key
(publishing, OAuth, paid APIs, orchestration); ``media`` workers process
untrusted media and are deployed without the master key or network access to
anything but the database, Redis and object storage.

A worker runs its ordinary jobs one at a time, in queue order. Jobs that mostly wait
(handlers registered with ``parallel=True``: a post waiting for its minute, a live stream
being recorded, a model download) run beside them, up to ``worker_parallel_jobs`` at once,
so an hours-long live stream never holds back a post that is due.
"""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
import traceback
import uuid
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.exc import InterfaceError, OperationalError

from ..config import get_settings
from ..db.base import session_scope, utcnow
from ..db.models import Job, Schedule, WorkerHeartbeat
from ..security.crypto import get_box
from ..services import control, redis_client
from . import queue
from .registry import (
    HANDLERS,
    Cancelled,
    JobContext,
    LeaseLost,
    PauseRequested,
    PermanentError,
    RetryableError,
    Suspend,
)

log = logging.getLogger("clipforge.worker")

DEFAULT_SCHEDULES = [
    ("analytics-collect", "analytics.collect_due", 15 * 60),
    ("learning-run", "learning.run", 6 * 3600),
    ("maintenance-cleanup", "maintenance.cleanup", 6 * 3600),
    ("oauth-refresh", "maintenance.refresh_tokens", 3600),
    ("publish-scheduled", "maintenance.publish_scheduled", 5 * 60),
    ("folders-scan", "folders.scan", 60),
    ("backup-daily", "maintenance.backup", 24 * 3600),
    # Checks every 30 minutes whether Full automation is on and its own interval has passed.
    ("automation-run", "automation.run", 30 * 60),
    ("own-channel", "automation.own_channel", 30 * 60),  # 0.9.0
    ("doctor-scan", "doctor.scan", 24 * 3600),  # 0.8.8
]

TRANSIENT_EXCEPTIONS: tuple[type[BaseException], ...] = (
    ConnectionError, TimeoutError, httpx.TransportError, OperationalError, InterfaceError, RetryableError,
)


def _is_transient(exc: BaseException) -> bool:
    from ..providers.base import ProviderError

    if isinstance(exc, ProviderError):
        return exc.retryable
    return isinstance(exc, TRANSIENT_EXCEPTIONS)


def seed_schedules() -> None:
    """Idempotent and race-free: several workers may start at the same moment."""
    from sqlalchemy.dialects.postgresql import insert

    with session_scope() as db:
        for name, job_type, interval in DEFAULT_SCHEDULES:
            db.execute(insert(Schedule).values(name=name, job_type=job_type, interval_seconds=interval, payload={},
                                               enabled=True, next_run_at=utcnow() + timedelta(seconds=60))
                       .on_conflict_do_nothing(index_elements=["name"]))


def _worth_running(db, job_type: str) -> bool:
    """Skip routine checks that have nothing to look at (no watched folders → no folder scans)."""
    if job_type == "folders.scan":
        from ..db.models import WatchFolder

        return db.execute(select(WatchFolder.id).where(WatchFolder.enabled.is_(True)).limit(1)).first() is not None
    if job_type == "doctor.scan":
        from ..doctor import service as doctor
        from ..services import app_settings

        return app_settings.get_section(db, "doctor").look_daily and bool(doctor.channels(db))
    if job_type == "automation.run":
        from ..automation import due

        return due(db)
    if job_type == "automation.own_channel":
        from ..automation import new_uploads_due

        return new_uploads_due(db)
    return True


def run_due_schedules() -> int:
    created = 0
    with session_scope() as db:
        due = db.execute(
            select(Schedule).where(Schedule.enabled.is_(True), Schedule.next_run_at <= utcnow())
            .with_for_update(skip_locked=True)
        ).scalars().all()
        for schedule in due:
            if not _worth_running(db, schedule.job_type):
                schedule.next_run_at = utcnow() + timedelta(seconds=schedule.interval_seconds)
                continue
            if schedule.job_type in HANDLERS:
                queue.enqueue(db, schedule.job_type, schedule.payload, queue=HANDLERS[schedule.job_type].queue,
                              dedupe_key=f"schedule:{schedule.name}", priority=200, max_attempts=2)
                created += 1
            schedule.last_run_at = utcnow()
            schedule.next_run_at = utcnow() + timedelta(seconds=schedule.interval_seconds)
    return created


class Worker:
    def __init__(self, queues: list[str], *, worker_id: str | None = None):
        settings = get_settings()
        self.queues = queues
        self.worker_id = worker_id or f"{socket.gethostname()}:{os.getpid()}:{uuid.uuid4().hex[:6]}"
        self.lease = settings.job_lease_seconds
        self.has_secrets = get_box().available
        self._stop = threading.Event()  # take no more jobs
        self._done = threading.Event()  # every job has ended: heartbeats stop
        self._running: dict[uuid.UUID, JobContext] = {}
        self._running_lock = threading.Lock()
        self._last_maintenance = 0.0
        self._wake = f"cf:worker:{self.worker_id}"  # a job of this worker ended: look for the next one

    # ------------------------------------------------------------ lifecycle
    def stop(self) -> None:
        self._stop.set()

    @staticmethod
    def _capabilities() -> dict:
        try:
            from ..media.transcription import engines_status

            return {"transcription": [e["engine"] for e in engines_status() if e["available"]]}
        except Exception:  # noqa: BLE001 - pragma: no cover - diagnostics only, never blocks the worker
            return {}

    def _register(self) -> None:
        capabilities = self._capabilities()
        with session_scope() as db:
            row = db.get(WorkerHeartbeat, self.worker_id)
            if row is None:
                db.add(WorkerHeartbeat(worker_id=self.worker_id, queues=",".join(self.queues),
                                       hostname=socket.gethostname(), pid=os.getpid(),
                                       has_secrets=self.has_secrets, capabilities=capabilities))

    def _heartbeat_loop(self) -> None:
        beats = 0
        while not self._done.wait(10):
            beats += 1
            try:
                # Models can be installed while the worker runs: refresh what it reports every ~5 min.
                capabilities = self._capabilities() if beats % 30 == 0 else None
                with session_scope() as db:
                    row = db.get(WorkerHeartbeat, self.worker_id)
                    if row is not None:
                        row.seen_at = utcnow()
                        if capabilities is not None:
                            row.capabilities = capabilities
            except Exception as exc:  # noqa: BLE001 - keep beating through transient DB issues
                log.warning("Heartbeat error: %s", exc)
            with self._running_lock:
                running = list(self._running.values())
            for ctx in running:
                try:
                    ctx.flags.update(queue.heartbeat(ctx.job_id, self.worker_id, self.lease))
                except Exception as exc:  # noqa: BLE001 - the next beat tries again
                    log.warning("Heartbeat error for job %s: %s", ctx.job_id, exc)

    def _maintenance(self) -> None:
        now = time.monotonic()
        if now - self._last_maintenance < 20:
            return
        self._last_maintenance = now
        try:
            queue.recover_stale()
            if "default" in self.queues:
                run_due_schedules()
        except Exception as exc:  # noqa: BLE001 - degrade gracefully; logged
            log.warning("Maintenance error: %s", exc)

    def parallel_types(self) -> list[str]:
        """The job types this worker runs beside its other jobs (handlers with ``parallel=True``)."""
        return sorted(t for t, spec in HANDLERS.items() if spec.parallel and spec.queue in self.queues)

    def run(self, *, max_jobs: int | None = None, idle_exit_s: float | None = None) -> int:
        """Process jobs until stopped (or, for tests, until ``max_jobs`` ran or nothing came for
        ``idle_exit_s``). Returns the number of jobs handled.

        Two lanes: ordinary jobs one at a time (the main lane), and ``parallel`` jobs beside them in
        up to ``worker_parallel_jobs`` side lanes. While both have room the next job in queue order
        is taken, whatever its kind; while one is full, the next job the other can take.
        """
        self._when_database_answers(self._register)
        if "default" in self.queues:
            self._when_database_answers(seed_schedules)
        beat = threading.Thread(target=self._heartbeat_loop, name="heartbeat", daemon=True)
        beat.start()
        if "default" in self.queues and idle_exit_s is None and max_jobs is None:  # 0.8.4: WhatsApp and Telegram
            from ..messenger import service as messenger

            threading.Thread(target=messenger.run, args=(self._stop,), name="messenger", daemon=True).start()
        parallel = self.parallel_types()
        slots = get_settings().worker_parallel_jobs if parallel else 0
        # 0.7.60: on a strong PC several Shorts render at once (each FFmpeg filter graph runs largely
        # on one thread, so one render leaves cores idle); sized by media/machine.py, and a second
        # render starts only while enough memory is free.
        from ..media import machine

        render_lanes = machine.profile().render_lanes if "media.render" in HANDLERS and "media" in self.queues else 1
        main: threading.Thread | None = None
        renders: list[threading.Thread] = []
        side: list[threading.Thread] = []
        handled = 0
        idle_since = time.monotonic()
        channels = [f"cf:queue:{q}" for q in self.queues] + [self._wake]
        log.info("Worker %s serving queues %s (secrets=%s, %d side lanes for %s)", self.worker_id, self.queues,
                 self.has_secrets, slots, ", ".join(parallel) or "-")
        try:
            while not self._stop.is_set():
                self._maintenance()
                side = [lane for lane in side if lane.is_alive()]
                renders = [lane for lane in renders if lane.is_alive()]
                main_free = (main is None or not main.is_alive()) and not renders
                # another render beside running renders (never beside other heavy work)
                render_free = (not main_free and (main is None or not main.is_alive()) and len(renders) < render_lanes
                               and machine.free_memory_gb() is not None
                               and machine.free_memory_gb() >= machine.MEMORY_FOR_RENDER_GB * 2)
                side_free = len(side) < slots
                job = None
                if (max_jobs is None or handled < max_jobs) and (main_free or render_free or side_free):
                    if main_free:
                        types = None
                    else:
                        types = (["media.render"] if render_free else []) + (parallel if side_free else [])
                    try:
                        with session_scope() as db:
                            paused = control.is_paused(db)
                        job = queue.claim(self.worker_id, self.queues, self.lease, paused=paused, types=types,
                                          exclude_types=None if side_free else parallel) if types is None or types else None
                    except (OperationalError, InterfaceError) as exc:
                        # 0.8.0: the database is restarting: wait for it. Before, this ended the worker (and
                        # with it the video it was working on).
                        log.warning("The database does not answer (%s); trying again", exc.__class__.__name__)
                        self._stop.wait(3)
                        idle_since = time.monotonic()
                        continue
                if job is not None:
                    handled += 1
                    lane = threading.Thread(target=self._run_lane, args=(job,), name=f"job:{job.type}", daemon=True)
                    if job.type in parallel:
                        side.append(lane)
                    elif job.type == "media.render" and render_lanes > 1:
                        renders.append(lane)
                    else:
                        main = lane
                    lane.start()
                    continue
                if main_free and not side:  # nothing running
                    if max_jobs is not None and handled >= max_jobs:
                        break
                    if idle_exit_s is not None and time.monotonic() - idle_since > idle_exit_s:
                        break
                else:
                    idle_since = time.monotonic()
                redis_client.wait_signal(channels, 2 if idle_exit_s else 5)
        finally:
            self._stop.set()
            for lane in (main, *renders, *side):
                if lane is not None:
                    lane.join()  # as before: a worker told to stop finishes the jobs it runs
            self._done.set()
            try:
                with session_scope() as db:
                    row = db.get(WorkerHeartbeat, self.worker_id)
                    if row is not None:
                        db.delete(row)
            except (OperationalError, InterfaceError):
                log.warning("The database is gone: this worker's heartbeat row is left to expire")
        return handled

    def _when_database_answers(self, action, *, wait_s: float = 300.0) -> None:
        """0.8.0: do ``action``, waiting for a database that is still starting."""
        deadline, pause = time.monotonic() + wait_s, 1.0
        while True:
            try:
                return action()
            except (OperationalError, InterfaceError):
                if time.monotonic() > deadline or self._stop.is_set():
                    raise
                log.warning("Waiting for the database")
                self._stop.wait(pause)
                pause = min(10.0, pause * 2)

    def _run_lane(self, job: Job) -> None:
        try:
            self._execute(job)
        except Exception:  # one job must not stop the others: its lease lapses and it is re-queued
            log.exception("Job %s (%s): its outcome could not be recorded", job.id, job.type)
        finally:
            redis_client.wake(self._wake)

    # ------------------------------------------------------------ execution
    def _execute(self, job: Job) -> None:
        spec = HANDLERS.get(job.type)
        if spec is None:
            queue.fail(job.id, {"message": f"No handler registered for job type {job.type}"}, retryable=False,
                       worker_id=self.worker_id)
            return
        if spec.needs_secrets and not self.has_secrets:
            # Mis-routed: give it back for a worker that holds the master key.
            queue.fail(job.id, {"message": "Worker without secrets cannot run this job"}, retryable=True,
                       worker_id=self.worker_id)
            return
        ctx = JobContext(
            job_id=job.id, type=job.type, payload=dict(job.payload or {}), attempt=job.attempts,
            checkpoint=dict(job.checkpoint or {}), resume_value=job.resume_value, project_id=job.project_id,
            user_id=job.user_id, worker_id=self.worker_id,
        )
        with self._running_lock:
            self._running[job.id] = ctx
        started = time.monotonic()
        try:
            result = spec.fn(ctx) or {}
            label = result.pop("_label", "Completed") if isinstance(result, dict) else "Completed"
            queue.complete(job.id, result, label=label, worker_id=self.worker_id)
        except Suspend as suspend:
            queue.mark_waiting(job.id, label=suspend.label, info=suspend.info, worker_id=self.worker_id)
        except PauseRequested:
            queue.mark_paused(job.id, worker_id=self.worker_id)
        except LeaseLost:
            log.warning("Job %s (%s): this worker's lease lapsed and the job was handed on; stopped working on it",
                        job.id, job.type)
        except Cancelled:
            queue.mark_cancelled(job.id, "Cancelled by user", worker_id=self.worker_id)
        except Exception as exc:  # noqa: BLE001 - recorded as the job's failure (or its pause/cancel)
            if not self._stopped_by_user(job, ctx, exc):
                self._failed(job, exc)
        finally:
            with self._running_lock:
                self._running.pop(job.id, None)
            if job.type.startswith("media."):
                _give_memory_back()
            log.info("Job %s (%s) finished in %.1fs", job.id, job.type, time.monotonic() - started)

    def _stopped_by_user(self, job: Job, ctx: JobContext, exc: Exception) -> bool:
        """A long step (download, encode) stopped because the owner paused or cancelled: its own error
        ("download cancelled", ffmpeg killed) is not a failure."""
        if ctx.flags.get("lost"):
            return True
        if ctx.flags.get("cancel"):
            queue.mark_cancelled(job.id, "Cancelled by user", worker_id=self.worker_id)
            return True
        if ctx.flags.get("pause"):
            log.info("Job %s (%s) paused mid-step (%s)", job.id, job.type, exc.__class__.__name__)
            queue.mark_paused(job.id, worker_id=self.worker_id)
            return True
        return False

    def _failed(self, job: Job, exc: Exception) -> None:
        if isinstance(exc, PermanentError):
            queue.fail(job.id, {"message": exc.user_message, "code": exc.code, **exc.details}, retryable=False,
                       label=exc.label, worker_id=self.worker_id)
            return
        transient = _is_transient(exc)
        log.error("Job %s (%s) failed%s", job.id, job.type, " (transient)" if transient else "", exc_info=exc)
        # A RetryableError's text is written for the owner ("No speech model is installed ... press Retry"):
        # show it as it is. Anything else is unexpected, so its kind stays in front for the error report.
        text = str(exc)[:800]
        trace = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__, limit=6))
        queue.fail(
            job.id,
            {"message": text if isinstance(exc, RetryableError) and text else f"{exc.__class__.__name__}: {text}",
             "code": "exception",
             "trace": trace[-3000:]},
            retryable=transient,
            worker_id=self.worker_id,
        )


def _give_memory_back() -> None:
    """0.9.0: Linux keeps what a job has freed for the next one: a worker held 3 GB after a morning of videos."""
    import ctypes
    import gc
    import sys

    gc.collect()
    if sys.platform.startswith("linux"):
        try:
            ctypes.CDLL("libc.so.6").malloc_trim(0)
        except (OSError, AttributeError):
            pass  # another C library


def run_worker(queues: list[str]) -> None:
    import signal

    from .. import handlers  # noqa: F401  (registers job handlers)

    worker = Worker(queues)
    signal.signal(signal.SIGTERM, lambda *_: worker.stop())
    signal.signal(signal.SIGINT, lambda *_: worker.stop())
    worker.run()
