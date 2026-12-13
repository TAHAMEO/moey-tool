"""0.8.1: shaky clips are stabilized automatically and cropped once (media/stabilize.py)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from clipforge.media import clipscan, ffmpeg_tools, render, stabilize
from clipforge.media.stabilize import Run, Shake, ShakeMeter, Stabilization
from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment


# ----------------------------------------------------------------- the shake meter
def _texture(width: int, height: int, seed: int) -> np.ndarray:
    """A still, detailed picture (blurred noise, stretched), as the meter's gray frames."""
    import cv2

    noise = np.random.default_rng(seed).uniform(0, 255, (height, width)).astype(np.float32)
    blurred = cv2.GaussianBlur(noise, (0, 0), 2.0)
    return np.clip((blurred - blurred.mean()) * 8 + 128, 0, 255).astype(np.uint8)


def _meter(positions: list[tuple[float, float]], *, fps: float = 30.0, cut_at: int | None = None,
           size: tuple[int, int] = (240, 136)) -> ShakeMeter:
    """A meter fed a window moving over a big still picture: ``positions`` (x, y) per frame; from frame
    ``cut_at`` on, a different picture (a hard cut)."""
    width, height = size
    pictures = [_texture(width + 400, height + 200, seed) for seed in (1, 2)]
    meter = ShakeMeter(fps)
    for n, (x, y) in enumerate(positions):
        picture = pictures[1 if cut_at is not None and n >= cut_at else 0]
        left, top = 200 + round(x), 100 + round(y)
        meter.add(n, picture[top:top + height, left:left + width])
    return meter


def _shaky_positions(frames: int, fps: float = 30.0, scale: float = 1.0) -> list[tuple[float, float]]:
    """Hand-held shake: a few pixels either way, several times a second."""
    t = np.arange(frames) / fps
    x = scale * (4 * np.sin(2 * np.pi * 2.3 * t) + 2 * np.sin(2 * np.pi * 5.1 * t + 0.5))
    y = scale * (3 * np.sin(2 * np.pi * 1.9 * t + 1) + 2 * np.sin(2 * np.pi * 4.3 * t))
    return list(zip(x.tolist(), y.tolist(), strict=True))


def test_a_steady_camera_measures_no_shake():
    shake = _meter([(0.0, 0.0)] * 90).result(1920, 1088)
    assert shake.level < 0.02 and not shake.shaky
    assert len(shake.runs) == 1 and shake.runs[0].first == 0 and shake.runs[0].last == 89


def test_hand_held_shake_is_measured_and_stabilizing_is_predicted_to_take_most_of_it_away():
    shake = _meter(_shaky_positions(90)).result(240, 136)
    # About 4 pixels of shake on a 136-pixel short side: ~3%.
    assert 1.5 < shake.level < 5 and shake.shaky
    assert shake.predicted <= 0.5 * shake.level and shake.helped() == list(shake.runs)
    # The same moves in a 4x bigger picture are a quarter of the share: still shaky.
    big = _meter(_shaky_positions(90)).result(960, 544)
    assert big.level == pytest.approx(shake.level, rel=0.05) and big.shaky


def test_a_fast_pan_is_not_shake_stabilizing_would_not_take_it_away():
    t = np.arange(90) / 30.0
    # A whip pan: 180 pixels in a second, then still.
    x = np.where(t < 1.0, 90 * (1 - np.cos(np.pi * t)), 180.0) - 90
    shake = _meter([(float(v), 0.0) for v in x]).result(240, 136)
    assert shake.level > 0.25  # the meter sees it move …
    assert not shake.shaky and not shake.helped()  # … and knows vid.stab could not steady it


def test_a_cut_splits_the_clip_into_runs_and_is_not_counted_as_shake():
    shake = _meter([(0.0, 0.0)] * 90, cut_at=45).result(240, 136)
    assert 45 in shake.breaks and shake.level < 0.05
    assert [(r.first, r.last) for r in shake.runs] == [(0, 44), (45, 89)]
    # A cut found elsewhere (the one read's shot changes) splits it too.
    told = _meter([(0.0, 0.0)] * 90).result(240, 136, cuts=[45])
    assert {45, 46} <= set(told.breaks) and len(told.runs) == 2
    # A jump in the frame numbers starts a new run; runs under a second are left out.
    meter = ShakeMeter(30.0)
    picture = _texture(240, 136, 3)
    for n in [*range(40), *range(100, 120)]:
        meter.add(n, picture)
    assert [(r.first, r.last) for r in meter.result(240, 136).runs] == [(0, 39)]


