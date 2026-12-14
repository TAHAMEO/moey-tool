"""Smart preparation: keep the original picture when it is already edit-ready (0.7.0).

The classic preparation (``ffmpeg_tools.make_mezzanine``) re-encodes every source into an edit copy
(H.264, constant frame rate, at most 1080 on the short side) before anything else runs. That pass is
the slowest step of a project, and it is also the first of two lossy encodes every Short goes
through. Measured on a 1080p clip (docs/TEST_RESULTS.md, 0.7.0): rendering a Short straight from the
original picture had 35–38% less distortion (1 − SSIM) than rendering it from the re-encoded copy,
and the copy took ~0.1 s instead of ~19 s.

So when the original video stream already is what the edit copy would be — H.264, 8-bit 4:2:0,
progressive, constant frame rate up to 60 fps, square pixels, not rotated, at most 1080 on the short
side — :func:`prepare_copy` *copies* it into the edit copy (only the audio is re-encoded, to the same
AAC the classic copy has). Everything else is prepared the classic way, unchanged.

Safety stays as before: a copied stream is decoded once, in full, by our own FFmpeg while it makes
the analysis proxy and the speech audio, and any decode error FFmpeg reports on the way (it would
otherwise conceal the damage and carry on) stops the copy — so a damaged or hostile stream never
reaches OpenCV, MediaPipe or the renderer; it is re-encoded the classic way instead. Settings → Clips → "Keep the original picture" ("prepare_mode") switches
between the two.
"""

from __future__ import annotations

import itertools
import json
import logging
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..vendor.autoclip import ffmpeg as vff
from . import ffmpeg_tools
from .ffmpeg_tools import ASR_RATE, MAX_MEZZANINE_FPS, SAFE_INPUT, MediaError, ProbeResult

log = logging.getLogger(__name__)

#: Video formats copied as they are (the same the classic copy produces).
COPY_CODECS = ("h264",)
COPY_PIX_FMTS = ("yuv420p",)
COPY_PROFILES = ("baseline", "constrained baseline", "main", "high")
#: Frame timestamps may wander this share of one frame and still count as constant frame rate.
CFR_TOLERANCE = 0.25
#: Packets checked for a constant frame rate (about 20 s at 30 fps).
CFR_SAMPLE_PACKETS = 600


@dataclass
class CopyCheck:
    ok: bool
    reason: str

    def __bool__(self) -> bool:  # pragma: no cover - convenience
        return self.ok


def _ffprobe(args: list[str], *, timeout: float = 120) -> dict:
    proc = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", *args], check=False,
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if proc.returncode != 0:
        return {}
    try:
        return json.loads(proc.stdout or "{}")
    except json.JSONDecodeError:
        return {}


def _rate(value: str | None) -> float | None:
    num, _, den = (value or "0/0").partition("/")
    try:
        rate = float(num) / float(den or 1)
    except (ValueError, ZeroDivisionError):
        return None
    return rate if rate > 0 else None


def video_details(src: Path) -> dict:
    """The first real video stream's details the copy decision needs (empty when unreadable)."""
    data = _ffprobe(["-show_streams", "-select_streams", "v", *SAFE_INPUT, str(src)])
    for stream in data.get("streams", []):
        if (stream.get("disposition") or {}).get("attached_pic", 0) == 0:
            return stream
    return {}


def frame_rate_is_constant(src: Path, fps: float, *, packets: int = CFR_SAMPLE_PACKETS) -> bool:
    """True when the first ``packets`` video frames are evenly spaced (phones often record a
    variable frame rate, which the classic copy evens out)."""
    data = _ffprobe(["-select_streams", "v:0", "-show_entries", "packet=pts_time", "-read_intervals",
                     f"%+#{packets}", *SAFE_INPUT, str(src)])
    times = sorted(float(p["pts_time"]) for p in data.get("packets", []) if p.get("pts_time") not in (None, "N/A"))
    # Packets come in decoding order: with B-frames the last few presented frames of the sample are
    # still to come, so the tail of the sorted times has gaps that are not in the video.
    times = times[:-16] if len(times) > 40 else times
    if len(times) < 10:
        return False
    step = 1.0 / fps
    gaps = [b - a for a, b in itertools.pairwise(times)]
    return all(abs(gap - step) <= CFR_TOLERANCE * step for gap in gaps)


