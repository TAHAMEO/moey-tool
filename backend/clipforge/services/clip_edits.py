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
from . import covers


class EditError(ValueError):
    def __init__(self, message: str, *, code: str, status: int = 400):
        super().__init__(message)
        self.code, self.status = code, status


def source_duration(db: Session, clip: Clip) -> float | None:
    mez = db.execute(select(MediaAsset).where(MediaAsset.source_id == clip.source_id, MediaAsset.kind == "mezzanine")
                     .order_by(MediaAsset.created_at.desc())).scalars().first()
    return mez.duration_s if mez is not None else None


#: How many earlier versions of a clip Undo can go back through.
MAX_VERSIONS = 20
#: The shortest piece a hand-made cut may keep.
MIN_PIECE_S = 0.25


def snapshot(db: Session, clip: Clip) -> dict:
    """0.8.0: everything a person can change on a clip, with the finished videos it had."""
    db.flush()
    return {"start_s": clip.start_s, "end_s": clip.end_s, "title": clip.title, "editorial": clip.editorial,
            "transcript_text": clip.transcript_text, "adjust": (clip.features or {}).get("adjust"),
            "auto_look": (clip.features or {}).get("auto_look"),
            "renders": [str(r) for r in db.execute(select(Render.id).where(Render.clip_id == clip.id, Render.status == "done")
                                                   .order_by(Render.created_at)).scalars()]}


def longest(clip: Clip) -> float:
    """0.9.0: a whole recording, or several videos in one, may be longer than a Short."""
    from . import results

    return results.WHOLE_MAX_S if ((clip.features or {}).get("result") or {}).get("kind") in ("whole", "mix") else 180.0


def set_pieces(db: Session, clip: Clip, pieces: list[tuple[float, float]], *, most_s: float | None = None) -> None:
    """0.8.0 (edit by the words): the clip becomes exactly these stretches of the source, in this order."""
    from ..handlers.media_jobs import load_words

    limit = source_duration(db, clip) or float("inf")
    kept: list[list[float]] = []
    for a, b in pieces:
        a, b = max(0.0, float(a)), min(float(b), limit)
        if b - a < MIN_PIECE_S:
            continue
        if kept and 0 <= a - kept[-1][1] < 0.05:  # goes straight on: one piece
            kept[-1][1] = b
        else:
            kept.append([a, b])
    total = sum(b - a for a, b in kept)
    if total < 2:
        raise EditError("Keep at least 2 seconds.", code="range")
    if total > (most_s or longest(clip)) + 0.5:
        raise EditError("A Short can be at most 3 minutes long.", code="range")
    try:
        words = load_words(clip.source_id)
    except Exception:  # noqa: BLE001 - the transcript only fills in the text
        words = []
    segments = [{"role": "body", "first": 0, "last": 0, "start_s": round(a, 3), "end_s": round(b, 3),
                 "text": " ".join(w["text"] for w in words if a <= (w["start"] + w["end"]) / 2 < b)} for a, b in kept]
    clip.editorial = {"mode": "standard", "target_s": None, "segments": segments, "title": clip.title or "", "hook_text": None,
                      "chapter": None, "scores": {}, "total": clip.total_score, "rationale": [], "warnings": [], "method": "hand"}
    clip.start_s, clip.end_s = min(a for a, _ in kept), max(b for _, b in kept)
    clip.transcript_text = " ".join(s["text"] for s in segments).strip() or clip.transcript_text


def step_version(db: Session, clip: Clip, *, redo: bool = False, user_id: uuid.UUID | None = None) -> Job | None:
    """0.8.0: Undo / Redo. The earlier video is shown again at once when its file is still stored;
    otherwise it is made again (the returned job)."""
    features = dict(clip.features or {})
    source, target = ("undone", "versions") if redo else ("versions", "undone")
    stack = list(features.get(source) or [])
    if not stack:
        raise EditError("There is nothing to redo." if redo else "There is nothing to undo.", code="no_version", status=409)
    if any(j.status in ("queued", "running", "waiting") for j in db.execute(
            select(Job).where(Job.type == "media.render", Job.project_id == clip.project_id)).scalars()
           if (j.payload or {}).get("clip_id") == str(clip.id)):
        raise EditError("This clip is being made right now. Try again when it is ready.", code="busy", status=409)
    now, wanted = snapshot(db, clip), stack.pop()
    features[source], features[target] = stack, [*(features.get(target) or []), now][-MAX_VERSIONS:]
    features.pop("adjust", None)
    if wanted.get("adjust"):
        features["adjust"] = wanted["adjust"]
    if "auto_look" in wanted:
        features.pop("look_sent_back", None)
        features.pop("auto_look", None)
        if wanted["auto_look"]:
            features["auto_look"] = wanted["auto_look"]
    clip.features = features
    for name in ("start_s", "end_s", "title", "editorial", "transcript_text"):
        setattr(clip, name, wanted[name])
    looked_at = [k for k in now if k in wanted and k not in ("title", "renders")]
    if all(now[k] == wanted[k] for k in looked_at) \
            and now["renders"] == wanted["renders"]:
        return None  # only the title changed
    old = [r for r in (db.get(Render, uuid.UUID(i)) for i in wanted["renders"]) if r is not None]
    stored = [r for r in old if r.video_asset_id and asset_present(db.get(MediaAsset, r.video_asset_id))]
    if not stored or len(stored) < len(old):
        return edit_clip_render(db, clip, {}, user_id)
    for render in db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars():
        render.status = "superseded"
    for render in stored:
        render.status = "done"
    clip.status = "rendered"
    db.flush()
    from ..handlers.media_jobs import repoint_packages

    repoint_packages(db, clip.id)
    return None


