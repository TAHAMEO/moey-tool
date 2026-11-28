"""The multimodal sentence table: what each sentence of the recording measurably is.

Built on the highlight index (``media.highlights._Index``: sentences, per-sentence speech
features, sentence embeddings) and the per-source analysis (YAMNet audio events, loudness,
silences, scene cuts, faces). One row per sentence, plain numbers and flags — the same table the
rule-based editor scores and the language model reads (as short tags), so both reason over the
same evidence.
"""

from __future__ import annotations

import itertools
import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..media import highlights
from ..media import textutils as tu
from ..shorts import hook as shook

#: Announcing a topic instead of saying something ("Today I want to talk about a few things").
ANNOUNCE_RE = re.compile(r"^(today |now |so |first,? )?(i|we)('d| would)? (want|wanna|am going|'m going|are going|"
                         r"'re going|have) to (talk|tell you|show you|go over|discuss|cover)( you)? about\b", re.IGNORECASE)


@dataclass
class SentenceRow:
    k: int
    start: float
    end: float
    text: str
    words: int
    hook: float                  # 0-1: how well this line works as the first thing heard
    info: float                  # 0-1: information density (numbers, how-to markers, content words)
    emotion: float               # 0-1: emotional language + loudness + audience reaction
    question: bool
    conclusion: bool             # "that's why…", "the key is…", "bottom line…"
    dangling: bool               # opens by pointing back ("it", "that", "because…")
    runway: bool                 # greeting / intro / throat-clearing
    filler_start: bool
    transition: bool             # "moving on…", "let's talk about…"
    cta: bool                    # "subscribe", "link in bio"
    pause_after: float           # silence before the next sentence (s)
    laughter_during: float       # peak YAMNet laughter score inside the sentence
    laughter_after: float        # peak laughter within 3 s after it ends
    applause_after: float
    energy_z: float              # loudness vs the recording's own speech level
    faces: float                 # share of sampled frames with a face
    scene_cut: bool              # a scene cut inside the sentence
    tags: list[str] = field(default_factory=list)

    @property
    def duration(self) -> float:
        return self.end - self.start


@dataclass
class SentenceTable:
    rows: list[SentenceRow]
    vectors: np.ndarray          # unit sentence embeddings (local-hybrid-v1)
    prep: highlights.Prepared

    def __len__(self) -> int:
        return len(self.rows)

    def texts(self) -> list[str]:
        return [r.text for r in self.rows]

    def span_text(self, first: int, last: int) -> str:
        return " ".join(r.text for r in self.rows[first:last + 1])

    def similarity(self, a: int, b: int) -> float:
        return float(self.vectors[a] @ self.vectors[b]) if len(self.vectors) else 0.0

    def coherence(self, ids: list[int]) -> float:
        """Mean similarity of consecutive sentences in play order (0-1)."""
        if len(ids) < 2 or not len(self.vectors):
            return 1.0
        sims = [self.similarity(a, b) for a, b in itertools.pairwise(ids)]
        return float(np.clip((np.mean(sims) + 0.1) / 0.8, 0.0, 1.0))


def _peak(events: list[dict], key: str, start: float, end: float) -> float:
    return max([float(e.get(key, 0.0)) for e in events if start <= e["t"] <= end] or [0.0])


