"""Speech post-processing shared by every ASR engine (CLIPFORGE 2.0, Stage 1).

Deterministic, model-free clean-up of word-level transcripts:

* :func:`clean_words` — monotonic, non-overlapping timestamps (subtitle sync), and removal of
  the two failure modes Whisper shows on noisy or silent audio: repetition loops and isolated,
  low-confidence stock phrases ("Thanks for watching") hallucinated in silences.
* :func:`tag_fillers` — marks hesitations ("um", "uh", "अं", "ہمم") and discourse fillers ("you
  know", "matlab", "یعنی") on each word, in English, Hindi and Urdu, so the editor can measure and
  (when the owner allows it) cut them. Hesitations and discourse fillers are kept apart: a
  discourse filler often carries meaning and is never cut automatically.
* :func:`decoding_hints` — language-specific hint phrases that make Whisper *keep* disfluencies
  (it drops them by default, which would make filler detection impossible).
* :func:`speech_stats` — filler rate, speaking rate and confidence per transcript.

Nothing here invents words: it only removes, re-times or annotates what the engine returned.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from typing import Any

#: Pure hesitation sounds (normalised: lower case, no punctuation).
HESITATIONS: dict[str, set[str]] = {
    "en": {"um", "umm", "uh", "uhh", "uhm", "er", "erm", "hmm", "hm", "mm", "mmm", "ah", "ahh", "eh", "huh"},
    "hi": {"अं", "अ", "उम", "उम्म", "हम्म", "हं", "ऊं", "एं", "आं"},
    "ur": {"ام", "اں", "ہمم", "ہم", "آں", "اوں", "ایں", "ہوں"},
}
#: Discourse fillers: often filler, sometimes meaningful — detected, never auto-cut.
DISCOURSE_FILLERS: dict[str, set[str]] = {
    "en": {"like", "basically", "literally", "actually", "you know", "i mean", "kind of", "sort of", "kinda", "sorta"},
    "hi": {"मतलब", "यानी", "वो", "ना", "तो", "बस", "matlab", "yaani", "yani"},
    "ur": {"مطلب", "یعنی", "وہ", "نا", "تو", "بس", "matlab", "yaani", "yani"},
}
#: Isolated, low-confidence stock phrases Whisper is known to hallucinate in silence or music.
HALLUCINATION_PHRASES = (
    "thanks for watching", "thank you for watching", "thank you so much for watching", "please subscribe",
    "subtitles by", "subtitles by the amara.org community", "transcribed by", "translated by", "amara.org",
    "like and subscribe", "see you in the next video", "شکریہ", "देखने के लिए धन्यवाद", "سبسکرائب",
)

#: Hint phrases that make Whisper transcribe disfluencies instead of smoothing them away.
_HINTS = {
    "en": "Um, uh, hmm... so, like, you know, I mean, I was, uh, thinking.",
    "hi": "अं, उम्म, हम्म... मतलब, यानी, मैं सोच रहा था।",
    "ur": "ام، اں، ہمم... مطلب، یعنی، میں سوچ رہا تھا۔",
}

# Letters/digits plus the combining marks of Latin, Devanagari and Arabic script (Python's \w
# leaves out marks such as ि and ं, which would split हिंदी into ह + द).
_MARKS = ("̀-ͯؐ-ًؚ-ٰٟۖ-ۜ۟-۪ۤۧۨ-ۭ"
          "ऀ-ःऺ-ॏ॑-ॗॢॣ‌‍")
TOKEN_RE = re.compile(rf"(?:[^\W_]|[{_MARKS}']|(?<=\w)-(?=\w))+")


#: Language names people type ("Urdu captions") -> the ISO 639-1 codes Whisper and platforms use.
LANGUAGE_NAMES = {"english": "en", "urdu": "ur", "hindi": "hi", "arabic": "ar", "spanish": "es", "french": "fr",
                  "german": "de", "portuguese": "pt", "italian": "it", "japanese": "ja", "punjabi": "pa",
                  "bengali": "bn", "turkish": "tr", "persian": "fa", "farsi": "fa", "hinglish": "hi"}


def normalize_language(value: str | None) -> str:
    """"Urdu", "ur", "ur-PK" -> "ur"; empty, "auto" or unknown -> "auto" (detect from the audio)."""
    text = (value or "").strip().lower().replace("_", "-")
    if not text or text in ("auto", "detect", "any"):
        return "auto"
    if text in LANGUAGE_NAMES:
        return LANGUAGE_NAMES[text]
    code = text.split("-")[0]
    return code if re.fullmatch(r"[a-z]{2,3}", code) else "auto"


def norm(text: str) -> str:
    """Lower case, NFC, without surrounding punctuation."""
    text = unicodedata.normalize("NFC", text).lower().strip()
    return "".join(TOKEN_RE.findall(text)) if text else ""


#: Unicode blocks of the scripts captions can be in; everything else that is a letter counts as Latin.
_BLOCKS = (("devanagari", 0x0900, 0x097F), ("bengali", 0x0980, 0x09FF), ("gurmukhi", 0x0A00, 0x0A7F), ("gujarati", 0x0A80, 0x0AFF),
           ("tamil", 0x0B80, 0x0BFF), ("telugu", 0x0C00, 0x0C7F), ("kannada", 0x0C80, 0x0CFF), ("malayalam", 0x0D00, 0x0D7F),
           ("arabic", 0x0600, 0x06FF), ("arabic", 0x0750, 0x077F), ("arabic", 0xFB50, 0xFDFF), ("arabic", 0xFE70, 0xFEFF),
           ("cyrillic", 0x0400, 0x052F), ("greek", 0x0370, 0x03FF), ("greek", 0x1F00, 0x1FFF))


def script_of(text: str) -> str:
    """'devanagari', 'arabic', 'bengali', … or 'latin' — the script most letters of ``text`` are written in."""
    counts: dict[str, int] = {}
    for ch in text:
        code = ord(ch)
        name = next((n for n, a, b in _BLOCKS if a <= code <= b), None) if code >= 0x0370 else None
        if name or ch.isalpha():
            counts[name or "latin"] = counts.get(name or "latin", 0) + 1
    return max(counts, key=lambda k: (counts[k], k == "latin")) if counts else "latin"


#: Bundled fonts (assets/fonts, OFL) for scripts Anton/Inter cannot draw: family and file.
SCRIPT_FONTS = {
    "devanagari": ("Noto Sans Devanagari", "NotoSansDevanagari-Bold.ttf"),
    "arabic": ("Noto Naskh Arabic", "NotoNaskhArabic-Bold.ttf"),
    # 0.9.0: captions in more languages
    **{name.lower(): (f"Noto Sans {name}", f"NotoSans{name}-Bold.ttf") for name in
       ("Bengali", "Gurmukhi", "Gujarati", "Tamil", "Telugu", "Kannada", "Malayalam")},
    "cyrillic": ("Montserrat", "Montserrat-ExtraBold.ttf"), "greek": ("Manrope", "Manrope-ExtraBold.ttf"),
}


#: 0.8.0: a few letters each script's captions can't do without (Hindi; Urdu's own letters included).
_SCRIPT_LETTERS = {"latin": "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789",
                   "devanagari": "कखगचटतनपमरलसहािीुेैोौ्ं", "arabic": "ابپتٹجچدڈرڑزسشعغفقکگلمنںوہھےی",
                   "bengali": "কখগচজটতদনপবমযরলশসহ", "gurmukhi": "ਕਖਗਚਜਟਤਦਨਪਬਮਰਲਸਹ", "gujarati": "કખગચજટતદનપબમરલસહ",
                   "tamil": "கஙசடதநபமயரலவழ", "telugu": "కఖగచజటతదనపబమరలసహ", "kannada": "ಕಖಗಚಜಟತದನಪಬಮರಲಸಹ",
                   "malayalam": "കഖഗചജടതദനപബമരലസഹ", "cyrillic": "АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЬЮЯабвгдежзийклмнопрстуфхцчшщьюяіїєґ",
                   "greek": "ΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡΣΤΥΦΧΨΩαβγδεζηθικλμνξοπρστυφχψωάέήίόύώς"}


@functools.lru_cache(maxsize=128)
def font_covers(font_file: str, script: str) -> bool:
    """Whether a bundled caption font has the letters of ``script`` (measured on the file)."""
    letters = _SCRIPT_LETTERS.get(script)
    if not letters:
        return True
    try:
        from fontTools.ttLib import TTFont

        from ..vendor.autoclip.captions import font_path

        with TTFont(str(font_path(font_file)), lazy=True) as font:
            known = font.getBestCmap()
        return all(ord(ch) in known for ch in letters)
    except Exception:  # noqa: BLE001 - unknown: use the script's own font
        return False


def font_for(text: str, chosen_file: str | None = None) -> tuple[str, str] | None:
    """(family, file) to draw ``text`` with when its script needs a non-Latin font, else None.
    0.8.0: a chosen font that has the script's letters (Baloo 2, Teko for Hindi) is kept."""
    script = script_of(text)
    if chosen_file and script in SCRIPT_FONTS and font_covers(chosen_file, script):
        return None
    if chosen_file and script == "latin" and (own := "".join(sorted({c for c in text if c.isalpha() and ord(c) > 0xFF and ord(c) < 0x3000}))) and not _has(chosen_file, own):
        return ("Montserrat", "Montserrat-ExtraBold.ttf")  # 0.9.0: Turkish, Polish, Vietnamese… letters this font lacks
    return SCRIPT_FONTS.get(script)


