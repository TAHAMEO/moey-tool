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


def _box(cx: float, cy: float, area: float, src_w: int, src_h: int, side: tuple[float, float] = (0.0, 1.0)) -> SplitBox:
    """``side`` (0.8.3): this person's share of the width; the box stays inside it, so no strip of the other
    person (or of their window in a video call) shows at the edge."""
    face = math.sqrt(max(area, 1e-6) * src_w * src_h)          # face side in source pixels
    h = min(max(face * 3.4, 0.4 * src_h), src_h)
    w = h * HALF_ASPECT
    if w > 0.62 * src_w:                                        # keep the two boxes mostly apart
        w = 0.62 * src_w
        h = w / HALF_ASPECT
    room = (side[1] - side[0]) * src_w
    if w > room >= face * 1.9 * HALF_ASPECT:
        w, h = room, room / HALF_ASPECT
    w, h = _even(w), _even(h)
    x = min(max(cx * src_w - w / 2, side[0] * src_w if w <= room + 2 else 0), (side[1] * src_w if w <= room + 2 else src_w) - w)
    x = min(max(x, 0), src_w - w)
    y = min(max(cy * src_h - 0.42 * h, 0), src_h - h)          # eyes in the upper part of the half
    return SplitBox(x=int(x), y=int(y), w=w, h=h)


