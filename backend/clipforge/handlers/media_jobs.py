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
import threading
import uuid
from pathlib import Path

from sqlalchemy import case, select

from ..config import get_settings
from ..db.base import session_scope
from ..db.models import (
    Analysis,
    Clip,
    Job,
    LibraryItem,
    MediaAsset,
    Project,
    Render,
    Source,
    Transcript,
    TranscriptChunk,
)
from ..ingestion import acquire as acq
from ..jobs.registry import Cancelled, JobContext, PermanentError, RetryableError, handler
from ..media import analysis, colour, ffmpeg_tools, render, speech, subtitles, thumbnails, transcription
from ..media import qc as qclib
from ..services import app_settings
from ..storage import asset_present, get_storage, space
from ..vendor.autoclip import ffmpeg as vff

log = logging.getLogger(__name__)


def _local(key: str) -> Path:
    return get_storage().local_path(key)


def _writable(key: str) -> Path:
    storage = get_storage()
    return storage.path_for_write(key) if hasattr(storage, "path_for_write") else storage.cache.path_for_write(key)


def _commit(key: str, path: Path) -> int:
    return get_storage().put_file(path, key)


def _asset(db, *, kind: str, key: str, source_id=None, project_id=None, mime: str, path: Path, **info) -> MediaAsset:
    asset = MediaAsset(kind=kind, storage_key=key, source_id=source_id, project_id=project_id, mime=mime,
                       size_bytes=path.stat().st_size, info=info.pop("info", {}), **info)
    db.add(asset)
    db.flush()
    return asset


# ------------------------------------------------------------------- acquire
def _stopped_download(ctx: JobContext, work: Path) -> Cancelled:
    """The owner stopped or paused a download. Pause, or Stop with "Keep what's downloaded", keeps what
    arrived so Resume / Start again continues it; a plain Stop removes it. Raises what the job's flags
    say (the worker records it as paused or stopped, never as failed), else returns Cancelled to raise."""
    if not ctx.flags.get("lost"):  # handed to another worker: the files are its business now
        keep = bool(ctx.flags.get("pause") or ctx.flags.get("keep"))
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
        ctx.save_checkpoint(partial_kept=keep)
    ctx.check()
    return Cancelled()


