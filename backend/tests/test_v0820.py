"""0.8.2: memes, camera moments, animated scenes, new backgrounds, decoration."""

from __future__ import annotations

import io
import itertools
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from clipforge import styles, templates
from clipforge.handlers import media_jobs
from clipforge.media import background, decoration, memes, moments, render, scenes, sfx
from clipforge.services import app_settings
from clipforge.services.app_settings import ClipSettings


def said(text: str, step: float = 0.5) -> list:
    return [SimpleNamespace(text=w, start=0.5 + i * step, end=0.5 + i * step + step * 0.8) for i, w in enumerate(text.split())]


# ------------------------------------------------------------------ memes
def test_memes_land_on_what_is_said_apart_and_never_in_a_busy_moment():
    words = said("this is crazy and then I got so much money and everybody asked why did we win it was genius really a genius idea my friend")
    total = words[-1].end + 3
    found = memes.plan(words, total, level="more")
    assert 2 <= len(found) <= 6
    assert all(b.at - a.at >= 3.0 for a, b in itertools.pairwise(found))
    assert all(m.at + m.seconds <= total for m in found)
    a = found[0]
    again = memes.plan(words, total, level="more", busy=[(a.at - 0.5, a.at + a.seconds + 0.5)])
    assert all(m.at + m.seconds <= a.at - 0.5 or m.at >= a.at + a.seconds + 0.5 for m in again)
    assert memes.plan(said("the table is next to the window in the room"), 10.0, level="more") == []


def test_only_the_chosen_kinds_and_your_own_by_its_tags():
    words = said("so then the boss said chai is ready and I had crazy money")
    mine = memes.OwnMeme(path="x.png", title="Tea", tags=["chai"])
    found = memes.plan(words, 12.0, level="more", kinds=["own"], own=[mine])
    assert [(m.kind, m.word.lower().strip(".")) for m in found] == [("own", "chai")]
    assert all(m.kind == "alert" for m in memes.plan(words, 12.0, level="more", kinds=["alert"]))


def test_every_meme_picture_and_sound_is_there():
    files = [Path(f) for f in sfx.bundled_paths([(1.0, name) for name in sfx.MEME_SOUNDS])]
    assert all(f.exists() for f in files) and {f.stem for f in files} >= set(sfx.MEME_SOUNDS)
    assert not {Path(f).stem for f in sfx.bundled_paths()} & set(sfx.MEME_SOUNDS), "added only when used"
    assert (memes.MEME_DIR / "LICENSE.txt").exists() and len(list(memes.MEME_DIR.glob("*.png"))) >= 40


def test_no_jokes_by_themselves_on_a_sad_story():
    spec = styles.PRESETS["high_energy"]
    sad = "my mother died that year, she had cancer and after the funeral I cried every night"
    for text, expected in ((sad, "off"), ("we had such a good day", "on")):
        plan = SimpleNamespace()
        media_jobs._extras_onto(plan, ClipSettings(), spec, text=text)
        assert plan.memes == expected
    plan = SimpleNamespace()
    media_jobs._extras_onto(plan, ClipSettings(memes="on"), spec, text=sad)
    assert plan.memes == "on", "what the owner switched on stays on"


def test_plain_settings_and_a_plain_style_change_nothing():
    plan = SimpleNamespace()
    media_jobs._extras_onto(plan, ClipSettings(), styles.PRESETS["dynamic_minimal"], text="hello")
    assert (plan.memes, plan.scenes, plan.decoration, plan.frame, plan.background_swap) == ("off",) * 5
    assert not (plan.eye_focus or plan.word_zoom or plan.reactions)


# ------------------------------------------------------------------ moments
def test_a_shocked_line_gets_a_look_and_a_calm_one_does_not():
    r = moments.plan_reactions(said("and he told me the price and I said wow that is unbelievable for a house"), 12.0)
    assert r and r[0].look in moments.LOOKS and "wow" in r[0].word.lower()
    assert moments.plan_reactions(said("we walked along the river and had lunch"), 12.0) == []
    assert all(x.look == "blackout" for x in moments.plan_reactions(said("wow no way that is crazy"), 9.0, look="blackout"))


# ------------------------------------------------------------------ scenes
def test_full_animation_covers_the_whole_short():
    words = said("we made $500 in one day and sales grew every month because people love a simple idea do you know why it works")
    total = words[-1].end + 0.5
    found = scenes.plan(words, total, mode="full", busy=[], salt=1)
    assert found[0].start == 0 and abs(found[-1].end - total) < 0.05
    assert all(abs(a.end - b.start) < 0.02 for a, b in itertools.pairwise(found)), "no hole between two scenes"
    assert all(s.kind in scenes.KINDS for s in found)


