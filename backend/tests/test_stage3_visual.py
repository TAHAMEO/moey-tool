"""CLIPFORGE 2.0 Stage 3 — visual editing: motion effects, pacing, split-screen, B-roll.

Planners are tested on known inputs; rendering is tested with REAL FFmpeg on synthetic media:
a dot tracked through an eased zoom (smoothness), a two-person video checked with the face
detector on each half of the output, and a B-roll window checked by colour.
"""

from __future__ import annotations

import itertools
import subprocess
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from clipforge.media import ffmpeg_tools, render
from clipforge.visual import broll as vbroll
from clipforge.visual import motion as vmotion
from clipforge.visual import plan as vplan
from clipforge.visual import split as vsplit
from clipforge.visual.contracts import MotionEffect

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _words(sentences: list[str], start: float = 0.3, gap: float = 0.5) -> list[dict]:
    words, t = [], start
    for sentence in sentences:
        for token in sentence.split():
            words.append({"text": token, "start": round(t, 3), "end": round(t + 0.3, 3)})
            t += 0.38
        t += gap
    return words


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True)


# ------------------------------------------------------------------ motion planning
def test_motion_effects_follow_the_editorial_roles():
    words = _words(["Why do most people never save any money?", "Because they save what is left.",
                    "I did this for six years.", "Pay yourself first on payday.", "That is the whole trick."])
    dur = words[-1]["end"] + 0.3
    roles = [vmotion.RoleSpan("hook", 0.0, 3.4, "Why do most people never save any money?"),
             vmotion.RoleSpan("development", 3.4, 11.0),
             vmotion.RoleSpan("payoff", 11.0, dur, "That is the whole trick.")]
    roles[0].end, roles[1].start = 3.0, 3.0
    inputs = vmotion.MotionInputs(duration=dur, words=words, cuts=[3.0], roles=roles, existing_changes=[], blocked=[])
    effects, _ = vmotion.plan(inputs, intensity="normal", pacing=False)
    kinds = {e.kind: e for e in effects}
    assert kinds["push_in"].start == 0.0 and kinds["push_in"].end == 3.0 and kinds["push_in"].scale == 1.06
    assert kinds["push_in"].release_s == 0.0  # ends on the cut at 3.0 s: no ease back needed
    no_cut = vmotion.MotionInputs(duration=dur, words=words, cuts=[], roles=roles, existing_changes=[], blocked=[])
    eased = next(e for e in vmotion.plan(no_cut, pacing=False)[0] if e.kind == "push_in")
    assert eased.release_s > 0  # no cut to hide the return: it eases back instead of snapping
    assert kinds["punch_in"].start == pytest.approx(11.0) and kinds["punch_in"].scale == 1.12
    assert all(e.reason for e in effects) and "payoff" in kinds["punch_in"].reason
    subtle, _ = vmotion.plan(inputs, intensity="subtle", pacing=False)
    assert max(e.scale for e in subtle) <= 1.08  # restraint


def test_pacing_fills_long_static_shots_at_word_boundaries():
    words = _words([f"This is calm steady sentence number {n} about one idea." for n in range(6)])
    dur = words[-1]["end"] + 0.3
    inputs = vmotion.MotionInputs(duration=dur, words=words, cuts=[], roles=[], existing_changes=[], blocked=[])
    effects, report = vmotion.plan(inputs, pacing=True, role_effects=False)
    assert report["longest_static_before_s"] == pytest.approx(dur, abs=0.01)
    assert report["pacing_effects"] >= 2 and report["longest_static_after_s"] <= 5.3
    starts = {w["start"] for w in words}
    for e in effects:
        assert e.kind == "pace_punch" and "pacing" in e.reason
        assert any(abs(e.start + 0.02 - s) < 1e-6 for s in starts)  # cuts in at a word, never mid-word
    assert sum(e.duration for e in effects) <= vmotion.MAX_SHARE * dur + 1e-6
    assert all(b.start >= a.end + vmotion.MIN_GAP_S - 1e-6 for a, b in itertools.pairwise(effects))


