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


def test_a_joke_card_never_covers_the_face_or_the_captions():
    from clipforge.media import memes

    head = (0.5, 0.30, 0.52)
    assert memes.card_place(None, 0.18, 0.7) == 0.10                       # nobody in the picture
    assert memes.card_place((0.5, 0.35, 0.6), 0.18, 0.7) == 0.10           # room over the head
    top = memes.card_place((0.5, 0.12, 0.42), 0.18, 0.7)                   # none there: between chin and captions
    assert top >= 0.42 and top + 0.18 <= 0.7
    assert memes.card_place(head, 0.18, 0.62, under=0.25) is None          # a headline, a face and captions fill it


def test_the_chin_is_where_the_eyes_say():
    from clipforge.media import memes
    from clipforge.media.moments import Eyes

    _x, top, bottom = memes._face([Eyes(0.0, 0.5, 0.3, 0.2)], [], 0, 1, 1080 / 1920)
    assert 0.05 < top < 0.12 and 0.48 < bottom < 0.56


def test_a_card_without_room_becomes_a_sticker(tmp_path):
    from types import SimpleNamespace

    from clipforge.media import memes
    from clipforge.media.moments import Eyes

    m = memes.Meme(at=2.0, kind="alert", word="money", topic="money", seconds=1.6)
    m.card, m.picture, m.top = ("phone", "Your bank", "We would like to be friends again"), str(memes.MEME_DIR / "emoji_u1f60e.png"), 0.25
    m.eyes = [Eyes(2.0, 0.5, 0.35, 0.3)]
    out = memes._draw_one(m, SimpleNamespace(out_w=540, out_h=960), tmp_path / "m.mkv", 30, 0.62, [])
    assert m.kind == "sticker" and m.card is None and Path(out.path).exists()


def test_a_headline_never_lies_on_the_face():
    from clipforge.media.render import title_band

    assert title_band([], 0.7) is None and title_band([(0, 9, 0.30, 0.50)], 0.7) is None      # room at the top, as before
    assert title_band([(0, 9, 0.25, 0.44)], 0.7)[0] > 0.44                                    # the forehead counts too
    top, bottom = title_band([(0, 9, 0.18, 0.42)], 0.7)                                       # a close-up: on the chest
    assert top >= 0.44 and bottom <= 0.69 and bottom - top >= 0.10
    assert title_band([(0, 9, 0.07, 0.53)], 0.66) is None and title_band([(0, 9, 0.07, 0.53)], 0.66, least=0.07)[0] > 0.5  # a card needs more room
    assert title_band([(0, 9, 0.20, 0.62)], 0.7)[1] < 0.18                                    # no room under the chin: over the head
    assert title_band([(0, 9, 0.10, 0.62)], 0.7) is None                                      # nowhere at all


def test_leaves_behind_a_speaker_are_no_second_face(monkeypatch):
    from clipforge.visual import split

    def seen(sure):
        return [{"t": t, "faces": [{"cx": 0.5, "cy": 0.3, "area": 0.05, "sure": True}, {"cx": 0.17, "cy": 0.81, "area": 0.02, "sure": sure}]}
                for t in range(10)]
    for sure in (True, False):
        monkeypatch.setattr(split, "sample_faces", lambda *a, sure=sure, **k: seen(sure))
        assert split.picture_in_picture(seen(sure), [(0, 10)])                                 # from afar both look the same
        assert split.corner_is_a_face(Path("x.mp4"), [(0, 10)]) is sure


def test_an_icon_stays_off_the_chin_of_a_picture_over_a_game():
    from types import SimpleNamespace

    from clipforge.media import render

    seg = SimpleNamespace(start_s=0.0, end_s=5.0, width=1080, height=960, fit=False, subject_top=0.2, subject_bottom=0.8, tiles=None, keyframes=[])
    path = SimpleNamespace(source_width=1920, source_height=1080, segments=[seg])
    plan = render.EditPlan(clip_start=0, clip_end=5, keep=[(0, 5)], panel={"y": 0.0, "h": 0.5})
    near = render.panel_spans(plan, path)
    assert near == [(0.0, 5.0, 0.1, 0.4)]
    assert render.mark_place(near, 1, 2, 0.47, 0.12, title=False) == (0.13, 0.2)
    plan.panel = {"y": 0.3, "h": 0.5}
    assert render.panel_spans(plan, path) == []


