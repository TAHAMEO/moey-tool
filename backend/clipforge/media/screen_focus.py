"""Screen recordings and slides in a vertical video (0.8.3): the camera goes to where things happen.

A wide screen shown whole is a third of a phone's height, and its letters cannot be read. So the whole screen is
shown first (the viewer sees what it is), then a square cut-out around the part that changes (typing, a window,
a new line on a slide) fills more than half of the height; when the action moves, the camera follows, and when it
is everywhere or nowhere, the whole screen is back. Only for shots without a face, that are kept whole anyway.
"""

from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np

LOOKS_PER_S, WIDTH = 4, 320
OPENING_S = 2.2            # the whole screen first
HOLD_S = 3.2               # no view is shorter than this
STAY_S = 6.0               # how long a place stays interesting after the last change there
SMALLEST, ROOM = 0.56, 1.45   # the cut-out's side: share of the height at least; room around what changes
CHANGED, EVERYWHERE = 14, 0.30


def activity(frames: list[np.ndarray]) -> list[tuple[float, float, float, float] | None]:
    """Per look: the box (x0, y0, x1, y1, shares of the frame) that changed since the look before; None: nothing, or
    everything (a new slide)."""
    out: list = [None]
    for a, b in itertools.pairwise(frames):
        diff = np.abs(a.astype(np.int16) - b.astype(np.int16)) > CHANGED
        share = float(diff.mean())
        if share < 0.00012 or share > EVERYWHERE:
            out.append(None)
            continue
        ys, xs = np.nonzero(diff)
        h, w = diff.shape
        # a few stray pixels (compression) do not stretch the box
        x0, x1 = np.percentile(xs, (4, 96))
        y0, y1 = np.percentile(ys, (4, 96))
        out.append((x0 / w, y0 / h, (x1 + 1) / w, (y1 + 1) / h))
    return out


def views(boxes: list, seconds: float, ratio: float) -> list[tuple[float, float, tuple[float, float, float] | None]]:
    """(start, end, view): None is the whole screen, else (centre x, centre y, side as a share of the height).
    ``ratio``: width / height of the screen."""
    step = 1 / LOOKS_PER_S
    wanted = []
    for n in range(len(boxes)):
        recent = [b for b in boxes[max(0, n - int(STAY_S * LOOKS_PER_S)):n + int(1.0 * LOOKS_PER_S) + 1] if b]
        if n * step < OPENING_S or not recent:
            wanted.append(None)
            continue
        x0, y0 = min(b[0] for b in recent), min(b[1] for b in recent)
        x1, y1 = max(b[2] for b in recent), max(b[3] for b in recent)
        side = max((x1 - x0) * ratio, y1 - y0) * ROOM
        if side > 1.0:
            wanted.append(None)
            continue
        side = max(SMALLEST, side)
        half_x, half_y = side / ratio / 2, side / 2
        wanted.append((min(1 - half_x, max(half_x, (x0 + x1) / 2)), min(1 - half_y, max(half_y, (y0 + y1) / 2)), side))
    out: list = []
    for n, v in enumerate(wanted):
        t = n * step
        now = out[-1] if out else None
        if now is None:
            out.append([0.0, seconds, v])
            continue
        old = now[2]
        same = (v is None and old is None) or (v is not None and old is not None and abs(v[0] - old[0]) * ratio < old[2] * 0.28
                                               and abs(v[1] - old[1]) < old[2] * 0.28 and v[2] < old[2] * 1.3)
        if same or t - now[0] < HOLD_S * (0.65 if len(out) == 1 else 1) or seconds - t < HOLD_S * 0.7:
            continue
        now[1] = round(t, 3)
        out.append([round(t, 3), seconds, v])
    return [tuple(x) for x in out]


def apply(mezzanine: Path, path, plan) -> int:
    """Split the whole-frame shots without a face into views; returns how many close views there are."""
    import cv2

    from ..vendor.autoclip.reframe.croppath import CropKeyframe, CropSegment, Strategy
    from . import ffmpeg_tools

    ratio = path.source_width / max(1, path.source_height)
    if ratio < 1.3:
        return 0
    segments, close = [], 0
    for seg in path.segments:
        whole = seg.fit and seg.strategy == Strategy.GENERAL
        if not whole or seg.duration_s < OPENING_S + HOLD_S:
            segments.append(seg)
            continue
        frames = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for _t, f in ffmpeg_tools.sample_frames(
            mezzanine, fps=LOOKS_PER_S, width=WIDTH, start_s=plan.clip_start + seg.start_s, end_s=plan.clip_start + seg.end_s)]
        for a, b, v in views(activity(frames), seg.duration_s, ratio):
            if v is None:
                k = seg.keyframes[0] if seg.keyframes else CropKeyframe(t=0.0, x=0.0, y=0.0)
                w, h, x, y = seg.width, seg.height, k.x, k.y
            else:
                w = h = round(v[2] * path.source_height / 2) * 2
                x, y = v[0] * path.source_width - w / 2, v[1] * path.source_height - h / 2
                close += 1
            x, y = min(max(0.0, x), path.source_width - w), min(max(0.0, y), path.source_height - h)
            segments.append(CropSegment(seg.start_s + a, seg.start_s + b, w, h, keyframes=[CropKeyframe(t=seg.start_s + a, x=x, y=y)],
                                        strategy=Strategy.GENERAL, fit=True))
    if close:
        path.segments = segments
    return close
