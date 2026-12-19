"""0.8.1 automatic check (media/qc.py): every Short checked for a black or frozen picture, missing or clipped
sound, text under the apps' buttons and a face cut by the edge; each problem compared with the video itself and
fixed by making the Short again, which is kept only when it is better. Deliberately broken clips at the end."""

from __future__ import annotations

import subprocess

import numpy as np
import pytest

from clipforge.media import clipscan, ffmpeg_tools, loudness, qc, render
from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment
from clipforge.vendor.autoclip.reframe.faces import FaceObservation


def _plan(**options) -> render.EditPlan:
    plan = render.EditPlan(clip_start=0.0, clip_end=10.0, keep=[(0.0, 10.0)], burn_captions=False, punch_in=False,
                           fade_in=False, fade_out=False, render_quality="balanced")
    for key, value in options.items():
        setattr(plan, key, value)
    return plan


# ------------------------------------------------------------------------------------ the timeline
def test_to_source_maps_the_short_to_the_video():
    keep = [(10.0, 12.0), (20.0, 25.0)]
    assert qc.to_source(keep, 1.0, 4.0) == [(11.0, 12.0), (20.0, 22.0)]
    assert qc.to_source(keep, 2.5, 3.0) == [(20.5, 21.0)]
    assert qc.to_source(keep, 7.0, 9.0) == []


def test_cut_moves_everything_timed_on_the_short():
    plan = _plan(overlays=[{"text": "A", "start": 6.0, "seconds": 1.5, "y": 0.42},
                           {"text": "B", "start": 3.5, "seconds": 1.0, "y": 0.42}],
                 zoom_windows=[[1.0, 2.0], [7.0, 8.0]], motion=[{"start": 6.5, "end": 7.5, "kind": "push"}],
                 broll=[{"start": 4.5, "end": 5.5, "query": "x"}])
    notes = qc.cut(plan, [(0.0, 1.0), (4.0, 6.0)])
    assert plan.keep == [(1.0, 4.0), (6.0, 10.0)] and plan.output_duration == pytest.approx(7.0)
    assert [(o["text"], o["start"]) for o in plan.overlays] == [("A", 3.0)]  # B overlapped the cut: left out
    assert plan.zoom_windows == [[0.0, 1.0], [4.0, 5.0]]
    assert plan.motion == [{"start": 3.5, "end": 4.5, "kind": "push"}]
    assert plan.broll == []
    assert notes == ["2.0 s cut out at 4.0 s", "1.0 s cut out at 0.0 s"]


def test_a_cut_spanning_two_kept_parts():
    plan = _plan(keep=[(0.0, 3.0), (5.0, 9.0)], clip_end=9.0)
    qc.cut(plan, [(2.0, 4.0)])  # 2-3 s of the first part, 5-6 s of the video
    assert plan.keep == [(0.0, 2.0), (6.0, 9.0)]


# ------------------------------------------------------------------------------------- the picture
def test_detected_intervals_reads_black_and_an_open_freeze():
    stderr = "\n".join([  # noqa: FLY002 - one line of FFmpeg output each
        "[blackdetect @ 0x1] black_start:1.5 black_end:3 black_duration:1.5",
        "[freezedetect @ 0x2] lavfi.freezedetect.freeze_start: 4.2",
        "[freezedetect @ 0x2] lavfi.freezedetect.freeze_duration: 2.1",
        "[freezedetect @ 0x2] lavfi.freezedetect.freeze_end: 6.3",
        "[freezedetect @ 0x2] lavfi.freezedetect.freeze_start: 8.0",  # frozen to the end: no end printed
    ])
    assert ffmpeg_tools.detected_intervals(stderr, 10.0) == {"black": [[1.5, 3.0]], "frozen": [[4.2, 6.3], [8.0, 10.0]]}
    assert ffmpeg_tools.detected_intervals("", 10.0) == {"black": [], "frozen": []}


def test_a_picture_frozen_to_the_end_is_counted(tmp_path):
    video = tmp_path / "still_end.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=5",
                    "-vf", "split[a][b];[a][b]freezeframes=first=60:last=150:replace=60", "-c:v", "libx264", "-preset", "ultrafast",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    found = ffmpeg_tools.detect_black_and_freeze(video, 5.0)
    assert found["black"] == [] and len(found["frozen"]) == 1
    start, end = found["frozen"][0]
    assert start == pytest.approx(2.0, abs=0.35) and end == 5.0 and found["frozen_s"] == pytest.approx(5.0 - start, abs=0.01)


