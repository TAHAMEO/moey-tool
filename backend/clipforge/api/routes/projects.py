"""My Videos: projects, clips, renders, packages and publications."""

from __future__ import annotations

import logging
import uuid
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db.base import get_db, utcnow
from ...db.models import (
    Clip,
    Job,
    MediaAsset,
    MetricSnapshot,
    OutputPackage,
    Project,
    Publication,
    Render,
    Source,
)
from ...jobs import queue
from ...media.caption_styles import CaptionStyleName
from ...publishing import by_hand, schedule
from ...security.audit import audit
from ...services import app_settings, auth, longvideo
from ...speech.narration import ClipSpeech
from ...storage import get_storage
from ..deps import Principal, client_ip, editor, viewer

log = logging.getLogger(__name__)

router = APIRouter(tags=["projects"])


class NameOnClip(BaseModel):
    """0.9.0: who is speaking, shown over the captions."""
    model_config = {"extra": "forbid"}
    name: str = Field(min_length=1, max_length=40)
    role: str = Field("", max_length=60)
    #: seconds of the finished clip
    at: float = Field(0.0, ge=0, le=900)
    seconds: float = Field(4.0, ge=1, le=20)


class HandFrame(BaseModel):
    """0.9.0: the part of the picture the owner chose. ``from``/``to``: seconds of the source video; missing = the whole clip."""
    model_config = {"extra": "forbid", "populate_by_name": True}
    from_: float | None = Field(None, alias="from", ge=0)
    to: float | None = Field(None, gt=0)
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)
    zoom: float = Field(1.0, ge=1, le=4)
    #: show the whole picture there (over a blurred copy)
    whole: bool = False

    @model_validator(mode="after")
    def _forward(self) -> HandFrame:
        if self.from_ is not None and self.to is not None and self.to <= self.from_:
            raise ValueError("a stretch ends after it starts")
        return self


class AdvertInClip(BaseModel):
    """0.9.0: a file of the Library shown as an advert: from second ``at`` of the finished clip."""
    model_config = {"extra": "forbid"}
    item_id: uuid.UUID
    at: float = Field(3.0, ge=0, le=1200)
    seconds: float = Field(5.0, ge=1, le=120)
    place: Literal["banner", "badge", "full"] = "banner"
    note: str = Field("Ad", max_length=28)


class ClipAdjust(BaseModel):
    """0.7.40: one clip's own editing, over the project's (Adjust on the clip). None = as the project."""
    model_config = {"extra": "forbid"}
    edit_style: str | None = Field(None, max_length=80)
    #: 0.8.5: Auto chooses this clip's look again, and not the one it has
    another_look: bool | None = None
    #: 0.8.0: a ready-made template for this clip ("none": without the project's template)
    template: str | None = Field(None, max_length=80)
    camera_moves: Literal["auto", "podcast", "still"] | None = None
    focus_blur: Literal["auto", "on", "off"] | None = None
    text_behind: Literal["auto", "on", "off"] | None = None
    animations: Literal["auto", "more", "off"] | None = None
    keyword_icons: Literal["auto", "on", "off"] | None = None
    explainer_cards: Literal["auto", "on", "off"] | None = None
    sound_effects: Literal["auto", "full", "soft", "transitions", "off"] | None = None
    transitions: Literal["auto", "off", "flash", "dip", "blur", "paparazzi"] | None = None
    bottom_blur: Literal["auto", "on", "off"] | None = None
    bottom_fade: Literal["auto", "on", "off"] | None = None
    focus_look: Literal["auto", "blur", "dim", "mono", "dream", "warm", "cool"] | None = None
    color_look: Literal["auto", "none", "cinematic", "warm", "cool", "moody", "vivid", "film", "bw", "vintage"] | None = None
    # 0.8.2
    eye_focus: Literal["auto", "on", "off"] | None = None
    word_zoom: Literal["auto", "on", "off"] | None = None
    reactions: Literal["auto", "on", "off"] | None = None
    reaction_look: Literal["auto", "shock", "dramatic", "manga", "glitch", "blackout", "alarm"] | None = None
    memes: Literal["auto", "on", "more", "off"] | None = None
    animated_scenes: Literal["auto", "mix", "busy", "full", "off"] | None = None
    scene_layout: Literal["auto", "share", "full"] | None = None
    decoration: Literal["auto", "off", "dust", "light_leak", "film", "bokeh", "snow", "sparks", "vhs"] | None = None
    frame: Literal["auto", "off", "rounded", "photo", "neon", "film_strip", "camcorder", "cinema"] | None = None
    background_swap: str | None = Field(None, max_length=80)
    # 0.8.4: a voice-over or a dub on this clip, and Hindi captions in Latin letters
    speech: ClipSpeech | None = None
    caption_script: Literal["spoken", "latin"] | None = None
    # 0.9.0: the opening line on the picture ("" = none), names, a label ("Part 2 of 5"), the framing, swear words
    hook_text: str | None = Field(None, max_length=90)
    hook_seconds: float | None = Field(None, ge=0.5, le=8)
    names: list[NameOnClip] | None = Field(None, max_length=8)
    label: str | None = Field(None, max_length=28)
    picture: list[HandFrame] | None = Field(None, max_length=60)
    clean_language: Literal["off", "text", "beep"] | None = None
    #: the shape of this clip, and whether failed takes and pauses are cut out of it
    aspect: Literal["9:16", "1:1", "16:9"] | None = None
    remove_retakes: bool | None = None
    remove_silences: bool | None = None
    remove_filler_words: bool | None = None
    #: music made by the tool ("auto": the mood that fits), a song of the Library, or none; captions in another language ("" = as spoken)
    music: Literal["off", "auto", "library", "calm", "inspiring", "happy", "lofi", "tense", "epic", "sad", "energetic"] | None = None
    caption_language: str | None = Field(None, max_length=3)
    #: the look of a client ("none": the owner's own), paid adverts in the picture, and whether somebody paid for this clip
    brand: str | None = Field(None, max_length=60)
    adverts: list[AdvertInClip] | None = Field(None, max_length=6)
    paid_promotion: bool | None = None

    @field_validator("caption_language")
    @classmethod
    def _language(cls, value: str | None) -> str | None:
        from ...speech.caption_language import LANGUAGES

        if value and value not in LANGUAGES:
            raise ValueError(f"Captions can be in: {', '.join(LANGUAGES.values())}.")
        return value

    @field_validator("background_swap")
    @classmethod
    def _background(cls, value: str | None) -> str | None:
        from ...services.app_settings import check_background

        return value if value is None else check_background(value)


