"""0.8.0: one read of a clip (media/clipscan.py) finds faces, shot changes, the cover and slide edges.

Everything runs real FFmpeg, PySceneDetect and MediaPipe on generated video, and the one read is
compared with the 0.7 readers it replaces (which are still the fallback).
"""

from __future__ import annotations

import copy
import dataclasses
import math
import os
import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import psutil
import pytest

from clipforge.media import clipscan, ffmpeg_tools, render, thumbnails
from clipforge.vendor.autoclip import ffmpeg as vff
from clipforge.vendor.autoclip.reframe import ReframeConfig, build_crop_path
from clipforge.vendor.autoclip.reframe.croppath import Strategy
from clipforge.vendor.autoclip.reframe.faces import FaceObservation, sample_faces
from clipforge.vendor.autoclip.reframe.scenes import DEFAULT_THRESHOLD, Shot, _detect_with_scenedetect

FIXTURES = Path(__file__).resolve().parent / "fixtures"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


@pytest.fixture(scope="module")
def three_shots(tmp_path_factory):
    """12 s, 1280x720 at 30 fps: a face on the left (0-4 s), a slide with a title wider than a 9:16
    crop (4-7 s), the face on the right (7-12 s). Hard cuts on frames 120 and 210."""
    out = tmp_path_factory.mktemp("scan") / "three.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=c=0x2d3436:s=1280x720:r=30:d=12",
            "-loop", "1", "-framerate", "30", "-t", "12", "-i", str(FIXTURES / "astronaut.jpg"),
            "-f", "lavfi", "-i", "sine=f=300:d=12",
            "-filter_complex",
            "[1:v]scale=560:560,split[f1][f2];"
            "[0:v][f1]overlay=x='120+10*sin(t)':y=80:enable='lt(t,4)'[a];"
            "[a]drawbox=x=0:y=0:w=iw:h=ih:color=0x1b2a4a@1:t=fill:enable='gte(t,4)*lt(t,7)',"
            f"drawtext=fontfile={FONT}:text='PRICING THAT WORKS':fontsize=96:fontcolor=white:"
            "x=(w-text_w)/2:y=(h-text_h)/2:enable='gte(t,4)*lt(t,7)'[b];"
            "[b][f2]overlay=x='600+10*sin(t)':y=80:enable='gte(t,7)'[v]",
            "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-g", "60", "-c:a", "aac", "-shortest", str(out))
    return out


@pytest.fixture(scope="module")
def three_look(three_shots):
    clipscan.clear_cache()
    info = ffmpeg_tools.probe(three_shots)
    return clipscan.look(three_shots, clip_start=0.0, clip_end=12.0, probe=info), info


def _shots(look: clipscan.Look) -> list[tuple[float, float]]:
    return [(round(s.start_s, 2), round(s.end_s, 2)) for s in look.shots()]


# ------------------------------------------------------------------ shot changes
def test_shot_changes_are_the_frames_pyscenedetect_finds(three_shots, three_look):
    look, info = three_look
    old = [round(s.start_s, 4) for s in _detect_with_scenedetect(three_shots, 0.0, 12.0, DEFAULT_THRESHOLD)[1:]]
    assert look.cuts == pytest.approx([4.0, 7.0], abs=1e-3)
    assert look.cuts == pytest.approx(old, abs=1e-3)
    assert _shots(look) == [(0.0, 4.0), (4.0, 7.0), (7.0, 12.0)]
    # A read that starts mid-video finds the same frames (raw video used to repeat its first frame).
    late = clipscan.look(three_shots, clip_start=3.0, clip_end=9.0, probe=info, faces=False)
    old_late = [round(3.0 + s.start_s, 4) for s in _detect_with_scenedetect(three_shots, 3.0, 9.0, DEFAULT_THRESHOLD)[1:]]
    assert late.cuts == pytest.approx([4.0, 7.0], abs=1e-3)
    assert late.cuts == pytest.approx(old_late, abs=1e-3)
    assert _shots(late) == [(0.0, 1.0), (1.0, 4.0), (4.0, 6.0)]


