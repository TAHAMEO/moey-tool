"""Every setting, described for the assistant (Brain Chat) — so a language model can change any of
them by name, safely.

The catalog is read from the settings models themselves (``services/app_settings.py``): field name,
kind, allowed values or range, current value, and the ``#:`` comment above the field (or a comment
on the same line) as its description. Nothing is listed by hand, so new settings appear by
themselves.

:func:`relevant_sections` picks the sections a request is about (keywords and field names), so a
prompt carries the few sections that matter instead of all ~150 settings. :func:`coerce` turns what
a model wrote ("60", "on", 0.5) into the field's own type before validation, and
:func:`needs_confirmation` names the changes that always need the owner's yes (spending money,
publishing automatically, deleting data sooner, the assistant's own permissions).
"""

from __future__ import annotations

import functools
import inspect
import re
import typing
from dataclasses import dataclass
from typing import Any, Literal

from pydantic.fields import FieldInfo

from . import app_settings

#: Sections the assistant may change through settings (pause/emergency stop have their own steps).
EDITABLE = tuple(name for name in app_settings.SECTIONS if name != "control")

SECTION_HINTS: dict[str, str] = {
    "ai": "AI models: local first, paid APIs, budgets, thinking, time limits, the assistant's access",
    "publishing": "posting: approval policy, platforms, privacy, daily limits, time zone, YouTube/Instagram options",
    "sources": "downloading public videos",
    "clips": "editing defaults: count, length, formats, captions, pauses, um/uh, cuts, zoom, frame rate, framing, loudness, music, memes, reactions, eye focus, word zooms, animated scenes, new background, decoration, frame",
    "shorts": "Shorts: hook scoring and fixing, loops, re-hook, kinetic captions, titles, originality, retention, A/B tests",
    "editorial": "story editing: Perfect 30 / Funny modes, chapters, cold opens, segments",
    "visual": "visual effects: motion zooms, pacing, split-screen, B-roll",
    "brand": "brand: accent colour, watermark, channel name",
    "analytics": "when analytics are collected",
    "retention": "how long files are kept",
    "doctor": "Clip Doctor: which posted Shorts count as stuck, and whether it looks for them every day",
    "automation": "Full automation: trends, topics, sources, how often, auto-publishing",
    "words": "words: your own word list of names and brands, and covering swear words (stars or a beep)",
    "ui": "app display options",
    "companion": "the assistant's character on the screen: which one, its name, voice, listening for its name, talking while it works",
    "messenger": "messages to the owner's phone on WhatsApp and Telegram: what is sent, the daily report hour, videos along",
}

_KEYWORDS: dict[str, tuple[str, ...]] = {
    "ai": ("ai", "model", "llm", "ollama", "think", "thinking", "budget", "cost", "paid", "api", "local", "timeout",
           "access", "assistant", "gpt", "claude", "gemini", "qwen"),
    "publishing": ("publish", "post", "posting", "upload", "schedule", "approval", "approve", "privacy", "private",
                   "public", "unlisted", "timezone", "playlist", "per day", "daily", "kids", "youtube", "instagram"),
    "sources": ("download", "public video", "source"),
    "words": ("name", "names", "brand name", "spelling", "spelled", "word list", "dictionary", "swear", "swearing", "curse", "rude", "beep", "gaali", "gali"),
    "doctor": ("doctor", "stuck", "dead clip", "dead clips", "dead short", "dead shorts", "repair"),
    "clips": ("clip", "clips", "caption", "captions", "subtitle", "pause", "silence", "um", "uh", "filler", "cut",
              "cuts", "zoom", "punch", "fps", "frame rate", "framerate", "60", "90", "framing", "square", "crop",
              "loud", "loudness", "music", "length", "seconds", "format", "vertical", "aspect", "language",
              "meme", "memes", "sticker", "reaction", "shock", "eye", "eyes", "animated", "animation", "background", "decoration",
              "dust", "vhs", "frame", "snow", "template", "font"),
    "shorts": ("short", "shorts", "hook", "loop", "rehook", "re-hook", "kinetic", "title", "titles", "first frame",
               "original", "retention", "flop", "a/b", "ab test", "transcript", "seo"),
    "editorial": ("editorial", "perfect", "perfect 30", "funny", "joke", "chapter", "cold open", "segment", "story"),
    "visual": ("visual", "motion", "push", "zoom effect", "pacing", "split", "split-screen", "b-roll", "broll",
               "cutaway", "effects"),
    "brand": ("brand", "colour", "color", "accent", "watermark", "logo", "channel name"),
    "analytics": ("analytics", "metrics", "stats"),
    "retention": ("keep", "storage", "delete", "clean", "days"),
    "automation": ("automation", "autopilot", "automatic", "trend", "trending", "niche", "creative commons", "permission",
                   "allow clipping", "clipping", "other creators", "music videos"),
    "ui": ("diagnostics", "display"),
    "companion": ("assistant", "character", "chiku", "mishti", "voice", "speak", "talk", "listen", "wake word", "your name"),
    "messenger": ("whatsapp", "telegram", "phone", "message", "messages", "notify", "daily report"),
}


