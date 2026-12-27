"""Plan, review, then edit (0.7.50).

Editors don't cut first and think later. Before a clip is edited CLIPFORGE writes its plan, then
reviews the plan like a second editor would, and only then edits:

1. **Plan** (``make``): what the clip is (a tip, a story, a list, an opinion …) and what it
   promises the viewer; its beats — the hook, the moments that matter (strong words, numbers,
   reactions), the payoff; the risks to retention (a weak opening, long stretches where nothing
   changes, slow or flat speech, no payoff); and the edit that answers them (style, camera, focus
   moments, explainer cards, animations, the ending).
2. **Review** (``review``): the plan is checked against editors' rules and improved where it falls
   short — a weak hook gets the text hook, a long still stretch gets camera movement, a slow clip
   with concepts gets explainer cards, too many effects are thinned (one every ~4 s at most), a clip
   that doesn't land gets its ending checked. Every change says why.
3. **Edit**: the render follows the reviewed plan (only where the owner left the choice on Auto).

Rule-based and local (no model needed); the plan and the review are stored on the clip and shown
in My Videos.
"""

from __future__ import annotations

import itertools
import re as _re
from dataclasses import asdict, dataclass, field

from .. import styles
from ..media import textutils as tu
from . import length as slength

#: 0.7.60: a sentence that only answers something said before it
REPLY_START_RE = _re.compile(r"^(yes|yeah|yep|no|nope|i do|i did|i am|right|exactly|sure)\b[ ,.!]", _re.IGNORECASE)
#: 0.7.60: a first sentence that leans on what was said before the clip ("And how beautiful is that?")
BACK_REFERENCE_RE = _re.compile(r"^(and|but|so|or|because|which|that's|that is|this is|it's|it is|those|these|"
                                r"he|she|they|him|her|them)\b", _re.IGNORECASE)
MAX_EFFECT_RATE_S = 4.0       # at most one added effect every this many seconds, on average
STILL_LIMIT_S = 6.0           # a stretch longer than this with no change on screen is a retention risk


@dataclass
class Beat:
    kind: str                 # hook | moment | reaction | payoff
    at: float                 # seconds into the clip
    text: str


@dataclass
class Plan:
    kind: str
    promise: str
    duration_s: float
    words_per_s: float
    beats: list[Beat] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    decisions: dict = field(default_factory=dict)
    why: dict = field(default_factory=dict)
    review: list[str] = field(default_factory=list)
    emotional: bool = False
    #: 0.7.60: where the clip starts (source time) and later sentence starts the review may open on instead
    start: float = 0.0
    openings: list = field(default_factory=list)
    #: 0.7.60: where the sentence the clip starts in began (when only a few seconds earlier)
    sentence_start: float | None = None
    picture: dict = field(default_factory=dict)  # 0.8.3: what is on screen (media/picture.py)

    def to_dict(self) -> dict:
        return asdict(self)


def _span(words: list[dict], start: float, end: float) -> list[dict]:
    return [w for w in words if w["end"] > start and w["start"] < end]


def _ends_sentence(text: str) -> bool:
    """A word that closes a sentence ("but..." trails off into the next words: it does not)."""
    text = text.strip()
    if text.endswith(("...", "…")) and text.rstrip(".…").lower() in (
            "but", "and", "so", "or", "because", "if", "the", "a", "to", "of", "that", "i"):
        return False
    return bool(tu.SENTENCE_END_RE.search(text))


