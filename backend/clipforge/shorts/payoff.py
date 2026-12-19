"""Moment completion (0.7.20): a clip ends when its moment is over, not at a round number.

Editors cut after the payoff: the punchline and the laugh, the jump *and* the landing, the
question *and* its answer. ``complete`` looks just past the chosen end and moves it later when
the moment is still going:

* the last sentence isn't finished (or ends on "and…", "but…") → to its end;
* the next line carries the moment on ("and then…", "until…", "which…") or is a short reaction
  ("no way", "oh my god", "haha") → that line is included;
* the room reacts right after (laughter, applause, cheering, a gasp, a shout) → through the reaction;
* nobody speaks for a while after the end but the shot goes on (an action, e.g. a jump into water)
  → to the next scene cut, or until speech starts again, so the result is seen.

Bounded: at most ``max_extra_s`` later and never past the clip's maximum length.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from ..media import textutils as tu

END_PUNCT = re.compile(r"[.!?…]['\"]?$")
DANGLING = {"and", "but", "so", "because", "or", "the", "a", "an", "to", "of", "with", "that", "which", "if", "then"}
CARRY_ON = re.compile(r"^\s*(and then|and that'?s when|so then|but then|until|which|and suddenly|and boom|"
                      r"and guess what|and he|and she|and they|and we|and i|then)\b", re.IGNORECASE)
REACTION = re.compile(r"^\s*(no way|oh my god|oh my gosh|omg|wow|whoa|ha(ha)+|what\??!?|yes+!?|let'?s go|"
                      r"oh no|are you serious|that'?s crazy|insane)\b", re.IGNORECASE)
REACTION_EVENTS = ("laughter", "applause", "cheering", "gasp", "shout", "crowd")


@dataclass
class MomentPlan:
    end: float
    changes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def _after(words: list[dict], t: float) -> list[dict]:
    return [w for w in words if w["start"] >= t - 1e-6]


def _sentence_containing(words: list[dict], t: float) -> tuple[float, str] | None:
    """End and text of the sentence that is being spoken at ``t`` (None between sentences)."""
    for sent in tu.sentences(words):
        if sent.start + 0.05 < t < sent.end - 0.1:  # really mid-sentence (a cut in the pause after it is fine)
            return sent.end, sent.text
    return None


def _after_end(words: list[dict], end: float) -> float:
    """A cut just after ``end``, inside the pause, never into the next word."""
    nxt = next((w["start"] for w in words if w["start"] >= end - 1e-6 and w["end"] > end + 1e-6), None)
    return round(min(end + 0.15, (nxt - 0.02) if nxt is not None else end + 0.15), 3)


def _next_sentence(words: list[dict], t: float) -> tuple[float, float, str] | None:
    rest = _after(words, t)
    if not rest:
        return None
    sents = tu.sentences(rest)
    return (sents[0].start, sents[0].end, sents[0].text) if sents else None


def _reaction_end(events: list[dict], t: float, *, window_s: float = 2.5, min_score: float = 0.3) -> float | None:
    """When a reaction that starts within ``window_s`` after ``t`` dies down."""
    hits = sorted(e["t"] for e in events
                  if t - 0.5 <= e.get("t", -1) <= t + window_s and any(e.get(k, 0) >= min_score for k in REACTION_EVENTS))
    if not hits:
        return None
    last = hits[0]
    for e in sorted(events, key=lambda e: e.get("t", 0)):
        et = e.get("t", 0)
        if et <= last:
            continue
        if et - last <= 1.2 and any(e.get(k, 0) >= min_score for k in REACTION_EVENTS):
            last = et
        elif et - last > 1.2:
            break
    return last + 1.0


def _action_going_on(visual: list[dict], start: float, end: float, a: float, b: float) -> bool:
    """More movement on screen in ``a..b`` than is usual for the clip (someone running, jumping,
    falling), so the quiet part is an action, not dead air."""
    clip = sorted(v.get("motion", 0.0) for v in visual if start <= v.get("t", -1) <= end)
    window = [v.get("motion", 0.0) for v in visual if a <= v.get("t", -1) <= b]
    if len(clip) < 4 or not window:
        return False
    usual = clip[len(clip) // 2]
    return max(window) >= max(4.0, 1.4 * usual)


def complete(words: list[dict], start: float, end: float, *, scenes: list[dict] | None = None,
             events: list[dict] | None = None, visual: list[dict] | None = None, max_s: float = 58.0, max_extra_s: float = 12.0,
             source_end: float | None = None) -> MomentPlan:
    plan = MomentPlan(end=end)
    limit = min(start + max_s, end + max_extra_s, source_end if source_end else float("inf"))
    if limit <= end + 0.05:
        return plan
    t = end
    for _ in range(3):  # a moment can chain: line → reaction → result
        moved = False
        inside = _sentence_containing(words, t)
        last = [w for w in words if w["end"] <= t + 0.05 and w["end"] > start]
        dangling = bool(last) and (tu.tokens(last[-1]["text"]) or [""])[-1] in DANGLING
        if inside and inside[0] <= limit:
            t, moved = _after_end(words, inside[0]), True
            plan.changes.append("finished the last sentence")
        elif dangling or (last and not END_PUNCT.search(last[-1]["text"])):
            nxt = _next_sentence(words, t)
            if nxt and nxt[0] - t < 1.0 and nxt[1] <= limit:
                t, moved = _after_end(words, nxt[1]), True
                plan.changes.append("finished the thought it was in the middle of")
        nxt = _next_sentence(words, t)
        if nxt and nxt[0] - t < 1.5 and nxt[1] <= limit and (CARRY_ON.search(nxt[2]) or
                                                             (REACTION.search(nxt[2]) and nxt[1] - nxt[0] < 2.5)):
            t, moved = _after_end(words, nxt[1]), True
            plan.changes.append(f"kept the line that carries the moment: \"{nxt[2][:40]}\"")
        react = _reaction_end(events or [], t)
        if react and t + 0.3 < react <= limit:
            t, moved = react, True
            plan.changes.append("kept the reaction after the payoff")
        nxt = _next_sentence(words, t)
        quiet = (nxt[0] - t) if nxt else (limit - t)
        if quiet >= 1.5 and _action_going_on(visual or [], start, end, t, t + min(quiet, 6.0)):
            # nobody speaks: the picture carries the moment (an action and its result) until the shot changes
            cut = next((s["start"] for s in (scenes or []) if t + 0.5 < s.get("start", 0) <= t + 8.0), None)
            target = cut + 0.3 if cut else min(t + quiet - 0.2, t + 6.0)
            target = min(target, limit, (nxt[0] - 0.2) if nxt else limit)
            if target > t + 0.5:
                t, moved = target, True
                plan.changes.append("let the action play out to " + ("the next shot" if cut else "the next words"))
        if not moved:
            break
    if t > end + 0.05:
        plan.end = round(t, 3)
        plan.changes.insert(0, f"ended {t - end:+.1f} s later, when the moment is over")
    return plan
