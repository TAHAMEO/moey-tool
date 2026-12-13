"""The Brain's video-production workflow (LangGraph, checkpointed per job).

resolve ─┬─ full media / replay ─► acquire ► prepare ► (transcribe ∥ analyze) ► select ► render ► package ► publish_gate ► publish ► finalize
         ├─ transcript only ────► acquire ► transcript_moments ► finalize
         ├─ waiting for live ───► await_live (interrupt) ─► resolve
         └─ no usable access ───► report_access ► finalize

Heavy steps run as child jobs on specialist queues; the graph suspends with
LangGraph interrupts while they run and resumes from its checkpoint, so the
Brain keeps the whole execution state and nothing restarts from scratch.
"""

from __future__ import annotations

import logging
import operator
import uuid
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy import select

from ..brain.runtime import (
    ChildSpec,
    await_approval,
    await_children,
    get_checkpointer,
    job_context,
    run_graph_job,
)
from ..db.base import session_scope, utcnow
from ..db.models import Clip, MediaAsset, OutputPackage, Project, Render, Source
from ..ingestion import acquire as acq
from ..ingestion import resolver as rs
from ..jobs.registry import JobContext, PermanentError, RetryableError, handler
from ..media import highlights, metadata
from ..media.speech import request_language as speech_language
from ..services import app_settings
from ..storage import asset_present, get_storage
from .media_jobs import load_analysis, load_words

log = logging.getLogger(__name__)


class VideoState(TypedDict, total=False):
    project_id: str
    source_id: str
    access: dict
    acquired: dict
    prepared: dict
    transcript: dict
    clip_ids: list[str]
    packages: list[dict]
    approved: list[str]
    published: list[dict]
    outcome: str
    #: A run started by Change… (services/job_change.py): what to do again — "reselect" the clips,
    #: "rerender" them, recognise the speech again ("transcribe").
    change: dict
    notes: Annotated[list[str], operator.add]


# ------------------------------------------------------------------ helpers
def _set_project(project_id: str, *, status: str | None = None, label: str | None = None, **fields: Any) -> None:
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(project_id))
        if status:
            project.status = status
        if label:
            project.status_label = label
        for key, value in fields.items():
            setattr(project, key, value)


def _progress(config, fraction: float, label: str, stage: str, message: str | None = None) -> None:
    ctx = job_context(config)
    ctx.check()
    ctx.progress(fraction, label=label, stage=stage, message=message)


def _fail(state: VideoState, message: str, *, code: str, label: str = "Failed") -> None:
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(state["project_id"]))
        project.status = "failed"
        project.status_label = label
        project.errors = [*project.errors, {"code": code, "message": message, "at": utcnow().isoformat()}]
    raise PermanentError(message, code=code, label=label)


# -------------------------------------------------------------------- nodes
def resolve_node(state: VideoState, config) -> VideoState:
    _progress(config, 0.03, "Checking access", "resolve")
    _set_project(state["project_id"], status="running", label="Checking access")
    if state.get("change"):
        # Changed with Change…: the video is already here, so its access is not checked online again
        # (the stored check keeps everything else as it was: whose video it is, how it was fetched).
        with session_scope() as db:
            source = db.get(Source, uuid.UUID(state["source_id"]))
            stored = dict(source.access_detail or {})
            media = db.get(MediaAsset, source.media_asset_id) if source.media_asset_id else None
            here = stored.get("state") in (rs.FULL_MEDIA_ACCESS, rs.REPLAY_ACCESSIBLE) and asset_present(media)
        if here:
            job_context(config).event("Using the video already here (changed run: no new access check)",
                                      stage="resolve")
            return {"access": stored, "notes": ["Access: the video already here was used"]}
    with session_scope() as db:
        source = db.get(Source, uuid.UUID(state["source_id"]))
        result = rs.resolve(db, source)
        acq.mark_resolved(source, result)
        if result.metadata.get("title"):
            project = db.get(Project, uuid.UUID(state["project_id"]))
            if project.request.get("placeholder_title"):
                project.title = result.metadata["title"][:300]
                project.request = {**project.request, "placeholder_title": False}
    if result.retryable and result.state == rs.SOURCE_UNAVAILABLE:
        raise RetryableError("; ".join(result.reasons) or "Source temporarily unreachable")
    job_context(config).event(f"Access: {result.state} ({result.method or 'no media method'})", stage="resolve",
                              data={"checks": result.checks})
    return {"access": result.to_dict(), "notes": [f"Access check: {result.state}"]}


def route_access(state: VideoState) -> str:
    access = state["access"]
    if access["state"] in (rs.FULL_MEDIA_ACCESS, rs.REPLAY_ACCESSIBLE):
        return "acquire"
    if access["state"] == rs.TRANSCRIPT_ONLY:
        return "acquire"
    if access["state"] == rs.AUTHORIZED_LIVE_FEED:
        return "live"
    if access.get("acquire", {}).get("await_live"):
        return "await_live"
    return "report_access"


def acquire_node(state: VideoState, config) -> VideoState:
    access = state["access"]
    download = access.get("method") == "public_download"
    label = "Downloading video" if download else "Fetching available source data"
    _progress(config, 0.08, label, "acquire")
    _set_project(state["project_id"], label=label)
    if download:
        # yt-dlp parses untrusted pages: it runs in the media worker, which holds no secrets.
        spec = ChildSpec("acquire", "source.download", {"source_id": state["source_id"], "url": access["acquire"]["url"]},
                         queue="media", label="Downloading video")
    else:
        spec = ChildSpec("acquire", "source.acquire", {"source_id": state["source_id"], "access": access},
                         queue="default", label="Fetching source")
    outcome = await_children(config, "acquire", [spec], label=label)["acquire"]
    if not outcome.ok:
        error = outcome.error or {}
        message = error.get("message", "Could not fetch the source")
        reported = error.get("state")
        if download and reported and reported not in (rs.FULL_MEDIA_ACCESS, rs.REPLAY_ACCESSIBLE):
            # The download showed what access really is (sign-in needed, private, removed…): report that state.
            return {"access": _access_after_download(state, access, reported, message),
                    "notes": [f"Download not possible: {reported}"]}
        _fail(state, message, code="acquire", label="Source unavailable")
    acquired = outcome.result or {}
    _adopt_title(state["project_id"], acquired.get("title"))
    return {"acquired": acquired}


