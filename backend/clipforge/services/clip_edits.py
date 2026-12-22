"""Changing a clip (its bounds, captions, title) and re-rendering it.

Shared by the clip editor in My Videos and by Brain Chat, so a change asked for in the chat does
exactly what the buttons do.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.models import Clip, Job, MediaAsset, OutputPackage, Render
from ..jobs import queue
from ..media.caption_styles import CAPTION_STYLES
from ..storage import asset_present


class EditError(ValueError):
    def __init__(self, message: str, *, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def source_duration(db: Session, clip: Clip) -> float | None:
    mez = db.execute(select(MediaAsset).where(MediaAsset.source_id == clip.source_id, MediaAsset.kind == "mezzanine")
                     .order_by(MediaAsset.created_at.desc())).scalars().first()
    return mez.duration_s if mez is not None else None


def edit_clip(db: Session, clip: Clip, *, start_s: float | None = None, end_s: float | None = None,
              title: str | None = None, caption_style: str | None = None, burn_captions: bool | None = None,
              rerender: bool = True, force_render: bool = False, user_id: uuid.UUID | None = None,
              adjust: dict | None = None) -> Job | None:
    """Apply the changes; returns the re-render job when the video has to be made again."""
    if caption_style is not None and caption_style not in CAPTION_STYLES:
        raise EditError(f"Unknown caption style {caption_style!r}.", code="caption_style")
    length_before = clip.end_s - clip.start_s
    if start_s is not None:
        clip.start_s = max(0.0, float(start_s))
    if end_s is not None:
        limit = source_duration(db, clip)
        clip.end_s = min(float(end_s), limit) if limit else float(end_s)
    if clip.end_s - clip.start_s < 2:
        raise EditError("A clip must be at least 2 seconds long.", code="range")
    if (start_s is not None or end_s is not None) and (clip.editorial or {}).get("segments"):
        # Taking manual control of the bounds: the clip becomes a plain start/end clip. The
        # editorial timeline is kept (not deleted) so the decision can still be inspected.
        clip.editorial = {"superseded": clip.editorial, "reason": "bounds changed by hand"}
    if title is not None:
        clip.title = title
    if adjust is not None:
        # 0.7.40: this clip's own editing (style, camera, add-ons) over the project's; None = as the project
        if adjust.get("edit_style"):
            from .. import styles as edit_styles
            from . import app_settings

            known = edit_styles.all_styles(app_settings.get_section(db, "clips").custom_styles)
            if adjust["edit_style"] != "auto" and adjust["edit_style"] not in known:
                raise EditError(f"Unknown editing style {adjust['edit_style']!r}.", code="edit_style")
        merged = {**(clip.features or {}).get("adjust", {}), **adjust}
        clip.features = {**(clip.features or {}), "adjust": {k: v for k, v in merged.items() if v is not None}}
    if user_id is not None:  # a person's own choice: learn from it (learning/habits.py)
        from ..learning import habits

        habits.clip_edited(db, before_s=length_before if (start_s is not None or end_s is not None) else None,
                           after_s=clip.end_s - clip.start_s, caption_style=caption_style,
                           edit_style=(adjust or {}).get("edit_style"))
    changed_video = (start_s is not None or end_s is not None or caption_style or burn_captions is not None
                     or adjust is not None)
    if not (rerender and (changed_video or force_render)):
        return None
    prepared = db.execute(select(MediaAsset).where(MediaAsset.source_id == clip.source_id,
                                                   MediaAsset.kind == "mezzanine")).scalars().all()
    if not any(asset_present(a) for a in prepared):
        raise EditError("This clip's source video is no longer stored (storage clean-up removes source videos after "
                        "the number of days set in Settings → Data), so it can't be re-rendered. Process the video "
                        "again.", code="source_removed", status=409)
    for render in db.execute(select(Render).where(Render.clip_id == clip.id)).scalars():
        render.status = "superseded"
    options = {k: v for k, v in {"caption_style": caption_style, "burn_captions": burn_captions}.items() if v is not None}
    clip.status = "selected"
    return queue.enqueue(db, "media.render", {"clip_id": str(clip.id), "options": options}, queue="media",
                         project_id=clip.project_id, user_id=user_id, status_label="Rendering")


def set_title(db: Session, clip: Clip, title: str, *, platform: str | None = None) -> list[str]:
    """New title for the clip and its not-yet-published packages. Returns the platforms changed."""
    title = " ".join(title.split())[:100]
    if not title:
        raise EditError("The title is empty.", code="title")
    clip.title = title
    changed = []
    for package in db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id)).scalars():
        if platform and platform != "all" and package.platform != platform:
            continue
        if package.status in ("published", "in_inbox", "publishing"):
            continue
        if package.platform == "youtube":
            suffix = " #shorts" if package.title.endswith("#shorts") and len(title) <= 92 else ""
            package.title = title + suffix
        else:
            _first, _, rest = (package.caption or "").partition("\n")
            package.caption = title + ("\n" + rest if rest else "")
            package.title = title
        package.metadata_method = f"{package.metadata_method.split('+edited')[0]}+edited"
        changed.append(package.platform)
    return changed


def add_clip(db: Session, project, *, start_s: float, end_s: float, adjust: dict | None = None,
             user_id: uuid.UUID | None = None) -> tuple[Clip, Job]:
    """0.7.40: a clip the owner marked on the timeline (from here to there): made like the others
    (same editing, captions and checks); its titles and captions are written once it is rendered."""
    if project.source_id is None:
        raise EditError("This project has no source video.", code="no_source", status=409)
    start_s, end_s = max(0.0, float(start_s)), float(end_s)
    if end_s - start_s < 3:
        raise EditError("Mark at least 3 seconds.", code="range")
    if end_s - start_s > 180:
        raise EditError("A Short can be at most 3 minutes long.", code="range")
    try:
        from ..handlers.media_jobs import load_words

        words = load_words(project.source_id)
    except Exception:  # noqa: BLE001 - the transcript only fills in the text
        words = []
    text = " ".join(w["text"] for w in words if w["end"] > start_s and w["start"] < end_s)
    rank = 1 + max((c.rank for c in db.execute(select(Clip).where(Clip.project_id == project.id)).scalars()), default=0)
    clip = Clip(project_id=project.id, source_id=project.source_id, rank=rank, start_s=start_s, end_s=end_s,
                title="", hook=text.split(".")[0][:200], transcript_text=text, scores={}, total_score=0.0,
                reasons=["marked by hand on the timeline"], features={"manual": True, **({"adjust": adjust} if adjust else {})},
                scoring_method="manual", status="selected")
    db.add(clip)
    db.flush()
    job = edit_clip(db, clip, force_render=True, user_id=user_id)
    return clip, job


def package_new_clip(db: Session, clip: Clip) -> int:
    """Titles, captions and platform packages for a clip added after the project finished (a manual
    clip): what the workflow's packaging does for the others. Returns the packages made."""
    from ..db.models import Project, Source
    from ..media import metadata
    from . import app_settings

    if db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id)).scalars().first() is not None:
        return 0
    project = db.get(Project, clip.project_id)
    source = db.get(Source, project.source_id) if project.source_id else None
    renders = {r.aspect: r for r in db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars()}
    vertical = renders.get("9:16") or next(iter(renders.values()), None)
    if vertical is None or source is None:
        return 0
    brand = app_settings.get_section(db, "brand")
    publishing = app_settings.get_section(db, "publishing")
    owned = bool((source.access_detail or {}).get("owned")) or source.platform in ("upload", "gdrive")
    copy = metadata.generate(clip.transcript_text, clip.hook, channel=brand.channel_name,
                             source_title=(source.source_metadata or {}).get("title"), source_url=source.normalized_url,
                             owned_source=owned, llm_title=clip.title or None, project_id=project.id, allow_llm=True,
                             credit_text=(project.request or {}).get("credit"))
    if not clip.title:
        clip.title = copy.youtube_title.replace(" #shorts", "")
    made = 0
    for platform in (project.request or {}).get("platforms") or publishing.platforms:
        package = OutputPackage(clip_id=clip.id, platform=platform)
        db.add(package)
        package.render_id = vertical.id
        package.metadata_method = copy.method
        package.privacy = (project.request or {}).get("privacy") or publishing.default_privacy
        for name, value in copy.for_platform(platform).items():
            setattr(package, name, value)
        if platform == "youtube":
            package.subtitle_asset_id = vertical.srt_asset_id
            package.thumbnail_asset_id = vertical.thumbnail_asset_id
        else:
            package.cover_asset_id = vertical.thumbnail_asset_id
        package.status = "ready"
        made += 1
    db.flush()
    return made


