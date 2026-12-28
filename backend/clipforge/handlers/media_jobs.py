"""Specialist media jobs.

``source.acquire`` runs on the ``default`` queue (it may need OAuth tokens).
Everything that opens untrusted media — including ``source.download``, which
fetches public videos with yt-dlp — runs on the ``media`` queue, whose workers
have no master key. Every job reuses earlier results for the same source
(content-addressed) instead of recomputing them.
"""

from __future__ import annotations

import json
import logging
import shutil
import uuid
from pathlib import Path

from sqlalchemy import select
from sqlalchemy import text as sql

from ..config import get_settings
from ..db.base import session_scope, utcnow
from ..db.models import (
    Analysis,
    Clip,
    LibraryItem,
    MediaAsset,
    Project,
    Render,
    Source,
    Transcript,
    TranscriptChunk,
)
from ..ingestion import acquire as acq
from ..jobs.registry import JobContext, PermanentError, RetryableError, handler
from ..media import (
    analysis,
    ffmpeg_tools,
    longcut,
    machine,
    own_fonts,
    render,
    speech,
    subtitles,
    thumbnails,
    transcription,
    wordcare,
)
from ..services import adverts, app_settings, brands
from ..storage import asset_present, get_storage

log = logging.getLogger(__name__)


def _local(key: str) -> Path:
    return get_storage().local_path(key)


def _writable(key: str) -> Path:
    storage = get_storage()
    return storage.path_for_write(key) if hasattr(storage, "path_for_write") else storage.cache.path_for_write(key)


def _commit(key: str, path: Path) -> int:
    return get_storage().put_file(path, key)


def _own_copy(project_id, clip_id, rank: int) -> None:
    """0.10.0: the finished clip under its title in the owner's folder, when one is chosen (Settings, Storage)."""
    from ..db.models import Project
    from ..publishing import by_hand
    from ..storage import places

    try:
        data_dir = get_settings().data_dir
        if not places.load(data_dir).copies:
            return
        with session_scope() as db:
            clip, project = db.get(Clip, clip_id), db.get(Project, project_id)
            renders = db.execute(select(Render).where(Render.clip_id == clip_id, Render.status == "done")
                                 .order_by(Render.created_at.desc())).scalars().all()
            newest: dict[str, str] = {}
            for row in renders:
                asset = db.get(MediaAsset, row.video_asset_id) if row.video_asset_id else None
                if asset is not None:
                    newest.setdefault(row.aspect, asset.storage_key)
            title, group = clip.title or "", by_hand.filename(project.title or "Video").removesuffix(".mp4") if project else ""
        for aspect, key in newest.items():
            name = by_hand.filename(title, rank)
            if len(newest) > 1:
                name = f"{name.removesuffix('.mp4')} {aspect.replace(':', 'x')}.mp4"
            places.put_copy(data_dir, _local(key), group=group, name=name)
    except Exception as exc:  # noqa: BLE001 - the clip itself is safe; only the extra copy is missing
        log.warning("Could not put the clip into your own folder: %s", exc)


def _asset(db, *, kind: str, key: str, source_id=None, project_id=None, mime: str, path: Path, **info) -> MediaAsset:
    asset = MediaAsset(kind=kind, storage_key=key, source_id=source_id, project_id=project_id, mime=mime,
                       size_bytes=path.stat().st_size, info=info.pop("info", {}), **info)
    db.add(asset)
    db.flush()
    return asset


# ------------------------------------------------------------------- acquire
@handler("source.acquire", queue="default", needs_secrets=True)
def acquire_job(ctx: JobContext) -> dict:
    ctx.progress(0.1, label="Fetching available source data", stage="acquire")
    with session_scope() as db:
        source = db.get(Source, uuid.UUID(ctx.payload["source_id"]))
        try:
            result = acq.acquire(db, source, ctx.payload["access"],
                                 on_progress=lambda f, detail: ctx.progress(0.1 + 0.85 * f, label="Downloading video",
                                                                            detail=detail))
        except acq.AcquisitionError as exc:
            if exc.retryable:
                raise RetryableError(str(exc)) from exc
            raise PermanentError(str(exc), code="acquire", details={"state": exc.state}) from exc
    return result


# ------------------------------------------------------------------ download
@handler("source.download", queue="media")
def download_job(ctx: JobContext) -> dict:
    """A public YouTube/Instagram video, fetched with yt-dlp (see ingestion/public_download.py)."""
    from ..ingestion import public_download
    from ..storage import sha256_file

    source_id = uuid.UUID(ctx.payload["source_id"])
    url = ctx.payload["url"]
    with session_scope() as db:
        source = db.get(Source, source_id)
        if source.media_asset_id and source.media_status == "available" and \
                asset_present(db.get(MediaAsset, source.media_asset_id)):
            ctx.event("Reusing the video downloaded earlier", stage="acquire")
            return {"media_asset_id": str(source.media_asset_id), "method": "public_download", "reused": True}
    settings = get_settings()
    work = settings.work_dir / "download" / str(source_id)
    shutil.rmtree(work, ignore_errors=True)
    _need_disk(work, 2.0, "downloading the video")
    ctx.progress(0.02, label="Downloading video", stage="acquire")
    try:
        result = public_download.download(
            url, work, max_bytes=settings.max_download_mb * 1024 * 1024,
            max_seconds=settings.max_source_duration_hours * 3600, cache_dir=settings.data_dir / "cache" / "yt-dlp",
            on_progress=lambda f, _label, detail=None: ctx.progress(0.02 + 0.93 * f, label="Downloading video",
                                                                    detail=detail),
            cancelled=ctx.cancelled)
    except public_download.DownloadError as exc:
        shutil.rmtree(work, ignore_errors=True)
        if exc.retryable:
            raise RetryableError(str(exc)) from exc
        raise PermanentError(str(exc), code="download", label="Source unavailable",
                             details={"state": exc.state, "detail": exc.detail}) from exc
    ctx.progress(0.96, label="Checking the download", stage="acquire")
    sha = sha256_file(result.path)
    with session_scope() as db:
        source = db.get(Source, source_id)
        asset = acq._store_source_media(
            db, source, result.path, sha=sha, mime="video/mp4" if result.path.suffix == ".mp4" else "application/octet-stream",
            origin={"method": "public_download", "tool": "yt-dlp", "url": url, "extractor": result.info.get("extractor_key"),
                    "license": result.info.get("license")})
        source.source_metadata = {**(source.source_metadata or {}), "download": result.info}
        if result.info.get("title") and not (source.source_metadata or {}).get("title"):
            source.source_metadata = {**source.source_metadata, "title": result.info["title"]}
        asset_id = asset.id
    shutil.rmtree(work, ignore_errors=True)
    return {"media_asset_id": str(asset_id), "method": "public_download", "license": result.info.get("license"),
            "title": result.info.get("title"), "duration": result.info.get("duration")}


# ------------------------------------------------------------------- prepare
@handler("media.prepare", queue="media")
def prepare_job(ctx: JobContext) -> dict:
    source_id = uuid.UUID(ctx.payload["source_id"])
    with session_scope() as db:
        source = db.get(Source, source_id)
        existing = {a.kind: a for a in db.execute(select(MediaAsset).where(
            MediaAsset.source_id == source_id, MediaAsset.kind.in_(("mezzanine", "proxy", "asr_audio")))).scalars()
            if asset_present(a)}  # files removed by storage clean-up are made again
        if "mezzanine" in existing and "asr_audio" in existing:
            mez = existing["mezzanine"]
            ctx.event("Reusing prepared media from an earlier run", stage="prepare")
            return {"mezzanine": mez.storage_key, "proxy": existing.get("proxy").storage_key if existing.get("proxy") else None,
                    "asr": existing["asr_audio"].storage_key, "duration": mez.duration_s, "has_video": bool(mez.width),
                    "has_audio": True, "width": mez.width, "height": mez.height, "reused": True}
        original = db.get(MediaAsset, source.media_asset_id)
        if not asset_present(original):
            raise PermanentError("The original video was removed by storage clean-up (Settings → Data keeps source "
                                 "videos for a set number of days). Upload it or paste its link again.",
                                 code="source_removed", label="Source unavailable")
        original_key = original.storage_key
        original_id = original.id
    ctx.progress(0.05, label="Checking media", stage="prepare")
    src = _local(original_key)
    _need_disk(get_settings().work_dir, src.stat().st_size / machine.GB * 1.5 + 1.0, "preparing the video")
    try:
        info = ffmpeg_tools.probe(src)
        ffmpeg_tools.validate_source(info)
    except ffmpeg_tools.MediaError as exc:
        raise PermanentError(str(exc), code=exc.code, label="Source unavailable") from exc
    voiced = None
    if not info.has_audio:
        # 0.9.0: a video without a sound track was refused. It gets a silent one, and its pictures choose the clip.
        voiced = src = ffmpeg_tools.with_silence(src, get_settings().work_dir / f"silent_{source_id}.mkv", info.duration_s, cancelled=ctx.cancelled)
        info = ffmpeg_tools.probe(src)
        ctx.event("This video has no sound: the clip is chosen by its pictures.", stage="prepare")
    base = f"sources/{source_id}"
    mez_key = f"{base}/mezzanine.{'mp4' if info.has_video else 'm4a'}"
    mez_path = _writable(mez_key)
    ctx.progress(0.1, label="Preparing media", stage="prepare")
    proxy_key = f"{base}/proxy.mp4" if info.has_video else None
    proxy_path = _writable(proxy_key) if proxy_key else None
    asr_key = f"{base}/asr.wav"
    asr_path = _writable(asr_key)
    mez_info, prepared_by = _prepare_copy(ctx, src, info, mez_path, proxy_path, asr_path), "copy"
    if mez_info is None:  # the classic way: re-encode the edit copy, then proxy and speech audio from it
        prepared_by = "encode"
        with session_scope() as db:
            max_short = app_settings.get_section(db, "clips").edit_copy_max
        mez_info = ffmpeg_tools.make_mezzanine(src, mez_path, info, cancelled=ctx.cancelled, max_short=max_short,
                                               on_progress=lambda f: ctx.progress(0.1 + 0.6 * f))
        if mez_info.has_video and proxy_path:
            ffmpeg_tools.make_proxy(mez_path, proxy_path, mez_info.duration_s, cancelled=ctx.cancelled)
        ffmpeg_tools.extract_asr_audio(mez_path, asr_path, mez_info.duration_s, cancelled=ctx.cancelled)
    if voiced is not None:
        voiced.unlink(missing_ok=True)
    _commit(mez_key, mez_path)
    if not mez_info.has_video:
        proxy_key = None
    if proxy_key:
        _commit(proxy_key, proxy_path)
    _commit(asr_key, asr_path)
    profile = analysis.audio_profile(asr_path)
    with session_scope() as db:
        # Made again after a clean-up: the old rows (files gone) are replaced, so exactly one of each remains.
        for stale in db.execute(select(MediaAsset).where(MediaAsset.source_id == source_id,
                                                         MediaAsset.kind.in_(("mezzanine", "proxy", "asr_audio")))).scalars():
            db.delete(stale)
        db.flush()
        _asset(db, kind="mezzanine", key=mez_key, source_id=source_id, mime="video/mp4" if mez_info.has_video else "audio/mp4",
               path=mez_path, duration_s=mez_info.duration_s, width=mez_info.width, height=mez_info.height,
               info={"probe": mez_info.to_dict(), "original_probe": info.to_dict(), "prepared_by": prepared_by})
        if proxy_key:
            _asset(db, kind="proxy", key=proxy_key, source_id=source_id, mime="video/mp4", path=_local(proxy_key))
        _asset(db, kind="asr_audio", key=asr_key, source_id=source_id, mime="audio/wav", path=asr_path,
               duration_s=mez_info.duration_s)
        if not db.execute(select(Analysis.id).where(Analysis.source_id == source_id, Analysis.kind == "audio_profile")).first():
            db.add(Analysis(source_id=source_id, kind="audio_profile", version="1", data=profile))
        original = db.get(MediaAsset, original_id)
        original.info = {**(original.info or {}), "validated": True, "probe": info.to_dict()}
        original.duration_s = info.duration_s
    ctx.progress(1.0, message=f"Prepared {mez_info.duration_s:.0f}s of media"
                 + (" (original picture kept, no re-encode)" if prepared_by == "copy" else ""), stage="prepare")
    return {"mezzanine": mez_key, "proxy": proxy_key, "asr": asr_key, "duration": mez_info.duration_s,
            "has_video": mez_info.has_video, "has_audio": True, "width": mez_info.width, "height": mez_info.height,
            "reused": False, "prepared_by": prepared_by}


