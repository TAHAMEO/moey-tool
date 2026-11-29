"""Perfect 30-second mode: a short with a real structure, chosen sentence by sentence.

Workflow (each step is recorded on the timeline's ``steps``):

 1. analyse the whole recording (the multimodal sentence table)
 2. divide it into chapters
 3. understand context (chapter titles/summaries; a moment never crosses a chapter)
 4. find compelling moments (locally scored windows inside each chapter)
 5. evaluate potential hooks (every sentence has a hook score; a strong later line may open the
    clip — "payoff first" — when the owner allows cold opens)
 6. identify the central message (the window's most informative/emotional sentences)
 7. select supporting dialogue (drop low-value middle sentences until the target length fits)
 8. find the payoff (conclusion, answer, punchline or audience reaction)
 9. determine the ending (a complete sentence after the payoff, never a dangling word)
10. generate the editorial timeline (source intervals in play order, with roles)
11. render (the existing FFmpeg renderer, in the media worker)
12. evaluate (editorial rules here; the render's quality checks and hook score afterwards)

With a language model connected (the editorial models first: Qwen 3.5 9B, then Qwen 2.5 7B) the
model makes steps 5-10 for the strongest regions: it sees the sentences with their measured
cues and returns sentence ranges with roles. Its answer must pass :func:`check_timeline`; if it
does not, the model is shown the problems once, and the rule-based editor's timeline is used when
it still fails. Without a model the rule-based editor makes every decision.

The suggested shape (adapted to the content, scaled to the target):
0-3 s hook · 3-8 s context · 8-22 s development · 22-27 s payoff · 27-30 s resolution.
"""

from __future__ import annotations

import itertools
import logging
import math
from dataclasses import dataclass

import numpy as np
from pydantic import ValidationError

from ..media import highlights
from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.hub import TaskSpec, hub
from ..security.untrusted import GUARD_INSTRUCTION, fence, injection_signals
from .contracts import (
    Chapter,
    EditorialTimeline,
    LLMTimeline,
    LLMTimelines,
    Segment,
    TimelineRules,
    check_timeline,
)
from .signals import SentenceTable, as_prompt_lines

log = logging.getLogger(__name__)