def _adopt_title(project_id: str, title: str | None) -> None:
    """Give the project the video's real title once the download brings it. Dailymotion, Vimeo, TikTok and
    the other sites only tell it with the video, so until then the project has a stand-in title
    ("Dailymotion video x5kesuj"); a title the owner or YouTube's details already gave is kept."""
    if not title or not str(title).strip():
        return
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(project_id))
        if project is not None and (project.request or {}).get("placeholder_title"):
            project.title = str(title).strip()[:300]
            project.request = {**project.request, "placeholder_title": False}


def _access_after_download(state: VideoState, access: dict, reported: str, message: str) -> dict:
    updated = {**access, "state": reported, "method": None, "acquire": {},
               "capabilities": {**access.get("capabilities", {}), "media": False},
               "reasons": [message], "alternatives": []}
    alternatives = [rs.ALT["upload"]]
    if access.get("platform") == "youtube":
        alternatives.insert(0, rs.ALT["connect_drive"])
    if access.get("platform") == "instagram":
        alternatives.insert(0, rs.ALT["connect_instagram"])
    if reported in (rs.PERMISSION_REQUIRED, rs.SOURCE_PRIVATE, rs.LOGIN_REQUIRED):
        alternatives.append(rs.ALT["permission"])
    updated["alternatives"] = alternatives
    updated["checks"] = [*access.get("checks", []), {"check": "public_download", "result": f"{reported}: {message}"}]
    with session_scope() as db:
        source = db.get(Source, uuid.UUID(state["source_id"]))
        source.access_status = reported
        source.access_detail = updated
    return updated


def route_after_acquire(state: VideoState) -> str:
    access_state = state["access"]["state"]
    if access_state == rs.TRANSCRIPT_ONLY:
        return "transcript_moments"
    if access_state not in (rs.FULL_MEDIA_ACCESS, rs.REPLAY_ACCESSIBLE, rs.AUTHORIZED_LIVE_FEED):
        return "report_access"
    return "prepare"


def prepare_node(state: VideoState, config) -> VideoState:
    _progress(config, 0.15, "Preparing media", "prepare")
    outcome = await_children(config, "prepare", [ChildSpec("prepare", "media.prepare", {"source_id": state["source_id"]},
                                                           queue="media", label="Preparing media")],
                             label="Preparing media")["prepare"]
    if not outcome.ok:
        _fail(state, (outcome.error or {}).get("message", "Media preparation failed"), code="prepare",
              label="Source unavailable")
    return {"prepared": outcome.result}


def transcribe_analyze_node(state: VideoState, config) -> VideoState:
    _progress(config, 0.25, "Transcribing", "transcribe")
    _set_project(state["project_id"], label="Transcribing")
    with session_scope() as db:
        language = speech_language(db.get(Project, uuid.UUID(state["project_id"])).request)
    # Change… to another language: only a transcript in that language is reused; Transcribe again: none.
    change = state.get("change") or {}
    relanguage = bool(change.get("transcribe"))
    extra = {**({"language_changed": True} if relanguage else {}),
             **({"force_new": True} if change.get("force_transcribe") else {})}
    outcomes = await_children(config, "understand", [
        ChildSpec("transcribe", "media.transcribe", {"source_id": state["source_id"], "language": language, **extra},
                  queue="media", max_attempts=4, label="Transcribing"),
        ChildSpec("analyze", "media.analyze", {"source_id": state["source_id"],
                                               "has_video": state["prepared"].get("has_video", True)},
                  queue="media", label="Analyzing"),
    ], label="Transcribing and analyzing")
    if not outcomes["transcribe"].ok:
        _fail(state, (outcomes["transcribe"].error or {}).get("message", "Transcription failed"), code="transcribe")
    notes = []
    if not outcomes["analyze"].ok:
        notes.append("Visual/audio analysis failed; clips were chosen from speech only.")
    return {"transcript": outcomes["transcribe"].result, "notes": notes}


