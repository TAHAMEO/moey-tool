"""0.7.15 production fixes: tracking through drop-outs, face-safe one-line captions, the signature
style, frame-exact cuts, far-away speakers, burned-in source subtitles, and clip selection."""

from __future__ import annotations

import subprocess
from types import SimpleNamespace

import numpy as np
import pytest

from clipforge.media import highlights, render, source_subtitles
from clipforge.media import textutils as tu
from clipforge.shorts import captions as scaptions
from clipforge.vendor.autoclip import captions as vc
from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy
from clipforge.vendor.autoclip.reframe.faces import FaceObservation
from clipforge.vendor.autoclip.reframe.tracker import FaceTrack, stitch_tracks
from clipforge.vendor.autoclip.transcript import Word


def _face(t: float, cx: float, w: float = 100.0) -> FaceObservation:
    return FaceObservation(t=t, cx=cx, cy=400.0, width=w, height=w * 1.2, eye_y=380.0, mar=0.1)


def test_one_person_keeps_one_track_through_a_detection_drop_out():
    first = FaceTrack(id=1, observations=[_face(t / 10, 900) for t in range(30)])
    # 1.5 s without a detection, then the same face a little to the right
    second = FaceTrack(id=2, observations=[_face(4.5 + t / 10, 960) for t in range(30)])
    joined = stitch_tracks([first, second])
    assert len(joined) == 1 and len(joined[0].observations) == 60


def test_two_people_are_never_stitched_together():
    left = FaceTrack(id=1, observations=[_face(t / 10, 300) for t in range(30)])
    right = FaceTrack(id=2, observations=[_face(3.5 + t / 10, 1600) for t in range(30)])
    assert len(stitch_tracks([left, right])) == 2


def test_captions_stay_on_one_line():
    words = [Word(text=t, start=i * 0.3, end=i * 0.3 + 0.25)
             for i, t in enumerate(["unbelievable", "extraordinary", "communication", "responsibilities", "ok"])]
    groups = vc.group_words(words, max_words=4, max_chars=24)
    assert all(len(" ".join(w.text for w in g.words)) <= 24 or len(g.words) == 1 for g in groups)
    subs = vc.build_ass(words, vc.get_style("signature"), width=1080, height=1920)
    assert subs.info["WrapStyle"] == "2"  # libass never wraps a line onto a second row


def test_signature_style_marks_the_spoken_word_and_one_power_word():
    words = [Word(text=t, start=i * 0.4, end=i * 0.4 + 0.35) for i, t in enumerate(["we", "grew", "300%", "fast"])]
    style = vc.get_style("signature")
    events = vc.build_ass(words, style, width=1080, height=1920, emphasis=lambda toks: [2]).events
    assert len(events) == len(words)
    assert "\\fad(60,0)" in events[0].text  # the line pops in once
    assert "\\c&H00E5FF&" in events[1].text  # the spoken word is yellow
    assert "\\c&H7AF03C&" in events[0].text  # the power word is green


def test_signature_colours_at_most_one_clear_word():
    scores = {"we": 0.0, "grew": 0.4, "fast": 0.45}
    assert scaptions.pick(["we", "grew", "fast"], scores, strict=True) == []
    scores["300%"] = 1.0
    assert scaptions.pick(["we", "grew", "300%", "fast"], scores, strict=True) == [2]


def test_cuts_land_on_source_frames():
    plan = SimpleNamespace(keep=[(1.013, 3.987), (5.51, 5.52), (7.0, 9.0)])
    render.snap_to_frames(plan, SimpleNamespace(fps=25.0, video_offset_s=0.0))
    assert plan.keep == [(1.0, 4.0), (7.0, 9.0)]  # a piece shorter than a frame is dropped
    frames = render.piece_frames([(0.0, 1.02, None), (0.0, 1.02, None), (0.0, 1.02, None)], 25.0)
    assert sum(frames) == round(3.06 * 25)  # the running total never drifts


