"""How long a video project still needs: the time bar above a running project (0.7.0).

The estimate is built from what this PC has actually done before, per step of the pipeline:

* **Download** — the live figures yt-dlp reports (bytes, speed), as the download line already shows.
* **Prepare, speech, analysis** — seconds of work per second of source video, the median of the last
  finished jobs of that kind (jobs that only reused an earlier result are skipped). Without history
  yet, a starting figure for a 4-core processor, scaled to this PC's cores, and the range is wider.
* **Choosing clips, titles** — seconds per project, the same way.
* **Rendering** — seconds per second of clip, the same way, times the clips still to render.

While a step runs its own progress takes over gradually: after 30% of it, the time it has taken so
far says more than history does. The answer is a remaining time, a range (``low``/``high``) and one
entry per step (done / running / to do) for the segmented bar. Nothing here can fail a request:
:func:`estimate` returns ``None`` when it cannot tell (e.g. before the video's length is known).
"""

from __future__ import annotations

import logging
import os
import statistics
import threading
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, Job, MediaAsset, Project, Source

log = logging.getLogger(__name__)

#: Steps of a video project, in order: key, label, the child job types that do the work.
STEPS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("download", "Download", ("source.download", "source.acquire")),
    ("prepare", "Prepare", ("media.prepare",)),
    ("understand", "Speech & analysis", ("media.transcribe", "media.analyze")),
    ("select", "Choose clips", ()),
    ("render", "Render", ("media.render",)),
    ("package", "Titles", ()),
)
#: The workflow's own stage names → step.
STAGE_STEP = {"resolve": "download", "acquire": "download", "download": "download", "prepare": "prepare",
              "transcribe": "understand", "analyze": "understand", "understand": "understand", "select": "select",
              "render": "render", "package": "package"}
#: Starting figures for a 4-core processor without a graphics card (measured for 0.7.0, see
#: docs/TEST_RESULTS.md): seconds of work per second of source (per second of clip for rendering),
#: or seconds per project for the steps without media work.
#: 0.7.60: re-measured on the whole app (two videos, five Shorts; docs/TEST_RESULTS.md): rendering
#: is about 1.5 s per second of clip with everything around the encode, analysis about 0.05.
DEFAULT_RATE = {"media.prepare": 0.3, "media.transcribe": 0.27, "media.analyze": 0.05, "media.render": 1.5}
#: 0.7.20: preparing by copying the original picture ("Keep the original picture") takes a small
#: fraction of a re-encode; the two are learned separately (mixing them made the bar far too long).
DEFAULT_PREPARE = {"copy": 0.08, "encode": 0.3}
DEFAULT_FIXED = {"select": 45.0, "package": 15.0}
#: History kept per kind of job.
HISTORY = 20
_CACHE_S = 120.0
_cache: dict[str, tuple[float, float | None, int]] = {}
_lock = threading.Lock()


def _now() -> datetime:
    return datetime.now(UTC)


def _aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _seconds(job: Job) -> float | None:
    start, end = _aware(job.started_at), _aware(job.finished_at)
    if not start or not end or (job.result or {}).get("reused"):
        return None
    seconds = (end - start).total_seconds()
    return seconds if seconds > 0 else None


def _source_seconds(db: Session, source_id: str | None) -> float | None:
    if not source_id:
        return None
    try:
        sid = uuid.UUID(str(source_id))
    except ValueError:
        return None
    asset = db.execute(select(MediaAsset.duration_s).where(MediaAsset.source_id == sid, MediaAsset.kind == "mezzanine")
                       .limit(1)).scalar()
    if asset:
        return float(asset)
    source = db.get(Source, sid)
    if source is None:
        return None
    if source.media_asset_id:
        original = db.get(MediaAsset, source.media_asset_id)
        if original is not None and original.duration_s:
            return float(original.duration_s)
    duration = (source.source_metadata or {}).get("duration")
    return float(duration) if isinstance(duration, (int, float)) and duration > 0 else None