def test_pacing_is_content_aware():
    fast = _words(["one two three four five six seven eight nine ten eleven twelve"], gap=0.0)
    for w in fast:  # ~4 words a second
        w["start"], w["end"] = w["start"] * 0.6, w["end"] * 0.6
    assert vmotion.pace_interval(fast, 2.0) == 2.5
    slow = [{"text": "word", "start": i * 0.7, "end": i * 0.7 + 0.3} for i in range(12)]
    assert vmotion.pace_interval(slow, 4.0) == 5.0
    assert vmotion.pace_interval(slow, 4.0, role="payoff") == 5.0
    normal = [{"text": "word", "start": i * 0.36, "end": i * 0.36 + 0.3} for i in range(20)]
    assert vmotion.pace_interval(normal, 3.0) == 3.5


def test_zoom_curve_is_smooth_and_bounded():
    push = MotionEffect(kind="push_in", start=1.0, end=4.0, scale=1.06, attack_s=3.0, reason="hook push")
    values = [vmotion.sample_zoom(push, 1.0 + i / 30) for i in range(91)]
    assert values[0] == pytest.approx(1.0) and values[-1] == pytest.approx(1.06)
    assert all(b >= a for a, b in itertools.pairwise(values))  # never zooms back mid-move
    punch = MotionEffect(kind="punch_in", start=0.0, end=2.0, scale=1.12, attack_s=0.18, release_s=0.35, reason="payoff")
    assert vmotion.sample_zoom(punch, 0.18) == pytest.approx(1.12)
    assert vmotion.sample_zoom(punch, 2.0) == pytest.approx(1.0)  # eased back, no snap
    with pytest.raises(ValueError):
        MotionEffect(kind="punch_in", start=0, end=0.2, scale=1.1, attack_s=0, reason="too short")


# ------------------------------------------------------------------ motion rendering (real FFmpeg)
def test_eased_zoom_renders_without_jitter(tmp_path):
    assert vmotion.eased_zoom_supported()
    w, h = 1080, 1920
    img = Image.new("RGB", (w, h), (40, 40, 40))
    ImageDraw.Draw(img).ellipse((854, 1526, 874, 1546), fill=(255, 255, 255))
    img.save(tmp_path / "src.png")
    effect = MotionEffect(kind="push_in", start=0.0, end=3.0, scale=1.06, attack_s=3.0, focus_y=0.42, reason="test")
    parts: list[str] = ["[0:v]null[v0]"]
    current = render.motion_chain(parts, "[v0]", [effect.model_dump()], w, h, 3.0)
    _ffmpeg("-loop", "1", "-framerate", "30", "-t", "3", "-i", str(tmp_path / "src.png"),
            "-filter_complex", ";".join(parts), "-map", current, str(tmp_path / "f_%03d.png"))
    xs, ys = [], []
    for i in range(1, 91):
        a = np.asarray(Image.open(tmp_path / f"f_{i:03d}.png").convert("L"), dtype=np.float32)
        weight = np.clip(a - 60, 0, None)
        yy, xx = np.indices(a.shape)
        xs.append((xx * weight).sum() / weight.sum())
        ys.append((yy * weight).sum() / weight.sum())
    dx, dy = np.diff(xs), np.diff(ys)
    # The zoom is centred on the focus point (0.5, 0.42): the dot ends where a 1.06 zoom about that
    # point puts it. (The scale+crop version zoomed about the top-left corner: +51 px / +92 px.)
    z = 1.06
    assert xs[-1] == pytest.approx((864 - (w - w / z) * 0.5) * z, abs=1.0)
    assert ys[-1] == pytest.approx((1536 - (h - h / z) * 0.42) * z, abs=1.0)
    assert (dx > -0.05).all() and (dy > -0.05).all()  # never moves backwards
    # No jolts: sub-pixel precision (measured 0.27 px; the scale+crop version measured 0.92 px).
    assert max(np.abs(np.diff(dx)).max(), np.abs(np.diff(dy)).max()) < 0.4


