"""Stop, pause and change running work (0.8.0, part B): real worker, real Postgres, real downloads
from a local server that sends slowly, real yt-dlp and FFmpeg.

Acceptance: a running download is stopped within 2 seconds and the job is "cancelled" (not
"failed"), with its partial file removed and no FFmpeg or yt-dlp process left behind; "Keep what's
downloaded" continues the download where it stopped; pause/resume continues from the checkpoint.
"""

from __future__ import annotations

import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil
import pytest

from clipforge.config import get_settings
from clipforge.db.base import session_scope
from clipforge.db.models import Job, Source
from clipforge.ingestion import public_download as pd
from clipforge.jobs import queue
from clipforge.jobs.registry import handler
from clipforge.jobs.worker import Worker

CHUNK = 64 * 1024


@pytest.fixture(scope="module")
def video(tmp_path_factory) -> bytes:
    """A real MP4 of about 3 MB (yt-dlp checks what it downloads)."""
    path = tmp_path_factory.mktemp("slow") / "big.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=25", "-f", "lavfi",
                    "-i", "sine=frequency=330", "-t", "12", "-c:v", "libx264", "-preset", "ultrafast", "-b:v", "1800k",
                    "-c:a", "aac", "-movflags", "+faststart", str(path)], check=True, timeout=120)
    return path.read_bytes()


@pytest.fixture
def slow_server(video):
    """Sends ``video`` at about 512 KB/s and answers Range requests (for resuming); records them."""
    ranges: list[int] = []

    class Slow(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _head(self, start: int) -> None:
            if start:
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{len(video) - 1}/{len(video)}")
            else:
                self.send_response(200)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(len(video) - start))
            self.end_headers()

        def do_HEAD(self):
            self._head(0)

        def do_GET(self):
            start = 0
            asked = self.headers.get("Range")
            if asked and asked.startswith("bytes="):
                start = int(asked[6:].split("-")[0] or 0)
                ranges.append(start)
            self._head(start)
            try:
                for at in range(start, len(video), CHUNK):
                    self.wfile.write(video[at:at + CHUNK])
                    time.sleep(CHUNK / (512 * 1024))
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}/big.mp4", ranges
    server.shutdown()
    server.server_close()


@pytest.fixture
def generic_extractor(monkeypatch):
    monkeypatch.setattr(pd, "ALLOWED_EXTRACTORS", ["generic"])


def _source(url: str) -> uuid.UUID:
    with session_scope() as db:
        source = Source(platform="youtube", source_type="video", external_id=uuid.uuid4().hex[:11], original_url=url,
                        normalized_url=url)
        db.add(source)
        db.flush()
        return source.id


def _status(job_id) -> tuple[str, float]:
    with session_scope() as db:
        job = db.get(Job, job_id)
        return job.status, job.progress


def _wait(predicate, timeout: float, step: float = 0.05):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(step)
    return None


def _start_worker(queues: list[str], name: str) -> tuple[Worker, threading.Thread]:
    import clipforge.handlers  # noqa: F401

    worker = Worker(queues, worker_id=f"{name}-{uuid.uuid4().hex[:4]}")
    thread = threading.Thread(target=worker.run, kwargs={"idle_exit_s": 30}, daemon=True)
    thread.start()
    return worker, thread


def _stop_worker(worker: Worker, thread: threading.Thread) -> None:
    worker.stop()
    thread.join(timeout=30)
    assert not thread.is_alive()


def _media_processes() -> list[str]:
    names = []
    for child in psutil.Process().children(recursive=True):
        try:
            names.append(" ".join(child.cmdline()))
        except psutil.Error:
            continue
    return [n for n in names if "ffmpeg" in n or "yt-dlp" in n or "yt_dlp" in n]


def _stop(job_id, keep: bool = False) -> float:
    """Press Stop; returns how long until the job was cancelled."""
    pressed = time.monotonic()
    with session_scope() as db:
        queue.cancel(db, job_id, keep_partial=keep)
    assert _wait(lambda: _status(job_id)[0] == "cancelled", 5.0), _status(job_id)
    return time.monotonic() - pressed