def test_render_made_black_is_rendered_again_and_black_in_the_video_cut(monkeypatch):
    seen = []

    def detect(video, ranges, kind, fps, cancelled=None):
        seen.append((kind, ranges))
        return ranges[0][0] >= 20.0  # the video is black from 20 s on

    monkeypatch.setattr(qc, "_detect", detect)
    plan = _plan(keep=[(10.0, 15.0), (20.0, 26.0)], clip_start=10.0, clip_end=26.0)
    words = [{"text": "hi", "start": 10.5, "end": 11.0}, {"text": "yes", "start": 24.5, "end": 25.0}]
    visual = {"black": [[1.0, 2.0], [5.0, 6.5], [9.0, 10.0]], "frozen": [[5.0, 6.5]]}
    problems = qc.picture_problems(visual, mezzanine=None, plan=plan, words=words)
    assert [(p.kind, p.in_video, p.fix) for p in problems] == [
        ("black", False, "render_as_before"),  # 11-12 s of the video is not black
        ("black", True, "cut"),  # 20-21.5 s: black in the video, no one speaks
        ("black", True, None),  # 24-25 s: black in the video, but someone speaks over it
    ]  # the frozen stretch is the black one: counted once
    assert problems[2].detail.endswith("while someone speaks")
    assert seen[1] == ("black", [(20.0, 21.5)])


def test_black_over_b_roll_is_the_render_s():
    plan = _plan(broll=[{"start": 3.0, "end": 5.0}])
    problems = qc.picture_problems({"black": [[3.5, 4.5]]}, mezzanine=None, plan=plan, words=[])
    assert [(p.in_video, p.fix) for p in problems] == [(False, "render_as_before")]
    assert "(over B-roll)" in problems[0].detail