def _prepare_copy(ctx: JobContext, src: Path, info, mez_path: Path, proxy_path: Path | None,
                  asr_path: Path):
    """Settings → Clips → "Keep the original picture": copy an edit-ready original instead of
    re-encoding it (media/smart_source.py). ``None`` when the classic way must be used."""
    from ..media import smart_source

    with session_scope() as db:
        clips_cfg = app_settings.get_section(db, "clips")
    if clips_cfg.prepare_mode != "smart":
        return None
    check = smart_source.can_copy(src, info, max_short=clips_cfg.edit_copy_max)
    if not check.ok:
        ctx.event(f"Preparing with a fresh encode: {check.reason}", stage="prepare")
        return None
    try:
        out = smart_source.prepare_copy(src, mez_path, proxy_path, asr_path, info, cancelled=ctx.cancelled,
                                        on_progress=lambda f: ctx.progress(0.1 + 0.8 * f))
    except ffmpeg_tools.MediaError as exc:
        log.info("Copy preparation failed, re-encoding instead: %s", exc)
        ctx.event("The original picture could not be kept as it is, so it is re-encoded", stage="prepare")
        for leftover in (mez_path, proxy_path, asr_path):
            if leftover is not None:
                leftover.unlink(missing_ok=True)
        return None
    ctx.event("Original picture kept as it is (no re-encode): faster, and the Shorts are sharper", stage="prepare")
    return out


# ---------------------------------------------------------------- transcribe
@handler("media.transcribe", queue="media")
def transcribe_job(ctx: JobContext) -> dict:
    source_id = uuid.UUID(ctx.payload["source_id"])
    language = speech.normalize_language(ctx.payload.get("language") or "en")  # "urdu" -> "ur", "" -> "auto"
    with session_scope() as db:
        done = db.execute(select(Transcript).where(Transcript.source_id == source_id, Transcript.status == "completed",
                                                   Transcript.origin == "asr").order_by(Transcript.created_at.desc())).scalars().first()
        if done is not None:
            ctx.event(f"Reusing saved transcript ({done.engine}, {done.word_count} words)", stage="transcribe")
            return {"transcript_id": str(done.id), "engine": done.engine, "words": done.word_count, "reused": True}
    try:
        engine = transcription.select_engine(language)
    except transcription.TranscriptionUnavailable as exc:
        engine = _download_speech_model(ctx, language, exc)
    with session_scope() as db:  # 0.9.0: the owner's names are listened for
        transcription.listen_for(wordcare.hint(app_settings.get_section(db, "words").names))
    try:
        if ctx.payload.get("check_language") and language != "auto":
            language = _spoken_in(ctx, source_id, language, engine)
        return _transcribe(ctx, source_id, language, engine)
    finally:
        transcription.release_models()  # free the model's memory for rendering in this worker


def _spoken_in(ctx: JobContext, source_id: uuid.UUID, language: str, engine) -> str:
    """0.8.3: ``language`` (the one in Settings), or the one really spoken when that is clearly another."""
    if not hasattr(engine, "hear_language"):
        return language
    with session_scope() as db:
        key = db.execute(select(MediaAsset.storage_key).where(MediaAsset.source_id == source_id,
                                                              MediaAsset.kind == "asr_audio")).scalars().first()
    try:
        heard = speech.normalize_language(engine.hear_language(_local(key), language)) if key else language
    except Exception as exc:  # noqa: BLE001 - a check; never a reason to stop
        log.warning("Language check failed: %s", exc)
        return language
    if heard != language:
        ctx.event(f"This video is spoken in {heard.upper()}, not in {language.upper()} (Settings): its words are written in "
                  f"{heard.upper()}.", stage="transcribe")
    return heard


def _download_speech_model(ctx: JobContext, language: str, missing: Exception):
    """No speech model yet (setup could not download one): fetch faster-whisper once, with progress."""
    from ..media import models

    settings = get_settings()
    if not settings.auto_download_speech_model:
        raise PermanentError(f"No speech-recognition engine is available: {missing}. Install a model "
                             "(see docs/INSTALL.md).", code="no_asr_engine")
    errors = []
    for size in dict.fromkeys((settings.faster_whisper_model, settings.faster_whisper_fallback_model)):
        ctx.progress(0.0, label="Downloading the speech model", stage="transcribe",
                     message=f"No speech model is installed yet: downloading faster-whisper {size} (one time)")

        def report(done: int, total: int, size: str = size) -> None:
            if total:
                ctx.progress(min(0.99, done / total), label="Downloading the speech model",
                             message=f"Speech model {size}: {done >> 20} of {total >> 20} MB (one time)")

        try:
            models.install_faster_whisper(size, on_progress=report)
            break
        except models.ModelUnavailable as exc:
            errors.append(str(exc))  # the preferred model failed: the (smaller) fallback is tried next
    else:
        raise RetryableError(f"No speech model is installed and downloading one failed ({'; '.join(errors)}). Check "
                             "the internet connection and press Retry, or run CLIPFORGE setup again.")
    try:
        return transcription.select_engine(language)
    except transcription.TranscriptionUnavailable as exc:
        raise PermanentError(f"No speech-recognition engine is available: {exc}.", code="no_asr_engine") from exc


def _transcribe(ctx: JobContext, source_id: uuid.UUID, language: str, engine) -> dict:
    asr_key = f"sources/{source_id}/asr.wav"
    wav = _local(asr_key)
    with session_scope() as db:
        transcript = db.execute(select(Transcript).where(Transcript.source_id == source_id, Transcript.engine == engine.name,
                                                         Transcript.status == "running")).scalars().first()
        if transcript is None:
            transcript = Transcript(source_id=source_id, origin="asr", engine=engine.name, model=engine.model_label,
                                    language=language, status="running", word_level=True)
            db.add(transcript)
            db.flush()
            for idx, (start, end) in enumerate(transcription.plan_chunks(wav)):
                db.add(TranscriptChunk(transcript_id=transcript.id, idx=idx, start_s=start, end_s=end))
        transcript_id = transcript.id
        chunks = db.execute(select(TranscriptChunk).where(TranscriptChunk.transcript_id == transcript_id)
                            .order_by(TranscriptChunk.idx)).scalars().all()
        plan = [(c.id, c.idx, c.start_s, c.end_s, c.status) for c in chunks]
    total = len(plan)
    ctx.progress(0.0, label="Transcribing", stage="transcribe",
                 message=f"Transcribing with {engine.name} ({total} chunk{'s' if total != 1 else ''})")
    for n, (chunk_id, idx, start, end, status) in enumerate(plan):
        if status == "done":
            continue
        ctx.check()
        try:
            words = engine.transcribe(wav, start, end, language)
        except Exception as exc:
            with session_scope() as db:
                chunk = db.get(TranscriptChunk, chunk_id)
                chunk.status, chunk.attempts, chunk.error = "failed", chunk.attempts + 1, str(exc)[:500]
            raise RetryableError(f"Chunk {idx} failed: {exc}") from exc
        with session_scope() as db:
            chunk = db.get(TranscriptChunk, chunk_id)
            chunk.words = [w.to_dict() for w in words]
            chunk.status = "done"
            chunk.attempts += 1
        ctx.progress((n + 1) / total, message=f"Chunk {idx + 1}/{total} transcribed ({len(words)} words)")
    with session_scope() as db:
        chunks = db.execute(select(TranscriptChunk).where(TranscriptChunk.transcript_id == transcript_id)
                            .order_by(TranscriptChunk.idx)).scalars().all()
        words = [w for c in chunks for w in c.words]
        # Chunks are cut in silences, but drop any duplicate word straddling a boundary.
        deduped: list[dict] = []
        for word in sorted(words, key=lambda w: w["start"]):
            if deduped and word["start"] < deduped[-1]["end"] - 0.05 and word["text"] == deduped[-1]["text"]:
                continue
            deduped.append(word)
        if not engine.punctuated:
            deduped = transcription.restore_punctuation(deduped)
        # Stage 1 speech clean-up: monotonic timestamps, no repetition loops or isolated
        # silence hallucinations, fillers tagged (never removed here).
        detected = dict(getattr(engine, "last_detection", {}) or {})
        resolved_language = language if language and language != "auto" else detected.get("language")
        deduped, cleanup = speech.clean_words(deduped)
        deduped = speech.tag_fillers(deduped, resolved_language)
        stats = speech.speech_stats(deduped)
        key = f"transcripts/{source_id}/{transcript_id}.json"
        path = _writable(key)
        path.write_text(json.dumps({"words": deduped, "engine": engine.name, "model": engine.model_label,
                                    "language": resolved_language, "requested_language": language,
                                    "language_detection": detected or None, "cleanup": cleanup, "stats": stats},
                                   ensure_ascii=False), encoding="utf-8")
        _commit(key, path)
        transcript = db.get(Transcript, transcript_id)
        transcript.status = "completed"
        transcript.storage_key = key
        transcript.word_count = len(deduped)
        transcript.text_preview = " ".join(w["text"] for w in deduped[:120])
        transcript.avg_confidence = round(sum(w.get("conf", 1) for w in deduped) / len(deduped), 3) if deduped else None
        transcript.duration_s = deduped[-1]["end"] if deduped else 0.0
        if resolved_language:
            transcript.language = resolved_language[:16]
        db.get(Source, source_id).transcript_status = "available"
    if not deduped:
        with session_scope() as db:
            pictures = db.execute(select(MediaAsset).where(MediaAsset.source_id == source_id, MediaAsset.kind == "proxy")).scalars().first()
        if pictures is None:
            raise PermanentError("No speech was recognised in this media.", code="no_speech")
        # 0.8.3: a video where nobody speaks is cut by its pictures and its sound (highlights.from_pictures)
        ctx.event("Nobody speaks in this video: clips are chosen by what is seen and heard, without captions.", stage="transcribe")
    return {"transcript_id": str(transcript_id), "engine": engine.name, "model": engine.model_label,
            "words": len(deduped), "language": resolved_language, "hesitations": stats.get("hesitations", 0),
            "cleanup": cleanup, "reused": False}


