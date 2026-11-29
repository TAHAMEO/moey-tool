"""Trending topics: what many trending videos (or growing Pinterest searches) are about, weighted
by how fast they are growing, matched to the owner's niche and to what worked on their own posts.

A topic's score is explainable: "in 4 trending videos (top: 'X', 52,000 views/hour)", "your niche",
"your posts about it got 1.8x your usual views".
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ..media import textutils as tu
from .trends import Signal, weight


@dataclass
class Topic:
    name: str
    score: float
    signals: int = 0
    niche: bool = False
    learned: float = 1.0
    examples: list[dict] = field(default_factory=list)

    @property
    def why(self) -> str:
        parts = []
        if self.signals:
            top = self.examples[0] if self.examples else None
            parts.append(f"in {self.signals} trending item(s)" + (
                f" (top: “{top['title'][:60]}”, {top['velocity']:,.0f}/h)" if top and top.get("velocity") else ""))
        if self.niche:
            parts.append("your niche")
        if abs(self.learned - 1.0) > 0.05:
            parts.append(f"your posts about it got {self.learned:.1f}x your usual views")
        return "; ".join(parts) or "trending"

    def to_dict(self) -> dict:
        return {"name": self.name, "score": round(self.score, 3), "signals": self.signals, "niche": self.niche,
                "learned": round(self.learned, 2), "why": self.why, "examples": self.examples[:3]}


def _norm(text: str) -> str:
    return " ".join(tu.tokens(text))


def mentions(topic: str, text: str) -> bool:
    """Does the text talk about the topic (all of the topic's words, as words)?"""
    words = set(tu.tokens(text))
    needed = [w for w in tu.tokens(topic) if w not in tu.STOPWORDS]
    return bool(needed) and all(w in words for w in needed)


def rank(signals: list[Signal], niche: list[str], learned: dict[str, float] | None = None, *,
         limit: int = 10) -> list[Topic]:
    """Topics ranked by trend strength x niche fit x what worked before."""
    learned = learned or {}
    found: dict[str, Topic] = {}

    def add(name: str, signal: Signal | None) -> None:
        key = _norm(name)
        if not key or len(key) < 3 or key in tu.STOPWORDS:
            return
        topic = found.setdefault(key, Topic(name=key, score=0.0))
        if signal is not None:
            topic.signals += 1
            topic.score += weight(signal)
            topic.examples.append({"title": signal.title, "url": signal.url, "velocity": signal.velocity,
                                   "platform": signal.platform})

    for signal in signals:
        for keyword in signal.keywords:
            add(keyword, signal)
    for item in niche:
        key = _norm(item)
        if not key:
            continue
        topic = found.setdefault(key, Topic(name=key, score=0.0))
        topic.niche = True
        # A niche topic is as hot as the trending items that mention it.
        for signal in signals:
            if mentions(item, f"{signal.title} {' '.join(signal.keywords)}") and \
                    not any(e["title"] == signal.title for e in topic.examples):
                topic.signals += 1
                topic.score += weight(signal)
                topic.examples.append({"title": signal.title, "url": signal.url, "velocity": signal.velocity,
                                       "platform": signal.platform})
    out = []
    for topic in found.values():
        if niche and not topic.niche and not any(mentions(n, topic.name) or mentions(topic.name, n) for n in niche):
            continue  # with a niche set, only topics inside it
        if not topic.niche and topic.signals < 2:
            continue  # one video's tag is not a trend
        topic.learned = float(learned.get(topic.name, 1.0))
        topic.score = (topic.score + (2.0 if topic.niche else 0.0)) * topic.learned
        topic.examples.sort(key=lambda e: -(e.get("velocity") or 0))
        out.append(topic)
    out.sort(key=lambda t: -t.score)
    return out[:limit]
