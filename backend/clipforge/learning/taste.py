"""Learning from the owner's 👍 / 👎 on clips — their taste.

A rating is the owner's own verdict, so unlike view counts (learning/engine.py) it needs no
experiment before it is used. What is learned stays small, bounded and explained in plain words:

* **What to look for.** A score criterion (hook, emotion, information…) that liked clips clearly have
  more of than disliked ones — a mean difference of at least ``MIN_DIFF`` with at least ``MIN_EACH``
  clips on each side — is weighted up, at most ``MAX_UP``×; one they clearly have less of, down to
  ``MAX_DOWN``×. A reason picked with ratings ("weak start", "great hook"…) given at least
  ``MIN_REASON`` times nudges its criterion by ``REASON_STEP``.
* **Length.** With ``MIN_LIKED`` liked clips, their median length becomes the preferred length (used
  when the active strategy has none of its own); "too long" / "too short" move it 10% per net vote.
* **Topics.** The words of recently liked clips join the interests the relevance score looks for;
  a 👎 with "not my topic" puts that clip's words on a list of topics to avoid.

Nothing is learned from too few ratings, the result only re-weights the same ten local criteria
(clip boundaries and quality checks are unchanged), and Settings → Clips → "Learn from my ratings"
turns it off.
"""

from __future__ import annotations

import logging
import statistics
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip
from ..media.highlights import REASONS as SCORE_REASONS
from ..media.highlights import SCORE_KEYS, SelectionRequest

log = logging.getLogger(__name__)

MIN_EACH = 3        # liked and disliked clips needed before score differences are used
MIN_LIKED = 3       # liked clips needed before their length is used
MIN_REASON = 2      # times a reason must be given before it nudges anything
MIN_DIFF = 0.08     # smallest mean score difference (0–1 scale) that counts
MAX_UP, MAX_DOWN = 1.5, 0.67
REASON_STEP = 1.15
RECENT = 300        # ratings considered (most recent first)
#: Criteria learned from score differences. "relevance" depends on each video's own topic and
#: "platform" on the requested length, so neither says much about taste.
LEARNED_KEYS = tuple(k for k in SCORE_KEYS if k not in ("relevance", "platform"))

#: Reasons the owner can pick with a rating: label, which rating it goes with, and what it nudges
#: (a score criterion, "shorter"/"longer" for length, or "avoid_topic").
REASONS: dict[str, tuple[str, int, str]] = {
    "great_hook": ("Great start", 1, "hook"),
    "useful": ("Useful", 1, "information"),
    "funny": ("Funny or emotional", 1, "emotion"),
    "weak_start": ("Weak start", -1, "hook"),
    "cut_off": ("Cut off / no ending", -1, "completeness"),
    "boring": ("Boring", -1, "emotion"),
    "too_long": ("Too long", -1, "shorter"),
    "too_short": ("Too short", -1, "longer"),
    "not_my_topic": ("Not my topic", -1, "avoid_topic"),
    "bad_picture": ("Bad picture or framing", -1, "visual"),
}


#: What ``apply`` changed, for the job log.
CHANGE_LABELS = {"weights": "what to look for", "length": "length", "topics": "topics you like",
                 "avoid": "topics to avoid"}


def reason_options() -> list[dict]:
    return [{"key": k, "label": label, "rating": rating} for k, (label, rating, _lever) in REASONS.items()]


@dataclass
class Taste:
    liked: int = 0
    disliked: int = 0
    #: Multipliers for the scoring weights (missing = unchanged).
    weights: dict[str, float] = field(default_factory=dict)
    target_s: float | None = None
    interests: list[str] = field(default_factory=list)
    avoid: list[str] = field(default_factory=list)
    #: What was learned, in plain sentences (Learning Center and the video page).
    notes: list[str] = field(default_factory=list)

    @property
    def active(self) -> bool:
        return bool(self.weights or self.target_s or self.interests or self.avoid)

    def to_dict(self) -> dict[str, Any]:
        return {"liked": self.liked, "disliked": self.disliked, "weights": self.weights, "target_s": self.target_s,
                "interests": len(self.interests), "avoid": len(self.avoid), "notes": self.notes, "active": self.active,
                "needs": _needs(self)}


def _needs(taste: Taste) -> str | None:
    """What more is needed before CLIPFORGE learns what to look for (None once it does)."""
    if taste.weights:
        return None
    if taste.liked + taste.disliked == 0:
        return "Rate a few clips with 👍 or 👎 and CLIPFORGE starts learning what you like."
    return (f"Rate at least {MIN_EACH} clips 👍 and {MIN_EACH} clips 👎 (or pick the same reason twice) and "
            "CLIPFORGE also learns what to look for in a moment.")


def _duration(clip: Clip) -> float:
    return float((clip.features or {}).get("duration") or max(0.0, clip.end_s - clip.start_s))


def _snippet(clip: Clip, limit: int = 300) -> str:
    return " ".join((clip.transcript_text or clip.hook or "").split())[:limit]


