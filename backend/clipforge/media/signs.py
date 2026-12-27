"""What the owner puts on a clip by hand (0.9.0): who is speaking, "Part 2 of 5", an advert, and where the picture looks.

Names and labels are drawn by the caption file (ASS), so every script (Hindi, Urdu…) is shaped as in the captions.
Everything finds its own place: over the caption line that is shown at that moment, and off the faces.
"""

from __future__ import annotations

import dataclasses
import logging
from pathlib import Path

from ..vendor.autoclip import captions as vcaptions
from ..vendor.autoclip.reframe.croppath import CropKeyframe, CropPath, CropSegment, Strategy

log = logging.getLogger(__name__)

#: How long a name stays, and how early the first one may come.
NAME_S, NAME_FIRST_S = 4.0, 0.4
#: The label ("PART 2") stands under the platforms' own buttons.
LABEL_TOP = 0.128


def _font(text: str, wanted: str = "montserrat") -> tuple[str, str]:
    from .speech import font_for

    family, file = vcaptions.FONTS[wanted][:2]
    return font_for(text, file) or (family, file)


def _colour(value: str, tag: str = "1c") -> str:
    c = vcaptions.hex_to_ass(value)
    return f"\\{tag}&H{c.b:02X}{c.g:02X}{c.r:02X}&"


def _same_size(file: str, size: float) -> float:
    """The ASS size at which this font's letters look as large as the usual one's (an Urdu font's lines are taller, so its
    letters came out small)."""
    return size * vcaptions.win_scale(file) / vcaptions.win_scale(vcaptions.FONTS["montserrat"][1])


def _open(ass_path: Path, width: int, height: int):
    import pysubs2

    subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    return subs


def _style(family: str, size: float, colour: str, *, right: bool = False):
    import pysubs2

    style = pysubs2.SSAStyle(fontname=family, fontsize=round(size), bold=False, outline=0, shadow=0, borderstyle=1,
                             primarycolor=vcaptions.hex_to_ass(colour),
                             alignment=pysubs2.Alignment.MIDDLE_RIGHT if right else pysubs2.Alignment.MIDDLE_LEFT)
    if family == "Noto Naskh Arabic":
        style.encoding = -1
    return style


def _light(colour: str) -> bool:
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.299 * r + 0.587 * g + 0.114 * b > 140


def times(strips: list[dict], total: float, *, first: float = NAME_FIRST_S) -> list[dict]:
    """When each name is shown: the asked time, never over another one, never past the end."""
    out, free = [], first
    for s in sorted(strips, key=lambda x: float(x.get("at") or 0.0)):
        name = " ".join(str(s.get("name") or "").split())[:40]
        if not name:
            continue
        at = max(free, float(s.get("at") or 0.0))
        seconds = min(float(s.get("seconds") or NAME_S), total - 0.2 - at)
        if seconds < 1.0:
            continue
        out.append({"name": name, "role": " ".join(str(s.get("role") or "").split())[:60], "at": round(at, 3), "seconds": round(seconds, 3)})
        free = at + seconds + 0.3
    return out


