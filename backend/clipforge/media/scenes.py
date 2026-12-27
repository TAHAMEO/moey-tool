"""Animated scenes (0.8.2): what is said, drawn as an animated explainer.

``mix``   a few full-screen animated scenes (B-roll made here) where they explain something, between
          the pictures of the speaker;
``full``  the whole Short is animation: scene after scene under the voice (works for audio too).

Each scene is chosen from the words themselves: a number counts up; growth and loss draw a chart;
"A or B" puts two cards against each other; "first … second" writes a checklist; a question gets its
question mark; a thing that is named (money, time, brain, phone …) gets its big icon; everything else
becomes moving type. Nothing is invented: only words that are said appear, and the voice runs on.

Drawn here frame by frame (Pillow and OpenCV) with open-licence icons and fonts, so it needs no
stock footage, no account and no internet.
"""

from __future__ import annotations

import logging
import math
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from . import icons, sprites
from .moments import _clear, _core
from .sprites import in_cubic, out_cubic, premultiplied, spring, stamp

log = logging.getLogger(__name__)

KINDS = ("number", "ring", "year", "compare", "place", "chart", "versus", "list", "question", "icon", "quote")
MIX_MOST, MIX_SPACING, MIX_S = 4, 7.0, (1.8, 3.4)
#: 0.8.3 "busy": for a picture that shows nothing (a still slide, a dark stage): more scenes, closer together.
BUSY_MOST_PER_MIN, BUSY_SPACING = 14, 3.8
#: ... and the kinds that suit a serious subject (facts, no pictograms).
CALM = ("number", "ring", "year", "compare", "place", "chart", "versus", "list", "quote")
FULL_S = (1.6, 3.8)
#: background, second colour, accent, ink
PALETTES = {
    "midnight": ("#0B1026", "#27348B", "#FFD60A", "#FFFFFF"),
    "candy": ("#FF4D8D", "#FF9A5A", "#FFF275", "#FFFFFF"),
    "ocean": ("#04405C", "#0FA3B1", "#F9F871", "#FFFFFF"),
    "paper": ("#F6F1E4", "#E6DCC3", "#E5383B", "#1B1B1B"),
    "forest": ("#0C2E22", "#2C7A50", "#C8F560", "#FFFFFF"),
    "grape": ("#2B0F54", "#7B2FBE", "#5CF2C6", "#FFFFFF"),
    "slate": ("#0E1013", "#363D46", "#DCC9A0", "#F5F2EA"),  # 0.8.3: quiet, for a serious subject
}
_UP = re.compile(r"\b(grow(?:th|ing|s)?|grew|increas\w+|doubled?|tripled?|more and more|gain\w*|rose|rising|went up|higher|improv\w+|barh\w*|zyada)\b|(?<![\w\u0900-\u097F])बढ़", re.IGNORECASE)
_DOWN = re.compile(r"\b(decreas\w+|dropp?\w*|declin\w+|crash\w*|lost|losing|fell|went down|lower|less and less|kam ho\w*)\b|(?<![\w\u0900-\u097F])(?:घट|कम(?![\w\u0900-\u097F]))", re.IGNORECASE)
_VS = re.compile(r"^(or|vs|versus|ya|या|یا)$", re.IGNORECASE)
_STEP = re.compile(r"^(first|second|third|fourth|firstly|secondly|next|finally|pehl\w*|doosr\w*|teesr\w*|पहल\w*|दूसर\w*|तीसर\w*)$", re.IGNORECASE)
_SMALL = {"a", "an", "the", "is", "are", "was", "were", "be", "been", "am", "i", "you", "he", "she", "it", "we", "they", "me", "him", "her", "us", "them", "my", "your", "his", "its", "our", "their", "this", "that", "these", "those", "to", "of", "in", "on", "at", "for", "from", "with", "by", "as", "and", "but", "or", "so", "if", "then", "than", "there", "here", "have", "has", "had", "do", "does", "did", "not", "no", "yes", "just", "really", "very", "also", "um", "uh", "like", "what", "when", "where", "who", "how", "which", "because", "about", "into", "out", "up", "down", "over", "can", "could", "will", "would", "should", "may", "might", "must", "get", "got", "go", "going", "know", "think", "said", "say", "hai", "hain", "tha", "thi", "ho", "ka", "ki", "ke", "ko", "se", "mein", "par", "aur", "bhi", "toh", "yeh", "ye", "woh", "wo", "main", "hum", "aap", "kya", "jo", "few", "some", "any", "such", "every", "each", "other", "same", "lot", "lots", "bit", "still", "much", "many", "thing", "things", "something", "all"}
_CHATTER = {"well", "okay", "ok", "right", "alright", "yeah", "oh", "ah", "now", "love", "want", "need", "hello", "hi", "thanks", "thank", "please", "sure", "actually", "basically", "maybe", "mean", "see", "look", "guys", "achha", "haan", "matlab"}
_ARTICLES = {"the", "a", "an", "my", "your", "his", "her", "its", "our", "their", "this", "that", "it", "them", "him", "you", "me"}
_NUMBER = re.compile(r"^[$€£₹]?\d[\d,.]*(?:%|k|m|x|\+|th|st|nd|rd|s)?$", re.IGNORECASE)
_UNIT = re.compile(r"^(percent|thousand|million|billion|hundred|lakh|crore|years?|days?|hours?|minutes?|seconds?|dollars?|rupees?|people|times|months?|weeks?|miles?|kilometers?|feet|pounds?|kg|times)$", re.IGNORECASE)

_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"}

#: 0.8.3: places that get a pin on a globe (names that are hardly ever anything else).
_PLACES = re.compile(
    r"^(america|usa|canada|mexico|brazil|argentina|chile|peru|colombia|england|britain|uk|ireland|scotland|france|germany|spain|"
    r"portugal|italy|greece|switzerland|austria|poland|sweden|norway|finland|denmark|netherlands|belgium|ukraine|russia|egypt|"
    r"nigeria|kenya|ethiopia|morocco|ghana|israel|palestine|iran|iraq|qatar|dubai|kuwait|oman|yemen|syria|lebanon|jordan|"
    r"afghanistan|pakistan|india|bangladesh|nepal|china|japan|korea|vietnam|thailand|indonesia|malaysia|singapore|philippines|"
    r"australia|africa|europe|asia|antarctica|california|texas|florida|alaska|hawaii|chicago|boston|london|paris|berlin|rome|"
    r"madrid|moscow|istanbul|cairo|lagos|nairobi|karachi|lahore|islamabad|delhi|mumbai|kolkata|chennai|bangalore|dhaka|beijing|"
    r"shanghai|tokyo|sydney|melbourne|toronto|vancouver|houston|seattle|mecca|makkah|madinah|"
    r"भारत|पाकिस्तान|दिल्ली|मुंबई|अमेरिका|पाकिस्तान|इंडिया|لاہور|کراچی|پاکستان|بھارت)$", re.IGNORECASE)
_FROM_TO = re.compile(r"^(to|than|versus|vs|se|से)$", re.IGNORECASE)


