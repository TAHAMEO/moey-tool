"""Keyword icons (0.7.20): small motion graphics that explain what is being said.

When the speaker says a word for a concept (money, time, an idea, growth, a warning, a win …), its
icon pops up just above the caption line, bounces in and fades out again, like editors add
emoji-style graphics to Shorts. The icons are Google's Noto Emoji 3D images (googlefonts/noto-emoji,
open licence, bundled in assets/icons as 256 px PNG).

At most one icon every 4 s and five per clip, never during the text hook or a re-hook line, each
shown for 1.4 s.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

ICON_DIR = Path(__file__).resolve().parents[1] / "assets" / "icons"
#: concept -> (Noto codepoint, words that call it). Whole words, case ignored.
CONCEPTS: dict[str, tuple[str, str]] = {
    "money": ("1f4b0", r"money|cash|dollars?|rich|income|profit|salary|revenue|paid|earn(?:ed|ing)?|\$\d+"),
    "spend": ("1f4b8", r"spend|spent|expensive|cost(?:s|ly)?|price|bills?|broke"),
    "time": ("23f0", r"(?:save|saves|waste|wasted|wasting|of|on|no) time|hours?|minutes?|deadline|too late|clock|seconds"),
    "idea": ("1f4a1", r"idea|ideas|realized?|insight|genius|figured out|lightbulb"),
    "fire": ("1f525", r"fire|viral|insane|lit|crazy hot"),
    "rocket": ("1f680", r"launch(?:ed)?|startup|rocket|skyrocket(?:ed)?|scale|blew up"),
    "up": ("1f4c8", r"grow(?:th|ing)?|increase[ds]?|doubled?|tripled?|more and more|gains?"),
    "down": ("1f4c9", r"decrease[ds]?|dropped|declined?|crash(?:ed)?|lost|losing"),
    "warning": ("26a0", r"warning|careful|danger(?:ous)?|mistakes?|avoid|never do"),
    "love": ("2764", r"love(?![,.]? (?:to|for you)\b)|loved(?! to\b)|heart|family|kids?|mother|mom|father|dad"),
    "brain": ("1f9e0", r"brain|mind|smart|intelligen(?:t|ce)|psychology|mindset"),
    "learn": ("1f4da", r"books?|read(?:ing)?|study|school|college|learn(?:ed|ing)?|education"),
    "yes": ("2705", r"correct|exactly|works|done|right way|the answer"),
    "no": ("274c", r"wrong|don't do|stop doing|fake|myth"),
    "question": ("2753", r"why|question|wondering"),
    "best": ("2b50", r"best|favorite|amazing|perfect|five stars?"),
    "win": ("1f3c6", r"win|won|winner|champion|success(?:ful)?|achieve(?:d)?"),
    "phone": ("1f4f1", r"phone|app|instagram|tiktok|youtube|social media|online"),
    "world": ("1f30d", r"world|country|countries|travel(?:ed|ing)?|global|abroad"),
    "food": ("1f354", r"food|eat(?:ing)?|hungry|pizza|burger|dinners?|lunch|breakfast|cook(?:ing)?"),
    "home": ("1f3e0", r"home|house|apartment|hometown"),
    "funny": ("1f602", r"funny|laugh(?:ing|ed)?|joke|hilarious|haha"),
    "shock": ("1f631", r"shock(?:ed|ing)?|unbelievable|scary|terrified|oh my god|oh my goodness"),
    "strong": ("1f4aa", r"strong|strength|workout|gym|discipline|hard work"),
    "goal": ("1f3af", r"goals?|target|focus(?:ed)?|aim|mission"),
    "video": ("1f3a5", r"video|film(?:ed|ing)?|camera|content"),
    "music": ("1f3b5", r"music|songs?|sing(?:ing)?"),
    "deal": ("1f91d", r"deal|partners?|clients?|customers?|team|together"),
    "car": ("1f697", r"car|drive|driving|road trip"),
    "date": ("1f4c5", r"birthday|anniversary|calendar|every day|every year|weekend"),
    "gift": ("1f381", r"gift|free|bonus|surprise"),
    "look": ("1f440", r"look at|watch this|notice|see this|check this"),
}
_PATTERNS = [(concept, code, re.compile(rf"\b(?:{words})\b", re.IGNORECASE)) for concept, (code, words) in CONCEPTS.items()]
#: Timing and size.
SHOW_S = 1.4
SPACING_S = 4.0
MAX_PER_CLIP = 5
SIZE_RATIO = 0.105  # of the frame height


@dataclass
class Icon:
    at: float      # output seconds: when the word is said
    concept: str
    path: str      # the PNG


def path_for(code: str) -> Path:
    return ICON_DIR / f"emoji_u{code}.png"


def plan_icons(words: list, total_s: float, *, busy: list[tuple[float, float]] | None = None) -> list[Icon]:
    """The icons of one clip: the first word of each concept (a concept once per clip), at least
    ``SPACING_S`` apart, not inside ``busy`` windows (the text hook, re-hook lines)."""
    chosen: list[Icon] = []
    used: set[str] = set()
    for i, word in enumerate(words):
        if len(chosen) >= MAX_PER_CLIP:
            break
        at = float(word.start)
        if at < 0.3 or at > total_s - SHOW_S:
            continue
        if any(a - 0.2 <= at <= b + 0.2 for a, b in busy or []):
            continue
        if any(abs(at - c.at) < SPACING_S for c in chosen):
            continue
        # the word with its neighbours, so two-word phrases ("hard work") are found too
        text = " ".join(w.text for w in words[max(0, i - 1):i + 2])
        here = word.text.strip(".,!?;:\"'").lower()
        for concept, code, pattern in _PATTERNS:
            match = pattern.search(text)
            if concept in used or not match or here not in match.group(0).lower():
                continue
            png = path_for(code)
            if png.exists():
                chosen.append(Icon(at=round(at, 3), concept=concept, path=str(png)))
                used.add(concept)
            break
    return chosen


def overlay_parts(icons: list[Icon], indices: list[int], current: str, *, out_w: int, out_h: int,
                  tops: list[float], places: list[tuple[float, float] | None] | None = None) -> tuple[list[str], str]:
    """FFmpeg filtergraph parts drawing each icon above the caption line (``tops``: the caption
    line's top for each icon, pixels): it pops in (grows past its size and settles) with a fade,
    holds, and fades out. ``places``: its middle, in shares of the picture, where a face is in the way."""
    size = round(out_h * SIZE_RATIO / 2) * 2
    parts: list[str] = []
    for n, (icon, index, top) in enumerate(zip(icons, indices, tops, strict=True)):
        t0, t1 = icon.at, icon.at + SHOW_S
        bottom = max(round(out_h * 0.14) + size, round(top - out_h * 0.012))
        x, place = "(W-w)/2", (places or [None] * len(icons))[n]
        if place is not None:
            x, bottom = f"max(12\\,{round(place[0] * out_w)}-w/2)", round(place[1] * out_h + size / 2)
        # pops in: 55 % -> 112 % -> 100 % of its size in a quarter second, sitting on the caption line
        grow = (f"{size}*(0.55+0.57*min(1\\,max(0\\,(t-{t0:.3f})/0.16))"
                f"-0.12*min(1\\,max(0\\,(t-{t0 + 0.16:.3f})/0.1)))")
        parts.append(f"[{index}:v]format=rgba,fade=t=in:st=0:d=0.12:alpha=1,"
                     f"fade=t=out:st={SHOW_S - 0.22:.2f}:d=0.22:alpha=1,setpts=PTS-STARTPTS+{t0:.3f}/TB,"
                     f"scale=w='{grow}':h=-1:eval=frame[ic{n}]")
        parts.append(f"{current}[ic{n}]overlay=x={x}:y={bottom}-h:eof_action=pass:"
                     f"enable='between(t,{t0:.3f},{t1:.3f})'[io{n}]")
        current = f"[io{n}]"
    return parts, current