class ClipEdit(BaseModel):
    start_s: float | None = Field(None, ge=0)
    end_s: float | None = Field(None, gt=0)
    title: str | None = Field(None, max_length=300)
    caption_style: CaptionStyleName | None = None
    burn_captions: bool | None = None
    adjust: ClipAdjust | None = None
    #: 0.8.0 (edit by the words): the stretches of the source to keep, in play order
    pieces: list[tuple[float, float]] | None = Field(None, min_length=1, max_length=200)
    rerender: bool = True


class ClipRating(BaseModel):
    #: 1 = 👍, -1 = 👎, 0 = take the rating back.
    rating: Literal[-1, 0, 1]
    #: Optional: why (a key of learning.taste.REASONS that goes with this rating).
    reason: str | None = Field(None, max_length=40)


class PackageEdit(BaseModel):
    title: str | None = Field(None, max_length=100)
    description: str | None = Field(None, max_length=5000)
    tags: list[str] | None = Field(None, max_length=30)
    caption: str | None = Field(None, max_length=2200)
    hashtags: list[str] | None = Field(None, max_length=30)
    privacy: str | None = Field(None, pattern="^(private|unlisted|public)$")


class ForcePublishRequest(BaseModel):
    #: The packages to force publish, and/or whole clips (all their packages, or only ``platforms``).
    package_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    clip_ids: list[uuid.UUID] = Field(default_factory=list, max_length=500)
    #: Whole videos from My Videos: every clip of each.
    project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    platforms: list[str] | None = None
    #: Switch Force publish on first if it is off (the owner pressed the button: that is the consent).
    turn_on: bool = False


def _publish_job(db: Session, pkg: OutputPackage) -> dict | None:
    """The publish job acting on a package (what it waits for and until when), if there is one."""
    job = db.execute(select(Job).where(Job.type == "workflow.publish", Job.payload["package_id"].astext == str(pkg.id),
                                       Job.status.in_(queue.ACTIVE)).order_by(Job.created_at)).scalars().first()
    if job is None:
        return None
    return {"id": str(job.id), "status": job.status, "label": job.status_label, "run_after": job.run_after}


class PublishRequest(BaseModel):
    #: When the post should go live (ISO 8601 with a time zone). Leave out to publish now.
    scheduled_at: datetime | None = None


def _asset_url(asset_id) -> str | None:
    return f"/api/media/{asset_id}" if asset_id else None


def _source_video(db: Session, source_id) -> dict | None:
    """0.7.40: the source video to play above the timeline (the light preview copy when there is one)."""
    from ...storage import asset_present

    assets = {a.kind: a for a in db.execute(select(MediaAsset).where(MediaAsset.source_id == source_id,
                                                                     MediaAsset.kind.in_(("proxy", "mezzanine")))
                                            .order_by(MediaAsset.created_at)).scalars()}
    for kind in ("proxy", "mezzanine"):
        asset = assets.get(kind)
        if asset is not None and asset_present(asset):
            return {"url": _asset_url(asset.id), "duration_s": asset.duration_s or (assets.get("mezzanine") or asset).duration_s}
    return None


def _project_summary(db: Session, p: Project) -> dict:
    source = db.get(Source, p.source_id) if p.source_id else None
    clips = db.execute(select(func.count()).select_from(Clip).where(Clip.project_id == p.id)).scalar_one()
    cover = db.execute(select(Render.thumbnail_asset_id).join(Clip, Clip.id == Render.clip_id)
                       .where(Clip.project_id == p.id, Render.thumbnail_asset_id.isnot(None)).order_by(Clip.rank)).scalars().first()
    job = db.execute(select(Job).where(Job.project_id == p.id, Job.parent_id.is_(None), Job.type == "workflow.video")
                     .order_by(Job.created_at.desc())).scalars().first()
    return {
        "id": str(p.id), "title": p.title, "status": p.status, "status_label": p.status_label,
        "analysis_level": p.analysis_level, "created_at": p.created_at, "updated_at": p.updated_at,
        "clips": clips, "thumbnail_url": _asset_url(cover),
        "source": {"platform": source.platform, "url": source.normalized_url, "access_status": source.access_status,
                   "title": (source.source_metadata or {}).get("title")} if source else None,
        "job": queue.job_summary(job) if job else None,
    }


