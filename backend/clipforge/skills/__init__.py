"""Editing skills: short-form editing know-how that the AI applies to its decisions.

A skill is a named set of rules ("Hook in the first 3 seconds", "Comedy timing", "TikTok") for one
or more kinds of decision (``select`` moments, ``edit`` clips, write ``copy``, plan ``strategy``).
Before CLIPFORGE asks a model to choose clips, judge them, write titles or act in Brain Chat, it
picks the few skills that fit (:func:`select`) and adds them to the instructions
(:func:`prompt_block`). The model's answer is still validated as before — skills steer decisions,
they never bypass a check.

Skills come from ``library.BUNDLED`` (shipped) and the ``skills`` table: the owner's own skills
and changes to shipped ones (switched off, rewritten). Picking is deterministic: ``always`` skills
of the task first, then keyword hits and meaning (local embeddings) against the request or the
video's words. Each use is counted, so the Skills page shows what the AI actually relied on.
"""

from __future__ import annotations

import logging
import re
import threading
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select as sql_select

from ..db.base import session_scope, utcnow
from ..db.models import Skill as SkillRow
from .library import BUNDLED

log = logging.getLogger(__name__)

Task = Literal["select", "edit", "copy", "strategy"]
TASKS: tuple[str, ...] = ("select", "edit", "copy", "strategy")
Category = Literal["selection", "hook", "story", "editing", "captions", "titles", "audio", "visual", "platform",
                   "growth"]
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")
#: Prompt budget: the task's core skills plus at most this many matching ones, within MAX_CHARS
#: (small local models on a CPU pay for every token).
MAX_SKILLS = 3
MAX_CHARS = 2600


class Skill(BaseModel):
    slug: str = Field(pattern=SLUG.pattern)
    name: str = Field(min_length=2, max_length=80)
    category: Category = "editing"
    tasks: list[Task] = Field(min_length=1)
    keywords: list[str] = Field(default_factory=list, max_length=25)
    #: Tasks this skill applies to every time (the core rules); otherwise it is picked when relevant.
    always: list[Task] = Field(default_factory=list)
    instructions: str = Field(min_length=20, max_length=1500)
    settings: dict[str, Any] = Field(default_factory=dict)
    source: Literal["bundled", "user"] = "bundled"
    enabled: bool = True
    customized: bool = False
    uses: int = 0
    last_used_at: str | None = None

    @field_validator("always", mode="before")
    @classmethod
    def _always_tasks(cls, value: Any, info) -> Any:
        if isinstance(value, bool):  # "always": true means for every task of the skill
            return list(info.data.get("tasks") or []) if value else []
        return value or []

    @field_validator("keywords")
    @classmethod
    def _clean_keywords(cls, value: list[str]) -> list[str]:
        out = []
        for word in value:
            word = re.sub(r"\s+", " ", str(word).strip().lower())[:40]
            if word and word not in out:
                out.append(word)
        return out

    @field_validator("settings")
    @classmethod
    def _known_settings(cls, value: dict[str, Any]) -> dict[str, Any]:
        from ..services import settings_catalog

        clean = {}
        for name, setting in value.items():
            section, _, key = str(name).partition(".")
            if section not in settings_catalog.EDITABLE or settings_catalog.field(section, key) is None:
                raise ValueError(f"unknown setting {name}")
            clean[f"{section}.{key}"] = settings_catalog.coerce(section, key, setting)
        return clean


BUNDLED_SKILLS: dict[str, Skill] = {raw["slug"]: Skill(**raw) for raw in BUNDLED}


def slugify(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]
    return slug if len(slug) >= 3 else f"skill-{slug or 'new'}"


# ------------------------------------------------------------------ the effective set
def _merge(base: Skill | None, row: SkillRow) -> Skill:
    fields = {k: getattr(row, k) for k in ("name", "category", "tasks", "keywords", "always", "instructions", "settings")
              if getattr(row, k) is not None}
    if isinstance(fields.get("always"), bool):
        fields["always"] = list(fields.get("tasks") or (base.tasks if base else [])) if fields["always"] else []
    data = {**(base.model_dump() if base else {}), **fields, "slug": row.slug, "enabled": row.enabled,
            "uses": row.uses or 0, "last_used_at": row.last_used_at.isoformat() if row.last_used_at else None,
            "source": "bundled" if base else "user", "customized": bool(base and fields)}
    return Skill(**data)