def make(words: list[dict], start: float, end: float, *, events: list[dict] | None = None, style: str = "",
         style_spec=None, power: dict | None = None, cuts: int = 0, picture=None) -> Plan:
    span = _span(words, start, end)
    text = " ".join(w["text"] for w in span)
    duration = max(0.1, end - start)
    rate = len(span) / duration
    kind = slength.content_type(text)
    sents = tu.sentences(span) if span else []
    first = sents[0].text if sents else ""
    promise = {
        "tip": "a useful tip the viewer can use today", "list": "a list of steps or reasons, in order",
        "story": "a story with an ending worth waiting for", "explainer": "why something is the way it is",
        "opinion": "a strong take the viewer will react to", "general": "a moment worth sharing",
        "conversation": "a real exchange: the question and the answer worth hearing",
    }[kind]
    plan = Plan(kind=kind, promise=promise, duration_s=round(duration, 1), words_per_s=round(rate, 2),
                emotional=len(set(tu.tokens(text)) & set(tu.EMOTION)) >= 2)
    if first:
        plan.beats.append(Beat("hook", 0.0, first[:120]))
    strong = sorted((((power or {}).get(w["text"].strip(".,!?;:\"'").lower(), 0.0), w) for w in span), key=lambda x: x[0])
    seen: set[str] = set()
    for score, w in reversed(strong[-6:]):
        key = w["text"].strip(".,!?;:\"'").lower()
        if key in seen:
            continue
        seen.add(key)
        if score >= 0.8:
            plan.beats.append(Beat("moment", round(w["start"] - start, 2), w["text"].strip()))
    for e in events or []:
        if start <= e.get("t", -1) <= end and any(e.get(k, 0) >= 0.3 for k in ("laughter", "applause", "cheering", "gasp")):
            plan.beats.append(Beat("reaction", round(e["t"] - start, 2), "the room reacts"))
    late = [s for s in sents if s.start >= start + duration * 0.4]
    payoff = next((s for s in reversed(late) if tu.CONCLUSION_MARKERS.search(s.text)), late[-1] if late else None)
    if payoff is not None:
        plan.beats.append(Beat("payoff", round(payoff.start - start, 2), payoff.text[:120]))
    plan.beats.sort(key=lambda b: b.at)

    # risks to retention
    # 0.7.60: an opening that is the middle of someone's sentence, or an answer without its question,
    # loses the viewer in the first second whatever comes after it
    before = [w for w in words if w["end"] <= start + 0.05]
    prev = before[-1] if before else None
    if prev is not None and start - prev["end"] < 0.8 and not _ends_sentence(prev["text"]) and not _after_a_list_lead(before):
        plan.risks.append("the clip starts in the middle of a sentence")
        # where that sentence began, when it is only a few seconds earlier
        k = len(before) - 1
        while k > 0 and not _ends_sentence(before[k - 1]["text"]) and start - before[k]["start"] <= 4.0:
            k -= 1
        if (k == 0 or _ends_sentence(before[k - 1]["text"])) and start - before[k]["start"] <= 4.0:
            plan.sentence_start = round(before[k]["start"], 3)
    elif first and REPLY_START_RE.match(first.strip()) and len(first.split()) <= 8:
        plan.risks.append("the clip opens on a reply, not on what it answers")
    elif first and BACK_REFERENCE_RE.match(first.strip()):
        plan.risks.append(f"the clip opens on \"{' '.join(first.split()[:2])} …\", which leans on what was said before it")
    hook_words = set(tu.tokens(first)) & tu.HOOK_WORDS
    if not hook_words and not tu.NUMBER_RE.search(first) and not first.strip().endswith("?"):
        plan.risks.append("the opening line has no hook word, number or question")
    gaps = [b["start"] - a["end"] for a, b in itertools.pairwise(span)]
    if gaps and max(gaps) > 2.5:
        plan.risks.append(f"a {max(gaps):.1f} s silence")
    if duration / max(1, cuts + 1) > STILL_LIMIT_S:
        plan.risks.append(f"shots run about {duration / max(1, cuts + 1):.0f} s with nothing changing on screen")
    if rate < 2.0:
        plan.risks.append(f"slow speech ({rate:.1f} words/s)")
    if payoff is None or not tu.CONCLUSION_MARKERS.search(payoff.text):
        plan.risks.append("no clear payoff line")

    # the edit that answers them (what the style already does, plus what the clip needs)
    spec = style_spec
    plan.decisions = {
        "style": style,
        "camera": "drift" if spec is not None and getattr(spec, "camera", None) == "drift" else "still",
        "focus_moments": bool(spec is not None and getattr(spec, "focus_blur", None)),
        "explainer_cards": bool(spec is not None and getattr(spec, "cards", None)),
        "animations": True,
        "text_hook": False,
        "end_on_payoff": True,
    }
    # 0.8.3: what the picture gives the viewer decides how much is drawn
    serious = styles.about_serious(text)
    kind_of = picture.kind if picture is not None else "speaker"
    plan.decisions["scenes"] = {"still": "busy", "scenery": "off"}.get(kind_of, "mix")
    plan.decisions["scenes_calm"] = serious
    if picture is not None:
        plan.picture = picture.to_dict()
        if kind_of == "still":
            plan.risks.append("the picture shows nobody and nothing moves")
    plan.why = {"style": f"the clip is {kind}: {promise}"}
    plan.start = round(start, 3)
    plan.openings = [(round(x.start, 3), x.text[:80]) for x in sents[1:6]]
    return plan


