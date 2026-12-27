"""The Brain's assistant: improves clips and controls CLIPFORGE from plain language.

"Make clip 2 five seconds shorter and use karaoke captions", "give clip 1 a punchier title",
"how can I make these clips better?", "pause everything".

A language model — a local one on this PC (Ollama, LM Studio…) when connected, free and private —
reads the request with the current project's clips (scores, length, captions, quality checks) and
returns a *plan*: a reply plus steps, validated against :class:`Plan`. It never acts itself: each
step is checked here and carried out with the caller's permissions through the same code as the
buttons in the app (re-render, title edits, settings, controls). Without any model, simple
requests (clip numbers, seconds, caption styles, quoted titles) still work from a local parser.
"""

from __future__ import annotations

import logging
import re
import uuid
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from ..db.base import session_scope
from ..db.models import Clip, Message, OutputPackage, Project, Render
from ..media.caption_styles import STYLE_NAMES, STYLE_PATTERNS, CaptionStyleName
from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.hub import TaskSpec, hub
from ..security.untrusted import GUARD_INSTRUCTION, fence
from ..services import app_settings, auth, clip_edits, control
from .intents import clip_refs, wants_edit  # noqa: F401 - re-exported

log = logging.getLogger(__name__)

CaptionStyle = CaptionStyleName
DEFAULTS = ("default_count", "min_seconds", "max_seconds", "caption_style", "remove_silences", "punch_in_zoom",
            "burn_captions")


class Step(BaseModel):
    action: Literal["edit_clip", "set_title", "rerender", "change_default", "control", "set_setting", "read_settings",
                    "undo_settings", "create_skill", "clip_look", "another_look", "undo_clip", "more_clips", "open_page"]
    clip: int | None = Field(None, ge=0, le=50, description="clip number; 0 = every clip")
    trim_start_s: float | None = Field(None, ge=-60, le=120, description="seconds cut from the start (negative: start earlier)")
    trim_end_s: float | None = Field(None, ge=-60, le=120, description="seconds cut from the end (negative: end later)")
    caption_style: CaptionStyle | None = None
    burn_captions: bool | None = None
    title: str | None = Field(None, max_length=150)
    platform: Literal["youtube", "instagram", "tiktok", "facebook", "linkedin", "threads", "bluesky", "all"] | None = None
    setting: Literal["default_count", "min_seconds", "max_seconds", "caption_style", "remove_silences",
                     "punch_in_zoom", "burn_captions"] | None = None
    value: str | float | bool | list[str | float] | None = None
    control: Literal["pause", "resume", "hold_publishing", "resume_publishing"] | None = None
    #: set_setting / read_settings: any section and setting from the catalog (services/settings_catalog.py).
    section: str | None = Field(None, max_length=40)
    key: str | None = Field(None, max_length=60)
    #: create_skill: a house rule the owner describes, saved as an editing skill (clipforge/skills).
    skill_name: str | None = Field(None, max_length=80)
    instructions: str | None = Field(None, max_length=1500)
    keywords: list[str] | None = Field(None, max_length=15)
    tasks: list[Literal["select", "edit", "copy", "strategy"]] | None = None


    #: 0.8.5: clip_look: one clip's own editing; more_clips: how many; open_page: which
    look: dict[str, str] | None = None
    count: int | None = Field(None, ge=1, le=10)
    page: str | None = Field(None, max_length=30)


class Plan(BaseModel):
    reply: str = Field("", max_length=3000)
    steps: list[Step] = Field(default_factory=list, max_length=10)

    @field_validator("steps", mode="before")
    @classmethod
    def _drop_unusable(cls, value: Any) -> Any:
        # Small models sometimes add an empty or unknown step: keep the usable ones.
        if not isinstance(value, list):
            return []
        keep = []
        for item in value:
            try:
                keep.append(Step.model_validate(item))
            except ValueError:
                continue
        return keep