# --------------------------------------------------------------------------------------- the sound
def _tone(seconds: float, level: float = 0.3) -> np.ndarray:
    t = np.arange(int(48000 * seconds)) / 48000
    mono = (level * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
    return np.stack([mono, mono], axis=1)


def test_levels_find_a_second_or_more_of_silence():
    audio = np.concatenate([_tone(1.0), np.zeros((72000, 2), np.float32), _tone(1.0), np.zeros((24000, 2), np.float32),
                            _tone(0.5)])
    quiet = qc.levels(audio) < qc.SILENT_DB
    assert len(quiet) == 45
    assert qc._runs(quiet, round(qc.SILENT_MIN_S / qc.WINDOW_S)) == [(10, 25)]  # the half-second gap is not counted
    assert qc.levels(np.zeros((100, 2), np.float32)).size == 0


def _wav(path, audio: np.ndarray):
    import wave

    with wave.open(str(path), "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(48000)
        out.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())
    return path


def test_clipping_is_found_and_fixed_with_a_lower_ceiling(tmp_path):
    loud = _wav(tmp_path / "loud.wav", np.clip(_tone(3.0, level=1.6), -1, 1))
    problems = qc.sound_problems(loud, mezzanine=loud, plan=_plan(keep=[(0.0, 3.0)], clip_end=3.0), words=[])
    assert [(p.kind, p.fix) for p in problems] == [("clipping", "quieter_peaks")]
    assert problems[0].data["samples"] > 1000
    lowered = qc.sound_problems(loud, mezzanine=loud, plan=_plan(keep=[(0.0, 3.0)], clip_end=3.0,
                                                                 true_peak=qc.QUIETER_PEAKS), words=[])
    assert [(p.kind, p.fix) for p in lowered] == [("clipping", None)]  # lowered already: not made again for it
    assert "TP=-3.0" in loudness.one_pass(-14.0, qc.QUIETER_PEAKS) and "TP=-1.5" in loudness.one_pass(-14.0)
    clean = _wav(tmp_path / "clean.wav", _tone(3.0, level=0.5))
    assert qc.sound_problems(clean, mezzanine=clean, plan=_plan(keep=[(0.0, 3.0)], clip_end=3.0), words=[]) == []


def test_silence_is_compared_with_the_video(tmp_path):
    # The video: sound, then 1.5 s of silence (2.5-4 s), then sound; the Short shows 1-7 s of it.
    video = _wav(tmp_path / "video.wav", np.concatenate([_tone(2.5), np.zeros((72000, 2), np.float32), _tone(4.0)]))
    # The Short: the video's silence (1.5-3 s), then a dropout the render made (4-5.5 s), and silence at the end.
    short = _wav(tmp_path / "short.wav", np.concatenate([_tone(1.5), np.zeros((72000, 2), np.float32), _tone(1.0),
                                                         np.zeros((72000, 2), np.float32), _tone(0.5)]))
    plan = _plan(keep=[(1.0, 7.0)], clip_start=1.0, clip_end=7.0)
    problems = qc.sound_problems(short, mezzanine=video, plan=plan, words=[])
    assert [(p.kind, p.in_video, p.fix) for p in problems] == [("silent", True, None), ("silent", False, "sound_as_before")]
    assert problems[0].start == pytest.approx(1.5, abs=0.11) and problems[1].start == pytest.approx(4.0, abs=0.11)
    assert "the video has sound there" in problems[1].detail


def test_silence_in_the_video_at_the_edge_is_cut_when_no_one_speaks(tmp_path):
    video = _wav(tmp_path / "video.wav", np.concatenate([np.zeros((96000, 2), np.float32), _tone(4.0)]))
    plan = _plan(keep=[(0.0, 6.0)], clip_end=6.0)
    problems = qc.sound_problems(video, mezzanine=video, plan=plan, words=[])
    assert [(p.kind, p.in_video, p.fix) for p in problems] == [("silent", True, "cut")]
    spoken = qc.sound_problems(video, mezzanine=video, plan=plan, words=[{"text": "uh", "start": 0.5, "end": 0.9}])
    assert spoken[0].fix is None


# ----------------------------------------------------------------------------------------- captions
def test_safe_zone_scales_with_the_short():
    assert qc.safe_zone(1080, 1920) == {"top": 220, "bottom": 420, "left": 60, "right": 120}
    assert qc.safe_zone(720, 1280) == pytest.approx({"top": 220 * 2 / 3, "bottom": 280, "left": 40, "right": 80})


def test_outside_measures_text_in_the_safe_zone():
    boxes = {"AutoClip": [(0.0, 100, 1300, 1000, 1500), (0.25, 100, 1300, 1060, 1600)],
             "TextHook": [(0.0, 200, 400, 880, 600)], "Empty": []}
    assert qc.outside(boxes, width=1080, height=1920) == {
        "AutoClip": {"sides": {"right": 100, "bottom": 100}, "frames": 2, "of": 2, "widest": 960}}
    assert qc.outside({"AutoClip": [(0.0, 60 - 8, 220 - 8, 960 + 8, 1500 + 8)]}, width=1080, height=1920) == {}


def test_a_failed_caption_check_leaves_the_text_as_it_was(tmp_path, monkeypatch):
    ass = tmp_path / "captions.ass"
    ass.write_text("[Script Info]\n", encoding="utf-8")

    def fails(*_args, **_kwargs):
        raise RuntimeError("no libass")

    monkeypatch.setattr(qc, "caption_boxes", fails)
    monkeypatch.setattr(qc.log, "disabled", False)
    report = qc.fit_captions(ass, width=1080, height=1920, duration=5.0)
    assert report["checked"] is False and report["error"] == "no libass"
    assert ass.read_text(encoding="utf-8") == "[Script Info]\n"
    assert qc.caption_problem(report) is None
    still = {"checked": True, "outside": {"AutoClip": {"sides": {"bottom": 40}}},
             "after": {"AutoClip": {"sides": {"bottom": 12, "right": 9}}}}
    assert qc.caption_problem(still).detail == "Text reaches into the apps' buttons and text (bottom, right)"
    assert qc.caption_problem({"checked": True, "outside": {"AutoClip": {}}, "after": {}}) is None


@pytest.mark.slow
def test_render_moves_low_captions_inside_the_safe_zone(tmp_path):
    video = tmp_path / "talk.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=8", "-f", "lavfi",
                    "-i", "sine=f=220:r=48000:d=8", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-shortest", str(video)], check=True)
    text = ("so the thing nobody tells you about building a company is that the first hundred customers matter more "  # noqa: SIM905
            "than anything else").split()
    words, t = [], 0.3
    for w in text:
        words.append({"text": w, "start": round(t, 2), "end": round(t + 0.16 + 0.035 * len(w), 2)})
        t += 0.23 + 0.035 * len(w)
    results = {}
    for on in (False, True):
        plan = render.plan_edits(0.0, 8.0, [], words, remove_silences=False, aspect="9:16", burn_captions=True,
                                 caption_style="clean_lower", hook_text="NOBODY TELLS YOU THIS", fade_in=False)
        plan.auto_qc = on
        results[on] = render.render(video, plan, words, tmp_path / f"{on}.mp4", tmp_path / "work", has_video=True,
                                    has_audio=True)
    assert results[False]["captions_check"] is None  # off: as before
    check = results[True]["captions_check"]
    assert check["checked"] and "AutoClip" in check["outside"] and "TextHook" not in check["outside"]
    assert check["outside"]["AutoClip"]["sides"]["bottom"] > 100  # the style sits in the bottom zone
    assert check["moved"]["AutoClip"] and check["after"] == {}
    assert any(n.startswith("Captions kept clear of the apps' buttons and text") for n in results[True]["notes"])
    assert check["seconds"] < 5


# -------------------------------------------------------------------------------------------- faces
def _face(t: float, cx: float, width: float = 200.0, cy: float = 400.0, height: float = 240.0) -> FaceObservation:
    return FaceObservation(t=t, cx=cx, cy=cy, width=width, height=height, eye_y=cy - height * 0.1, mar=0.1)


def _look(faces: list[FaceObservation], size=(1920, 1080), end: float = 10.0) -> clipscan.Look:
    return clipscan.Look(video="v.mp4", clip_start=0.0, clip_end=end, ranges=[(0.0, end)], source_size=size,
                         sample_fps=4.0, faces=faces)


def _crop(x: float = 600.0, width: int = 608, size=(1920, 1080), end: float = 10.0) -> CropPath:
    return CropPath(size[0], size[1], [CropSegment(0.0, end, width, size[1], [CropKeyframe(0.0, x, 0.0)])])


def _seen(cx: float, start: float = 1.0, n: int = 4, **face) -> list[FaceObservation]:
    return [_face(start + k * 0.25, cx, **face) for k in range(n)]


def test_a_face_cut_by_the_edge_is_found():
    # The window shows 600-1208 of the video: a face at 520-720 is 60% in it.
    problems = qc.face_problems(_look(_seen(620.0)), _crop(), _plan())
    assert [(p.kind, p.start, p.end, p.fix, p.data) for p in problems] == [
        ("face", 1.0, 2.0, "reframe", {"segments": [0], "zoom": False})]
    assert problems[0].detail == "A face is cut by the left edge of the picture"


def test_whole_small_and_brief_faces_are_not_problems():
    faces = (_seen(900.0) + _seen(300.0)  # wholly in, wholly out
             + _seen(600.0, width=40.0)  # half in, but too small to count (someone far behind)
             + [_face(5.0, 620.0)])  # cut, but only once (a quarter of a second)
    assert qc.face_problems(_look(faces), _crop(), _plan()) == []
    assert qc.face_problems(_look(faces), _crop(), _plan(layout={"kind": "split"})) is None  # split screen
    assert qc.face_problems(clipscan.Look(video="v", clip_start=0.0, clip_end=10.0, ranges=[], source_size=(1920, 1080)),
                            _crop(), _plan()) is None  # faces not looked for


def test_a_face_the_video_itself_cuts_is_not_the_short_s_problem():
    # At the left edge of the video, with the window there too; and one cut at the top of the video.
    faces = _seen(40.0) + _seen(300.0, cy=60.0, start=5.0)
    assert qc.face_problems(_look(faces), _crop(x=0.0), _plan()) == []
    # The same face, with the window further right, is the Short's problem.
    assert len(qc.face_problems(_look(_seen(140.0)), _crop(x=100.0), _plan())) == 1


def test_a_zoom_that_cuts_a_face_is_left_out():
    look, crop = _look(_seen(660.0, width=100.0)), _crop()
    assert qc.face_problems(look, crop, _plan()) == []  # whole in the window
    plan = _plan(zoom_windows=[[0.5, 3.0], [6.0, 7.0]])
    problems = qc.face_problems(look, crop, plan)
    assert [(p.fix, p.data["zoom"]) for p in problems] == [("reframe", True)]
    assert problems[0].detail.endswith("(by a zoom)")
    new, notes = qc.reframe(look, crop, crop, plan, problems)
    assert plan.zoom_windows == [[6.0, 7.0]] and notes == ["the zoom at 1.0 s left out (it cut a face)"]
    assert qc.face_problems(look, new, plan) == []


def test_reframe_moves_the_window_by_the_least_that_works():
    look, crop = _look(_seen(620.0)), _crop()
    plan = _plan()
    new, notes = qc.reframe(look, crop, crop, plan, qc.face_problems(look, crop, plan))
    assert new.segments[0].keyframes[0].x == 540.0  # 60 px left: 90% of the face in the picture
    assert notes == ["the picture at 1.0 s moved 60 px left so no face is cut"]
    assert crop.segments[0].keyframes[0].x == 600.0  # the first path is not changed
    assert qc.face_problems(look, new, plan) == []


def test_reframe_brings_a_lone_cut_face_in_rather_than_out():
    # 30 px in (the face is 520-720, the window 690-1298): moving it out is nearer than bringing it in, but it
    # would leave no one in the picture.
    look, crop = _look(_seen(620.0)), _crop(x=690.0)
    plan = _plan()
    new, _notes = qc.reframe(look, crop, crop, plan, qc.face_problems(look, crop, plan))
    assert new.segments[0].keyframes[0].x <= 540.0
    # With someone else whole in the picture, moving the cut face out is fine.
    look = _look(_seen(620.0) + _seen(1000.0))
    new, _notes = qc.reframe(look, crop, crop, plan, qc.face_problems(look, crop, plan))
    assert new.segments[0].keyframes[0].x == 702.0


def test_reframe_shows_the_whole_picture_when_no_window_works():
    # A close-up wider than the window (550-1250 of the video, the window 608 wide): no window holds it whole,
    # and moving it out would leave no one.
    look, crop = _look(_seen(900.0, width=700.0)), _crop()
    plan = _plan()
    problems = qc.face_problems(look, crop, plan)
    assert problems and problems[0].detail == "A face is cut by the left edge of the picture"
    new, notes = qc.reframe(look, crop, crop, plan, problems)
    seg = new.segments[0]
    assert seg.fit and (seg.width, seg.height) == (1920, 1080)
    assert notes == ["the whole picture shown at 1.0 s (no crop left every face whole)"]
    assert qc.face_problems(look, new, plan) == []


# ---------------------------------------------------------------------------------------- the fixes
def test_plan_fixes_applies_every_fix_before_the_cut():
    base = object()
    plan = _plan(stabilize=True, finish_picture=True, smooth_camera=True, interpolate=True, clean_speech=True,
                 exact_loudness=True, broll=[{"start": 2.0, "end": 3.0}, {"start": 7.0, "end": 8.0}],
                 overlays=[{"text": "X", "start": 8.0, "seconds": 1.0}])
    problems = [qc.Problem("black", 2.2, 2.8, "", False, "render_as_before"),
                qc.Problem("black", 0.0, 1.0, "", True, "cut"),
                qc.Problem("silent", 5.0, 6.5, "", False, "sound_as_before"),
                qc.Problem("clipping", 1.0, 9.0, "", False, "quieter_peaks")]
    new, crop, notes = qc.plan_fixes(plan, {"_crop_path": None, "_base_crop_path": base}, None, problems)
    assert not (new.stabilize or new.finish_picture or new.smooth_camera or new.interpolate)
    assert not (new.clean_speech or new.exact_loudness) and new.true_peak == qc.QUIETER_PEAKS
    assert new.broll == [{"start": 6.0, "end": 7.0}]  # the B-roll over the black left out, then the cut
    assert new.overlays == [{"text": "X", "start": 7.0, "seconds": 1.0}] and new.keep == [(1.0, 10.0)]
    assert crop is None  # framed again without stabilizing
    assert notes == ["the picture rendered again the 0.8.0 way, 1 B-roll cut(s) left out",
                     "the sound rendered again the 0.8.0 way", "the sound's peaks kept under -3 dBTP",
                     "1.0 s cut out at 0.0 s"]
    assert plan.stabilize and plan.keep == [(0.0, 10.0)] and len(plan.broll) == 2  # the first plan as it was
    _new, crop, _notes = qc.plan_fixes(plan, {"_base_crop_path": base}, None, problems[1:])
    assert crop is base


def test_too_much_to_cut_is_left_in():
    new, _crop, notes = qc.plan_fixes(_plan(), {}, None, [qc.Problem("black", 0.0, 4.0, "", True, "cut")])
    assert new.keep == [(0.0, 10.0)]
    assert notes == ["4.0 s of black or silence was left in: cutting it would leave too little"]


def test_checks_block_only_black_or_silence_the_render_made():
    black = qc.Problem("black", 2.0, 3.0, "The picture went black", False, "render_as_before").to_dict()
    silent = qc.Problem("silent", 0.0, 1.5, "No sound, as in the video itself", True, "cut").to_dict()
    face = qc.Problem("face", 1.0, 2.0, "A face is cut", False, "reframe").to_dict()
    fixed = {"problems": [black, silent, face], "after": [], "kept": "new", "faces_checked": True}
    assert all(c["ok"] for c in qc.checks(fixed, has_video=True))
    kept = {**fixed, "after": [face], "kept": "old"}
    by_name = {c["name"]: c for c in qc.checks(kept, has_video=True)}
    assert set(by_name) == {"picture", "sound", "caption_safe_area", "faces"}
    assert by_name["picture"]["blocking"] and not by_name["picture"]["ok"]
    assert not by_name["sound"]["ok"] and not by_name["sound"]["blocking"]  # silent in the video too: a warning
    assert not by_name["faces"]["ok"] and not by_name["faces"]["blocking"]
    assert [c["name"] for c in qc.checks({"problems": [], "faces_checked": False}, has_video=False)] == [
        "sound", "caption_safe_area"]
    quality = qc._add_checks({"checks": [{"name": "duration", "ok": True}], "passed": True}, kept, has_video=True)
    assert quality["passed"] is False and quality["auto_qc"] is kept and len(quality["checks"]) == 5


def test_the_worse_problems_weigh_more():
    black = qc.Problem("black", 2.0, 3.0, "", False)
    same_in_video = qc.Problem("black", 2.0, 3.0, "", True)
    face = qc.Problem("face", 2.0, 3.0, "", False)
    assert qc._weight([black]) > qc._weight([face]) > qc._weight([same_in_video]) > qc._weight([])


# ------------------------------------------------------------------------------- choosing the Short
def _run(tmp_path, monkeypatch, second: list, *, passed: bool = True, fails: bool = False):
    short = tmp_path / "clip01_9x16.mp4"
    short.write_bytes(b"first")
    black = qc.Problem("black", 2.0, 3.0, "The picture went black for 1.0 s at 2.0 s; the video is not", False,
                       "render_as_before")
    found = {short.name: [black], "clip01_9x16.qc.mp4": second}
    monkeypatch.setattr(qc, "check", lambda path, **_kw: {"problems": found[path.name], "faces_checked": False,
                                                          "seconds": 0.1})
    made = []

    def make(edit, crop=None, target=None):
        if fails:
            raise RuntimeError("encoder lost")
        made.append((edit, crop, target))
        target.write_bytes(b"second")
        return {"notes": []}, {"checks": [], "passed": passed}

    plan = _plan(stabilize=True)
    out = qc.run(plan, {"notes": [], "_base_crop_path": None}, {"checks": [], "passed": True}, short=short,
                 mezzanine=tmp_path / "video.mp4", words=[], look=None, has_video=True, make=make)
    return plan, out, short, made


def test_run_keeps_the_short_made_again_when_it_is_better(tmp_path, monkeypatch):
    plan, (new_plan, decisions, quality, path), short, made = _run(tmp_path, monkeypatch, [])
    assert path == short and short.read_bytes() == b"second" and not short.with_name("clip01_9x16.qc.mp4").exists()
    assert made[0][2].name == "clip01_9x16.qc.mp4" and made[0][1] is None
    assert new_plan.stabilize is False and plan.stabilize is True
    assert quality["auto_qc"]["kept"] == "new" and quality["auto_qc"]["after"] == []
    assert all(c["ok"] for c in quality["checks"])
    assert decisions["notes"] == [("Checked: The picture went black for 1.0 s at 2.0 s; the video is not. Made again: "
                                   "the picture rendered again the 0.8.0 way")]


def test_run_keeps_the_first_short_when_the_second_is_no_better(tmp_path, monkeypatch):
    worse = [qc.Problem("black", 1.0, 3.0, "The picture went black for 2.0 s at 1.0 s; the video is not", False,
                        "render_as_before")]
    plan, (new_plan, decisions, quality, _path), short, _made = _run(tmp_path, monkeypatch, worse)
    assert short.read_bytes() == b"first" and not short.with_name("clip01_9x16.qc.mp4").exists()
    assert new_plan is plan and quality["auto_qc"]["kept"] == "old" and quality["passed"] is False
    assert decisions["notes"][-1].endswith("did not help, so the first Short was kept")
    # Better, but its own quality check failed where the first passed: the first is kept too.
    plan, (_p, _d, quality, _path), short, _made = _run(tmp_path, monkeypatch, [], passed=False)
    assert short.read_bytes() == b"first" and quality["auto_qc"]["kept"] == "old"


def test_run_never_fails_the_job(tmp_path, monkeypatch):
    monkeypatch.setattr(qc.log, "disabled", False)
    plan, (new_plan, decisions, quality, _path), short, _made = _run(tmp_path, monkeypatch, [], fails=True)
    assert short.read_bytes() == b"first" and new_plan is plan
    assert quality["auto_qc"]["error"] == "making it again failed: encoder lost"
    assert decisions["notes"][-1].endswith("Making it again to fix this failed; the first Short was kept")

    def broken(*_args, **_kwargs):
        raise ValueError("unreadable")

    monkeypatch.setattr(qc, "check", broken)
    quality = {"checks": [], "passed": True}
    *_rest, quality, _path = qc.run(_plan(), {}, quality, short=short, mezzanine=short, words=[], look=None,
                                               has_video=True, make=None)
    assert quality == {"checks": [], "passed": True, "auto_qc": {"error": "unreadable"}}


# --------------------------------------------------------------------- deliberately broken clips
def _source(path, *, seconds: float = 10.0, picture: str = "", sound: str = ""):
    vf = ["-vf", picture] if picture else []
    af = ["-af", sound] if sound else []
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=f=220:r=48000:d={seconds}", *vf, *af, "-c:v", "libx264", "-preset",
                    "ultrafast", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest",
                    str(path)], check=True)
    return path


