"""Clip Doctor (0.8.8): Shorts that got stuck, why people left, and a new version of them (doctor/)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...db.models import Checkup, Job
from ...doctor import service
from ...jobs import queue
from ...platforms.http import PlatformError
from ...security.audit import audit
from ..deps import Principal, client_ip, editor, viewer

router = APIRouter(prefix="/doctor", tags=["doctor"])

MAX_CSV_BYTES = 2 * 1024 * 1024


class NewCheckup(BaseModel):
    url: str | None = Field(None, max_length=1000)
    asset_id: uuid.UUID | None = None
    #: the seconds where people left, read off YouTube Studio
    seconds: list[float] | None = Field(None, max_length=3)


class ReadRequest(BaseModel):
    asset_id: uuid.UUID | None = None
    seconds: list[float] | None = Field(None, max_length=3)


class MakeRequest(BaseModel):
    order: list[int] | None = Field(None, max_length=200)
    captions: bool | None = None


def _row(db: Session, checkup_id: uuid.UUID) -> Checkup:
    row = db.get(Checkup, checkup_id)
    if row is None:
        raise HTTPException(404, {"code": "not_found", "message": "This checkup doesn't exist."})
    return row


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, service.DoctorError):
        return HTTPException(exc.status, {"code": exc.code, "message": str(exc)})
    return HTTPException(502, {"code": "platform", "message": f"YouTube didn't answer as expected: {str(exc)[:200]}"})


@router.get("")
def overview(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    rows = db.execute(select(Checkup).where(Checkup.state != "dismissed").order_by(Checkup.posted_at.desc().nulls_last(), Checkup.created_at.desc())
                      .limit(200)).scalars().all()
    last = db.execute(select(Job).where(Job.type == "doctor.scan").order_by(Job.created_at.desc())).scalars().first()
    done = db.execute(select(Job).where(Job.type == "doctor.scan", Job.status == "completed").order_by(Job.finished_at.desc())).scalars().first()
    return {"connected": bool(service.channels(db)), "looking": last is not None and last.status in ("queued", "running"),
            "looked_at": done.finished_at if done else None, "last": done.result if done else None,
            "problem": str((last.error or {}).get("message") or "") if last is not None and last.status == "failed" else None,
            # the ones that can be read come first, the newest of them on top
            "checkups": sorted((service.view(db, row) for row in rows), key=lambda x: not (x["has_graph"] or x["state"] != "found"))}


@router.post("/scan")
def scan(db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    if not service.channels(db):
        raise HTTPException(409, {"code": "not_connected", "message": "Connect your YouTube channel first (Connections)."})
    job = queue.enqueue(db, "doctor.scan", {"by_hand": True}, dedupe_key="doctor-scan", user_id=principal.id, priority=50, max_attempts=2,
                        status_label="Looking through your channel")
    return {"job_id": str(job.id)}


@router.post("")
def add(body: NewCheckup, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    try:
        row = service.add(db, url=body.url, asset_id=body.asset_id, seconds=body.seconds, user_id=principal.id)
        service.read(db, row, user_id=principal.id)
    except (service.DoctorError, PlatformError) as exc:
        raise _error(exc) from exc
    db.flush()
    return service.view(db, row, full=True)


@router.get("/{checkup_id}")
def detail(checkup_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    return service.view(db, _row(db, checkup_id), full=True)


@router.post("/{checkup_id}/read")
def read(checkup_id: uuid.UUID, body: ReadRequest | None = None, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """Find out why people left (also again, with a file or other seconds)."""
    row, body = _row(db, checkup_id), body or ReadRequest()
    try:
        told = body.seconds is not None and bool((row.finding or {}).get("lines"))
        if body.seconds is not None:
            service.tell(row, seconds=body.seconds)
        if body.asset_id is not None or not told:
            service.read(db, row, user_id=principal.id, asset_id=body.asset_id)
    except (service.DoctorError, PlatformError) as exc:
        raise _error(exc) from exc
    db.flush()
    return service.view(db, row, full=True)


@router.post("/{checkup_id}/graph")
async def graph(checkup_id: uuid.UUID, file: UploadFile = File(...), db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    """YouTube Studio's audience retention as a file, for a channel that isn't connected."""
    row = _row(db, checkup_id)
    data = await file.read(MAX_CSV_BYTES + 1)
    if len(data) > MAX_CSV_BYTES:
        raise HTTPException(413, {"code": "too_large", "message": "CSV files up to 2 MB."})
    try:
        service.tell(row, curve=service.curve_from_csv(data))
    except service.DoctorError as exc:
        raise _error(exc) from exc
    db.flush()
    return service.view(db, row, full=True)


@router.post("/{checkup_id}/make")
def make(checkup_id: uuid.UUID, body: MakeRequest | None = None, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """The new version, beside the old one. Nothing is posted."""
    row, body = _row(db, checkup_id), body or MakeRequest()
    try:
        service.make(db, row, order=body.order, captions=body.captions, user_id=principal.id)
    except service.DoctorError as exc:
        raise _error(exc) from exc
    db.flush()
    return service.view(db, row, full=True)


@router.post("/{checkup_id}/compare")
def compare(checkup_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    row = _row(db, checkup_id)
    try:
        if service.compare(db, row) is None:
            raise service.DoctorError("Post the new version first.", "not_posted", 409)
    except (service.DoctorError, PlatformError) as exc:
        raise _error(exc) from exc
    db.flush()
    return service.view(db, row, full=True)


@router.post("/{checkup_id}/hide-old")
def hide_old(checkup_id: uuid.UUID, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    """Makes the old Short private on YouTube. Only when the owner presses it."""
    row = _row(db, checkup_id)
    try:
        service.hide_old(db, row)
    except (service.DoctorError, PlatformError) as exc:
        raise _error(exc) from exc
    audit(db, "doctor.hide_old", user_id=principal.id, target_type="checkup", target_id=checkup_id, details={"video": row.external_id}, ip=client_ip(request))
    db.flush()
    return service.view(db, row, full=True)


@router.post("/{checkup_id}/dismiss")
def dismiss(checkup_id: uuid.UUID, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(editor)) -> dict:
    """Take it off the list. The Short and any new version stay as they are."""
    _row(db, checkup_id).state = "dismissed"
    return {"ok": True}
