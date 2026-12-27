"""0.10.0: does a stretch of talk make sense to somebody who hasn't seen the rest, and is there anything in it?

Read by hand, 20 of 25 clips the older scores chose from five podcasts were no good on their own: they opened with "And how is that
design going to…", answered a question nobody had heard, or stopped in the middle of a thought. The scores liked any sentence with
"how" in it, "How are you doing? Good. Thanks for having me." included. This module judges what they didn't:

* the start: does it point back to something the viewer didn't hear ("those two things", "he", "as I said")?
* the end: is the thought finished, and does the talk really move on after it?
* what lies between: greetings, thanks, adverts and half sentences, or a story, a claim, a turn, something to use?

Rules only, no model: it runs in milliseconds on any PC. English, Hindi and Urdu, in their own script and in Latin letters.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from . import textutils as tu

_I = re.IGNORECASE

# ------------------------------------------------------------------ the start
#: Points back in so many words.
_CALLBACK = re.compile(
    r"\b(?:as|like) (?:i|we|you) (?:just |already )?(?:said|mentioned|talked|discussed|saw)\b|\b(?:i|you|we) (?:just |already )?(?:mentioned|touched on|talked about|brought up)\b"
    r"|\bwhat you (?:just |were )?(?:said|saying|described?)\b|\b(?:to|on) (?:your|that|this) (?:point|note)\b|\bspeaking of (?:that|which|this)\b|\bgoing back to\b|\bback to (?:that|the|your)\b"
    r"|\bthe (?:same|other one|other side|latter|former|two of (?:them|those))\b|\bboth of (?:them|those|these)\b|\bcombine the two\b|\bthe two(?=[,.?!]|\s+(?:together|are|is|of)\b)"
    r"|\bbecause of (?:that|this)\b|\b(?:besides|apart from|other than|aside from|instead of|in addition to|on top of) (?:that|this|those)\b|\b(?:earlier|previously)\b"
    r"|\b(?:do|does|did|doing) (?:that|so)\b|\b(?:that|this) (?:way|kind of|sort of|type of)\b|\bthat one\b|\beach of (?:them|those|these)\b|\bso (?:definitely|totally|exactly)\b"
    r"|(?:जैसा (?:कि )?(?:मैंने|मैं|आपने)|वही (?:बात|चीज)|उसी|इसी (?:वजह|लिए)|जैसा (?:की )?बताया)|(?:جیسا کہ|اسی (?:وجہ|لیے)|وہی (?:بات|چیز))|\b(?:jaisa (?:ki |ke )?(?:maine|aapne|mene)|wahi (?:baat|cheez)|isi (?:liye|wajah)|usi)\b", _I)
_NOT_THINGS = r"(?:year|week|month|morning|evening|night|time|day|country|world|city|guy|man|woman|girl|kid|podcast|video|channel|episode|summer|winter|moment when|is|was|are|were|will|has|can|would|means?|day)"
#: "that design", "those two things": a thing the viewer never saw. "I think that people…" is not one.
_THAT_THING = re.compile(rf"(?:^|\b(?:is|are|was|were|will|does|do|did|of|in|on|with|for|about|to|from|at|by|into|behind|like|see|want|and|so|but|how|why)\s+)"
                         rf"(?:that|this)\s+(?!{_NOT_THINGS}\b|people|they|he|she|we|you|i\b|it\b|there|if|when|because|not|how|why|what|where|the\b|a\b|an\b)[a-z]{{3,}}", _I)
_THOSE_THING = re.compile(rf"\b(?:those|these|such an?|such)\s+(?!{_NOT_THINGS}\b|days|people|guys)(?:\w+)", _I)
_WHO = re.compile(r"\b(?:he|she|him|they|them|his|her|their)(?:'(?:s|d|ll|re|ve))?\b", _I)
_IT = re.compile(r"\b(?:it|that|this|that's|it's)\b(?!\s+(?:turns out|takes|took|'?s (?:hard|easy|crazy|funny|important|true|time|so (?:hard|easy))|people|the\b|you\b|we\b|i\b|they\b))", _I)
_PERSON = re.compile(r"\b(?:my|our|a|the|his|her|this|one|some|every|any|their|your)\s+(?:\w+\s+){0,2}(?:friend|father|mother|mom|dad|brother|sister|wife|husband|boss|man|woman|guy|girl|boy|kid|kids|son|daughter|"
                     r"people|person|team|company|companies|coach|teacher|doctor|customer|customers|client|clients|user|users|player|players|parents|family|police|founder|employees?|developers?|attackers?|friends)\b|\bpeople\b|\beveryone\b|\bsomeone\b|\bsomebody\b|\bpeople who\b", _I)
_NAME = re.compile(r"(?<=[a-z,] )(?!I\b|I'|OK\b)[A-Z][\w'-]+")
_LINK = re.compile(r"^(?:and|but|so|or|because|which|then|also|plus|therefore|again|yeah|yes|no|right|exactly|well|now)\b,?\s*", _I)
_ANSWERING = re.compile(r"^(?:yeah|yes|no|yep|nope|sure|exactly|absolutely|definitely|totally|right|correct|true|agreed|i agree|good question|great question|very good|of course|haan|ji|nahi|bilkul|sahi|"
                        r"हाँ|हां|जी|नहीं|बिल्कुल|सही|ہاں|جی|نہیں|بالکل|صحیح)\b", _I)

# ------------------------------------------------------------------ housekeeping
_HOUSE = re.compile(
    r"\b(?:how are you(?: doing)?(?: today)?|thanks? (?:you )?(?:so much |again )?for (?:having|joining|being|coming|watching|listening|tuning)|(?:great|good|lovely|glad|happy|delighted|excited|pleasure) to (?:have you|be here|be at|see you|meet you)"
    r"|welcome (?:back |to |everyone|everybody)|(?:please )?(?:like and )?subscribe|hit the (?:bell|like)|link in (?:the )?(?:description|bio|show notes)|(?:in the )?show notes|sponsor(?:ed|s)?\b|use (?:the |my )?(?:promo |discount )?code"
    r"|(?:today's|this|next|last|our|the) (?:episode|show)|on (?:the|this|our) (?:show|podcast)|before we (?:start|begin|get started|dive|jump|wrap)|let'?s (?:dive|jump|get) (?:right |straight )?(?:in|into it|started)|without further ado"
    r"|(?:if you are|if you're|you're|for those) watching (?:this )?on youtube|where can (?:people|folks|listeners|our listeners|everyone) (?:find|follow|go|learn|connect|reach|keep)|(?:follow|find|connect with) (?:me|us|you|him|her|them) on|check (?:out|them out|it out)\b[^.?!]{0,60}(?:\b(?:at|on) \w+[. ]|link|website|slash)|\b(?:link|www)\.\w+|slash [a-z]\b|(?:a |huge |big )fans? of (?:them|their)\b|thanks?(?: you)?(?: so much)?,? (?:\w+,? )?for (?:sitting|taking|sharing|the time|your time|this)|on linkedin\b|kick (?:off|things off|us off)|(?:introduce|tell us about) yourself"
    r"|(?:our|my|your) (?:guest|co-?host|host|listeners|viewers|audience)\b|joining (?:me|us)|see you (?:next|in the next)|(?:that's|that is) (?:all|it) for (?:today|this)|time for (?:one|a) (?:last|final|more) question|can you hear me|quick break|right after this"
    r"|love to (?:kick|start|begin|ask|hear)|i'?d love to (?:kick|start|ask|dive)|chain of (?:thought )?podcast|aaj ke (?:episode|video|podcast)|channel ko subscribe|video ko like|swagat hai|shukriya|dhanyavaad)"
    r"|(?:सब्सक्राइब|स्वागत है|आज के (?:एपिसोड|वीडियो|पॉडकास्ट)|धन्यवाद|शुक्रिया|नमस्कार|नमस्ते)|(?:سبسکرائب|خوش آمدید|شکریہ|السلام علیکم|آج کی (?:ویڈیو|قسط))", _I)

# ------------------------------------------------------------------ the end
_HANGS = re.compile(r"\b(?:a|an|the|to|of|for|with|and|or|but|so|because|if|that|which|who|is|are|was|were|be|been|have|has|had|will|would|can|could|should|my|your|his|her|their|our|its|i|we|they|he|she|"
                    r"gives me|like|at|from|into|than|as|by|about|when|where|just|very|really|i'm|we're|they're|it's|that's|there's|don't|and then|have been|you know|i mean|sort of|kind of|matlab|ki|ke|ka|aur|toh?|lekin)\W*$", _I)
_FORWARD = re.compile(r"^(?:(?:and|so|but|now|okay)\b,?\s+)*(?:for (?:example|instance)|let me (?:give|tell|show|explain)|i'?ll (?:give|tell|show)|here'?s (?:an|another|the) (?:example|thing|other)|one more|another (?:thing|one|example)|i (?:also )?(?:want|wanted|think|mean),? (?:to |also )|"
                      r"i also\b|the (?:other|second|third|next|first) (?:thing|one|reason|part|point)|number (?:one|two|three|four|\d+)\b|and then\b|first(?:ly|\s+of all)?,|second(?:ly)?,|let'?s (?:say|see|take|talk)|imagine\b|say you\b|"
                      r"if you (?:look|think|take|see)|मान लो|उदाहरण|misaal|maan lo|jaise ki)\b", _I)
#: "…in, like, two or three categories.": the list it announces comes after the end.
_PROMISES = re.compile(r"\b(?:two|three|four|five|six|a few|a couple(?: of)?|several|some|\d)\s+(?:\w+\s+){0,2}(?:categories|things|ways|reasons|parts|points|steps|types|kinds|layers|options|examples|questions|rules|tips|pillars|buckets|baatein|cheezein|wajah|tareeke)\W*$"
                       r"|\b(?:as follows|the following|here'?s (?:how|why|what|the thing)|let me explain)\W*$|(?:दो|तीन|चार|कुछ) (?:बातें|चीज़ें|चीजें|वजह|तरीके)\W*$|(?:دو|تین|چار|کچھ) (?:باتیں|چیزیں|وجہ|طریقے)\W*$", _I)
_SMALL_END = re.compile(r"^(?:yeah|yes|no|right|okay|ok|sure|exactly|totally|wow|nice|cool|great|awesome|absolutely|got it|i see|mm-?hmm|uh-?huh|thank you|thanks|haan|achha|theek hai|sahi|hmm+)\b(?:\W+\w+){0,3}\W*$", _I)
_CONTINUES = re.compile(r"^(?:and|because|which|or|so that|then|also|plus|that's (?:why|how|what|the)|this (?:is|means)|it(?:'s|\s)|they\b|he\b|she\b|that\b|those\b|these\b|for (?:example|instance)|like\b|meaning|but\b|"
                        r"aur|kyunki|kyonki|lekin|jisse|और|क्योंकि|लेकिन|तो|اور|کیونکہ|لیکن|تو)\b", _I)
_LANDS = re.compile(r"\b(?:that'?s (?:why|how|what|the (?:key|point|difference|reason|whole|real|secret|thing))|the (?:key|point|lesson|moral|bottom line|takeaway|truth) is|bottom line|at the end of the day|which is why|so (?:remember|always|never|don't|stop|just)|"
                    r"it changed (?:my|our|everything)|(?:and|so) (?:i|we) (?:won|made it|did it|never|got)|i'?ll never forget|that was it|and it worked|it works|that's it|game over|"
                    r"isliye|yahi (?:wajah|baat|sach)|bas yahi)\b|(?:इसलिए|यही (?:वजह|बात|सच|है)|बस इतना)|(?:اسی لیے|یہی (?:وجہ|بات|سچ))", _I)

# ------------------------------------------------------------------ something in it
#: What makes people stay, each kind counted once per sentence and with less and less gain.
INTEREST: dict[str, re.Pattern[str]] = {
    "turn": re.compile(r"\b(?:but (?:actually|in reality|the truth|the thing is|here'?s|what (?:people|most|nobody))|(?:most|many|a lot of) people (?:think|believe|don't|get|assume)|everyone (?:thinks|says|told)|nobody (?:talks|tells|knows|told)|people aren'?t (?:really )?talking|"
                       r"turns out|the (?:opposite|truth|irony|reality|problem) is|it'?s not (?:about|even about)|not because|contrary|surprising(?:ly)?|believe it or not|the crazy (?:thing|part)|here'?s (?:the|what)|what (?:nobody|most people)|i (?:used to think|was wrong|thought)|myth|wrong about|"
                       r"log (?:sochte|kehte) hain|sach (?:ye|yeh) hai|asal mein|haqeeqat)\b|(?:लोग (?:सोचते|कहते)|सच (?:तो )?(?:यह|ये)|असल में|हकीकत)|(?:لوگ (?:سوچتے|کہتے)|سچ (?:یہ|تو)|اصل میں|حقیقت)", _I),
    "stakes": re.compile(r"\b(?:lost|lose|losing|died?|dying|death|kill(?:ed|s)?|broke|bankrupt|fired|quit|divorce|arrest(?:ed)?|jail|prison|sued|scam(?:med)?|stole|stolen|cheat(?:ed|ing)?|fight|fought|crash(?:ed)?|fail(?:ed|ure)?|danger(?:ous)?|risk(?:ed|y)?|afraid|scared|terrified|"
                         r"cry(?:ing)?|cried|hate|regret|mistakes?|worst|never again|survive|save(?:d)? my|hacked?|attack(?:ed|ers)?|overwhelmed|can(?:'t|not) afford|mar gaya|dar|galti|nuksan|barbaad|jhagda)\b|(?:मौत|मर|डर|गलती|नुकसान|बर्बाद|झगड़ा|धोखा|हार)|(?:موت|ڈر|غلطی|نقصان|برباد|جھگڑا|دھوکہ|ہار)", _I),
    "money": re.compile(r"(?:[$€£₹]\s?\d|\b\d[\d,.]*\s?(?:dollars?|bucks|million|billion|thousand|lakhs?|crores?|rupees?|k\b|%|percent)|\b(?:million|billion|crore|lakh)s?\b|(?:लाख|करोड़|रुपये)|(?:لاکھ|کروڑ|روپے))", _I),
    "story": re.compile(r"\b(?:when i was|i remember (?:when|one|the|this)?|one (?:day|night|time|morning)|the (?:first|last) time|years? ago|months? ago|back in (?:19|20)\d\d|i was (?:sitting|standing|driving|walking|working|living|broke|like)|(?:he|she|they) (?:told|asked|called|looked at) me|i (?:told|asked) (?:him|her|them|my)|"
                        r"so i (?:said|went|walked|called|told|decided|started|started to)|and (?:he|she)'?s like|he goes|she goes|all of a sudden|suddenly|out of nowhere|i did this with|ek (?:din|baar)|jab main|mujhe yaad|achanak)\b|(?:एक (?:दिन|बार)|जब मैं|मुझे याद|अचानक)|(?:ایک (?:دن|بار)|جب میں|مجھے یاد|اچانک)", _I),
    "useful": re.compile(r"\b(?:you (?:should|need to|have to|must|can just|don't need)|(?:don't|never|always|stop|start) (?:\w+ing\b|use|do|buy|say|tell|let|go|trust|ask|make|try|give)|the (?:best|easiest|fastest|only|biggest|number one|worst) (?:way|thing|mistake|reason|advice|tip)|how to|step (?:one|two|\d)|"
                         r"my (?:advice|rule|tip|trick)|the (?:trick|secret|key|reason) (?:is|was)|if you want to|i (?:dare|promise) you|aapko|tumhe|sabse (?:accha|bada|zaroori)|tareeka)\b|(?:आपको|सबसे (?:अच्छा|बड़ा|ज़रूरी)|तरीका|कभी मत)|(?:آپ کو|سب سے (?:اچھا|بڑا|ضروری)|طریقہ|کبھی مت)", _I),
    "strong": re.compile(r"\b(?:insane|crazy|incredible|unbelievable|amazing|fascinating|shocking|mind[- ]?blow\w*|ridiculous|wild|huge|massive|brutal|genius|stupid|dumb|hilarious|embarrassing|disgusting|obsessed|literally (?:the|every|no)|"
                         r"no one|nobody|nothing|everything|impossible|the only|for the first time|ever\b|kamaal|pagal|zabardast|bakwas|khatarnak)\b|(?:कमाल|पागल|ज़बरदस्त|बकवास|खतरनाक)|(?:کمال|پاگل|زبردست|بکواس|خطرناک)", _I),
}
WHY = {"turn": "It turns around what people think", "stakes": "Something is at stake", "money": "Real numbers and money", "story": "It tells a story",
       "useful": "Advice people can use", "strong": "Strong words, strong opinion"}
_STUTTER = re.compile(r"\b(\w+(?:\s+\w+)?)\W+\1\b", _I)
_NOISE = re.compile(r"\[(?:overlap|crosstalk|inaudible|music|unclear)[^\]]*\]", _I)
_ASK_SELF = re.compile(r"^(?:(?:and|so|but|okay|now)\b,?\s+)*(?:why|how|what|when|where|who|which|do|does|did|is|are|can|could|would|should|have|has|क्या|क्यों|कैसे|کیا|کیوں|کیسے|kya|kyun|kaise)\b", _I)


@dataclass
class Line:
    """What one sentence is worth as a start, an end and as something in between (0-1 each)."""

    leans: float  # points back to what was said before
    hangs: float  # unfinished, or it opens something new
    lands: bool  # brings the thought home
    house: bool  # greetings, thanks, adverts, the show talking about itself
    small: bool  # "Yeah.", "Right."
    asks: bool
    broken: float  # stutters and noise per word
    kinds: tuple[str, ...]  # keys of INTEREST
    continues: bool  # carries on the sentence before it
    own: int  # words that say something by themselves


def _leans(text: str) -> float:
    core = text.strip()
    linked = _LINK.match(core)
    if _ANSWERING.match(core):
        return 0.9
    bare = tu.strip_discourse(core)
    score = 0.0
    head = " ".join(bare.split()[:16])
    if _CALLBACK.search(head):
        score = 0.8
    if _THAT_THING.search(head):
        score = max(score, 0.75)
    if (m := _THOSE_THING.search(head)) and not re.match(r"(?:here'?s|this is) ", bare, _I):
        score = max(score, 0.7 if m.start() < 60 else 0.4)
    who = _WHO.search(head)
    if who and not _PERSON.search(bare[:who.start()]) and not _NAME.search(bare[:who.start()]):
        score = max(score, 0.75 if who.start() < 40 else 0.45)
    it = _IT.search(" ".join(bare.split()[:7]))
    if it and not tu.HOOK_OPENERS.search(bare):
        score = max(score, 0.65 if len(tu.content_words(bare[:it.start()])) == 0 else 0.3)
    first = tu.tokens(bare)[:1]
    if first and first[0] in tu.DANGLING_START and not tu.HOOK_OPENERS.search(bare):
        score = max(score, 0.7)
    if linked and linked.group(0).strip(" ,").lower() in ("because", "which", "or", "then", "also", "plus", "again", "therefore"):
        score = max(score, 0.7)
    elif linked:  # "And", "But", "So": fine in front of a whole thought, a sign of more before a short one
        score = max(score, 0.15 if len(tu.content_words(bare)) >= 4 else 0.4)
    if core.rstrip().endswith("?") and len(tu.content_words(bare)) < 2 and not re.match(r"(?:what if|have you ever|do you want|ever wonder)", bare, _I):
        score = max(score, 0.7)  # "So why is that?", "How far did we get?"
    return min(1.0, score)


def _hangs(text: str) -> float:
    core = text.strip()
    if _HANGS.search(core) and not core.endswith("?"):
        return 0.8
    if core.endswith((",", "-", "—", "…", "...")):
        return 0.8
    if _FORWARD.match(core) or _PROMISES.search(core):
        return 0.6
    if core.endswith(("?", "؟")):
        return 0.7
    if core and not tu.SENTENCE_END_RE.search(core):
        return 0.35
    return 0.0


def lines(texts: Sequence[str]) -> list[Line]:
    """Every sentence of a talk. Where sentences normally begin with a capital, one that doesn't is the rest of another."""
    latin = [t.strip()[:1] for t in texts if t.strip()[:1].isalpha() and t.strip()[:1].isascii()]
    cased = len(latin) >= 5 and sum(c.isupper() for c in latin) / len(latin) >= 0.7
    out = [line(t) for t in texts]
    if cased:
        for made, text in zip(out, texts, strict=True):
            if text.strip()[:1].islower():
                made.leans = max(made.leans, 0.65)
    return out


