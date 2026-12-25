"""The 0.8.2 effects of one render, in one place: animated scenes, moments and reactions, memes,
decoration and the new background. ``media/render.py`` calls these; each part is off unless the plan
asks for it, and none can stop a Short: what fails is left out and noted on the clip.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from . import background, decoration, memes, moments, scenes, sprites

log = logging.getLogger(__name__)


@dataclass
class Extras:
    #: output-time windows other effects (cards, icons, animations, words behind) stay out of
    busy: list[tuple[float, float]] = field(default_factory=list)
    reactions: list[moments.Reaction] = field(default_factory=list)
    memes: list[memes.Meme] = field(default_factory=list)
    overlays: list[memes.Overlay] = field(default_factory=list)
    #: (output second, sound name)
    sounds: list[tuple[float, str]] = field(default_factory=list)
    air: Path | None = None
    frame: Path | None = None
    out: moments.OutMap | None = None
    #: FFmpeg input numbers, filled when the inputs are listed
    overlay_index: list[int] = field(default_factory=list)
    air_index: int | None = None
    frame_index: int | None = None


def _text_windows(plan) -> list[tuple[float, float]]:
    busy = [(0.0, plan.hook_text_s if plan.hook_text else 0.0)]
    return busy + [(float(o.get("start", 0.0)), float(o.get("start", 0.0)) + float(o.get("seconds", 1.5))) for o in plan.overlays]


def swap_background(plan, source: Path, work: Path, *, cancelled=None, on_progress=None) -> tuple[Path, float]:
    """(the picture to edit, how much its clock is behind the source's): the source itself, or a copy of
    the clip's stretch with the new background."""
    key = plan.background_swap
    if key in ("", "off"):
        return source, 0.0
    start = max(0.0, min(a for a, _ in plan.keep))  # (plan.keep is in the source's time)
    end = max(b for _, b in plan.keep) + 0.3
    out = work / "background.mkv"
    try:
        info = background.replace(source, start, end, key, out, path=plan.background_path, cancelled=cancelled, on_progress=on_progress)
        plan.background_used = info
        return out, start
    except background.vff.Cancelled:
        raise
    except background.NoPerson:
        plan.notes.append("the background was kept: no clear person in most of this clip")
    except Exception as exc:  # noqa: BLE001 - the Short is made with its own background
        log.warning("Changing the background failed (%s); the Short keeps its own", exc)
        plan.notes.append("the background was kept: it could not be changed in this clip")
    return source, 0.0


#: 0.8.3: a scene above the speaker: how much of the height it may take, the room a head needs above the face
#: found (hair), and where the captions begin.
SHARE_H, SHARE_HAIR, SHARE_CAPTIONS = (0.30, 0.42), 0.45, 0.715


def scene_room(faces: list[tuple[float, float, float, float]]):
    """``room(start, end)`` for :func:`scenes.plan`: the share of the height a scene can have above the speaker,
    whose picture slides down under it; 0 when the face would then be behind the captions, or there is none."""
    def room(start: float, end: float) -> float:
        here = [f for f in faces if f[0] < end - 0.02 and f[1] > start + 0.02]
        if not here or min(f[0] for f in here) > start + 0.05 or max(f[1] for f in here) < end - 0.05:
            return 0.0  # no face, or not all the time
        covered = sum(min(end, f[1]) - max(start, f[0]) for f in here)
        if covered < (end - start) * 0.97:
            return 0.0
        tallest = max((b - t) * (1 + SHARE_HAIR) for _s, _e, t, b in here)
        highest, lowest = min(t - (b - t) * SHARE_HAIR for _s, _e, t, b in here), max(b for *_x, b in here)
        spread = (lowest - highest) - tallest  # the face sits at different heights in this stretch
        if spread > 0.10:
            return 0.0
        share = min(SHARE_H[1], SHARE_CAPTIONS - (lowest - highest))
        return round(share, 3) if share >= SHARE_H[0] else 0.0
    return room


def share_shift(faces: list[tuple[float, float, float, float]], start: float, end: float, share: float) -> float:
    """How far (share of the height) the picture moves down so that the head is just under the scene."""
    here = [f for f in faces if f[0] < end - 0.02 and f[1] > start + 0.02]
    top = min((t - (b - t) * SHARE_HAIR for _s, _e, t, b in here), default=0.0)
    return round(min(share, max(0.0, share - max(0.0, top))), 4)


def before_captions(plan, path, video: Path, words: list, work: Path, *, has_video: bool, simple: bool, total: float,
                    width: int, height: int, cancelled=None) -> Extras:
    """Scenes, camera moments and which memes. ``simple``: the picture is one plain full frame (no split,
    no template panel, no text card), so faces can be found on it."""
    x = Extras()
    text = _text_windows(plan)
    x.busy = []
    if plan.broll and plan.scene_layout != "full" and has_video and simple and height > width * 1.2:
        # 0.8.3: every other cutaway goes above the speaker instead of over them (where there is room)
        from .render import obstacle_spans

        faces = obstacle_spans(plan, path)
        room = scene_room(faces)
        for n, b in enumerate(plan.broll):
            share = room(float(b["start"]), float(b["end"])) if faces and (plan.scene_layout == "share" or n % 2) else 0.0
            if share:
                b.update(share=share, shift=share_shift(faces, float(b["start"]), float(b["end"]), share))
    if plan.panel and plan.panel.get("explain") and words:
        # 0.8.5: the upper part is animation from the first to the last frame, the speaker underneath
        plan.broll, plan.scenes = [], "off"
        try:
            found = scenes.plan(words, total, mode="full", power=plan.caption_power, palette=plan.scene_palette, salt=round(plan.clip_start), calm=plan.scenes_calm)
            for s in found:
                s.share = plan.panel["y"]
            drawn = scenes.draw(found, work / "scenes", width=width, height=height, fps=plan.fps, cancelled=cancelled)
            for d in drawn:
                d.update(shift=0.0, stays=True)
            plan.broll = drawn
            plan.scenes_used = [{"at": d["start"], "kind": d["scene"], "text": d["query"], "layout": "beside"} for d in drawn]
        except Exception as exc:
            if cancelled is not None and cancelled():
                raise
            log.warning("The pictures above the speaker failed: %s", exc)
        if len(plan.broll) < 1:  # nothing to show above: the speaker as a card under the headline's place
            plan.notes.append("the pictures above the speaker could not be drawn")
    if plan.scenes_auto and not simple:  # a split screen, a template's panel, a text card: the picture is already designed
        plan.scenes = "off"
    if plan.scenes in ("mix", "busy", "full") and words and (has_video or plan.scenes == "full"):
        try:
            mode = plan.scenes
            taken = text + [(float(b["start"]), float(b["end"])) for b in plan.broll]
            from .render import obstacle_spans

            faces = obstacle_spans(plan, path) if has_video and simple and height > width * 1.2 and plan.scene_layout != "full" else []
            found = scenes.plan(words, total, mode=mode, busy=taken, power=plan.caption_power, palette=plan.scene_palette,
                                salt=round(plan.clip_start), layout=plan.scene_layout, room=scene_room(faces) if faces else None, calm=plan.scenes_calm)
            drawn = scenes.draw(found, work / "scenes", width=width, height=height, fps=plan.fps, cancelled=cancelled)
            if mode == "full" and len(drawn) < len(found):
                raise RuntimeError(f"only {len(drawn)} of {len(found)} scenes could be drawn")
            if mode == "full":
                plan.broll, plan.motion, plan.zoom_windows = [], [], []
                plan.text_behind = plan.focus_blur = plan.explainer_cards = False
            for d in drawn:
                if d.get("share"):
                    d["shift"] = share_shift(faces, d["start"], d["end"], d["share"])
            plan.broll = sorted([*plan.broll, *drawn], key=lambda b: b["start"])
            plan.scenes_used = [{"at": d["start"], "kind": d["scene"], "text": d["query"], "layout": "beside" if d.get("share") else "full"}
                                for d in drawn]
            x.busy += [(d["start"], d["end"]) for d in drawn]
        except Exception as exc:
            if cancelled is not None and cancelled():
                raise
            log.warning("Animated scenes failed: %s", exc)
            plan.scenes, plan.notes = "off", [*plan.notes, "the animated scenes were left out (they could not be drawn)"]
    full = plan.scenes == "full" and bool(plan.scenes_used)
    if not has_video or full or not words:
        return x
    x.busy += [(float(b["start"]), float(b["end"])) for b in plan.broll if b.get("kind") != "scene"]
    try:
        x.out = moments.OutMap(plan, path)
        from ..visual import motion as vmotion

        if simple and (plan.reactions or plan.eye_focus or plan.word_zoom) and vmotion.eased_zoom_supported():
            x.reactions = moments.apply(plan, x.out, video, words, busy=text + x.busy)
            x.busy += [(m["at"], m["at"] + {"reaction": moments.REACT_S, "eye_focus": moments.EYE_S}.get(m["kind"], 0.0))
                       for m in plan.moments_used if m["kind"] in ("reaction", "eye_focus")]
            x.sounds += [(r.at + 0.04, moments.REACT_SOUND[r.look]) for r in x.reactions]
            _draw_looks(x, work, plan.fps, width, height)
        if plan.memes in memes.LEVELS:
            own = [memes.OwnMeme(**m) for m in plan.own_memes if Path(m["path"]).exists()]
            x.memes = memes.plan(words, total, level=plan.memes, kinds=plan.meme_kinds or None, language=plan.meme_language, own=own,
                                 busy=text + x.busy, salt=f"{plan.clip_start:.2f}")
            x.busy += [(m.at, m.at + m.seconds) for m in x.memes]
    except Exception as exc:
        log.warning("Planning the moments and memes failed: %s", exc, exc_info=True)
        plan.notes.append("the reaction moments and memes were left out (they could not be planned)")
    return x


def _draw_looks(x: Extras, work: Path, fps: float, width: int, height: int) -> None:
    k = 720 / min(width, height)
    small = (round(width * k / 2) * 2, round(height * k / 2) * 2)
    for n, r in enumerate(x.reactions):
        if r.look not in ("manga", "alarm"):
            continue
        file, span = work / f"look{n}.mkv", r.end - r.at
        try:
            if r.look == "manga":
                e = r.eyes[0] if r.eyes else None
                sprites.speed_lines(file, width=small[0], height=small[1], cx=e.x if e else 0.5, cy=min(0.6, e.y + 0.03) if e else 0.38, seconds=span, fps=fps)
            else:
                sprites.red_edge(file, width=small[0], height=small[1], seconds=span, fps=fps)
            x.overlays.append(memes.Overlay(str(file), r.at, span, "0", "0", f"{width}:{height}"))
        except Exception as exc:  # noqa: BLE001 - the zoom and the sound still say it
            log.warning("The %s look could not be drawn: %s", r.look, exc)


def after_captions(plan, x: Extras, video: Path, work: Path, cache: Path, *, caption_top, faces, simple: bool,
                   has_video: bool, width: int, height: int) -> None:
    """Draw the memes (they sit clear of the captions, so those are needed first) and the decoration."""
    if x.memes:
        drawn = memes.draw(x.memes, x.out, video, work, fps=plan.fps, caption_top=caption_top, faces=faces, look=simple)
        x.overlays += [o for _, o in drawn]
        if plan.meme_sounds:
            x.sounds += [(m.at + (0.75 if m.kind == "shades" else 0.0), m.sound) for m, _ in drawn if m.sound]
        plan.memes_used = [{"at": m.at, "kind": m.kind, "topic": m.topic, "word": m.word, "text": m.card[2] if m.card else ""} for m, _ in drawn]
    for name, known, make in (("decoration", decoration.AIR, decoration.air), ("frame", decoration.FRAMES, decoration.frame)):
        value = getattr(plan, name)
        if value not in known:
            continue
        try:
            made = (make(value, width, height, cache) if name == "decoration"
                    else make(value, width, height, cache, colour=plan.caption_accent or "#22D3EE"))
            setattr(x, "air" if name == "decoration" else "frame", made)
        except Exception as exc:  # noqa: BLE001
            log.warning("The %s %s could not be drawn: %s", name, value, exc)
            plan.notes.append(f"the {name} was left out (it could not be drawn)")


def add_inputs(x: Extras, inputs: list[str], index: int, *, total: float, fps: str) -> int:
    for o in x.overlays:
        inputs += ["-i", o.path]
        x.overlay_index.append(index)
        index += 1
    if x.air:
        inputs += ["-stream_loop", "-1", "-t", f"{total + 0.5:.3f}", "-i", str(x.air)]
        x.air_index = index
        index += 1
    if x.frame:
        inputs += ["-i", str(x.frame)]
        x.frame_index = index
        index += 1
    return index


# ------------------------------------------------------------------ the filter graph
def look_chain(parts: list[str], current: str, reactions: list[moments.Reaction], *, fps: float) -> str:
    """The colour side of the reactions. Flashes come once and red pulses stay under three a second."""
    fx: list[str] = []

    def on(a: float, b: float) -> str:
        return f"enable='between(t,{a:.3f},{b:.3f})'"
    for r in reactions:
        a, b, f = r.at, r.end, 1 / fps
        if r.look == "shock":
            fx += [f"drawbox=x=0:y=0:w=iw:h=ih:color=white@0.8:t=fill:{on(a, a + 0.05)}",
                   f"drawbox=x=0:y=0:w=iw:h=ih:color=white@0.35:t=fill:{on(a + 0.05 + f / 2, a + 0.1)}"]
        elif r.look == "dramatic":
            fx += [f"hue=s=0:{on(a, b)}", f"eq=contrast=1.16:brightness=-0.03:{on(a, b)}", f"vignette=angle=PI/4.4:{on(a, b)}"]
            for k, (t0, share) in enumerate(((a, 0.02), (a + 0.07, 0.045), (a + 0.14, 0.065), (a + 0.21, 0.075))):
                t1 = b if k == 3 else a + 0.07 * (k + 1) - f / 2
                fx.append(f"drawbox=x=0:y=0:w=iw:h=ih*{share}:color=black:t=fill:{on(t0, t1)}")
                fx.append(f"drawbox=x=0:y=ih*{1 - share}:w=iw:h=ih*{share}:color=black:t=fill:{on(t0, t1)}")
        elif r.look == "manga":
            fx.append(f"eq=contrast=1.12:saturation=1.25:{on(a, b)}")
        elif r.look == "glitch":
            for k, (t0, d, s) in enumerate(((0.0, 0.10, 26), (0.17, 0.07, -18), (0.34, 0.12, 34), (0.8, 0.08, -24))):
                if a + t0 + d < b:
                    w = on(a + t0, a + t0 + d)
                    fx += [f"rgbashift=rh={s}:bh={-s}:rv={s // 5}:edge=smear:{w}", f"noise=alls=38:allf=t:all_seed={k + 7}:{w}"]
        elif r.look == "blackout":
            fx.append(f"drawbox=x=0:y=0:w=iw:h=ih:color=black:t=fill:{on(a, b)}")
        elif r.look == "alarm":
            fx.append(f"colorchannelmixer=rr=1.12:gg=0.72:bb=0.72:{on(a, b)}")
    if not fx:
        return current
    parts.append(f"{current}{','.join(fx)},format=yuv420p[looks]")
    return "[looks]"


def air_chain(parts: list[str], current: str, index: int | None, width: int, height: int, fps: str) -> str:
    if index is None:
        return current
    parts.append(f"[{index}:v]setpts=PTS-STARTPTS,fps={fps},scale={width}:{height}:flags=bicubic,format=yuva420p[air]")
    parts.append(f"{current}[air]overlay=0:0:eof_action=pass[aired]")
    return "[aired]"


def overlay_chain(parts: list[str], current: str, x: Extras) -> str:
    for n, (o, index) in enumerate(zip(x.overlays, x.overlay_index, strict=True)):
        size = f",scale={o.scale}:flags=bicubic" if o.scale else ""
        parts.append(f"[{index}:v]setpts=PTS-STARTPTS+{o.at:.3f}/TB{size},format=yuva420p[sp{n}]")
        parts.append(f"{current}[sp{n}]overlay=x='{o.x}':y='{o.y}':eof_action=pass:enable='between(t,{o.at:.3f},{o.at + o.seconds:.3f})'[so{n}]")
        current = f"[so{n}]"
    if x.frame_index is not None:
        parts.append(f"{current}[{x.frame_index}:v]overlay=0:0:format=auto,format=yuv420p[framed]")
        current = "[framed]"
    return current


# ------------------------------------------------------------------ captions
def blackout_words(ass_path: Path, reactions: list[moments.Reaction], *, width: int, height: int, font: str) -> Path:
    """On a black screen only the word: the caption lines pause there."""
    windows = [r for r in reactions if r.look == "blackout"]
    if not windows:
        return ass_path
    import pysubs2

    from ..vendor.autoclip import captions as vcaptions

    subs = pysubs2.load(str(ass_path), encoding="utf-8") if ass_path.exists() else pysubs2.SSAFile()
    subs.info["PlayResX"], subs.info["PlayResY"] = str(width), str(height)
    for r in windows:
        a, b = pysubs2.make_time(s=r.at), pysubs2.make_time(s=r.end)
        kept = []
        for e in subs.events:
            if e.end <= a or e.start >= b:
                kept.append(e)
                continue
            if e.start < a - 40:
                before = e.copy()
                before.end = a
                kept.append(before)
            if e.end > b + 200:  # its timed effects started at its own start: only a plain rest is shown
                after = e.copy()
                after.start = b
                kept.append(after)
        subs.events = kept
    style = pysubs2.SSAStyle()
    style.fontname, style.fontsize = font, round(min(width, height) * 0.46)
    style.primarycolor, style.outline, style.shadow = vcaptions.hex_to_ass("#FFFFFF"), 0, 0
    style.alignment = pysubs2.Alignment.MIDDLE_CENTER
    subs.styles["Blackout"] = style
    for r in windows:
        size = min(style.fontsize, round(width * 0.9 / max(1, len(r.word)) / 0.40))
        subs.events.append(pysubs2.SSAEvent(
            start=pysubs2.make_time(s=r.at), end=pysubs2.make_time(s=r.end), style="Blackout", layer=20,
            text=f"{{\\pos({width // 2},{round(height * 0.44)})\\fs{size}\\fscx128\\fscy128\\t(0,110,\\fscx100\\fscy100)\\t(110,900,\\fscx106\\fscy106)}}{r.word}"))
    subs.save(str(ass_path), encoding="utf-8")
    return ass_path


def report(plan) -> dict:
    """For the clip's details."""
    return {"moments": plan.moments_used, "memes": plan.memes_used, "scenes": plan.scenes_used, "background": plan.background_used or None,
            "decoration": plan.decoration if plan.decoration in decoration.AIR else None, "frame": plan.frame if plan.frame in decoration.FRAMES else None}