# ------------------------------------------------------------------ yt-dlp
def test_stop_a_running_download_within_two_seconds(slow_server, generic_extractor):
    url, _ranges = slow_server
    source_id = _source(url)
    with session_scope() as db:
        job_id = queue.enqueue(db, "source.download", {"source_id": str(source_id), "url": url}, queue="media").id
    worker, thread = _start_worker(["media"], "stop")
    try:
        assert _wait(lambda: _status(job_id)[1] > 0.1, 30), "the download never got going"
        took = _stop(job_id)
        print(f"STOP yt-dlp download took {took:.2f} s")
        assert took < 2.0, took
    finally:
        _stop_worker(worker, thread)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status == "cancelled" and job.status_label in ("Stopped", "Cancelled"), (job.status, job.status_label)
        assert db.get(Source, source_id).media_status != "available"
    assert not (get_settings().work_dir / "download" / str(source_id)).exists(), "partial files are cleaned up"
    assert _media_processes() == []


def test_keep_what_was_downloaded_and_start_again(slow_server, generic_extractor):
    url, ranges = slow_server
    source_id = _source(url)
    with session_scope() as db:
        job_id = queue.enqueue(db, "source.download", {"source_id": str(source_id), "url": url}, queue="media").id
    worker, thread = _start_worker(["media"], "keep")
    try:
        assert _wait(lambda: _status(job_id)[1] > 0.3, 30)
        _stop(job_id, keep=True)
        work = get_settings().work_dir / "download" / str(source_id)
        parts = [p for p in work.glob("*.part") if p.stat().st_size > 0] if work.exists() else []
        assert parts, "what was downloaded is kept"
        kept = sum(p.stat().st_size for p in parts)
        with session_scope() as db:
            queue.retry(db, job_id)  # Start again
        assert _wait(lambda: _status(job_id)[0] in ("completed", "failed"), 60)
    finally:
        _stop_worker(worker, thread)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status == "completed", job.error
        assert db.get(Source, source_id).media_status == "available"
    print(f"KEEP kept {kept} bytes; continued from byte {max(ranges) if ranges else None}")
    assert ranges and max(ranges) >= kept * 0.9, (ranges, kept)  # continued, not started over
    assert _media_processes() == []


# ------------------------------------------------------------- direct link
def test_stop_a_direct_link_download(slow_server):
    url, _ranges = slow_server
    source_id = _source(url)
    with session_scope() as db:
        job_id = queue.enqueue(db, "source.acquire", {"source_id": str(source_id),
                                                      "access": {"method": "direct_url", "acquire": {"url": url}}}).id
    worker, thread = _start_worker(["default"], "direct")
    try:
        assert _wait(lambda: _status(job_id)[1] > 0.15, 30)
        took = _stop(job_id)
        print(f"STOP direct-link download took {took:.2f} s")
        assert took < 2.0, took
    finally:
        _stop_worker(worker, thread)
    folder = get_settings().work_dir / "acquire" / str(source_id)
    assert not any(folder.glob("*.part")) if folder.exists() else True


# ------------------------------------------------------------------ pause
DONE: list[int] = []


@handler("test.chunks", queue="media")
def _chunks(ctx):
    """Twenty steps, each saved as it finishes (like transcription's chunks)."""
    start = int(ctx.checkpoint.get("done", 0))
    for i in range(start, 20):
        ctx.check()
        time.sleep(0.15)
        DONE.append(i)
        ctx.save_checkpoint(done=i + 1)
    return {"steps": 20}


def test_pause_and_resume_continue_from_the_checkpoint():
    DONE.clear()
    with session_scope() as db:
        job_id = queue.enqueue(db, "test.chunks", {}, queue="media").id
    worker, thread = _start_worker(["media"], "pause")
    try:
        assert _wait(lambda: len(DONE) >= 4, 20)
        pressed = time.monotonic()
        with session_scope() as db:
            queue.pause(db, job_id)
        assert _wait(lambda: _status(job_id)[0] == "paused", 2.5), _status(job_id)
        print(f"PAUSE took {time.monotonic() - pressed:.2f} s")
        stopped_at = len(DONE)
        time.sleep(0.6)
        assert len(DONE) == stopped_at  # nothing runs while paused
        with session_scope() as db:
            queue.unpause(db, job_id)
        assert _wait(lambda: _status(job_id)[0] == "completed", 20)
    finally:
        _stop_worker(worker, thread)
    assert DONE == list(range(20)), DONE  # every step once: resumed where it paused
