"""Failed takes in spoken words (0.9.0): a sentence begun again, a sentence said twice, "sorry, let me start again".

Only what was replaced is taken out: the first try goes, the good one stays. A repeat that is meant ("never give up. Never
give up.", "we will fight on the beaches, we will fight on the landing grounds") is left alone: it says something new, or it
is short.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

from . import wordcare

#: The second try starts at most this long after the first one began.
WITHIN_S = 25.0
#: A whole sentence said again: at least this many words, this alike, with a breath between them.
SAME_WORDS, SAME, BREATH_S = 5, 0.84, 0.45
#: Never more than this share of a clip (short stretches may be mostly tries).
MOST, MOST_SHORT, SHORT_S = 0.5, 0.8, 40.0

#: Said to the person who edits, not to the viewers. Each must stand on its own (a pause or a comma around it).
CUES = [tuple(wordcare.key(w) for w in c.split()) for c in (
    "let me start over", "let me start again", "let me start that again", "let me start this again", "let me redo that", "let me do that again",
    "let me try that again", "sorry let me start again", "sorry let me start over", "sorry let me try again", "sorry again", "cut that out", "cut this out", "edit that out",
    "please cut that", "cut that part", "scratch that", "strike that", "can we cut that", "we'll cut that", "we can cut that",
    "phir se bolta hoon", "phir se bolti hoon", "phir se bolta hun", "phir se bolti hun", "dobara bolta hoon", "dobara bolti hoon", "phir se shuru karta hoon", "phir se shuru karti hoon", "isko kaat dena", "ye kaat dena",
    "फिर से बोलता हूं", "फिर से बोलती हूं", "फिर से बोलता हूँ", "फिर से बोलती हूँ", "दोबारा बोलता हूं", "दोबारा बोलती हूं", "दोबारा बोलता हूँ", "दोबारा बोलती हूँ",
    "फिर से शुरू करता हूं", "फिर से शुरू करती हूं", "फिर से शुरू करता हूँ", "फिर से शुरू करती हूँ", "सॉरी फिर से", "इसको काट देना", "ये काट देना", "इसे काट देना",
    "دوبارہ بولتا ہوں", "دوبارہ بولتی ہوں", "پھر سے بولتا ہوں", "پھر سے بولتی ہوں", "پھر سے شروع کرتا ہوں", "پھر سے شروع کرتی ہوں", "اسے کاٹ دینا", "اس کو کاٹ دینا")]
CUES.sort(key=len, reverse=True)
_STOP = re.compile(r"[.!?؟।۔]+[\"'”’)]*$")
_SOFT = re.compile(r"[,;:،—…-]+$|\.\.\.$")


def _alone(words: list[dict], i: int, j: int) -> bool:
    """Do the words i..j-1 stand on their own?"""
    before = i == 0 or _STOP.search(words[i - 1]["text"]) or _SOFT.search(words[i - 1]["text"]) or words[i]["start"] - words[i - 1]["end"] >= 0.35
    after = j >= len(words) or _STOP.search(words[j - 1]["text"]) or _SOFT.search(words[j - 1]["text"]) or words[j]["start"] - words[j - 1]["end"] >= 0.35
    return bool(before and after)


def _sentence_start(words: list[dict], i: int) -> int:
    """Where the sentence that ends just before word i begins."""
    k = i - 1
    while k > 0 and not _STOP.search(words[k - 1]["text"]):
        if words[i - 1]["end"] - words[k]["start"] > WITHIN_S:
            break
        k -= 1
    return max(0, k)


def find(words: list[dict], start: float = 0.0, end: float = float("inf")) -> list[dict]:
    """The failed takes between ``start`` and ``end``: [{"start", "end", "why", "text"}], in order, never overlapping."""
    words = [w for w in words if w["start"] >= start - 0.02 and w["end"] <= end + 0.02 and str(w.get("text", "")).strip()]
    keys = [wordcare.key(w["text"]) for w in words]
    cuts: list[tuple[int, int, str]] = []  # word i up to (not with) word j
    i = 0
    while i < len(words):
        cue = next((c for c in CUES if tuple(keys[i:i + len(c)]) == c), None)
        if cue and _alone(words, i, i + len(cue)):
            j = i + len(cue)
            first = _sentence_start(words, i) if i else 0
            for back in range(max(0, i - 80), i):  # does what comes next repeat something said before?
                if words[i]["start"] - words[back]["start"] <= 45 and len(keys[j:j + 3]) == 3 and keys[back:back + 3] == keys[j:j + 3]:
                    first = back
                    break
            cuts.append((first, j, "said again after a slip"))
            i = j
            continue
        hit = None
        for j in range(i + 3, min(len(words), i + 60)):
            if words[j]["start"] - words[i]["start"] > WITHIN_S:
                break
            if keys[j:j + 3] != keys[i:i + 3] or len(keys[j:j + 3]) < 3:
                continue
            tried, then = keys[i:j], keys[j:j + (j - i)]
            if len(set(tried)) < 3:
                break  # "no, no, no, no"
            same = next((n for n, (a, b) in enumerate(zip(tried, then, strict=False)) if a != b), min(len(tried), len(then)))
            last = words[j - 1]["text"]
            ended, soft = bool(_STOP.search(last)) and not last.endswith("..."), bool(_SOFT.search(last))
            broke_off = not ended and (same == len(tried) or (
                same == len(tried) - 1 and not soft and (then + [""])[same].startswith(tried[-1][:3]) and len(tried[-1]) >= 2) or
                (same >= 3 and same == len(tried) - 1 and last.endswith(("-", "—", "…", "..."))))
            if broke_off and any(_STOP.search(w["text"]) and not w["text"].endswith(("...", "…")) for w in words[i:j - 1]):
                broke_off = False  # "I'm right, you're wrong, shut up. No, I'm right …": whole sentences, said again on purpose
            twice = ended and len(tried) >= SAME_WORDS and len(then) >= len(tried) - 2 and words[j]["start"] - words[j - 1]["end"] >= BREATH_S \
                and SequenceMatcher(None, tried, then).ratio() >= SAME
            if broke_off or twice:
                hit = (i, j, "begun again" if broke_off else "said twice")
            break
        if hit:
            cuts.append(hit)
            i = hit[1]
        else:
            i += 1
    out: list[dict] = []
    for i, j, why in cuts:
        a = words[i]["start"]
        b = words[j]["start"] if j < len(words) else words[-1]["end"]
        a = max(a, out[-1]["end"]) if out else a
        if b - a < 0.25:
            continue
        # a little air stays before the good take
        gap = b - words[j - 1]["end"]
        out.append({"start": round(a - min(0.05, max(0.0, a - (words[i - 1]["end"] if i else a)) / 2), 3), "end": round(b - min(0.08, max(0.0, gap) / 2), 3),
                    "why": why, "text": " ".join(w["text"] for w in words[i:j])[:200]})
    whole = (words[-1]["end"] - words[0]["start"]) if words else 0.0
    if whole and sum(c["end"] - c["start"] for c in out) > (MOST if whole > SHORT_S else MOST_SHORT) * whole:
        return []
    return out
