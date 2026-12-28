"""Translation without an AI model and without the internet (0.12.0): M2M100 1.2B (Meta, MIT licence), used when no AI model is connected.

It is loaded once (1.25 GB) and then works on this computer alone. It translates the meaning, word by word where a saying is meant, so what
it writes has to be read once; a connected AI model stays the better way and is always asked first. The languages in which its answers were
too poor are not offered."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import struct
import threading
import unicodedata
from collections.abc import Callable
from pathlib import Path

from ..config import get_settings

log = logging.getLogger(__name__)

NAME = "the free translator on this computer"
MB = 1250
_FROM = "https://huggingface.co/jncraton/m2m100_1.2B-ct2-int8/resolve/e50078df6be13a88592b70ea42f4d74c2082e448/"
#: name -> (size, SHA-256): anything else that arrives is thrown away
FILES = {"config.json": (189, "4244772990e30069563e3ddfb4ad6dc95bdfd2ac3de667ea8858c9b0a8433fa8"), "sentencepiece.bpe.model": (2423393, "d8f7c76ed2a5e0822be39f0a4f95a55eb19c78f4593ce609e2edbc2aea4d380a"), "shared_vocabulary.json": (2796509, "7eb5d0ff184c6095c7c10f9911c0aea492250abd12854f9c3d787c64b1c6397e"),
         "model.bin": (1249655149, "c97df052a558895317312470e1ff7cb8eae5416f7ae16214a2983c6853dd3ce5")}
LANGUAGES = frozenset(["en", "hi", "ur", "bn", "ar", "fa", "es", "pt", "fr", "de", "it", "nl", "pl", "ru", "uk", "tr", "id", "ro", "sv", "da", "fi", "cs", "el", "hu", "vi"])
#: Less memory than this and the computer would come to a stop.
LEAST_GB = 5.5

_lock = threading.Lock()
_loaded: dict[str, object] = {}
_rest: threading.Timer | None = None


class NotPossible(RuntimeError):
    """Why it can't translate, for the owner."""


def folder() -> Path:
    return get_settings().models_dir / "translate" / "m2m100-1.2b"


def _whole(path: Path, name: str) -> bool:
    return path.is_file() and path.stat().st_size == FILES[name][0]


def ready() -> bool:
    return all(_whole(folder() / n, n) for n in FILES)


def fetch(say: Callable[[float, str], None] | None = None, check: Callable[[], None] | None = None) -> None:
    import httpx

    say, check = say or (lambda _p, _t: None), check or (lambda: None)
    with _lock:
        folder().mkdir(parents=True, exist_ok=True)
        whole, done = sum(s for s, _ in FILES.values()), 0
        for name, (size, sha) in FILES.items():
            path = folder() / name
            if _whole(path, name):
                done += size
                continue
            part = path.with_name(name + ".part")
            digest, got = hashlib.sha256(), 0
            try:
                with httpx.stream("GET", _FROM + name, timeout=httpx.Timeout(120, connect=20), follow_redirects=True) as r, part.open("wb") as f:
                    r.raise_for_status()
                    for chunk in r.iter_bytes(1 << 20):
                        check()
                        got += len(chunk)
                        if got > size:
                            break
                        f.write(chunk)
                        digest.update(chunk)
                        say((done + got) / whole, f"Getting the free translator ({MB / 1000:.2g} GB, only once): {(done + got) * 100 // whole} %")
                if got != size or digest.hexdigest() != sha:
                    raise NotPossible("The free translator didn't arrive whole. Try again in a few minutes.")
                part.replace(path)
            except (httpx.HTTPError, OSError) as exc:
                raise NotPossible("The free translator couldn't be downloaded. Check the internet connection and the free space (1.3 GB), then try again.") from exc
            finally:
                part.unlink(missing_ok=True)
            done += size


# ------------------------------------------------------------------ words to pieces
def _pieces(path: Path) -> dict[str, float]:
    """The pieces words are cut into, with their rank, out of the SentencePiece file (a protocol buffer; only what is needed is read)."""
    d, at, out = path.read_bytes(), 0, {}

    def number(at: int) -> tuple[int, int]:
        v = shift = 0
        while True:
            b = d[at]
            at += 1
            v |= (b & 127) << shift
            shift += 7
            if b < 128:
                return v, at

    while at < len(d):
        key, at = number(at)
        kind = key & 7
        if kind == 2:
            n, at = number(at)
            if key >> 3 == 1:
                p, end, text, score, plain = at, at + n, "", 0.0, 1
                while p < end:
                    k, p = number(p)
                    if k == 10:
                        m, p = number(p)
                        text, p = d[p:p + m].decode(), p + m
                    elif k == 21:
                        score, p = struct.unpack_from("<f", d, p)[0], p + 4
                    else:
                        plain, p = number(p)
                if plain == 1:
                    out[text] = score
            at += n
        elif kind == 0:
            _, at = number(at)
        else:
            at += 4 if kind == 5 else 8
    return out