@dataclass
class Scene:
    start: float
    end: float
    kind: str
    text: str                                    # the words on it
    icon: str = ""                               # a PNG
    data: dict = field(default_factory=dict)     # number / up / items / a, b
    palette: str = "midnight"
    share: float = 0.0                           # 0.8.3: > 0: over this share of the height, the speaker under it


# ------------------------------------------------------------------ choosing
def _phrases(words: list, shortest: float, longest: float) -> list[tuple[int, int]]:
    """Word ranges of one thought each: they end at punctuation or a breath, between the two lengths."""
    out, a = [], 0
    for i, w in enumerate(words):
        long = float(w.end) - float(words[a].start)
        last = i == len(words) - 1
        gap = 0 if last else float(words[i + 1].start) - float(w.end)
        stop = w.text.strip().endswith((".", "!", "?", "।", "؟", "۔"))
        soft = w.text.strip().endswith((",", ";", ":", "،")) or gap > 0.25
        nxt = longest + 1 if last else float(words[i + 1].end) - float(words[a].start)
        if last or (long >= shortest and (stop or (soft and long >= shortest * 1.2))) or nxt > longest:
            out.append((a, i))
            a = i + 1
    if len(out) > 1 and float(words[out[-1][1]].end) - float(words[out[-1][0]].start) < shortest * 0.6:
        last = out.pop()
        out[-1] = (out[-1][0], last[1])
    return out


_FILLER = re.compile(r"^(u+h+m*|u+m+|e+r+m*|a+h+|h+m+|mm+|oh|okay|ok|yeah|well|gosh|whoa+|woah+|wow+|wo+|ha(ha)*|hey|yep|yes|no|nah|nope|damn|dude|god|"
                     r"arre+|are+y|achha|accha|haan|nahi|yaar|matlab|अरे|अच्छा|हाँ|हां|नहीं|यार|मतलब|واہ|اچھا|ہاں|نہیں|یار)$", re.IGNORECASE)
#: 0.8.6: the hour of a day is no number to put on a card ("at 2 a.m." became a card with "2" and "m")
_HOUR = re.compile(r"^(a|p|a\.?m|p\.?m|am|pm|o'?clock|baje|बजे|بجے)$", re.IGNORECASE)
#: 0.9.0: "finally", "number three" and "most importantly" stood on a card as if they were the list
_WHERE_IN_THE_LIST = re.compile(r"^(?:(?:and|so|but|then)\s+)*(?:finally|lastly|first(?:ly)?|second(?:ly)?|third(?:ly)?|next|number \w+|(?:potentially |perhaps |maybe )?(?:most|more) important(?:ly)?)[.!]?$", re.IGNORECASE)
#: these cover the whole picture only when the picture shows nothing itself: they say no more than the captions do
_THIN = {"icon", "question", "quote"}


def _says_something(scene) -> bool:
    """0.8.6: a card has to be readable on its own: "gosh", "m" and "Whoa" were not."""
    if scene.kind in ("compare", "ring", "year", "place"):
        return True
    said = [_core(x) for x in str(scene.text).split()]
    said = [x for x in said if len(x) >= 3 and not _FILLER.match(x) and x not in _SMALL]
    if scene.kind in ("question", "quote", "icon"):
        said = [x for x in said if x not in _CHATTER]  # 0.9.0: "Actually, you know what?" became a card with "? ACTUALLY"
    if scene.kind == "list":
        items = [str(x) for x, _at in scene.data.get("items", [])]
        real = [x for x in items if any(len(_core(y)) >= 3 and not _FILLER.match(_core(y)) and _core(y) not in _SMALL for y in x.split())]
        return len(real) >= 3 and len(real) == len(items) and len({x.lower() for x in real}) == len(real)
    if scene.kind == "versus":
        return all(len(_core(str(scene.data.get(k, "")))) >= 2 and not _FILLER.match(_core(str(scene.data.get(k, "")))) for k in ("a", "b"))
    if scene.kind == "number":
        return bool(said) or bool(scene.data.get("unit") or scene.data.get("before"))
    return bool(said) if scene.kind == "chart" else len(said) >= 2 or (len(said) == 1 and len(said[0]) >= 5)


def _one_sentence(words: list) -> list:
    """The longest sentence of a stretch (0.8.3): words of two sentences next to each other said something nobody said."""
    parts, now = [], []
    for w in words:
        now.append(w)
        if w.text.strip().endswith((".", "!", "?", "।", "؟", "۔")):
            parts, now = [*parts, now], []
    parts += [now] if now else []
    return max(parts, key=lambda p: sum(len(_core(w.text)) for w in p if _core(w.text) not in _SMALL), default=words)


def _key_words(words: list, most: int = 4, power: dict | None = None) -> str:
    """The words worth writing big, in the order they are said."""
    words = [w for w in _one_sentence(words) if not _FILLER.match(_core(w.text))] or words
    scored = []
    for i, w in enumerate(words):
        c = _core(w.text)
        if not c or c in _SMALL:
            continue
        scored.append(((power or {}).get(c, 0.0) + min(len(c), 9) / 18 + (0.5 if any(ch.isdigit() for ch in c) else 0), i))
    if not scored:
        return " ".join(w.text.strip(" ,.;:!?\"") for w in words[:most])
    # 0.8.3: words that were said one after another, never picked from all over the sentence (that wrote
    # "felt gaze were numbered some"): the strongest stretch that starts and ends on a word that counts
    worth = {i: s for s, i in scored}
    best, span = -1.0, (scored[0][1], scored[0][1])
    for a in sorted(worth):
        got = 0.0
        for b in range(a, min(len(words), a + most + 1)):
            got += worth.get(b, -0.06)
            if b in worth and got > best + 1e-9:
                best, span = got, (a, b)
            if words[b].text.strip().endswith((",", ";", ":", "।")):
                break
    return " ".join(words[i].text.strip(" ,.;:!?\"'") for i in range(span[0], span[1] + 1))


def _readable_on(card: str) -> str:
    """Black or white, whichever is read on this colour. 0.8.6: a nearly white card had white letters."""
    r, g, b = (int(card.lstrip("#")[i:i + 2], 16) for i in (0, 2, 4))
    return "#111111" if 0.299 * r + 0.587 * g + 0.114 * b > 110 else "#FFFFFF"


def _icon_for(text: str) -> str:
    # 0.9.0: "of all time", "this time": a clock says nothing there
    text = re.sub(r"\b(?:of all|all the|this|that|last|next|first|second|every|any|same|long|for the|at the|some|no|in|on|one|each) times?\b", " ", text, flags=re.IGNORECASE)
    for _concept, code, rx in icons._PATTERNS:
        if rx.search(text) and icons.path_for(code).exists():
            return str(icons.path_for(code))
    from .memes import _TOPIC, MEME_DIR, TOPICS

    for word in text.split():
        for topic, rx in _TOPIC:
            if topic != "gross" and rx.match(_core(word)):
                return str(MEME_DIR / f"emoji_u{TOPICS[topic]['stickers'][0]}.png")
    return ""


