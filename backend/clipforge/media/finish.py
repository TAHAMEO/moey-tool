"""Picture finishing (0.8.1): a dark clip brightened, a grainy clip lightly cleaned, an enlarged picture
sharpened. Each is measured first and applied only when the clip needs it.

**Measured first.** A few frames spread over the clip (``SAMPLES``, at full size, after the colour
conversion of media/colour.py so an HDR video is judged as it will look) give its brightness levels and its
grain:

* **Dark** footage: dark on average (mean below ``DARK_MEAN``) *and* with nothing bright in it (even its
  brightest parts, the 99.5th percentile, below ``DARK_WHITE``). It is brightened as a camera's exposure
  would (``lutyuv``: brightness and colour scaled together, black kept black) until its brightest parts
  reach ``TARGET_WHITE``, by at most ``MAX_GAIN``. A night scene or a stage with bright lights in it is dark
  on purpose and is left as it is (its highlights are bright).
* **Grain** (noise): measured on the flat half of each frame (Immerkær's estimate), where texture and edges
  do not count. At ``GRAIN_SIGMA`` or more the clip is cleaned (``hqdn3d`` at its standard strengths,
  ``DENOISE``); compressed video from phones and cameras measures well below it. On grainy copies of three
  videos, the standard strengths brought the Short closest to the clean original (lighter ones less), and
  the Short came out a sixth to three quarters smaller: grain costs bits.
* **Sharpening**: when the Short's frame is the clip's picture enlarged by ``SHARPEN_FROM`` or more (a
  9:16 crop of a 16:9 video always is), an unsharp mask on the brightness only is applied after the
  enlargement, on the 3x3 neighbourhood (``SHARPEN``), or on the 5x5 one from ``SHARPEN_MORE_FROM`` (the
  more a picture is enlarged, the wider the blur to undo). Measured on frames made smaller and enlarged back:
  the detail comes back towards the original's without going past it, and the picture moves no further from
  the original (SSIM). FFmpeg's contrast-adaptive sharpening (``cas``) was measured too: at any strength it
  went past the original's detail and moved the picture further from it, so it is not used.

Numbers: docs/TEST_RESULTS.md (0.8.1, part D). Settings → Clips → "Finish the picture" (``finish_picture``,
on). Anything that fails to measure leaves the picture as it is, and the job log says why.
"""

from __future__ import annotations

import logging
import math
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from ..vendor.autoclip import ffmpeg as vff
from . import ffmpeg_tools

log = logging.getLogger(__name__)

#: Frames measured, spread over the clip's kept parts.
SAMPLES = 6
#: Dark: mean luma below this (8-bit video levels, black 16, white 235) ...
DARK_MEAN = 85.0
#: ... and even its brightest parts (99.5th percentile) below this.
DARK_WHITE = 170.0
#: A dark clip's brightest parts are brought to this level ...
TARGET_WHITE = 220.0
#: ... by at most this gain (noise and blocking come up with the picture).
MAX_GAIN = 2.0
#: Below this gain the clip is left as it is (too small a change to matter).
MIN_GAIN = 1.1
#: Grain (noise sigma, 8-bit levels) from which the clip is cleaned, and how.
GRAIN_SIGMA = 2.5
DENOISE = "hqdn3d=4:3:6:4.5"
#: The enlargement from which the Short is sharpened, and how (luma only) ...
SHARPEN_FROM = 1.3
SHARPEN = "unsharp=3:3:0.6:3:3:0"
#: ... and from which it is sharpened on a wider neighbourhood (a 1080p video cropped to 9:16: 1.78x).
SHARPEN_MORE_FROM = 1.7
SHARPEN_MORE = "unsharp=5:5:0.7:5:5:0"

_KERNEL = np.array([[1.0, -2.0, 1.0], [-2.0, 4.0, -2.0], [1.0, -2.0, 1.0]])
_SOBEL_X = np.array([[-1.0, 0.0, 1.0], [-2.0, 0.0, 2.0], [-1.0, 0.0, 1.0]])


