"""0.7.20: clips whose render failed, editing styles, caption looks, text-aware captions."""

from __future__ import annotations

import itertools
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


def test_sound_effects_follow_the_edit_and_never_crowd():
    from clipforge.media import sfx

    full = sfx.plan_effects(level="full", total_s=30, transitions=[4.0, 5.0, 20.0], hook=True, rehooks=[22.0],
                            emphasis=[12.0, 13.0])
    names = [(e.at, e.name) for e in full]
    assert (0.05, "pop") in names and (4.0, "whoosh") in names and (20.0, "whoosh") in names
    assert all(b.at - a.at >= sfx.SPACING_S for a, b in itertools.pairwise(full))  # 5.0 and 22.0 dropped
    assert {e.name for e in full} >= {"pop", "whoosh", "impact"} and len(full) <= sfx.MAX_PER_CLIP
    assert [e.name for e in sfx.plan_effects(level="transitions", total_s=30, transitions=[4.0], hook=True,
                                             rehooks=[], emphasis=[9.0])] == ["whoosh"]
    assert sfx.plan_effects(level="none", total_s=30, transitions=[4.0], hook=True, rehooks=[], emphasis=[]) == []
    own = sfx.library_sounds([("/x/whoosh1.wav", "My Whoosh", []), ("/x/b.wav", "boom", ["impact"])])
    # 0.8.2: "boom" is also a sound of its own (shocked moments), so a file of that name serves both
    assert own == {"whoosh": "/x/whoosh1.wav", "impact": "/x/b.wav", "boom": "/x/b.wav"}
    with_own = sfx.plan_effects(level="soft", total_s=30, transitions=[4.0], hook=False, rehooks=[], emphasis=[],
                                library=own)
    assert with_own[0].path == "/x/whoosh1.wav"


@pytest.mark.parametrize("name", ["whoosh", "pop", "ding", "impact", "riser", "click"])
def test_every_built_in_sound_effect_is_made_by_ffmpeg(name):
    import subprocess

    from clipforge.media import sfx

    recipe = sfx.RECIPES[name][0]
    out = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", recipe, "-f", "s16le", "-ac", "1", "-"],
                         check=False, capture_output=True, timeout=60)
    assert out.returncode == 0 and len(out.stdout) > 400, out.stderr[-300:]


@pytest.mark.slow
def test_sound_effects_are_heard_at_their_moments(tmp_path):
    import subprocess

    import numpy as np

    from clipforge.media import render

    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x204060:s=1280x720:r=30:d=12",
                    "-f", "lavfi", "-i", "sine=frequency=220:duration=12:sample_rate=48000,volume=0.05", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(src)], check=True, timeout=120)

    def make(level: str):
        plan = render.plan_edits(0.0, 12.0, [], [], remove_silences=False, aspect="9:16", caption_style="signature",
                                 burn_captions=False, punch_in=False, loudness_lufs=-14.0, music=None, music_db=-22.0,
                                 watermark=None, watermark_position="top_right")
        plan.keep = [(0.0, 4.0), (7.0, 12.0)]
        plan.transition, plan.sfx_level, plan.voice_cleanup = "dip", level, False
        plan.hook_text, plan.hook_text_s = "BIG NEWS", 1.0
        plan.fade_in = plan.fade_out = False
        out = tmp_path / f"{level}.mp4"
        decisions = render.render(src, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
        pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(out), "-f", "s16le", "-ac", "1", "-ar", "8000", "-"],
                             capture_output=True, check=True).stdout
        return decisions, np.frombuffer(pcm, np.int16).astype(float) / 32768

    with_fx, a = make("soft")
    _, b = make("none")
    assert [e["name"] for e in with_fx["sound_effects"]] == ["pop", "whoosh"]

    def change(at: float) -> float:  # how different the two mixes are around a moment
        i, j = max(0, int((at - 0.15) * 8000)), int((at + 0.15) * 8000)
        return float(np.sqrt(np.mean((a[i:j] - b[i:j]) ** 2)))

    assert change(0.1) > 3 * change(2.5) and change(4.0) > 3 * change(2.5)


