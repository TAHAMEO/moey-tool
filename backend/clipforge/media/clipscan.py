"""One look at a clip (0.8.0): its video is decoded once, for faces, shot changes and the cover.

Before 0.8 a clip's span was decoded three times before it was rendered, and again for every
shape (9:16, 1:1, 16:9) it was made in: OpenCV read every frame for the face tracker,
PySceneDetect read every frame again for shot changes, FFmpeg read it a third time to choose the
cover, and a few more times to check slides for text at the edges. Now one FFmpeg process decodes
the span once and gives two streams of it:

- about 4 frames a second (every 7th frame of a 29.97 fps video, as the face tracker has always
  sampled them), 960 px on the long side, which feed
  - the face tracker: MediaPipe's face landmarker on the whole frame and on three overlapping
    squares (vendor/autoclip/reframe/faces.py), one landmarker per square, each on its own thread
    (the landmarker leaves Python while it works, so the squares run side by side);
  - the cover: sharpness, exposure, contrast and the largest face, on every other one of those
    frames (about every half second), scored as thumbnails.frame_score always scored them;
  - text and graphics at the edges: Canny edges counted per column, for shots with no face;
- every frame, 256 px on the long side (the size PySceneDetect shrinks frames to), which feeds
  PySceneDetect's own content detector, so shot changes are found on exactly the frames they
  were found on before, and (0.8.1, when stabilizing is on) the shake meter (stabilize.py).

What one look found is kept in memory per clip, so every shape of a clip and a re-render with
other captions use it without decoding the video again. Anything that goes wrong here only means
the caller does it the old way (render.crop_path_for, thumbnails.best_frame_time).
"""

from __future__ import annotations

import dataclasses
import itertools
import logging
import math
import queue
import subprocess
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from ..vendor.autoclip import ffmpeg as vff
from ..vendor.autoclip.reframe.faces import (
    MAX_FACES,
    FaceObservation,
    _dedupe,
    _tiles,
    _to_observation_offset,
)
from ..vendor.autoclip.reframe.scenes import DEFAULT_THRESHOLD, MIN_SHOT_S, Shot, _merge_short_shots
from .stabilize import Shake, ShakeMeter

log = logging.getLogger(__name__)

#: Frames a second looked at: the rate the face tracker has always sampled clips at. Frames are
#: picked by number (every round(fps / FPS)th frame, as faces.sample_faces picks them), so the time
#: each one is given is exactly the time it is shown at.
FPS = 4.0
#: The long side of those frames. Face finding shrinks every square to the detector's own small
#: input anyway; the cover and the edge check use smaller copies of these frames.
LONG_SIDE = 960
#: The cover is scored on every other frame (about 2 a second, as before), this wide (as before).
COVER_WIDTH = 480
#: Text at the edges is looked for on frames this wide (as before).
EDGE_WIDTH = 640
#: PySceneDetect shrinks frames to this long side before scoring them (scene_manager.py).
SHOT_LONG_SIDE = 256
#: Kept parts of a clip this far apart (an editorial timeline that jumps through the source) are
#: read part by part; nearer parts are read straight through, as one stretch of video.
SPLIT_GAP_S = 10.0
#: Frames waiting for the slowest reader (each about 1.5 MB).
QUEUE_FRAMES = 6
#: Looks kept in memory (each is small: no pictures are kept).
CACHE_SIZE = 8
#: Edge check: a frame is used when it is this near the moment asked about.
EDGE_NEAR_S = 0.3


class ScanFailed(RuntimeError):
    """The one read of the clip did not work; the caller does it the old way."""