@dataclass
class Finish:
    """What one clip's picture needs. ``filters()`` is the chain for the whole picture (before cropping);
    ``sharpen`` is applied by the render after enlarging."""

    measured: bool = False
    mean: float | None = None
    white: float | None = None
    grain: float | None = None
    gain: float | None = None
    denoise: bool = False
    full_range: bool = False
    reason: str | None = None
    seconds: float = 0.0

    def filters(self) -> str | None:
        chain = []
        if self.denoise:
            chain.append(DENOISE)
        if self.gain:
            chain.append(brighten_filter(self.gain, full_range=self.full_range))
        return ",".join(["format=yuv420p", *chain]) if chain else None

    def to_dict(self) -> dict:
        return {"measured": self.measured, "mean": _round(self.mean), "white": _round(self.white),
                "grain": _round(self.grain, 2), "brightened": _round(self.gain, 2), "denoised": self.denoise,
                "reason": self.reason, "seconds": round(self.seconds, 2)}


def _round(value: float | None, digits: int = 1) -> float | None:
    return None if value is None else round(value, digits)


def full_range(color_range: str | None, pix_fmt: str | None) -> bool:
    """Whether the picture is still full range (0-255) after ``format=yuv420p``, where the measurement and
    ``filters()`` start: only a yuv420p video marked full range is. FFmpeg brings any other full-range video
    (yuvj420p, 10-bit) to video levels (16-235) in that conversion."""
    return color_range == "pc" and pix_fmt == "yuv420p"


def brighten_filter(gain: float, *, full_range: bool = False) -> str:
    """Brightness and colour scaled together around black and grey, as a longer exposure would."""
    black, top, chroma_low, chroma_high = (0, 255, 0, 255) if full_range else (16, 235, 16, 240)
    y = f"clip({black}+(val-{black})*{gain:.3f}\\,{black}\\,{top})"
    c = f"clip(128+(val-128)*{gain:.3f}\\,{chroma_low}\\,{chroma_high})"
    return f"lutyuv=y='{y}':u='{c}':v='{c}'"


def sharpen_filter(enlarged: float) -> str | None:
    """The sharpening after a picture enlarged by ``enlarged`` times (None below SHARPEN_FROM, or if this
    FFmpeg lacks unsharp)."""
    if enlarged < SHARPEN_FROM or not ffmpeg_tools.has_filters("unsharp"):
        return None
    return SHARPEN_MORE if enlarged >= SHARPEN_MORE_FROM else SHARPEN


