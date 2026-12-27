"""Highlight discovery: candidate windows, scoring, validation and selection (Part 11).

Every candidate starts at a sentence start and ends at a sentence end. Ten
interpretable 0–1 scores are combined with the *active strategy's* weights,
so the learning engine can shift what "good" means using evidence. An LLM may
re-rank only the top few candidates when one is connected and within budget;
the local score always exists, so the pipeline never depends on paid APIs.

Scores are potential estimates, never predictions of virality.
"""

from __future__ import annotations

import copy
import logging
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

from ..providers.base import ChatMessage, NoProviderAvailable
from ..providers.embeddings import get_embedder
from ..providers.hub import TaskSpec, hub
from ..security.untrusted import GUARD_INSTRUCTION, fence, injection_signals
from . import sense
from . import textutils as tu
from .appeal import Appeal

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
    #: 0.9.0: what viewers watched again: (from, to, 0-1), only the clear peaks (services/longvideo.replayed)
    replayed: list[tuple[float, float, float]] = field(default_factory=list)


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
    #: 0.7.40 (length "Auto"): no preferred length inside min_s .. max_s: the clip is as long as its
    #: engaging part, and the scores of what is said decide where it ends.
    length_free: bool = False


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


class _Index:
    """Precomputed per-sentence features so thousands of windows score fast."""

    def __init__(self, words: list[dict], sigs: SourceSignals):
        self.words = words
        self.sents = tu.sentences(words)
        self.sigs = sigs
        docs = [s.text for s in self.sents]
        self.idf = tu.idf_table(docs)
        all_idf = [self.idf.get(t, 1.0) for d in docs for t in tu.content_words(d)]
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
        self.per_sentence = [self._sentence_features(s) for s in self.sents]
        self.lines = sense.lines([s.text for s in self.sents])
        self.appeal = Appeal([s.text for s in self.sents], self.lines, self.sent_vecs)

    def _sentence_features(self, s: tu.Sentence) -> dict[str, Any]:
        span = self.words[s.first:s.last + 1]
        toks = tu.tokens(s.text)
        content = tu.content_words(s.text)
        core = tu.strip_discourse(s.text)
        first_tokens = tu.tokens(core)[:2]
        return {
            "n": len(span),
            "dur": max(0.01, s.end - s.start),
            "conf": float(np.mean([w.get("conf", 1.0) for w in span])) if span else 0.0,
            "fillers": sum(1 for t in toks if t in tu.FILLERS),
            "content": len(content),
            "idf": float(np.mean([self.idf.get(t, 1.0) for t in content])) if content else 0.0,
            "emotion": max([tu.EMOTION.get(t, 0.0) for t in toks] or [0.0]),
            "info": len(tu.INFO_MARKERS.findall(s.text)),
            "numbers": len(tu.NUMBER_RE.findall(s.text)),
            "question": s.text.rstrip().endswith("?"),
            "hook_open": bool(tu.HOOK_OPENERS.search(core)),
            "hook_words": sum(1 for t in toks if t in tu.HOOK_WORDS),
            "conclusion": bool(tu.CONCLUSION_MARKERS.search(s.text)),
            "dangling": (bool(first_tokens) and first_tokens[0] in tu.DANGLING_START) or bool(tu.CALLBACK_RE.search(s.text)),
            "filler_start": bool(toks) and toks[0] in tu.START_FILLERS,
            "cta": bool(tu.CTA_RE.search(s.text)),
            "transition": bool(tu.TRANSITION_RE.search(s.text)),
            # 0.9.0: a start that says nothing by itself: "Quest?", "I'm Mika Burton.", "Yeah, I would agree", "And finally, number three"
            "weak_start": 1.0 if tu.is_stub(s.text) or tu.SELF_INTRO.match(s.text.strip()) or tu.REPLY_START.match(s.text.strip()) else
            0.6 if tu.LIST_LEAD.match(s.text.strip()) else 0.0,
        }

    def levels_between(self, start: float, end: float) -> np.ndarray:
        w = self.sigs.level_window_s
        a, b = int(start / w), max(int(start / w) + 1, math.ceil(end / w))
        return np.asarray(self.sigs.levels_db[a:b] or [self.level_mean])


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

    pause_after = idx.words[idx.sents[j].last + 1]["start"] - idx.sents[j].end if idx.sents[j].last + 1 < len(idx.words) else 0.0
    said = sense.judge(idx.lines, i, j, pause_after=pause_after)
    # 0.10.0: "how" and "why" open well only in front of something of their own ("How are you doing?" said "strong hook")
    early = {k for line in idx.lines[i:min(j, i + 1) + 1] for k in line.kinds}
    opens = first["hook_open"] * (1.0 if idx.lines[i].own >= 2 else 0.3)
    scores["hook"] = _clip01(0.30 * opens + 0.10 * first["question"] + 0.10 * min(1.0, first["hook_words"] / 2) + 0.25 * min(1.0, len(early) / 2)
                             + 0.10 * (first["numbers"] > 0) + 0.15 * (first["n"] <= 16)
                             - 0.45 * first["filler_start"] - 0.5 * first["weak_start"] - 0.55 * (1 - said.start) - 0.5 * idx.lines[i].house)
    filler_ratio = sum(f["fillers"] for f in feats) / max(1, n_words)
    wps_fit = math.exp(-((wps - 2.7) ** 2) / (2 * 0.8 ** 2))
    conf = float(np.average([f["conf"] for f in feats], weights=[f["n"] for f in feats]))
    scores["clarity"] = _clip01(0.5 * conf + 0.3 * wps_fit + 0.2 * (1 - min(1.0, filler_ratio * 5)))

    lex = max(f["emotion"] for f in feats)
    levels = idx.levels_between(start, end)
    energy_z = (float(levels.mean()) - idx.level_mean) / idx.level_std
    reactions = [e for e in idx.sigs.events if start <= e["t"] <= end]
    reaction = max([max(e.get("laughter", 0), e.get("applause", 0), e.get("cheering", 0)) for e in reactions] or [0.0])
    scores["emotion"] = _clip01(0.2 * lex + 0.3 * said.interest + 0.25 * _clip01(0.5 + energy_z / 2) + 0.25 * reaction)

    idf_vals = [f["idf"] for f in feats if f["content"]]
    idf_mean = float(np.mean(idf_vals)) if idf_vals else idx.idf_lo
    scores["novelty"] = _clip01(0.4 * (idf_mean - idx.idf_lo) / max(1e-6, idx.idf_hi - idx.idf_lo) + 0.6 * said.interest)

    info = sum(f["info"] for f in feats)
    numbers = sum(f["numbers"] for f in feats)
    density = sum(f["content"] for f in feats) / max(1, n_words)
    cta = sum(f["cta"] for f in feats)
    scores["information"] = _clip01(0.4 * min(1.0, info / 3) + 0.3 * min(1.0, density / 0.5) + 0.3 * min(1.0, numbers / 2)
                                    - 0.35 * min(1, cta))

    long_gaps = sum(1 for a, b in idx.sigs.silences if a > start + 0.5 and b < end - 0.5 and b - a > 2.5)
    # A clip should end before the speaker moves on to a new topic.
    topic_shift = any(f["transition"] for f in feats[1:])
    scores["completeness"] = _clip01(0.45 * said.start * (not first["filler_start"]) + 0.45 * said.end + 0.10 * said.answered
                                     - 0.15 * long_gaps - 0.35 * topic_shift - 0.15 * feats[-1]["cta"])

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
    scores["platform"] = (1.0 if req.length_free and req.min_s <= duration <= req.max_s
                          else _clip01(math.exp(-((duration - target) ** 2) / (2 * spread ** 2))))

    weights = {k: req.weights.get(k, DEFAULT_WEIGHTS[k]) for k in SCORE_KEYS}
    total = sum(weights[k] * scores[k] for k in SCORE_KEYS) / max(1e-9, sum(weights.values()))
    top = sorted(SCORE_KEYS, key=lambda k: weights[k] * scores[k], reverse=True)
    reasons = list(dict.fromkeys([*said.reasons(), *(REASONS[k] for k in top if scores[k] >= 0.6 and k != "completeness")]))[:3]
    total -= 0.45 * (1 - said.sense) ** 1.3  # 0.10.0: whatever else it has, a clip nobody can follow isn't one
    total += 0.10 * (said.interest - 0.4) + 0.03 * said.answered
    # 0.10.0: what readers would give it (media/appeal.py); 3 of 10 is an ordinary stretch of talk
    mark = idx.appeal.of(i, j, said, duration, scores)
    total += (0.04 if not idx.appeal.english else 0.12 if focus_vec is not None else 0.30) * (mark - 3.0)
    total -= 0.06 * first["weak_start"]  # another start in the same minute is nearly always there
    again = max((v * min(1.0, max(0.0, min(b, end) - max(a, start)) / max(0.5, b - a)) for a, b, v in idx.sigs.replayed), default=0.0)
    if again >= 0.3:  # viewers have already shown that they like it
        total += 0.8 * again  # what people really did beats what is guessed from the words
        reasons = [("Viewers replayed this the most" if again > 0.85 else "Viewers replayed this part"), *reasons][:4]
    return Candidate(
        first=i, last=j, start=start, end=end, text=text, hook=sents[0].text, scores={k: round(v, 3) for k, v in scores.items()},
        total=round(total, 4), reasons=reasons,
        features={"duration": round(duration, 2), "words": n_words, "wps": round(wps, 2), "sentences": len(sents),
                  "first_word": tu.tokens(sents[0].text)[:1], "question_hook": first["question"],
                  "number_in_hook": first["numbers"] > 0, "face_ratio": round(features_faces, 2),
                  "energy_z": round(energy_z, 2), "reactions": round(reaction, 2), "replayed": round(again, 2), "sense": said.sense, "interest": said.interest, "appeal": round(mark, 1), "filler_ratio": round(filler_ratio, 3),
                  "_vec": window_vec},
    )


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
    idx = _Index(words, sigs)
    embedder = get_embedder()
    focus_vec = np.asarray(embedder.embed_one(req.focus), dtype=np.float32) if req.focus else None
    interest_vecs = np.asarray(embedder.embed(req.interests[:20]), dtype=np.float32) if req.interests else None
    avoid_vecs = np.asarray(embedder.embed(req.avoid[:10]), dtype=np.float32) if req.avoid else None
    return Prepared(idx, focus_vec, interest_vecs, avoid_vecs)