@dataclass
class Look:
    """What one read of a clip found. Times are source seconds unless they say otherwise."""

    video: str
    clip_start: float
    clip_end: float
    ranges: list[tuple[float, float]]
    source_size: tuple[int, int]
    frame_size: tuple[int, int] = (0, 0)
    #: Frames looked at a second (FPS, give or take the rounding of the step between frames).
    sample_fps: float = 0.0
    frames: int = 0
    seconds: float = 0.0
    #: Faces in clip-relative seconds and source pixels; None when faces were not looked for or
    #: the tracker could not run (the caller then does it the old way).
    faces: list[FaceObservation] | None = None
    #: Source seconds where a new shot starts; None when shot changes could not be found.
    cuts: list[float] | None = None
    #: (source second, cover score) about every half second; cover_scored is False when scoring failed.
    cover: list[tuple[float, float]] = field(default_factory=list)
    cover_scored: bool = False
    #: (source second, edge pixels per column of an EDGE_WIDTH-wide frame).
    edges: list[tuple[float, np.ndarray]] = field(default_factory=list)
    #: The camera shake (stabilize.Shake); None when it was not measured or could not be.
    shake: Shake | None = None
    problems: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.clip_end - self.clip_start

    def observations(self) -> list[FaceObservation] | None:
        """A copy of the faces (the crop-path code may change them)."""
        return None if self.faces is None else [dataclasses.replace(o) for o in self.faces]

    def shots(self) -> list[Shot]:
        """Shots in clip-relative seconds, as reframe.scenes.detect_shots returns them: at least
        one, short ones merged into a neighbour. Parts of a timeline read separately also start a
        new shot (the picture jumps there)."""
        duration = self.duration
        starts = {round(c - self.clip_start, 4) for c in (self.cuts or [])}
        starts |= {round(a - self.clip_start, 4) for a, _ in self.ranges[1:]}
        starts |= {round(b - self.clip_start, 4) for _, b in self.ranges[:-1]}
        bounds = [0.0, *sorted(s for s in starts if 0.0 < s < duration), duration]
        shots = [Shot(a, b) for a, b in itertools.pairwise(bounds) if b > a]
        if not shots:
            return [Shot(0.0, max(duration, 0.0))]
        return _merge_short_shots(shots, MIN_SHOT_S)

    def covers(self, start: float, end: float) -> bool:
        return any(a <= start + 1e-3 and end - 1e-3 <= b for a, b in self.ranges)

    def cover_time(self, start: float, end: float, scene_cuts: list[float] | None = None) -> float | None:
        """thumbnails.best_frame_time's choice, from the frames already scored; None when this
        look did not read [start, end] (the caller then reads it the old way)."""
        if not self.cover_scored or not self.covers(start, end):
            return None
        margin = min(0.6, (end - start) / 4)
        cuts = scene_cuts or []
        best_t, best_score = (start + end) / 2, -1.0
        for t, score in self.cover:
            if not (start + margin - 1e-6 <= t <= end - margin + 1e-6):
                continue
            if any(abs(t - c) < 0.4 for c in cuts):
                continue
            if score > best_score:
                best_t, best_score = t, score
        return round(best_t, 3)

    def edge_columns(self, t: float) -> np.ndarray | None:
        """Edge pixels per column of the frame nearest ``t`` (None when none is near)."""
        best = min(self.edges, key=lambda e: abs(e[0] - t), default=None)
        if best is None or abs(best[0] - t) > EDGE_NEAR_S:
            return None
        return best[1]

    def summary(self) -> dict:
        return {"seconds": round(self.seconds, 2), "frames": self.frames, "rate": round(self.sample_fps, 2),
                "faces": None if self.faces is None
                else len(self.faces), "cuts": None if self.cuts is None else len(self.cuts),
                "parts": len(self.ranges), "problems": self.problems,
                **({"shake": round(self.shake.level, 3)} if self.shake is not None else {})}


# ------------------------------------------------------------------------------- the cache
_cache: OrderedDict[tuple, Look] = OrderedDict()
_cache_lock = threading.Lock()


def _key(video: Path, clip_start: float, clip_end: float, ranges: list[tuple[float, float]]) -> tuple:
    stat = video.stat()
    return (str(video), stat.st_size, stat.st_mtime_ns, round(clip_start, 3), round(clip_end, 3),
            tuple((round(a, 3), round(b, 3)) for a, b in ranges))


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