def select_node(state: VideoState, config) -> VideoState:
    _progress(config, 0.55, "Finding highlights", "select")
    _set_project(state["project_id"], label="Finding highlights")
    ctx: JobContext = job_context(config)
    source_id = uuid.UUID(state["source_id"])
    with session_scope() as db:
        spoken = speech_language(db.get(Project, uuid.UUID(state["project_id"])).request)
    words = load_words(source_id, language=spoken,
                       transcript_id=(state.get("transcript") or {}).get("transcript_id"))
    analyses = load_analysis(source_id)
    profile = analyses.get("audio_profile") or {}
    prepared = state.get("prepared") or {}
    sigs = highlights.SourceSignals(
        duration=prepared.get("duration") or (words[-1]["end"] if words else 0.0),
        levels_db=profile.get("levels_db", []), silences=[tuple(s) for s in profile.get("silences", [])],
        scenes=analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else [],
        visual=analyses.get("visual") if isinstance(analyses.get("visual"), list) else [],
        events=analyses.get("audio_events") if isinstance(analyses.get("audio_events"), list) else [],
        has_video=prepared.get("has_video", True),
    )
    with session_scope() as db:
        from ..learning.engine import assign_strategy

        project = db.get(Project, uuid.UUID(state["project_id"]))
        request = dict(project.request)
        strategy, variant = assign_strategy(db, project.id)  # randomized while an experiment runs
        ai = app_settings.get_section(db, "ai")
        clips_cfg = app_settings.get_section(db, "clips")
        params = strategy.params or {}
        strategy_id = strategy.id
        project.strategy_id = strategy_id
    interests = list(params.get("interests", []))
    try:
        from ..memory.service import get_memory

        user_id = str(ctx.user_id) if ctx.user_id else None
        interests += [m["memory"] for m in get_memory().recall("topics my audience cares about", user_id=user_id,
                                                               limit=3, min_score=0.4)]
    except Exception as exc:  # noqa: BLE001 - degrade gracefully; logged
        log.debug("Memory unavailable for interests: %s", exc)
    req = highlights.SelectionRequest(
        count=int(request.get("count", 5)), min_s=float(request.get("min_seconds", 15)),
        max_s=float(request.get("max_seconds", 59)), focus=request.get("focus"), interests=interests,
        weights={**highlights.DEFAULT_WEIGHTS, **params.get("weights", {})}, target_s=params.get("target_seconds"),
        llm_rerank=ai.llm_rerank_clips, job_id=ctx.job_id, project_id=uuid.UUID(state["project_id"]),
        # 0.8: the spoken language the transcript was made in, so each sentence is read with its own word
        # lists (Roman Urdu is written in Latin letters); the 0.7 finder when Smarter clip finder is off.
        language=(state.get("transcript") or {}).get("language"),
        rules="0.8" if clips_cfg.smarter_clip_finder else "0.7", review_top=clips_cfg.ai_review_candidates,
        prompt=request.get("prompt"),
    )
    with session_scope() as db:
        from ..learning import taste

        learned = taste.for_selection(db, req)  # the owner's 👍 / 👎 on earlier clips
    if learned:
        ctx.event("Picking clips with what you liked and disliked before ("
                  + ", ".join(taste.CHANGE_LABELS[k] for k in learned) + ").", stage="select")
    from ..editorial import service as editorial

    with session_scope() as db:
        editorial_cfg = app_settings.get_section(db, "editorial")
    mode = editorial.normalize_mode(request.get("mode") or editorial_cfg.default_mode)
    with session_scope() as db:
        existing_ids = [str(c.id) for c in db.execute(select(Clip).where(
            Clip.project_id == uuid.UUID(state["project_id"]))).scalars()]
    # Change… to another clip count or length: the clips are chosen again; those still chosen are kept.
    reselect = bool((state.get("change") or {}).get("reselect")) and bool(existing_ids)
    if reselect:
        ctx.event("Choosing the clips again with the changed settings (transcript and analysis reused)",
                  stage="select")
    if mode != "standard" and (not existing_ids or reselect):
        run = editorial.run(mode, words, sigs, request, editorial_cfg, job_id=ctx.job_id,
                            project_id=uuid.UUID(state["project_id"]), source_id=source_id)
        if run.timelines:
            if reselect:
                with session_scope() as db:
                    _drop_clips(db, list(db.execute(select(Clip).where(
                        Clip.project_id == uuid.UUID(state["project_id"]))).scalars()))
            return _store_editorial_clips(state, ctx, run, source_id, strategy_id, variant)
        explanation = run.stats.get("explanation") or f"The {mode} editor found no moment that passes its rules."
        ctx.event(f"{explanation} Standard clips were made instead.", stage="select")
        _note_limitation(state["project_id"], f"{explanation} Standard clips were made instead.")
    chosen, stats = highlights.select(words, sigs, req)
    if not chosen:
        _fail(state, "I couldn't find complete, self-contained moments in this source.", code="no_highlights")
    if stats.get("prompt"):
        ctx.event(f"Looking for what you asked: {stats['prompt']}.", stage="select")
    if stats.get("prompt_note"):
        ctx.event(stats["prompt_note"], stage="select")

    if editorial_cfg.chapters and not existing_ids:
        try:  # chapters for the project page and search (standard selection is unchanged; keyword
            # titles only, so standard mode makes no extra model call)
            editorial.analyse(words, sigs, editorial_cfg, focus=request.get("focus"), job_id=ctx.job_id,
                              project_id=uuid.UUID(state["project_id"]), source_id=source_id, describe=False)
        except Exception as exc:  # noqa: BLE001 - chapters are an extra; never fail the project for them
            log.warning("Chapter analysis failed: %s", exc)
    clip_ids = []
    with session_scope() as db:
        existing = list(db.execute(select(Clip).where(Clip.project_id == uuid.UUID(state["project_id"]))
                                   .order_by(Clip.rank)).scalars())
        if existing and not reselect:
            clip_ids = [str(c.id) for c in existing]
        else:
            ranked = sorted(chosen, key=lambda c: c.total, reverse=True)
            bounds = [highlights.padded_bounds(cand, words, sigs.duration) for cand in ranked]
            kept = _same_moments(existing, bounds)
            for rank, (cand, (start, end)) in enumerate(zip(ranked, bounds, strict=True), 1):
                clip = kept.get(rank - 1)
                if clip is not None:  # still chosen: its videos are kept
                    clip.rank = rank
                    clip_ids.append(str(clip.id))
                    continue
                clip = Clip(project_id=uuid.UUID(state["project_id"]), source_id=source_id, rank=rank, start_s=start,
                            end_s=end, title=(cand.llm or {}).get("title") or "", hook=cand.hook,
                            transcript_text=cand.text, scores=cand.scores, total_score=cand.total,
                            reasons=cand.reasons + cand.adjusted,
                            # 0.8 "Why this clip": the AI review's ratings are kept with the clip's other features.
                            features={**cand.features, **({"ai_review": cand.llm} if cand.llm else {})},
                            scoring_method=cand.method,
                            status="selected", strategy_id=strategy_id, experiment_variant=variant)
                db.add(clip)
                db.flush()
                clip_ids.append(str(clip.id))
            if reselect:
                dropped = [c for c in existing if str(c.id) not in clip_ids]
                _drop_clips(db, dropped)
                ctx.event(f"Kept {len(kept)} clip(s) with their videos, added {len(clip_ids) - len(kept)}, "
                          f"removed {len(dropped)}", stage="select")
    ctx.event(f"Selected {len(clip_ids)} clip(s) from {stats['candidates']} candidate windows"
              + ((f"; the AI ({stats['llm_model']}) rated the best {stats['reviewed']} by the clip rubric"
                  if stats.get("reviewed") else f"; re-ranked with {stats['llm_model']}")
                 if stats.get("llm_model") else " (local scoring)")
              + (f"; AI second look moved {stats['boundaries_moved']} clip boundary(ies)"
                 if stats.get("boundaries_moved") else ""), stage="select")
    return {"clip_ids": clip_ids}


