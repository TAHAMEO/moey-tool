"""0.8.5: what ends a call, templates as whole editing styles, templates and sounds of your own."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from clipforge import director, look_maker, templates
from clipforge.brain import smalltalk
from clipforge.media import icons, render, sfx


@pytest.mark.parametrize("said", ["band karo", "call band karo", "अच्छा ठीक है, कॉल बंद करो", "bye bye", "Thank you, hang up.", "Thank you hangouts.",
                                  "خدا حافظ", "खुदा हाफ़िज़", "खुदा हाफिन", "Okay, bye bye!", "chalo phir baat karte hain"])
def test_a_call_ends_when_told(said):
    assert smalltalk.ends_call(said)


@pytest.mark.parametrize("said", ["post band karo", "create a hangout video", "khuda ka shukar hai", "kya haal hai", "stop posting to YouTube tomorrow"])
def test_a_call_goes_on(said):
    assert not smalltalk.ends_call(said)


@pytest.mark.parametrize("said", ["अभी क्या वब्त हुए है?", "अभी क्या वक्त हून्न है?", "kitna time hai", "abhi kya waqt hua hai"])
def test_the_clock_is_understood_when_misheard(said):
    assert smalltalk._CLOCK_DESI.fullmatch(smalltalk.keys(said))


def test_every_template_says_what_it_does_and_auto_knows_only_real_ones():
    assert len(templates.PRESETS) >= 64
    assert sum(t.category == "viral" for t in templates.PRESETS.values()) >= 16
    for t in templates.PRESETS.values():
        assert len(templates.parts(t)) >= 5, t.name
    assert {k for keys in director.TEMPLATES.values() for k in keys} <= set(templates.PRESETS)


def test_auto_does_not_wear_the_same_look_twice_in_a_row():
    recent: list[str] = []
    for _ in range(12):
        key = director.choose(director.Scene("talk", ""), recent=recent, table=director.TEMPLATES).key
        assert key not in recent[:2]
        recent.insert(0, key)
    assert len(set(recent)) >= 6


@pytest.mark.parametrize(("text", "want"), [
    ("Big yellow words, red key words, comic font", {"text_color": "#FFE500", "keyword_color": "#FF3B30", "font": "bangers", "size": "large"}),
    ("काले शब्द, सफ़ेद पेज", {"text_color": "#111111"}),
    ("پیلے الفاظ", {"text_color": "#FFE500"}),
    ("pink box, white words", {"box_color": "#FF4D9D", "text_color": "#FFFFFF", "caption_style": "boxed"}),
])
def test_a_template_from_words(text, want):
    draft, found = look_maker.from_words(text)
    assert found and {k: draft["style"].get(k) for k in want} == want
    templates.Template(**draft)


def test_a_template_from_a_file():
    good = {"name": "Mine", "layout": "card", "background": "#112233,#445566", "style": {"caption_style": "word_pop"}, "settings": {"zz": 1}}
    draft, found = look_maker.from_file("Here it is:\n```json\n" + json.dumps(good) + "\n```")
    assert draft["layout"] == "card" and "zz" in found[0]
    for bad, says in (("hello", "CapCut"), ('{"tracks": [], "materials": {}}', "CapCut"), ("[1]", "not a CLIPFORGE"), ('{"style": {"caption_style": "nope"}}', "doesn't fit")):
        with pytest.raises(ValueError, match=says):
            look_maker.from_file(bad)


def test_marks_stay_off_the_face():
    near = [(0.0, 9.0, 0.25, 0.62)]                                   # a face from 25 % to 62 % of the height
    assert render.mark_place(near, 1, 2, 0.64, 0.1, title=False)       # right under the chin: goes to the side
    assert render.mark_place(near, 10, 11, 0.64, 0.1, title=False) is None
    assert render.mark_place(near, 1, 2, 0.9, 0.1, title=False) is None


def test_dark_words_on_a_light_page_have_no_dark_edge():
    assert render.dark_on_light("#111111", "#FFFFFF")
    assert not render.dark_on_light("#FFFFFF", "#FFFFFF")
    assert not render.dark_on_light("#111111", "#101010")
    assert not render.dark_on_light("#111111", "blur")


def test_an_icon_beside_a_face_is_placed_there():
    icon = icons.Icon(at=1.0, concept="money", path="x.png") if hasattr(icons, "Icon") else None
    parts, _ = icons.overlay_parts([icon], [3], "[v]", out_w=1080, out_h=1920, tops=[1200.0], places=[(0.13, 0.2)])
    assert "round" not in parts[-1] and "(W-w)/2" not in parts[-1]
    parts, _ = icons.overlay_parts([icon], [3], "[v]", out_w=1080, out_h=1920, tops=[1200.0])
    assert "(W-w)/2" in parts[-1]


def test_own_sounds_replace_an_effect_or_wait_for_their_word():
    words = [SimpleNamespace(text=t, start=a, end=a + 0.2) for t, a in (("I", 0.0), ("paid", 0.3), ("five", 0.6), ("thousand", 0.9))]
    items = [("a.wav", "Paisa ding", ["five thousand", sfx.WHEN_SAID]), ("b.wav", "Mine", ["whoosh"])]
    assert sfx.library_sounds(items) == {"whoosh": "b.wav"}
    said = sfx.said_sounds(items, words)
    assert [kind for _, kind in said] == ["own:a.wav"] and 0.5 < said[0][0] < 1.4


def test_a_sticker_never_lands_on_the_headline():
    from clipforge.media.memes import _corner

    for seed in range(6):
        for head in (None, (0.5, 0.35, 0.6), (0.5, 0.26, 0.5)):
            _x, y = _corner(head, 0.27, 0.15, 0.62, seed, top=0.25)
            assert y - 0.075 >= 0.25
