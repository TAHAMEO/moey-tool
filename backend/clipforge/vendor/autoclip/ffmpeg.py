"""ffmpeg and ffprobe wrappers.

Two things here are easy to get wrong and expensive to debug, so they're
centralised:

**Filtergraph path escaping.** ``ass=filename=C:\\x\\y.ass`` is not valid — the
drive-letter colon is read as an option separator, and backslashes as escapes.
Every path that reaches a filtergraph must go through
:func:`escape_filter_path`. This is the single most common Windows-only failure
in ffmpeg-based tools.

**Progress reporting.** ``-progress pipe:1`` emits machine-readable key=value
lines; parsing those beats scraping the human-readable stderr banner, which
changes between ffmpeg versions.

**Never leave a pipe unread.** ffmpeg's messages are read while it runs. A pipe
nobody reads fills up (about 4 KB on Windows) after a few dozen decode errors —
common in downloaded streams — and ffmpeg then waits forever to write, and so
does whoever waits for ffmpeg (CLIPFORGE: a downloaded video stuck at
"Preparing media" on Windows).
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import sys
import re
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

ProgressCallback = Callable[[float], None]


#: CLIPFORGE: input hardening for untrusted media. Only local files/pipes may be
#: opened and only plain media demuxers are allowed (no hls/concat/dash/image2,
#: which can reference other files or network resources from inside a file).
SAFE_DEMUXERS = "mov,matroska,webm,avi,flv,mpegts,mpeg,mp3,wav,w64,aac,ogg,flac,asf"
SAFE_INPUT_FLAGS = ("-protocol_whitelist", "file,pipe", "-format_whitelist", SAFE_DEMUXERS)


class FFmpegError(RuntimeError):
    """An ffmpeg or ffprobe invocation failed."""

    def __init__(self, message: str, *, command: Sequence[str], stderr: str = "") -> None:
        super().__init__(message)
        self.command = list(command)
        self.stderr = stderr

    def __str__(self) -> str:
        base = super().__str__()
        tail = self.stderr.strip().splitlines()[-12:]
        if tail:
            return base + "\n" + "\n".join(tail)
        return base


@dataclass
class StreamInfo:
    codec: str
    #: Audio only.
    sample_rate: int | None = None
    channels: int | None = None


@dataclass
class MediaInfo:
    path: Path
    duration_s: float
    has_video: bool
    has_audio: bool
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    title: str | None = None

    @property
    def aspect_ratio(self) -> float | None:
        if not self.width or not self.height:
            return None
        return self.width / self.height

    @property
    def is_vertical(self) -> bool:
        ar = self.aspect_ratio
        return ar is not None and ar < 1.0


def ffmpeg_path() -> str:
    exe = shutil.which("ffmpeg")
    if not exe:
        raise FFmpegError(
            "ffmpeg was not found on PATH. Run `autoclip doctor` for install instructions.",
            command=["ffmpeg"],
        )
    return exe


def ffprobe_path() -> str:
    exe = shutil.which("ffprobe")
    if not exe:
        raise FFmpegError(
            "ffprobe was not found on PATH. Run `autoclip doctor` for install instructions.",
            command=["ffprobe"],
        )
    return exe


# --------------------------------------------------------------------------
# Filtergraph escaping
# --------------------------------------------------------------------------

#: Characters that terminate or restructure a filtergraph if left unescaped.
_FILTER_SPECIALS = "\\'[],;:"


def escape_filter_path(path: Path | str) -> str:
    r"""Escape a filesystem path for use inside an ffmpeg filtergraph option.

    Filter option values pass through *two* unescaping rounds — once when the
    filtergraph is split into filters and options, once when a filter parses its
    own arguments — so each special character needs two backslashes. A single
    backslash produces the classic ``No option name near '/Users/...'`` error,
    because the drive-letter colon survives the first round and is then read as
    an option separator.

    Prefer :func:`relative_filter_workspace` for paths the user controls.
    Quoting and escaping interact badly around apostrophes, and a relative name
    has no special characters to escape in the first place.

    Preconditions:
        path is a filesystem path, not an already-escaped filtergraph fragment.
    """
    text = str(path).replace("\\", "/")
    out: list[str] = []
    for char in text:
        if char in _FILTER_SPECIALS:
            out.append("\\\\" + char)
        else:
            out.append(char)
    return "".join(out)


def escape_filter_value(value: str) -> str:
    """Escape a non-path filter option value (font names, style overrides)."""
    out: list[str] = []
    for char in value:
        if char in _FILTER_SPECIALS:
            out.append("\\" + char)
        else:
            out.append(char)
    return "".join(out)


# --------------------------------------------------------------------------
# Probing
# --------------------------------------------------------------------------


def probe(path: Path) -> MediaInfo:
    """Inspect a media file with ffprobe.

    Raises :class:`FFmpegError` if the file is unreadable or not media.
    """
    command = [
        ffprobe_path(),
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        *SAFE_INPUT_FLAGS,  # CLIPFORGE
        str(path),
    ]
    proc = subprocess.run(command, capture_output=True, text=True, check=False, encoding="utf-8")
    if proc.returncode != 0:
        raise FFmpegError(f"Could not read {path.name}.", command=command, stderr=proc.stderr or "")

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise FFmpegError(
            f"ffprobe returned unreadable output for {path.name}.", command=command
        ) from exc

    streams = data.get("streams", [])
    fmt = data.get("format", {})

    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)

    # Cover art in an audio file shows up as a video stream; a still image is
    # not something we can reframe, so don't count it as video.
    if video is not None and video.get("disposition", {}).get("attached_pic"):
        video = None

    info = MediaInfo(
        path=path,
        duration_s=float(fmt.get("duration") or 0.0),
        has_video=video is not None,
        has_audio=audio is not None,
        title=(fmt.get("tags") or {}).get("title"),
    )

    if video is not None:
        info.width = _as_int(video.get("width"))
        info.height = _as_int(video.get("height"))
        info.fps = _parse_fps(video.get("avg_frame_rate") or video.get("r_frame_rate"))
        info.video_codec = video.get("codec_name")
    if audio is not None:
        info.audio_codec = audio.get("codec_name")

    return info


def _as_int(value: object) -> int | None:
    try:
        return int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _parse_fps(rate: str | None) -> float | None:
    """Convert ffprobe's ``"30000/1001"`` rational frame rate to a float."""
    if not rate:
        return None
    try:
        if "/" in rate:
            num, den = rate.split("/", 1)
            denominator = float(den)
            return float(num) / denominator if denominator else None
        return float(rate)
    except (ValueError, ZeroDivisionError):
        return None


