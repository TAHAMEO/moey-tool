"""0.8.6: two pictures that share one frame, put one above the other.

* A game or a watched video with a small camera in a corner: the whole frame was kept as one strip a third of the
  screen high, and the face in the corner was a thumbnail of a thumbnail. Now the camera fills the top, the game the rest.
* One person who speaks, with a film clip or a picture shown beside them for a while: the window stayed on the person and
  the clip they talk about was cut off. Now it shows above them for as long as it is there."""

from __future__ import annotations

import logging
import statistics
from pathlib import Path

import numpy as np

from ..vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy, Tile

log = logging.getLogger(__name__)

#: how much of the height the facecam takes
CAMERA_SHARE = 0.38
#: a picture beside the speaker: how long it must stay, how large it must be (share of the frame)
BESIDE_S, BESIDE_AREA = 1.2, 0.025


def tile(box: tuple[float, float, float, float], start: float, end: float, y: int, w: int, h: int, *, face: tuple[float, float] = (0.0, 0.0)) -> Tile:
    x, top, bw, bh = box
    seg = CropSegment(start_s=start, end_s=end, width=int(bw) // 2 * 2, height=int(bh) // 2 * 2, keyframes=[CropKeyframe(start, float(x), float(top))],
                      strategy=Strategy.WIDE, subject_top=round(face[0], 3), subject_bottom=round(face[1], 3))
    return Tile(seg, 0, y, w, h)


def fit_shape(box: tuple[float, float, float, float], aspect: float, *, cx: float | None = None, cy: float | None = None) -> tuple[float, float, float, float]:
    """The largest window of this shape inside a box, around (cx, cy) when given."""
    x, y, w, h = box
    nw, nh = (w, w / aspect) if w / h < aspect else (h * aspect, h)
    cx, cy = x + w / 2 if cx is None else cx, y + h / 2 if cy is None else cy
    return min(max(cx - nw / 2, x), x + w - nw), min(max(cy - nh / 2, y), y + h - nh), nw, nh


# ------------------------------------------------------------------ a camera in the corner
def camera_box(video: Path, clip_start: float, clip_end: float, src: tuple[int, int], samples: list[dict] | None = None) -> tuple[tuple, tuple | None] | None:
    """((x, y, w, h) of the small camera, (cx, cy, width) of the face in it), source pixels."""
    from .split import inset_box

    sw, sh = src
    face = _steady_corner_face(samples or [])
    found = inset_box(video, clip_start, clip_end)
    if found and face and not (found[0] - 0.02 <= face[0] <= found[0] + found[2] + 0.02 and found[1] - 0.02 <= face[1] <= found[1] + found[3] + 0.02):
        found = None  # a panel of the game somewhere else
    if found and _large_face_outside(samples or [], found):
        return None  # a film shown beside somebody who talks to the camera: that somebody is the large picture (shown_beside)
    if found:
        box = (found[0] * sw, found[1] * sh, found[2] * sw, found[3] * sh)
    elif face:
        side = face[2] * sw
        w, h = min(3.4 * side, sw * 0.42), min(2.5 * side, sh * 0.55)
        x, y = min(max(face[0] * sw - w / 2, 0), sw - w), min(max(face[1] * sh - 0.45 * h, 0), sh - h)
        box = (x, y, w, h)
    else:
        return None
    face = (face[0] * sw, face[1] * sh, face[2] * sw) if face else None
    apart, box = _own_picture(video, clip_start, clip_end, src, box, face)
    if not apart and not found:
        return None  # somebody who sits at the side of the picture
    return box, face


