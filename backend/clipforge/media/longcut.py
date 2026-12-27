"""Long results (0.9.0): a video of many minutes edited like a clip, in parts that are joined without a seam.

One FFmpeg run over ten minutes with a hundred cuts holds a decoder per cut. Here the edit is made in parts of about a minute
and a half, each with its own few cuts, so the memory stays that of a short clip. The picture of the parts is copied
together; the sound is kept as plain samples, joined, and levelled once over the whole.
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path

from . import ffmpeg_tools
from .render import RATIOS, EditPlan, render

#: Longer than this is made in parts, of about this length.
LONG_S, PART_S = 200.0, 95.0
#: The longest result.
MOST_S = 1200.0


def groups(keep: list[tuple[float, float]], words: list[dict], part_s: float = PART_S) -> list[list[tuple[float, float]]]:
    """The kept stretches in parts of about ``part_s``; a stretch that is too long is parted in a pause between words."""
    pieces: list[tuple[float, float]] = []
    for a, b in keep:
        while b - a > part_s * 1.35:
            near = [(w1["end"], w2["start"]) for w1, w2 in zip(words, words[1:], strict=False) if a + 0.6 * part_s < w1["end"] and w2["start"] < a + 1.3 * part_s]
            cut = max(near, key=lambda g: (g[1] - g[0]) - 0.004 * abs((g[0] + g[1]) / 2 - a - part_s), default=(a + part_s, a + part_s))
            m = round((cut[0] + cut[1]) / 2, 3)
            pieces.append((a, m))
            a = m
        pieces.append((a, b))
    out: list[list[tuple[float, float]]] = [[]]
    length = 0.0
    for a, b in pieces:
        if out[-1] and length + (b - a) > part_s * 1.35:
            out.append([])
            length = 0.0
        out[-1].append((a, b))
        length += b - a
    if len(out) > 1 and sum(b - a for a, b in out[-1]) < 8.0:
        last = out.pop()
        out[-1] += last
    return out


def part_of(plan: EditPlan, keep: list[tuple[float, float]], at: float, *, first: bool, last: bool) -> EditPlan:
    """The plan of one part, which begins ``at`` seconds into the finished video."""
    p = copy.deepcopy(plan)
    p.keep, p.clip_start, p.clip_end = list(keep), min(a for a, _ in keep), max(b for _, b in keep)
    long = sum(b - a for a, b in keep)
    inside = lambda a, b: a < long + at and b > at  # noqa: E731
    p.overlays = [{**o, "start": float(o["start"]) - at} for o in plan.overlays if at <= float(o["start"]) < at + long - 0.5]
    p.zoom_windows = [[max(0.0, a - at), min(long, b - at)] for a, b in plan.zoom_windows if inside(a, b)]
    p.motion = [{**m, "start": max(0.0, float(m["start"]) - at), "end": min(long, float(m["end"]) - at)} for m in plan.motion if inside(float(m["start"]), float(m["end"]))]
    p.broll = [{**b, "start": float(b["start"]) - at, "end": float(b["end"]) - at} for b in plan.broll if float(b["start"]) >= at and float(b["end"]) <= at + long]
    p.names = [{**n, "at": max(0.0, float(n.get("at") or 0) - at)} for n in plan.names if at <= float(n.get("at") or 0) < at + long]
    p.beeps = [(max(0.0, a - at), min(long, b - at)) for a, b in plan.beeps if inside(a, b)]
    p.spoken_words = [{**w, "start": w["start"] - at, "end": w["end"] - at} for w in plan.spoken_words if at <= w["start"] < at + long]
    p.adverts = [{**a, "at": float(a["at"]) - at} for a in plan.adverts if at <= float(a["at"]) < at + long]
    p.hook_text = plan.hook_text if first else None
    p.fade_in, p.fade_out = plan.fade_in and first, plan.fade_out and last
    p.music, p.progress_bar, p.plain_sound = None, False, True
    p.notes = []
    return p


def render_long(mezzanine: Path, plan: EditPlan, words: list[dict], out_path: Path, work_dir: Path, *, has_video: bool, has_audio: bool = True,
                transcript=None, on_progress=None, cancelled=None, still_at: float | None = None, still_path: Path | None = None) -> dict:
    """Like :func:`.render.render`, for any length."""
    if sum(b - a for a, b in plan.keep) <= LONG_S or plan.voice_track:
        return render(mezzanine, plan, words, out_path, work_dir, has_video=has_video, has_audio=has_audio, transcript=transcript,
                      on_progress=on_progress, cancelled=cancelled, still_at=still_at, still_path=still_path)
    parts = groups(plan.keep, words)
    work = work_dir / f"{out_path.stem}_parts"
    work.mkdir(parents=True, exist_ok=True)
    files, made, at = [], [], 0.0
    total = sum(b - a for a, b in plan.keep)
    for n, keep in enumerate(parts):
        sub = part_of(plan, keep, at, first=n == 0, last=n == len(parts) - 1)
        long = sum(b - a for a, b in keep)
        want = still_at is not None and at <= still_at < at + long
        file = work / f"part{n:03d}.mkv"
        done, share = at / total, long / total
        decisions = render(mezzanine, sub, words, file, work, has_video=has_video, has_audio=has_audio, transcript=transcript, cancelled=cancelled,
                           on_progress=(lambda f, d=done, s=share: on_progress(0.96 * (d + s * f))) if on_progress else None,
                           still_at=still_at - at if want else None, still_path=still_path if want else None)
        length = ffmpeg_tools.probe(file).duration_s
        for w in decisions["words"]:
            w["start"], w["end"] = round(w["start"] + at, 3), round(w["end"] + at, 3)
        made.append((decisions, at))
        plan.notes += [x for x in sub.notes if x not in plan.notes]
        shutil.rmtree(work / file.stem, ignore_errors=True)
        files.append(file)
        at += length
    listing = work / "parts.txt"
    listing.write_text("".join(f"file '{f.name}'\n" for f in files), encoding="utf-8")
    args = ["-f", "concat", "-safe", "0", "-i", str(listing)]
    chain = "[0:a]"
    graph = ""
    if plan.music and Path(plan.music).exists() and has_audio:
        args += ["-stream_loop", "-1", "-i", plan.music]
        graph = (f"[0:a]asplit=2[s1][s2];[1:a]aformat=sample_rates=48000:channel_layouts=stereo,volume={plan.music_db}dB,atrim=0:{at:.3f}[m];"
                 "[m][s1]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[d];[s2][d]amix=inputs=2:normalize=0:duration=first[x];")
        chain = "[x]"
    graph += f"{chain}loudnorm=I={plan.loudness_lufs}:TP=-1.5:LRA=11,aresample=48000,aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo[a]"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg_tools.run([*args, "-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
                      "-movflags", "+faststart", str(out_path)], duration_s=at, cancelled=cancelled)
    shutil.rmtree(work, ignore_errors=True)
    if on_progress:
        on_progress(1.0)
    whole = dict(made[0][0])
    whole["words"] = [w for d, _ in made for w in d["words"]]
    whole["kept_intervals"] = plan.keep
    whole["output_size"] = list(RATIOS[plan.aspect])
    whole["notes"] = [*plan.notes, f"made in {len(parts)} parts and joined"]
    whole["music"] = bool(plan.music)
    whole["parts"] = len(parts)
    whole["still"] = str(still_path) if still_path is not None and Path(still_path).exists() else None
    for name in ("sound_effects", "icons", "animations", "names", "motion"):
        whole[name] = [{**x, **({"at": round(float(x["at"]) + t, 3)} if "at" in x else {})} for d, t in made for x in (d.get(name) or []) if isinstance(x, dict)]
    return whole
