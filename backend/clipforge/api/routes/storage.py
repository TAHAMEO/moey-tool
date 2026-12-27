"""0.10.0: which drive and folder the videos are kept in, and moving them to another drive (storage/places.py)."""

from __future__ import annotations

import time
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db.base import get_db
from ...db.models import Job
from ...jobs import queue
from ...security.audit import audit
from ...storage import places
from ..deps import Principal, admin, client_ip, viewer

router = APIRouter(prefix="/storage", tags=["storage"])

_sizes: dict[str, tuple[float, tuple[int, int]]] = {}


def _size(folder: Path) -> tuple[int, int]:
    """Counted at most twice a minute: walking thousands of files takes a moment."""
    known = _sizes.get(str(folder))
    if known is None or time.monotonic() - known[0] > 30:
        known = (time.monotonic(), places.size_of(folder))
        _sizes[str(folder)] = known
    return known[1]


def _may_browse() -> bool:
    """The folders of the PC are shown to its own owner; on a server only what the operator named."""
    settings = get_settings()
    return settings.local_mode or not settings.is_production


def _allowed(path: str) -> None:
    if _may_browse():
        return
    roots = [Path(r) for r in get_settings().storage_roots]
    if not any(places._inside(Path(path), r) for r in roots):
        raise HTTPException(403, {"code": "storage_roots", "message": "On a server, add the drive as a volume and name it in "
                                                                      "CLIPFORGE_STORAGE_ROOTS first."})


def _bad(exc: places.PlaceError) -> HTTPException:
    return HTTPException(400, {"code": "storage", "message": str(exc)})


@router.get("/summary")
def summary(_: Principal = Depends(viewer)) -> dict:
    """For the line under the chat box: where the next video goes and how much room is left."""
    settings = get_settings()
    if settings.storage_backend == "s3":
        return {"managed": False}
    try:
        root = places.root_for(settings.data_dir)
    except places.PlaceError as exc:
        return {"managed": True, "ok": False, "message": str(exc)}
    free = places.free_gb(root)
    return {"managed": True, "ok": True, "path": str(root), "default": root == settings.data_dir, "free_gb": round(free, 1) if free is not None else None,
            "low": free is not None and free < places.load(settings.data_dir).keep_free_gb}


@router.get("")
def view(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(admin)) -> dict:
    settings = get_settings()
    if settings.storage_backend == "s3":
        return {"managed": False}
    data_dir = settings.data_dir
    chosen = places.load(data_dir)
    used = []
    for root in dict.fromkeys([places._root(data_dir, chosen.videos), *(Path(p) for p in chosen.known), data_dir]):
        here = places.there(data_dir, root)
        size, files = _size(root / "media") if here else (0, 0)
        work = _size(root / "work")[0] if here else 0
        disk = places.drive_view(root) if here else None
        used.append({"path": str(root), "default": root == data_dir, "there": here, "bytes": size, "files": files, "work_bytes": work,
                     "free": disk["free"] if disk else None, "total": disk["total"] if disk else None})
    waiting = places.to_move(data_dir)
    job = db.execute(select(Job).where(Job.type == "storage.move").order_by(Job.created_at.desc()).limit(1)).scalar_one_or_none()
    return {
        "managed": True, "browse": _may_browse() or bool(settings.storage_roots),
        "videos": chosen.videos or str(data_dir), "clips": chosen.clips, "spare": chosen.spare, "copies": chosen.copies,
        "keep_free_gb": chosen.keep_free_gb, "default": str(data_dir), "used": used,
        "to_move": {"files": len(waiting), "bytes": sum(w[2] for w in waiting)},
        "move": {"id": str(job.id), "status": job.status, "label": job.status_label, "progress": job.progress,
                 "result": job.result, "error": (job.error or {}).get("message")} if job else None,
    }


class Choice(BaseModel):
    videos: str | None = Field(None, max_length=400)
    clips: str | None = Field(None, max_length=400)
    spare: str | None = Field(None, max_length=400)
    copies: str | None = Field(None, max_length=400)
    keep_free_gb: float | None = Field(None, ge=1, le=500)


@router.put("")
def choose(body: Choice, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    settings = get_settings()
    if settings.storage_backend == "s3":
        raise HTTPException(400, {"code": "storage", "message": "This installation keeps its videos in cloud storage."})
    given = body.model_dump(exclude_unset=True)
    for name in ("videos", "clips", "spare", "copies"):
        if given.get(name) and Path(given[name]) != settings.data_dir:
            _allowed(given[name])
    try:
        places.choose(settings.data_dir, **given)
    except places.PlaceError as exc:
        raise _bad(exc) from exc
    audit(db, "storage.choose", user_id=principal.id, details=given, ip=client_ip(request))
    db.commit()
    return view(db, principal)


@router.post("/move")
def move(db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    job = queue.enqueue(db, "storage.move", {}, user_id=principal.id, dedupe_key="storage:move", max_attempts=2, priority=60,
                        status_label="Moving your videos")
    db.commit()
    _sizes.clear()
    return {"job_id": str(job.id)}


@router.get("/folders")
def folders(path: str = "", _: Principal = Depends(admin)) -> dict:
    """For the folder chooser: the drives, or the folders inside one."""
    settings = get_settings()
    if not path:
        roots = places.drives() if _may_browse() else [Path(r) for r in settings.storage_roots]
        return {"path": "", "parent": None, "drives": [d for d in (places.drive_view(r) for r in roots) if d], "folders": []}
    _allowed(path)
    here = Path(path)
    if not here.is_absolute():
        raise _bad(places.PlaceError("Choose a drive first."))
    try:
        inside = places.subfolders(here)
    except places.PlaceError as exc:
        raise _bad(exc) from exc
    return {"path": str(here), "parent": str(here.parent) if here.parent != here else "", "drive": places.drive_view(here), "folders": inside}


class NewFolder(BaseModel):
    path: str = Field(max_length=400)
    name: str = Field(min_length=1, max_length=80, pattern=r'^[^<>:"/\\|?*\x00-\x1f]+$')


@router.post("/folders")
def new_folder(body: NewFolder, _: Principal = Depends(admin)) -> dict:
    _allowed(body.path)
    name = body.name.strip(" .")
    parent = Path(body.path)
    if not name or not parent.is_absolute() or places._SYSTEM.match(str(parent / name)):
        raise _bad(places.PlaceError("Choose another name."))
    try:
        (parent / name).mkdir(exist_ok=True)
    except OSError as exc:
        raise _bad(places.PlaceError(f"The folder can't be made there ({exc.strerror}).")) from exc
    return {"path": str(parent / name)}
