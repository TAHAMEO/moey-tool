"""Settings, global controls (pause / emergency stop) and spend reporting."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ...db.base import get_db
from ...db.models import AIUsage, AuditLog
from ...providers.hub import ModelHub
from ...security.audit import audit
from ...services import app_settings, control
from ..deps import Principal, admin, client_ip, viewer

router = APIRouter(tags=["settings"])


class ControlBody(BaseModel):
    integration: str | None = Field(None, max_length=60)


@router.get("/settings")
def get_settings_all(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    return app_settings.get_all(db)


@router.get("/settings/styles")
def editing_styles(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """0.7.20: the editing styles (built-in and uploaded), caption fonts, effects and animations, for
    Settings > Video editing; plus a template for a style file."""
    from ... import styles
    from ...media.caption_styles import STYLE_NAMES
    from ...vendor.autoclip import captions as vcaptions

    clips = app_settings.get_section(db, "clips")
    return {
        "styles": [{"key": key, "builtin": not key.startswith("custom:"), **spec.model_dump(exclude_none=True)}
                   for key, spec in styles.all_styles(clips.custom_styles).items()],
        "fonts": [{"key": key, "family": family, "file": file, "description": note}
                  for key, (family, file, note) in sorted(vcaptions.load_own_fonts().items(), key=lambda f: not f[0].startswith(vcaptions.OWN))],
        "effects": [{"key": key, "label": label} for key, label in vcaptions.FONT_EFFECTS.items()],
        "animations": [{"key": key, "label": label} for key, label in STYLE_NAMES.items()],
        "template": styles.StyleSpec(name="My style", description="What this style is for",
                                     **{k: v for k, v in styles.PRESETS["bold_creator"].model_dump().items()
                                        if k not in ("id", "name", "description")}).model_dump(exclude_none=True),
    }


@router.get("/settings/auto")
def what_auto_means(_: Principal = Depends(viewer)) -> dict:
    """0.8.5: for each section of Video editing, the settings that Auto takes over, with the value that means Auto."""
    auto = app_settings.auto_values()
    return {name: {k: auto[k] for k in names} for name, names in app_settings.AUTO_FIELDS.items()}


@router.get("/settings/templates")
def ready_templates(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """0.8.0: the ready-made templates (built-in and the owner's) and which one new clips use."""
    from ... import templates

    clips = app_settings.get_section(db, "clips")
    return {"current": clips.template,
            "templates": [{"key": key, "builtin": not key.startswith("custom:"), "parts": templates.parts(t), **t.model_dump(exclude_none=True)}
                          for key, t in templates.all_templates(clips.custom_templates).items()]}


class Describe(BaseModel):
    text: str = Field(..., min_length=3, max_length=600)
    name: str = Field("", max_length=60)
    #: "template" (the whole edit) or "style" (captions and movement)
    make: Literal["template", "style"] = "template"


@router.post("/settings/templates/describe")
def template_from_words(body: Describe, _: Principal = Depends(admin)) -> dict:
    """0.8.5: a draft from a description ("big yellow words, comic font, fast"), for the owner to look at. Nothing is saved."""
    from ... import look_maker

    draft, found = look_maker.from_words(body.text, template=body.make == "template", name=body.name)
    if not found:
        raise HTTPException(422, {"code": "not_understood", "message": "I couldn't find a look in that. Name colours, a font (comic, handwriting, serif), "
                                                                       "how the words move, or the pace: “big yellow words, comic font, fast”."})
    return {"draft": draft, "found": found}


class FromUpload(BaseModel):
    upload_id: str = Field(..., max_length=80)
    name: str = Field("", max_length=60)


@router.post("/settings/templates/from-upload")
def template_from_file(body: FromUpload, principal: Principal = Depends(admin)) -> dict:
    """0.8.5: a draft from a template file, a style file or a finished Short (measured, then thrown away). Nothing is saved."""
    from ... import look_maker
    from ...services import chunked_uploads as cu
    from .uploads import http_error

    try:
        session, data = cu.take(body.upload_id, str(principal.id))
    except cu.UploadError as exc:
        raise http_error(exc) from exc
    try:
        if Path(session.filename).suffix.lower() in (".mp4", ".mov", ".webm", ".mkv", ".m4v"):
            draft, found = look_maker.from_video(data, name=body.name)
        elif Path(session.filename).suffix.lower() in (".wav", ".mp3", ".m4a", ".jpg", ".jpeg", ".png", ".gif", ".zip", ".mogrt", ".aep"):
            raise ValueError("A template comes from a finished Short (MP4, MOV, WebM) or a CLIPFORGE template file. This is another kind of file.")
        elif data.stat().st_size > 400_000:
            raise ValueError("That file is too large for a template. Choose a template file, or a finished Short as MP4.")
        else:
            draft, found = look_maker.from_file(data.read_bytes().decode("utf-8", "replace"), filename=session.filename)
    except ValueError as exc:
        raise HTTPException(422, {"code": "not_a_template", "message": str(exc)}) from exc
    finally:
        shutil.rmtree(data.parent, ignore_errors=True)
    return {"draft": draft, "found": found}


@router.get("/settings/styles/fonts/{file}")
def style_font(file: str, _: Principal = Depends(viewer)):
    """A caption font, bundled or the owner's own (for the style previews in Settings)."""
    from fastapi.responses import FileResponse

    from ...vendor.autoclip import captions as vcaptions

    files = {f for _, f, _ in vcaptions.load_own_fonts().values()}
    if file not in files:
        raise HTTPException(404, {"code": "not_found", "message": "No such font."})
    return FileResponse(vcaptions.font_path(file), media_type="font/ttf",
                        headers={"Cache-Control": "public, max-age=604800"})


class StockKey(BaseModel):
    api_key: str = Field("", max_length=200)


STOCK_PURPOSE = "stock:pexels"


def stock_key(db: Session) -> str | None:
    """0.7.50: the owner's Pexels API key (encrypted at rest), or None."""
    from ...db.models import Secret
    from ...security.crypto import read_secret

    row = db.execute(select(Secret).where(Secret.purpose == STOCK_PURPOSE)).scalars().first()
    return read_secret(db, row.id) if row is not None else None


@router.get("/settings/stock-key")
def get_stock_key(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    from ...db.models import Secret

    row = db.execute(select(Secret).where(Secret.purpose == STOCK_PURPOSE)).scalars().first()
    return {"set": row is not None, "hint": (row.hint if row is not None else None)}


@router.put("/settings/stock-key")
def put_stock_key(body: StockKey, request: Request, db: Session = Depends(get_db, scope="function"),
                  principal: Principal = Depends(admin)) -> dict:
    """Save (or with an empty key, remove) the Pexels API key."""
    from ...db.models import Secret
    from ...security.crypto import SecretsUnavailable, mask, store_secret, update_secret

    row = db.execute(select(Secret).where(Secret.purpose == STOCK_PURPOSE)).scalars().first()
    key = body.api_key.strip()
    if not key:
        if row is not None:
            db.delete(row)
        audit(db, "settings.stock_key", user_id=principal.id, details={"removed": True}, ip=client_ip(request))
        return {"set": False}
    try:
        if row is None:
            store_secret(db, STOCK_PURPOSE, key, hint=mask(key))
        else:
            update_secret(db, row, key, hint=mask(key))
    except SecretsUnavailable as exc:
        raise HTTPException(500, {"code": "secrets", "message": "Server has no encryption key configured."}) from exc
    audit(db, "settings.stock_key", user_id=principal.id, details={"set": True}, ip=client_ip(request))
    return {"set": True, "hint": mask(key)}


@router.get("/settings/sounds")
def sounds(_: Principal = Depends(viewer)):
    """0.7.30: the built-in sound effects, to play in Settings."""
    from ...media import sfx

    return {"sounds": [{"name": n, "used_for": sfx.USED_FOR.get(n, "")} for n in sfx.NAMES]}


@router.get("/settings/sounds/{name}")
def sound_file(name: str, _: Principal = Depends(viewer)):
    from fastapi.responses import FileResponse

    from ...config import get_settings
    from ...media import sfx

    path = sfx.preview_file(name, get_settings().work_dir / "sfx-previews") if name in sfx.NAMES else None
    if path is None:
        raise HTTPException(404, {"code": "not_found", "message": "No such sound."})
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "public, max-age=604800"})


