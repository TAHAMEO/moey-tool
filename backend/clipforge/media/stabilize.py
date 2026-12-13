"""Steady picture: shaky clips are stabilized automatically, and the picture is cropped once (0.8.1).

**Measure first.** The shake of a clip is measured on the small every-frame stream the one read of the
clip already decodes (clipscan.py), or on the same small frames read on their own when there is no
such read: the move from one frame to the next is found by phase correlation in each square of a 3x3
grid, and the median of the squares that agree is taken, so a person moving in a still shot is not
mistaken for a moving camera. The camera path (those moves added up) minus its own half-second
average is the shake; its RMS (the worst 2% of frames left out) is given as a share of the picture's
short side. Cuts (squares that don't agree, and the cuts the one read found) split the clip into runs;
runs shorter than a second are left out.

**Stabilize only where it helps.** For each run the meter also works out what stabilizing would leave:
the path as vid.stab would smooth it, within the margin it may use, and never less than vid.stab's own
floor (it moves whole pixels: 0.7 pixel RMS). A clip is stabilized when its shake is at least
``THRESHOLD_PCT`` and stabilizing would leave at most half of it; within it, only the runs where it
helps are moved. A fast pan or a walk is not shake: vid.stab would fight it with the whole margin and
still leave most of it, so those runs are left exactly as they are.

Measured (docs/TEST_RESULTS.md, 0.8.1), shake as measured / left by stabilizing:

* tripod shots, a presenter waving their arms, a tripod clip with a hard cut: 0.02-0.04%, not stabilized;
* mild handheld phone video (640x360): 0.13%; stabilizing would leave as much (its jitter is below a
  pixel), not stabilized;
* a handheld concert video (1080x1920, 60 fps): steady parts 0.13-0.14%; its two fast pans 1.26% and
  1.60%, of which vid.stab took away only 18% and 13% (1.43% to 1.16%, 1.80% to 1.56%) with a 10.7%
  zoom: not stabilized;
* a tripod shot shaken by hand-like movement: 2.39% to 0.10% (SSIM against the unshaken shot 0.920 to
  0.989), mildly shaken 0.68% to 0.11% (0.948 to 0.989), two shaken shots with a hard cut 2.05% to 0.19%.

FFmpeg's ``deshake`` (the spec's fallback when vid.stab is missing) was measured too and did not help
(2.41% to 2.09%, 0.75% to 0.79%), so it is not used: without vid.stab a clip is not stabilized, and the
job log says so. Both FFmpeg builds the app ships (Windows: gyan.dev 6.0 essentials; Linux) have vid.stab.

**How.** FFmpeg's vid.stab filters, in two passes: ``vidstabdetect`` finds the motion of every frame of
the clip (reading exactly the frames the render reads), then ``vidstabtransform`` moves each frame
against the shake while the render runs. Settings used, and why:

* translation only (``maxangle=0``): vid.stab's rotation made no measurable difference to the shake left
  (0.074% against 0.10%), and rotating means resampling every pixel;
* ``interpol=no``: frames move by whole pixels, so nothing is resampled here. Sharpness measured 96.7
  against 97.3 for the original (bilinear 66.6, bicubic 84.2), and it was the fastest;
* ``optzoom=0``, ``zoom=0``, ``crop=black``: vid.stab does not zoom or crop. Each frame moves at most
  ``maxshift`` pixels, and the black edge that leaves is never shown, because:

**One crop.** The Short's crop window (the face-following path, smooth camera included) is made the
little bit smaller that keeps it ``maxshift`` pixels (and a few more) inside the frame, centred where
it was: the stabilized picture is cropped once, with one small zoom, never a crop of a crop.
``maxshift`` is worked out from vid.stab's own motion data, as vid.stab smooths it (a Gaussian over
two thirds of a second either side), and is at most ``MAX_MARGIN_SHARE`` of the short side.

**Cuts.** vid.stab reads a hard cut as a huge camera move: on a clip with no shake at all it slid the
picture up to 17 pixels over a second either side of the cut. The frames at the clip's cuts, and any
frame whose motion data is plainly not camera motion (fields that match badly and disagree), are
emptied in the motion data first ("no motion"); measured on the same clip, at most 4 pixels, on the
cut frames themselves.

Not stabilized: a clip whose kept parts lie far apart in the video (an editor's timeline that jumps;
every frame between them would have to be read twice), sound-only clips, and a clip with too little
contrast for vid.stab to follow (it found motion in under ``MIN_FOLLOWED`` of the frames). The split-screen layout
is stabilized too: its two windows are made smaller the same way. Rotation is not corrected.
Settings → Clips → "Steady shaky video" (``stabilize``, on) switches it all off.
"""