@handler("source.acquire", queue="default", needs_secrets=True)
def acquire_job(ctx: JobContext) -> dict:
    ctx.progress(0.1, label="Fetching available source data", stage="acquire")
    source_id = uuid.UUID(ctx.payload["source_id"])
    resume = bool(ctx.checkpoint.get("partial_kept"))
    with session_scope() as db:
        source = db.get(Source, source_id)
        if source.media_asset_id and source.media_status == "available" and \
                asset_present(db.get(MediaAsset, source.media_asset_id)):
            # Fetched before (a retried or changed run): not downloaded again.
            ctx.event("Reusing the video fetched earlier", stage="acquire")
            return {"media_asset_id": str(source.media_asset_id),
                    "method": (ctx.payload.get("access") or {}).get("method"), "reused": True}
        try:
            result = acq.acquire(db, source, ctx.payload["access"],
                                 on_progress=lambda f, detail: ctx.progress(0.1 + 0.85 * f, label="Downloading video",
                                                                            detail=detail),
                                 cancelled=ctx.stopping, resume=resume)
        except acq.AcquisitionStopped:
            result = None
        except acq.AcquisitionError as exc:
            if exc.retryable:
                raise RetryableError(str(exc)) from exc
            raise PermanentError(str(exc), code="acquire", details={"state": exc.state}) from exc
    if result is None:
        raise _stopped_download(ctx, acq.work_dir(source_id))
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
    if ctx.checkpoint.get("partial_kept") and work.is_dir():
        ctx.event("Continuing the download from where it stopped", stage="acquire")
    else:
        shutil.rmtree(work, ignore_errors=True)
    ctx.progress(0.02, label="Downloading video", stage="acquire")
    def room(expected: int) -> str | None:
        short = space.problem(expected)
        return str(short) if short else None

    from ..services import updates

    try:
        with updates.downloader():  # (0.8) an updated yt-dlp, when the owner pressed Update the downloader
            result = public_download.download(
                url, work, max_bytes=settings.max_download_mb * 1024 * 1024,
                max_seconds=settings.max_source_duration_hours * 3600,
                cache_dir=settings.data_dir / "cache" / "yt-dlp",
                on_progress=lambda f, _label, detail=None: ctx.progress(0.02 + 0.93 * f, label="Downloading video",
                                                                        detail=detail),
                cancelled=ctx.stopping, room=room)
    except public_download.DownloadError as exc:
        if exc.detail == "cancelled":
            raise _stopped_download(ctx, work) from None
        shutil.rmtree(work, ignore_errors=True)
        if exc.detail == "disk_space":
            raise PermanentError(str(exc), code="disk_space", label="Not enough disk space") from exc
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
    try:
        space.check(src.stat().st_size, stored=True)  # the edit copy, proxy, speech audio and Shorts
    except space.NotEnoughSpace as exc:
        raise PermanentError(str(exc), code="disk_space", label="Not enough disk space") from exc
    try:
        info = ffmpeg_tools.probe(src)
        ffmpeg_tools.validate_source(info)
    except ffmpeg_tools.MediaError as exc:
        raise PermanentError(str(exc), code=exc.code, label="Source unavailable") from exc
    if not info.has_audio:
        raise PermanentError("The media has no audio track, so there is nothing to transcribe or clip from speech.",
                             code="no_audio")
    base = f"sources/{source_id}"
    mez_key = f"{base}/mezzanine.{'mp4' if info.has_video else 'm4a'}"
    mez_path = _writable(mez_key)
    ctx.progress(0.1, label="Preparing media", stage="prepare")
    proxy_key = f"{base}/proxy.mp4" if info.has_video else None
    proxy_path = _writable(proxy_key) if proxy_key else None
    asr_key = f"{base}/asr.wav"
    asr_path = _writable(asr_key)
    standard_colour = bool(_clips_setting("standard_colour", True))
    colour_report: dict = {}
    try:
        mez_info, prepared_by = _prepare_copy(ctx, src, info, mez_path, proxy_path, asr_path,
                                              standard_colour=standard_colour), "copy"
        if mez_info is None:  # the classic way: re-encode the edit copy, then proxy and speech audio from it
            prepared_by = "encode"
            mez_info = ffmpeg_tools.make_mezzanine(src, mez_path, info, cancelled=ctx.stopping,
                                                   on_progress=lambda f: ctx.progress(0.1 + 0.6 * f),
                                                   standard_colour=standard_colour, report=colour_report)
            if colour_report.get("colour"):
                ctx.event(f"Colours converted to standard BT.709: {colour_report['colour']}", stage="prepare",
                          data=colour_report)
            elif colour_report.get("colour_failed"):
                ctx.event(f"The colours ({colour_report['colour_failed']}) could not be converted, so they are kept "
                          "as they are (the 0.8.0 way)", stage="prepare", data=colour_report)
            if mez_info.has_video and proxy_path:
                ffmpeg_tools.make_proxy(mez_path, proxy_path, mez_info.duration_s, cancelled=ctx.stopping)
            ffmpeg_tools.extract_asr_audio(mez_path, asr_path, mez_info.duration_s, cancelled=ctx.stopping)
    except vff.Cancelled:
        if not ctx.flags.get("lost"):
            for partial in (mez_path, proxy_path, asr_path):
                if partial is not None:
                    partial.unlink(missing_ok=True)  # made again when it carries on
        raise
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
               info={"probe": mez_info.to_dict(), "original_probe": info.to_dict(), "prepared_by": prepared_by,
                     **({"colour": colour_report} if colour_report else {})})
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
                  asr_path: Path, *, standard_colour: bool = True):
    """Settings → Clips → "Keep the original picture": copy an edit-ready original instead of
    re-encoding it (media/smart_source.py). ``None`` when the classic way must be used."""
    from ..media import smart_source

    with session_scope() as db:
        mode = app_settings.get_section(db, "clips").prepare_mode
    if mode != "smart":
        return None
    try:
        check = smart_source.can_copy(src, info, standard_colour=standard_colour)
    except Exception as exc:  # noqa: BLE001 - a stalled or failing ffprobe: the classic way still works
        log.info("Could not check the original for copying, re-encoding instead: %s", exc)
        ctx.event("Preparing with a fresh encode: the video could not be checked for copying", stage="prepare")
        return None
    if not check.ok:
        ctx.event(f"Preparing with a fresh encode: {check.reason}", stage="prepare")
        return None
    report: dict = {}
    try:
        out = smart_source.prepare_copy(src, mez_path, proxy_path, asr_path, info, cancelled=ctx.stopping,
                                        on_progress=lambda f: ctx.progress(0.1 + 0.8 * f), report=report)
    except ffmpeg_tools.MediaError as exc:
        log.info("Copy preparation failed, re-encoding instead: %s", exc)
        ctx.event("The original picture could not be kept as it is, so it is re-encoded", stage="prepare")
        for leftover in (mez_path, proxy_path, asr_path):
            if leftover is not None:
                leftover.unlink(missing_ok=True)  # a linked edit copy: only this name goes, the original stays
        return None
    ctx.event("Original picture kept as it is (no re-encode): faster, and the Shorts are sharper"
              + ("; the sound is kept as it is too" if report.get("audio") == "copied" else "")
              + ("; the original file is the edit copy, so no second copy takes disk space"
                 if report.get("file") == "linked" else ""), stage="prepare", data=report)
    return out


# ---------------------------------------------------------------- transcribe
def _clips_setting(name: str, default):
    """One Settings → Clips value (``default`` when settings can't be read, e.g. on the first start)."""
    try:
        with session_scope() as db:
            return getattr(app_settings.get_section(db, "clips"), name, default)
    except Exception:  # noqa: BLE001 - a setting must never stop a job
        return default


def _reusable(source_id: uuid.UUID, language: str, engine, *, strict: bool,
              language_changed: bool = False) -> Transcript | None:
    """A finished transcript of this source to use instead of transcribing again.

    ``strict`` (0.8, Settings → Clips → *Reuse a transcript only from the same speech model*): only one in
    the same language (any, for "auto") made by the same engine and model (when an engine is usable), so
    a newer model or another language really transcribes again. Off: 0.7's rule, the newest one (in the
    asked language only after Change… to another language)."""
    with session_scope() as db:
        saved = db.execute(select(Transcript).where(Transcript.source_id == source_id, Transcript.status == "completed",
                                                    Transcript.origin == "asr").order_by(Transcript.created_at.desc())).scalars()
        for done in saved:
            if ((strict or language_changed) and language != "auto"
                    and speech.normalize_language(done.language) != language):
                continue
            # The model a transcript in its language is made with now (0.8: Urdu may have its own).
            expected = (engine.label_for(speech.normalize_language(done.language)) if hasattr(engine, "label_for")
                        else engine.model_label) if engine is not None else None
            if strict and engine is not None and (done.engine != engine.name or (done.model or "") != (expected or "")):
                continue
            db.expunge(done)
            return done
    return None