# ------------------------------------------------------------------- analyze
@handler("media.analyze", queue="media")
def analyze_job(ctx: JobContext) -> dict:
    return analyze_source(ctx, uuid.UUID(ctx.payload["source_id"]), has_video=bool(ctx.payload.get("has_video", True)))


def analyze_source(ctx: JobContext, source_id: uuid.UUID, *, has_video: bool, quiet: bool = False) -> dict:
    with session_scope() as db:
        done = {a.kind for a in db.execute(select(Analysis).where(Analysis.source_id == source_id)).scalars()}
    steps = [("audio_events", lambda: analysis.audio_events(_local(f"sources/{source_id}/asr.wav")))]
    if has_video:
        steps = [("scenes", lambda: analysis.detect_scenes(_local(f"sources/{source_id}/proxy.mp4"))),
                 ("visual", lambda: analysis.visual_features(_local(f"sources/{source_id}/proxy.mp4"))), *steps]
    summary = {}
    for n, (kind, fn) in enumerate(steps):
        ctx.check()
        if kind in done:
            summary[kind] = "reused"
            continue
        if not quiet:
            ctx.progress(n / len(steps), label="Analyzing", stage="analyze", message=f"Analyzing {kind.replace('_', ' ')}")
        try:
            data = fn()
        except Exception as exc:  # noqa: BLE001 - one failed analysis must not sink the project
            log.warning("Analysis %s failed: %s", kind, exc)
            data = {"error": str(exc)[:300]}
        with session_scope() as db:
            db.add(Analysis(source_id=source_id, kind=kind, version="1", data=data))
        summary[kind] = len(data) if isinstance(data, list) else "error"
    return summary


# -------------------------------------------------------------------- render
def _source_paths(source_id: uuid.UUID) -> dict:
    with session_scope() as db:
        mez = next((a for a in db.execute(select(MediaAsset).where(MediaAsset.source_id == source_id,
                                                                    MediaAsset.kind == "mezzanine")).scalars()
                    if asset_present(a)), None)
        if mez is None:
            raise PermanentError("This clip's source video is no longer stored (storage clean-up removes source videos "
                                 "after the number of days set in Settings → Data). Process the video again to "
                                 "re-render it.", code="source_removed", label="Source removed")
        return {"mezzanine": _local(mez.storage_key), "has_video": bool(mez.width), "duration": mez.duration_s or 0.0}


def load_words(source_id: uuid.UUID, *, clean: str | None = None, fixes: list[dict] | None = None, names: list[dict] | None = None) -> list[dict]:
    """The words of a source as they are used everywhere: with the owner's corrections, their names spelled their way, and
    swear words covered when that is on (``clean``: another choice for one clip). ``fixes``/``names``: ones that aren't
    stored yet. media/wordcare.py"""
    with session_scope() as db:
        cfg = app_settings.get_section(db, "words")
        source = db.get(Source, source_id)
        if fixes is None:
            fixes = list(source.word_fixes or []) if source is not None else []
        transcript = db.execute(select(Transcript).where(Transcript.source_id == source_id, Transcript.status == "completed")
                                .order_by(Transcript.word_level.desc(), Transcript.created_at.desc())).scalars().first()
        if transcript is None:
            return []
        key = transcript.storage_key
    return wordcare.care(json.loads(_local(key).read_text(encoding="utf-8"))["words"], fixes=fixes,
                         names=cfg.names if names is None else names,
                         clean=clean or cfg.clean_language, extra=cfg.also_rude, fine=cfg.not_rude)


def spoken_language(source_id: uuid.UUID, requested: str | None) -> str:
    """The language captions are checked against: what was asked for, or (for "auto") what the
    speech engine detected; "auto" when neither is known."""
    wanted = speech.normalize_language(requested)
    with session_scope() as db:
        detected = db.execute(select(Transcript.language).where(Transcript.source_id == source_id,
                                                                Transcript.status == "completed")
                              .order_by(Transcript.created_at.desc())).scalars().first()
    heard = speech.normalize_language(detected)  # 0.8.3: what the words were written in wins over the setting
    return heard if heard != "auto" else wanted


def _grade(plan, clips_cfg, spec, paths: dict, cuts: list[float], visual: list[dict]) -> None:
    """0.7.50: the clip's colour grade: correction measured on its own frames, the look (the owner's
    LUT, the chosen look, or the style's), the owner's sliders, a gentle sharpen if it is soft.
    0.8.3: the correction is made per shot (media/grading.py ``shots``)."""
    from ..media import grading

    if not paths.get("has_video"):
        return
    found, stats = [], []
    try:
        if clips_cfg.color_correct or clips_cfg.auto_sharpen:
            found, stats = grading.shots(Path(paths["mezzanine"]), plan.keep, cuts if clips_cfg.color_per_shot else [], visual)
    except Exception as exc:  # noqa: BLE001 - grading is polish; never fail a render for it
        log.warning("Colour analysis failed: %s", exc)
    lut = None
    if clips_cfg.color_lut:
        with session_scope() as db:
            item = db.get(LibraryItem, uuid.UUID(clips_cfg.color_lut)) if _is_uuid(clips_cfg.color_lut) else None
            if item is not None and item.kind == "lut" and item.asset_id:
                lut = _local(db.get(MediaAsset, item.asset_id).storage_key)
    name = (spec.look if clips_cfg.color_look == "auto" else clips_cfg.color_look) or None
    seconds = [sum(s.end - s.start for s in found if s.look == n) for n in range(len(stats))]
    main = max(range(len(stats)), key=lambda n: seconds[n]) if stats else None
    common = grading.combine(
        grading.look(None if name == "none" else name, clips_cfg.color_look_strength, lut=lut),
        grading.manual(clips_cfg.color_exposure, clips_cfg.color_contrast, clips_cfg.color_saturation,
                       clips_cfg.color_temperature, clips_cfg.color_tint),
        grading.sharpen_if_soft(stats[main]) if clips_cfg.auto_sharpen and main is not None else grading.Grade())
    reasons: list[str] = []
    if clips_cfg.color_correct and main is not None:
        fixes = [grading.correction(s) for s in stats]
        plan.grade_shots = [{"start": round(s.start - plan.clip_start, 4), "end": round(s.end - plan.clip_start, 4),
                             "filters": fixes[s.look].filters} for s in found if s.look < len(fixes)]
        reasons = list(fixes[main].reasons)
        others = sum(f.filters != fixes[main].filters for f in fixes)
        if others:
            reasons.append(f"shots: {len(found)} shots from {len(stats)} different pictures; each kind has its own correction")
    plan.grade_chain, plan.grade_reasons, plan.grade_lut = common.chain(), reasons + common.reasons, (str(lut) if lut is not None else None)


def _power_words(words: list[dict], start: float, end: float) -> dict:
    from ..shorts import captions as scaptions

    text = " ".join(w["text"] for w in words if w["end"] > start and w["start"] < end)
    return scaptions.power_scores(text, idf=scaptions.source_idf(words)) if text else {}


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def load_analysis(source_id: uuid.UUID) -> dict:
    with session_scope() as db:
        found = {a.kind: a.data for a in db.execute(select(Analysis).where(Analysis.source_id == source_id)).scalars()}
        source = db.get(Source, source_id)
        if source is not None and (heat := ((source.source_metadata or {}).get("download") or {}).get("heatmap")):
            found["replayed"] = heat  # 0.9.0: what viewers watched again, from YouTube (services/longvideo.py)
        return found


def _need_disk(path: Path, need_gb: float, what: str) -> None:
    try:
        machine.check_disk(path, need_gb, what=what)
    except machine.NotEnoughDisk as exc:
        raise PermanentError(str(exc), code="disk_full", label="Disk full") from exc


def _throttled(report, *, every_s: float = 1.5, step: float = 0.01):
    """0.7.60: a progress callback that writes at most every ``every_s`` seconds (or on a jump of
    ``step``), so the time bar follows a render without a database write per FFmpeg line."""
    import time as _time

    last = {"t": 0.0, "f": -1.0}

    def call(fraction: float) -> None:
        now = _time.monotonic()
        if fraction >= 0.999 or (now - last["t"] >= every_s and fraction - last["f"] >= step / 4) or fraction - last["f"] >= step * 5:
            last["t"], last["f"] = now, fraction
            report(fraction)

    return call


@handler("media.render", queue="media")
def render_job(ctx: JobContext) -> dict:
    """0.7.20: a render that fails marks its clip "failed" with the reason, so the app shows it
    (with Re-render) instead of "Rendering…" for ever; a new attempt puts it back to "selected"."""
    clip_id = uuid.UUID(ctx.payload["clip_id"])
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        if clip is not None and clip.status == "failed":
            clip.status = "selected"
    try:
        return _render_job(ctx)
    except Exception as exc:
        with session_scope() as db:
            clip = db.get(Clip, clip_id)
            if clip is not None and clip.status != "rendered":
                clip.status = "failed"
                clip.shorts = {**(clip.shorts or {}), "render_error": str(exc)[:500]}
        raise


def speakers_in(words: list[dict], start: float, end: float) -> int:
    return len({w.get("speaker") for w in words if w.get("speaker") is not None and start <= w["start"] < end}) or 1


def recent_looks(db, clip_id: uuid.UUID, of: str, limit: int = 24) -> list[str]:
    """0.8.5: the looks Auto gave the latest other clips, newest first (``of``: "style" or "template")."""
    rows = db.execute(select(Clip.features).where(Clip.id != clip_id).order_by(Clip.created_at.desc()).limit(120)).scalars()
    looks = sorted((x for f in rows if (x := (f or {}).get("auto_look")) and x.get(of)), key=lambda x: x.get("at", ""), reverse=True)
    return [x[of] for x in looks[:limit]]


