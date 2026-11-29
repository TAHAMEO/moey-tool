"""CLIPFORGE 2.0 Stage 1 — speech recognition upgrade.

Model selection chain (large-v3-turbo → medium → anything installed), decoding options, Urdu/Hindi
text handling, filler tagging, transcript clean-up and script-aware caption fonts. The real
Whisper models cannot be downloaded in the test environment (Hugging Face is not reachable), so
the engine is exercised with a stand-in model object that records what it was asked to do.
"""

from __future__ import annotations

import itertools
import shutil
import subprocess
from pathlib import Path

import pytest

from clipforge.config import get_settings
from clipforge.media import models, render, speech, transcription
from clipforge.media import textutils as tu


def _w(text: str, start: float, end: float, conf: float = 0.9) -> dict:
    return {"text": text, "start": start, "end": end, "conf": conf}


# ------------------------------------------------------------------ multilingual text
def test_tokens_keep_devanagari_and_urdu_words_whole():
    assert tu.tokens("हिंदी में बात करो।") == ["हिंदी", "में", "बात", "करो"]
    assert tu.tokens("اردو میں بات کرو۔") == ["اردو", "میں", "بات", "کرو"]
    # English behaves exactly as before.
    assert tu.tokens("Don't stop, it's 2 AM") == ["don't", "stop", "it's", "2", "am"]


def test_sentences_end_on_urdu_and_hindi_punctuation():
    text = "یہ بہت اچھا ہے۔ کیا آپ نے دیکھا؟ हाँ मैंने देखा।"
    words = [_w(t, i * 0.4, i * 0.4 + 0.3) for i, t in enumerate(text.split())]
    assert [s.text for s in tu.sentences(words)] == ["یہ بہت اچھا ہے۔", "کیا آپ نے دیکھا؟", "हाँ मैंने देखा।"]


def test_unpunctuated_runs_are_split_at_the_longest_pause():
    words = [_w("word", i * 0.5, i * 0.5 + 0.3) for i in range(100)]
    words[40]["end"] = words[40]["start"] + 0.05  # the longest gap follows word 40
    spans = [(s.first, s.last) for s in tu.sentences(words)]
    assert spans[0] == (0, 40)
    assert all(words[b]["end"] - words[a]["start"] <= tu.MAX_SENTENCE_S for a, b in spans)
    # Ordinary punctuated sentences are untouched.
    short = [_w("Hello", 0, 0.3), _w("there.", 0.4, 0.7), _w("Bye.", 1.0, 1.3)]
    assert [s.text for s in tu.sentences(short)] == ["Hello there.", "Bye."]


# ------------------------------------------------------------------ fillers
def test_fillers_are_tagged_in_english_hindi_and_urdu():
    en = speech.tag_fillers([_w("Um,", 0, .2), _w("you", .3, .4), _w("know,", .4, .5), _w("it", .6, .7),
                             _w("works.", .7, 1)], "en")
    assert [w.get("filler") for w in en] == ["hesitation", "discourse", "discourse", None, None]
    hi = speech.tag_fillers([_w("अं", 0, .2), _w("मतलब", .3, .5), _w("बात", .6, .8)], "hi")
    assert [w.get("filler") for w in hi] == ["hesitation", "discourse", None]
    ur = speech.tag_fillers([_w("ہمم،", 0, .2), _w("یعنی", .3, .5), _w("um", .6, .7), _w("بات", .8, 1)], "ur")
    assert [w.get("filler") for w in ur] == ["hesitation", "discourse", "hesitation", None]
    stats = speech.speech_stats(ur)
    assert stats["hesitations"] == 2 and stats["discourse_fillers"] == 1 and stats["script"] == "arabic"


# ------------------------------------------------------------------ clean-up
def test_clean_words_makes_timestamps_monotonic_and_non_overlapping():
    words = [_w("b", 1.0, 1.5), _w("a", 0.0, 1.2), _w("c", 1.4, 1.4), _w("", 2, 3)]
    cleaned, report = speech.clean_words(words)
    assert [w["text"] for w in cleaned] == ["a", "b", "c"]
    for prev, nxt in itertools.pairwise(cleaned):
        assert prev["start"] < prev["end"] <= nxt["start"]
    assert report["empty"] == 1 and report["retimed"] >= 2


def test_repetition_loops_collapse_but_real_repetition_stays():
    loop = []
    t = 0.0
    for _ in range(6):
        for token in ("I", "don't", "know"):
            loop.append(_w(token, t, t + 0.2))
            t += 0.25
    cleaned, report = speech.clean_words(loop)
    assert " ".join(w["text"] for w in cleaned) == "I don't know I don't know"
    assert report["loops_removed"] == 12
    real = [_w("no", i * 0.3, i * 0.3 + 0.2) for i in range(3)]  # "no no no" is speech, not a loop
    assert len(speech.clean_words(real)[0]) == 3