def cut(text: str, rank: dict[str, float]) -> list[str]:
    """A sentence as pieces: the best known pair is joined first, until none is left."""
    out: list[str] = []
    for word in unicodedata.normalize("NFKC", text).split():
        s = ["\u2581", *word]
        while len(s) > 1:
            best = max(range(len(s) - 1), key=lambda i: rank.get(s[i] + s[i + 1], float("-inf")))
            if s[best] + s[best + 1] not in rank:
                break
            s[best:best + 2] = [s[best] + s[best + 1]]
        out += s
    return out


# ------------------------------------------------------------------ which language it is
_COMMON = {"en": "the and you is that it to of in what this for are was i my have not with do", "es": "que de no la el es y en lo un por qué me una los se con para mi está", "fr": "je de est pas le vous la tu que un il et à en une les ce c'est ça des",
           "de": "ich sie das ist du nicht die und es der wir was zu ein er in mit mir den auf", "it": "che di non è la il un per sono una mi ho si lo ma ti cosa le con ha", "pt": "que não o de a você e é eu um para se me uma está com do por te os",
           "nl": "ik je het de dat is een niet en van we wat in ze op te hij zijn er maar", "tr": "bir bu ne ve için mi o ben çok var değil evet da de sen ama gibi daha kadar şey", "id": "yang aku tidak kau ini itu dan di anda ada akan apa kita untuk dia saya dengan kamu bisa",
           "pl": "nie to się w na i że jest z co jak do tak mnie o mam ale za czy go", "sv": "jag det är du inte att en och har vi på i för han vad med mig som här om", "da": "jeg det er du ikke at en og har vi på til med han hvad mig som den for der",
           "fi": "on ei se en hän ja että mitä minä mutta niin sinä ole kun olen tämä oli mikä nyt hyvä", "cs": "je to se na že v jsem ne a co si jak ale za tak do by už jsi mě", "hu": "a az nem hogy és van egy ez de mit meg csak ha már is vagy igen mi volt itt",
           "ro": "nu să de și o a în că ce este un la eu pe cu mai te am da sunt", "vi": "không tôi là anh có và của cô một em đã cho người được với gì ta này đi cậu"}
_COMMON = {k: frozenset(v.split()) for k, v in _COMMON.items()}
#: Hindi and Urdu written in Latin letters: this translator can't read that.
_ROMAN = frozenset(["hai", "hain", "nahi", "nahin", "kya", "aur", "bhai", "mein", "main", "ke", "ki", "ka", "ko", "se", "kar", "raha", "rahi", "tha", "thi", "hum", "tum", "aap", "yeh", "ye", "woh", "wo", "bohat", "bahut", "kuch", "karo", "gaya"])


def language_of(text: str) -> str:
    """The language something is written in ("roman" for Hindi and Urdu in Latin letters)."""
    from ..media.speech import script_of
    from .caption_language import SCRIPTS

    script = script_of(text)
    if script != "latin":
        if script == "arabic":
            return "ur" if re.search("[ٹڈڑںےہھگچپ]", text) and re.search("[ٹڈڑںے]|ہے", text) else "fa" if re.search("[پچژگ]", text) else "ar"
        if script == "cyrillic":
            return "uk" if re.search("[іїєґ]", text, re.IGNORECASE) else "ru"
        return next((k for k, s in SCRIPTS.items() if s == script), "en")
    words = re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", text.lower())
    marks = {k: sum(w in v for w in words) for k, v in _COMMON.items()}
    best = max(marks, key=lambda k: (marks[k], k == "en"))
    return "roman" if sum(w in _ROMAN for w in words) > max(1, marks[best]) else best if marks[best] else "en"


