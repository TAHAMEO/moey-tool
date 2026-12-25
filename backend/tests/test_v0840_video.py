"""0.8.4: the picture follows who talks, another voice on a clip, Hinglish captions, the new caption looks."""

from __future__ import annotations

from itertools import pairwise

import numpy as np
import pytest

from clipforge.brain import desi, intents
from clipforge.media import caption_styles, highlights, render
from clipforge.speech import hinglish, narration, tts
from clipforge.styles import PRESETS as STYLES
from clipforge.styles import look_of
from clipforge.templates import PRESETS as TEMPLATES
from clipforge.vendor.autoclip import captions as vc
from clipforge.visual import speakers, watch
from clipforge.visual.contracts import SplitBox, SplitLayout


# ------------------------------------------------------------------ who talks
def _mouth(talks, seconds=30.0):
    rng = np.random.default_rng(4)
    out = []
    for k in range(int(seconds * speakers.FPS)):
        t = k / speakers.FPS
        busy = any(a <= t < b for a, b in talks)
        out.append((t, 0.02 + (abs(rng.normal(0, 0.05)) if busy else abs(rng.normal(0, 0.002)))))
    return out


def test_the_mouth_that_moves_has_the_floor():
    turns = speakers.turns([_mouth([(0, 12), (20, 30)]), _mouth([(12, 20)])], [(0.0, 30.0)])
    assert [who for _a, _b, who in turns if who is not None] == [0, 1, 0]
    change = next(a for a, _b, who in turns if who == 1)
    assert abs(change - 12) < 1.6


def test_both_quiet_or_both_talking_shows_both():
    assert all(who is None for *_, who in speakers.turns([_mouth([]), _mouth([])], [(0.0, 30.0)]))


def test_views_cover_the_clip_without_holes_and_change_often_enough():
    views = speakers.views([(5.0, 25.0, 0), (25.0, 31.0, 1), (31.0, 34.0, None)])
    assert views[0].start == 5.0 and views[-1].end == 34.0
    assert all(abs(a.end - b.start) < 1e-6 for a, b in pairwise(views))
    assert all(v.end - v.start >= 1.4 for v in views) and max(v.end - v.start for v in views) < 7
    assert {"full", "half"} <= {v.kind for v in views}
    assert any(v.person == 1 and v.end <= 25 for v in views)          # the listener's reaction during a long turn
    assert views[-1].kind == "half"                                    # nobody clearly talks: both


def test_a_persons_frame_stays_on_their_side():
    half = SplitBox(x=0, y=100, w=900, h=800)
    for tight in (1.0, 1.35):
        box = speakers.person_box(half, (0.0, 0.5), (1920, 1080), tight=tight)
        assert box.x >= 0 and box.x + box.w <= 960 and box.y + box.h <= 1080
        assert abs(box.w / box.h - 9 / 16) < 0.01


def test_captions_follow_the_layout_and_never_run_over_a_change():
    plan = render.plan_edits(0.0, 12.0, [], [], remove_silences=False, aspect="9:16")
    box = SplitBox(x=0, y=0, w=900, h=800)
    layout = SplitLayout(top=box, bottom=box, coverage=1, full=[box, box], close=[box, box],
                         views=speakers.views([(0.0, 12.0, 0)]))
    plan.layout = layout.model_dump()
    path = render.CropPath(source_width=1920, source_height=1080, segments=[
        render.CropSegment(v.start, v.end, 1920, 1080) for v in layout.views])
    place = render.split_caption_placement(plan, path, 0.26)
    assert place(1, 2, 0.05) == 0.26 and 0.47 in {place(t, t + 0.2, 0.05) for t in range(1, 11)}
    words = [vc.Word(text="word", start=k * 0.4, end=k * 0.4 + 0.35) for k in range(28)]
    subs = vc.build_ass(words, vc.PRESETS["signature"], width=1080, height=1920, placement=place)
    first_cut = place.breaks[0] * 1000
    assert not any(e.start < first_cut - 130 and e.end > first_cut + 300 for e in subs.events)


# ------------------------------------------------------------------ Hinglish
@pytest.mark.parametrize(("hindi", "typed"), [
    ("नहीं, यह काम मुश्किल है।", "nahi, yeh kaam mushkil hai."),
    ("वीडियो को लाइक और शेयर करो", "video ko like aur share karo"),
    ("मैं आपको बताता हूँ कि पैसा कैसे कमाया जाता है", "main aapko batata hoon ki paisa kaise kamaya jata hai"),
    ("पढ़ाई और लड़ाई", "padhai aur ladai"),
    ("AI से २० मिनट", "AI se 20 minute"),
])
def test_hinglish(hindi, typed):
    assert hinglish.text(hindi) == typed