def test_isolated_low_confidence_stock_phrase_is_dropped_only_when_isolated():
    talk = [_w("great", 0, .4), _w("point.", .4, .8)]
    ghost = [_w("Thanks", 5.0, 5.3, .2), _w("for", 5.3, 5.4, .2), _w("watching.", 5.4, 5.9, .25)]
    cleaned, report = speech.clean_words(talk + ghost)
    assert [w["text"] for w in cleaned] == ["great", "point."] and report["hallucinations_removed"] == 3
    # Said confidently in the flow of speech: kept.
    spoken = talk + [_w("Thanks", .9, 1.1, .9), _w("for", 1.1, 1.2, .9), _w("watching.", 1.2, 1.6, .9)]
    assert len(speech.clean_words(spoken)[0]) == 5


# ------------------------------------------------------------------ model chain
def _fake_model(size: str) -> Path:
    target = models.faster_whisper_dir(size)
    target.mkdir(parents=True, exist_ok=True)
    (target / "model.bin").write_bytes(b"\0")
    (target / "config.json").write_text("{}", encoding="utf-8")
    return target


@pytest.fixture
def clean_whisper_dir():
    root = get_settings().models_dir / "faster-whisper"
    saved = root.with_name("faster-whisper.saved")
    if root.exists():
        root.rename(saved)
    yield root
    shutil.rmtree(root, ignore_errors=True)
    if saved.exists():
        saved.rename(root)


def test_defaults_prefer_large_v3_turbo_with_medium_fallback():
    settings = get_settings()
    assert settings.faster_whisper_model == "large-v3-turbo"
    assert settings.faster_whisper_fallback_model == "medium"
    assert models.whisper_hf_repo("large-v3-turbo")  # a name faster-whisper knows how to download


def test_engine_uses_the_best_installed_model_and_says_when_preferred_is_missing(clean_whisper_dir, monkeypatch):
    monkeypatch.setattr(models, "whisper_hf_repo", lambda size: None)  # ignore any Hugging Face cache
    engine = transcription.FasterWhisperEngine()
    ok, detail = engine.availability()
    assert not ok and "download-models" in detail
    _fake_model("small")  # an older installation
    assert engine.chosen_model() == "small"
    ok, detail = engine.availability()
    assert ok and "small" in detail and "large-v3-turbo is not installed" in detail
    assert models.whisper_chain()[:3] == ["large-v3-turbo", "medium", "small"]
    _fake_model("medium")
    assert engine.chosen_model() == "medium"
    _fake_model("large-v3-turbo")
    assert engine.chosen_model() == "large-v3-turbo"
    assert engine.availability() == (True, "model large-v3-turbo")


def test_decode_options_are_robust_and_keep_fillers(monkeypatch):
    engine = transcription.FasterWhisperEngine()
    options = engine.decode_options("ur")
    assert options["task"] == "transcribe" and options["word_timestamps"] and options["vad_filter"]
    assert options["condition_on_previous_text"] is False  # no repetition loops on noisy audio
    assert options["hallucination_silence_threshold"] == 2.0
    assert options["hotwords"] == speech.decoding_hints("ur") and "ہمم" in options["hotwords"]
    assert "hotwords" not in engine.decode_options(None)  # unknown language: no biasing hint
    monkeypatch.setattr(get_settings(), "asr_keep_fillers", False)
    assert "hotwords" not in engine.decode_options("en")


def test_auto_language_is_detected_before_decoding(monkeypatch, tmp_path):
    import numpy as np

    calls = {}

    class Word:
        def __init__(self, word, start, end):
            self.word, self.start, self.end, self.probability = word, start, end, 0.9

    class Segment:
        def __init__(self):
            self.words = [Word(" یہ", 0.1, 0.3), Word(" ٹھیک", 0.3, 0.6)]

    class FakeModel:
        def detect_language(self, audio, vad_filter=False):
            calls["detect"] = audio.size
            return "ur", 0.93, [("ur", 0.93)]

        def transcribe(self, audio, **kwargs):
            calls["kwargs"] = kwargs
            return iter([Segment()]), None

    engine = transcription.FasterWhisperEngine()
    monkeypatch.setattr(engine, "_local_model", lambda: "fake")
    monkeypatch.setattr(engine, "_load", lambda ref: FakeModel())
    from clipforge.media import ffmpeg_tools

    monkeypatch.setattr(ffmpeg_tools, "read_wav", lambda wav, a, b: np.zeros(16000 * 3, dtype=np.int16))
    words = engine.transcribe(tmp_path / "x.wav", 10.0, 13.0, "auto")
    assert calls["kwargs"]["language"] == "ur" and "ہمم" in calls["kwargs"]["hotwords"]
    assert transcription.FasterWhisperEngine.last_detection == {"language": "ur", "probability": 0.93}
    assert [(w.text, w.start) for w in words] == [("یہ", 10.1), ("ٹھیک", 10.3)]