@pytest.fixture(scope="module")
def talk_video(tmp_path_factory):
    out = tmp_path_factory.mktemp("v") / "talk.mp4"
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=s=720x1280:r=30", "-t", "12", "-f", "lavfi", "-i", "sine=f=330:d=12",  # upright: nothing is outside, so it is no slide to keep still
            "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(out))
    return out


def test_render_with_motion_effects_passes_quality_checks(tmp_path, talk_video):
    words = _words(["Here is the biggest mistake people make.", "They wait for the end of the month.",
                    "Instead pay yourself first.", "That is the whole trick."])
    plan = render.plan_edits(0.0, 10.0, [], words, remove_silences=False, aspect="9:16", burn_captions=True)
    plan.motion = [MotionEffect(kind="push_in", start=0.0, end=2.5, scale=1.06, attack_s=2.5, reason="hook").model_dump(),
                   MotionEffect(kind="punch_in", start=7.0, end=9.0, scale=1.12, attack_s=0.18, release_s=0.35,
                                reason="payoff").model_dump()]
    out = tmp_path / "clip.mp4"
    decisions = render.render(talk_video, plan, words, out, tmp_path / "work", has_video=True, has_audio=True)
    qc = render.quality_check(out, expected_duration=plan.output_duration, aspect="9:16", loudness_target=-14)
    checks = {c["name"]: c["ok"] for c in qc["checks"]}
    assert checks["dimensions"] and checks["duration"] and checks["video_codec"], qc["checks"]
    assert [m["kind"] for m in decisions["motion"]] == ["push_in", "punch_in"]


# ------------------------------------------------------------------ split-screen
def test_split_detection_needs_two_stable_separated_people():
    two = [{"t": t / 2, "faces": [{"cx": 0.27, "cy": 0.4, "area": 0.02}, {"cx": 0.74, "cy": 0.42, "area": 0.018}]}
           for t in range(20)]
    layout, why = vsplit.detect(two, [(0.0, 10.0)], 1920, 1080)
    assert layout is not None and "two people" in why
    assert layout.top.x < layout.bottom.x  # the left person goes on top
    for box in (layout.top, layout.bottom):
        assert box.x + box.w <= 1920 and box.y + box.h <= 1080 and abs(box.w / box.h - 9 / 8) < 0.02
    one = [{"t": t / 2, "faces": [{"cx": 0.5, "cy": 0.4, "area": 0.02}]} for t in range(20)]
    assert vsplit.detect(one, [(0.0, 10.0)], 1920, 1080)[0] is None
    close = [{"t": t / 2, "faces": [{"cx": 0.45, "cy": 0.4, "area": 0.02}, {"cx": 0.55, "cy": 0.4, "area": 0.02}]}
             for t in range(20)]
    assert "apart" in vsplit.detect(close, [(0.0, 10.0)], 1920, 1080)[1]


def test_reaction_cam_over_a_video_is_one_picture_not_a_split():
    """0.7.60: a facecam in a corner over the video it reacts to was stacked as two scenes."""
    import random

    rnd = random.Random(3)
    react = [{"t": t / 2, "faces": [{"cx": rnd.uniform(0.3, 0.6), "cy": rnd.uniform(0.3, 0.5), "area": 0.02},
                                    {"cx": 0.86, "cy": 0.82, "area": 0.012}]} for t in range(20)]
    layout, why = vsplit.detect(react, [(0.0, 10.0)], 1920, 1080)
    assert layout is None and ("heights" in why or "corner" in why), why
    assert vsplit.picture_in_picture(react, [(0.0, 10.0)])
    level = [{"t": t / 2, "faces": [{"cx": rnd.uniform(0.15, 0.45), "cy": rnd.uniform(0.3, 0.5), "area": 0.02},
                                    {"cx": 0.72, "cy": 0.42, "area": 0.016}]} for t in range(20)]
    assert vsplit.detect(level, [(0.0, 10.0)], 1920, 1080)[0] is None  # one face keeps changing
    two = [{"t": t / 2, "faces": [{"cx": 0.27, "cy": 0.4, "area": 0.02}, {"cx": 0.74, "cy": 0.42, "area": 0.018}]}
           for t in range(20)]
    assert not vsplit.picture_in_picture(two, [(0.0, 10.0)])  # a real interview stays a split


