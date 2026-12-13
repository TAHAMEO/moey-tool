"""Highlight discovery: candidate windows, scoring, validation and selection (Part 11).

Every candidate starts at a sentence start and ends at a sentence end. Ten
interpretable 0–1 scores are combined with the *active strategy's* weights,
so the learning engine can shift what "good" means using evidence. An LLM may
re-rank only the top few candidates when one is connected and within budget;
the local score always exists, so the pipeline never depends on paid APIs.

Scores are potential estimates, never predictions of virality.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from pydantic import BaseModel, Field, field_validator

from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.embeddings import get_embedder
from ..providers.hub import TaskSpec, hub
from ..security.untrusted import GUARD_INSTRUCTION, fence, injection_signals
from . import clip_prompt
from . import lang_markers as lm
from . import textutils as tu

log = logging.getLogger(__name__)

SCORE_KEYS = ("hook", "clarity", "emotion", "novelty", "information", "completeness", "visual", "audio",
              "relevance", "platform")
DEFAULT_WEIGHTS = {"hook": 0.20, "clarity": 0.08, "emotion": 0.10, "novelty": 0.08, "information": 0.14,
                   "completeness": 0.14, "visual": 0.06, "audio": 0.06, "relevance": 0.08, "platform": 0.06}
REASONS = {
    "hook": "Strong opening hook",
    "clarity": "Clear, confident delivery",
    "emotion": "Emotional language or audience reaction",
    "novelty": "Distinctive, non-generic content",
    "information": "Specific, information-dense",
    "completeness": "Self-contained thought with a clear ending",
    "visual": "Sharp, well-lit frames with a visible speaker",
    "audio": "Clean, consistent audio",
    "relevance": "Matches your requested topic or proven interests",
    "platform": "Length fits the target platform",
}


@dataclass
class SourceSignals:
    duration: float
    levels_db: list[float] = field(default_factory=list)
    level_window_s: float = 0.5
    silences: list[tuple[float, float]] = field(default_factory=list)
    scenes: list[dict] = field(default_factory=list)
    visual: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)
    has_video: bool = True


@dataclass
class SelectionRequest:
    count: int
    min_s: float
    max_s: float
    focus: str | None = None
    interests: list[str] = field(default_factory=list)
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    target_s: float | None = None
    llm_rerank: bool = True
    job_id: Any = None
    project_id: Any = None
    #: Topics the owner said they don't want (clips they rated 👎 "not my topic"): lowers relevance.
    avoid: list[str] = field(default_factory=list)
    #: The transcript's language ("ur", "hi", "en"…; None: told by each sentence's script). 0.8.
    language: str | None = None
    #: "0.8": each sentence judged with its language's word lists (Urdu, Hindi, Roman Urdu as well as
    #: English), stories count as hooks, words that need the screen and housekeeping count against a
    #: clip. "0.7": English lists only, as before (Settings → Clips → *Smarter clip finder* off).
    rules: str = "0.8"
    #: With the AI review on and the 0.8 rules: how many of the best non-overlapping windows the AI rates
    #: by the written rubric (Settings → Clips → *AI review candidates*). 0.7 rated 12 by its own prompt.
    review_top: int = 30
    #: The owner's own words for what to clip ("funny moments", "only the money clips", "sirf kahaniyan"),
    #: read by media/clip_prompt.py with the 0.8 rules. A topic stays in ``focus``.
    prompt: str | None = None


@dataclass
class Candidate:
    first: int
    last: int
    start: float
    end: float
    text: str
    hook: str
    scores: dict[str, float]
    total: float
    reasons: list[str]
    features: dict[str, Any]
    method: str = "local_heuristic"
    llm: dict[str, Any] | None = None
    adjusted: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


def _clip01(x: float) -> float:
    return max(0.0, min(1.0, x))


def _span_values(times_values: list[tuple[float, Any]], start: float, end: float) -> list[Any]:
    return [v for t, v in times_values if start <= t <= end]


class _Index:
    """Precomputed per-sentence features so thousands of windows score fast."""

    def __init__(self, words: list[dict], sigs: SourceSignals, *, language: str | None = None, rules: str = "0.7",
                 prompt: str | None = None):
        self.words = words
        self.sents = tu.sentences(words)
        self.sigs = sigs
        self.rules = rules
        self.prompt = clip_prompt.parse(prompt) if rules == "0.8" else clip_prompt.ClipPrompt()
        docs = [s.text for s in self.sents]
        # 0.8: each sentence's word lists from its language and script (an English sentence: 0.7's lists).
        self.markers = [lm.for_sentence(language, d) if rules == "0.8" else lm.ENGLISH for d in docs]
        self.content = [lm.content_words(d, m) for d, m in zip(docs, self.markers, strict=True)]
        self.idf = tu.idf_table(docs) if all(m is lm.ENGLISH for m in self.markers) else _idf(self.content)
        all_idf = [self.idf.get(t, 1.0) for words_ in self.content for t in words_]
        self.idf_lo, self.idf_hi = (np.percentile(all_idf, 10), np.percentile(all_idf, 90)) if all_idf else (1.0, 2.0)
        levels = np.asarray(sigs.levels_db or [0.0])
        voiced = levels[levels > np.percentile(levels, 15)] if levels.size > 4 else levels
        self.level_mean = float(voiced.mean()) if voiced.size else float(levels.mean()) if levels.size else 0.0
        # A flat level curve (silence, a test tone) has no voiced part: std would be NaN, which
        # turns every energy score — and so every total — into NaN.
        std = float(voiced.std()) if voiced.size > 1 else 0.0
        self.level_std = std if np.isfinite(std) and std > 0 else 1.0
        embedder = get_embedder()
        self.sent_vecs = np.asarray(embedder.embed(docs), dtype=np.float32) if docs else np.zeros((0, 356))
        self.per_sentence = [self._sentence_features(k, s) for k, s in enumerate(self.sents)]

    def _sentence_features(self, k: int, s: tu.Sentence) -> dict[str, Any]:
        m = self.markers[k]  # lm.ENGLISH (0.7's lists) unless the 0.8 rules found another language
        span = self.words[s.first:s.last + 1]
        toks = tu.tokens(s.text)
        content = self.content[k]
        core = lm.strip_discourse(s.text, m)
        first_tokens = tu.tokens(core)[:2]
        return {
            "n": len(span),
            "dur": max(0.01, s.end - s.start),
            "conf": float(np.mean([w.get("conf", 1.0) for w in span])) if span else 0.0,
            "fillers": sum(1 for t in toks if t in m.fillers),
            "content": len(content),
            "idf": float(np.mean([self.idf.get(t, 1.0) for t in content])) if content else 0.0,
            "emotion": max([m.emotion.get(t, 0.0) for t in toks] or [0.0]),
            "info": len(m.info_markers.findall(s.text)),
            "numbers": len(m.numbers.findall(s.text)),
            "question": s.text.rstrip().endswith(("?", "؟") if self.rules == "0.8" else "?"),
            "hook_open": bool(m.hook_openers.search(core)),
            "hook_words": sum(1 for t in toks if t in m.hook_words),
            "conclusion": bool(m.conclusion_markers.search(s.text)),
            "dangling": (bool(first_tokens) and first_tokens[0] in m.dangling_start) or bool(m.callback.search(s.text)),
            "filler_start": bool(toks) and toks[0] in m.start_fillers,
            "cta": bool(m.cta.search(s.text)),
            "transition": bool(m.transition.search(s.text)),
            # 0.8 (used only with rules "0.8"): a story starts, the screen is needed, housekeeping.
            "story": bool(m.story.search(s.text)),
            "screen": bool(m.screen.search(s.text)),
            "housekeeping": bool(m.housekeeping.search(s.text)),
            # 0.8 prompt clipping: what kind of moment the sentence belongs to (media/clip_prompt.py).
            "humor": bool(m.humor.search(s.text)),
            "narrative": bool(m.narrative.search(s.text)),
            "advice": bool(m.advice.search(s.text)),
            "opinion": bool(m.opinion.search(s.text)),
            "fact": bool(m.fact.search(s.text)),
        }

    def levels_between(self, start: float, end: float) -> np.ndarray:
        w = self.sigs.level_window_s
        a, b = int(start / w), max(int(start / w) + 1, math.ceil(end / w))
        return np.asarray(self.sigs.levels_db[a:b] or [self.level_mean])


def _idf(content: list[list[str]]) -> dict[str, float]:
    """tu.idf_table over already-chosen content words (each sentence's own language's)."""
    from collections import Counter

    df: Counter[str] = Counter()
    for words in content:
        df.update(set(words))
    n = max(1, len(content))
    return {term: math.log((1 + n) / (1 + count)) + 1.0 for term, count in df.items()}


def _window(idx: _Index, i: int, j: int, req: SelectionRequest, focus_vec, interest_vecs, avoid_vecs=None) -> Candidate:
    sents = idx.sents[i:j + 1]
    feats = idx.per_sentence[i:j + 1]
    start, end = sents[0].start, sents[-1].end
    duration = max(0.1, end - start)
    text = " ".join(s.text for s in sents)
    first = feats[0]
    n_words = sum(f["n"] for f in feats)
    wps = n_words / duration
    scores: dict[str, float] = {}

    # 0.8 rubric (eval/clips/RUBRIC.md): the start of a story is a hook; a greeting or "my name is" is not;
    # steps that need the screen and housekeeping can't stand alone in a Short.
    rubric = idx.rules == "0.8"
    story_open = rubric and (first["story"] or (len(feats) > 1 and feats[1]["story"]))
    screen = sum(f["screen"] for f in feats) if rubric else 0
    housekeeping = sum(f["housekeeping"] for f in feats) if rubric else 0
    scores["hook"] = _clip01(0.45 * first["hook_open"] + 0.15 * first["question"] + 0.15 * min(1.0, first["hook_words"] / 2)
                             + 0.10 * (first["numbers"] > 0) + 0.15 * (first["n"] <= 14)
                             - 0.45 * first["filler_start"] - 0.30 * first["dangling"]
                             + 0.35 * story_open - 0.45 * (rubric and first["housekeeping"]))
    filler_ratio = sum(f["fillers"] for f in feats) / max(1, n_words)
    wps_fit = math.exp(-((wps - 2.7) ** 2) / (2 * 0.8 ** 2))
    conf = float(np.average([f["conf"] for f in feats], weights=[f["n"] for f in feats]))
    scores["clarity"] = _clip01(0.5 * conf + 0.3 * wps_fit + 0.2 * (1 - min(1.0, filler_ratio * 5)))

    lex = max(f["emotion"] for f in feats)
    levels = idx.levels_between(start, end)
    energy_z = (float(levels.mean()) - idx.level_mean) / idx.level_std
    reactions = [e for e in idx.sigs.events if start <= e["t"] <= end]
    reaction = max([max(e.get("laughter", 0), e.get("applause", 0), e.get("cheering", 0)) for e in reactions] or [0.0])
    scores["emotion"] = _clip01(0.5 * lex + 0.25 * _clip01(0.5 + energy_z / 2) + 0.25 * reaction)

    idf_vals = [f["idf"] for f in feats if f["content"]]
    idf_mean = float(np.mean(idf_vals)) if idf_vals else idx.idf_lo
    scores["novelty"] = _clip01((idf_mean - idx.idf_lo) / max(1e-6, idx.idf_hi - idx.idf_lo))

    info = sum(f["info"] for f in feats)
    numbers = sum(f["numbers"] for f in feats)
    density = sum(f["content"] for f in feats) / max(1, n_words)
    cta = sum(f["cta"] for f in feats)
    scores["information"] = _clip01(0.4 * min(1.0, info / 3) + 0.3 * min(1.0, density / 0.5) + 0.3 * min(1.0, numbers / 2)
                                    - 0.35 * min(1, cta) - 0.30 * min(1.0, screen / 2))

    last_pause = 0.0
    if idx.sents[j].last + 1 < len(idx.words):
        last_pause = idx.words[idx.sents[j].last + 1]["start"] - idx.sents[j].end
    long_gaps = sum(1 for a, b in idx.sigs.silences if a > start + 0.5 and b < end - 0.5 and b - a > 2.5)
    # A clip should end before the speaker moves on to a new topic.
    topic_shift = any(f["transition"] for f in feats[1:])
    scores["completeness"] = _clip01(0.40 * (not first["dangling"] and not first["filler_start"]) + 0.20
                                     + 0.25 * any(f["conclusion"] for f in feats[-2:])
                                     + 0.15 * (last_pause >= 0.4 or j == len(idx.sents) - 1)
                                     - 0.15 * long_gaps - 0.35 * topic_shift - 0.15 * feats[-1]["cta"]
                                     - 0.25 * min(1.0, screen / 2) - 0.20 * min(1, housekeeping))

    if idx.sigs.has_video and idx.sigs.visual:
        vis = [v for v in idx.sigs.visual if start <= v["t"] <= end]
        if vis:
            sharp = float(np.median([v["sharpness"] for v in vis]))
            bright = float(np.median([v["brightness"] for v in vis]))
            face_ratio = sum(1 for v in vis if v["faces"]) / len(vis)
            cuts = sum(1 for s in idx.sigs.scenes if start < s["start"] < end)
            scores["visual"] = _clip01(0.4 * _clip01(math.log10(max(sharp, 1)) / 3) + 0.2 * (40 <= bright <= 215)
                                       + 0.25 * face_ratio + 0.15 * _clip01(1 - cuts / max(1, duration / 4)))
            features_faces = face_ratio
        else:
            scores["visual"] = 0.5
            features_faces = 0.0
    else:
        scores["visual"] = 0.5
        features_faces = 0.0

    silent = sum(max(0.0, min(b, end) - max(a, start)) for a, b in idx.sigs.silences)
    stability = _clip01(1 - float(levels.std()) / 12) if levels.size > 2 else 0.5
    clipping = float(np.mean(levels > -1.0)) if levels.size else 0.0
    scores["audio"] = _clip01(0.5 * (1 - silent / duration) + 0.3 * (1 - clipping * 10) + 0.2 * stability)

    window_vec = idx.sent_vecs[i:j + 1].mean(axis=0)
    norm = float(np.linalg.norm(window_vec)) or 1.0
    window_vec = window_vec / norm
    relevance = 0.5
    if focus_vec is not None:
        relevance = _clip01((float(window_vec @ focus_vec) - 0.35) / 0.4)
    if interest_vecs is not None and len(interest_vecs):
        best = float(np.max(interest_vecs @ window_vec))
        relevance = 0.7 * relevance + 0.3 * _clip01((best - 0.35) / 0.4)
    if avoid_vecs is not None and len(avoid_vecs):
        # Close to a topic the owner rated "not my topic": less relevant (an unrelated clip is unaffected).
        relevance = _clip01(relevance - 0.6 * _clip01((float(np.max(avoid_vecs @ window_vec)) - 0.45) / 0.35))
    scores["relevance"] = relevance

    target = req.target_s or min(req.max_s, max(req.min_s, (req.min_s + req.max_s) / 2))
    spread = max(6.0, (req.max_s - req.min_s) / 2.5)
    scores["platform"] = _clip01(math.exp(-((duration - target) ** 2) / (2 * spread ** 2)))

    weights = {k: req.weights.get(k, DEFAULT_WEIGHTS[k]) for k in SCORE_KEYS}
    total = sum(weights[k] * scores[k] for k in SCORE_KEYS) / max(1e-9, sum(weights.values()))
    top = sorted(SCORE_KEYS, key=lambda k: weights[k] * scores[k], reverse=True)
    reasons = [REASONS[k] for k in top if scores[k] >= 0.6][:3]
    extra: dict[str, Any] = {}
    if idx.prompt.kinds:
        # Prompt clipping (0.8): how well the window is what the owner asked for counts for half the score.
        fits = kind_fits(feats, scores, reactions, info=info, numbers=numbers, story_open=story_open)
        kind = max(idx.prompt.kinds, key=lambda k: fits[k])
        fit = fits[kind]
        total = (1 - PROMPT_SHARE) * total + PROMPT_SHARE * fit
        extra = {"prompt_fit": round(fit, 3), "prompt_kind": kind}
        if fit >= 0.5:
            reasons = [f"Fits your request: {clip_prompt.LABELS[kind]}", *reasons][:3]
    return Candidate(
        first=i, last=j, start=start, end=end, text=text, hook=sents[0].text, scores={k: round(v, 3) for k, v in scores.items()},
        total=round(total, 4), reasons=reasons,
        features={"duration": round(duration, 2), "words": n_words, "wps": round(wps, 2), "sentences": len(sents),
                  "first_word": tu.tokens(sents[0].text)[:1], "question_hook": first["question"],
                  "number_in_hook": first["numbers"] > 0, "face_ratio": round(features_faces, 2),
                  "energy_z": round(energy_z, 2), "reactions": round(reaction, 2), "filler_ratio": round(filler_ratio, 3),
                  **extra, "_vec": window_vec},
    )


#: With a prompt ("funny moments"): the share of a clip's score that is how well it fits the request, and
#: the fit a clip needs when the owner said "only".
PROMPT_SHARE = 0.5
ONLY_FIT = 0.45
#: "Only the money clips": the AI review's rating (out of 10) a clip needs, or without the AI review its
#: share of the best clip's score.
BEST_RATING = 7.0
BEST_SHARE = 0.9


def kind_fits(feats: list[dict], scores: dict[str, float], reactions: list[dict], *, info: int, numbers: int,
              story_open: bool) -> dict[str, float]:
    """0-1: how much a window is each kind of moment (media/clip_prompt.py KINDS), from its sentences'
    word lists and, when the audio was analysed, its laughter and applause."""
    n = max(1, len(feats))

    def count(key: str) -> int:
        return sum(1 for f in feats if f[key])

    laughter = max([e.get("laughter", 0.0) for e in reactions] or [0.0])
    applause = max([max(e.get("applause", 0.0), e.get("cheering", 0.0)) for e in reactions] or [0.0])
    humor = count("humor")
    return {
        "humor": _clip01(max(laughter, 0.6 * min(1.0, humor / 2) + (0.4 * scores["emotion"] if humor else 0.0))),
        "story": _clip01(0.45 * story_open + 0.55 * min(1.0, count("narrative") / n / 0.4)),
        "advice": _clip01(0.7 * min(1.0, count("advice") / 2) + 0.3 * min(1.0, info / 3)),
        "insight": _clip01(0.4 * min(1.0, info / 3) + 0.3 * scores["novelty"]
                           + 0.3 * any(f["conclusion"] for f in feats)),
        "emotion": _clip01(max(scores["emotion"], applause)),
        "opinion": _clip01(min(1.0, count("opinion") / 2)),
        "fact": _clip01(0.5 * min(1.0, numbers / 2) + 0.5 * min(1.0, count("fact") / 1.5)),
        "question-answer": 1.0 if feats[0]["question"] and n >= 3 else 0.0,
    }


def _overlap(a: Candidate, b: Candidate) -> float:
    inter = max(0.0, min(a.end, b.end) - max(a.start, b.start))
    return inter / max(1e-6, min(a.duration, b.duration))


@dataclass
class Prepared:
    """Everything needed to score any window of one transcript (built once per selection)."""

    idx: _Index
    focus_vec: Any
    interest_vecs: Any
    avoid_vecs: Any = None


def prepare(words: list[dict], sigs: SourceSignals, req: SelectionRequest) -> Prepared:
    idx = _Index(words, sigs, language=req.language, rules=req.rules, prompt=req.prompt)
    embedder = get_embedder()
    focus_vec = np.asarray(embedder.embed_one(req.focus), dtype=np.float32) if req.focus else None
    interest_vecs = np.asarray(embedder.embed(req.interests[:20]), dtype=np.float32) if req.interests else None
    avoid_vecs = np.asarray(embedder.embed(req.avoid[:10]), dtype=np.float32) if req.avoid else None
    return Prepared(idx, focus_vec, interest_vecs, avoid_vecs)


def score_window(prep: Prepared, i: int, j: int, req: SelectionRequest) -> Candidate:
    """Score sentences i..j (inclusive) with the ten local criteria."""
    return _window(prep.idx, i, j, req, prep.focus_vec, prep.interest_vecs, prep.avoid_vecs)


#: Long videos: the window budget is shared out per this many seconds of the video (0.8), so the last
#: hour of a 3-hour talk is searched as well as the first (before, the budget ran out at about 92 minutes).
BUCKET_S = 600.0


def _spans(sents, req: SelectionRequest) -> list[tuple[int, int]]:
    """Every (first, last) sentence pair whose length fits the clip length, in order (cheap: no scoring)."""
    spans: list[tuple[int, int]] = []
    for i in range(len(sents)):
        start = sents[i].start
        for j in range(i, len(sents)):
            duration = sents[j].end - start
            if duration > req.max_s:
                break
            if duration >= req.min_s:
                spans.append((i, j))
    return spans


def _share(sizes: list[int], budget: int) -> list[int]:
    """Split ``budget`` over buckets holding ``sizes`` windows: every bucket gets an equal share, and what a
    small bucket does not need goes to the others."""
    shares = [0] * len(sizes)
    open_ = [k for k, n in enumerate(sizes) if n]
    left = budget
    while open_ and left > 0:
        each = max(1, left // len(open_))
        still: list[int] = []
        for k in open_:
            give = min(each, sizes[k] - shares[k], left)
            shares[k] += give
            left -= give
            if shares[k] < sizes[k]:
                still.append(k)
            if left <= 0:
                break
        open_ = still
    return shares


def generate(words: list[dict], sigs: SourceSignals, req: SelectionRequest, *, max_windows: int = 8000,
             prep: Prepared | None = None, stats: dict[str, Any] | None = None) -> list[Candidate]:
    prep = prep or prepare(words, sigs, req)
    idx, focus_vec, interest_vecs, avoid_vecs = prep.idx, prep.focus_vec, prep.interest_vecs, prep.avoid_vecs
    if not idx.sents:
        return []
    spans = _spans(idx.sents, req)
    capped = len(spans) > max_windows
    if capped:
        # Share the budget per 10 minutes of video, and inside each part take windows evenly spread over it.
        buckets: dict[int, list[tuple[int, int]]] = {}
        for span in spans:
            buckets.setdefault(int(idx.sents[span[0]].start // BUCKET_S), []).append(span)
        keys = sorted(buckets)
        shares = _share([len(buckets[k]) for k in keys], max_windows)
        chosen: list[tuple[int, int]] = []
        for key, share in zip(keys, shares, strict=True):
            part = buckets[key]
            step = len(part) / share if share else 0
            chosen.extend(part[int(n * step)] for n in range(share))
        spans = chosen
    out = [_window(idx, i, j, req, focus_vec, interest_vecs, avoid_vecs) for i, j in spans]
    if stats is not None:
        stats["windows_scored"] = len(out)
        if capped:
            stats["window_cap_reached"] = True
            stats["window_note"] = (f"Long video: {len(out)} of the possible clip windows were scored, "
                                    f"spread over every {int(BUCKET_S // 60)} minutes of it")
    if not out:
        # Source shorter than the minimum: offer the whole thing as one clip.
        out.append(_window(idx, 0, len(idx.sents) - 1, req, focus_vec, interest_vecs, avoid_vecs))
    return out


def validate_context(cand: Candidate, idx_sents: list[tu.Sentence], words: list[dict], req: SelectionRequest) -> Candidate:
    """Fix clips that open mid-thought by pulling in the preceding sentence when it fits."""
    m = lm.for_sentence(req.language, cand.hook) if req.rules == "0.8" else lm.ENGLISH
    first_tok = tu.tokens(lm.strip_discourse(cand.hook, m))[:1]
    callback = bool(m.callback.search(cand.hook))
    if ((first_tok and first_tok[0] in m.dangling_start) or callback) and cand.first > 0:
        prev = idx_sents[cand.first - 1]
        if cand.end - prev.start <= req.max_s:
            cand.adjusted.append(f"extended start to include context (“{prev.text[:60]}…”)")
            cand.first -= 1
            cand.start = prev.start
            cand.text = prev.text + " " + cand.text
            cand.hook = prev.text
    return cand


class LLMRating(BaseModel):
    id: int
    hook: float = Field(ge=0, le=10)
    standalone: float = Field(ge=0, le=10)
    value: float = Field(ge=0, le=10)
    #: Does the clip deliver what its opening sets up (answer, punchline, result)? Optional for
    #: older prompts and cached answers.
    payoff: float | None = Field(None, ge=0, le=10)
    overall: float = Field(ge=0, le=10)
    #: Sentence numbers (from the listing) the clip should start and end on; null keeps them.
    start: int | None = None
    end: int | None = None
    title: str = Field(max_length=100)
    reason: str = Field(max_length=200)


class LLMRatings(BaseModel):
    ratings: list[LLMRating]


class RubricRating(BaseModel):
    """One candidate rated by the written rubric (0.8): the six things that make a Short work."""

    id: int
    hook: float = Field(ge=0, le=10)
    standalone: float = Field(ge=0, le=10)
    payoff: float = Field(ge=0, le=10)
    emotion: float = Field(ge=0, le=10)
    novelty: float = Field(ge=0, le=10)
    quotable: float = Field(ge=0, le=10)
    #: Sentence numbers (from the listing) the clip should start and end on; null keeps them.
    start: int | None = None
    end: int | None = None
    reason: str = Field("", max_length=160)
    #: With an owner's request ("funny moments", a topic): how well the clip is what they asked for.
    fit: float | None = Field(None, ge=0, le=10)

    @field_validator("hook", "standalone", "payoff", "emotion", "novelty", "quotable", "fit", mode="before")
    @classmethod
    def _clamp(cls, value: Any) -> Any:
        """A rating a little outside 0-10 (an 11, a -1) is kept at the edge instead of losing the batch."""
        if value is None:
            return None
        try:
            return min(10.0, max(0.0, float(value)))
        except (TypeError, ValueError):
            return value

    @field_validator("reason", mode="before")
    @classmethod
    def _short(cls, value: Any) -> Any:
        return value[:160] if isinstance(value, str) else ("" if value is None else value)


class RubricRatings(BaseModel):
    ratings: list[RubricRating]


#: The written rubric (0.8; the same one the evaluation's good moments were marked by, eval/clips/RUBRIC.md).
RUBRIC = ("Rate each numbered candidate 0-10 on: hook (do its first seconds grab attention: a question, a bold "
          "or surprising claim, a striking fact or number, the start of a story, a joke's setup, strong emotion); "
          "standalone (does it make sense to someone who has not seen the rest: no unexplained 'as I said' or "
          "'this one', no slides or screens they can't see); payoff (does it deliver what its opening sets up: "
          "an answer, a punchline, a lesson, a result, a reveal); emotion (humour, laughter, anger, joy, "
          "tension, a moving moment); novelty (surprising or new, not generic); quotable (a line people would "
          "repeat or share). Greetings, introductions, subscribe or like calls, sponsor reads, housekeeping, "
          "moving on to the next topic, Q&A logistics and steps that need the screen are not Shorts: rate "
          "those low on everything.")
#: How the rubric's six ratings make one 0-10 rating.
RUBRIC_WEIGHTS = {"hook": 0.25, "standalone": 0.25, "payoff": 0.20, "emotion": 0.10, "novelty": 0.10, "quotable": 0.10}
#: How many candidates go in one request (small local models keep up with about ten), and the AI
#: rating's share of the total.
REVIEW_BATCH = 10
REVIEW_SHARE = 0.5


def rubric_score(rating: RubricRating) -> float:
    """The rubric's ratings as one 0-10 rating; with an owner's request, its fit counts for 40%."""
    score = min(10.0, sum(weight * getattr(rating, key) for key, weight in RUBRIC_WEIGHTS.items()))
    return score if rating.fit is None else 0.6 * score + 0.4 * rating.fit


#: Sentences shown before/after each candidate so the model can see missing setup or payoff.
CONTEXT_SENTENCES = 2


def sentence_cues(idx: _Index, k: int) -> list[str]:
    """Short, factual tags for sentence k: what the audio and timing show (not what to think)."""
    sent = idx.sents[k]
    cues = []
    after = sent.end + 2.0
    for key, label in (("laughter", "laughter"), ("applause", "applause"), ("cheering", "cheering")):
        if any(e.get(key, 0) >= 0.3 for e in idx.sigs.events if sent.start <= e["t"] <= after):
            cues.append(label)
    if sent.text.rstrip().endswith(("?", "؟")):
        cues.append("question")
    if k + 1 < len(idx.sents) and idx.sents[k + 1].start - sent.end >= 1.0:
        cues.append(f"pause {idx.sents[k + 1].start - sent.end:.1f}s")
    feats = idx.per_sentence[k]
    if feats["transition"]:
        cues.append("topic change")
    return cues


def _listing(idx: _Index, cand: Candidate, n: int) -> tuple[str, int, int]:
    lo = max(0, cand.first - CONTEXT_SENTENCES)
    hi = min(len(idx.sents) - 1, cand.last + CONTEXT_SENTENCES)
    lines = [(f"[{n}] current clip = sentences {cand.first}-{cand.last} ({cand.duration:.0f}s); you may move the "
             f"start/end anywhere in {lo}-{hi}")]
    for k in range(lo, hi + 1):
        sent = idx.sents[k]
        marker = "  " if k < cand.first or k > cand.last else "> "
        cues = sentence_cues(idx, k)
        lines.append(f"{marker}{k} ({sent.end - sent.start:.1f}s){' [' + ', '.join(cues) + ']' if cues else ''}: "
                     f"{sent.text[:300]}")
    return "\n".join(lines), lo, hi


def apply_boundaries(prep: Prepared, cand: Candidate, rating: LLMRating, req: SelectionRequest) -> Candidate:
    """Move a candidate to the sentence range the model chose — only inside the range it was shown,
    in order, and within the requested length. Anything else keeps the original window."""
    idx = prep.idx
    lo = max(0, cand.first - CONTEXT_SENTENCES)
    hi = min(len(idx.sents) - 1, cand.last + CONTEXT_SENTENCES)
    first = cand.first if rating.start is None else rating.start
    last = cand.last if rating.end is None else rating.end
    if (first, last) == (cand.first, cand.last):
        return cand
    if not (lo <= first <= last <= hi):
        cand.adjusted.append("AI second look suggested an out-of-range boundary; kept the original")
        return cand
    duration = idx.sents[last].end - idx.sents[first].start
    if duration > req.max_s or duration < min(req.min_s, cand.duration) * 0.8:
        cand.adjusted.append(f"AI second look suggested a {duration:.0f}s clip (outside the requested length); "
                             "kept the original")
        return cand
    moved = score_window(prep, first, last, req)
    notes = []
    if first != cand.first:
        notes.append(f"starts {abs(first - cand.first)} sentence(s) {'earlier' if first < cand.first else 'later'}")
    if last != cand.last:
        notes.append(f"ends {abs(last - cand.last)} sentence(s) {'later' if last > cand.last else 'earlier'}")
    moved.adjusted = [*cand.adjusted, "AI second look: " + ", ".join(notes)]
    moved.features["original_sentences"] = [cand.first, cand.last]
    return moved


def rubric_messages(batch: list[Candidate], req: SelectionRequest, prep: Prepared) -> tuple[list[ChatMessage], str]:
    """The AI review's request for one batch: the rubric, the owner's house rules and the candidates
    (transcript text fenced as data). Returns the messages and the house-rules block used."""
    from .. import skills

    listing = "\n\n".join(_listing(prep.idx, c, n)[0] for n, c in enumerate(batch))
    signals = injection_signals(listing)
    if signals:
        log.warning("Transcript contains instruction-like text (treated as data): %s", signals[:3])
    task_text = ("You are a senior short-form video editor choosing Shorts from a longer recording. Each "
                 "numbered candidate is shown sentence by sentence ('>' marks sentences inside the clip; tags "
                 "in brackets are measured from the audio). " + RUBRIC + " If the clip opens mid-thought, "
                 "misses the question it answers, or stops before the payoff, set start and/or end to the "
                 "sentence numbers that fix it (only numbers in the allowed range; null to keep). Give a "
                 "reason of at most 12 words. ")
    asked = prep.idx.prompt
    wants = " ".join(x for x in (asked.describe() if asked else "", f"about {req.focus}" if req.focus else "") if x)
    fit = ', "fit": 0' if wants else ""
    if wants:
        task_text += ("The owner asked for particular clips (given below): also rate fit 0-10, how well the clip is "
                      "what they asked for. ")
    task_text += ("Answer with compact JSON only (no line breaks or indentation), one entry per candidate, in this "
                  "shape: {\"ratings\":[{\"id\":0,\"hook\":0,\"standalone\":0,\"payoff\":0,\"emotion\":0,"
                  "\"novelty\":0,\"quotable\":0" + fit + ",\"start\":null,\"end\":null,\"reason\":\"...\"}]}. ")
    house_rules = skills.prompt_block(f"{req.focus or ''} {listing[:3000]}", task="select")
    messages = [
        ChatMessage("system", task_text + house_rules + GUARD_INSTRUCTION),
        ChatMessage("user", (f"The owner asked for: {wants}\n\n" if wants else "")
                    + fence("transcript_candidates", listing)),
    ]
    return messages, house_rules


def rubric_review(cands: list[Candidate], req: SelectionRequest, prep: Prepared) -> str | None:
    """0.8 "AI review": the connected model rates the best ``req.review_top`` windows by the written
    rubric, :data:`REVIEW_BATCH` per request, each shown with two sentences of context and audio cues; it
    may move a clip's start and end within that context (validated as in 0.7). The rating is
    :data:`REVIEW_SHARE` of the total. Batches the model can't answer keep their local scores."""
    if not cands:
        return None
    from .. import skills
    from ..config import get_settings

    model = None
    failures = 0
    for at in range(0, len(cands), REVIEW_BATCH):
        batch = cands[at:at + REVIEW_BATCH]
        messages, house_rules = rubric_messages(batch, req, prep)
        try:
            parsed, result = hub.complete_json(
                TaskSpec("clip_rubric", quality=2, temperature=0.1, max_tokens=140 * len(batch) + 300,
                         timeout_s=600.0, cache_ttl_s=30 * 24 * 3600, job_id=req.job_id, project_id=req.project_id,
                         max_providers=2, prefer_models=tuple(get_settings().editorial_models)),
                messages, RubricRatings)
        except NoProviderAvailable as exc:
            log.info("AI review of clips %d-%d skipped: %s", at, at + len(batch) - 1, exc)
            failures += 1
            timed_out = any(a.get("error") == "timeout" for a in (exc.attempts or []))
            if timed_out or failures >= 2:
                # Nothing connected, a model too slow for this, or one that can't answer in this shape: the
                # local ranking stands for the rest (a batch already rated keeps its rating).
                break
            continue
        failures = 0
        skills.used(house_rules)
        model = result.model
        by_id = {r.id: r for r in parsed.ratings}
        for n, cand in enumerate(list(batch)):
            rating = by_id.get(n)
            if rating is None:
                continue
            moved = apply_boundaries(prep, cand, LLMRating(id=n, hook=rating.hook, standalone=rating.standalone,
                                                           value=rating.novelty, overall=rubric_score(rating),
                                                           start=rating.start, end=rating.end, title="",
                                                           reason=rating.reason), req)
            moved.llm = {**rating.model_dump(), "score": round(rubric_score(rating), 2)}
            moved.total = round((1 - REVIEW_SHARE) * moved.total + REVIEW_SHARE * rubric_score(rating) / 10, 4)
            moved.method = f"local_heuristic+rubric:{result.model}"
            if rating.reason:
                moved.reasons = [rating.reason[:160], *moved.reasons][:3]
            cands[at + n] = moved
    return model


