"""0.7.30: pause stops a long step at once (and the workflow's steps with it), resume carries on, cancel ends it."""

from __future__ import annotations

import time

from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import Job
from clipforge.jobs import queue
from clipforge.jobs.registry import handler
from clipforge.jobs.worker import Worker

RUNS: dict[str, int] = {}


class DownloadStopped(Exception):
    """What a download or an encode raises when its ``cancelled`` callback says stop."""


@handler("test.long_download", queue="media")
def _long(ctx):
    RUNS["start"] = RUNS.get("start", 0) + 1
    done = int(ctx.checkpoint.get("done", 0))
    for n in range(done, 60):
        if ctx.cancelled():  # like yt-dlp's progress hook
            raise DownloadStopped("Download cancelled.")
        ctx.save_checkpoint(done=n + 1)
        time.sleep(0.05)
    return {"done": 60}


def _job(job_id):
    with session_scope() as db:
        job = db.get(Job, job_id)
        db.expunge(job)
        return job




def test_pause_stops_a_running_step_at_once_and_resume_carries_on():
    RUNS.clear()
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.long_download", {}, queue="media").id
    assert queue.claim("w1", ["media"], lease_seconds=60).id == job_id
    with session_scope() as db:
        queue.pause(db, job_id)
    flags = queue.heartbeat(job_id, "w1", 60)
    assert flags["pause"] and not flags["cancel"]
    # the step's own "cancelled" error while paused is a pause, not a failure
    from clipforge.jobs.registry import JobContext

    worker = Worker(["media"], worker_id="w1")
    ctx = JobContext(job_id=job_id, type="test.long_download", payload={}, attempt=1, checkpoint={}, resume_value=None,
                     project_id=None, user_id=None, worker_id="w1")
    ctx.flags.update(flags)
    assert ctx.cancelled()
    assert worker._stopped_by_user(_job(job_id), ctx, DownloadStopped("Download cancelled."))
    job = _job(job_id)
    assert job.status == "paused" and not (job.checkpoint or {}).get("pause_requested")
    with session_scope() as db:
        queue.unpause(db, job_id)
    assert _job(job_id).status == "queued"


def test_pausing_a_workflow_pauses_its_steps_and_resume_restarts_them():
    with session_scope() as db:
        parent = queue.enqueue(db, "test.long_download", {}, queue="default")
        parent.status = "waiting"
        child = queue.enqueue(db, "test.long_download", {}, queue="media")
        child.parent_id = parent.id
        parent_id, child_id = parent.id, child.id
    with session_scope() as db:
        queue.pause(db, parent_id)
    assert _job(child_id).status == "paused"  # queued step: paused straight away
    with session_scope() as db:
        queue.unpause(db, parent_id)
    assert _job(child_id).status == "queued"
    with session_scope() as db:
        queue.cancel(db, parent_id)
    with session_scope() as db:
        statuses = {j.status for j in db.execute(select(Job).where(Job.parent_id == parent_id)).scalars()}
    assert statuses == {"cancelled"}


def test_cancel_mid_step_is_cancelled_not_failed():
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.long_download", {}, queue="media").id
    assert queue.claim("w2", ["media"], lease_seconds=60).id == job_id
    with session_scope() as db:
        queue.cancel(db, job_id)
    from clipforge.jobs.registry import JobContext

    ctx = JobContext(job_id=job_id, type="test.long_download", payload={}, attempt=1, checkpoint={}, resume_value=None,
                     project_id=None, user_id=None, worker_id="w2")
    ctx.flags.update(queue.heartbeat(job_id, "w2", 60))
    assert Worker(["media"], worker_id="w2")._stopped_by_user(_job(job_id), ctx, DownloadStopped("x"))
    assert _job(job_id).status == "cancelled"
    with session_scope() as db:
        assert queue.retry(db, job_id).status == "queued"  # "Start again"


def test_words_behind_redraw_only_their_stretches_and_copy_the_rest(tmp_path):
    import subprocess

    from clipforge.media import behind_text, hardware

    src = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=360x640:r=30:d=12",
                    "-f", "lavfi", "-i", "sine=frequency=300:duration=12:sample_rate=48000",
                    *hardware.cpu_args("short"), "-g", "60", "-c:a", "aac", "-shortest", str(src)], check=True, timeout=120)
    keys = behind_text.keyframes(src)
    assert keys[:3] == [0.0, 2.0, 4.0]
    assert behind_text.windows([(2.5, "A"), (3.0, "B"), (8.05, "C")], keys, 12.0) == [(2.0, 6.0), (8.0, 10.0)]
    out = tmp_path / "out.mp4"
    done = behind_text.apply(src, [(2.5, "WORD"), (8.05, "AGAIN")], out, tmp_path / "w",
                             encode=[*hardware.cpu_args("short"), "-r", "30", "-g", "60"])
    assert done["redrawn_s"] == 6.0
    assert behind_text._frames(out) == behind_text._frames(src) == 360

    def frame(path, t):
        return subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(path), "-frames:v", "1", "-f", "rawvideo",
                               "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout

    assert frame(out, 1.0) == frame(src, 1.0) and frame(out, 11.0) == frame(src, 11.0)  # copied untouched
    assert frame(out, 3.0) != frame(src, 3.0)  # the word is drawn
    assert subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "null", "-"], capture_output=True, text=True).stderr == ""


def test_new_caption_animations_and_styles():
    from clipforge import styles
    from clipforge.vendor.autoclip import captions
    from clipforge.vendor.autoclip.transcript import Word

    words = [Word(t, i * 0.4, i * 0.4 + 0.35) for i, t in enumerate(["this", "is", "the", "money", "moment"])]
    for key, mark in (("bounce", "\\fscx135"), ("typewriter", "\\t("), ("hollow", "\\1a&HFF&"), ("one_word", "")):
        import tempfile
        from pathlib import Path

        path = Path(tempfile.mkdtemp()) / "c.ass"
        captions.write_ass(path, words, captions.get_style(key), width=1080, height=1920)
        body = path.read_text()
        assert body.count("Dialogue:") >= 5 and mark in body
    for key in ("punch_word", "typewriter_story", "hollow_pop"):
        assert styles.resolve(key, [], text="x", duration_s=30, scores={}).spec.caption_style in captions.PRESETS
