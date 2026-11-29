"""Chapter-first understanding: split the whole recording into topics before choosing clips.

Deterministic segmentation (TextTiling on sentence embeddings): for every gap between two
sentences, compare the topic of the sentences before with the sentences after; a deep dip in
similarity is a topic change. Long pauses, spoken transitions ("moving on…") and scene cuts make
a boundary more likely; a minimum chapter length stops over-splitting. Titles come from each
chapter's own key phrases; when a language model is connected it may replace them with a short
title and a one-line summary (validated JSON; the boundaries stay the deterministic ones).
"""

from __future__ import annotations

import logging

import numpy as np

from ..media import textutils as tu
from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.hub import TaskSpec, hub
from ..security.untrusted import GUARD_INSTRUCTION, fence
from .contracts import Chapter, LLMChapters
from .signals import SentenceTable

log = logging.getLogger(__name__)

VERSION = "chapters-1"


def _depths(table: SentenceTable, window: int) -> np.ndarray:
    """Depth score for the gap after each sentence (higher = stronger topic change)."""
    vecs = table.vectors
    n = len(table.rows)
    sims = np.ones(max(0, n - 1), dtype=np.float32)
    for g in range(n - 1):
        left = vecs[max(0, g - window + 1):g + 1].mean(axis=0)
        right = vecs[g + 1:min(n, g + 1 + window)].mean(axis=0)
        denom = (np.linalg.norm(left) * np.linalg.norm(right)) or 1.0
        sims[g] = float(left @ right / denom)
    depths = np.zeros_like(sims)
    for g in range(len(sims)):
        # Peaks within a local neighbourhood (classic TextTiling uses the nearest peak).
        lo, hi = max(0, g - window * 2), min(len(sims), g + window * 2 + 1)
        lpeak, rpeak = sims[lo:g + 1].max(), sims[g:hi].max()
        depths[g] = (lpeak - sims[g]) + (rpeak - sims[g])
    return depths


def detect(table: SentenceTable, *, min_chapter_s: float = 45.0, max_chapters: int = 24, window: int = 4,
           scene_cuts: list[float] | None = None) -> list[Chapter]:
    rows = table.rows
    if not rows:
        return []
    total = rows[-1].end - rows[0].start
    if len(rows) < 2 * window or total < 2 * min_chapter_s:
        return [_chapter(table, 0, 0, len(rows) - 1)]
    depth = _depths(table, window)
    cuts = scene_cuts or []
    boost = np.zeros_like(depth)
    for g in range(len(depth)):
        row, nxt = rows[g], rows[g + 1]
        gap = nxt.start - row.end
        boost[g] += 0.15 * min(1.0, max(0.0, gap - 0.8) / 2.0)          # long pause
        boost[g] += 0.20 * nxt.transition                                # "moving on to…"
        boost[g] += 0.10 * any(row.end - 0.5 <= c <= nxt.start + 0.5 for c in cuts)
        boost[g] -= 0.20 * (row.question and not nxt.question)          # never split a question from its answer
    score = depth + boost
    threshold = float(score.mean() + 0.5 * score.std())
    order = [g for g in np.argsort(-score) if score[g] >= threshold]
    bounds: list[int] = []
    for g in order:
        g = int(g)
        start_t = rows[g + 1].start
        if start_t - rows[0].start < min_chapter_s or rows[-1].end - start_t < min_chapter_s:
            continue
        if any(abs(rows[b + 1].start - start_t) < min_chapter_s for b in bounds):
            continue
        bounds.append(g)
        if len(bounds) >= max_chapters - 1:
            break
    bounds.sort()
    chapters, first = [], 0
    for g in bounds:
        chapters.append(_chapter(table, len(chapters), first, g))
        first = g + 1
    chapters.append(_chapter(table, len(chapters), first, len(rows) - 1))
    return chapters


def _chapter(table: SentenceTable, index: int, first: int, last: int) -> Chapter:
    text = table.span_text(first, last)
    keywords = tu.keywords(text, top_k=4)
    title = tu.title_case(keywords[0]) if keywords else (text[:50] + ("…" if len(text) > 50 else ""))
    return Chapter(index=index, first=first, last=last, start_s=round(table.rows[first].start, 3),
                   end_s=round(table.rows[last].end, 3), title=title[:120], keywords=keywords)


def describe_with_llm(table: SentenceTable, chapters: list[Chapter], *, job_id=None, project_id=None,
                      prefer_models: tuple[str, ...] = ()) -> str | None:
    """Optional: short titles and one-line summaries from a connected model (boundaries unchanged)."""
    if not chapters:
        return None
    blocks = []
    for ch in chapters:
        text = table.span_text(ch.first, ch.last)
        if len(text) > 1400:  # beginning and end of long chapters
            text = text[:900] + " … " + text[-450:]
        blocks.append(f"[{ch.index}] {ch.start_s / 60:.1f}-{ch.end_s / 60:.1f} min: {text}")
    messages = [
        ChatMessage("system", "You label the chapters of a recording. For each numbered chapter write a short, "
                              "factual title (max 8 words) and a one-sentence summary of what is actually said. "
                              "Do not invent facts. Return JSON {\"chapters\":[{\"index\",\"title\",\"summary\"}]} only. "
                              + GUARD_INSTRUCTION),
        ChatMessage("user", fence("chapters", "\n\n".join(blocks))),
    ]
    try:
        parsed, result = hub.complete_json(TaskSpec("chapter_titles", quality=2, temperature=0.2, max_tokens=1200,
                                                    cache_ttl_s=30 * 24 * 3600, job_id=job_id, project_id=project_id,
                                                    prefer_models=prefer_models), messages, LLMChapters)
    except NoProviderAvailable as exc:
        log.info("Chapter titles from keywords only: %s", exc)
        return None
    by_index = {c.index: c for c in parsed.chapters}
    for ch in chapters:
        info = by_index.get(ch.index)
        if info and info.title.strip():
            ch.title, ch.summary, ch.method = info.title.strip(), info.summary.strip(), f"llm:{result.model}"
    return result.model


def chapter_of(chapters: list[Chapter], sentence: int) -> Chapter | None:
    return next((c for c in chapters if c.first <= sentence <= c.last), None)