def _words(spans: list[tuple[float, float]]) -> list[dict]:
    words = []
    for a, b in spans:
        t = a + 0.2
        while t + 0.35 < b:
            words.append({"text": "word", "start": round(t, 2), "end": round(t + 0.3, 2)})
            t += 0.45
    return words


def _maker(video, words, out, work, look=None):
    def make(edit, crop=None, target=out):
        made = render.render(video, edit, words, target, work, has_video=True, has_audio=True, look=look,
                             crop_path=crop)
        return made, render.quality_check(target, expected_duration=edit.output_duration, aspect=edit.aspect,
                                          loudness_target=edit.loudness_lufs, expected_fps=edit.fps)
    return make


def _checked(video, plan, words, out, work, look=None):
    make = _maker(video, words, out, work, look)
    decisions, quality = make(plan)
    return qc.run(plan, decisions, quality, short=out, mezzanine=video, words=words, look=look, has_video=True,
                  make=make)


def _plain(seconds: float, words: list[dict], **options) -> render.EditPlan:
    plan = render.plan_edits(0.0, seconds, [], words, remove_silences=False, aspect="9:16", burn_captions=False,
                             fade_in=False)
    plan.fade_out, plan.auto_qc = False, True
    for key, value in options.items():
        setattr(plan, key, value)
    return plan


