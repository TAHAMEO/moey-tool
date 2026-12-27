"""Subtitles already burned into the source video (0.7.15).

Many uploads (interviews, TV, re-posted clips) already carry subtitles in the picture. A 9:16 crop
then shows a sliced piece of that line ("…E YAHAN HAI") with CLIPFORGE's own captions on top: two
sets of words at once. This finds such a band at the bottom of the frame so the crop can stop
above it (the reframer keeps the face; the old line is simply not in the picture any more).

How a subtitle line is recognised, on a dozen frames spread over the clip:

* edges that come and go between frames (the words change; a wall, a floor or a logo does not),
* next to bright pixels (subtitles are white or yellow),
* in a band in the lower 30 % of the frame, no taller than a fifth of it,
* on at least a third of the frames.

Measured on a public-domain NPS interview with subtitles: the band scores 25-86 per mille against
at most 2.4 for the rest of the frame; a person walking through the middle of a frame, or a title
card in the middle, is not taken for subtitles.
"""

from __future__ import annotations

import itertools
import logging
from pathlib import Path

import numpy as np

from . import ffmpeg_tools

log = logging.getLogger(__name__)

#: Only the lower part of the frame is searched (subtitles sit there; faces and titles mostly don't).
SEARCH_FROM = 0.70
#: A row is part of a line of text above this share of its pixels (subtitles, and the words of a text card).
ROW_THRESHOLD = 0.008
CARD_ROW = 0.010
#: The band may be at most this tall (share of the height).
MAX_BAND = 0.20
#: Frames sampled, and the share of them that must show text in the band.
SAMPLES = 12
MIN_PRESENT = 0.25


def detect_band(video: Path, start_s: float, end_s: float, *, samples: int = SAMPLES,
                search_from: float = SEARCH_FROM) -> float | None:
    """The top of a burned-in subtitle band as a share of the frame height, or None. ``search_from``
    (0.7.20): how far down the search starts (lower values also find subtitles placed higher)."""
    frames = _gray_frames(video, start_s, max(0.5, end_s - start_s), samples)
    if len(frames) < 4:
        return None
    strokes = np.stack([_strokes(f) for f in frames])
    strokes &= ~(np.median(strokes.astype(np.uint8), axis=0) > 0)  # what stands there all the time is a logo or a sign
    height = strokes.shape[1]
    first = int(height * (search_from - 0.08))  # a little above: something that reaches up from there is no line of text
    lines = [line for f in strokes[:, first:, :] if (line := _line_of_text(f)) and first + line[0] >= height * search_from]
    if not lines:
        return None
    # one place: the line's lower edge is where most of them have it
    foot = float(np.median([b for _a, b in lines]))
    lines = [(a, b) for a, b in lines if abs(b - foot) <= 0.03 * height]
    if len(lines) < max(3, MIN_PRESENT * len(frames)):
        return None
    band_top = (first + min(a for a, _b in lines)) / height
    log.info("Burned-in subtitles found from %.0f%% of the height (%d%% of the frames)", band_top * 100, 100 * len(lines) / len(frames))
    return round(max(0.0, band_top - 0.015), 4)


def _strokes(gray: np.ndarray) -> np.ndarray:
    """Letters as subtitles have them: thin bright strokes with something dark (their edge or their box) right beside them."""
    import cv2

    around = np.ones((7, 7), np.uint8)
    return (gray > 200) & (cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, around) > 90) & (cv2.erode(gray, around) < 90)