@router.get("/settings/hardware")
def hardware_status(_: Principal = Depends(viewer)) -> dict:
    """What encodes Shorts and recognises speech on this PC: the graphics card or the processor, and why."""
    from ...media import hardware

    return hardware.status()


@router.patch("/settings/{section}")
def patch_settings(section: str, patch: dict[str, Any], request: Request, db: Session = Depends(get_db, scope="function"),
                   principal: Principal = Depends(admin)) -> dict:
    if section == "control":
        raise HTTPException(400, {"code": "use_control", "message": "Use the control endpoints."})
    try:
        updated = app_settings.update_section(db, section, patch, user_id=principal.id, ip=client_ip(request))
    except app_settings.SettingsError as exc:
        raise HTTPException(400, {"code": "invalid", "message": str(exc)}) from exc
    return updated.model_dump()


@router.get("/control/integrations")
def integrations(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> list[dict]:
    disabled = set(app_settings.get_section(db, "control").disabled_integrations)
    return [{"name": name, "label": label, "enabled": name not in disabled} for name, label in control.INTEGRATIONS.items()]


@router.post("/control/{action}")
def control_action(action: str, request: Request, body: ControlBody | None = Body(None), db: Session = Depends(get_db, scope="function"),
                   principal: Principal = Depends(admin)) -> dict:
    try:
        return control.apply(db, action, user_id=principal.id, ip=client_ip(request),
                             integration=body.integration if body else None)
    except ValueError as exc:
        raise HTTPException(400, {"code": "invalid", "message": str(exc)}) from exc


@router.get("/usage/summary")
def usage_summary(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    now = datetime.now(UTC)
    day = now.replace(hour=0, minute=0, second=0, microsecond=0)
    month = day.replace(day=1)
    ai = app_settings.get_section(db, "ai")
    by_provider = db.execute(
        select(AIUsage.provider_type, AIUsage.model, func.count(), func.sum(AIUsage.cost_usd),
               func.sum(AIUsage.input_tokens), func.sum(AIUsage.output_tokens))
        .where(AIUsage.created_at >= month)
        .group_by(AIUsage.provider_type, AIUsage.model)
    ).all()
    by_task = db.execute(
        select(AIUsage.task, func.count(), func.sum(AIUsage.cost_usd)).where(AIUsage.created_at >= month)
        .group_by(AIUsage.task)
    ).all()
    cached = db.execute(select(func.count()).where(AIUsage.cached.is_(True), AIUsage.created_at >= month)).scalar_one()
    failures = db.execute(select(func.count()).where(AIUsage.success.is_(False), AIUsage.created_at >= month)).scalar_one()
    estimated = db.execute(select(func.count()).where(AIUsage.cost_estimated.is_(True), AIUsage.created_at >= month)).scalar_one()
    return {
        "today_usd": round(ModelHub.spend(db, since=day), 4),
        "month_usd": round(ModelHub.spend(db, since=month), 4),
        "budgets": {"daily": ai.daily_budget_usd, "monthly": ai.monthly_budget_usd, "per_job": ai.per_job_budget_usd},
        "cache_hits_month": cached,
        "failed_calls_month": failures,
        "calls_with_estimated_prices": estimated,
        "by_model": [
            {"provider_type": r[0], "model": r[1], "calls": r[2], "cost_usd": round(float(r[3] or 0), 4),
             "input_tokens": int(r[4] or 0), "output_tokens": int(r[5] or 0)}
            for r in by_provider
        ],
        "by_task": [{"task": r[0], "calls": r[1], "cost_usd": round(float(r[2] or 0), 4)} for r in by_task],
    }


@router.get("/audit")
def audit_log(limit: int = 100, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(admin)) -> list[dict]:
    rows = db.execute(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 500))).scalars()
    return [{"id": str(r.id), "action": r.action, "target_type": r.target_type, "target_id": r.target_id,
             "details": r.details, "ip": r.ip, "user_id": str(r.user_id) if r.user_id else None,
             "created_at": r.created_at} for r in rows]