def sample_faces(video: Path, keep: list[tuple[float, float]], *, fps: float = 1.0, width: int = 960,
                 min_confidence: float = 0.6, max_samples: int = 90, check: bool = False) -> list[dict]:
    """Face samples {t, faces: [{cx, cy, area}]} (source time, fractions of the frame) for the
    kept intervals, from overlapping square tiles of half the frame height. ``check`` (0.8.6): each face is looked at
    once more from close up, and gets ``sure`` when eyes, nose and mouth are found in it (a dish on a poster and a tap
    over a sink had passed for faces)."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceDetector, FaceDetectorOptions

    from ..media import ffmpeg_tools, models

    detector = FaceDetector.create_from_options(FaceDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(models.ensure("face_detector"))),
        min_detection_confidence=min_confidence))
    second = _second_look() if check else None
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
                            if second is not None:
                                found[-1]["sure"] = _is_face(second, frame, cx * w, cy * h, max(box.width, box.height))
                samples.append({"t": round(float(t), 2), "faces": found})
    finally:
        detector.close()
        if second is not None:
            second.close()
    return samples


def _second_look():
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions

    from ..media import models

    return FaceLandmarker.create_from_options(FaceLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(models.ensure("face_landmarker"))), num_faces=1,
        min_face_detection_confidence=0.5, min_face_presence_confidence=0.5))


def _is_face(landmarker, frame, cx: float, cy: float, side: float) -> bool:
    """A face mesh fits where a face was found, about as large as it."""
    import cv2
    import mediapipe as mp

    h, w = frame.shape[:2]
    r = 1.1 * side
    x0, y0, x1, y1 = int(max(0, cx - r)), int(max(0, cy - r)), int(min(w, cx + r)), int(min(h, cy + r))
    if x1 - x0 < 8 or y1 - y0 < 8:
        return False
    k = 256 / (y1 - y0)
    crop = cv2.resize(frame[y0:y1, x0:x1], (max(8, round((x1 - x0) * k)), 256), interpolation=cv2.INTER_CUBIC)
    marks = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(crop))).face_landmarks
    if not marks:
        return False
    xs = [m.x * (x1 - x0) for m in marks[0]]
    return 0.45 < (max(xs) - min(xs)) / side < 1.9 and abs(x0 + sum(xs) / len(xs) - cx) < 0.6 * side


def detect(visual: list[dict], keep: list[tuple[float, float]], src_w: int, src_h: int, *,
           min_coverage: float = 0.6, min_separation: float = 0.25, min_area: float = 0.004,
           min_samples: int = 4, max_height_gap: float = 0.2,
           max_spread: float = 0.06) -> tuple[SplitLayout | None, str]:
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
    if min(left["area"], right["area"]) / max(left["area"], right["area"]) < 0.3:
        return None, "one face is much smaller than the other (background, or a reaction cam over a video)"
    # 0.7.60: a reaction video (a facecam laid over the video it reacts to) is ONE picture, not two
    # people side by side: stacking a crop of each made two unrelated scenes. Two seated people sit
    # at about the same height, away from the corners, and stay put; a facecam sits in a corner and
    # the faces in the video under it come and go.
    if abs(left["cy"] - right["cy"]) > max_height_gap:
        return None, "the two faces are at different heights (a picture-in-picture or reaction layout)"
    for side in (left, right):
        if (side["cx"] < 0.22 or side["cx"] > 0.78) and (side["cy"] < 0.3 or side["cy"] > 0.7):
            return None, "a face sits in a corner of the frame (a reaction cam over a video): kept as one picture"
    for n in (0, 1):
        spread = max(statistics.median(abs(p[n][k] - med[k]) for p in pairs)
                     for med, k in (((left, right)[n], "cx"), ((left, right)[n], "cy")))
        if spread > max_spread:
            return None, "one of the faces keeps moving or changing (not two seated people): kept as one picture"
    middle = (left["cx"] + right["cx"]) / 2
    layout = SplitLayout(top=_box(left["cx"], left["cy"], left["area"], src_w, src_h, (0.0, middle)),
                         bottom=_box(right["cx"], right["cy"], right["area"], src_w, src_h, (middle, 1.0)),
                         heads=[(round(f["cx"] * src_w, 1), round(f["cy"] * src_h, 1), round((f["area"] * src_w * src_h) ** 0.5, 1)) for f in (left, right)],
                         coverage=round(coverage, 3),
                         reason=f"two people on screen in {coverage:.0%} of the clip, {separation:.0%} of the width apart")
    return layout, layout.reason


def held(layout: SplitLayout, visual: list[dict], keep: list[tuple[float, float]], src_w: int, src_h: int) -> float:
    """0.8.6: the share of all the faces of the clip that the two boxes really show. Two people who sit still are nearly always in
    them; when the picture cuts to a close-up or to other people in between, the same two boxes cut through a face there."""
    shown = total = 0
    for v in visual:
        if not any(a <= v.get("t", -1) <= b for a, b in keep):
            continue
        faces = v.get("faces") or []
        largest = max((f.get("area", 0) for f in faces), default=0)
        for f in faces:
            side = (f.get("area", 0) * src_w * src_h) ** 0.5
            if side < 0.018 * src_w or f["area"] < 0.18 * largest:
                continue
            total += 1
            x, y = f["cx"] * src_w, f["cy"] * src_h
            shown += any(b.x <= x - 0.4 * side and x + 0.4 * side <= b.x + b.w and b.y <= y - 0.4 * side and y + 0.4 * side <= b.y + b.h
                         for b in (layout.top, layout.bottom))
    return shown / total if total else 1.0


def picture_in_picture(visual: list[dict], keep: list[tuple[float, float]], *, min_share: float = 0.5) -> bool:
    """A small face that stays in one corner of the frame while other faces show elsewhere: a
    reaction cam laid over a video (0.7.60)."""
    samples = [v for v in visual if any(a <= v.get("t", -1) <= b for a, b in keep)]
    if len(samples) < 4:
        return False
    corners = []
    for v in samples:
        faces = v.get("faces") or []
        corner = [f for f in faces if (f["cx"] < 0.25 or f["cx"] > 0.75) and (f["cy"] < 0.32 or f["cy"] > 0.68)]
        if corner and len(faces) >= 2:
            small = min(corner, key=lambda f: f["area"])
            # 0.9.0: people standing next to each other: the outer one stands near a corner, but it is no facecam
            row = [f for f in faces if abs(f["cy"] - small["cy"]) < 0.12 and max(f["area"], small["area"]) <= 2.2 * min(f["area"], small["area"])]
            if len(row) < 3:
                corners.append(small)
    if len(corners) < min_share * len(samples):
        return False
    cx = statistics.median(f["cx"] for f in corners)
    cy = statistics.median(f["cy"] for f in corners)
    steady = sum(abs(f["cx"] - cx) < 0.06 and abs(f["cy"] - cy) < 0.08 for f in corners)
    return steady >= 0.8 * len(corners)


def both_are_faces(video: Path, keep: list[tuple[float, float]], layout: SplitLayout, src_w: int, *, samples: int = 10) -> bool:
    """0.8.7: a second look at the two people of a split screen: a plant had got half of the screen."""
    from .groups import sure_enough

    seen = sample_faces(video, keep, max_samples=samples, check=True)
    for x, _y, side in layout.heads or []:
        here = [near for s in seen if (near := [f for f in s["faces"] if abs(f["cx"] * src_w - x) < 1.2 * side])]
        if here and sum(any(f.get("sure") for f in near) for near in here) < sure_enough(side / src_w) * len(here):
            return False
    return True


def corner_is_a_face(video: Path, keep: list[tuple[float, float]], *, samples: int = 10) -> bool:
    """0.8.7: the small face in the corner is one when looked at from close up. A patch of leaves behind a speaker had passed
    for a second face, and an ordinary video of one person was shown as a strip a third of the screen high."""
    seen = sample_faces(video, keep, max_samples=samples, check=True)
    sure = sum(any(f.get("sure") and (f["cx"] < 0.25 or f["cx"] > 0.75) and (f["cy"] < 0.32 or f["cy"] > 0.68)
                   for f in s["faces"]) for s in seen)
    return sure >= max(1, 0.3 * len(seen))


def _key_frames(video: Path, start_s: float, end_s: float, *, width: int, most: int) -> list[np.ndarray]:
    """Only the keyframes of a stretch (decoding them alone is a small fraction of decoding it all)."""
    import subprocess

    from ..media import ffmpeg_tools

    info = ffmpeg_tools.probe(video)
    if not info.width or not info.height:
        return []
    height = int(round(info.height * width / info.width / 2) * 2)
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-skip_frame", "nokey",
                           "-ss", f"{start_s:.3f}", "-t", f"{max(0.5, end_s - start_s):.3f}", "-i", str(video),
                           "-vf", f"scale={width}:{height}", "-fps_mode", "passthrough", "-frames:v", str(most),
                           "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, timeout=300, check=False)
    size = width * height * 3
    raw = proc.stdout
    return [np.frombuffer(raw[i:i + size], np.uint8).reshape(height, width, 3)
            for i in range(0, len(raw) - size + 1, size)]


def inset_box(video: Path, start_s: float, end_s: float, *, samples: int = 16, width: int = 640) -> tuple | None:
    """0.7.60: a picture-in-picture inset (a reaction facecam) found from its frame, not its face: a
    rectangle in a corner whose straight edges stay in place in nearly every frame while the picture
    around it changes. ``(x, y, w, h)`` as shares of the frame, or None. Faces in a small facecam are
    often too small for the face detector; its border is not."""
    import cv2

    frames = _key_frames(video, start_s, end_s, width=width, most=samples * 2)
    if len(frames) > samples:
        frames = frames[::max(1, len(frames) // samples)][:samples]
    if len(frames) < 6:
        return None
    grays = [cv2.cvtColor(f, cv2.COLOR_RGB2GRAY) for f in frames]
    h, w = grays[0].shape
    edges = np.mean([cv2.Canny(g, 20, 60) > 0 for g in grays], axis=0)
    steady = edges >= 0.75
    # the picture must change around the inset (a still image or a locked-off camera has steady
    # edges everywhere; nothing there says "inset")
    change = np.mean([np.abs(grays[i].astype(np.int16) - grays[i - 1].astype(np.int16)) > 18
                      for i in range(1, len(grays))], axis=0)

    def runs(line: np.ndarray) -> list[tuple[int, int]]:
        out: list[list[int]] = []
        start = None
        for i, v in enumerate(list(line) + [False]):
            if v and start is None:
                start = i
            elif not v and start is not None:
                if out and start - out[-1][1] <= max(4, w // 40):  # bridge small breaks in a border
                    out[-1][1] = i
                else:
                    out.append([start, i])
                start = None
        return [(a, b) for a, b in out]

    best = None
    for right in (True, False):
        for bottom in (True, False):
            for y in range(h // 4, 3 * h // 4):
                row = steady[max(0, y - 2):y + 3].any(axis=0)
                for a, b in runs(row):
                    long = b - a
                    if long < 0.14 * w or long > 0.55 * w:
                        continue
                    if right and (w - b) > 0.08 * w or not right and a > 0.08 * w:
                        continue
                    x_edge = a if right else b - 1
                    col = steady[:, max(0, x_edge - 1):x_edge + 2].any(axis=1)
                    # the side edge runs from this line to near the frame's top or bottom (an inset
                    # usually keeps a small margin from the frame edge)
                    marked = np.flatnonzero(col[y:] if bottom else col[:y + 1])
                    if marked.size == 0:
                        continue
                    y0, y1 = (y, y + int(marked[-1]) + 1) if bottom else (int(marked[0]), y + 1)
                    if (bottom and h - y1 > 0.08 * h) or (not bottom and y0 > 0.08 * h):
                        continue
                    if col[y0:y1].mean() < 0.8:
                        continue
                    box_h = y1 - y0
                    if box_h < 0.14 * h or box_h > 0.6 * h:
                        continue
                    x0, x1 = (a, w) if right else (0, b)
                    inside = change[y0:y1, x0:x1].mean()
                    outside = np.concatenate([change[:, :x0].ravel(), change[:, x1:].ravel(),
                                              change[:y0, x0:x1].ravel(), change[y1:, x0:x1].ravel()]).mean()
                    if inside < 0.01 and outside < 0.01:
                        continue  # nothing moves anywhere: a still frame, not a facecam
                    area = (x1 - x0) * (y1 - y0) / (w * h)
                    if best is None or area < best[0]:
                        best = (area, (round(x0 / w, 3), round(y0 / h, 3), round((x1 - x0) / w, 3), round((y1 - y0) / h, 3)))
    return best[1] if best else None
