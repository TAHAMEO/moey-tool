"""0.7.20: clips whose render failed, editing styles, caption looks, text-aware captions."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Project, Source
from clipforge.handlers import media_jobs


def _clip() -> uuid.UUID:
    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        project = Project(source_id=source.id, title="p", request={})
        db.add(project)
        db.flush()
        clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=20, hook="h", status="selected")
        db.add(clip)
        db.flush()
        return clip.id


def test_a_failed_render_marks_the_clip_failed_with_the_reason(monkeypatch):
    clip_id = _clip()

    def boom(ctx):
        raise RuntimeError("FFmpeg ran out of memory")

    monkeypatch.setattr(media_jobs, "_render_job", boom)
    with pytest.raises(RuntimeError):
        media_jobs.render_job(SimpleNamespace(payload={"clip_id": str(clip_id)}))
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        assert clip.status == "failed" and "out of memory" in clip.shorts["render_error"]
    # a new attempt puts it back to "selected" while it renders
    seen = {}

    def ok(ctx):
        with session_scope() as db:
            seen["status"] = db.get(Clip, clip_id).status
        return {}

    monkeypatch.setattr(media_jobs, "_render_job", ok)
    media_jobs.render_job(SimpleNamespace(payload={"clip_id": str(clip_id)}))
    assert seen["status"] == "selected"


def test_captions_move_off_on_screen_text_and_hooks_stay_above_captions(tmp_path):
    from clipforge.media import render
    from clipforge.vendor.autoclip import captions as vc
    from clipforge.vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment
    from clipforge.vendor.autoclip.transcript import Word

    plan = render.EditPlan(clip_start=0.0, clip_end=10.0, keep=[(0.0, 10.0)], aspect="9:16")
    # a 9:16 window of a 1920x1080 video, the face high in the frame
    seg = CropSegment(0.0, 10.0, 608, 1080, keyframes=[CropKeyframe(0.0, 656.0, 0.0)])
    seg.subject_top, seg.subject_bottom = 0.15, 0.35
    path = CropPath(source_width=1920, source_height=1080, segments=[seg])
    # a name strip across the window where the captions sit (about 68-74 % down)
    place = render.caption_placement(plan, path, 0.26, text_regions=[(0.66, 0.76, 0.30, 0.70)])
    margin = place(0.0, 2.0, 0.08)
    assert margin is not None and place.moved == 1
    bottom = 1 - margin
    assert bottom <= 0.66 or bottom - 0.08 >= 0.76  # clear of the strip
    # no text: the line stays where it is
    assert render.caption_placement(plan, path, 0.26)(0.0, 2.0, 0.08) is None

    # a text hook shown with a caption line is placed above it
    ass = vc.write_ass(tmp_path / "c.ass", [Word("hello", 0.0, 0.5), Word("there", 0.5, 1.0)],
                       vc.PRESETS["signature"], width=1080, height=1920,
                       placement=lambda s, e, b: 0.45)  # the line moved up to 55 % down
    render.add_text_hook(ass, "BORN IN 1978", 1.5, width=1080, height=1920, accent="#FFE500", y_ratio=0.5)
    import pysubs2
    subs = pysubs2.load(str(ass))
    hook = next(e for e in subs.events if e.style.startswith(render.HOOK_STYLE))
    y = float(hook.text.split("\\pos(")[1].split(",")[1].split(")")[0])
    caption_top = render.caption_top_during(subs, 0.0, 1.5, 1920)
    half = subs.styles[hook.style].fontsize * 1.2 / 2 * len(["BORN IN 1978"])
    assert y + half <= caption_top


def test_auto_picks_a_style_from_the_clip_and_says_why():
    from clipforge import styles

    assert styles.resolve("auto", [], text="a b c", duration_s=10, mode="funny").key == "high_energy"
    money = "The biggest mistake with money in business is pricing. Here are three tips for more clients."
    assert styles.resolve("auto", [], text=money, duration_s=20).key == "bold_creator"
    calm = " ".join(["word"] * 30)
    choice = styles.resolve("auto", [], text=calm, duration_s=20, scores={"energy": 0.3})
    assert choice.key == "clean_podcast" and "calm" in choice.reason
    assert styles.resolve("lightning_neon", [], text="x").look["effect"] == "lightning"
    # an uploaded style is used by its key; the owner's own caption choices win over the style's
    custom = [{"id": "mine", "name": "Mine", "font": "bebas", "highlight_color": "#FF00AA"}]
    pick = styles.resolve("custom:mine", custom)
    assert pick.look == {"font": "bebas", "highlight_color": "#FF00AA"}
    assert styles.merge_look(pick.look, {"font": "", "effect": "neon", "size": "style"}) == {
        "font": "bebas", "highlight_color": "#FF00AA", "effect": "neon"}


def test_a_broken_style_file_is_refused():
    from clipforge.services.app_settings import ClipSettings

    with pytest.raises(ValueError):
        ClipSettings(custom_styles=[{"name": "x", "font": "comic-sans"}])
    with pytest.raises(ValueError):
        ClipSettings(custom_styles=[{"name": "x", "highlight_color": "yellow"}])
    assert ClipSettings(custom_styles=[{"name": "My Look!"}]).custom_styles[0]["id"] == "my_look"


def test_caption_look_font_colours_effect_and_glow_layer():
    from clipforge.media import render
    from clipforge.vendor.autoclip import captions as vc
    from clipforge.vendor.autoclip.transcript import Word

    base = vc.PRESETS["signature"]
    look = render.apply_caption_look(base, {"font": "poppins_black", "highlight_color": "#5ac8fa", "effect": "glow",
                                            "size": "large", "case": "sentence"})
    assert look.font == "Poppins Black" and look.accent == "#5AC8FA" and look.effect == "glow" and not look.all_caps
    assert look.size_ratio > base.size_ratio  # bigger: same visible capitals as Anton, then "large"
    assert render.apply_caption_look(base, {"font": "nope", "text_color": "red"}) == base
    words = [Word("we", 0.0, 0.3), Word("made", 0.3, 0.6), Word("money", 0.6, 1.0)]
    subs = vc.build_ass(words, look, width=1080, height=1920)
    glow = [e for e in subs.events if e.style.endswith("Glow")]
    main = [e for e in subs.events if not e.style.endswith("Glow")]
    assert glow and len(glow) == len(main)
    assert all(e.layer == 0 and e.text.startswith("{\\blur") for e in glow) and all(e.layer == 1 for e in main)
    assert subs.styles[glow[0].style].primarycolor.a == 255  # the glow copy has no fill of its own


def test_transitions_only_where_content_is_skipped():
    from clipforge.media import render

    pieces = [(0.0, 4.0, None), (4.3, 9.0, None), (12.5, 18.0, None), (18.2, 30.0, None)]  # skips: 0.3, 3.5, 0.2
    frames = [round((b - a) * 30) for a, b, _ in pieces]
    times = render.transition_times(pieces, frames, 30.0)
    assert len(times) == 1 and abs(times[0] - (4.0 + 4.7)) < 0.05  # only the 3.5 s skip
    parts: list[str] = []
    assert render.transition_chain(parts, "[v]", times, "flash") == "[vtr]" and "between(t," in parts[0]
    assert render.transition_chain([], "[v]", [], "flash") == "[v]"


@pytest.mark.slow
def test_a_flash_and_whoosh_render_at_a_skipped_moment(tmp_path):
    import subprocess

    import numpy as np

    from clipforge.media import render

    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x204060:s=1280x720:r=30:d=12",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=12:sample_rate=48000", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(src)], check=True, timeout=120)
    plan = render.plan_edits(0.0, 12.0, [], [], remove_silences=False, aspect="9:16", caption_style="signature",
                             burn_captions=False, punch_in=False, loudness_lufs=-14.0, music=None, music_db=-22.0,
                             watermark=None, watermark_position="top_right")
    plan.keep = [(0.0, 4.0), (7.0, 12.0)]  # 3 s skipped: one transition at 4.0 s
    plan.transition, plan.transition_sound, plan.color_boost = "flash", True, True
    plan.fade_in = plan.fade_out = False
    out = tmp_path / "clip.mp4"
    render.render(src, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)

    def mean_luma(t: float) -> float:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-vf", "scale=90:160",
                              "-f", "rawvideo", "-pix_fmt", "gray", "-"], check=True, capture_output=True).stdout
        return float(np.frombuffer(raw, np.uint8).mean())

    assert mean_luma(4.02) > mean_luma(2.0) + 60  # the white flash at the cut
    assert out.exists() and render.quality_check(out, expected_duration=9.0, aspect="9:16", loudness_target=-14)["passed"]