def all_skills(db=None) -> list[Skill]:
    """Every skill as the AI sees it: shipped ones (with the owner's changes) and the owner's own."""
    def load(session) -> list[Skill]:
        rows = {r.slug: r for r in session.execute(sql_select(SkillRow)).scalars()}
        out = []
        for slug, skill in BUNDLED_SKILLS.items():
            out.append(_merge(skill, rows[slug]) if slug in rows else skill)
        for slug, row in rows.items():
            if slug not in BUNDLED_SKILLS:
                try:
                    out.append(_merge(None, row))
                except ValueError as exc:  # a stored skill that no longer validates is skipped, not fatal
                    log.warning("Skill %s skipped: %s", slug, exc)
        return out

    if db is not None:
        return load(db)
    with session_scope() as session:
        return load(session)


# ------------------------------------------------------------------ picking skills for a decision
_vectors: dict[str, np.ndarray] = {}
_vector_lock = threading.Lock()


def _embed(texts: list[str]) -> np.ndarray | None:
    try:
        from ..providers.embeddings import get_embedder

        return np.asarray(get_embedder().embed(texts), dtype=np.float32)
    except Exception as exc:  # noqa: BLE001 - meaning is a bonus; keywords still work
        log.debug("Skill embeddings unavailable: %s", exc)
        return None


def _skill_vector(skill: Skill) -> np.ndarray | None:
    key = f"{skill.slug}:{hash((skill.name, tuple(skill.keywords), skill.instructions[:200]))}"
    with _vector_lock:
        if key in _vectors:
            return _vectors[key]
    vec = _embed([f"{skill.name}. {' '.join(skill.keywords)}. {skill.instructions[:200]}"])
    if vec is None:
        return None
    with _vector_lock:
        _vectors[key] = vec[0]
    return vec[0]


def _is_phrase(word: str) -> bool:
    return " " in word or not word.isalnum()


def _keyword_hits(skill: Skill, lower: str, words: set[str]) -> int:
    """Phrases ("how to", "$") match as text, single words as whole words."""
    return sum(1 for keyword in skill.keywords if (keyword in lower if _is_phrase(keyword) else keyword in words))


def select(text: str, task: str, *, k: int = MAX_SKILLS, skills: list[Skill] | None = None,
           use_meaning: bool = True) -> list[Skill]:
    """The skills for one decision: the task's core (``always``) skills, then up to ``k`` whose
    keywords the text mentions (more hits first; meaning breaks ties)."""
    pool = [s for s in (skills if skills is not None else all_skills()) if s.enabled and task in s.tasks]
    if not pool:
        return []
    core = [s for s in pool if task in s.always]
    pool = [s for s in pool if task not in s.always]
    lower = f" {(text or '').lower()} "
    words = set(re.findall(r"[a-z0-9#%$&'+-]+", lower))
    query = None
    if use_meaning and (text or "").strip():
        found = _embed([text[:2000]])
        query = found[0] if found is not None else None
    scored = []
    for order, skill in enumerate(pool):
        hits = _keyword_hits(skill, lower, words)
        meaning = 0.0
        if query is not None:
            vec = _skill_vector(skill)
            if vec is not None:
                meaning = float(np.dot(query, vec) / (np.linalg.norm(query) * np.linalg.norm(vec) + 1e-9))
        # Keywords decide; meaning (local embeddings) only orders the matches — on its own it was not
        # reliable enough to pick a skill (measured: unrelated skills score within 0.1 of the right one).
        if hits > 0:
            scored.append((1.5 * min(hits, 4) + 0.5 * max(0.0, meaning), -order, skill))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return core + [skill for _score, _order, skill in scored[:k]]


class SkillsBlock(str):
    """Prompt text that remembers which skills it holds (``slugs``), so the caller can count them
    once the model has actually answered (:func:`used`)."""

    slugs: tuple[str, ...] = ()


def _block(text: str, slugs: list[str]) -> SkillsBlock:
    block = SkillsBlock(text)
    block.slugs = tuple(slugs)
    return block


def prompt_block(text: str, *, task: str, k: int = MAX_SKILLS, record: bool = False) -> SkillsBlock:
    """The skills for this decision as instructions for the model ('' when none apply). Call
    :func:`used` with the result once the model has answered (``record`` counts right away)."""
    try:
        chosen = select(text, task, k=k)
    except Exception as exc:  # noqa: BLE001 - skills improve decisions; they never block one
        log.warning("Skills unavailable: %s", exc)
        return _block("", [])
    if not chosen:
        return _block("", [])
    lines, used = [], []
    budget = MAX_CHARS
    for skill in chosen:
        line = f"- {skill.name}: {skill.instructions}"
        if len(line) > budget:
            break
        lines.append(line)
        used.append(skill.slug)
        budget -= len(line)
    if record and used:
        record_use(used)
    return _block("\n\nEditing skills to apply (the owner's house rules for this kind of decision):\n" + "\n".join(lines)
                  + "\n", used)