# --------------------------------------------------------------------------
# Running
# --------------------------------------------------------------------------


def relative_filter_workspace(subtitle_path: Path, fonts_dir: Path) -> tuple[Path, str, str]:
    """Stage subtitles and fonts so a filtergraph can reference them by bare name.

    Returns ``(working_directory, subtitle_name, fonts_name)``. Running ffmpeg
    from that directory lets the ``ass`` filter take ``filename=captions.ass``
    and ``fontsdir=fonts`` — names with no colons, separators, quotes, or
    spaces, which removes the whole escaping problem rather than trying to
    out-escape it.

    Paths passed as ordinary argv arguments (inputs, outputs) never need any of
    this; only filtergraph option values do.

    Preconditions:
        subtitle_path exists; fonts_dir exists and holds the bundled fonts.
    """
    import shutil

    workspace = subtitle_path.parent
    staged_subtitles = workspace / "captions.ass"
    if subtitle_path.resolve() != staged_subtitles.resolve():
        shutil.copyfile(subtitle_path, staged_subtitles)

    staged_fonts = workspace / "fonts"
    from .captions import own_font_dir  # CLIPFORGE 0.8.6: the owner's own fonts lie next to the bundled ones

    for folder in (f for f in (fonts_dir, own_font_dir()) if f.exists()):
        staged_fonts.mkdir(exist_ok=True)
        for font in folder.iterdir():
            if font.is_file() and font.suffix.lower() in (".ttf", ".otf", ".ttc"):
                target = staged_fonts / font.name
                if not target.exists():
                    shutil.copyfile(font, target)

    return workspace, staged_subtitles.name, staged_fonts.name