def _number_label(words: list, i: int, unit: str, power: dict | None) -> str:
    """What the number counts: words of its own sentence, without other numbers ("the 146th celebration" -> "celebration")."""
    def ends(w) -> bool:
        return w.text.strip().endswith((".", "!", "?", "।", "؟", "۔"))

    a = next((k + 1 for k in range(i - 1, -1, -1) if ends(words[k])), 0)
    b = next((k + 1 for k in range(i, len(words)) if ends(words[k])), len(words))

    def named(part: list) -> list:
        return [x for x in part if not any(ch.isdigit() for ch in x.text) and _core(x.text) != unit and _core(x.text) not in _SMALL]

    def digits(w) -> bool:
        return any(ch.isdigit() for ch in w.text)

    # 0.8.3: words that stand together ("cars that summer"), up to the next number and without the unit
    stop = next((k for k in range(i + 1, b) if digits(words[k])), b)
    begin = next((k + 1 for k in range(i - 1, a - 1, -1) if digits(words[k])), a)
    after = [x for x in words[i + 1:stop] if _core(x.text) != unit][:6]
    before = [x for x in words[begin:i] if _core(x.text) != unit][-4:]
    # 0.9.0: only up to the comma: "for over 10 years, thought I'd take some time" said "10 YEARS THOUGHT I'D TAKE SOME TIME"
    comma = next((k for k in range(i + 1, stop) if words[k].text.strip().endswith((",", ";", ":", "،"))), None)
    if comma is not None:
        after = [x for x in words[i + 1:comma + 1] if _core(x.text) != unit][:6]
    if not named(after) and comma is not None and named(before):
        return _key_words(before, 3, power)
    if words[i].text.strip().endswith((",", ".", "!", "?", ";")):
        after, before = [], before or after  # "when I turned 15, it was ...": the number closes its own thought
    if named(after):
        return _key_words(after, 4, power)
    closed = words[i].text.strip().endswith((".", "!", "?", "।", "؟", "۔"))  # what follows is another sentence
    rest = before if named(before) or closed else [x for x in words[i + 1:] if not digits(x)][:8] if named(words[i + 1:]) else named(words)
    if closed and not named(rest):
        return ""
    return _key_words(rest, 3, power) if rest else ""


def _second_number(words: list, i: int, unit: str) -> dict | None:
    """A second number that the first is set against ("from 10 to 50", "20 percent rather than 80 percent")."""
    for j in range(i + 1, min(len(words), i + 6)):
        bare = words[j].text.strip().strip(".,!?;:\"'")
        value = re.sub(r"[^\d.]", "", bare).strip(".")
        if not (_NUMBER.match(bare) and value and value.count(".") <= 1):
            continue
        if not any(_FROM_TO.match(_core(x.text)) for x in words[i + 1:j]) or float(value) == float(re.sub(r"[^\d.]", "", words[i].text).strip(".") or 0):
            return None
        unit2 = next((_core(x.text) for x in words[j + 1:j + 3] if _UNIT.match(_core(x.text))), "")
        if unit and unit2 and unit != unit2:
            return None  # hours against people says nothing
        return {"second": float(value), "to": j, "at2": float(words[j].start) - float(words[0].start), "unit": "" if (unit2 or unit) == "percent" else unit2 or unit,
                "after": "%" if "percent" in (unit, unit2) or "%" in bare or "%" in words[i].text else ""}
    return None


def _belongs_to_a_name(words: list, i: int) -> bool:
    """0.9.0: "Quest 3", "iPhone 15": the number is a part of the name and counts nothing."""
    if i < 1 or not re.fullmatch(r"\d{1,2}[.,!?]*", words[i].text.strip()) or i + 1 < len(words) and _UNIT.match(_core(words[i + 1].text)):
        return False
    name = words[i - 1].text.strip()
    begins = i == 1 or words[i - 2].text.strip().endswith((".", "!", "?"))
    return bool(re.fullmatch(r"[a-z]?[A-Z][\w'-]*", name)) and (not begins or name[0].islower()) and name.lower() not in ("i", "number", "top", "day", "step", "part", "rule", "tip")


def scene_for(words: list, *, power: dict | None = None) -> tuple[Scene, float]:
    """The scene that suits one thought, and how much it explains (0-1)."""
    text = " ".join(w.text.strip() for w in words)
    a, b = float(words[0].start), float(words[-1].end)
    key = _key_words(words, power=power)
    for i, w in enumerate(words):
        bare = w.text.strip().strip(".,!?;:\"'")
        value = re.sub(r"[^\d.]", "", bare).strip(".")
        if any(_HOUR.match(x.text.strip(" .,!?").replace(" ", "")) for x in words[i + 1:i + 2]):
            continue
        if _NUMBER.match(bare) and value and value.count(".") <= 1 and not _belongs_to_a_name(words, i):
            n = float(value)
            unit = next((_core(x.text) for x in words[i + 1:i + 3] if _UNIT.match(_core(x.text))), "")
            data = {"value": n, "before": "$" if bare[0] == "$" else bare[0] if bare[0] in "€£₹" else "", "after": "%" if "%" in bare or unit == "percent" else "",
                    "unit": "" if unit == "percent" else unit, "at": float(w.start) - a, "whole": "." not in value, "year": 1500 <= n <= 2100 and len(value) == 4 and not unit}
            other = _second_number(words, i, unit)
            if other is not None and not data["year"]:
                return Scene(a, b, "compare", _number_label(words, other.pop("to"), unit or other["unit"], power), data={**data, **other}), 1.0
            if data["year"]:
                plain = [x for x in words if x is w or _core(x.text) not in _MONTHS]  # "in February of 2011": not "February"
                return Scene(a, b, "year", _number_label(plain, plain.index(w), unit, power), data=data), 0.9
            if data["after"] == "%" and 0 < n <= 100:
                return Scene(a, b, "ring", _number_label(words, i, unit, power), data=data), 1.0
            if _UP.search(text) or _DOWN.search(text):
                return Scene(a, b, "chart", key, data={**data, "up": bool(_UP.search(text))}), 1.0
            rest = _number_label(words, i, unit, power)
            return Scene(a, b, "number", rest, _icon_for(text), data), 0.95 if rest or unit or data["before"] else 0.2  # a bare "10" says nothing
    for i, w in enumerate(words):
        if _VS.match(_core(w.text)) and 0 < i < len(words) - 1:
            left = [x for x in words[max(0, i - 3):i] if _core(x.text) not in _SMALL]
            right = [x for x in words[i + 1:i + 4] if _core(x.text) not in _SMALL]
            # "sick or damage the station": two things done, not two choices to put side by side
            after = words.index(right[0]) + 1 if right else 0
            clause = bool(right) and not right[0].text.strip().endswith((",", ".", "?", "!")) and after < len(words) and _core(words[after].text) in _ARTICLES
            if left and right and not clause:
                return Scene(a, b, "versus", key, data={"a": left[-1].text.strip(" ,.?!"), "b": right[0].text.strip(" ,.?!"),
                                                        "at_b": float(right[0].start) - a}), 0.85
    for i, w in enumerate(words):
        name = w.text.strip().strip(".,!?;:\"'").removesuffix("'s").removesuffix("’s")
        if _PLACES.match(name) and (name[0].isupper() or not name.isascii()):
            rest = [x for k, x in enumerate(words) if k != i]
            under = _key_words(rest, 3, power) if any(_core(x.text) not in _SMALL for x in rest) else ""
            return Scene(a, b, "place", under, data={"name": name, "at": float(w.start) - a}), 0.8
    parts = [p.strip() for p in re.split(r"[,،]| and | aur | और ", text) if p.strip()]
    # "… shut up. First round, singing and dancing": a list doesn't run over the end of a sentence (0.9.0)
    if len(parts) >= 3 and all(len(p.split()) <= 4 for p in parts[:4]) and not any(re.search(r"[.?!।؟]\s+\S", p) for p in parts[:4]):
        items, clock = [], 0
        for p in parts[:4]:
            named = p.split()
            while len(named) > 1 and _core(named[0]) in _SMALL | {"need", "want", "like"}:
                named = named[1:]  # "you need patience" is the item "patience"
            item = " ".join(named).strip(" .!?")
            said = [_core(x) for x in item.split()]
            # "Well, I would love to, uh, now pass the microphone" is talk with commas, not a list
            if said and (said[-1] in _SMALL or _WHERE_IN_THE_LIST.match(p) or all(x in _SMALL or x in _CHATTER for x in said)):
                clock += len(p.split())
                continue
            if _core(item) not in _SMALL and item.lower() not in [x.lower() for x, _ in items]:  # "the, the breads": no empty line
                items.append((item, float(words[min(clock, len(words) - 1)].start) - a))
            clock += len(p.split()) + (1 if text.find(p + " and ") >= 0 else 0)
        if len(items) >= 2:
            return Scene(a, b, "list", key, data={"items": items}), 0.9
    if any(_STEP.match(_core(w.text)) for w in words[:2]) and len(words) > 3:
        return Scene(a, b, "icon", key, _icon_for(text)), 0.7
    if text.rstrip().endswith(("?", "؟")):
        return Scene(a, b, "question", key), 0.75
    if _UP.search(text) or _DOWN.search(text):
        return Scene(a, b, "chart", key, data={"up": bool(_UP.search(text))}), 0.7
    icon = _icon_for(text)
    if icon:
        return Scene(a, b, "icon", key, icon), 0.8
    return Scene(a, b, "quote", key), 0.3


