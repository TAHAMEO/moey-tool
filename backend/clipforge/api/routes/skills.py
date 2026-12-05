"""Editing skills (Skills page): see what the AI applies, switch skills off, rewrite them, add your
own, let the AI draft one, and apply a skill's recommended settings."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ... import skills
from ...db.base import get_db
from ...providers.base import NoProviderAvailable
from ...security.audit import audit
from ...services import app_settings
from ..deps import Principal, admin, client_ip, editor, viewer

router = APIRouter(prefix="/skills", tags=["skills"])


class SkillBody(BaseModel):
    slug: str | None = Field(None, max_length=64)
    name: str | None = Field(None, max_length=80)
    category: str | None = None
    tasks: list[str] | None = None
    keywords: list[str] | None = None
    always: list[str] | None = None
    instructions: str | None = Field(None, max_length=1500)
    settings: dict[str, Any] | None = None
    enabled: bool | None = None


class DraftBody(BaseModel):
    description: str = Field(..., min_length=5, max_length=1500)


def _out(skill: skills.Skill) -> dict:
    return {**skill.model_dump(), "bundled": skill.source == "bundled"}


@router.get("")
def list_skills(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    items = [_out(s) for s in skills.all_skills(db)]
    return {"skills": items, "tasks": list(skills.TASKS),
            "categories": list(skills.Category.__args__)}  # type: ignore[attr-defined]


@router.post("")
def create(body: SkillBody, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    data = body.model_dump(exclude_none=True)
    if not data.get("name") or not data.get("instructions"):
        raise HTTPException(400, {"code": "invalid", "message": "A skill needs a name and instructions."})
    data["slug"] = data.get("slug") or skills.slugify(data["name"])
    if data["slug"] in skills.BUNDLED_SKILLS:
        data["slug"] = f"my-{data['slug']}"[:64]
    if any(s.slug == data["slug"] for s in skills.all_skills(db)):
        raise HTTPException(409, {"code": "exists", "message": "A skill with that name already exists."})
    try:
        skill = skills.save(db, data, user_id=principal.id)
    except skills.SkillError as exc:
        raise HTTPException(400, {"code": "invalid", "message": str(exc)}) from exc
    audit(db, "skill.create", user_id=principal.id, target_type="skill", target_id=skill.slug, ip=client_ip(request))
    return _out(skill)


@router.patch("/{slug}")
def update(slug: str, body: SkillBody, request: Request, db: Session = Depends(get_db, scope="function"),
           principal: Principal = Depends(editor)) -> dict:
    if not any(s.slug == slug for s in skills.all_skills(db)):
        raise HTTPException(404, {"code": "not_found", "message": "No such skill."})
    data = {**body.model_dump(exclude_none=True), "slug": slug}
    try:
        skill = skills.save(db, data, user_id=principal.id)
    except skills.SkillError as exc:
        raise HTTPException(400, {"code": "invalid", "message": str(exc)}) from exc
    audit(db, "skill.update", user_id=principal.id, target_type="skill", target_id=slug,
          details={k: v for k, v in data.items() if k in ("enabled", "name")}, ip=client_ip(request))
    return _out(skill)


@router.delete("/{slug}")
def delete(slug: str, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(editor)) -> dict:
    try:
        what = skills.reset_or_delete(db, slug)
    except skills.SkillError as exc:
        raise HTTPException(404, {"code": "not_found", "message": str(exc)}) from exc
    audit(db, f"skill.{what}", user_id=principal.id, target_type="skill", target_id=slug, ip=client_ip(request))
    return {"ok": True, "result": what}


@router.post("/draft")
async def draft(body: DraftBody, _: Principal = Depends(editor)) -> dict:
    try:
        return await run_in_threadpool(skills.draft, body.description)
    except NoProviderAvailable as exc:
        raise HTTPException(409, {"code": "no_model", "message": "Connect an AI model (Local AI on this PC is free) to "
                                                                 "draft skills, or write it yourself."}) from exc


@router.post("/{slug}/apply-settings")
def apply_settings(slug: str, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    """Apply a skill's recommended settings (each validated; the ones that need care are listed)."""
    from ...services import settings_catalog

    skill = next((s for s in skills.all_skills(db) if s.slug == slug), None)
    if skill is None:
        raise HTTPException(404, {"code": "not_found", "message": "No such skill."})
    applied, skipped = {}, {}
    by_section: dict[str, dict[str, Any]] = {}
    for name, value in skill.settings.items():
        section, _, key = name.partition(".")
        before = app_settings.get_section(db, section).model_dump().get(key)
        why = settings_catalog.needs_confirmation(section, key, before, value)
        if why:
            skipped[name] = why
            continue
        by_section.setdefault(section, {})[key] = value
    for section, patch in by_section.items():
        try:
            app_settings.update_section(db, section, patch, user_id=principal.id, ip=client_ip(request))
            applied.update({f"{section}.{k}": v for k, v in patch.items()})
        except app_settings.SettingsError as exc:
            skipped.update({f"{section}.{k}": str(exc) for k in patch})
    return {"applied": applied, "skipped": skipped}