@pytest.mark.slow
def test_black_in_the_video_is_cut_out_of_the_short(tmp_path):
    video = _source(tmp_path / "black.mp4", picture="drawbox=c=black:t=fill:enable='between(t,4,6)'")
    words = _words([(0.0, 4.0), (6.0, 10.0)])
    plan = _plain(10.0, words)
    assert plan.keep == [(0.0, 10.0)]
    out = tmp_path / "out" / "clip.mp4"
    new_plan, decisions, quality, _path = _checked(video, plan, words, out, tmp_path / "work")
    record = quality["auto_qc"]
    assert [(p["kind"], p["in_video"], p["fix"]) for p in record["problems"]] == [("black", True, "cut")]
    assert record["kept"] == "new" and record["after"] == []
    assert new_plan.output_duration == pytest.approx(8.0, abs=0.1)
    assert ffmpeg_tools.probe(out).duration_s == pytest.approx(8.0, abs=0.2)
    assert ffmpeg_tools.detect_black_and_freeze(out, 8.0)["black_s"] == 0
    assert "Made again: 2.0 s cut out at 4.0 s" in decisions["notes"][-1]
    assert quality["passed"] and {c["name"]: c["ok"] for c in quality["checks"]}["picture"]
    assert not out.with_name("clip.qc.mp4").exists()


