"""Build the visual plan for one render: B-roll first (it owns its windows), then split-screen,
then motion effects and pacing. Everything is mapped onto the OUTPUT timeline of the edit plan
(after pauses were cut and segments reordered)."""

from __future__ import annotations

import itertools
import logging
import statistics

import numpy as np

from . import broll as vbroll
from . import motion as vmotion
from . import split as vsplit
from .contracts import BrollPlacement, VisualPlan

log = logging.getLogger(__name__)

#: 0.8.6: a split screen for the whole clip shows at least this share of the faces, or every shot gets its own framing
HELD = 0.88


# ------------------------------------------------------------------ timeline mapping
def output_spans(keep: list[tuple[float, float]]) -> list[tuple[float, float, float, float]]:
    """(out_start, out_end, src_start, src_end) for every kept interval, in play order."""
    spans, t = [], 0.0
    for a, b in keep:
        spans.append((t, t + (b - a), a, b))
        t += b - a
    return spans


def output_cuts(keep: list[tuple[float, float]]) -> list[float]:
    """Output times where the picture jumps (the next interval does not continue the previous)."""
    spans = output_spans(keep)
    return [round(s1[0], 3) for s0, s1 in itertools.pairwise(spans) if abs(s1[2] - s0[3]) > 0.05]


def to_source(keep: list[tuple[float, float]], t_out: float) -> float:
    for o0, o1, s0, _s1 in output_spans(keep):
        if o0 <= t_out <= o1:
            return s0 + (t_out - o0)
    return keep[-1][1] if keep else 0.0


def to_output(keep: list[tuple[float, float]], t_src: float) -> float | None:
    for o0, _o1, s0, s1 in output_spans(keep):
        if s0 <= t_src <= s1:
            return o0 + (t_src - s0)
    return None


def output_roles(segments: list[dict] | None, keep: list[tuple[float, float]]) -> list[vmotion.RoleSpan]:
    """Editorial roles (source segments) as output-timeline spans."""
    if not segments:
        return []
    spans: list[vmotion.RoleSpan] = []
    for o0, o1, s0, s1 in output_spans(keep):
        seg = next((g for g in segments if s0 >= float(g["start_s"]) - 0.02 and s1 <= float(g["end_s"]) + 0.02), None)
        if seg is None:
            continue
        if spans and spans[-1].role == seg["role"] and abs(spans[-1].end - o0) < 0.01:
            spans[-1].end = o1
        else:
            spans.append(vmotion.RoleSpan(seg["role"], o0, o1, seg.get("text", "")))
    return spans


# ------------------------------------------------------------------ signals
def _focus_fn(visual: list[dict], keep: list[tuple[float, float]]):
    def focus(a: float, b: float) -> float:
        s0, s1 = to_source(keep, a), to_source(keep, b)
        ys = []
        for v in visual:
            if min(s0, s1) - 0.5 <= v.get("t", -1) <= max(s0, s1) + 0.5 and v.get("faces"):
                ys.append(max(v["faces"], key=lambda f: f.get("area", 0))["cy"])
        return statistics.median(ys) if ys else 0.42
    return focus


def _energy_fn(profile: dict, keep: list[tuple[float, float]]):
    levels = np.asarray(profile.get("levels_db") or [], dtype=np.float32)
    window = float(profile.get("window_s") or 0.5)
    voiced = levels[levels > np.percentile(levels, 15)] if levels.size > 4 else levels
    mean = float(voiced.mean()) if voiced.size else 0.0
    std = float(voiced.std()) if voiced.size > 1 else 0.0
    std = std if np.isfinite(std) and std > 0 else 1.0

    def energy(a: float, b: float) -> float:
        if not levels.size:
            return 0.0
        s0, s1 = to_source(keep, a), to_source(keep, b)
        seg = levels[int(min(s0, s1) / window):max(int(min(s0, s1) / window) + 1, int(max(s0, s1) / window))]
        return (float(seg.mean()) - mean) / std if seg.size else 0.0
    return energy