def test_only_hindi_words_change():
    english = [{"text": "Hello", "start": 0, "end": 1}]
    assert hinglish.words(english) is english
    mixed = hinglish.words([{"text": "नहीं,", "start": 0.0, "end": 0.4}, {"text": "wait", "start": 0.5, "end": 0.9}])
    assert [w["text"] for w in mixed] == ["Nahi,", "wait"] and mixed[0]["end"] == 0.4


# ------------------------------------------------------------------ another voice
@pytest.fixture
def voice(monkeypatch):
    """A voice that says 14 letters a second (a tone), so no model is needed."""
    def speak(text, _voice, *, speed=1.0, pause_s=0.2):
        return (np.sin(np.arange(int(len(text) / 14 / speed * 24000)) * 0.05) * 0.5).astype(np.float32), 24000
    monkeypatch.setattr(tts, "speak", speak)


def _say(text, start=0.2, step=0.33):
    return [{"text": w, "start": round(start + k * step, 2), "end": round(start + k * step + 0.28, 2)} for k, w in enumerate(text.split())]


def test_voice_over_fits_the_clip_and_has_captions(voice):
    made = narration.make(narration.ClipSpeech(mode="over", text="This is the first line. And here is a second one."), [], 12.0)
    assert abs(len(made.audio) / narration.RATE - 12) < 0.01
    assert " ".join(w["text"] for w in made.words) == "This is the first line. And here is a second one."
    assert all(a["end"] <= b["start"] + 0.01 for a, b in zip(made.words, made.words[1:], strict=False))
    assert made.words[-1]["end"] <= 12


def test_a_text_that_is_too_long_says_so_and_ends_on_a_sentence(voice):
    text = " ".join(f"This is sentence number {n} of a very long text." for n in range(12))
    made = narration.make(narration.ClipSpeech(mode="over", text=text), [], 10.0)
    assert any("didn't fit" in n for n in made.notes) and made.words[-1]["end"] <= 10 and made.words[-1]["text"].endswith(".")


def test_a_dub_speaks_when_the_speaker_spoke(voice, monkeypatch):
    said = [*_say("Hello everybody and welcome."), *_say("This is the thing.", start=5.0)]

    def translate(lines, language, **_):
        for line, words in zip(lines, ("सबको नमस्ते और स्वागत है।", "यही वह बात है।"), strict=True):
            line.translated = words
        return "test-model"
    monkeypatch.setattr(narration, "translate", translate)
    made = narration.make(narration.ClipSpeech(mode="dub", language="hi"), said, 9.0)
    assert abs(made.words[0]["start"] - 0.2) < 0.05 and any(abs(w["start"] - 5.0) < 0.05 for w in made.words)
    assert "Hindi" in made.notes[0]


def test_nothing_said_cannot_be_dubbed(voice):
    with pytest.raises(tts.SpeechUnavailable, match="voice-over"):
        narration.make(narration.ClipSpeech(mode="dub", language="ur"), [], 9.0)


def test_dubbing_without_a_model_says_what_to_do(monkeypatch):
    from clipforge.providers.base import NoProviderAvailable
    from clipforge.providers.hub import hub

    def nobody(*_a, **_k):
        raise NoProviderAvailable("none")
    monkeypatch.setattr(hub, "complete_json", nobody)
    with pytest.raises(narration.CantTranslate, match="AI model"):
        narration.translate([narration.Line(0, 2, "Hello")], "hi")