def _same_moments(existing: list[Clip], bounds: list[tuple[float, float]]) -> dict[int, Clip]:
    """Which newly chosen moments (by index) are clips the project already has: nine tenths of the two
    overlap. Each clip matches once."""
    found: dict[int, Clip] = {}
    used: set[uuid.UUID] = set()
    for index, (start, end) in enumerate(bounds):
        for clip in existing:
            if clip.id in used:
                continue
            overlap = min(end, clip.end_s) - max(start, clip.start_s)
            span = max(end, clip.end_s) - min(start, clip.start_s)
            if span > 0 and overlap / span >= 0.9:
                found[index] = clip
                used.add(clip.id)
                break
    return found


def _drop_clips(db, clips: list[Clip]) -> None:
    """Clips no longer chosen after Change…, removed with their files (Change… is refused once a clip of
    the video is approved, scheduled or posted)."""
    storage = get_storage()
    for clip in clips:
        prefix = f"projects/{clip.project_id}/clips/{clip.id}/"
        for asset in db.execute(select(MediaAsset).where(MediaAsset.project_id == clip.project_id,
                                                         MediaAsset.storage_key.startswith(prefix))).scalars():
            try:
                storage.delete(asset.storage_key)
            except OSError as exc:  # leftover files are removed by the retention clean-up
                log.warning("Could not delete %s: %s", asset.storage_key, exc)
            db.delete(asset)
        db.delete(clip)  # its renders and packages go with it
    db.flush()


def _note_limitation(project_id: str, text: str) -> None:
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(project_id))
        project.limitations = [*(project.limitations or []), text][-20:]


def _store_editorial_clips(state: VideoState, ctx: JobContext, run, source_id: uuid.UUID, strategy_id,
                           variant) -> VideoState:
    """Clip rows from editorial timelines (Perfect 30 / Funny); the renderer cuts their segments."""
    from ..editorial import service as editorial

    clip_ids = []
    with session_scope() as db:
        for rank, timeline in enumerate(run.timelines, 1):
            clip = Clip(project_id=uuid.UUID(state["project_id"]), source_id=source_id, status="selected",
                        strategy_id=strategy_id, experiment_variant=variant, **editorial.clip_fields(run, timeline, rank))
            db.add(clip)
            db.flush()
            clip_ids.append(str(clip.id))
    stats = run.stats
    how = f"decided by {stats['llm_model']}" if stats.get("llm_model") else "rule-based editor"
    ctx.event(f"{run.mode}: {len(clip_ids)} clip(s) from {len(run.chapters)} chapter(s), {how}"
              + (f"; {len(stats.get('llm_problems') or [])} model timeline(s) failed the rules"
                 if stats.get("llm_problems") else ""), stage="select")
    return {"clip_ids": clip_ids}


def render_node(state: VideoState, config) -> VideoState:
    _progress(config, 0.65, "Editing clips", "render")
    _set_project(state["project_id"], label="Rendering")
    # Change… to other captions or B-roll: every clip is rendered again (what was rendered before this run).
    extra = {"options": {"supersede_older": True}} if (state.get("change") or {}).get("rerender") else {}
    outcomes = await_children(config, "render", [
        ChildSpec(f"render-{cid}", "media.render", {"clip_id": cid, **extra}, queue="media", label="Rendering")
        for cid in state["clip_ids"]
    ], label="Rendering clips")
    failed = [k for k, o in outcomes.items() if not o.ok]
    if len(failed) == len(outcomes):
        _fail(state, "Rendering failed for every clip: " + str(next(iter(outcomes.values())).error), code="render")
    notes = [f"{len(failed)} clip(s) failed to render"] if failed else []
    return {"notes": notes}


def package_node(state: VideoState, config) -> VideoState:
    _progress(config, 0.88, "Writing titles and captions", "package")
    ctx = job_context(config)
    packages: list[dict] = []
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(state["project_id"]))
        source = db.get(Source, project.source_id)
        brand = app_settings.get_section(db, "brand")
        publishing = app_settings.get_section(db, "publishing")
        shorts_cfg = app_settings.get_section(db, "shorts")
        platforms = project.request.get("platforms") or publishing.platforms
        owned = bool((source.access_detail or {}).get("owned")) or source.platform in ("upload", "gdrive")
        clips = db.execute(select(Clip).where(Clip.project_id == project.id).order_by(Clip.rank)).scalars().all()
        boost = None
        if shorts_cfg.packaging_variants and shorts_cfg.retention_loop and shorts_cfg.learn_from_retention:
            from ..analytics import retention

            boost = retention.template_boost(db, shorts_cfg)  # what kept viewers before (3+ posts per title style)
        for clip in clips:
            renders = {r.aspect: r for r in db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars()}
            vertical = renders.get("9:16") or next(iter(renders.values()), None)
            if vertical is None:
                continue
            copy = metadata.generate(clip.transcript_text, clip.hook, channel=brand.channel_name,
                                     source_title=(source.source_metadata or {}).get("title"),
                                     source_url=source.normalized_url, owned_source=owned, llm_title=clip.title or None,
                                     job_id=ctx.job_id, project_id=project.id, allow_llm=True,  # hub enforces paid-API policy/budgets
                                     credit_text=(project.request or {}).get("credit"))
            variants = _packaging_variants(clip, copy, shorts_cfg, brand.channel_name,
                                           credit=_credit(source, owned, project.request),
                                           boost=boost) if shorts_cfg.packaging_variants else []
            if not clip.title:
                clip.title = variants[0].title if variants else copy.youtube_title.replace(" #shorts", "")
            yt_thumb = db.execute(select(MediaAsset).where(MediaAsset.project_id == project.id, MediaAsset.kind == "thumbnail",
                                                           MediaAsset.info["clip_id"].astext == str(clip.id))).scalars().first()
            for platform in platforms:
                package = db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id,
                                                                 OutputPackage.platform == platform)).scalar_one_or_none()
                if package is None:
                    package = OutputPackage(clip_id=clip.id, platform=platform)
                    db.add(package)
                package.render_id = vertical.id
                package.metadata_method = copy.method
                package.privacy = project.request.get("privacy") or publishing.default_privacy
                for name, value in copy.for_platform(platform).items():
                    setattr(package, name, value)
                if platform == "youtube":
                    package.subtitle_asset_id = vertical.srt_asset_id
                    package.thumbnail_asset_id = yt_thumb.id if yt_thumb else vertical.thumbnail_asset_id
                else:
                    package.cover_asset_id = vertical.thumbnail_asset_id
                if variants:
                    chosen = choose_variant(clip, variants)
                    apply_variant(package, chosen.to_dict())
                    package.metadata_method = f"variant:{chosen.template}"
                package.status = "ready"
                db.flush()
                hook = (clip.shorts or {}).get("hook") or {}
                packages.append({"package_id": str(package.id), "platform": platform, "rank": clip.rank,
                                 "title": clip.title, "clip_id": str(clip.id),
                                 "qc_passed": bool(vertical.quality_report.get("passed")),
                                 "review_words": len(vertical.subtitle_report.get("review_words", [])),
                                 "hook_score": clip.hook_score, "loop_score": clip.loop_score,
                                 "hook_held": hook.get("status") == "held",
                                 "hook_reasons": (hook.get("after") or {}).get("reasons", [])})
        project.status = "ready"
        project.status_label = "Clips ready"
        project.analysis_level = "full_media"
    return {"packages": packages}