@dataclass
class Field:
    section: str
    name: str
    kind: str              # bool | int | float | str | choice | list
    options: tuple = ()
    low: float | None = None
    high: float | None = None
    description: str = ""

    def spec(self) -> str:
        if self.kind == "choice":
            return "one of " + "|".join(str(o) for o in self.options)
        if self.kind == "list":
            return "list" + (" of " + "|".join(str(o) for o in self.options) if self.options else "")
        if self.low is not None or self.high is not None:
            return f"{self.kind} {self.low if self.low is not None else ''}..{self.high if self.high is not None else ''}"
        return self.kind


@functools.cache
def _comments(model: type) -> dict[str, str]:
    """``#:`` comments above a field and ``# …`` comments on its line, from the model's source."""
    try:
        source = inspect.getsource(model)
    except (OSError, TypeError):
        return {}
    out: dict[str, str] = {}
    pending: list[str] = []
    for raw in source.splitlines()[1:]:
        line = raw.strip()
        if line.startswith("#:"):
            pending.append(line[2:].strip())
            continue
        m = re.match(r"([a-z_][a-z0-9_]*)\s*:\s*[^=]+=.*?(?:#\s*(.+))?$", line)
        if m:
            text = " ".join(pending) or (m.group(2) or "")
            if text:
                out[m.group(1)] = re.sub(r"\s+", " ", text)
        pending = []
    return out


def _field(section: str, name: str, info: FieldInfo, comments: dict[str, str]) -> Field:
    annotation = info.annotation
    origin = typing.get_origin(annotation)
    args = typing.get_args(annotation)
    low = high = None
    for meta in info.metadata:
        low = getattr(meta, "ge", low) if getattr(meta, "ge", None) is not None else low
        high = getattr(meta, "le", high) if getattr(meta, "le", None) is not None else high
    kind, options = "str", ()
    if annotation is bool:
        kind = "bool"
    elif annotation is int:
        kind = "int"
    elif annotation is float:
        kind = "float"
    elif origin is Literal:
        kind, options = "choice", args
    elif origin is list:
        kind = "list"
        inner = args[0] if args else None
        if typing.get_origin(inner) is Literal:
            options = typing.get_args(inner)
    elif origin in (typing.Union, getattr(__import__("types"), "UnionType", None)):
        inner = [a for a in args if a is not type(None)]
        if len(inner) == 1 and typing.get_origin(inner[0]) is Literal:
            kind, options = "choice", typing.get_args(inner[0])
        elif len(inner) == 1 and inner[0] in (int, float):
            kind = inner[0].__name__
    return Field(section, name, kind, tuple(options), low, high, comments.get(name, ""))


@functools.cache
def fields(section: str) -> tuple[Field, ...]:
    model = app_settings.SECTIONS[section]
    comments = _comments(model)
    return tuple(_field(section, name, info, comments) for name, info in model.model_fields.items())


def field(section: str, name: str) -> Field | None:
    return next((f for f in fields(section) if f.name == name), None) if section in app_settings.SECTIONS else None


def describe(db, sections: list[str], *, limit: int = 90) -> str:
    """Prompt lines: ``section.key = current (spec) — description`` for the given sections."""
    lines = []
    for section in sections:
        current = app_settings.get_section(db, section).model_dump()
        lines.append(f"[{section}] {SECTION_HINTS.get(section, '')}")
        for f in fields(section):
            value = current.get(f.name)
            shown = value if not isinstance(value, str) else f'"{value}"'
            line = f"{section}.{f.name} = {shown} ({f.spec()})" + (f" — {f.description}" if f.description else "")
            lines.append(line[:220])
        if len(lines) >= limit:
            break
    return "\n".join(lines[:limit])


def index() -> str:
    return "\n".join(f"- {name}: {SECTION_HINTS.get(name, '')}" for name in EDITABLE)


def relevant_sections(text: str, *, top: int = 3) -> list[str]:
    """The sections a request is most likely about: keywords and field names it mentions."""
    lower = f" {text.lower()} "
    words = set(re.findall(r"[a-z0-9/+-]+", lower))
    scores: dict[str, float] = {}
    for section in EDITABLE:
        score = 0.0
        for keyword in _KEYWORDS.get(section, ()):
            if (" " in keyword and keyword in lower) or keyword in words:
                score += 1.0
        for f in fields(section):
            parts = set(f.name.split("_"))
            if f.name in lower.replace(" ", "_"):
                score += 3.0
            elif len(parts & words) >= 2:
                score += 0.5
        if score:
            scores[section] = score
    return [name for name, _ in sorted(scores.items(), key=lambda kv: -kv[1])[:top]]


