"""2D animations that follow the dialogue (0.7.20).

Small vector motion graphics, drawn by libass in the same pass as the captions (no extra encode):

* ``counter`` — a number that is said ("10,000", "$500", "73%") counts up; a percentage also fills a bar;
* ``check`` / ``cross`` — a tick draws itself in on "right", "yes", "works"; a cross on "wrong", "never", "mistake";
* ``arrow_up`` / ``arrow_down`` — rises on "grow", "double", "more"; drops on "lose", "less", "fall";
* ``step`` — a numbered badge pops on "first", "second", "step three", "number one";
* ``burst`` — lines burst out on "boom", "insane", "huge", "crazy".

Like editors use them: a few per clip on the lines that matter, never two at once, off the hook
text and the icons, just above the captions (never over a face, which the captions already avoid).
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from pathlib import Path

KINDS = ("counter", "check", "cross", "arrow_up", "arrow_down", "step", "burst")
SHOW_S = 1.5
LEVELS = {"auto": (3, 5.0), "more": (6, 3.0)}  # most per clip, least seconds apart

CHECK_RE = re.compile(r"^(yes|yeah|right|correct|exactly|true|works|worked|done|perfect|approved|win|won|success)$")
CROSS_RE = re.compile(r"^(no|nope|wrong|never|don'?t|mistake|mistakes|false|fail|failed|stop|avoid|bad|myth)$")
UP_RE = re.compile(r"^(grow|grew|growth|double|doubled|triple|rise|rising|increase|increased|higher|boost|gain|gained|skyrocket(ed)?)$")
DOWN_RE = re.compile(r"^(lose|lost|drop|dropped|fall|fell|decrease|decreased|lower|crash(ed)?|shrink|plummet(ed)?)$")
BURST_RE = re.compile(r"^(boom|insane|huge|crazy|massive|shocking|amazing|incredible|wow|explode(d)?|unbelievable)$")
STEP_WORDS = {"first": 1, "firstly": 1, "second": 2, "secondly": 2, "third": 3, "thirdly": 3, "fourth": 4, "fifth": 5}
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
UNITS = {"percent", "dollars", "bucks", "rupees", "million", "billion", "thousand", "hundred", "people", "times",
         "followers", "views", "subscribers", "customers", "users", "pounds", "kilos", "miles", "hours", "days"}
NUM_RE = re.compile(r"^(?P<pre>[$€£₹]?)(?P<num>\d[\d,]*(?:\.\d+)?)(?P<suf>%|k|m|x|K|M)?$")

SHAPES = {
    "check": "m 6 54 l 22 38 l 40 56 l 80 16 l 96 32 l 40 88",
    "cross": "m 18 4 l 50 36 l 82 4 l 96 18 l 64 50 l 96 82 l 82 96 l 50 64 l 18 96 l 4 82 l 36 50 l 4 18",
    "arrow_up": "m 50 0 l 96 46 l 68 46 l 68 100 l 32 100 l 32 46 l 4 46",
    "arrow_down": "m 50 100 l 96 54 l 68 54 l 68 0 l 32 0 l 32 54 l 4 54",
    "circle": "m 50 0 b 78 0 100 22 100 50 b 100 78 78 100 50 100 b 22 100 0 78 0 50 b 0 22 22 0 50 0",
}
COLOURS = {"check": "#22C55E", "cross": "#EF4444", "arrow_up": "#22C55E", "arrow_down": "#EF4444"}


@dataclass
class Animation:
    at: float
    kind: str
    word: str
    value: str = ""


def _clean(text: str) -> str:
    return text.strip().strip(".,!?;:\"'()").lower()


def _kind(words: list, i: int, kinds: set[str]) -> tuple[str, str] | None:
    raw = words[i].text.strip().strip(".,!?;:\"'()")
    word = raw.lower()
    if "counter" in kinds:
        m = NUM_RE.match(raw)
        if m:
            value = float(m.group("num").replace(",", ""))
            after = _clean(words[i + 1].text) if i + 1 < len(words) else ""
            year = "," not in m.group("num") and "." not in m.group("num") and 1900 <= value <= 2099
            if m.group("pre") or m.group("suf") or (after in UNITS and value >= 2) or (value >= 100 and not year):
                big = after if after in ("million", "billion", "thousand", "percent") else ""
                return "counter", (raw.rstrip(",.") + ("%" if big == "percent" else f" {big.upper()}" if big else ""))
    prev = _clean(words[i - 1].text) if i else ""
    if "step" in kinds:
        starts_line = i == 0 or bool(re.search(r"[.!?,:]$", words[i - 1].text.strip()))
        if word in STEP_WORDS and (starts_line or words[i].text.strip().endswith(",")):
            return "step", str(STEP_WORDS[word])
        if prev in ("step", "number", "tip", "rule", "reason") and (word in NUMBER_WORDS or word.isdigit()):
            n = NUMBER_WORDS.get(word) or int(word)
            if 0 < n < 10:
                return "step", str(n)
    for kind, rx in (("check", CHECK_RE), ("cross", CROSS_RE), ("arrow_up", UP_RE), ("arrow_down", DOWN_RE),
                     ("burst", BURST_RE)):
        if kind in kinds and rx.match(word):
            nxt = _clean(words[i + 1].text) if i + 1 < len(words) else ""
            if kind == "arrow_up" and word in ("grew", "grow") and nxt == "up":
                return None
            # "no" and "right" are everywhere: only as a line of their own or the end of one
            if kind in ("check", "cross") and word in ("no", "right", "yes", "yeah", "don't", "dont"):
                ends_line = bool(re.search(r"[.!?]$", words[i].text.strip()))
                if not ends_line:
                    return None
            return kind, raw
    return None


def plan(words: list, total_s: float, *, level: str = "auto", kinds: list[str] | None = None,
         busy: list[tuple[float, float]] | None = None, power: dict | None = None) -> list[Animation]:
    """Which words get an animation. ``words`` have ``start``/``text`` on the output timeline."""
    if level not in LEVELS:
        return []
    most, spacing = LEVELS[level]
    allowed = set(kinds or KINDS)
    busy = busy or []
    found: list[tuple[float, Animation]] = []
    for i, w in enumerate(words):
        hit = _kind(words, i, allowed)
        if not hit:
            continue
        at = float(w.start)
        if at < 1.0 or at + SHOW_S > total_s - 0.2:
            continue
        if any(a - 0.3 < at + SHOW_S and at < b + 0.3 for a, b in busy):
            continue
        weight = 1.0 + (power or {}).get(_clean(w.text), 0.0) + (0.6 if hit[0] in ("counter", "step") else 0.0)
        found.append((weight, Animation(round(at, 2), hit[0], w.text.strip(), hit[1])))
    chosen: list[Animation] = []
    for _, anim in sorted(found, key=lambda f: -f[0]):
        if len(chosen) >= most:
            break
        if all(abs(anim.at - c.at) >= spacing and (anim.kind, anim.value.lower()) != (c.kind, c.value.lower())
               for c in chosen):
            chosen.append(anim)
    return sorted(chosen, key=lambda a: a.at)


def _ass_colour(hex_colour: str, alpha: int = 0) -> str:
    h = hex_colour.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}&"


def _burst(size: float) -> str:
    parts = []
    for k in range(8):
        a = k * math.pi / 4
        c, s = math.cos(a), math.sin(a)
        r0, r1, half = 0.55 * size, 1.0 * size, 0.05 * size
        pts = [(r0 * c - half * s, r0 * s + half * c), (r1 * c - half * s, r1 * s + half * c),
               (r1 * c + half * s, r1 * s - half * c), (r0 * c + half * s, r0 * s - half * c)]
        parts.append("m " + " l ".join(f"{x + size:.0f} {y + size:.0f}" for x, y in pts))
    return " ".join(parts)


def _fmt(value: float, decimals: int) -> str:
    return f"{value:,.{decimals}f}"


def events(items: list[Animation], *, width: int, height: int, bottom_y: float, accent: str = "#FFE500",
           font: str = "Anton", centre: tuple[int, int] | None = None) -> list[tuple[float, float, str]]:
    """(start, end, ASS text) events; ``bottom_y`` is the pixel row the graphic sits above. ``centre``: there instead."""
    out: list[tuple[float, float, str]] = []
    size = round(width * 0.17)
    cx = width // 2
    cy = round(bottom_y - size * 0.62)
    if centre is not None:
        cx, cy = centre
    scale = size  # shapes are drawn in a 100-unit box: \fscx = size %
    pop = (f"\\fscx0\\fscy0\\t(0,170,\\fscx{scale * 1.15:.0f}\\fscy{scale * 1.15:.0f})"
           f"\\t(170,270,\\fscx{scale}\\fscy{scale})")
    base = "\\an5\\bord5\\shad3\\3c&HFFFFFF&\\4c&H000000&\\4a&H80&"
    for a in items:
        t0, t1 = a.at, a.at + SHOW_S
        fade = "\\fad(0,220)"
        if a.kind in ("check", "cross"):
            left = cx - size // 2
            reveal = (f"\\clip({left},{cy - size},{left},{cy + size})"
                      f"\\t(60,360,\\clip({left},{cy - size},{left + size + 10},{cy + size}))")
            out.append((t0, t1, (f"{{{base}\\pos({cx},{cy})\\1c{_ass_colour(COLOURS[a.kind])}\\fscx{scale}\\fscy{scale}"
                                f"{reveal}{fade}\\p1}}{SHAPES[a.kind]}{{\\p0}}")))
        elif a.kind in ("arrow_up", "arrow_down"):
            d = -1 if a.kind == "arrow_up" else 1
            out.append((t0, t1, (f"{{{base}\\move({cx},{cy - d * size // 2},{cx},{cy},0,320)"
                                f"\\1c{_ass_colour(COLOURS[a.kind])}{pop}{fade}\\p1}}{SHAPES[a.kind]}{{\\p0}}")))
        elif a.kind == "step":
            out.append((t0, t1, (f"{{{base}\\pos({cx},{cy})\\1c{_ass_colour(accent)}{pop}{fade}\\p1}}"
                                f"{SHAPES['circle']}{{\\p0}}")))
            out.append((t0, t1, (f"{{\\an5\\pos({cx},{cy + round(size * 0.04)})\\fn{font}\\fs{round(size * 0.78)}"
                                f"\\1c&H101010&\\bord0\\shad0\\fscx0\\fscy0\\t(0,170,\\fscx115\\fscy115)"
                                f"\\t(170,270,\\fscx100\\fscy100){fade}}}{a.value}")))
        elif a.kind == "burst":
            out.append((t0, t0 + 0.7, (f"{{\\an5\\pos({cx},{cy})\\bord0\\shad0\\1c{_ass_colour(accent)}"
                                      f"\\fscx40\\fscy40\\t(0,380,\\fscx130\\fscy130)\\fad(0,300)\\p1}}"
                                      f"{_burst(size * 0.9)}{{\\p0}}")))
        elif a.kind == "counter":
            number, _, unit = a.value.partition(" ")
            m = NUM_RE.match(number)
            if not m:
                continue
            target = float(m.group("num").replace(",", ""))
            decimals = len(m.group("num").split(".")[1]) if "." in m.group("num") else 0
            pre, suf = m.group("pre") or "", (m.group("suf") or "") + (f" {unit}" if unit else "")
            fs = round(height * 0.075)
            steps = 12
            style = (f"\\an5\\pos({cx},{cy})\\fn{font}\\fs{fs}\\1c{_ass_colour(accent)}\\bord6\\3c&H101010&"
                     f"\\shad3\\4a&H80&")
            for k in range(steps):
                s0, s1 = t0 + k * 0.05, t0 + (k + 1) * 0.05
                v = target * (1 - (1 - (k + 1) / steps) ** 3)
                first = "\\fscx70\\fscy70\\t(0,50,\\fscx100\\fscy100)" if k == 0 else ""
                out.append((s0, s1, f"{{{style}{first}}}{pre}{_fmt(v, decimals)}{suf}"))
            out.append((t0 + steps * 0.05, t1, (f"{{{style}\\t(0,90,\\fscx112\\fscy112)\\t(90,180,\\fscx100\\fscy100)"
                                               f"{fade}}}{pre}{_fmt(target, decimals)}{suf}")))
            if suf == "%" and 0 < target <= 100:
                bw, bh = round(width * 0.5), round(height * 0.016)
                x0, y0 = cx - bw // 2, cy + round(fs * 0.62)
                track = f"m 0 0 l {bw} 0 l {bw} {bh} l 0 {bh}"
                out.append((t0, t1, (f"{{\\an7\\pos({x0},{y0})\\bord2\\3c&H101010&\\shad0\\1c&HFFFFFF&\\1a&H90&"
                                    f"{fade}\\p1}}{track}{{\\p0}}")))
                fill_to = x0 + round(bw * target / 100)
                out.append((t0, t1, (f"{{\\an7\\pos({x0},{y0})\\bord0\\shad0\\1c{_ass_colour(accent)}"
                                    f"\\clip({x0},{y0 - 2},{x0},{y0 + bh + 2})"
                                    f"\\t(0,600,0.5,\\clip({x0},{y0 - 2},{fill_to},{y0 + bh + 2})){fade}\\p1}}"
                                    f"{track}{{\\p0}}")))
    return out


def add_to_ass(ass_path: Path, items: list[Animation], *, width: int, height: int, bottoms: list[float],
               accent: str = "#FFE500", font: str = "Anton", centres: list[tuple[int, int] | None] | None = None) -> Path:
    """Append the animations to the captions file (one libass pass draws both). ``bottoms`` is the
    pixel row each animation sits above (the captions' top at that moment)."""
    import pysubs2

    subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else pysubs2.SSAFile()
    if not ass_path.exists():
        subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    style = pysubs2.SSAStyle()
    style.fontname, style.fontsize, style.outline, style.shadow = font, 60, 0, 0
    style.alignment = pysubs2.Alignment.MIDDLE_CENTER
    subs.styles["Anim"] = style
    for anim, bottom, centre in zip(items, bottoms, centres or [None] * len(items), strict=False):
        for start, end, text in events([anim], width=width, height=height, bottom_y=bottom, accent=accent, font=font, centre=centre):
            subs.events.append(pysubs2.SSAEvent(start=pysubs2.make_time(s=start), end=pysubs2.make_time(s=end),
                                                style="Anim", text=text, layer=5))
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path
