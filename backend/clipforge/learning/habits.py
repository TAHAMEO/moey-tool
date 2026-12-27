"""Adapts to how the owner works (0.7.71) — learned from what they do, not only from what they rate.

Ratings (learning/taste.py) and views (learning/engine.py) say what the owner *likes*. This module
watches what the owner *does* and makes it the default, so CLIPFORGE needs fewer corrections over time:

==================  ==========================================  =======================================
Observed            Habit (when it is clear)                     What changes
==================  ==========================================  =======================================
caption style set   the same style in >= 60% of the last         new clips get that caption style
on a clip           changes (at least 3)
editing style set   the same style in >= 60% (at least 3)        new clips get that editing style
on a clip
clip trimmed by     4+ trims, the median one at least 15%        new clips aim at the length the owner
hand                shorter or longer than CLIPFORGE's cut        trims to
post scheduled      3+ posts to a platform, half at the same     said in Brain Chat / Claude ("you
by the owner        hour                                          usually post at 6 pm"), and shown
clips approved /    10+ decisions, >= 90% approved or            said in Brain Chat; Settings suggests
rejected            <= 30% approved                               the matching publishing setting
==================  ==========================================  =======================================

Rules that keep it honest:

* Nothing is learned from a few actions; every habit says how many actions it came from.
* What the owner asks for explicitly (in a project, the chat or on a clip) always wins over a habit.
* Habits never publish anything by themselves or change a publishing setting.
* Each habit can be forgotten (its observations are deleted), and Settings → Clips → "Adapt to how I
  work" turns adapting off (observing stops too).
* Each habit is also written to memory (category ``habit``), so Brain Chat and Claude (MCP) know it,
  and it shows (and can be deleted) on the Memory page.

Everything is stored in one small app setting (``habits``): the last ``KEEP`` observations per kind.
"""

from __future__ import annotations

import logging
import statistics
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from ..db.base import utcnow
from ..db.models import AppSetting

log = logging.getLogger(__name__)

KEY = "habits"
KEEP = 40
KINDS = ("caption_style", "edit_style", "trim", "post_time", "decision")
MIN_STYLE = 3
STYLE_SHARE = 0.6
MIN_TRIMS = 4
TRIM_CHANGE = 0.15
MIN_POSTS = 3
POST_SHARE = 0.5
MIN_DECISIONS = 10

PLATFORM_NAMES = {"youtube": "YouTube", "instagram": "Instagram", "tiktok": "TikTok", "facebook": "Facebook", "linkedin": "LinkedIn", "threads": "Threads", "bluesky": "Bluesky"}


@dataclass
class Habit:
    key: str                 # e.g. "caption_style", "post_time:youtube"
    title: str               # short: "Caption style"
    text: str                # one sentence, for people, Brain Chat and memory
    evidence: str            # "picked 5 of the last 6 times"
    value: Any = None        # what is applied (a style name, seconds, an hour …)
    applies: str = ""        # what CLIPFORGE does with it
    suggestion: dict | None = None  # a setting the owner may want to change (never changed by itself)


@dataclass
class Habits:
    enabled: bool
    habits: list[Habit] = field(default_factory=list)
    observed: dict[str, int] = field(default_factory=dict)

    def get(self, key: str) -> Habit | None:
        return next((h for h in self.habits if h.key == key), None)

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "habits": [asdict(h) for h in self.habits], "observed": self.observed}


# ------------------------------------------------------------------ storage
def _state(db: Session) -> tuple[AppSetting | None, dict]:
    row = db.get(AppSetting, KEY)
    return row, (dict(row.value) if row is not None and isinstance(row.value, dict) else {})


def _save(db: Session, row: AppSetting | None, state: dict) -> None:
    if row is None:
        db.add(AppSetting(key=KEY, value=state))
    else:
        row.value = dict(state)  # a new object, so the JSON column is written
    db.flush()


def enabled(db: Session) -> bool:
    from ..services import app_settings

    return bool(getattr(app_settings.get_section(db, "clips"), "adapt_to_habits", True))


def observe(db: Session, kind: str, value: Any) -> None:
    """Note one thing the owner did. Never raises: adapting must not break the action itself."""
    if kind not in KINDS:
        return
    try:
        if not enabled(db):
            return
        row, state = _state(db)
        seen = dict(state.get("seen") or {})
        seen[kind] = [*(seen.get(kind) or []), value][-KEEP:]
        state = {**state, "seen": seen, "updated_at": utcnow().isoformat()}
        _save(db, row, state)
        # A habit appeared, changed or went away: bring the memory copy up to date (in the background).
        if {h.key: h.text for h in compute_from(state, db)} != dict(state.get("remembered_texts") or {}):
            _queue_memory_sync(db)
    except Exception:
        log.warning("Could not note a habit (%s)", kind, exc_info=True)