def scan_ranges(clip_start: float, clip_end: float, keep: list[tuple[float, float]] | None) -> list[tuple[float, float]]:
    """The stretches of source to read: the whole clip, unless its kept parts lie far apart (an
    editorial timeline), then each group of parts with a second either side."""
    if not keep:
        return [(clip_start, clip_end)]
    spans = sorted((max(clip_start, a - 1.0), min(clip_end, b + 1.0)) for a, b in keep if b > a)
    merged: list[list[float]] = []
    for a, b in spans:
        if merged and a - merged[-1][1] < SPLIT_GAP_S:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    if len(merged) <= 1:
        return [(clip_start, clip_end)]
    return [(a, b) for a, b in merged if b - a > 0.05]


def look(video: Path, *, clip_start: float, clip_end: float, keep: list[tuple[float, float]] | None = None,
         probe=None, faces: bool = True, shake: bool = False, cancelled: Callable[[], bool] | None = None) -> Look:
    """What one read of [clip_start, clip_end] finds, from memory when this clip was read before.
    ``shake``: also measure the camera shake (stabilize.py).

    Raises ScanFailed (do it the old way) or vff.Cancelled.
    """
    ranges = scan_ranges(clip_start, clip_end, keep)
    try:
        key = _key(video, clip_start, clip_end, ranges)
    except OSError as exc:
        raise ScanFailed(f"the clip's video can't be read: {exc}") from exc
    with _cache_lock:
        found = _cache.get(key)
        if found is not None and (found.faces is not None or not faces) and \
                (found.shake is not None or not shake or any(p.startswith("shake") for p in found.problems)):
            _cache.move_to_end(key)
            return found
    result = _scan(video, clip_start, clip_end, ranges, probe=probe, want_faces=faces, want_shake=shake,
                   cancelled=cancelled)
    with _cache_lock:
        _cache[key] = result
        _cache.move_to_end(key)
        while len(_cache) > CACHE_SIZE:
            _cache.popitem(last=False)
    return result


# ------------------------------------------------------------------------------- the read
def _even(n: float) -> int:
    return max(2, round(n / 2) * 2)


def frame_size(width: int, height: int, long_side: int = LONG_SIDE) -> tuple[int, int]:
    """(width, height) with the long side at most ``long_side`` (never enlarged), even numbers."""
    scale = min(1.0, long_side / max(width, height))
    return _even(width * scale), _even(height * scale)


def shot_size(width: int, height: int) -> tuple[int, int]:
    """The size PySceneDetect scores frames at: the long side at 256 px (scene_manager.py)."""
    factor = max(width, height) / SHOT_LONG_SIDE
    if factor <= 1.0:
        return width, height
    return max(1, round(width / factor)), max(1, round(height / factor))


class _Reader:
    """One consumer of the frame stream: a thread reading from its own bounded queue. It always
    drains its queue, even after a failure, so the stream is never held up by it."""

    def __init__(self, name: str, stop: threading.Event):
        self.queue: queue.Queue = queue.Queue(maxsize=QUEUE_FRAMES)
        self.error: BaseException | None = None
        self.stop = stop
        self.thread = threading.Thread(target=self._run, name=f"clipscan-{name}", daemon=True)

    def start(self) -> _Reader:
        self.thread.start()
        return self

    def _run(self) -> None:
        try:
            self.open()
        except Exception as exc:  # noqa: BLE001 - reported through .error; the stream goes on
            self.error = exc
        try:
            while (item := self.queue.get()) is not None:
                if self.error is not None or self.stop.is_set():
                    continue
                try:
                    self.take(*item)
                except Exception as exc:  # noqa: BLE001 - as above
                    self.error = exc
            if self.error is None and not self.stop.is_set():
                try:
                    self.finish()
                except Exception as exc:  # noqa: BLE001 - as above
                    self.error = exc
        finally:
            try:
                self.close()
            except Exception as exc:  # noqa: BLE001 - closing a model must not hide a result
                log.debug("Closing %s failed: %s", self.thread.name, exc)

    def open(self) -> None: ...
    def take(self, t: float, frame: np.ndarray) -> None: ...
    def finish(self) -> None: ...
    def close(self) -> None: ...