def series_look(db, clip: Clip) -> dict:
    """0.9.0: the parts of one video are one series: every part gets the look of the first one that was made."""
    group = ((clip.features or {}).get("result") or {}).get("group")
    if not group:
        return {}
    rows = db.execute(select(Clip.features).where(Clip.project_id == clip.project_id, Clip.id != clip.id).order_by(Clip.created_at)).scalars()
    looks = [f["auto_look"] for f in rows if ((f or {}).get("result") or {}).get("group") == group and f.get("auto_look")]
    return dict(min(looks, key=lambda x: x.get("at", ""))) if looks else {}


def _render_job(ctx: JobContext) -> dict:
    clip_id = uuid.UUID(ctx.payload["clip_id"])
    options = ctx.payload.get("options", {})
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        project = db.get(Project, clip.project_id)
        source_id = clip.source_id
        project_id = project.id
        start, end, rank, hook = clip.start_s, clip.end_s, clip.rank, clip.hook
        # CLIPFORGE 2.0: an editorial timeline (segments in play order) decides the cut.
        timeline = (clip.editorial or {}).get("segments") or None
        clip_text, clip_mode = clip.transcript_text or clip.hook or "", (clip.editorial or {}).get("mode") or "standard"
        clips_cfg = app_settings.get_section(db, "clips")
        clips_cfg = app_settings.in_force(clips_cfg)  # 0.8.5: with everything on Auto the owner's saved choices rest
        own_fonts.sync(db)  # 0.8.6: the owner's fonts, also on a worker that never saw them
        if clips_cfg.adapt_to_habits and not clips_cfg.full_auto:  # 0.7.71: the caption / editing style the owner keeps choosing
            from ..learning import habits

            clips_cfg = habits.adapt_clip_settings(db, clips_cfg)
        # 0.7.40: this clip's own adjustments (Adjust on the clip) over the project's settings
        adjust = dict((project.request or {}).get("adjust") or {})  # 0.9.0: what was set for every clip of this video
        adjust.update((clip.features or {}).get("adjust") or {})
        adjust.update(options.get("adjust") or {})
        kit = brands.of(db, project, clip)  # 0.9.0: the client's own look over the owner's settings
        if kit is not None:
            clips_cfg = clips_cfg.model_copy(update=brands.clip_settings(kit))
        # 0.8.0: a ready-made template: the clip's, the project's, or the one in Settings
        from .. import templates

        own_look = dict((clip.features or {}).get("auto_look") or {}) or series_look(db, clip)  # 0.8.5: what Auto chose for this clip before
        sent_back = (clip.features or {}).get("look_sent_back")
        template = templates.resolve(
            adjust.get("template") or project.request.get("template") or clips_cfg.template, clips_cfg.custom_templates,
            text=clip_text, speakers=speakers_in(load_words(source_id), start, end), recent=recent_looks(db, clip_id, "template"),
            kept=own_look.get("template"), avoid=sent_back)
        if template:
            clips_cfg = clips_cfg.model_copy(update=templates.settings_over(template[1]))
        overrides = {k: v for k, v in adjust.items() if k not in ("edit_style", "template") and k in type(clips_cfg).model_fields}
        if overrides.get("word_zoom") == "off" and overrides.get("camera_moves") == "still":
            overrides["punch_in_zoom"] = False  # 0.8.6: "clip 2 mein zoom band karo" means every zoom
        if overrides:
            clips_cfg = clips_cfg.model_copy(update=overrides)
        shorts_cfg = app_settings.get_section(db, "shorts")
        as_it_is = bool((clip.features or {}).get("as_it_is"))  # 0.8.8: a finished Short that is only cut again (doctor/)
        if as_it_is:
            template = None
            clips_cfg = clips_cfg.model_copy(update=app_settings.AS_IT_IS["clips"])
            shorts_cfg = shorts_cfg.model_copy(update=app_settings.AS_IT_IS["shorts"])
        # 0.7.40: the length the project asked for (Auto: as long as the engaging part, up to the
        # platforms' limit; a number: about that long) steers where the clip ends.
        req = project.request or {}
        if req.get("length_mode") == "auto" and req.get("max_seconds"):
            top = float(req["max_seconds"])
            shorts_cfg = shorts_cfg.model_copy(update={"prefer_max_s": top, "max_s": max(shorts_cfg.max_s, top)})
        elif req.get("target_seconds") and req.get("length_mode") not in (None, "custom"):
            shorts_cfg = shorts_cfg.model_copy(update={"prefer_max_s": float(req["target_seconds"]),
                                                       "max_s": float(req.get("max_seconds") or shorts_cfg.max_s)})
        platforms = project.request.get("platforms") or app_settings.get_section(db, "publishing").platforms
        ab_arm = None
        if _ab_applies(shorts_cfg):
            from ..shorts import abtest

            ab_arm = abtest.assign(db, clip_id, shorts_cfg.ab_test, shorts_cfg.ab_min_per_arm)
        learned_band = None
        if shorts_cfg.adaptive_length and shorts_cfg.retention_loop:
            from ..analytics import retention

            learned_band = retention.best_length_band(db, shorts_cfg)
        brand = brands.look(db, kit)
        aspects = [adjust["aspect"]] if adjust.get("aspect") else project.request.get("aspects") or clips_cfg.aspects
        result = ((clip.features or {}).get("result") or {}).get("kind")
        if result == "whole":  # 0.9.0: a whole talk is no Short: none of the opening and holding tricks
            shorts_cfg = shorts_cfg.model_copy(update={"text_hook": False, "rehook": False, "kinetic_captions": False, "loop_seam": False})
            visual_cfg_calm = {"motion_effects": False, "pacing": False}
        else:
            visual_cfg_calm = {}
        scores = dict(clip.scores or {})
        done = {r.aspect for r in db.execute(select(Render).where(Render.clip_id == clip_id, Render.status == "done")).scalars()}
        # Owner-licensed assets only (rights explicitly confirmed in the media library).
        library = {}
        if brand.watermark_library_item_id and not as_it_is:
            item = db.get(LibraryItem, uuid.UUID(brand.watermark_library_item_id))
            if item is not None and item.rights_confirmed and item.kind == "logo" and item.asset_id:
                library["watermark_path"] = str(_local(db.get(MediaAsset, item.asset_id).storage_key))
        visual_cfg = app_settings.get_section(db, "visual").model_copy(update=visual_cfg_calm)
        visual_request = dict(project.request.get("visual") or {})
        if as_it_is:
            visual_cfg, visual_request = visual_cfg.model_copy(update=app_settings.AS_IT_IS["visual"]), {}
        if template and template[1].layout in ("split", "headline", "stack", "fill", "fit", "card", "title", "explain"):
            visual_request["split"] = template[1].layout == "split"
            if template[1].layout == "split":  # 0.8.5: this template promises both people, all the time
                visual_cfg = visual_cfg.model_copy(update={"split_follow": False})
        broll_library = _broll_library(db) if (visual_cfg.broll or visual_request.get("broll")) else []
        stack_library = _broll_library(db) if template and template[1].layout == "stack" else []
        stock_key = None
        if visual_cfg.broll_stock:
            from ..api.routes.settings import stock_key as _stock_key

            stock_key = _stock_key(db)
            visual_cfg = visual_cfg.model_copy(update={"broll": True})
        wanted_adverts, no_adverts = adverts.resolve(db, adjust.get("adverts") or []) if not as_it_is else ([], [])
        own_names = brands.names(db, kit)
        if clips_cfg.music == "library" or (clips_cfg.use_licensed_music and clips_cfg.music == "off" and "music" not in adjust):
            item = db.execute(select(LibraryItem).where(LibraryItem.kind == "music", LibraryItem.rights_confirmed.is_(True))
                              .order_by(LibraryItem.created_at.desc())).scalars().first()
            if item is not None and item.asset_id:
                library["music_path"] = str(_local(db.get(MediaAsset, item.asset_id).storage_key))
        # 0.7.20: the owner's own sound effects (media library, kind "sfx", rights confirmed)
        sfx_items = [(str(_local(db.get(MediaAsset, i.asset_id).storage_key)), i.title or "", list(i.tags or []))
                     for i in db.execute(select(LibraryItem).where(LibraryItem.kind == "sfx",
                                                                   LibraryItem.rights_confirmed.is_(True))
                                         .order_by(LibraryItem.created_at.desc())).scalars() if i.asset_id]
        # 0.8.2: the owner's own memes, and the background chosen from the library
        own_memes = [{"path": str(_local(a.storage_key)), "title": i.title or "", "tags": list(i.tags or [])}
                     for i in db.execute(select(LibraryItem).where(LibraryItem.kind == "meme", LibraryItem.rights_confirmed.is_(True))
                                         .order_by(LibraryItem.created_at.desc()).limit(200)).scalars()
                     if i.asset_id and asset_present(a := db.get(MediaAsset, i.asset_id))]
        background_path = _own_background(db, clips_cfg.background_swap)
        options = {**library, **options}
    paths = _source_paths(source_id)
    words = load_words(source_id, clean=adjust.get("clean_language"), names=own_names)
    if stock_key and paths["has_video"]:
        # 0.7.50: stock B-roll from Pexels for what this clip says (downloaded once, kept in a cache)
        from ..visual import stock

        ctx.progress(0.02, label="Finding B-roll", stage="broll", message="Searching Pexels for B-roll")
        said = " ".join(w["text"] for w in words if start <= w["start"] < end)
        broll_library = [*broll_library, *stock.fetch_for_clip(said, stock_key, get_settings().data_dir / "cache" / "pexels")]
    no_free_picture = False
    if visual_cfg.broll_free and paths["has_video"]:
        # 0.8.3: photos of the things this clip names, free for any use (visual/free_stock.py)
        from ..visual import free_stock

        ctx.progress(0.02, label="Finding B-roll", stage="broll", message="Looking for free pictures of what is said")
        own_clips = len(broll_library)
        try:
            broll_library = [*broll_library, *free_stock.for_clip(
                [w for w in words if start <= w["start"] < end], get_settings().data_dir / "cache" / "free-pictures",
                aspect=render.RATIOS[aspects[0]], fps=30)]
        except Exception as exc:  # noqa: BLE001 - B-roll is optional; the clip is made without it
            log.warning("Free pictures failed: %s", exc)
        no_free_picture = len(broll_library) == own_clips
        visual_cfg = visual_cfg.model_copy(update={"broll": True})
    analyses = load_analysis(source_id)
    silences = [tuple(s) for s in (analyses.get("audio_profile") or {}).get("silences", [])]
    scene_cuts = [s["start"] for s in (analyses.get("scenes") or []) if isinstance(s, dict) and s.get("start", 0) > 0]
    looks = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
    settings = get_settings()
    work = settings.work_dir / "render" / str(clip_id)
    # The speech audio lets every cut be checked on the waveform (no clipped words).
    asr_wav = _local(f"sources/{source_id}/asr.wav")
    asr_wav = asr_wav if clips_cfg.refine_cuts and asr_wav.exists() else None
    src_fps = ffmpeg_tools.probe(paths["mezzanine"]).fps if paths["has_video"] else None
    fps = render.output_fps(clips_cfg.output_fps, src_fps)
    if timeline:
        # The editor already chose the opening and the ending: the Shorts stages may score and
        # caption, but must not move them (no reconstruction, alternate openings or loop trims).
        shorts_cfg = shorts_cfg.model_copy(update={"hook_reconstruct": False, "alternate_hooks": False,
                                                   "alternate_hooks_apply": False, "loop_seam": False,
                                                   "adaptive_length": False, "tension_first": False,
                                                   "complete_moments": False})
    shorts_plan = shorts_stage(words, analyses, start, end, has_video=paths["has_video"], scores=scores, cfg=shorts_cfg,
                               platforms=list(platforms), ab_arm=ab_arm, learned_band=learned_band)
    start, end = shorts_plan["start"], shorts_plan["end"]
    # 0.7.20: the editing style (look, motion, pacing, progress bar), chosen or picked by Auto.
    from .. import styles as edit_styles
    from ..media import picture as pictures

    seen = pictures.read(looks, [(start, end)], scene_cuts) if paths["has_video"] else None

    looked = None
    if clips_cfg.watch_video and paths["has_video"]:  # first look, then decide
        from ..visual import watch

        looked = watch.look(paths["mezzanine"], start, end, " ".join(w["text"] for w in words if start <= w["start"] < end),
                            job_id=ctx.job_id, project_id=project_id)
    wanted_style = (options.get("edit_style") or adjust.get("edit_style") or project.request.get("edit_style") or clips_cfg.edit_style)
    with session_scope() as db:
        if wanted_style == "auto" or template:  # one clip chooses at a time, so clips made side by side see each other's looks
            db.execute(sql("select pg_advisory_xact_lock(850001)"))
        style = edit_styles.resolve(wanted_style, clips_cfg.custom_styles, text=clip_text, duration_s=end - start, scores=scores,
                                    mode=clip_mode, picture=seen, mood=looked.mood if looked else "",
                                    speakers=speakers_in(words, start, end),
                                    video=edit_styles.video_kind(
                                        " ".join(w["text"] for w in words), duration_s=(words[-1]["end"] if words else 60.0),
                                        speakers=len({w.get("speaker") for w in words if w.get("speaker") is not None}) or 1),
                                    recent=recent_looks(db, clip_id, "style"), kept=own_look.get("style"), avoid=sent_back,
                                    latin=True if clips_cfg.caption_script == "latin" else None)
        by_template = bool(template) and not (options.get("edit_style") or adjust.get("edit_style"))
        if by_template and template[2].startswith("Auto") or style.kind and not by_template:
            row = db.get(Clip, clip_id)
            row.features = {**{k: v for k, v in (row.features or {}).items() if k != "look_sent_back"},
                            "auto_look": {"template" if by_template else "style": template[0] if by_template else style.key,
                                          "at": utcnow().isoformat()}}
    if template and not (options.get("edit_style") or adjust.get("edit_style")):
        style = edit_styles.StyleChoice(key=f"template:{template[0]}", spec=template[1].style,
                                        reason=f"{template[1].name} template ({template[2]})",
                                        look=edit_styles.look_of(template[1].style))
    owner_look = {"font": clips_cfg.caption_font, "text_color": clips_cfg.caption_text_color,
                  "highlight_color": clips_cfg.caption_highlight_color, "keyword_color": clips_cfg.caption_keyword_color,
                  "effect": clips_cfg.caption_effect, "size": clips_cfg.caption_size, "case": clips_cfg.caption_case}
    caption_look = edit_styles.merge_look(style.look, owner_look)
    spec = style.spec
    no_zooms = not clips_cfg.punch_in_zoom and clips_cfg.word_zoom == "off" and clips_cfg.camera_moves == "still"  # the owner's word stands over the style's
    if spec.motion is not None or spec.pacing is not None:
        visual_cfg = visual_cfg.model_copy(update={
            **({"motion_effects": spec.motion != "off" and not no_zooms} if spec.motion is not None else {}),
            **({"motion_intensity": spec.motion} if spec.motion not in (None, "off") else {}),
            **({"pacing": spec.pacing} if spec.pacing is not None else {})})
    # 0.7.50: plan the edit, review the plan, then edit by it (where the owner left the choice on Auto)
    from ..shorts import production_plan as pplan

    ctx.progress(0.01, label="Planning the edit", stage="plan", message=f"Planning clip {rank}: beats, risks, edit")
    edit_plan = pplan.review(pplan.make(
        words, start, end, events=analyses.get("audio_events") if isinstance(analyses.get("audio_events"), list) else [],
        style=style.key, style_spec=spec, cuts=len([c for c in scene_cuts if start < c < end]),
        power=_power_words(words, start, end), picture=seen))
    if looked is not None:
        edit_plan.review += watch.steer(edit_plan.decisions, looked)
    ctx.event(f"Clip {rank} plan reviewed: " + "; ".join(edit_plan.review)[:400], stage="plan")
    shorts_plan["record"]["production_plan"] = edit_plan.to_dict()
    decided = edit_plan.decisions
    # 0.7.60: the review found a weak opening (the middle of a sentence, an answer without its question)
    # and a full sentence a little later: the clip starts there (never on a hand-edited timeline, and
    # not when the hook stage already rebuilt the opening)
    if (decided.get("start_at") is not None and not timeline and not shorts_plan["record"].get("hook")
            and abs(float(decided["start_at"]) - start) > 0.05 and 0.0 <= float(decided["start_at"]) < end - 12.0):
        start = float(decided["start_at"])
    drift = clips_cfg.camera_moves == "podcast" or (clips_cfg.camera_moves == "auto" and
                                                     (spec.camera == "drift" or decided.get("camera") == "drift"))
    if (decided.get("text_hook") and not as_it_is and not shorts_plan["plan_options"].get("hook_text") and shorts_cfg.text_hook
            and paths["has_video"]):
        from ..shorts import hook as shook

        text_hook = shook.make_text_hook(words, start, end)
        if text_hook:
            shorts_plan["plan_options"].update(hook_text=text_hook, hook_text_s=shorts_cfg.text_hook_seconds, fade_in=False)
    visual_cfg = visual_cfg.model_copy(update={"camera_drift": drift})
    panel = render.panel_for(template[1], hook, broll_library or stack_library) if template else None
    style_caption = (clips_cfg.caption_animation if clips_cfg.caption_animation != "style" else spec.caption_style)
    results = []
    for n, aspect in enumerate(aspects):
        if aspect in done:
            continue
        ctx.check()
        ctx.progress(n / len(aspects), label="Rendering", stage="render", message=f"Rendering clip {rank} ({aspect})")
        # 0.7.60: room first — a render that starts without memory or disk fails half-way
        _need_disk(settings.work_dir, 1.0, "rendering the Short")
        if not machine.wait_for_memory(cancelled=ctx.cancelled):
            ctx.event("Little free memory: rendering anyway (close other programs if this PC slows down)", stage="render")
        plan_options = dict(
            remove_silences=options.get("remove_silences", clips_cfg.remove_silences),
            min_silence_s=clips_cfg.min_silence_to_cut_s, aspect=aspect,
            remove_hesitations=options.get("remove_filler_words", clips_cfg.remove_filler_words),
            remove_retakes=clips_cfg.remove_retakes,
            caption_style=options.get("caption_style") or ("kinetic" if shorts_cfg.kinetic_captions else None)
            or project.request.get("caption_style") or style_caption or clips_cfg.caption_style,
            burn_captions=options.get("burn_captions", project.request.get("burn_captions", clips_cfg.burn_captions)),
            punch_in=clips_cfg.punch_in_zoom and spec.punch_in is not False, loudness_lufs=clips_cfg.loudness_lufs,
            music=options.get("music_path"), music_db=clips_cfg.music_volume_db,
            watermark=options.get("watermark_path"), watermark_position=brand.watermark_position,
            caption_accent=brand.accent_color, wav=asr_wav, min_piece_s=clips_cfg.min_piece_s, fps=fps,
            interpolate=clips_cfg.frame_interpolation == "motion", framing=clips_cfg.framing,
            **shorts_plan["plan_options"])
        if timeline:
            plan = render.plan_timeline(timeline, silences, words, **plan_options)
        else:
            plan = render.plan_edits(start, end, silences, words, **plan_options)
        if panel and aspect == "9:16" and paths["has_video"]:
            render.set_panel(plan, dict(panel))
        elif template and aspect == "9:16" and paths["has_video"] and (top := render.title_for(template[1], hook)):
            render.set_title(plan, top)
        plan.smooth_camera, plan.render_quality = clips_cfg.smooth_camera, clips_cfg.render_quality
        plan.caption_face_aware = clips_cfg.caption_face_aware
        plan.caption_place = clips_cfg.caption_place
        plan.hide_source_subtitles = clips_cfg.hide_source_subtitles
        plan.text_card_audiogram = clips_cfg.text_card_audiogram
        plan.close_framing = clips_cfg.close_framing
        plan.voice_leveling = clips_cfg.voice_leveling
        plan.sharpen_upscale = clips_cfg.sharpen_upscale
        plan.voice_cleanup = clips_cfg.voice_cleanup
        plan.progress_bar = clips_cfg.progress_bar if spec.progress_bar is None else spec.progress_bar and clips_cfg.progress_bar
        plan.caption_look, plan.edit_style = caption_look, style.key
        plan.transition = (spec.transition or "none") if clips_cfg.transitions == "auto" else (
            "none" if clips_cfg.transitions == "off" else clips_cfg.transitions)
        from ..media import sfx as sfx_mod

        plan.sfx_level = {"off": "none", "transitions": "transitions", "soft": "soft", "full": "full"}.get(
            clips_cfg.sound_effects, spec.sfx or ("transitions" if spec.transition_sound else "none"))
        plan.sfx_db = clips_cfg.sfx_volume_db
        plan.keyword_icons = clips_cfg.keyword_icons == "on" or (clips_cfg.keyword_icons == "auto" and bool(spec.icons))
        plan.focus_blur = clips_cfg.focus_blur == "on" or (clips_cfg.focus_blur == "auto" and
                                                           bool(spec.focus_blur or decided.get("focus_moments")))
        plan.focus_look = (clips_cfg.focus_look if clips_cfg.focus_look != "auto"
                           else decided.get("focus_look", "blur"))
        plan.focus_span = clips_cfg.focus_span
        plan.explainer_cards = clips_cfg.explainer_cards == "on" or (clips_cfg.explainer_cards == "auto" and
                                                                     bool(spec.cards or decided.get("explainer_cards"))
                                                                     and not decided.get("scenes_calm"))
        plan.animations = clips_cfg.animations if clips_cfg.animations != "auto" or decided.get("animations", True) else "off"
        plan.animation_kinds = list(clips_cfg.animation_kinds)
        plan.text_behind = clips_cfg.text_behind == "on" or (clips_cfg.text_behind == "auto" and bool(spec.text_behind))
        plan.bottom_blur = clips_cfg.bottom_blur == "on" or (clips_cfg.bottom_blur == "auto" and bool(spec.bottom_blur))
        plan.behind_color = clips_cfg.behind_text_color
        plan.bottom_fade = clips_cfg.bottom_fade == "on" or (clips_cfg.bottom_fade == "auto" and bool(spec.bottom_fade))
        _extras_onto(plan, clips_cfg, spec, text=clip_text or "", decided=decided, own_memes=own_memes, background_path=background_path, style=style.key if style else "")
        plan.sfx_library, plan.sfx_said = sfx_mod.library_sounds(sfx_items), sfx_items
        plan.color_boost = clips_cfg.color_boost
        plan.sound_leads, plan.picture = clips_cfg.sound_leads, seen.to_dict() if seen else {}
        plan.screen_focus = clips_cfg.screen_focus and (seen is None or seen.kind in ("screen", "mixed"))
        _grade(plan, clips_cfg, spec, paths, scene_cuts, looks)
        plan.notes.append(f"editing style: {style.reason}")
        if style.considered:
            plan.notes.append(f"other looks that suit this clip: {', '.join(style.considered)}")
        if no_free_picture:
            plan.notes.append("free photos: none found that fits what is said (or the photo collections did not answer)")
        plan.caption_hide_hesitations = bool(options.get("remove_filler_words", clips_cfg.remove_filler_words))
        if shorts_plan.get("reorder"):
            plan.keep = reorder_keep(plan.keep, shorts_plan["reorder"])
        if shorts_cfg.rehook:
            visual = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
            shorts_plan["record"]["retention_plan"] = apply_rehook(plan, words, shorts_cfg, visual=visual, seed=str(clip_id))
        # 0.8.6: with split screens off nobody is put above anybody else; without "follow who talks" everyone stays in the picture
        plan.group_rows = bool(visual_request.get("split", visual_cfg.split_screen != "off"))
        plan.group_follow = visual_cfg.split_follow
        visual_plan = build_visual(plan, words, analyses, visual_cfg, timeline=timeline, mezzanine=paths["mezzanine"],
                                   has_video=paths["has_video"], library=broll_library, request=visual_request)
        shown = words
        if clips_cfg.caption_script == "latin":
            from ..speech import hinglish

            shown = hinglish.words(words)
        said_words = [{"text": w.text, "start": w.start, "end": w.end} for w in render.remap_words(words, plan.keep)]
        if adjust.get("speech") and not plan.source_shows_words:
            _another_voice(ctx, plan, adjust["speech"], words, work, project_id, latin=clips_cfg.caption_script == "latin")
        by_hand(plan, adjust, words)
        if clips_cfg.caption_language and not plan.source_shows_words:
            _other_captions(ctx, plan, clips_cfg.caption_language, said_words, project_id, spoken=spoken_language(source_id, "auto"),
                            dubbed=(adjust.get("speech") or {}).get("language"), names=own_names, latin=clips_cfg.caption_script == "latin")
        plan.adverts = wanted_adverts
        plan.notes += no_adverts
        if clips_cfg.music not in ("off", "library") and not plan.music:
            _own_music(plan, clips_cfg.music, clip_text or " ".join(w["text"] for w in said_words), said_words, clip_id, work)
        slug = f"clip{rank:02d}_{aspect.replace(':', 'x')}"
        base_key = f"projects/{project_id}/clips/{clip_id}"
        video_key = f"{base_key}/{slug}.mp4"
        out_path = _writable(video_key)
        # Thumbnail moment: best frame inside the clip, mapped onto the edited timeline.
        best_src_t = thumbnails.best_frame_time(paths["mezzanine"], start, end, scene_cuts=scene_cuts) if paths["has_video"] else start
        out_t = 0.0
        offset = 0.0
        for a, b in plan.keep:
            if a <= best_src_t <= b:
                out_t = offset + (best_src_t - a)
                break
            offset += b - a
        # 0.7.60: the plan, grade, thumbnail moment and visual plan above are about a tenth of the job
        ctx.progress((n + 0.1) / len(aspects))
        decisions = longcut.render_long(paths["mezzanine"], plan, shown, out_path, work, has_video=paths["has_video"],
                                  has_audio=True, cancelled=ctx.cancelled,
                                  on_progress=_throttled(lambda f, n=n: ctx.progress((n + 0.1 + 0.82 * f) / len(aspects))),
                                  still_at=out_t, still_path=work / f"{slug}_frame.jpg")
        if shorts_cfg.loop_seam and aspect == "9:16":
            finish_loop(out_path, plan.output_duration, shorts_plan, has_audio=True)
        qc = render.quality_check(out_path, expected_duration=plan.output_duration, aspect=aspect,
                                  loudness_target=plan.loudness_lufs, expected_fps=plan.fps if paths["has_video"] else None,
                                  dark_by_design=plan.source_shows_words or plan.audiogram, expect_audio=True)
        if visual_plan is not None:
            decisions["visual"] = {"pacing": visual_plan.pacing, "notes": visual_plan.notes,
                                   "broll_suggestions": [b.model_dump() for b in visual_plan.broll_suggestions]}
        _commit(video_key, out_path)
        cues = subtitles.build_cues(decisions["words"])
        sub_report = subtitles.validate(cues, expected_language="auto" if shown is not words or plan.spoken_words else
                                        spoken_language(source_id, (project.request.get("languages") or ["en"])[0]),
                                        duration=plan.output_duration)
        srt_path, vtt_path = subtitles.write_files(cues, work / "subs", slug)
        srt_key, vtt_key = f"{base_key}/{slug}.srt", f"{base_key}/{slug}.vtt"
        _commit(srt_key, srt_path)
        _commit(vtt_key, vtt_path)
        if shorts_cfg.seo_transcript and "seo" not in shorts_plan["record"]:
            shorts_plan["record"]["seo"] = export_transcript(decisions["words"], f"{base_key}/clip{rank:02d}_transcript.txt",
                                                             project_id=project_id)
        # Cover: the clean (caption-free) still written by the render pass, so the
        # hook text is never stacked on top of burned-in captions.
        frame = Path(decisions["still"]) if decisions.get("still") else \
            thumbnails.extract_frame(out_path, out_t, work / f"{slug}_frame.jpg")
        size = (1080, 1920) if aspect == "9:16" else (1080, 1080) if aspect == "1:1" else (1280, 720)
        thumb_key = f"{base_key}/{slug}_thumb.jpg"
        cover_text = options.get("thumbnail_text") or adjust.get("hook_text") or (adjust.get("label") if adjust.get("hook_text") == "" else None) or hook
        thumb_path = thumbnails.compose(frame, _writable(thumb_key), size=size, text=cover_text,
                                        accent=brand.accent_color)
        _commit(thumb_key, thumb_path)
        landscape_key = None
        if paths["has_video"] and aspect != "16:9":
            src_frame = thumbnails.extract_frame(paths["mezzanine"], best_src_t, work / f"{slug}_src.jpg")
            landscape_key = f"{base_key}/{slug}_yt_thumb.jpg"
            thumbnails.compose(src_frame, _writable(landscape_key), size=(1280, 720),
                               text=cover_text, accent=brand.accent_color)
            _commit(landscape_key, _local(landscape_key))
        with session_scope() as db:
            video_asset = _asset(db, kind="clip", key=video_key, project_id=project_id, mime="video/mp4", path=out_path,
                                 duration_s=plan.output_duration, width=decisions["output_size"][0],
                                 height=decisions["output_size"][1], info={"aspect": aspect})
            srt_asset = _asset(db, kind="subtitle", key=srt_key, project_id=project_id, mime="application/x-subrip",
                               path=srt_path, info={"format": "srt"})
            vtt_asset = _asset(db, kind="subtitle", key=vtt_key, project_id=project_id, mime="text/vtt", path=vtt_path,
                               info={"format": "vtt"})
            thumb_asset = _asset(db, kind="thumbnail", key=thumb_key, project_id=project_id, mime="image/jpeg",
                                 path=thumb_path, info={"size": list(size), "frame_time": round(out_t, 2)})
            if landscape_key:
                _asset(db, kind="thumbnail", key=landscape_key, project_id=project_id, mime="image/jpeg",
                       path=_local(landscape_key), info={"size": [1280, 720], "for": "youtube", "clip_id": str(clip_id), "aspect": aspect})
            render_row = Render(clip_id=clip_id, aspect=aspect, status="done", video_asset_id=video_asset.id,
                                srt_asset_id=srt_asset.id, vtt_asset_id=vtt_asset.id, thumbnail_asset_id=thumb_asset.id,
                                captions_burned=decisions["captions_burned"],
                                edit_decisions={k: v for k, v in decisions.items() if k != "still"},
                                quality_report=qc, subtitle_report=sub_report.to_dict())
            db.add(render_row)
            db.flush()
            results.append({"aspect": aspect, "render_id": str(render_row.id), "qc_passed": qc["passed"],
                            "review_words": len(sub_report.review_words)})
        shutil.rmtree(work / slug, ignore_errors=True)
    if paths["has_video"] or results:
        _own_copy(project_id, clip_id, rank)
    with session_scope() as db:
        repoint_packages(db, clip_id)
        clip = db.get(Clip, clip_id)
        clip.status = "rendered"
        if (clip.features or {}).get("manual"):
            from ..services import clip_edits

            try:  # 0.7.40: a clip marked on the timeline gets its titles and packages now
                db.flush()
                clip_edits.package_new_clip(db, clip)
                from .result_jobs import after_render

                after_render(db, clip)
            except Exception as exc:  # noqa: BLE001 - the clip is made; packaging can be redone
                log.warning("Packaging the hand-marked clip failed: %s", exc)
        if shorts_plan["record"]:
            record = shorts_plan["record"]
            clip.shorts = {**(clip.shorts or {}), **record}
            if "hook" in record:
                clip.hook_score = record["hook"]["after"]["score"]
            if "loop" in record:
                clip.loop_score = record["loop"]["assessment"]["score"]
            if (start, end) != (clip.start_s, clip.end_s):
                clip.shorts["original_bounds"] = clip.shorts.get("original_bounds") or [clip.start_s, clip.end_s]
                clip.start_s, clip.end_s = start, end
                spoken = " ".join(w["text"] for w in words if w["end"] > start + 1e-6 and w["start"] < end - 1e-6)
                clip.transcript_text = spoken or clip.transcript_text
    shutil.rmtree(work, ignore_errors=True)
    if results and paths["has_video"] and not ctx.cancelled():
        from ..services import covers

        covers.after_render(clip_id, automatic=clips_cfg.auto_thumbnail)
    return {"renders": results, "hook": (shorts_plan["record"].get("hook") or {}).get("status")}