@handler("media.transcribe", queue="media")
def transcribe_job(ctx: JobContext) -> dict:
    source_id = uuid.UUID(ctx.payload["source_id"])
    # "urdu" -> "ur", "" -> "auto". 0.8: no language given means detect it (0.7 assumed English).
    language = speech.normalize_language(ctx.payload.get("language") or "auto")
    force = bool(ctx.payload.get("force_new"))  # Transcribe again: never reuse
    changed = bool(ctx.payload.get("language_changed"))
    strict = bool(_clips_setting("reuse_same_speech_model", True))
    try:
        engine = transcription.select_engine(language)
    except transcription.TranscriptionUnavailable as exc:
        done = None if force else _reusable(source_id, language, None, strict=strict, language_changed=changed)
        if done is not None:
            ctx.event(f"Reusing saved transcript ({done.engine}, {done.word_count} words)", stage="transcribe")
            return {"transcript_id": str(done.id), "engine": done.engine, "words": done.word_count,
                    "language": done.language, "reused": True}
        engine = _download_speech_model(ctx, language, exc)
    done = None if force else _reusable(source_id, language, engine, strict=strict, language_changed=changed)
    if done is not None:
        ctx.event(f"Reusing saved transcript ({done.engine}{' ' + done.model if done.model else ''}, "
                  f"{done.language or 'language not detected'}, {done.word_count} words)", stage="transcribe")
        return {"transcript_id": str(done.id), "engine": done.engine, "words": done.word_count,
                "language": done.language, "reused": True}
    try:
        return _transcribe(ctx, source_id, language, engine, same_model=strict)
    finally:
        transcription.release_models()  # free the model's memory for rendering in this worker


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


def _transcribe(ctx: JobContext, source_id: uuid.UUID, language: str, engine, *, same_model: bool = False) -> dict:
    asr_key = f"sources/{source_id}/asr.wav"
    wav = _local(asr_key)
    if hasattr(engine, "for_job"):
        engine = engine.for_job()  # this transcription's language and model, not every job's
        engine.use_language(language)
    labels = engine.labels() if hasattr(engine, "labels") else {engine.model_label}
    with session_scope() as db:
        # A stopped or paused transcription carries on where it ended: with the same engine (0.8, with
        # ``same_model``: and the same model and asked language, so one transcript never mixes two).
        running = select(Transcript).where(Transcript.source_id == source_id, Transcript.engine == engine.name,
                                           Transcript.status == "running").order_by(Transcript.created_at.desc())
        transcript = next((t for t in db.execute(running).scalars()
                           if not same_model or ((t.model or "") in labels
                                                 and (t.language or "auto") == language)), None)
        if transcript is None:
            transcript = Transcript(source_id=source_id, origin="asr", engine=engine.name, model=engine.model_label,
                                    language=language, status="running", word_level=True)
            db.add(transcript)
            db.flush()
            for idx, (start, end) in enumerate(transcription.plan_chunks(wav)):
                db.add(TranscriptChunk(transcript_id=transcript.id, idx=idx, start_s=start, end_s=end))
        transcript_id = transcript.id
        transcript_model = transcript.model
        chunks = db.execute(select(TranscriptChunk).where(TranscriptChunk.transcript_id == transcript_id)
                            .order_by(TranscriptChunk.idx)).scalars().all()
        plan = [(c.id, c.idx, c.start_s, c.end_s, c.status) for c in chunks]
    total = len(plan)
    file_detection = _detect_once(ctx, transcript_id, wav, language, engine)
    chunk_language = (file_detection or {}).get("language") or language
    if hasattr(engine, "use_language"):
        _language_model(ctx, engine, transcript_id, transcript_model, chunk_language,
                        begun=any(status == "done" for *_, status in plan))
    ctx.progress(0.0, label="Transcribing", stage="transcribe",
                 message=f"Transcribing with {engine.name} ({total} chunk{'s' if total != 1 else ''})")
    # WhisperX: one process, its models loaded once for every chunk (0.8). Stop and Pause end the part
    # being recognised within a second or two; it is recognised again when the job carries on.
    with engine.session(), transcription.stop_when(ctx.stopping):
        for n, (chunk_id, idx, start, end, status) in enumerate(plan):
            if status == "done":
                continue
            ctx.check()
            try:
                words = engine.transcribe(wav, start, end, chunk_language)
            except transcription.Stopped:
                ctx.check()
                raise Cancelled() from None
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
        detected = dict(file_detection or getattr(engine, "last_detection", {}) or {})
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
        raise PermanentError("No speech was recognised in this media.", code="no_speech")
    return {"transcript_id": str(transcript_id), "engine": engine.name, "model": engine.model_label,
            "words": len(deduped), "language": resolved_language, "hesitations": stats.get("hesitations", 0),
            "cleanup": cleanup, "reused": False}


def _language_model(ctx: JobContext, engine, transcript_id: uuid.UUID, transcript_model: str | None,
                    language: str, *, begun: bool) -> None:
    """(0.8) Use the speech model made for the transcript's language (Settings → Clips → Speech model for
    Urdu), downloading it once when it is chosen but missing. A transcript already begun carries on with
    the model it began with (one transcript never mixes two models). Never fails the job: without the
    language's model the standard one is used, and the job says so."""
    engine.use_language(language)
    if begun:
        if (transcript_model or "") != engine.model_label:
            engine.pin(transcript_model)
        return
    missing = engine.language_model_missing(language)
    if missing:
        if not get_settings().auto_download_speech_model:
            ctx.event(f"The {missing} speech model chosen for this language is not downloaded: the standard model is "
                      f"used (download it with `clipforge download-models --whisper-model {missing}`)",
                      stage="transcribe")
        else:
            ctx.progress(0.0, label="Downloading the speech model", stage="transcribe",
                         message=f"Downloading the {missing} speech model for this language (one time)")

            def report(done: int, total: int) -> None:
                if total:
                    ctx.progress(min(0.99, done / total), label="Downloading the speech model",
                                 message=f"Speech model {missing}: {done >> 20} of {total >> 20} MB (one time)")

            problem = _model_download(ctx, missing, report)
            if problem is None:
                ctx.event(f"Downloaded the {missing} speech model for this language", stage="transcribe")
            else:
                ctx.event(f"Could not download the {missing} speech model ({problem}); the standard model is used",
                          stage="transcribe")
    if (transcript_model or "") != engine.model_label:
        with session_scope() as db:
            db.get(Transcript, transcript_id).model = engine.model_label
        ctx.event(f"Speech model for this language: {engine.model_label}", stage="transcribe")


