"""Everything a long video needs on YouTube (0.9.0): titles to choose from, a description with chapters, tags, and thumbnails
made from its own pictures. Nothing is changed on the channel: the owner copies what they like."""

from __future__ import annotations

import logging
import re
import uuid

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db.base import session_scope
from ..db.models import Analysis, Job, MediaAsset, Project, Source
from ..jobs import queue

log = logging.getLogger(__name__)
KIND, VERSION = "long_kit", "1"
LANGUAGE = {"hi": "Hindi", "ur": "Urdu", "en": "English"}


class _Asked(BaseModel):
    titles: list[str] = Field(default_factory=list)
    intro: str = ""
    tags: list[str] = Field(default_factory=list)
    thumbnail_texts: list[str] = Field(default_factory=list)


def ask(db: Session, project: Project, *, user_id: uuid.UUID | None = None) -> Job:
    from .results import ResultError

    if project.source_id is None:
        raise ResultError("This project has no source video.", code="no_source", status=409)
    busy = db.execute(select(Job).where(Job.type == "media.long_kit", Job.project_id == project.id, Job.status.in_(queue.ACTIVE))).scalars().first()
    return busy or queue.enqueue(db, "media.long_kit", {"project_id": str(project.id)}, queue="media", project_id=project.id, user_id=user_id,
                                 status_label="Titles, chapters and thumbnails")


def clock(seconds: float) -> str:
    s = int(seconds)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def chapter_lines(chapters: list[dict], duration: float) -> list[str]:
    """As YouTube wants them: the first at 0:00, each at least 10 seconds, at least three; else none."""
    rows: list[tuple[int, str]] = []
    for c in chapters:
        at = 0 if not rows else int(c["start_s"])
        title = " ".join(str(c.get("title") or "").split())[:90]
        if title and (not rows or at - rows[-1][0] >= 10) and duration - at >= 10:
            rows.append((at, title))
    return [f"{clock(at)} {title}" for at, title in rows] if len(rows) >= 3 else []


def description(intro: str, chapters: list[str], *, source: Source, tags: list[str], ending: str = "") -> str:
    hashtags = " ".join("#" + re.sub(r"\W+", "", t) for t in tags[:3] if re.sub(r"\W+", "", t))
    parts = [intro.strip(), "\n".join(chapters), ending.strip(), hashtags]
    return "\n\n".join(p for p in parts if p)[:5000]


def _named(title: str) -> str:
    """The title, unless it is only the name of a file."""
    return "" if re.search(r"(?i)\.(mp4|mov|mkv|webm|m4v|avi|mp3|wav|m4a)$", title.strip()) or not re.search(r"\s", title.strip()) else title.strip()


def _intro(rows: list, most: int = 400) -> str:
    """Whole sentences from the start of the video, none twice."""
    out: list[str] = []
    seen: set[str] = set()
    for r in rows:
        text = " ".join(r.text.split())
        key = re.sub(r"\W+", " ", text.lower()).strip()
        if r.runway or r.cta or r.dangling or not key or key in seen:
            continue
        if out and sum(len(t) + 1 for t in out) + len(text) > most:
            break
        seen.add(key)
        out.append(text if len(text) <= most else text[:most].rsplit(" ", 1)[0] + " …")
    return " ".join(out)


def _words_alone(words: list[dict], title: str, chapters: list[dict], rows: list) -> _Asked:
    """Without an AI model: the video's own strongest lines and the subjects of its chapters."""
    from ..media import metadata

    text = " ".join(w["text"] for w in words)
    strong = [r.text.strip() for r in sorted((r for r in rows if 5 <= r.words <= 14 and not (r.dangling or r.runway or r.cta)), key=lambda r: -(0.6 * r.hook + 0.3 * r.info + 0.3 * r.emotion + 0.2 * r.question))]
    strong = [t for t in strong if not re.match(r"(?i)(so|it'?s|let'?s|here|well|okay|and|but|he|she|they)\b[,\s]", t)] or strong
    # 0.9.0: "Alright, so let's try and cross here", "Oh, wow, look at this" and "A quarter in, West Ham" are no titles
    says = [t for t in strong if metadata.says_something(t)]
    strong = says or strong
    subjects = list(dict.fromkeys(" ".join(str(c.get("title") or "").split()) for c in chapters if c.get("title")))
    copy = metadata.local_copy(text[:6000], strong[0] if strong else title, source_title=title)
    titles = list(dict.fromkeys(t for t in [_named(title), *(s.rstrip(".") for s in strong[:4]), *([" · ".join(subjects[:3])] if len(subjects) > 1 else [])] if t)) or [title]
    return _Asked(titles=[t[:100] for t in titles], intro=_intro(rows), tags=copy.youtube_tags[:15],
                  thumbnail_texts=[t for t in subjects if 1 < len(t.split()) <= 5][:4] or [" ".join(s.rstrip(".?!").split()[:5]) for s in strong[:3]] or [title])


