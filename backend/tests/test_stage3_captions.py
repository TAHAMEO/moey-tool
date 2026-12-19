"""CLIPFORGE 2.0 Stage 3 — dynamic captions: word-by-word pop and highlighter presets, number
emphasis, and one list of caption styles shared by settings, chat, recipes and the API."""

from __future__ import annotations

import subprocess

import numpy as np
import pytest
from PIL import Image

from clipforge.media import caption_styles, render
from clipforge.vendor.autoclip import captions as vc
from clipforge.vendor.autoclip import ffmpeg as vff
from clipforge.vendor.autoclip.transcript import Word

SPOKEN = "we grew 300% in two years"
WORDS = [Word(text=t, start=i * 0.4, end=i * 0.4 + 0.35) for i, t in enumerate(SPOKEN.split())]


def test_one_list_of_caption_styles():
    assert set(caption_styles.CAPTION_STYLES) == set(vc.PRESETS)
    assert set(caption_styles.STYLE_NAMES) == set(vc.PRESETS)
    from clipforge.batches.recipe import Recipe
    from clipforge.services.app_settings import ClipSettings
    from clipforge.services.clip_edits import CAPTION_STYLES

    assert CAPTION_STYLES == caption_styles.CAPTION_STYLES
    assert ClipSettings(caption_style="word_pop").caption_style == "word_pop"
    assert Recipe(caption_style="highlight").caption_style == "highlight"


def test_word_pop_reveals_words_as_they_are_spoken():
    events = vc.build_ass(WORDS, vc.get_style("word_pop"), width=1080, height=1920).events
    assert len(events) == len(WORDS)
    second = events[1].text  # "GREW" is being spoken
    assert "\\fscx70" in second and "\\t(0,90" in second  # pops in
    # the rest of the line is hidden, so it never reflows (0.7.15: lines are one row, so "WE GREW 300%")
    assert second.count("\\alpha&HFF&") == 1  # the rest of the line ("300%") is hidden, so it never reflows
    short = [Word(text=t, start=i * 0.4, end=i * 0.4 + 0.35) for i, t in enumerate(["we", "did", "300%", "so"])]
    fourth = vc.build_ass(short, vc.get_style("word_pop"), width=1080, height=1920).events[3].text
    # "SO" is spoken: the number said before it stays in the accent colour
    assert "{\\c&H00E5FF&}300%{\\r}" in fourth


def test_highlighter_marks_power_words_and_numbers():
    events = vc.build_ass(WORDS, vc.get_style("highlight"), width=1080, height=1920, emphasis=lambda toks: [1]).events
    first = events[0].text
    assert "\\3c&H00E5FF&" in first.split("GREW")[0]  # the power word has the marker behind it
    assert "\\3c&H00E5FF&" in first.split("300%")[0].split("GREW")[1]  # numbers too
    assert "\\3c" not in first.split("IN")[0].split("300%")[1]  # ordinary words do not


@pytest.mark.parametrize("phrase, style", [("word by word captions", "word_pop"), ("highlighter captions", "highlight"),
                                           ("box captions", "boxed"), ("animated captions", "kinetic"),
                                           ("make highlights with bold captions", "bold_pop")])
def test_chat_names_caption_styles(phrase, style):
    from clipforge.brain import intents

    assert intents.parse(f"{phrase} from https://www.youtube.com/watch?v=abcdefghijk").caption_style == style


@pytest.mark.parametrize("key", ["word_pop", "highlight"])
def test_new_presets_render_with_libass(key, tmp_path):
    plan = render.EditPlan(clip_start=0, clip_end=3, keep=[(0, 3)], caption_style=key)
    style = render.caption_style_for(plan, " ".join(w.text for w in WORDS))
    emphasis = (lambda toks: [1]) if style.animation == "highlight" else None
    ass = vc.write_ass(tmp_path / "captions.ass", WORDS, style, width=1080, height=1920, emphasis=emphasis)
    cwd, sub, fonts = vff.relative_filter_workspace(ass, vc.FONT_DIR)
    out = cwd / "f.png"
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                           "color=c=0x404040:s=1080x1920:d=1", "-ss", "0.9", "-vf", f"ass=filename={sub}:fontsdir={fonts}",
                           "-frames:v", "1", out.name], cwd=cwd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr[-400:]
    img = np.asarray(Image.open(out).convert("RGB"), dtype=np.int16)
    yellow = (img[..., 0] > 200) & (img[..., 1] > 180) & (img[..., 2] < 80)
    white = (img > 220).all(axis=-1)
    assert yellow.sum() > 500 and white.sum() > 500  # accent and plain text both drawn


def test_caption_groups_are_balanced_and_never_end_on_a_small_word():
    """0.7.60: no lone last word ("I really like this / one."), no line ending on "the" / "of"."""
    from clipforge.vendor.autoclip.captions import Word, group_words

    def groups(text):
        ws = [Word(text=t, start=i * 0.3, end=i * 0.3 + 0.25) for i, t in enumerate(text.split())]
        return [" ".join(w.text for w in g.words) for g in group_words(ws, max_words=4, max_chars=24)]

    assert groups("I really like this one.") == ["I really like", "this one."]
    out = groups("so the best part of the whole video is the ending you will love it.")
    assert all(g.split()[-1].lower() not in ("the", "of", "a", "to") for g in out), out
    assert all(len(g.split()) >= 2 for g in out), out
