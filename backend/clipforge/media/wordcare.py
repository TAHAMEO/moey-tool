"""The words of a video after they were heard (0.9.0): what the owner corrected, the names they gave, and swear words.

Everything that reads a transcript goes through ``care`` (handlers.media_jobs.load_words), so a word corrected once is
right in the captions, the titles, the search and every clip of that video. What was heard is never overwritten: the
corrections are kept beside it (``Source.word_fixes``) and can be taken back.
"""

from __future__ import annotations

import functools
import re
import unicodedata
from difflib import SequenceMatcher

#: Punctuation that belongs to the sentence, not to the word.
_EDGE = r"[\s\"'“”‘’«»()\[\]{}.,!?;:…।۔؟،؛—–-]*"
_CORE = re.compile(rf"^({_EDGE})(.*?)({_EDGE})$", re.DOTALL)
#: How far apart (seconds) a stored correction and a word may be to be the same word.
SAME_WORD_S = 0.06


def core(text: str) -> tuple[str, str, str]:
    """(what stands before, the word, what stands after): ``"Khan,"`` -> ``("", "Khan", ",")``."""
    m = _CORE.match(text or "")
    return (m.group(1), m.group(2), m.group(3)) if m else ("", text or "", "")


def key(text: str) -> str:
    """How two spellings of one word are compared: no punctuation, no capitals, no accents of the encoding."""
    return unicodedata.normalize("NFKC", core(text)[1]).casefold()


# ------------------------------------------------------------------ one word that came in two pieces
_ENDED = re.compile(r"[.!?…۔؟।॥]['\"”’»)]*$")


def join_split(words: list[dict]) -> list[dict]:
    """``$40`` ``,000`` is one word, and so are ``3`` ``.5``, ``20`` ``%`` and ``it`` ``'s`` (the speech model writes them apart)."""
    out: list[dict] = []
    for w in words:
        text = str(w.get("text", ""))
        said = out[-1] if out else None
        if said and w["start"] - said["end"] < 0.35 and (
                re.fullmatch(r"[.,!?;:।؟۔،…]+", text) or
                (re.match(r"[.,:]\d", text) and re.search(r"\d$", said["text"])) or
                (re.match(r"[%°₹$€£](\W|$)", text) and re.search(r"\d$", said["text"])) or
                (re.match(r"['’](s|re|ve|ll|d|m|t)\b", text, re.IGNORECASE) and re.search(r"\w$", said["text"]))):
            out[-1] = {**said, "text": said["text"] + text, "end": w["end"],
                       "conf": min(float(said.get("conf", 1.0)), float(w.get("conf", 1.0)))}
            continue
        out.append(w)
    return out


# ------------------------------------------------------------------ what the owner corrected
def apply_fixes(words: list[dict], fixes: list[dict] | None) -> list[dict]:
    """The words with the owner's corrections: ``{"at": seconds, "was": text, "now": text}``. ``now`` empty: not in the
    captions. A correction stays with its word when the times moved a little (the video was listened to again)."""
    if not fixes:
        return words
    out = [dict(w) for w in words]
    starts = [float(w["start"]) for w in out]
    for fix in fixes:
        at, was = float(fix.get("at", -1)), key(str(fix.get("was", "")))
        near = [i for i, s in enumerate(starts) if abs(s - at) <= 1.0]
        near.sort(key=lambda i: (abs(starts[i] - at) > SAME_WORD_S, key(out[i].get("heard") or out[i]["text"]) != was, abs(starts[i] - at)))
        hit = next((i for i in near if key(out[i].get("heard") or out[i]["text"]) == was), None)
        if hit is None and near and abs(starts[near[0]] - at) <= SAME_WORD_S:
            hit = near[0]
        if hit is None:
            continue
        out[hit]["heard"] = out[hit].get("heard") or out[hit]["text"]
        out[hit]["text"] = str(fix.get("now", "")).strip()
        out[hit]["conf"], out[hit]["fixed"] = 1.0, True
        if out[hit]["text"]:
            out[hit].pop("filler", None)
    return [w for w in out if w["text"]]