def test_a_clip_is_shaky_when_its_shake_is_big_enough_and_stabilizing_takes_half_of_it():
    assert Shake(level=1.0, predicted=0.4).shaky
    assert not Shake(level=1.0, predicted=0.6).shaky  # stabilizing would leave most of it
    assert not Shake(level=0.2, predicted=0.05).shaky  # too little to matter
    assert Run(0, 30, before=1.0, after=0.5).helps and not Run(0, 30, before=1.0, after=0.51).helps
    shake = Shake(level=1.0, predicted=0.4, runs=(Run(0, 60, 1.2, 0.2), Run(70, 100, 0.3, 0.29)), fps=30.0)
    assert shake.helped() == [shake.runs[0]]
    assert shake.to_dict()["runs"][0] == {"start_s": 0.0, "end_s": 2.0, "shake": 1.2, "after": 0.2, "stabilized": True}


# ----------------------------------------------------------------- vid.stab's motion data
_TRF = """VID.STAB 1
#      accuracy = 15
#     shakiness = 8
Frame 1 (List 0 [])
Frame 2 (List 2 [(LM 3 1 10 10 32 0.5 1.0),(LM 3 1 50 10 32 0.5 1.2)])
Frame 3 (List 2 [(LM 40 -30 10 10 32 0.5 20.0),(LM -25 12 50 10 32 0.5 18.0)])
Frame 4 (List 2 [(LM -2 0 10 10 32 0.5 1.0),(LM -2 1 50 10 32 0.5 0.9)])
Frame 5 (List 1 [(LM 1 -1 10 10 32 0.5 1.0)])
"""


def test_motion_data_is_emptied_at_cuts_where_stabilizing_does_not_help_and_where_it_is_not_camera_motion():
    text, frames, emptied = stabilize.clean_motions(_TRF, lambda n: n == 5)
    # Frame 3's fields match badly and disagree (a cut); frame 5 was asked for.
    assert emptied == [3, 5]
    assert [len(f) for f in frames] == [0, 2, 0, 2, 0]
    assert "Frame 3 (List 0 [])" in text and "Frame 5 (List 0 [])" in text
    assert text.startswith("VID.STAB 1\n#      accuracy = 15") and "Frame 2 (List 2 [(LM 3 1 10" in text
    assert stabilize.followed_share(_TRF, {2, 3, 4, 5}) == 1.0 and stabilize.followed_share(_TRF, {1, 2}) == 0.5
    with pytest.raises(stabilize.StabilizeFailed):
        stabilize.clean_motions("something else\nFrame 1 (List 0 [])\n", lambda n: False)
    with pytest.raises(stabilize.StabilizeFailed):
        stabilize.clean_motions("VID.STAB 1\n# nothing\n", lambda n: False)


def test_corrections_follow_vid_stab_and_the_margin_is_what_the_clip_needs_within_a_cap():
    # The camera steps 2 px right and back every frame: vid.stab moves each frame back by about 1 px.
    frames = [np.array([[2.0 if n % 2 else -2.0, 0.0, 0, 0, 32, 0.5, 1.0]]) for n in range(60)]
    moves = stabilize.corrections(frames, smoothing=20)
    assert np.abs(moves[10:50, 0]).max() == pytest.approx(1.0, abs=0.1) and not moves[:, 1].any()
    assert stabilize.margin_for(frames, 20, short_side=1080) == 4  # at least MIN_MARGIN_PX
    # A big drift is capped at 5% of the short side.
    drift = [np.array([[6.0, 0.0, 0, 0, 32, 0.5, 1.0]]) if n < 30 else np.array([[-6.0, 0, 0, 0, 32, 0.5, 1.0]])
             for n in range(60)]
    assert stabilize.margin_for(drift, 20, short_side=360) == 18
    assert stabilize.margin_for(drift, 20, short_side=4000) < 200
    assert stabilize.smoothing_for(30) == 20 and stabilize.smoothing_for(60) == 40