def _clip_seconds(db: Session, clip_id: str | None) -> float | None:
    try:
        clip = db.get(Clip, uuid.UUID(str(clip_id))) if clip_id else None
    except ValueError:
        return None
    return float(clip.end_s - clip.start_s) if clip is not None and clip.end_s > clip.start_s else None


def _render_lanes() -> int:
    try:
        from ..media import machine

        return machine.profile().render_lanes
    except Exception:  # noqa: BLE001
        return 1


def _cores_factor() -> float:
    return max(0.35, min(2.0, 4.0 / float(os.cpu_count() or 4)))


def rate(db: Session, job_type: str, mode: str | None = None) -> tuple[float, int]:
    """(seconds of work per second of media, how many past jobs it comes from) for a kind of job.
    ``mode`` (media.prepare only, 0.7.20): "copy" or "encode", each learned on its own."""
    key = f"{job_type}:{mode}" if mode else job_type
    with _lock:
        cached = _cache.get(key)
        if cached and time.monotonic() - cached[0] < _CACHE_S and cached[1] is not None:
            return cached[1], cached[2]
    rows = db.execute(select(Job).where(Job.type == job_type, Job.status == "completed")
                      .order_by(Job.finished_at.desc()).limit(HISTORY * 2)).scalars().all()
    rates: list[float] = []
    for job in rows:
        seconds = _seconds(job)
        if seconds is None or (mode and (job.result or {}).get("prepared_by", "encode") != mode):
            continue
        media = (_clip_seconds(db, (job.payload or {}).get("clip_id")) if job_type == "media.render"
                 else _source_seconds(db, (job.payload or {}).get("source_id")))
        if media and media > 1:
            rates.append(seconds / media)
        if len(rates) >= HISTORY:
            break
    default = (DEFAULT_PREPARE.get(mode or "", DEFAULT_RATE.get(job_type, 0.3)) if job_type == "media.prepare"
               else DEFAULT_RATE.get(job_type, 0.3)) * _cores_factor()
    if not rates:
        value = default
    elif len(rates) == 1:
        value = (rates[0] + default) / 2
    else:
        value = recent_median(rates)
    with _lock:
        _cache[key] = (time.monotonic(), value, len(rates))
    return value, len(rates)


def recent_median(values: list[float], keep: float = 0.85) -> float:
    """0.8.0: the median with newer jobs (first in the list) counting more, so the estimate follows a
    change on this PC (another caption style, a graphics driver, a cooler summer) within a few videos."""
    pairs = sorted((v, keep ** n) for n, v in enumerate(values))
    half, seen = sum(w for _, w in pairs) / 2, 0.0
    for n, (value, weight) in enumerate(pairs):
        seen += weight
        if abs(seen - half) < 1e-9 and n + 1 < len(pairs):
            return (value + pairs[n + 1][0]) / 2
        if seen >= half:
            return value
    return pairs[-1][0]


#: Finished projects needed before the estimate is corrected by how far earlier ones were off.
CALIBRATE_FROM = 3


def calibration(db: Session) -> tuple[float, float | None]:
    """0.8.0: (factor, spread) from how this PC's last projects really went: the whole time from start to
    the last finished Short, against what the per-step figures say for the same video and clips. The sum
    of the steps misses what lies between them (waiting for a free lane, saving, loading a model). The
    spread is how much projects differed from each other, and becomes the range shown."""
    with _lock:
        cached = _cache.get("calibration")
        if cached and time.monotonic() - cached[0] < _CACHE_S:
            return cached[1], cached[2]  # type: ignore[return-value]
    ratios: list[float] = []
    for wf in db.execute(select(Job).where(Job.type == "workflow.video", Job.status.in_(("completed", "waiting")))
                         .order_by(Job.created_at.desc()).limit(HISTORY)).scalars():
        kids = db.execute(select(Job).where(Job.parent_id == wf.id)).scalars().all()
        ratio = _actual_over_planned(db, wf, kids)
        if ratio is not None:
            ratios.append(ratio)
    factor, spread = 1.0, None
    if len(ratios) >= CALIBRATE_FROM:
        factor = max(0.6, min(1.8, recent_median(ratios)))
        spread = max(0.08, min(0.4, 1.5 * statistics.median(abs(r - factor) for r in ratios) / factor))
    with _lock:
        _cache["calibration"] = (time.monotonic(), factor, spread)  # type: ignore[assignment]
    return factor, spread