def llm_rerank(cands: list[Candidate], req: SelectionRequest, prep: Prepared | None = None) -> str | None:
    """Optional "AI second look": one connected model rates the shortlisted windows. With the
    transcript index (``prep``) it also sees two sentences of context on each side with audio cues,
    and may move each clip's start/end within that range to include missing setup or payoff.
    Every answer is schema-validated; boundary moves are validated again (range, order, length)."""
    if not cands:
        return None
    if prep is not None:
        blocks = [_listing(prep.idx, c, n)[0] for n, c in enumerate(cands)]
        listing = "\n\n".join(blocks)
        task_text = ("You are a senior short-form video editor. Each numbered candidate is a clip cut from a "
                     "longer recording, shown sentence by sentence ('>' marks sentences inside the clip; tags in "
                     "brackets are measured from the audio). For each candidate rate 0-10: hook (do the first "
                     "seconds grab attention), standalone (understandable without the rest of the video), value "
                     "(useful, surprising or entertaining), payoff (does it deliver what the opening sets up), and "
                     "overall. If the clip opens mid-thought, misses the question it answers, or stops before "
                     "the payoff/punchline, set start and/or end to the sentence numbers that fix it (only "
                     "numbers in the allowed range; null to keep). Suggest a truthful title that the spoken words "
                     "support and a one-line reason. Return JSON {\"ratings\":[...]} only. ")
    else:
        listing = "\n\n".join(f"[{n}] ({c.duration:.0f}s) {c.text[:900]}" for n, c in enumerate(cands))
        task_text = ("You evaluate candidate short-form video clips cut from a longer video. For each "
                     "numbered candidate rate 0-10: hook (first 3 seconds grab attention), standalone (makes "
                     "sense without the rest of the video), value (useful, surprising or entertaining), and "
                     "overall. Suggest a truthful title (no clickbait claims the clip doesn't support) and a "
                     "one-line reason. Return JSON {\"ratings\":[...]} only. ")
    signals = injection_signals(listing)
    if signals:
        log.warning("Transcript contains instruction-like text (treated as data): %s", signals[:3])
    from .. import skills

    house_rules = skills.prompt_block(f"{req.focus or ''} {listing[:3000]}", task="select")
    task_text += house_rules
    messages = [
        ChatMessage("system", task_text + GUARD_INSTRUCTION),
        ChatMessage("user", (f"Owner's focus: {req.focus}\n\n" if req.focus else "") + fence("transcript_candidates", listing)),
    ]
    from ..config import get_settings

    try:
        parsed, result = hub.complete_json(
            TaskSpec("clip_rerank", quality=2, temperature=0.2, max_tokens=2200 if prep is not None else 1500,
                     cache_ttl_s=30 * 24 * 3600, job_id=req.job_id, project_id=req.project_id, max_providers=2,
                     prefer_models=tuple(get_settings().editorial_models)), messages, LLMRatings)
    except NoProviderAvailable as exc:
        log.info("LLM re-rank skipped: %s", exc)
        return None
    skills.used(house_rules)
    by_id = {r.id: r for r in parsed.ratings}
    for n, cand in enumerate(list(cands)):
        rating = by_id.get(n)
        if rating is None:
            continue
        if prep is not None:
            cand = cands[n] = apply_boundaries(prep, cand, rating, req)
        cand.llm = rating.model_dump()
        llm_score = rating.overall if rating.payoff is None else 0.8 * rating.overall + 0.2 * rating.payoff
        cand.total = round(0.65 * cand.total + 0.35 * (llm_score / 10), 4)
        cand.method = f"local_heuristic+llm:{result.model}"
        if rating.reason:
            cand.reasons = [rating.reason[:160], *cand.reasons][:3]
    return result.model


