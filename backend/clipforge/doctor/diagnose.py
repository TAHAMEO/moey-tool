"""Why they left, and a better cut.

Works on the clip's own words and their times, in English, Hindi, Urdu and Hinglish, with fixed rules: the same clip
always gets the same answer, on any computer. A reason is a likely one, never a proof: the graph says when people
left, not what they thought. When nothing that was said explains it, it says that.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import asdict, dataclass, field

from ..media import textutils as tu
from ..shorts import hook as shook
from . import curve as cv

#: How long people take to leave after what made them leave.
LAG_S = 0.7
PAUSE_S = 0.7
MIN_LEFT_S = 6.0
#: The strongest line may open the clip twice (once up front, once in its place) only when they are this far apart.
APART_S = 8.0

# ------------------------------------------------------------------ words of four ways to write
_HELLO = re.compile(
    r"^\W*(hey|hi|hello|welcome|namaste|namaskar|assala?m|salaa?m|नमस्ते|नमस्कार|हेलो|हैलो|हाय|वेलकम|स्वागत|अस्सलाम|सलाम|السلام|سلام|ہیلو|خوش آمدید)\b"
    r"|\b(my name is|i'?m your host|mera naa?m|main hoon|welcome back|mere channel|is video mein|aaj ki (is )?video|aaj (hum|main) (baat|aapko|bata))"
    r"|(मेरा नाम|मेरे चैनल|इस वीडियो में|आज की (इस )?वीडियो|आज (हम|मैं) (बात|आपको|बता)|आपका स्वागत|दोस्तों,? आज)"
    r"|(میرا نام|میرے چینل|اس ویڈیو میں|آج کی (اس )?ویڈیو|آج (ہم|میں) (بات|آپ کو|بتا)|آپ کا (استقبال|خیرمقدم))", re.IGNORECASE)
_ASK = re.compile(
    r"\b(subscribe|like (and|this|karo|kar)|share (and|this|karo|kar)|follow (me|for|karo|kar)|hit the bell|link in (the )?(bio|description)|sponsor\w*|comment (below|karo|kar)|"
    r"channel ko|bell icon)\b|(सब्सक्राइब|लाइक (करो|कर|करें|और)|शेयर (करो|कर|करें|और)|फ़?ॉलो (करो|कर|करें)|बेल आइकन|कमेंट (करो|कर|करें|में))"
    r"|(سبسکرائب|لائک (کر|اور)|شیئر (کر|اور)|فالو کر|بیل آئیکن|کمنٹ)", re.IGNORECASE)
_FILL = {"um", "uh", "umm", "uhh", "erm", "hmm", "uhm", "like", "basically", "actually", "literally", "okay", "ok", "yeah", "so", "anyway", "kinda", "sorta", "well", "right",
         "matlab", "toh", "to", "haan", "han", "acha", "accha", "achha", "bas", "yaani", "yani", "na", "woh", "aisa", "waise",
         "मतलब", "तो", "हाँ", "हां", "अच्छा", "बस", "यानी", "ना", "वैसे", "बेसिकली", "एक्चुअली", "अम्म", "उम्म", "हम्म", "ओके", "सो",
         "مطلب", "تو", "ہاں", "اچھا", "بس", "یعنی", "نا", "ویسے", "ہمم"}
_STRONG = {"सबसे", "राज़", "राज", "गलती", "ग़लती", "गलत", "सच", "कभी", "क्यों", "कैसे", "क्या", "असली", "पहली", "लाख", "करोड़", "हज़ार", "हजार", "फ्री", "मुफ़्त", "बंद", "मौत", "पैसा", "पैसे", "नहीं", "सिर्फ़", "सिर्फ",
           "sabse", "raaz", "galti", "galat", "sach", "kabhi", "kyun", "kyon", "kaise", "asli", "pehli", "lakh", "crore", "hazar", "hazaar", "muft", "paisa", "paise", "sirf",
           "سب", "راز", "غلطی", "غلط", "سچ", "کبھی", "کیوں", "کیسے", "اصلی", "پہلی", "لاکھ", "کروڑ", "ہزار", "مفت", "پیسہ", "پیسے", "صرف"}
_OPENS = re.compile(r"^\W*(सबसे|कभी (भी )?मत|कभी नहीं|अगर आप|क्यों|कैसे|क्या आप|किसी ने नहीं|सब लोग|मैंने .{0,30}(गँवा|गंवा|खो|कमा)|sabse|kabhi (bhi )?mat|agar (aap|tum)|kyun|kyon|kaise|kya (aap|tum)|"
                    r"kisi ne nahi|سب سے|کبھی (بھی )?مت|اگر آپ|کیوں|کیسے|کیا آپ|کسی نے نہیں)", re.IGNORECASE)
_CONCLUDED = re.compile(r"(इसीलिए|इसलिए|यही (वजह|कारण)|जवाब (है|ये)|बस यही)|(اسی لیے|یہی وجہ|جواب (ہے|یہ))|\b(isiliye|isliye|yahi wajah|jawab (hai|ye)|bas yahi)\b", re.IGNORECASE)
#: lines that make no sense without the one before
_HANGS = {"वो", "वह", "यह", "ये", "उसने", "उसको", "इसको", "इससे", "उससे", "और", "लेकिन", "मगर", "क्योंकि", "फिर", "तब", "wo", "woh", "yeh", "ye", "usne", "usko", "isko", "isse", "aur", "lekin", "magar", "kyunki",
          "phir", "tab", "وہ", "یہ", "اس", "اور", "لیکن", "مگر", "کیونکہ", "پھر", "and", "but", "because", "then", "or", "which"}
#: words that say nothing by themselves
_VAGUE = {"something", "thing", "things", "stuff", "today", "thinking", "talk", "talking", "video", "videos", "कुछ", "बात", "बारे", "चीज़", "चीज", "आज", "वीडियो", "सोच", "kuch", "baat", "bare", "baare", "cheez", "aaj", "soch",
          "کچھ", "بات", "بارے", "چیز", "آج", "ویڈیو"}


def _tokens(text: str) -> list[str]:
    return [w.lower() for w in re.findall(r"[\w\u0900-\u097f\u0600-\u06ff'’]+", text or "")]


# ------------------------------------------------------------------ the clip as lines
@dataclass
class Line:
    i: int
    text: str
    #: on the posted clip
    start: float
    end: float
    #: in the source video
    a: float
    b: float
    #: of the people there when it began, the share gone when it ended (None: there is no graph)
    lost: float | None = None
    flags: list[str] = field(default_factory=list)
    strength: float = 0.0
    #: people jumped back to it
    loved: bool = False

    @property
    def length(self) -> float:
        return self.end - self.start


def on_clip(words: list[dict], kept: list[tuple[float, float]]) -> list[dict]:
    """The source's words as they come in the posted clip, with both times. ``kept``: the stretches of the source the
    clip plays, in order."""
    out, offset = [], 0.0
    for a, b in kept:
        for w in words:
            mid = (w["start"] + w["end"]) / 2
            if a <= mid < b:
                out.append({"text": w["text"], "start": offset + max(a, w["start"]) - a, "end": offset + min(b, w["end"]) - a,
                            "a": max(a, w["start"]), "b": min(b, w["end"])})
        offset += b - a
    return out


def lines(clip_words: list[dict]) -> list[Line]:
    """Sentences; a long one without a full stop is split where the speaker takes a breath."""
    parts: list[tuple[int, int]] = []

    def split(first: int, last: int) -> None:
        span = clip_words[first:last + 1]
        if span[-1]["end"] - span[0]["start"] > 6.5 and len(span) >= 8:
            gaps = [(clip_words[k + 1]["start"] - clip_words[k]["end"], k) for k in range(first + 3, last - 3)]
            wide = max(gaps, default=(0, 0))
            if wide[0] >= 0.22:
                split(first, wide[1])
                split(wide[1] + 1, last)
                return
        parts.append((first, last))

    for s in tu.sentences(clip_words):
        # a jump in the source is never inside one line
        first = s.first
        for k in range(s.first, s.last):
            if clip_words[k + 1]["a"] < clip_words[k]["b"] - 0.05 or clip_words[k + 1]["a"] - clip_words[k]["b"] > 3.0:
                split(first, k)
                first = k + 1
        split(first, s.last)
    out = []
    for n, (first, last) in enumerate(parts):
        span = clip_words[first:last + 1]
        out.append(Line(n, _joined(span), round(span[0]["start"], 3), round(span[-1]["end"], 3), round(span[0]["a"], 3), round(span[-1]["b"], 3)))
    return out


def _joined(words: list[dict]) -> str:
    """Speech recognition gives "$40" and ",000" as two words."""
    return re.sub(r"\s+([,.%?!।؟۔،])", r"\1", " ".join(w["text"].strip() for w in words))


def _filler_share(text: str) -> float:
    toks = _tokens(text)
    return sum(t in _FILL for t in toks) / len(toks) if toks else 1.0


def _content(text: str) -> set[str]:
    return {t for t in _tokens(text) if len(t) > 2 and t not in _FILL and t not in _VAGUE and t not in tu.STOPWORDS}


def hangs(text: str) -> bool:
    """It leans on the line before ("because of that he …")."""
    toks = [t for t in _tokens(tu.strip_discourse(text))]
    return not toks or toks[0] in _HANGS or toks[0] in tu.DANGLING_START


def strength(line: Line, duration: float) -> float:
    """How well the line would open a clip, from its own words (and from people who came back to it)."""
    core = tu.strip_discourse(line.text)
    toks = _tokens(core)
    if len(toks) < 3 or "hello" in line.flags or "ask" in line.flags or "filler" in line.flags:
        return -1.0
    s = 2.0 * bool(tu.HOOK_OPENERS.search(core) or _OPENS.search(core)) + 1.5 * bool(re.search(r"[?؟]", line.text))
    s += min(3.0, sum(1.0 for t in set(toks) if t in tu.HOOK_WORDS or t in _STRONG)) + sum(tu.EMOTION.get(t, 0) for t in set(toks))
    s += 0.8 * bool(tu.NUMBER_RE.search(core) or re.search(r"[\d०-९۰-۹]", core))
    s -= 0.35 * max(0.0, line.length - 5.0) + 0.6 * (line.length < 0.9)
    s -= 1.2 * hangs(line.text)
    s += 2.0 * line.loved
    if line.lost is not None and line.length > 0.5:
        s -= min(1.5, max(0.0, line.lost) * 3)
    return round(s, 3)


def read(clip_words: list[dict], curve: list[tuple[float, float]] | None) -> list[Line]:
    """The lines, with what is wrong and what is strong about each."""
    out = lines(clip_words)
    if not out:
        return []
    duration = max(out[-1].end, curve[-1][0] if curve else 0.0)
    speeds = [len(_tokens(x.text)) / x.length for x in out if x.length >= 1.2]
    usual = statistics.median(speeds) if speeds else 2.5
    seen: list[set[str]] = []
    for n, line in enumerate(out):
        words = _content(line.text)
        if (_HELLO.search(line.text) or (shook.GREETING_RE.match(line.text) or shook.INTRO_RE.match(shook._strip_fillers(line.text)))) and line.start < 12:
            line.flags.append("hello")
        if _ASK.search(line.text):
            line.flags.append("ask")
        if (_filler_share(line.text) >= 0.3 and len(words) < 2) or (_filler_share(line.text) >= 0.5 and len(words) < 3):
            line.flags.append("filler")
        if len(words) >= 3 and any(len(words & old) / len(words) >= 0.7 for old in seen):
            line.flags.append("repeat")
        seen.append(words)
        if line.length >= 2.0 and len(_tokens(line.text)) / line.length < 0.55 * usual:
            line.flags.append("slow")
        if line.length > 7.5:
            line.flags.append("long")
        if n + 1 < len(out) and out[n + 1].start - line.end >= PAUSE_S:
            line.flags.append("pause")
        if curve:
            line.lost = round(cv.lost_between(curve, line.start, min(line.end + LAG_S * 0.5, curve[-1][0])), 4)
            line.loved = line.start > 1.0 and max(cv.at(curve, line.start + k * line.length / 4) for k in range(5)) - cv.at(curve, max(0.0, line.start - 0.4)) >= 0.03
    for line in out:
        line.strength = strength(line, duration)
    return out


# ------------------------------------------------------------------ why
#: What it means and what is done about it, in both languages ({s}: the second, {best}: where the strongest line is)
REASONS: dict[str, dict[str, str]] = {
    "hello": {"en": "You say hello and introduce the video. People who scroll don't wait for that.", "hi": "यहाँ हेलो और परिचय चल रहा है। स्क्रॉल करने वाले इसका इंतज़ार नहीं करते।"},
    "ask": {"en": "You ask for a like, a follow or a click before people got anything.", "hi": "यहाँ लाइक या फ़ॉलो माँगा गया है, जबकि लोगों को अभी कुछ मिला नहीं।"},
    "filler": {"en": "Filler words, and nothing new is said.", "hi": "यहाँ भरती के शब्द हैं, नई बात कोई नहीं।"},
    "repeat": {"en": "You say something you already said.", "hi": "यहाँ वही बात दोहराई गई है।"},
    "pause": {"en": "There is a silence here.", "hi": "यहाँ चुप्पी है।"},
    "slow": {"en": "The pace drops: far fewer words than in the rest of the clip.", "hi": "यहाँ रफ़्तार गिर जाती है, बाक़ी क्लिप से बहुत कम बोला गया है।"},
    "late": {"en": "The strongest line comes only at second {best}. Many had left before it.", "hi": "सबसे दमदार बात सेकंड {best} पर आती है। उससे पहले ही बहुत लोग जा चुके थे।"},
    "swipe": {"en": "They swiped away in the first moment, before your words could reach them. The first picture and the first words decide here.",
              "hi": "लोग पहले ही पल में आगे बढ़ गए, आपकी बात सुनने से पहले। यहाँ पहली तस्वीर और पहले शब्द ही फ़ैसला करते हैं।"},
    "done": {"en": "The point is already made, so people feel it is over.", "hi": "असली बात हो चुकी थी, लोगों को लगा क्लिप ख़त्म।"},
    "long": {"en": "One long sentence without a break.", "hi": "यहाँ एक ही लंबा वाक्य चलता रहता है।"},
    "unclear": {"en": "Nothing in the words explains it. Look at the picture at this second.", "hi": "शब्दों से वजह समझ नहीं आती। इस सेकंड पर तस्वीर देखिए।"},
}
_ORDER = ("hello", "ask", "filler", "repeat", "pause", "slow")


@dataclass
class Finding:
    """``basis``: "viewers" (YouTube's graph), "you" (seconds the owner gave) or "words" (no numbers at all)."""

    basis: str
    #: cut (there is something to fix) | keep (people stayed: the cut is not the problem) | none (nothing to go by)
    verdict: str
    leaks: list[dict] = field(default_factory=list)
    still_at_3s: float | None = None
    still_at_end: float | None = None
    strongest: int | None = None
    lines: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _guilty(lines_: list[Line], leak: cv.Leak) -> list[Line]:
    lo, hi = min(leak.start, leak.at - LAG_S), max(leak.at, leak.end - LAG_S)
    return [x for x in lines_ if x.end > lo + 0.05 and x.start < hi - 0.05] or [min(lines_, key=lambda x: abs((x.start + x.end) / 2 - leak.at))]


def why(lines_: list[Line], leak: cv.Leak, best: Line | None) -> tuple[str, Line]:
    near = _guilty(lines_, leak)
    now = min(near, key=lambda x: abs((x.start + x.end) / 2 - (leak.at - LAG_S / 2)))
    before = [x for x in lines_ if x.end <= now.start + 0.1][-1:]
    if leak.start > 0.4 * lines_[-1].end and any(tu.CONCLUSION_MARKERS.search(x.text) or _CONCLUDED.search(x.text) for x in before):
        return "done", now
    for kind in _ORDER:
        hit = next((x for x in near if kind in x.flags), None)
        if hit is not None:
            return kind, hit
    if leak.start < 4.0 and best is not None and best.start > 4.0:
        return "late", now
    if leak.start < 1.5 and leak.end < 3.0:
        return "swipe", now
    return ("long", now) if "long" in now.flags else ("unclear", now)


def look(clip_words: list[dict], points: list | None, duration: float, *, seconds: list[float] | None = None) -> Finding:
    """What is wrong with a posted clip. ``points``: YouTube's retention report; ``seconds``: read off by the owner."""
    graph = cv.clean(points or [], duration)
    ls = read(clip_words, graph or None)
    basis = "viewers" if graph else "you" if seconds else "words"
    finding = Finding(basis=basis, verdict="none")
    if graph:
        finding.still_at_3s, finding.still_at_end = round(cv.at(graph, min(cv.OPENING_S, duration * 0.4)), 3), round(cv.at(graph, duration * 0.95), 3)
    if not ls:
        return finding
    best = max(ls, key=lambda x: x.strength)
    best = best if best.strength >= 1.5 else None
    finding.strongest = best.i if best else None
    found = cv.leaks(graph) if graph else cv.from_seconds(seconds or [], duration)
    told: list[dict] = []
    if found:
        for leak in found:
            kind, line = why(ls, leak, best)
            same = next((t for t in told if t["line"] == line.i and t["why"] == kind), None)
            if same:  # one line, one reason: one leak
                same["start"], same["end"] = min(same["start"], round(leak.start, 3)), max(same["end"], round(leak.end, 3))
                same["lost"] = round(cv.lost_between(graph, same["start"], same["end"]), 3) if graph else 0.0
                continue
            told.append({**leak.to_dict(), "why": kind, "line": line.i, "quote": _short(line.text)})
    elif basis == "words":  # no numbers: only what the words themselves show, and it is said to be that
        for x in ls:
            kind = next((k for k in ("hello", "ask", "filler", "repeat", "pause") if k in x.flags), None)
            if kind and len(told) < 3 and not (x is ls[-1] and kind == "ask"):
                told.append({"start": x.start, "end": x.end, "at": x.start, "lost": 0.0, "why": kind, "line": x.i, "quote": _short(x.text)})
        if best is not None and best.start > 5.0 and len(told) < 3:
            told.insert(0, {"start": 0.0, "end": best.start, "at": 0.0, "lost": 0.0, "why": "late", "line": ls[0].i, "quote": _short(ls[0].text)})
    for t in told:
        values = {"s": _sec(t["at"]), "best": _sec(best.start) if best else ""}
        t["en"], t["hi"] = (REASONS[t["why"]][lang].format(**values) for lang in ("en", "hi"))
    finding.leaks = told
    finding.verdict = "cut" if told else "keep" if graph else "none"
    finding.lines = [{**asdict(x), "text": x.text} for x in ls]
    return finding


def _sec(t: float) -> str:
    return str(round(t))


def _short(text: str, most: int = 90) -> str:
    return text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + "…"


# ------------------------------------------------------------------ the new cut
@dataclass
class Cure:
    """``order``: the lines in the order they are played; one can come twice (first as the opening)."""

    order: list[int]
    changes: list[dict]
    before_s: float
    after_s: float

    def to_dict(self) -> dict:
        return asdict(self)


def _as_lines(finding: Finding) -> list[Line]:
    return [Line(**x) for x in finding.lines]


def repair(finding: Finding) -> Cure:
    """A new cut from what was found: as little as needed, never less than 6 seconds or half of the clip."""
    ls = _as_lines(finding)
    total = sum(x.length for x in ls)
    keep = {x.i for x in ls}
    changes: list[dict] = []
    best = ls[finding.strongest] if finding.strongest is not None else None

    def left(without: set[int]) -> float:
        return sum(x.length for x in ls if x.i in keep and x.i not in without)

    def drop(which: list[Line], kind: str) -> bool:
        ids = {x.i for x in which if x.i in keep}
        if best is not None:
            ids -= {best.i}
        ids -= {x.i for x in which if x.loved}
        if not ids or left(ids) < max(MIN_LEFT_S, total * 0.5):
            return False
        keep.difference_update(ids)
        gone = [x for x in ls if x.i in ids]
        changes.append({"do": "cut", "why": kind, "lines": sorted(ids), "start": gone[0].start, "end": gone[-1].end, "text": _short(" ".join(x.text for x in gone))})
        return True

    # 1. what comes before the first real line
    for x in ls:
        if x.i in keep and {"hello", "ask", "filler"} & set(x.flags) and x is not best:
            if not drop([x], next(k for k in _ORDER if k in x.flags)):
                break
        elif x.i in keep:
            break
    # 2. what people left at
    for leak in finding.leaks:
        line, kind = ls[leak["line"]], leak["why"]
        if kind in ("hello", "ask", "filler", "repeat", "slow"):
            drop([line], kind)
        elif kind == "done":  # the point was made: it ends there
            drop([x for x in ls if x.i >= line.i], "done")
        elif kind in ("long", "unclear") and leak["lost"] >= 0.2 and leak["start"] > 4.0:
            after = next((x for x in ls if x.i > line.i and x.i in keep), None)
            if after is None or not hangs(after.text):
                drop([line], kind)
    order = [x.i for x in ls if x.i in keep]
    # 3. the strongest line first, when the opening is where they left (or nobody knows and it comes late)
    early = any(k["start"] < 4.0 for k in finding.leaks) or (finding.still_at_3s is not None and finding.still_at_3s < cv.OPENING_OK)
    if best is not None and early and order and order[0] != best.i and best.strength >= ls[order[0]].strength + 0.8:
        waited = sum(ls[i].length for i in order[: order.index(best.i)])
        ahead = [ls[i] for i in order[: order.index(best.i)]]
        if waited <= 5.0 and not hangs(best.text) and drop(ahead, "late"):
            order = [i for i in order if i in keep]
            changes.append({"do": "start", "why": "late", "lines": [best.i], "start": best.start, "end": best.end, "text": _short(best.text)})
        elif best.length <= 7.0:
            again = waited >= APART_S  # far enough away to be heard again in its place
            order = [best.i, *(i for i in order if again or i != best.i)]
            changes.append({"do": "first", "why": "late", "lines": [best.i], "start": best.start, "end": best.end, "text": _short(best.text), "again": again})
    # 4. silences are closed by the cut itself (pieces); said here so that the owner knows
    quiet = [x for x in ls if "pause" in x.flags and x.i in keep and x.i + 1 in keep and any(k["why"] == "pause" and k["line"] == x.i for k in finding.leaks)]
    for x in quiet:
        changes.append({"do": "tighten", "why": "pause", "lines": [x.i], "start": x.end, "end": ls[x.i + 1].start, "text": ""})
    return Cure(order=order, changes=changes, before_s=round(ls[-1].end if ls else 0.0, 1), after_s=round(length_of(ls, order), 1))


def length_of(ls: list[Line], order: list[int]) -> float:
    return sum(b - a for a, b in pieces(ls, order))


def pieces(ls: list[Line], order: list[int]) -> list[tuple[float, float]]:
    """The stretches of the source to play. Lines that follow each other stay one stretch, unless a silence between
    them is worth closing; a little air is left around every cut, never into a neighbouring word."""
    out: list[list[float]] = []
    last: int | None = None
    for i in order:
        x = ls[i]
        before = ls[i - 1].b if i > 0 and ls[i - 1].b <= x.a + 0.01 else None
        after = ls[i + 1].a if i + 1 < len(ls) and ls[i + 1].a >= x.b - 0.01 else None
        a = max(0.0, x.a - (0.08 if before is None else min(0.08, max(0.0, (x.a - before) / 2))))
        b = x.b + (0.2 if after is None else min(0.2, max(0.0, (after - x.b) / 2)))
        if last is not None and i == last + 1 and 0 <= x.a - ls[last].b < 0.45 and out:
            out[-1][1] = b
        else:
            out.append([a, b])
        last = i
    return [(round(a, 3), round(b, 3)) for a, b in out if b - a > 0.05]