def build(words: list[dict], sigs: highlights.SourceSignals, req: highlights.SelectionRequest | None = None,
          prep: highlights.Prepared | None = None) -> SentenceTable:
    req = req or highlights.SelectionRequest(count=1, min_s=5, max_s=60)
    prep = prep or highlights.prepare(words, sigs, req)
    idx = prep.idx
    rows: list[SentenceRow] = []
    scene_starts = [s["start"] for s in sigs.scenes if isinstance(s, dict) and s.get("start", 0) > 0]
    for k, sent in enumerate(idx.sents):
        f = idx.per_sentence[k]
        core = tu.strip_discourse(sent.text)
        hook = shook.text_hook_strength(core) if core else 0.0
        hook = float(np.clip(0.45 * f["hook_open"] + 0.15 * f["question"] + 0.15 * min(1.0, f["hook_words"] / 2)
                             + 0.10 * (f["numbers"] > 0) + 0.15 * hook - 0.4 * f["filler_start"] - 0.3 * f["dangling"]
                             + 0.1 * (f["n"] <= 14), 0.0, 1.0))
        info = float(np.clip(0.4 * min(1.0, f["info"] / 2) + 0.3 * min(1.0, f["numbers"] / 2)
                             + 0.3 * min(1.0, f["content"] / max(1, f["n"]) / 0.5), 0.0, 1.0))
        levels = idx.levels_between(sent.start, sent.end)
        energy_z = (float(levels.mean()) - idx.level_mean) / idx.level_std
        gap = (idx.sents[k + 1].start - sent.end) if k + 1 < len(idx.sents) else 99.0
        laugh_in = _peak(sigs.events, "laughter", sent.start, sent.end)
        laugh_after = _peak(sigs.events, "laughter", sent.end - 0.3, sent.end + 3.0)
        applause = max(_peak(sigs.events, "applause", sent.end - 0.3, sent.end + 3.0),
                       _peak(sigs.events, "cheering", sent.end - 0.3, sent.end + 3.0))
        emotion = float(np.clip(0.5 * f["emotion"] + 0.25 * np.clip(0.5 + energy_z / 2, 0, 1)
                                + 0.25 * max(laugh_after, applause), 0.0, 1.0))
        vis = [v for v in sigs.visual if sent.start <= v["t"] <= sent.end] if sigs.visual else []
        faces = sum(1 for v in vis if v.get("faces")) / len(vis) if vis else 0.0
        row = SentenceRow(
            k=k, start=sent.start, end=sent.end, text=sent.text, words=f["n"], hook=round(hook, 3),
            info=round(info, 3), emotion=round(emotion, 3), question=bool(f["question"]) or sent.text.rstrip().endswith("؟"),
            conclusion=bool(f["conclusion"]), dangling=bool(f["dangling"]),
            runway=shook.is_runway(sent.text) or bool(ANNOUNCE_RE.search(tu.strip_discourse(sent.text))),
            filler_start=bool(f["filler_start"]), transition=bool(f["transition"]), cta=bool(f["cta"]),
            pause_after=round(min(gap, 99.0), 2), laughter_during=round(laugh_in, 3), laughter_after=round(laugh_after, 3),
            applause_after=round(applause, 3), energy_z=round(energy_z, 2), faces=round(faces, 2),
            scene_cut=any(sent.start < t < sent.end for t in scene_starts),
        )
        row.tags = tags(row)
        rows.append(row)
    return SentenceTable(rows=rows, vectors=np.asarray(idx.sent_vecs, dtype=np.float32), prep=prep)


def tags(row: SentenceRow) -> list[str]:
    """Factual cues for a prompt: what was measured, not what to conclude."""
    out = []
    if row.laughter_after >= 0.3:
        out.append(f"laughter after ({row.laughter_after:.1f})")
    elif row.laughter_during >= 0.3:
        out.append("laughter during")
    if row.applause_after >= 0.3:
        out.append("applause/cheering after")
    if row.question:
        out.append("question")
    if row.conclusion:
        out.append("conclusion marker")
    if row.transition:
        out.append("topic change")
    if row.runway:
        out.append("intro/greeting")
    if row.cta:
        out.append("call to action")
    if row.pause_after >= 1.0 and row.pause_after < 99:
        out.append(f"pause {row.pause_after:.1f}s")
    if row.energy_z >= 1.0:
        out.append("louder than usual")
    if row.scene_cut:
        out.append("scene cut")
    return out


def as_prompt_lines(table: SentenceTable, first: int, last: int, *, max_chars: int = 260) -> list[str]:
    lines = []
    for row in table.rows[first:last + 1]:
        cue = f" [{', '.join(row.tags)}]" if row.tags else ""
        lines.append(f"{row.k} ({row.start:.0f}s, {row.duration:.1f}s){cue}: {row.text[:max_chars]}")
    return lines


def summary(table: SentenceTable) -> dict[str, Any]:
    rows = table.rows
    return {"sentences": len(rows), "questions": sum(r.question for r in rows),
            "laughter_moments": sum(1 for r in rows if r.laughter_after >= 0.3),
            "conclusions": sum(r.conclusion for r in rows)}