def by_hand(plan, adjust: dict, words: list[dict]) -> None:
    """0.9.0: what the owner put on this clip themselves: the opening line, names, a label, the framing, covered words."""
    if adjust.get("hook_text") is not None:
        text = " ".join(str(adjust["hook_text"]).split())
        plan.hook_text = text or None
        if text:
            plan.hook_text_s = float(adjust.get("hook_seconds") or max(plan.hook_text_s, min(4.0, 0.9 + 0.32 * len(text.split()))))
            plan.fade_in = False
    plan.names = list(adjust.get("names") or [])
    plan.label = str(adjust.get("label") or "")
    plan.hand_frames = list(adjust.get("picture") or [])
    if plan.hand_frames and render.split_layout(plan) is not None:
        plan.layout = None  # the owner said where to look; no second person beside it
        plan.notes.append("the two-person layout was left out: the framing was set by hand")
    if not plan.voice_track:
        plan.beeps = wordcare.beeps(words, plan.keep)
        if plan.beeps:
            plan.notes.append(f"{len(plan.beeps)} swear word(s) covered with a beep")


def _another_voice(ctx: JobContext, plan, wanted: dict, words: list[dict], work: Path, project_id, *, latin: bool) -> None:
    """0.8.4: a voice-over or a dub on this clip (speech/narration.py), with its own captions."""
    from ..speech import hinglish, narration, tts

    speech = narration.ClipSpeech(**wanted)
    voice = tts.voice_for(speech.language, speech.gender)
    if not tts.ready(voice):
        ctx.event(f"Getting the voice {voice.label} ({tts.download_mb(voice)} MB, once)", stage="voice")
    ctx.progress(0.03, label="Making the voice", stage="voice",
                 message="Translating and dubbing" if speech.mode == "dub" else "Speaking your text")
    total = plan.output_duration
    own = [{"text": w.text, "start": w.start, "end": w.end} for w in render.remap_words(words, plan.keep)]
    try:
        made = narration.make(speech, own, total, job_id=ctx.job_id, project_id=project_id)
    except (narration.CantTranslate, tts.SpeechUnavailable) as exc:
        raise PermanentError(str(exc), code="voice") from exc
    plan.voice_track = str(narration.save(made, work / "voice.wav"))
    plan.voice_original = "mute" if speech.original == "mute" else "under" if speech.mode == "dub" else "duck"
    plan.spoken_words = hinglish.words(made.words) if latin else made.words
    plan.caption_power = {}
    plan.notes += made.notes


