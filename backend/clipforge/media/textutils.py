"""Local text analysis for clip scoring and metadata (no model required)."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

STOPWORDS = {"a", "about", "above", "after", "again", "against", "all", "am", "an", "and", "any", "are", "aren't", "as", "at", "be", "because", "been", "before", "being", "below", "between", "both", "but", "by", "can", "can't", "cannot", "could", "couldn't", "did", "didn't", "do", "does", "doesn't", "doing", "don't", "down", "during", "each", "few", "for", "from", "further", "had", "hadn't", "has", "hasn't", "have", "haven't", "having", "he", "he'd", "he'll", "he's", "her", "here", "here's", "hers", "herself", "him", "himself", "his", "how", "how's", "i", "i'd", "i'll", "i'm", "i've", "if", "in", "into", "is", "isn't", "it", "it's", "its", "itself", "let's", "me", "more", "most", "mustn't", "my", "myself", "no", "nor", "not", "of", "off", "on", "once", "only", "or", "other", "ought", "our", "ours", "ourselves", "out", "over", "own", "same", "shan't", "she", "she'd", "she'll", "she's", "should", "shouldn't", "so", "some", "such", "than", "that", "that's", "the", "their", "theirs", "them", "themselves", "then", "there", "there's", "these", "they", "they'd", "they'll", "they're", "they've", "this", "those", "through", "to", "too", "under", "until", "up", "very", "was", "wasn't", "we", "we'd", "we'll", "we're", "we've", "were", "weren't", "what", "what's", "when", "when's", "where", "where's", "which", "while", "who", "who's", "whom", "why", "why's", "with", "won't", "would", "wouldn't", "you", "you'd", "you'll", "you're", "you've", "your", "yours", "yourself", "yourselves", "just", "also", "really", "get", "got", "going", "gonna", "go", "thing", "things", "lot", "like", "okay", "ok", "yeah", "um", "uh"}
FILLERS = {"um", "uh", "erm", "hmm", "uhm", "like", "basically", "actually", "literally", "okay", "ok", "yeah", "so",
           "right", "anyway", "kinda", "sorta"}
HOOK_OPENERS = re.compile(
    r"^(here'?s|here is|this is (why|how|the)|the (biggest|best|worst|real|secret|truth|reason|mistake|problem)|"
    r"why|how|what if|stop|never|nobody|everyone|most people|you('re| are)? (probably|doing|making)|"
    r"if you|imagine|the one|number one|my (best|top|number)|i (was|made|lost|found|doubled|quit)|let me tell you)",
    re.IGNORECASE,
)
HOOK_WORDS = {"secret", "mistake", "biggest", "best", "worst", "never", "always", "nobody", "everyone", "truth", "why",
              "how", "stop", "instantly", "simple", "proven", "surprising", "shocking", "free", "doubled", "tripled",
              "lost", "won", "failed", "hack", "rule", "tip", "warning", "number", "one", "only", "first", "last"}
EMOTION = {
    "amazing": 0.9, "incredible": 0.9, "love": 0.8, "hate": 0.8, "terrible": 0.8, "awful": 0.8, "crazy": 0.8,
    "insane": 0.9, "shocking": 0.9, "huge": 0.6, "massive": 0.7, "worst": 0.8, "best": 0.6, "fear": 0.7, "afraid": 0.6,
    "angry": 0.7, "excited": 0.7, "happy": 0.5, "sad": 0.6, "painful": 0.7, "beautiful": 0.6, "brutal": 0.8,
    "devastating": 0.9, "unbelievable": 0.9, "wow": 0.8, "lost": 0.5, "won": 0.5, "failed": 0.6, "power": 0.5,
    "dream": 0.5, "struggle": 0.6, "proud": 0.6, "scared": 0.7, "risk": 0.5, "never": 0.4, "worth": 0.4,
}
INFO_MARKERS = re.compile(
    r"\b(because|the reason|which means|that means|how to|step|steps|first|second|third|tip|lesson|example|for example|"
    r"rule|strategy|framework|mistake|percent|%|times|data|study|research|results?|so that|instead)\b", re.IGNORECASE)
CONCLUSION_MARKERS = re.compile(r"\b(that'?s (why|the|how)|so the|the key|remember|bottom line|in short|that is the|which is why|the lesson)\b", re.IGNORECASE)
#: Sentence openers that point back to something said earlier.
DANGLING_START = {"it", "this", "that", "they", "he", "she", "these", "those", "which", "also", "then", "because",
                  "plus", "as", "or", "them", "there",
                  # 0.7.15: connectors that continue an argument ("However, …" opened 2 of 5 test clips)
                  "however", "therefore", "thus", "hence", "moreover", "furthermore", "besides", "otherwise",
                  "instead", "meanwhile", "still", "yet", "consequently", "nevertheless", "nonetheless", "likewise",
                  "similarly", "additionally", "accordingly", "secondly", "thirdly", "lastly", "whereas", "although",
                  # Urdu and Hindi: but, so/therefore, then, this/that, because, and
                  "تاہم", "لیکن", "مگر", "پھر", "تو", "یہ", "وہ", "اس", "ان", "کیونکہ", "چنانچہ", "اور", "بلکہ",
                  "लेकिन", "मगर", "इसलिए", "फिर", "तो", "यह", "वह", "इस", "उस", "क्योंकि", "और", "बल्कि"}
#: Discourse markers: neutral openers ("So here is my tip") — skipped before judging the hook.
DISCOURSE = {"so", "and", "but", "now", "okay", "ok", "well", "right", "alright", "anyway", "look", "listen"}
#: True fillers at the start of a clip read as hesitation.
START_FILLERS = {"um", "uh", "erm", "hmm", "uhm", "like", "basically", "literally", "yeah", "kinda", "sorta", "dude"}
CTA_RE = re.compile(r"\b(subscribe|like and subscribe|hit the bell|link in (the )?(description|bio)|sponsor(ed)? by|"
                    r"use code|check out my|follow me|comment below|smash that)\b", re.IGNORECASE)
TRANSITION_RE = re.compile(r"\b(now let('?s| us) (talk|move|look)|moving on|next up|let('?s| us) move on|another thing|"
                           r"the next (thing|topic|point)|on to|let('?s| us) talk about)\b", re.IGNORECASE)
CALLBACK_RE = re.compile(r"\b(remember that|like i said|as i said|as i mentioned|that one|the same thing)\b", re.IGNORECASE)
NUMBER_RE = re.compile(r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand|million|percent)\b", re.IGNORECASE)
#: Letters, digits and apostrophes in any script, including the combining marks of Devanagari and
#: Arabic script (Python's ``\w`` alone splits हिंदी into ह + द). ASCII text tokenises as before.
WORD_RE = re.compile("(?:[^\\W_]|['" + "\u0300-\u036f\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e4"
                     "\u06e7\u06e8\u06ea-\u06ed\u0900-\u0903\u093a-\u094f\u0951-\u0957\u0962\u0963\u200c\u200d])+")
#: Sentence-final punctuation: Latin, Urdu/Arabic (۔ ؟) and Devanagari (। ॥), plus full-width forms.
SENTENCE_END_RE = re.compile(r"[.!?…۔؟।॥！？]['\"”’»)]*$")
#: Without punctuation (some engines, some languages) a "sentence" could run for minutes; split
#: such runs at their longest pause so clip boundaries stay possible.
MAX_SENTENCE_WORDS = 70
MAX_SENTENCE_S = 30.0


@dataclass
class Sentence:
    first: int
    last: int
    start: float
    end: float
    text: str


def tokens(text: str) -> list[str]:
    return WORD_RE.findall(text.lower())


_COUNT = r"(one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2})"
#: 0.9.0: where somebody is in their list, before they say anything: "And finally, number three, and potentially most importantly, …"
LIST_LEAD = re.compile(rf"^(?:(?:and|so|but|okay|then|now)\b,?\s+)*(?:(?:finally|lastly|firstly|secondly|thirdly|next|number {_COUNT})\b\s*[,.:]\s*"
                       rf"(?:number {_COUNT}\s*[,.:]\s*)?)(?:(?:and\s+)?(?:potentially|perhaps|maybe|probably)?\s*(?:the\s+)?(?:most|more) important(?:ly)?\s*[,.:]\s*)?", re.IGNORECASE)
#: who somebody is, which says nothing about the clip: "I'm Ashley Jenkins."
SELF_INTRO = re.compile(r"^(?:(?:hey|hi|hello|and|so)\b,?\s+)*(?:i'?m|i am|my name is|my name's|this is|mera naam|main)\s+(?-i:[A-Z][\w'-]+)(?:\s+(?-i:[A-Z][\w'-]+)){0,2}\s*(?:hai|hoon|hun)?\s*[.,!]*$", re.IGNORECASE)
#: an answer to something the viewer didn't hear
REPLY_START = re.compile(r"^(?:(?:yeah|yes|no|well|so|and|i mean)\b,?\s+)*(?:i\s+(?:would|'d|do|also|totally|completely|generally|kind of)?\s*(?:generally|totally|completely|also|kind of)?\s*(?:dis)?agree\b|"
                         r"(?:me|you) (?:too|neither|either)\b|same here\b|exactly\b|of course\b|(?:it|that)(?:'s| is| was) (?:one of|why|because|part of|also)\b)|^well,?\s+(?:it'?s|yeah|no|i)\b", re.IGNORECASE)
#: 0.9.0: small talk with the camera: "Did I say that already?", "Can you hear me?"
SMALL_TALK = re.compile(r"^(?:(?:did|didn't|have|haven't|had) i (?:already )?(?:sa(?:y|id)|mention(?:ed)?|t(?:ell|old)|ask(?:ed)?|do(?:ne)?)\b.{0,24}"
                        r"|(?:do )?you know what i(?:'m saying| mean)|(?:does|did) (?:that|this|it) make (?:any )?sense|(?:what|where) was i\b.{0,12}"
                        r"|can (?:you|everybody|everyone) (?:guys )?(?:hear|see) (?:me|this)|is (?:this|it) (?:on|working|recording))\W*$", re.IGNORECASE)
_WHOLE_ASK = {"why", "how", "what", "really", "seriously", "ready", "क्यों", "कैसे", "क्या", "کیوں", "کیسے"}


def is_stub(text: str) -> bool:
    """A word or two that belong to something else: "Quest?", "Pause." ("Why?" says something by itself)."""
    if SMALL_TALK.match(strip_discourse(text)):
        return True
    said = tokens(strip_discourse(text))
    return len(said) <= 2 and not set(said) & _WHOLE_ASK


def strip_discourse(text: str) -> str:
    """Drop leading discourse markers: "So, here is my tip" -> "here is my tip"."""
    rest = LIST_LEAD.sub("", text.strip(), count=1)
    text = rest if len(rest.split()) >= 3 else text
    words = text.strip().split()
    while words and re.sub(r"[^a-z']", "", words[0].lower()) in DISCOURSE:
        words = words[1:]
    return " ".join(words)


def content_words(text: str) -> list[str]:
    return [t for t in tokens(text) if t not in STOPWORDS and len(t) > 2 and not t.isdigit()]


def sentences(words: list[dict]) -> list[Sentence]:
    out: list[Sentence] = []
    first = 0
    for i, word in enumerate(words):
        is_last = i == len(words) - 1
        if SENTENCE_END_RE.search(word["text"]) or is_last:
            out.extend(_split_long(words, first, i))
            first = i + 1
    return out


def _split_long(words: list[dict], first: int, last: int) -> list[Sentence]:
    """One sentence, or several when an unpunctuated run is too long (split at the longest pause)."""
    span = words[first:last + 1]
    too_long = len(span) > MAX_SENTENCE_WORDS or span[-1]["end"] - span[0]["start"] > MAX_SENTENCE_S
    if not too_long or len(span) < 8:
        return [Sentence(first, last, span[0]["start"], span[-1]["end"], " ".join(w["text"] for w in span))]
    # Longest gap, keeping at least 3 words on each side.
    cut = max(range(first + 2, last - 2), key=lambda k: words[k + 1]["start"] - words[k]["end"])
    return _split_long(words, first, cut) + _split_long(words, cut + 1, last)


def idf_table(docs: list[str]) -> dict[str, float]:
    df: Counter[str] = Counter()
    for doc in docs:
        df.update(set(content_words(doc)))
    n = max(1, len(docs))
    return {term: math.log((1 + n) / (1 + count)) + 1.0 for term, count in df.items()}


def keywords(text: str, top_k: int = 8) -> list[str]:
    """RAKE-style key phrases: split on stopwords/punctuation, score by degree/frequency."""
    phrases: list[list[str]] = []
    for chunk in re.split(r"[.,!?;:()\n\"]", text.lower()):
        current: list[str] = []
        for token in WORD_RE.findall(chunk):
            if token in STOPWORDS or token in FILLERS or len(token) < 3 or token.isdigit():
                if current:
                    phrases.append(current)
                current = []
            else:
                current.append(token)
        if current:
            phrases.append(current)
    freq: Counter[str] = Counter()
    degree: Counter[str] = Counter()
    for phrase in phrases:
        for word in phrase:
            freq[word] += 1
            degree[word] += len(phrase) - 1
    scores: dict[str, float] = {}
    for phrase in phrases:
        if len(phrase) > 4:
            continue
        key = " ".join(phrase)
        scores[key] = max(scores.get(key, 0.0), sum((degree[w] + freq[w]) / freq[w] for w in phrase))
    cta_words = {"subscribe", "follow", "comment", "notification", "bell", "sponsor", "description", "channel", "video"}
    scores = {k: v for k, v in scores.items() if not (set(k.split()) & cta_words)}
    ranked = sorted(scores.items(), key=lambda kv: (kv[1], len(kv[0])), reverse=True)
    result: list[str] = []
    for phrase, _ in ranked:
        if not any(phrase in existing or existing in phrase for existing in result):
            result.append(phrase)
        if len(result) >= top_k:
            break
    return result


def title_case(text: str) -> str:
    small = {"a", "an", "the", "and", "but", "or", "for", "nor", "on", "at", "to", "by", "of", "in", "vs", "with"}
    words = text.split()
    return " ".join(w if (i and w.lower() in small) else (w[:1].upper() + w[1:]) for i, w in enumerate(words))