SYSTEM = """You are the assistant inside CLIPFORGE, an app on the owner's PC that turns long videos into \
vertical Shorts and Reels (clips) and publishes them. You help the owner improve their clips and you control the app.

Answer with JSON: {"reply": "...", "steps": [...]}. "reply" is what you tell the owner: brief, friendly, \
specific, in the owner's language. "steps" are the changes to make; use [] when only answering or advising.

Possible steps:
- {"action": "edit_clip", "clip": N, "trim_start_s": S, "trim_end_s": E, "caption_style": STYLE, "burn_captions": true/false} \
— change clip N (0 = every clip) and render it again. trim_start_s cuts S seconds from the start (negative starts earlier), \
trim_end_s cuts E seconds from the end (negative ends later). STYLE is one of signature, bold_pop, karaoke_fill, clean_lower, boxed, word_pop, highlight, \
kinetic. Leave out what does not change.
- {"action": "set_title", "clip": N, "title": "...", "platform": "youtube"|"instagram"|"tiktok"|"facebook"|"linkedin"|"threads"|"bluesky"|"all"} — a new title (max 100 characters).
- {"action": "rerender", "clip": N} — render clip N again as it is.
- {"action": "change_default", "setting": NAME, "value": V} — suggest a default for future videos (the owner confirms). \
NAME is one of default_count, min_seconds, max_seconds, caption_style, remove_silences, punch_in_zoom, burn_captions.
- {"action": "clip_look", "clip": N, "look": {KEY: VALUE}} — change how clip N is edited (0 = every clip). KEY: template (breaking_news, meme_classic, podcast_split, documentary, ..., none), \
memes (off, on, more), color_look (none, cinematic, warm, cool, moody, vivid, bw, vintage), animations (off, auto, more), sound_effects (off, auto, soft, full), transitions (off, auto), camera_moves (still, auto), word_zoom (off, on), keyword_icons (off, on).
- {"action": "another_look", "clip": N} — Auto chooses a different look for clip N. {"action": "undo_clip", "clip": N} — clip N as it was before the last change.
- {"action": "more_clips", "count": N} — make N more clips from this video. {"action": "open_page", "page": "settings"|"templates"|"schedule"|"videos"|"editing"|"connections"|"doctor"} — take the owner there.
- {"action": "control", "control": "pause"|"resume"|"hold_publishing"|"resume_publishing"} — pause or resume all work, or only publishing.
- {"action": "set_setting", "section": SECTION, "key": KEY, "value": V} — change ANY setting listed under "Settings" below (use the exact section and key, and a value of the listed type). Prefer this over change_default.
- {"action": "read_settings", "section": SECTION} — when the setting you need is in a section that is not listed below: you will be asked again with that section listed. Use only this step in that case.
- {"action": "undo_settings"} — put back the settings you changed last time.
- {"action": "create_skill", "skill_name": "...", "instructions": "...", "keywords": [...], "tasks": [...]} — save a house rule the owner describes as an editing skill that you and the editor follow from now on. tasks: select (choosing moments), edit (cutting, framing, captions), copy (titles, captions, hashtags), strategy (what/when/where to post). instructions: concrete imperative rules (100-900 characters); keywords: words that signal when it applies.

Rules: only make changes the owner asked for (or that their goal clearly needs — say which and why in "reply"). For advice, look at the clip data: scores go from 0 to 1 and the lowest \
ones are the clip's weak points (hook = first 3 seconds, completeness, emotion, clarity, novelty, ...). Good Shorts \
are 20-45 seconds with a strong first line. Never mention clips that are not listed. \
When the owner speaks about one clip that exists, use clip_look, edit_clip or set_title for it, not a setting; trim only when they ask for another length. \
Example: "clip 2 is too noisy" → {"action": "clip_look", "clip": 2, "look": {"sound_effects": "off", "memes": "off"}}: only the keys the wish is about, nothing else changes. If there is no project, help \
the owner start one (paste a YouTube or Instagram link, or attach a video). """ + GUARD_INSTRUCTION


# ----------------------------------------------------------------- context
def focus_project(db, conversation_id: str | None) -> Project | None:
    """The project this conversation is about: the latest one it started, else the latest overall."""
    if conversation_id:
        rows = db.execute(select(Message.meta).where(Message.conversation_id == uuid.UUID(conversation_id),
                                                     Message.role == "assistant")
                          .order_by(Message.created_at.desc()).limit(30)).scalars()
        for meta in rows:
            for card in (meta or {}).get("cards", []):
                if card.get("type") == "job" and card.get("project_id"):
                    project = db.get(Project, uuid.UUID(card["project_id"]))
                    if project is not None:
                        return project
    return db.execute(select(Project).order_by(Project.created_at.desc())).scalars().first()