from __future__ import annotations

import hashlib
import logging
import math
import re
import shutil
import subprocess
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from functools import lru_cache
from pathlib import Path

import numpy as np

from ..vendor.autoclip import ffmpeg as vff
from ..vendor.autoclip.reframe.croppath import CropKeyframe, CropPath

log = logging.getLogger(__name__)

#: A clip is stabilized when its shake (RMS, % of the short side) is at least this …
THRESHOLD_PCT = 0.25
#: … and stabilizing it would leave at most this share of it (predicted from the measured camera path,
#: as vid.stab would smooth it and within the margin it may use).
MAX_LEFT = 0.5
#: vid.stab moves frames by whole pixels, from motion it finds in whole pixels: what it leaves (measured
#: 0.66-0.70 px RMS on shaken tripod shots) is never predicted to be less than this.
FLOOR_PX = 0.7
#: A square of the grid counts when its phase correlation answers at least this strongly …
TILE_RESPONSE = 0.1
#: … and at least this many squares must agree on the move (within AGREE_PX pixels of the small frame),
#: or the frame pair counts as a cut. Measured: real frames (shaky, handheld, tripod, a concert) had 3 or
#: more agreeing in 99% of frame pairs and 6 or more in 95%; the frames of a hard cut 0 or 1.
MIN_TILES = 3
AGREE_PX = 1.0
#: Below this response for the whole frame, or a jump of more than this share of the frame's width,
#: the motion could not be followed (a cut): the run ends there.
BREAK_RESPONSE = 0.05
JUMP_SHARE = 0.15
#: Runs shorter than this are not measured.
MIN_RUN_S = 1.0
#: The shake is the camera path minus its own average over this long.
AVERAGE_S = 0.5
#: vid.stab's motion search (measured with these: shakiness 8 of 10, accuracy 15 of 15).
SHAKINESS = 8
ACCURACY = 15
#: vid.stab's smoothing: this many seconds of frames either side (20 frames at 30 fps, as measured).
SMOOTHING_S = 0.67
#: Each frame moves at most this share of the short side (the crop is made 2x this much smaller).
MAX_MARGIN_SHARE = 0.05
MIN_MARGIN_PX = 4
#: The crop window keeps this much further in, for the even-pixel rounding of ``crop`` and the
#: few pixels smooth camera reads around its window.
SAFETY_PX = 4
#: A frame of the motion data whose fields match this badly (median) and disagree this much
#: (median distance from the median move, pixels) is not camera motion: a cut. Measured: cut frames
#: 12-25 and 35-50, the worst real frames 4.3 and 19.
SPURIOUS_MATCH = 8.0
SPURIOUS_SPREAD = 8.0
#: Frames blanked around each known cut, from the frame before it: the cut itself, the frame after
#: (vid.stab misreads that one too) and one either side for rounding.
CUT_BLANK = (0, 1, 2, 3)
#: vid.stab follows only detail with enough contrast (its mincontrast): when it found motion in fewer
#: than this share of the frames it would move (fog, a dark room), the clip is not stabilized. Measured:
#: real footage, tripod and handheld, had motion in every frame but the first (99.3-99.9%).
MIN_FOLLOWED = 0.9


class StabilizeFailed(RuntimeError):
    """The motion could not be read; the clip is rendered without stabilizing."""


@dataclass(frozen=True)
class Run:
    """A stretch of one shot whose camera motion was followed: source frame numbers ``first`` (the
    frame before its first move) to ``last``; its shake as measured (``before``) and as stabilizing is
    predicted to leave it (``after``), both RMS in % of the short side."""

    first: int
    last: int
    before: float
    after: float

    @property
    def helps(self) -> bool:
        """Stabilizing makes a real difference here (a pan or a walk is not shake: it stays)."""
        return self.after <= MAX_LEFT * self.before

    def seconds(self, fps: float) -> float:
        return (self.last - self.first) / fps