def _track_path(face_share: float) -> CropPath:
    seg = CropSegment(start_s=0, end_s=10, width=608, height=1080, strategy=Strategy.TRACK,
                      keyframes=[CropKeyframe(t=0, x=656, y=0)])
    seg.subject_width = face_share * 608
    seg.subject_top, seg.subject_bottom = 0.15, 0.30
    return CropPath(source_width=1920, source_height=1080, segments=[seg])


def test_a_far_away_speaker_is_framed_closer_without_going_soft():
    plan = render.plan_edits(0, 10, [], [], aspect="9:16")
    path = _track_path(0.12)
    render.frame_closer(path, plan)
    seg = path.segments[0]
    assert seg.height >= render.CLOSE_FRAMING_MIN_HEIGHT * 1080 - 2  # never more than ~1.43x
    assert abs(seg.width / seg.height - 608 / 1080) < 0.01  # still 9:16
    assert seg.subject_top < seg.subject_bottom
    near = _track_path(0.3)
    render.frame_closer(near, plan)
    assert near.segments[0].height == 1080  # a close speaker is left alone


def test_crop_ends_above_burned_in_subtitles():
    path = _track_path(0.3)
    assert source_subtitles.crop_above(path, 0.85) == 1
    seg = path.segments[0]
    assert seg.keyframes[0].y + seg.height <= 0.85 * 1080 + 1


@pytest.mark.slow
def test_burned_in_subtitles_are_detected(tmp_path):
    from pathlib import Path

    import clipforge

    font = Path(clipforge.__file__).parent / "assets" / "fonts" / "Inter-Variable.ttf"
    video = tmp_path / "subs.mp4"
    lines = ["We came out to Kansas", "nobody knew anything", "and they built a town", "it is still here today",
             "my family is part of it", "that is the dream"]
    # a moving grey scene, and a centred white subtitle line that changes every second near the bottom
    text = ",".join(f"drawtext=fontfile={font}:text='{line}':fontsize=54:fontcolor=white:borderw=3:"
                    f"x=(w-text_w)/2:y=940:enable='between(t,{i},{i + 0.95})'" for i, line in enumerate(lines))
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=25:d=6",
                    "-vf", f"hue=s=0,eq=brightness=-0.2,{text}", "-g", "12", "-pix_fmt", "yuv420p",
                    str(video)], check=True)
    band = source_subtitles.detect_band(video, 0, 6)
    assert band is not None and 0.8 < band < 0.87


def test_clips_never_start_on_a_connector_word():
    for word in ("however", "لیکن", "तो"):
        assert word in tu.DANGLING_START


def test_near_duplicates_use_shared_words_when_the_embedder_is_blind():
    vec = np.ones(4, dtype=np.float32) / 2
    texts = ["alpha beta gamma delta", "alpha beta gamma delta epsilon", "zeta theta iota kappa", "lambda sigma omega tau"]
    shortlist = [SimpleNamespace(text=t, features={"_vec": vec}) for t in texts]
    same = highlights._near_duplicate_test(shortlist)
    assert same(shortlist[0], shortlist[1])
    assert not same(shortlist[0], shortlist[2])


def test_a_long_pause_touched_by_a_word_edge_is_still_shortened():
    words = [{"text": "family.", "start": 248.9, "end": 249.52}, {"text": "Wonderful.", "start": 250.7, "end": 250.94},
             {"text": "What's", "start": 251.28, "end": 251.76}]
    # energy-based silence on a 0.5 s grid: it starts before "family." ends
    plan = render.plan_edits(248.0, 253.0, [(249.0, 251.5)], words, min_silence_s=0.5)
    assert len(plan.keep) == 2
    (_, cut_start), (cut_end, _) = plan.keep
    assert 249.52 < cut_start < cut_end < 250.7  # only the quiet between the words goes