# ----------------------------------------------------------------- one crop
def test_a_window_is_kept_inside_the_margin_with_its_shape_and_centre():
    # A full-height window at the edge: moved in and made just smaller enough.
    x, y, w, h, scale = stabilize.inset_window(0, 0, 606, 1080, 1920, 1080, 30)
    assert (x, y) == (30, 30) and h == 1020 and w == pytest.approx(606 * 1020 / 1080, abs=2) and w % 2 == 0
    assert scale == pytest.approx(w / 606)
    # Room to spare: only moved in.
    x, y, w, h, scale = stabilize.inset_window(500, 0, 400, 300, 1920, 1080, 30)
    assert (x, y, w, h, scale) == (500, 30, 400, 300, 1.0)
    # The whole frame (a "fit" window): made smaller, same shape, same centre.
    x, y, w, h, scale = stabilize.inset_window(0, 0, 1920, 1080, 1920, 1080, 20)
    assert w <= 1880 and h <= 1040 and abs(w / h - 16 / 9) < 0.01 and scale < 1
    assert x + w / 2 == pytest.approx(960, abs=1) and y + h / 2 == pytest.approx(540, abs=1)


def test_every_window_of_a_crop_path_and_the_split_layout_is_inset():
    path = CropPath(source_width=1920, source_height=1080, segments=[
        CropSegment(0.0, 2.0, 608, 1080, keyframes=[CropKeyframe(0.0, 0.0, 0.0), CropKeyframe(1.0, 1312.0, 0.0)]),
        CropSegment(2.0, 4.0, 1920, 1080, keyframes=[]),
    ])
    inset, zoom = stabilize.inset_path(path, 24)
    assert zoom == pytest.approx(1080 / 1032, abs=0.01)
    for seg in inset.segments:
        assert seg.keyframes, "a window with no keyframes gets one where it is shown"
        for k in seg.keyframes:
            assert 24 <= k.x <= 1920 - 24 - seg.width and 24 <= k.y <= 1080 - 24 - seg.height
    assert inset.segments[0].width % 2 == 0 and inset.segments[0].height == 1032
    assert path.segments[0].width == 608, "the original path is left as it was"
    layout = stabilize.inset_layout({"kind": "split", "top": {"x": 0, "y": 0, "w": 960, "h": 540},
                                     "bottom": {"x": 960, "y": 540, "w": 960, "h": 540}}, 1920, 1080, 24)
    assert layout["kind"] == "split" and layout["top"]["x"] == 24 and layout["top"]["y"] == 24
    assert layout["bottom"]["x"] + layout["bottom"]["w"] <= 1920 - 24
    assert layout["bottom"]["y"] + layout["bottom"]["h"] <= 1080 - 24


def test_faces_are_moved_with_the_frames_they_were_seen_in():
    stab = Stabilization(True, shifts=np.array([[1.0, -2.0], [3.0, 4.0], [5.0, 6.0]]), first=30, fps=30.0)
    faces = [SimpleNamespace(t=0.0, cx=100.0, cy=200.0, eye_y=180.0), SimpleNamespace(t=1 / 30, cx=100.0, cy=200.0,
                                                                                     eye_y=180.0)]
    moved = stab.steady_faces(faces, clip_start=1.0)
    assert [(f.cx, f.cy, f.eye_y) for f in moved] == [(101.0, 198.0, 178.0), (103.0, 204.0, 184.0)]
    assert stab.shift_at(99.0) == (5.0, 6.0) and Stabilization(False).shift_at(1.0) == (0.0, 0.0)
    transform = Stabilization(True, margin=14, smoothing=20).transform("stab.trf")
    assert transform == ("vidstabtransform=input=stab.trf:smoothing=20:optzoom=0:zoom=0:maxangle=0:maxshift=14"
                         ":crop=black:interpol=no")


# ----------------------------------------------------------------- with FFmpeg
needs_vidstab = pytest.mark.skipif(shutil.which("ffmpeg") is None or not stabilize.available(),
                                   reason="FFmpeg with vid.stab not installed")