def _model_download(ctx: JobContext, size: str, report) -> str | None:
    """Download (and convert) a language's speech model on a helper thread while the job keeps listening
    for Stop and Pause, which take effect within a second as for a video's download: Pause, or Stop with
    "Keep what's downloaded", keeps what arrived for next time; a plain Stop removes it. Returns None
    once the model is installed, else why it is not (never raises for a failed download)."""
    from ..media import models

    stop, discard = threading.Event(), threading.Event()
    outcome: dict = {}

    def run() -> None:
        try:
            models.install_faster_whisper(size, on_progress=report, should_stop=stop.is_set)
        except models.DownloadStopped as exc:
            outcome["error"] = exc
            if discard.is_set():  # a plain Stop: what arrived goes (unless another download is using it)
                models.discard_download(size)
        except Exception as exc:  # noqa: BLE001 - handed to the job's thread
            outcome["error"] = exc

    helper = threading.Thread(target=run, name=f"speech-model-{size}", daemon=True)
    helper.start()
    while helper.is_alive():
        helper.join(0.25)
        if helper.is_alive() and ctx.stopping():
            if not (ctx.flags.get("lost") or ctx.flags.get("pause") or ctx.flags.get("keep")):
                discard.set()
            stop.set()  # the download ends after the piece it is reading; the job does not wait for a slow one
            helper.join(0.5)
            ctx.check()  # raises: stopped, paused or handed to another worker
    error = outcome.get("error")
    if isinstance(error, models.DownloadStopped):  # asked to stop between two looks
        ctx.check()
    return None if error is None else str(error) or type(error).__name__


def _detect_once(ctx: JobContext, transcript_id: uuid.UUID, wav: Path, language: str, engine) -> dict | None:
    """For "auto": the file's language, detected once from 5 stretches spread over it, so every part is
    recognised in it. Kept in the job's checkpoint until the transcript is finished (then on the
    transcript and in its file), so a paused or stopped job carries on in the same language. An unsure
    result (below 50%), an engine that can't tell, or Settings → *Detect the language once per video*
    off: None, and each part detects its own language as in 0.7."""
    if language != "auto" or not _clips_setting("detect_language_once", True):
        return None
    saved = (ctx.checkpoint or {}).get("language_detection") or {}
    if saved.get("transcript_id") == str(transcript_id):
        return None if saved.get("unclear") else {**saved, "resumed": True}
    ctx.progress(0.0, label="Transcribing", stage="transcribe", message="Detecting the spoken language")
    try:
        with transcription.stop_when(ctx.stopping):
            found = engine.detect_file_language(wav)
    except transcription.Stopped:
        ctx.check()
        raise Cancelled() from None
    except Exception as exc:  # noqa: BLE001 - fall back to detecting per part (0.7's way); never fail for it
        log.warning("Language detection for the whole file failed: %s", exc)
        return None
    if not found:
        return None
    from ..media.speech import LANGUAGE_LABELS

    label = LANGUAGE_LABELS.get(found["language"], found["language"])
    unclear = found["probability"] < 0.5
    ctx.save_checkpoint(language_detection={**found, "transcript_id": str(transcript_id), "unclear": unclear})
    if unclear:
        ctx.event(f"Spoken language unclear (most likely {label}, {found['probability']:.0%}): each part is "
                  "detected on its own", stage="transcribe", data={"language_detection": found})
        return None
    ctx.event(f"Spoken language: {label} ({found['probability']:.0%} sure, from {len(found['samples'])} "
              "samples across the video)", stage="transcribe", data={"language_detection": found})
    return found


# ------------------------------------------------------------------- analyze
@handler("media.analyze", queue="media")
def analyze_job(ctx: JobContext) -> dict:
    source_id = uuid.UUID(ctx.payload["source_id"])
    has_video = bool(ctx.payload.get("has_video", True))
    with session_scope() as db:
        done = {a.kind for a in db.execute(select(Analysis).where(Analysis.source_id == source_id)).scalars()}
    stop = ctx.stopping  # Stop and Pause end the analysis running now; it runs again when the job carries on
    steps = [("audio_events", lambda: analysis.audio_events(_local(f"sources/{source_id}/asr.wav"), cancelled=stop))]
    if has_video:
        steps = [("scenes", lambda: analysis.detect_scenes(_local(f"sources/{source_id}/proxy.mp4"), cancelled=stop)),
                 ("visual", lambda: analysis.visual_features(_local(f"sources/{source_id}/proxy.mp4"), cancelled=stop)),
                 *steps]
    summary = {}
    for n, (kind, fn) in enumerate(steps):
        ctx.check()
        if kind in done:
            summary[kind] = "reused"
            continue
        ctx.progress(n / len(steps), label="Analyzing", stage="analyze", message=f"Analyzing {kind.replace('_', ' ')}")
        try:
            data = fn()
        except analysis.Stopped:
            ctx.check()
            raise Cancelled() from None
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
        return {"mezzanine": _local(mez.storage_key), "has_video": bool(mez.width), "duration": mez.duration_s or 0.0,
                # The probe saved when the edit copy was made: no ffprobe run per clip.
                "probe": ffmpeg_tools.probe_from((mez.info or {}).get("probe"))}


