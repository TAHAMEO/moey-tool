"""Local AI on this PC (AI Connections → Local AI): find Ollama / LM Studio, connect, download models."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ...config import get_settings
from ...db.base import get_db
from ...db.models import Job
from ...jobs import queue
from ...providers import local_ai
from ...security.audit import audit
from ..deps import Principal, admin, client_ip, viewer

router = APIRouter(prefix="/providers/local", tags=["providers"])

Kind = Literal["ollama", "lmstudio", "jan", "llamacpp"]


class ConnectBody(BaseModel):
    kind: Kind = "ollama"


class PullBody(BaseModel):
    model: str = Field(..., min_length=1, max_length=120)


@router.get("")
async def status(db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    servers = await run_in_threadpool(local_ai.detect)
    for found in servers:
        conn = local_ai.find_connection(db, found["kind"])
        found["connection"] = ({"id": str(conn.id), "enabled": conn.enabled, "status": conn.status,
                                "models": sorted(m.model_id for m in conn.models if m.enabled)} if conn else None)
    pulling = db.execute(select(Job).where(Job.type == "ai.pull_model", Job.status.in_(queue.ACTIVE))
                         .order_by(Job.created_at.desc())).scalars().first()
    from ...providers.hub import FAST_SUGGESTION, fast_model
    from ...services import app_settings

    ai = app_settings.get_section(db, "ai")
    installed = [m for s in servers if s.get("connection") for m in s["connection"]["models"]]
    return {"servers": servers, "recommended": local_ai.recommended(), "memory_gb": local_ai.total_memory_gb(),
            "editorial_models": get_settings().editorial_models, "install_url": local_ai.OLLAMA_DOWNLOAD_URL,
            # The small model easy jobs go to (None: none installed — suggest FAST_SUGGESTION).
            "fast_model": fast_model(installed, ai.fast_model) if ai.fast_easy_jobs else None,
            "fast_suggestion": FAST_SUGGESTION,
            "chat_ready": local_ai.chat_model_ready(db),
            "pulling": {**queue.job_summary(pulling), "model": pulling.payload.get("model")} if pulling else None}


@router.get("/activity")
def activity(limit: int = 25, db: Session = Depends(get_db, scope="function"), _: Principal = Depends(viewer)) -> dict:
    """What the AI models on this PC did lately: each answer with its task, model, time taken and
    outcome — so "it used my laptop but did nothing" can be seen and explained."""
    from ...db.models import AIUsage, ProviderConnection
    from ...providers.hub import is_local_url

    local = [c.id for c in db.execute(select(ProviderConnection)).scalars()
             if c.provider_type == "ollama" or is_local_url(c.base_url)]
    if not local:
        return {"calls": [], "summary": {"calls": 0, "ok": 0, "timeouts": 0, "avg_seconds": None}}
    rows = db.execute(select(AIUsage).where(AIUsage.connection_id.in_(local), AIUsage.cached.is_(False))
                      .order_by(AIUsage.created_at.desc()).limit(max(1, min(limit, 100)))).scalars().all()
    calls = [{"task": r.task, "model": r.model, "ok": r.success, "error": r.error_kind,
              "seconds": round((r.latency_ms or 0) / 1000, 1) if r.success else None, "at": r.created_at.isoformat()}
             for r in rows]
    ok = [c for c in calls if c["ok"]]
    return {"calls": calls, "summary": {
        "calls": len(calls), "ok": len(ok), "timeouts": sum(1 for c in calls if c["error"] == "timeout"),
        "avg_seconds": round(sum(c["seconds"] or 0 for c in ok) / len(ok), 1) if ok else None}}


@router.post("/connect")
def connect(body: ConnectBody, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    found = local_ai._probe(local_ai.server(body.kind), 1.5)
    if not found["running"]:
        raise HTTPException(409, {"code": "not_running", "message": (
            f"{found['label']} is not answering on {found['url']}. Start it (for Ollama: open the Ollama app) and try again.")})
    conn, report = local_ai.connect(db, body.kind)
    audit(db, "provider.local_connect", user_id=principal.id, target_type="provider", target_id=conn.id,
          details={"kind": body.kind, "models": len(found["models"])}, ip=client_ip(request))
    return {"connection_id": str(conn.id), "test": report, "models": sorted(m.model_id for m in conn.models)}


@router.post("/pull")
def pull(body: PullBody, request: Request, db: Session = Depends(get_db, scope="function"), principal: Principal = Depends(admin)) -> dict:
    name = body.model.strip()
    if not local_ai.valid_model_name(name):
        raise HTTPException(400, {"code": "model", "message": "That is not a valid model name (for example qwen3:4b)."})
    found = local_ai._probe(local_ai.server("ollama"), 1.5)
    if not found["running"]:
        raise HTTPException(409, {"code": "not_running", "message": (
            "Ollama is not running on this PC. Install it from ollama.com (free), open it, then try again.")})
    job = queue.enqueue(db, "ai.pull_model", {"model": name}, queue="default", user_id=principal.id,
                        dedupe_key=f"ai.pull_model:{name}", status_label="Downloading the AI model")
    audit(db, "provider.local_pull", user_id=principal.id, target_type="job", target_id=job.id, details={"model": name},
          ip=client_ip(request))
    return queue.job_summary(job)
