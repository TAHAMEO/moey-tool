"""ffmpeg must never hang CLIPFORGE: its messages are read while it runs.

Found on real Windows: a video downloaded from Dailymotion stopped at "Preparing media" (19%) for
40 minutes. ffmpeg printed decode errors to a pipe nobody read until the end; the pipe filled up
(about 4 KB on Windows, 64 KB on Linux), ffmpeg waited to write, and CLIPFORGE waited for ffmpeg.
A stand-in "ffmpeg" here prints far more than any pipe holds; without the fix both tests hang.
"""

from __future__ import annotations

import os
import stat
import sys
import threading
from pathlib import Path

import pytest

from clipforge.vendor.autoclip import ffmpeg

NOISY_FFMPEG = r'''
import sys
# What a damaged download looks like to ffmpeg: a decode error for every few frames - here 300 KB of them,
# far more than a pipe holds - with the progress lines in between.
for i in range(3000):
    sys.stderr.write(f"[h264 @ 0000020c] error while decoding MB 45 {i % 68}, bytestream -5 (frame {i})\n")
    if "pipe:1" in sys.argv and i % 300 == 0:
        sys.stdout.write(f"out_time_us={i * 10000}\nprogress=continue\n")
        sys.stdout.flush()
if "pipe:1" in sys.argv:
    sys.stdout.write("out_time_us=30000000\nprogress=end\n")
sys.exit(int(sys.argv[sys.argv.index("--exit") + 1]) if "--exit" in sys.argv else 0)
'''


@pytest.fixture()
def noisy_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "noisy_ffmpeg.py"
    script.write_text(NOISY_FFMPEG, encoding="utf-8")
    if os.name == "nt":  # pragma: no cover - the CI for this suite runs on Linux
        launcher = tmp_path / "ffmpeg.cmd"
        launcher.write_text(f'@"{sys.executable}" "{script}" %*\n', encoding="utf-8")
    else:
        launcher = tmp_path / "ffmpeg"
        launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
        launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(ffmpeg, "ffmpeg_path", lambda: str(launcher))
    return launcher


def _finishes(call, seconds: float = 30) -> tuple[bool, list]:
    """Run ``call`` in a thread; whether it returned in time, and what it returned or raised."""
    outcome: list = []

    def target() -> None:
        try:
            outcome.append(call())
        except BaseException as exc:  # noqa: BLE001 - reported to the test
            outcome.append(exc)

    worker = threading.Thread(target=target, daemon=True)
    worker.start()
    worker.join(seconds)
    return not worker.is_alive(), outcome


def test_a_noisy_ffmpeg_with_progress_does_not_hang(noisy_ffmpeg):
    seen: list[float] = []
    done, outcome = _finishes(lambda: ffmpeg.run(["-i", "in.mp4", "out.mp4"], total_duration_s=30.0,
                                                  on_progress=seen.append, cancelled=lambda: False))
    assert done, "ffmpeg.run hung: ffmpeg's messages were not read while it ran"
    assert outcome == [None]
    assert seen and seen[-1] == 1.0 and any(0 < f < 1 for f in seen)


def test_a_noisy_ffmpeg_without_progress_does_not_hang_and_its_error_is_kept(noisy_ffmpeg):
    done, outcome = _finishes(lambda: ffmpeg.run(["-i", "in.mp4", "out.mp4", "--exit", "1"], cancelled=lambda: False))
    assert done, "ffmpeg.run hung: ffmpeg's messages were not read while it ran"
    error = outcome[0]
    assert isinstance(error, ffmpeg.FFmpegError)
    assert "frame 2999" in str(error)  # the last lines are kept for the error message
    done, outcome = _finishes(lambda: ffmpeg.run(["-i", "in.mp4", "out.mp4"]))
    assert done and outcome == [None]


FROZEN_FFMPEG = r'''
import sys, time
# Starts, reports a little progress, then freezes: no output at all (a stuck read, a broken file).
sys.stdout.write("out_time_us=1000000\nprogress=continue\n")
sys.stdout.flush()
time.sleep(120)
'''


@pytest.fixture()
def frozen_ffmpeg(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "frozen_ffmpeg.py"
    script.write_text(FROZEN_FFMPEG, encoding="utf-8")
    launcher = tmp_path / "ffmpeg"
    launcher.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{script}" "$@"\n', encoding="utf-8")
    launcher.chmod(launcher.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setattr(ffmpeg, "ffmpeg_path", lambda: str(launcher))
    return launcher


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a shell script")
def test_a_frozen_ffmpeg_is_stopped_with_a_message_instead_of_waiting_forever(frozen_ffmpeg, monkeypatch):
    monkeypatch.setattr(ffmpeg, "STALL_SECONDS", 3.0)
    done, outcome = _finishes(lambda: ffmpeg.run(["-i", "in.mp4", "out.mp4"], total_duration_s=30.0,
                                                  on_progress=lambda f: None, cancelled=lambda: False), seconds=30)
    assert done, "a frozen ffmpeg was waited for forever"
    assert isinstance(outcome[0], ffmpeg.FFmpegError)
    assert "stopped making progress" in str(outcome[0]) and "Retry" in str(outcome[0])


@pytest.mark.skipif(os.name == "nt", reason="the stand-in is a shell script")
def test_cancel_works_while_ffmpeg_prints_nothing(frozen_ffmpeg):
    cancel = threading.Event()
    threading.Timer(1.0, cancel.set).start()  # the owner presses Cancel a second in
    done, outcome = _finishes(lambda: ffmpeg.run(["-i", "in.mp4", "out.mp4"], total_duration_s=30.0,
                                                  on_progress=lambda f: None, cancelled=cancel.is_set), seconds=20)
    assert done, "Cancel did nothing while ffmpeg was silent"
    assert isinstance(outcome[0], ffmpeg.Cancelled)