def _conv3(image: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    h, w = image.shape
    out = np.zeros((h - 2, w - 2))
    for dy in range(3):
        for dx in range(3):
            if kernel[dy, dx]:
                out += kernel[dy, dx] * image[dy: dy + h - 2, dx: dx + w - 2]
    return out


def grain_sigma(luma: np.ndarray) -> float | None:
    """Noise sigma (8-bit levels) of one frame's luma: Immerkær's fast estimate (1996), on the flatter half
    of the frame and away from black and white, where noise cannot show."""
    image = luma.astype(np.float64)
    gradient = np.hypot(_conv3(image, _SOBEL_X), _conv3(image, _SOBEL_X.T))
    laplace = np.abs(_conv3(image, _KERNEL))
    inner = image[1:-1, 1:-1]
    # <=: in a frame mostly perfectly flat (graphics, a plain wall) the median edge strength is 0.
    use = (gradient <= np.percentile(gradient, 50)) & (inner > 20) & (inner < 230)
    if use.sum() < 1000:
        return None
    return float(math.sqrt(math.pi / 2) * laplace[use].mean() / 6)


def _frame(video: Path, at: float, chain: str, cancelled=None) -> np.ndarray | None:
    """The luma of the frame at ``at`` (source seconds) after ``chain``, at full size, as 8-bit levels. A
    PGM image carries its own size, so a rotated phone video is read the way it plays."""
    if cancelled is not None and cancelled():
        raise vff.Cancelled("Cancelled")
    proc = subprocess.run([vff.ffmpeg_path(), "-hide_banner", "-nostats", "-v", "error", "-nostdin",
                           "-ss", f"{at:.3f}", "-i", str(video), "-map", "0:v:0", "-frames:v", "1", "-vf", chain,
                           "-c:v", "pgm", "-f", "image2pipe", "pipe:1"], capture_output=True, check=False, timeout=120)
    return _pgm(proc.stdout) if proc.returncode == 0 else None


def _pgm(data: bytes) -> np.ndarray | None:
    """An 8-bit binary PGM (P5) image as an array (its pixels are its last width x height bytes: a dark
    first pixel can look like the header's white space)."""
    head = data[:64].split()
    if len(head) < 4 or head[0] != b"P5" or head[3] != b"255":
        return None
    width, height = int(head[1]), int(head[2])
    if width <= 0 or height <= 0 or len(data) < width * height + 8:
        return None
    return np.frombuffer(data[len(data) - width * height:], np.uint8).reshape(height, width)


def sample_times(keep: list[tuple[float, float]], count: int = SAMPLES) -> list[float]:
    """``count`` source times spread evenly over the kept parts (each at the middle of its share)."""
    total = sum(b - a for a, b in keep)
    if total <= 0:
        return []
    times = []
    for k in range(count):
        target = (k + 0.5) * total / count
        for a, b in keep:
            if target <= b - a:
                times.append(a + target)
                break
            target -= b - a
    return times


def measure(video: Path, keep: list[tuple[float, float]], *, colour_filter: str | None = None,
            full_range: bool = False, cancelled=None) -> Finish:
    """Measure the clip's picture (``keep``: its kept parts, in source seconds). Never raises but for a
    cancel: a picture that can't be measured is left as it is."""
    started = time.perf_counter()
    finish = Finish(full_range=full_range)
    try:
        chain = ",".join(filter(None, [colour_filter, "format=yuv420p", "extractplanes=y"]))
        with ThreadPoolExecutor(max_workers=3) as pool:  # each grab is one short, mostly single-threaded decode
            grabbed = list(pool.map(lambda t: _frame(video, t, chain, cancelled), sample_times(keep)))
        frames = [f for f in grabbed if f is not None]
        if not frames:
            finish.reason = "no frame could be read"
            return finish
        levels = np.concatenate([f.ravel() for f in frames])
        finish.mean = float(levels.mean())
        finish.white = float(np.percentile(levels, 99.5))
        grains = [g for g in (grain_sigma(f) for f in frames) if g is not None]
        finish.grain = float(np.median(grains)) if grains else None
        finish.measured = True
        black = 0.0 if full_range else 16.0
        if finish.mean < DARK_MEAN and finish.white < DARK_WHITE and finish.white > black + 8:
            gain = min(MAX_GAIN, (TARGET_WHITE - black) / (finish.white - black))
            finish.gain = gain if gain >= MIN_GAIN else None
        finish.denoise = finish.grain is not None and finish.grain >= GRAIN_SIGMA
        lacking = [name for name, needed in (("hqdn3d", finish.denoise), ("lutyuv", finish.gain))
                   if needed and not ffmpeg_tools.has_filters(name)]
        if lacking:  # an older or trimmed FFmpeg: that step is left out
            finish.denoise = finish.denoise and "hqdn3d" not in lacking
            finish.gain = None if "lutyuv" in lacking else finish.gain
            finish.reason = f"this FFmpeg lacks {' and '.join(lacking)}"
        return finish
    except vff.Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - a picture that can't be measured is left as it is
        log.warning("Measuring the picture of %s failed (%s); left as it is", video.name, exc)
        finish.reason = f"failed: {str(exc)[:200]}"
        return finish
    finally:
        finish.seconds = time.perf_counter() - started
