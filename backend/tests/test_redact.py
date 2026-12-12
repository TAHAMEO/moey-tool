"""0.8 A: error responses never carry a traceback or a folder (security/redact.py)."""

from __future__ import annotations

from clipforge.db.base import session_scope
from clipforge.jobs import queue
from clipforge.jobs.registry import handler
from clipforge.jobs.worker import Worker
from clipforge.security.redact import public_error, scrub


def test_paths_are_cut_to_their_file_name():
    assert scrub("FFmpeg failed: /home/someone/clipforge/var/media/sources/12/asr.wav: no audio") == \
        "FFmpeg failed: asr.wav: no audio"
    assert scrub(r"Missing C:\Users\John Smith\AppData\Local\CLIPFORGE\data\media\clip 1.mp4 now") == \
        "Missing clip 1.mp4 now"
    assert scrub(r"Share \\nas\videos\talks\talk.mp4 is offline.") == "Share talk.mp4 is offline."
    assert scrub("No such file: '/tmp/work/download/x/download.mp4'") == "No such file: 'download.mp4'"


def test_ordinary_text_and_links_are_left_alone():
    for text in ("Made 3/5 clips at 1080p/60fps", "See https://www.youtube.com/watch?v=abc123 and /help",
                 "The limit is 2.0 hours; the video is 3.1 hours.", "Rate 48000/1001 kept"):
        assert scrub(text) == text


def test_a_traceback_never_reaches_the_app():
    text = ('Rendering failed\nTraceback (most recent call last):\n  File "/app/clipforge/media/render.py", line 9, '
            'in render\n    run()\nValueError: bad frame\nPlease try again')
    cleaned = scrub(text)
    assert "Traceback" not in cleaned and "render.py\"" not in cleaned and "/app/" not in cleaned
    assert cleaned.startswith("Rendering failed") and cleaned.endswith("Please try again")
    shown = public_error({"message": "OSError: /srv/clipforge/var/x.mp4", "code": "exception", "trace": text,
                          "detail": "raw tool output", "state": "SOURCE_UNAVAILABLE"})
    assert shown == {"message": "OSError: x.mp4", "code": "exception", "state": "SOURCE_UNAVAILABLE"}
    assert public_error(None) is None and public_error({}) is None


@handler("test.fails_with_a_path", queue="default")
def _fails_with_a_path(ctx):
    raise FileNotFoundError(2, "No such file or directory", "/home/someone/clipforge/var/media/sources/1/asr.wav")


def test_a_failed_job_shows_its_message_but_not_its_traceback(owner_client):
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.fails_with_a_path", {}, max_attempts=1).id
    Worker(["default"], worker_id="redact-test").run(idle_exit_s=1.5)
    body = owner_client.get(f"/api/jobs/{job_id}").json()
    assert body["status"] == "failed"
    assert body["error"]["code"] == "exception" and "trace" not in body["error"]
    assert "asr.wav" in body["error"]["message"] and "/home/" not in body["error"]["message"]
    listed = next(j for j in owner_client.get("/api/jobs").json() if j["id"] == str(job_id))
    assert "trace" not in listed["error"] and "/home/" not in str(listed)
    with session_scope() as db:  # the full detail is kept for the logs and the error report
        from clipforge.db.models import Job

        assert "Traceback" in db.get(Job, job_id).error["trace"]
