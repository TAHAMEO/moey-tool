"""Shorts quality fixes: clean cut points, no choppy pieces, calm openings, frame rate, framing of
square videos and close-ups, and no console windows on Windows.

Cut points are tested on a synthetic waveform (tone bursts = words); rendering with REAL FFmpeg on
synthetic media (frame rates and frame sizes are probed from the output files).
"""

from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np
import pytest

from clipforge import winconsole
from clipforge.media import cutpoints, ffmpeg_tools, render
from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy
from clipforge.vendor.autoclip.reframe.smoothing import smooth_series

RATE = 16_000


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


def _wav(path: Path, words: list[tuple[float, float]], duration: float) -> Path:
    """Tone bursts (440 Hz, 5 ms ramps) where the words are; faint noise elsewhere."""
    t = np.arange(int(duration * RATE)) / RATE
    rng = np.random.default_rng(0)
    signal = rng.normal(0, 0.001, t.size)
    for a, b in words:
        inside = (t >= a) & (t < b)
        ramp = np.clip(np.minimum(t - a, b - t) / 0.005, 0, 1)
        signal += np.where(inside, 0.3 * np.sin(2 * np.pi * 440 * t) * ramp, 0.0)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(RATE)
        handle.writeframes((np.clip(signal, -1, 1) * 32767).astype(np.int16).tobytes())
    return path


# Words on the waveform: A 0.2-1.4, pause, B 2.3-2.9 + C 2.9-3.5 (no gap), pause, D 4.5-5.1.
AUDIO_WORDS = [(0.2, 1.4), (2.3, 2.9), (2.9, 3.5), (4.5, 5.1)]


@pytest.fixture
def speech_wav(tmp_path):
    return _wav(tmp_path / "asr.wav", AUDIO_WORDS, 5.6)


# ------------------------------------------------------------------ cut points on the waveform
def test_a_pause_cut_never_clips_the_end_of_a_word(speech_wav):
    # Silence detection (half-second windows) put the cut 150 ms inside the tail of word A.
    (a, b), = cutpoints.refine(speech_wav, [(1.25, 2.15)], kinds=["pause"])[0]
    assert a >= 1.4 + 0.05  # after the word, with a guard of quiet kept
    assert b <= 2.3 - 0.05  # before the next word
    assert b - a > 0.6       # still a real cut


def test_a_cut_with_no_clean_place_is_skipped(speech_wav):
    # A filler cut in the middle of continuous speech (B runs straight into C): no quiet point near.
    cuts, report = cutpoints.refine(speech_wav, [(2.85, 2.95)], kinds=["speech"])
    assert cuts == [] and report["dropped"] == 1


def test_a_clean_pause_cut_stays_put(speech_wav):
    (a, b), = cutpoints.refine(speech_wav, [(3.7, 4.3)], kinds=["pause"])[0]
    assert abs(a - 3.7) <= 0.05 and abs(b - 4.3) <= 0.05


def test_without_audio_cuts_are_unchanged():
    assert cutpoints.refine(None, [(1.0, 2.0)])[0] == [(1.0, 2.0)]


def test_plan_edits_checks_its_cuts_on_the_waveform(speech_wav):
    # The speech engine says word A ends at 1.05 (it really ends at 1.4); the loudness windows say
    # the pause starts at 1.1: without the waveform check the cut clips the last 150 ms of A.
    words = [{"text": "Alpha", "start": 0.2, "end": 1.05}, {"text": "bravo", "start": 2.3, "end": 2.9},
             {"text": "charlie.", "start": 2.9, "end": 3.5}, {"text": "Delta.", "start": 4.5, "end": 5.1}]
    blind = render.plan_edits(0.0, 5.6, [(1.1, 2.3)], words, min_silence_s=0.5)
    assert blind.keep[0][1] < 1.4  # the old behaviour: cut inside the word
    plan = render.plan_edits(0.0, 5.6, [(1.1, 2.3)], words, min_silence_s=0.5, wav=speech_wav)
    assert plan.keep[0][1] >= 1.45 and plan.keep[1][0] <= 2.25
    assert any("on the waveform" in note for note in plan.notes)


