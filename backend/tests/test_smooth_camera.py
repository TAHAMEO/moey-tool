"""0.7.0: the 9:16 camera moves by fractions of a pixel (media/smooth_camera.py) — real renders."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

from clipforge.media import render, smooth_camera
from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not installed")

#: Width of one stripe of the test picture, in source pixels.
PERIOD = 64


def _still_source(path: Path, seconds: float = 4.0) -> Path:
    """A still picture of soft vertical stripes (a sine wave across the width) as video: every movement
    in the Short is the camera's, and the stripes' phase gives each frame's position to ~0.01 pixel."""
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "nullsrc=size=1920x1080", "-vf",
                    f"geq=lum='128+90*sin(2*PI*X/{PERIOD})':cb=128:cr=128,format=yuv420p", "-frames:v", "1",
                    str(path.with_suffix(".png"))], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", "30", "-t", str(seconds), "-i",
                    str(path.with_suffix(".png")), "-f", "lavfi", "-i", f"sine=frequency=200:duration={seconds}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(path)], check=True)
    return path


def _pan(seconds: float = 4.0) -> CropPath:
    """A slow pan: 12 source pixels a second (0.4 a frame), the kind that used to stutter."""
    keys = [CropKeyframe(t / 2, 300 + 12 * t / 2, 0.0) for t in range(int(seconds * 2) + 1)]
    return CropPath(1920, 1080, [CropSegment(0.0, seconds, 608, 1080, keyframes=keys)])


def _shifts(video: Path) -> np.ndarray:
    """Horizontal movement between consecutive frames, in output pixels, from the stripes' phase."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                         check=True, capture_output=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 1920, 1080).astype(np.float64)
    period = PERIOD * 1080 / 608  # the stripes, enlarged with the 608-wide window
    x = np.arange(1080)
    rows = frames[:, 400:1500].mean(axis=1)
    phase = np.unwrap(np.angle(rows @ np.exp(-2j * np.pi * x / period)))
    return np.diff(phase * period / (2 * np.pi))  # the camera moving right moves the picture left


def test_the_self_test_finds_how_perspective_counts_frames():
    assert smooth_camera.perspective_frame_offset() in (0, 1)


def test_a_still_shot_keeps_the_classic_crop():
    still = CropSegment(0.0, 2.0, 608, 1080, keyframes=[CropKeyframe(0.0, 300.0, 0.0), CropKeyframe(2.0, 300.0, 0.0)])
    assert smooth_camera.smooth_crop_filter(still, fps=30, source_width=1920, source_height=1080, frame_offset=1) is None


@pytest.mark.parametrize("smooth", [False, True])
def test_a_slow_pan_glides_instead_of_stepping(tmp_path, smooth):
    src = _still_source(tmp_path / "src.mp4")
    plan = render.plan_edits(0.0, 4.0, [], [], remove_silences=False, aspect="9:16", caption_style="bold_pop",
                             burn_captions=False, punch_in=False, loudness_lufs=-14.0, music=None, music_db=-22.0,
                             watermark=None, watermark_position="top_right", fps=30)
    plan.fade_in = plan.fade_out = False
    plan.smooth_camera = smooth
    out = tmp_path / "clip.mp4"
    decisions = render.render(src, plan, [], out, tmp_path / "work", has_video=True, has_audio=True, crop_path=_pan())
    assert decisions["smooth_camera"] is smooth
    shifts = _shifts(out)[2:-2]
    expected = 0.4 * 1080 / 608  # 0.4 source pixel a frame, enlarged to the 1080-wide Short
    assert abs(shifts.mean() - expected) < 0.05, shifts.mean()
    still_frames = float(np.mean(np.abs(shifts) < 0.05))
    if smooth:
        # Every frame moves, by the same amount.
        assert still_frames == 0.0 and shifts.std() < 0.1 and shifts.max() < 1.2, (still_frames, shifts.std())
    else:
        # Before 0.7.0 (and with smooth camera off): the camera stands still, then jumps.
        assert still_frames > 0.5 and shifts.max() > 3.0, (still_frames, shifts.max())
