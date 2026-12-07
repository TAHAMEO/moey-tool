"""Error report: one zip the owner can send when something goes wrong.

What it holds (secrets are never included):

* ``report.txt``      — the version, this computer, the checks from Settings → Diagnostics, and a summary
                        of what failed recently, in plain words;
* ``diagnostics.json`` — the same checks in full;
* ``settings.json``    — CLIPFORGE's settings (anything that looks like a key, token, password or e-mail
                        address is replaced by ``[removed]``);
* ``failed_jobs.json`` — the last failed or stuck jobs with their error and their last steps;
* ``publishing.json``  — publications that failed or wait, with their last error;
* ``logs/``            — the end of each log file (the Windows app keeps one per part) and the last lines
                        this server logged; key- and token-like text is redacted as in the logs.

Not included: videos, transcripts, config.env (keys), passwords, connected-account tokens, users' e-mail
addresses.
"""

from __future__ import annotations

import io
import json
import platform
import sys
import zipfile
from datetime import timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db.base import utcnow
from ..db.models import Job, JobEvent, OutputPackage, Publication
from ..logging_setup import RECENT, redact
from . import app_settings

#: How much of each log file goes in (its end: the latest lines).
LOG_TAIL_BYTES = 2 * 1024 * 1024
#: Words in a setting's name that mean its value must not leave this computer.
_PRIVATE = ("secret", "token", "password", "api_key", "apikey", "private_key", "email", "webhook")
REMOVED = "[removed]"


def app_version() -> str:
    """The version: the VERSION file next to ``backend/`` (the repository root; app/VERSION in the
    Windows app; /app/VERSION in the Docker image), else "development"."""
    found = Path(__file__).resolve().parents[3] / "VERSION"  # app/VERSION next to app/backend
    try:
        return found.read_text(encoding="utf-8").strip() or "development"
    except OSError:
        return "development"


def log_dirs() -> list[Path]:
    """Where log files are: CLIPFORGE_LOG_DIR if set, the Windows app's logs folder (next to data/)."""
    settings = get_settings()
    found = []
    for candidate in (settings.log_dir, settings.data_dir.parent / "logs", settings.data_dir / "logs"):
        if candidate is not None and Path(candidate).is_dir() and Path(candidate) not in found:
            found.append(Path(candidate))
    return found


def scrub(value: Any, key: str = "") -> Any:
    """Settings without anything private: values under key-, token-, password- or e-mail-like names are removed."""
    if any(word in key.lower() for word in _PRIVATE):
        return REMOVED if value not in (None, "", [], {}) else value
    if isinstance(value, dict):
        return {k: scrub(v, str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [scrub(v, key) for v in value]
    if isinstance(value, str):
        return redact(value)
    return value


def _tail(path: Path, size: int = LOG_TAIL_BYTES) -> str:
    with path.open("rb") as handle:
        handle.seek(0, 2)
        length = handle.tell()
        handle.seek(max(0, length - size))
        data = handle.read()
    text = data.decode("utf-8", errors="replace")
    if length > size:
        text = f"[… the first {length - size:,} bytes are left out]\n" + text.split("\n", 1)[-1]
    return redact(text)


def _failed_jobs(db: Session, days: int) -> list[dict]:
    since = utcnow() - timedelta(days=days)
    jobs = db.execute(select(Job).where((Job.status == "failed") | (Job.attempts > 1),
                                        Job.updated_at >= since)
                      .order_by(Job.updated_at.desc()).limit(50)).scalars().all()
    out = []
    for job in jobs:
        events = db.execute(select(JobEvent).where(JobEvent.job_id == job.id)
                            .order_by(JobEvent.created_at.desc()).limit(30)).scalars().all()
        out.append({"id": str(job.id), "type": job.type, "status": job.status, "label": job.status_label,
                    "stage": job.stage, "attempts": job.attempts, "max_attempts": job.max_attempts,
                    "updated_at": job.updated_at, "error": scrub(job.error or {}),
                    "events": [{"at": e.created_at, "level": e.level, "stage": e.stage, "message": redact(e.message)}
                               for e in reversed(events)]})
    return out


def _publishing(db: Session) -> list[dict]:
    rows = db.execute(select(Publication, OutputPackage).join(OutputPackage, OutputPackage.id == Publication.package_id)
                      .where(Publication.status.notin_(("published", "in_inbox")))
                      .order_by(Publication.updated_at.desc()).limit(50)).all()
    return [{"publication": str(pub.id), "platform": pub.platform, "status": pub.status, "attempts": pub.attempts,
             "package_status": pkg.status, "force": pkg.force, "scheduled_at": pkg.scheduled_at,
             "last_error": redact(pub.last_error or ""), "updated_at": pub.updated_at} for pub, pkg in rows]


def _summary(version: str, checks: dict, jobs: list[dict], pubs: list[dict]) -> str:
    lines = [
        "CLIPFORGE error report",
        f"Made: {utcnow().isoformat(timespec='seconds')}",
        f"Version: {version}",
        f"Computer: {platform.platform()} · Python {sys.version.split()[0]} · {platform.machine()}",
        "",
        "Checks:",
    ]
    for name, check in checks.items():
        if isinstance(check, dict) and "ok" in check:
            lines.append(f"  {'OK ' if check.get('ok') else 'NOT OK'}  {name}"
                         + (f" — {check.get('error')}" if check.get("error") else ""))
    failed = [j for j in jobs if j["status"] == "failed"]
    lines += ["", f"Failed jobs (last 7 days): {len(failed)}"]
    for job in failed[:15]:
        message = (job["error"] or {}).get("message") if isinstance(job["error"], dict) else None
        lines.append(f"  {job['updated_at']:%Y-%m-%d %H:%M}  {job['type']}: {message or job['label']}")
    waiting = [p for p in pubs if p["last_error"]]
    lines += ["", f"Posts with an error: {len(waiting)}"]
    for pub in waiting[:15]:
        lines.append(f"  {pub['platform']} ({pub['status']}): {pub['last_error'][:200]}")
    lines += ["", "No videos, transcripts, keys, passwords or account tokens are in this report."]
    return "\n".join(lines) + "\n"


def build(db: Session, checks: dict, *, days: int = 7) -> tuple[str, bytes]:
    """The report as (file name, zip bytes)."""
    version = app_version()
    jobs = _failed_jobs(db, days)
    pubs = _publishing(db)
    buffer = io.BytesIO()
    dump = lambda data: json.dumps(data, indent=2, default=str, ensure_ascii=False)
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("report.txt", _summary(version, checks, jobs, pubs))
        archive.writestr("diagnostics.json", dump(scrub(checks)))
        archive.writestr("settings.json", dump(scrub(app_settings.get_all(db))))
        archive.writestr("failed_jobs.json", dump(jobs))
        archive.writestr("publishing.json", dump(pubs))
        for folder in log_dirs():
            for path in sorted(folder.glob("*.log")):
                try:
                    archive.writestr(f"logs/{path.name}", _tail(path))
                except OSError as exc:
                    archive.writestr(f"logs/{path.name}.unreadable.txt", f"{exc.__class__.__name__}: {exc}")
        archive.writestr("logs/api-recent.log", "\n".join(RECENT.lines) + "\n")
    stamp = utcnow().strftime("%Y%m%d-%H%M")
    return f"clipforge-error-report-{stamp}.zip", buffer.getvalue()