class _FaceTile(_Reader):
    """MediaPipe's face landmarker on one tile of every frame (VIDEO mode, as faces.sample_faces)."""

    def __init__(self, tile: tuple, clip_start: float, stop: threading.Event):
        super().__init__(f"faces-{tile[0]}", stop)
        self.tile = tile
        self.clip_start = clip_start
        self.found: dict[float, list[FaceObservation]] = {}
        self.landmarker = None

    def open(self) -> None:
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python.vision import FaceLandmarker, FaceLandmarkerOptions, RunningMode

        from . import models

        self.mp = mp
        self.landmarker = FaceLandmarker.create_from_options(FaceLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(models.ensure("face_landmarker"))),
            running_mode=RunningMode.VIDEO, num_faces=MAX_FACES,
            min_face_detection_confidence=0.4, min_tracking_confidence=0.4))

    def take(self, t: float, frame: np.ndarray) -> None:
        key, x0, y0, side_w, side_h = self.tile
        crop = frame if key == "full" else frame[y0:y0 + side_h, x0:x0 + side_w]
        relative = t - self.clip_start
        image = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(crop))
        # VIDEO mode demands increasing whole milliseconds.
        result = self.landmarker.detect_for_video(image, round(relative * 1000))
        seen = [_to_observation_offset(lm, relative, side_w, side_h, x0, y0) for lm in result.face_landmarks or []]
        self.found[t] = [o for o in seen if o is not None]

    def close(self) -> None:
        if self.landmarker is not None:
            self.landmarker.close()


class _CoverAndEdges(_Reader):
    """The cover's score every other frame, and the edge columns of every frame."""

    def __init__(self, size: tuple[int, int], first_frames: list[int], fps: float, step: int,
                 stop: threading.Event):
        super().__init__("cover", stop)
        self.first_frames, self.fps, self.step = first_frames, fps, step
        width, height = size
        self.cover_size = (COVER_WIDTH, _even(height * COVER_WIDTH / width)) if width > COVER_WIDTH else (width, height)
        self.edge_size = (EDGE_WIDTH, _even(height * EDGE_WIDTH / width)) if width > EDGE_WIDTH else (width, height)
        self.cover: list[tuple[float, float]] = []
        self.edges: list[tuple[float, np.ndarray]] = []
        self.detector = None

    def open(self) -> None:
        import cv2

        self.cv2 = cv2
        try:
            import mediapipe as mp
            from mediapipe.tasks.python import BaseOptions
            from mediapipe.tasks.python.vision import FaceDetector, FaceDetectorOptions

            from . import models
            from .thumbnails import COVER_FACE_CONFIDENCE

            self.mp = mp
            self.detector = FaceDetector.create_from_options(FaceDetectorOptions(
                base_options=BaseOptions(model_asset_path=str(models.ensure("face_detector"))),
                min_detection_confidence=COVER_FACE_CONFIDENCE))
        except Exception as exc:  # noqa: BLE001 - the cover is then chosen without faces, as before
            log.debug("Face detector unavailable for the cover: %s", exc)

    def take(self, t: float, frame: np.ndarray) -> None:
        from .thumbnails import frame_score

        cv2 = self.cv2
        small = cv2.resize(frame, self.edge_size, interpolation=cv2.INTER_AREA)
        edges = cv2.Canny(cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), 80, 160) > 0
        self.edges.append((t, edges.sum(axis=0).astype(np.int32)))
        # Every other frame, counted from the first frame of its part (about 2 a second, as before).
        number = round(t * self.fps)
        first = max((f for f in self.first_frames if f <= number), default=self.first_frames[0])
        if (number - first) // self.step % 2 == 0:
            cover = cv2.resize(frame, self.cover_size, interpolation=cv2.INTER_AREA)
            self.cover.append((t, frame_score(cover, self.detector, getattr(self, "mp", None))))

    def close(self) -> None:
        if self.detector is not None:
            self.detector.close()


class _Shots(_Reader):
    """PySceneDetect's content detector, fed every frame of the small stream (frame numbers)."""

    def __init__(self, fps: float, stop: threading.Event):
        super().__init__("shots", stop)
        self.fps = fps
        self.cut_frames: list[int] = []
        self.last = None

    def open(self) -> None:
        from scenedetect import ContentDetector, FrameTimecode

        self.FrameTimecode = FrameTimecode
        self.detector = ContentDetector(threshold=DEFAULT_THRESHOLD)

    def take(self, frame_number: float, frame: np.ndarray) -> None:
        timecode = self.FrameTimecode(round(frame_number), fps=self.fps)
        self.cut_frames += [c.frame_num for c in self.detector.process_frame(timecode, frame)]
        self.last = timecode

    def finish(self) -> None:
        if self.last is not None:
            self.cut_frames += [c.frame_num for c in self.detector.post_process(self.last)]


