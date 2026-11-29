"""Funny mode: setup → punchline → reaction → laughter → natural ending.

Laughter is evidence, not proof. A moment is built only when the measured laughter (YAMNet, per
~1 s window) *follows a line*: the punchline is the sentence that ends just before the laugh
starts. Laughter with no line before it (laugh tracks, giggling while greeting, music) and
"punchlines" that are only "haha"/"yeah" are rejected. When the recording is full of laughter
the threshold rises with it, so a constantly laughing audience does not make every line a joke.

* **Setup** — earlier sentences on the same topic (embedding similarity, no long pause or topic
  change in between), up to ``max_setup_s``; never opening on a line that points back.
* **Reaction** — what is said while people laugh and one short verbal reaction after it.
* **Ending** — ``tail_s`` (default 1.5 s) after the laughter fades, stopping before the next
  word starts, so the beat lands and the next thought does not begin.

A connected language model may verify each candidate (is it comedy? how funny? does the setup
start earlier?); its verdicts are validated and only re-rank or move the setup start within the
shown context. With no laughter in the audio Funny mode says so instead of guessing (finding
jokes from the transcript alone is on the roadmap: docs/plans/CLIPFORGE_2_CONTINUATION.md).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from ..media import textutils as tu
from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.hub import TaskSpec, hub
from ..security.untrusted import GUARD_INSTRUCTION, fence
from .contracts import Chapter, EditorialTimeline, LLMJokeVerdicts, Segment
from .signals import SentenceTable, as_prompt_lines

log = logging.getLogger(__name__)



def _skills(text: str):
    from .. import skills

    return skills.prompt_block(text, task="select")

def _q(text: str, limit: int) -> str:
    """A quoted excerpt, cut at a word boundary with an ellipsis when shortened."""
    text = text.strip()
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"

STEPS = ["laughter detection", "punchline", "setup", "reaction", "timing", "ending", "verification", "timeline"]
LAUGH_ONLY = {"haha", "hahaha", "ha", "lol", "lmao", "hehe", "yeah", "yes", "no", "right", "okay", "ok", "oh", "wow",
              "ہاہا", "हाहा"}
COMIC_CUES = {"imagine", "literally", "apparently", "turns", "somehow", "accidentally", "instead", "except",
              "actually", "suddenly", "worst", "ridiculous", "never", "nobody", "obviously", "supposedly"}


@dataclass
class FunnyConfig:
    count: int = 3
    min_laughter: float = 0.3        # YAMNet laughter score that counts as a laugh
    tail_s: float = 1.5              # end this long after the laughter fades (1-2 s)
    min_setup_s: float = 6.0        # a setup shorter than this always takes the line before
    max_setup_s: float = 25.0
    max_clip_s: float = 60.0
    min_clip_s: float = 5.0
    use_llm: bool = True
    prefer_models: tuple[str, ...] = ()
    job_id: object = None
    project_id: object = None


@dataclass
class Laugh:
    start: float
    end: float
    peak: float

    @property
    def duration(self) -> float:
        return self.end - self.start


def laughs(events: list[dict], *, threshold: float, merge_gap_s: float = 1.0, min_s: float = 0.4) -> list[Laugh]:
    """Laughter spans from per-window audio events (adaptive: a recording full of laughter needs
    louder laughs to count)."""
    scores = sorted(float(e.get("laughter", 0.0)) for e in events if e.get("laughter"))
    total = max(1, len(events))
    if len(scores) / total > 0.25:  # laughter in more than a quarter of the windows: raise the bar
        threshold = max(threshold, float(np.percentile(scores, 75)))
    spans: list[Laugh] = []
    for e in sorted(events, key=lambda e: e["t"]):
        level = float(e.get("laughter", 0.0))
        if level < threshold:
            continue
        t0, t1 = e["t"] - 0.5, e["t"] + 0.5
        if spans and t0 - spans[-1].end <= merge_gap_s:
            spans[-1].end = max(spans[-1].end, t1)
            spans[-1].peak = max(spans[-1].peak, level)
        else:
            spans.append(Laugh(max(0.0, t0), t1, level))
    return [s for s in spans if s.duration >= min_s]


def _punchline(table: SentenceTable, laugh: Laugh) -> int | None:
    """The sentence that ends just before (or as) the laugh starts and says something."""
    rows = table.rows
    best = None
    for row in rows:
        if row.end > laugh.start + 0.8:
            break
        if row.end >= laugh.start - 3.0:
            best = row.k
    while best is not None:
        toks = tu.tokens(rows[best].text)
        if toks and not all(t in LAUGH_ONLY for t in toks) and len(toks) >= 3:
            return best
        # "Haha yeah" right before the laugh: the line before it is the punchline.
        if best == 0 or rows[best].start - rows[best - 1].end > 2.0:
            return None
        best -= 1
    return None


def _setup_start(table: SentenceTable, punch: int, chapters: list[Chapter], cfg: FunnyConfig) -> int:
    rows = table.rows
    ch = next((c for c in chapters if c.first <= punch <= c.last), None)
    lo = ch.first if ch else 0
    first = punch
    while first - 1 >= lo:
        prev = rows[first - 1]
        if rows[punch].end - prev.start > cfg.max_setup_s:
            break
        if prev.pause_after >= 2.5 or rows[first].transition or prev.cta or prev.runway:
            break
        related = max(table.similarity(prev.k, punch), table.similarity(prev.k, first))
        short = rows[punch].start - rows[first].start < cfg.min_setup_s
        if related < 0.15 and first < punch and not short:  # a different subject: the setup started after it
            break
        first -= 1
    # Never open on a line that points back to something not in the clip.
    while first < punch and (rows[first].dangling or rows[first].filler_start):
        if first - 1 >= lo and rows[punch].end - rows[first - 1].start <= cfg.max_setup_s:
            first -= 1
            break
        first += 1
    return first


def _ending(table: SentenceTable, punch: int, laugh: Laugh, cfg: FunnyConfig) -> tuple[int, float]:
    """(last sentence, end time): ``tail_s`` after the laugh, before the next words start."""
    rows = table.rows
    target = laugh.end + cfg.tail_s
    last = punch
    for row in rows[punch + 1:]:
        if row.start >= target - 0.2:
            break
        if row.end <= laugh.end + 1.0 or row.words <= 6:  # reaction lines said through/after the laugh
            last = row.k
        else:
            break
    end = max(target, rows[last].end + 0.25)
    if last + 1 < len(rows):
        end = min(end, rows[last + 1].start - 0.05)
    return last, round(max(end, rows[last].end), 3)


def _score(table: SentenceTable, first: int, punch: int, last: int, laugh: Laugh, end_s: float) -> dict[str, float]:
    rows = table.rows
    gap = laugh.start - rows[punch].end
    timing = float(np.exp(-((gap - 0.3) ** 2) / (2 * 0.9 ** 2)))  # laugh right after the line
    toks = set(tu.tokens(" ".join(rows[k].text for k in range(first, punch + 1))))
    setup_s = rows[punch].start - rows[first].start
    return {k: round(float(v), 3) for k, v in {
        "laughter": min(1.0, 0.6 * laugh.peak + 0.4 * min(1.0, laugh.duration / 3.0)),
        "timing": timing,
        "setup": float(np.exp(-((setup_s - 8.0) ** 2) / (2 * 7.0 ** 2))) if first < punch else 0.5,
        "wordplay": min(1.0, len(toks & COMIC_CUES) / 2),
        "completeness": 1.0 - 0.5 * rows[first].dangling,
        "length": float(np.exp(-(((end_s - rows[first].start) - 25.0) ** 2) / (2 * 15.0 ** 2))),
    }.items()}


WEIGHTS = {"laughter": 0.35, "timing": 0.2, "setup": 0.15, "wordplay": 0.05, "completeness": 0.15, "length": 0.10}


def _timeline(table: SentenceTable, first: int, punch: int, last: int, end_s: float, laugh: Laugh | None,
              scores: dict[str, float], chapters: list[Chapter], notes: list[str], method: str) -> EditorialTimeline:
    rows = table.rows
    start = round(max(rows[first].start - 0.15, rows[first - 1].end + 0.02 if first > 0 else 0.0), 3)
    segs: list[Segment] = []
    if first < punch:
        segs.append(Segment(role="setup", first=first, last=punch - 1, start_s=start,
                            end_s=round((rows[punch - 1].end + rows[punch].start) / 2, 3),
                            text=table.span_text(first, punch - 1)))
    p_start = segs[-1].end_s if segs else start
    if last > punch:
        p_end = round((rows[punch].end + rows[punch + 1].start) / 2, 3)
        segs.append(Segment(role="punchline", first=punch, last=punch, start_s=p_start, end_s=p_end, text=rows[punch].text))
        segs.append(Segment(role="reaction", first=punch + 1, last=last, start_s=p_end, end_s=end_s,
                            text=table.span_text(punch + 1, last)))
    else:
        segs.append(Segment(role="punchline", first=punch, last=punch, start_s=p_start, end_s=end_s, text=rows[punch].text))
    total = sum(WEIGHTS[k] * scores.get(k, 0.0) for k in WEIGHTS) / sum(WEIGHTS.values())
    chapter = next((c.index for c in chapters if c.first <= first <= c.last), None)
    if laugh is not None:
        notes = [f"laughter {laugh.start:.1f}-{laugh.end:.1f}s (peak {laugh.peak:.2f}) right after the punchline",
                 *notes]
    return EditorialTimeline(mode="funny", segments=segs, title="", chapter=chapter, scores=scores,
                             total=round(total, 4), rationale=notes, method=method, steps=list(STEPS))


def local_moments(table: SentenceTable, events: list[dict], chapters: list[Chapter], cfg: FunnyConfig
                  ) -> tuple[list[EditorialTimeline], list[str]]:
    rejected: list[str] = []
    out: list[EditorialTimeline] = []
    for laugh in laughs(events, threshold=cfg.min_laughter):
        punch = _punchline(table, laugh)
        if punch is None:
            rejected.append(f"laughter at {laugh.start:.1f}s has no line before it (not treated as a joke)")
            continue
        row = table.rows[punch]
        if row.runway or row.cta:
            rejected.append(f"laughter at {laugh.start:.1f}s follows an intro/call to action (not a joke)")
            continue
        first = _setup_start(table, punch, chapters, cfg)
        last, end_s = _ending(table, punch, laugh, cfg)
        length = end_s - table.rows[first].start
        if length < cfg.min_clip_s or length > cfg.max_clip_s:
            rejected.append(f"laughter at {laugh.start:.1f}s: a {length:.0f}s moment is outside the length limits")
            continue
        notes = [f"punchline: “{_q(row.text, 60)}”", f"ends {cfg.tail_s:.1f}s after the laughter fades"]
        out.append(_timeline(table, first, punch, last, end_s, laugh, _score(table, first, punch, last, laugh, end_s),
                             chapters, notes, "local"))
    out.sort(key=lambda t: t.total, reverse=True)
    kept: list[EditorialTimeline] = []
    for t in out:  # one moment per stretch of the recording
        a, b = t.span
        if all(b <= k.span[0] or a >= k.span[1] for k in kept):
            kept.append(t)
    return kept, rejected


def verify_with_llm(table: SentenceTable, moments: list[EditorialTimeline], cfg: FunnyConfig) -> str | None:
    """Ask a model whether each moment is comedy; demote non-jokes, optionally start the setup earlier."""
    if not moments:
        return None
    blocks = []
    for n, m in enumerate(moments):
        first = min(s.first for s in m.segments)
        last = max(s.last for s in m.segments)
        lo = max(0, first - 3)
        lines = as_prompt_lines(table, lo, min(len(table) - 1, last + 1))
        roles = ", ".join(f"{s.role}: {s.first}-{s.last}" for s in m.segments)
        blocks.append(f"[{n}] ({roles}; setup may start anywhere in {lo}-{first})\n" + "\n".join(lines))
    house_rules = _skills("funny comedy joke laugh")
    messages = [
        ChatMessage("system", "You are a comedy editor. Each numbered moment is a candidate funny clip: a setup, a "
                              "punchline and the reaction, shown as numbered sentences with measured cues. Laughter "
                              "alone does not make a joke (people laugh nervously, politely, or at a greeting). For "
                              "each moment decide is_comedy, rate funny 0-10, and give setup_first if the setup "
                              "really starts at an earlier shown sentence (else null). Return JSON "
                              "{\"verdicts\":[{\"id\",\"is_comedy\",\"funny\",\"setup_first\",\"reason\"}]} only. "
                              + house_rules + GUARD_INSTRUCTION),
        ChatMessage("user", fence("moments", "\n\n".join(blocks))),
    ]
    try:
        parsed, result = hub.complete_json(TaskSpec("editorial_funny", quality=2, temperature=0.2, max_tokens=1200,
                                                    cache_ttl_s=7 * 24 * 3600, job_id=cfg.job_id,
                                                    project_id=cfg.project_id, prefer_models=cfg.prefer_models,
                                                    timeout_s=180.0), messages, LLMJokeVerdicts)
    except NoProviderAvailable as exc:
        log.info("Funny mode: no model to verify jokes (%s)", exc)
        return None
    from .. import skills

    skills.used(house_rules)
    by_id = {v.id: v for v in parsed.verdicts}
    for n, m in enumerate(moments):
        verdict = by_id.get(n)
        if verdict is None:
            continue
        m.scores["llm_funny"] = round(verdict.funny / 10, 3)
        m.method = f"local+llm:{result.model}"
        m.rationale.append(f"model: {verdict.reason[:160]}")
        if not verdict.is_comedy:
            m.total = round(m.total * 0.4, 4)
            m.warnings.append("the model judged this laughter not to follow a joke")
        else:
            m.total = round(0.7 * m.total + 0.3 * verdict.funny / 10, 4)
        first = min(s.first for s in m.segments)
        if verdict.setup_first is not None and max(0, first - 3) <= verdict.setup_first < first:
            seg = m.segments[0]
            if seg.role == "setup":
                seg.first = verdict.setup_first
                seg.start_s = round(max(table.rows[verdict.setup_first].start - 0.15,
                                        table.rows[verdict.setup_first - 1].end + 0.02 if verdict.setup_first else 0.0), 3)
                seg.text = table.span_text(seg.first, seg.last)
                m.rationale.append(f"setup starts earlier, at sentence {verdict.setup_first} (model)")
    moments.sort(key=lambda t: t.total, reverse=True)
    return result.model


def select(table: SentenceTable, events: list[dict], chapters: list[Chapter], cfg: FunnyConfig
           ) -> tuple[list[EditorialTimeline], dict]:
    stats: dict = {"mode": "funny", "laughs": len(laughs(events, threshold=cfg.min_laughter)), "llm_model": None}
    moments, rejected = local_moments(table, events, chapters, cfg)
    stats["rejected"] = rejected[:20]
    if cfg.use_llm and moments:
        stats["llm_model"] = verify_with_llm(table, moments[: cfg.count * 3], cfg)
        moments = [m for m in moments if "the model judged" not in " ".join(m.warnings)] + \
                  [m for m in moments if "the model judged" in " ".join(m.warnings)]
    if not moments:
        stats["explanation"] = ("No laughter that follows a line was found in the audio, so Funny mode "
                                "found no moments instead of guessing.")
    return moments[: cfg.count], stats