@router.get("/projects")
def list_projects(limit: int = 50, batch_id: uuid.UUID | None = None, db: Session = Depends(get_db, scope="function"),
                  _: Principal = Depends(viewer)) -> list[dict]:
    query = select(Project).order_by(Project.updated_at.desc()).limit(min(limit, 200))
    if batch_id is not None:
        from ...db.models import BatchItem

        query = query.join(BatchItem, BatchItem.project_id == Project.id).where(BatchItem.batch_id == batch_id)
    return [_project_summary(db, p) for p in db.execute(query).scalars()]


def _replayed(source: Source | None) -> list[tuple[float, float, float]]:
    """0.9.0: what viewers of the original watched again, for the timeline."""
    heat = (((source.source_metadata or {}).get("download") or {}).get("heatmap")) if source is not None else None
    return longvideo.replayed({"replayed": heat}) if heat else []


def _chapters(source_id: uuid.UUID) -> list[dict]:
    from ...editorial.service import load_chapters

    return load_chapters(source_id)


@router.get("/projects/{project_id}")
def project_detail(project_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    source = db.get(Source, project.source_id) if project.source_id else None
    clips_out = []
    from ...analytics import costs
    from ...services import own_work

    clip_costs = costs.project_costs(db, project.id)
    for clip in db.execute(select(Clip).where(Clip.project_id == project.id).order_by(Clip.rank)).scalars():
        renders = []
        newest = None
        for r in db.execute(select(Render).where(Render.clip_id == clip.id).order_by(Render.created_at)).scalars():
            newest = r if r.status == "done" else newest
            live = r.status != "expired"  # expired renders' files were removed by storage clean-up
            renders.append({"id": str(r.id), "aspect": r.aspect, "status": r.status,
                            "video_url": _asset_url(r.video_asset_id) if live else None,
                            "srt_url": _asset_url(r.srt_asset_id) if live else None,
                            "vtt_url": _asset_url(r.vtt_asset_id) if live else None,
                            "thumbnail_url": _asset_url(r.thumbnail_asset_id) if live else None,
                            "captions_burned": r.captions_burned,
                            "quality": {"passed": r.quality_report.get("passed"),
                                        "checks": r.quality_report.get("checks", []),
                                        "loudness": r.quality_report.get("loudness")},
                            "subtitles": {k: r.subtitle_report.get(k) for k in ("passed", "issues", "review_words", "max_cps",
                                                                                 "misspelled", "language")},
                            "edits": {k: (r.edit_decisions or {}).get(k) for k in ("removed_silence_s", "crop_strategies",
                                                                                   "punch_in_cuts", "notes", "kept_intervals",
                                                                                   "motion", "layout", "broll", "visual",
                                                                                   "caption_style", "edit_style",
                                                                                   "edit_style_reason")}})
        packages = []
        for pkg in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id)).scalars():
            pubs = []
            for pub in db.execute(select(Publication).where(Publication.package_id == pkg.id)).scalars():
                latest = db.execute(select(MetricSnapshot).where(MetricSnapshot.publication_id == pub.id)
                                    .order_by(MetricSnapshot.collected_at.desc())).scalars().first()
                pubs.append({"id": str(pub.id), "status": pub.status, "url": pub.external_url, "external_id": pub.external_id,
                             "published_at": pub.published_at, "scheduled_at": pub.scheduled_at, "last_error": pub.last_error,
                             "by_hand": bool((pub.verification or {}).get("by_hand")),
                             "metrics": latest.metrics if latest else None,
                             "unavailable_metrics": latest.unavailable if latest else None})
            packages.append({"id": str(pkg.id), "platform": pkg.platform, "status": pkg.status, "title": pkg.title,
                             "description": pkg.description, "tags": pkg.tags, "caption": pkg.caption,
                             "hashtags": pkg.hashtags, "privacy": pkg.privacy, "metadata_method": pkg.metadata_method,
                             "thumbnail_url": _asset_url(pkg.thumbnail_asset_id or pkg.cover_asset_id),
                             "scheduled_at": pkg.scheduled_at, "schedule_mode": schedule.mode(pkg),
                             "force": pkg.force, "publish_job": _publish_job(db, pkg),
                             "publications": pubs})
        clips_out.append({"id": str(clip.id), "rank": clip.rank, "start_s": clip.start_s, "end_s": clip.end_s,
                          "title": clip.title, "hook": clip.hook, "transcript": clip.transcript_text, "scores": clip.scores,
                          "total_score": clip.total_score, "reasons": clip.reasons, "status": clip.status,
                          "scoring_method": clip.scoring_method, "renders": renders, "packages": packages,
                          "hook_score": clip.hook_score, "loop_score": clip.loop_score, "shorts": clip.shorts or {},
                          "transcript_url": _asset_url(((clip.shorts or {}).get("seo") or {}).get("transcript_asset_id")),
                          "cost": clip_costs["clips"].get(str(clip.id)), "editorial": clip.editorial,
                          "rating": clip.rating, "rating_reason": clip.rating_reason,
                          "adjust": (clip.features or {}).get("adjust") or {},
                          "result": (clip.features or {}).get("result"),
                          "own_work": own_work.check(db, clip, project, source, newest) if newest is not None else None,
                          # 0.9.0: a clip put together from far-apart stretches plays from a source of its own
                          "own_source": clip.source_id != project.source_id, "source_id": str(clip.source_id),
                          "can_undo": len((clip.features or {}).get("versions") or []),
                          "can_redo": len((clip.features or {}).get("undone") or [])})
    jobs = db.execute(select(Job).where(Job.project_id == project.id, Job.parent_id.is_(None)).order_by(Job.created_at)).scalars()
    return {**_project_summary(db, project), "instruction": project.instruction, "request": project.request,
            "limitations": project.limitations, "errors": project.errors,
            "access": (source.access_detail if source else None), "clips": clips_out, "cost": clip_costs["total"],
            "chapters": _chapters(source.id) if source else [],
            "replayed": _replayed(source), "long_kit": longvideo.view(db, project) if source else None,
            "source_video": _source_video(db, source.id) if source else None,
            "jobs": [queue.job_summary(j) for j in jobs]}