def _after_a_list_lead(before: list[dict]) -> bool:
    """0.9.0: "And finally, number three," was left out on purpose: what comes after it is a sentence of its own."""
    k = len(before) - 1
    while k > 0 and not _ends_sentence(before[k - 1]["text"]) and len(before) - k < 14:
        k -= 1
    said = " ".join(w["text"].strip() for w in before[k:]) + " "
    found = tu.LIST_LEAD.match(said)
    return bool(found and found.end() >= len(said.rstrip()))


def review(plan: Plan) -> Plan:
    """A second editor's pass: improve the plan where it falls short, and say why."""
    d, notes = plan.decisions, plan.review
    weak_start = next((r for r in plan.risks if r.startswith(("the clip starts in the middle", "the clip opens on"))),
                      None)
    if weak_start and plan.sentence_start is not None:
        d["start_at"] = round(max(0.0, plan.sentence_start - 0.05), 3)
        notes.append(f"opening: {weak_start}; it starts {plan.start - plan.sentence_start:.1f} s earlier, where "
                     "that sentence begins")
        weak_start = None
    if weak_start:
        for at, text in plan.openings:
            # only a little later (within the first 30 %), and enough clip left after it
            if at - plan.start > 0.3 * plan.duration_s or plan.start + plan.duration_s - at < 15.0:
                break
            if (REPLY_START_RE.match(text.strip()) or BACK_REFERENCE_RE.match(text.strip())
                    or len(text.split()) < 4):
                continue
            d["start_at"] = round(at - 0.05, 3)
            notes.append(f"opening: {weak_start}; it starts on a full sentence instead (\"{text[:60]}\")")
            break
    if any(r.startswith("the opening line") for r in plan.risks):
        d["text_hook"] = True
        notes.append("hook: the first line doesn't grab; a 2-4 word text hook from the clip's own words goes on frame one")
    still = next((r for r in plan.risks if r.startswith("shots run")), None)
    if still and d.get("camera") != "drift":
        d["camera"] = "drift"
        notes.append(f"camera: {still}; the camera eases slowly in on the speaker through each shot")
    elif still:
        notes.append(f"camera: {still}; the style's slow camera drift and the zooms on cuts keep the picture moving")
    if d.get("scenes") == "busy":
        notes.append("picture: nobody in view and nothing moves; animated scenes carry the clip")
    elif d.get("scenes") == "off" and plan.picture:
        notes.append("picture: the video's own pictures are the show; no scenes over them")
    if (plan.picture or {}).get("kind") == "screen":
        notes.append("picture: a screen or slides; the camera goes to where things happen on it")
    if d.get("scenes_calm"):
        d["animations"] = d["explainer_cards"] = False  # (a present for "free", a house for "home")
        notes.append("feeling: a serious subject; only facts are drawn, nothing playful")
    if any(r.startswith("slow speech") for r in plan.risks) and not d.get("explainer_cards") and not d.get("scenes_calm"):
        d["explainer_cards"] = True
        notes.append("pace: slow speech; explainer cards cut away to show what is said")
    moments = [b for b in plan.beats if b.kind == "moment"]
    if len(moments) >= 2 and not d.get("focus_moments") and plan.kind in ("story", "opinion", "explainer"):
        d["focus_moments"] = True
        notes.append("emphasis: focus pulls (background blurs) on the two strongest lines")
    if plan.kind == "story" and plan.emotional:
        d["focus_look"] = "mono"
        d["focus_moments"] = True
        notes.append("feeling: an emotional story; on its big lines the world turns grey and the speaker stays in colour")
        d["eye_focus"] = True
        notes.append("camera: on the line said straight to the viewer it moves to the speaker's eyes")
    budget = max(1, int(plan.duration_s / MAX_EFFECT_RATE_S))
    added = sum(bool(d.get(k)) for k in ("focus_moments", "explainer_cards", "animations", "text_hook")) * 2
    if added > budget:
        d["animations"] = False
        notes.append(f"restraint: a {plan.duration_s:.0f} s clip holds about {budget} effects; animations dropped")
    if "no clear payoff line" in plan.risks:
        notes.append("ending: no clear payoff line; the clip ends when the moment is over (sentence finished, "
                     "reaction kept) rather than on a fixed length")
    if any(r.startswith("a ") and "silence" in r for r in plan.risks):
        notes.append("pace: a long silence; pauses are cut (each cut checked on the waveform)")
    if not notes:
        notes.append("the plan holds: nothing to improve")
    return plan
