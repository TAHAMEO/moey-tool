"""0.8.4: who is talking in a two-person recording, and the camera that follows it.

A split-screen that never changes is the least-watched way to show a conversation. Here the picture goes to
the person who talks, shows both, comes closer and catches the listener's reaction, as an editor would.

Who talks is read from mouth and sound together (0.10.0, visual/talks.py). A video without sound: from the mouths alone, an
open-close-open mouth moves far more than a listening one (the spread of the mouth's opening over about two seconds, for each
person). Where that doesn't settle it (hands over a mouth, both talking), both people are shown."""

from __future__ import annotations

import bisect
import logging
import math
from pathlib import Path

import numpy as np

from .contracts import SplitBox, SplitLayout, SplitView

log = logging.getLogger(__name__)

FPS = 6.0
#: The longest one framing stays, seconds, and the shortest.
HOLD_S = {"full": 5.0, "half": 4.4, "lead": 4.6, "close": 4.2, "reaction": 1.7}
SHORTEST_S = 1.5
#: How much more a mouth has to move than the other for its owner to be the one talking.
CLEAR = 1.3


def mouths(video: Path, layout: SplitLayout | list[SplitBox], keep: list[tuple[float, float]], src: tuple[int, int],
           places: list[list[tuple[float, float, float, float]]] | None = None, *, faces: list[np.ndarray] | None = None) -> list[list[tuple[float, float]]]:
    """``[(time, how open the mouth is)]`` for each person (a box around each, or the two of a split screen), in source time.
    ``places`` (0.8.6): one list for each box, filled with (time, middle x, eyes y, height of the face) in source pixels.
    ``faces`` (0.10.0): gets one array for each part of ``keep``: people x frames x 112 x 112 at 25 a second, for visual/talks.py."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions

    from ..media import ffmpeg_tools, models
    from . import talks

    options = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(models.ensure("face_landmarker"))),
                                    num_faces=1, min_face_detection_confidence=0.4)
    boxes = layout if isinstance(layout, list) else [layout.top, layout.bottom]
    out: list[list[tuple[float, float]]] = [[] for _ in boxes]
    width = min(1280, src[0])
    scale = width / src[0]
    every = 4 if faces is not None else 1
    with FaceLandmarker.create_from_options(options) as marker:
        for a, b in keep:
            crops: list[list[np.ndarray]] = [[] for _ in boxes]
            waiting: list[np.ndarray] = []  # grey pictures since the last look
            held: list[np.ndarray | None] = [None] * len(boxes)
            for k, (t, frame) in enumerate(ffmpeg_tools.sample_frames(video, fps=talks.FPS if faces is not None else FPS, width=width, start_s=a, end_s=b)):
                if faces is not None:
                    waiting.append(_grey(frame))
                if k % every:
                    continue
                for n, box in enumerate(boxes):
                    x, y, w, h = (int(v * scale) for v in (box.x, box.y, box.w, box.h))
                    crop = np.ascontiguousarray(frame[y:y + h, x:x + w])
                    found = marker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=crop)).face_landmarks
                    now = held[n]
                    if found:
                        p = found[0]
                        # lips: inner top 13, inner bottom 14; the face's height 10 to 152 (a smile widens the
                        # mouth, so its width is no measure)
                        tall = math.hypot((p[10].x - p[152].x) * w, (p[10].y - p[152].y) * h) or 1.0
                        if places is not None:
                            places[n].append((float(t), box.x + (p[234].x + p[454].x) / 2 * w / scale, box.y + (p[33].y + p[263].y) / 2 * h / scale, tall / scale))
                        out[n].append((float(t), math.hypot((p[13].x - p[14].x) * w, (p[13].y - p[14].y) * h) / tall))
                        if faces is not None:
                            now = np.array([x + (min(q.x for q in p) + max(q.x for q in p)) / 2 * w, y + (p[10].y + p[152].y) / 2 * h, max(8.0, abs(p[152].y - p[10].y) * h / 2)])
                    if faces is None:
                        continue
                    before = held[n] if held[n] is not None else now
                    if now is not None and before is not None and abs(now[0] - before[0]) < now[2]:
                        now = 0.5 * before + 0.5 * now  # the picture doesn't tremble with the detector
                    for m, grey in enumerate(waiting, 1):
                        at = now if now is None else (before + (now - before) * m / len(waiting) if abs(now[0] - before[0]) < now[2] else now)
                        crops[n].append(np.zeros((talks.SIDE, talks.SIDE), np.uint8) if at is None else talks.face_crop(grey, *at))
                    held[n] = now
                waiting = []
            if faces is not None:
                faces.append(np.stack([np.stack(c) if c else np.zeros((0, talks.SIDE, talks.SIDE), np.uint8) for c in crops]))
    return out


def _grey(frame: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)


def who_talks(video: Path, layout: SplitLayout | list[SplitBox], keep: list[tuple[float, float]], src: tuple[int, int],
              places: list[list[tuple[float, float, float, float]]] | None = None) -> tuple[list[list[tuple[float, float]]], list[tuple[float, float, int | None]]]:
    """0.10.0: the mouths and :func:`turns`, by picture and sound together where the video has sound; by the mouths alone otherwise."""
    from . import talks

    faces: list[np.ndarray] | None = [] if talks.MODEL.exists() else None
    moving = mouths(video, layout, keep, src, places, faces=faces)
    heard = None
    if faces:
        try:
            heard = []
            for (a, b), part in zip(keep, faces, strict=True):
                sound = talks.voice(video, a, b) if part.shape[1] >= 5 else None
                heard.append(None if sound is None else talks.marks(part, sound))
        except Exception as exc:  # noqa: BLE001 - the mouths alone are right most of the time too
            log.warning("Listening to who talks failed: %s", exc)
            heard = None
    return moving, turns(moving, keep, heard=heard)


def turns(movement: list[list[tuple[float, float]]], keep: list[tuple[float, float]],
          *, step: float = 0.5, heard: list[np.ndarray | None] | None = None) -> list[tuple[float, float, int | None]]:
    """``[(start, end, who)]`` in source time; ``who`` is a place in ``movement`` (0 top, 1 bottom), None when it isn't clear.
    ``heard``: for each part of ``keep`` what visual/talks.py said, people x frames."""
    from .talks import FPS as PER_SECOND

    times = [[t for t, _ in side] for side in movement]

    def spread(n: int, t: float) -> float:
        i, j = bisect.bisect_left(times[n], t - 0.9), bisect.bisect_right(times[n], t + 0.9)
        values = [v for _, v in movement[n][i:j]]
        return float(np.std(values)) if len(values) >= 5 else 0.0

    out: list[tuple[float, float, int | None]] = []
    for part, (a, b) in enumerate(keep):
        said = heard[part] if heard else None
        who: int | None = None
        steps = max(1, round((b - a) / step))
        run: list[tuple[float, float, int | None]] = []
        for k in range(steps):
            t0, t1 = a + (b - a) * k / steps, a + (b - a) * (k + 1) / steps
            middle = (t0 + t1) / 2
            if said is not None and said.shape[1]:
                i, j = int(max(0, middle - a - 0.6) * PER_SECOND), int((middle - a + 0.6) * PER_SECOND) + 1
                level = [float(np.mean(v[i:j])) if len(v[i:j]) else -9.0 for v in said]
                order = sorted(range(len(level)), key=lambda n: -level[n])
                if level[order[0]] > -1.0:  # below: nobody here talks, the last one keeps the floor
                    who = order[0] if len(order) < 2 or level[order[0]] - level[order[1]] > 0.6 else who
            else:
                most, second = sorted(((spread(n, middle), n) for n in range(len(movement))), reverse=True)[:2]
                if most[0] > 0.008 and most[0] > second[0] * CLEAR:  # nobody's mouth moves: the last one keeps the floor
                    who = most[1]
            if run and run[-1][2] == who:
                run[-1] = (run[-1][0], t1, who)
            else:
                run.append((t0, t1, who))
        # a word thrown in ("yeah") doesn't take the camera
        merged: list[tuple[float, float, int | None]] = []
        for s, e, w in run:
            if merged and (e - s < 1.2 or merged[-1][2] == w):
                merged[-1] = (merged[-1][0], e, merged[-1][2])
            elif merged and merged[-1][1] - merged[-1][0] < 1.2:
                merged[-1] = (merged[-1][0], e, w)
            else:
                merged.append((s, e, w))
        out += merged
    return out


def window(video: Path, keep: list[tuple[float, float]], side: tuple[float, float]) -> tuple[float, float]:
    """Where one side's picture starts and ends (shares of the height): a recorded video call shows the
    browser's bars and black edges above and below each person. Found from the last straight line across the
    side, near the top or bottom, that stays put; a wall's edge found by mistake only frames a little closer."""
    import cv2

    from .split import _key_frames

    frames = _key_frames(video, keep[0][0], keep[-1][1], width=640, most=12)
    if not frames:
        return 0.0, 1.0
    h, w = frames[0].shape[:2]
    a, b = int(side[0] * w) + 6, int(side[1] * w) - 6
    lines = np.mean([(cv2.Canny(f, 20, 60) > 0)[:, a:b] for f in frames], axis=0) >= 0.7
    rows = np.flatnonzero((lines | np.roll(lines, 1, axis=0)).mean(axis=1) >= 0.6)
    top = max((r for r in rows if r < 0.2 * h), default=-1)
    bottom = min((r for r in rows if r > 0.85 * h), default=h)
    return (top + 3) / h if top >= 0 else 0.0, (bottom - 2) / h if bottom < h else 1.0