def _line_of_text(marks: np.ndarray) -> tuple[int, int] | None:
    """(top, bottom) of the strongest line of one picture when it looks like a subtitle: low, in the middle, and thick with
    strokes from its first letter to its last. 0.9.0: a white shirt with a bow tie, a slide and a road had passed for one,
    and subtitles over a busy street were not found."""
    height, width = marks.shape
    rows = np.convolve(marks.mean(axis=1), np.ones(5) / 5, "same")
    peak = int(rows.argmax())
    if rows[peak] < ROW_THRESHOLD:
        return None
    a = b = peak
    while a > 0 and rows[a - 1] > 0.3 * rows[peak]:
        a -= 1
    while b < height - 1 and rows[b + 1] > 0.3 * rows[peak]:
        b += 1
    if (b - a) / (width * 9 / 16) > MAX_BAND:
        return None
    box = marks[a:b + 1]
    left, right = (int(v) for v in np.percentile(np.flatnonzero(box.any(axis=0)), [8, 92]))
    inside = box[:, left:right + 1]
    if not 0.1 * width <= right - left <= 0.92 * width or abs((left + right) / 2 / width - 0.5) > 0.08 or inside.mean() < 0.08:
        return None
    filled = np.mean([part.any() for part in np.array_split(inside.any(axis=0), max(1, (right - left) // 8))])
    return (a, b) if filled >= 0.75 else None


#: A "text card" (the words said, written on a plain background, mid-frame) is recognised when the
#: changing text is on at least this share of the frames …
CARD_MIN_PRESENT = 0.5
#: … and the rest of the picture is nearly empty: at most this share of pixels are fixed edges
#: (a filmed room or a slide has far more).
CARD_MAX_STATIC = 0.02


def detect_text_card(video: Path, start_s: float, end_s: float, *, samples: int = SAMPLES) -> bool:
    """0.7.15: True when the picture IS the words being said: changing, centred, bright text in the
    middle of an otherwise plain frame (an audio interview published as a text card). CLIPFORGE's
    captions would only repeat it."""
    import cv2

    span = max(0.5, end_s - start_s)
    frames = _gray_frames(video, start_s, span, samples)
    if len(frames) < 4:
        return False
    gray = np.stack(frames)
    # 0.9.0: behind the words of a card nothing happens. A game with bright things in the middle was taken for one, and its
    # picture was thrown away for a waveform: from one look to the next nearly everything in it is different.
    change = [np.abs(a.astype(np.int16) - b) > 24 for a, b in itertools.pairwise(gray)]
    if float(np.median([c.mean() for c in change])) > 0.12:
        return False
    edges = np.stack([cv2.Canny(f, 80, 160) > 0 for f in gray])
    static = np.median(edges.astype(np.uint8), axis=0) > 0
    bright = np.stack([cv2.dilate((f > 190).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0 for f in gray])
    text = edges & ~static & bright
    shown = text.mean(axis=(1, 2)) > 0.002
    if shown.mean() < CARD_MIN_PRESENT or static.mean() > CARD_MAX_STATIC:
        return False
    rows = text.mean(axis=(0, 2))
    hot = np.flatnonzero(rows > CARD_ROW)
    if hot.size == 0:
        return False
    height = gray.shape[1]
    middle = (hot.mean() / height)
    columns = np.arange(gray.shape[2]) / gray.shape[2]
    centres = [float((f.sum(axis=0) * columns).sum() / max(1, f.sum())) for f, on in zip(text, shown, strict=True) if on]
    found = 0.2 < middle < 0.8 and abs(float(np.median(centres)) - 0.5) <= 0.12
    if found:
        log.info("The picture is a text card (%.0f%% of the frames show changing text)", shown.mean() * 100)
    return found


#: On-screen text that stays put (a name strip, a title, a channel name): a box of fixed edges, as
#: tall as a line of text, much wider than tall, densely filled with strokes.
TEXT_MIN_H, TEXT_MAX_H = 0.012, 0.09
TEXT_MIN_W = 0.05
TEXT_MIN_DENSITY = 0.18
TEXT_MIN_STROKES = 0.25


def detect_text_regions(video: Path, start_s: float, end_s: float, *, samples: int = SAMPLES) -> list[tuple[float, float, float, float]]:
    """0.7.20: lines of text that stay on screen through the clip (a lower-third name strip, a
    title, a channel name), as ``(top, bottom, left, right)`` shares of the frame. Captions are then
    placed off them (before, they were written over them: text over text).

    A line of fixed text is a box of edges that are there on most frames, 1-9 % of the height
    tall, at least 2.5 times as wide, filled with strokes (edge density >= 0.18 and >= 0.25
    light/dark changes per pixel along a row). Measured: a drawn name strip found exactly; the NPS
    interviews (a wood-panelled room) gave nothing."""
    import cv2

    span = max(0.5, end_s - start_s)
    frames = _gray_frames(video, start_s, span, samples)
    if len(frames) < 4:
        return []
    gray = np.stack(frames)
    height, width = gray.shape[1:]
    edges = np.stack([cv2.Canny(f, 80, 160) > 0 for f in gray])
    static = (edges.mean(axis=0) >= 0.6).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(3, int(width * 0.02)), 3))
    closed = cv2.morphologyEx(static, cv2.MORPH_CLOSE, kernel)
    count, _, stats, _ = cv2.connectedComponentsWithStats(closed)
    found = []
    for i in range(1, count):
        x, y, w, h, _ = stats[i]
        if not (TEXT_MIN_H * height <= h <= TEXT_MAX_H * height and w >= TEXT_MIN_W * width and w >= 2.5 * h):
            continue
        box = static[y:y + h, x:x + w]
        strokes = np.abs(np.diff(box.astype(np.int8), axis=1)).sum(axis=1).max() / w
        if box.mean() >= TEXT_MIN_DENSITY and strokes >= TEXT_MIN_STROKES:
            found.append((round(y / height, 4), round((y + h) / height, 4), round(x / width, 4), round((x + w) / width, 4)))
    if found:
        log.info("On-screen text found: %s", found)
    return found


def _gray_frames(video: Path, start_s: float, span: float, samples: int) -> list[np.ndarray]:
    """``samples`` small grey frames spread over the span, from ONE FFmpeg run: key frames only when
    there are enough of them (they decode without the frames in between: about 0.3 s for a minute
    of 1080p), else every frame at a low rate."""
    import subprocess

    info = ffmpeg_tools.probe(video)
    if not info.width or not info.height:
        return []
    width = 640
    height = int(round(info.height * width / info.width / 2) * 2)

    def run(head: list[str], vf: str) -> list[np.ndarray]:
        args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", *head, "-ss", f"{start_s:.3f}",
                "-t", f"{span:.3f}", "-i", str(video), "-vf", f"{vf}scale={width}:{height},format=gray",
                "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "gray", "-"]
        try:
            out = subprocess.run(args, capture_output=True, timeout=300, check=False).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        size = width * height
        return [np.frombuffer(out[i:i + size], np.uint8).reshape(height, width) for i in range(0, len(out) - size + 1, size)]

    frames = run(["-skip_frame", "nokey"], "")
    if len(frames) < samples // 2:
        frames = run([], f"fps={samples / span:.4f},")
    if len(frames) > samples:
        frames = [frames[round(i * (len(frames) - 1) / (samples - 1))] for i in range(samples)]
    return frames


def crop_above(path, band_top: float, keep: list[tuple[float, float]] | None = None) -> int:
    """Shrink every crop window so it ends above the subtitle band (keeping its shape and its
    horizontal centre). Returns how many shots were changed. ``keep``: stretches with words to read, which stay whole."""
    limit = band_top * path.source_height
    changed = 0
    for seg in path.segments:
        if any(a < seg.end_s - 0.05 and b > seg.start_s + 0.05 for a, b in keep or []):
            continue
        bottom = max((k.y for k in seg.keyframes), default=0.0) + seg.height
        if bottom <= limit:
            continue
        new_h = int(min(seg.height, limit)) // 2 * 2
        if new_h < seg.height * 0.6:
            continue  # the band covers too much of the window: leave the shot alone
        new_w = max(2, round(seg.width * new_h / seg.height) // 2 * 2)
        dx = (seg.width - new_w) / 2
        old_h = seg.height
        shift = 0.0
        for k in seg.keyframes:
            new_y = max(0.0, min(k.y, limit - new_h))
            if k is seg.keyframes[0]:
                shift = new_y - k.y
            k.x = max(0.0, min(path.source_width - new_w, k.x + dx))
            k.y = new_y
        if seg.subject_bottom > seg.subject_top:
            seg.subject_top = round(max(0.0, (seg.subject_top * old_h - shift) / new_h), 3)
            seg.subject_bottom = round(min(1.0, (seg.subject_bottom * old_h - shift) / new_h), 3)
        seg.width, seg.height = new_w, new_h
        changed += 1
    return changed