# ------------------------------------------------------------------ entry point
def build(plan, words: list[dict], analyses: dict, cfg, *, segments: list[dict] | None = None,
          src_size: tuple[int, int] | None = None, library: list[vbroll.LibraryClip] | None = None,
          has_video: bool = True, request: dict | None = None, video=None) -> VisualPlan:
    """``plan`` is the media.render.EditPlan (keep, aspect, zoom_windows …); ``cfg`` the visual
    settings; ``request`` may switch features on/off for one project ({"motion", "split", "broll"})."""
    from ..media.render import remap_words

    out = VisualPlan()
    if not has_video:
        out.notes.append("audio-only source: no visual effects")
        return out
    want = {"motion": cfg.motion_effects or getattr(cfg, "camera_drift", False), "pacing": cfg.pacing, "split": cfg.split_screen == "auto",
               "broll": cfg.broll, **{k: bool(v) for k, v in (request or {}).items() if k in ("motion", "pacing", "split", "broll")}}
    keep = list(plan.keep)
    duration = sum(b - a for a, b in keep)
    out_words = [{"text": w.text, "start": w.start, "end": w.end} for w in remap_words(words, keep)]
    roles = output_roles(segments, keep)
    visual = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
    scenes = analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else []

    # B-roll
    if want["broll"]:
        if library:
            from ..providers.embeddings import get_embedder

            role_at = (lambda t: next((r.role for r in roles if r.start <= t < r.end), None)) if roles else None
            placements, suggestions, notes = vbroll.plan(
                out_words, duration, library, role_at=role_at, embedder=get_embedder(), max_share=cfg.broll_max_share,
                min_match=cfg.broll_min_match, suggest=cfg.broll_prompts)
            out.broll, out.broll_suggestions = placements, suggestions
            out.notes += notes
        else:
            out.notes.append("B-roll is on but the media library has no rights-confirmed B-roll clips")
            if cfg.broll_prompts:
                _p, out.broll_suggestions, _n = vbroll.plan(out_words, duration, [], suggest=True)

    # Split-screen (9:16 only)
    if want["split"] and plan.aspect == "9:16" and src_size and video is not None:
        from ..media import machine

        faces = vsplit.sample_faces(video, keep, max_samples=machine.profile().face_samples)
        layout, why = vsplit.detect(faces, keep, *src_size)
        if layout is not None and keep and vsplit.inset_box(video, keep[0][0], keep[-1][1]) is not None:
            layout, why = None, "a facecam inset over the video (a reaction): kept as one picture"
            out.picture_in_picture = True
        if layout is not None and getattr(plan, "group_framing", False) and (share := vsplit.held(layout, faces, keep, *src_size)) < HELD:
            layout, why = None, f"two fixed boxes would show only {share:.0%} of the faces: each shot is framed for the people in it"
        out.layout = layout
        if layout is None and vsplit.picture_in_picture(faces, keep):
            out.picture_in_picture = True
            out.notes.append("reaction layout (a facecam over a video): the frame is kept whole as one picture")
        if layout is not None and getattr(cfg, "split_follow", False):
            from . import speakers

            try:
                out.notes.append(speakers.follow(video, layout, keep, src_size, words))
            except Exception as exc:  # noqa: BLE001 - both people simply stay on screen
                log.warning("Following the speaker failed: %s", exc)
        out.notes.append(f"split-screen: {why}" if layout else f"no split-screen: {why}")

    # Motion and pacing
    if want["motion"] or want["pacing"]:
        if out.layout is not None:
            out.notes.append("motion effects are off in the split-screen layout (zooming two stacked shots looks wrong)")
        elif not vmotion.eased_zoom_supported():
            out.notes.append("this FFmpeg cannot animate zooms per frame: motion effects skipped")
        else:
            scene_out = [t for t in (to_output(keep, s["start"]) for s in scenes if isinstance(s, dict)) if t]
            blocked = [(float(a), float(b)) for a, b in plan.zoom_windows] + [(p.start, p.end) for p in out.broll]
            existing = [t for a, b in plan.zoom_windows for t in (a, b)] + scene_out
            inputs = vmotion.MotionInputs(duration=duration, words=out_words, cuts=output_cuts(keep), roles=roles,
                                          existing_changes=existing, blocked=blocked,
                                          focus_y=_focus_fn(visual, keep),
                                          energy=_energy_fn(analyses.get("audio_profile") or {}, keep))
            effects, report = vmotion.plan(inputs, intensity=cfg.motion_intensity, pacing=want["pacing"],
                                           role_effects=cfg.motion_effects, drift=getattr(cfg, "camera_drift", False))
            out.motion, out.pacing = effects, report
    return out


def apply(plan, visual: VisualPlan) -> None:
    """Copy the visual plan into the edit plan the renderer reads."""
    plan.motion = [e.model_dump() for e in visual.motion]
    plan.layout = visual.layout.model_dump() if visual.layout else None
    plan.picture_in_picture = bool(visual.picture_in_picture)
    plan.broll = [p.model_dump() for p in visual.broll]


def placements_with_paths(placements: list[BrollPlacement], library: list[vbroll.LibraryClip]) -> list[BrollPlacement]:
    paths = {c.id: c.path for c in library}
    return [p.model_copy(update={"path": paths.get(p.library_item_id, p.path)}) for p in placements]