def coerce(section: str, name: str, value: Any) -> Any:
    """What a model wrote, as the field's type ("60" -> "60" for a choice, "on" -> True, "0.5" -> 0.5)."""
    f = field(section, name)
    if f is None:
        raise ValueError(f"unknown setting {section}.{name}")
    if f.kind == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("true", "yes", "on", "1", "enable", "enabled"):
            return True
        if text in ("false", "no", "off", "0", "disable", "disabled"):
            return False
        raise ValueError(f"{section}.{name} must be on or off")
    if f.kind == "int":
        return round(float(value))
    if f.kind == "float":
        return float(value)
    if f.kind == "choice":
        for option in f.options:
            if str(option).lower() == str(value).strip().lower() or (
                    isinstance(value, int | float) and str(option) == f"{value:g}"):
                return option
        raise ValueError(f"{section}.{name} must be one of {', '.join(str(o) for o in f.options)}")
    if f.kind == "list":
        items = value if isinstance(value, list) else [v.strip() for v in str(value).split(",") if v.strip()]
        return items
    return value if value is None else str(value)


#: What the assistant may change straight away when an AI model planned the change. The model reads
#: text from the videos being edited (titles, transcripts), so a request can be steered by whoever
#: made a video. These settings only shape how clips are chosen, cut, branded and look (like the clip
#: edits the assistant makes, shown in its answer and in each package before posting), or how this
#: PC's own models run (None: the whole section). Anything else — what is posted, where, when and how
#: privately, whose videos are used, which AI services see transcripts and what they may cost, Full
#: automation, deleting files sooner — waits for the owner's OK.
MODEL_MAY_CHANGE: dict[str, set[str] | None] = {
    "clips": None, "shorts": None, "editorial": None, "visual": None, "brand": None, "ui": None, "analytics": None,
    "companion": {"enabled", "character", "name", "voice_gender", "voice_speed", "pace", "talk_while_working"},
    "ai": {"local_thinking", "thinking_budget_tokens", "local_timeout_s", "fast_easy_jobs", "fast_model"},
}
_MODEL_ASKS = {
    "publishing": "it changes what is posted, where, when or how",
    "sources": "it changes where videos may come from",
    "automation": "it changes what Full automation does",
    "ai": "it changes which AI services are used or what they may cost",
    "retention": "files would be deleted sooner",
    "companion": "it changes what your microphone or speakers do",
    "messenger": "it changes what is sent to your phone",
}


def needs_confirmation(section: str, name: str, old: Any, new: Any, *, from_model: bool = False) -> str | None:
    """Why this change needs the owner's yes (None: it may be applied directly). ``from_model``: an AI
    model planned it, so only MODEL_MAY_CHANGE applies directly."""
    why = _always_ask(section, name, old, new)
    if why or not from_model:
        return why
    allowed = MODEL_MAY_CHANGE.get(section, set())
    if allowed is None or name in allowed:
        return None
    if section == "retention" and isinstance(new, int | float) and isinstance(old, int | float) and new >= old:
        return None  # keeping files longer
    return _MODEL_ASKS.get(section, "only changes to how clips are made apply straight away")


def _always_ask(section: str, name: str, old: Any, new: Any) -> str | None:
    if section == "ai" and name == "agent_access":
        return "the assistant cannot change its own permissions"
    if section == "ai" and name == "allow_paid_apis" and new:
        return "it lets CLIPFORGE spend money on paid AI"
    if section == "ai" and name.endswith("budget_usd") and float(new or 0) > float(old or 0):
        return "it raises how much CLIPFORGE may spend"
    if section == "publishing" and name == "policy" and new == "auto_publish":
        return "clips would be published without asking you"
    if section == "publishing" and name.startswith("max_per_day") and int(new or 0) > int(old or 0):
        return "it posts more each day"
    if section == "publishing" and name == "default_privacy" and new == "public":
        return "new posts would be public"
    if section == "publishing" and name == "tiktok_privacy" and new == "PUBLIC_TO_EVERYONE":
        return "TikTok posts would be public"
    if section == "publishing" and name == "tiktok_mode" and new == "direct":
        return "TikTok posts would go out directly instead of waiting as drafts in your TikTok inbox"
    if section == "publishing" and name == "platforms" and set(new or []) - set(old or []):
        return "clips would also be posted to " + ", ".join(sorted(set(new or []) - set(old or [])))
    if section == "publishing" and name == "force_publish" and new:
        return "videos could be posted at once, without a schedule or daily limit"
    if section == "publishing" and name == "made_for_kids":
        return "it changes what you declare to YouTube about your audience"
    if section == "retention" and isinstance(new, int | float) and isinstance(old, int | float) and new < old:
        return "files would be deleted sooner"
    if section == "sources" and name == "public_downloads" and new:
        return "it downloads public videos from the internet"
    if section == "automation" and name in ("enabled", "auto_publish", "auto_publish_licensed") and new:
        return "Full automation makes and posts videos on its own"
    if section == "automation" and name in ("sources", "permission_channels"):
        return "it changes whose videos may be used"
    return None