def with_edges(was: str, now: str) -> str:
    """``now`` with the punctuation ``was`` had, unless the owner wrote their own."""
    before, _, after = core(was)
    a, middle, b = core(now)
    if not middle:
        return ""
    return (a or before) + middle + (b or after)


def same_words(words: list[dict], text: str) -> list[int]:
    """Where else the same word is said."""
    wanted = key(text)
    return [i for i, w in enumerate(words) if wanted and key(w["text"]) == wanted]


# ------------------------------------------------------------------ the owner's names
@functools.lru_cache(maxsize=4)
def _known(language: str = "en"):
    try:
        from spellchecker import SpellChecker

        return SpellChecker(language=language)
    except Exception:  # noqa: BLE001 - without the word list only exact spellings are changed
        return None


def is_common(word: str) -> bool:
    """An everyday English word (``can``, ``mark``): never turned into a name by itself."""
    w = key(word)
    checker = _known()
    return bool(w) and (len(w) < 3 or (checker is not None and w in checker))


_SOUND = ((r"ph", "f"), (r"gh", "g"), (r"kh", "k"), (r"ck", "k"), (r"q", "k"), (r"x", "ks"), (r"c(?=[eiy])", "s"), (r"c", "k"), (r"z", "s"),
          (r"w", "v"), (r"j", "g"), (r"dh", "d"), (r"th", "t"), (r"bh", "b"), (r"ee|ea|ie|y", "i"), (r"oo|ou", "u"), (r"aa|ah", "a"))


def sound(word: str) -> str:
    """A rough spelling by sound, so ``Waleed``, ``Walid`` and ``Valeed`` are close."""
    w = re.sub(r"[^a-z]", "", key(word))
    for a, b in _SOUND:
        w = re.sub(a, b, w)
    return re.sub(r"(.)\1+", r"\1", w)


def like(heard: str, name: str) -> bool:
    """Whether ``heard`` is ``name`` written wrong. Only for Latin letters and longer names: short ones look like other words."""
    a, b = key(heard), key(name)
    if a == b:
        return True
    if len(b) < 5 or len(a) < 4 or not re.fullmatch(r"[a-z'’.-]+", a) or not re.fullmatch(r"[a-z'’.-]+", b) or is_common(a):
        return False
    same = SequenceMatcher(None, a, b).ratio()
    return same >= 0.84 or (same >= 0.66 and SequenceMatcher(None, sound(a), sound(b)).ratio() >= 0.92)


def _names(entries: list[dict]) -> list[tuple[str, list[list[str]]]]:
    """(the right spelling, the ways it is heard: each a list of words)."""
    out = []
    for e in entries:
        word = " ".join(str(e.get("word", "")).split())
        if word:
            out.append((word, [[key(p) for p in h.split()] for h in {word, *map(str, e.get("heard") or [])} if h.strip()]))
    # longer ones first: "Sara Khan" before "Khan"
    return sorted(out, key=lambda x: -max(len(h) for h in x[1]))


def apply_names(words: list[dict], entries: list[dict] | None) -> list[dict]:
    """Every name from the owner's word list spelled their way: exactly as heard before, or nearly the same."""
    names = _names(entries or [])
    if not names or not words:
        return words
    keys = [key(w["text"]) for w in words]
    out: list[dict] = []
    i = 0
    while i < len(words):
        w = words[i]
        done = False
        if not w.get("fixed"):
            for word, ways in names:
                n = next((len(h) for h in sorted(ways, key=len, reverse=True) if keys[i:i + len(h)] == h), 0)
                if not n:
                    parts = word.split()
                    if len(parts) <= len(words) - i and all(like(words[i + k]["text"], p) for k, p in enumerate(parts)):
                        n = len(parts)
                if n and not any(x.get("fixed") for x in words[i:i + n]):
                    before, last = core(words[i]["text"])[0], core(words[i + n - 1]["text"])[2]
                    heard = " ".join(x["text"] for x in words[i:i + n])
                    ending = re.search(r"['’]s$", core(words[i + n - 1]["text"])[1])
                    text = before + word + (ending.group(0) if ending and not word.lower().endswith("s") else "") + last
                    parts = text.split()
                    span = words[i:i + n]
                    if len(parts) == n:       # word for word: every one keeps its own time
                        out += [{**x, "text": p, **({"heard": x["text"], "conf": 1.0} if p != x["text"] else {})}
                                for x, p in zip(span, parts, strict=True)]
                    else:
                        out.append({**span[0], "text": text, "end": span[-1]["end"], "conf": 1.0, "heard": heard})
                    i += n
                    done = True
                    break
        if not done:
            out.append(w)
            i += 1
    return out