@dataclass(frozen=True)
class Shake:
    """A clip's camera shake: ``level`` as measured and ``predicted`` after stabilizing the runs where
    it helps (RMS in % of the short side, the runs weighted by their length); ``breaks``: source frame
    numbers where the motion could not be followed (cuts)."""

    level: float
    predicted: float = 0.0
    runs: tuple[Run, ...] = ()
    breaks: tuple[int, ...] = ()
    fps: float = 0.0
    frames: int = 0

    @property
    def shaky(self) -> bool:
        return self.level >= THRESHOLD_PCT and self.predicted <= MAX_LEFT * self.level

    def helped(self) -> list[Run]:
        return [r for r in self.runs if r.helps]

    def to_dict(self) -> dict:
        return {"level": round(self.level, 3), "predicted": round(self.predicted, 3), "breaks": len(self.breaks),
                "frames": self.frames,
                "runs": [{"start_s": round(r.first / self.fps, 2), "end_s": round(r.last / self.fps, 2),
                          "shake": r.before, "after": r.after, "stabilized": r.helps} for r in self.runs]}


def gaussian(path: np.ndarray, mu: int) -> np.ndarray:
    """``path`` (frames x 2) smoothed as vid.stab smooths the camera path (cameraPathGaussian): weights
    exp(-(k/(mu/2))^2) over ``mu`` frames either side, cut off at the ends."""
    mu = max(1, int(mu))
    kernel = np.exp(-((np.arange(2 * mu + 1) - mu) ** 2) / (mu / 2.0) ** 2)
    out = np.empty_like(path)
    n = len(path)
    for i in range(n):
        a, b = max(0, i - mu), min(n, i + mu + 1)
        weights = kernel[a - (i - mu): b - (i - mu)]
        out[i] = (path[a:b] * weights[:, None]).sum(axis=0) / weights.sum()
    return out