# CLIPFORGE (0.7.60): Windows refuses to start a program whose command line passes 32,767 characters
# ("[WinError 206] The filename or extension is too long"). A Short with many cuts, captions, icons and
# sound effects builds a filter graph longer than that, so every render failed. Long filter values are
# written to a file and ffmpeg reads them from there (``-/filter_complex file`` on FFmpeg 7 and later,
# ``-filter_complex_script file`` before), on every system, so it is tested where it is built.
FILTER_FILE_MIN_CHARS = 1000
_FILTER_OPTIONS = {
    # option: (form for FFmpeg 7+, form before 7)
    "-filter_complex": ("-/filter_complex", "-filter_complex_script"),
    "-lavfi": ("-/filter_complex", "-filter_complex_script"),
    "-vf": ("-/vf", "-filter_script:v"),
    "-filter:v": ("-/filter:v", "-filter_script:v"),
    "-af": ("-/af", "-filter_script:a"),
    "-filter:a": ("-/filter:a", "-filter_script:a"),
}
_MAJOR: int | None = None


def ffmpeg_major_version() -> int:
    """The installed FFmpeg's major version (a dated git build counts as newer than any release)."""
    global _MAJOR
    if _MAJOR is None:
        try:
            out = subprocess.run([ffmpeg_path(), "-hide_banner", "-version"], capture_output=True, text=True,
                                 timeout=30, check=False).stdout
        except (OSError, subprocess.SubprocessError, FFmpegError):
            out = ""
        first = out.splitlines()[0] if out else ""
        m = re.search(r"version\s+n?(\d+)\.(\d+)", first)
        if m:
            _MAJOR = int(m.group(1))
        elif re.search(r"version\s+(N-|20\d\d-)", first):
            _MAJOR = 99
        else:
            _MAJOR = 6
    return _MAJOR


def externalise_long_filters(args: Sequence[str], folder: Path) -> list[str]:
    """Move filter values longer than FILTER_FILE_MIN_CHARS into files in ``folder``."""
    out = list(args)
    new = None
    for i in range(len(out) - 1):
        forms = _FILTER_OPTIONS.get(out[i])
        if forms is None or len(out[i + 1]) < FILTER_FILE_MIN_CHARS:
            continue
        if new is None:
            new = ffmpeg_major_version() >= 7
        folder.mkdir(parents=True, exist_ok=True)
        script = folder / f"filter_{i}.txt"
        script.write_text(out[i + 1], encoding="utf-8")
        out[i] = forms[0] if new else forms[1]
        out[i + 1] = str(script.resolve())
    return out


#: CLIPFORGE 0.7.15: run FFmpeg below normal priority so the PC stays responsive while a clip renders
#: (it used to take every core at normal priority and the whole desktop stuttered). The render is
#: just as fast when nothing else needs the processor. Set from config.ffmpeg_low_priority.
LOW_PRIORITY = True


def _priority_kwargs() -> dict:
    if not LOW_PRIORITY:
        return {}
    if sys.platform == "win32":
        return {"creationflags": getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)}
    return {"preexec_fn": _lower_priority}


def _lower_priority() -> None:  # pragma: no cover - runs in the child process
    try:
        os.nice(5)
    except OSError:
        pass


def run(
    args: Sequence[str],
    *,
    total_duration_s: float | None = None,
    on_progress: ProgressCallback | None = None,
    cancelled: Callable[[], bool] | None = None,
    cwd: Path | None = None,
) -> None:
    """Run ffmpeg, optionally reporting progress as a 0..1 fraction.

    ``args`` excludes the executable name and the flags this function supplies
    (``-hide_banner``, ``-y``, ``-nostdin``, and the progress plumbing).

    Preconditions:
        total_duration_s is the expected output duration when on_progress is set;
        without it progress cannot be computed and the callback is never invoked.
    """
    command = [
        ffmpeg_path(),
        "-hide_banner",
        "-nostdin",
        "-y",
        "-loglevel",
        "error",
    ]
    if on_progress and total_duration_s:
        command += ["-progress", "pipe:1", "-nostats"]
    scripts = Path(tempfile.mkdtemp(prefix="cf-filters-"))
    command += externalise_long_filters(args, scripts)

    log.debug("ffmpeg %s", " ".join(command[1:]))
    try:
        _run_command(command, total_duration_s=total_duration_s, on_progress=on_progress,
                     cancelled=cancelled, cwd=cwd)
    finally:
        shutil.rmtree(scripts, ignore_errors=True)


