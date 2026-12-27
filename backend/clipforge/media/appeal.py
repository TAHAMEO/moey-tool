"""0.10.0: would a stranger watch this stretch of talk to the end?

``sense.py`` says whether a clip can be followed. This says whether it is worth it. 894 passages from 41 recordings of 20 shows (podcasts, lectures, a car review) were read
and given marks from 0 to 10 by readers who didn't know which of them the tool had chosen; the weights below are a plain ridge
regression on what can be counted in the words. On ten shows the weights had not seen, its order agreed with the readers' at 0.46
(the scores before: 0.30; 1 would be the same order).

What the readers liked: people, trouble, numbers, contradiction, something that happened. What they didn't: the show talking about
itself, office words, "we … our …", vague words, stutters.

Every count is made once per sentence and added up per window, so a three-hour talk costs seconds on any PC."""

from __future__ import annotations

import re
from collections.abc import Sequence
from itertools import accumulate

import numpy as np

from . import sense
from . import textutils as tu
from .appeal_weights import MEAN, MEANING, MIDDLE, SPREAD, WEIGHT, ZERO

_I = re.IGNORECASE
#: English, then Hindi and Urdu in Latin letters, then in their own script.
WORDS: dict[str, re.Pattern[str]] = {k: re.compile(v, _I) for k, v in {
    "we": r"\b(?:we|our|us|we're|we've|we'll|hum|hamara|hamare|hamari|humne)\b|हम(?:ारा|ारे|ारी|ने)?(?=\s)|ہم(?:ارا|ارے|اری|نے)?(?=\s)",
    "me": r"\b(?:i|my|me|i'm|i've|i'd|main|mein ne|maine|mera|meri|mere|mujhe)\b|(?:मैं|मैंने|मेरा|मेरी|मेरे|मुझे)|(?:میں نے|میرا|میری|میرے|مجھے)",
    "you": r"\b(?:you|your|you're|you'll|aap|aapko|aapka|tum|tumhe|tumhara)\b|(?:आप|आपको|आपका|तुम|तुम्हें)|(?:آپ|آپ کو|تم|تمہیں)",
    "people": r"\b(?:people|everyone|everybody|nobody|somebody|someone|they|he|she|his|her|log|logon|koi|usne|unhone|uska|uski)\b|(?:लोग|कोई|उसने|उन्होंने|उसका|उसकी)|(?:لوگ|کوئی|اس نے|انہوں نے)",
    "filler": r"\b(?:you know|kind of|sort of|i mean|like,|right\?|uh|um|basically|obviously|matlab|yaani|woh kya|hai na)\b|(?:मतलब|यानी|है ना)|(?:مطلب|یعنی|ہے نا)",
    "it": r"\b(?:it|that|this|those|these|it's|that's|ye|yeh|wo|woh|iska|uska)\b|(?:यह|ये|वह|वो|इसका)|(?:یہ|وہ|اس کا)",
    "but": r"\b(?:but|however|instead|not|never|no|actually|lekin|magar|par|nahi|nahin|kabhi nahi|asal mein)\b|n't\b|(?:लेकिन|मगर|नहीं|असल में)|(?:لیکن|مگر|نہیں|اصل میں)",
    "reason": r"\b(?:because|so|therefore|if|then|when|why|kyunki|kyonki|isliye|agar|toh|jab|kyun)\b|(?:क्योंकि|इसलिए|अगर|जब|क्यों)|(?:کیونکہ|اس لیے|اگر|جب|کیوں)",
    "number": r"\b(?:\d[\d,.]*|million|billion|percent|hundred|thousand|years?|lakhs?|crores?|hazaar|hazar|saal)\b|(?:लाख|करोड़|हज़ार|हजार|साल|[०-९]+)|(?:لاکھ|کروڑ|ہزار|سال|[۰-۹]+)",
    "past": r"\b(?:was|were|had|did|went|said|told|asked|got|came|took|made|happened|started|tha|thi|the|gaya|gayi|kaha|bola|hua)\b(?<!\bthe)|(?:था|थी|थे|गया|गई|कहा|बोला|हुआ)|(?:تھا|تھی|تھے|گیا|گئی|کہا|بولا|ہوا)",
    "trouble": r"\b(?:bad|wrong|worst|worry|worried|fear|risk\w*|fail\w*|problem\w*|mistake\w*|lose|losing|lost|hard|terrible|fake|broken?|crazy|trouble|danger\w*|afraid|angry|kill\w*|dead|die[ds]?|death|war|crime|crisis|collapse\w*"
               r"|bankrupt\w*|steal\w*|stole\w*|lie[ds]?|lying|scam\w*|destroy\w*|hate|attack\w*|threat\w*|debt|poor|pain\w*|suffer\w*|sick|illegal|jail|prison|galat|galti|dar|darr|maut|mar gaya|nuksan|dhokha|jhooth|jhagda|barbaad|mushkil|karz|chori)\b"
               r"|(?:गलत|ग़लत|गलती|डर|मौत|मर|नुकसान|धोखा|झूठ|झगड़ा|बर्बाद|मुश्किल|कर्ज|चोरी|जेल|खतर)|(?:غلط|غلطی|ڈر|موت|مر|نقصان|دھوکہ|جھوٹ|جھگڑا|برباد|مشکل|قرض|چوری|جیل|خطر)",
    "vague": r"\b(?:things?|stuff|something|whatever|different|various|certain|really|very|important|interesting|great|amazing|perspective|space|journey|cheez|cheezein|kuch|bahut|bohot)\b|(?:चीज़|चीज|कुछ|बहुत)|(?:چیز|کچھ|بہت)",
    "imagine": r"\b(?:imagine|example|let's say|if you|say you|picture this|maan lo|misaal|socho)\b|(?:मान लो|उदाहरण|सोचो)|(?:مان لو|مثال|سوچو)",
    "office": r"\b(?:platform|enterprise|leverage|scale|ecosystem|workflows?|capabilit\w*|infrastructure|solutions?|stack|integrat\w*|evaluat\w*|teams?|product|organizations?|conference|company|portfolio|quarter\w*|revenue|margins?)\b",
    "show": r"\b(?:thanks?|thank you|podcast|episode|(?:the|this|our|my) show|welcome|excited|subscribe|guest|listeners?|audience|shukriya|dhanyavaad|swagat|channel)\b|(?:धन्यवाद|शुक्रिया|स्वागत|चैनल|सब्सक्राइब|एपिसोड)|(?:شکریہ|خوش آمدید|چینل|سبسکرائب|قسط)",
    "advert": r"\b(?:sponsor\w*|brought to you|link|website|discount|promo|coupon|sign up|check (?:it |them )?out|go to|head (?:over )?to|visit|download|free trial|dot com|slash|today'?s partner|learn more|newsletter|pre-?order|\w+\.(?:com|ai|io|app|xyz|org|net|co))\b|(?:लिंक|वेबसाइट|डाउनलोड)|(?:لنک|ویب سائٹ|ڈاؤن لوڈ)",
    "utmost": r"\b(?:most|best|worst|biggest|ever|never|always|only|first|every|nothing|everything|entire|whole|sabse|hamesha|kabhi|sirf|pehla|pehli)\b|(?:सबसे|हमेशा|कभी|सिर्फ|पहल)|(?:سب سے|ہمیشہ|کبھی|صرف|پہل)",
}.items()}
_OPENING = ("it", "but", "number", "people", "me", "you", "past", "trouble", "utmost", "filler")
_ENDING = ("but", "trouble", "filler", "it")
#: words that point back at something said before, near the start
_BACK = re.compile(r"\b(?:that|this|it|they|them|he|she|him|those|these|which|such|there)\b", _I)
_LEAD = re.compile(r"(?:and|but|so|or|because|then|which|yeah|well|right|now|aur|lekin|toh|और|लेकिन|तो|اور|لیکن|تو)(?=[\s,])", _I)
KINDS = tuple(WORDS)
NAMES = ("start", "end", "clean", "interest", "answered", "minutes", "sentence", "asks", "asks_first", "asks_last", "own_first", "words_first", "novel", "info", "hook", "variety", "dense",
         "small", "broken", "words_last", "hangs", "lead", "torn", "points_back", "noise", *KINDS, *(f"{k}_first" for k in _OPENING), *(f"{k}_last" for k in _ENDING))


