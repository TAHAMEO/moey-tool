"""Prompt clipping (0.8): the owner says what to clip in their own words, such as "funny moments",
"only the money clips", "her stories" or "مزاحیہ حصے", and the clip finder looks for that.

A request is read for three things, in English, Urdu, Hindi and Roman Urdu:

* **kinds of moment** (:data:`KINDS`): humour, story, advice, insight, emotion, opinion, fact, questions
  and answers. Each clip window gets a 0-1 fit for them from its sentences (word lists in
  media/lang_markers.py) and, when the audio was analysed, from laughter and applause;
* **only** ("only", "just", "sirf", "صرف", "सिर्फ"): clips that don't fit are left out, even when that
  means fewer clips;
* **the strongest only** (creator slang: "money clips", "bangers", "only the best"): fewer, stronger clips.

A topic ("about pricing") stays the request's *focus*, matched by meaning as before. With the 0.8 clip
finder the request counts for half of a clip's score (media/highlights.py), and with the AI review on the
AI also rates how well each clip fits it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: The kinds of moment a request can ask for (the same kinds the evaluation's good moments are marked
#: with, eval/clips/RUBRIC.md).
KINDS = ("humor", "story", "advice", "insight", "emotion", "opinion", "fact", "question-answer")
#: How each kind is named back to the owner ("Looking for funny moments").
LABELS = {"humor": "funny moments", "story": "stories", "advice": "advice and tips", "insight": "insights",
          "emotion": "emotional moments", "opinion": "opinions and hot takes", "fact": "facts and numbers",
          "question-answer": "questions and answers"}

# Word edges that also work for Urdu and Hindi letters (\b is unreliable around their joining marks).
_S = r"(?<![\w؀-ۿऀ-ॿ])"
_T = r"(?![\w؀-ۿऀ-ॿ])"

_KIND_WORDS = {
    "humor": "funny|funniest|humou?r|humorous|hilarious|jokes?|joking|laughs|laughing|laughter|comedy|comedic|"
             "comical|lol|witty|banter|mazah|mazahiya|mazaq|mazak|mazaaq|hansi|mazedaar|mazedar|"
             "مزاح|مزاحیہ|مذاق|ہنسی|لطیفے|لطیفہ|मज़ाक|मजाक|हँसी|हंसी|मज़ेदार|मजेदार|चुटकुले",
    "story": "stor(?:y|ies)|anecdotes?|kahani|kahaniyan|kahaniyaan|qissa|qisse|qissay|waqia|waqiat|"
             "کہانی|کہانیاں|قصہ|قصے|واقعہ|واقعات|कहानी|कहानियाँ|कहानियां|किस्सा|किस्से",
    "advice": "advice|tips|tip|tricks|lessons?|how[- ]tos?|tutorials?|takeaways?|practical|guidance|"
              "mashwara|mashware|mashwaray|naseehat|nasihat|"
              "سبق|مشورہ|مشورے|نصیحت|نصیحتیں|सलाह|टिप्स|सबक",
    "insight": "insights?|insightful|key points?|wisdom|explained|explanations?|aha moments?|"
               "بصیرت|حکمت|ज्ञान",
    "emotion": "emotional|emotions|moving|touching|sad|heartfelt|heartwarming|heartbreaking|inspiring|"
               "inspirational|motivating|motivational|tears|crying|jazbati|jazbaati|"
               "جذباتی|جذبات|भावुक|भावनात्मक|प्रेरणादायक",
    "opinion": "hot takes?|opinions?|controversial|rants?|debates?|unpopular|spicy|bold claims?|"
               "raye|رائے|राय",
    "fact": "facts?|statistics?|stats|numbers and facts|research findings|haqaiq|حقائق|तथ्य|आंकड़े",
    "question-answer": "q ?& ?a|q and a|questions? and answers?|sawal jawab|سوال جواب|सवाल जवाब",
}
_KIND_RES = {kind: re.compile(_S + f"(?:{words})" + _T, re.IGNORECASE) for kind, words in _KIND_WORDS.items()}
_ONLY = re.compile(_S + r"(?:only|just|nothing but|exclusively|sirf|sirif|faqat|صرف|فقط|सिर्फ|केवल)" + _T,
                   re.IGNORECASE)
_BEST = re.compile(_S + r"(?:money (?:clips?|moments?|shots?|parts?|bits?)|bangers?|viral (?:clips?|moments?)|"
                   r"gems|golden (?:clips?|moments?)|fire (?:clips?|moments?)|must[- ]watch|"
                   r"(?:only|just) (?:the )?(?:very )?(?:best|strongest|top|greatest))" + _T, re.IGNORECASE)
#: "only" about a topic ("only the parts about pricing", "just where she talks about money"): only clips on it.
_ONLY_TOPIC = re.compile(_S + r"(?:only|just)\s+(?:the\s+)?(?:(?:clips?|moments?|parts?|bits?)\s+)?(?:about|where|when|on)"
                         + _T, re.IGNORECASE)


@dataclass(frozen=True)
class ClipPrompt:
    """What the owner asked the clips to be: kinds of moment, only those, the strongest only."""

    text: str = ""
    kinds: tuple[str, ...] = ()
    only: bool = False
    best: bool = False

    def __bool__(self) -> bool:
        return bool(self.kinds or self.best)

    def describe(self) -> str:
        """In the owner's terms, for events and the chat ("funny moments or stories, only those")."""
        parts = [" or ".join(LABELS[k] for k in self.kinds)] if self.kinds else []
        if self.best:
            parts.append("only the strongest")
        elif self.only and self.kinds:
            parts.append("only those")
        return ", ".join(parts)


def parse(text: str | None) -> ClipPrompt:
    """Read a request ("make 3 funny clips", "sirf kahaniyan", "only the money clips") for what to clip."""
    if not text or not text.strip():
        return ClipPrompt()
    words = " ".join(text.split())[:300]
    kinds = tuple(kind for kind in KINDS if _KIND_RES[kind].search(words))
    best = bool(_BEST.search(words))
    # "only" with a kind ("only funny moments", "Q&A only") or about a topic; not "I only have 10 minutes".
    only = (bool(_ONLY.search(words)) and bool(kinds or best)) or bool(_ONLY_TOPIC.search(words))
    return ClipPrompt(words, kinds, only, best)