def _run_command(command: list[str], *, total_duration_s, on_progress, cancelled, cwd) -> None:

    pumping = bool(on_progress and total_duration_s)
    proc = subprocess.Popen(
        command,
        # stdout only carries the progress lines; nothing else is read from it.
        stdout=subprocess.PIPE if pumping else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=str(cwd) if cwd else None,
        **_priority_kwargs(),
    )
    # CLIPFORGE: read ffmpeg's messages while it runs (see "Never leave a pipe unread" above); the last
    # lines are kept for the error message.
    messages: deque[str] = deque(maxlen=400)
    reader = threading.Thread(target=_collect, args=(proc.stderr, messages), name="ffmpeg-messages", daemon=True)
    reader.start()

    try:
        if on_progress and total_duration_s and proc.stdout is not None:
            try:
                _pump_progress(proc, total_duration_s, on_progress, cancelled)
            except Stalled as exc:
                proc.wait()
                reader.join(timeout=10)
                raise FFmpegError(str(exc), command=command, stderr="".join(messages)) from None
        elif cancelled is not None:
            _wait_cancellable(proc, cancelled)
        proc.wait()
    except BaseException:
        proc.kill()
        proc.wait()
        raise
    finally:
        reader.join(timeout=10)
        for pipe in (proc.stdout, proc.stderr):
            if pipe is not None:
                pipe.close()
    stderr = "".join(messages)

    if proc.returncode != 0:
        raise FFmpegError(
            f"ffmpeg exited with code {proc.returncode}.",
            command=command,
            stderr=stderr or "",
        )

    if on_progress:
        on_progress(1.0)


class Cancelled(RuntimeError):
    """Raised when a cancellation predicate returns True mid-render."""


#: CLIPFORGE: with ``-progress`` ffmpeg writes a progress block about every half second while it works.
#: None for this long means it is stuck: it is stopped and the step fails with a message (and can be
#: retried) instead of waiting forever.
STALL_SECONDS = 600.0


class Stalled(RuntimeError):
    """ffmpeg stopped reporting progress for STALL_SECONDS."""


def _collect(stream, lines: deque[str]) -> None:
    """Read a pipe to the end, keeping its last lines (the deque's maxlen)."""
    try:
        for line in stream:
            lines.append(line)
    except (OSError, ValueError):  # the pipe was closed under us (process killed)
        pass


def _pump_progress(
    proc: subprocess.Popen[str],
    total_duration_s: float,
    on_progress: ProgressCallback,
    cancelled: Callable[[], bool] | None,
) -> None:
    assert proc.stdout is not None
    last_line = time.monotonic()
    stopped: list[str] = []  # why the watchdog stopped ffmpeg

    def watch() -> None:
        # CLIPFORGE: also stops a stuck ffmpeg (no progress line at all) and notices a cancel while no line
        # arrives; a computer that slept meanwhile doesn't count as ffmpeg being stuck.
        nonlocal last_line
        tick = time.monotonic()
        while proc.poll() is None:
            time.sleep(2)
            now = time.monotonic()
            if now - tick > 60:
                last_line = now
            tick = now
            if cancelled is not None and cancelled():
                stopped.append("cancelled")
            elif now - last_line > STALL_SECONDS:
                stopped.append("stalled")
            if stopped:
                proc.kill()
                return

    threading.Thread(target=watch, name="ffmpeg-watchdog", daemon=True).start()
    for line in proc.stdout:
        last_line = time.monotonic()
        if cancelled is not None and cancelled():
            proc.kill()
            raise Cancelled("Render cancelled.")

        key, _, value = line.strip().partition("=")
        # out_time_us is microseconds; older builds emit out_time_ms which is
        # *also* microseconds despite the name. Handle both identically.
        if key in ("out_time_us", "out_time_ms"):
            try:
                elapsed = int(value) / 1_000_000
            except ValueError:
                continue
            on_progress(max(0.0, min(1.0, elapsed / total_duration_s)))
        elif key == "progress" and value == "end":
            on_progress(1.0)
    if stopped and stopped[0] == "cancelled":
        raise Cancelled("Render cancelled.")
    if stopped:
        raise Stalled(f"ffmpeg stopped making progress for {STALL_SECONDS / 60:.0f} minutes, so it was stopped. "
                      "Press Retry; if it happens again, the video file may be damaged.")


def _wait_cancellable(proc: subprocess.Popen[str], cancelled: Callable[[], bool]) -> None:
    while True:
        try:
            proc.wait(timeout=0.5)
            return
        except subprocess.TimeoutExpired:
            if cancelled():
                proc.kill()
                raise Cancelled("Render cancelled.") from None