def test_download_falls_back_to_the_smaller_model(monkeypatch):
    from clipforge.handlers import media_jobs

    tried = []

    class Ctx:
        def progress(self, *a, **kw):
            pass

    def install(size=None, on_progress=None):
        tried.append(size)
        if size == "large-v3-turbo":
            raise models.ModelUnavailable("disk full")

    engine = object()
    monkeypatch.setattr(models, "install_faster_whisper", install)
    monkeypatch.setattr(transcription, "select_engine", lambda language, preference="auto": engine)
    assert media_jobs._download_speech_model(Ctx(), "en", RuntimeError("none")) is engine
    assert tried == ["large-v3-turbo", "medium"]


# ------------------------------------------------------------------ caption fonts
@pytest.mark.parametrize(("text", "family"), [("یہ بہت اچھا ہے", "Noto Naskh Arabic"),
                                              ("यह बहुत अच्छा है", "Noto Sans Devanagari"),
                                              ("this is very good", "Anton")])
def test_captions_use_a_font_that_has_the_script(text, family, tmp_path):
    from clipforge.vendor.autoclip import captions as vc
    from clipforge.vendor.autoclip import ffmpeg as vff
    from clipforge.vendor.autoclip.transcript import Word

    plan = render.EditPlan(clip_start=0, clip_end=2, keep=[(0, 2)])
    style = render.caption_style_for(plan, text)
    assert style.font == family and (style.all_caps if family == "Anton" else not style.all_caps)
    assert style.font_path.is_file()
    words = [Word(text=t, start=i * 0.4, end=i * 0.4 + 0.35) for i, t in enumerate(text.split())]
    ass = vc.write_ass(tmp_path / "captions.ass", words, style, width=1080, height=1920)
    if family == "Noto Naskh Arabic":
        render.set_rtl(ass)
        import pysubs2

        assert all(st.encoding == -1 for st in pysubs2.load(str(ass), encoding="utf-8").styles.values())
    cwd, sub, fonts = vff.relative_filter_workspace(ass, vc.FONT_DIR)
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "verbose", "-y", "-f", "lavfi", "-i",
                           "color=c=black:s=1080x1920:d=1", "-vf", f"ass=filename={sub}:fontsdir={fonts}",
                           "-frames:v", "1", "f.png"], cwd=cwd, capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr[-500:]
    selected = [line for line in proc.stderr.splitlines() if "fontselect" in line]
    assert selected and all(f"({family}," in line and "->" in line for line in selected), selected


# ------------------------------------------------------------------ language codes
def test_language_names_become_codes_everywhere():
    assert speech.normalize_language("Urdu") == "ur" and speech.normalize_language("hi-IN") == "hi"
    assert speech.normalize_language("") == "auto" and speech.normalize_language("klingon!") == "auto"
    from clipforge.brain import intents

    parsed = intents.parse("Make 3 clips with urdu captions from https://www.youtube.com/watch?v=abc123def45")
    assert parsed.languages == ["ur"]  # was ["urdu"], which faster-whisper rejects


def test_auto_language_never_fails_the_caption_language_check():
    from clipforge.media import subtitles

    sentence = "this is a perfectly normal english sentence about the weather today"
    words = [{"text": t, "start": i * 0.4, "end": i * 0.4 + 0.3, "conf": 0.9} for i, t in enumerate(sentence.split())]
    cues = subtitles.build_cues(words)
    assert subtitles.validate(cues, expected_language="auto").language_consistent
    assert not subtitles.validate(cues, expected_language="fr").language_consistent


# ------------------------------------------------------------------ hesitation cuts (opt-in)
def test_hesitation_words_are_cut_only_when_switched_on():
    words = [_w("So", 0.0, 0.3), _w("um", 0.6, 0.9), _w("the", 1.2, 1.4), _w("answer.", 1.5, 2.0)]
    words = speech.tag_fillers(words, "en")
    off = render.plan_edits(0.0, 2.0, [], words, remove_silences=False)
    assert off.keep == [(0.0, 2.0)]
    # (min_piece_s small: this 2 s clip leaves a 0.6 s piece, which the default tidy-up would join
    # back — see test_short_pieces_are_tidied in test_shorts_quality.py.)
    on = render.plan_edits(0.0, 2.0, [], words, remove_silences=False, remove_hesitations=True, min_piece_s=0.3)
    assert len(on.keep) == 2 and on.keep[0][1] <= 0.6 and on.keep[1][0] >= 0.9
    assert any("um/uh" in note for note in on.notes)
    # Never the first or last word, never a clipped 50 ms blip.
    edge = speech.tag_fillers([_w("um", 0.0, 0.3), _w("yes.", 0.4, 0.8)], "en")
    assert render.plan_edits(0.0, 0.8, [], edge, remove_silences=False, remove_hesitations=True).keep == [(0.0, 0.8)]