def forget(db: Session, key: str | None = None) -> list[str]:
    """Forget one habit (its observations) or all of them. Returns the keys forgotten."""
    row, state = _state(db)
    seen = dict(state.get("seen") or {})
    kind = None if key is None else key.split(":", 1)[0]
    if kind is None:
        gone = list(seen)
        seen = {}
    elif kind == "post_time" and ":" in key:
        platform = key.split(":", 1)[1]
        seen["post_time"] = [v for v in seen.get("post_time") or [] if not (isinstance(v, dict) and v.get("platform") == platform)]
        gone = [key]
    else:
        gone = [kind] if kind in seen else []
        seen.pop(kind, None)
    _save(db, row, {**state, "seen": seen, "updated_at": utcnow().isoformat()})
    _queue_memory_sync(db)
    return gone


# ------------------------------------------------------------------ what was learned
def compute(db: Session) -> Habits:
    _, state = _state(db)
    on = enabled(db)
    return Habits(enabled=on, habits=compute_from(state, db) if on else [],
                  observed={k: len(v or []) for k, v in (state.get("seen") or {}).items()})


def compute_from(state: dict, db: Session | None = None) -> list[Habit]:
    seen = state.get("seen") or {}
    habits: list[Habit] = []
    for kind, title, names in (("caption_style", "Caption style", _caption_names()), ("edit_style", "Editing style", None)):
        picks = [v for v in seen.get(kind) or [] if isinstance(v, str) and v and v != "auto"]
        if len(picks) < MIN_STYLE:
            continue
        value, count = Counter(picks).most_common(1)[0]
        if count < MIN_STYLE or count / len(picks) < STYLE_SHARE:
            continue
        name = (names or {}).get(value) or _edit_style_name(db, value)
        noun = "captions" if kind == "caption_style" else "editing style"
        habits.append(Habit(
            key=kind, title=title, value=value,
            text=f"Prefers the {name} {noun}" + (" for clips." if kind == "caption_style" else "."),
            evidence=f"chosen {count} of the last {len(picks)} times you changed a clip's {noun}",
            applies=f"New clips get the {name} {noun} unless you ask for another."))

    trims = [v for v in seen.get("trim") or [] if isinstance(v, list | tuple) and len(v) == 2 and v[0] and v[1]]
    if len(trims) >= MIN_TRIMS:
        ratio = statistics.median(after / before for before, after in trims)
        target = round(statistics.median(after for _, after in trims))
        if ratio <= 1 - TRIM_CHANGE or ratio >= 1 + TRIM_CHANGE:
            shorter = ratio < 1
            habits.append(Habit(
                key="trim", title="Clip length", value=target,
                text=f"Usually makes clips {'shorter' if shorter else 'longer'} than CLIPFORGE's cut — about {target} seconds.",
                evidence=f"{len(trims)} clips trimmed by hand, typically to {round(ratio * 100)}% of the original length",
                applies=f"New clips aim at about {target} seconds (a length you ask for still wins)."))

    posts = [v for v in seen.get("post_time") or [] if isinstance(v, dict) and v.get("platform")]
    for platform in sorted({p["platform"] for p in posts}):
        hours = [p["hour"] for p in posts if p["platform"] == platform and isinstance(p.get("hour"), int)]
        if len(hours) < MIN_POSTS:
            continue
        hour, count = Counter(hours).most_common(1)[0]
        if count / len(hours) < POST_SHARE:
            continue
        label = PLATFORM_NAMES.get(platform, platform)
        habits.append(Habit(
            key=f"post_time:{platform}", title=f"{label} posting time", value=hour,
            text=f"Usually schedules {label} posts around {_clock(hour)}.",
            evidence=f"{count} of the last {len(hours)} {label} posts you scheduled",
            applies="Brain Chat and Claude suggest this time when you schedule without one."))

    decisions = [v for v in seen.get("decision") or [] if v in ("approved", "rejected")]
    if len(decisions) >= MIN_DECISIONS:
        share = decisions.count("approved") / len(decisions)
        if share >= 0.9 or share <= 0.3:
            approves = share >= 0.9
            habits.append(Habit(
                key="decision", title="Approvals", value=round(share, 2),
                text=("Approves almost every clip CLIPFORGE suggests." if approves
                      else "Rejects most suggested clips — wants a stricter pick."),
                evidence=f"{decisions.count('approved')} of the last {len(decisions)} clips approved",
                applies="Said in Brain Chat; nothing is published differently.",
                suggestion=({"section": "publishing", "setting": "policy", "value": "auto_publish",
                             "label": "Publish approved-quality clips by themselves"} if approves else
                            {"section": "clips", "setting": "default_count", "value": 3,
                             "label": "Make fewer, stronger clips per video"})))
    return habits


def _caption_names() -> dict[str, str]:
    try:
        from ..media.caption_styles import STYLE_NAMES

        return dict(STYLE_NAMES)
    except Exception:  # noqa: BLE001
        return {}