def _other_captions(ctx: JobContext, plan, language: str, said: list[dict], project_id, *, spoken: str, dubbed: str | None, names: list[str], latin: bool) -> None:
    """0.9.0: the captions in ``language`` while the voice stays as it is (speech/caption_language.py)."""
    from ..speech import caption_language as cl
    from ..speech import hinglish, narration

    if language not in cl.LANGUAGES:
        plan.notes.append(f"captions: the language {language!r} isn't known, so they stay as spoken")
        return
    if language == cl.short(dubbed) or (not dubbed and language == cl.short(spoken)) or not said:
        return
    if dubbed and language == cl.short(spoken):  # the new voice, the original words
        plan.spoken_words = [dict(w) for w in said]
        plan.notes.append(f"captions in {cl.plain_name(language)}, as it was said")
        plan.caption_language = language
        return
    ctx.progress(0.04, label="Translating the captions", stage="captions", message=f"Captions in {cl.plain_name(language)}")
    try:
        shown, note = cl.captions(said, plan.output_duration, language, names=names, job_id=ctx.job_id, project_id=project_id,
                                 say=lambda p, label: ctx.progress(0.04 + 0.05 * p, label=label, stage="captions"), check=ctx.check)
    except narration.CantTranslate as exc:
        raise PermanentError(str(exc), code="caption_language") from exc
    if shown:
        plan.spoken_words = hinglish.words(shown) if latin and language in ("hi", "ur") else shown
        plan.caption_power, plan.caption_language = {}, language
        plan.notes.append(note)