def project_facts(db, project: Project | None) -> dict:
    """What the assistant (and the local fallback) know about the project's clips."""
    if project is None:
        return {"project": None, "clips": []}
    clips = []
    for clip in db.execute(select(Clip).where(Clip.project_id == project.id).order_by(Clip.rank)).scalars():
        render = db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")
                            .order_by(Render.created_at.desc())).scalars().first()
        scores = {k: round(float(v), 2) for k, v in (clip.scores or {}).items() if isinstance(v, int | float)}
        qc = (render.quality_report or {}) if render else {}
        decisions = (render.edit_decisions or {}) if render else {}
        packages = {p.platform: p.title for p in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id))
                    .scalars()}
        clips.append({
            "rank": clip.rank, "id": str(clip.id), "title": clip.title or "", "start": round(clip.start_s, 1),
            "end": round(clip.end_s, 1), "length": round(clip.end_s - clip.start_s, 1),
            "score": round(clip.total_score or 0.0, 2), "scores": scores,
            "weakest": sorted(scores.items(), key=lambda kv: kv[1])[:2],
            "hook_score": round(clip.hook_score, 2) if clip.hook_score is not None else None,
            "status": clip.status, "caption_style": decisions.get("caption_style"),
            "captions_burned": decisions.get("captions_burned"),
            "qc_failed": [c["name"] for c in qc.get("checks", []) if not c.get("ok")],
            "packages": packages, "opening": (clip.transcript_text or "")[:160],
        })
    return {"project": {"id": str(project.id), "title": project.title, "status": project.status_label or project.status},
            "clips": clips}


def facts_text(facts: dict) -> str:
    if not facts.get("project"):
        return "There is no project yet."
    title = fence("project_title", facts["project"]["title"] or "Untitled", 200)
    lines = [f"Current project: {title} ({facts['project']['status']})"]
    if not facts["clips"]:
        lines.append("It has no clips yet (still processing, or no clips were found).")
    for c in facts["clips"]:
        weak = ", ".join(f"{k} {v}" for k, v in c["weakest"]) or "n/a"
        lines.append(
            f"Clip {c['rank']}: {c['start']}-{c['end']} s ({c['length']} s), score {c['score']}, weakest: {weak}"
            + (f", hook {c['hook_score']}" if c["hook_score"] is not None else "")
            + f", captions {c['caption_style'] or 'default'}{'' if c['captions_burned'] is not False else ' (not burned in)'}"
            + (f", quality problems: {', '.join(c['qc_failed'])}" if c["qc_failed"] else "")
            + f", status {c['status']}\n  title: {fence('clip_title', c['title'] or '(none)', 150)}"
            + f"\n  opening words: {fence('transcript', c['opening'], 200)}")
    return "\n".join(lines)


# ----------------------------------------------------------- local parser
_NUMBER = r"(\d{1,3}(?:\.\d)?|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty)"
_WORD_NUM = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
             "ten": 10, "fifteen": 15, "twenty": 20}
_SEC = r"\s*(?:s|secs?|seconds?)\b"


def _num(value: str) -> float:
    return float(_WORD_NUM.get(value.lower(), value))


_LOCAL_SETTINGS: list[tuple[str, str, str, object]] = [
    # (pattern, section, key, value or a group reference) — the common settings changes, without a model
    (r"\b(60)\s?fps\b", "clips", "output_fps", "60"),
    (r"\b(90)\s?fps\b", "clips", "output_fps", "90"),
    (r"\b(30)\s?fps\b", "clips", "output_fps", "30"),
    (r"\b(source|original|same) (fps|frame ?rate)\b", "clips", "output_fps", "source"),
    (r"\b(turn on|enable|switch on|use)\s+(the\s+)?thinking\b|\bthinking (mode )?(on|true)\b", "ai", "local_thinking", True),
    (r"\b(turn off|disable|switch off|no)\s+(the\s+)?thinking\b|\bthinking (mode )?(off|false)\b", "ai", "local_thinking", False),
    (r"\b(whole|full) frame\b|\bframing\s+(to\s+)?fit\b", "clips", "framing", "fit"),
    (r"\b(fill the (screen|frame)|crop to fill)\b|\bframing\s+(to\s+)?fill\b", "clips", "framing", "fill"),
    (r"\b(turn on|enable|add|use)\s+(the\s+)?kinetic captions\b", "shorts", "kinetic_captions", True),
    (r"\b(turn off|disable|no)\s+(the\s+)?kinetic captions\b", "shorts", "kinetic_captions", False),
]


def local_settings_plan(text: str) -> Plan | None:
    """Common settings changes without any AI model ("make my clips 60 fps", "turn on thinking")."""
    lower = text.lower()
    steps = [Step(action="set_setting", section=section, key=key, value=value)
             for pattern, section, key, value in _LOCAL_SETTINGS if re.search(pattern, lower)]
    if m := re.search(r"\b(?:call|name|rename)\s+(?:my\s+)?(?:channel|brand)\s+(?:to\s+)?[\"“']?([^\"”'.,!?]{2,60}?)"
                      r"(?=\s+(?:and|then|also|please|&)\b|[\"”'.,!?]|$)", text, re.IGNORECASE):
        steps.append(Step(action="set_setting", section="brand", key="channel_name", value=m.group(1).strip()))
    return Plan(reply="", steps=steps) if steps else None