# ------------------------------------------------------------------ no choppy pieces
def test_short_pieces_are_tidied():
    words = [{"text": "One.", "start": 0.1, "end": 1.8}, {"text": "So,", "start": 2.3, "end": 2.6},
             {"text": "two.", "start": 3.9, "end": 5.0}]
    # Two cuts leave a 0.4 s piece holding the word "So": it is joined across the shorter cut.
    keep, report = cutpoints.tidy_pieces([(0.0, 2.0), (2.25, 2.65), (3.8, 5.0)], words, min_piece_s=0.8)
    assert keep == [(0.0, 2.65), (3.8, 5.0)] and report["joined"] == 1
    # A sliver with no words in it (a breath, a click) is removed instead.
    keep, report = cutpoints.tidy_pieces([(0.0, 2.0), (3.0, 3.3), (3.8, 5.0)], words, min_piece_s=0.8)
    assert keep == [(0.0, 2.0), (3.8, 5.0)] and report["dropped"] == 1
    # Nothing short: unchanged.
    assert cutpoints.tidy_pieces([(0.0, 2.0), (3.8, 5.0)], words)[0] == [(0.0, 2.0), (3.8, 5.0)]


# ------------------------------------------------------------------ calm opening, honest punch-ins
def _plan(keep, **options) -> render.EditPlan:
    return render.EditPlan(clip_start=keep[0][0], clip_end=keep[-1][1], keep=keep, **options)


def test_no_punch_in_during_the_opening_or_on_short_pieces():
    seg = CropSegment(0.0, 30.0, 608, 1080, [CropKeyframe(0.0, 600.0, 0.0)], Strategy.TRACK)
    plan = _plan([(0.0, 1.0), (2.0, 4.0), (5.0, 8.0), (9.0, 10.0), (11.0, 14.0), (15.0, 18.0)])
    pieces = render._pieces(plan, CropPath(1920, 1080, [seg]))
    # Output starts 0, 1, 3, 6, 7, 10 s. Piece 1 starts in the opening (1 s): no; piece 2: in;
    # piece 3 is 1 s long: no; piece 4: in again (the previous one was not zoomed); piece 5: out.
    assert render.punch_flags(plan, pieces) == [False, False, True, False, True, False]
    assert render.punch_flags(_plan(plan.keep, punch_in=False), pieces) == [False] * 6


def test_a_crop_segment_change_without_a_cut_never_zooms():
    # One kept interval split by the reframer into two crop segments (a framing change, no cut).
    segs = [CropSegment(0.0, 4.0, 608, 1080, [CropKeyframe(0.0, 600.0, 0.0)], Strategy.TRACK),
            CropSegment(4.0, 10.0, 608, 1080, [CropKeyframe(4.0, 700.0, 0.0)], Strategy.TRACK)]
    plan = _plan([(0.0, 10.0)])
    pieces = render._pieces(plan, CropPath(1920, 1080, segs))
    assert len(pieces) == 2 and render.punch_flags(plan, pieces) == [False, False]


def test_reframing_starts_still_and_eases_its_moves():
    rng = np.random.default_rng(1)
    # A bad first detection (420), the subject steady at 500, then moving to 700 at t = 5 s.
    samples = [(0.0, 420.0)] + [(i / 4, 500 + rng.normal(0, 3)) for i in range(1, 20)] + \
        [(i / 4, 700.0) for i in range(20, 48)]
    out = smooth_series(samples)
    values = np.array([v for _, v in out])
    times = np.array([t for t, _ in out])
    opening = values[times <= 1.0]
    assert np.ptp(opening) < 0.5 and abs(opening[0] - 500) < 5  # no drift from the bad first sample
    speed = np.diff(values) / np.diff(times)
    accel = np.diff(speed) / np.diff(times)[1:]
    assert values[-1] > 680 and np.abs(speed).max() <= 261  # it follows, never faster than the clamp
    assert np.abs(accel).max() < 600  # eased: the raw clamped path jumps 0 -> 260 px/s in one step