#: A still, detailed picture (vid.stab follows detail of enough contrast; the faint one it can't).
_PICTURE = "color=c=gray:s=960x540:r=30:d=4,noise=alls=100:allf=u,gblur=sigma=2,eq=contrast=8"
_FAINT = "color=c=gray:s=960x540:r=30:d=4,noise=alls=100:allf=u,gblur=sigma=3,eq=contrast=2.5"
#: A 640x360 window over it, shaken by hand-like movement (up to about 10 pixels either way).
_SHAKEN = "crop=640:360:x='160+7*sin(2*PI*t*2.3)+3*sin(2*PI*t*5.1+0.5)':y='90+5*sin(2*PI*t*1.9+1)+3*sin(2*PI*t*4.3)'"


def _clip(path: Path, picture: str, window: str) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", picture, "-f", "lavfi", "-i",
                    "sine=frequency=330:duration=4", "-vf", f"{window},format=yuv420p", "-c:v", "libx264", "-preset",
                    "ultrafast", "-crf", "16", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


@pytest.fixture(scope="module")
def clips(tmp_path_factory) -> SimpleNamespace:
    d = tmp_path_factory.mktemp("stabilize")
    return SimpleNamespace(dir=d, shaky=_clip(d / "shaky.mp4", _PICTURE, _SHAKEN),
                           steady=_clip(d / "steady.mp4", _PICTURE, "crop=640:360:160:90"),
                           faint=_clip(d / "faint.mp4", _FAINT, _SHAKEN))


def _edges(path: Path) -> float:
    """The darkest mean brightness of the outer 3 pixels on any side (black edges: ~16), over the frames
    but for the Short's fade to black at the end (and half a second at the start)."""
    info = ffmpeg_tools.probe(path)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, info.height, info.width).astype(float)
    skip = round(0.5 * info.fps)
    frames = frames[skip:-skip]
    sides = (frames[:, :, :3], frames[:, :, -3:], frames[:, :3, :], frames[:, -3:, :])
    return min(float(s.mean(axis=(1, 2)).min()) for s in sides)


def _short(clips, source: Path, name: str, stabilized: bool, aspect: str = "16:9") -> tuple[dict, Path]:
    clipscan.clear_cache()
    plan = render.plan_edits(0.0, 4.0, [], [], aspect=aspect, burn_captions=False, fade_in=False)
    plan.stabilize = stabilized
    out = clips.dir / f"{name}.mp4"
    decisions = render.render(source, plan, [], out, clips.dir / f"w_{name}", has_video=True, has_audio=True)
    return decisions, out


def _shake_of(path: Path) -> float:
    info = ffmpeg_tools.probe(path)
    return stabilize.measure(path, start=0.0, end=info.duration_s, info=info).level


@needs_vidstab
def test_the_shake_is_measured_before_anything_is_done(clips):
    info = ffmpeg_tools.probe(clips.shaky)
    shaky = stabilize.prepare(clips.shaky, clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)], info=info,
                              work_dir=clips.dir / "prep")
    assert shaky.stabilized and shaky.shake.shaky and shaky.reason is None
    assert 4 <= shaky.margin <= 18 and shaky.smoothing == 20 and shaky.moved >= 110
    assert shaky.motions.exists() and shaky.shifts is not None and np.abs(shaky.shifts).max() <= shaky.margin
    # The motion data is kept for the clip's other shapes: the second time costs nothing.
    again = stabilize.prepare(clips.shaky, clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)], info=info,
                              work_dir=clips.dir / "prep")
    assert again.margin == shaky.margin and again.moved == shaky.moved
    steady = stabilize.prepare(clips.steady, clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)],
                               info=ffmpeg_tools.probe(clips.steady), work_dir=clips.dir / "prep")
    assert not steady.stabilized and steady.reason == "steady" and steady.shake.level < 0.05
    # Shake vid.stab cannot follow (too little contrast) is left as it is, and says why.
    faint = stabilize.prepare(clips.faint, clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)],
                              info=ffmpeg_tools.probe(clips.faint), work_dir=clips.dir / "prep")
    assert faint.shake.shaky and not faint.stabilized and faint.reason.startswith("too little detail to follow")
    # An editor's timeline whose parts lie far apart is not stabilized.
    apart = stabilize.prepare(clips.shaky, clip_start=0.0, clip_end=60.0, keep=[(0.0, 2.0), (50.0, 52.0)], info=info,
                              work_dir=clips.dir / "prep")
    assert not apart.stabilized and apart.reason == "the clip's parts lie far apart in the video"