def local_plan(text: str, facts: dict) -> Plan | None:
    """Plain requests without any AI model: clip numbers, seconds, caption styles, quoted titles, and
    common settings."""
    lower = text.lower()
    if not clip_refs(text) and (settings := local_settings_plan(text)) is not None:
        return settings
    refs = clip_refs(text) or ([0] if re.search(r"\b(them|these|those|all)\b", lower) else [])
    if not refs and len(facts.get("clips") or []) == 1:
        refs = [1]
    if not refs:
        return None
    steps: list[Step] = []
    edit: dict[str, Any] = {}
    if m := re.search(r"\b(?:cut|trim|remove|drop|skip)\s+(?:the\s+)?(?:first|opening|beginning)\s+" + _NUMBER + _SEC, lower):
        edit["trim_start_s"] = _num(m.group(1))
    if m := re.search(r"\bstart\s+" + _NUMBER + _SEC + r"\s+(later|earlier)", lower):
        edit["trim_start_s"] = _num(m.group(1)) * (1 if m.group(2) == "later" else -1)
    if m := re.search(r"\b(?:cut|trim|remove|drop)\s+(?:the\s+)?(?:last|final|ending|end)\s+" + _NUMBER + _SEC, lower):
        edit["trim_end_s"] = _num(m.group(1))
    if m := re.search(r"\bend\s+" + _NUMBER + _SEC + r"\s+(earlier|sooner|later)", lower):
        edit["trim_end_s"] = _num(m.group(1)) * (-1 if m.group(2) == "later" else 1)
    if m := re.search(_NUMBER + _SEC + r"\s+(shorter|longer)", lower) or \
            re.search(r"(shorter|longer)\s+by\s+" + _NUMBER + _SEC, lower):
        amount, way = (m.group(1), m.group(2)) if m.group(1)[0].isdigit() or m.group(1) in _WORD_NUM else (m.group(2), m.group(1))
        edit["trim_end_s"] = _num(amount) * (1 if way == "shorter" else -1)
    for style, pattern in STYLE_PATTERNS:
        if re.search(pattern, lower) and re.search(r"caption|subtitle", lower):
            edit["caption_style"] = style
            break
    if re.search(r"\b(no|without|remove|turn off|hide)\s+(the\s+)?(burned[- ]in\s+)?(captions|subtitles)\b", lower):
        edit["burn_captions"] = False
    elif re.search(r"\b(add|burn|show|turn on)\s+(the\s+)?(captions|subtitles)\b", lower):
        edit["burn_captions"] = True
    title = None
    if m := re.search(r"(?:rename|retitle|call|title)\b[^\"“”']*?(?:to|as|:)?\s*[\"“']([^\"”']{2,150})[\"”']", text, re.IGNORECASE):
        title = m.group(1).strip()
    for ref in refs:
        if edit:
            steps.append(Step(action="edit_clip", clip=ref, **edit))
        if title:
            steps.append(Step(action="set_title", clip=ref, title=title, platform="all"))
        if not edit and not title and re.search(r"\bre-?render|render (it|them|again)\b", lower):
            steps.append(Step(action="rerender", clip=ref))
    if not steps:
        return None
    return Plan(reply="", steps=steps)


def advice(facts: dict) -> str:
    """Data-driven suggestions without a model: the weakest scores and quality problems per clip."""
    if not facts.get("clips"):
        return ""
    hints = {"hook": "a stronger first line (start on the most surprising sentence)",
             "completeness": "a cleaner ending (finish the thought)", "emotion": "a more energetic moment",
             "clarity": "less filler and fewer pauses", "novelty": "a more surprising point",
             "pacing": "faster pacing (trim pauses)", "interest": "a topic closer to what your audience likes"}
    lines = []
    for c in facts["clips"]:
        parts = []
        for name, value in c["weakest"]:
            if value < 0.5:
                parts.append(f"{name} is weak ({value}) — try {hints.get(name, 'a different moment')}")
        if c["length"] > 50:
            parts.append(f"it is long ({c['length']} s) — Shorts of 20-45 s usually keep viewers better")
        if c["qc_failed"]:
            parts.append("quality check: " + ", ".join(c["qc_failed"]))
        if parts:
            lines.append(f"• Clip {c['rank']}: " + "; ".join(parts) + ".")
    return "\n".join(lines) or "Your clips look solid: no weak scores or quality problems stand out."