def _own_music(plan, mood: str, text: str, said: list[dict], clip_id: uuid.UUID, work: Path) -> None:
    """0.9.0: a piece made for this clip, as long as it is (media/music.py)."""
    from ..media import music

    long = plan.output_duration
    if mood == "auto":
        mood = music.mood_for(text, pace=len(said) / max(1.0, long))
    seed = int(str(clip_id).replace("-", "")[:6], 16) % 97
    plan.music = str(music.write(mood, min(long + 0.05, 1200.0), work / f"music-{mood}.wav", seed))
    plan.music_db += 3.0  # a finished song is about this much louder than these pieces
    plan.notes.append(f"music made for this clip: {music.MOODS[mood][0].lower()}")


def _extras_onto(plan, clips_cfg, spec, *, text: str, decided: dict | None = None, own_memes: list[dict] | None = None, background_path: str | None = None,
                 style: str = "") -> None:
    """0.8.2: moments, memes, animated scenes, decoration and a new background, from the settings ("auto": the editing style)."""
    from ..media import moments

    serious = bool((decided or {}).get("no_jokes")) or len(moments._SERIOUS.findall(text or "")) >= 2  # no jokes by themselves on a sad story
    plan.eye_focus = clips_cfg.eye_focus == "on" or (
        clips_cfg.eye_focus == "auto" and bool(spec.eye_focus or (decided or {}).get("eye_focus")))
    plan.word_zoom = clips_cfg.word_zoom == "on" or (clips_cfg.word_zoom == "auto" and bool(spec.word_zoom))
    plan.reactions = clips_cfg.reactions == "on" or (clips_cfg.reactions == "auto" and bool(spec.reactions))
    plan.reaction_look = clips_cfg.reaction_look if clips_cfg.reaction_look != "auto" else (spec.reaction_look or "auto")
    plan.memes = clips_cfg.memes if clips_cfg.memes != "auto" else ("off" if serious else spec.memes or "off")
    plan.meme_kinds, plan.meme_sounds = list(clips_cfg.meme_kinds), clips_cfg.meme_sounds
    if not plan.meme_kinds:
        plan.memes = "off"
    plan.meme_language, plan.own_memes = clips_cfg.meme_language, own_memes or []
    # 0.8.3: on Auto every clip gets the scenes its picture leaves room for (many over a still slide, none over a documentary)
    plan.scenes = clips_cfg.animated_scenes if clips_cfg.animated_scenes != "auto" else (spec.scenes or (decided or {}).get("scenes") or "off")
    plan.scene_palette, plan.scene_layout = clips_cfg.scene_palette, clips_cfg.scene_layout
    if plan.scene_palette == "auto" and style in ("documentary", "typewriter_story", "podcast_cinema", "template:documentary"):
        plan.scene_palette = "slate"  # 0.8.5: a quiet style has quiet cards, no bright pink between its pictures
    plan.scenes_auto = clips_cfg.animated_scenes == "auto" and not spec.scenes
    plan.scenes_calm = bool((decided or {}).get("scenes_calm"))
    plan.decoration = clips_cfg.decoration if clips_cfg.decoration != "auto" else (spec.decoration or "off")
    plan.frame = clips_cfg.frame if clips_cfg.frame != "auto" else (spec.frame or "off")
    plan.background_swap, plan.background_path = clips_cfg.background_swap, background_path


def _own_background(db, choice: str) -> str | None:
    """The file of a "custom:<library item id>" background, when it is there and its rights are confirmed."""
    if not choice.startswith("custom:"):
        return None
    try:
        item = db.get(LibraryItem, uuid.UUID(choice.removeprefix("custom:")))
    except ValueError:
        return None
    asset = db.get(MediaAsset, item.asset_id) if item is not None and item.kind == "background" and item.rights_confirmed and item.asset_id else None
    return str(_local(asset.storage_key)) if asset is not None and asset_present(asset) else None


def _broll_library(db) -> list:
    """Rights-confirmed B-roll clips from the media library whose files are present."""
    from ..visual.broll import LibraryClip

    clips = []
    for item in db.execute(select(LibraryItem).where(LibraryItem.kind == "broll",
                                                     LibraryItem.rights_confirmed.is_(True))).scalars():
        asset = db.get(MediaAsset, item.asset_id) if item.asset_id else None
        if asset is None or not asset_present(asset):
            continue
        clips.append(LibraryClip(id=str(item.id), title=item.title or "", tags=list(item.tags or []),
                                 path=str(_local(asset.storage_key)), duration=float(asset.duration_s or 0.0)))
    return clips


def build_visual(plan, words: list[dict], analyses: dict, cfg, *, timeline, mezzanine: Path, has_video: bool,
                 library: list, request: dict):
    """Stage 3 visual plan (motion, pacing, split-screen, B-roll) applied to the edit plan; None
    when every visual feature is off (the render is then exactly as before)."""
    wanted = cfg.motion_effects or cfg.pacing or cfg.split_screen != "off" or cfg.broll or any(request.values())
    if not wanted:
        return None
    from ..visual import plan as vplan

    src_size = None
    try:
        if has_video:
            info = ffmpeg_tools.probe(mezzanine)
            src_size = (info.width or 0, info.height or 0) if info.width and info.height else None
        visual = vplan.build(plan, words, analyses, cfg, segments=timeline, src_size=src_size, library=library,
                             has_video=has_video, request=request, video=mezzanine)
    except Exception as exc:  # noqa: BLE001 - visual polish must never block a render
        log.warning("Visual plan failed (%s); rendering without it", exc)
        return None
    vplan.apply(plan, visual)
    plan.notes += visual.notes
    return visual


def repoint_packages(db, clip_id: uuid.UUID) -> int:
    """After a clip is made again (Adjust → Re-render, or a change asked for in Brain Chat), its
    not-yet-published packages use the new video, subtitles and covers — not the replaced render,
    which publishing would refuse. Returns how many packages changed."""
    from ..db.models import OutputPackage
    from ..publishing import schedule

    renders = {r.aspect: r for r in db.execute(select(Render).where(Render.clip_id == clip_id, Render.status == "done")
                                               .order_by(Render.created_at)).scalars()}  # the newest per aspect
    vertical = renders.get("9:16") or next(iter(renders.values()), None)
    if vertical is None:
        return 0
    from ..services import covers

    cover = covers.for_package(db, vertical)
    changed = 0
    for package in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip_id)).scalars():
        if package.render_id == vertical.id or package.status in ("published", "in_inbox"):
            continue
        if schedule.remote_publication(db, package.id) is not None:
            continue  # already uploaded to YouTube, waiting for its time
        package.render_id = vertical.id
        if package.platform == "youtube":
            package.subtitle_asset_id = vertical.srt_asset_id
            package.thumbnail_asset_id = cover
        else:
            package.cover_asset_id = cover
        changed += 1
    return changed