@pytest.mark.slow
def test_sound_the_render_lost_is_rendered_again_the_old_way(tmp_path, monkeypatch):
    video = _source(tmp_path / "talk.mp4", seconds=6.0)
    real = loudness.second_pass

    def drops_out(target, measured, true_peak=None):  # a broken second loudness pass: 1.5 s of nothing
        return "volume=volume=0:enable='between(t,2,3.5)'," + real(target, measured, true_peak)

    monkeypatch.setattr(loudness, "second_pass", drops_out)
    words = _words([(0.0, 6.0)])
    plan = _plain(6.0, words, exact_loudness=True)
    out = tmp_path / "out" / "clip.mp4"
    new_plan, decisions, quality, _path = _checked(video, plan, words, out, tmp_path / "work")
    record = quality["auto_qc"]
    problems = record["problems"]
    assert [(p["kind"], p["in_video"], p["fix"]) for p in problems] == [("silent", False, "sound_as_before")]
    assert problems[0]["start"] == pytest.approx(2.0, abs=0.15) and problems[0]["end"] == pytest.approx(3.5, abs=0.15)
    assert record["kept"] == "new" and record["after"] == []
    assert not new_plan.exact_loudness and decisions["sound"] == {"clean_speech": None}  # 0.8.0 sound
    assert qc.levels(qc._audio(out)).min() > qc.SILENT_DB
    assert {c["name"]: c["ok"] for c in quality["checks"]}["sound"]