def load_words(source_id: uuid.UUID, language: str | None = None, *, transcript_id: str | None = None) -> list[dict]:
    """The words of the source's transcript: ``transcript_id`` (the one the transcription step just
    made or chose to reuse) when it is finished, else word-level first, then the one in ``language`` (a
    video whose language was changed with Change… has one per language), then the newest."""
    wanted = speech.normalize_language(language) if language else "auto"
    order = [Transcript.word_level.desc(), Transcript.created_at.desc()]
    if wanted != "auto":
        order.insert(1, case((Transcript.language == wanted, 0), else_=1))
    with session_scope() as db:
        transcript = None
        if transcript_id:
            chosen = db.get(Transcript, uuid.UUID(str(transcript_id)))
            if chosen is not None and chosen.source_id == source_id and chosen.status == "completed":
                transcript = chosen
        if transcript is None:
            transcript = db.execute(select(Transcript).where(Transcript.source_id == source_id,
                                                             Transcript.status == "completed")
                                    .order_by(*order)).scalars().first()
        if transcript is None:
            return []
        key = transcript.storage_key
    return json.loads(_local(key).read_text(encoding="utf-8"))["words"]


def spoken_language(source_id: uuid.UUID, requested: str | None) -> str:
    """The language captions are checked against: what was asked for, or (for "auto") what the
    speech engine detected; "auto" when neither is known."""
    wanted = speech.normalize_language(requested)
    if wanted != "auto":
        return wanted
    with session_scope() as db:
        detected = db.execute(select(Transcript.language).where(Transcript.source_id == source_id,
                                                                Transcript.status == "completed")
                              .order_by(Transcript.created_at.desc())).scalars().first()
    return speech.normalize_language(detected)


#: Analyses kept per moment ("t") or per shot ("start"/"end"): a render reads only the part around
#: its clip. The audio profile is read whole (its loudness levels are compared across the video).
TIMED_ANALYSES = ("visual", "audio_events")
SPAN_ANALYSES = ("scenes",)
#: Around a clip this much is read: more than any look outside the clip (the hook's runway, other
#: openings, the loop's ending) reaches.
ANALYSIS_MARGIN_S = 300.0


def load_analysis(source_id: uuid.UUID, window: tuple[float, float] | None = None) -> dict:
    """The source's stored analyses; with ``window`` (source seconds), the timed ones only for that
    stretch, cut out by the database (a 3-hour video's samples are not all read for one clip)."""
    with session_scope() as db:
        if window is None:
            return {a.kind: a.data for a in db.execute(select(Analysis).where(Analysis.source_id == source_id)).scalars()}
        from sqlalchemy import and_, case, cast, func, literal_column, type_coerce
        from sqlalchemy.dialects.postgresql import JSONB

        data = cast(Analysis.data, JSONB)
        bounds = func.jsonb_build_object("a", float(window[0]), "b", float(window[1]))
        sliced = type_coerce(case(
            (and_(Analysis.kind.in_(TIMED_ANALYSES), func.jsonb_typeof(data) == "array"),
             func.jsonb_path_query_array(data, literal_column("'$[*] ? (@.t >= $a && @.t <= $b)'::jsonpath"), bounds)),
            (and_(Analysis.kind.in_(SPAN_ANALYSES), func.jsonb_typeof(data) == "array"),
             func.jsonb_path_query_array(data, literal_column("'$[*] ? (@.end >= $a && @.start <= $b)'::jsonpath"),
                                         bounds)),
            else_=data), JSONB)
        return {kind: value for kind, value in db.execute(select(Analysis.kind, sliced)
                                                          .where(Analysis.source_id == source_id)).all()}


def analysis_window(start: float, end: float, timeline: list[dict] | None) -> tuple[float, float]:
    """The stretch of stored analysis a render of [start, end] (or of its timeline) reads."""
    lo, hi = start, end
    for seg in timeline or []:
        lo, hi = min(lo, float(seg["start_s"])), max(hi, float(seg["end_s"]))
    return max(0.0, lo - ANALYSIS_MARGIN_S), hi + ANALYSIS_MARGIN_S


def output_time(keep: list[tuple[float, float]], source_t: float) -> float:
    """Where a moment of the video (its own seconds) is in the Short; 0 when the Short does not show it."""
    offset = 0.0
    for a, b in keep:
        if a <= source_t <= b:
            return offset + (source_t - a)
        offset += b - a
    return 0.0


def clip_look(mezzanine: Path, plan, info, *, faces: bool, enabled: bool, cancelled=None, shake: bool = False):
    """One read of the clip for faces, shot changes and the cover (media/clipscan.py) — and its camera
    shake when ``shake`` — kept for its other shapes and re-renders; None (read the 0.7 way) when
    switched off or when it fails."""
    if not enabled or info is None or not info.has_video:
        return None
    from ..media import clipscan

    try:
        return clipscan.look(mezzanine, clip_start=plan.clip_start, clip_end=plan.clip_end, keep=plan.keep,
                             probe=info, faces=faces, shake=shake, cancelled=cancelled)
    except vff.Cancelled:
        raise
    except Exception as exc:  # noqa: BLE001 - the 0.7 way still works; logged
        log.warning("Reading the clip once failed (%s); reading it the 0.7 way", exc)
        return None


