"""``media.result`` (0.9.0): all of a video in parts, a summary, a trailer, one clip out of several videos, the whole recording.
The choosing is in services/results.py; the clips it makes go through ``media.render`` like every other clip."""

from __future__ import annotations

import json
import logging
import shutil
import uuid
from pathlib import Path

from sqlalchemy import select

from ..config import get_settings
from ..db.base import session_scope, utcnow
from ..db.models import Analysis, Project, Source, Transcript
from ..jobs.registry import JobContext, PermanentError, handler
from ..media import analysis, ffmpeg_tools, hardware
from ..services import results
from ..services.clip_edits import EditError
from .media_jobs import (
    _asset,
    _commit,
    _local,
    _need_disk,
    _source_paths,
    _writable,
    analyze_source,
    load_words,
    spoken_language,
)

log = logging.getLogger(__name__)


@handler("media.result", queue="media")
def result_job(ctx: JobContext) -> dict:
    kind, options = ctx.payload["kind"], dict(ctx.payload.get("options") or {})
    project_id = uuid.UUID(ctx.payload["project_id"])
    try:
        return _make(ctx, project_id, kind, options)
    except (results.ResultError, EditError) as exc:
        _failed(project_id, kind, str(exc))
        raise PermanentError(str(exc), code=exc.code, label="Not made") from exc


def _failed(project_id: uuid.UUID, kind: str, why: str) -> None:
    if kind != "mix":
        return
    with session_scope() as db:
        project = db.get(Project, project_id)
        if project is not None:
            project.status, project.status_label = "failed", "Not made"
            project.errors = [*(project.errors or []), {"stage": "mix", "message": why}]


def _make(ctx: JobContext, project_id: uuid.UUID, kind: str, options: dict) -> dict:
    ctx.progress(0.02, label=results.LABELS[kind], stage="choose")
    if ctx.checkpoint.get("clips"):  # started again after a stop: the clips are there already
        return {"clips": ctx.checkpoint["clips"]}
    adjust = results.adjust_for(kind, options)
    seconds = float(options["seconds"]) if options.get("seconds") else None
    made: list[str] = []
    if kind == "mix":
        stretches = [(uuid.UUID(s), float(a), float(b)) for s, a, b in options["stretches"]]
        source_id = assemble(ctx, stretches, title=options.get("title") or "Mix", project_id=project_id)
        with session_scope() as db:
            project = db.get(Project, project_id)
            project.source_id, project.status, project.status_label = source_id, "ready", "Ready"
            length = _length(source_id)
            clip, _ = results.put_clip(db, project, source_id, [(0.0, length)], kind="mix", adjust=adjust, title=options.get("title") or "",
                                       reasons=[f"{len(stretches)} pieces of {len({s for s, *_ in stretches})} video(s)"], user_id=project.user_id, most_s=results.WHOLE_MAX_S)
            made.append(str(clip.id))
        ctx.save_checkpoint(clips=made)
        return {"clips": made}
    with session_scope() as db:
        project = db.get(Project, project_id)
        source_id, user_id = project.source_id, ctx.user_id or project.user_id
    length = _length(source_id)
    if kind == "whole":
        a, b = float(options.get("start_s") or 0.0), min(length, float(options.get("end_s") or length))
        if b - a > results.WHOLE_MAX_S:
            raise results.ResultError(f"The video is {(b - a) / 60:.0f} minutes long. Up to {results.WHOLE_MAX_S / 60:.0f} minutes can be edited as one; mark the piece you want.", code="range")
        with session_scope() as db:
            clip, _ = results.put_clip(db, db.get(Project, project_id), source_id, [(a, b)], kind="whole", adjust=adjust, reasons=["the whole recording, edited"],
                                       user_id=user_id, most_s=results.WHOLE_MAX_S)
            made.append(str(clip.id))
        ctx.save_checkpoint(clips=made)
        return {"clips": made}
    words, analyses = results.words_and_analyses(source_id)
    if kind == "parts":
        from ..editorial.service import load_chapters

        parts = results.cut_parts(words, length, count=options.get("count"), seconds=seconds, chapters=load_chapters(source_id),
                                  start=float(options.get("start_s") or 0.0), end=options.get("end_s"))
        language = spoken_language(source_id, "auto")
        group = uuid.uuid4().hex[:12]
        adjust.setdefault("hook_text", "")  # a part begins where the last one ended: no opening line out of its first words
        with session_scope() as db:
            project = db.get(Project, project_id)
            for n, (a, b) in enumerate(parts, 1):
                label = results.part_label(n, len(parts), language)
                clip, _ = results.put_clip(db, project, source_id, [(a, b)], kind="part", adjust={**adjust, **({"label": label} if options.get("label", True) else {})},
                                           reasons=[f"part {n} of {len(parts)}"], user_id=user_id,
                                           info={"n": n, "of": len(parts), "group": group, "label": label, **({"from": options["post_from"]} if options.get("post_from") else {})})
                made.append(str(clip.id))
        ctx.save_checkpoint(clips=made)
        return {"clips": made}
    seconds = seconds or (90.0 if kind == "summary" else 30.0)
    ctx.progress(0.1, label=results.LABELS[kind], message="Choosing what matters most" if kind == "summary" else "Choosing the strongest lines")
    choose = results.choose_summary if kind == "summary" else results.choose_trailer
    choice = choose(words, analyses, seconds, job_id=ctx.job_id, project_id=project_id, ai=True)
    span = max(b for _, b in choice.stretches) - min(a for a, _ in choice.stretches)
    stretches = choice.stretches
    if span > results.NEAR_S:
        source_id = assemble(ctx, [(source_id, a, b) for a, b in choice.stretches], title=kind.title(), project_id=project_id)
        stretches = joined_at(source_id)
    with session_scope() as db:
        clip, _ = results.put_clip(db, db.get(Project, project_id), source_id, stretches, kind=kind, adjust=adjust, reasons=choice.reasons, user_id=user_id)
        made.append(str(clip.id))
    ctx.save_checkpoint(clips=made)
    return {"clips": made}