def test_keyword_icons_follow_what_is_said():
    from clipforge.media import icons
    from clipforge.vendor.autoclip.transcript import Word

    text = ["So", "I", "made", "a", "lot", "of", "money", "that", "year", "and", "it", "took", "me", "three", "hours", "every", "day", "but", "the", "idea", "was", "simple"]
    words = [Word(t, i * 0.5, i * 0.5 + 0.4) for i, t in enumerate(text)]
    chosen = icons.plan_icons(words, 30.0)
    assert [c.concept for c in chosen][:2] == ["money", "time"]
    assert all(b.at - a.at >= icons.SPACING_S for a, b in itertools.pairwise(chosen))
    assert all(icons.path_for(icons.CONCEPTS[c.concept][0]).exists() for c in chosen)
    # nothing during the text hook
    assert all(c.at > 3.0 for c in icons.plan_icons(words, 30.0, busy=[(0.0, 3.0)]))
    parts, label = icons.overlay_parts(chosen[:1], [3], "[v]", out_w=1080, out_h=1920, tops=[1300.0])
    assert label == "[io0]" and "overlay=" in parts[1] and "fade=t=in" in parts[0]


def test_every_icon_file_is_there():
    from clipforge.media import icons

    missing = [c for c, (code, _) in icons.CONCEPTS.items() if not icons.path_for(code).exists()]
    assert not missing


def test_words_behind_the_speaker_are_the_strong_ones_spaced_out():
    from clipforge.media import behind_text
    from clipforge.vendor.autoclip.transcript import Word

    words = [Word(t, i * 0.6, i * 0.6 + 0.5) for i, t in enumerate(
        ["my", "favorite", "memory", "is", "the", "homecoming", "in", "1978", "with", "my", "whole", "family", "at", "church"])]
    power = {"favorite": 0.7, "memory": 0.8, "homecoming": 0.9, "family": 0.75, "church": 0.7}
    items = behind_text.pick_words(words, power, 30.0)
    assert items[0][1] == "FAVORITE" and all(b[0] - a[0] >= behind_text.SPACING_S for a, b in itertools.pairwise(items))
    assert all(len(w) >= 3 for _, w in items)


def test_bottom_blur_lays_a_blurred_copy_over_with_a_ramp():
    from clipforge.media import render

    parts: list[str] = []
    label = render.bottom_blur_chain(parts, "[v]", 1080, 1920, 20.0, fps="30")
    assert label == "[vbb]" and any("boxblur" in p for p in parts) and any("geq=lum" in p for p in parts)


def test_rise_motion_and_glass_panel():
    from clipforge.media import render
    from clipforge.vendor.autoclip import captions as vc
    from clipforge.vendor.autoclip.transcript import Word

    words = [Word("we", 0.0, 0.3), Word("made", 0.3, 0.6), Word("it", 0.6, 1.0)]
    rise = vc.build_ass(words, vc.PRESETS["rise"], width=1080, height=1920)
    assert "\\fscy0\\t(0,140,\\fscy108)" in rise.events[1].text
    glass_look = render.apply_caption_look(vc.PRESETS["smooth"], {"effect": "glass", "text_color": "#0B0B0F"})
    glass = vc.build_ass(words, glass_look, width=1080, height=1920)
    panes = [e for e in glass.events if e.style == "Panel"]      # 0.8.4: one rounded pane behind the whole line
    assert panes and all(e.start == 0 and e.end == max(w.end for w in glass.events) for e in panes)
    letters = next(e for e in glass.events if e.style != "Panel")
    assert "\\1a&HFF&" in letters.text and "\\alpha&HFF&" not in letters.text


def test_bottom_fade_and_blur_use_alpha_not_a_grey_mask():
    from clipforge.media import render

    for chain in (render.bottom_blur_chain, render.bottom_fade_chain):
        parts: list[str] = []
        chain(parts, "[v]", 1080, 1920, 10.0, fps="30")
        graph = ";".join(parts)
        assert "alphamerge" in graph and "maskedmerge" not in graph


def test_behind_words_stay_above_the_face():
    import numpy as np

    from clipforge.media import behind_text

    person = np.zeros((behind_text.MASK_H, behind_text.MASK_W))
    person[round(0.22 * behind_text.MASK_H):, 80:210] = 1.0  # a head from 22 % of the height down
    for word in ("NOW", "FAVORITE", "INTERESTING"):
        place = behind_text.spot(person, word, behind_text._advance(word, "Anton-Regular.ttf"), 1080, 1920, face_top=0.3)
        # 0.8.6: where the head comes in front lies above the face, and nearly all of the letters above that
        assert place["cut"] <= 0.3 and place["covered"] < 0.2, (word, place)


# --- 0.7.20: a clip ends when its moment is over ---------------------------------------------------

def _words(spec: list[tuple[float, str]]) -> list[dict]:
    out = []
    for t, text in spec:
        out.append({"start": t, "end": t + 0.3, "text": text})
    return out