def _ab_applies(cfg) -> bool:
    """An A/B test only runs when the thing it varies is made at all."""
    if cfg.ab_test == "title":
        return cfg.packaging_variants
    if cfg.ab_test == "first_frame":
        return cfg.packaging_variants and cfg.text_hook
    if cfg.ab_test == "hook":
        return cfg.text_hook and (cfg.packaging_variants or (cfg.hook_scorer and cfg.hook_reconstruct))
    return False


def shorts_stage(words: list[dict], analyses: dict, start: float, end: float, *, has_video: bool, scores: dict,
                 cfg, platforms: list[str] | None = None, ab_arm: dict | None = None,
                 learned_band: str | None = None) -> dict:
    """First-3-seconds hook and loop-seam decisions for one clip (source seconds), shared by every
    aspect ratio. With all Shorts switches off it changes nothing. ``ab_arm`` is this clip's A/B
    test arm ({dimension, arm}); ``learned_band`` the length band your retention numbers favour."""
    from ..shorts import hook as shook
    from ..shorts import loop as sloop

    out: dict = {"start": start, "end": end, "plan_options": {}, "record": {}, "reorder": None}
    if cfg.hook_scorer:
        visual = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
        scenes = analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else []
        hcfg = shook.HookConfig(threshold=cfg.hook_threshold, max_first_line_s=cfg.max_first_line_s,
                                runway_search_s=cfg.runway_search_s, min_duration_s=cfg.min_s,
                                text_seconds=cfg.text_hook_seconds, tension_first=cfg.tension_first)
        result = shook.reconstruct(words, start, end, visual=visual, scenes=scenes, has_video=has_video, cfg=hcfg,
                                   rebuild=cfg.hook_reconstruct)
        alternate = None
        if result.status == "held" and cfg.alternate_hooks:
            # P3: other openings that score better (start at a stronger line later, or a setup line earlier).
            options = shook.alternates(words, start, end, visual=visual, scenes=scenes, has_video=has_video, cfg=hcfg)
            if options and cfg.alternate_hooks_apply and options[0]["score"] >= cfg.hook_threshold:
                retry = shook.reconstruct(words, options[0]["start"], end, visual=visual, scenes=scenes,
                                          has_video=has_video, cfg=hcfg, rebuild=cfg.hook_reconstruct)
                if retry.status != "held":
                    alternate = options[0]
                    retry.changes.insert(0, f"stronger opening used: {alternate['change']}")
                    retry.before, retry.status = result.before, "improved"
                    result = retry
                    if not cfg.hook_reconstruct:
                        out["start"] = alternate["start"]
            out["record"]["alternate_hooks"] = options
        out["record"]["hook"] = result.to_dict()
        if alternate:
            out["record"]["hook"]["alternate_used"] = alternate
        out["plan_options"]["fade_in"] = False  # frame one is the picture, not black
        if cfg.hook_reconstruct:
            out["start"] = result.keep[0][0] if len(result.keep) == 1 else result.start
            if len(result.keep) > 1:
                out["reorder"] = result.keep
            if cfg.text_hook and result.text_hook:
                out["plan_options"].update(hook_text=result.text_hook, hook_text_s=cfg.text_hook_seconds,
                                           hook_text_y=shook.text_position(visual, out["start"]))
    prefer_max_s, max_s = cfg.prefer_max_s, cfg.max_s
    if cfg.adaptive_length:
        from ..shorts import length as slength

        text = " ".join(w["text"] for w in words if w["end"] > out["start"] + 1e-6 and w["start"] < out["end"] - 1e-6)
        lplan = slength.target(text, platforms or ["youtube"], learned_band=learned_band, floor_s=cfg.min_s,
                               ceiling_s=cfg.max_s)
        prefer_max_s, max_s = lplan.prefer_max_s, lplan.max_s
        out["record"]["length_plan"] = lplan.to_dict()
    if cfg.loop_seam or cfg.adaptive_length:
        lcfg = sloop.LoopConfig(threshold=cfg.loop_threshold, search_s=cfg.loop_search_s, min_duration_s=cfg.min_s,
                                prefer_max_s=prefer_max_s, max_duration_s=max_s)
        pacing = (float(scores.get("emotion", 0.5)) + float(scores.get("clarity", 0.5))) / 2
        plan = sloop.choose_end(words, out["start"], out["end"], pacing=pacing, cfg=lcfg)
        out["end"] = plan.end
        if not cfg.loop_seam:  # adaptive length only: choose the end, no blend
            plan.bridge_s = 0.0
            plan.changes = [c for c in plan.changes if "blend" not in c]
        out["record"]["loop"] = plan.to_dict()
        if cfg.loop_seam:
            out["plan_options"]["fade_out"] = False  # a loop must not end in black
    if getattr(cfg, "complete_moments", True):
        from ..shorts import payoff as spayoff

        scenes = analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else []
        events = analyses.get("audio_events") if isinstance(analyses.get("audio_events"), list) else []
        visual = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
        source_end = max((w["end"] for w in words), default=None)
        if scenes:
            source_end = max(source_end or 0.0, max(float(s.get("end", 0.0)) for s in scenes))
        moment = spayoff.complete(words, out["start"], out["end"], scenes=scenes, events=events, visual=visual,
                                  max_s=max(cfg.max_s, max_s), source_end=source_end)
        if moment.end > out["end"]:
            out["end"] = moment.end
            out["record"]["moment"] = moment.to_dict()
    span_text = " ".join(w["text"] for w in words if w["end"] > out["start"] + 1e-6 and w["start"] < out["end"] - 1e-6)
    if cfg.kinetic_captions and span_text:
        from ..shorts import captions as scaptions

        out["plan_options"]["caption_power"] = scaptions.power_scores(span_text, idf=scaptions.source_idf(words))
    if cfg.packaging_variants and span_text:
        from ..shorts import packaging as spack

        frames = spack.first_frame_texts(span_text, spack.PackagingConfig(first_frame_words=cfg.first_frame_words))
        if ab_arm and ab_arm.get("dimension") == "first_frame" and ab_arm.get("arm") == "B" and len(frames) > 1:
            frames = [frames[1], frames[0], *frames[2:]]  # A/B test: this clip carries the second option
        out["record"]["first_frame_texts"] = frames
        if cfg.text_hook and frames:
            # The first frame is the thumbnail on Shorts: 1-2 big words, made from the clip's own words.
            visual = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
            out["plan_options"].update(hook_text=frames[0], hook_text_s=cfg.text_hook_seconds,
                                       hook_text_y=shook.text_position(visual, out["start"]), fade_in=False)
            out["record"]["first_frame_text"] = frames[0]
            hook = out["record"].get("hook")
            if hook is not None:
                scenes = analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else []
                after = shook.score_opening(words, out["start"], out["end"], visual=visual, scenes=scenes,
                                            has_video=has_video, text_hook=frames[0],
                                            cfg=shook.HookConfig(threshold=cfg.hook_threshold,
                                                                 max_first_line_s=cfg.max_first_line_s))
                hook.update(text_hook=frames[0], after=after.to_dict())
    if ab_arm and ab_arm.get("dimension") == "hook" and ab_arm.get("arm") == "B" and out["plan_options"].get("hook_text"):
        # A/B test of the hook style: this clip opens without on-screen text (spoken opening only).
        out["record"]["text_hook_removed_for_test"] = out["plan_options"].pop("hook_text")
        out["record"].pop("first_frame_text", None)
    if ab_arm:
        out["record"]["ab"] = ab_arm
    return out


def apply_rehook(plan, words: list[dict], cfg, *, visual: list, seed: str) -> dict:
    """Add the re-hook (punch-in zoom and a text line before the exit point) to an edit plan;
    returns the retention plan that is stored on the clip."""
    from ..shorts import hook as shook
    from ..shorts import retention as sret

    out_words = [{"text": w.text, "start": w.start, "end": w.end} for w in render.remap_words(words, plan.keep)]
    rcfg = sret.RehookConfig(window_s=(cfg.rehook_from_s, cfg.rehook_to_s), min_clip_s=cfg.rehook_min_clip_s,
                             zoom=cfg.rehook_zoom, text=cfg.rehook_text, framing=cfg.rehook_framing)
    rplan = sret.plan_rehook(out_words, plan.output_duration, cfg=rcfg, seed=seed)
    if rplan.zoom:
        plan.zoom_windows.append(list(rplan.zoom))
    if rplan.text:
        y = shook.text_position(visual, sret.source_time(plan.keep, rplan.text_start or 0.0))
        plan.overlays.append({"text": rplan.text, "start": rplan.text_start, "seconds": rplan.text_seconds, "y": y})
    return rplan.to_dict()


def export_transcript(words: list[dict], key: str, *, project_id) -> dict:
    """The clip's full spoken transcript as plain text (one sentence per line), kept with the clip
    for search, titles and descriptions."""
    from ..media import textutils as tu
    from ..shorts import packaging as spack

    lines = [s.text.strip() for s in tu.sentences(words)]
    text = "\n".join(lines) + "\n"
    path = _writable(key)
    path.write_text(text, encoding="utf-8")
    _commit(key, path)
    with session_scope() as db:
        asset = _asset(db, kind="transcript", key=key, project_id=project_id, mime="text/plain", path=path,
                       info={"format": "txt", "words": len(words)})
        asset_id = str(asset.id)
    joined = " ".join(lines)
    return {"transcript_asset_id": asset_id, "transcript_key": key, "words": len(words),
            "keyword": spack.focus_keyword(joined), "keywords": tu.keywords(spack.content_text(joined), top_k=8)}


def reorder_keep(keep: list[tuple[float, float]], outline: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Put the kept intervals in the order of ``outline`` (the hook's "open on the question"
    order), cutting intervals at the outline's boundaries."""
    ordered: list[tuple[float, float]] = []
    for oa, ob in outline:
        for a, b in keep:
            pa, pb = max(a, oa), min(b, ob)
            if pb - pa > 0.05:
                ordered.append((round(pa, 3), round(pb, 3)))
    return ordered or keep


def finish_loop(video: Path, duration_s: float, shorts_plan: dict, *, has_audio: bool) -> None:
    """After rendering: measure how alike the last and first frames are, and blend them when the
    cut doesn't loop on its own."""
    from ..shorts import loop as sloop

    record = shorts_plan["record"].get("loop")
    if not record:
        return
    similarity = sloop.frame_similarity(video)
    record["visual_similarity"] = similarity
    if record.get("bridge_s"):
        bridged = video.with_name(video.stem + "_loop.mp4")
        try:
            sloop.bridge(video, bridged, record["bridge_s"], duration_s, has_audio=has_audio)
            bridged.replace(video)
            record["bridged"] = True
        except Exception as exc:  # noqa: BLE001 - keep the un-bridged render, say why
            record["bridged"] = False
            record.setdefault("changes", []).append(f"bridge failed: {exc}"[:200])