def _q(text: str, limit: int) -> str:
    """A quoted excerpt, cut at a word boundary with an ellipsis when shortened."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"

STEPS = ["analyse recording", "chapters", "context", "compelling moments", "hooks", "central message",
         "supporting dialogue", "payoff", "ending", "timeline"]


@dataclass
class PerfectConfig:
    target_s: float = 30.0
    tolerance: float = 0.2
    count: int = 3
    allow_cold_open: bool = True
    use_llm: bool = True
    max_hook_s: float = 8.0
    max_segments: int = 6
    llm_regions: int = 3
    llm_region_pad: int = 6          # sentences of context around each region shown to the model
    prefer_models: tuple[str, ...] = ()
    focus: str | None = None
    job_id: object = None
    project_id: object = None

    @property
    def rules(self) -> TimelineRules:
        return TimelineRules(target_s=self.target_s, tolerance=self.tolerance, min_s=max(5.0, self.target_s * 0.5),
                             max_s=self.target_s * 2, max_hook_s=self.max_hook_s, max_segments=self.max_segments)


# ------------------------------------------------------------------ building blocks
def _bounds(table: SentenceTable, first: int, last: int) -> tuple[float, float]:
    """Sentence-range times with a little air, never into the neighbouring sentences."""
    rows = table.rows
    start, end = rows[first].start, rows[last].end
    prev_end = rows[first - 1].end if first > 0 else 0.0
    next_start = rows[last + 1].start if last + 1 < len(rows) else end + 1.0
    return round(max(prev_end + 0.02, start - 0.15, 0.0), 3), round(min(next_start - 0.02, end + 0.25), 3)


def _runs(ids: list[int]) -> list[tuple[int, int]]:
    """Play-order sentence ids -> contiguous (first, last) runs."""
    runs: list[tuple[int, int]] = []
    for k in ids:
        if runs and k == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], k)
        else:
            runs.append((k, k))
    return runs


def _duration(table: SentenceTable, ids: list[int]) -> float:
    return sum(_bounds(table, a, b)[1] - _bounds(table, a, b)[0] for a, b in _runs(ids))


def _value(table: SentenceTable, k: int) -> float:
    row = table.rows[k]
    # Conclusions and audience reactions carry the story; fillers, intros and calls to action don't.
    return (0.45 * row.info + 0.35 * row.emotion + 0.2 * row.hook + 0.3 * row.conclusion
            + 0.3 * (row.laughter_after >= 0.3) + 0.15 * (row.words <= 5 and not row.filler_start)
            - 0.3 * row.cta - 0.2 * row.runway - 0.2 * row.filler_start)


def _payoff_index(table: SentenceTable, ids: list[int]) -> int | None:
    """Position (in ``ids``) of the payoff: the last conclusion / reaction / answer in the back half."""
    rows = table.rows
    back = range(max(1, len(ids) // 2), len(ids))
    best = None
    for pos in back:
        row = rows[ids[pos]]
        follows_question = pos > 0 and rows[ids[pos - 1]].question
        if row.conclusion or row.laughter_after >= 0.3 or row.applause_after >= 0.3 or follows_question:
            best = pos
    return best


def assign_roles(table: SentenceTable, ids: list[int], target_s: float) -> list[Segment]:
    """Roles per sentence (hook, context, development, payoff, resolution), merged into segments."""
    payoff = _payoff_index(table, ids)
    if payoff is None:
        payoff = len(ids) - 2 if len(ids) >= 3 and table.rows[ids[-1]].duration <= 3.5 else len(ids) - 1
    roles: list[str] = []
    elapsed = 0.0
    context_until = target_s * 8 / 30
    for pos, k in enumerate(ids):
        if pos == 0:
            role = "hook"
        elif pos == payoff:
            role = "payoff"
        elif pos > payoff:
            role = "resolution"
        elif elapsed < context_until:
            role = "context"
        else:
            role = "development"
        roles.append(role)
        elapsed += table.rows[k].duration
    segments: list[Segment] = []
    for pos, k in enumerate(ids):
        if segments and segments[-1].role == roles[pos] and k == segments[-1].last + 1:
            seg = segments[-1]
            seg.last = k
            seg.end_s = _bounds(table, seg.first, k)[1]
            seg.text = table.span_text(seg.first, k)
            continue
        start, end = _bounds(table, k, k)
        segments.append(Segment(role=roles[pos], first=k, last=k, start_s=start, end_s=end, text=table.rows[k].text))
    # Neighbouring segments that are contiguous in the source share the cut point exactly.
    for a, b in itertools.pairwise(segments):
        if b.first == a.last + 1:
            mid = round((table.rows[a.last].end + table.rows[b.first].start) / 2, 3)
            a.end_s, b.start_s = mid, mid
    return segments


def score(table: SentenceTable, ids: list[int], target_s: float, chapters: list[Chapter]) -> dict[str, float]:
    rows = table.rows
    first, last = rows[ids[0]], rows[ids[-1]]
    duration = _duration(table, ids)
    words = sum(rows[k].words for k in ids)
    wps = words / max(1.0, duration)
    payoff = _payoff_index(table, ids)
    from .contracts import dangling_end

    hanging = dangling_end(last.text) is not None
    in_one = any(c.first <= min(ids) and max(ids) <= c.last for c in chapters) if chapters else True
    scores = {
        "hook": first.hook,
        "completeness": float(np.clip(1.0 - 0.5 * first.dangling - 0.3 * first.runway - 0.4 * hanging
                                      - 0.3 * (last.question and payoff is None), 0, 1)),
        "payoff": 1.0 if payoff is not None else 0.4,
        "ending": float(np.clip(0.4 + 0.3 * (last.pause_after >= 0.6) + 0.3 * (last.conclusion or last.laughter_after >= 0.3)
                                - 0.4 * hanging, 0, 1)),
        "pacing": float(math.exp(-((wps - 2.8) ** 2) / (2 * 0.9 ** 2))),
        "fit": float(math.exp(-((duration - target_s) ** 2) / (2 * (0.15 * target_s) ** 2))),
        "coherence": table.coherence(ids),
        "context": 1.0 if in_one else 0.5,
        "information": float(np.mean([rows[k].info for k in ids])),
        "emotion": float(max(rows[k].emotion for k in ids)),
    }
    return {k: round(v, 3) for k, v in scores.items()}


WEIGHTS = {"hook": 0.20, "completeness": 0.15, "payoff": 0.12, "ending": 0.10, "pacing": 0.06, "fit": 0.10,
           "coherence": 0.09, "context": 0.06, "information": 0.07, "emotion": 0.05}


def total(scores: dict[str, float]) -> float:
    return round(sum(WEIGHTS[k] * scores.get(k, 0.0) for k in WEIGHTS) / sum(WEIGHTS.values()), 4)


def to_timeline(table: SentenceTable, ids: list[int], cfg: PerfectConfig, chapters: list[Chapter], *,
                method: str, rationale: list[str], segments: list[Segment] | None = None,
                title: str = "", hook_text: str | None = None) -> EditorialTimeline:
    segments = segments or assign_roles(table, ids, cfg.target_s)
    scores = score(table, ids, cfg.target_s, chapters)
    chapter = next((c.index for c in chapters if c.first <= min(ids) <= c.last), None)
    return EditorialTimeline(mode="perfect30", target_s=cfg.target_s, segments=segments, title=title[:120],
                             hook_text=hook_text, chapter=chapter, scores=scores, total=total(scores),
                             rationale=rationale, method=method, steps=list(STEPS))


# ------------------------------------------------------------------ rule-based editor
def _windows(table: SentenceTable, chapters: list[Chapter], cfg: PerfectConfig) -> list[tuple[float, int, int]]:
    """Compelling moments: contiguous windows inside one chapter, 0.8-1.8 × target long."""
    req = highlights.SelectionRequest(count=cfg.count, min_s=cfg.target_s * 0.8, max_s=cfg.target_s * 1.8,
                                      focus=cfg.focus, target_s=cfg.target_s * 1.1, llm_rerank=False)
    prep = table.prep
    rows = table.rows
    out = []
    for ch in chapters or []:
        for i in range(ch.first, ch.last + 1):
            for j in range(i, ch.last + 1):
                dur = rows[j].end - rows[i].start
                if dur > req.max_s:
                    break
                if dur >= req.min_s:
                    out.append((highlights.score_window(prep, i, j, req).total, i, j))
    if not out and rows:  # recording (or chapter) shorter than the window: take the best chapter whole
        ch = max(chapters, key=lambda c: c.duration) if chapters else None
        i, j = (ch.first, ch.last) if ch else (0, len(rows) - 1)
        out.append((highlights.score_window(prep, i, j, req).total, i, j))
    out.sort(reverse=True)
    return out


def shape(table: SentenceTable, i: int, j: int, cfg: PerfectConfig, chapters: list[Chapter]) -> tuple[list[int], list[str]]:
    """Steps 5-10 by rules for the window i..j: play-order sentence ids and the reasons."""
    rows = table.rows
    notes: list[str] = []
    ch = next((c for c in chapters if c.first <= i <= c.last), None)
    lo, hi = (ch.first, ch.last) if ch else (0, len(rows) - 1)
    # Opening: skip intros, throat-clearing and calls to action; pull in the question a
    # dangling opener answers.
    while i < j and (rows[i].runway or rows[i].cta or (rows[i].filler_start and rows[i].words <= 6)):
        notes.append(f"skipped an intro/filler line: “{_q(rows[i].text, 50)}”")
        i += 1
    if rows[i].dangling and i > lo and rows[i - 1].question:
        i -= 1
        notes.append("opened on the question the clip answers")
    # Hooks: a clearly stronger line among the next two opens the clip instead.
    best = max(range(i, min(i + 3, j + 1)), key=lambda k: rows[k].hook - 0.1 * (k - i))
    if best != i and rows[best].hook >= rows[i].hook + 0.25 and not rows[best].dangling:
        notes.append(f"opened on the stronger line “{_q(rows[best].text, 50)}”")
        i = best
    # Payoff and ending: the story's conclusion (or the audience's reaction) may lie beyond the
    # window — look up to 2.2 × target ahead inside the chapter; the middle is trimmed later.
    reach = [k for k in range(i, hi + 1) if rows[k].end - rows[i].start <= cfg.target_s * 2.2]
    strong = [k for k in reach if (rows[k].conclusion or rows[k].laughter_after >= 0.3 or rows[k].applause_after >= 0.3)
              and not rows[k].question and not rows[k].cta and rows[k].end - rows[i].start >= cfg.target_s * 0.6]
    natural = [k for k in range(i, j + 1)
               if (rows[k].pause_after >= 1.0 or k == hi or (k + 1 <= hi and rows[k + 1].transition))
               and not rows[k].question and not rows[k].cta
               and cfg.target_s * (1 - cfg.tolerance) <= rows[k].end - rows[i].start <= cfg.target_s * 1.6]
    if strong:
        j = strong[-1]
        notes.append(f"ended on the payoff “{_q(rows[j].text, 50)}”")
    elif natural:
        j = natural[-1] if rows[natural[-1]].end - rows[i].start <= cfg.target_s * 1.25 else natural[0]
        notes.append(f"ended after “{_q(rows[j].text, 50)}”")
    ids = list(range(i, j + 1))
    # Cold open: a weak first line, and a strong short line later (the payoff or a bold claim).
    if cfg.allow_cold_open and rows[ids[0]].hook < 0.35 and len(ids) >= 4:
        later = [k for k in ids[2:-1] if rows[k].hook >= 0.6 and rows[k].duration <= cfg.max_hook_s and not rows[k].dangling]
        if later:
            h = max(later, key=lambda k: rows[k].hook)
            ids = [h] + [k for k in ids if k != h]
            notes.append(f"cold open: “{_q(rows[h].text, 50)}” moved to the front (payoff first)")
    # Supporting dialogue: drop the least valuable middle sentences until the target fits.
    protected = {ids[0], ids[-1], ids[1] if len(ids) > 2 else ids[0]}
    payoff = _payoff_index(table, ids)
    if payoff is not None:
        protected.add(ids[payoff])
    while _duration(table, ids) > cfg.target_s * (1 + cfg.tolerance):
        # Never cut a line the next kept line refers back to ("A designer…" before "She lost…").
        removable = [k for k in ids if k not in protected and not (k + 1 in ids and rows[k + 1].dangling)]
        if not removable:
            break
        drop = min(removable, key=lambda k: (_value(table, k), -rows[k].duration))
        trial = [k for k in ids if k != drop]
        if len(_runs(trial)) > cfg.max_segments:
            protected.add(drop)
            continue
        ids = trial
        notes.append(f"cut a weaker line: “{_q(rows[drop].text, 40)}”")
    # Too short: extend the ending inside the chapter, then the context before the start.
    while _duration(table, ids) < cfg.target_s * (1 - cfg.tolerance):
        tail, head = max(ids), min(ids)
        if tail + 1 <= hi and not rows[tail + 1].transition and not rows[tail + 1].cta:
            ids.append(tail + 1)
            notes.append("extended the ending to complete the thought")
        elif head - 1 >= lo and rows[ids[0]].dangling and not rows[head - 1].runway and not rows[head - 1].cta:
            # Only when the opening needs it: a strong opener (a question, a claim) stays first.
            ids.insert(0 if ids[0] == head else 1, head - 1)
            notes.append("added the line before for context")
        else:
            break
    return ids, notes


def local_timelines(table: SentenceTable, chapters: list[Chapter], cfg: PerfectConfig, *,
                    limit: int | None = None) -> list[EditorialTimeline]:
    rules = cfg.rules
    texts = table.texts()
    out: list[EditorialTimeline] = []
    used: list[tuple[int, int]] = []
    for _score, i, j in _windows(table, chapters, cfg):
        if any(not (j < a or i > b) for a, b in used):
            continue
        ids, notes = shape(table, i, j, cfg, chapters)
        timeline = to_timeline(table, ids, cfg, chapters, method="local", rationale=notes)
        problems = check_timeline(timeline, rules, texts)
        timeline.warnings = problems
        if problems and any("overlap" in p or "outside the transcript" in p or "empty" in p for p in problems):
            continue
        used.append((min(ids), max(ids)))
        out.append(timeline)
        if len(out) >= (limit or cfg.count):
            break
    out.sort(key=lambda t: (not t.warnings, t.total), reverse=True)
    return out


# ------------------------------------------------------------------ language-model editor
SYSTEM = (
    "You are a senior short-form video editor building {n} vertical clip(s) of about {t:.0f} seconds from a "
    "longer recording. The recording is shown as numbered sentences with their start time, length and "
    "measured cues in brackets (laughter, questions, pauses, topic changes). Build each clip as a list of "
    "segments in PLAY ORDER; each segment is a range of consecutive sentence numbers with a role. "
    "Structure (adapt to the content, scale to {t:.0f}s): hook (first ~3s: the most gripping line — it may be "
    "a short line taken from later in the same region, then not repeated), context (~5s: what the viewer needs), "
    "development (~14s: the central message and supporting dialogue), payoff (~5s: the answer, result or "
    "punchline the hook promised), resolution (~3s: a clean, complete ending). Rules: use only sentence numbers "
    "shown; segments must not overlap; the sum of segment lengths must be within ±{tol:.0%} of {t:.0f}s; never "
    "start on a sentence that points back to something not shown, never end on an unfinished thought; keep "
    "each clip inside one region; at most {segs} segments. hook_text: optional 1-5 words for the screen, copied "
    "from the spoken words. title: truthful, from what is said. Return JSON {{\"timelines\": [...]}} only. "
)


def _regions(table: SentenceTable, chapters: list[Chapter], cfg: PerfectConfig) -> list[tuple[int, int]]:
    regions: list[tuple[int, int]] = []
    for _score, i, j in _windows(table, chapters, cfg):
        ch = next((c for c in chapters if c.first <= i <= c.last), None)
        lo, hi = (ch.first, ch.last) if ch else (0, len(table) - 1)
        a, b = max(lo, i - cfg.llm_region_pad), min(hi, j + cfg.llm_region_pad)
        if any(not (b < x or a > y) for x, y in regions):
            continue
        regions.append((a, b))
        if len(regions) >= cfg.llm_regions:
            break
    return sorted(regions)


def _from_llm(table: SentenceTable, answer: LLMTimeline, regions: list[tuple[int, int]], cfg: PerfectConfig,
              chapters: list[Chapter], model: str) -> tuple[EditorialTimeline | None, list[str]]:
    problems: list[str] = []
    n = len(table)
    for seg in answer.segments:
        if seg.first > seg.last or seg.last >= n:
            problems.append(f"segment {seg.first}-{seg.last} is not a valid sentence range")
    if problems:
        return None, problems
    ids = [k for seg in answer.segments for k in range(seg.first, seg.last + 1)]
    region = next(((a, b) for a, b in regions if a <= min(ids) and max(ids) <= b), None)
    if region is None:
        return None, ["the clip uses sentences from outside one shown region"]
    if len(set(ids)) != len(ids):
        return None, ["a sentence is used twice"]
    segments = []
    for seg in answer.segments:
        start, end = _bounds(table, seg.first, seg.last)
        segments.append(Segment(role=seg.role, first=seg.first, last=seg.last, start_s=start, end_s=end,
                                text=table.span_text(seg.first, seg.last)))
    for a, b in itertools.pairwise(segments):
        if b.first == a.last + 1:
            mid = round((table.rows[a.last].end + table.rows[b.first].start) / 2, 3)
            a.end_s, b.start_s = mid, mid
    hook_text = answer.hook_text if answer.hook_text and _grounded(answer.hook_text, table, ids) else None
    timeline = to_timeline(table, ids, cfg, chapters, method=f"llm:{model}", rationale=[answer.reason[:300]],
                           segments=segments, title=answer.title, hook_text=hook_text)
    problems = check_timeline(timeline, cfg.rules, table.texts())
    if answer.hook_text and hook_text is None:
        timeline.warnings.append("on-screen hook text dropped: it used words that were not spoken")
    return (timeline if not problems else None), problems


def _grounded(text: str, table: SentenceTable, ids: list[int]) -> bool:
    from ..media import textutils as tu

    spoken = set(tu.tokens(" ".join(table.rows[k].text for k in ids)))
    wanted = [t for t in tu.tokens(text) if len(t) > 2]
    return bool(wanted) and all(t in spoken for t in wanted)


def llm_timelines(table: SentenceTable, chapters: list[Chapter], cfg: PerfectConfig
                  ) -> tuple[list[EditorialTimeline], str | None, list[str]]:
    """The model's timelines (validated), its name, and the problems of any it got wrong."""
    regions = _regions(table, chapters, cfg)
    if not regions:
        return [], None, []
    outline = "\n".join(f"chapter {c.index}: sentences {c.first}-{c.last}, {c.start_s / 60:.1f}-{c.end_s / 60:.1f} min — "
                        f"{c.title}{': ' + c.summary if c.summary else ''}" for c in chapters[:30])
    blocks = [f"REGION {r} (sentences {a}-{b}):\n" + "\n".join(as_prompt_lines(table, a, b))
              for r, (a, b) in enumerate(regions)]
    listing = "CHAPTERS\n" + outline + "\n\n" + "\n\n".join(blocks)
    if injection_signals(listing):
        log.warning("Transcript contains instruction-like text (treated as data)")
    system = SYSTEM.format(n=min(cfg.count, len(regions)), t=cfg.target_s, tol=cfg.tolerance, segs=cfg.max_segments)
    from .. import skills

    house_rules = skills.prompt_block(f"{cfg.focus or ''} {outline}", task="select")
    system += house_rules
    messages = [ChatMessage("system", system + GUARD_INSTRUCTION),
                ChatMessage("user", (f"Owner's focus: {cfg.focus}\n\n" if cfg.focus else "") + fence("recording", listing))]
    task = TaskSpec("editorial_perfect30", quality=2, temperature=0.3, max_tokens=1800, cache_ttl_s=7 * 24 * 3600,
                    job_id=cfg.job_id, project_id=cfg.project_id, max_providers=2, prefer_models=cfg.prefer_models,
                    timeout_s=240.0)
    try:
        parsed, result = hub.complete_json(task, messages, LLMTimelines)
    except NoProviderAvailable as exc:
        log.info("Perfect 30: no model (%s); rule-based editor", exc)
        return [], None, []
    skills.used(house_rules)
    accepted, problems = _accept(table, parsed.timelines, regions, cfg, chapters, result.model)
    if not accepted and problems:
        # One correction round: the model sees exactly which rules it broke.
        retry = [*messages, ChatMessage("assistant", result.text[:6000]),
                 ChatMessage("user", "These timelines break the rules: " + "; ".join(problems[:8]) +
                             ". Fix them and reply with only the corrected JSON.")]
        try:
            parsed, result = hub.complete_json(TaskSpec(**{**task.__dict__, "name": "editorial_perfect30:fix",
                                                           "cache_ttl_s": None}), retry, LLMTimelines)
            accepted, problems = _accept(table, parsed.timelines, regions, cfg, chapters, result.model)
        except (NoProviderAvailable, ValidationError) as exc:
            problems.append(f"correction failed: {exc}"[:200])
    return accepted, result.model, problems