def person_box(half: SplitBox, side: tuple[float, float], src: tuple[int, int], *, tight: float = 1.0,
               rows: tuple[float, float] = (0.0, 1.0)) -> SplitBox:
    """One person filling the 9:16 frame, inside their own side of the picture."""
    room = (side[1] - side[0]) * src[0]
    top, bottom = rows[0] * src[1], rows[1] * src[1]
    face = half.h / 3.4                                      # split._box makes the half 3.4 faces high
    height = min(bottom - top, max(face * 5.4 / tight, 0.6 * src[1]), room * 16 / 9)
    width = height * 9 / 16
    centre_x, eyes = half.x + half.w / 2, half.y + 0.42 * half.h
    x = min(max(centre_x - width / 2, side[0] * src[0]), side[1] * src[0] - width)
    y = min(max(eyes - 0.38 * height, top), bottom - height)
    return SplitBox(x=max(0, int(x)), y=max(0, int(y)), w=int(width) // 2 * 2, h=int(height) // 2 * 2)


def views(spoken: list[tuple[float, float, int | None]], words: list[dict] | None = None) -> list[SplitView]:
    """The framing over time. ``words`` (source time): cuts move to the nearest start of a word."""
    starts = sorted(float(w["start"]) for w in words or [] if w.get("start") is not None)

    def to_word(t: float) -> float:
        i = bisect.bisect_left(starts, t)
        near = min(starts[max(0, i - 1):i + 1], key=lambda s: abs(s - t), default=t)
        return near - 0.04 if abs(near - t) <= 0.45 else t

    out: list[SplitView] = []
    since_reaction = 0.0
    for a, b, who in spoken:
        t, n = a, 0
        order = ("full", "half", "close", "reaction", "full", "lead") if who is not None else ("half",)
        while b - t > 0.05:
            kind = order[n % len(order)]
            n += 1
            if kind == "reaction" and (since_reaction < 9 or b - t < 4):
                continue
            if kind == "lead" and who != 0:
                kind = "half"
            if b - t < SHORTEST_S + 0.7:
                end = b
            else:
                end = b if who is None else min(b, to_word(t + HOLD_S[kind]))
                if end - t < SHORTEST_S or b - end < SHORTEST_S:
                    end = b if b - t <= HOLD_S[kind] + SHORTEST_S else t + HOLD_S[kind]
            person = None if who is None or kind == "half" else (1 - who if kind == "reaction" else who)
            since_reaction = 0.0 if kind == "reaction" else since_reaction + end - t
            view = SplitView(start=round(t, 3), end=round(end, 3), kind="full" if kind == "reaction" else kind, person=person)
            last = out[-1] if out else None
            if last and abs(last.end - view.start) < 0.01 and (last.kind, last.person) == (view.kind, view.person):
                last.end = view.end
            else:
                out.append(view)
            t = end
    return out


def follow(video: Path, layout: SplitLayout, keep: list[tuple[float, float]], src: tuple[int, int],
           words: list[dict] | None = None) -> str:
    """Give ``layout`` its views; returns a note on what was decided."""
    total = sum(b - a for a, b in keep)
    if total < 8:
        return "the clip is too short for changing views"
    places: list[list[tuple[float, float, float, float]]] = [[], []]
    moving, spoken = who_talks(video, layout, keep, src, places)
    if min(len(side) for side in moving) < 0.5 * total * FPS:
        return "the mouths can't be seen well enough to tell who talks: both people stay on screen"
    clear = sum(b - a for a, b, who in spoken if who is not None) / total
    if clear < 0.5:
        return "it isn't clear who talks: both people stay on screen"
    middle = (layout.top.x + layout.top.w / 2 + layout.bottom.x + layout.bottom.w / 2) / 2 / src[0]
    sides = ((0.0, middle), (middle, 1.0))
    halves = (layout.top, layout.bottom)
    shown = [window(video, keep, s) for s in sides]
    layout.full = [person_box(h, s, src, rows=r) for h, s, r in zip(halves, sides, shown, strict=True)]
    layout.close = [person_box(h, s, src, tight=1.35, rows=r) for h, s, r in zip(halves, sides, shown, strict=True)]
    for h, full in zip(layout.close, layout.full, strict=True):   # "closer" has to be seen to be closer
        if h.h > 0.9 * full.h:
            tall = max(0.8 * full.h, 0.6 * src[1])
            h.y += round((h.h - tall) * 0.38)
            h.x += round((h.w - tall * 9 / 16) / 2)
            h.w, h.h = int(tall * 9 / 16) // 2 * 2, int(tall) // 2 * 2
    layout.views = views(spoken, words)
    settle(layout, places, sides, src)
    return f"the picture follows who is talking ({len(layout.views)} views)"


def settle(layout: SplitLayout, places: list[list[tuple[float, float, float, float]]], sides: tuple, src: tuple[int, int]) -> None:
    """0.8.6: each view is framed for where the people are during it. One box for the whole clip lost somebody who leaned over to
    the other: half a face at the edge of the picture. A view in which neither face is seen shows the whole picture."""
    for view in layout.views:
        seen = [[p for p in side if view.start - 0.05 <= p[0] <= view.end + 0.05] for side in places]
        if not seen[0] and not seen[1] and view.end - view.start >= 0.6:
            view.kind, view.person = "whole", None
            continue
        if view.kind in ("full", "close") and view.person is not None:
            usual = [(getattr(layout, view.kind)[view.person], view.person)]
        else:
            usual = [(layout.top, 0), (layout.bottom, 1)]
        boxes = [_onto(box, seen[n], sides[n], src) for box, n in usual]
        if any(new != old for new, (old, _n) in zip(boxes, usual, strict=True)):
            view.boxes = boxes


def _onto(box: SplitBox, seen: list[tuple[float, float, float, float]], side: tuple[float, float], src: tuple[int, int]) -> SplitBox:
    """``box`` moved so that the face is in it with some room for as long as it is seen; not moved when it is already."""
    if len(seen) < 3:
        return box
    xs, ys = sorted(p[1] for p in seen), sorted(p[2] for p in seen)
    tall = float(np.median([p[3] for p in seen]))
    k = len(seen) // 10  # a look or two at the wrong place counts for nothing
    x0, x1, y0, y1 = xs[k], xs[-1 - k], ys[k], ys[-1 - k]
    room = min(0.62 * tall, 0.4 * box.w)
    x, y = box.x, box.y
    if x0 - room < x or x1 + room > x + box.w:
        # the middle of where it goes, inside its own side (a little over the line is better than half a face)
        slack = 0.12 * box.w
        x = min(max((x0 + x1) / 2 - box.w / 2, side[0] * src[0] - slack), side[1] * src[0] + slack - box.w)
    if y0 - 0.55 * tall < y or y1 + 0.75 * tall > y + box.h:
        y = (y0 + y1) / 2 - 0.4 * box.h
    return SplitBox(x=int(min(max(0, x), src[0] - box.w)), y=int(min(max(0, y), src[1] - box.h)), w=box.w, h=box.h)