@functools.lru_cache(maxsize=512)
def _has(font_file: str, letters: str) -> bool:
    try:
        from fontTools.ttLib import TTFont

        from ..vendor.autoclip.captions import font_path

        with TTFont(str(font_path(font_file)), lazy=True) as font:
            known = font.getBestCmap()
        return all(ord(ch) in known for ch in letters)
    except Exception:  # noqa: BLE001 - unknown: leave the choice alone
        return True


def decoding_hints(language: str | None) -> str | None:
    """Per-window hint text for Whisper (``hotwords``) so it keeps "um"/"uh" and their Hindi/Urdu
    equivalents. Unknown languages get no hint (an English hint would bias the transcript)."""
    return _HINTS.get((language or "").split("-")[0].lower())


def _lang_sets(language: str | None) -> tuple[set[str], set[str]]:
    lang = (language or "").split("-")[0].lower()
    if lang in HESITATIONS:
        # Code-switching is the norm in Urdu/Hindi conversations: English fillers count too.
        hes = HESITATIONS[lang] | (HESITATIONS["en"] if lang != "en" else set())
        dis = DISCOURSE_FILLERS[lang] | (DISCOURSE_FILLERS["en"] if lang != "en" else set())
        return hes, dis
    return set().union(*HESITATIONS.values()), set().union(*DISCOURSE_FILLERS.values())