@router.patch("/clips/{clip_id}")
def edit_clip(clip_id: uuid.UUID, body: ClipEdit, request: Request, db: Session = Depends(get_db, scope="function"),
              principal: Principal = Depends(editor)) -> dict:
    from ...services import clip_edits

    clip = db.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(404, {"code": "not_found", "message": "Clip not found."})
    try:
        job = clip_edits.edit_clip(db, clip, start_s=body.start_s, end_s=body.end_s, title=body.title,
                                   caption_style=body.caption_style, burn_captions=body.burn_captions,
                                   adjust=body.adjust.model_dump(mode="json", exclude_unset=True, by_alias=True) if body.adjust else None, pieces=body.pieces,
                                   rerender=body.rerender, user_id=principal.id)
    except clip_edits.EditError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "clip.edit", user_id=principal.id, target_type="clip", target_id=clip_id,
          details=body.model_dump(exclude_none=True), ip=client_ip(request))
    return {"ok": True, "render_job_id": str(job.id) if job else None}


def _step(clip_id: uuid.UUID, redo: bool, request: Request, db: Session, principal: Principal) -> dict:
    from ...services import clip_edits

    clip = db.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(404, {"code": "not_found", "message": "Clip not found."})
    try:
        job = clip_edits.step_version(db, clip, redo=redo, user_id=principal.id)
    except clip_edits.EditError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "clip.redo" if redo else "clip.undo", user_id=principal.id, target_type="clip", target_id=clip_id, ip=client_ip(request))
    return {"ok": True, "render_job_id": str(job.id) if job else None}


@router.post("/clips/{clip_id}/undo")
def undo_clip(clip_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
              principal: Principal = Depends(editor)) -> dict:
    """0.8.0: the clip as it was before the last change."""
    return _step(clip_id, False, request, db, principal)


@router.post("/clips/{clip_id}/redo")
def redo_clip(clip_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
              principal: Principal = Depends(editor)) -> dict:
    return _step(clip_id, True, request, db, principal)


class MomentSearch(BaseModel):
    query: str = Field(min_length=2, max_length=300)
    count: int = Field(6, ge=1, le=20)


@router.post("/projects/{project_id}/find")
def find_moments(project_id: uuid.UUID, body: MomentSearch, db: Session = Depends(get_db, scope="function"),
                 _: Principal = Depends(viewer)) -> dict:
    """0.8.0: "find the part where …": the closest passages of this video; nothing is made."""
    from ...services import clip_edits

    project = db.get(Project, project_id)
    if project is None or project.source_id is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    try:
        return {"moments": clip_edits.find_moments(db, project, body.query, count=body.count)}
    except clip_edits.EditError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc


@router.get("/projects/{project_id}/transcript")
def project_transcript(project_id: uuid.UUID, clip_id: uuid.UUID | None = None, db: Session = Depends(get_db, scope="function"),
                       _: Principal = Depends(viewer)) -> dict:
    """0.7.50: the source's words (start, end, text) for the timeline: shown under the player and used
    to snap a marked stretch to whole sentences."""
    from ...services import words as word_service

    project = db.get(Project, project_id)
    if project is None or project.source_id is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    clip = db.get(Clip, clip_id) if clip_id else None  # 0.9.0: a clip put together from several videos has words of its own
    source_id = clip.source_id if clip is not None and clip.project_id == project.id else project.source_id
    return {**word_service.view(source_id), "video": _source_video(db, source_id) if source_id != project.source_id else None}


class WordChange(BaseModel):
    #: when the word starts (seconds of the source video)
    at: float = Field(ge=0)
    #: its right spelling; "" = leave it out of the captions; null = as it was heard again
    now: str | None = Field(None, max_length=80)


class WordChanges(BaseModel):
    changes: list[WordChange] = Field(min_length=1, max_length=300)
    #: the same word everywhere in this video
    everywhere: bool = False
    #: keep the spelling for every video from now on (your word list)
    remember: bool = False
    #: "none": later; "clip": make ``clip_id`` again; "all": every clip that says one of these words
    remake: Literal["none", "clip", "all"] = "none"
    clip_id: uuid.UUID | None = None