def _actual_over_planned(db: Session, wf: Job, kids: list[Job]) -> float | None:
    if any(k.status != "completed" or (k.result or {}).get("reused") or (k.attempts or 1) > 1 for k in kids):
        return None  # a retry, a pause or an earlier result says nothing about the next video
    work = [k for k in kids if k.type in DEFAULT_RATE]
    renders = [k for k in work if k.type == "media.render"]
    starts = [_aware(k.started_at) for k in work if k.started_at]
    ends = [_aware(k.finished_at) for k in renders if k.finished_at]
    if not renders or not starts or not ends or len(work) == len(renders):
        return None
    media = _source_seconds(db, next(((k.payload or {}).get("source_id") for k in work if (k.payload or {}).get("source_id")), None))
    if not media:
        return None
    planned = _fixed_history(db, "select") or DEFAULT_FIXED["select"] * _cores_factor()
    for k in work:
        if k.type != "media.render":
            mode = (k.result or {}).get("prepared_by") if k.type == "media.prepare" else None
            planned += rate(db, k.type, mode)[0] * media
    clips = [_clip_seconds(db, (k.payload or {}).get("clip_id")) or 0.0 for k in renders]
    each = rate(db, "media.render")[0]
    planned += max(max(clips) * each, sum(clips) * each / max(1, _render_lanes()))
    actual = (max(ends) - min(starts)).total_seconds()
    return actual / planned if planned > 1 and 0.2 < actual / planned < 5 else None


def prepare_mode(db: Session) -> str | None:
    """How the next video will most likely be prepared: the way most of the last five were."""
    rows = db.execute(select(Job.result).where(Job.type == "media.prepare", Job.status == "completed")
                      .order_by(Job.finished_at.desc()).limit(5)).scalars().all()
    modes = [(r or {}).get("prepared_by") for r in rows if (r or {}).get("prepared_by") and not (r or {}).get("reused")]
    return max(set(modes), key=modes.count) if modes else None


def typical_clips(db: Session) -> tuple[int | None, float | None]:
    """0.7.20: how many clips recent projects made and how long they were (median), so the bar is
    right before the clips are chosen (it assumed 5 clips halfway between the shortest and longest)."""
    cache_key = "typical_clips"
    with _lock:
        cached = _cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < _CACHE_S:
            return cached[1], cached[2]
    clips = db.execute(select(Clip.project_id, Clip.start_s, Clip.end_s).where(Clip.status == "rendered")
                       .order_by(Clip.created_at.desc()).limit(60)).all()
    lengths = [float(e - s) for _, s, e in clips if e and s is not None and e > s]
    per_project: dict = {}
    for project_id, _, _ in clips:
        per_project[project_id] = per_project.get(project_id, 0) + 1
    count = int(statistics.median(per_project.values())) if len(per_project) >= 2 else None
    length = statistics.median(lengths) if len(lengths) >= 4 else None
    with _lock:
        _cache[cache_key] = (time.monotonic(), count, length)  # type: ignore[assignment]
    return count, length


def _remaining_child(job: Job, planned: float, now: datetime) -> float:
    """Seconds a running child job still needs: its history-based plan, then more and more its own pace."""
    progress = max(0.0, min(1.0, job.progress or 0.0))
    start = _aware(job.started_at)
    if not start or progress <= 0.02:
        elapsed = (now - start).total_seconds() if start else 0.0
        return max(planned - elapsed, planned * 0.15)
    elapsed = (now - start).total_seconds()
    own = elapsed * (1 - progress) / progress
    # 0.7.60: a job's own pace is trusted from 15 % of the way on (fully from half way): its first
    # steps (finding the speaker, planning) are slower per percent than the encode after them, and
    # extrapolating from them made the bar jump up and down by half during every render.
    weight = min(1.0, max(0.0, (progress - 0.15) / 0.3))
    return max(0.0, weight * own + (1 - weight) * max(planned - elapsed, planned * (1 - progress) * 0.5))