def _asked(words: list[dict], chapters: list[dict], rows: list, title: str, language: str, *, job_id=None, project_id=None) -> tuple[_Asked, str]:
    from ..providers.base import ChatMessage, NoProviderAvailable
    from ..providers.hub import TaskSpec, hub
    from ..security.untrusted import GUARD_INSTRUCTION, fence

    text = " ".join(w["text"] for w in words)
    said = text if len(text) < 14000 else " … ".join(text[int(k * (len(text) - 2000) / 6):][:2000] for k in range(7))
    about = "\n".join(f"{clock(c['start_s'])} {c.get('title', '')}: {c.get('summary', '')}" for c in chapters[:30])
    messages = [ChatMessage("system", (
        f"You write the YouTube texts for a long video, in {LANGUAGE.get(language, 'the language that is spoken in it')}. Say only what is really in the video. "
        'Return JSON only: {"titles": [6 titles, each under 70 characters, each a different idea: a promise, a question, a number, a surprising fact, a mistake, a story], '
        '"intro": "2-3 sentences for the top of the description: what the viewer gets", "tags": [12-15 search phrases], '
        '"thumbnail_texts": [4 texts of 2-5 words for the picture; they add to the title and don\'t repeat it]}. No emojis, no "in this video". ' + GUARD_INSTRUCTION)),
        ChatMessage("user", f"Its title now: {fence('title', title, 200)}\n\n{fence('chapters', about, 5000)}\n\n{fence('said', said, 15000)}")]
    try:
        parsed, result = hub.complete_json(TaskSpec("long_video_texts", quality=3, temperature=0.7, max_tokens=1600, job_id=job_id, project_id=project_id, timeout_s=240), messages, _Asked)
    except NoProviderAvailable:
        return _words_alone(words, title, chapters, rows), "from its own lines (connect an AI model for better ones)"
    own = _words_alone(words, title, chapters, rows)
    clean = _Asked(titles=[" ".join(t.split()).strip('"“”')[:100] for t in parsed.titles if t.strip()][:8] or own.titles, intro=parsed.intro.strip()[:900] or own.intro,
                   tags=[" ".join(t.split()).lstrip("#")[:60] for t in parsed.tags if t.strip()][:15] or own.tags,
                   thumbnail_texts=[" ".join(t.split()).strip('"“”.')[:48] for t in parsed.thumbnail_texts if t.strip()][:5] or own.thumbnail_texts)
    return clean, result.model