def _edit_style_name(db: Session | None, key: str) -> str:
    try:
        from .. import styles as edit_styles

        custom = None
        if db is not None:
            from ..services import app_settings

            custom = app_settings.get_section(db, "clips").custom_styles
        style = edit_styles.all_styles(custom).get(key)
        name = getattr(style, "name", None) or (style.get("name") if isinstance(style, dict) else None)
        return str(name or key.replace("_", " "))
    except Exception:  # noqa: BLE001
        return key.replace("_", " ")


def _clock(hour: int) -> str:
    return f"{hour % 12 or 12} {'am' if hour < 12 else 'pm'}"


# ------------------------------------------------------------------ adapting
def adapt_clip_settings(db: Session, clips: Any) -> Any:
    """The clip settings with the owner's habits applied (a copy; the saved settings never change)."""
    try:
        learned = compute(db)
    except Exception:  # noqa: BLE001
        return clips
    update: dict[str, Any] = {}
    caption = learned.get("caption_style")
    if caption is not None and caption.value != clips.caption_style:
        update["caption_style"] = caption.value
    edit = learned.get("edit_style")
    if edit is not None and edit.value != clips.edit_style:
        update["edit_style"] = edit.value
    return clips.model_copy(update=update) if update else clips


def for_selection(db: Session, req: Any) -> list[str]:
    """Use the owner's trimming habit for one clip selection (before taste: trims are stronger)."""
    try:
        habit = compute(db).get("trim")
    except Exception:  # noqa: BLE001
        return []
    if habit is None or req.target_s is not None:
        return []
    req.target_s = min(req.max_s, max(req.min_s, float(habit.value)))
    return ["length"]


def for_chat(db: Session) -> list[str]:
    """How the owner works, in sentences, for Brain Chat (and so for Claude through MCP)."""
    try:
        return [h.text for h in compute(db).habits]
    except Exception:  # noqa: BLE001
        return []


# ------------------------------------------------------------------ observing (called by the actions)
def clip_edited(db: Session, *, before_s: float | None, after_s: float | None, caption_style: str | None,
                edit_style: str | None) -> None:
    if caption_style:
        observe(db, "caption_style", caption_style)
    if edit_style and edit_style != "auto":
        observe(db, "edit_style", edit_style)
    if before_s and after_s and abs(after_s - before_s) >= 0.5:
        observe(db, "trim", [round(before_s, 1), round(after_s, 1)])


def post_scheduled(db: Session, platform: str, local: datetime) -> None:
    observe(db, "post_time", {"platform": platform, "hour": local.hour, "weekday": local.weekday()})


def decided(db: Session, approved: int, rejected: int) -> None:
    for _ in range(min(approved, 10)):
        observe(db, "decision", "approved")
    for _ in range(min(rejected, 10)):
        observe(db, "decision", "rejected")


# ------------------------------------------------------------------ memory
def _queue_memory_sync(db: Session) -> None:
    try:
        from ..jobs import queue

        queue.enqueue(db, "learning.habits_memory", {}, dedupe_key="habits-memory", status_label="Remembering how you work",
                      priority=220, max_attempts=2)
    except Exception:
        log.debug("Could not queue the habit memory update", exc_info=True)


def sync_memory(db: Session, owner_id: str) -> dict:
    """Mirror the habits into memory (category ``habit``): add new ones, update changed, delete gone."""
    from ..memory.service import get_memory

    row, state = _state(db)
    habits = {h.key: h.text for h in (compute_from(state, db) if enabled(db) else [])}
    ids: dict[str, str] = dict(state.get("memory_ids") or {})
    texts: dict[str, str] = dict(state.get("remembered_texts") or {})
    memory = get_memory()
    added = updated = deleted = 0
    for key in [k for k in ids if k not in habits]:
        try:
            memory.delete(ids[key])
        except Exception:  # noqa: BLE001 - already deleted on the Memory page
            log.debug("Habit memory %s was already gone", ids[key])
        ids.pop(key)
        texts.pop(key, None)
        deleted += 1
    for key, text in habits.items():
        sentence = f"How I work: {text}"
        if key in ids and texts.get(key) == text:
            continue
        if key in ids:
            try:
                memory.update(ids[key], sentence)
                texts[key] = text
                updated += 1
                continue
            except Exception:  # noqa: BLE001 - deleted on the Memory page: add it again
                ids.pop(key)
        events = memory.remember(sentence, user_id=owner_id, category="habit", infer=False)
        new_id = next((e.get("id") for e in events if e.get("id")), None)
        if new_id:
            ids[key] = str(new_id)
            texts[key] = text
            added += 1
    _save(db, row, {**state, "memory_ids": ids, "remembered_texts": texts})
    return {"added": added, "updated": updated, "deleted": deleted}