def jitter_rms(path: np.ndarray, fps: float) -> float:
    """The shake of a camera path (frames x 2, pixels): RMS distance from its own AVERAGE_S average,
    the worst 2% of frames left out."""
    window = max(3, round(fps * AVERAGE_S) | 1)
    padded = np.pad(path, ((window // 2, window // 2), (0, 0)), mode="edge")
    average = np.stack([np.convolve(padded[:, i], np.ones(window) / window, mode="valid") for i in range(2)], axis=1)
    jitter = np.sort(np.hypot(*(path - average).T))[: max(1, int(len(path) * 0.98))]
    return float(np.sqrt((jitter ** 2).mean()))


def _even_dft(n: int) -> int:
    """The largest size up to ``n`` that OpenCV's Fourier transform pads to an even size: on an odd one
    (45 rows, say) its phase correlation reads a still picture as half a pixel's move every frame. The
    small frames of real videos (256 x 144 and the like, squares 85 x 48) are kept whole."""
    import cv2

    while n > 2 and cv2.getOptimalDFTSize(n) % 2:
        n -= 1
    return n


class ShakeMeter:
    """Frame-to-frame camera motion of a stream of small gray frames, given with their frame numbers
    (a jump in the numbers starts a new run)."""

    GRID = 3

    def __init__(self, fps: float):
        self.fps = float(fps)
        self.size: tuple[int, int] | None = None
        #: (frame number, dx, dy, response): the motion from the frame before to this one.
        self.motions: list[tuple[int, float, float, float]] = []
        self._prev: np.ndarray | None = None
        self._prev_n: int | None = None
        self._whole = self._tile = None

    def add(self, number: int, gray: np.ndarray) -> None:
        import cv2

        height, width = _even_dft(gray.shape[0]), _even_dft(gray.shape[1])
        current = gray[:height, :width].astype(np.float32)
        if self._whole is None:
            self.size = (width, height)
            self._whole = cv2.createHanningWindow((width, height), cv2.CV_32F)
            self._tile = cv2.createHanningWindow(self._tile_size(width, height), cv2.CV_32F)
        if self._prev is not None and number == self._prev_n + 1:
            self.motions.append((number, *self._motion(self._prev, current)))
        self._prev, self._prev_n = current, number

    def _tile_size(self, width: int, height: int) -> tuple[int, int]:
        return _even_dft(width // self.GRID), _even_dft(height // self.GRID)

    def _motion(self, prev: np.ndarray, current: np.ndarray) -> tuple[float, float, float]:
        import cv2

        tw, th = self._tile_size(current.shape[1], current.shape[0])
        agreed = []
        for gy in range(self.GRID):
            for gx in range(self.GRID):
                rows, cols = slice(gy * th, (gy + 1) * th), slice(gx * tw, (gx + 1) * tw)
                (dx, dy), response = cv2.phaseCorrelate(prev[rows, cols], current[rows, cols], self._tile)
                if response > TILE_RESPONSE:
                    agreed.append((dx, dy))
        (wdx, wdy), whole = cv2.phaseCorrelate(prev, current, self._whole)
        if len(agreed) >= MIN_TILES:
            moves = np.array(agreed)
            close = moves[np.hypot(*(moves - np.median(moves, axis=0)).T) <= AGREE_PX]
            if len(close) >= MIN_TILES:
                return float(np.median(close[:, 0])), float(np.median(close[:, 1])), float(whole)
        return float(wdx), float(wdy), min(float(whole), BREAK_RESPONSE / 2)

    def result(self, source_width: int, source_height: int, cuts: Iterable[int] = ()) -> Shake:
        """The shake, in the source's pixels. ``cuts``: frame numbers where a new shot starts (found
        elsewhere); the motion into such a frame and the next one is not counted."""
        if not self.motions or self.size is None:
            return Shake(level=0.0, fps=self.fps)
        numbers = np.array([m[0] for m in self.motions])
        moves = np.array([m[1:] for m in self.motions], dtype=np.float64)
        frame_width = self.size[0]
        scale = source_width / frame_width
        at_cut = np.isin(numbers, [c + d for c in cuts for d in (0, 1)])
        broken = (moves[:, 2] < BREAK_RESPONSE) | (np.hypot(moves[:, 0], moves[:, 1]) > JUMP_SHARE * frame_width) | at_cut
        gap = np.r_[False, np.diff(numbers) > 1]
        spans: list[tuple[int, int]] = []
        start = 0
        for k in range(len(moves)):
            if broken[k]:
                spans.append((start, k))
                start = k + 1
            elif gap[k]:
                spans.append((start, k))
                start = k
        spans.append((start, len(moves)))
        short = min(source_width, source_height)
        cap = max(MIN_MARGIN_PX, int(short * MAX_MARGIN_SHARE))
        mu = smoothing_for(self.fps)
        runs = []
        for a, b in spans:
            if b - a < max(2, round(self.fps * MIN_RUN_S)):
                continue
            path = np.cumsum(moves[a:b, :2] * scale, axis=0)
            # What vid.stab would leave: the path minus its correction, the correction cut off at the margin.
            steadied = path - np.clip(path - gaussian(path, mu), -cap, cap)
            before = jitter_rms(path, self.fps)
            after = max(FLOOR_PX, jitter_rms(steadied, self.fps))
            runs.append(Run(first=int(numbers[a]) - 1, last=int(numbers[b - 1]),
                            before=round(before / short * 100, 4), after=round(after / short * 100, 4)))
        total = sum(r.last - r.first for r in runs)

        def weighted(values: list[float]) -> float:
            return math.sqrt(sum((r.last - r.first) * v * v for r, v in zip(runs, values, strict=True)) / total)

        if not total:
            return Shake(level=0.0, breaks=tuple(int(n) for n in numbers[broken]), fps=self.fps,
                         frames=len(self.motions) + 1)
        return Shake(level=round(weighted([r.before for r in runs]), 4),
                     predicted=round(weighted([r.after if r.helps else r.before for r in runs]), 4),
                     runs=tuple(runs), breaks=tuple(int(n) for n in numbers[broken]), fps=self.fps,
                     frames=len(self.motions) + 1)


def measure(video: Path, *, start: float, end: float, info, cancelled=None) -> Shake:
    """The shake of [start, end] of ``video``, read on its own (when there is no one read of the clip):
    every frame, at the size the one read gives the shake meter."""
    import cv2

    from .clipscan import shot_size

    fps = float(info.fps or 0.0)
    if fps <= 1.0 or not info.width or not info.height:
        raise StabilizeFailed("the frame rate or picture size is unknown")
    width, height = shot_size(int(info.width), int(info.height))
    first = math.ceil(start * fps - 1e-6)
    seek = max(0.0, (first - 0.5) / fps)
    meter = ShakeMeter(fps)
    proc = subprocess.Popen(
        [vff.ffmpeg_path(), "-hide_banner", "-nostats", "-v", "error", "-nostdin", "-ss", f"{seek:.6f}",
         "-t", f"{max(0.1, end - seek):.6f}", "-i", str(video), "-an", "-sn", "-dn", "-map", "0:v:0",
         "-vf", f"scale={width}:{height}:flags=bilinear", "-fps_mode", "passthrough", "-f", "rawvideo",
         "-pix_fmt", "bgr24", "pipe:1"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    frame_bytes = width * height * 3
    index = 0
    try:
        while len(buf := proc.stdout.read(frame_bytes)) == frame_bytes:
            if cancelled and index % 30 == 0 and cancelled():
                raise vff.Cancelled("Cancelled")
            frame = np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 3)
            meter.add(first + index, cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))
            index += 1
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        proc.stdout.close()
    if index == 0:
        raise StabilizeFailed("no frames were read")
    return meter.result(int(info.width), int(info.height))


@lru_cache(maxsize=1)
def available() -> bool:
    """True when this FFmpeg has vid.stab (vidstabdetect and vidstabtransform)."""
    try:
        out = subprocess.run([vff.ffmpeg_path(), "-hide_banner", "-filters"], check=False, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    names = {line.split()[1] for line in out.splitlines() if len(line.split()) > 2}
    missing = {"vidstabdetect", "vidstabtransform"} - names
    if missing:
        log.warning("This FFmpeg lacks vid.stab (%s): shaky clips are not stabilized", ", ".join(sorted(missing)))
    return not missing


# ------------------------------------------------------------------------------- vid.stab's motion data
_FRAME_RE = re.compile(r"^Frame (\d+) \(List (\d+) \[(.*)\]\)\s*$")
_FIELD_RE = re.compile(r"\(LM ([^)]*)\)")


def _fields(listing: str) -> np.ndarray:
    """A frame's local motions: rows of (vx, vy, x, y, size, contrast, match)."""
    rows = [[float(v) for v in f.split()] for f in _FIELD_RE.findall(listing)]
    return np.array([r for r in rows if len(r) == 7], dtype=np.float64).reshape(-1, 7)


def spurious(fields: np.ndarray) -> bool:
    """Fields that match badly and disagree: not camera motion (a cut, a flash)."""
    if len(fields) == 0:
        return False
    move = np.median(fields[:, :2], axis=0)
    spread = float(np.median(np.abs(fields[:, 0] - move[0]) + np.abs(fields[:, 1] - move[1])))
    return float(np.median(fields[:, 6])) > SPURIOUS_MATCH and spread > SPURIOUS_SPREAD


def clean_motions(text: str, empty: Callable[[int], bool]) -> tuple[str, list[np.ndarray], list[int]]:
    """vid.stab's motion data with the frames ``empty`` picks (by vid.stab's 1-based frame number) and
    every spurious frame emptied: an empty frame is "no motion" to vid.stab, so it moves nothing there.
    Returns the new text, each frame's remaining fields and the frames emptied. Raises StabilizeFailed
    for data it can't read."""
    lines = text.splitlines()
    if not lines or not lines[0].startswith("VID.STAB"):
        raise StabilizeFailed("vid.stab's motion data is in an unknown format")
    out, frames, emptied = [], [], []
    for line in lines:
        found = _FRAME_RE.match(line)
        if not found:
            out.append(line)
            continue
        number = int(found.group(1))
        fields = _fields(found.group(3))
        if len(fields) and (empty(number) or spurious(fields)):
            emptied.append(number)
            fields = fields[:0]
            line = f"Frame {number} (List 0 [])"
        out.append(line)
        frames.append(fields)
    if not frames:
        raise StabilizeFailed("vid.stab's motion data has no frames")
    return "\n".join(out) + "\n", frames, emptied


def followed_share(text: str, frames: set[int]) -> float:
    """The share of ``frames`` (vid.stab's frame numbers) in which vid.stab found motion."""
    if not frames:
        return 0.0
    found = 0
    for line in text.splitlines():
        match = _FRAME_RE.match(line)
        if match and int(match.group(1)) in frames and int(match.group(2)) > 0:
            found += 1
    return found / len(frames)


def smoothing_for(fps: float) -> int:
    return max(1, round(SMOOTHING_S * (fps or 30.0)))


def corrections(frames: list[np.ndarray], smoothing: int) -> np.ndarray:
    """How far vid.stab will move each frame (x, y pixels), worked out as vid.stab does it: each frame's
    move (here the median of its fields), added up into the camera path, minus that path smoothed by a
    Gaussian over ``smoothing`` frames either side (vid.stab's cameraPathGaussian)."""
    moves = np.array([np.median(f[:, :2], axis=0) if len(f) else (0.0, 0.0) for f in frames], dtype=np.float64)
    path = np.cumsum(moves.reshape(-1, 2), axis=0)
    return path - gaussian(path, smoothing)


def margin_for(frames: list[np.ndarray], smoothing: int, short_side: int) -> int:
    """``maxshift``: what the clip needs (the largest move but for the odd stray frame, plus a little),
    at most MAX_MARGIN_SHARE of the short side."""
    moves = np.abs(corrections(frames, smoothing)).max(axis=1) if frames else np.zeros(1)
    need = float(np.percentile(moves, 99.5)) * 1.1 + 2.0
    cap = max(MIN_MARGIN_PX, int(short_side * MAX_MARGIN_SHARE))
    return int(min(cap, max(MIN_MARGIN_PX, math.ceil(need))))


# ------------------------------------------------------------------------------- one crop
def _even(n: float) -> int:
    return max(2, int(n) // 2 * 2)


def inset_window(x: float, y: float, w: int, h: int, source_w: int, source_h: int, margin: int
                 ) -> tuple[float, float, int, int, float]:
    """A crop window (top-left x, y; w x h) moved and, if it must be, made smaller (same shape, same
    centre) to lie ``margin`` pixels inside the frame. Returns (x, y, w, h, scale)."""
    room_w, room_h = source_w - 2 * margin, source_h - 2 * margin
    scale = min(1.0, room_w / w, room_h / h)
    new_w, new_h = w, h
    if scale < 1.0:
        new_h = min(_even(h * scale), _even(room_h))
        new_w = min(_even(new_h * w / h), _even(room_w))
    cx, cy = x + w / 2, y + h / 2
    nx = min(max(cx - new_w / 2, margin), source_w - margin - new_w)
    ny = min(max(cy - new_h / 2, margin), source_h - margin - new_h)
    return nx, ny, new_w, new_h, new_w / w


def inset_path(path: CropPath, margin: int) -> tuple[CropPath, float]:
    """A copy of ``path`` with every window ``margin`` pixels inside the frame (fitted windows too).
    Returns the new path and how much closer the picture comes (1.0 = not at all)."""
    sw, sh = path.source_width, path.source_height
    segments, zoom = [], 1.0
    for seg in path.segments:
        # No keyframes: the window sits at 0, 0 (as segment_crop_filter places it).
        keyframes = seg.keyframes or [CropKeyframe(t=seg.start_s, x=0.0, y=0.0)]
        moved, size = [], (seg.width, seg.height)
        for k in keyframes:
            x, y, w, h, scale = inset_window(k.x, k.y, seg.width, seg.height, sw, sh, margin)
            moved.append(CropKeyframe(t=k.t, x=round(x, 2), y=round(y, 2)))
            size = (w, h)
            zoom = max(zoom, 1 / scale)
        segments.append(replace(seg, width=size[0], height=size[1], keyframes=moved))
    return CropPath(source_width=sw, source_height=sh, segments=segments), zoom


def inset_layout(layout: dict, source_w: int, source_h: int, margin: int) -> dict:
    """The split-screen layout's two windows, each ``margin`` pixels inside the frame."""
    out = dict(layout)
    for key in ("top", "bottom"):
        box = layout.get(key)
        if not isinstance(box, dict):
            continue
        x, y, w, h, _scale = inset_window(float(box["x"]), float(box["y"]), int(box["w"]), int(box["h"]),
                                          source_w, source_h, margin)
        out[key] = {**box, "x": round(x), "y": round(y), "w": w, "h": h}
    return out


# ------------------------------------------------------------------------------- the plan for a clip
@dataclass
class Stabilization:
    """What was decided for one clip."""

    stabilized: bool
    shake: Shake | None = None
    reason: str | None = None
    motions: Path | None = None
    margin: int = 0
    smoothing: int = 0
    #: Frames vid.stab moves (with motion data) and frames it is told to leave alone.
    moved: int = 0
    emptied: list[int] = field(default_factory=list)
    seconds: float = 0.0
    zoom: float = 1.0
    #: How far vid.stab moves the picture of each frame (x, y pixels; frame 0 is ``first``, a source frame
    #: number at ``fps``), worked out from its motion data as it does (measured: within 0.9 px RMS).
    shifts: np.ndarray | None = None
    first: int = 0
    fps: float = 0.0

    def shift_at(self, t: float) -> tuple[float, float]:
        """How far the picture at source second ``t`` is moved."""
        if self.shifts is None or not len(self.shifts):
            return 0.0, 0.0
        index = min(len(self.shifts) - 1, max(0, round(t * self.fps) - self.first))
        return float(self.shifts[index][0]), float(self.shifts[index][1])

    def steady_faces(self, observations: list, clip_start: float) -> list:
        """Face sightings (clip-relative seconds, source pixels) moved as vid.stab moves their frames, so
        the crop follows the steadied face, not the shake it was seen with."""
        for o in observations:
            dx, dy = self.shift_at(clip_start + o.t)
            o.cx, o.cy, o.eye_y = o.cx + dx, o.cy + dy, o.eye_y + dy
        return observations

    def transform(self, name: str) -> str:
        """The ``vidstabtransform`` filter, reading the motion data from ``name`` (in FFmpeg's folder)."""
        return (f"vidstabtransform=input={name}:smoothing={self.smoothing}:optzoom=0:zoom=0:maxangle=0"
                f":maxshift={self.margin}:crop=black:interpol=no")

    def to_dict(self) -> dict:
        shake = self.shake.to_dict() if self.shake is not None else {}
        return {"stabilized": self.stabilized, "shake": shake.get("level"), "predicted": shake.get("predicted"),
                "threshold": THRESHOLD_PCT, "reason": self.reason, "method": "vidstab" if self.stabilized else None,
                "margin_px": self.margin or None, "zoom": round(self.zoom, 3), "smoothing": self.smoothing or None,
                "frames_moved": self.moved, "frames_left": len(self.emptied), "seconds": round(self.seconds, 1),
                "runs": shake.get("runs", [])}


def _key(video: Path, args: list[str]) -> str:
    stat = video.stat()
    raw = f"{' '.join(args)}|{stat.st_size}|{stat.st_mtime_ns}|{SHAKINESS}|{ACCURACY}"
    return hashlib.sha1(raw.encode()).hexdigest()[:20]  # a cache name, not security


def input_args(video: Path, clip_start: float, clip_end: float) -> list[str]:
    """How the render reads the clip (render.render's first input). vid.stab numbers frames as it gets
    them, so its two passes must read exactly the same frames: both use this."""
    return ["-ss", f"{clip_start:.4f}", "-t", f"{clip_end - clip_start:.4f}", "-i", str(video)]


def detect(args: list[str], cache_dir: Path, key: str, cancelled=None) -> str:
    """vid.stab's motion data for exactly the frames the render reads (``args``, from input_args),
    kept in ``cache_dir`` for the clip's other shapes."""
    from . import ffmpeg_tools

    done = cache_dir / f"{key}.trf"
    if done.exists():
        return done.read_text(encoding="utf-8", errors="replace")
    cache_dir.mkdir(parents=True, exist_ok=True)
    partial = f"{key}.part.trf"
    # A bare name: the filter option then needs no escaping (the run is in this folder).
    ffmpeg_tools.run([*args, "-an", "-sn", "-dn", "-map", "0:v:0",
                      "-vf", f"vidstabdetect=shakiness={SHAKINESS}:accuracy={ACCURACY}:result={partial}",
                      "-f", "null", "-"], cancelled=cancelled, cwd=cache_dir)
    (cache_dir / partial).replace(done)
    return done.read_text(encoding="utf-8", errors="replace")


def prepare(video: Path, *, clip_start: float, clip_end: float, keep: list[tuple[float, float]], info,
            look=None, work_dir: Path, cancelled=None) -> Stabilization:
    """Measure the clip's shake and, when it needs it, get vid.stab's motion data ready. Never raises
    (but for a cancel): anything that goes wrong means the clip is rendered without stabilizing."""
    from .clipscan import scan_ranges

    started = time.perf_counter()
    try:
        if len(scan_ranges(clip_start, clip_end, keep)) > 1:
            return Stabilization(False, reason="the clip's parts lie far apart in the video")
        shake = getattr(look, "shake", None)
        if shake is None or not look.covers(clip_start, clip_end):
            shake = measure(video, start=clip_start, end=clip_end, info=info, cancelled=cancelled)
        if not shake.shaky:
            return Stabilization(False, shake=shake, reason="steady", seconds=time.perf_counter() - started)
        if not available():
            return Stabilization(False, shake=shake, reason="this FFmpeg lacks vid.stab",
                                 seconds=time.perf_counter() - started)
        fps = float(info.fps or shake.fps or 30.0)
        cache_dir = work_dir / "stabilize"
        args = input_args(video, clip_start, clip_end)
        key = _key(video, args)
        text = detect(args, cache_dir, key, cancelled=cancelled)
        # vid.stab numbers the frames it read from 1: the first at or after the start, as -ss reads.
        first = math.ceil(float(args[1]) * fps - 1e-6)
        # It moves only the runs where stabilizing helps (a pan or a walk is left as it is), never
        # around a cut (it reads the cut, and the frame after, as a huge move).
        cuts = {round(c * fps) for c in (getattr(look, "cuts", None) or [])} | set(shake.breaks)
        blank = {f - first + d for f in cuts for d in CUT_BLANK}
        moving = {n for r in shake.helped() for n in range(r.first + 1 - first + 1, r.last - first + 2)}
        followed = followed_share(text, moving - blank)
        if followed < MIN_FOLLOWED:
            return Stabilization(False, shake=shake, reason=f"too little detail to follow ({followed:.0%} of frames)",
                                 seconds=time.perf_counter() - started)
        cleaned, frames, emptied = clean_motions(text, lambda n: n in blank or n not in moving)
        smoothing = smoothing_for(fps)
        margin = margin_for(frames, smoothing, min(int(info.width), int(info.height)))
        motions = cache_dir / f"{key}.clean.trf"
        motions.write_text(cleaned, encoding="utf-8")
        return Stabilization(True, shake=shake, motions=motions, margin=margin, smoothing=smoothing,
                             moved=sum(1 for f in frames if len(f)), emptied=emptied,
                             seconds=time.perf_counter() - started,
                             shifts=np.clip(corrections(frames, smoothing), -margin, margin), first=first, fps=fps)
    except vff.Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - a clip that can't be stabilized is rendered as before
        log.warning("Stabilizing %s failed (%s); rendering it without", video.name, exc)
        return Stabilization(False, reason=f"failed: {str(exc)[:200]}", seconds=time.perf_counter() - started)


def stage(stab: Stabilization, folder: Path, name: str = "stab.trf") -> str:
    """Copy the motion data next to the render (FFmpeg runs there) and return the transform filter."""
    shutil.copyfile(stab.motions, folder / name)
    return stab.transform(name)