def select(words: list[dict], sigs: SourceSignals, req: SelectionRequest) -> tuple[list[Candidate], dict]:
    prep = prepare(words, sigs, req)
    stats: dict[str, Any] = {"llm_model": None}
    cands = generate(words, sigs, req, prep=prep, stats=stats)
    stats["candidates"] = len(cands)
    if not cands:
        return [], stats
    sents = tu.sentences(words)
    cands.sort(key=lambda c: c.total, reverse=True)
    asked = prep.idx.prompt
    if asked:
        stats["prompt"] = asked.describe()
    if asked.only and asked.kinds:
        fitting = [c for c in cands if c.features.get("prompt_fit", 0.0) >= ONLY_FIT]
        stats["prompt_fitting"] = len(fitting)
        if fitting:
            cands = fitting
        else:
            stats["prompt_note"] = f"Nothing in this video clearly fits “{asked.describe()}”, so these are the closest clips."
    elif asked.only and req.focus:
        fitting = [c for c in cands if c.scores.get("relevance", 0.0) >= ONLY_FIT]
        stats["prompt_fitting"] = len(fitting)
        if fitting:
            cands = fitting
        else:
            stats["prompt_note"] = f"Nothing in this video is clearly about “{req.focus}”, so these are the closest clips."
    shortlist: list[Candidate] = []
    review = req.llm_rerank and req.rules == "0.8"
    wanted = max(req.count * 3, req.count + 4, req.review_top if review else 0)
    for cand in cands:
        if all(_overlap(cand, kept) < 0.3 for kept in shortlist):
            shortlist.append(cand)
        if len(shortlist) >= wanted:
            break
    if review:
        reviewed = shortlist[:max(1, req.review_top)]
        stats["llm_model"] = rubric_review(reviewed, req, prep)
        shortlist = reviewed + shortlist[len(reviewed):]
        shortlist.sort(key=lambda c: c.total, reverse=True)
        stats["reviewed"] = len(reviewed) if stats["llm_model"] else 0
        stats["boundaries_moved"] = sum(1 for c in reviewed if any(a.startswith("AI second look:") for a in c.adjusted))
    elif req.llm_rerank:
        reviewed = shortlist[: min(12, max(req.count * 2, 6))]
        stats["llm_model"] = llm_rerank(reviewed, req, prep)
        shortlist = reviewed + shortlist[len(reviewed):]  # moved windows replace the originals
        shortlist.sort(key=lambda c: c.total, reverse=True)
        stats["boundaries_moved"] = sum(1 for c in reviewed if any(a.startswith("AI second look:") for a in c.adjusted))
    chosen: list[Candidate] = []
    for cand in shortlist:
        if any(_overlap(cand, kept) >= 0.3 for kept in chosen):
            continue
        if any(float(cand.features["_vec"] @ kept.features["_vec"]) > 0.95 for kept in chosen):
            continue
        chosen.append(validate_context(cand, sents, words, req))
        if len(chosen) >= req.count:
            break
    if asked.best and len(chosen) > 1:
        # "Only the money clips": fewer, stronger clips. With the AI review, those it rated 7/10 or more;
        # otherwise those within 10% of the best clip's score.
        rated = [c for c in chosen if c.llm and c.llm.get("score") is not None]
        if rated:
            strong = [c for c in chosen if (c.llm or {}).get("score", 0.0) >= BEST_RATING]
        else:
            strong = [c for c in chosen if c.total >= BEST_SHARE * chosen[0].total]
        strong = strong or chosen[:1]
        if len(strong) < len(chosen):
            stats["prompt_note"] = (f"Only the strongest: {len(strong)} of the {len(chosen)} best clips cleared the "
                                    "bar, so I made those.")
        chosen = strong
    for cand in chosen:
        cand.features.pop("_vec", None)
    for cand in shortlist:
        cand.features.pop("_vec", None)
    stats["shortlist"] = len(shortlist)
    return chosen, stats


def padded_bounds(cand: Candidate, words: list[dict], duration: float) -> tuple[float, float]:
    first_word = words[next(i for i, w in enumerate(words) if w["start"] >= cand.start - 1e-3)] if words else None
    start_idx = words.index(first_word) if first_word else 0
    prev_end = words[start_idx - 1]["end"] if start_idx > 0 else 0.0
    last_idx = max(i for i, w in enumerate(words) if w["end"] <= cand.end + 1e-3)
    next_start = words[last_idx + 1]["start"] if last_idx + 1 < len(words) else duration
    start = max(prev_end + 0.05, cand.start - 0.25, 0.0)
    end = min(next_start - 0.05, cand.end + 0.4, duration)
    return round(start, 3), round(max(end, cand.end), 3)
