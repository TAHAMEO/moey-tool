"""0.8.7: word sounds, the shine and roll captions, camera flashes, four templates and the pictures of all templates."""
from __future__ import annotations

import json
import re
from itertools import pairwise
from pathlib import Path

import pytest

from clipforge import look_maker, templates
from clipforge.media import render, sfx
from clipforge.vendor.autoclip import captions as vc

ROOT = Path(__file__).resolve().parents[2]


def words(text: str, step: float = 0.5) -> list:
    return [vc.Word(text=t, start=k * step, end=k * step + step * 0.9) for k, t in enumerate(text.split())]


def test_a_sound_where_its_word_is_said_first_and_only_there():
    found = sfx.topic_sounds(words("we made money and more money and then my phone rang with a photo of the storm in it"))
    assert found[0] == (1.0, "cash") and len(found) <= sfx.TOPIC_MAX
    assert len({name for _, name in found}) == len(found)
    assert all(b - a >= sfx.TOPIC_SPACING_S for (a, _), (b, _) in pairwise(found))
    assert sfx.topic_sounds(words("we made money"), taken=[1.4]) == []
    assert sfx.topic_sounds(words("nothing to hear in this line")) == []


def test_hindi_words_have_their_sound_too():
    assert [name for _, name in sfx.topic_sounds(words("बहुत पैसा आया"))] == ["cash"]


@pytest.mark.parametrize("name", sfx.TOPIC_SOUNDS)
def test_word_sounds_are_there_short_and_explained(name):
    import wave

    with wave.open(str(sfx.SFX_DIR / sfx.BUNDLED[name])) as f:
        assert f.getframerate() == 48000 and f.getnframes() / 48000 <= 2.7
    assert sfx.USED_FOR[name]


def test_an_own_sound_named_phone_still_plays_when_phone_is_said():
    assert sfx.said_sounds([("/x/phone.wav", "Phone", ["phone"])], words("my phone")) == [(0.5, "own:/x/phone.wav")]
    assert "phone" not in sfx.library_sounds([("/x/phone.wav", "Phone", ["phone"])])


def test_only_the_sounds_a_clip_uses_are_opened():
    names = {Path(f).stem for f in sfx.bundled_paths([(1.0, "cash")])}
    assert "cash" in names and "thunder" not in names and "camera" not in names
    assert "camera" in {Path(f).stem for f in sfx.bundled_paths(transition_kind="paparazzi")}


@pytest.mark.parametrize("name", ["shine", "roll"])
def test_new_captions_draw_every_word(name):
    subs = vc.build_ass(words("this one really matters today"), vc.PRESETS[name], width=1080, height=1920)
    shown = re.sub(r"\s+", "", " ".join(re.sub(r"\{[^}]*\}", "", e.text) for e in subs.events).lower())
    assert all(w in shown for w in ("this", "one", "really", "matters", "today"))
    assert min(e.start for e in subs.events) == 0
    assert (ROOT / "frontend/public/caption-previews" / f"motion-{name}.webp").exists()


def test_rolling_words_stand_alone_and_never_overlap():
    events = [e for e in vc.build_ass(words("one two three four"), vc.PRESETS["roll"], width=1080, height=1920).events]
    assert len(events) == 4 and all(a.end <= b.start for a, b in pairwise(events))


def test_photographers_flash_at_the_start_and_on_strong_words():
    times = render.flash_moments([], [5.0, 6.0, 12.0], 15.0)
    assert times == [0.4, 5.0, 12.0]
    parts: list[str] = []
    render.transition_chain(parts, "[v]", times, "paparazzi")
    assert parts[0].count("between(") == 9
    parts.clear()
    render.transition_chain(parts, "[v]", [2.0], "flash")
    assert parts[0].count("between(") == 1


def test_every_template_has_its_scene_and_its_picture():
    scenes = json.loads((ROOT / "scripts/template_people.json").read_text())
    named = [t for group in scenes["templates"].values() for t in group]
    assert sorted(named) == sorted(templates.PRESETS) and set(scenes["templates"]) == set(scenes["scenes"])
    folder = ROOT / "frontend/public/template-previews"
    assert {f.stem for f in folder.glob("*.webp")} == {f.stem for f in folder.glob("*.mp4")} == set(templates.PRESETS)


@pytest.mark.parametrize(("said", "motion"), [("chamakte shabd", "shine"), ("ghoomte hue words", "roll")])
def test_the_look_maker_knows_the_new_motions(said, motion):
    assert next(m for rx, m in look_maker.MOTIONS if re.search(rx, said)) == motion