def _own_picture(video: Path, start: float, end: float, src: tuple[int, int], box: tuple, face: tuple | None) -> tuple[bool, tuple]:
    """Whether a corner is a picture of its own (what is around it changes, it does not), and its box, moved to the
    straight edges that stay in place around the face."""
    import cv2

    from ..media import ffmpeg_tools

    span = end - start
    looks = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for _t, f in ffmpeg_tools.sample_frames(video, fps=min(2.0, 24 / span), width=640, start_s=start, end_s=end)][:26]
    if len(looks) < 6:
        return False, box
    k = 640 / src[0]
    gray = np.stack(looks).astype(np.float32)
    lively = gray.std(axis=0)
    h, w = lively.shape
    x0, y0, x1, y1 = int(box[0] * k), int(box[1] * k), int((box[0] + box[2]) * k), int((box[1] + box[3]) * k)
    if face:  # only the face and the shoulders: the box is still a guess
        fx, fy, fw = (v * k for v in face)
        x0, y0, x1, y1 = int(max(0, fx - fw)), int(max(0, fy - fw)), int(min(w, fx + fw)), int(min(h, fy + 1.4 * fw))
    inside = lively[y0:y1, x0:x1].mean()
    mask = np.ones_like(lively, bool)
    mask[int(max(0, box[1] * k)):int((box[1] + box[3]) * k), int(max(0, box[0] * k)):int((box[0] + box[2]) * k)] = False
    around = lively[mask].mean()
    if around < 22 or around < 1.5 * inside:
        return False, box
    if not face:
        return True, box
    fx, fy, fw = (v * k for v in face)
    # outwards from the face to the first place where the picture beyond it starts to change
    calm, strip = max(inside, 6.0), 12
    tall, wide = slice(int(max(0, fy - 0.8 * fw)), int(fy + 1.2 * fw)), slice(int(max(0, fx - 0.8 * fw)), int(fx + 0.8 * fw))

    def edge(first: float, last: float, upright: bool) -> float:
        step = 1 if last > first else -1
        for p in range(int(first), int(last), step):
            beyond = slice(p, p + strip) if step > 0 else slice(max(0, p - strip), p)
            part = lively[tall, beyond] if upright else lively[beyond, wide]
            if part.size and np.median(part) > max(1.8 * calm, 0.6 * around) and np.percentile(part, 20) > 1.2 * calm:
                return p
        return last

    left, right = edge(fx - 0.8 * fw, max(0, fx - 4 * fw), True), edge(fx + 0.8 * fw, min(w, fx + 4 * fw), True)
    top, bottom = edge(fy - 0.8 * fw, max(0, fy - 2.6 * fw), False), edge(fy + 1.0 * fw, min(h, fy + 3.4 * fw), False)
    return True, ((left + 4) / k if left > 4 else 0.0, (top + 4) / k if top > 4 else 0.0,
                  (min(right, w) - max(left, 0) - 8) / k, (min(bottom, h) - max(top, 0) - 8) / k)


def _large_face_outside(samples: list[dict], box: tuple) -> bool:
    """Somebody large looks out of the picture around the small one, most of the time and in one place."""
    there = []
    for s in samples:
        outside = [f for f in s["faces"] if f.get("sure", True) and f["area"] >= 0.018
                   and not (box[0] <= f["cx"] <= box[0] + box[2] and box[1] <= f["cy"] <= box[1] + box[3])]
        if outside:
            there.append(max(outside, key=lambda f: f["area"]))
    if len(there) < max(3, 0.6 * len(samples)):
        return False
    middle = statistics.median(f["cx"] for f in there)
    return sum(abs(f["cx"] - middle) < 0.12 for f in there) >= 0.75 * len(there)


def _steady_corner_face(samples: list[dict]) -> tuple[float, float, float] | None:
    """(cx, cy, width), shares: a small face that stays in one corner nearly the whole time."""
    corner = []
    for s in samples:
        small = [f for f in s["faces"] if f.get("sure", True) and (f["cx"] < 0.27 or f["cx"] > 0.73) and (f["cy"] < 0.36 or f["cy"] > 0.62) and f["area"] < 0.03]
        corner.append(max(small, key=lambda f: f["area"], default=None))
    there = [f for f in corner if f]
    if len(there) < max(4, 0.55 * len(samples)):
        return None
    cx, cy = statistics.median(f["cx"] for f in there), statistics.median(f["cy"] for f in there)
    if sum(abs(f["cx"] - cx) < 0.05 and abs(f["cy"] - cy) < 0.07 for f in there) < 0.8 * len(there):
        return None
    return cx, cy, statistics.median(f["area"] for f in there) ** 0.5 * 0.75  # a side of the box as a share of the width (16:9)


def camera_over(path: CropPath, box: tuple, face: tuple | None, out: tuple[int, int]) -> None:
    """The facecam on top, the rest of the picture under it, for the whole clip."""
    sw, sh = path.source_width, path.source_height
    top_h = round(out[1] * CAMERA_SHARE / 2) * 2
    cam = fit_shape(box, out[0] / top_h, cx=face[0] if face else None, cy=face[1] + 0.25 * face[2] if face else None)
    # the picture without the camera: what is left beside it, or all of it when that is too narrow
    x, _y, w, _h = box
    left, right = (x + w, sw) if x + w / 2 < sw / 2 else (0.0, x)
    want = sh * out[0] / (out[1] - top_h)
    centre = sw / 2
    if right - left >= want:
        centre = min(max(centre, left + want / 2), right - want / 2)
    rest = fit_shape((0, 0, sw, sh), out[0] / (out[1] - top_h), cx=centre)
    band = ((face[1] - 0.6 * face[2] - cam[1]) / cam[3], (face[1] + 0.7 * face[2] - cam[1]) / cam[3]) if face else (0.1, 0.95)  # no one face to name (two people in it): nothing is written over the camera
    start, end = path.segments[0].start_s, path.segments[-1].end_s
    path.segments = [CropSegment(start_s=start, end_s=end, width=sw, height=sh, keyframes=[CropKeyframe(start, 0.0, 0.0)], strategy=Strategy.WIDE,
                                 tiles=[tile(cam, start, end, 0, out[0], top_h, face=band), tile(rest, start, end, top_h, out[0], out[1] - top_h)])]