def auto_clips(db: Session, project, *, start_s: float | None = None, end_s: float | None = None, count: int = 1,
               user_id: uuid.UUID | None = None) -> list[tuple[Clip, Job]]:
    """0.7.40 ("Auto" on the timeline): the best moments inside the marked stretch (or the whole video),
    picked the way new clips are (what is said, how it is said, the reactions), each the whole
    engaging part, not overlapping the clips already made, and made like the others."""
    from ..handlers.media_jobs import load_analysis, load_words
    from ..media import highlights

    words = load_words(project.source_id)
    if not words:
        raise EditError("This video has no transcript yet.", code="no_transcript", status=409)
    duration = words[-1]["end"]
    a, b = max(0.0, start_s or 0.0), min(duration, end_s or duration)
    existing = [(c.start_s, c.end_s) for c in db.execute(select(Clip).where(Clip.project_id == project.id)).scalars()]
    inside = [w for w in words if a <= w["start"] and w["end"] <= b]
    if len(inside) < 8:
        raise EditError("There is too little speech in that stretch to make a clip.", code="range")
    analyses = load_analysis(project.source_id)
    profile = analyses.get("audio_profile") or {}
    sigs = highlights.SourceSignals(duration=duration, levels_db=profile.get("levels_db", []),
                                    silences=[tuple(x) for x in profile.get("silences", [])],
                                    scenes=analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else [],
                                    visual=analyses.get("visual") if isinstance(analyses.get("visual"), list) else [],
                                    events=analyses.get("audio_events") if isinstance(analyses.get("audio_events"), list) else [])
    req = highlights.SelectionRequest(count=max(1, count) + len(existing), min_s=min(20.0, (b - a) * 0.8),
                                      max_s=min(179.0, b - a), length_free=True, llm_rerank=False)
    chosen, _stats = highlights.select(inside, sigs, req)
    made: list[tuple[Clip, Job]] = []
    for cand in sorted(chosen, key=lambda c: c.total, reverse=True):
        s0, s1 = highlights.padded_bounds(cand, words, duration)
        s0, s1 = max(a, s0), min(b, s1)
        if any(min(s1, y) - max(s0, x) > 0.3 * (s1 - s0) for x, y in existing):
            continue
        clip, job = add_clip(db, project, start_s=s0, end_s=s1, user_id=user_id)
        clip.reasons = [*cand.reasons, "picked by Auto on the timeline"]
        clip.scores, clip.total_score, clip.scoring_method = cand.scores, cand.total, cand.method
        existing.append((s0, s1))
        made.append((clip, job))
        if len(made) >= count:
            break
    if not made:
        raise EditError("No new moment there that isn't already a clip.", code="nothing_new", status=409)
    return made