# ------------------------------------------------------------------ framing of square videos and close-ups
def _path(src_w: int, src_h: int, subject_width: float = 0.0) -> CropPath:
    crop_w = round(src_h * 9 / 16) // 2 * 2
    seg = CropSegment(0.0, 10.0, crop_w, src_h, [CropKeyframe(0.0, (src_w - crop_w) / 2, 0.0)], Strategy.TRACK,
                      subject_width=subject_width)
    return CropPath(src_w, src_h, [seg])


def test_square_video_gets_a_wider_window_not_a_blown_up_slice():
    path = _path(1080, 1080, subject_width=300)
    plan = _plan([(0.0, 10.0)], framing="auto")
    render.apply_framing(path, plan)
    seg = path.segments[0]
    assert seg.fit and seg.width == 864 and seg.height == 1080  # 4:5 window over a blurred fill
    assert seg.keyframes[0].x == pytest.approx((1080 - 864) / 2)  # still centred on the person
    assert any("4:5" in note for note in plan.notes)


def test_wide_video_is_cropped_as_before_unless_it_is_a_close_up():
    normal = _path(1920, 1080, subject_width=200)
    render.apply_framing(normal, _plan([(0.0, 10.0)], framing="auto"))
    assert not normal.segments[0].fit and normal.segments[0].width == 608
    close_up = _path(1920, 1080, subject_width=420)  # the face would fill 70 % of the 9:16 frame
    render.apply_framing(close_up, _plan([(0.0, 10.0)], framing="auto"))
    assert close_up.segments[0].fit and close_up.segments[0].width == 864


def test_fill_and_fit_framing():
    filled = _path(1080, 1080)
    render.apply_framing(filled, _plan([(0.0, 10.0)], framing="fill"))
    assert not filled.segments[0].fit
    whole = _path(1080, 1080)
    render.apply_framing(whole, _plan([(0.0, 10.0)], framing="fit"))
    assert whole.segments[0].fit and (whole.segments[0].width, whole.segments[0].height) == (1080, 1080)


@pytest.fixture(scope="module")
def square_video(tmp_path_factory):
    out = tmp_path_factory.mktemp("sq") / "square.mp4"
    # A fine checkerboard: sharp in the window, flat once blurred.
    checker = "nullsrc=s=1080x1080:r=30:d=4,geq=lum='if(mod(floor(X/12)+floor(Y/12),2),220,30)':cb=128:cr=128"
    _ffmpeg("-f", "lavfi", "-i", checker, "-f", "lavfi", "-i", "sine=f=330:d=4",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out))
    return out


def test_square_video_renders_its_window_over_a_blurred_fill(tmp_path, square_video):
    plan = render.plan_edits(0.0, 3.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False,
                             framing="auto")
    out = tmp_path / "square_916.mp4"
    decisions = render.render(square_video, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
    assert decisions["framing"] == "auto"
    info = ffmpeg_tools.probe(out)
    assert (info.width, info.height) == (1080, 1920)
    _t, image = next(iter(ffmpeg_tools.sample_frames(out, fps=1, width=1080, start_s=1.0, end_s=1.9)))
    # The window (1080x1350) sits in the middle; above and below is the blurred fill (little detail).
    band, middle = image[:250].astype(np.float32), image[800:1100].astype(np.float32)
    detail = lambda a: float(np.abs(np.diff(a, axis=1)).mean())
    assert detail(middle) > 3 * detail(band)


# ------------------------------------------------------------------ frame rate
def test_output_frame_rate_choice():
    assert render.output_fps("source", 25.0) == 25.0  # a 25 fps video is no longer forced to 30
    assert render.output_fps("source", 59.94) == pytest.approx(59.94)
    assert render.output_fps("source", 120.0) == 60.0
    assert render.output_fps("source", None) == 30.0
    assert render.output_fps("90", 30.0) == 90.0
    assert render._rate(29.97) == "30000/1001" and render._rate(60.0) == "60" and render._rate(25.0) == "25"


@pytest.fixture(scope="module")
def wide_video(tmp_path_factory):
    out = tmp_path_factory.mktemp("w") / "wide.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=4", "-f", "lavfi", "-i", "sine=f=330:d=4",
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out))
    return out