@handler("media.render", queue="media")
def render_job(ctx: JobContext) -> dict:
    clip_id = uuid.UUID(ctx.payload["clip_id"])
    options = ctx.payload.get("options", {})
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        project = db.get(Project, clip.project_id)
        source_id = clip.source_id
        project_id = project.id
        start, end, rank, hook = clip.start_s, clip.end_s, clip.rank, clip.hook
        cold_open_choice = (clip.shorts or {}).get("cold_open_choice")
        # CLIPFORGE 2.0: an editorial timeline (segments in play order) decides the cut.
        timeline = (clip.editorial or {}).get("segments") or None
        clips_cfg = app_settings.get_section(db, "clips")
        shorts_cfg = app_settings.get_section(db, "shorts")
        platforms = project.request.get("platforms") or app_settings.get_section(db, "publishing").platforms
        ab_arm = None
        if _ab_applies(shorts_cfg):
            from ..shorts import abtest

            ab_arm = abtest.assign(db, clip_id, shorts_cfg.ab_test, shorts_cfg.ab_min_per_arm)
        learned_band = None
        if shorts_cfg.adaptive_length and shorts_cfg.retention_loop:
            from ..analytics import retention

            learned_band = retention.best_length_band(db, shorts_cfg)
        brand = app_settings.get_section(db, "brand")
        aspects = project.request.get("aspects") or clips_cfg.aspects
        scores = dict(clip.scores or {})
        if options.get("supersede_older"):
            # Change… to other captions or B-roll: what was rendered before this job was made is made again
            # (not what an earlier attempt of this job rendered).
            cutoff = db.get(Job, ctx.job_id).created_at
            for old in db.execute(select(Render).where(Render.clip_id == clip_id, Render.status == "done",
                                                       Render.created_at < cutoff)).scalars():
                old.status = "superseded"
            db.flush()
        done = {r.aspect for r in db.execute(select(Render).where(Render.clip_id == clip_id, Render.status == "done")).scalars()}
        # Owner-licensed assets only (rights explicitly confirmed in the media library).
        library = {}
        if brand.watermark_library_item_id:
            item = db.get(LibraryItem, uuid.UUID(brand.watermark_library_item_id))
            if item is not None and item.rights_confirmed and item.kind == "logo" and item.asset_id:
                library["watermark_path"] = str(_local(db.get(MediaAsset, item.asset_id).storage_key))
        visual_cfg = app_settings.get_section(db, "visual")
        visual_request = dict(project.request.get("visual") or {})
        broll_library = _broll_library(db) if (visual_cfg.broll or visual_request.get("broll")) else []
        if clips_cfg.use_licensed_music:
            item = db.execute(select(LibraryItem).where(LibraryItem.kind == "music", LibraryItem.rights_confirmed.is_(True))
                              .order_by(LibraryItem.created_at.desc())).scalars().first()
            if item is not None and item.asset_id:
                library["music_path"] = str(_local(db.get(MediaAsset, item.asset_id).storage_key))
        options = {**library, **options}
    paths = _source_paths(source_id)
    words = load_words(source_id, language=speech.request_language(project.request))
    analyses = load_analysis(source_id, window=analysis_window(start, end, timeline))
    silences = [tuple(s) for s in (analyses.get("audio_profile") or {}).get("silences", [])]
    scene_cuts = [s["start"] for s in (analyses.get("scenes") or []) if isinstance(s, dict) and s.get("start", 0) > 0]
    settings = get_settings()
    work = settings.work_dir / "render" / str(clip_id)
    # The speech audio lets every cut be checked on the waveform (no clipped words).
    asr_wav = _local(f"sources/{source_id}/asr.wav")
    asr_wav = asr_wav if clips_cfg.refine_cuts and asr_wav.exists() else None
    info = (paths["probe"] or ffmpeg_tools.probe(paths["mezzanine"])) if paths["has_video"] else None
    src_fps = info.fps if info else None
    fps = render.output_fps(clips_cfg.output_fps, src_fps)
    if timeline:
        # The editor already chose the opening and the ending: the Shorts stages may score and
        # caption, but must not move them (no reconstruction, alternate openings or loop trims).
        shorts_cfg = shorts_cfg.model_copy(update={"hook_reconstruct": False, "alternate_hooks": False,
                                                   "alternate_hooks_apply": False, "loop_seam": False,
                                                   "adaptive_length": False, "tension_first": False,
                                                   "cold_open": False})
    shorts_plan = shorts_stage(words, analyses, start, end, has_video=paths["has_video"], scores=scores, cfg=shorts_cfg,
                               platforms=list(platforms), ab_arm=ab_arm, learned_band=learned_band,
                               cold_open_choice=cold_open_choice)
    start, end = shorts_plan["start"], shorts_plan["end"]
    results = []
    # Faces are looked for only when a shape needs them (a source already that shape is centre-cropped).
    want_faces = info is not None and any(render.needs_faces(info, a) for a in aspects if a not in done)
    best_src_t = None
    for n, aspect in enumerate(aspects):
        if aspect in done:
            continue
        ctx.check()
        ctx.progress(n / len(aspects), label="Rendering", stage="render", message=f"Rendering clip {rank} ({aspect})")
        plan_options = dict(
            remove_silences=options.get("remove_silences", clips_cfg.remove_silences),
            min_silence_s=clips_cfg.min_silence_to_cut_s, aspect=aspect,
            remove_hesitations=options.get("remove_filler_words", clips_cfg.remove_filler_words),
            remove_discourse=clips_cfg.cut_discourse_fillers,
            caption_style=options.get("caption_style") or ("kinetic" if shorts_cfg.kinetic_captions else None)
            or project.request.get("caption_style") or clips_cfg.caption_style,
            burn_captions=options.get("burn_captions", project.request.get("burn_captions", clips_cfg.burn_captions)),
            punch_in=clips_cfg.punch_in_zoom, loudness_lufs=clips_cfg.loudness_lufs,
            music=options.get("music_path"), music_db=clips_cfg.music_volume_db,
            watermark=options.get("watermark_path"), watermark_position=brand.watermark_position,
            caption_accent=brand.accent_color, wav=asr_wav, min_piece_s=clips_cfg.min_piece_s, fps=fps,
            interpolate=clips_cfg.frame_interpolation == "motion", framing=clips_cfg.framing,
            **shorts_plan["plan_options"])
        if timeline:
            plan = render.plan_timeline(timeline, silences, words, **plan_options)
        else:
            plan = render.plan_edits(start, end, silences, words, **plan_options)
        plan.smooth_camera, plan.render_quality = clips_cfg.smooth_camera, clips_cfg.render_quality
        plan.standard_colour, plan.stabilize = clips_cfg.standard_colour, clips_cfg.stabilize
        plan.clean_speech, plan.exact_loudness = clips_cfg.clean_speech, clips_cfg.exact_loudness
        plan.finish_picture, plan.auto_qc = clips_cfg.finish_picture, clips_cfg.auto_qc
        if plan.clean_speech:  # the sound analysis's windows inside the clip (music, laughter, applause)
            events = analyses.get("audio_events")  # not a list: the analysis failed, so the clip keeps its sound
            plan.audio_events = ([e for e in events if isinstance(e, dict) and isinstance(e.get("t"), (int, float))
                                  and start - 1.0 <= e["t"] <= end] if isinstance(events, list) else None)
        if shorts_plan.get("reorder"):
            plan.keep = reorder_keep(plan.keep, shorts_plan["reorder"])
        if shorts_cfg.rehook:
            visual = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
            shorts_plan["record"]["retention_plan"] = apply_rehook(plan, words, shorts_cfg, visual=visual, seed=str(clip_id))
        visual_plan = build_visual(plan, words, analyses, visual_cfg, timeline=timeline, mezzanine=paths["mezzanine"],
                                   has_video=paths["has_video"], library=broll_library, request=visual_request,
                                   info=info)
        look = clip_look(paths["mezzanine"], plan, info, faces=want_faces, enabled=clips_cfg.one_look,
                         cancelled=ctx.stopping, shake=clips_cfg.stabilize)
        slug = f"clip{rank:02d}_{aspect.replace(':', 'x')}"
        base_key = f"projects/{project_id}/clips/{clip_id}"
        video_key = f"{base_key}/{slug}.mp4"
        out_path = _writable(video_key)
        # Thumbnail moment: best frame inside the clip (once per clip: every shape shows the same moment),
        # mapped onto the edited timeline.
        if best_src_t is None:
            best_src_t = look.cover_time(start, end, scene_cuts) if look is not None else None
            if best_src_t is None:
                best_src_t = thumbnails.best_frame_time(paths["mezzanine"], start, end, scene_cuts=scene_cuts,
                                                        info=info) if paths["has_video"] else start
        existed = out_path.exists()

        def make(edit, crop=None, target=out_path, aspect=aspect, look=look, cover_t=best_src_t):
            """Render ``edit`` to ``target`` (the loop's ending and the quality check included)."""
            made = render.render(paths["mezzanine"], edit, words, target, work, has_video=paths["has_video"],
                                 has_audio=True, cancelled=ctx.stopping, still_at=output_time(edit.keep, cover_t),
                                 still_path=work / f"{target.stem}_frame.jpg", look=look, info=info, crop_path=crop)
            if look is not None:
                made["one_look"] = look.summary()
            if shorts_cfg.loop_seam and aspect == "9:16":
                finish_loop(target, edit.output_duration, shorts_plan, has_audio=True)
            return made, render.quality_check(target, expected_duration=edit.output_duration, aspect=aspect,
                                              loudness_target=edit.loudness_lufs,
                                              expected_fps=edit.fps if paths["has_video"] else None)

        try:
            decisions, qc = make(plan)
            if plan.auto_qc:  # checked, and made again when that fixes something (media/qc.py)
                ctx.progress(n / len(aspects), label="Rendering", stage="render",
                             message=f"Checking clip {rank} ({aspect})")
                plan, decisions, qc, _ = qclib.run(plan, decisions, qc, short=out_path, mezzanine=paths["mezzanine"],
                                                   words=words, look=look, has_video=paths["has_video"], make=make,
                                                   cancelled=ctx.stopping)
        except vff.Cancelled:  # Stop or Pause: this shape is rendered again when it carries on
            if not ctx.flags.get("lost"):
                if not existed:
                    out_path.unlink(missing_ok=True)
                for folder in (slug, f"{slug}.qc"):  # the second render's (media/qc.py) too
                    shutil.rmtree(work / folder, ignore_errors=True)
            raise
        out_t = output_time(plan.keep, best_src_t)
        if visual_plan is not None:
            decisions["visual"] = {"pacing": visual_plan.pacing, "notes": visual_plan.notes,
                                   "broll_suggestions": [b.model_dump() for b in visual_plan.broll_suggestions]}
        _commit(video_key, out_path)
        cues = subtitles.build_cues(decisions["words"])
        sub_report = subtitles.validate(cues, expected_language=spoken_language(source_id, speech.request_language(project.request)),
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
        thumb_path = thumbnails.compose(frame, _writable(thumb_key), size=size, text=options.get("thumbnail_text") or hook,
                                        accent=brand.accent_color)
        _commit(thumb_key, thumb_path)
        landscape_key = None
        if paths["has_video"] and aspect != "16:9":
            # An edit copy made by 0.8.0 from an HDR video is converted to standard colour here too.
            src_frame = thumbnails.extract_frame(paths["mezzanine"], best_src_t, work / f"{slug}_src.jpg",
                                                 vf=colour.to_standard(info, paths["mezzanine"])[0]
                                                 if clips_cfg.standard_colour and info is not None else None)
            landscape_key = f"{base_key}/{slug}_yt_thumb.jpg"
            thumbnails.compose(src_frame, _writable(landscape_key), size=(1280, 720),
                               text=options.get("thumbnail_text") or hook, accent=brand.accent_color)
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
                                edit_decisions={k: v for k, v in decisions.items()
                                                if k != "still" and not k.startswith("_")},
                                quality_report=qc, subtitle_report=sub_report.to_dict())
            db.add(render_row)
            db.flush()
            results.append({"aspect": aspect, "render_id": str(render_row.id), "qc_passed": qc["passed"],
                            "review_words": len(sub_report.review_words)})
        for folder in (slug, f"{slug}.qc"):
            shutil.rmtree(work / folder, ignore_errors=True)
    with session_scope() as db:
        repoint_packages(db, clip_id)
        clip = db.get(Clip, clip_id)
        clip.status = "rendered"
        if "cold_open" in (clip.shorts or {}) and "cold_open" not in shorts_plan["record"]:
            # Cold opens were switched off since the last render: its options no longer apply.
            clip.shorts = {k: v for k, v in clip.shorts.items() if k != "cold_open"}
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
    return {"renders": results, "hook": (shorts_plan["record"].get("hook") or {}).get("status")}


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
                 library: list, request: dict, info=None):
    """Stage 3 visual plan (motion, pacing, split-screen, B-roll) applied to the edit plan; None
    when every visual feature is off (the render is then exactly as before)."""
    wanted = cfg.motion_effects or cfg.pacing or cfg.split_screen != "off" or cfg.broll or any(request.values())
    if not wanted:
        return None
    from ..visual import plan as vplan

    src_size = None
    if has_video:
        info = info or ffmpeg_tools.probe(mezzanine)
        src_size = (info.width or 0, info.height or 0) if info.width and info.height else None
    try:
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
    landscape = next((a for a in db.execute(select(MediaAsset).where(
        MediaAsset.kind == "thumbnail", MediaAsset.info["clip_id"].astext == str(clip_id))
        .order_by(MediaAsset.created_at.desc())).scalars() if asset_present(a)), None)
    changed = 0
    for package in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip_id)).scalars():
        if package.render_id == vertical.id or package.status in ("published", "in_inbox"):
            continue
        if schedule.remote_publication(db, package.id) is not None:
            continue  # already uploaded to YouTube, waiting for its time
        package.render_id = vertical.id
        if package.platform == "youtube":
            package.subtitle_asset_id = vertical.srt_asset_id
            package.thumbnail_asset_id = landscape.id if landscape else vertical.thumbnail_asset_id
        else:
            package.cover_asset_id = vertical.thumbnail_asset_id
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
                 learned_band: str | None = None, cold_open_choice: dict | str | None = None) -> dict:
    """First-3-seconds hook and loop-seam decisions for one clip (source seconds), shared by every
    aspect ratio. With all Shorts switches off it changes nothing. ``ab_arm`` is this clip's A/B
    test arm ({dimension, arm}); ``learned_band`` the length band your retention numbers favour;
    ``cold_open_choice`` what the owner picked for the cold open ("off", or a line {start, end})."""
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
    if cfg.cold_open:
        cold_open(out, words, analyses, has_video=has_video, cfg=cfg, choice=cold_open_choice)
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