def _credit(source, owned: bool, request: dict | None = None) -> str:
    if (request or {}).get("credit"):
        return "\n\n" + request["credit"]  # Full automation: CC BY, allows clipping or a trending video — always credited
    if owned or not source.normalized_url:
        return ""
    return f"\n\nSource: {(source.source_metadata or {}).get('title') or 'original video'} — {source.normalized_url}"


def _packaging_variants(clip, copy, cfg, channel: str, *, credit: str, boost: dict | None = None) -> list:
    """2-3 ranked title / first-frame variants for a clip (stored on the clip); the best is used."""
    from ..shorts import packaging as spack

    pcfg = spack.PackagingConfig(title_min=cfg.title_min_chars, title_max=cfg.title_max_chars,
                                 first_frame_words=cfg.first_frame_words)
    shorts = dict(clip.shorts or {})
    variants = spack.build(clip.transcript_text or "", llm_title=copy.youtube_title, channel=channel, cfg=pcfg, boost=boost,
                           first_frames=shorts.get("first_frame_texts"),
                           burned=shorts.get("first_frame_text"))
    for v in variants:
        v.youtube_description = metadata.youtube_safe(v.youtube_description + credit)[:metadata.YT_DESCRIPTION_MAX]
        v.instagram_caption = (v.instagram_caption + credit)[:metadata.IG_CAPTION_MAX]
    clip.shorts = {**shorts, "packaging_variants": [v.to_dict() for v in variants]}
    return variants


def choose_variant(clip, variants: list):
    """The best-ranked option, or the second one for a clip in arm B of a title A/B test (P3)."""
    ab = (clip.shorts or {}).get("ab") or {}
    if ab.get("dimension") == "title" and ab.get("arm") == "B" and len(variants) > 1:
        return variants[1]
    return variants[0]


def apply_variant(package, variant: dict) -> None:
    """Put a packaging variant's title, description and hashtags on a package."""
    md = metadata
    if package.platform == "youtube":
        title = md.youtube_safe(variant["title"])
        package.title = (title + " #shorts") if len(title) <= md.YT_TITLE_MAX - 8 else title[:md.YT_TITLE_MAX]
        package.description = variant["youtube_description"]
    elif package.platform == "pinterest":
        package.title = variant["title"][:md.PIN_TITLE_MAX]
        package.description = variant["youtube_description"].split("\n\n#shorts")[0][:md.PIN_DESCRIPTION_MAX]
    else:
        package.title = variant["title"]
        package.caption = variant["instagram_caption"][:md.IG_CAPTION_MAX]
        package.hashtags = variant["hashtags"]["instagram"][:4 if package.platform == "tiktok" else None]


def _requested_schedule(state: VideoState, packages: list[dict], approved: list[str], config) -> tuple[list[str], list[str]]:
    """Times the owner asked for in chat ("…and post them tomorrow at 6pm") for packages approved without one."""
    from datetime import datetime

    from ..jobs import queue as jobs_queue
    from ..publishing import schedule

    with session_scope() as db:
        project = db.get(Project, uuid.UUID(state["project_id"]))
        request = project.request or {}
        if request.get("automation") and approved:
            # Full automation: each Short goes to the account that fits it best, at its best free hour.
            from ..automation import distribute, learn

            times, notes = distribute.assign(db, project.id, approved, learn.load(db))
            for note in notes:
                jobs_queue.add_event(db, job_context(config).job_id, note, level="warning", stage="publish")
            return [pid for pid in approved if pid in times], notes
        wanted = request.get("schedule") or {}
        slots = bool(request.get("schedule_slots") and request.get("batch_id"))
        if not (wanted.get("at") or slots) or not approved:
            return approved, []
        chosen = [p for p in packages if p["package_id"] in approved]
        pending = [p for p in chosen if db.get(OutputPackage, uuid.UUID(p["package_id"])).status != "scheduled"]
        if slots:
            # A batch posts on its own timetable (e.g. one clip a day at 18:00), shared by all its videos.
            from ..batches import service as batches

            entries = [(db.get(OutputPackage, uuid.UUID(p["package_id"])), int(p.get("rank") or 0)) for p in pending]
            times, problems = batches.allocate_slots(db, uuid.UUID(request["batch_id"]), entries)
            kept = [pid for pid in approved if pid in times or pid not in {p["package_id"] for p in pending}]
            for problem in problems:
                jobs_queue.add_event(db, job_context(config).job_id, problem, level="warning", stage="publish")
            return kept, problems
        ranks = sorted({int(p.get("rank") or 0) for p in pending})
        slots = schedule.plan(datetime.fromisoformat(wanted["at"]), len(ranks), wanted.get("every_minutes"))
        kept, notes = list(approved), []
        for entry in sorted(pending, key=lambda p: (int(p.get("rank") or 0), p["platform"])):
            package = db.get(OutputPackage, uuid.UUID(entry["package_id"]))
            try:
                with db.begin_nested():
                    schedule.apply(db, package, slots[ranks.index(int(entry.get("rank") or 0))])
            except schedule.ScheduleError as exc:
                # The owner asked for a time; never publish it at another one silently.
                kept.remove(entry["package_id"])
                notes.append(f"Clip {entry.get('rank')} ({entry['platform']}) was not scheduled: {exc}")
                jobs_queue.add_event(db, job_context(config).job_id, notes[-1], level="warning", stage="publish")
        return kept, notes


