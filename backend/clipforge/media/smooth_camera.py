"""Smooth camera: move the 9:16 crop by fractions of a pixel (0.7.0).

FFmpeg's ``crop`` filter can only place its window on whole pixels — on 4:2:0 video, on even pixels.
A slow pan of the 607-pixel window (0.4 source pixel per frame) therefore stands still for several
frames and then jumps 2 pixels, which the 1080-wide output enlarges to ~3.6 pixels: the picture
"stutters". Measured on a 5 s pan (docs/TEST_RESULTS.md, 0.7.0): 77% of the frames did not move at
all and the largest jump was 3.7 output pixels; the spread of the per-frame movement was 1.40 px.

Here the window is cropped a few pixels wider on even pixels, and the remaining fraction is moved
by ``perspective`` (cubic interpolation), frame by frame: 0% still frames, largest step 0.79 px,
spread 0.027 px (98% less), for ~60% more work in the crop step of moving shots only.

Both filters must agree on which frame they are on. ``crop`` counts frames from 0 (``n``);
``perspective`` counts its own frames (``in``) — from 1 in the FFmpeg versions tested. Because that
is an implementation detail, :func:`perspective_frame_offset` measures it once with a tiny test
render (as the graphics card is tested before use) and smooth camera is simply not used if neither
reading lines up. Static shots, fitted (blurred-fill) windows and motion-interpolated renders keep
the classic crop.
"""

from __future__ import annotations

import functools
import logging
import subprocess

import numpy as np

from ..vendor.autoclip import ffmpeg as vff
from ..vendor.autoclip.reframe.croppath import CropKeyframe, CropSegment, decimate

log = logging.getLogger(__name__)

#: Extra pixels cropped around the window, so the fraction can be moved inside it.
MARGIN_PX = 4


def _piecewise(values: list[tuple[float, float]], time: str) -> str:
    """A piecewise-linear expression over keyframes ``(t, value)`` at time expression ``time``
    (the same shape as ``croppath.axis_expression``, with a time other than ``t``)."""
    if len(values) == 1:
        return str(values[0][1])
    expression = str(values[-1][1])
    for (t0, v0), (t1, v1) in zip(reversed(values[:-1]), reversed(values[1:]), strict=True):
        span = t1 - t0
        if span <= 0:
            continue
        slope = round((v1 - v0) / span, 6)
        expression = f"if(lt({time},{t1}),({v0}+{slope}*({time}-{t0})),{expression})"
    return expression


def _axis(keyframes: list[CropKeyframe], axis: str, *, offset_s: float, size: int, window: int, source: int,
          fps: float, frame_offset: int) -> tuple[str, str]:
    """(crop position on even pixels, the fraction left over) for one axis."""
    values = [(round(k.t - offset_s, 4), round(getattr(k, axis), 2)) for k in keyframes]
    limit = max(0, source - window)
    at_crop = _piecewise(values, f"(n/{fps:.6f})")
    at_persp = _piecewise(values, f"((in-{frame_offset})/{fps:.6f})")
    crop = f"clip(trunc(({at_crop})/2)*2,0,{limit})"
    fraction = f"(({at_persp})-clip(trunc(({at_persp})/2)*2,0,{limit}))"
    return crop, fraction


def smooth_crop_filter(segment: CropSegment, *, fps: float, source_width: int, source_height: int,
                       frame_offset: int, relative: bool = True) -> str | None:
    """``crop`` (even pixels, slightly wider) + ``perspective`` (the fraction) for a moving segment,
    to be used right after an ``fps`` filter (frames counted at ``fps``). ``None`` for a static
    segment or when the window already fills the source (nothing to move)."""
    if segment.is_static or len(segment.keyframes) <= 1:
        return None
    width, height = segment.width, segment.height
    win_w = min(width + MARGIN_PX, source_width - source_width % 2)
    win_h = min(height + MARGIN_PX, source_height - source_height % 2)
    if win_w < width or win_h < height:
        return None
    offset = segment.start_s if relative else 0.0
    frames = decimate(segment.keyframes)
    cx, fx = _axis(frames, "x", offset_s=offset, size=width, window=win_w, source=source_width, fps=fps,
                   frame_offset=frame_offset)
    cy, fy = _axis(frames, "y", offset_s=offset, size=height, window=win_h, source=source_height, fps=fps,
                   frame_offset=frame_offset)
    crop = f"crop=w={win_w}:h={win_h}:x='{cx}':y='{cy}'"
    x0, y0, x1, y1 = fx, fy, f"{fx}+{width}", f"{fy}+{height}"
    corners = {"x0": x0, "y0": y0, "x1": x1, "y1": y0, "x2": x0, "y2": y1, "x3": x1, "y3": y1}
    persp = "perspective=" + ":".join(f"{k}='{v}'" for k, v in corners.items()) + ":interpolation=cubic:eval=frame"
    # perspective keeps its input size (win_w x win_h); the caller scales to the output anyway, and the
    # four corners above make exactly width x height source pixels fill it.
    return f"{crop},{persp}".replace(",", "\\,").replace("\\,perspective", ",perspective")


def _frames(graph: str, *, width: int, height: int, count: int) -> np.ndarray | None:
    cmd = [vff.ffmpeg_path(), "-hide_banner", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i",
           "testsrc2=s=320x180:r=30:d=1.2", "-vf", f"format=gray,{graph}", "-frames:v", str(count),
           "-f", "rawvideo", "-pix_fmt", "gray", "pipe:1"]
    try:
        proc = subprocess.run(cmd, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or len(proc.stdout) != width * height * count:
        return None
    return np.frombuffer(proc.stdout, np.uint8).reshape(count, height, width).astype(np.float32)


@functools.lru_cache(maxsize=1)
def perspective_frame_offset() -> int | None:
    """Which frame number ``perspective`` gives the first frame (0 or 1), measured with a 30-frame
    test pan of exactly 1 pixel a frame (odd positions need the fraction, so a wrong frame number
    shows as a 1-pixel error on every other frame); ``None`` when smooth camera cannot be used with
    this FFmpeg."""
    count, w, h = 30, 100, 176
    reference = _frames(f"fps=30,crop={w}:{h}:x='n':y=2", width=w, height=h, count=count)
    if reference is None:
        return None
    segment = CropSegment(start_s=0.0, end_s=1.0, width=w, height=h,
                          keyframes=[CropKeyframe(0.0, 0.0, 2.0), CropKeyframe(1.0, 30.0, 2.0)])
    best: tuple[float, int] | None = None
    for offset in (1, 0):
        graph = smooth_crop_filter(segment, fps=30, source_width=320, source_height=180, frame_offset=offset)
        frames = _frames(f"fps=30,{graph},scale={w}:{h}:flags=bicubic", width=w, height=h, count=count)
        if frames is None:
            continue
        error = float(np.abs(frames[:, 4:-4, 4:-4] - reference[:, 4:-4, 4:-4]).mean())
        if best is None or error < best[0]:
            best = (error, offset)
    if best is None or best[0] > 2.5:
        log.warning("Smooth camera is not used with this FFmpeg (test pan did not line up: %s)", best)
        return None
    log.info("Smooth camera ready (perspective frame offset %d, test error %.2f)", best[1], best[0])
    return best[1]
