"""Shot boundary detection.

The crop path is computed per shot and never interpolated across a cut — panning
through an edit is the single most obvious "this was auto-reframed" artifact.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
import itertools

log = logging.getLogger(__name__)

#: PySceneDetect content-detector threshold. Lower finds more cuts. 27 is the
#: library default and holds up well on talking-head and podcast footage; going
#: lower starts firing on lighting changes and gesture blur.
DEFAULT_THRESHOLD = 27.0

#: Shots shorter than this are merged into their neighbour. A sub-second shot
#: isn't worth its own framing decision, and re-framing across one looks frantic.
MIN_SHOT_S = 0.5  # CLIPFORGE 0.8.6: was 0.8; a shot of three quarters of a second was framed for the people of the one before
#: CLIPFORGE 0.8.6: a cut between two pictures of the same colours (two chairs of one podcast studio) is no change for the
#: detector above. It is one when the picture itself changes this much from one frame to the next, stays changed, and
#: changes several times as much as the frames around it.
PICTURE_CHANGE, PICTURE_TIMES = 13.0, 3.0


@dataclass
class Shot:
    start_s: float
    end_s: float

    @property
    def duration_s(self) -> float:
        return self.end_s - self.start_s

    def contains(self, t: float) -> bool:
        return self.start_s <= t < self.end_s


def detect_shots(
    video: Path,
    *,
    start_s: float = 0.0,
    end_s: float | None = None,
    threshold: float = DEFAULT_THRESHOLD,
    min_shot_s: float = MIN_SHOT_S,
) -> list[Shot]:
    """Return shots within ``[start_s, end_s)``, in clip-relative seconds.

    Always returns at least one shot: footage with no detectable cuts is a
    single shot, not an error.
    """
    duration = (end_s - start_s) if end_s is not None else None

    try:
        shots = _detect_with_scenedetect(video, start_s, end_s, threshold)
    except Exception as exc:
        log.warning("Scene detection failed (%s); treating the clip as one shot.", exc)
        shots = []

    if end_s is not None:
        try:
            shots = _cut_further(shots or [Shot(0.0, end_s - start_s)], picture_cuts(video, start_s, end_s))
        except Exception as exc:
            log.warning("Looking for cuts in the picture failed: %s", exc)

    if not shots:
        return [Shot(0.0, duration if duration is not None else 0.0)]

    return _merge_short_shots(shots, min_shot_s)


def picture_cuts(video: Path, start_s: float, end_s: float) -> list[float]:
    """CLIPFORGE 0.8.6: the cuts between two pictures, clip time, from every frame at 64x36 (about 1 s for a minute of video)."""
    import subprocess

    import numpy as np

    from clipforge.media import ffmpeg_tools

    fps = ffmpeg_tools.probe(video).fps or 30.0
    out = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start_s:.3f}", "-t", f"{end_s - start_s:.3f}", "-i", str(video), "-an",
                          "-vf", f"fps={fps:.5f},scale=64:36:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                         capture_output=True, timeout=600, check=True).stdout
    frames = np.frombuffer(out, np.uint8)
    frames = frames[: len(frames) // 6912 * 6912].reshape(-1, 6912).astype(np.int16)
    if len(frames) < 12:
        return []
    change = np.abs(np.diff(frames, axis=0)).mean(axis=1)
    cuts: list[float] = []
    for k, size in enumerate(change):
        a, b = max(0, k - 10), k + 11
        usual = float(np.median(change[a:b]))
        clear = size >= PICTURE_CHANGE and size >= PICTURE_TIMES * usual
        calm = size >= PICTURE_CHANGE / 2 and size >= 5 * PICTURE_TIMES * max(usual, 0.2)  # two still pictures
        if not (clear or calm) or size < change[a:b].max():
            continue
        before, after = frames[max(0, k - 3)], frames[min(len(frames) - 1, k + 4)]
        if np.abs(after - before).mean() > 0.6 * size:  # a flash is over again
            cuts.append((k + 1) / fps)
    return cuts


def _cut_further(shots: list[Shot], cuts: list[float]) -> list[Shot]:
    out: list[Shot] = []
    for shot in shots:
        edges = [shot.start_s]
        for t in cuts:
            if edges[-1] + 0.2 < t < shot.end_s - 0.2:
                edges.append(t)
        edges.append(shot.end_s)
        out += [Shot(a, b) for a, b in itertools.pairwise(edges)]
    return out


def _detect_with_scenedetect(
    video: Path, start_s: float, end_s: float | None, threshold: float
) -> list[Shot]:
    from scenedetect import ContentDetector, SceneManager, open_video

    stream = open_video(str(video))
    manager = SceneManager()
    manager.add_detector(ContentDetector(threshold=threshold))

    if start_s > 0:
        stream.seek(start_s)

    manager.detect_scenes(video=stream, end_time=end_s, show_progress=False)
    scenes = manager.get_scene_list()

    shots: list[Shot] = []
    for scene_start, scene_end in scenes:
        # Rebase onto the clip's own timeline so downstream code never has to
        # care where the clip sat in the source.
        relative_start = max(0.0, scene_start.seconds - start_s)  # CLIPFORGE: .seconds (get_seconds deprecated)
        relative_end = scene_end.seconds - start_s
        if end_s is not None:
            relative_end = min(relative_end, end_s - start_s)
        if relative_end > relative_start:
            shots.append(Shot(relative_start, relative_end))

    return shots


def _merge_short_shots(shots: list[Shot], min_shot_s: float) -> list[Shot]:
    """Absorb sub-threshold shots into the neighbour they're closest to."""
    if len(shots) <= 1:
        return shots

    merged: list[Shot] = [shots[0]]
    for shot in shots[1:]:
        if shot.duration_s < min_shot_s or merged[-1].duration_s < min_shot_s:
            merged[-1] = Shot(merged[-1].start_s, shot.end_s)
        else:
            merged.append(shot)

    return merged
