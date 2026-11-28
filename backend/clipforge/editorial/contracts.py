"""Validated data contracts for editorial decisions.

Two kinds of models live here:

* **Internal contracts** (:class:`Chapter`, :class:`Segment`, :class:`EditorialTimeline`) — what
  the editor produces and the renderer consumes; stored as JSON on the clip (``Clip.editorial``).
* **Model answer schemas** (``LLM*``) — the only shapes a language model may answer in. They hold
  sentence numbers, never timestamps: the model chooses *which* sentences, code turns them into
  times, so a model can never cut mid-word or invent a moment that was not said.

:func:`check_timeline` applies the editorial rules every timeline must pass, whoever made it.
"""

from __future__ import annotations

import itertools
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Role = Literal["hook", "context", "development", "payoff", "resolution", "setup", "punchline", "reaction", "body"]
Mode = Literal["standard", "perfect30", "funny"]

#: Final words that always leave a sentence hanging ("…and", "…to the").
ALWAYS_DANGLING = {"and", "but", "or", "because", "the", "a", "an", "to", "of", "with", "aur", "lekin", "ke", "ki",
                   "ka", "اور", "لیکن", "کے", "کی", "का", "की", "के", "और", "लेकिन"}
#: Final words that hang only when no punctuation closes the sentence ("remember that." is complete).
SOMETIMES_DANGLING = {"so", "that", "which", "if", "then", "like", "toh", "تو", "तो"}
#: Kept for callers that used the single set.
DANGLING_END = ALWAYS_DANGLING | SOMETIMES_DANGLING


def dangling_end(text: str) -> str | None:
    """The word an ending stops on when it leaves the thought unfinished, else None."""
    stripped = text.strip()
    if not stripped:
        return None
    last = stripped.split()[-1].strip(".,!?;:…۔؟।\"'”’)").lower()
    closed = stripped.rstrip("\"'”’)").endswith((".", "!", "?", "…", "۔", "؟", "।"))
    if last in ALWAYS_DANGLING or (last in SOMETIMES_DANGLING and not closed):
        return last
    return None


class Chapter(BaseModel):
    index: int = Field(ge=0)
    first: int = Field(ge=0, description="first sentence")
    last: int = Field(ge=0, description="last sentence (inclusive)")
    start_s: float = Field(ge=0)
    end_s: float = Field(ge=0)
    title: str = Field(default="", max_length=120)
    summary: str = Field(default="", max_length=400)
    keywords: list[str] = Field(default_factory=list)
    method: str = "local"

    @property
    def duration(self) -> float:
        return self.end_s - self.start_s


class Segment(BaseModel):
    """One source interval of a timeline, in play order."""

    role: Role
    first: int = Field(ge=0, description="first sentence")
    last: int = Field(ge=0, description="last sentence (inclusive)")
    start_s: float = Field(ge=0)
    end_s: float = Field(ge=0)
    text: str = ""

    @property
    def duration(self) -> float:
        return max(0.0, self.end_s - self.start_s)


class EditorialTimeline(BaseModel):
    mode: Mode
    target_s: float | None = None
    segments: list[Segment] = Field(min_length=1)
    title: str = Field(default="", max_length=120)
    hook_text: str | None = Field(default=None, max_length=80)
    chapter: int | None = None
    #: 0-1 editorial sub-scores (hook, completeness, payoff, pacing, fit, coherence, …).
    scores: dict[str, float] = Field(default_factory=dict)
    total: float = 0.0
    rationale: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    #: "llm:<model>" when a language model chose the sentences, "local" for the rule-based editor.
    method: str = "local"
    #: The decision steps that ran (Perfect 30-second workflow, Funny mode), for transparency.
    steps: list[str] = Field(default_factory=list)

    @property
    def duration(self) -> float:
        return sum(s.duration for s in self.segments)

    @property
    def span(self) -> tuple[float, float]:
        return min(s.start_s for s in self.segments), max(s.end_s for s in self.segments)

    def keep(self) -> list[tuple[float, float]]:
        """Source intervals in play order (what the renderer cuts)."""
        return [(round(s.start_s, 3), round(s.end_s, 3)) for s in self.segments]

    def spoken_text(self) -> str:
        return " ".join(s.text for s in self.segments if s.text)


