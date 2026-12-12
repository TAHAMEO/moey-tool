"""Change… and Pause on a whole video (0.8.0, part B), end to end: chat link -> workflow -> rendered
clips, then "3 clips -> 6 clips" with one request, and a pause in the middle of rendering.

REAL: the test video, the download, preparing, analysis, highlight selection, FFmpeg rendering,
the worker, the job queue and Postgres. STAND-IN: speech recognition (the reference engine from
test_stage2_e2e returns the script the speech was made from), counted so the test can prove the
transcript is reused rather than made again.
"""

from __future__ import annotations

import functools
import sys
import threading
import time
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

import psutil
import pytest
from sqlalchemy import func, select

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Job, JobEvent, Project, Render, Transcript
from clipforge.jobs import queue
from clipforge.jobs.worker import Worker
from clipforge.media import transcription
from tests.test_pipeline_e2e import FIXTURES, _run_until_done
from tests.test_stage2_e2e import ReferenceEngine

pytestmark = pytest.mark.slow


class CountingEngine(ReferenceEngine):
    def __init__(self, script):
        super().__init__(script)
        self.calls = 0

    def transcribe(self, wav, start_s, end_s, language):
        self.calls += 1
        return super().transcribe(wav, start_s, end_s, language)


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    directory = tmp_path_factory.mktemp("change")
    sys.path.insert(0, str(FIXTURES))
    from make_test_media import build

    info = build(directory / "talk.mp4")
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(directory))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    info["url"] = f"http://127.0.0.1:{httpd.server_address[1]}/talk.mp4"
    yield info
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def engine(talk, monkeypatch):
    counting = CountingEngine(talk["script"])
    monkeypatch.setattr(transcription, "select_engine", lambda language, preference="auto": counting)
    return counting


def _start(owner_client, text: str) -> uuid.UUID:
    conv = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages", json={"text": text}).json()
    return uuid.UUID(reply["meta"]["cards"][0]["job_id"])


def _clips(db, project_id) -> list[Clip]:
    return list(db.execute(select(Clip).where(Clip.project_id == project_id).order_by(Clip.rank)).scalars())


def _done_renders(db, clip_id) -> set[uuid.UUID]:
    return set(db.execute(select(Render.id).where(Render.clip_id == clip_id, Render.status == "done")).scalars())


def _children(db, job_id) -> dict[str, Job]:
    return {j.type: j for j in db.execute(select(Job).where(Job.parent_id == job_id)).scalars()}


def test_change_three_clips_to_six_without_transcribing_again(owner_client, talk, engine):
    job_id = _start(owner_client, f"Make 3 clips of 8-12 seconds from this video {talk['url']}")
    _run_until_done(job_id)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status == "completed", job.error
        project_id = job.project_id
        first = _clips(db, project_id)
        assert len(first) == 3 and all(c.status == "rendered" for c in first)
        renders_before = {c.id: _done_renders(db, c.id) for c in first}
    calls = engine.calls
    assert calls > 0

    started = time.monotonic()
    answer = owner_client.post(f"/api/jobs/{job_id}/change", json={"count": 6})
    assert answer.status_code == 200, answer.text
    change = answer.json()
    assert change["replaced"] is True and change["changed"] == {"count": 6}
    assert any("transcript" in r.lower() for r in change["reuses"]), change
    new_id = uuid.UUID(change["job"]["id"])
    _run_until_done(new_id)
    took = time.monotonic() - started
    print(f"CHANGE 3->6 took {took:.1f} s")

    with session_scope() as db:
        new = db.get(Job, new_id)
        assert new.status == "completed", new.error
        assert new.project_id == project_id
        assert (db.get(Job, job_id).checkpoint or {}).get("replaced_by") == str(new_id)
        clips = _clips(db, project_id)
        assert len(clips) == 6, [(c.start_s, c.end_s) for c in clips]
        assert [c.rank for c in clips] == [1, 2, 3, 4, 5, 6]
        for clip in clips:
            assert clip.status == "rendered" and _done_renders(db, clip.id), clip.id
            assert 6.4 <= clip.end_s - clip.start_s <= 13.0, (clip.start_s, clip.end_s)
        # Not transcribed again: one transcript, and the engine was not asked for another word.
        assert db.execute(select(func.count()).select_from(Transcript)
                          .where(Transcript.source_id == db.get(Project, project_id).source_id)).scalar_one() == 1
        steps = _children(db, new_id)
        assert steps["media.transcribe"].result["reused"] is True
        assert steps["media.prepare"].result["reused"] is True
        assert steps["media.analyze"].result == {"scenes": "reused", "visual": "reused", "audio_events": "reused"}
        # The clips still chosen keep their videos: only the new ones were rendered.
        kept = [c for c in clips if c.id in renders_before]
        assert kept, "the first clips are among the six"
        for clip in kept:
            assert _done_renders(db, clip.id) == renders_before[clip.id]
        events = list(db.execute(select(JobEvent.message).where(JobEvent.job_id == new_id)).scalars())
        assert any(m.startswith("Kept ") for m in events), events
    assert engine.calls == calls, "the transcript is reused, not made again"