def publish_gate_node(state: VideoState, config) -> VideoState:
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(state["project_id"]))
        publishing = app_settings.get_section(db, "publishing")
        requested = bool(project.request.get("publish_requested"))
    # A batch recipe can name its own platforms; the global platform list still applies to everything else.
    allowed = set(publishing.platforms) | set(project.request.get("platforms") or []) if project.request.get("batch_id") \
        else set(publishing.platforms)
    packages = [p for p in state.get("packages", []) if p["platform"] in allowed]
    auto = publishing.policy == "auto_publish" or bool(project.request.get("auto_publish"))
    if not packages or publishing.policy == "draft_only" or not (requested or auto):
        if packages:
            _record_gate(packages, "draft", ["publishing policy: drafts only" if publishing.policy == "draft_only"
                                             else "not asked to publish"])
        return {"approved": []}
    access = state.get("access") or {}
    # A video someone else made: held for approval — unless Full automation picked it under a licence
    # (Creative Commons BY) or from a creator who allows clipping AND the owner allowed those to publish
    # by themselves (automation.auto_publish_licensed; the credit is in every description). Shorts that
    # Full automation made from other creators' trending videos are always held, however they were fetched.
    with session_scope() as db:
        request = db.get(Project, uuid.UUID(state["project_id"])).request or {}
    cleared = request.get("rights_cleared")
    picked_third_party = (request.get("automation") or {}).get("rights") == "third_party"
    third_party = (access.get("method") == "public_download" and not access.get("owned") and not cleared) \
        or picked_third_party
    with session_scope() as db:
        hook_gate = app_settings.get_section(db, "shorts").hook_gate
    hook_held = [p for p in packages if hook_gate and p.get("hook_held")]
    # Repeating the channel's recent template: try the clip's other title options, else hold.
    repeats = _originality(packages)
    blocked = [p for p in packages if not p["qc_passed"] or p["review_words"] or third_party or p in hook_held
               or p["package_id"] in repeats]
    if auto and not blocked:
        approved, notes = _requested_schedule(state, packages, [p["package_id"] for p in packages], config)
        why = "Batch set to post automatically" if project.request.get("auto_publish") else "Auto-publish policy"
        _record_gate(packages, "approved", [why])
        return {"approved": approved, "notes": [f"{why}: approved automatically", *notes]}
    _record_gate(packages, "awaiting_approval", ["waiting for your approval"], held=blocked, third_party=third_party,
                 hook_held=hook_held, repeats=repeats)
    _set_project(state["project_id"], status="awaiting_approval", label="Waiting for your approval")
    decision = await_approval({"packages": packages, "project_id": state["project_id"],
                               "schedule": _schedule_hint(state["project_id"]),
                               # Clips cut from someone else's downloaded video are never published automatically.
                               "rights": "third_party_download" if third_party else None,
                               "flags": [{"package_id": p["package_id"],
                                          "reason": _flag_reason(p, third_party, hook_held, repeats)} for p in blocked]})
    approved = [pid for pid in (decision or {}).get("approved", []) if any(p["package_id"] == pid for p in packages)]
    _record_gate([p for p in packages if p["package_id"] in approved], "approved", ["approved by you"])
    _record_gate([p for p in packages if p["package_id"] not in approved], "not_approved", ["not approved"])
    notes: list[str] = []
    if not (decision or {}).get("publish_now"):
        approved, notes = _requested_schedule(state, packages, approved, config)
    return {"approved": approved, "notes": notes}


def _flag_reason(package: dict, third_party: bool, hook_held: list[dict], repeats: dict | None = None) -> str:
    if package in hook_held:
        why = "; ".join(package.get("hook_reasons") or []) or "the opening is weak"
        return f"weak first 3 seconds (hook {package.get('hook_score') or 0:.2f}): {why}"
    if repeats and package["package_id"] in repeats:
        return "repeats your recent posts: " + "; ".join(repeats[package["package_id"]])
    if package["review_words"]:
        return "caption words need review"
    if not package["qc_passed"]:
        return "quality check warning"
    return "made from another creator's video — confirm you may republish it"


def _record_gate(packages: list[dict], result: str, reasons: list[str], *, held: list[dict] | None = None,
                 third_party: bool = False, hook_held: list[dict] | None = None, repeats: dict | None = None) -> None:
    """Store on each clip why it was published, held or left for approval (status output)."""
    held = held or []
    by_clip: dict[str, dict] = {}
    for p in packages:
        clip_id = p.get("clip_id")
        if clip_id is None:
            with session_scope() as db:
                package = db.get(OutputPackage, uuid.UUID(p["package_id"]))
                clip_id = str(package.clip_id) if package else None
        if clip_id is None:
            continue
        entry = by_clip.setdefault(clip_id, {"result": result, "reasons": list(reasons), "at": utcnow().isoformat()})
        if p in held:
            entry["result"] = "held"
            reason = _flag_reason(p, third_party, hook_held or [], repeats)
            if reason not in entry["reasons"]:
                entry["reasons"].append(reason)
    with session_scope() as db:
        for clip_id, entry in by_clip.items():
            clip = db.get(Clip, uuid.UUID(clip_id))
            if clip is not None:
                clip.shorts = {**(clip.shorts or {}), "publish_gate_result": entry}


def _caption_and_length(render: Render | None, clip: Clip) -> tuple[str | None, float]:
    decisions = (render.edit_decisions or {}) if render else {}
    kept = decisions.get("kept_intervals")
    duration = sum(b - a for a, b in kept) if kept else clip.end_s - clip.start_s
    return decisions.get("caption_style"), duration