class _Shake(_Reader):
    """The shake meter (stabilize.ShakeMeter), fed every frame of the small stream (frame numbers)."""

    def __init__(self, fps: float, stop: threading.Event):
        super().__init__("shake", stop)
        self.meter = ShakeMeter(fps)

    def open(self) -> None:
        import cv2

        self.cv2 = cv2

    def take(self, frame_number: float, frame: np.ndarray) -> None:
        self.meter.add(round(frame_number), self.cv2.cvtColor(frame, self.cv2.COLOR_BGR2GRAY))


def _pump(pipe, size: tuple[int, int], items: Callable[[int], float], sinks: list[_Reader],
          stop: threading.Event, counts: dict, name: str) -> None:
    """Read raw frames from ``pipe`` and hand each to every sink; counts what was read."""
    width, height = size
    frame_bytes = width * height * 3
    index = 0
    leftover = 0
    try:
        while not stop.is_set():
            buf = pipe.read(frame_bytes)
            if len(buf) < frame_bytes:
                leftover = len(buf)
                break
            frame = np.frombuffer(buf, dtype=np.uint8).reshape(height, width, 3)
            item = (items(index), frame)
            for sink in sinks:
                sink.queue.put(item)
            index += 1
    except (OSError, ValueError) as exc:  # the pipe closed under us (cancelled): reported below
        counts[f"{name}_error"] = str(exc)
    finally:
        counts[name] = index
        counts[f"{name}_leftover"] = leftover


