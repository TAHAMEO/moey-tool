"""Job inspection and control: stop (cancel), start again (retry), pause, resume, change, approve; the
Details view and Open folder of a job card; Stop all in the Running work tray."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db.base import get_db, session_scope, utcnow
from ...db.models import Job, JobEvent, MediaAsset, OutputPackage, Project
from ...jobs import eta, queue
from ...publishing import schedule
from ...security.audit import audit
from ...security.redact import scrub
from ..deps import Principal, client_ip, editor, viewer

router = APIRouter(prefix="/jobs", tags=["jobs"])


class Approval(BaseModel):
    approved: list[uuid.UUID] = Field(default_factory=list)
    rejected: list[uuid.UUID] = Field(default_factory=list)
    #: Publish at this time instead of now (ISO 8601 with a time zone).
    scheduled_at: datetime | None = None
    #: Several clips: one every N minutes from ``scheduled_at`` (same clip on both platforms: same time).
    every_minutes: int | None = Field(None, ge=1, le=43200)
    #: Publish immediately even though a time was asked for in chat.
    publish_now: bool = False


class StopBody(BaseModel):
    #: Keep what a download already has, so Start again continues it instead of starting over.
    keep_partial: bool = False


class ChangeBody(BaseModel):
    """Change… on a video's card: only the fields sent are changed."""

    count: int | None = Field(None, ge=1, le=30)
    min_seconds: float | None = Field(None, ge=5, le=900)
    max_seconds: float | None = Field(None, ge=5, le=900)
    burn_captions: bool | None = None
    broll: bool | None = None
    language: str | None = Field(None, max_length=12)
    #: Transcribe again with the current speech model (a new transcript even when a saved one would do).
    retranscribe: bool | None = None