def test_an_um_is_found_on_the_waveform_between_the_words():
    from clipforge.media import cutpoints

    def frames(pattern: str) -> np.ndarray:
        return np.array([c == "S" for c in pattern])

    # word before (runs past where speech recognition says it ends) | quiet | um | quiet | next word
    speech = frames("S" * 30 + "." * 30 + "S" * 40 + "." * 20 + "S" * 30)
    start, end = cutpoints._hesitation_span(speech, 25, 117, guard=6)
    assert 30 <= start < 60 and 100 <= end < 120  # the cut sits in the two quiets, the um inside it
    # an "uh" that runs straight into the next word has no clean cut: it stays
    assert cutpoints._hesitation_span(frames("S" * 30 + "." * 30 + "S" * 70), 25, 117, guard=6) is None


def test_a_vertical_source_still_hides_its_subtitles(monkeypatch, tmp_path):
    """A phone video that is already 9:16 used the whole frame, its own subtitles included."""
    monkeypatch.setattr(render.ffmpeg_tools, "probe", lambda _p: SimpleNamespace(width=1080, height=1920, fps=30.0))
    monkeypatch.setattr(source_subtitles, "detect_band", lambda *_a, **_k: 0.85)
    plan = render.plan_edits(0, 10, [], [], aspect="9:16", burn_captions=True)
    plan.close_framing = False
    path = render.crop_path_for(tmp_path / "phone.mp4", plan, has_video=True)
    seg = path.segments[0]
    assert seg.keyframes[0].y + seg.height <= 0.85 * 1920 + 1
    assert any("subtitles burned in" in note for note in plan.notes)


def test_close_framing_centres_on_the_face_not_on_the_old_window():
    plan = render.plan_edits(0, 10, [], [], aspect="9:16")
    seg = CropSegment(start_s=0, end_s=10, width=1080, height=1920, strategy=Strategy.TRACK,
                      keyframes=[CropKeyframe(t=0, x=0, y=0)])  # a phone video: the window is the whole frame
    seg.subject_width, seg.subject_top, seg.subject_bottom, seg.subject_cx = 160.0, 0.15, 0.3, 0.62
    path = CropPath(source_width=1080, source_height=1920, segments=[seg])
    render.frame_closer(path, plan)
    face_x = 0.62 * 1080
    assert abs((seg.keyframes[0].x + seg.width / 2) - face_x) < 2  # the new window is centred on the face
    assert abs(seg.subject_cx - 0.5) < 0.01


def test_a_small_speaker_in_a_square_video_is_not_made_smaller():
    seg = CropSegment(start_s=0, end_s=10, width=608, height=1080, strategy=Strategy.TRACK,
                      keyframes=[CropKeyframe(t=0, x=236, y=0)])
    seg.subject_width = 150.0  # 25 % of the 9:16 window: a seated speaker
    path = CropPath(source_width=1080, source_height=1080, segments=[seg])
    render.apply_framing(path, render.plan_edits(0, 10, [], [], aspect="9:16", framing="auto"))
    assert not seg.fit and seg.width == 608


def test_a_text_card_video_gets_no_second_set_of_words(monkeypatch, tmp_path):
    monkeypatch.setattr(render.ffmpeg_tools, "probe", lambda _p: SimpleNamespace(width=1920, height=1080, fps=25.0))
    monkeypatch.setattr(source_subtitles, "detect_band", lambda *_a, **_k: None)
    monkeypatch.setattr(source_subtitles, "detect_text_card", lambda *_a, **_k: True)
    plan = render.plan_edits(0, 10, [], [], aspect="9:16", burn_captions=True)
    path = CropPath(source_width=1920, source_height=1080,
                    segments=[CropSegment(start_s=0, end_s=10, width=1920, height=1080, fit=True)])
    render._hide_source_subtitles(tmp_path / "card.mp4", path, plan)
    assert plan.burn_captions is False and plan.source_shows_words
    with_person = render.plan_edits(0, 10, [], [], aspect="9:16", burn_captions=True)
    render._hide_source_subtitles(tmp_path / "card.mp4", _track_path(0.3), with_person)
    assert with_person.burn_captions is True