def _media_processes() -> list[str]:
    names = []
    for child in psutil.Process().children(recursive=True):
        try:
            names.append(" ".join(child.cmdline()))
        except psutil.Error:
            continue
    return [n for n in names if "ffmpeg" in n]


def _wait(predicate, timeout: float, step: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if value := predicate():
            return value
        time.sleep(step)
    return None


def test_pause_a_video_while_it_renders_and_resume_from_there(owner_client, talk, engine):
    import clipforge.handlers  # noqa: F401

    job_id = _start(owner_client, f"Make 3 clips of 8-12 seconds from this video {talk['url']}")
    worker = Worker(["default", "media"], worker_id=f"pause-{uuid.uuid4().hex[:4]}")
    thread = threading.Thread(target=worker.run, daemon=True)
    thread.start()

    def rendering():  # a clip is being rendered: its FFmpeg is running
        with session_scope() as db:
            running = db.execute(select(Job.id).where(Job.parent_id == job_id, Job.type == "media.render",
                                                      Job.status == "running")).first()
        return running and _media_processes()

    def statuses():
        with session_scope() as db:
            job = db.get(Job, job_id)
            kids = list(db.execute(select(Job).where(Job.parent_id == job_id)).scalars())
            return job.status, {k.id: (k.type, k.status) for k in kids}

    try:
        assert _wait(rendering, 600, 0.1), statuses()
        pressed = time.monotonic()
        with session_scope() as db:
            queue.pause(db, job_id)

        def all_paused():
            status, kids = statuses()
            return status == "paused" and not any(s in ("running", "queued") for _t, s in kids.values())

        assert _wait(all_paused, 5.0), statuses()
        took = time.monotonic() - pressed
        print(f"PAUSE took {took:.2f} s")
        assert took < 2.5
        assert _wait(lambda: not _media_processes(), 2.0), _media_processes()
        _, kids = statuses()
        paused_renders = [i for i, (t, s) in kids.items() if t == "media.render" and s == "paused"]
        assert paused_renders, kids
        time.sleep(1.0)
        assert statuses()[0] == "paused"  # nothing carries on while paused
        with session_scope() as db:
            queue.unpause(db, job_id)
        assert _wait(lambda: statuses()[0] in ("completed", "failed", "cancelled"), 600, 0.5), statuses()
    finally:
        worker.stop()
        thread.join(timeout=60)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status == "completed", job.error
        steps = list(db.execute(select(Job).where(Job.parent_id == job_id)).scalars())
        # Each finished step ran once; only the paused render ran again.
        by_type: dict[str, int] = {}
        for step in steps:
            by_type[step.type] = by_type.get(step.type, 0) + 1
        assert by_type.get("media.transcribe") == 1 and by_type.get("media.prepare") == 1, by_type
        assert db.execute(select(func.count()).select_from(Transcript)).scalar_one() == 1
        clips = _clips(db, job.project_id)
        assert len(clips) == 3 and all(c.status == "rendered" for c in clips)