def tag_fillers(words: list[dict], language: str | None = None) -> list[dict]:
    """Annotate words in place-safe copies: ``filler`` = "hesitation" or "discourse"."""
    hesitations, discourse = _lang_sets(language)
    multi = {d for d in discourse if " " in d}
    out = [dict(w) for w in words]
    for w in out:
        w.pop("filler", None)
    i = 0
    while i < len(out):
        token = norm(out[i]["text"])
        if token in hesitations:
            out[i]["filler"] = "hesitation"
        elif i + 1 < len(out) and f"{token} {norm(out[i + 1]['text'])}" in multi:
            out[i]["filler"] = out[i + 1]["filler"] = "discourse"
            i += 1
        elif token in discourse:
            out[i]["filler"] = "discourse"
        i += 1
    return out


def _collapse_loops(words: list[dict], *, max_n: int = 4, min_repeats: int = 4, unigram_repeats: int = 6) -> tuple[list[dict], int]:
    """Collapse repetition loops ("I don't know I don't know I don't know I don't know …") to two copies."""
    removed = 0
    toks = [norm(w["text"]) for w in words]
    keep = [True] * len(words)
    i = 0
    while i < len(words):
        collapsed = False
        for n in range(max_n, 0, -1):
            pattern = toks[i:i + n]
            if len(pattern) < n or not all(pattern):
                continue
            reps = 1
            while toks[i + reps * n:i + (reps + 1) * n] == pattern:
                reps += 1
            needed = unigram_repeats if n == 1 else min_repeats
            if reps >= needed:
                for k in range(i + 2 * n, i + reps * n):
                    keep[k] = False
                    removed += 1
                i += reps * n
                collapsed = True
                break
        if not collapsed:
            i += 1
    return [w for w, k in zip(words, keep, strict=True) if k], removed


