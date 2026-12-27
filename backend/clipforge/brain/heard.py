"""0.8.6: Hindi commands the ears spelled a little wrong. "पिछे का सोर हताओ" was "पीछे का शोर हटाओ", "शेदिल खलो" was "शेड्यूल खोलो".

Only for what was spoken, and only when the sentence as it was written down means nothing to CLIPFORGE: every word it doesn't know is
put next to the command words that sound most like it, and the nearest sentence that is a command is taken. What stays without a
meaning is left exactly as it was heard."""

from __future__ import annotations

import heapq
import itertools
import re
import unicodedata
from functools import lru_cache

from . import controls, leftoff

#: how far a word may be from the one that was meant (0 the same, 1 nothing in common), and a whole sentence (the sum)
FAR, FAR_ALL = 0.28, 0.75
#: words of the questions about the work (brain/leftoff.py), beside those of the settings
_ALSO = "कौन सा|कौन सी|कौनसा|काम|बाक़ी|बाकी|पिछली|पिछला|बार|रुके|थे|कहाँ|हम|छोड़ा|अधूरा|क्या|कर|रहे|कल|तक|पहुँचा|पोस्ट|नीचे|ऊपर|बीच में"

#: 0.8.8: words people use about their videos that are no setting: "व्यूज़ नहीं आ रहे" was mended into "वूश …" and switched the sounds off
_THEIRS = ["व्यूज़", "व्यूज", "व्यू", "वियुज", "व्युज", "लाइक्स", "लाइक", "सब्सक्राइबर", "फ़ॉलोअर्स", "इंस्टाग्राम", "इस्टाग्राम", "यूट्यूब", "टिकटॉक", "फ़ेसबुक", "इंटरनेट", "डॉक्टर", "डाक्टर", "पैसे", "पासी", "मॉडल", "क्यो", "आरहे", "आरहा", "आरही"]
#: a question about how or why is no order for a setting
_ASKS = re.compile(r"(?<![\u0900-\u097f])(क्य[ोू][ँं]?|कैस[ािीे]|कितन[ािीे])(?![\u0900-\u097f])")

#: "जाऊँगा", "करेंगे": what somebody will do is no command
_FUTURE = re.compile(r"(?:[ूऊ][ँं]ग|[ेए]ंग|[ेए]ग)[ाेी]$")

#: "थीक करो", "फीख करो" was "ठीक करो"
_FINE = re.compile(r"(?<![\u0900-\u097f])[थफठ]ी[कख](?![\u0900-\u097f])")

#: "रख हो" was "रखो"
_SPLIT = re.compile(r"(रख|कर|बोल|खोल|लगा|हटा)\s+हो(?![\u0900-\u097f])")

_KINDS = {}
for _n, _group in enumerate(("कखगघक़ख़ग़", "चछजझज़", "टठडढतथदध", "पफबभफ़", "शषस", "रलळड़ढ़", "नणमङञंँ", "यव")):
    for _c in _group:
        _KINDS.setdefault(_c, _n)
_KINDS.pop("\u093c", None)  # the dot under a letter
_VOICED = set("गघजझडढदधबभ")
_VOWEL = {"अ": "a", "आ": "a", "ा": "a", "इ": "i", "ई": "i", "ि": "i", "ी": "i", "ए": "e", "ऐ": "e", "े": "e", "ै": "e", "ऍ": "e", "ॅ": "e",
          "उ": "u", "ऊ": "u", "ु": "u", "ू": "u", "ओ": "o", "औ": "o", "ो": "o", "ौ": "o", "ऑ": "o", "ॉ": "o"}


@lru_cache(maxsize=8192)
def _phones(word: str) -> tuple[str, ...]:
    """The sounds of a word: a letter for each consonant and each written vowel; how hard, breathed or long it is doesn't count."""
    out: list[str] = []
    for c in unicodedata.normalize("NFD", word):
        if c in _VOWEL:
            out.append(_VOWEL[c])
        elif c in _KINDS or c == "ह":
            out.append(c)
    return tuple(out)