@needs_vidstab
@pytest.mark.slow
def test_a_shaky_clip_becomes_steady_and_is_cropped_once(clips):
    off, plain = _short(clips, clips.shaky, "shaky_off", False)
    on, steady = _short(clips, clips.shaky, "shaky_on", True)
    assert off["stabilize"] is None and on["stabilize"]["stabilized"]
    assert on["stabilize"]["method"] == "vidstab" and on["stabilize"]["zoom"] > 1.0
    assert any(n.startswith("Stabilized: shake") for n in on["notes"])
    before, after = _shake_of(plain), _shake_of(steady)
    assert after < 0.35 * before, (before, after)
    # The black edge vid.stab leaves is never in the picture: the crop keeps clear of it.
    assert _edges(steady) > 60 and _edges(plain) > 60
    assert ffmpeg_tools.probe(steady).width == ffmpeg_tools.probe(plain).width


@needs_vidstab
@pytest.mark.slow
def test_a_vertical_short_with_smooth_camera_is_stabilized_too(clips):
    off, plain = _short(clips, clips.shaky, "v_off", False, aspect="9:16")
    on, steady = _short(clips, clips.shaky, "v_on", True, aspect="9:16")
    assert off["stabilize"] is None and on["stabilize"]["stabilized"]
    assert _shake_of(steady) < 0.5 * _shake_of(plain) and _edges(steady) > 60


@needs_vidstab
def test_a_steady_clip_is_rendered_exactly_as_before(clips):
    on, out = _short(clips, clips.steady, "steady_on", True)
    assert on["stabilize"]["stabilized"] is False and on["stabilize"]["reason"] == "steady"
    assert not any("Stabilized" in n for n in on["notes"])
    assert _edges(out) > 60


@needs_vidstab
def test_a_failing_stabilization_falls_back_to_the_render_without_it(clips, monkeypatch, caplog):
    monkeypatch.setattr(Stabilization, "transform", lambda self, name: "vidstabtransform=input=no_such_file.trf")
    monkeypatch.setattr(render.log, "disabled", False)  # the test database's migrations switch loggers off
    decisions, out = _short(clips, clips.shaky, "broken", True)
    assert out.exists() and ffmpeg_tools.probe(out).has_video
    assert decisions["stabilize"]["stabilized"] is False and decisions["stabilize"]["reason"] == "failed while rendering"
    assert "Stabilizing failed while rendering; the clip was rendered without it" in decisions["notes"]
    assert "stabilized failed" in caplog.text


@needs_vidstab
def test_the_one_read_measures_the_shake_and_remembers_it(clips):
    clipscan.clear_cache()
    info = ffmpeg_tools.probe(clips.shaky)
    plain = clipscan.look(clips.shaky, clip_start=0.0, clip_end=4.0, probe=info, faces=False)
    assert plain.shake is None and "shake" not in plain.summary()
    first = clipscan.look(clips.shaky, clip_start=0.0, clip_end=4.0, probe=info, faces=False, shake=True)
    assert first is not plain and first.shake is not None and first.shake.shaky
    assert first.shake.level == pytest.approx(_shake_of(clips.shaky), rel=0.25)
    assert first.summary()["shake"] == round(first.shake.level, 3)
    assert clipscan.look(clips.shaky, clip_start=0.0, clip_end=4.0, probe=info, faces=False, shake=True) is first
    # The render uses it, not a second read.
    plan = render.plan_edits(0.0, 4.0, [], [], aspect="16:9", burn_captions=False, fade_in=False)
    plan.stabilize = True
    decisions = render.render(clips.shaky, plan, [], clips.dir / "look.mp4", clips.dir / "w_look", has_video=True,
                              has_audio=True, look=first, info=info)
    assert decisions["stabilize"]["stabilized"] and decisions["stabilize"]["shake"] == round(first.shake.level, 3)