def line(text: str) -> Line:
    core = _NOISE.sub(" ", text)
    words = max(1, len(core.split()))
    return Line(leans=_leans(core), hangs=_hangs(core), lands=bool(_LANDS.search(core)), house=bool(_HOUSE.search(core)), small=bool(_SMALL_END.match(core.strip())),
                asks=core.rstrip().endswith(("?", "؟")), broken=(len(_STUTTER.findall(core)) + 2 * len(_NOISE.findall(text))) / words,
                kinds=tuple(k for k, rx in INTEREST.items() if rx.search(core)), continues=bool(_CONTINUES.match(core.strip())),
                own=len(tu.content_words(core)))


@dataclass
class Judgement:
    start: float  # 1 = whoever tunes in here follows
    end: float  # 1 = the thought is finished
    clean: float  # 1 = no greetings, adverts, stutters
    interest: float  # 0-1
    kinds: list[str]
    answered: bool  # a question and its answer

    @property
    def sense(self) -> float:
        """How well it stands alone: as weak as its weakest side."""
        return round(0.6 * min(self.start, self.end, self.clean) + 0.4 * (self.start + self.end + self.clean) / 3, 3)

    def reasons(self) -> list[str]:
        out = [WHY[k] for k in self.kinds[:2]]
        if self.answered:
            out.insert(0, "A question and its whole answer")
        if self.start >= 0.8 and self.end >= 0.75:
            out.append("Makes sense by itself, from the first word to the last")
        return out