def test_a_plant_gets_no_half_of_the_screen(monkeypatch):
    from clipforge.visual import groups, split

    def seen(sure, area=0.02):
        return [{"t": t, "faces": [{"cx": 0.7, "cy": 0.3, "area": 0.05, "sure": True}, {"cx": 0.2, "cy": 0.4, "area": area, "sure": t < sure}]}
                for t in range(10)]
    assert len(groups.people(seen(3), (1920, 1080))) == 1 and len(groups.people(seen(8), (1920, 1080))) == 2
    far = [{"t": t, "faces": [{"cx": 0.15 + 0.2 * n, "cy": 0.3, "area": 0.004, "sure": n > 0 or t < 2} for n in range(4)]} for t in range(10)]
    assert len(groups.people(far, (1920, 1080))) == 4                       # a far face at a long table is hard to be sure of
    layout, _why = split.detect(seen(9), [(0, 10)], 1920, 1080)
    assert layout is not None
    for sure, ok in ((3, False), (8, True)):
        monkeypatch.setattr(split, "sample_faces", lambda *a, sure=sure, **k: seen(sure))
        assert split.both_are_faces(Path("x.mp4"), [(0, 10)], layout, 1920) is ok


def test_a_big_word_never_stands_on_the_mouth():
    import numpy as np

    from clipforge.media import behind_text as b

    person = np.zeros((b.MASK_H, b.MASK_W))
    person[:round(0.35 * b.MASK_H), 20:270] = 1.0                 # hair and face fill the top; the neck is narrow
    person[round(0.35 * b.MASK_H):, 110:180] = 1.0
    tight = b.spot(person, "CUSTOMERS", 3.6, 1080, 1920, face_top=0.0)      # 0.0: the face reaches the top, it is not "unknown"
    assert tight["cut"] < 0.2 and b._with_room([(1.0, "CUSTOMERS")], [tight]) == ([], [])
    roomy = np.zeros_like(person)
    roomy[round(0.3 * b.MASK_H):, 90:200] = 1.0
    good = b.spot(roomy, "CUSTOMERS", 3.6, 1080, 1920, face_top=0.33)
    assert b._with_room([(1.0, "CUSTOMERS")], [good])[0] == [(1.0, "CUSTOMERS")]


def test_gradient_slices_stay_on_their_line():
    """libass stacked the ten slices of a line up the screen, over the face."""
    import dataclasses

    from clipforge.vendor.autoclip import captions as vc

    for name in ("one_word", "bold_pop", "signature"):
        subs = vc.build_ass([vc.Word(text="gold", start=0, end=0.5)], dataclasses.replace(vc.PRESETS[name], effect="ice"), width=1080, height=1920)
        slices = [e for e in subs.events if "Fill" in e.style]
        assert slices and all("\\pos(" in e.text or "\\move(" in e.text for e in slices), name


def test_the_opening_text_goes_under_a_low_face(tmp_path):
    """The captions had moved up over the head, and the opening text between them lay on the eyes."""
    import re

    import pysubs2

    from clipforge.media.render import add_overlay_text
    from clipforge.vendor.autoclip import captions as vc

    def middle(margin: float, face: tuple[float, float]) -> float:
        subs = vc.build_ass([vc.Word(text="hello", start=0, end=2)], vc.PRESETS["signature"], width=1080, height=1920, placement=lambda *a: margin)
        subs.save(str(tmp_path / "x.ass"))
        add_overlay_text(tmp_path / "x.ass", "Change one habit this week", 0.0, 2.0, width=1080, height=1920, accent="#FFE500", avoid=[face])
        event = pysubs2.load(str(tmp_path / "x.ass")).events[-1]
        return int(re.search(r"\\pos\(\d+,(\d+)\)", event.text)[1]) / 1920
    assert middle(0.78, (0.24, 0.6)) > 0.62          # captions over the head
    assert 0.5 < middle(0.28, (0.05, 0.45)) < 0.6    # captions in their usual place: between the chin and them, smaller
    assert 0.42 < middle(0.28, (0.05, 0.3)) < 0.5    # with room, as before