# ------------------------------------------------------------------ the model
def settings_context(text: str, *, extra: list[str] | None = None) -> str:
    """The settings the request is about (current values, types, descriptions) and an index of
    the rest, for the model."""
    from ..services import settings_catalog

    # An order about one clip needs no list of settings: on a PC without a graphics card reading it takes a minute.
    about_a_clip = bool(clip_refs(text)) and not extra
    sections = [] if about_a_clip else list(dict.fromkeys([*(extra or []), *settings_catalog.relevant_sections(text)]))[:4]
    with session_scope() as db:
        listed = settings_catalog.describe(db, sections) if sections else ""
    return ("Settings (section.key = current value (type) — what it does):\n" + (listed or "(none matched)")
            + "\n\nOther settings sections (ask with read_settings):\n" + settings_catalog.index())


def model_plan(text: str, facts: dict, *, memories: list[dict], turns: list[dict], project_id: str | None,
               sections: list[str] | None = None) -> tuple[Plan, str]:
    """Ask the connected model for a plan (local models first). Raises NoProviderAvailable."""
    memory_lines = "\n".join(f"- {m['memory']}" for m in memories) or "- none"
    history = "\n".join(f"{t['role']}: {t['text']}" for t in turns[-6:])
    user = (f"{facts_text(facts)}\n\n{settings_context(text, extra=sections)}\n\nOwner preferences:\n{memory_lines}\n\n"
            + (f"Recent conversation:\n{history}\n\n" if history else "")
            + f"Owner's request: {text}")
    house_rules = _skills_prompt(text)
    plan, result = hub.complete_json(
        TaskSpec("assistant", quality=1, temperature=0.2, max_tokens=700, timeout_s=120, max_providers=1, waiting=True, repair_json=False,
                 prefer_models=("qwen3.5:9b", "qwen2.5:7b", "gemma3:4b"),  # the 3B models describe the change instead of making it
                 project_id=uuid.UUID(project_id) if project_id else None),
        [ChatMessage("system", SYSTEM + "".join(house_rules)), ChatMessage("user", user)], Plan)
    from .. import skills

    skills.used(*house_rules)
    via = f"{result.connection_name} · {result.model}"
    wanted = [st.section for st in plan.steps if st.action == "read_settings" and st.section]
    if wanted and sections is None:
        # The model asked to see another section: one more round with it listed.
        return model_plan(text, facts, memories=memories, turns=turns, project_id=project_id, sections=wanted[:2])
    plan.steps = [st for st in plan.steps if st.action != "read_settings"]
    return plan, via


def _skills_prompt(text: str) -> list:
    """Editing know-how that fits this request (clipforge/skills): how clips are cut and finished,
    and — for questions about posting — strategy. A list of skill blocks (each knows its skills)."""
    from .. import skills

    blocks = [skills.prompt_block(text, task="edit")]
    if re.search(r"\b(post|posting|publish|grow|growth|followers|views|trend|schedule|tiktok|instagram|youtube|"
                 r"facebook)\b", text, re.IGNORECASE):
        strategy = skills.prompt_block(text, task="strategy", k=2)
        relabelled = skills.SkillsBlock(strategy.replace("Editing skills to apply", "Posting skills to apply"))
        relabelled.slugs = strategy.slugs
        blocks.append(relabelled)
    return blocks


#: what must be in the order before a small model may change these: they alter the whole look of a clip
_ASKED = {
    "color_look": re.compile(r"colou?r|rang|bright|dark|dull|warm|cool|cold|cinematic|vintage|moody|vivid|black and white|film|look|style|mood|रंग|رنگ", re.IGNORECASE),
    "template": re.compile(r"template|look|style|format|design|टेम्पलेट|ٹیمپلیٹ", re.IGNORECASE),
    "edit_style": re.compile(r"style|look|design|स्टाइल|اسٹائل", re.IGNORECASE),
    "caption_style": re.compile(r"caption|subtitle|text|font|words|style|कैप्शन|کیپشن", re.IGNORECASE),
}


def _only_asked(plan: Plan, text: str) -> Plan:
    """A model asked to calm the sound also recoloured the clip (tried with a 4B one): such extras are left out."""
    kept = []
    for step in plan.steps:
        if step.action == "clip_look" and step.look:
            step.look = {k: v for k, v in step.look.items() if k not in _ASKED or _ASKED[k].search(text)}
            if not step.look:
                continue
        if step.action == "edit_clip" and step.caption_style and not _ASKED["caption_style"].search(text):
            step.caption_style = None
            step.burn_captions = None
            if not (step.trim_start_s or step.trim_end_s):
                continue
        kept.append(step)
    plan.steps = kept
    return plan