def _scan(video: Path, clip_start: float, clip_end: float, ranges: list[tuple[float, float]], *, probe,
          want_faces: bool, cancelled: Callable[[], bool] | None, want_shake: bool = False) -> Look:
    from . import ffmpeg_tools

    started = time.perf_counter()
    info = probe or ffmpeg_tools.probe(video)
    if not info.has_video or not info.width or not info.height:
        raise ScanFailed("no picture to look at")
    fps = float(info.fps or 0.0)
    if fps <= 1.0:
        raise ScanFailed("the frame rate is unknown")
    src_w, src_h = int(info.width), int(info.height)
    big = frame_size(src_w, src_h)
    small = shot_size(src_w, src_h)
    step = max(1, round(fps / FPS))
    # Frame numbers must be exact (a cut is a frame): each part is read from half a frame before
    # its first frame, so which frame comes first never hangs on how FFmpeg rounds.
    first_frames = [math.ceil(a * fps - 1e-6) for a, _ in ranges]
    result = Look(video=str(video), clip_start=clip_start, clip_end=clip_end, ranges=ranges,
                  source_size=(src_w, src_h), frame_size=big, sample_fps=fps / step)
    stop = threading.Event()
    tiles = [_FaceTile(tile, clip_start, stop) for tile in _tiles(*big)] if want_faces else []
    cover = _CoverAndEdges(big, first_frames, fps, step, stop)
    shots = _Shots(fps, stop)
    shaker = _Shake(fps, stop) if want_shake else None
    readers = [r.start() for r in (*tiles, cover, shots, *([shaker] if shaker else []))]
    frames = 0
    try:
        for (_a, b), first_frame in zip(ranges, first_frames, strict=True):
            if cancelled and cancelled():
                raise vff.Cancelled("Cancelled")
            seek = max(0.0, (first_frame - 0.5) / fps)
            counts: dict = {}
            proc = subprocess.Popen(
                ["ffmpeg", "-hide_banner", "-nostats", "-v", "quiet", "-nostdin", "-ss", f"{seek:.6f}",
                 "-t", f"{max(0.1, b - seek):.6f}", "-i", str(video), "-an", "-sn", "-dn", "-filter_complex",
                 # Every step-th frame by number: the n-th frame out is frame first_frame + n * step.
                 (f"[0:v:0]split=2[a][b];[a]select='not(mod(n\\,{step}))',scale={big[0]}:{big[1]}[big];"
                  f"[b]scale={small[0]}:{small[1]}:flags=bilinear[small]"),
                 # passthrough: raw video otherwise repeats the first frame when it starts after 0.
                 "-map", "[big]", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1",
                 # The second stream goes out on the error channel (FFmpeg logs nothing: -v quiet),
                 # the one other pipe every platform gives a child process.
                 "-map", "[small]", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:2"],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL)
            pumps = [
                threading.Thread(target=_pump, args=(proc.stdout, big,
                                                     lambda i, f=first_frame: (f + i * step) / fps,
                                                     [*tiles, cover], stop, counts, "big"), daemon=True),
                threading.Thread(target=_pump, args=(proc.stderr, small, lambda i, f=first_frame: f + i,
                                                     [shots, *([shaker] if shaker else [])], stop, counts, "small"),
                                 daemon=True),
            ]
            for pump in pumps:
                pump.start()
            try:
                while any(p.is_alive() for p in pumps):
                    for pump in pumps:
                        pump.join(timeout=0.25)
                    if cancelled and cancelled():
                        stop.set()
                        raise vff.Cancelled("Cancelled")
                code = proc.wait(timeout=30)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                for pump in pumps:
                    pump.join(timeout=5)
                for pipe in (proc.stdout, proc.stderr):
                    pipe.close()
            if code != 0:
                raise ScanFailed(f"FFmpeg stopped with code {code}")
            if counts.get("small_leftover") or counts.get("big_leftover"):
                # Anything but whole frames (stray text on the error channel) would shift every
                # frame after it: don't trust this read.
                raise ScanFailed("the frame stream was not whole frames")
            if counts.get("big_error") or counts.get("small_error"):
                raise ScanFailed(f"reading the frames failed: {counts.get('big_error') or counts.get('small_error')}")
            if counts.get("big", 0) == 0:
                raise ScanFailed("no frames were read")
            frames += counts["big"]
    except BaseException:
        stop.set()
        raise
    finally:
        for reader in readers:
            reader.queue.put(None)
        for reader in readers:
            reader.thread.join(timeout=60)

    result.frames = frames
    sx, sy = src_w / big[0], src_h / big[1]
    if want_faces:
        failed = next((t.error for t in tiles if t.error is not None), None)
        if failed is not None:
            result.problems.append(f"faces: {failed}")
            log.warning("Face tracking in one read failed (%s); the clip is framed the old way", failed)
        else:
            observations: list[FaceObservation] = []
            for t in sorted({t for tile in tiles for t in tile.found}):
                for o in _dedupe([o for tile in tiles for o in tile.found.get(t, [])]):
                    observations.append(FaceObservation(t=o.t, cx=o.cx * sx, cy=o.cy * sy, width=o.width * sx,
                                                        height=o.height * sy, eye_y=o.eye_y * sy, mar=o.mar))
            result.faces = observations
    if shots.error is not None:
        result.problems.append(f"shots: {shots.error}")
        log.warning("Shot changes in one read failed (%s); they are found the old way", shots.error)
    else:
        result.cuts = [round(n / fps, 4) for n in sorted(set(shots.cut_frames))]
    if shaker is not None:
        if shaker.error is not None:
            result.problems.append(f"shake: {shaker.error}")
            log.warning("Measuring the shake in one read failed (%s); it is measured on its own", shaker.error)
        else:
            cut_frames = [round(c * fps) for c in result.cuts or []]
            result.shake = shaker.meter.result(src_w, src_h, cuts=cut_frames)
    if cover.error is not None:
        result.problems.append(f"cover: {cover.error}")
        log.warning("Cover scoring in one read failed (%s); the cover is chosen the old way", cover.error)
    else:
        result.cover, result.edges, result.cover_scored = cover.cover, cover.edges, True
    result.seconds = time.perf_counter() - started
    log.info("Looked at %.1f s of %s once: %d frames, %s face(s), %s cut(s) in %.1f s", clip_end - clip_start,
             video.name, frames, "?" if result.faces is None else len(result.faces),
             "?" if result.cuts is None else len(result.cuts), result.seconds)
    return result