def recent_fingerprints(db, platform: str, *, exclude_clip, limit: int) -> list:
    """Fingerprints of the channel's last published clips on ``platform``, newest first."""
    from ..db.models import Publication
    from ..shorts import originality

    rows = db.execute(select(Publication, OutputPackage, Clip, Render)
                      .join(OutputPackage, OutputPackage.id == Publication.package_id)
                      .join(Clip, Clip.id == OutputPackage.clip_id)
                      .join(Render, Render.id == OutputPackage.render_id, isouter=True)
                      .where(Publication.status.in_(("published", "in_inbox")), Publication.platform == platform,
                             Clip.id != exclude_clip)
                      .order_by(Publication.published_at.desc()).limit(limit * 2)).all()
    out, seen = [], set()
    for pub, package, clip, render in rows:
        if clip.id in seen:
            continue
        seen.add(clip.id)
        style, duration = _caption_and_length(render, clip)
        out.append(originality.fingerprint(clip, package, caption_style=style, duration=duration, ref=str(pub.id)))
    return out[:limit]


def _originality(packages: list[dict]) -> dict[str, list[str]]:
    """The originality guardrail (P2). Returns {package_id: reasons} for packages it holds; records
    the check on each clip. A flagged clip first gets its other title options tried."""
    from types import SimpleNamespace

    from ..shorts import originality

    held: dict[str, list[str]] = {}
    with session_scope() as db:
        cfg = app_settings.get_section(db, "shorts")
        if not cfg.originality_gate:
            return held
        ocfg = originality.OriginalityConfig(threshold=cfg.originality_threshold, compare_last=cfg.originality_compare_last,
                                             streak=cfg.originality_streak)
        going_out: dict[str, list] = {}  # clips approved earlier in this same run count as recent posts too
        for p in sorted(packages, key=lambda x: (x["platform"], x.get("rank") or 0)):
            package = db.get(OutputPackage, uuid.UUID(p["package_id"]))
            if package is None:
                continue
            clip = db.get(Clip, package.clip_id)
            render = db.get(Render, package.render_id) if package.render_id else None
            style, duration = _caption_and_length(render, clip)
            recent = going_out.get(package.platform, [])[::-1] + recent_fingerprints(
                db, package.platform, exclude_clip=clip.id, limit=ocfg.compare_last)
            fp = originality.fingerprint(clip, package, caption_style=style, duration=duration, ref=str(clip.id))
            result = originality.check(fp, recent, ocfg)
            if result.flagged:
                current = fp.title
                for variant in (clip.shorts or {}).get("packaging_variants") or []:
                    if variant["title"] == current:
                        continue
                    trial = SimpleNamespace(title=variant["title"] if package.platform == "youtube" else "",
                                            caption=variant["instagram_caption"], metadata_method=f"variant:{variant['template']}")
                    trial_fp = originality.fingerprint(clip, trial, caption_style=style, duration=duration, ref=str(clip.id))
                    retry = originality.check(trial_fp, recent, ocfg)
                    if not retry.flagged:
                        apply_variant(package, variant)
                        package.metadata_method = f"variant:{variant['template']}"
                        retry.switched_to = variant["rank"]
                        retry.reasons = [f"switched to title option #{variant['rank']}: " + "; ".join(result.reasons)]
                        result, fp = retry, trial_fp
                        break
            if result.flagged:
                held[p["package_id"]] = result.reasons
            going_out.setdefault(package.platform, []).append(fp)
            flags = dict((clip.shorts or {}).get("originality_flags") or {})
            flags[package.platform] = {**result.to_dict(), "at": utcnow().isoformat()}
            clip.shorts = {**(clip.shorts or {}), "originality_flags": flags}
    return held


def _schedule_hint(project_id: str) -> dict | None:
    """The time asked for in chat, shown on the approval card so it can be confirmed or changed."""
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(project_id))
        return (project.request or {}).get("schedule") or None


def publish_node(state: VideoState, config) -> VideoState:
    if not state.get("approved"):
        return {"published": []}
    _progress(config, 0.92, "Publishing", "publish")
    _set_project(state["project_id"], status="publishing", label="Publishing")
    outcomes = await_children(config, "publish", [
        ChildSpec(f"publish-{pid}", "workflow.publish", {"package_id": pid}, queue="default", max_attempts=3,
                  label="Publishing") for pid in state["approved"]
    ], label="Publishing approved clips")
    published = [{"package_id": key.removeprefix("publish-"),
                  "status": "scheduled" if (o.result or {}).get("scheduled_at") else o.status,
                  "result": o.result, "error": o.error} for key, o in outcomes.items()]
    return {"published": published}


def transcript_moments_node(state: VideoState, config) -> VideoState:
    """Transcript-only access: find moments honestly, without claiming visual analysis or renders."""
    _progress(config, 0.5, "Analyzing", "transcript")
    words = load_words(uuid.UUID(state["source_id"]))
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(state["project_id"]))
        request = dict(project.request)
    chosen, _stats = highlights.select(words, highlights.SourceSignals(duration=words[-1]["end"] if words else 0, has_video=False),
                                       highlights.SelectionRequest(count=int(request.get("count", 5)),
                                                                   min_s=float(request.get("min_seconds", 15)),
                                                                   max_s=float(request.get("max_seconds", 59)),
                                                                   focus=request.get("focus"), llm_rerank=False))
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(state["project_id"]))
        for rank, cand in enumerate(chosen, 1):
            db.add(Clip(project_id=project.id, source_id=project.source_id, rank=rank, start_s=cand.start, end_s=cand.end,
                        hook=cand.hook, transcript_text=cand.text, scores=cand.scores, total_score=cand.total,
                        reasons=cand.reasons, features={k: v for k, v in cand.features.items() if k != "_vec"},
                        scoring_method="transcript_only", status="candidate"))
        project.analysis_level = "transcript_only"
        project.limitations = [("Only the caption transcript was available: moments were chosen from the words alone. "
                                "No visual analysis was performed and no clips could be rendered.")]
    return {"outcome": "transcript_only"}