# ------------------------------------------------------------------ numbers: "forty thousand" must not become four thousand
_ONES = {w: n for n, w in enumerate(["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"])}
_TENS = {w: n * 10 for n, w in enumerate(["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"], 2)}
_WORD = "|".join([*_ONES, *_TENS, "hundred", "thousand"])
_SPELLED = re.compile(rf"\b((?:a\s+(?=hundred|thousand))?(?:{_WORD})(?:(?:\s+and\s+|\s*-\s*|\s+)(?:{_WORD}))*)\b(\s+(?:million|billion|trillion)\b)?", re.IGNORECASE)


def _value(words: list[str]) -> int | None:
    """What English number words say; None when they aren't one number ("one twenty")."""
    if len(words) in (2, 3) and _ONES.get(words[0], _TENS.get(words[0], 0)) in range(13, 21) and words[1] in _TENS and (len(words) == 2 or 0 < _ONES.get(words[2], 0) < 10):
        return _ONES.get(words[0], _TENS.get(words[0], 0)) * 100 + _TENS[words[1]] + (_ONES[words[2]] if len(words) == 3 else 0)  # nineteen ninety eight
    total, now, room = 0, 0, 1000
    for w in words:
        if w == "thousand":
            if total:
                return None
            total, now, room = (now or 1) * 1000, 0, 1000
        elif w == "hundred":
            if now > 99:
                return None
            now, room = (now or 1) * 100, 100
        else:
            n = _ONES.get(w, _TENS.get(w, 0))
            if n >= room:
                return None
            now, room = now + n, 10 if n >= 20 else 1
    return total + now


def digits(text: str) -> str:
    """English numbers from thirteen on as digits: these come through the translation much better."""
    def one(m: re.Match) -> str:
        n = _value([w for w in re.split(r"[\s-]+", m[1].lower()) if w not in ("and", "a")])
        return m[0] if n is None or (n < 13 and not m[2]) else (f"{n:,}" if n > 9999 else str(n)) + (m[2] or "")
    text = re.sub(r"\bhalf a (?=[mb]illion\b)", "0.5 ", text, flags=re.IGNORECASE)
    text = re.sub(rf"\b({'|'.join([*list(_ONES)[1:13], 'a'])}) and a half (?=[mb]illion\b)", lambda m: f"{_ONES.get(m[1].lower(), 1)}.5 ", text, flags=re.IGNORECASE)
    return _SPELLED.sub(one, text)


_BIG = {"million": 10**6, "billion": 10**9, "trillion": 10**12}
#: Hindi, Urdu and Bengali count in lakh (100,000) and crore (10,000,000): "3 million" easily comes out as 3 lakh.
_LAKH = {"लाख": 10**5, "करोड़": 10**7, "لاکھ": 10**5, "کروڑ": 10**7, "লাখ": 10**5, "লক্ষ": 10**5, "কোটি": 10**7}
#: The words for million and billion in the scripts where they are mixed up most.
_UNITS = {"million": ["मिलियन", "ملین", "মিলিয়ন", "مليون", "ملايين", "میلیون"], "billion": ["अरब", "बिलियन", "ارب", "بلین", "বিলিয়ন", "مليار", "ملياري", "مليارات", "میلیارد"]}


def full(text: str) -> str:
    """"3.5 million" as 3,500,000."""
    return re.sub(r"(\d+(?:\.\d+)?)\s+(million|billion|trillion)\b", lambda m: f"{round(float(m[1]) * _BIG[m[2].lower()]):,}", text, flags=re.IGNORECASE)


def _large_wrong(before: str, after: str) -> bool:
    """Whether a million or billion didn't come through, in the languages whose letters aren't Latin, Greek or Cyrillic."""
    nfkc = unicodedata.normalize
    after = "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in nfkc("NFKC", after))
    unit = re.search(r"\b(million|billion)", before, re.IGNORECASE)
    words = {nfkc("NFKC", w): v for w, v in _LAKH.items()}
    real = {float(re.sub(r"\D", "", n)) for n in re.findall(r"\d[\d,]*", full(digits(before)))}
    said = [(m[1], words[m[2]]) for m in re.finditer(rf"(?:(\d+(?:[.,]\d+)?)\s*)?({'|'.join(words)})", after)]
    if said and real:
        return any(n is None or not any(abs(float(n.replace(",", ".")) * v - r) < 1 for r in real) for n, v in said)
    if not unit or not re.search("[\u0600-\u06ff\u0900-\u09ff]", after):
        return False
    return not any(nfkc("NFKC", w) in after for w in _UNITS[unit[1].lower()]) and bool(lost(full(digits(before)), after) or not re.search(r"\d{1,3}(?:\D?\d{3}){2}", after))