def make(project_id: uuid.UUID, *, job_id=None, progress=lambda *a: None) -> dict:
    """The whole kit; stored with the source, so it is there when the page is opened again."""
    import tempfile
    from pathlib import Path

    from ..config import get_settings
    from ..editorial import chapters as chap
    from ..handlers.media_jobs import _asset, _commit, _source_paths, _writable, spoken_language
    from ..media import picture_text, thumbnails
    from . import app_settings, brands, results

    with session_scope() as db:
        project = db.get(Project, project_id)
        source = db.get(Source, project.source_id)
        source_id, title = source.id, (source.source_metadata or {}).get("title") or project.title
        kit = brands.of(db, project)
        accent = brands.look(db, kit).accent_color
        ending = kit.post_ending if kit is not None else ""
        font = (kit.caption_font if kit is not None else "") or ""
        languages = app_settings.get_section(db, "clips").languages
        db.expunge(source)
    words, analyses = results.words_and_analyses(source_id)
    duration = words[-1]["end"]
    progress(0.05, "Finding the chapters")
    table, found = results._table(words, analyses)
    known = _known_chapters(source_id)
    if known:
        chapters = known
    else:
        chap.describe_with_llm(table, found, job_id=job_id, project_id=project_id)
        chapters = [{"start_s": c.start_s, "end_s": c.end_s, "title": c.title, "summary": c.summary} for c in found]
    progress(0.35, "Writing titles")
    texts, by = _asked(words, chapters, table.rows, title, spoken_language(source_id, languages[0])[:2], job_id=job_id, project_id=project_id)
    lines = chapter_lines(chapters, duration)
    data = {"titles": texts.titles, "description": description(texts.intro, lines, source=source, tags=texts.tags, ending=ending), "chapters": lines, "tags": texts.tags,
            "thumbnail_texts": texts.thumbnail_texts, "thumbnails": [], "by": by}
    paths = _source_paths(source_id)
    if paths["has_video"]:
        heat = replayed(analyses)
        with tempfile.TemporaryDirectory(dir=get_settings().work_dir, prefix="longkit-") as tmp:
            for n, (a, b) in enumerate(_moments(chapters, heat, duration, 3)):
                progress(0.5 + 0.15 * n, "Making thumbnails")
                try:
                    still = thumbnails.extract_frame(paths["mezzanine"], thumbnails.best_frame_time(paths["mezzanine"], a, b, people_first=True), Path(tmp) / f"{n}.jpg")
                    text = texts.thumbnail_texts[n % len(texts.thumbnail_texts)] if texts.thumbnail_texts else title
                    for one in picture_text.make(still, text, shape="16:9", colour=accent if kit is not None else "", font=font, most=2):
                        key = f"projects/{project_id}/longkit/{uuid.uuid4().hex}.jpg"
                        out = _writable(key)
                        one.image.resize((1280, 720)).save(out, "JPEG", quality=92, subsampling=0)
                        _commit(key, out)
                        with session_scope() as db:
                            row = _asset(db, kind="thumbnail", key=key, project_id=project_id, mime="image/jpeg", path=out, info={"size": [1280, 720], "for": "long_video", "text": text, "style": one.style})
                            data["thumbnails"].append({"asset_id": str(row.id), "text": text, "style": one.name})
                except Exception as exc:  # noqa: BLE001 - one picture that fails doesn't take the rest with it
                    log.warning("Thumbnail %s failed: %s", n, exc)
    with session_scope() as db:
        row = db.execute(select(Analysis).where(Analysis.source_id == source_id, Analysis.kind == KIND, Analysis.version == VERSION)).scalar_one_or_none()
        if row is None:
            db.add(Analysis(source_id=source_id, kind=KIND, version=VERSION, data=data))
        else:
            _forget(db, row.data)
            row.data = data
    return {"titles": len(data["titles"]), "chapters": len(lines), "thumbnails": len(data["thumbnails"])}


def _forget(db: Session, old: dict) -> None:
    from ..storage import get_storage

    for t in (old or {}).get("thumbnails") or []:
        asset = db.get(MediaAsset, uuid.UUID(t["asset_id"]))
        if asset is not None:
            get_storage().delete(asset.storage_key)
            db.delete(asset)


def _known_chapters(source_id: uuid.UUID) -> list[dict]:
    from ..editorial.service import load_chapters

    rows = load_chapters(source_id)
    return rows if any(str(c.get("method") or "").startswith("llm") for c in rows) else []


def _moments(chapters: list[dict], heat: list[tuple[float, float, float]], duration: float, count: int) -> list[tuple[float, float]]:
    """Where to look for a good picture: what viewers replayed, then evenly through the video."""
    out: list[tuple[float, float]] = []
    for a, b, _v in sorted(heat, key=lambda h: -h[2]):
        if len(out) < count - 1 and all(abs(a - x) > duration / 12 for x, _ in out):
            out.append((max(0.0, a - 6), min(duration, max(b, a + 16))))
    k = 0
    while len(out) < count and k < count * 3:
        at = duration * (0.12 + 0.76 * (k + 0.5) / count) if k < count else duration * k / (count * 3)
        if all(abs(at - x) > min(20.0, duration / 8) for x, _ in out):
            out.append((max(0.0, at - 15), min(duration, at + 15)))
        k += 1
    return out[:count]


def replayed(analyses: dict) -> list[tuple[float, float, float]]:
    """What viewers watched again (YouTube's own curve): stretches clearly above the rest, 0-1. The first seconds are always
    high, because everybody starts there; they don't count."""
    rows = [(float(r[0]), float(r[1]), float(r[2])) for r in analyses.get("replayed") or [] if len(r) == 3]
    if len(rows) < 10:
        return []
    rest = rows[max(1, len(rows) // 33):]
    values = sorted(v for *_, v in rest)
    middle, top = values[len(values) // 2], values[-1]
    if top - middle < 0.12:
        return []  # a flat curve says nothing
    return [(a, b, min(1.0, (v - middle) / (top - middle))) for a, b, v in rest if v > middle + 0.35 * (top - middle)]


def view(db: Session, project: Project) -> dict | None:
    row = db.execute(select(Analysis).where(Analysis.source_id == project.source_id, Analysis.kind == KIND, Analysis.version == VERSION)).scalar_one_or_none()
    if row is None:
        return None
    return {**row.data, "thumbnails": [{**t, "url": f"/api/media/{t['asset_id']}"} for t in row.data.get("thumbnails") or []], "made_at": row.created_at}