def test_frame_one_text_is_a_phrase_that_was_said_in_one_go():
    from clipforge.shorts import hook as shook

    assert shook.shorten("If you, you have to choose one.") == "CHOOSE ONE"  # no stumble, no glued words
    assert shook.shorten("Why do 90% of startups fail?") == "WHY DO 90% OF STARTUPS FAIL?"
    text = shook.shorten("One of the questions I always get from anybody is are you related?")
    assert text in "ONE OF THE QUESTIONS I ALWAYS GET FROM ANYBODY IS ARE YOU RELATED?"  # consecutive words


def test_um_and_uh_are_left_out_of_the_captions_when_fillers_are_removed():
    words = [{"text": t, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, t in enumerate(["Uh,", "would", "you", "tell", "us"])]
    kept = render.remap_words(words, [(0.0, 3.0)])
    shown = [w.text for w in kept if render._norm_word(w.text) not in render.HESITATIONS]
    assert shown == ["would", "you", "tell", "us"]
    assert render.EditPlan.__dataclass_fields__["caption_hide_hesitations"].default is False


def test_an_enlarged_crop_is_sharpened_before_it_is_enlarged():
    assert render.upscale_sharpen(1.0) is None
    assert render.upscale_sharpen(1.1) is None
    assert render.upscale_sharpen(1.78) == "unsharp=3:3:0.4:3:3:0"


def test_colour_tags_only_for_untagged_or_hd_sources():
    from clipforge.media import ffmpeg_tools

    base = {"duration_s": 1.0, "has_video": True, "has_audio": True, "width": 1920, "height": 1080, "fps": 30.0,
                "video_codec": "h264", "audio_codec": "aac", "rotation": 0, "format_name": "mp4", "bit_rate": None}
    assert "bt709" in ffmpeg_tools.color_tags(ffmpeg_tools.ProbeResult(**base))
    assert ffmpeg_tools.color_tags(ffmpeg_tools.ProbeResult(**base, color_space="smpte170m")) == []


@pytest.mark.slow
def test_progress_bar_sharpening_and_voice_cleanup_render(tmp_path):
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=25:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=4", "-c:v", "libx264", "-preset", "ultrafast",
                    "-c:a", "aac", "-shortest", str(src)], check=True, timeout=120)
    plan = render.plan_edits(0.0, 4.0, [], [], remove_silences=False, aspect="9:16", caption_style="bold_pop",
                             burn_captions=False, punch_in=False, loudness_lufs=-14.0, music=None, music_db=-22.0,
                             watermark=None, watermark_position="top_right")
    plan.progress_bar, plan.fade_in, plan.fade_out = True, False, False
    out = tmp_path / "clip.mp4"
    render.render(src, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)

    def row(t: float) -> np.ndarray:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-vf", "crop=iw:4:0:2",
                              "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], check=True, capture_output=True).stdout
        return np.frombuffer(raw, dtype=np.uint8).reshape(4, -1, 3)[1]

    def filled(t: float) -> float:  # share of the top row that is the yellow bar
        px = row(t).astype(int)
        return float(np.mean((px[:, 0] > 200) & (px[:, 1] > 180) & (px[:, 2] < 90)))

    assert filled(1.0) < filled(3.0)
    assert 0.12 < filled(1.0) < 0.4 and 0.6 < filled(3.0) < 0.9
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=color_space",
                            "-of", "csv=p=0", str(out)], check=True, capture_output=True, text=True).stdout.strip()
    assert probe == "bt709"


def test_a_1440p_source_can_keep_its_detail_when_asked(tmp_path):
    from clipforge.media import ffmpeg_tools, smart_source

    info = ffmpeg_tools.ProbeResult(duration_s=1.0, has_video=True, has_audio=True, width=2560, height=1440, fps=30.0,
                                    video_codec="h264", audio_codec="aac", rotation=0, format_name="mp4", bit_rate=None)
    assert not smart_source.can_copy(tmp_path / "x.mp4", info).ok  # default: edit copy at most 1080p
    assert "1080p" in smart_source.can_copy(tmp_path / "x.mp4", info).reason
    big = ffmpeg_tools.ProbeResult(**{**info.to_dict(), "width": 3840, "height": 2160})
    assert "1440p" in smart_source.can_copy(tmp_path / "x.mp4", big, max_short=1440).reason