def plan(words: list, total_s: float, *, mode: str = "mix", busy: list[tuple[float, float]] | None = None,
         power: dict | None = None, palette: str = "auto", salt: int = 0, layout: str = "full", room=None,
         calm: bool = False) -> list[Scene]:
    """``mix``: the clearest thoughts, apart from each other, never first or last. ``full``: every thought,
    the scenes joined without a gap from the first to the last frame.

    0.8.3 ``layout`` (``mix``): "full" covers the picture; "share" puts the scene above the speaker, who stays
    on screen, where ``room(start, end)`` finds the space (it gives the share of the height, or 0); "auto"
    changes between the two, so the edit does not repeat itself. ``busy``: like ``mix``, but more of them, for
    a picture that shows nothing. ``calm``: facts only, on dark grey, for a serious subject."""
    if not words or mode not in ("mix", "busy", "full"):
        return []
    low, high = FULL_S if mode == "full" else MIX_S
    options = []
    for a, b in _phrases(words, low, high):
        scene, worth = scene_for(words[a:b + 1], power=power)
        options.append((scene, worth))
    names = [n for n in PALETTES if n != "slate"]
    colour = palette if palette in PALETTES else "slate" if calm else names[salt % len(names)]
    if mode == "full":
        scenes = [s for s, _ in options]
        for i, s in enumerate(scenes):
            s.start = 0.0 if i == 0 else round(scenes[i - 1].end, 3)
            s.end = round(total_s if i == len(scenes) - 1 else max(s.start + 0.5, scenes[i + 1].start - 0.05), 3)
            s.palette = colour
        return [s for s in scenes if s.end - s.start > 0.2]
    chosen: list[Scene] = []
    busy_mode = mode == "busy"
    most = max(MIX_MOST, round(total_s / 60 * BUSY_MOST_PER_MIN)) if busy_mode else MIX_MOST
    spacing, needed = (BUSY_SPACING, 0.25) if busy_mode else (MIX_SPACING, 0.65)
    icons_left = most if busy_mode else 2  # a pictogram explains less than a number, a place or a list
    for s, worth in sorted(options, key=lambda o: (-o[1], o[0].start)):
        s.end = round(min(max(s.end + 0.15, s.start + 1.4), s.start + high), 3)
        s.start = round(s.start, 3)
        # 0.9.0: the card comes with its number: it stood empty for a second and more until the number was said
        early = float((s.data or {}).get("at") or 0.0) - 0.35
        if early > 0.3 and s.kind in ("number", "ring", "year", "chart", "place"):
            begin = round(s.start + early, 3)
            s.end = round(max(s.end, min(begin + 1.8, s.start + high + 0.6)), 3)
            begin = min(begin, round(s.end - 1.4, 3))
            s.data = {**s.data, "at": round(s.data["at"] - (begin - s.start), 3)}
            s.start = begin
        if len(chosen) >= most or worth < needed:
            break
        if not _says_something(s) or (calm and s.kind not in CALM) or (s.kind == "icon" and icons_left <= 0) or (s.kind == "quote" and len(s.text.split()) < 2):
            continue
        if s.start < 2.5 or s.end > total_s - 1.0 or not _clear(s.start, s.end, busy or []):
            continue
        if any(abs(s.start - c.start) < spacing for c in chosen):
            continue
        s.palette = colour
        icons_left -= s.kind == "icon"
        chosen.append(s)
    chosen.sort(key=lambda s: s.start)
    if layout in ("share", "auto") and room is not None:
        fits = [room(s.start, s.end) for s in chosen]
        for k, (s, share) in enumerate(zip(chosen, fits, strict=True)):
            if share and (layout == "share" or k % 3 != 2 or s.kind in _THIN):  # auto: two beside the speaker, then one over everything
                s.share = share
        if not busy_mode:
            # 0.8.6: without room beside the speaker, only a fact may take their place on the screen
            chosen = [s for s in chosen if s.share or s.kind not in _THIN]
    return chosen