def score_window(prep: Prepared, i: int, j: int, req: SelectionRequest) -> Candidate:
    """Score sentences i..j (inclusive) with the ten local criteria."""
    return _window(prep.idx, i, j, req, prep.focus_vec, prep.interest_vecs, prep.avoid_vecs)


def generate(words: list[dict], sigs: SourceSignals, req: SelectionRequest, *, max_windows: int = 8000,
             prep: Prepared | None = None) -> list[Candidate]:
    prep = prep or prepare(words, sigs, req)
    idx, focus_vec, interest_vecs, avoid_vecs = prep.idx, prep.focus_vec, prep.interest_vecs, prep.avoid_vecs
    if not idx.sents:
        return []
    out: list[Candidate] = []
    # 0.7.15: spread the windows over the WHOLE source. They used to be made from the start until
    # ``max_windows`` was reached: a 3-hour video was only looked at up to 1 h 48 min (60 %).
    # Count first (durations only), then take every k-th start sentence so the budget covers it all.
    total = 0
    for i in range(len(idx.sents)):
        for j in range(i, len(idx.sents)):
            duration = idx.sents[j].end - idx.sents[i].start
            if duration > req.max_s:
                break
            total += duration >= req.min_s
    step = max(1, -(-total // max_windows))
    for i in range(0, len(idx.sents), step):
        start = idx.sents[i].start
        for j in range(i, len(idx.sents)):
            duration = idx.sents[j].end - start
            if duration > req.max_s:
                break
            if duration >= req.min_s:
                out.append(_window(idx, i, j, req, focus_vec, interest_vecs, avoid_vecs))
    if not out:
        # Source shorter than the minimum: offer the whole thing as one clip. 0.9.0: never longer than was asked for (a
        # sentence with a hole in it made a clip of 110 seconds where 45 was the most).
        last = max((j for j in range(len(idx.sents)) if idx.sents[j].end - idx.sents[0].start <= req.max_s), default=0)
        whole = _window(idx, 0, last, req, focus_vec, interest_vecs, avoid_vecs)
        whole.end = min(whole.end, whole.start + req.max_s)
        out.append(whole)
    return out


def validate_context(cand: Candidate, idx_sents: list[tu.Sentence], words: list[dict], req: SelectionRequest) -> Candidate:
    """Fix clips that open mid-thought by pulling in the preceding sentence when it fits (up to two
    sentences back, 0.7.15: the sentence pulled in can itself open with "However")."""
    for _ in range(2):
        first_tok = tu.tokens(tu.strip_discourse(cand.hook))[:1]
        callback = bool(tu.CALLBACK_RE.search(cand.hook))
        if not (((first_tok and first_tok[0] in tu.DANGLING_START) or callback) and cand.first > 0):
            break
        prev = idx_sents[cand.first - 1]
        if cand.end - prev.start > req.max_s:
            break
        cand.adjusted.append(f"extended start to include context (“{prev.text[:60]}…”)")
        cand.first -= 1
        cand.start = prev.start
        cand.text = prev.text + " " + cand.text
        cand.hook = prev.text
    return cand


def without_lead(cand: Candidate, idx_sents: list[tu.Sentence], words: list[dict], req: SelectionRequest) -> Candidate:
    """0.9.0: "And finally, number three, and potentially most importantly, how trashy is it?" begins at "how trashy is it?"."""
    first = idx_sents[cand.first]
    lead = tu.LIST_LEAD.match(first.text.strip())
    skip = len(first.text.strip()[:lead.end()].split()) if lead else 0
    if not skip or first.last - first.first + 1 - skip < 3 or cand.start != first.start:
        return cand
    start = words[first.first + skip]["start"]
    if cand.end - start < min(req.min_s, cand.end - cand.start) * 0.85:
        return cand
    cand.adjusted.append(f"starts after “{first.text.strip()[:lead.end()].strip()[:60]}”")
    cand.start, cand.text = start, cand.text.strip()[lead.end():].strip()
    cand.hook = cand.hook.strip()[lead.end():].strip() if cand.hook.strip().startswith(first.text.strip()) else cand.hook
    return cand


#: Two chosen clips may share at most this share of the shorter one (0.7.15; it was 30 %, and two
#: of five test clips repeated the same 10.7 s). Only when too few clips are left is 30 % allowed.
DISTINCT_OVERLAP = 0.05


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


#: Sentences shown before/after each candidate so the model can see missing setup or payoff.
CONTEXT_SENTENCES = 4
#: 0.10.0: letters of transcript in one question to a model; what was longer was cut off, and the last candidates were never read
LISTING_CHARS = 17000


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


def llm_rerank(cands: list[Candidate], req: SelectionRequest, prep: Prepared | None = None) -> str | None:
    """Optional "AI second look": one connected model rates the shortlisted windows. With the
    transcript index (``prep``) it also sees two sentences of context on each side with audio cues,
    and may move each clip's start/end within that range to include missing setup or payoff.
    Every answer is schema-validated; boundary moves are validated again (range, order, length)."""
    if not cands:
        return None
    if prep is not None:
        blocks = [_listing(prep.idx, c, n)[0] for n, c in enumerate(cands)]
        task_text = ("You are a senior short-form video editor choosing clips for strangers who have never seen the recording. Each "
                     "numbered candidate is a clip cut from it, shown sentence by sentence ('>' marks sentences inside the clip; tags in "
                     "brackets are measured from the audio). First repair its edges: if the clip opens mid-thought (And/So/that/he without "
                     "saying who or what), misses the question it answers, starts with small talk, runs on after its point, or stops before "
                     "the payoff/punchline, set start and/or end to the sentence numbers that fix it (only numbers in the allowed range; "
                     "null to keep). Then rate the repaired clip 0-10: hook (do the first seconds grab attention), standalone "
                     "(understandable without the rest of the video), value (a story, a surprising or strong claim, a useful tip, humour, "
                     "real stakes), payoff (does it deliver what the opening sets up), and overall (0-3 do not publish: adverts, "
                     "housekeeping, vague talk, no point; 4-5 weak; 6-7 good; 8-10 people would send it to a friend). Be strict and use "
                     "the whole scale: most candidates are not good. Suggest a truthful title that the spoken words support and a "
                     "one-line reason. Return JSON {\"ratings\":[...]} only. ")
    else:
        blocks = [f"[{n}] ({c.duration:.0f}s) {c.text[:900]}" for n, c in enumerate(cands)]
        task_text = ("You evaluate candidate short-form video clips cut from a longer video. For each "
                     "numbered candidate rate 0-10: hook (first 3 seconds grab attention), standalone (makes "
                     "sense without the rest of the video), value (useful, surprising or entertaining), and "
                     "overall. Suggest a truthful title (no clickbait claims the clip doesn't support) and a "
                     "one-line reason. Return JSON {\"ratings\":[...]} only. ")
    listing = "\n\n".join(blocks)
    parts, size = [[]], 0
    for block in blocks:
        if parts[-1] and size + len(block) > LISTING_CHARS:
            parts.append([])
            size = 0
        parts[-1].append(block)
        size += len(block) + 2
    signals = injection_signals(listing)
    if signals:
        log.warning("Transcript contains instruction-like text (treated as data): %s", signals[:3])
    from .. import skills

    house_rules = skills.prompt_block(f"{req.focus or ''} {listing[:3000]}", task="select")
    task_text += house_rules
    from ..config import get_settings

    by_id: dict[int, LLMRating] = {}
    result = None
    for part in parts:
        messages = [
            ChatMessage("system", task_text + GUARD_INSTRUCTION),
            ChatMessage("user", (f"Owner's focus: {req.focus}\n\n" if req.focus else "") + fence("transcript_candidates", "\n\n".join(part))),
        ]
        try:
            parsed, result = hub.complete_json(
                TaskSpec("clip_rerank", quality=2, temperature=0.2, max_tokens=500 + 180 * len(part),
                         cache_ttl_s=30 * 24 * 3600, job_id=req.job_id, project_id=req.project_id, max_providers=2,
                         prefer_models=tuple(get_settings().editorial_models)), messages, LLMRatings)
        except NoProviderAvailable as exc:
            log.info("LLM re-rank skipped: %s", exc)
            break  # what was rated so far counts; the others keep their own score
        by_id |= {r.id: r for r in parsed.ratings}
    if result is None or not by_id:
        return None
    skills.used(house_rules)
    for n, cand in enumerate(list(cands)):
        rating = by_id.get(n)
        if rating is None:
            continue
        if prep is not None:
            cand = cands[n] = apply_boundaries(prep, cand, rating, req)
        cand.llm = rating.model_dump()
        llm_score = rating.overall if rating.payoff is None else 0.8 * rating.overall + 0.2 * rating.payoff
        cand.total = round(0.4 * cand.total + 0.6 * (llm_score / 10), 4)
        cand.method = f"local_heuristic+llm:{result.model}"
        if rating.reason:
            cand.reasons = [rating.reason[:160], *cand.reasons][:3]
    return result.model


def select(words: list[dict], sigs: SourceSignals, req: SelectionRequest) -> tuple[list[Candidate], dict]:
    prep = prepare(words, sigs, req)
    cands = generate(words, sigs, req, prep=prep)
    stats: dict[str, Any] = {"candidates": len(cands), "llm_model": None}
    if not cands:
        return [], stats
    sents = tu.sentences(words)
    cands.sort(key=lambda c: c.total, reverse=True)
    shortlist: list[Candidate] = []
    for cand in cands:
        if all(_overlap(cand, kept) < 0.3 for kept in shortlist):
            shortlist.append(cand)
        if len(shortlist) >= max(req.count * 3, req.count + 4):
            break
    if len(prep.idx.sents) > 1 and shortlist[0].duration <= req.max_s:
        shortlist = sorted((polished(c, prep, req) for c in shortlist), key=lambda c: c.total, reverse=True)
    if req.llm_rerank:
        reviewed = shortlist[: min(18, max(req.count * 3, 8))]
        stats["llm_model"] = llm_rerank(reviewed, req, prep)
        shortlist = reviewed + shortlist[len(reviewed):]  # moved windows replace the originals
        for cand in shortlist if stats["llm_model"] else []:
            if cand.llm is None:  # not read by the model: counted as an ordinary one, or it would pass all that were
                cand.total = round(0.4 * cand.total + 0.6 * 0.4, 4)
        shortlist.sort(key=lambda c: c.total, reverse=True)
        stats["boundaries_moved"] = sum(1 for c in reviewed if any(a.startswith("AI second look:") for a in c.adjusted))
    good = [c for c in shortlist if not weak(c, prep)]
    stats["left_out"] = max(0, min(req.count, len(shortlist)) - max(1, len(good)))
    shortlist = good or shortlist[:1]  # one clip at least: the owner asked for something
    same_topic = _near_duplicate_test(shortlist)
    chosen: list[Candidate] = []
    # Context is fixed BEFORE the overlap check, so a start pulled back cannot run into another clip.
    for limit in (DISTINCT_OVERLAP, 0.3):
        for cand in shortlist:
            if len(chosen) >= req.count:
                break
            fixed = copy.copy(cand)
            fixed.adjusted = list(cand.adjusted)
            fixed = validate_context(fixed, sents, words, req)
            if any(_overlap(fixed, kept) >= limit for kept in chosen):
                continue
            if any(same_topic(cand, kept) for kept in chosen):
                continue
            chosen.append(fixed)
        if len(chosen) >= req.count:
            break
    chosen = [without_lead(c, sents, words, req) for c in chosen]
    for cand in chosen:
        cand.features.pop("_vec", None)
        cand.total = round(1 / (1 + math.exp(-3.2 * (cand.total - 0.45))), 4)  # shown as a score out of 100; the order stays
    for cand in shortlist:
        cand.features.pop("_vec", None)
    stats["shortlist"] = len(shortlist)
    return chosen, stats


#: 0.10.0: marked lower than this by media/appeal.py: two of three passages of a talk; readers gave them 2.2 of 10 on average.
#: Such a clip is left out: fewer clips are better than a weak one.
WEAK = 3.3
#: … and a clip nobody can follow from its first to its last sentence
SENSELESS = 0.42


def weak(cand: Candidate, prep: Prepared) -> bool:
    """Nothing a stranger would stay for. Never what viewers replayed, what a model rated well, or what laughter answers; where the
    owner asked for a topic, only what can't be followed."""
    f = cand.features
    if f.get("replayed", 0) >= 0.3 or f.get("reactions", 0) >= 0.5 or (cand.llm or {}).get("overall", 0) >= 6:
        return False
    if (cand.llm or {}).get("overall", 10) < 4.5:
        return True
    return f.get("sense", 1.0) < SENSELESS or (prep.focus_vec is None and prep.idx.appeal.english and f.get("appeal", 10.0) < WEAK)


def polished(cand: Candidate, prep: Prepared, req: SelectionRequest, reach: int = 3) -> Candidate:
    """The best start and end within ``reach`` sentences: of a long talk only every second or third start had been looked at."""
    best = cand
    for i in range(max(0, cand.first - reach), cand.first + reach + 1):
        for j in range(max(i, cand.last - reach), min(len(prep.idx.sents) - 1, cand.last + reach) + 1):
            seconds = prep.idx.sents[j].end - prep.idx.sents[i].start
            if req.min_s <= seconds <= req.max_s and (i, j) != (cand.first, cand.last):
                other = score_window(prep, i, j, req)
                best = other if other.total > best.total else best
    return best


def _near_duplicate_test(shortlist: list[Candidate]):
    """Two clips "say the same thing" when their meaning vectors are almost identical. 0.7.15: when
    the embedder cannot tell this source's passages apart at all (Urdu: median similarity 0.99, so
    every second clip was thrown away and an 8-minute Urdu video gave ONE clip), the shared words
    decide instead."""
    vecs = [c.features.get("_vec") for c in shortlist[:30]]
    vecs = [v for v in vecs if v is not None]
    blind = False
    if len(vecs) >= 4:
        mat = np.asarray(vecs, dtype=np.float32)
        sims = mat @ mat.T
        blind = float(np.median(sims[np.triu_indices(len(vecs), 1)])) > 0.9

    def words_of(c: Candidate) -> set[str]:
        return {t for t in tu.tokens(c.text) if len(t) > 2}

    def same(a: Candidate, b: Candidate) -> bool:
        if not blind:
            return float(a.features["_vec"] @ b.features["_vec"]) > 0.95
        wa, wb = words_of(a), words_of(b)
        return len(wa & wb) / max(1, len(wa | wb)) > 0.5

    return same


def hardly_spoken(words: list[dict], sigs: SourceSignals) -> bool:
    """0.9.0: a word here and there in a video of pictures (a game, a trailer, music): what is said can't choose the clip."""
    spoken = sum(min(1.0, max(0.0, w["end"] - w["start"])) for w in words)
    return sigs.has_video and sigs.duration > 20 and spoken < 0.06 * sigs.duration and len(words) < 0.25 * sigs.duration


def from_pictures(sigs: SourceSignals, req: SelectionRequest, look_for=None) -> tuple[list[Candidate], dict]:
    """0.8.3: clips of a video where nobody speaks: the stretches where most happens (movement, new shots, people,
    louder sound), from the start of a shot to the end of one. Before, such a video failed: "no speech".

    0.8.4: ``look_for([(start, end), ...])`` answers how well each stretch shows the scene the owner asked for (visual/watch.py):
    those come first. ``stats["wanted"]``: "found", "missing" (nothing shows it) or "blind" (no model that can see)."""
    looks = [v for v in sigs.visual if isinstance(v, dict) and "t" in v]
    if not looks or sigs.duration < 2:
        return [], {"candidates": 0, "llm_model": None}
    t = np.asarray([float(v["t"]) for v in looks])

    def level(values) -> np.ndarray:
        a = np.asarray(values, np.float64)
        lo, hi = np.percentile(a, 10), np.percentile(a, 95)
        return np.clip((a - lo) / max(1e-6, hi - lo), 0, 1) if hi - lo > 1e-6 else np.full(len(a), 0.5)

    moving = level([min(60.0, float(v.get("motion") or 0.0)) for v in looks])
    crisp = level([math.log1p(float(v.get("sharpness") or 0.0)) for v in looks])
    people = np.asarray([1.0 if v.get("faces") else 0.0 for v in looks])
    seen = np.asarray([1.0 if 30 <= float(v.get("brightness") or 0.0) <= 225 else 0.0 for v in looks])
    if sigs.levels_db:
        at = np.clip((t / sigs.level_window_s).astype(int), 0, len(sigs.levels_db) - 1)
        loud = level(np.asarray(sigs.levels_db)[at])
    else:
        loud = np.full(len(looks), 0.5)
    worth = (0.38 * moving + 0.17 * crisp + 0.15 * people + 0.30 * loud) * (0.4 + 0.6 * seen)
    cuts = sorted({0.0, *(round(float(s["start"]), 2) for s in sigs.scenes if s.get("start") is not None), round(sigs.duration, 2)})
    starts = sorted({c for c in cuts if c < sigs.duration - 2} | {round(x, 2) for x in np.arange(0, max(0.1, sigs.duration - 2), 3.0)})
    longest = min(req.max_s, sigs.duration)
    aim = min(longest, max(req.min_s, req.target_s or min(30.0, req.max_s)))
    found: list[Candidate] = []
    for a in starts:
        ends = [c for c in cuts if min(req.min_s, longest) - 0.01 <= c - a <= longest + 0.01 and abs(c - a - aim) <= 0.35 * aim]
        b = min(ends, key=lambda c: abs(c - a - aim)) if ends else min(sigs.duration, a + aim)
        if b - a < min(req.min_s, longest) - 0.01:
            continue
        inside = (t >= a) & (t < b)
        if not inside.any():
            continue
        first = (t >= a) & (t < a + 3)
        shots = sum(1 for c in cuts if a + 0.5 < c < b - 0.5)
        clean = 0.06 * (a in cuts) + 0.04 * (b in cuts) + 0.05 * min(1.0, shots / 3)
        total = _clip01(0.65 * float(worth[inside].mean()) + 0.2 * float(worth[first].mean() if first.any() else 0) + clean)
        scores = dict.fromkeys(SCORE_KEYS, 0.5)
        scores.update(visual=round(float(moving[inside].mean() * 0.6 + crisp[inside].mean() * 0.4), 3), audio=round(float(loud[inside].mean()), 3),
                      hook=round(float(worth[first].mean() if first.any() else 0.5), 3))
        found.append(Candidate(first=0, last=0, start=round(a, 3), end=round(b, 3), text="", hook="", scores=scores, total=round(total, 4),
                               reasons=["The liveliest stretch of a video without speech", *(["It starts on a new shot"] if a in cuts else [])],
                               features={"duration": round(b - a, 2), "words": 0, "wps": 0.0, "sentences": 0, "shots": shots + 1,
                                         "face_ratio": round(float(people[inside].mean()), 2)}, method="pictures"))
    found.sort(key=lambda c: c.total, reverse=True)
    wanted = None
    if req.focus and look_for is not None and found:
        spread: list[Candidate] = []
        for cand in found:  # stretches from all over the video, not twelve times its liveliest minute
            if len(spread) < 16 and all(_overlap(cand, kept) < 0.35 for kept in spread):
                spread.append(cand)
        fits = look_for([(c.start, c.end) for c in spread])
        if fits is None:
            wanted = "blind"
        else:
            hits = [(fits[k][0], c, fits[k][1]) for k, c in enumerate(spread) if fits.get(k, (0, ""))[0] >= 5]
            wanted = "found" if hits else "missing"
            for score, cand, what in hits:
                cand.total = round(_clip01(0.25 * cand.total + 0.075 * score), 4)
                cand.reasons = [f"It shows what you asked for: {what or req.focus}"]
                if what:
                    cand.llm = {"title": what[:1].upper() + what[1:80]}
            if hits:
                found = sorted((c for _, c, _ in hits), key=lambda c: c.total, reverse=True)
    chosen: list[Candidate] = []
    for cand in found:
        if len(chosen) < req.count and all(_overlap(cand, kept) < 0.1 for kept in chosen):
            chosen.append(cand)
    return chosen, {"candidates": len(found), "llm_model": None, "shortlist": len(chosen), "wanted": wanted}


def padded_bounds(cand: Candidate, words: list[dict], duration: float) -> tuple[float, float]:
    # 0.9.0: a stretch chosen by its pictures may lie before the first word, after the last or between two of them
    start_idx = next((i for i, w in enumerate(words) if w["start"] >= cand.start - 1e-3), len(words))
    last_idx = max((i for i, w in enumerate(words) if w["end"] <= cand.end + 1e-3), default=-1)
    if start_idx > last_idx:
        return round(max(0.0, cand.start), 3), round(min(cand.end, duration), 3)
    prev_end = words[start_idx - 1]["end"] if start_idx > 0 else 0.0
    next_start = words[last_idx + 1]["start"] if last_idx + 1 < len(words) else duration
    start = max(prev_end + 0.05, cand.start - 0.25, 0.0)
    end = min(next_start - 0.05, cand.end + 0.4, duration)
    return round(start, 3), round(max(end, cand.end), 3)