def _get(db: Session, job_id: uuid.UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        raise HTTPException(404, {"code": "not_found", "message": "Job not found."})
    return job


#: Background housekeeping, not work the owner started: never listed as "working on now".
ROUTINE_PREFIXES = ("maintenance.", "analytics.", "learning.", "folders.", "memory.")


def _working_now():
    """The work the owner started that is still going (what the Running work tray lists and Stop all
    stops): no housekeeping, and no post waiting in the queue for a later time (those are listed under
    Dashboard → Upcoming posts, and Stop all leaves them alone)."""
    from sqlalchemy import not_

    return and_(Job.status.in_(queue.ACTIVE), not_(or_(*[Job.type.startswith(p) for p in ROUTINE_PREFIXES])),
                not_(and_(Job.status == "queued", Job.run_after > utcnow() + timedelta(seconds=60))))


@router.get("")
def list_jobs(active: bool = False, project_id: uuid.UUID | None = None, limit: int = 50, db: Session = Depends(get_db, scope="function"),
              _: Principal = Depends(viewer)) -> list[dict]:
    query = select(Job).order_by(Job.created_at.desc()).limit(min(limit, 200))
    if active:
        query = query.where(_working_now())
    if project_id:
        query = query.where(Job.project_id == project_id)
    else:
        query = query.where(Job.parent_id.is_(None))
    return [_live(db, j) for j in db.execute(query).scalars()]


def in_line(db: Session, job: Job) -> int | None:
    """A video's place in line ("In line: #2") while its next step waits for the media worker, which
    does one thing at a time: 1 + the number of other videos whose work is ahead of it. None while its
    work runs, or when nothing is ahead of it."""
    item = None
    if job.status == "queued" and job.queue == "media":
        item = job
    elif job.status == "waiting" and ((job.checkpoint or {}).get("waiting") or {}).get("type") == "children":
        kids = db.execute(select(Job).where(Job.parent_id == job.id, Job.status.in_(("queued", "running")))
                          .order_by(Job.priority, Job.created_at)).scalars().all()
        if not kids or any(k.status == "running" for k in kids) or kids[0].queue != "media":
            return None
        item = kids[0]
    if item is None:
        return None
    ahead = db.execute(select(func.coalesce(Job.parent_id, Job.id)).where(
        Job.queue == "media", Job.id != item.id,
        or_(Job.status == "running",
            and_(Job.status == "queued", Job.run_after <= utcnow(),
                 or_(Job.priority < item.priority,
                     and_(Job.priority == item.priority, Job.created_at < item.created_at)))))).scalars().all()
    others = {root for root in ahead if root != job.id}
    return len(others) + 1 if others else None


def _title(db: Session, job: Job) -> str | None:
    if job.project_id is None:
        return None
    project = db.get(Project, job.project_id)
    return project.title if project is not None else None


def current_step(db: Session, job: Job) -> dict | None:
    """What a waiting workflow is doing right now: the steps it waits for (downloading, preparing,
    transcribing, rendering N clips…) with their combined progress and, while a video downloads,
    its bytes, speed and time left."""
    waiting = (job.checkpoint or {}).get("waiting") or {}
    if job.status != "waiting" or waiting.get("type") != "children":
        return None
    children = db.execute(select(Job).where(Job.parent_id == job.id, Job.wait_group == waiting.get("wait_group"))
                          .order_by(Job.created_at)).scalars().all()
    if not children:
        return None
    done = [c for c in children if c.status in queue.TERMINAL]
    running = [c for c in children if c.status == "running"]
    progress = sum(1.0 if c.status in queue.TERMINAL else c.progress for c in children) / len(children)
    lead = running[0] if running else next((c for c in children if c.status not in queue.TERMINAL), children[-1])
    return {"label": lead.status_label if running else (waiting.get("label") or lead.status_label),
            "progress": round(progress, 3), "done": len(done), "total": len(children),
            "status": "running" if running else lead.status,
            "detail": (lead.checkpoint or {}).get("detail") if lead.status == "running" else None}


# ------------------------------------------------------------------ live updates (one stream per tab)
#: How often the stream looks for changed jobs, when it says "still here" to proxies, and how long one
#: connection lasts before the browser opens a fresh one by itself (EventSource reconnects).
STREAM_TICK_S = 1.0
STREAM_HEARTBEAT_S = 15.0
STREAM_MAX_S = 600.0
#: Changes are read with this much overlap (a change can be committed a moment after its timestamp);
#: what was already sent is not sent twice.
STREAM_OVERLAP = timedelta(seconds=10)


def _live(db: Session, job: Job) -> dict:
    return {**queue.job_summary(job), "step": current_step(db, job), "eta": eta.estimate(db, job),
            "title": _title(db, job), "in_line": in_line(db, job)}


def _top(db: Session, job: Job) -> Job:
    """The job a card shows: a child's progress moves its workflow's step, so the workflow is sent."""
    for _ in range(3):
        if job.parent_id is None:
            break
        parent = db.get(Job, job.parent_id)
        if parent is None:
            break
        job = parent
    return job


def stream_changes(since: datetime, sent: dict[str, datetime], *, snapshot: bool = False) -> tuple[list[dict], datetime]:
    """Top-level jobs changed since ``since`` (and on ``snapshot``, every unfinished one), each once."""
    with session_scope() as db:
        rows = db.execute(select(Job).where(Job.updated_at > since - STREAM_OVERLAP)
                          .order_by(Job.updated_at).limit(500)).scalars().all()
        newest = max([since, *(r.updated_at for r in rows)])
        fresh = [r for r in rows if sent.get(str(r.id)) != r.updated_at]
        for r in fresh:
            sent[str(r.id)] = r.updated_at
        for key in [k for k, at in sent.items() if at < newest - 2 * STREAM_OVERLAP]:
            del sent[key]  # long settled: can no longer be read again
        tops: dict[uuid.UUID, Job] = {}
        if snapshot:
            for job in db.execute(select(Job).where(Job.parent_id.is_(None), Job.status.in_(queue.ACTIVE))
                                  .order_by(Job.created_at.desc()).limit(50)).scalars():
                tops[job.id] = job
        for row in fresh:
            top = _top(db, row)
            tops[top.id] = top
        if any(r.queue == "media" and r.status not in ("queued", "running") for r in fresh):
            # The media line moved (a step finished, stopped or paused): the videos waiting in it move up,
            # so their "In line: #N" is sent again although their own rows did not change.
            for job in db.execute(select(Job).where(Job.parent_id.is_(None), Job.status.in_(("queued", "waiting")))
                                  .order_by(Job.created_at.desc()).limit(50)).scalars():
                tops.setdefault(job.id, job)
        return [_live(db, j) for j in tops.values()], newest


@router.get("/stream")
async def stream(request: Request, _: Principal = Depends(viewer)) -> StreamingResponse:
    """Server-Sent Events: each second, the jobs that changed — summary, current step and time bar —
    as ``event: jobs``. The first message holds every unfinished job, so a card that reconnects is
    current at once. One connection serves every job card and the dashboard of a tab, instead of each
    card asking every two seconds; the page falls back to asking when a proxy blocks the stream."""

    async def events():
        sent: dict[str, datetime] = {}
        since = utcnow()
        started = quiet = time.monotonic()
        yield "retry: 3000\n\n"
        first = True
        while time.monotonic() - started < STREAM_MAX_S:
            if await request.is_disconnected():
                return
            changed, since = await run_in_threadpool(stream_changes, since, sent, snapshot=first)
            if changed or first:
                yield f"event: jobs\ndata: {json.dumps(changed, default=str)}\n\n"
                quiet = time.monotonic()
                first = False
            elif time.monotonic() - quiet >= STREAM_HEARTBEAT_S:
                yield ": still here\n\n"
                quiet = time.monotonic()
            await asyncio.sleep(STREAM_TICK_S)

    return StreamingResponse(events(), media_type="text/event-stream", headers={
        # no-transform: a compressing proxy (Next.js included) would otherwise hold the events back.
        "Cache-Control": "no-cache, no-transform", "X-Accel-Buffering": "no"})


@router.get("/{job_id}")
def get_job(job_id: uuid.UUID, after: datetime | None = None, events: bool = True,
            db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """A job with its log. ``after``: only the log lines written after this time (a page that already
    has the earlier ones asks for what is new); ``events=false``: no log at all (a job card)."""
    job = _get(db, job_id)
    lines: list[JobEvent] = []
    if events:
        query = select(JobEvent).where(JobEvent.job_id == job_id)
        if after is not None:
            query = query.where(JobEvent.created_at > after)
        lines = list(db.execute(query.order_by(JobEvent.created_at).limit(300)).scalars())
    children = db.execute(select(Job).where(Job.parent_id == job_id).order_by(Job.created_at)).scalars()
    return {
        **_live(db, job),  # with the step and the time bar (jobs/eta.py)
        "result": job.result,
        "events": [{"id": str(e.id), "at": e.created_at, "level": e.level, "stage": e.stage, "message": scrub(e.message)}
                   for e in lines],
        "children": [queue.job_summary(c) for c in children],
    }


@router.post("/{job_id}/approve")
def approve(job_id: uuid.UUID, body: Approval, request: Request, db: Session = Depends(get_db, scope="function"),
            principal: Principal = Depends(editor)) -> dict:
    job = _get(db, job_id)
    waiting = (job.checkpoint or {}).get("waiting", {})
    if job.status != "waiting" or waiting.get("type") != "approval":
        raise HTTPException(409, {"code": "state", "message": "This job is not waiting for approval."})
    allowed = {p["package_id"] for p in waiting.get("packages", [])}
    approved = [str(p) for p in body.approved if str(p) in allowed]
    times: dict[str, str] = {}
    if body.scheduled_at is not None and approved:
        entries = [(db.get(OutputPackage, uuid.UUID(p["package_id"])), int(p.get("rank") or 0))
                   for p in waiting.get("packages", []) if p["package_id"] in approved]
        try:
            times = {k: v.isoformat() for k, v in schedule.apply_plan(
                db, [(pkg, rank) for pkg, rank in entries if pkg is not None], body.scheduled_at, body.every_minutes).items()}
        except schedule.ScheduleError as exc:
            raise HTTPException(409 if exc.code == "daily_limit" else 400, {"code": exc.code, "message": str(exc)}) from exc
    label = ("Scheduling approved clips" if times else "Publishing approved clips") if approved else "Finishing without publishing"
    queue.resume_with(db, job_id, {"approved": approved, "rejected": [str(p) for p in body.rejected], "by": str(principal.id),
                                   "scheduled": times, "publish_now": body.publish_now and not times}, label=label)
    audit(db, "publish.approve", user_id=principal.id, target_type="job", target_id=job_id,
          details={"approved": approved, "scheduled": times}, ip=client_ip(request))
    return {"ok": True, "approved": approved, "scheduled": times}


def _awaits_approval(job: Job) -> bool:
    return job.status == "waiting" and ((job.checkpoint or {}).get("waiting") or {}).get("type") == "approval"


@router.post("/stop-all")
def stop_all(request: Request, db: Session = Depends(get_db, scope="function"),
             principal: Principal = Depends(editor)) -> dict:
    """Stop all in the Running work tray: everything listed there (not scheduled posts waiting for
    their time, not housekeeping, not a video waiting for your approval: nothing of it runs, and its
    clips stay ready to approve). Partial downloads are removed."""
    ids = [j.id for j in db.execute(select(Job).where(_working_now(), Job.parent_id.is_(None))).scalars()
           if not _awaits_approval(j)]
    for job_id in ids:
        queue.cancel(db, job_id, "Stopped (Stop all)")
    audit(db, "job.stop_all", user_id=principal.id, target_type="job", details={"stopped": len(ids)},
          ip=client_ip(request))
    return {"stopped": len(ids), "ids": [str(i) for i in ids]}


#: What each step is called in the Details view.
STEP_LABELS = {"source.download": "Download", "source.acquire": "Fetch the video", "media.prepare": "Prepare",
               "media.transcribe": "Speech to text", "media.analyze": "Look and listen", "media.render": "Render",
               "workflow.publish": "Post", "live.ingest": "Record the live stream"}
#: What each stored file is called in the Details view.
FILE_LABELS = {"source": "Original video", "upload": "Original video", "mezzanine": "Edit copy",
               "proxy": "Preview copy", "asr_audio": "Speech audio", "audio": "Speech audio", "clip": "Shorts",
               "subtitle": "Subtitles", "thumbnail": "Covers", "frame": "Frames", "live_segment": "Live recording"}


def _seconds(job: Job, now: datetime) -> float | None:
    if job.started_at is None:
        return None
    end = job.finished_at or (now if job.status == "running" else job.updated_at or now)
    return round(max(0.0, (end - job.started_at).total_seconds()), 1)


def _folder(db: Session, job: Job) -> Path | None:
    """The folder with this video's Shorts (else its project or source files), on this PC."""
    from ...storage import LocalStorage, StorageError, get_storage

    storage = get_storage()
    if not isinstance(storage, LocalStorage) or job.project_id is None:
        return None
    project = db.get(Project, job.project_id)
    keys = [f"projects/{job.project_id}/clips", f"projects/{job.project_id}"]
    if project is not None and project.source_id is not None:
        keys.append(f"sources/{project.source_id}")
    for key in keys:
        try:
            path = storage.local_path(key)
        except StorageError:
            continue
        if path.is_dir():
            return path
    return None


@router.get("/{job_id}/details")
def job_details(job_id: uuid.UUID, db: Session = Depends(get_db, scope="function"),
                _: Principal = Depends(viewer)) -> dict:
    """The Details view of a job card: each step's time, the log, the files made and their sizes, and
    whether Open folder works here (the Windows app, files on this PC)."""
    job = _get(db, job_id)
    now = utcnow()
    kids = list(db.execute(select(Job).where(Job.parent_id == job.id).order_by(Job.created_at)).scalars())
    renders = [k for k in kids if k.type == "media.render"]
    steps = []
    for kid in kids:
        label = STEP_LABELS.get(kid.type, kid.status_label or kid.type)
        if kid.type == "media.render" and len(renders) > 1:
            label = f"Render clip {renders.index(kid) + 1}"
        steps.append({"key": str(kid.id), "label": label, "status": kid.status, "seconds": _seconds(kid, now),
                      "started_at": kid.started_at, "finished_at": kid.finished_at, "attempts": kid.attempts})
    names = {kid.id: label["label"] for kid, label in zip(kids, steps, strict=True)}
    lines = db.execute(select(JobEvent).where(JobEvent.job_id.in_([job.id, *names]))
                       .order_by(JobEvent.created_at.desc()).limit(200)).scalars().all()
    events = [{"id": str(e.id), "at": e.created_at, "level": e.level, "stage": e.stage, "message": scrub(e.message),
               "step": names.get(e.job_id)} for e in reversed(lines)]
    files: dict[str, dict] = {}
    if job.project_id is not None:
        project = db.get(Project, job.project_id)
        owners = [MediaAsset.project_id == job.project_id]
        if project is not None and project.source_id is not None:
            owners.append(MediaAsset.source_id == project.source_id)
        for kind, count, size in db.execute(select(MediaAsset.kind, func.count(), func.coalesce(func.sum(MediaAsset.size_bytes), 0))
                                            .where(or_(*owners)).group_by(MediaAsset.kind)).all():
            label = FILE_LABELS.get(kind, kind.replace("_", " ").capitalize())
            entry = files.setdefault(label, {"kind": kind, "label": label, "count": 0, "bytes": 0})
            entry["count"] += int(count)
            entry["bytes"] += int(size or 0)
    return {"id": str(job.id), "status": job.status, "seconds": _seconds(job, now), "steps": steps,
            "events": events, "files": sorted(files.values(), key=lambda f: -f["bytes"]),
            "total_bytes": sum(f["bytes"] for f in files.values()),
            "can_open_folder": bool(get_settings().local_mode and _folder(db, job) is not None)}


def _open_in_file_manager(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(str(folder))  # a folder the server worked out itself, opened in Explorer
    elif sys.platform == "darwin":
        subprocess.run(["open", str(folder)], check=False, timeout=15)
    else:
        subprocess.run(["xdg-open", str(folder)], check=False, timeout=15)


@router.post("/{job_id}/open-folder")
def open_folder(job_id: uuid.UUID, db: Session = Depends(get_db, scope="function"),
                _: Principal = Depends(editor)) -> dict:
    """Open folder (Windows app only): shows this video's files in Explorer on this PC."""
    if not get_settings().local_mode:
        raise HTTPException(409, {"code": "not_local", "message": "Open folder works in the Windows app, where the "
                                                                    "files are on this PC."})
    folder = _folder(db, _get(db, job_id))
    if folder is None:
        raise HTTPException(404, {"code": "no_folder", "message": "This video has no files yet."})
    try:
        _open_in_file_manager(folder)
    except (OSError, subprocess.SubprocessError) as exc:
        raise HTTPException(500, {"code": "open_failed", "message": "The folder could not be opened."}) from exc
    return {"ok": True}


@router.post("/{job_id}/change")
def change(job_id: uuid.UUID, body: ChangeBody, request: Request, db: Session = Depends(get_db, scope="function"),
           principal: Principal = Depends(editor)) -> dict:
    """Change… on a video's card (see services/job_change.py)."""
    from ...services import job_change

    try:
        result = job_change.apply(db, job_id, body.model_dump(exclude_none=True), user_id=principal.id)
    except job_change.ChangeError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "job.change", user_id=principal.id, target_type="job", target_id=job_id,
          details={"changed": result["changed"], "job": result["job"]["id"]}, ip=client_ip(request))
    db.flush()
    return result


@router.post("/{job_id}/retranscribe")
def retranscribe(job_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                 principal: Principal = Depends(editor)) -> dict:
    """Transcribe again (0.8): a new transcript with the current speech model, then the clips are chosen
    and made again; the download and the analysis are reused. The same as Change… → Transcribe again."""
    return change(job_id, ChangeBody(retranscribe=True), request, db, principal)


@router.post("/{job_id}/{action}")
def job_action(job_id: uuid.UUID, action: str, request: Request, body: StopBody | None = None,
               db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    _get(db, job_id)
    try:
        if action == "cancel":
            job = queue.cancel(db, job_id, keep_partial=bool(body and body.keep_partial))
        elif action == "retry":
            job = queue.retry(db, job_id)
        elif action == "pause":
            job = queue.pause(db, job_id)
        elif action == "resume":
            job = queue.unpause(db, job_id)
        else:
            raise HTTPException(400, {"code": "invalid", "message": "Unknown action."})
    except ValueError as exc:
        raise HTTPException(409, {"code": "state", "message": str(exc)}) from exc
    audit(db, f"job.{action}", user_id=principal.id, target_type="job", target_id=job_id, ip=client_ip(request))
    db.flush()
    return queue.job_summary(job)
