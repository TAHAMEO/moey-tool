"""Explainer cards (0.7.40): generated cut-aways that show what is being said.

When the speaker names a concept the clip explains (money, time, growth, an idea, a goal …), the
picture cuts away for about two seconds to a card made from the clip itself: the frame softly
blurred and darkened, a big 3D icon of the concept popping in, and the spoken word under it. The
voice keeps playing; then the speaker is back. Editors use cut-aways like this (B-roll) to explain
and to change the picture; these are generated, so they need no stock footage or library.

At most two a clip, ten seconds apart, never during the text hook, a re-hook line, an icon, an
animation or a focus moment.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import icons as icon_mod

SHOW_S = 2.0
MAX_PER_CLIP = 2
SPACING_S = 10.0
FADE_S = 0.18


@dataclass
class Card:
    at: float      # output seconds
    concept: str
    path: str      # the icon PNG
    word: str      # the spoken word, shown under the icon


#: 0.9.0: these say nothing a viewer doesn't see or hear anyway; "VIDEO" and "FUNNY" stood over the face of somebody laughing
NOT_WORTH_A_CARD = {"video", "funny", "question", "yes", "no", "look", "best", "shock"}


def plan_cards(words: list, total_s: float, *, busy: list[tuple[float, float]] | None = None) -> list[Card]:
    found = icon_mod.plan_icons(words, total_s - SHOW_S + icon_mod.SHOW_S, busy=busy)
    by_time = {round(float(w.start), 3): w.text for w in words}
    cards: list[Card] = []
    for icon in found:
        if icon.concept in NOT_WORTH_A_CARD or icon.at < 2.0 or icon.at + SHOW_S > total_s - 0.4:
            continue
        if any(a - 0.3 < icon.at + SHOW_S and icon.at < b + 0.3 for a, b in busy or []):
            continue
        if all(abs(icon.at - c.at) >= SPACING_S for c in cards):
            word = by_time.get(round(icon.at, 3), icon.concept).strip().strip(".,!?;:\"'").upper()
            cards.append(Card(at=icon.at, concept=icon.concept, path=icon.path, word=word or icon.concept.upper()))
        if len(cards) >= MAX_PER_CLIP:
            break
    return cards


def card_parts(cards: list[Card], indices: list[int], current: str, *, out_w: int, out_h: int) -> tuple[list[str], str]:
    """FFmpeg parts: for each card the frame blurs and darkens (fading in and out), and the icon pops
    in big in the upper middle."""
    parts: list[str] = []
    size = round(out_w * 0.42 / 2) * 2
    for n, (card, index) in enumerate(zip(cards, indices, strict=True)):
        a, b = card.at, card.at + SHOW_S
        parts.append(f"{current}split[xa{n}][xb{n}]")
        # 0.7.60: the blur, colour and fades work only while the card shows (``enable``). They ran on
        # every frame of the clip for a 2-second card: 55% of a render's filter time (measured,
        # TEST_RESULTS.md). Not ``trim``: FFmpeg then holds every frame before the card in memory.
        on = f":enable='between(t,{a:.3f},{b:.3f})'"
        parts.append(f"[xb{n}]boxblur=22:2{on},eq=brightness=-0.16:saturation=0.85{on},format=yuva420p,"
                     f"fade=t=in:st={a:.3f}:d={FADE_S}:alpha=1{on},"
                     f"fade=t=out:st={b - FADE_S:.3f}:d={FADE_S}:alpha=1{on}[xbl{n}]")
        parts.append(f"[xa{n}][xbl{n}]overlay=0:0:enable='between(t,{a:.3f},{b:.3f})':format=yuv420[xc{n}]")
        grow = (f"{size}*(0.5+0.62*min(1\\,max(0\\,(t-{a + 0.05:.3f})/0.2))"
                f"-0.12*min(1\\,max(0\\,(t-{a + 0.25:.3f})/0.12)))")
        parts.append(f"[{index}:v]format=rgba,fade=t=in:st=0:d={FADE_S}:alpha=1,"
                     f"fade=t=out:st={SHOW_S - FADE_S:.2f}:d={FADE_S}:alpha=1,setpts=PTS-STARTPTS+{a:.3f}/TB,"
                     f"scale=w='{grow}':h=-1:eval=frame[xi{n}]")
        parts.append(f"[xc{n}][xi{n}]overlay=x=(W-w)/2:y={round(out_h * 0.40)}-h/2:eof_action=pass:"
                     f"enable='between(t,{a:.3f},{b:.3f})'[xo{n}]")
        current = f"[xo{n}]"
    return parts, current


def add_labels(ass_path, cards: list[Card], *, width: int, height: int, accent: str, font: str = "Anton"):
    """The spoken word under each card's icon (in the captions file: one libass pass)."""
    import pysubs2

    from ..vendor.autoclip import captions as vcaptions

    subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    style = pysubs2.SSAStyle()
    style.fontname, style.fontsize = font, round(height * 0.07)
    style.primarycolor = vcaptions.hex_to_ass("#FFFFFF")
    style.outlinecolor = vcaptions.hex_to_ass("#000000")
    style.outline, style.shadow = round(height / 1920 * 6, 1), round(height / 1920 * 3, 1)
    style.alignment = pysubs2.Alignment.MIDDLE_CENTER
    subs.styles["Card"] = style
    y = round(height * 0.40 + width * 0.21 + height * 0.05)
    for card in cards:
        size = min(style.fontsize, round(width * 0.86 / max(1, len(card.word)) / 0.5))
        text = (f"{{\\pos({width // 2},{y})\\fs{size}\\c{vcaptions.ass_colour_override(accent)}"
                f"\\fad(180,180)\\fscx80\\fscy80\\t(80,280,\\fscx100\\fscy100)}}{card.word}")
        subs.events.append(pysubs2.SSAEvent(start=pysubs2.make_time(s=card.at + 0.08), end=pysubs2.make_time(s=card.at + SHOW_S),
                                            style="Card", text=text, layer=8))
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path