def _per_hundred(text: str, kinds: Sequence[str], words: int) -> list[float]:
    return [100 * len(WORDS[k].findall(text)) / max(8, words) for k in kinds]


class Appeal:
    """What was counted in one talk; :meth:`of` marks any run of its sentences."""

    def __init__(self, texts: Sequence[str], lines: Sequence[sense.Line], meaning: np.ndarray | None = None):
        self.n = [len(t.split()) for t in texts]
        #: the sentences' vectors from the sentence encoder, added up; None where that model is missing
        self.meaning = None
        if meaning is not None and len(meaning) == len(texts) and meaning.shape[1] >= len(MEANING) and np.abs(meaning[:, :len(MEANING)]).sum() > 0:
            self.meaning = np.vstack([np.zeros(len(MEANING)), np.cumsum(meaning[:, :len(MEANING)].astype(np.float64), axis=0)])
        self.lines = lines
        self.words = list(accumulate(self.n, initial=0))
        counts = np.array([[len(rx.findall(t)) for rx in WORDS.values()] for t in texts], np.float64).reshape(len(texts), len(WORDS))
        self.counts = np.vstack([np.zeros(len(WORDS)), np.cumsum(counts, axis=0)])
        self.flags = np.vstack([np.zeros(3), np.cumsum(np.array([[k.asks, k.small, k.broken] for k in lines], np.float64).reshape(len(lines), 3), axis=0)])
        self.content = [tu.content_words(t) for t in texts]
        self.many = list(accumulate((len(c) for c in self.content), initial=0))
        self.opens = []
        for i, t in enumerate(texts):
            head = " ".join((t + " " + (texts[i + 1] if i + 1 < len(texts) else "")).split()[:25])
            self.opens.append([min(25.0, v) for v in _per_hundred(head, _OPENING, len(head.split()))])
        self.ends = []
        for j, t in enumerate(texts):
            tail = (texts[j - 1] + " " if j else "") + t
            self.ends.append([min(25.0, v) for v in _per_hundred(tail, _ENDING, len(tail.split()))])
        #: a small first letter: the recognizer cut one sentence in two; the second half is no start
        capitals = sum(bool(re.match(r"\W*[A-Z]", t)) for t in texts) > 0.5 * len(texts)
        self.torn = [capitals and bool(re.match(r"\s*[a-z]", t)) and not re.match(r"\s*(?:i\b|https?)", t) for t in texts]
        self.back = [min(3, len(_BACK.findall(" ".join(t.split()[:8])))) for t in texts]
        self.noise = list(accumulate((len(re.findall(r"\[[^\]]{2,30}\]|\([A-Z][^)]{2,20}\)", t)) for t in texts), initial=0))
        self.lead = [bool(_LEAD.match(t.strip())) for t in texts]
        #: the weights were learned on English; in another language they only nudge
        spoken = " ".join(texts[:400])
        self.english = sum(c.isascii() for c in spoken) > 0.97 * max(1, len(spoken)) and len(re.findall(r"\b(?:the|and|of|to|is)\b", spoken, _I)) > 0.08 * max(1, len(spoken.split()))

    def row(self, i: int, j: int, said: sense.Judgement, seconds: float, scores: dict[str, float]) -> np.ndarray:
        n = j - i + 1
        words = self.words[j + 1] - self.words[i]
        asks, small, broken = (self.flags[j + 1] - self.flags[i]) / n
        first, last = self.lines[i], self.lines[j]
        total = max(1, self.many[j + 1] - self.many[i])
        own = len({w for k in range(i, j + 1) for w in self.content[k]})
        kinds = np.minimum(12.0, 100 * (self.counts[j + 1] - self.counts[i]) / max(8, words))
        return np.array([said.start, said.end, said.clean, said.interest, said.answered, seconds / 60, words / n / 20, asks, first.asks, last.asks, min(8, first.own), min(30, self.n[i]) / 30,
                         scores["novelty"], scores["information"], scores["hook"], own / total, total / max(1, words), small, min(0.1, broken), min(30, self.n[j]) / 30, last.hangs, self.lead[i],
                         self.torn[i], self.back[i], min(0.5, (self.noise[j + 1] - self.noise[i]) / n),
                         *kinds, *self.opens[i], *self.ends[j]], np.float64)

    def of(self, i: int, j: int, said: sense.Judgement, seconds: float, scores: dict[str, float]) -> float:
        """The mark the readers would likely give, 0 to 10 (most passages of a talk lie between 1 and 5)."""
        mark = ZERO + ((self.row(i, j, said, seconds, scores) - MEAN) / SPREAD) @ WEIGHT
        if self.meaning is not None:
            mark += ((self.meaning[j + 1] - self.meaning[i]) / (j - i + 1) - MIDDLE) @ MEANING
        return float(np.clip(mark, 0.0, 10.0))