# ------------------------------------------------------------------ model answer schemas
class LLMSegment(BaseModel):
    role: Role
    first: int = Field(ge=0)
    last: int = Field(ge=0)


class LLMTimeline(BaseModel):
    """A model's Perfect-30 decision: sentence ranges in play order (the first one is the hook)."""

    segments: list[LLMSegment] = Field(min_length=1, max_length=8)
    hook_text: str | None = Field(default=None, max_length=60)
    title: str = Field(max_length=100)
    reason: str = Field(max_length=300)

    @field_validator("segments")
    @classmethod
    def _hook_first(cls, value: list[LLMSegment]) -> list[LLMSegment]:
        if value and value[0].role != "hook":
            raise ValueError("the first segment must have role 'hook'")
        return value


class LLMTimelines(BaseModel):
    timelines: list[LLMTimeline] = Field(min_length=1, max_length=10)


class LLMChapterInfo(BaseModel):
    index: int = Field(ge=0)
    title: str = Field(max_length=60)
    summary: str = Field(max_length=200)


class LLMChapters(BaseModel):
    chapters: list[LLMChapterInfo]


class LLMJokeVerdict(BaseModel):
    id: int = Field(ge=0)
    is_comedy: bool
    funny: float = Field(ge=0, le=10)
    #: Earlier first sentence when the setup starts before the shown one (null keeps it).
    setup_first: int | None = None
    reason: str = Field(max_length=200)


class LLMJokeVerdicts(BaseModel):
    verdicts: list[LLMJokeVerdict]


# ------------------------------------------------------------------ rules
class TimelineRules(BaseModel):
    target_s: float | None = None
    tolerance: float = 0.2          # duration may be target ±20 % before silence removal
    min_s: float = 5.0
    max_s: float = 180.0
    max_hook_s: float = 8.0         # a hook longer than this is not a hook
    max_segments: int = 8


def check_timeline(timeline: EditorialTimeline, rules: TimelineRules, sentence_texts: list[str]) -> list[str]:
    """Editorial rules every timeline must pass. Returns the problems (empty = valid)."""
    problems: list[str] = []
    segs = timeline.segments
    if len(segs) > rules.max_segments:
        problems.append(f"{len(segs)} segments (at most {rules.max_segments})")
    for seg in segs:
        if seg.first > seg.last or seg.end_s <= seg.start_s:
            problems.append(f"segment {seg.first}-{seg.last} is empty or reversed")
        if seg.last >= len(sentence_texts):
            problems.append(f"segment {seg.first}-{seg.last} is outside the transcript")
    ordered = sorted(segs, key=lambda s: s.start_s)
    for a, b in itertools.pairwise(ordered):
        if b.start_s < a.end_s - 0.05:
            problems.append(f"segments {a.first}-{a.last} and {b.first}-{b.last} overlap (a line would play twice)")
    duration = timeline.duration
    if duration < rules.min_s:
        problems.append(f"{duration:.1f}s is shorter than {rules.min_s:.0f}s")
    if duration > rules.max_s:
        problems.append(f"{duration:.1f}s is longer than {rules.max_s:.0f}s")
    if rules.target_s:
        lo, hi = rules.target_s * (1 - rules.tolerance), rules.target_s * (1 + rules.tolerance)
        if not lo <= duration <= hi:
            problems.append(f"{duration:.1f}s is outside the target {rules.target_s:.0f}s ±{rules.tolerance:.0%}")
    if segs and segs[0].duration > rules.max_hook_s:
        problems.append(f"the hook runs {segs[0].duration:.1f}s (at most {rules.max_hook_s:.0f}s)")
    if segs and not problems:
        last_text = sentence_texts[segs[-1].last] if segs[-1].last < len(sentence_texts) else ""
        if word := dangling_end(last_text):
            problems.append(f"the ending stops on a dangling word ({word!r})")
    return problems