def make_plan(text: str, *, conversation_id: str | None, memories: list[dict], turns: list[dict]) -> dict:
    """The plan for one request: from the model when one is available, else from the local parser."""
    from ..providers import local_ai
    from . import orders

    with session_scope() as db:
        project = orders._which_video(db, orders.Order("edit", heard=orders._tokens(text)), conversation_id)  # a video may be named in it
        facts = project_facts(db, project)
        local_ai.auto_connect(db)  # a running Ollama is connected by itself the first time
    try:
        plan, via = model_plan(text, facts, memories=memories, turns=turns, project_id=(facts["project"] or {}).get("id"))
        return {"plan": _only_asked(plan, text), "facts": facts, "via": via}
    except NoProviderAvailable as exc:
        log.info("Assistant without a model: %s", exc)
    plan = local_plan(text, facts)
    return {"plan": plan, "facts": facts, "via": None}


# ------------------------------------------------------------------ carrying it out
def _clips_for(db, project_id: str, ref: int | None) -> list[Clip]:
    clips = db.execute(select(Clip).where(Clip.project_id == uuid.UUID(project_id)).order_by(Clip.rank)).scalars().all()
    if not clips:
        return []
    if ref in (None, 0):
        return list(clips)
    if ref == -1:
        return [clips[-1]]
    return [c for c in clips if c.rank == ref]


def execute(plan: Plan, facts: dict, *, user_id: str, role: str, from_model: bool = False) -> dict:
    """Carry out the plan's steps; returns {done: [...], problems: [...], cards: [...], jobs: [...]}.

    ``from_model``: an AI model wrote the plan. It read the project's titles and transcripts, which
    whoever made the video controls, so steps that could send, unhold or change what gets posted
    are proposed for the owner's OK instead of done (see settings_catalog.MODEL_MAY_CHANGE)."""
    done: list[dict] = []
    problems: list[str] = []
    cards: list[dict] = []
    project_id = (facts.get("project") or {}).get("id")
    user = uuid.UUID(user_id)
    for step in plan.steps:
        try:
            if step.action == "control":
                if not auth.role_at_least(role, "admin"):
                    raise PermissionError("Only an admin can pause or resume CLIPFORGE.")
                if from_model and step.control in ("resume", "resume_publishing"):
                    # Stopping is always safe; starting again is the owner's own decision.
                    say = "resume publishing" if step.control == "resume_publishing" else "resume everything"
                    problems.append(f"I didn't switch it back on myself: say “{say}” if you want that.")
                    continue
                with session_scope() as db:
                    if step.control in ("hold_publishing", "resume_publishing"):
                        switch = "disable_integration" if step.control == "hold_publishing" else "enable_integration"
                        from .intents import PUBLISH_PLATFORMS

                        for platform in PUBLISH_PLATFORMS:
                            control.apply(db, switch, user_id=user, integration=f"publish:{platform}")
                    elif step.control:
                        control.apply(db, step.control, user_id=user)
                done.append({"step": "Applied control", "detail": (step.control or "").replace("_", " ")})
                continue
            if step.action == "create_skill":
                if not auth.role_at_least(role, "editor"):
                    raise PermissionError("Only an editor can add skills.")
                from .. import skills

                with session_scope() as db:
                    # A skill goes into every later prompt for its tasks (titles and descriptions included),
                    # so one a model wrote stays off until the owner has read it and switched it on.
                    skill = skills.save(db, {"name": step.skill_name or "", "instructions": step.instructions or "",
                                             "keywords": step.keywords or [], "tasks": step.tasks or ["edit"],
                                             "category": "editing", "enabled": not from_model}, user_id=user)
                detail = (f"“{skill.name}” — switched off until you read it and switch it on in Skills" if from_model
                          else f"“{skill.name}” — used from now on")
                done.append({"step": "Saved a skill", "detail": detail})
                cards.append({"type": "link", "href": "/skills", "label": "See your skills"})
                continue
            if step.action in ("set_setting", "undo_settings"):
                if not auth.role_at_least(role, "admin"):
                    raise PermissionError("Only an admin can change settings.")
                outcome = (_set_setting(step, user, from_model=from_model) if step.action == "set_setting"
                           else _undo_settings(user))
                done += outcome["done"]
                cards += outcome["cards"]
                problems += outcome["problems"]
                continue
            if step.action == "change_default":
                if step.setting not in DEFAULTS or step.value is None:
                    continue
                value = _setting_value(step.setting, step.value)
                with session_scope() as db:
                    app_settings.get_section(db, "clips").model_validate(
                        {**app_settings.get_section(db, "clips").model_dump(), step.setting: value})
                cards.append({"type": "settings_suggestion", "section": "clips", "patch": {step.setting: value}})
                done.append({"step": "Suggested a default", "detail": f"{step.setting.replace('_', ' ')} → {value}"})
                continue
            if step.action in ("clip_look", "another_look", "undo_clip", "more_clips", "open_page"):
                _order_step(step, facts, user, role, done, problems, cards)
                continue
            if not auth.role_at_least(role, "editor"):
                raise PermissionError("Only an editor can change clips.")
            if not project_id:
                problems.append("There is no project with clips yet.")
                break
            with session_scope() as db:
                targets = _clips_for(db, project_id, step.clip)
                if not targets:
                    problems.append(f"There is no clip {step.clip} in this project.")
                    continue
                for clip in targets:
                    detail = _apply(db, clip, step, user)
                    if detail:
                        done.append({"step": f"Clip {clip.rank}", "detail": detail})
        except clip_edits.EditError as exc:
            problems.append(str(exc))
        except LookupError as exc:
            problems.append(str(exc))
        except PermissionError as exc:
            problems.append(str(exc))
        except ValueError as exc:
            problems.append(f"Could not apply a change: {exc}"[:300])
    if any("re-render" in d["detail"] for d in done) and project_id:
        cards.append({"type": "link", "href": f"/videos/{project_id}", "label": "Open the project"})
    return {"done": done, "problems": problems, "cards": cards}


