"""Liveness, readiness and admin diagnostics."""

from __future__ import annotations

import shutil
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db.base import get_db, utcnow
from ...db.models import WorkerHeartbeat
from ...media import ffmpeg_tools
from ...media import models as model_registry
from ...services.redis_client import get_redis
from ...storage import places
from ..deps import Principal, admin, client_ip, viewer

router = APIRouter(tags=["health"])


def _checks(db: Session) -> dict:
    checks: dict = {}
    try:
        db.execute(text("SELECT 1"))
        version = db.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
        checks["database"] = {"ok": True, "schema_version": version}
    except Exception as exc:  # noqa: BLE001 - pragma: no cover - reported, not raised
        checks["database"] = {"ok": False, "error": exc.__class__.__name__}
    checks["redis"] = {"ok": get_redis() is not None, "required": False}
    ff = ffmpeg_tools.capabilities()
    checks["ffmpeg"] = {"ok": ff.get("available", False) and ff.get("libass", False), **ff}
    workers = db.execute(select(WorkerHeartbeat).where(WorkerHeartbeat.seen_at >= utcnow() - timedelta(seconds=90))).scalars().all()
    queues = sorted({q for w in workers for q in w.queues.split(",")})
    # Transcription runs in the media workers (possibly on other machines): report what *they* have.
    media_engines = sorted({e for w in workers if "media" in w.queues.split(",")
                            for e in (w.capabilities or {}).get("transcription", [])})
    checks["workers"] = {"ok": bool(workers), "count": len(workers), "queues": queues,
                         "media_transcription_engines": media_engines}
    data_dir = get_settings().data_dir
    usage = shutil.disk_usage(data_dir)
    checks["disk"] = {"ok": usage.free > 2 * 1024**3, "free_gb": round(usage.free / 1024**3, 1)}
    try:
        videos = places.root_for(data_dir)
        checks["videos_disk"] = {"ok": (places.free_gb(videos) or 0) > 2, "free_gb": round(places.free_gb(videos) or 0, 1)}
    except places.PlaceError as exc:
        checks["videos_disk"] = {"ok": False, "error": str(exc)}
    return checks


def memory_check() -> dict:
    """Permanent memory is used best-effort by the chat, so problems must be visible here."""
    try:
        from ...memory.service import get_memory

        get_memory().list(user_id="__healthcheck__", limit=1)
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001 - reported, not raised
        return {"ok": False, "error": f"{exc.__class__.__name__}: {exc}"[:300]}


@router.get("/health")
def health() -> dict:
    return {"status": "ok"}


@router.get("/health/ready")
def ready(db: Session = Depends(get_db, scope="function")):
    checks = _checks(db)
    ok = checks["database"]["ok"] and checks["ffmpeg"]["ok"]
    return JSONResponse({"ready": ok, "workers": checks["workers"]["ok"]}, status_code=200 if ok else 503)


#: The people who made CLIPFORGE (Settings → About).
CREATORS = ("Abdul Ahad", "Taha Amin")


@router.get("/about")
def about(_: Principal = Depends(viewer)) -> dict:
    """Settings → About: the version, who made it, and what it runs on."""
    import platform
    import sys

    from ...services.error_report import app_version

    return {"name": "CLIPFORGE", "version": app_version(), "creators": list(CREATORS),
            "description": "Turns long videos into Shorts, Reels and TikToks — on your own computer.",
            "computer": f"{platform.system()} {platform.release()} · {platform.machine()}",
            "python": sys.version.split()[0]}


@router.get("/diagnostics/report")
def error_report(request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> Response:
    """One zip to send when something goes wrong: version, checks, recent failures and the end of the logs
    — without videos, keys, passwords or account tokens (see services/error_report.py)."""
    from ...security.audit import audit
    from ...services import error_report as report

    name, data = report.build(db, diagnostics(db, principal))
    audit(db, "admin.error_report", user_id=principal.id, ip=client_ip(request))
    return Response(data, media_type="application/zip", headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/diagnostics")
def diagnostics(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(admin)) -> dict:
    from ...media.transcription import engines_status

    checks = _checks(db)
    checks["models"] = model_registry.status()
    checks["transcription_engines"] = engines_status()
    checks["memory"] = memory_check()
    from ...providers import embeddings

    checks["text_understanding"] = embeddings.status()  # words only when MediaPipe can't run (no libEGL)
    from ...media import hardware

    try:
        checks["hardware"] = hardware.status()
    except Exception as exc:  # noqa: BLE001 - a report must never fail on this
        checks["hardware"] = {"error": str(exc)[:200]}
    from ...ingestion import public_download
    from ...platforms import apps

    checks["downloader"] = public_download.available()
    settings = get_settings()
    checks["config"] = {
        "env": settings.env,
        "storage_backend": settings.storage_backend,
        "google_app_configured": apps.google_app(db) is not None,
        "youtube_api_key_configured": settings.youtube_api_key is not None,
        "meta_app_configured": apps.meta_app(db) is not None,
        "public_base_url": settings.public_base_url,
    }
    return checks