# ------------------------------------------------------------------ faces
def test_faces_are_found_where_the_0_7_tracker_finds_them(three_shots, three_look):
    look, _info = three_look
    assert look.faces is not None and look.problems == []
    old = sample_faces(three_shots, start_s=0.0, end_s=12.0, sample_fps=4.0)
    assert not [o for o in look.faces if 4.05 <= o.t <= 6.95]  # none on the slide
    for lo, hi in ((0.0, 3.95), (7.05, 12.0)):
        new_here = [o for o in look.faces if lo <= o.t <= hi]
        old_here = [o for o in old if lo <= o.t <= hi]
        assert len(new_here) >= 0.8 * (hi - lo) * look.sample_fps  # seen in (nearly) every frame read
        for attr in ("cx", "cy", "width"):
            new_mean = np.mean([getattr(o, attr) for o in new_here])
            old_mean = np.mean([getattr(o, attr) for o in old_here])
            assert abs(new_mean - old_mean) < 0.03 * 1280, (attr, new_mean, old_mean)
    left = np.mean([o.cx for o in look.faces if o.t < 3.95])
    right = np.mean([o.cx for o in look.faces if o.t > 7.05])
    assert 300 < left < 450 and 780 < right < 930  # source pixels: the picture is 560 px wide at x=120 / x=600