def judge(lines: Sequence[Line], i: int, j: int, *, pause_after: float = 0.0) -> Judgement:
    """Sentences i..j as a clip."""
    inside = lines[i:j + 1]
    first, last = inside[0], inside[-1]
    start = 1.0 - first.leans
    if first.small:
        start = min(start, 0.2)
    elif first.own < 2 and not first.asks and not first.kinds:
        start = min(start, 0.55)  # "That's great.", "Thanks to the models, right?": the clip hasn't begun
    if first.asks and len(inside) > 1:
        reply = next((k for k in inside[1:3] if not k.small), None)
        if first.own < 2:
            start = min(start, 0.35)
        elif reply is not None and reply.asks and inside[2:3] and inside[2].asks:
            start -= 0.15  # question after question before anything is said
    elif len(inside) > 1 and inside[1].leans >= 0.7 and first.own < 3:
        start = min(start, 0.5)

    end = 0.62 - last.hangs * 0.62
    if last.small:
        end = min(end, 0.35)
    if last.lands or (len(inside) > 1 and inside[-2].lands and not last.hangs):
        end += 0.3
    after = lines[j + 1] if j + 1 < len(lines) else None
    if after is None or after.asks or after.house or (after.small and not last.asks):
        end += 0.25 if not last.hangs else 0.05
    elif after.continues and pause_after < 0.5:
        end -= 0.22
    elif after.leans < 0.3:
        end += 0.12
    if pause_after >= 0.7 and last.hangs < 0.5:
        end += 0.15

    n = len(inside)
    house = sum(k.house for k in inside)
    small = sum(k.small for k in inside) / n
    broken = sum(k.broken for k in inside) / n
    clean = 1.0 - min(1.0, 0.45 * house + (0.35 if first.house or (n > 1 and inside[1].house) else 0.0)) - 0.5 * max(0.0, small - 0.15) - min(0.5, 6 * max(0.0, broken - 0.01))

    count: dict[str, float] = {}
    for at, k in enumerate(inside):
        for kind in k.kinds:
            count[kind] = count.get(kind, 0.0) + (1.6 if at < 2 else 1.0)
    # one kind once is worth something, twice a little more; several kinds together most
    interest = sum(min(1.0, 0.6 + 0.2 * (v - 1)) for v in count.values()) / 3.0
    questions = [k for k, s in enumerate(inside) if s.asks and s.own >= 2 and not s.house]
    answered = bool(questions) and questions[0] <= 1 and n - questions[0] >= 3 and not last.asks
    weight = {"story": 1.4, "turn": 1.3, "stakes": 1.1, "useful": 1.1, "money": 1.0, "strong": 0.8}
    kinds = sorted(count, key=lambda k: count[k] * weight[k], reverse=True)

    def c(x: float) -> float:
        return round(max(0.0, min(1.0, x)), 3)

    return Judgement(c(start), c(end), c(clean), c(interest), kinds, answered)
