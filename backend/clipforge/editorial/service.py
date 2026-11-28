"""One entry point for the workflow: build the sentence table and chapters, run a mode, and turn
timelines into clip rows. Chapters are cached per source as an ``Analysis`` (kind "chapters")."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from ..config import get_settings
from ..db.base import session_scope
from ..db.models import Analysis
from ..media import highlights
from . import chapters as chap
from . import funny, perfect30, signals
from .contracts import Chapter, EditorialTimeline

log = logging.getLogger(__name__)

MODES = ("standard", "perfect30", "funny")


@dataclass
class EditorialRun:
    mode: str
    timelines: list[EditorialTimeline]
    chapters: list[Chapter]
    table: signals.SentenceTable
    stats: dict[str, Any]


def normalize_mode(value: str | None) -> str:
    text = (value or "").strip().lower().replace("-", "").replace("_", "").replace(" ", "")
    if text in ("perfect30", "perfect", "perfectshort", "p30", "perfect30s"):
        return "perfect30"
    if text in ("funny", "comedy", "humor", "humour"):
        return "funny"
    return "standard"


def analyse(words: list[dict], sigs: highlights.SourceSignals, cfg, *, focus: str | None = None, job_id=None,
            project_id=None, source_id: uuid.UUID | None = None, describe: bool = True
            ) -> tuple[signals.SentenceTable, list[Chapter], str | None]:
    """Steps 1-3: the sentence table, chapters (cached per source), chapter titles."""
    req = highlights.SelectionRequest(count=1, min_s=5, max_s=60, focus=focus, llm_rerank=False)
    table = signals.build(words, sigs, req)
    cached = _load_chapters(source_id, len(table)) if source_id else None
    if cached is not None:
        return table, cached, None
    scene_cuts = [s["start"] for s in sigs.scenes if isinstance(s, dict) and s.get("start", 0) > 0]
    found = chap.detect(table, min_chapter_s=cfg.min_chapter_s, scene_cuts=scene_cuts) if cfg.chapters else \
        [chap._chapter(table, 0, 0, len(table) - 1)] if len(table) else []
    model = None
    if describe and cfg.use_llm and found:
        model = chap.describe_with_llm(table, found, job_id=job_id, project_id=project_id,
                                       prefer_models=tuple(get_settings().editorial_models))
    if source_id and found:
        _store_chapters(source_id, found, len(table))
    return table, found, model


def run(mode: str, words: list[dict], sigs: highlights.SourceSignals, request: dict, cfg, *, job_id=None,
        project_id=None, source_id: uuid.UUID | None = None) -> EditorialRun:
    mode = normalize_mode(mode)
    table, chapters, titles_model = analyse(words, sigs, cfg, focus=request.get("focus"), job_id=job_id,
                                            project_id=project_id, source_id=source_id)
    prefer = tuple(get_settings().editorial_models)
    count = int(request.get("count") or 3)
    if mode == "perfect30":
        pcfg = perfect30.PerfectConfig(
            target_s=float(request.get("target_seconds") or cfg.perfect_target_s), tolerance=cfg.perfect_tolerance,
            count=count, allow_cold_open=cfg.allow_cold_open, use_llm=cfg.use_llm, max_segments=cfg.max_segments,
            prefer_models=prefer, focus=request.get("focus"), job_id=job_id, project_id=project_id)
        timelines, stats = perfect30.select(table, chapters, pcfg)
    elif mode == "funny":
        fcfg = funny.FunnyConfig(count=count, min_laughter=cfg.funny_min_laughter, tail_s=cfg.funny_tail_s,
                                 max_setup_s=cfg.funny_max_setup_s, use_llm=cfg.use_llm, prefer_models=prefer,
                                 job_id=job_id, project_id=project_id,
                                 max_clip_s=max(float(request.get("max_seconds") or 60), 20.0))
        timelines, stats = funny.select(table, sigs.events, chapters, fcfg)
    else:
        timelines, stats = [], {"mode": "standard"}
    stats["chapter_titles_model"] = titles_model
    stats["signals"] = signals.summary(table)
    return EditorialRun(mode=mode, timelines=timelines, chapters=chapters, table=table, stats=stats)


def clip_fields(run_: EditorialRun, timeline: EditorialTimeline, rank: int) -> dict[str, Any]:
    """Column values for a Clip row made from a timeline (local scores kept for the score bars)."""
    first = min(s.first for s in timeline.segments)
    last = max(s.last for s in timeline.segments)
    req = highlights.SelectionRequest(count=1, min_s=1, max_s=10_000, llm_rerank=False)
    local = highlights.score_window(run_.table.prep, first, last, req)
    start, end = timeline.span
    record = timeline.model_dump()
    record["chapter_title"] = next((c.title for c in run_.chapters if c.index == timeline.chapter), None)
    return {
        "rank": rank, "start_s": round(start, 3), "end_s": round(end, 3), "title": timeline.title or "",
        # The first line heard (not the whole first segment) — shown as the clip's heading until a
        # title is written, and used for the cover text.
        "hook": run_.table.rows[timeline.segments[0].first].text, "transcript_text": timeline.spoken_text(),
        "scores": local.scores, "total_score": timeline.total,
        # Score reasons only: the editor's rationale is shown with the timeline (Clip.editorial).
        "reasons": local.reasons[:3],
        "features": {"mode": timeline.mode, "duration": round(timeline.duration, 2), "segments": len(timeline.segments),
                     "sentences": [first, last]},
        "scoring_method": f"editorial:{timeline.mode}:{timeline.method}"[:60],
        "editorial": record,
    }


# ------------------------------------------------------------------ chapter cache
def _load_chapters(source_id: uuid.UUID, sentences: int) -> list[Chapter] | None:
    with session_scope() as db:
        row = db.execute(select(Analysis).where(Analysis.source_id == source_id, Analysis.kind == "chapters",
                                                Analysis.version == chap.VERSION)).scalar_one_or_none()
        data = row.data if row is not None else None
    if not isinstance(data, dict) or data.get("sentences") != sentences:
        return None  # a different transcript: segment again
    try:
        return [Chapter(**c) for c in data.get("chapters", [])]
    except (TypeError, ValueError):
        return None


def _store_chapters(source_id: uuid.UUID, found: list[Chapter], sentences: int) -> None:
    data = {"sentences": sentences, "chapters": [c.model_dump() for c in found]}
    with session_scope() as db:
        row = db.execute(select(Analysis).where(Analysis.source_id == source_id, Analysis.kind == "chapters",
                                                Analysis.version == chap.VERSION)).scalar_one_or_none()
        if row is None:
            db.add(Analysis(source_id=source_id, kind="chapters", version=chap.VERSION, data=data))
        else:
            row.data = data


def load_chapters(source_id: uuid.UUID) -> list[dict]:
    """Chapters of a source for the API (empty when not analysed)."""
    with session_scope() as db:
        row = db.execute(select(Analysis).where(Analysis.source_id == source_id, Analysis.kind == "chapters",
                                                Analysis.version == chap.VERSION)).scalar_one_or_none()
        return list((row.data or {}).get("chapters", [])) if row is not None else []