# ------------------------------------------------------------------ frame timing
def _index_video(path: Path, rate: str, seconds: float) -> None:
    """Frame i shows i in base 8 as four grey bars, so a decoded frame says which frame it is."""
    width, height = 320, 180
    num, den = (int(x) for x in rate.split("/"))
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gray", "-s",
                             f"{width}x{height}", "-r", rate, "-i", "pipe:0", "-c:v", "libx264", "-preset",
                             "veryfast", "-crf", "12", "-g", "48", "-pix_fmt", "yuv420p", str(path)],
                            stdin=subprocess.PIPE)
    for i in range(int(seconds * num / den)):
        frame = np.zeros((height, width), np.uint8)
        for d in range(4):
            frame[:, d * width // 4:(d + 1) * width // 4] = ((i >> (3 * d)) & 7) * 32 + 16
        proc.stdin.write(frame.tobytes())
    proc.stdin.close()
    assert proc.wait() == 0


def _which_frame(frame: np.ndarray) -> int:
    grey = frame.mean(axis=2)
    bar = grey.shape[1] // 4
    return sum(round((grey[:, d * bar + 8:(d + 1) * bar - 8].mean() - 16) / 32) << (3 * d) for d in range(4))


@pytest.mark.parametrize("rate", ["30000/1001", "25/1", "60000/1001"])
def test_every_frame_read_is_given_the_time_it_is_shown(tmp_path, monkeypatch, rate):
    video = tmp_path / "index.mp4"
    _index_video(video, rate, 20.0)
    info = ffmpeg_tools.probe(video)
    fps = info.fps
    seen: dict[str, list[tuple[float, int]]] = {"big": [], "small": []}
    monkeypatch.setattr(clipscan._CoverAndEdges, "take", lambda self, t, frame: seen["big"].append((t, _which_frame(frame))))
    monkeypatch.setattr(clipscan._Shots, "take", lambda self, n, frame: seen["small"].append((n, _which_frame(frame))))
    clipscan.clear_cache()
    # An editorial timeline with parts far apart: two separate reads, each starting mid-video.
    look = clipscan.look(video, clip_start=0.5, clip_end=17.0, keep=[(1.0, 2.0), (15.0, 16.0)], probe=info, faces=False)
    assert look.ranges == [(0.5, 3.0), (14.0, 17.0)]
    step = max(1, round(fps / clipscan.FPS))
    assert look.sample_fps == pytest.approx(fps / step)
    for t, shown in seen["big"]:
        assert shown == round(t * fps), (t, shown)  # the frame labelled t is the frame shown at t
    for n, shown in seen["small"]:
        assert shown == round(n), (n, shown)
    for a, b in look.ranges:
        first = math.ceil(a * fps - 1e-6)
        numbers = [round(n) for n, _ in seen["small"] if a - 0.01 <= n / fps <= b + 0.01]
        assert numbers[0] == first and numbers == list(range(first, first + len(numbers)))
        assert len(numbers) >= (b - a) * fps - 2
        picked = [round(t * fps) for t, _ in seen["big"] if a - 0.01 <= t <= b + 0.01]
        assert picked == list(range(first, first + step * len(picked), step))


# ------------------------------------------------------------------ the cover
def test_the_cover_comes_from_the_frames_already_read(three_shots, three_look):
    look, info = three_look

    def shot_of(t: float) -> int:
        return sum(t >= c for c in (4.0, 7.0))

    new = look.cover_time(0.0, 12.0, [4.0, 7.0])
    old = thumbnails.best_frame_time(three_shots, 0.0, 12.0, scene_cuts=[4.0, 7.0], info=info)
    assert shot_of(new) == shot_of(old)  # the same shot is chosen
    assert all(abs(new - c) >= 0.4 for c in (4.0, 7.0)) and 0.6 <= new <= 11.4
    assert 1.8 <= len(look.cover) / 12.0 <= 2.3  # about two a second, as before
    assert look.cover_time(20.0, 25.0) is None  # not read: the caller reads it the 0.7 way
    assert dataclasses.replace(look, cover_scored=False).cover_time(0.0, 12.0) is None


# ------------------------------------------------------------------ slides
def test_slides_are_kept_whole_as_before(three_shots, three_look):
    look, info = three_look
    plan = render.plan_edits(0.0, 12.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False)
    old = render.crop_path_for(three_shots, copy.deepcopy(plan), has_video=True, info=info)
    new = render.crop_path_for(three_shots, copy.deepcopy(plan), has_video=True, look=look, info=info)

    def framing(path):
        return [(round(s.start_s, 2), s.strategy, s.fit) for s in path.segments]

    assert framing(new) == framing(old)
    assert framing(new) == [(0.0, Strategy.TRACK, False), (4.0, Strategy.GENERAL, True), (7.0, Strategy.TRACK, False)]
    assert look.edge_columns(5.5) is not None and look.edge_columns(30.0) is None


# ------------------------------------------------------------------ memory
def test_a_clip_read_once_is_not_read_again(three_shots, monkeypatch):
    clipscan.clear_cache()
    info = ffmpeg_tools.probe(three_shots)
    first = clipscan.look(three_shots, clip_start=1.0, clip_end=5.0, probe=info, faces=False)

    def read(*_args, **_kwargs):
        raise AssertionError("read again")

    monkeypatch.setattr(clipscan, "_scan", read)
    assert clipscan.look(three_shots, clip_start=1.0, clip_end=5.0, probe=info, faces=False) is first
    with pytest.raises(AssertionError):  # faces wanted now: a look without them can't answer
        clipscan.look(three_shots, clip_start=1.0, clip_end=5.0, probe=info, faces=True)
    stat = three_shots.stat()
    os.utime(three_shots, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
    try:
        with pytest.raises(AssertionError):  # the file changed: read it again
            clipscan.look(three_shots, clip_start=1.0, clip_end=5.0, probe=info, faces=False)
    finally:
        os.utime(three_shots, ns=(stat.st_atime_ns, stat.st_mtime_ns))


# ------------------------------------------------------------------ failures and cancelling
def test_the_0_7_way_is_used_when_one_read_is_off_or_fails(three_shots, tmp_path, monkeypatch):
    from clipforge.handlers.media_jobs import clip_look

    info = ffmpeg_tools.probe(three_shots)
    plan = render.plan_edits(0.0, 6.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False)
    clipscan.clear_cache()
    assert clip_look(three_shots, plan, info, faces=True, enabled=False) is None  # setting off
    assert clip_look(three_shots, plan, dataclasses.replace(info, has_video=False), faces=True, enabled=True) is None
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"\0" * 8192)
    with pytest.raises(clipscan.ScanFailed):
        clipscan.look(broken, clip_start=0.0, clip_end=5.0, probe=info, faces=False)
    assert clip_look(broken, plan, info, faces=True, enabled=True) is None  # logged; framed the 0.7 way

    def cancelled(*_args, **_kwargs):
        raise vff.Cancelled("Cancelled")

    monkeypatch.setattr(clipscan, "_scan", cancelled)
    with pytest.raises(vff.Cancelled):  # a stop is a stop, not a reason to read the 0.7 way
        clip_look(three_shots, plan, info, faces=True, enabled=True)


def test_cancelling_a_read_leaves_no_ffmpeg_running(three_shots):
    clipscan.clear_cache()
    info = ffmpeg_tools.probe(three_shots)
    asked = []

    def cancelled() -> bool:
        asked.append(1)
        return len(asked) > 1  # stop at the first check after FFmpeg started

    with pytest.raises(vff.Cancelled):
        clipscan.look(three_shots, clip_start=0.0, clip_end=12.0, probe=info, cancelled=cancelled)
    assert not [p for p in psutil.Process().children(recursive=True) if "ffmpeg" in p.name()]
    assert clipscan.look(three_shots, clip_start=0.0, clip_end=12.0, probe=info, faces=False).cuts  # nothing kept half-read


# ------------------------------------------------------------------ small parts
def test_far_apart_parts_of_a_timeline_are_read_separately():
    assert clipscan.scan_ranges(10.0, 70.0, None) == [(10.0, 70.0)]
    assert clipscan.scan_ranges(10.0, 70.0, [(10.0, 20.0), (25.0, 40.0)]) == [(10.0, 70.0)]  # near: read through
    assert clipscan.scan_ranges(10.0, 70.0, [(10.0, 15.0), (50.0, 60.0)]) == [(10.0, 16.0), (49.0, 61.0)]


def test_sizes_never_enlarge_and_match_pyscenedetect():
    assert clipscan.frame_size(1920, 1080) == (960, 540)
    assert clipscan.frame_size(1080, 1920) == (540, 960)
    assert clipscan.frame_size(640, 360) == (640, 360)
    assert clipscan.shot_size(1280, 720) == (256, 144)
    assert clipscan.shot_size(1080, 1920) == (144, 256)


def test_shapes_that_need_faces_and_saved_probes():
    wide = SimpleNamespace(width=1920, height=1080)
    assert render.needs_faces(wide, "9:16") and render.needs_faces(wide, "1:1")
    assert not render.needs_faces(wide, "16:9")
    assert not render.needs_faces(SimpleNamespace(width=None, height=None), "9:16")
    saved = {"duration_s": 10.0, "has_video": True, "has_audio": True, "width": 1280, "height": 720, "fps": 30.0,
             "video_codec": "h264", "audio_codec": "aac", "rotation": 0, "format_name": "mp4", "bit_rate": 1}
    colours = {"pix_fmt": "yuv420p", "color_range": "tv", "color_space": "bt709", "color_transfer": "bt709",
               "color_primaries": "bt709"}
    assert ffmpeg_tools.probe_from({**saved, **colours}) == ffmpeg_tools.ProbeResult(**saved, **colours)
    assert ffmpeg_tools.probe_from(saved) is None  # saved by 0.8.0, without the colours: probed again
    assert ffmpeg_tools.probe_from({"duration_s": 1.0}) is None  # saved by an older version
    assert ffmpeg_tools.probe_from(None) is None


# ------------------------------------------------------------------ stray faces
def _face(t: float, cx: float) -> FaceObservation:
    return FaceObservation(t=t, cx=cx, cy=360.0, width=150.0, height=190.0, eye_y=330.0, mar=0.1)


def test_stray_sightings_do_not_decide_how_a_shot_is_framed():
    # A 2 s cut-away where something was taken for a face in 3 frames in a row, then a real speaker.
    stray = [_face(t, 1060.0) for t in (1.40, 1.64, 1.87)]
    person = [_face(2.0 + i * 0.25, 400.0) for i in range(32)]
    info = SimpleNamespace(has_video=True, width=1280, height=720)

    def framing(min_presence: float) -> list[str]:
        path = build_crop_path(Path("not-read.mp4"), start_s=0.0, end_s=10.0, info=info,
                               observations=[*stray, *person], shots=lambda: [Shot(0.0, 2.0), Shot(2.0, 10.0)],
                               config=ReframeConfig(aspect_w=9, aspect_h=16, sample_fps=4.0, min_presence=min_presence))
        return [str(s.strategy) for s in path.segments]

    assert framing(render.MIN_FACE_PRESENCE) == ["general", "track"]
    assert framing(0.0)[0] == "track"  # the 0.7 rule followed the stray "face"
    # A real face in a shot as short as shots get (0.8 s, 3 frames) is still framed.
    brief = [_face(t, 400.0) for t in (0.05, 0.3, 0.55)]
    path = build_crop_path(Path("not-read.mp4"), start_s=0.0, end_s=0.8, info=info, observations=brief,
                           shots=lambda: [Shot(0.0, 0.8)],
                           config=ReframeConfig(aspect_w=9, aspect_h=16, sample_fps=4.0,
                                                min_presence=render.MIN_FACE_PRESENCE))
    assert [str(s.strategy) for s in path.segments] == ["track"]


def test_a_speaker_who_looks_away_for_a_second_stays_one_person():
    from clipforge.vendor.autoclip.reframe.tracker import build_tracks

    # One speaker moving about (face boxes from x=445 to x=830; a 9:16 crop of 720p is 404 px wide),
    # unseen for 0.93 s half-way: 0.7 made two "people" of them, whose boxes together spread past 95%
    # of the crop, so the whole frame was shown, small. As on the cooking video at 242-285 s.
    before = [_face(2.0 + i * 0.234, 520.0 + 80.0 * (i % 2)) for i in range(74)]
    after = [_face(before[-1].t + 0.93 + i * 0.234, 680.0 + 75.0 * (i % 2)) for i in range(70)]
    info = SimpleNamespace(has_video=True, width=1280, height=720)

    def framing(rejoin: float) -> list[tuple[str, bool]]:
        path = build_crop_path(Path("not-read.mp4"), start_s=0.0, end_s=40.0, info=info,
                               observations=[*before, *after], shots=lambda: [Shot(0.0, 40.0)],
                               config=ReframeConfig(aspect_w=9, aspect_h=16, sample_fps=4.28,
                                                    min_presence=render.MIN_FACE_PRESENCE, rejoin_gap_s=rejoin))
        return [(str(s.strategy), s.fit) for s in path.segments]

    assert framing(0.0) == [("wide", True)]  # the 0.7 way: two tracks, shown whole
    assert framing(render.FACE_REJOIN_GAP_S) == [("track", False)]
    assert len(build_tracks([*before, *after], rejoin_gap_s=render.FACE_REJOIN_GAP_S)) == 1
    # Scattered sightings of a badge do not chain into a person, however close in time ...
    badge = [_face(0.2 + 1.1 * i, 1060.0) for i in range(6)]
    assert build_tracks(badge, rejoin_gap_s=render.FACE_REJOIN_GAP_S) == []
    # ... and a face that comes back somewhere else after a gap is someone else.
    elsewhere = [_face(before[-1].t + 1.2 + i * 0.25, 1000.0) for i in range(8)]
    assert len(build_tracks([*before, *elsewhere], rejoin_gap_s=render.FACE_REJOIN_GAP_S)) == 2


# ------------------------------------------------------------------ stored analysis
def test_a_clip_reads_only_its_stretch_of_the_stored_analysis(db):
    from clipforge.db.models import Analysis, Source
    from clipforge.handlers.media_jobs import analysis_window, load_analysis

    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
    db.add(source)
    db.flush()
    hours = 3 * 3600
    profile = {"levels": [0.5] * 100, "silences": [[1.0, 2.0], [9000.0, 9001.0]]}
    db.add_all([
        Analysis(source_id=source.id, kind="visual", version="1",
                 data=[{"t": i / 2, "sharpness": 1.0} for i in range(hours * 2)]),
        Analysis(source_id=source.id, kind="audio_events", version="1",
                 data=[{"t": float(i), "laughter": 0.5} for i in range(hours)]),
        Analysis(source_id=source.id, kind="scenes", version="1",
                 data=[{"start": float(s), "end": float(s + 60)} for s in range(0, hours, 60)]),
        Analysis(source_id=source.id, kind="audio_profile", version="1", data=profile),
    ])
    db.commit()
    window = analysis_window(5000.0, 5060.0, None)
    assert window == (4700.0, 5360.0)
    assert analysis_window(100.0, 160.0, [{"start_s": 120.0, "end_s": 130.0}, {"start_s": 900.0, "end_s": 910.0}]) \
        == (0.0, 1210.0)
    part = load_analysis(source.id, window)
    assert [v["t"] for v in part["visual"]] == [i / 2 for i in range(4700 * 2, 5360 * 2 + 1)]
    assert [e["t"] for e in part["audio_events"]] == [float(i) for i in range(4700, 5361)]
    assert [s["start"] for s in part["scenes"]] == [float(s) for s in range(4680, 5360 + 1, 60)]  # overlapping
    assert part["audio_profile"] == profile  # read whole: the energy curve is ranked over the video
    whole = load_analysis(source.id)
    assert len(whole["visual"]) == hours * 2 and len(whole["scenes"]) == hours // 60