def edit_clip_render(db: Session, clip: Clip, options: dict, user_id: uuid.UUID | None) -> Job:
    for render in db.execute(select(Render).where(Render.clip_id == clip.id, Render.status.in_(("done", "failed")))).scalars():
        render.status = "superseded"
    clip.status = "selected"
    return queue.enqueue(db, "media.render", {"clip_id": str(clip.id), "options": options}, queue="media",
                         project_id=clip.project_id, user_id=user_id, status_label="Rendering")


def find_moments(db: Session, project, query: str, *, count: int = 6) -> list[dict]:
    """0.8.0: "find the part where …": the passages of this video closest to what was asked, by meaning
    and by words. Nothing is made: the owner picks one and clips it."""
    import numpy as np

    from ..handlers.media_jobs import load_words
    from ..media import textutils as tu
    from ..providers.embeddings import get_embedder

    words = load_words(project.source_id)
    if not words:
        raise EditError("This video has no transcript yet.", code="no_transcript", status=409)
    sents = tu.sentences(words)
    embedder = get_embedder()
    asked = np.asarray(embedder.embed_one(query), dtype=np.float32)
    keys = set(tu.content_words(query)) or set(tu.tokens(query))
    vecs = np.asarray(embedder.embed([s.text for s in sents]), dtype=np.float32)
    # the asked-for words found in the sentence, rare ones counting more
    idf = tu.idf_table([s.text for s in sents])
    whole = sum(idf.get(k, 1.0) for k in keys) or 1.0
    hits = np.asarray([sum(idf.get(k, 1.0) for k in keys & set(tu.tokens(s.text))) / whole for s in sents], dtype=np.float32)
    score = 0.6 * (vecs @ asked) + 0.4 * hits
    out: list[dict] = []
    for i in np.argsort(-score):
        i = int(i)
        if score[i] < 0.12 or len(out) >= count:
            break
        first = last = i
        # a whole passage around it: up to about 30 s, growing toward the better side
        while sents[last].end - sents[first].start < 20 and (first > 0 or last + 1 < len(sents)):
            left = score[first - 1] if first > 0 else -9.0
            right = score[last + 1] + 0.05 if last + 1 < len(sents) else -9.0
            a, b = (first - 1, last) if left > right else (first, last + 1)
            if sents[b].end - sents[a].start > 40:
                break
            first, last = a, b
        start, end = max(0.0, sents[first].start - 0.15), sents[last].end + 0.3
        if any(min(end, m["end_s"]) - max(start, m["start_s"]) > 0.4 * (end - start) for m in out):
            continue
        out.append({"start_s": round(start, 2), "end_s": round(end, 2), "score": round(float(score[i]), 3), "match": sents[i].text,
                    "text": " ".join(s.text for s in sents[first:last + 1])})
    return out