def _change(a: str, b: str) -> float:
    if a == b:
        return 0.0
    vowels = (a in "aieou") + (b in "aieou")
    if vowels == 2:
        return 0.2 if {a, b} in ({"i", "e"}, {"u", "o"}) else 0.45
    if vowels == 1:
        return 1.3
    if {a, b} <= {"ज", "स", "श"}:
        return 0.3 if "ज" in (a, b) else 0.1  # आवाज़, आवास
    if a in _KINDS and _KINDS[a] == _KINDS.get(b):
        return 0.15 if (a in _VOICED) == (b in _VOICED) else 0.4
    return 1.0


def _lost(a: str) -> float:
    return 0.35 if a in "aieou" else 0.45 if a in "हंँयव" else 0.9


def far(a: str, b: str) -> float:
    """How different two words sound: 0 the same, about 1 nothing in common."""
    one, two = _phones(a), _phones(b)
    if not one or not two:
        return 1.0
    row = [0.0]
    for y in two:
        row.append(row[-1] + _lost(y))
    for x in one:
        new = [row[0] + _lost(x)]
        for j, y in enumerate(two, 1):
            new.append(min(row[j - 1] + _change(x, y), row[j] + _lost(x), new[j - 1] + _lost(y)))
        row = new
    return row[-1] / max(len(one), len(two))


@lru_cache(maxsize=1)
def _words() -> tuple[str, ...]:
    found = dict.fromkeys(w for line in controls._LEX.values() for w in line.split() if "\u0900" <= w[0] <= "\u097f")
    return tuple(found | dict.fromkeys(_ALSO.split("|")))


@lru_cache(maxsize=1)
def _known() -> frozenset[str]:
    from ..speech import hinglish

    return frozenset(unicodedata.normalize("NFC", w) for w in (*_words(), *_THEIRS, *hinglish._WORDS, *controls._SMALL, *controls._NUMBERS))


@lru_cache(maxsize=2048)
def _near(word: str) -> tuple[tuple[float, str], ...]:
    most = FAR if len(_phones(word)) >= 3 else 0.15
    if len(_phones(word)) < 2 or _FUTURE.search(word):
        return ()
    return tuple(heapq.nsmallest(4, {(round(d, 3), w) for w in _words() if len(_phones(w)) >= 2 and (d := far(word, w)) <= most}))


def understood(text: str) -> bool:
    """A command or a question about the work, by the rules alone."""
    from . import orders

    return bool(controls.power(text) or controls.wishes(text)[0] or controls.page(text) or leftoff.asked(text) or orders.read_all(text)[0])


def mend(text: str) -> str:
    """The command that was most likely said, or ``text`` as it is."""
    from . import knows, smalltalk

    text = _FINE.sub("ठीक", text or "")
    said, text = text, _SPLIT.sub(r"\1ो", text)
    parts = re.findall(r"[\u0900-\u097f]+|[^\u0900-\u097f]+", unicodedata.normalize("NFC", text))
    spots = [i for i, p in enumerate(parts) if "\u0900" <= p[0] <= "\u097f"]
    if not spots or len(spots) > 9 or understood(text) or knows.answer(text, hindi=True):
        return text if spots else said
    limit = 0.2 if smalltalk.topic_of(text) else FAR_ALL  # it is talk already: only for a sentence that sounds the same
    choices = [[(0.0, parts[i])] if parts[i] in _known() else [*_near(parts[i]), (0.3, parts[i])] for i in spots]
    if all(len(c) == 1 for c in choices):
        return said
    about = controls._statement(text)  # "मेरी अम्मी की तबीयत ठीक नहीं है" tells something: no setting is meant
    asks = _ASKS.search(text)
    tried = sorted(((sum(c for c, _ in pick), pick) for pick in itertools.islice(itertools.product(*choices), 600)), key=lambda x: x[0])
    for cost, pick in tried[:60]:
        if cost > limit:
            break
        for i, (_c, word) in zip(spots, pick, strict=True):
            parts[i] = word
        line = "".join(parts)
        if understood(line) and not ((about or asks) and not controls.power(line) and not leftoff.asked(line)):
            return line
    return said