def hint(entries: list[dict] | None, *, limit: int = 40) -> str:
    """The names as a hint for the speech model (it then hears them right the first time)."""
    return ", ".join(dict.fromkeys(" ".join(str(e.get("word", "")).split()) for e in (entries or [])[:limit] if e.get("word")))


# ------------------------------------------------------------------ swear words
#: Strong ones only, by how they begin (``fuck`` also finds ``fucking``) or whole. Words that also mean something harmless
#: ("ass" inside "class", "cock" in "cockpit") are only found whole, and mild ones (damn, hell) are left alone.
_BEGINS = ("fuck", "motherfuck", "shit", "bullshit", "bitch", "asshole", "dickhead", "cunt", "nigg", "faggot", "whore", "slut", "bastard",
           "wank", "bollock", "madarch", "madarc", "maderch", "behench", "bhench", "bhenc", "bhainch", "bahench", "chutiy", "chutiya", "chootiy", "gaandu",
           "gandu", "bhosdi", "bhosad", "bhosri", "lavde", "lawde", "lauda", "lawda", "laude", "randi", "haramzad", "haraamzad", "harami", "haraami",
           "kutiya", "chudai", "chodu", "मादरच", "बहनच", "भैंच", "भेंच", "बहेनच", "चूतिय", "चुतिय", "गांडू", "गाण्डू", "भोसड", "भोसडी", "लौड", "लंड", "रंडी",
           "हरामज", "हरामी", "कुतिया", "मादरचोद", "مادرچ", "بہنچ", "بھینچ", "بہن چ", "چوتی", "گانڈو", "بھوسڑ", "لوڑ", "رنڈی", "حرامز", "حرامی", "کتیا")
_WHOLE = ("ass", "asses", "dick", "dicks", "cock", "cocks", "pussy", "pussies", "prick", "pricks", "twat", "mf", "mfs", "wtf", "stfu", "bsdk", "bc", "mc",
          "gand", "gaand", "chut", "choot", "chod", "lund", "lodu", "गांड", "चूत", "लंड", "گانڈ", "چوت", "لنڈ")
#: "MC" and "BC" are also a presenter and a date: only a swear word in a sentence of Hindi or Urdu.
_ONLY_HINDI = ("mc", "bc", "chut", "gand", "chod")
#: Harmless words that begin the same.
_FINE = ("shitake", "shiitake", "harami's", "randint", "random", "randii", "scunthorpe", "wankel", "laudable", "laudanum", "laudatory", "bastardo")


def is_rude(word: str, *, hindi: bool = False, extra: tuple[str, ...] = (), fine: tuple[str, ...] = ()) -> bool:
    k = key(word).replace("*", "")
    if not k or k in _FINE or k in fine:
        return False
    if k in extra:
        return True
    if k in _WHOLE:
        return hindi or k not in _ONLY_HINDI
    return any(k.startswith(b) for b in _BEGINS)


def masked(word: str) -> str:
    """``fucking,`` -> ``f***,``: the first letter stays, so everybody knows a word was there."""
    before, middle, after = core(word)
    if not middle:
        return word
    first = middle[0]
    for ch in middle[1:]:                      # a Hindi letter keeps its vowel sign
        if unicodedata.category(ch) not in ("Mn", "Mc"):
            break
        first += ch
    return f"{before}{first}***{after}"


