"""0.9.0: what the editing screens need besides the clips: the pictures and sound along the timeline, the music the tool makes,
the languages of the captions, and where adverts ran."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db.base import get_db
from ...db.models import Project
from ..deps import Principal, viewer

router = APIRouter(tags=["studio"])


def _source(db: Session, project_id: uuid.UUID) -> uuid.UUID:
    project = db.get(Project, project_id)
    if project is None or project.source_id is None:
        raise HTTPException(404, {"code": "not_found", "message": "Project not found."})
    return project.source_id


@router.get("/projects/{project_id}/strip")
def strip(project_id: uuid.UUID, start: float = Query(0.0, ge=0), end: float = Query(..., gt=0), count: int = Query(40, ge=4, le=120),
          source_id: uuid.UUID | None = None, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> FileResponse:
    from ...services import studio

    if end - start < 0.5:
        raise HTTPException(400, {"code": "range", "message": "The end has to be after the start."})
    source = _own_source(db, project_id, source_id)
    db.close()  # the picture takes a moment; no database connection is held for it
    path = studio.strip(source, round(start, 1), round(end, 1), count)
    if path is None:
        raise HTTPException(404, {"code": "no_picture", "message": "This video has no picture to show (or its files were tidied away)."})
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/projects/{project_id}/peaks")
def peaks(project_id: uuid.UUID, start: float = Query(0.0, ge=0), end: float = Query(..., gt=0), count: int = Query(400, ge=20, le=2000),
          source_id: uuid.UUID | None = None, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    from ...services import studio

    source = _own_source(db, project_id, source_id)
    db.close()
    return {"peaks": studio.peaks(source, start, end, count)}


def _own_source(db: Session, project_id: uuid.UUID, source_id: uuid.UUID | None) -> uuid.UUID:
    """The project's source, or the one a clip of it was put together from."""
    from sqlalchemy import select

    from ...db.models import Clip

    own = _source(db, project_id)
    if source_id is None or source_id == own:
        return own
    if db.execute(select(Clip.id).where(Clip.project_id == project_id, Clip.source_id == source_id).limit(1)).scalar_one_or_none() is None:
        raise HTTPException(404, {"code": "not_found", "message": "That video doesn't belong to this project."})
    return source_id


@router.get("/studio/options")
def options(_: Principal = Depends(viewer)) -> dict:
    from ...media.music import MOODS
    from ...speech.caption_language import LANGUAGES, plain_name

    return {"moods": [{"key": k, "label": label, "about": about} for k, (label, about) in MOODS.items()],
            "caption_languages": sorted(({"code": c, "label": plain_name(c)} for c in LANGUAGES), key=lambda x: x["label"])}


@router.get("/music/{mood}")
def music(mood: str, _: Principal = Depends(viewer)) -> FileResponse:
    """A few seconds of the mood to listen to."""
    from ...media import music as maker

    if mood not in maker.MOODS:
        raise HTTPException(404, {"code": "not_found", "message": "There is no such mood."})
    cache = get_settings().data_dir / "cache" / "music"
    return FileResponse(maker.preview(mood, cache), media_type="audio/wav", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/adverts")
def adverts(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> list[dict]:
    from ...services import adverts as service

    return service.ran(db)