def cold_open(out: dict, words: list[dict], analyses: dict, *, has_video: bool, cfg,
              choice: dict | str | None = None) -> None:
    """(0.8) Cold open: a strong 1-3 s line from later in the clip plays first, then the clip runs
    from its start (the line is heard again in its place). Up to three options are stored on the
    clip so another can be picked; automatically the best is used only when it makes the first
    seconds at least as strong as the clip's own opening. Changes ``out`` in place."""
    from ..shorts import hook as shook

    visual = analyses.get("visual") if isinstance(analyses.get("visual"), list) else []
    scenes = analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else []
    events = analyses.get("audio_events") if isinstance(analyses.get("audio_events"), list) else []
    profile = analyses.get("audio_profile") if isinstance(analyses.get("audio_profile"), dict) else {}
    hcfg = shook.HookConfig(threshold=cfg.hook_threshold, max_first_line_s=cfg.max_first_line_s)
    start, end = out["start"], out["end"]
    record: dict = {"options": [], "applied": None, "choice": "off" if choice == "off" else
                    ("picked" if isinstance(choice, dict) else "auto")}
    out["record"]["cold_open"] = record
    if out.get("reorder"):
        record["note"] = "The opening already plays the clip's own question first, so no cold open was added."
        return
    try:
        options = shook.cold_open_options(words, start, end, visual=visual, scenes=scenes, events=events,
                                          levels_db=profile.get("levels_db"),
                                          level_step_s=float(profile.get("window_s") or 0.5), has_video=has_video,
                                          cfg=hcfg, max_s=cfg.cold_open_max_s)
    except Exception as exc:  # noqa: BLE001 - a cold open is an extra: the clip renders without one
        log.warning("Finding a cold open failed (%s); the clip opens as it is", exc)
        record["note"] = "Finding a cold open failed, so the clip opens as it is."
        return
    record["options"] = options
    own = shook.score_opening(words, start, end, visual=visual, scenes=scenes, has_video=has_video, cfg=hcfg).score
    record["own_opening_score"] = own
    line = None
    if choice == "off":
        record["note"] = "Cold open turned off for this clip."
    elif isinstance(choice, dict):
        a, b = float(choice.get("start", -1)), float(choice.get("end", -1))
        if start <= a < b <= end and b - a <= 6.0:
            line = next((o for o in options if abs(o["start"] - a) < 0.05 and abs(o["end"] - b) < 0.05), None) or {
                "start": round(a, 3), "end": round(b, 3), "text": " ".join(
                    w["text"] for w in words if w["start"] >= a - 0.05 and w["end"] <= b + 0.05)[:160]}
        else:
            record["note"] = "The picked line is no longer inside the clip, so the best one was used."
    if line is None and choice != "off" and options:
        best = options[0]
        if best["opening_score"] >= own and best["line_score"] >= 0.3:
            line = best
        elif "note" not in record:
            record["note"] = "The clip's own opening already hooks at least as well, so no cold open was added."
    if line is None:
        return
    out["reorder"] = [(line["start"], line["end"]), (start, end)]
    out["plan_options"]["fade_in"] = False
    record["applied"] = {"start": line["start"], "end": line["end"], "text": line.get("text", "")}
    after = shook.score_cold_open(words, (line["start"], line["end"]), start, end, visual=visual, scenes=scenes,
                                  has_video=has_video, cfg=hcfg)
    record["opening_score"] = after.score
    hook = out["record"].get("hook")
    if hook is not None:
        hook.setdefault("changes", []).append(f"cold open: “{record['applied']['text'][:60]}” plays first")
        hook["after"] = after.to_dict()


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