def estimate(db: Session, workflow: Job) -> dict[str, Any] | None:
    """The time bar for a video project's workflow job (``None`` when it cannot tell)."""
    try:
        return _estimate(db, workflow)
    except Exception as exc:  # noqa: BLE001 - an estimate must never break the job list
        log.debug("No time estimate for %s: %s", workflow.id, exc)
        return None


def _estimate(db: Session, workflow: Job) -> dict[str, Any] | None:
    if workflow.type != "workflow.video" or workflow.status not in ("queued", "running", "waiting", "paused"):
        return None
    waiting = (workflow.checkpoint or {}).get("waiting") or {}
    if workflow.status == "waiting" and waiting.get("type") not in (None, "children"):
        return None  # waiting for the owner (approval) or for a live stream: no work to time
    project = db.get(Project, workflow.project_id) if workflow.project_id else None
    if project is None:
        return None
    now = _now()
    children = db.execute(select(Job).where(Job.parent_id == workflow.id).order_by(Job.created_at)).scalars().all()
    source_id = str(project.source_id) if project.source_id else next(
        ((c.payload or {}).get("source_id") for c in children if (c.payload or {}).get("source_id")), None)
    length = _source_seconds(db, source_id)
    if not length:
        return None
    request = project.request or {}
    renders = [c for c in children if c.type == "media.render"]
    usual_count, usual_len = typical_clips(db)
    clip_count = len(renders) or int(request.get("count") or usual_count or 5)
    low_s, high_s = float(request.get("min_seconds") or 15), float(request.get("max_seconds") or 59)
    clip_len = min(high_s, max(low_s, usual_len)) if usual_len else (low_s + high_s) / 2
    current = STAGE_STEP.get(workflow.stage or "", "download")
    order = [key for key, _, _ in STEPS]
    at = order.index(current) if current in order else 0
    learned = 0
    steps: list[dict[str, Any]] = []
    remaining = 0.0
    for index, (key, label, types) in enumerate(STEPS):
        mine = [c for c in children if c.type in types]
        if key == "download":
            planned = 0.0
            if mine and mine[-1].status == "running":
                eta = ((mine[-1].checkpoint or {}).get("detail") or {}).get("eta")
                planned = float(eta) if isinstance(eta, (int, float)) else 0.0
        elif key in DEFAULT_FIXED:
            past = _fixed_history(db, key)
            planned, learned = (past if past is not None else DEFAULT_FIXED[key] * _cores_factor()), learned + (past is not None)
        elif key == "render":
            per_second, samples = rate(db, "media.render")
            learned += samples >= 2
            planned = 0.0
            # 0.7.60: a strong PC renders several Shorts at once (media/machine.py)
            lanes = max(1, _render_lanes())
            if renders:
                longest = 0.0
                for job in renders:
                    each = per_second * (_clip_seconds(db, (job.payload or {}).get("clip_id")) or clip_len)
                    left = each if job.status in ("queued", "waiting") else (
                        _remaining_child(job, each, now) if job.status == "running" else 0.0)
                    planned += left
                    longest = max(longest, left)
                planned = max(longest, planned / lanes)
            else:
                planned = per_second * clip_len * clip_count / lanes
        else:
            planned = 0.0
            for job_type in types:
                per_second, samples = rate(db, job_type, prepare_mode(db) if job_type == "media.prepare" else None)
                learned += samples >= 2
                each = per_second * length
                job = next((c for c in reversed(mine) if c.type == job_type), None)
                if job is None or job.status in ("queued", "waiting"):
                    planned += each
                elif job.status == "running":
                    planned += _remaining_child(job, each, now)
        if index < at:
            state, left = "done", 0.0
        elif index == at:
            state, left = "running", planned
            if key in DEFAULT_FIXED:  # no child jobs: count down from when the step began
                began = _step_start(children, key)
                if began is not None:
                    left = max(planned * 0.1, planned - (now - began).total_seconds())
        else:
            state, left = "todo", planned
        remaining += left
        spent = None
        if state == "done" and mine:
            spent = round(_spent(mine), 1)
        elif state == "running":
            began = [_aware(c.started_at) for c in mine if c.started_at]
            start = min(began) if began else (_step_start(children, key) if key in DEFAULT_FIXED else None)
            spent = round(max(0.0, (now - start).total_seconds()), 1) if start else None
        steps.append({"key": key, "label": label, "state": state, "seconds": round(left, 1), "spent": spent})
    started = _aware(workflow.started_at) or _aware(workflow.created_at) or now
    elapsed = max(0.0, (now - started).total_seconds())
    spread = 0.15 if learned >= 3 else 0.35
    # 0.8.0: corrected by how earlier projects on this PC really went; what already runs keeps its own pace
    factor, measured = calibration(db)
    if factor != 1.0:
        todo = sum(s["seconds"] for s in steps if s["state"] == "todo")
        remaining += (factor - 1.0) * todo
        for s in steps:
            if s["state"] == "todo":
                s["seconds"] = round(s["seconds"] * factor, 1)
    spread = measured if measured is not None and learned >= 3 else spread
    return {
        "remaining_s": round(remaining),
        "low_s": round(remaining * (1 - spread)),
        "high_s": round(remaining * (1 + spread)),
        "elapsed_s": round(elapsed),
        "ready_at": (now.timestamp() + remaining),
        "learned": learned >= 3,
        "source_s": round(length),
        "clips": clip_count,
        "steps": steps,
    }


