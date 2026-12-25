"""B-roll that supports what is being said — never footage for its own sake.

1. **Understand the dialogue**: the clip's output sentences, each with its key phrases.
2. **Concepts needing visual support**: development/context lines of at least ~1.8 s, after the
   hook (first 3 s) and never the payoff, punchline, reaction or ending — those keep the speaker's
   face.
3. **Search**: the owner's media library (kind *broll*, rights confirmed) by meaning and words —
   hybrid sentence embeddings of the line vs. the clip's title and tags, plus 0.15 per shared
   content word (max 2). Calibrated on the local embedder: unrelated pairs score about 0.53, so a
   placement needs 0.65 (a line naming the thing in the clip scores 0.7-1.0). Stock-footage search is a pluggable source (see ``StockSource``) with no provider
   configured yet.
4. **Prompts**: lines that would benefit from a visual nobody supplied get a short prompt the owner
   can use in a stock search or an external video generator (nothing is generated here).
5. **Placement**: inside the sentence, 1.5–3.5 s, at least 3 s apart, at most ``max_share`` of the
   clip, each library clip used once. The dialogue audio and captions continue underneath (L-cut),
   so sync is untouched.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from ..media import textutils as tu
from .contracts import BrollPlacement, BrollSuggestion

PROTECTED_ROLES = ("hook", "payoff", "punchline", "reaction", "resolution")


@dataclass
class LibraryClip:
    id: str
    title: str
    tags: list[str] = field(default_factory=list)
    path: str = ""
    duration: float = 0.0
    word: str = ""             # 0.8.3: found for exactly this word: only used on a line that says it
    credit: dict = field(default_factory=dict)  # where a found picture comes from and its licence

    @property
    def text(self) -> str:
        return " ".join([self.title, *self.tags]).strip()


class StockSource(Protocol):
    """A stock-footage provider (not configured in this version): ``search(query)`` returns
    candidate clips with licence information; downloads go through the SSRF-safe downloader."""

    def search(self, query: str, *, limit: int = 5) -> list[LibraryClip]: ...


def _stems(text: str) -> set[str]:
    return {t[:6] for t in tu.content_words(text)}


def _word_at(words: list[dict], s: tu.Sentence, clip: LibraryClip) -> float | None:
    """When the line says what the clip shows (output seconds)."""
    if clip.word:
        want = clip.word.lower()
        return next((float(w["start"]) for w in words if s.start - 0.01 <= w["start"] < s.end
                     and w["text"].strip().strip(".,!?;:\"'()।؟۔").lower().removesuffix("'s").removesuffix("’s") == want), None)
    stems = _stems(clip.title) or _stems(clip.text)
    return next((float(w["start"]) for w in words if s.start - 0.01 <= w["start"] < s.end and _stems(w["text"]) & stems), None)


def eligible(sentences: list[tu.Sentence], duration: float, role_at) -> list[tu.Sentence]:
    out = []
    for s in sentences:
        role = role_at((s.start + s.end) / 2) if role_at else None
        if s.start < 3.0 or s.end > duration - 1.0 or s.end - s.start < 1.8 or role in PROTECTED_ROLES:
            continue
        if role_at is None and s.start > duration * 0.8:  # standard clips: keep the ending on the speaker
            continue
        out.append(s)
    return out


def plan(words: list[dict], duration: float, library: list[LibraryClip], *, role_at=None, embedder=None,
         max_share: float = 0.3, min_match: float = 0.65, suggest: bool = True, max_suggestions: int = 3
         ) -> tuple[list[BrollPlacement], list[BrollSuggestion], list[str]]:
    sentences = tu.sentences(words) if words else []
    lines = eligible(sentences, duration, role_at)
    notes: list[str] = []
    if not lines:
        return [], [], ["no line suits B-roll (hook, payoff and ending keep the speaker on screen)"]
    scores: list[tuple[float, tu.Sentence, LibraryClip]] = []
    if library and embedder is not None:
        line_vecs = np.asarray(embedder.embed([s.text for s in lines]), dtype=np.float32)
        item_vecs = np.asarray(embedder.embed([c.text for c in library]), dtype=np.float32)
        sims = line_vecs @ item_vecs.T
        for i, s in enumerate(lines):
            words_in_line = _stems(s.text)
            for j, clip in enumerate(library):
                if clip.word:  # a picture of a thing: the line names it, or it has no place there
                    if _word_at(words, s, clip) is not None:
                        scores.append((0.99, s, clip))
                    continue
                overlap = len(words_in_line & _stems(clip.text))
                scores.append((float(min(1.0, sims[i, j] + 0.15 * min(overlap, 2))), s, clip))
    scores.sort(key=lambda x: x[0], reverse=True)
    placements: list[BrollPlacement] = []
    used_lines: set[int] = set()
    used_clips: set[str] = set()
    budget = max_share * duration
    for score, s, clip in scores:
        if score < min_match or id(s) in used_lines or clip.id in used_clips:
            continue
        # 0.8.3: on the word, not at the start of the sentence: seen a moment before it is heard
        said = _word_at(words, s, clip)
        start = round(max(s.start + 0.05, said - 0.15), 3) if said is not None and s.end - said >= 1.4 else round(
            max(s.start + 0.05, s.end - 2.2), 3) if said is not None else round(s.start + 0.25, 3)
        length = min(s.end - 0.1, start + 3.5) - start
        if clip.duration:
            length = min(length, clip.duration - 0.1)
        if length < 1.5 or sum(p.duration for p in placements) + length > budget:
            continue
        end = round(start + length, 3)
        if any(not (end + 3.0 <= p.start or start >= p.end + 3.0) for p in placements):
            continue
        concept = (tu.keywords(s.text, top_k=1) or [""])[0]
        placements.append(BrollPlacement(start=start, end=end, library_item_id=clip.id, title=clip.title,
                                         path=clip.path, concept=clip.word or concept, credit=clip.credit, match=round(score, 3),
                                         reason=f"supports “{s.text[:60]}” ({score:.2f} match with “{clip.title}”)"))
        used_lines.add(id(s))
        used_clips.add(clip.id)
    if library and not placements:
        notes.append(f"no library clip matched a line well enough (best {scores[0][0]:.2f}, needs {min_match:.2f})"
                     if scores else "no library B-roll")
    suggestions: list[BrollSuggestion] = []
    if suggest:
        for s in lines:
            if id(s) in used_lines or len(suggestions) >= max_suggestions:
                continue
            concept = (tu.keywords(s.text, top_k=1) or [""])[0]
            if not concept or len(concept) < 4:
                continue
            suggestions.append(BrollSuggestion(
                start=round(s.start, 3), end=round(s.end, 3), concept=concept,
                prompt=f"Vertical 9:16 B-roll, 3 seconds, no text: {concept} — illustrating “{s.text[:90]}”"))
    placements.sort(key=lambda p: p.start)
    return placements, suggestions, notes