def edit_clip(db: Session, clip: Clip, *, start_s: float | None = None, end_s: float | None = None,
              title: str | None = None, caption_style: str | None = None, burn_captions: bool | None = None,
              rerender: bool = True, force_render: bool = False, user_id: uuid.UUID | None = None,
              adjust: dict | None = None, pieces: list[tuple[float, float]] | None = None) -> Job | None:
    """Apply the changes; returns the re-render job when the video has to be made again."""
    before = snapshot(db, clip)
    if caption_style is not None and caption_style not in CAPTION_STYLES:
        raise EditError(f"Unknown caption style {caption_style!r}.", code="caption_style")
    length_before = clip.end_s - clip.start_s
    if start_s is not None:
        clip.start_s = max(0.0, float(start_s))
    if end_s is not None:
        limit = source_duration(db, clip)
        clip.end_s = min(float(end_s), limit) if limit else float(end_s)
    if pieces is not None:
        if start_s is not None or end_s is not None:
            raise EditError("Send either pieces or a start and end, not both.", code="range")
        set_pieces(db, clip, pieces)
    if clip.end_s - clip.start_s < 2:
        raise EditError("A clip must be at least 2 seconds long.", code="range")
    if (start_s is not None or end_s is not None) and (clip.editorial or {}).get("segments"):
        # Taking manual control of the bounds: the clip becomes a plain start/end clip. The
        # editorial timeline is kept (not deleted) so the decision can still be inspected.
        clip.editorial = {"superseded": clip.editorial, "reason": "bounds changed by hand"}
    if title is not None:
        clip.title = title
    if adjust and adjust.pop("another_look", None):  # 0.8.5: "try another look": Auto chooses again, not the same one
        worn = (clip.features or {}).get("auto_look") or {}
        clip.features = {**{k: v for k, v in (clip.features or {}).items() if k != "auto_look"},
                         "look_sent_back": worn.get("style") or worn.get("template")}
        if not worn.get("template"):
            adjust = {**adjust, "edit_style": "auto"}
    if adjust is not None:
        # 0.7.40: this clip's own editing (style, camera, add-ons) over the project's; None = as the project
        if adjust.get("edit_style"):
            from .. import styles as edit_styles
            from . import app_settings

            known = edit_styles.all_styles(app_settings.get_section(db, "clips").custom_styles)
            if adjust["edit_style"] != "auto" and adjust["edit_style"] not in known:
                raise EditError(f"Unknown editing style {adjust['edit_style']!r}.", code="edit_style")
        if adjust.get("template") and adjust["template"] not in ("none", "auto"):
            from .. import templates
            from . import app_settings

            if adjust["template"] not in templates.all_templates(app_settings.get_section(db, "clips").custom_templates):
                raise EditError(f"Unknown template {adjust['template']!r}.", code="template")
        merged = {**(clip.features or {}).get("adjust", {}), **adjust}
        clip.features = {**(clip.features or {}), "adjust": {k: v for k, v in merged.items() if v is not None}}
    if user_id is not None:  # a person's own choice: learn from it (learning/habits.py)
        from ..learning import habits

        habits.clip_edited(db, before_s=length_before if (start_s is not None or end_s is not None) else None,
                           after_s=clip.end_s - clip.start_s, caption_style=caption_style,
                           edit_style=(adjust or {}).get("edit_style"))
    changed_video = (start_s is not None or end_s is not None or caption_style or burn_captions is not None
                     or adjust is not None or pieces is not None)
    if snapshot(db, clip) != before:
        clip.features = {**(clip.features or {}), "versions": [*(clip.features or {}).get("versions", []), before][-MAX_VERSIONS:],
                         "undone": []}
    if not (rerender and (changed_video or force_render)):
        return None
    prepared = db.execute(select(MediaAsset).where(MediaAsset.source_id == clip.source_id,
                                                   MediaAsset.kind == "mezzanine")).scalars().all()
    if not any(asset_present(a) for a in prepared):
        raise EditError("This clip's source video is no longer stored (storage clean-up removes source videos after "
                        "the number of days set in Settings → Data), so it can't be re-rendered. Process the video "
                        "again.", code="source_removed", status=409)
    options = {k: v for k, v in {"caption_style": caption_style, "burn_captions": burn_captions}.items() if v is not None}
    return edit_clip_render(db, clip, options, user_id)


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
    from . import app_settings, brands, packaging

    if db.execute(select(OutputPackage).where(OutputPackage.clip_id == clip.id)).scalars().first() is not None:
        return 0
    project = db.get(Project, clip.project_id)
    source = db.get(Source, project.source_id) if project.source_id else None
    renders = {r.aspect: r for r in db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars()}
    vertical = renders.get("9:16") or next(iter(renders.values()), None)
    if vertical is None or source is None:
        return 0
    brand = brands.look(db, brands.of(db, project, clip))
    publishing = app_settings.get_section(db, "publishing")
    owned = bool((source.access_detail or {}).get("owned")) or source.platform in ("upload", "gdrive")
    copy = metadata.generate(clip.transcript_text, clip.hook, channel=brand.channel_name,
                             source_title=(source.source_metadata or {}).get("title"), source_url=source.normalized_url,
                             owned_source=owned, llm_title=clip.title or None, project_id=project.id, allow_llm=True,
                             credit_text=(project.request or {}).get("credit"))
    if not clip.title:
        clip.title = copy.youtube_title.replace(" #shorts", "")
    made = 0
    for platform in (clip.features or {}).get("platforms") or (project.request or {}).get("platforms") or publishing.platforms:
        package = OutputPackage(clip_id=clip.id, platform=platform)
        db.add(package)
        package.render_id = vertical.id
        package.metadata_method = copy.method
        package.privacy = (project.request or {}).get("privacy") or publishing.default_privacy
        for name, value in copy.for_platform(platform).items():
            setattr(package, name, value)
        if platform == "youtube":
            package.subtitle_asset_id = vertical.srt_asset_id
            package.thumbnail_asset_id = covers.for_package(db, vertical)
        else:
            package.cover_asset_id = covers.for_package(db, vertical)
        package.status = "ready"
        packaging.finish(db, project, clip, package)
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
    from . import longvideo

    analyses = load_analysis(project.source_id)
    profile = analyses.get("audio_profile") or {}
    sigs = highlights.SourceSignals(duration=duration, levels_db=profile.get("levels_db", []),
                                    silences=[tuple(x) for x in profile.get("silences", [])],
                                    scenes=analyses.get("scenes") if isinstance(analyses.get("scenes"), list) else [],
                                    visual=analyses.get("visual") if isinstance(analyses.get("visual"), list) else [],
                                    events=analyses.get("audio_events") if isinstance(analyses.get("audio_events"), list) else [], replayed=longvideo.replayed(analyses))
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