@router.put("/projects/{project_id}/words")
def correct_words(project_id: uuid.UUID, body: WordChanges, request: Request, db: Session = Depends(get_db, scope="function"),
                  principal: Principal = Depends(editor)) -> dict:
    """0.9.0: correct words in the captions. Titles and posts that aren't out yet follow."""
    from ...services import clip_edits
    from ...services import words as word_service

    project = db.get(Project, project_id)
    clip = db.get(Clip, body.clip_id) if body.clip_id else None
    if project is None or project.source_id is None or (body.clip_id and (clip is None or clip.project_id != project.id)):
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    source = db.get(Source, clip.source_id if clip is not None else project.source_id)
    try:
        result = word_service.correct(db, source, [c.model_dump() for c in body.changes], everywhere=body.everywhere,
                                      remember=body.remember, user_id=principal.id)
        jobs = []
        for cid in result["clips"]:
            row = db.get(Clip, uuid.UUID(cid))
            if body.remake == "all" and row.project_id == project.id or body.remake == "clip" and clip is not None and row.id == clip.id:
                job = clip_edits.edit_clip(db, row, force_render=True, user_id=principal.id)
                jobs += [str(job.id)] if job else []
    except (word_service.WordError, clip_edits.EditError) as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "words.correct", user_id=principal.id, target_type="project", target_id=project_id,
          details={"words": [[c.at, c.now] for c in body.changes][:40], "everywhere": body.everywhere, "remember": body.remember}, ip=client_ip(request))
    return {**result, "render_job_ids": jobs}


class ClipAdd(BaseModel):
    start_s: float = Field(ge=0)
    end_s: float = Field(gt=0)
    adjust: ClipAdjust | None = None


@router.post("/projects/{project_id}/clips")
def add_clip(project_id: uuid.UUID, body: ClipAdd, request: Request, db: Session = Depends(get_db, scope="function"),
             principal: Principal = Depends(editor)) -> dict:
    """0.7.40: a clip marked on the timeline (from here to there), made like the others."""
    from ...services import clip_edits

    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    try:
        clip, job = clip_edits.add_clip(db, project, start_s=body.start_s, end_s=body.end_s,
                                        adjust=body.adjust.model_dump(mode="json", exclude_none=True, by_alias=True) if body.adjust else None,
                                        user_id=principal.id)
    except clip_edits.EditError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "clip.add", user_id=principal.id, target_type="clip", target_id=clip.id,
          details={"start_s": body.start_s, "end_s": body.end_s}, ip=client_ip(request))
    return {"ok": True, "clip_id": str(clip.id), "render_job_id": str(job.id) if job else None}


class ClipAuto(BaseModel):
    start_s: float | None = Field(None, ge=0)
    end_s: float | None = Field(None, gt=0)
    count: int = Field(1, ge=1, le=10)


@router.post("/projects/{project_id}/clips/auto")
def auto_clips(project_id: uuid.UUID, body: ClipAuto, request: Request, db: Session = Depends(get_db, scope="function"),
               principal: Principal = Depends(editor)) -> dict:
    """0.7.40: Auto on the timeline: the best new moments in the marked stretch (or the whole video)."""
    from ...services import clip_edits

    project = db.get(Project, project_id)
    if project is None or project.source_id is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    try:
        made = clip_edits.auto_clips(db, project, start_s=body.start_s, end_s=body.end_s, count=body.count,
                                     user_id=principal.id)
    except clip_edits.EditError as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "clip.auto", user_id=principal.id, target_type="project", target_id=project_id,
          details=body.model_dump(), ip=client_ip(request))
    return {"ok": True, "clips": [{"clip_id": str(c.id), "start_s": c.start_s, "end_s": c.end_s} for c, _ in made]}


class ResultAsk(BaseModel):
    """0.9.0: all of the video in parts, a summary, a trailer, or the whole recording edited."""
    model_config = {"extra": "forbid"}
    kind: Literal["parts", "summary", "trailer", "whole"]
    #: parts: how many, or about how long each; summary and trailer: how long it is
    count: int | None = Field(None, ge=2, le=40)
    seconds: float | None = Field(None, ge=8, le=178)
    start_s: float | None = Field(None, ge=0)
    end_s: float | None = Field(None, gt=0)
    #: parts: write "Part 2 of 5" on each, and plan them one a day from this time on
    label: bool = True
    post_from: datetime | None = None
    adjust: ClipAdjust | None = None


def _result_error(exc) -> HTTPException:
    return HTTPException(exc.status, {"code": exc.code, "message": str(exc)})