def used(*blocks: str) -> None:
    """The model answered with these skills in its instructions: count them."""
    slugs = [slug for block in blocks for slug in getattr(block, "slugs", ())]
    if slugs:
        record_use(list(dict.fromkeys(slugs)))


def record_use(slugs: list[str]) -> None:
    """Count that the AI relied on these skills (shown on the Skills page; feeds learning)."""
    try:
        with session_scope() as db:
            now = utcnow()
            rows = {r.slug: r for r in db.execute(sql_select(SkillRow).where(SkillRow.slug.in_(slugs))).scalars()}
            for slug in slugs:
                row = rows.get(slug)
                if row is None:
                    if slug not in BUNDLED_SKILLS:
                        continue
                    row = SkillRow(slug=slug, source="bundled", enabled=True, uses=0)
                    db.add(row)
                row.uses = (row.uses or 0) + 1
                row.last_used_at = now
    except Exception as exc:  # noqa: BLE001 - counting must never break a decision
        log.debug("Could not count skill use: %s", exc)


# ------------------------------------------------------------------ changing skills
class SkillError(ValueError):
    pass


def save(db, data: dict, *, user_id=None) -> Skill:
    """Create the owner's own skill or update one (a shipped skill keeps its slug: the change is
    stored over it and can be reset)."""
    slug = data.get("slug") or slugify(data.get("name", ""))
    row = db.get(SkillRow, slug)
    base = BUNDLED_SKILLS.get(slug)
    current = _merge(base, row) if row is not None else base
    merged = {**(current.model_dump() if current else {}), **{k: v for k, v in data.items() if v is not None},
              "slug": slug, "source": "bundled" if base else "user"}
    try:
        skill = Skill(**merged)
    except ValueError as exc:
        raise SkillError(str(exc).splitlines()[-1][:300] if str(exc) else "invalid skill") from exc
    if row is None:
        row = SkillRow(slug=slug, source=skill.source, created_by=user_id, enabled=True, uses=0)
        db.add(row)
    row.enabled = skill.enabled
    for key in ("name", "category", "tasks", "keywords", "always", "instructions", "settings"):
        value = getattr(skill, key)
        # For a shipped skill only what differs from the shipped text is stored (reset = delete the row).
        setattr(row, key, None if base is not None and getattr(base, key) == value else value)
    db.flush()
    return _merge(base, row)


def reset_or_delete(db, slug: str) -> str:
    row = db.get(SkillRow, slug)
    if slug in BUNDLED_SKILLS:
        if row is not None:
            uses, last = row.uses, row.last_used_at
            db.delete(row)
            db.flush()
            if uses:  # keep the count, drop the changes
                db.add(SkillRow(slug=slug, source="bundled", enabled=True, uses=uses, last_used_at=last))
        return "reset"
    if row is None:
        raise SkillError("No such skill.")
    db.delete(row)
    return "deleted"


class SkillDraft(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    category: Category = "editing"
    tasks: list[Task] = Field(min_length=1, max_length=4)
    keywords: list[str] = Field(default_factory=list, max_length=15)
    instructions: str = Field(min_length=20, max_length=1500)


def draft(description: str, *, user_id=None) -> dict:
    """Let the connected model write a skill from a plain description (validated; not saved)."""
    from ..providers.base import ChatMessage
    from ..providers.hub import TaskSpec, hub
    from ..security.untrusted import GUARD_INSTRUCTION, fence

    system = ("You write editing skills for CLIPFORGE, an app that turns long videos into Shorts/Reels/TikToks. A skill "
              "is a short set of concrete, checkable rules an AI editor follows. Return JSON {\"name\", \"category\", "
              "\"tasks\", \"keywords\", \"instructions\"} only. category: one of selection, hook, story, editing, "
              "captions, titles, audio, visual, platform, growth. tasks: any of select (choosing/judging moments), "
              "edit (cutting, framing, captions), copy (titles, captions, hashtags), strategy (what/when/where to "
              "post). keywords: 3-12 lowercase words or phrases that signal when the skill applies. instructions: "
              "imperative rules, 300-900 characters, no fluff. " + GUARD_INSTRUCTION)
    parsed, result = hub.complete_json(TaskSpec("skill_draft", quality=2, temperature=0.3, max_tokens=700),
                                       [ChatMessage("system", system),
                                        ChatMessage("user", fence("skill_request", description, 1500))], SkillDraft)
    data = parsed.model_dump()
    data["slug"] = slugify(parsed.name)
    return {"draft": data, "model": result.model}