@pytest.mark.parametrize("original", ["mute", "under", "duck"])
def test_the_new_voice_is_what_is_heard(tmp_path, original):
    """The clip's own tone (300 Hz) goes away or down; the new voice (1000 Hz) is on top."""
    import subprocess

    from clipforge.media import ffmpeg_tools

    source = tmp_path / "s.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4", "-f", "lavfi", "-i",
                    "sine=f=300:r=48000:d=4", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(source)], check=True)
    tone = narration.Narration((np.sin(np.arange(4 * narration.RATE) * 2 * np.pi * 1000 / narration.RATE) * 0.5).astype(np.float32))
    plan = render.plan_edits(0.0, 4.0, [], [], remove_silences=False, aspect="9:16", burn_captions=True)
    plan.voice_cleanup = False
    plan.voice_track, plan.voice_original = str(narration.save(tone, tmp_path / "v.wav")), original
    plan.spoken_words = _say("a new voice speaks")
    out = tmp_path / "o.mp4"
    decisions = render.render(source, plan, _say("old words here"), out, tmp_path / "w", has_video=True, has_audio=True)
    assert decisions["voice"] and [w["text"] for w in decisions["words"]] == ["a", "new", "voice", "speaks"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "1", "-t", "2", "-i", str(out), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    level = np.abs(np.fft.rfft(np.frombuffer(raw, "<f4")[:16000]))
    new, old = level[1950:2050].max(), level[550:650].max()
    assert new > 6 * old and abs(ffmpeg_tools.probe(out).duration_s - 4) < 0.1
    if original == "mute":
        assert new > 200 * old


# ------------------------------------------------------------------ watching
def test_a_sad_clip_gets_no_jokes_and_a_busy_one_no_drawings():
    decisions = {"scenes": "mix", "animations": True, "explainer_cards": True}
    notes = watch.steer(decisions, watch.Seen(what="A funeral.", mood="sad", main="speaker"))
    assert decisions["no_jokes"] and decisions["scenes_calm"] and not decisions["animations"] and "A funeral." in notes[0]
    decisions = {"scenes": "mix", "animations": True}
    watch.steer(decisions, watch.Seen(what="A market.", mood="warm", main="scenery"))
    assert decisions["scenes"] == "off" and "no_jokes" not in decisions


# ------------------------------------------------------------------ caption looks
NEW = ("stack", "sticker", "wave", "decode", "focus", "bubble", "glass")


@pytest.mark.parametrize("name", NEW)
def test_new_caption_motions_draw_every_word(name):
    words = [vc.Word(text=t, start=k * 0.4, end=k * 0.4 + 0.35) for k, t in enumerate(["this", "one", "really", "matters", "today"])]
    subs = vc.build_ass(words, vc.PRESETS[name], width=1080, height=1920)
    import re

    shown = " ".join(re.sub(r"\{[^}]*\}", " ", e.text) for e in subs.events).lower()
    assert all(w.text in re.sub(r"\s+", "", shown) for w in words)
    assert min(e.start for e in subs.events) == 0 and max(e.end for e in subs.events) >= 1950
    assert name in caption_styles.CAPTION_STYLES


@pytest.mark.parametrize("effect", sorted(vc.GRADIENTS))
def test_gradient_letters_keep_coloured_words(effect):
    import dataclasses

    style = dataclasses.replace(vc.PRESETS["signature"], effect=effect)
    subs = vc.build_ass([vc.Word(text="gold", start=0, end=0.5), vc.Word(text="words", start=0.5, end=1)], style, width=1080, height=1920)
    fills = {n for n in subs.styles if "Fill" in n}
    assert len(fills) == 10 and any(e.style in fills and "\\clip(" in e.text for e in subs.events)


def test_glass_is_one_pane_behind_the_whole_line():
    subs = vc.build_ass([vc.Word(text="clear", start=0, end=0.5), vc.Word(text="glass", start=0.5, end=1)], vc.PRESETS["glass"], width=1080, height=1920)
    panes = [e for e in subs.events if e.style == "Panel"]
    assert len(panes) == 4 and all(e.start == 0 and e.end == 1000 and e.layer == 0 for e in panes)
    assert all(e.layer >= 1 for e in subs.events if e.style != "Panel")


def test_dark_words_stand_on_light_glass():
    import dataclasses

    def panes(colour):
        style = dataclasses.replace(vc.PRESETS["smooth"], effect="glass", primary=colour)
        subs = vc.build_ass([vc.Word(text="clear", start=0, end=0.5)], style, width=1080, height=1920)
        return [e.text for e in subs.events if e.style == "Panel"]
    assert any("&HFAF6F2&" in t for t in panes("#0B0B0F")) and not any("&HFAF6F2&" in t for t in panes("#FFFFFF"))


def test_boxed_captions_have_their_band():
    subs = vc.build_ass([vc.Word(text="readable", start=0, end=0.5)], vc.PRESETS["boxed"], width=1080, height=1920)
    style = subs.styles["AutoClip"]
    assert style.borderstyle == 3 and style.outline >= 8


def test_every_look_has_its_picture():
    from pathlib import Path

    folder = Path(__file__).resolve().parents[2] / "frontend" / "public" / "caption-previews"
    names = [*(f"motion-{k}" for k in vc.PRESETS), *(f"effect-{k}" for k in vc.FONT_EFFECTS),
             *(f"style-{k}" for k in STYLES)]
    missing = [n for n in names if not ((folder / f"{n}.webp").exists() and (folder / f"{n}.mp4").exists())]
    assert not missing, "run scripts/make_caption_previews.py"
    edits = folder.parent / "template-previews"
    missing = [k for k in TEMPLATES if not ((edits / f"{k}.webp").exists() and (edits / f"{k}.mp4").exists())]
    assert not missing, "run scripts/make_template_previews.py"
    for t in TEMPLATES.values():
        render.apply_caption_look(vc.get_style(t.style.caption_style or "signature"), look_of(t.style))


# ------------------------------------------------------------------ a scene asked for in words
@pytest.mark.parametrize(("said", "focus"), [
    ("make 2 shorts of the car scene from this video", "car"), ("find the part where a dog jumps and make a short", "dog jumps"),
    ("make a short showing the sunset", "sunset"), ("car wala scene nikalo", "car"), ("गाड़ी वाला सीन निकालो", "gadi"),
    ("sirf goal wale hisse ki 2 clips banao", "goal"), ("make 3 shorts from the best parts", None), ("sabse acha wala part nikalo", None),
    ("make 2 clips of the funny moments", None), ("make 1 short from this video", None)])
def test_a_scene_is_asked_for_in_words(said, focus):
    assert intents.scene_named(desi.to_english(said)[0]) == focus


def _silent_source():
    looks = [{"t": n / 2, "faces": [], "motion": 30.0 if 60 <= n / 2 < 90 else 2.0, "sharpness": 300.0, "brightness": 120.0} for n in range(360)]
    return highlights.SourceSignals(duration=180.0, visual=looks, scenes=[{"start": float(s)} for s in range(0, 180, 30)], levels_db=[-30.0] * 360)


def test_the_scene_asked_for_comes_before_the_liveliest():
    req = highlights.SelectionRequest(count=2, min_s=15, max_s=30, focus="car")
    plain, _ = highlights.from_pictures(_silent_source(), highlights.SelectionRequest(count=1, min_s=15, max_s=30))
    assert plain[0].start == 60.0
    asked = []

    def look_for(spans):
        asked.extend(spans)
        return {k: (9, "a red car drives by") if 118 <= a <= 122 else (1, "a wall") for k, (a, _b) in enumerate(spans)}
    chosen, stats = highlights.from_pictures(_silent_source(), req, look_for)
    assert stats["wanted"] == "found" and [c.start for c in chosen] == [120.0] and chosen[0].llm["title"] == "A red car drives by"
    assert len(asked) <= 16 and max(b for _a, b in asked) > 150        # looked all over the video
    for answer, told in ((None, "blind"), ({0: (2, "a wall")}, "missing")):
        chosen, stats = highlights.from_pictures(_silent_source(), req, lambda _s, answer=answer: answer)
        assert stats["wanted"] == told and chosen[0].start == 60.0


def test_strips_go_to_a_model_that_can_see(tmp_path, monkeypatch):
    import subprocess
    from types import SimpleNamespace

    from clipforge.providers.hub import hub

    video = tmp_path / "v.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=10:d=12", str(video)], check=True)
    sent = []

    def answer(task, messages, schema):
        sent.append((task, messages[-1]))
        return schema(parts=[{"number": 1, "fits": 2}, {"number": 2, "fits": 8, "what": "colours"}, {"number": 9, "fits": 9}]), None
    monkeypatch.setattr(hub, "candidates", lambda *_a, **_k: ([SimpleNamespace()], []))
    monkeypatch.setattr(hub, "complete_json", answer)
    assert watch.find(video, [(0, 6), (6, 12)], "car") == {0: (2, ""), 1: (8, "colours")}
    assert sent[0][0].needs_vision and len(sent[0][1].images) == 2 and "car" in sent[0][1].content
    monkeypatch.setattr(hub, "candidates", lambda *_a, **_k: ([], []))
    assert watch.find(video, [(0, 6)], "car") is None


def test_would_love_to_is_not_about_love():
    from clipforge.media import icons

    def drawn(text):
        words = [vc.Word(text=w, start=1 + k * 0.4, end=1.3 + k * 0.4) for k, w in enumerate(text.split())]
        return [i.concept for i in icons.plan_icons(words, 30.0)]
    assert "love" not in drawn("I would love to, now pass the microphone") and "love" in drawn("She told him that love wins")
