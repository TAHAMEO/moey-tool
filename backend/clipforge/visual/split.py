"""Split-screen for two-person recordings (interviews, podcasts).

Faces come from :func:`sample_faces`: BlazeFace over a dense grid of overlapping tiles at 960 px
(the per-source analysis samples a 640 px proxy, where a face a tenth of the frame wide is too
small for the short-range detector — measured: two 140 px faces in a 1080p interview were missed).
A clip gets the split layout only when two people are on screen together for most of it
(``min_coverage``), far enough apart that one 9:16 crop cannot hold both, and both prominent
enough to be the subject. Each person gets a face-safe 9:8 box (the shape of half a 1080×1920
frame): sized from their face, eyes in the upper part of their half, kept inside the frame. The
left person goes on top.

Static boxes (medians over the clip) suit fixed interview cameras; a person who walks around is
not followed in this layout (the single-subject reframer does that). Active-speaker highlighting
needs per-face voice activity (TalkNet, roadmap Stage 7) and is not done.
"""

from __future__ import annotations

import math
import statistics
from pathlib import Path

import numpy as np

from .contracts import SplitBox, SplitLayout

HALF_ASPECT = 9 / 8  # width / height of one half of a 1080x1920 frame


def _even(v: float) -> int:
    return max(2, int(v) // 2 * 2)


def _box(cx: float, cy: float, area: float, src_w: int, src_h: int) -> SplitBox:
    face = math.sqrt(max(area, 1e-6) * src_w * src_h)          # face side in source pixels
    h = min(max(face * 3.4, 0.4 * src_h), src_h)
    w = h * HALF_ASPECT
    if w > 0.62 * src_w:                                        # keep the two boxes mostly apart
        w = 0.62 * src_w
        h = w / HALF_ASPECT
    w, h = _even(w), _even(h)
    x = min(max(cx * src_w - w / 2, 0), src_w - w)
    y = min(max(cy * src_h - 0.42 * h, 0), src_h - h)          # eyes in the upper part of the half
    return SplitBox(x=int(x), y=int(y), w=w, h=h)


def sample_faces(video: Path, keep: list[tuple[float, float]], *, fps: float = 1.0, width: int = 960,
                 min_confidence: float = 0.6, max_samples: int = 90) -> list[dict]:
    """Face samples {t, faces: [{cx, cy, area}]} (source time, fractions of the frame) for the
    kept intervals, from overlapping square tiles of half the frame height."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceDetector, FaceDetectorOptions

    from ..media import ffmpeg_tools, models

    detector = FaceDetector.create_from_options(FaceDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(models.ensure("face_detector"))),
        min_detection_confidence=min_confidence))
    total = sum(b - a for a, b in keep) or 1.0
    rate = min(fps, max_samples / total)
    samples: list[dict] = []
    try:
        for a, b in keep:
            for t, frame in ffmpeg_tools.sample_frames(video, fps=rate, width=width, start_s=a, end_s=b):
                h, w = frame.shape[:2]
                side = max(64, h // 2)
                stride = max(32, side // 2)
                found: list[dict] = []
                for y0 in range(0, max(1, h - side + 1), stride):
                    for x0 in range(0, max(1, w - side + 1), stride):
                        crop = np.ascontiguousarray(frame[y0:y0 + side, x0:x0 + side])
                        for d in detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop)).detections or []:
                            box = d.bounding_box
                            cx, cy = (x0 + box.origin_x + box.width / 2) / w, (y0 + box.origin_y + box.height / 2) / h
                            if any(abs(cx - f["cx"]) < box.width / w / 2 and abs(cy - f["cy"]) < box.height / h / 2 for f in found):
                                continue
                            found.append({"cx": round(cx, 4), "cy": round(cy, 4),
                                          "area": round(box.width * box.height / (w * h), 5)})
                samples.append({"t": round(float(t), 2), "faces": found})
    finally:
        detector.close()
    return samples


def detect(visual: list[dict], keep: list[tuple[float, float]], src_w: int, src_h: int, *,
           min_coverage: float = 0.6, min_separation: float = 0.25, min_area: float = 0.004,
           min_samples: int = 4) -> tuple[SplitLayout | None, str]:
    """(layout or None, why)."""
    samples = [v for v in visual if any(a <= v.get("t", -1) <= b for a, b in keep)]
    if len(samples) < min_samples:
        return None, f"only {len(samples)} analysed frame(s) in the clip"
    pairs = []
    for v in samples:
        faces = sorted((f for f in v.get("faces") or [] if f.get("area", 0) >= min_area),
                       key=lambda f: f["area"], reverse=True)[:2]
        if len(faces) == 2:
            pairs.append(sorted(faces, key=lambda f: f["cx"]))
    coverage = len(pairs) / len(samples)
    if coverage < min_coverage:
        return None, f"two people visible in {coverage:.0%} of the frames (needs {min_coverage:.0%})"
    left = {k: statistics.median(p[0][k] for p in pairs) for k in ("cx", "cy", "area")}
    right = {k: statistics.median(p[1][k] for p in pairs) for k in ("cx", "cy", "area")}
    separation = right["cx"] - left["cx"]
    if separation < min_separation:
        return None, f"the two people are only {separation:.0%} of the width apart (one crop holds both)"
    if min(left["area"], right["area"]) / max(left["area"], right["area"]) < 0.2:
        return None, "one face is much smaller than the other (likely background)"
    layout = SplitLayout(top=_box(left["cx"], left["cy"], left["area"], src_w, src_h),
                         bottom=_box(right["cx"], right["cy"], right["area"], src_w, src_h),
                         coverage=round(coverage, 3),
                         reason=f"two people on screen in {coverage:.0%} of the clip, {separation:.0%} of the width apart")
    return layout, layout.reason