@router.post("/projects/{project_id}/long-kit")
def ask_long_kit(project_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """Titles, a description with chapters, tags and thumbnails for the whole video."""
    from ...services import results

    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    try:
        return {"job_id": str(longvideo.ask(db, project, user_id=principal.id).id)}
    except results.ResultError as exc:
        raise _result_error(exc) from exc


@router.post("/projects/{project_id}/results")
def ask_result(project_id: uuid.UUID, body: ResultAsk, request: Request, db: Session = Depends(get_db, scope="function"),
               principal: Principal = Depends(editor)) -> dict:
    from ...services import results

    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    if body.post_from is not None:
        try:
            schedule.normalise(body.post_from)
        except schedule.ScheduleError as exc:
            raise _schedule_error(exc) from exc
    options = {**body.model_dump(exclude={"kind", "adjust", "post_from"}, exclude_none=True),
               **({"post_from": body.post_from.isoformat()} if body.post_from else {}),
               **({"adjust": body.adjust.model_dump(mode="json", exclude_none=True, by_alias=True)} if body.adjust else {})}
    try:
        job = results.ask(db, project, body.kind, options, user_id=principal.id)
    except results.ResultError as exc:
        raise _result_error(exc) from exc
    audit(db, "project.result", user_id=principal.id, target_type="project", target_id=project_id, details={"kind": body.kind}, ip=client_ip(request))
    return {"job_id": str(job.id)}


class MixItem(BaseModel):
    clip_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    start_s: float | None = Field(None, ge=0)
    end_s: float | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _one_of(self) -> MixItem:
        if self.clip_id is None and (self.project_id is None or self.start_s is None or self.end_s is None):
            raise ValueError("give a clip_id, or a project_id with start_s and end_s")
        return self


class MixAsk(BaseModel):
    items: list[MixItem] = Field(min_length=1, max_length=60)
    title: str = Field("", max_length=200)
    adjust: ClipAdjust | None = None


@router.post("/mix")
def ask_mix(body: MixAsk, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """0.9.0: one clip out of several clips or videos, in the order given. It becomes a video of its own under My Videos."""
    from ...services import results

    try:
        project, job = results.ask_mix(db, [i.model_dump(mode="json", exclude_none=True) for i in body.items],
                                       {"adjust": body.adjust.model_dump(mode="json", exclude_none=True, by_alias=True)} if body.adjust else {}, title=body.title, user_id=principal.id)
    except results.ResultError as exc:
        raise _result_error(exc) from exc
    audit(db, "project.mix", user_id=principal.id, target_type="project", target_id=project.id, details={"pieces": len(body.items)}, ip=client_ip(request))
    return {"project_id": str(project.id), "job_id": str(job.id)}


@router.put("/clips/{clip_id}/rating")
def rate_clip(clip_id: uuid.UUID, body: ClipRating, request: Request, db: Session = Depends(get_db, scope="function"),
              principal: Principal = Depends(editor)) -> dict:
    """👍 / 👎 on a clip (and optionally why): new clips are picked with what the owner likes."""
    from ...learning import taste

    clip = db.get(Clip, clip_id)
    if clip is None:
        raise HTTPException(404, {"code": "not_found", "message": "Clip not found."})
    reason = body.reason or None
    if reason is not None and (body.rating == 0 or reason not in taste.REASONS or taste.REASONS[reason][1] != body.rating):
        raise HTTPException(422, {"code": "invalid_reason", "message": "That reason doesn't go with this rating."})
    clip.rating = body.rating or None
    clip.rating_reason = reason if body.rating else None
    clip.rated_at = utcnow() if body.rating else None
    db.flush()
    audit(db, "clip.rate", user_id=principal.id, target_type="clip", target_id=clip_id,
          details={"rating": body.rating, "reason": reason}, ip=client_ip(request))
    learned = taste.compute(db)
    return {"ok": True, "rating": clip.rating, "rating_reason": clip.rating_reason, "taste": learned.to_dict()}


@router.patch("/packages/{package_id}")
def edit_package(package_id: uuid.UUID, body: PackageEdit, request: Request, db: Session = Depends(get_db, scope="function"),
                 principal: Principal = Depends(editor)) -> dict:
    package = db.get(OutputPackage, package_id)
    if package is None:
        raise HTTPException(404, {"code": "not_found", "message": "Package not found."})
    privacy_before = package.privacy
    for key, value in body.model_dump(exclude_none=True).items():
        setattr(package, key, value)
    package.metadata_method = f"{package.metadata_method.split('+edited')[0]}+edited"
    if package.status == "scheduled":
        # A waiting video picks up the edits before it goes live; a privacy change can switch the mechanism.
        if schedule.remote_publication(db, package.id) is not None:
            schedule.kick(db)
        elif package.privacy != privacy_before:
            schedule.ensure_job(db, package, user_id=principal.id)
    audit(db, "package.edit", user_id=principal.id, target_type="package", target_id=package_id, ip=client_ip(request))
    return {"ok": True}


def _package(db: Session, package_id: uuid.UUID) -> OutputPackage:
    package = db.get(OutputPackage, package_id)
    if package is None:
        raise HTTPException(404, {"code": "not_found", "message": "Package not found."})
    return package


def _schedule_error(exc: schedule.ScheduleError) -> HTTPException:
    return HTTPException(409 if exc.code in ("daily_limit", "published", "not_scheduled") else 400,
                         {"code": exc.code, "message": str(exc)})


@router.post("/packages/{package_id}/publish")
def publish_package(package_id: uuid.UUID, request: Request, body: PublishRequest | None = None,
                    db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """Publish now, or schedule the exact time the post goes live (``scheduled_at``)."""
    package = _package(db, package_id)
    if package.status in schedule.SENT:
        raise HTTPException(409, {"code": "published", "message": schedule.already_sent(package.status)})
    if body is not None and body.scheduled_at is not None:
        try:
            result = schedule.schedule(db, package, body.scheduled_at, user_id=principal.id)
        except schedule.ScheduleError as exc:
            raise _schedule_error(exc) from exc
        audit(db, "publish.schedule", user_id=principal.id, target_type="package", target_id=package_id,
              details={"platform": package.platform, "scheduled_at": result["scheduled_at"], "mode": result["mode"]},
              ip=client_ip(request))
        return result
    package.scheduled_at = None
    package.status = "approved"
    db.flush()
    job = None
    if schedule.remote_publication(db, package.id) is not None:
        schedule.kick(db)  # the video already waits on YouTube: make it live now
    else:
        job = schedule.ensure_job(db, package, user_id=principal.id)
    schedule.refresh_project_status(db, db.get(Clip, package.clip_id).project_id)
    audit(db, "publish.request", user_id=principal.id, target_type="package", target_id=package_id,
          details={"platform": package.platform}, ip=client_ip(request))
    return {"job_id": str(job.id) if job else None, "scheduled_at": None, "mode": "now"}


class PostedRequest(BaseModel):
    #: The post's address, if the owner has it at hand.
    url: str | None = Field(None, max_length=1000)
    undo: bool = False


def _hand_error(exc: by_hand.HandError) -> HTTPException:
    return HTTPException(409 if exc.code in ("published", "busy", "no_video") else 422, {"code": exc.code, "message": str(exc)})


@router.get("/packages/{package_id}/by-hand")
def by_hand_details(package_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """Everything to post this one yourself: the text, the video and the platform's upload page."""
    try:
        return {**by_hand.details(db, _package(db, package_id)), "phone": get_settings().local_mode}
    except by_hand.HandError as exc:
        raise _hand_error(exc) from exc


@router.post("/packages/{package_id}/by-hand/phone")
def by_hand_phone(package_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    """A link for a phone on the same network (shown as a QR code): this video and its text, for half an hour."""
    if not get_settings().local_mode:
        raise HTTPException(400, {"code": "server", "message": "Open CLIPFORGE's own address on the phone instead."})
    try:
        link = by_hand.phone_link(db, _package(db, package_id), get_settings().data_dir)
    except by_hand.HandError as exc:
        raise _hand_error(exc) from exc
    if not link["urls"]:
        raise HTTPException(409, {"code": "no_network", "message": "This computer isn't on a home network. Connect it to the "
                                                                   "same Wi-Fi as the phone."})
    return link


@router.post("/packages/{package_id}/by-hand/posted")
def by_hand_posted(package_id: uuid.UUID, body: PostedRequest, request: Request, db: Session = Depends(get_db, scope="function"),
                   principal: Principal = Depends(editor)) -> dict:
    """The owner posted it themselves (or takes that back)."""
    package = _package(db, package_id)
    try:
        if body.undo:
            by_hand.undo(db, package)
        else:
            by_hand.mark_posted(db, package, url=body.url)
    except by_hand.HandError as exc:
        raise _hand_error(exc) from exc
    audit(db, "publish.by_hand", user_id=principal.id, target_type="package", target_id=package_id,
          details={"platform": package.platform, "undo": body.undo}, ip=client_ip(request))
    return {"ok": True, "status": package.status}


@router.post("/packages/force-publish")
def force_publish(body: ForcePublishRequest, request: Request, db: Session = Depends(get_db, scope="function"),
                  principal: Principal = Depends(editor)) -> dict:
    """Force publish the chosen videos now: ahead of other work, no schedule, no CLIPFORGE daily limit;
    platform limits are waited out and the post then goes out by itself (Settings → Publishing)."""
    ids = set(body.package_ids)
    clip_ids = set(body.clip_ids)
    if body.project_ids:
        clip_ids |= set(db.execute(select(Clip.id).where(Clip.project_id.in_(body.project_ids))).scalars())
    if clip_ids:
        query = select(OutputPackage).where(OutputPackage.clip_id.in_(clip_ids))
        if body.platforms:
            query = query.where(OutputPackage.platform.in_(body.platforms))
        ids |= {p.id for p in db.execute(query).scalars()}
    if not ids:
        raise HTTPException(400, {"code": "empty", "message": "Pick at least one video to force publish."})
    packages = db.execute(select(OutputPackage).where(OutputPackage.id.in_(ids))
                          .order_by(OutputPackage.created_at)).scalars().all()
    if body.turn_on and not app_settings.get_section(db, "publishing").force_publish:
        if not auth.role_at_least(principal.user.role, "admin"):
            raise HTTPException(403, {"code": "forbidden", "message": "Only an admin can switch Force publish on."})
        app_settings.update_section(db, "publishing", {"force_publish": True}, user_id=principal.id, ip=client_ip(request))
    try:
        result = schedule.force_publish(db, list(packages), user_id=principal.id)
    except schedule.ScheduleError as exc:
        raise HTTPException(409, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "publish.force", user_id=principal.id, target_type="package", target_id=None,
          details={"started": [s["package_id"] for s in result["started"]],
                   "skipped": [s["package_id"] for s in result["skipped"]]}, ip=client_ip(request))
    return result


@router.post("/packages/{package_id}/unschedule")
def unschedule_package(package_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                       principal: Principal = Depends(editor)) -> dict:
    """Cancel a scheduled post. A video already uploaded to YouTube stays there, private."""
    package = _package(db, package_id)
    try:
        result = schedule.unschedule(db, package)
    except schedule.ScheduleError as exc:
        raise _schedule_error(exc) from exc
    audit(db, "publish.unschedule", user_id=principal.id, target_type="package", target_id=package_id,
          details={"platform": package.platform}, ip=client_ip(request))
    return result


@router.get("/schedule")
def upcoming_posts(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """Scheduled and missed posts, soonest first, with how each one will go out."""
    rows = db.execute(select(OutputPackage, Clip, Project)
                      .join(Clip, Clip.id == OutputPackage.clip_id).join(Project, Project.id == Clip.project_id)
                      .where(OutputPackage.status.in_(("scheduled", "missed")))).all()
    items = []
    for package, clip, project in rows:
        remote = schedule.remote_publication(db, package.id)
        job = next(iter(schedule.active_jobs(db, package.id)), None) if remote is None else None
        at = package.scheduled_at or (job.run_after if job else None)
        items.append({"package_id": str(package.id), "platform": package.platform, "status": package.status,
                      "title": package.title or clip.title or "Untitled", "clip_rank": clip.rank,
                      "project_id": str(project.id), "project_title": project.title,
                      "scheduled_at": at, "owner_time": package.scheduled_at is not None,
                      "mode": schedule.mode(package), "privacy": package.privacy,
                      "uploaded": remote is not None, "remote_status": remote.status if remote else None,
                      "on_hold": not schedule.publishing_allowed(db, package.platform),
                      "last_error": remote.last_error if remote else None,
                      "thumbnail_url": _asset_url(package.thumbnail_asset_id or package.cover_asset_id)})
    items.sort(key=lambda i: (i["status"] != "missed", i["scheduled_at"].timestamp() if i["scheduled_at"] else float("inf")))

    # Finished clips not scheduled yet, and what went out in the last two weeks (the Schedule page).
    def brief(package: OutputPackage, clip: Clip, project: Project) -> dict:
        return {"package_id": str(package.id), "platform": package.platform, "status": package.status,
                "title": package.title or clip.title or "Untitled", "clip_rank": clip.rank,
                "project_id": str(project.id), "project_title": project.title, "privacy": package.privacy,
                "duration_s": round(clip.end_s - clip.start_s, 1),
                "published_at": package.updated_at,
                "thumbnail_url": _asset_url(package.thumbnail_asset_id or package.cover_asset_id)}

    base = (select(OutputPackage, Clip, Project).join(Clip, Clip.id == OutputPackage.clip_id)
            .join(Project, Project.id == Clip.project_id))
    ready = [brief(*row) for row in db.execute(
        base.where(OutputPackage.status.in_(("ready", "approved", "failed")))
        .order_by(Project.created_at.desc(), Clip.rank).limit(200)).all()]
    since = utcnow() - timedelta(days=14)
    recent = [brief(*row) for row in db.execute(
        base.where(OutputPackage.status.in_(schedule.SENT), OutputPackage.updated_at >= since)
        .order_by(OutputPackage.updated_at.desc()).limit(50)).all()]
    return {"timezone": schedule.zone(db).key, "items": items, "ready": ready, "recent": recent}


class ProjectLook(BaseModel):
    #: a client's look (Settings → Looks for clients), or None: the owner's own
    brand: str | None = Field(None, max_length=60)
    remake: bool = False
    #: 0.10.0: the owner says whose video it is (for the originality check); left out: nothing changes
    mine: bool | None = None


@router.patch("/projects/{project_id}")
def project_look(project_id: uuid.UUID, body: ProjectLook, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """0.9.0: which client a video is for; with ``remake`` its clips are made again in that look (posted ones stay as they are)."""
    from ...services import brands, clip_edits

    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    if body.mine is not None and "brand" not in body.model_fields_set:
        project.request = {**(project.request or {}), "mine": body.mine}
        audit(db, "project.mine", user_id=principal.id, target_type="project", target_id=project_id, details={"mine": body.mine}, ip=client_ip(request))
        return {"ok": True, "remaking": 0}
    if body.brand and brands.find(db, body.brand) is None:
        raise HTTPException(422, {"code": "brand", "message": "There is no such client look."})
    project.request = {**{k: v for k, v in (project.request or {}).items() if k != "brand"}, **({"brand": body.brand} if body.brand else {})}
    made = 0
    if body.remake:
        posted = set(db.execute(select(OutputPackage.clip_id).join(Publication, Publication.package_id == OutputPackage.id)
                                .where(Publication.status.notin_(("failed", "cancelled")))).scalars())
        for clip in db.execute(select(Clip).where(Clip.project_id == project.id).order_by(Clip.rank)).scalars():
            if clip.id in posted or "brand" in ((clip.features or {}).get("adjust") or {}):
                continue
            try:
                made += clip_edits.edit_clip(db, clip, force_render=True) is not None
            except clip_edits.EditError as exc:
                raise HTTPException(exc.status, {"code": exc.code, "message": str(exc)}) from exc
    audit(db, "project.look", user_id=principal.id, target_type="project", target_id=project_id, details=body.model_dump(), ip=client_ip(request))
    return {"ok": True, "remaking": made}


@router.delete("/projects/{project_id}")
def delete_project(project_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"),
                   principal: Principal = Depends(editor)) -> dict:
    """Delete a project and its rendered files (source media of shared sources is kept)."""
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    for job in db.execute(select(Job).where(Job.project_id == project_id, Job.status.in_(queue.ACTIVE))).scalars():
        queue.cancel(db, job.id, "Project deleted")
    storage = get_storage()
    # 0.9.0: the videos put together for this project's own clips (trailer, summary, mix) go with it, unless another project uses one
    used = set(db.execute(select(Clip.source_id).where(Clip.project_id == project_id)).scalars()) | {project.source_id}
    others = set(db.execute(select(Clip.source_id).where(Clip.project_id != project_id)).scalars()) | set(
        db.execute(select(Project.source_id).where(Project.id != project_id)).scalars())
    own = list(db.execute(select(Source).where(Source.id.in_(used - others - {None}), Source.platform == "assembled")).scalars())
    for asset in db.execute(select(MediaAsset).where((MediaAsset.project_id == project_id) | MediaAsset.source_id.in_([s.id for s in own]))).scalars():
        try:
            storage.delete(asset.storage_key)
        except OSError as exc:  # leftover files are removed by the retention clean-up
            log.warning("Could not delete %s: %s", asset.storage_key, exc)
    db.delete(project)
    db.flush()
    for source in own:
        db.delete(source)
    audit(db, "project.delete", user_id=principal.id, target_type="project", target_id=project_id, ip=client_ip(request))
    return {"ok": True}