def test_moment_finishes_the_sentence_and_keeps_the_reaction():
    from clipforge.shorts import payoff

    words = _words([(0, "So"), (0.4, "I"), (0.8, "jumped."), (20, "And"), (20.4, "then"), (20.8, "the"),
                    (29.8, "water"), (30.3, "was"), (30.8, "freezing."), (34, "Next"), (34.4, "topic.")])
    plan = payoff.complete(words, 0.0, 30.0, events=[{"t": 31.6, "laughter": 0.8}, {"t": 32.4, "laughter": 0.6}])
    assert plan.end > 32.4, plan
    assert plan.end < 34.0  # never into the next topic
    assert any("sentence" in c for c in plan.changes) and any("reaction" in c for c in plan.changes)


def test_moment_lets_a_silent_action_play_to_the_next_shot():
    from clipforge.shorts import payoff

    words = _words([(0, "Watch"), (0.4, "this."), (25, "Here"), (25.4, "goes."), (40, "Okay.")])
    visual = [{"t": t / 2, "motion": 2.0} for t in range(52)] + [{"t": 26 + t / 2, "motion": 12.0} for t in range(8)]
    plan = payoff.complete(words, 0.0, 25.8, scenes=[{"start": 0, "end": 31.0}, {"start": 31.0, "end": 60}],
                           visual=visual)
    assert 31.0 <= plan.end <= 31.5, plan
    # a podcast pause (nothing moving) is not stretched
    calm = [{"t": t / 2, "motion": 2.0} for t in range(80)]
    assert payoff.complete(words, 0.0, 25.8, visual=calm).end == 25.8


def test_moment_never_past_the_maximum():
    from clipforge.shorts import payoff

    words = _words([(t * 0.5, "word") for t in range(200)])
    plan = payoff.complete(words, 0.0, 50.0, max_s=52.0)
    assert plan.end <= 52.0


# --- 0.7.20: 2D animations that follow the dialogue -----------------------------------------------

def test_animations_follow_what_is_said():
    from clipforge.media import animations
    from clipforge.vendor.autoclip.transcript import Word

    pad = " we talk about this a lot of the time and"
    text = ("Okay so here is the thing we made 10,000 dollars" + pad + ". First, it was simple." + pad +
            " Most people do it wrong." + pad + " then sales grow every month" + pad + " it was insane").split()
    words = [Word(t, 1.0 + i * 0.5, 1.4 + i * 0.5) for i, t in enumerate(text)]
    chosen = animations.plan(words, 40.0, level="more")
    kinds = [a.kind for a in chosen]
    assert "counter" in kinds and "step" in kinds and "cross" in kinds and "arrow_up" in kinds
    assert all(b.at - a.at >= animations.LEVELS["more"][1] for a, b in itertools.pairwise(chosen))
    assert len(animations.plan(words, 40.0, level="auto")) <= 3
    assert animations.plan(words, 40.0, level="off") == []
    only = animations.plan(words, 40.0, level="more", kinds=["counter"])
    assert {a.kind for a in only} == {"counter"}
    # nothing during the hook or an icon
    busy = [(a.at - 0.1, a.at + 0.1) for a in chosen]
    assert not {a.at for a in animations.plan(words, 40.0, level="more", busy=busy)} & {a.at for a in chosen}


def test_animations_draw_in_the_captions_pass(tmp_path):
    import subprocess

    import numpy as np

    from clipforge.media import animations
    from clipforge.vendor.autoclip import captions as vcaptions

    items = [animations.Animation(0.2, "check", "right", "right"), animations.Animation(2.2, "counter", "73%", "73%")]
    ass = animations.add_to_ass(tmp_path / "a.ass", items, width=540, height=960, bottoms=[700.0, 700.0])
    body = ass.read_text()
    assert "\\p1" in body and "\\clip(" in body and "73%" in body
    import shutil

    shutil.copytree(vcaptions.FONT_DIR, tmp_path / "fonts")

    def frame(t: float) -> np.ndarray:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=0x202020:s=540x960:r=25:d=4",
                              "-vf", "ass=a.ass:fontsdir=fonts", "-ss", str(t), "-frames:v", "1", "-f", "rawvideo",
                              "-pix_fmt", "rgb24", "-"], cwd=tmp_path, check=True, capture_output=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(960, 540, 3).astype(int)

    before, tick, count = frame(0.05), frame(1.0), frame(3.0)
    green = (tick[:, :, 1] - tick[:, :, 0] > 80).sum()
    assert green > 500 and (before[:, :, 1] - before[:, :, 0] > 80).sum() == 0
    assert np.abs(count - before).sum(axis=2).max() > 100  # the number is drawn