@pytest.fixture(scope="module")
def two_people(tmp_path_factory):
    """A 1920x1080 'interview': the same real face on the left and on the right."""
    d = tmp_path_factory.mktemp("two")
    out = d / "two.mp4"
    face = FIXTURES / "astronaut.jpg"
    _ffmpeg("-f", "lavfi", "-i", "color=c=0x2d3436:s=1920x1080:r=30:d=6", "-loop", "1", "-framerate", "30", "-t", "6",
            "-i", str(face), "-f", "lavfi", "-i", "sine=f=300:d=6",
            "-filter_complex", "[1:v]scale=560:560,split[a][b];[0:v][a]overlay=180:240[l];[l][b]overlay=1180:240[v]",
            "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-shortest", str(out))
    return out


def _faces_in(image: np.ndarray) -> int:
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions
    from mediapipe.tasks.python.vision import FaceDetector, FaceDetectorOptions

    from clipforge.media import models

    detector = FaceDetector.create_from_options(FaceDetectorOptions(
        base_options=BaseOptions(model_asset_path=str(models.ensure("face_detector"))), min_detection_confidence=0.4))
    try:
        result = detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(image)))
        return len(result.detections or [])
    finally:
        detector.close()


def test_split_screen_render_puts_one_person_in_each_half(tmp_path, two_people):
    samples = vsplit.sample_faces(two_people, [(0.0, 6.0)])
    assert sum(len(v["faces"]) == 2 for v in samples) >= 0.8 * len(samples)  # both people found
    layout, why = vsplit.detect(samples, [(0.0, 6.0)], 1920, 1080)
    assert layout is not None, why
    plan = render.plan_edits(0.0, 5.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False)
    plan.layout = layout.model_dump()
    out = tmp_path / "split.mp4"
    decisions = render.render(two_people, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
    assert decisions["layout"]["kind"] == "split"
    info = ffmpeg_tools.probe(out)
    assert (info.width, info.height) == (1080, 1920)
    frame = render.ffmpeg_tools.sample_frames(out, fps=1, width=1080, start_s=2.0, end_s=2.9)
    _t, image = next(iter(frame))
    top, bottom = image[: image.shape[0] // 2], image[image.shape[0] // 2:]
    assert _faces_in(top) == 1 and _faces_in(bottom) == 1


# ------------------------------------------------------------------ B-roll
LINES = ["Here is the biggest sleep mistake.", "Checking your phone in bed keeps your brain awake.",
         "Put the phone in another room and buy a cheap alarm clock.", "Within a week you sleep better.",
         "That is the lesson."]


def test_broll_matches_what_is_said_and_respects_protected_moments():
    from clipforge.providers.embeddings import get_embedder

    words = _words(LINES)
    dur = words[-1]["end"] + 0.3
    library = [vbroll.LibraryClip("1", "Alarm clock ringing", ["alarm", "clock", "bedroom"], "/x.mp4", 6.0),
               vbroll.LibraryClip("2", "Pasta cooking in a pan", ["food", "kitchen"], "/y.mp4", 6.0)]
    placements, suggestions, _notes = vbroll.plan(words, dur, library, embedder=get_embedder())
    assert [p.library_item_id for p in placements] == ["1"]  # the pasta clip matches nothing said
    p = placements[0]
    alarm_line = vbroll.tu.sentences(words)[2]
    assert alarm_line.start < p.start < p.end <= alarm_line.end and 1.5 <= p.duration <= 3.5
    assert p.start >= 3.0 and "alarm" in p.reason.lower()
    # Lines without a match get a prompt for the owner; the hook and ending never get B-roll.
    assert all(s.start >= 3.0 for s in suggestions)
    # A weakly related line ("phone in bed", 0.58) never gets the clip, even when the best line is
    # protected (the payoff keeps the speaker on screen).
    roles = lambda t: "payoff" if alarm_line.start - 0.1 < t < alarm_line.end + 0.1 else "development"
    protected, _s, _n = vbroll.plan(words, dur, library, embedder=get_embedder(), role_at=roles)
    assert protected == []


def test_broll_render_shows_the_cutaway_only_in_its_window(tmp_path, talk_video):
    red = tmp_path / "red.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=c=red:s=1280x720:r=30:d=5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(red))
    words = _words(LINES)
    plan = render.plan_edits(0.0, 10.0, [], words, remove_silences=False, aspect="9:16", burn_captions=False,
                             punch_in=False)
    plan.broll = [{"start": 4.0, "end": 6.0, "library_item_id": "1", "path": str(red), "title": "red"}]
    out = tmp_path / "broll.mp4"
    decisions = render.render(talk_video, plan, words, out, tmp_path / "work", has_video=True, has_audio=True)
    assert decisions["broll"][0]["start"] == 4.0 and "path" not in decisions["broll"][0]
    frames = dict(ffmpeg_tools.sample_frames(out, fps=2, width=270))
    def redness(t):
        img = frames[min(frames, key=lambda k: abs(k - t))].astype(np.float32)
        return float(img[..., 0].mean() - img[..., 1:].mean())
    assert redness(5.0) > 150 and redness(2.0) < 60 and redness(8.0) < 60
    info = ffmpeg_tools.probe(out)
    assert info.has_audio and abs(info.duration_s - plan.output_duration) < 0.35  # dialogue untouched


# ------------------------------------------------------------------ the visual plan
def test_visual_plan_maps_editorial_roles_onto_the_output_timeline():
    keep = [(20.0, 23.0), (5.0, 9.0), (9.0, 12.0)]  # a cold open, then a continuous stretch
    assert vplan.output_cuts(keep) == [3.0]  # 9.0 -> 9.0 continues: not a cut
    segments = [{"role": "hook", "start_s": 20.0, "end_s": 23.0, "text": "hook"},
                {"role": "development", "start_s": 5.0, "end_s": 9.0},
                {"role": "payoff", "start_s": 9.0, "end_s": 12.0}]
    roles = vplan.output_roles(segments, keep)
    assert [(r.role, r.start, r.end) for r in roles] == [("hook", 0.0, 3.0), ("development", 3.0, 7.0),
                                                          ("payoff", 7.0, 10.0)]
    assert vplan.to_source(keep, 4.0) == pytest.approx(6.0) and vplan.to_output(keep, 10.0) == pytest.approx(8.0)


def test_everything_off_renders_as_before():
    from clipforge.handlers.media_jobs import build_visual
    from clipforge.services.app_settings import VisualSettings

    plan = render.plan_edits(0.0, 10.0, [], [], aspect="9:16")
    assert build_visual(plan, [], {}, VisualSettings(split_screen="off"), timeline=None, mezzanine=Path("/nonexistent"),
                        has_video=True, library=[], request={}) is None
    assert plan.motion == [] and plan.layout is None and plan.broll == []


def test_a_facecam_inset_is_found_by_its_frame(tmp_path):
    """0.7.60: a facecam too small for the face detector is still found (its border stays put)."""
    pip, plain = tmp_path / "pip.mp4", tmp_path / "plain.mp4"
    _ffmpeg("-f", "lavfi", "-i", "mandelbrot=s=960x540:r=25", "-f", "lavfi", "-i", "testsrc2=s=240x136:r=25",
            "-filter_complex", "[0:v][1:v]overlay=W-w-12:H-h-12,format=yuv420p[v]", "-map", "[v]", "-t", "12",
            "-g", "25", "-c:v", "libx264", "-preset", "veryfast", str(pip))
    _ffmpeg("-f", "lavfi", "-i", "mandelbrot=s=960x540:r=25", "-t", "12", "-g", "25", "-pix_fmt", "yuv420p",
            "-c:v", "libx264", "-preset", "veryfast", str(plain))
    box = vsplit.inset_box(pip, 0.0, 12.0)
    assert box is not None and box[0] > 0.6 and box[1] > 0.6, box
    assert vsplit.inset_box(plain, 0.0, 12.0) is None