def add_names(ass_path: Path, strips: list[dict], *, width: int, height: int, accent: str, faces, busy_low: float | None = None) -> tuple[Path, list[dict]]:
    """A strip with the name and what the person is, sliding in from the side. ``faces(a, b)``: bands (top, bottom) to stay
    off; ``busy_low``: nothing lower than this (shares of the height). Returns the file and where each one stands."""
    import pysubs2

    from .render import _round_box, caption_top_during, free_text_y

    subs = _open(ass_path, width, height)
    placed = []
    for n, s in enumerate(strips):
        name_font, role_font = _font(s["name"]), _font(s["role"], "inter") if s["role"] else ("", "")
        right = name_font[0] == "Noto Naskh Arabic"
        size = _same_size(name_font[1], height * 0.029)
        wide = vcaptions.line_width(s["name"], name_font[1]) * size
        small = _same_size(role_font[1], height * 0.0195) if s["role"] else 0.0
        role_w = vcaptions.line_width(s["role"], role_font[1]) * small if s["role"] else 0.0
        room = width * 0.80
        shrink = min(1.0, room / max(1.0, wide), room / max(1.0, role_w))
        size, small, wide, role_w = size * shrink, small * shrink, wide * shrink, role_w * shrink
        pad = height * 0.0125
        line, line2 = height * 0.029 * shrink, height * 0.0195 * shrink  # how tall the letters stand
        tall = pad * 2 + line * 1.02 + (line2 * 1.35 if s["role"] else 0.0)
        box_w = max(wide, role_w) + pad * 3.2
        a, b = s["at"], s["at"] + s["seconds"]
        top = caption_top_during(subs, a, b, height)
        limit = min((top / height if top is not None else 0.80) - 0.014, busy_low if busy_low is not None else 1.0)
        half = tall / height / 2
        y = free_text_y(limit - half, half, faces(a, b), top=0.17, bottom=max(limit, 0.17 + 2 * half))
        y0 = y * height - tall / 2
        margin = width * 0.055
        x0 = width - margin - box_w if right else margin
        bar = height * 0.0042
        start, end = pysubs2.make_time(s=a), pysubs2.make_time(s=b)
        off = round(width * 0.06) * (1 if right else -1)
        dark = "#101318"
        subs.styles.setdefault("SignBox", pysubs2.SSAStyle(fontname="Arial", fontsize=20, outline=0, shadow=0, alignment=pysubs2.Alignment.TOP_LEFT))
        subs.styles[f"SignName{n}"] = _style(name_font[0], size, "#FFFFFF", right=right)
        slide = f"\\fad(180,220)\\move({off},0,0,0,0,260)"
        subs.events.append(pysubs2.SSAEvent(start=start, end=end, style="SignBox", layer=11, text=(
            f"{{{slide}\\1a&H22&{_colour(dark)}\\p1}}" + _round_box(x0, y0, x0 + box_w, y0 + tall, height * 0.008))))
        bx = x0 + box_w - bar * 2.4 if right else x0 + bar * 1.4
        subs.events.append(pysubs2.SSAEvent(start=start, end=end, style="SignBox", layer=12, text=(
            f"{{{slide}{_colour(accent)}\\p1}}" + _round_box(bx, y0 + pad, bx + bar, y0 + tall - pad, bar / 2))))
        tx = x0 + box_w - pad * 1.9 if right else x0 + pad * 1.9
        ny = y0 + pad + line * 0.5
        subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=f"SignName{n}", layer=13, text=(
            f"{{\\fad(180,220)\\move({round(tx + off)},{round(ny)},{round(tx)},{round(ny)},0,260)}}{s['name']}")))
        if s["role"]:
            subs.styles[f"SignRole{n}"] = _style(role_font[0], small, accent if _light(accent) else "#D7DCE3", right=right)
            ry = ny + line * 0.55 + line2 * 0.72
            subs.events.append(pysubs2.SSAEvent(start=start, end=end, style=f"SignRole{n}", layer=13, text=(
                f"{{\\fad(240,220)\\move({round(tx + off)},{round(ry)},{round(tx)},{round(ry)},0,320)}}{s['role']}")))
        placed.append({**s, "y": round(y, 3)})
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path, placed


def add_label(ass_path: Path, text: str, *, width: int, height: int, accent: str, end: float, start: float = 0.0, left: bool = True,
              top: float = LABEL_TOP, size: float = 0.0205) -> Path:
    """A small label in the corner for the whole clip: "PART 2 OF 5", "Paid promotion"."""
    import pysubs2

    from .render import _round_box

    text = " ".join(text.split())[:28]
    if not text:
        return ass_path
    subs = _open(ass_path, width, height)
    family, file = _font(text)
    tallness, size = size, _same_size(file, height * size)
    wide = vcaptions.line_width(text, file) * size
    pad = height * 0.0085 * tallness / 0.0205
    tall, box_w = height * tallness + 2 * pad, wide + pad * 3.2
    x0 = width * 0.055 if left else width * 0.945 - box_w
    y0 = height * top
    subs.styles.setdefault("SignBox", pysubs2.SSAStyle(fontname="Arial", fontsize=20, outline=0, shadow=0, alignment=pysubs2.Alignment.TOP_LEFT))
    name = f"SignLabel{len(subs.events)}"
    subs.styles[name] = _style(family, size, "#111111" if _light(accent) else "#FFFFFF")
    begin, stop = pysubs2.make_time(s=start), pysubs2.make_time(s=end)
    subs.events.append(pysubs2.SSAEvent(start=begin, end=stop, style="SignBox", layer=11,
                                        text=f"{{\\pos(0,0){_colour(accent)}\\p1}}" + _round_box(x0, y0, x0 + box_w, y0 + tall, tall / 2)))
    subs.events.append(pysubs2.SSAEvent(start=begin, end=stop, style=name, layer=12,
                                        text=f"{{\\pos({round(x0 + pad * 1.6)},{round(y0 + tall / 2)})}}{text}"))
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path