def compute(db: Session) -> Taste:
    clips = db.execute(select(Clip).where(Clip.rating.isnot(None)).order_by(Clip.rated_at.desc().nullslast())
                       .limit(RECENT)).scalars().all()
    liked = [c for c in clips if (c.rating or 0) > 0]
    disliked = [c for c in clips if (c.rating or 0) < 0]
    taste = Taste(liked=len(liked), disliked=len(disliked))
    if not clips:
        return taste

    # 1. Score criteria the liked clips clearly have more (or less) of.
    if len(liked) >= MIN_EACH and len(disliked) >= MIN_EACH:
        for key in LEARNED_KEYS:
            a = [float(c.scores[key]) for c in liked if key in (c.scores or {})]
            b = [float(c.scores[key]) for c in disliked if key in (c.scores or {})]
            if len(a) < MIN_EACH or len(b) < MIN_EACH:
                continue
            diff = statistics.fmean(a) - statistics.fmean(b)
            if abs(diff) >= MIN_DIFF:
                taste.weights[key] = round(min(MAX_UP, max(MAX_DOWN, 1 + 2.5 * diff)), 3)

    # 2. Reasons given at least MIN_REASON times.
    counts: dict[str, int] = {}
    for c in clips:
        if c.rating_reason in REASONS and REASONS[c.rating_reason][1] == (1 if (c.rating or 0) > 0 else -1):
            counts[c.rating_reason] = counts.get(c.rating_reason, 0) + 1
    for reason, n in counts.items():
        lever = REASONS[reason][2]
        if n >= MIN_REASON and lever in SCORE_KEYS:
            taste.weights[lever] = round(min(MAX_UP, taste.weights.get(lever, 1.0) * REASON_STEP), 3)

    # 3. Length.
    shift = (counts.get("too_short", 0) if counts.get("too_short", 0) >= MIN_REASON else 0) - \
            (counts.get("too_long", 0) if counts.get("too_long", 0) >= MIN_REASON else 0)
    base = statistics.median(_duration(c) for c in liked) if len(liked) >= MIN_LIKED else None
    if base is None and shift:
        base = statistics.median(_duration(c) for c in clips)
    if base:
        taste.target_s = round(max(8.0, base * (1.1 ** shift if shift > 0 else 0.9 ** -shift)), 1)

    # 4. Topics.
    taste.interests = [s for s in (_snippet(c) for c in liked[:5]) if s]
    taste.avoid = [s for s in (_snippet(c) for c in disliked if c.rating_reason == "not_my_topic")][:5]
    taste.avoid = [s for s in taste.avoid if s]
    taste.notes = _explain(taste, counts)
    return taste


def _explain(taste: Taste, counts: dict[str, int]) -> list[str]:
    notes = [f"From your ratings: {taste.liked} 👍 and {taste.disliked} 👎."]
    ups = sorted((k for k, v in taste.weights.items() if v > 1), key=lambda k: -taste.weights[k])
    downs = sorted((k for k, v in taste.weights.items() if v < 1), key=lambda k: taste.weights[k])
    if ups:
        notes.append("Looks harder for: " + "; ".join(f"{SCORE_REASONS[k].lower()} ({taste.weights[k]:.2g}×)" for k in ups) + ".")
    if downs:
        notes.append("Counts less: " + "; ".join(f"{SCORE_REASONS[k].lower()} ({taste.weights[k]:.2g}×)" for k in downs) + ".")
    if taste.target_s:
        why = []
        if counts.get("too_long", 0) >= MIN_REASON:
            why.append(f"“too long” {counts['too_long']}×")
        if counts.get("too_short", 0) >= MIN_REASON:
            why.append(f"“too short” {counts['too_short']}×")
        source = "the clips you liked" if taste.liked >= MIN_LIKED else "your ratings"
        notes.append(f"Preferred length: about {taste.target_s:.0f} s (from {source}"
                     + (f"; {', '.join(why)}" if why else "") + ").")
    if taste.interests:
        notes.append(f"Topics like the {len(taste.interests)} clip(s) you liked most recently count as more relevant.")
    if taste.avoid:
        notes.append(f"Topics like {len(taste.avoid)} clip(s) you marked “not my topic” count as less relevant.")
    return notes


def apply(taste: Taste, req: SelectionRequest) -> list[str]:
    """Use the taste for one clip selection. Returns what changed (for the job log)."""
    if not taste.active:
        return []
    changed = []
    if taste.weights:
        req.weights = {k: round(v * taste.weights.get(k, 1.0), 4) for k, v in req.weights.items()}
        changed.append("weights")
    if taste.target_s and req.target_s is None:
        req.target_s = min(req.max_s, max(req.min_s, taste.target_s))
        changed.append("length")
    if taste.interests:
        req.interests = [*req.interests, *taste.interests]
        changed.append("topics")
    if taste.avoid:
        req.avoid = [*req.avoid, *taste.avoid]
        changed.append("avoid")
    return changed


def for_selection(db: Session, req: SelectionRequest) -> list[str]:
    """Apply the owner's taste to ``req`` when "Learn from my ratings" is on (never fails a project)."""
    from ..services import app_settings

    try:
        if not app_settings.get_section(db, "clips").learn_from_ratings:
            return []
        return apply(compute(db), req)
    except Exception as exc:  # noqa: BLE001 - taste is an extra; clip picking works without it
        log.warning("Could not use clip ratings: %s", exc)
        return []
