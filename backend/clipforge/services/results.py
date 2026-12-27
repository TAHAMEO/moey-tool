"""More than single clips out of a video (0.9.0): all of it in parts, a summary, a trailer, one clip out of several videos, and
the whole recording edited.

What is chosen is chosen here, from the words; what is made is made like every other clip (``media.render``). Stretches that
lie far apart, or in different videos, are first put together into one short video of their own (``assembled``), so that
making the clip stays quick whatever the length of the original.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, Job, Project, Source
from ..jobs import queue
from . import clip_edits

log = logging.getLogger(__name__)

KINDS = ("parts", "summary", "trailer", "whole", "mix")
LABELS = {"parts": "Cutting it into parts", "summary": "Making the summary", "trailer": "Making the trailer", "whole": "Editing the whole video", "mix": "Putting the clips together"}
#: Stretches of one video that lie within this are cut straight out of it.
NEAR_S = 480.0
#: The longest clip, and the longest "whole video".
CLIP_MAX_S, WHOLE_MAX_S = 178.0, 1200.0
PARTS_MOST = 40


class ResultError(ValueError):
    def __init__(self, message: str, *, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


@dataclass
class Choice:
    """What to make: the stretches in play order, and what is said about them."""
    stretches: list[tuple[float, float]]
    reasons: list[str] = field(default_factory=list)
    hook_text: str | None = None


# ------------------------------------------------------------------ asked for in the app or the chat
def ask(db: Session, project: Project, kind: str, options: dict, *, user_id: uuid.UUID | None = None) -> Job:
    """Check and start it; the job ``media.result`` does the choosing."""
    if kind not in KINDS:
        raise ResultError(f"Unknown result {kind!r}.", code="kind")
    if project.source_id is None:
        raise ResultError("This project has no source video.", code="no_source", status=409)
    if any((j.payload or {}).get("kind") == kind for j in db.execute(select(Job).where(
            Job.type == "media.result", Job.project_id == project.id, Job.status.in_(queue.ACTIVE))).scalars()):
        raise ResultError("That is being made already.", code="busy", status=409)
    return queue.enqueue(db, "media.result", {"project_id": str(project.id), "kind": kind, "options": options}, queue="media",
                         project_id=project.id, user_id=user_id, status_label=LABELS[kind])


def ask_mix(db: Session, items: list[dict], options: dict, *, title: str = "", user_id: uuid.UUID | None = None) -> tuple[Project, Job]:
    """One clip out of several: ``items`` in play order, each {"clip_id"} (what that clip shows) or {"project_id", "start_s", "end_s"}."""
    stretches: list[list] = []
    titles: list[str] = []
    first: Project | None = None
    for item in items:
        if item.get("clip_id"):
            clip = db.get(Clip, uuid.UUID(str(item["clip_id"])))
            if clip is None:
                raise ResultError("One of the clips isn't there any more.", code="not_found", status=404)
            from .words import spans

            stretches += [[str(clip.source_id), a, b] for a, b in spans(clip)]
            project = db.get(Project, clip.project_id)
            titles.append(clip.title or project.title)
        else:
            project = db.get(Project, uuid.UUID(str(item["project_id"])))
            if project is None or project.source_id is None:
                raise ResultError("One of the videos isn't there any more.", code="not_found", status=404)
            a, b = float(item["start_s"]), float(item["end_s"])
            if b - a < 1:
                raise ResultError("Take at least one second of each video.", code="range")
            stretches.append([str(project.source_id), a, b])
            titles.append(project.title)
        first = first or project
    total = sum(b - a for _, a, b in stretches)
    if len(stretches) < 2:
        raise ResultError("Choose at least two pieces.", code="too_few")
    if total > WHOLE_MAX_S:
        raise ResultError(f"Together they are {total / 60:.0f} minutes; at most {WHOLE_MAX_S / 60:.0f} fit into one.", code="range")
    request = {k: v for k, v in (first.request or {}).items() if k in ("platforms", "languages", "privacy", "credit", "aspects", "template", "brand", "adjust")}
    made = Project(user_id=user_id or first.user_id, title=(title or f"Mix: {', '.join(dict.fromkeys(t for t in titles if t))}")[:200] or "Mix",
                   instruction="One clip out of several videos", request=request, status="processing", status_label=LABELS["mix"], analysis_level="full_media")
    db.add(made)
    db.flush()
    job = queue.enqueue(db, "media.result", {"project_id": str(made.id), "kind": "mix", "options": {**options, "stretches": stretches, "title": title}},
                        queue="media", project_id=made.id, user_id=user_id, status_label=LABELS["mix"])
    return made, job


# ------------------------------------------------------------------ choosing
def part_label(n: int, of: int, language: str = "en") -> str:
    lang = (language or "en")[:2]
    return f"भाग {n} / {of}" if lang == "hi" else f"حصہ {n} / {of}" if lang == "ur" else f"Part {n} of {of}"


def cut_parts(words: list[dict], duration: float, *, count: int | None = None, seconds: float | None = None, chapters: list[dict] | None = None,
              start: float = 0.0, end: float | None = None) -> list[tuple[float, float]]:
    """A video in parts that follow each other. Each ends where a sentence ends, better still where a subject does, and none
    is longer than a Short may be."""
    from ..media import textutils as tu

    words = [w for w in words if w["start"] >= start - 0.01 and (end is None or w["end"] <= end + 0.01)]
    if not words:
        raise ResultError("There is no speech there to cut into parts.", code="no_speech", status=409)
    a0, b0 = max(start, words[0]["start"] - 0.3), min(end if end is not None else duration, words[-1]["end"] + 0.6)
    whole = b0 - a0
    if count:
        seconds = whole / count
        if seconds > CLIP_MAX_S:
            raise ResultError(f"In {count} parts each would be {seconds / 60:.1f} minutes; a Short can be 3 minutes at most. "
                              f"Make at least {int(np.ceil(whole / CLIP_MAX_S))} parts.", code="range")
        if seconds < 8:
            raise ResultError("The parts would be shorter than 8 seconds. Make fewer.", code="range")
    seconds = min(float(seconds or 60.0), CLIP_MAX_S)
    n = count or max(1, round(whole / seconds))
    if n > PARTS_MOST:
        raise ResultError(f"That makes {n} parts; at most {PARTS_MOST} at once. Make them longer, or take a piece of the video.", code="range")
    if n < 2:
        raise ResultError("The video is too short for parts of that length.", code="range")
    sents = tu.sentences(words)
    subject = {round(float(c["start_s"]), 1) for c in chapters or []}
    ends = []  # (time, how good it is to end there)
    for k in range(len(sents) - 1):
        gap = sents[k + 1].start - sents[k].end
        good = min(1.0, gap / 1.2) + (0.8 if any(abs(sents[k + 1].start - s) < 0.6 for s in subject) else 0.0) - (0.9 if sents[k].text.rstrip().endswith(("?", "؟")) else 0.0)
        ends.append((sents[k].end + min(0.35, gap / 2), good))
    cuts, at = [], a0
    for k in range(1, n):
        left = n - k  # parts still to come
        ideal = at + (b0 - at) / (left + 1)
        room = 0.3 * (b0 - at) / (left + 1)
        lowest, highest = max(at + 5.0, b0 - left * CLIP_MAX_S), min(at + CLIP_MAX_S, b0 - left * 5.0)
        fits = [(t, g) for t, g in ends if lowest <= t <= highest]
        near = [(t, g) for t, g in fits if abs(t - ideal) <= room]
        if near:
            best = max(near, key=lambda e: e[1] - 0.9 * abs(e[0] - ideal) / max(1.0, room))[0]
        elif fits:
            best = min(fits, key=lambda e: abs(e[0] - ideal))[0]
        else:  # one endless sentence: between two words
            gaps = [(x["end"] + y["start"]) / 2 for x, y in zip(words, words[1:], strict=False) if lowest <= (x["end"] + y["start"]) / 2 <= highest]
            best = min(gaps, key=lambda t: abs(t - ideal), default=min(max(ideal, lowest), highest))
        cuts.append(round(best, 3))
        at = best
    edges = [round(a0, 3), *cuts, round(b0, 3)]
    return list(zip(edges, edges[1:], strict=False))


def _table(words: list[dict], analyses: dict):
    from ..editorial import chapters as chap
    from ..editorial import signals
    from ..media import highlights

    profile = analyses.get("audio_profile") or {}

    def rows(kind: str) -> list:
        return analyses.get(kind) if isinstance(analyses.get(kind), list) else []

    sigs = highlights.SourceSignals(duration=words[-1]["end"], levels_db=profile.get("levels_db", []), silences=[tuple(x) for x in profile.get("silences", [])],
                                    scenes=rows("scenes"), visual=rows("visual"), events=rows("audio_events"))
    table = signals.build(words, sigs)
    return table, chap.detect(table, min_chapter_s=max(20.0, min(60.0, words[-1]["end"] / 14)))


def _passages(table, *, shortest: float, longest: float) -> list[dict]:
    """Runs of whole sentences that can be understood alone: they don't begin by pointing back, and don't end in a question."""
    from ..editorial.perfect30 import _bounds, _value
    from ..editorial.contracts import dangling_end

    rows = table.rows
    out = []
    middle = table.vectors.mean(axis=0) if len(table.vectors) else None
    for i, first in enumerate(rows):
        if first.runway or first.cta or first.dangling or first.words < 3 and not first.question:
            continue
        for j in range(i, len(rows)):
            if rows[j].cta or rows[j].runway or (j > i and rows[j].start - rows[j - 1].end > 4.0):
                break
            a, b = _bounds(table, i, j)
            if b - a > longest:
                break
            if b - a < shortest or rows[j].question or dangling_end(rows[j].text):
                continue
            ids = range(i, j + 1)
            value = float(np.mean([_value(table, k) for k in ids]))
            vec = table.vectors[i:j + 1].mean(axis=0) if middle is not None else None
            central = float(vec @ middle / ((np.linalg.norm(vec) * np.linalg.norm(middle)) or 1.0)) if vec is not None else 0.0
            out.append({"first": i, "last": j, "start": a, "end": b, "value": value + 0.35 * central, "vec": vec, "hook": first.hook})
    return out


def choose_summary(words: list[dict], analyses: dict, seconds: float) -> Choice:
    """The passages that carry the video, in their own order: something from every subject, nothing said twice."""
    table, chapters = _table(words, analyses)
    if len(table.rows) < 4:
        raise ResultError("There is too little speech for a summary.", code="range", status=409)
    spoken = table.rows[-1].end - table.rows[0].start
    seconds = min(seconds, 0.7 * spoken, CLIP_MAX_S)
    pool = _passages(table, shortest=3.5, longest=max(9.0, min(24.0, seconds / 3)))
    if not pool:
        raise ResultError("No passage of this video can stand alone.", code="nothing", status=409)
    of = {k: c.index for c in chapters for k in range(c.first, c.last + 1)}
    taken: list[dict] = []
    length = 0.0

    def worth(p: dict) -> float:
        same = max((float(p["vec"] @ t["vec"] / ((np.linalg.norm(p["vec"]) * np.linalg.norm(t["vec"])) or 1.0)) for t in taken), default=0.0) if p["vec"] is not None else 0.0
        new = 0.35 if of.get(p["first"]) not in {of.get(t["first"]) for t in taken} else 0.0
        opening = 0.25 * p["hook"] if not taken else 0.0
        return p["value"] + new + opening - 0.6 * max(0.0, same - 0.35)

    while length < seconds - 3.0:
        free = [p for p in pool if p["end"] - p["start"] <= seconds - length + 3.0 and all(p["last"] < t["first"] or p["first"] > t["last"] for t in taken)]
        if not free:
            break
        best = max(free, key=worth)
        taken.append(best)
        length += best["end"] - best["start"]
    taken.sort(key=lambda p: p["first"])
    out: list[list[float]] = []
    for p in taken:
        if out and p["start"] - out[-1][1] < 1.0:
            out[-1][1] = p["end"]
        else:
            out.append([p["start"], p["end"]])
    names = list(dict.fromkeys(c.title for c in chapters if any(of.get(p["first"]) == c.index for p in taken) and c.title))
    return Choice([(a, b) for a, b in out], [f"{len(out)} passages from {spoken / 60:.0f} minutes", *([f"about {', '.join(names[:5])}"] if names else [])])


def choose_trailer(words: list[dict], analyses: dict, seconds: float) -> Choice:
    """Short strong lines that make people want the whole: numbers, feelings, questions. A question's answer is never shown, and
    the last thing heard is something left open."""
    from ..editorial.perfect30 import _bounds

    table, _ = _table(words, analyses)
    rows = table.rows
    spoken = rows[-1].end - rows[0].start
    seconds = max(8.0, min(seconds, 0.5 * spoken, 90.0))
    lines = []
    for k, r in enumerate(rows):
        a, b = _bounds(table, k, k)
        if not 1.2 <= b - a <= 9.0 or r.runway or r.cta or r.words < 4 or (r.dangling and not r.question):
            continue
        answer = k > 0 and rows[k - 1].question  # it would give away what was asked
        lines.append({"k": k, "start": a, "end": b, "question": r.question, "answer": answer,
                      "value": 0.5 * r.hook + 0.3 * r.emotion + 0.25 * r.info + 0.2 * r.question - 0.8 * answer - 0.25 * (r.conclusion and not r.question)})
    if len(lines) < 3:
        raise ResultError("There are too few clear lines for a trailer.", code="nothing", status=409)
    asked = [x for x in lines if x["question"]]
    last = max(asked or lines, key=lambda x: x["value"] + 0.15 * x["k"] / len(rows))
    taken, length = [last], last["end"] - last["start"]
    for x in sorted(lines, key=lambda x: -x["value"]):
        if length >= seconds - 1.5:
            break
        shut = {t["k"] + 1 for t in taken if t["question"]}  # the answers stay secret
        if x["k"] in {t["k"] for t in taken} or x["k"] in shut or length + x["end"] - x["start"] > seconds + 2.5 or any(abs(x["k"] - t["k"]) == 1 for t in taken):
            continue
        taken.append(x)
        length += x["end"] - x["start"]
    rest = sorted((t for t in taken if t is not last), key=lambda t: t["k"])
    first = max(rest, key=lambda t: rows[t["k"]].hook, default=None)
    order = [*([first] if first else []), *(t for t in rest if t is not first), last]
    return Choice([(t["start"], t["end"]) for t in order], [f"{len(order)} strong lines, no answer given away", "ends on an open question" if last["question"] else "ends on its strongest line"])


# ------------------------------------------------------------------ making
def put_clip(db: Session, project: Project, source_id: uuid.UUID, stretches: list[tuple[float, float]], *, kind: str, adjust: dict | None = None, title: str = "",
             reasons: list[str] | None = None, info: dict | None = None, user_id: uuid.UUID | None = None, most_s: float = 180.0) -> tuple[Clip, Job]:
    """A clip of exactly these stretches, made like the others."""
    rank = 1 + max((c.rank for c in db.execute(select(Clip).where(Clip.project_id == project.id)).scalars()), default=0)
    features = {"manual": True, "result": {"kind": kind, **(info or {})}, **({"adjust": adjust} if adjust else {})}
    clip = Clip(project_id=project.id, source_id=source_id, rank=rank, start_s=min(a for a, _ in stretches), end_s=max(b for _, b in stretches), title=title, hook="",
                transcript_text="", scores={}, total_score=0.0, reasons=reasons or [], features=features, scoring_method=kind, status="selected")
    db.add(clip)
    db.flush()
    clip_edits.set_pieces(db, clip, stretches, most_s=most_s)
    clip.hook = (clip.transcript_text or "").split(".")[0][:200]
    return clip, clip_edits.edit_clip_render(db, clip, {}, user_id)


def adjust_for(kind: str, options: dict) -> dict:
    """What this result asks of the edit, under what the owner asked for."""
    base: dict = {}
    if kind == "whole":  # a whole talk is not a Short: calm, no opening tricks
        base = {"transitions": "off", "word_zoom": "off", "explainer_cards": "off", "memes": "off", "reactions": "off", "focus_blur": "off", "text_behind": "off", "animations": "off"}
    return {**base, **{k: v for k, v in (options.get("adjust") or {}).items() if v is not None}}


def owned(source: Source | None) -> bool:
    return source is not None and (bool((source.access_detail or {}).get("owned")) or source.platform in ("upload", "gdrive", "assembled"))


def words_and_analyses(source_id: uuid.UUID) -> tuple[list[dict], dict]:
    from ..handlers.media_jobs import load_analysis, load_words

    words = load_words(source_id)
    if not words:
        raise ResultError("This video has no transcript, so nothing can be chosen from what is said.", code="no_transcript", status=409)
    return words, load_analysis(source_id)