def lost(before: str, after: str) -> list[str]:
    """The numbers of ``before`` that aren't in ``after`` (40,000 may have become 40 thousand; how a number is grouped doesn't matter)."""
    def those(text: str) -> list[str]:
        plain = "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in text)
        return [re.sub(r"\D", "", g) for g in re.findall(r"\d+(?:[.,،٬٫'\u00a0\u202f ]\d{3}(?!\d))+|\d+(?:[.,٫]\d+)?", plain)]
    there, out = [n.rstrip("0") for n in those(after)], []
    for n in those(before):
        if n.rstrip("0") in there:
            there.remove(n.rstrip("0"))
        else:
            out.append(n)
    return out


def doubtful(before: str, after: str) -> bool:
    """Whether a number was lost that can't simply have been written as a word."""
    if _large_wrong(before, after):
        return True
    big = re.search(r"\b[mb]illion\b", before, re.IGNORECASE)
    return any(int(n) > 12 or big for n in lost(digits(before), after))


# ------------------------------------------------------------------ the work
def _forget() -> None:
    with _lock:
        _loaded.clear()


def _model():
    global _rest
    if "model" not in _loaded:
        import ctranslate2

        from ..media import machine

        threads = max(1, min(4, (os.cpu_count() or 2) - 1, machine.profile().ffmpeg_threads or 4))
        _loaded["pieces"] = _pieces(folder() / "sentencepiece.bpe.model")
        _loaded["model"] = ctranslate2.Translator(str(folder()), device="cpu", compute_type="int8", intra_threads=threads)
    if _rest is not None:
        _rest.cancel()
    _rest = threading.Timer(120, _forget)  # 1.5 GB of memory aren't kept for nothing
    _rest.daemon = True
    _rest.start()
    return _loaded["model"], _loaded["pieces"]


def translate(lines: list[str], language: str, *, source: str = "", say: Callable[[float, str], None] | None = None, check: Callable[[], None] | None = None) -> list[str]:
    from ..providers.local_ai import total_memory_gb
    from .caption_language import plain_name

    if language not in LANGUAGES:
        raise NotPossible(f"The free translator isn't good enough in {plain_name(language)}: connect an AI model in Connections for it (a free one works too).")
    source = source or language_of(" ".join(lines))
    if source == "roman":
        raise NotPossible("The free translator can't read Hindi or Urdu in Latin letters. Choose the captions in their own script first, or connect an AI model in Connections (a free one works too).")
    if source not in LANGUAGES:
        raise NotPossible("The free translator doesn't know the language that is spoken here: connect an AI model in Connections (a free one works too).")
    if source == language:
        return list(lines)
    if (total_memory_gb() or 8) < LEAST_GB:
        raise NotPossible("This computer has too little memory for the free translator: connect an AI model in Connections (a free one works too).")
    if not ready():
        fetch(say, check)
    with _lock:
        model, rank = _model()
        out: list[str] = []
        for n in range(0, len(lines), 8):
            if check:
                check()
            now = [digits(x) if source == "en" else x for x in lines[n:n + 8]]
            part = [[f"__{source}__", *cut(x, rank)[:240], "</s>"] for x in now]
            made = model.translate_batch(part, target_prefix=[[f"__{language}__"]] * len(part), beam_size=4, num_hypotheses=4, no_repeat_ngram_size=4, max_decoding_length=300)
            for r, x in zip(made, now, strict=True):  # the best sentence that has all the numbers
                ways = [_neat("".join(t for t in h[1:] if not t.startswith("__")).replace("\u2581", " "), language, x) for h in r.hypotheses]
                out.append(min(ways, key=lambda w, x=x: (_large_wrong(x, w), len(lost(x, w)))))
    return out


def _neat(text: str, language: str, before: str) -> str:
    text = re.sub(r"\s+([,.!?;:،؟।۔])", r"\1", " ".join(text.replace("<unk>", " ").split())) if language != "fr" else " ".join(text.replace("<unk>", " ").split())
    if language == "ur":
        text = re.sub(r"(?<!\d)\.(?=\s|$)", "۔", text)
    if text.count("“") != text.count("”") and "“" not in before and '"' not in before:
        text = text.replace("“", "").replace("”", "")
    return text or before