# ------------------------------------------------------------------ a picture beside the speaker
def shown_beside(video: Path, start: float, end: float, person: tuple[float, float, float], src: tuple[int, int]) -> list[tuple[float, float, tuple]]:
    """``[(start, end, box)]`` in source time and pixels: a rectangle that appears beside a person in front of a camera that
    does not move, and goes again. ``person``: (cx, cy, face width)."""
    import cv2

    from ..media import ffmpeg_tools

    fps = min(3.0, 200 / max(1.0, end - start))
    looks = [(t, cv2.GaussianBlur(f, (5, 5), 0)) for t, f in ffmpeg_tools.sample_frames(video, fps=fps, width=480, start_s=start, end_s=end)]
    if len(looks) < 8:
        return []
    k = 480 / src[0]
    pictures = np.stack([f for _t, f in looks])
    usual = np.median(pictures[:: max(1, len(pictures) // 40)], axis=0).astype(np.int16)
    h, w = usual.shape[:2]
    a, b = int(max(0, (person[0] - 1.9 * person[2]) * k)), int(min(w, (person[0] + 1.9 * person[2]) * k))
    steady = np.abs(pictures[:: max(1, len(pictures) // 20)].astype(np.int16) - usual).mean(axis=3)
    steady[:, :, a:b] = 0
    if np.median(steady.mean(axis=(1, 2))) > 6:
        return []  # the camera moves: nothing to compare with
    found = []
    for t, f in looks:
        changed = (np.abs(f.astype(np.int16) - usual).max(axis=2) > 20).astype(np.uint8)
        changed[:, a:b] = 0
        changed = cv2.morphologyEx(cv2.morphologyEx(changed, cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8)), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
        n, _l, stats, _c = cv2.connectedComponentsWithStats(changed)
        best = max(range(1, n), key=lambda i: stats[i][4], default=None)
        if best is None:
            continue
        x, y, bw, bh, area = (int(v) for v in stats[best])
        if area >= BESIDE_AREA * w * h and area >= 0.78 * bw * bh and bw >= 0.14 * w and 0.8 < bw / bh < 3.2:
            found.append((t, (x, y, bw, bh)))
    runs: list[list] = []
    for t, box in found:
        if runs and t - runs[-1][-1][0] < 2.2 / fps and _same(runs[-1][-1][1], box):
            runs[-1].append((t, box))
        else:
            runs.append([(t, box)])
    out = []
    for run in runs:
        if run[-1][0] - run[0][0] + 1 / fps < BESIDE_S:
            continue
        x0, y0 = statistics.median(r[1][0] for r in run), statistics.median(r[1][1] for r in run)
        x1, y1 = statistics.median(r[1][0] + r[1][2] for r in run), statistics.median(r[1][1] + r[1][3] for r in run)
        # a little inside its edges: no line of the wall behind it
        inset = 0.012 * (x1 - x0)
        out.append((max(start, run[0][0] - 0.5 / fps), min(end, run[-1][0] + 0.5 / fps),
                    ((x0 + inset) / k, (y0 + inset) / k, (x1 - x0 - 2 * inset) / k, (y1 - y0 - 2 * inset) / k)))
    return out


def _same(a: tuple, b: tuple) -> bool:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    both = max(0, x1 - x0) * max(0, y1 - y0)
    return both > 0.6 * (a[2] * a[3] + b[2] * b[3] - both)


def above_speaker(box: tuple, face: tuple[float, float, float], start: float, end: float, src: tuple[int, int], out: tuple[int, int]) -> CropSegment:
    """The picture on top as wide as the screen, the speaker below."""
    top_h = round(min(max(out[0] * box[3] / box[2], 0.24 * out[1]), 0.5 * out[1]) / 2) * 2
    aspect = out[0] / (out[1] - top_h)
    h = min(src[1], 4.0 * face[2])
    person = fit_shape((0, 0, *src), aspect)
    if h < person[3]:
        w = h * aspect
        person = (min(max(face[0] - w / 2, 0), src[0] - w), min(max(face[1] - 0.40 * h, 0), src[1] - h), w, h)
    else:
        person = fit_shape((0, 0, *src), aspect, cx=face[0])
    band = ((face[1] - 0.7 * face[2] - person[1]) / person[3], (face[1] + 0.7 * face[2] - person[1]) / person[3])
    return CropSegment(start_s=start, end_s=end, width=src[0], height=src[1], keyframes=[CropKeyframe(start, 0.0, 0.0)], strategy=Strategy.WIDE,
                       tiles=[tile(fit_shape(box, out[0] / top_h), start, end, 0, out[0], top_h),
                              tile(person, start, end, top_h, out[0], out[1] - top_h, face=(max(0.0, band[0]), min(1.0, band[1])))])