@handler("media.long_kit", queue="media")
def long_kit_job(ctx: JobContext) -> dict:
    """Titles, chapters, tags and thumbnails for the whole video (services/longvideo.py)."""
    from ..services import longvideo

    try:
        return longvideo.make(uuid.UUID(ctx.payload["project_id"]), job_id=ctx.job_id, progress=lambda f, what: ctx.progress(f, label=what, stage="long_kit"))
    except results.ResultError as exc:
        raise PermanentError(str(exc), code=exc.code, label="Not made") from exc


def _length(source_id: uuid.UUID) -> float:
    return float(_source_paths(source_id)["duration"])


def joined_at(source_id: uuid.UUID) -> list[tuple[float, float]]:
    """The stretches an assembled video is made of, on its own clock."""
    with session_scope() as db:
        return [(p["at"], p["at"] + p["seconds"]) for p in (db.get(Source, source_id).source_metadata or {}).get("parts") or []]


def assemble(ctx: JobContext, stretches: list[tuple[uuid.UUID, float, float]], *, title: str, project_id: uuid.UUID) -> uuid.UUID:
    """One short video out of stretches of one or several, with its words, prepared like a downloaded one."""
    paths = {s: _source_paths(s) for s in dict.fromkeys(s for s, *_ in stretches)}
    pictures = [paths[s] for s, *_ in stretches if paths[s]["has_video"]]
    first = ffmpeg_tools.probe(pictures[0]["mezzanine"]) if pictures else None
    settings = get_settings()
    total = sum(b - a for _, a, b in stretches)
    _need_disk(settings.work_dir, 0.5 + total / 60 * 0.12, "putting the pieces together")
    work = settings.work_dir / "assemble" / str(ctx.job_id)
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        parts, words, at = [], [], 0.0
        for n, (source_id, a, b) in enumerate(stretches):
            ctx.check()
            ctx.progress(0.12 + 0.6 * at / max(1.0, total), label="Putting the pieces together", stage="assemble", message=f"Piece {n + 1} of {len(stretches)}")
            a, b = max(0.0, a), min(b, paths[source_id]["duration"])
            piece = work / f"p{n:03d}.mkv"
            _piece(paths[source_id], a, b, piece, first, cancelled=ctx.cancelled)
            seconds = ffmpeg_tools.probe(piece).duration_s
            for w in load_words(source_id, clean="off"):
                if a - 0.05 <= (w["start"] + w["end"]) / 2 < b:
                    words.append({**w, "start": round(max(at, at + w["start"] - a), 3), "end": round(min(at + seconds, at + w["end"] - a), 3)})
            parts.append({"file": piece, "source_id": str(source_id), "from": round(a, 3), "at": round(at, 3), "seconds": round(seconds, 3)})
            at += seconds
        listing = work / "parts.txt"
        listing.write_text("".join(f"file '{p['file'].name}'\n" for p in parts), encoding="utf-8")
        new_id = uuid.uuid4()
        base = f"sources/{new_id}"
        mez_key, asr_key, proxy_key = f"{base}/mezzanine.{'mp4' if first else 'm4a'}", f"{base}/asr.wav", f"{base}/proxy.mp4" if first else None
        mez = _writable(mez_key)
        ffmpeg_tools.run(["-f", "concat", "-safe", "0", "-i", str(listing), *(["-c:v", "copy"] if first else ["-vn"]), "-c:a", "aac", "-b:a", "256k", "-ar", "48000",
                          "-movflags", "+faststart", str(mez)], duration_s=at, cancelled=ctx.cancelled)
        info = ffmpeg_tools.probe(mez)
        ctx.progress(0.76, label="Putting the pieces together", stage="assemble")
        ffmpeg_tools.extract_asr_audio(mez, _writable(asr_key), info.duration_s, cancelled=ctx.cancelled)
        if proxy_key:
            ffmpeg_tools.make_proxy(mez, _writable(proxy_key), info.duration_s, cancelled=ctx.cancelled)
            _commit(proxy_key, _writable(proxy_key))
        _commit(mez_key, mez)
        _commit(asr_key, _writable(asr_key))
        words_key = f"{base}/words.json"
        _writable(words_key).write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
        _commit(words_key, _writable(words_key))
        language = spoken_language(stretches[0][0], "auto")
        profile = analysis.audio_profile(_local(asr_key))
        with session_scope() as db:
            theirs = [db.get(Source, s) for s in paths]
            db.add(Source(id=new_id, platform="assembled", source_type="file", external_id=str(new_id), access_status="ACCESSIBLE_PUBLIC", media_status="available", transcript_status="available",
                          normalized_url=theirs[0].normalized_url if len(theirs) == 1 else None,
                          access_detail={"owned": all(results.owned(s) for s in theirs)}, last_resolved_at=utcnow(),
                          source_metadata={"title": title, "parts": [{k: v for k, v in p.items() if k != "file"} for p in parts],
                                           "from": [{"title": (s.source_metadata or {}).get("title"), "url": s.normalized_url} for s in theirs]}))
            db.flush()
            db.add(Transcript(source_id=new_id, origin="asr", engine="assembled", status="completed", word_level=True, language=None if language == "auto" else language, storage_key=words_key))
            _asset(db, kind="mezzanine", key=mez_key, source_id=new_id, project_id=project_id, mime="video/mp4" if first else "audio/mp4", path=mez, duration_s=info.duration_s,
                   width=info.width, height=info.height, info={"probe": info.to_dict(), "prepared_by": "assembled"})
            _asset(db, kind="asr_audio", key=asr_key, source_id=new_id, project_id=project_id, mime="audio/wav", path=_local(asr_key), duration_s=info.duration_s)
            if proxy_key:
                _asset(db, kind="proxy", key=proxy_key, source_id=new_id, project_id=project_id, mime="video/mp4", path=_local(proxy_key))
            db.add(Analysis(source_id=new_id, kind="audio_profile", version="1", data=profile))
        ctx.progress(0.85, label="Looking at it", stage="assemble")
        analyze_source(ctx, new_id, has_video=bool(first), quiet=True)
        return new_id
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _piece(source: dict, a: float, b: float, out: Path, first, *, cancelled=None) -> None:
    """One stretch in the size, the speed and the sound of the first."""
    seconds = b - a
    inputs = ["-ss", f"{a:.4f}", "-t", f"{seconds + 0.25:.4f}", "-i", str(source["mezzanine"])]
    sound = f"[0:a]atrim=end={seconds:.4f},asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=s16:channel_layouts=stereo,afade=t=in:d=0.01,afade=t=out:st={max(0.0, seconds - 0.012):.4f}:d=0.012[a]"
    if first is None:
        ffmpeg_tools.run([*inputs, "-filter_complex", sound, "-map", "[a]", "-c:a", "pcm_s16le", str(out)], duration_s=seconds, cancelled=cancelled)
        return
    w, h, fps = first.width // 2 * 2, first.height // 2 * 2, min(60.0, first.fps or 30.0)
    if source["has_video"]:
        info = ffmpeg_tools.probe(source["mezzanine"])
        like = abs(info.width / max(1, info.height) - w / h) < 0.03
        picture = f"[0:v]fps={fps:.4f},setpts=PTS-STARTPTS"
        if like:
            graph = f"{picture},scale={w}:{h}:flags=lanczos,setsar=1,format=yuv420p[v]"
        else:  # another shape: whole, over a blurred copy of itself
            graph = (f"{picture},split=2[x][y];[x]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},boxblur=20:2[bg];"
                     f"[y]scale={w}:{h}:force_original_aspect_ratio=decrease:flags=lanczos[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]")
    else:
        graph = f"color=c=0x101820:s={w}x{h}:r={fps:.4f}:d={seconds:.3f},format=yuv420p[v]"
    frames = max(1, round(seconds * fps))
    hardware.run_encode(lambda video: [*inputs, "-filter_complex", f"{graph};{sound}", "-map", "[v]", "-map", "[a]", *video, "-r", f"{fps:.4f}", "-g", str(round(fps * 2)), "-frames:v", str(frames),
                                       "-c:a", "pcm_s16le", str(out)],
                        run=ffmpeg_tools.run, kind="mezzanine", duration_s=seconds, cancelled=cancelled)


def after_render(db, clip) -> None:
    """A finished part takes its day when the whole series is planned (called at the end of its render)."""
    result = (clip.features or {}).get("result") or {}
    if result.get("kind") != "part" or not result.get("from"):
        return
    from datetime import datetime, timedelta

    from ..db.models import OutputPackage
    from ..publishing import schedule

    at = datetime.fromisoformat(result["from"]) + timedelta(days=int(result["n"]) - 1)
    for package in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id, OutputPackage.status == "ready")).scalars():
        try:
            schedule.schedule(db, package, at)
        except schedule.ScheduleError as exc:
            log.info("Part %s was not planned: %s", result.get("n"), exc)
