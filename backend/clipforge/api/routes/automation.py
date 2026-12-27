"""Full automation (Autopilot page): its state, runs and their reasons, trends, what it learned,
"Run now", each account's part (on/off, topics) and the Shorts waiting for the owner's OK (approved
or skipped with one click through ``POST /jobs/{job_id}/approve``)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...automation import learn
from ...db.base import get_db
from ...db.models import AutomationRun, Job, Project, SocialAccount, TrendSignal
from ...jobs import queue
from ...platforms import names
from ...security.audit import audit
from ...services import app_settings, channels
from ..deps import Principal, admin, client_ip, editor, viewer

router = APIRouter(prefix="/automation", tags=["automation"])

PUBLISH_PLATFORMS = names.PUBLISH


class AccountAutomation(BaseModel):
    enabled: bool | None = None
    topics: list[str] | None = Field(None, max_length=30)


def _run(row: AutomationRun) -> dict:
    return {"id": str(row.id), "trigger": row.trigger, "status": row.status, "summary": row.summary, "error": row.error,
            "started_at": row.started_at, "finished_at": row.finished_at}


def _waiting(db: Session) -> list[dict]:
    """Automated projects whose Shorts wait for the owner's OK, with the job to approve and why each waits."""
    projects = db.execute(select(Project).where(Project.status == "awaiting_approval")
                          .order_by(Project.created_at.desc()).limit(30)).scalars().all()
    out = []
    for project in projects:
        request = project.request or {}
        info = request.get("automation")
        if not info:
            continue
        job = db.execute(select(Job).where(Job.project_id == project.id, Job.parent_id.is_(None), Job.status == "waiting")
                         .order_by(Job.created_at.desc())).scalars().first()
        waiting = ((job.checkpoint or {}).get("waiting") or {}) if job else {}
        if waiting.get("type") != "approval":
            continue
        flags = {f.get("package_id"): f.get("reason") for f in waiting.get("flags") or []}
        out.append({"project_id": str(project.id), "job_id": str(job.id), "title": project.title,
                    "topic": info.get("topic"), "rights": info.get("rights"), "credit": request.get("credit"),
                    "created_at": project.created_at,
                    "shorts": [{"package_id": p["package_id"], "platform": p["platform"], "title": p.get("title"),
                                "reason": flags.get(p["package_id"])} for p in waiting.get("packages") or []]})
    return out


@router.get("")
def status(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    runs = db.execute(select(AutomationRun).order_by(AutomationRun.started_at.desc()).limit(10)).scalars().all()
    signals = db.execute(select(TrendSignal).order_by(TrendSignal.scanned_at.desc(), TrendSignal.velocity.desc().nulls_last())
                         .limit(30)).scalars().all()
    accounts = db.execute(select(SocialAccount).where(SocialAccount.platform.in_(PUBLISH_PLATFORMS))
                          .order_by(SocialAccount.platform, SocialAccount.connected_at)).scalars().all()
    return {
        "settings": app_settings.get_section(db, "automation").model_dump(),
        "accounts": [{"id": str(a.id), "platform": a.platform, "display_name": a.display_name, "status": a.status,
                      "automation": {"enabled": True, "topics": [], **((a.meta or {}).get("automation") or {})}}
                     for a in accounts],
        "runs": [_run(r) for r in runs],
        "trends": [{"platform": s.platform, "kind": s.kind, "title": s.title, "url": s.url, "channel": s.channel,
                    "views": s.views, "velocity": s.velocity, "keywords": s.keywords[:6], "license": s.license,
                    "scanned_at": s.scanned_at} for s in signals],
        "learned": learn.load(db), "own_channel": channels.own_state(db),
        "waiting": _waiting(db),
    }


@router.post("/run")
def run_now(request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    job = queue.enqueue(db, "automation.run", {"trigger": "manual", "user_id": str(principal.id)},
                        user_id=principal.id, dedupe_key="automation:manual", priority=50, max_attempts=1,
                        status_label="Looking for trends")
    audit(db, "automation.run", user_id=principal.id, target_type="automation", ip=client_ip(request))
    return {"job_id": str(job.id)}


@router.post("/own-channel")
def look_now(request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    """0.9.0: look for new videos on the owner's channel now (it is also done every half hour)."""
    cfg = app_settings.get_section(db, "automation")
    if not cfg.new_uploads:
        raise HTTPException(409, {"code": "off", "message": "Switch on “My new videos” first."})
    try:
        channels.own_channel(db, cfg)
    except channels.ChannelError as exc:
        raise HTTPException(422, {"code": "channel", "message": str(exc)}) from exc
    job = queue.enqueue(db, "automation.own_channel", {"user_id": str(principal.id)}, user_id=principal.id, dedupe_key="automation:own-channel", priority=50, max_attempts=1,
                        status_label="Looking for your new videos")
    return {"job_id": str(job.id)}


class Look(BaseModel):
    links: list[str] = Field(..., min_length=1, max_length=6)


@router.get("/channels")
def other_channels(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """0.9.0: the last look at other channels: which of their videos did far better than usual."""
    return channels.others(db)


@router.post("/channels")
def look_at_channels(body: Look, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    try:
        links = list(dict.fromkeys(channels.page(link) for link in body.links if link.strip()))
    except channels.ChannelError as exc:
        raise HTTPException(422, {"code": "channel", "message": str(exc)}) from exc
    if not links:
        raise HTTPException(422, {"code": "channel", "message": "Paste the link of a channel."})
    job = queue.enqueue(db, "channels.look", {"links": links}, user_id=principal.id, dedupe_key="channels:look", priority=50, max_attempts=2, status_label="Looking at the channels")
    return {"job_id": str(job.id)}


@router.patch("/accounts/{account_id}")
def update_account(account_id: uuid.UUID, body: AccountAutomation, request: Request, db: Session = Depends(get_db, scope="function"),
                   principal: Principal = Depends(admin)) -> dict:
    account = db.get(SocialAccount, account_id)
    if account is None or account.platform not in PUBLISH_PLATFORMS:
        raise HTTPException(404, {"code": "not_found", "message": "Account not found."})
    current = dict((account.meta or {}).get("automation") or {"enabled": True, "topics": []})
    if body.enabled is not None:
        current["enabled"] = body.enabled
    if body.topics is not None:
        current["topics"] = list(dict.fromkeys(t.strip().lower()[:60] for t in body.topics if t.strip()))
    account.meta = {**(account.meta or {}), "automation": current}
    audit(db, "automation.account", user_id=principal.id, target_type="social_account", target_id=account.id,
          details=current, ip=client_ip(request))
    return {"id": str(account.id), "automation": current}