def can_copy(src: Path, info: ProbeResult, *, max_short: int = 1080) -> CopyCheck:
    """Whether the original video stream can be the edit copy as it is (and why not)."""
    if not info.has_video:
        return CopyCheck(False, "no video")
    if not info.has_audio:
        return CopyCheck(False, "no audio")
    if (info.video_codec or "") not in COPY_CODECS:
        return CopyCheck(False, f"video is {info.video_codec or 'unknown'}, not H.264")
    if info.rotation % 360:
        return CopyCheck(False, "the video is rotated")
    if not (info.width and info.height) or info.width % 2 or info.height % 2:
        return CopyCheck(False, "odd picture size")
    if min(info.width, info.height) > max_short:
        return CopyCheck(False, f"larger than {max_short}p")
    stream = video_details(src)
    if not stream:
        return CopyCheck(False, "video details unreadable")
    if stream.get("pix_fmt") not in COPY_PIX_FMTS:
        return CopyCheck(False, f"pixel format {stream.get('pix_fmt')}")
    if str(stream.get("profile", "")).lower() not in COPY_PROFILES:
        return CopyCheck(False, f"H.264 profile {stream.get('profile')}")
    if stream.get("field_order") not in (None, "", "progressive", "unknown"):
        return CopyCheck(False, "interlaced")
    sar = stream.get("sample_aspect_ratio") or "1:1"
    if sar not in ("1:1", "0:1", "N/A"):
        return CopyCheck(False, f"non-square pixels ({sar})")
    avg, real = _rate(stream.get("avg_frame_rate")), _rate(stream.get("r_frame_rate"))
    if not avg or not real or avg < 12 or avg > MAX_MEZZANINE_FPS + 0.5:
        return CopyCheck(False, "frame rate outside 12–60 fps")
    if abs(avg - real) > 0.005 * real or not frame_rate_is_constant(src, real):
        return CopyCheck(False, "variable frame rate")
    return CopyCheck(True, f"H.264, constant frame rate, up to {max_short}p")


def copy_mezzanine(src: Path, dest: Path, info: ProbeResult, *, cancelled=None) -> ProbeResult:
    """The edit copy with the original video stream copied (audio re-encoded as in the classic copy).
    Raises :class:`MediaError` when the result does not match the original."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_tools.run([*SAFE_INPUT, "-i", str(src), "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
                      "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-avoid_negative_ts", "make_zero",
                      "-movflags", "+faststart", "-map_metadata", "-1", "-sn", "-dn", str(dest)],
                     duration_s=info.duration_s, cancelled=cancelled)
    out = ffmpeg_tools.probe(dest)
    if (not out.has_video or not out.has_audio or out.width != info.width or out.height != info.height
            or abs(out.duration_s - info.duration_s) > 0.5 or not out.fps or abs(out.fps - (info.fps or 0)) > 0.05):
        raise MediaError("The copied video does not match the original.", code="copy_mismatch")
    return out


#: FFmpeg messages that mean the picture or sound did not decode cleanly.
DECODE_ERRORS = ("error while decoding", "corrupt decoded frame", "invalid data found", "concealing",
                 "decode_slice_header error", "missing reference picture", "illegal", "error processing packet")


def proxy_and_audio(src: Path, proxy: Path | None, asr: Path, duration_s: float, *, on_progress=None,
                    cancelled=None) -> None:
    """The analysis proxy (as ``make_proxy``) and the speech audio (as ``extract_asr_audio``) from one
    full decode of ``src``. Raises :class:`MediaError` if FFmpeg reports any decode error on the way
    (FFmpeg itself conceals damaged frames and carries on, so its messages are read)."""
    asr.parent.mkdir(parents=True, exist_ok=True)
    args = [vff.ffmpeg_path(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-progress", "pipe:1",
            "-nostats", *SAFE_INPUT, "-i", str(src)]
    if proxy is not None:
        proxy.parent.mkdir(parents=True, exist_ok=True)
        args += ["-map", "0:v:0", "-an", "-vf", "scale=640:-2:flags=bilinear,fps=10", "-c:v", "libx264",
                 "-preset", "ultrafast", "-crf", "28", "-g", "20", str(proxy)]
    args += ["-map", "0:a:0", "-vn", "-ac", "1", "-ar", str(ASR_RATE), "-c:a", "pcm_s16le", str(asr)]
    with tempfile.TemporaryFile(mode="w+", encoding="utf-8", errors="replace") as messages:
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=messages, text=True, encoding="utf-8",
                                errors="replace")
        try:
            for line in proc.stdout:  # progress lines, about twice a second
                if cancelled is not None and cancelled():
                    proc.kill()
                    raise vff.Cancelled("Cancelled")
                key, _, value = line.strip().partition("=")
                if key == "out_time_us" and on_progress and duration_s and value.isdigit():
                    on_progress(min(1.0, int(value) / 1e6 / duration_s))
            proc.wait()
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        finally:
            if proc.stdout is not None:
                proc.stdout.close()
        messages.seek(0)
        text = messages.read()
    if proc.returncode != 0:
        raise MediaError(f"FFmpeg failed while checking the video: {text[-800:]}", code="ffmpeg")
    damaged = [line for line in text.splitlines() if any(e in line.lower() for e in DECODE_ERRORS)]
    if damaged:
        raise MediaError(f"The video does not decode cleanly: {damaged[0][:300]}", code="decode_errors")
    if on_progress:
        on_progress(1.0)


def prepare_copy(src: Path, mez: Path, proxy: Path | None, asr: Path, info: ProbeResult, *, on_progress=None,
                 cancelled=None) -> ProbeResult:
    """Copy-prepare ``src``: edit copy, proxy and speech audio. Raises :class:`MediaError` (the caller
    then prepares the classic way) if the copy or the checking decode fails."""
    out = copy_mezzanine(src, mez, info, cancelled=cancelled)
    if on_progress:
        on_progress(0.1)
    proxy_and_audio(src, proxy, asr, info.duration_s, cancelled=cancelled,
                    on_progress=(lambda f: on_progress(0.1 + 0.9 * f)) if on_progress else None)
    return out