# ------------------------------------------------------------------ settings, templates, library
def test_settings_are_checked(owner_client):
    ok = owner_client.patch("/api/settings/clips", json={"memes": "more", "meme_kinds": ["sticker", "own"], "background_swap": "studio",
                                                         "decoration": "dust", "frame": "neon", "animated_scenes": "mix"})
    assert ok.status_code == 200, ok.text
    assert owner_client.get("/api/settings").json()["clips"]["background_swap"] == "studio"
    for bad in ({"background_swap": "../../etc/passwd"}, {"background_swap": "beach"}, {"memes": "lots"}, {"meme_kinds": ["nope"]}):
        assert owner_client.patch("/api/settings/clips", json=bad).status_code in (400, 422), bad


def test_new_templates_and_categories():
    new = {"meme_reaction", "meme_classic", "alert_overload", "boss_moment", "manga_shock", "animated_story", "animated_explainer",
           "eye_lock", "plot_twist", "studio_swap", "dusty_film", "retro_vhs"}
    assert new <= set(templates.PRESETS)
    c = ClipSettings().model_copy(update=templates.settings_over(templates.PRESETS["animated_story"]))
    assert c.animated_scenes == "full"
    for key in {**background.BUILTIN, "blur": 1, "grey": 1}:
        assert app_settings.check_background(key) == key


def _picture(fmt: str, size=(80, 60)) -> bytes:
    b = io.BytesIO()
    Image.new("RGB", size, "red").save(b, fmt)
    return b.getvalue()


def test_your_own_memes_and_backgrounds_are_checked(owner_client):
    def add(kind, name, data):
        return owner_client.post("/api/library", data={"kind": kind, "rights_confirmed": "true", "tags": "chai"}, files={"file": (name, data)})

    assert add("meme", "tea.png", _picture("PNG")).status_code == 200
    assert add("meme", "tea.gif", _picture("GIF")).status_code == 200
    assert add("background", "room.jpg", _picture("JPEG")).status_code == 200
    assert add("meme", "fake.png", b"MZ" + b"\0" * 500).status_code == 400
    assert add("meme", "cut.jpg", _picture("JPEG", (900, 900))[:900]).status_code == 400
    assert add("background", "page.svg", b"<svg/>").status_code == 400


# ------------------------------------------------------------------ whole renders on a plain picture (no person)
@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    path = tmp_path_factory.mktemp("v082") / "talk.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=24:d=9", "-f", "lavfi", "-i", "sine=300:d=9",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", str(path)], check=True, timeout=60)
    words = [{"text": w.text, "start": w.start, "end": w.end} for w in said("so I got crazy money and she asked why did we win", 0.55)]
    return path, words


def _render(talk, tmp_path, aspect="9:16", has_video=True, **fields):
    path, words = talk
    plan = render.plan_edits(0.0, 7.5, [], words, remove_silences=False, aspect=aspect, caption_style="signature", framing="auto",
                             caption_accent="#FFE500", punch_in=False)
    plan.render_quality = "balanced"
    for k, v in fields.items():
        assert hasattr(plan, k), k
        setattr(plan, k, v)
    out = tmp_path / "out.mp4"
    done = render.render(path, plan, words, out, tmp_path / "w", has_video=has_video, has_audio=True)
    q = render.quality_check(out, expected_duration=plan.output_duration, aspect=aspect, loudness_target=plan.loudness_lufs, expected_fps=plan.fps)
    assert q.get("passed", q.get("ok")), q
    return done, plan


def test_everything_at_once_still_makes_a_good_short(talk, tmp_path):
    own = tmp_path / "own.gif"
    own.write_bytes(_picture("GIF"))
    done, _ = _render(talk, tmp_path, memes="more", decoration="film", frame="neon", scenes="mix", reactions=True, eye_focus=True, word_zoom=True,
                      own_memes=[{"path": str(own), "title": "x", "tags": ["asked"]}, {"path": str(tmp_path / "gone.png"), "title": "gone", "tags": ["win"]}])
    assert done["memes"] and done["decoration"] == "film" and done["frame"] == "neon"


def test_no_person_keeps_the_own_background_and_says_so(talk, tmp_path):
    done, plan = _render(talk, tmp_path, aspect="1:1", background_swap="studio", decoration="vhs")
    assert not done["background"] and any("background" in n for n in plan.notes)


def test_audio_only_becomes_a_full_animation(talk, tmp_path):
    done, _ = _render(talk, tmp_path, has_video=False, scenes="full")
    assert done["scenes"] and done["scenes"][0]["at"] == 0


def test_decoration_names_match_the_settings():
    fields = ClipSettings.model_fields
    allowed = lambda f: set(fields[f].annotation.__args__) - {"auto", "off"}
    assert allowed("decoration") == set(decoration.AIR) and allowed("frame") == set(decoration.FRAMES)
    assert allowed("reaction_look") == set(moments.LOOKS) and allowed("scene_palette") == set(scenes.PALETTES)