def _order_step(step: Step, facts: dict, user: uuid.UUID, role: str, done: list, problems: list, cards: list) -> None:
    """0.8.5: the steps that orders.py carries out, asked for by a model: checked against what a clip can have."""
    from ..services import settings_catalog
    from . import orders

    kind = {"clip_look": "look", "another_look": "another_look", "undo_clip": "undo", "more_clips": "more_clips", "open_page": "open"}[step.action]
    refs = [step.clip] if step.clip is not None else [] if kind in ("more_clips", "open") or len(facts.get("clips") or []) == 1 else [0]
    values: dict[str, Any] = {}
    if kind == "look":
        for key, value in (step.look or {}).items():
            if key not in orders._CLIP_OWN:
                problems.append(f"There is no “{key}” for one clip.")
                continue
            values[key] = settings_catalog.coerce("clips", key, value) if key not in ("template", "edit_style") else str(value).lower().replace(" ", "_")
        if not values:
            return
        refs = refs or [1]
    where = ("", "", "")
    if kind == "open":
        found = next(((en, hi, href) for word, href, en, hi in orders._PAGES if (step.page or "").lower().rstrip("s") in (word.rstrip("s"), en.lower().rstrip("s"))), None)
        if not found:
            return
        where = found
    says = where[:2] if kind == "open" else (", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in values.items()),) * 2
    with session_scope() as db:
        out = orders.carry_out(db, orders.Order(kind, refs, values, says, step.count or 1, where[2]), user_id=user, role=role,
                               conversation_id=None, hindi=False, project_id=(facts.get("project") or {}).get("id"))
    if out["actions"]:
        done += out["actions"]
    elif kind != "open":
        problems.append(out["text"])
    cards += out["cards"]


def _setting_value(setting: str, value):
    if setting in ("remove_silences", "punch_in_zoom", "burn_captions"):
        return value if isinstance(value, bool) else str(value).lower() in ("true", "yes", "on", "1")
    if setting == "caption_style":
        if value not in clip_edits.CAPTION_STYLES:
            raise ValueError(f"unknown caption style {value}")
        return value
    number = float(value)
    return int(number) if setting == "default_count" else number


def _apply(db, clip: Clip, step: Step, user: uuid.UUID) -> str | None:
    if step.action == "set_title":
        if not step.title:
            return None
        platforms = clip_edits.set_title(db, clip, step.title, platform=step.platform)
        return f"new title “{clip.title}”" + (f" ({', '.join(platforms)})" if platforms else "")
    if step.action == "rerender":
        clip_edits.edit_clip(db, clip, force_render=True, user_id=user)
        return "re-rendering"
    start = end = None
    changes = []
    if step.trim_start_s:
        start = clip.start_s + step.trim_start_s
        changes.append(f"{'cut' if step.trim_start_s > 0 else 'added'} {abs(step.trim_start_s):g} s at the start")
    if step.trim_end_s:
        end = clip.end_s - step.trim_end_s
        changes.append(f"{'cut' if step.trim_end_s > 0 else 'added'} {abs(step.trim_end_s):g} s at the end")
    if step.caption_style:
        changes.append(f"{STYLE_NAMES[step.caption_style]} captions")
    if step.burn_captions is not None:
        changes.append("captions burned in" if step.burn_captions else "no burned-in captions")
    if not changes:
        return None
    clip_edits.edit_clip(db, clip, start_s=start, end_s=end, caption_style=step.caption_style,
                         burn_captions=step.burn_captions, user_id=user)
    return ", ".join(changes) + f"; re-rendering ({clip.end_s - clip.start_s:.1f} s)"


def _set_setting(step: Step, user: uuid.UUID, *, from_model: bool = False) -> dict:
    """Change one setting: validated against the settings model, applied at once with full access
    (logged with its old value, undoable), or proposed for confirmation."""
    from ..security.audit import audit
    from ..services import settings_catalog

    out: dict[str, list] = {"done": [], "cards": [], "problems": []}
    section, key = (step.section or "").strip().lower(), (step.key or "").strip().lower()
    if section == "control":
        out["problems"].append("Pausing and the emergency stop are controls, not settings.")
        return out
    if section not in settings_catalog.EDITABLE or settings_catalog.field(section, key) is None:
        out["problems"].append(f"There is no setting {section}.{key}.")
        return out
    try:
        value = settings_catalog.coerce(section, key, step.value)
    except (TypeError, ValueError) as exc:
        out["problems"].append(str(exc))
        return out
    with session_scope() as db:
        access = app_settings.get_section(db, "ai").agent_access
        before = app_settings.get_section(db, section).model_dump().get(key)
        if before == value:
            out["done"].append({"step": "Already set", "detail": f"{section}.{key} = {value}"})
            return out
        why = settings_catalog.needs_confirmation(section, key, before, value, from_model=from_model)
        try:
            # Validate the whole section with the new value before anything is applied or proposed.
            app_settings.SECTIONS[section].model_validate({**app_settings.get_section(db, section).model_dump(), key: value})
        except ValueError as exc:
            out["problems"].append(f"{section}.{key}: {str(exc).splitlines()[-1][:200]}")
            return out
        if access != "full" or why:
            out["cards"].append({"type": "settings_suggestion", "section": section, "patch": {key: value},
                                 **({"reason": why} if why else {})})
            out["done"].append({"step": "Asked you first" if why else "Suggested a change",
                                "detail": f"{section}.{key} → {value}" + (f" ({why})" if why else "")})
            return out
        app_settings.update_section(db, section, {key: value}, user_id=user)
        audit(db, "ai.settings.update", user_id=user, target_type="settings", target_id=section,
              details={"key": key, "before": before, "after": value})
    out["cards"].append({"type": "settings_changed", "section": section, "patch": {key: value}, "undo": {key: before}})
    out["done"].append({"step": "Changed a setting", "detail": f"{section}.{key}: {before} → {value}"})
    return out


def _undo_settings(user: uuid.UUID) -> dict:
    """Put back the settings the assistant changed in its last turn. The audit log is append-only:
    the undo is a new entry naming the changes it reversed."""
    from datetime import timedelta

    from ..db.models import AuditLog
    from ..security.audit import audit

    out: dict[str, list] = {"done": [], "cards": [], "problems": []}
    with session_scope() as db:
        undone = {i for row in db.execute(select(AuditLog).where(AuditLog.action == "ai.settings.undo",
                                                                 AuditLog.user_id == user)
                                          .order_by(AuditLog.created_at.desc()).limit(200)).scalars()
                  for i in (row.details or {}).get("undid", [])}
        changes = [row for row in db.execute(select(AuditLog).where(AuditLog.action == "ai.settings.update",
                                                                    AuditLog.user_id == user)
                                             .order_by(AuditLog.created_at.desc()).limit(200)).scalars()
                   if str(row.id) not in undone]
        if not changes:
            out["problems"].append("There is no change of mine left to undo.")
            return out
        batch = [row for row in changes if row.created_at >= changes[0].created_at - timedelta(seconds=30)]
        reversed_ids = []
        for row in batch:  # newest first, so a setting changed twice ends at its oldest value
            section, key = row.target_id, (row.details or {}).get("key")
            try:
                app_settings.update_section(db, section, {key: row.details.get("before")}, user_id=user)
            except app_settings.SettingsError as exc:
                out["problems"].append(f"Could not undo {section}.{key}: {exc}")
                continue
            reversed_ids.append(str(row.id))
            out["done"].append({"step": "Undid a change", "detail": f"{section}.{key} back to {row.details.get('before')}"})
        if reversed_ids:
            audit(db, "ai.settings.undo", user_id=user, target_type="settings", details={"undid": reversed_ids})
    return out