# ------------------------------------------------------------------ drawing
def text_picture(text: str, size: int, colour: str, width: int, *, file: str = "Poppins-Black.ttf", lines: int = 2,
                 outline: str | None = None) -> np.ndarray:
    """Text as a premultiplied picture, wrapped and shrunk to fit. Hindi, Urdu and other scripts whose
    letters join are drawn by libass (it shapes them on every PC); Latin text by Pillow."""
    if any(ord(c) > 0x24F and c.isalpha() for c in text):
        return _shaped(text, size, colour, width)
    probe = ImageDraw.Draw(Image.new("L", (4, 4)))
    while True:
        f = sprites.font(file, size)
        rows: list[str] = []
        for w in text.split():
            if rows and probe.textlength(f"{rows[-1]} {w}", font=f) <= width:
                rows[-1] += f" {w}"
            else:
                rows.append(w)
        if (len(rows) <= lines and all(probe.textlength(r, font=f) <= width for r in rows)) or size < 24:
            break
        size = round(size * 0.92)
    lh, pad = round(size * 1.14), round(size * 0.25)
    im = Image.new("RGBA", (width + 2 * pad, lh * max(1, len(rows)) + 2 * pad), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, r in enumerate(rows):
        d.text((im.width / 2, pad + lh * (i + 0.5)), r, font=f, fill=colour, anchor="mm",
               **({"stroke_width": max(2, size // 14), "stroke_fill": outline} if outline else {}))
    return premultiplied(im)


def _shaped(text: str, size: int, colour: str, width: int) -> np.ndarray:
    import tempfile

    import pysubs2

    from ..vendor.autoclip import captions as vcaptions

    arabic = any(0x600 <= ord(c) <= 0x6FF or 0x750 <= ord(c) <= 0x77F for c in text)
    size = min(size, round(width * 1.9 / max(4, len(text)) / 0.5))
    w, h = round((width + size) / 2) * 2, round(size * 3.6 / 2) * 2
    subs = pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(w), str(h)
    style = pysubs2.SSAStyle()
    style.fontname, style.fontsize = ("Noto Naskh Arabic" if arabic else "Noto Sans Devanagari"), size
    style.bold, style.outline, style.shadow = True, 0, 0
    style.primarycolor, style.alignment = vcaptions.hex_to_ass("#FFFFFF"), pysubs2.Alignment.MIDDLE_CENTER
    style.marginl = style.marginr = size // 2
    subs.styles["T"] = style
    subs.events.append(pysubs2.SSAEvent(start=0, end=2000, style="T", text=text.replace("{", "(").replace("}", ")")))
    from ..vendor.autoclip import ffmpeg as vff

    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "t.ass"
        subs.save(str(file), encoding="utf-8")
        cwd, name, _fonts = vff.relative_filter_workspace(file, vcaptions.FONT_DIR)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"color=black:s={w}x{h}:r=5:d=0.2", "-vf",
                              f"ass=filename={name}:fontsdir=fonts,format=gray", "-frames:v", "1", "-f", "rawvideo", "-"],
                             capture_output=True, check=True, timeout=60, cwd=cwd).stdout
        import shutil

        shutil.rmtree(cwd, ignore_errors=True)
    a = np.frombuffer(raw, np.uint8).reshape(h, w).astype(np.float32)
    rows = np.nonzero(a.max(1) > 8)[0]
    if len(rows):
        a = a[max(0, rows[0] - 8):rows[-1] + 9]
    return np.dstack([a * (c / 255) for c in sprites._rgb(colour)] + [a])


def _backdrop(w: int, h: int, palette: str):
    """A gradient with two slow lights and rising dots: a function of time."""
    bg, second, accent, _ink = (np.array(sprites._rgb(c), np.float32) for c in PALETTES[palette])
    sw, sh = w // 20, h // 20
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    yy, xx = yy / sh, xx / sw
    rng = np.random.default_rng(4)
    dots = [(rng.uniform(0, 1), rng.uniform(0, 1), rng.uniform(0.002, 0.007), rng.uniform(0.02, 0.06)) for _ in range(26)]
    dots = dots if palette != "slate" else []
    dot = tuple(float(v) for v in accent)

    def at(t: float) -> np.ndarray:
        g = np.exp(-(((xx - 0.5 - 0.35 * math.sin(t * 0.5)) / 0.55) ** 2 + ((yy - 0.32 - 0.1 * math.cos(t * 0.4)) / 0.34) ** 2))
        g2 = np.exp(-(((xx - 0.5 + 0.4 * math.sin(t * 0.37)) / 0.5) ** 2 + ((yy - 0.95) / 0.3) ** 2)) * 0.7
        m = np.clip(g + g2, 0, 1)[..., None]
        frame = cv2.resize(np.clip(bg + (second - bg) * m, 0, 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_CUBIC)
        for x, y, r, v in dots:
            yy_ = (y - v * t) % 1.0
            cv2.circle(frame, (round((x + 0.01 * math.sin(t + 9 * y)) * w * 16), round(yy_ * h * 16)), round(r * w * 16), dot, -1, cv2.LINE_AA, 4)
        return frame
    return at


def _picture(path: str, size: int) -> np.ndarray:
    return premultiplied(Image.open(path).convert("RGBA").resize((size, size), Image.LANCZOS))


def _card(w: int, h: int, colour: str, radius: int) -> np.ndarray:
    im = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, 2 * w - 1, 2 * h - 1), radius * 2, fill=colour)
    return premultiplied(im.resize((w, h), Image.LANCZOS))


def _format(v: float, data: dict) -> str:
    n = f"{v:,.0f}" if data["whole"] else f"{v:,.1f}"
    if data["year"]:
        n = n.replace(",", "")
    return f"{data['before']}{n}{data['after']}"


def _new_kinds(s: Scene, draw: list, *, u: float, cx: float, top: float, low: float, wide: int, ink: str, accent: str, file: str, text: str, span: float) -> None:
    """0.8.3: a percentage as a ring that fills, a year on a ruler that rolls to it, two numbers as two bars, a place on a globe."""
    data, mid = s.data, (top + low) / 2
    good, soft = sprites._rgb(accent), sprites._rgb(ink)
    begin = max(0.0, min(float(data.get("at", 0.0)) - 0.25, span * 0.45))
    room = low - top
    under = text_picture(text, round(u * 0.075), ink, wide, file=file, lines=2) if text else None

    def faint(f, y, x, k=0.24):
        here = f[min(f.shape[0] - 1, max(0, int(y))), min(f.shape[1] - 1, max(0, int(x)))].tolist()
        return tuple(int(b + (a - b) * k) for a, b in zip(soft, here, strict=True))

    def caption(f, t, y):
        if under is not None:
            stamp(f, under, cx, y, 1, 0, out_cubic(t - begin - 0.35, 0.3))

    if s.kind == "ring":
        r = min(u * 0.27, room * (0.34 if text else 0.42))
        y = mid - (room * 0.1 if text else 0)
        thick, cache = max(6, round(r * 0.24)), {}
        run = min(1.0, max(0.3, span * 0.45))

        def ring(f, t):
            pop = spring(t, 0.45)
            if pop <= 0.02:
                return
            rad, c = round(r * pop), (round(cx * 16), round(y * 16))
            cv2.ellipse(f, c, (rad * 16, rad * 16), 0, 0, 360, faint(f, y, cx + r * 1.4), thick, cv2.LINE_AA, 4)
            p = out_cubic(t - begin, run) * data["value"]
            if p > 0:
                cv2.ellipse(f, c, (rad * 16, rad * 16), -90, 0, 3.6 * p, good, thick, cv2.LINE_AA, 4)
                a = math.radians(3.6 * p - 90)
                for q in (-math.pi / 2, a):
                    cv2.circle(f, (round((cx + rad * math.cos(q)) * 16), round((y + rad * math.sin(q)) * 16)), round(thick * 8), good, -1, cv2.LINE_AA, 4)
            label = _format(min(p, data["value"]), data)
            if label not in cache:
                cache[label] = text_picture(label, round(r * 0.62), ink, round(r * 1.6), file=file, lines=1)
            stamp(f, cache[label], cx, y, pop)
            caption(f, t, y + r + thick / 2 + u * 0.1)
        draw.append(ring)
    elif s.kind == "year":
        year, gap = int(data["value"]), u * 0.34
        y = mid - (room * 0.08 if text else 0)
        labels = {k: text_picture(str(k), round(u * (0.23 if k == year else 0.13)), accent if k == year else ink, wide, file=file, lines=1)
                  for k in range(year - 5, year + 4)}

        def ruler(f, t):
            at = year - 4 * (1 - out_cubic(t - begin * 0.5, min(1.1, span * 0.5)))
            base = round(y + u * 0.17)
            cv2.line(f, (0, base), (f.shape[1], base), faint(f, base, 4, 0.5), max(2, round(u * 0.006)), cv2.LINE_AA)
            for k, pic in labels.items():
                x = cx + (k - at) * gap * 1.5
                near = max(0.0, 1 - abs(k - at))
                if -gap < x < f.shape[1] + gap:
                    tall = u * (0.03 + 0.035 * near)
                    cv2.line(f, (round(x), round(base - tall)), (round(x), round(base + tall)), good if near > 0.6 else soft, max(2, round(u * 0.01)), cv2.LINE_AA)
                    stamp(f, pic, x, y, 0.75 + 0.25 * near, 0, (0.25 + 0.75 * near) * out_cubic(t, 0.25))
            caption(f, t, base + u * 0.17)
        draw.append(ruler)
    elif s.kind == "compare":
        pair = [(data["value"], begin), (data["second"], max(begin + 0.15, min(float(data["at2"]) - 0.25, span * 0.6)))]
        most = max(v for v, _ in pair) or 1.0
        bw, base = u * 0.26, low - (u * 0.15 if text or data["unit"] else u * 0.04)
        tallest = base - top - u * 0.16
        label = " ".join(x for x in (data["unit"], text) if x)
        name = text_picture(label.upper(), round(u * 0.07), ink, wide, file=file, lines=1) if label else None
        cache2: dict[str, np.ndarray] = {}

        def compare(f, t):
            for i, (v, at) in enumerate(pair):
                p = spring(t - at, 0.55, 0.15)
                x, bh = cx + (i - 0.5) * u * 0.40, max(u * 0.02, tallest * v / most) * p
                if p <= 0:
                    continue
                cv2.rectangle(f, (round(x - bw / 2), round(base - bh)), (round(x + bw / 2), round(base)), good if i else soft, -1, cv2.LINE_AA)
                label = _format(v * out_cubic(t - at, 0.5) if t - at < 0.5 else v, data)
                key = f"{label}|{i}"
                if key not in cache2:
                    cache2[key] = text_picture(label, round(u * 0.125), accent if i else ink, round(u * 0.42), file=file, lines=1)
                stamp(f, cache2[key], x, base - bh - u * 0.085, min(1.1, p))
            if name is not None:
                stamp(f, name, cx, base + u * 0.085, 1, 0, out_cubic(t - 0.2, 0.3))
        draw.append(compare)
    elif s.kind == "place":
        r = min(u * 0.30, room * 0.36)
        y = top + r + room * 0.03
        name = text_picture(str(data["name"]).upper(), round(u * 0.14), accent, wide, file=file, lines=1)
        lands = max(begin, 0.15) + 0.28

        def globe(f, t):
            pop = spring(t, 0.5)
            rad = r * pop
            if rad < 4:
                return
            line = faint(f, y, cx + r * 1.4, 0.45)
            wide_px = max(2, round(u * 0.007))
            cv2.circle(f, (round(cx * 16), round(y * 16)), round(rad * 16), line, wide_px * 2, cv2.LINE_AA, 4)
            for k in range(6):  # meridians turning
                a = (k / 6 * math.pi + t * 0.7) % math.pi
                cv2.ellipse(f, (round(cx * 16), round(y * 16)), (round(abs(math.cos(a)) * rad * 16), round(rad * 16)), 0, 0, 360, line, wide_px, cv2.LINE_AA, 4)
            for k in (-0.5, 0.0, 0.5):
                half = rad * math.sqrt(1 - k * k)
                cv2.line(f, (round(cx - half), round(y + k * rad)), (round(cx + half), round(y + k * rad)), line, wide_px, cv2.LINE_AA)
            for k in (0.0, 0.35):
                q = out_cubic(t - lands - k, 0.8)
                if 0 < q < 1:
                    cv2.ellipse(f, (round(cx), round(y)), (round(rad * 0.7 * q), round(rad * 0.26 * q)), 0, 0, 360, good, max(1, round(u * 0.02 * (1 - q))), cv2.LINE_AA)
            fall = min(1.0, max(0.0, (t - lands + 0.28) / 0.28))
            if fall > 0:
                py, pr = y - (1 - fall * fall) * r * 1.6, r * 0.24
                cv2.fillConvexPoly(f, np.round(np.array([(cx - pr * 0.86, py - pr * 1.55), (cx + pr * 0.86, py - pr * 1.55), (cx, py)]) * 16).astype(np.int32), good, cv2.LINE_AA, 4)
                cv2.circle(f, (round(cx * 16), round((py - pr * 2.0) * 16)), round(pr * 16), good, -1, cv2.LINE_AA, 4)
                cv2.circle(f, (round(cx * 16), round((py - pr * 2.0) * 16)), round(pr * 0.42 * 16), (20, 20, 20), -1, cv2.LINE_AA, 4)
            stamp(f, name, cx, y + r + u * 0.13, spring(t - lands + 0.1, 0.4))
            if under is not None and low - (y + r) > u * 0.34:
                caption(f, t, y + r + u * 0.29)
        draw.append(globe)


def _painter(s: Scene, w: int, h: int, *, first: bool, last: bool):
    """``paint(frame, t)`` for one scene. The content stays between 12 % and 62 % of the height (in a
    vertical video): the captions are under it."""
    _bg, _second, accent, ink = PALETTES[s.palette]
    u = min(w, h)
    tall = h > w
    cx, top, low = w / 2, h * (0.13 if tall else 0.08), h * (0.61 if tall else 0.70)
    if s.share:  # above the speaker: no captions to keep clear of, but the phone's own bar at the top
        top, low = h * 0.13, h * 0.95
    mid = (top + low) / 2
    span = s.end - s.start
    wide = round(min(w * 0.84, h * 1.1))
    display = "LuckiestGuy-Regular.ttf" if s.palette == "candy" else "Poppins-Black.ttf"
    leave = 0.0 if last else 0.16
    text = s.text if any(ord(c) > 0x24F for c in s.text) else s.text.upper()
    draw = []  # (what, ...) closures
    if s.kind in ("ring", "year", "compare", "place"):
        _new_kinds(s, draw, u=u, cx=cx, top=top, low=low, wide=wide, ink=ink, accent=accent, file=display, text=text, span=span)

    if s.kind in ("number", "chart") and "value" in s.data:
        data, size = s.data, round(u * 0.27)
        cache: dict[str, np.ndarray] = {}
        fit = text_picture(_format(data["value"], data), size, ink, wide, file=display, lines=1)
        size = min(size, round(size * wide / max(1, fit.shape[1] - 2)) if fit.shape[1] > wide * 1.3 else size)
        y = (top + u * 0.14) if s.kind == "chart" else (mid - u * 0.02)
        begin = max(0.0, min(data["at"] - 0.25, span * 0.5))
        run = 0.0 if data["year"] else min(0.8, span * 0.4)

        def number(f, t):
            if t < begin:
                return
            p = out_cubic(t - begin, run) if run else 1.0
            label = _format(data["value"] * p if p < 1 else data["value"], data)
            if label not in cache:
                cache[label] = text_picture(label, size, accent, wide, file=display, lines=1)
            hit = t - begin - run
            stamp(f, cache[label], cx, y, spring(t - begin, 0.35) * (1 + 0.12 * math.exp(-9 * hit) * math.sin(22 * hit) if hit > 0 else 1))
        draw.append(number)
        if data["unit"]:
            unit = text_picture(data["unit"].upper(), round(u * 0.085), ink, wide, file=display, lines=1)
            draw.append(lambda f, t: stamp(f, unit, cx, y + u * 0.185, out_cubic(t - begin - 0.2, 0.3), 0, out_cubic(t - begin - 0.2, 0.3)))

    if s.kind == "chart":
        up = s.data.get("up", True)
        base, bars = low - u * 0.13, 5
        bw, gap = u * 0.105, u * 0.045
        x0 = cx - (bars * bw + (bars - 1) * gap) / 2
        tallest = min(u * 0.52, base - top - (u * 0.42 if "value" in s.data else u * 0.12))
        heights = [0.22, 0.34, 0.5, 0.72, 1.0]
        heights = heights if up else heights[::-1]
        good, soft = sprites._rgb(accent), sprites._rgb(ink)

        def chart(f, t):
            pts = []
            for i, v in enumerate(heights):
                p = min(1.08, spring(t - 0.12 - 0.1 * i, 0.45, 0.2))
                bh = max(0.0, tallest * v * p)
                x = x0 + i * (bw + gap)
                hot = i == bars - 1
                if bh > 2:
                    c = good if hot else tuple(int(a * 0.55 + b * 0.45) for a, b in zip(soft, f[int(base) - 2, int(x) + 2].tolist(), strict=True))
                    cv2.rectangle(f, (round(x), round(base - bh)), (round(x + bw), round(base)), c, -1, cv2.LINE_AA)
                pts.append((x + bw / 2, base - tallest * v - u * 0.05))
            p = out_cubic(t - 0.55, 0.6)
            if p > 0:
                k = p * (bars - 1)
                line = [pts[i] for i in range(int(k) + 1)]
                if int(k) < bars - 1:
                    a, b = pts[int(k)], pts[int(k) + 1]
                    line.append((a[0] + (b[0] - a[0]) * (k % 1), a[1] + (b[1] - a[1]) * (k % 1)))
                if len(line) > 1:
                    cv2.polylines(f, [np.round(np.array(line) * 16).astype(np.int32)], False, soft, max(4, round(u * 0.013)), cv2.LINE_AA, 4)
                    (ax, ay), (bx, by) = line[-2:]
                    a, r = math.atan2(by - ay, bx - ax), u * 0.05
                    tri = [(bx + r * math.cos(a), by + r * math.sin(a))] + [(bx + r * 0.8 * math.cos(a + q), by + r * 0.8 * math.sin(a + q)) for q in (2.3, -2.3)]
                    cv2.fillConvexPoly(f, np.round(np.array(tri) * 16).astype(np.int32), soft, cv2.LINE_AA, 4)
        draw.append(chart)
        if "value" not in s.data and text:
            head = text_picture(text, round(u * 0.09), ink, wide, file=display)
            draw.append(lambda f, t: stamp(f, head, cx, top + u * 0.06, spring(t, 0.4)))
    elif s.kind == "number":
        if text:
            under = text_picture(text, round(u * 0.085), ink, wide, file=display)
            y2 = mid + u * (0.33 if s.data["unit"] else 0.24)
            draw.append(lambda f, t: stamp(f, under, cx, y2 + u * 0.05 * (1 - out_cubic(t - 0.35, 0.35)), 1, 0, out_cubic(t - 0.35, 0.35)))
        if s.icon:
            pic = _picture(s.icon, round(u * 0.24))
            draw.append(lambda f, t: stamp(f, pic, cx, mid - u * 0.32, spring(t - 0.1, 0.45), 6 * math.sin(3 * t)))
    elif s.kind == "versus":
        cw, ch = (round(w * 0.76), round(u * 0.30)) if tall else (round(w * 0.34), round(h * 0.34))
        off = (0, u * 0.235) if tall else (w * 0.2, 0)
        ca, cb = _card(cw, ch, accent, round(u * 0.05)), _card(cw, ch, ink, round(u * 0.05))
        ta = text_picture(str(s.data["a"]).upper(), round(u * 0.105), _readable_on(accent), round(cw * 0.8), file=display, lines=1)
        tb = text_picture(str(s.data["b"]).upper(), round(u * 0.105), _readable_on(ink), round(cw * 0.8), file=display, lines=1)
        vs = premultiplied(_badge("VS", round(u * 0.17), display))
        tb_at = min(max(0.25, s.data.get("at_b", 0.5) - 0.1), span * 0.5)

        def versus(f, t):
            xa, xb = w * 0.9 * (1 - spring(t, 0.5, 0.15)), w * 0.9 * (1 - spring(t - tb_at, 0.5, 0.15))
            for p, x in ((ca, cx - off[0] - xa), (ta, cx - off[0] - xa)):
                stamp(f, p, x, mid - off[1], 1, -2)
            if t > tb_at:
                for p, x in ((cb, cx + off[0] + xb), (tb, cx + off[0] + xb)):
                    stamp(f, p, x, mid + off[1], 1, 2)
            stamp(f, vs, cx, mid, spring(t - tb_at - 0.2, 0.4), 10 * math.sin(5 * t) * math.exp(-t))
        draw.append(versus)
    elif s.kind == "list":
        items = s.data["items"]
        row = min((low - top) / len(items), u * 0.2)
        y0 = mid - row * (len(items) - 1) / 2
        tick = premultiplied(_badge("check", round(u * 0.11), display, accent))
        pics = [text_picture(str(x), round(u * 0.078), ink, round(wide * 0.78), file=display, lines=1) for x, _ in items]
        inks = [np.nonzero(p[..., 3].max(0) > 20)[0] for p in pics]

        def checklist(f, t):
            for i, ((_x, at), p) in enumerate(zip(items, pics, strict=True)):
                k = t - min(max(0.0, at - 0.1), span - 0.5)
                if k <= 0:
                    continue
                y = y0 + i * row
                stamp(f, tick, cx - wide / 2 + u * 0.05, y, spring(k, 0.4))
                left = cx - wide / 2 + u * 0.14 - (inks[i][0] if len(inks[i]) else 0)
                stamp(f, p, left + p.shape[1] / 2 + u * 0.12 * (1 - out_cubic(k, 0.35)), y, 1, 0, out_cubic(k, 0.3))
        draw.append(checklist)
    elif s.kind == "question":
        mark = text_picture("?", round(u * 0.62), accent, wide, file=display, lines=1)
        words = text_picture(text, round(u * 0.095), ink, wide, file=display)
        draw.append(lambda f, t: stamp(f, mark, cx, mid - u * 0.12, spring(t, 0.5), 12 * math.sin(3.2 * t) * math.exp(-0.5 * t) + 2 * math.sin(2 * t)))
        draw.append(lambda f, t: stamp(f, words, cx, mid + u * 0.30, spring(t - 0.25, 0.4)))
    elif s.kind == "icon" and s.icon:
        pic = _picture(s.icon, round(u * 0.50))
        words = text_picture(text, round(u * 0.105), ink, wide, file=display)
        ring = sprites._rgb(accent)

        def icon(f, t):
            for k in (0.12, 0.3):
                p = out_cubic(t - k, 0.7)
                if 0 < p < 1:
                    cv2.circle(f, (round(cx), round(mid - u * 0.14)), round(u * (0.18 + 0.3 * p)), ring, max(1, round(u * 0.03 * (1 - p))), cv2.LINE_AA)
            stamp(f, pic, cx, mid - u * 0.14 + u * 0.012 * math.sin(3 * t), spring(t, 0.5), 5 * math.sin(2.4 * t))
            stamp(f, words, cx, mid + u * 0.26, spring(t - 0.18, 0.4))
        draw.append(icon)
    if s.kind == "quote" or not draw:  # moving type: the key words land one after another
        shown = text.split()[:5] or [""]
        size = round(min(u * 0.19, (low - top) / len(shown) / 1.15))
        row = size * 1.12
        y0 = mid - row * (len(shown) - 1) / 2
        big = max(range(len(shown)), key=lambda i: len(shown[i]))
        pics = [text_picture(x, size, "#111111" if i == big else ink, wide, file=display, lines=1) for i, x in enumerate(shown)]
        inks = [np.nonzero(p[..., 3].max(0) > 20)[0] for p in pics]
        bar = _card(round((inks[big][-1] - inks[big][0] if len(inks[big]) else wide) + size * 0.5), round(size * 1.02), accent, round(size * 0.16))
        pace = min(0.28, span * 0.55 / len(shown))

        def quote(f, t):
            for i, p in enumerate(pics):
                k = t - i * pace
                if k <= 0:
                    continue
                side = (-1) ** i * w * 0.35 * (1 - out_cubic(k, 0.32))
                if i == big:
                    stamp(f, bar, cx + side, y0 + i * row, 1, -2)
                stamp(f, p, cx + side, y0 + i * row, 1, -2 if i == big else 0, min(1.0, k / 0.12))
        draw.append(quote)

    def paint(f, t):
        for d in draw:
            d(f, t)
        # scenes push each other out: the last frames slide up fast, the next one starts on its own
        gone = in_cubic(t - (span - leave), leave) if leave else 0.0
        if gone > 0:
            shift = round(h * 0.12 * gone)
            if shift:
                f[:-shift] = f[shift:].copy()
    return paint


def _badge(what: str, size: int, file: str, colour: str = "#E5383B") -> Image.Image:
    s = size * 3
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((s * 0.04, s * 0.04, s * 0.96, s * 0.96), fill=colour, outline="#FFFFFF" if what == "VS" else None, width=round(s * 0.05))
    if what == "check":
        d.line([(s * 0.28, s * 0.52), (s * 0.44, s * 0.68), (s * 0.73, s * 0.35)], fill="#111111", width=round(s * 0.1), joint="curve")
    else:
        d.text((s / 2, s / 2), what, font=sprites.font(file, round(s * 0.4)), fill="#FFFFFF", anchor="mm")
    return im.resize((size, size), Image.LANCZOS)


def draw(scenes: list[Scene], work: Path, *, width: int, height: int, fps: float, cancelled=None) -> list[dict]:
    """The scenes as B-roll items ({start, end, path, source_offset_s, kind: "scene"}). One that cannot be
    drawn is left out (the speaker stays on screen there)."""
    if not scenes:
        return []
    work.mkdir(parents=True, exist_ok=True)
    backdrops: dict[int, tuple[int, object]] = {}
    for s in scenes:
        rows = round(height * s.share / 2) * 2 if s.share else height
        backdrops.setdefault(rows, (rows, _backdrop(width, rows, s.palette)))

    def one(n: int) -> dict | None:
        s, path = scenes[n], work / f"scene{n}.mkv"
        try:
            joined = n + 1 < len(scenes) and abs(scenes[n + 1].start - s.end) < 0.05
            rows, backdrop = backdrops[round(height * s.share / 2) * 2 if s.share else height]
            paint = _painter(s, width, rows, first=n == 0, last=not joined or bool(s.share))
            proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{width}x{rows}", "-r", f"{fps:g}",
                                     "-i", "-", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-threads", "2", "-pix_fmt", "yuv420p", str(path)],
                                    stdin=subprocess.PIPE, stderr=subprocess.PIPE)
            try:
                for k in range(math.ceil((s.end - s.start) * fps) + 3):  # a little longer than its place
                    if cancelled is not None and k % 10 == 0 and cancelled():
                        raise RuntimeError("cancelled")
                    t = k / fps
                    frame = backdrop(s.start + t)
                    paint(frame, min(t, s.end - s.start - 1e-3))
                    proc.stdin.write(frame.tobytes())
                proc.stdin.close()
                err = proc.stderr.read()
                if proc.wait(timeout=120):
                    raise RuntimeError(err.decode("utf-8", "replace")[-300:])
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()
                proc.stderr.close()
            return {"start": s.start, "end": s.end, "path": str(path), "source_offset_s": 0.0, "kind": "scene", "scene": s.kind, "query": s.text,
                    **({"share": rows / height} if s.share else {})}
        except Exception as exc:  # noqa: BLE001 - the Short goes on without this scene
            log.warning("The animated scene %d (%s) could not be drawn: %s", n, s.kind, exc)
            return None
    from . import machine

    workers = max(1, min(4, machine.profile().cores // 2))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        return [r for r in pool.map(one, range(len(scenes))) if r]
