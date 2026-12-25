"""Data contracts for visual decisions (all times on the OUTPUT timeline of one render)."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, model_validator

#: 0.8.2: "word_in"/"word_out" (a zoom on one strong word), "eye_push" (a slow move to the eyes) and
#: "eye_snap" (a fast one, for a reaction). The eye moves follow the eyes (``track``).
MotionKind = Literal["push_in", "punch_in", "pace_punch", "word_in", "word_out", "eye_push", "eye_snap"]


class MotionEffect(BaseModel):
    """A zoom about a focus point: rises over ``attack_s`` (eased), holds, eases back over
    ``release_s`` (0 = cut back, used only where the effect ends on a cut)."""

    kind: MotionKind
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    scale: float = Field(ge=1.0, le=2.0)
    attack_s: float = Field(ge=0)
    release_s: float = Field(default=0.0, ge=0)
    focus_x: float = Field(default=0.5, ge=0, le=1)
    focus_y: float = Field(default=0.42, ge=0, le=1)
    #: 0.8.2: where the eyes are, [(output second, x, y)] in shares of the frame: the zoom follows them,
    #: so they hold their place on screen while the head moves.
    track: list[tuple[float, float, float]] = Field(default_factory=list, max_length=60)
    #: 0.8.2: a short camera shake as the zoom lands (share of the frame).
    shake: float = Field(default=0.0, ge=0, le=0.05)
    reason: str = Field(min_length=3, max_length=200)

    @model_validator(mode="after")
    def _ordered(self) -> MotionEffect:
        if self.end - self.start < 0.3:
            raise ValueError("a motion effect must last at least 0.3 s")
        if self.attack_s + self.release_s > self.end - self.start + 1e-6:
            raise ValueError("attack + release exceed the effect")
        return self

    @property
    def duration(self) -> float:
        return self.end - self.start


class SplitBox(BaseModel):
    """A crop box in SOURCE pixels."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(gt=0)
    h: int = Field(gt=0)


class SplitView(BaseModel):
    """0.8.4: what a two-person clip shows during one stretch of SOURCE time."""

    start: float = Field(ge=0)
    end: float = Field(ge=0)
    # lead: the upper person in the larger part; whole (0.8.6): neither is in the shot, all of the picture shows
    kind: Literal["half", "full", "close", "lead", "whole"] = "half"
    person: int | None = None                                # 0 the upper person, 1 the lower one
    #: 0.8.6: where the people really are during this view (they lean and turn): one box, or the two of a half; empty: the clip's own
    boxes: list[SplitBox] = Field(default_factory=list)


class SplitLayout(BaseModel):
    kind: Literal["split"] = "split"
    top: SplitBox
    bottom: SplitBox
    #: 0.8.4: each person filling the frame, and closer; with ``views`` the picture follows who talks
    full: list[SplitBox] = Field(default_factory=list)
    close: list[SplitBox] = Field(default_factory=list)
    views: list[SplitView] = Field(default_factory=list)
    #: 0.8.6: where the two faces are in the source, upper person first: (middle x, middle y, size), pixels
    heads: list[tuple[float, float, float]] = Field(default_factory=list)
    #: share of sampled frames that showed both people
    coverage: float = Field(ge=0, le=1)
    reason: str = ""


class BrollPlacement(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(ge=0)
    library_item_id: str
    title: str = ""
    path: str = ""                       # local file of the asset (filled in by the render job)
    source_offset_s: float = Field(default=0.0, ge=0)
    concept: str = ""
    match: float = Field(default=0.0, ge=0, le=1)
    reason: str = ""
    credit: dict = Field(default_factory=dict)  # 0.8.3: a found picture's source, page, author, licence

    @property
    def duration(self) -> float:
        return self.end - self.start


class BrollSuggestion(BaseModel):
    """A moment that would benefit from a visual nobody has supplied yet."""

    start: float
    end: float
    concept: str
    prompt: str


class VisualPlan(BaseModel):
    motion: list[MotionEffect] = Field(default_factory=list)
    layout: SplitLayout | None = None
    #: 0.7.60: a facecam laid over another video (reaction layout): keep the frame whole
    picture_in_picture: bool = False
    broll: list[BrollPlacement] = Field(default_factory=list)
    broll_suggestions: list[BrollSuggestion] = Field(default_factory=list)
    #: pacing analysis: target interval and the longest stretch without a visual change, before/after
    pacing: dict = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
