"""Error report: one zip with the version, checks, recent failures, settings and the end of the logs —
and nothing private (keys, tokens, passwords, e-mail addresses)."""

from __future__ import annotations

import io
import json
import logging
import zipfile
from pathlib import Path

from clipforge.db.base import session_scope
from clipforge.db.models import Job, JobEvent
from clipforge.logging_setup import RECENT, redact
from clipforge.services import app_settings, error_report


def test_scrub_removes_private_values_and_keeps_the_rest():
    data = {"ai": {"openai_api_key": "sk-abcdefgh12345678", "model": "qwen"}, "alerts": {"email": "me@example.com"},
            "nested": [{"client_secret": "xyz", "note": "access_token=abcdef1234567890"}], "empty_token": ""}
    out = error_report.scrub(data)
    assert out["ai"] == {"openai_api_key": "[removed]", "model": "qwen"}
    assert out["alerts"]["email"] == "[removed]" and out["nested"][0]["client_secret"] == "[removed]"
    assert "1234567890" not in out["nested"][0]["note"] and out["empty_token"] == ""
    assert "sk-abcdefgh" in redact("key sk-abcdefgh12345678xyz") and "12345678xyz" not in redact("sk-abcdefgh12345678xyz")


def test_report_zip_has_logs_failures_and_no_secrets(tmp_path, monkeypatch, owner_client):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "api.log").write_text("start\nGET /x Bearer abcdefSECRETVALUE123 done\nlast line\n")
    (logs / "worker-media.log").write_bytes(b"x" * (error_report.LOG_TAIL_BYTES + 100) + b"\nthe end\n")
    monkeypatch.setattr(error_report, "log_dirs", lambda: [logs])
    logging.getLogger("clipforge.test").error("Something broke access_token=abcdef1234567890")
    RECENT.lines.append(redact("Something broke access_token=abcdef1234567890"))  # in case logging isn't configured
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"force_publish": True})
        job = Job(type="workflow.publish", status="failed", status_label="Not published", attempts=3, max_attempts=3,
                  error={"message": "YouTube refused the upload", "code": "platform"})
        db.add(job)
        db.flush()
        db.add(JobEvent(job_id=job.id, level="error", stage="publish", message="403 from YouTube key=AIzaSyAbcdef123456"))
    res = owner_client.get("/api/diagnostics/report")
    assert res.status_code == 200 and res.headers["content-type"] == "application/zip"
    assert "clipforge-error-report-" in res.headers["content-disposition"]
    archive = zipfile.ZipFile(io.BytesIO(res.content))
    names = set(archive.namelist())
    assert {"report.txt", "diagnostics.json", "settings.json", "failed_jobs.json", "publishing.json",
            "logs/api.log", "logs/worker-media.log", "logs/api-recent.log"} <= names
    report = archive.read("report.txt").decode()
    version = (Path(__file__).resolve().parents[2] / "VERSION").read_text().strip()  # the repository's VERSION
    assert f"Version: {version}" in report and "Failed jobs (last 7 days): 1" in report
    assert "YouTube refused the upload" in report and "database" in report
    settings = json.loads(archive.read("settings.json"))
    assert settings["publishing"]["force_publish"] is True
    jobs = json.loads(archive.read("failed_jobs.json"))
    assert jobs[0]["events"][0]["message"].startswith("403 from YouTube")
    everything = b"".join(archive.read(n) for n in names)
    for secret in (b"SECRETVALUE123", b"1234567890", b"Abcdef123456"):
        assert secret not in everything
    big = archive.read("logs/worker-media.log").decode()
    assert big.startswith("[… the first") and big.rstrip().endswith("the end")
    assert "last line" in archive.read("logs/api.log").decode()


def test_report_needs_an_admin(client):
    assert client.get("/api/diagnostics/report").status_code in (401, 403)