def _spent(jobs: list[Job]) -> float:
    return sum(s for s in (_seconds(j) for j in jobs) if s)


def _step_start(children: list[Job], key: str) -> datetime | None:
    """When a step without child jobs began: when the step before it finished."""
    before = {"select": ("media.transcribe", "media.analyze"), "package": ("media.render",)}[key]
    ends = [_aware(c.finished_at) for c in children if c.type in before and c.finished_at]
    return max(ends) if ends else None


def _fixed_history(db: Session, key: str) -> float | None:
    """Seconds the step took in recent projects: from the end of the step before it to the start of
    the step after it (choosing clips: speech/analysis done → first render; titles: last render done →
    the workflow left the render step, approximated by the workflow finishing or waiting)."""
    cache_key = f"fixed:{key}"
    with _lock:
        cached = _cache.get(cache_key)
        if cached and time.monotonic() - cached[0] < _CACHE_S:
            return cached[1]
    workflows = db.execute(select(Job).where(Job.type == "workflow.video", Job.status.in_(("completed", "waiting")))
                           .order_by(Job.created_at.desc()).limit(HISTORY)).scalars().all()
    spans: list[float] = []
    for wf in workflows:
        kids = db.execute(select(Job).where(Job.parent_id == wf.id)).scalars().all()
        if key == "select":
            ends = [_aware(k.finished_at) for k in kids if k.type in ("media.transcribe", "media.analyze") and k.finished_at]
            starts = [_aware(k.created_at) for k in kids if k.type == "media.render"]
        else:
            ends = [_aware(k.finished_at) for k in kids if k.type == "media.render" and k.finished_at]
            starts = [_aware(wf.finished_at or wf.updated_at)] if ends else []
        if ends and starts and min(starts) and max(ends):
            span = (min(starts) - max(ends)).total_seconds() if key == "select" else (starts[0] - max(ends)).total_seconds()
            if 0 < span < 3600:
                spans.append(span)
    value = statistics.median(spans) if len(spans) >= 2 else None
    with _lock:
        _cache[cache_key] = (time.monotonic(), value, len(spans))
    return value