@pytest.mark.slow
def test_a_still_picture_in_the_video_is_reported_not_fixed(tmp_path):
    video = _source(tmp_path / "still.mp4", seconds=7.0, picture="split[a][b];[a][b]freezeframes=first=60:last=150:replace=60")
    words = _words([(0.0, 7.0)])
    out = tmp_path / "out" / "clip.mp4"
    _new, decisions, quality, _path = _checked(video, _plain(7.0, words), words, out, tmp_path / "work")
    record = quality["auto_qc"]
    assert [(p["kind"], p["in_video"], p["fix"]) for p in record["problems"]] == [("frozen", True, None)]
    assert "as in the video itself" in record["problems"][0]["detail"] and "kept" not in record
    picture = {c["name"]: c for c in quality["checks"]}["picture"]
    assert not picture["ok"] and not picture["blocking"] and quality["passed"]
    assert not any(n.startswith("Checked:") for n in decisions["notes"])


@pytest.mark.slow
def test_a_cut_face_is_framed_again(tmp_path):
    video = _source(tmp_path / "people.mp4", seconds=4.0)
    words = _words([(0.0, 4.0)])
    # Where the face finder saw someone (the test picture has no real face): 340-500 of the 1280 across.
    look = _look([_face(k * 0.25, 420.0, width=160.0, cy=360.0, height=200.0) for k in range(16)], size=(1280, 720),
                 end=4.0)
    plan = _plain(4.0, words)
    out = tmp_path / "out" / "clip.mp4"
    bad = _crop(x=400.0, width=404, size=(1280, 720), end=4.0)  # a framing that cuts it: 62% in the picture
    make = _maker(video, words, out, tmp_path / "work", look)
    decisions, quality = make(plan, bad)
    assert decisions["_crop_path"] is bad
    _new, decisions, quality, _path = qc.run(plan, decisions, quality, short=out, mezzanine=video, words=words,
                                             look=look, has_video=True, make=make)
    record = quality["auto_qc"]
    assert [(p["kind"], p["fix"]) for p in record["problems"]] == [("face", "reframe")]
    assert record["faces_checked"] and record["kept"] == "new" and record["after"] == []
    assert decisions["_crop_path"].segments[0].keyframes[0].x == 356.0
    assert "the picture at 0.0 s moved 44 px left so no face is cut" in decisions["notes"][-1]
    assert {c["name"]: c["ok"] for c in quality["checks"]}["faces"]