def report_access_node(state: VideoState, config) -> VideoState:
    access = state["access"]
    label = {rs.SOURCE_UNAVAILABLE: "Source unavailable", rs.SOURCE_PRIVATE: "Source unavailable",
             rs.UNSUPPORTED_SOURCE: "Source unavailable"}.get(access["state"], "Access required")
    level = "metadata_only" if access["capabilities"].get("metadata") else "none"
    _set_project(state["project_id"], status="access_required" if label == "Access required" else "unavailable",
                 label=label, analysis_level=level, limitations=access["reasons"])
    return {"outcome": "access_limited"}


def await_live_node(state: VideoState, config) -> VideoState:
    _set_project(state["project_id"], status="waiting", label="Waiting for live source",
                 limitations=state["access"]["reasons"])
    interrupt({"type": "live_wait", "label": "Waiting for live source", "source_id": state["source_id"]})
    return {"notes": ["Live source connected; re-checking access"]}


def live_node(state: VideoState, config) -> VideoState:
    _progress(config, 0.1, "Processing live stream", "live")
    _set_project(state["project_id"], label="Processing live stream")
    session_id = state["access"]["acquire"]["live_session_id"]
    outcome = await_children(config, "live", [ChildSpec("live", "live.process", {"live_session_id": session_id,
                                                                                 "source_id": state["source_id"]},
                                                        queue="media", label="Watching live stream")],
                             label="Processing live stream")["live"]
    if not outcome.ok:
        _fail(state, (outcome.error or {}).get("message", "Live processing failed"), code="live")
    access = dict(state["access"])
    access["state"] = rs.REPLAY_ACCESSIBLE
    return {"access": access, "acquired": outcome.result or {}, "notes": ["Live stream ended; processing the recording"]}


def finalize_node(state: VideoState, config) -> VideoState:
    from ..publishing import schedule

    attempts = state.get("published") or []
    succeeded = [p for p in attempts if p["status"] == "completed"]
    # TikTok drafts went to the creator's inbox: they post them from the app, so they aren't published yet.
    inbox = sum((p.get("result") or {}).get("status") == "in_inbox" for p in succeeded)
    with session_scope() as db:
        project = db.get(Project, uuid.UUID(state["project_id"]))
        clip_count = len(db.execute(select(Clip.id).where(Clip.project_id == project.id)).all())
        if state.get("outcome") == "access_limited":
            pass  # status/label already explain the access limitation
        elif state.get("outcome") == "transcript_only":
            project.status, project.status_label = "completed", "Completed (transcript only)"
        elif not attempts:
            project.status, project.status_label = "ready", "Clips ready"
        elif all(p["status"] == "scheduled" for p in attempts):
            project.status, project.status_label = "scheduled", "Publishing scheduled"
        elif len(succeeded) == len(attempts) and not inbox:
            project.status, project.status_label = "published", "Published"
        elif inbox and len(succeeded) == inbox:  # nothing posted yet; what went out waits in the TikTok inbox
            failed = len(attempts) - len(succeeded)
            project.status = "ready"
            project.status_label = schedule.sent_label(0, inbox, f"{failed} failed" if failed else "")
        else:
            failed = len(attempts) - len(succeeded)
            project.status = "partially_published"
            project.status_label = schedule.sent_label(len(succeeded) - inbox, inbox, f"{failed} failed" if failed else "") \
                if inbox else f"Published {len(succeeded)}, {failed} failed"
        if (project.request or {}).get("batch_id"):
            from ..batches import service as batches
            from ..db.models import Batch

            batch = db.get(Batch, uuid.UUID(project.request["batch_id"]))
            if batch is not None:
                db.flush()
                batches.refresh_status(db, batch)
    return {"outcome": state.get("outcome") or "completed",
            "notes": [f"{clip_count} clip(s); {len(succeeded)}/{len(attempts)} publication(s) succeeded"]}


_graph = None


def graph():
    global _graph
    if _graph is None:
        g = StateGraph(VideoState)
        for name, fn in (("resolve", resolve_node), ("acquire", acquire_node), ("prepare", prepare_node),
                         ("understand", transcribe_analyze_node), ("select", select_node), ("render", render_node),
                         ("package", package_node), ("publish_gate", publish_gate_node), ("publish", publish_node),
                         ("transcript_moments", transcript_moments_node), ("report_access", report_access_node),
                         ("await_live", await_live_node), ("live", live_node), ("finalize", finalize_node)):
            g.add_node(name, fn)
        g.add_edge(START, "resolve")
        g.add_conditional_edges("resolve", route_access, {"acquire": "acquire", "live": "live", "await_live": "await_live",
                                                          "report_access": "report_access"})
        g.add_conditional_edges("acquire", route_after_acquire, {"prepare": "prepare", "transcript_moments": "transcript_moments",
                                                                 "report_access": "report_access"})
        g.add_edge("await_live", "resolve")
        g.add_edge("live", "prepare")
        g.add_edge("prepare", "understand")
        g.add_edge("understand", "select")
        g.add_edge("select", "render")
        g.add_edge("render", "package")
        g.add_edge("package", "publish_gate")
        g.add_edge("publish_gate", "publish")
        g.add_edge("publish", "finalize")
        g.add_edge("transcript_moments", "finalize")
        g.add_edge("report_access", "finalize")
        g.add_edge("finalize", END)
        _graph = g.compile(checkpointer=get_checkpointer())
    return _graph


@handler("workflow.video", queue="default", needs_secrets=True)
def video_workflow(ctx: JobContext) -> dict:
    values = run_graph_job(ctx, graph(), {"project_id": ctx.payload["project_id"], "source_id": ctx.payload["source_id"],
                                          "change": ctx.payload.get("change") or {}, "notes": []})
    access = values.get("access") or {}
    label = {"access_limited": "Access required", "transcript_only": "Completed (transcript only)"}.get(values.get("outcome"),
                                                                                                       "Completed")
    if values.get("outcome") == "access_limited" and access.get("state") in (rs.SOURCE_UNAVAILABLE, rs.SOURCE_PRIVATE,
                                                                             rs.UNSUPPORTED_SOURCE):
        label = "Source unavailable"
    return {"_label": label, "outcome": values.get("outcome"), "access_state": access.get("state"),
            "clips": len(values.get("clip_ids") or []), "packages": len(values.get("packages") or []),
            "published": values.get("published") or [], "notes": values.get("notes") or []}