@pytest.mark.parametrize("fps", [60.0, 90.0])
def test_render_at_a_higher_frame_rate(tmp_path, wide_video, fps):
    plan = render.plan_edits(0.0, 3.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False, fps=fps)
    out = tmp_path / f"r{fps:g}.mp4"
    decisions = render.render(wide_video, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
    assert decisions["fps"] == fps
    qc = render.quality_check(out, expected_duration=plan.output_duration, aspect="9:16", loudness_target=-14.0,
                              expected_fps=fps)
    assert qc["passed"], qc["checks"]
    platform = next((c for c in qc["checks"] if c["name"] == "platform_frame_rate"), None)
    if fps > 60:
        # Honest: the platforms play at most 60 fps (non-blocking note) and get a 60 fps copy.
        assert platform is not None and not platform["ok"] and not platform["blocking"]
        copy = ffmpeg_tools.limit_frame_rate(out, tmp_path / "r60.mp4", 60.0)
        assert copy != out and ffmpeg_tools.probe(copy).fps == pytest.approx(60.0, abs=0.5)
    else:
        assert platform is None
        assert ffmpeg_tools.limit_frame_rate(out, tmp_path / "unused.mp4", 60.0) == out


def test_motion_interpolation_makes_new_frames(tmp_path, wide_video):
    plan = render.plan_edits(0.0, 1.5, [], [], remove_silences=False, aspect="9:16", burn_captions=False, fps=60.0,
                             interpolate=True)
    out = tmp_path / "interp.mp4"
    decisions = render.render(wide_video, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
    assert decisions["frame_interpolation"] is True
    assert ffmpeg_tools.probe(out).fps == pytest.approx(60.0, abs=0.5)


def test_the_edit_copy_keeps_the_source_frame_rate(tmp_path):
    src = tmp_path / "pal.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=640x360:r=50:d=2", "-c:v", "libx264", "-preset", "veryfast",
            "-pix_fmt", "yuv420p", str(src))
    mez = ffmpeg_tools.make_mezzanine(src, tmp_path / "mez.mp4", ffmpeg_tools.probe(src))
    assert ffmpeg_tools.probe(tmp_path / "mez.mp4").fps == pytest.approx(50.0, abs=0.1)
    assert mez.has_video


# ------------------------------------------------------------------ no console windows (Windows)
def test_console_programs_start_without_a_window():
    assert winconsole.flags_for(0) == winconsole.CREATE_NO_WINDOW
    assert winconsole.flags_for(0x200) == 0x200 | winconsole.CREATE_NO_WINDOW  # other flags are kept
    assert winconsole.flags_for(0x10) == 0x10  # a caller that asks for a console gets one
    assert winconsole.flags_for(0x8) == 0x8    # detached processes are left alone

    class FakePopen:
        def __init__(self, args, bufsize=-1, **kwargs):
            self.kwargs = kwargs

    assert winconsole.hide_console_windows(platform="win32", popen=FakePopen)
    assert FakePopen(["ffmpeg", "-version"]).kwargs["creationflags"] == winconsole.CREATE_NO_WINDOW
    assert FakePopen(["x"], creationflags=0x10).kwargs["creationflags"] == 0x10
    assert winconsole.hide_console_windows(platform="win32", popen=FakePopen)  # patched once only

    class Untouched:
        pass

    assert not winconsole.hide_console_windows(platform="linux", popen=Untouched)
    assert not hasattr(Untouched, "_clipforge_no_window")