def _speaks_hindi(words: list[dict], i: int) -> bool:
    near = " ".join(w["text"] for w in words[max(0, i - 8):i + 9])
    if re.search(r"[ऀ-ॿ؀-ۿ]", near):
        return True
    return len(re.findall(r"\b(hai|nahi|nahin|kya|kyun|tha|thi|mein|hum|tum|yaar|bhai|ki|ka|ke|ko|se|aur|bhi|woh|yeh|toh)\b", near.lower())) >= 2


def cover(words: list[dict], how: str, *, extra: list[str] | None = None, fine: list[str] | None = None) -> list[dict]:
    """``how``: "off", "text" (written with stars) or "beep" (with stars, and marked so the sound is covered too)."""
    if how not in ("text", "beep"):
        return words
    more, less = tuple(key(x) for x in extra or [] if x.strip()), tuple(key(x) for x in fine or [] if x.strip())
    out = []
    for i, w in enumerate(words):
        # what was heard is asked, not only what is written: a correction from "duck" to "f***" is covered as well
        if any(is_rude(t, hindi=_speaks_hindi(words, i), extra=more, fine=less) for t in (w["text"], w.get("said_as") or w["text"])):
            w = {**w, "text": masked(w["text"]) if "***" not in w["text"] else w["text"], "rude": how == "beep", "said_as": w["text"]}
        out.append(w)
    return out


def beeps(words: list[dict], keep: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Where the sound is covered, on the finished clip's time. A little is added on both sides: the hard sound a word
    begins with is often a moment before the time the speech model gives."""
    out: list[tuple[float, float]] = []
    offset = 0.0
    for a, b in keep:
        for w in words:
            if w.get("rude") and w["end"] > a and w["start"] < b:
                s, e = max(a, w["start"] - 0.06), min(b, max(w["end"], w["start"] + 0.18) + 0.04)
                out.append((round(offset + s - a, 3), round(offset + e - a, 3)))
        offset += b - a
    out.sort()
    merged: list[tuple[float, float]] = []
    for s, e in out:
        if merged and s <= merged[-1][1] + 0.05:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


# ------------------------------------------------------------------ a word far away from its sentence
#: a sentence with a hole this long after its first word or two: the speech model put them where nobody speaks yet
FAR_S = 2.5


def together(words: list[dict]) -> list[dict]:
    """0.9.0: "With … (15 seconds of laughing) … us, me and the Roots tonight": the first word stood at the end of the sentence
    before, so a clip began with 15 seconds in which nobody spoke. It moves to the words it was said with."""
    out: list[dict] | None = None
    for i in range(len(words) - 1):
        now = out or words
        if now[i + 1]["start"] - now[i]["end"] < FAR_S or _ENDED.search(str(now[i]["text"]).strip()):
            continue
        first = i
        while first > 0 and i - first < 2 and not _ENDED.search(str(now[first - 1]["text"]).strip()):
            first -= 1
        if first > 0 and not _ENDED.search(str(now[first - 1]["text"]).strip()):
            continue  # in the middle of a sentence: a real pause for thought
        if i - first > 1 or first == 0 and i > 1:
            continue
        out = list(now)
        at = now[i + 1]["start"]
        for k in range(i, first - 1, -1):
            long = min(0.6, max(0.08, now[k]["end"] - now[k]["start"]))
            out[k] = {**now[k], "start": round(max(0.0, at - long), 3), "end": round(at, 3)}
            at = out[k]["start"]
    return out or words


# ------------------------------------------------------------------ all of it
def care(words: list[dict], *, fixes: list[dict] | None = None, names: list[dict] | None = None, clean: str = "off",
         extra: list[str] | None = None, fine: list[str] | None = None) -> list[dict]:
    return cover(apply_names(apply_fixes(together(join_split(words)), fixes), names), clean, extra=extra, fine=fine)


def replace_in_text(text: str, was: str, now: str) -> str:
    """A corrected word in a title or a post: the whole word only, with its capitals."""
    a, b = core(was)[1], core(now)[1]
    if not text or not a or key(a) == key(b) and a == b:
        return text

    def swap(m: re.Match) -> str:
        return b.upper() if m.group(0).isupper() and len(a) > 1 else b

    return re.sub(rf"(?<!\w){re.escape(a)}(?!\w)", swap, text, flags=re.IGNORECASE)