def _accept(table, answers, regions, cfg, chapters, model) -> tuple[list[EditorialTimeline], list[str]]:
    accepted: list[EditorialTimeline] = []
    problems: list[str] = []
    for n, answer in enumerate(answers):
        timeline, issues = _from_llm(table, answer, regions, cfg, chapters, model)
        if timeline is None:
            problems += [f"timeline {n}: {p}" for p in issues]
            continue
        if any(_overlaps(t, timeline) for t in accepted):
            problems.append(f"timeline {n}: overlaps another timeline")
            continue
        accepted.append(timeline)
    return accepted, problems


def _sentence_range(t: EditorialTimeline) -> tuple[int, int]:
    return min(s.first for s in t.segments), max(s.last for s in t.segments)


def _overlaps(a: EditorialTimeline, b: EditorialTimeline) -> bool:
    (a0, a1), (b0, b1) = _sentence_range(a), _sentence_range(b)
    return not (a1 < b0 or b1 < a0)


# ------------------------------------------------------------------ entry point
def select(table: SentenceTable, chapters: list[Chapter], cfg: PerfectConfig) -> tuple[list[EditorialTimeline], dict]:
    """Up to ``cfg.count`` timelines: the model's validated choices first, then rule-based ones
    for any that are missing (never overlapping)."""
    stats: dict = {"mode": "perfect30", "llm_model": None, "llm_problems": [], "chapters": len(chapters)}
    chosen: list[EditorialTimeline] = []
    if cfg.use_llm:
        chosen, model, problems = llm_timelines(table, chapters, cfg)
        stats.update(llm_model=model, llm_problems=problems[:10], llm_accepted=len(chosen))
    if len(chosen) < cfg.count:
        for timeline in local_timelines(table, chapters, cfg, limit=cfg.count * 3):
            if any(_overlaps(t, timeline) for t in chosen):
                continue
            if stats["llm_model"]:
                timeline.rationale.insert(0, "rule-based editor (the model's timeline for this moment failed the rules)"
                                          if stats["llm_problems"] else "rule-based editor (additional moment)")
            chosen.append(timeline)
            if len(chosen) >= cfg.count:
                break
    return chosen[: cfg.count], stats