def _drop_isolated_hallucinations(words: list[dict], *, max_conf: float = 0.45, gap_s: float = 1.5) -> tuple[list[dict], int]:
    """Drop a stock phrase only when it is low-confidence AND stands alone between long silences."""
    toks = [norm(w["text"]) for w in words]
    drop = [False] * len(words)
    for phrase in HALLUCINATION_PHRASES:
        parts = [norm(p) for p in phrase.split()]
        n = len(parts)
        for i in range(len(words) - n + 1):
            if toks[i:i + n] != parts:
                continue
            span = words[i:i + n]
            conf = sum(float(w.get("conf", 1.0)) for w in span) / n
            before = span[0]["start"] - words[i - 1]["end"] if i > 0 else 99.0
            after = words[i + n]["start"] - span[-1]["end"] if i + n < len(words) else 99.0
            if conf <= max_conf and before >= gap_s and after >= gap_s:
                for k in range(i, i + n):
                    drop[k] = True
    return [w for w, d in zip(words, drop, strict=True) if not d], sum(drop)


def clean_words(words: list[dict], *, min_word_s: float = 0.02) -> tuple[list[dict], dict[str, int]]:
    """Return (cleaned words, report). Timestamps become monotonic and non-overlapping so
    captions never run backwards or flash; loops and isolated hallucinations are removed."""
    report = {"empty": 0, "retimed": 0, "loops_removed": 0, "hallucinations_removed": 0}
    items = []
    for w in words:
        text = str(w.get("text", "")).strip()
        if not text or not norm(text) and not re.search(r"\d", text):
            report["empty"] += 1
            continue
        item = dict(w)
        item["text"] = text
        item["start"] = float(item.get("start", 0.0))
        item["end"] = float(item.get("end", item["start"]))
        items.append(item)
    items.sort(key=lambda w: (w["start"], w["end"]))
    items, report["loops_removed"] = _collapse_loops(items)
    items, report["hallucinations_removed"] = _drop_isolated_hallucinations(items)
    for i, w in enumerate(items):
        changed = False
        if w["end"] < w["start"] + min_word_s:
            w["end"] = w["start"] + min_word_s
            changed = True
        if i + 1 < len(items) and w["end"] > items[i + 1]["start"]:
            # Overlap: end this word where the next begins (never before its own start).
            w["end"] = max(w["start"] + min_word_s, items[i + 1]["start"])
            if w["end"] > items[i + 1]["start"]:
                items[i + 1]["start"] = w["end"]
                items[i + 1]["end"] = max(items[i + 1]["end"], items[i + 1]["start"] + min_word_s)
            changed = True
        if changed:
            report["retimed"] += 1
        w["start"], w["end"] = round(w["start"], 3), round(w["end"], 3)
    return items, report


def speech_stats(words: list[dict]) -> dict[str, Any]:
    """Filler counts and rates, words per minute of speech, and mean confidence."""
    if not words:
        return {"words": 0}
    spoken_s = sum(max(0.0, w["end"] - w["start"]) for w in words)
    span_s = max(1e-6, words[-1]["end"] - words[0]["start"])
    hes = sum(1 for w in words if w.get("filler") == "hesitation")
    dis = sum(1 for w in words if w.get("filler") == "discourse")
    return {
        "words": len(words),
        "hesitations": hes,
        "discourse_fillers": dis,
        "hesitations_per_min": round(hes / (span_s / 60), 2),
        "words_per_min": round(len(words) / (span_s / 60), 1),
        "speech_ratio": round(min(1.0, spoken_s / span_s), 3),
        "avg_confidence": round(sum(float(w.get("conf", 1.0)) for w in words) / len(words), 3),
        "script": script_of(" ".join(w["text"] for w in words[:400])),
    }
