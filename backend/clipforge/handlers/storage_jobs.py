"""0.10.0: bring the stored videos to the drive the owner chose (storage/places.py), beside other work."""

from __future__ import annotations

import time
from datetime import timedelta

from sqlalchemy import select

from ..config import get_settings
from ..db.base import session_scope, utcnow
from ..db.models import Job, Project
from ..jobs import queue
from ..jobs.registry import Cancelled, JobContext, PermanentError, handler
from ..storage import places


def _in_work() -> set[str]:
    """The ids (of videos and projects) that unfinished jobs are working on: their files stay where they are for now."""
    with session_scope() as db:
        rows = db.execute(select(Job.project_id, Project.source_id).join(Project, Project.id == Job.project_id)
                          .where(Job.status.in_(("queued", "running")))).all()
        loose = db.execute(select(Job.payload).where(Job.status.in_(("queued", "running")))).scalars().all()
    ids = {str(v) for row in rows for v in row if v}
    return ids | {str(p[k]) for p in loose for k in ("source_id", "project_id") if isinstance(p, dict) and p.get(k)}


@handler("storage.move", queue="default", parallel=True)
def move(ctx: JobContext) -> dict:
    last = {"t": 0.0}

    def progress(state: places.Moving) -> None:
        if time.monotonic() - last["t"] < 1.0:
            return
        last["t"] = time.monotonic()
        ctx.progress(state.bytes / state.total_bytes if state.total_bytes else 1.0,
                     label=f"Moving your videos: {state.files} of {state.total_files} files", stage="move")

    ids = _in_work()
    ctx.progress(0.0, label="Moving your videos", stage="move")
    try:
        state = places.move_all(get_settings().data_dir, progress=progress, stop=ctx.cancelled,
                                busy=lambda name: any(i in name for i in ids))
    except places.PlaceError as exc:
        raise PermanentError(str(exc), code="storage", label="Not moved") from exc
    ctx.check()
    if ctx.cancelled():
        raise Cancelled()
    if state.left:  # needed right now, or open: once more a little later
        tries = int(ctx.payload.get("again") or 0)
        if tries < 48:
            with session_scope() as db:
                queue.enqueue(db, "storage.move", {"again": tries + 1}, user_id=ctx.user_id, max_attempts=2,
                              run_after=utcnow() + timedelta(minutes=5), status_label="Waiting for files in use")
    return {"files": state.files, "bytes": state.bytes, "left": len(state.left)}
