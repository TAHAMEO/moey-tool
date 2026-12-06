"""The first-run guide (services/guide.py) and the “What happened today” report (services/daily_report.py)."""

from __future__ import annotations

from datetime import date as Date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...services import auth, daily_report, guide
from ..deps import Principal, viewer

router = APIRouter(tags=["guide"])


def _guide(db: Session, principal: Principal) -> dict:
    return guide.build(db, principal.id, admin=auth.role_at_least(principal.user.role, "admin"))


@router.get("/guide")
def get_guide(db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(viewer)) -> dict:
    """Get started: each step from a fresh install to the first post, detected from what really happened."""
    return _guide(db, principal)


@router.post("/guide/{action}")
def guide_visibility(action: str, db: Session = Depends(get_db, scope="function"),
                     principal: Principal = Depends(viewer)) -> dict:
    """Hide the guide (it stays under Get started in the menu), or show it on Brain Chat again."""
    if action not in ("hide", "show"):
        raise HTTPException(400, {"code": "invalid", "message": "Use hide or show."})
    guide.set_hidden(db, principal.id, action == "hide")
    return _guide(db, principal)


@router.get("/report/day")
def day_report(date: str | None = None, tz: str | None = None, db: Session = Depends(get_db, scope="function"),
               _: Principal = Depends(viewer)) -> dict:
    """What happened on a day (default today): posted, didn't work (why, what to do), Shorts made, coming up."""
    try:
        day = Date.fromisoformat(date) if date else None
    except ValueError as exc:
        raise HTTPException(400, {"code": "invalid", "message": "Pick a date like 2026-12-06."}) from exc
    if day is not None and day.year < 2000:
        raise HTTPException(400, {"code": "invalid", "message": "Pick a date like 2026-12-06."})
    try:
        return daily_report.build(db, day=day, zone=daily_report.zone_for(db, (tz or "")[:64] or None))
    except ValueError as exc:
        raise HTTPException(400, {"code": "future", "message": str(exc)}) from exc