# ------------------------------------------------------------------ the picture, moved by hand
def hand_window(frame: dict, src_w: int, src_h: int, ratio: float) -> tuple[int, int, float, float]:
    """(width, height, left, top) in source pixels of the part the owner chose: ``x``/``y`` its middle (shares of the
    source), ``zoom`` 1 = as large as the shape allows."""
    zoom = max(1.0, min(4.0, float(frame.get("zoom") or 1.0)))
    h = min(src_h, src_w / ratio) / zoom
    w = h * ratio
    w, h = max(2, min(src_w // 2 * 2, round(w / 2) * 2)), max(2, min(src_h // 2 * 2, round(h / 2) * 2))
    x = max(0.0, min(src_w - w, float(frame.get("x", 0.5)) * src_w - w / 2))
    y = max(0.0, min(src_h - h, float(frame.get("y", 0.5)) * src_h - h / 2))
    return w, h, round(x, 1), round(y, 1)


def apply_hand(path: CropPath, frames: list[dict], *, clip_start: float, ratio: float, fit: bool = False) -> list[tuple[float, float]]:
    """The owner's own framing over the automatic one. ``frames``: {"from", "to" (seconds of the source; missing = the
    whole clip), "x", "y", "zoom"} or {"whole": true} for the whole picture. Returns the stretches, clip time."""
    done: list[tuple[float, float]] = []
    for f in frames:
        a = max(0.0, float(f["from"]) - clip_start) if f.get("from") is not None else 0.0
        b = min(path.duration_s, float(f["to"]) - clip_start) if f.get("to") is not None else path.duration_s
        if b - a < 0.1:
            continue
        out: list[CropSegment] = []
        for seg in path.segments:
            if seg.end_s <= a or seg.start_s >= b:
                out.append(seg)
                continue
            if seg.start_s < a - 0.05:
                out.append(dataclasses.replace(seg, end_s=a))
            s, e = max(seg.start_s, a), min(seg.end_s, b)
            if f.get("whole"):
                w, h, x, y = path.source_width, path.source_height, 0.0, 0.0
            else:
                w, h, x, y = hand_window(f, path.source_width, path.source_height, ratio)
            new = CropSegment(s, e, w, h, keyframes=[CropKeyframe(t=s, x=x, y=y)], strategy=Strategy.GENERAL, fit=bool(f.get("whole")) or fit)
            if seg.subject_bottom > seg.subject_top and seg.keyframes and not seg.tiles:  # where the face is in the new window
                ky = seg.keyframes[0].y
                t, m = (ky + seg.subject_top * seg.height - y) / h, (ky + seg.subject_bottom * seg.height - y) / h
                kx = seg.keyframes[0].x + (seg.subject_cx or 0.5) * seg.width
                if m > 0.02 and t < 0.98 and x - 0.1 * w < kx < x + 1.1 * w:
                    new.subject_top, new.subject_bottom = round(max(0.0, t), 3), round(min(1.0, m), 3)
                    new.subject_width, new.subject_cx = seg.subject_width, round(min(1.0, max(0.0, (kx - x) / w)), 3)
            out.append(new)
            if seg.end_s > b + 0.05:
                out.append(dataclasses.replace(seg, start_s=b))
        path.segments[:] = out
        done.append((a, b))
    return done
