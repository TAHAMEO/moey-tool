"""Render time per clip with "Read each clip once" (clips.one_look) off and on (CLIPFORGE 0.8.0).

Runs the app's own jobs on a video you give it: media.prepare, media.transcribe and media.analyze
once, then the real media.render job for every clip, with the setting off and on in turn (the order
swaps every round). The one-read memory is emptied before every render, so each render reads its
clip from scratch, as a clip's first render does. Times are the jobs' own start and finish times.

It rebuilds the tables of the database it is given, so it refuses one whose name does not say
"bench" or "test":

    CLIPFORGE_DATABASE_URL=postgresql+psycopg://user:pw@127.0.0.1:5432/clipforge_bench \\
    CLIPFORGE_REDIS_URL=redis://127.0.0.1:6379/13 \\
    uv run python scripts/render_benchmark.py VIDEO --clips 20:65,100:145 --rounds 2 --out results.json

``--words words.json`` (a list of {"text", "start", "end"}) skips transcription; the words of a run
are saved next to ``--out`` for the next one.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _environment(data_dir: Path) -> None:
    os.environ.setdefault("CLIPFORGE_ENV", "test")
    os.environ["CLIPFORGE_DATA_DIR"] = str(data_dir)
    os.environ.setdefault("CLIPFORGE_MASTER_KEY", base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())
    os.environ.setdefault("CLIPFORGE_LOG_LEVEL", "WARNING")
    os.environ.setdefault("CLIPFORGE_SHARED_RELAY_CHECK", "false")
    os.environ.setdefault("CLIPFORGE_LOCAL_AI_AUTOCONNECT", "false")
    os.environ["MEM0_TELEMETRY"] = "False"
    models = ROOT.parent / "var" / "models"
    data_dir.mkdir(parents=True, exist_ok=True)
    if models.exists() and not (data_dir / "models").exists():
        (data_dir / "models").symlink_to(models)
    sys.path.insert(0, str(ROOT))


def _rebuild_tables() -> None:
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from clipforge.db.base import get_engine

    engine = get_engine()
    name = engine.url.database or ""
    if "bench" not in name and "test" not in name:
        raise SystemExit(f"Refusing to rebuild the tables of {name!r}: give a database whose name says bench or test.")
    with engine.begin() as conn:
        tables = [r[0] for r in conn.execute(text("SELECT tablename FROM pg_tables WHERE schemaname='public'"))]
        if tables:
            conn.execute(text("DROP TABLE " + ", ".join(f'"{t}"' for t in tables) + " CASCADE"))
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")


def _run_job(job_type: str, payload: dict, *, timeout_s: float = 3600) -> dict:
    """Queue one job and run the worker until it has finished; returns its row's numbers."""
    import clipforge.handlers  # noqa: F401 - registers the job handlers
    from clipforge.db.base import session_scope
    from clipforge.db.models import Job
    from clipforge.jobs import queue
    from clipforge.jobs.worker import Worker

    with session_scope() as db:
        job_id = queue.enqueue(db, job_type, payload, queue="media").id
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        Worker(["media"], worker_id=f"bench-{uuid.uuid4().hex[:4]}").run(max_jobs=1, idle_exit_s=5)
        with session_scope() as db:
            job = db.get(Job, job_id)
            if job.status in ("completed", "failed", "cancelled"):
                if job.status != "completed":
                    raise SystemExit(f"{job_type} {job.status}: {job.error}")
                return {"seconds": (job.finished_at - job.started_at).total_seconds(), "result": job.result}
    raise SystemExit(f"{job_type} did not finish in {timeout_s} s")


def _ssim(a: Path, b: Path) -> float | None:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(a), "-i", str(b), "-lavfi", "ssim", "-f", "null",
                          "-"], capture_output=True, text=True, check=False).stderr
    found = re.search(r"All:([0-9.]+)", out)
    return float(found.group(1)) if found else None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("video", type=Path)
    parser.add_argument("--clips", required=True, help="start:end in source seconds, comma separated")
    parser.add_argument("--aspects", default="9:16")
    parser.add_argument("--rounds", type=int, default=2)
    parser.add_argument("--words", type=Path, help="words JSON: skip transcription")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()

    data_dir = args.data_dir or Path(tempfile.mkdtemp(prefix="clipforge-bench-"))
    _environment(data_dir)
    from sqlalchemy import delete, select

    from clipforge.db.base import session_scope
    from clipforge.db.models import Clip, MediaAsset, Project, Render, Source, Transcript
    from clipforge.media import clipscan, ffmpeg_tools
    from clipforge.services import app_settings
    from clipforge.storage import get_storage

    _rebuild_tables()
    storage = get_storage()
    video = args.video.resolve()
    info = ffmpeg_tools.probe(video)
    report: dict = {"video": video.name, "probe": info.to_dict(), "cpu_count": os.cpu_count(), "runs": [], "jobs": {}}

    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex,
                        access_status="FULL_MEDIA_ACCESS", source_metadata={"title": video.stem})
        db.add(source)
        db.flush()
        key = f"sources/{source.id}/original{video.suffix}"
        storage.put_file(video, key)
        original = MediaAsset(kind="source", storage_key=key, source_id=source.id, mime="video/mp4",
                              size_bytes=video.stat().st_size, duration_s=info.duration_s, width=info.width,
                              height=info.height)
        db.add(original)
        db.flush()
        source.media_asset_id = original.id
        source_id = source.id

    report["jobs"]["prepare"] = _run_job("media.prepare", {"source_id": str(source_id)})["seconds"]
    words_out = args.out.with_name(args.out.stem + "_words.json")
    if args.words:
        words = json.loads(args.words.read_text(encoding="utf-8"))
        key = f"sources/{source_id}/transcript_bench.json"
        with tempfile.TemporaryDirectory() as folder:
            saved = Path(folder) / "words.json"
            saved.write_text(json.dumps({"words": words}), encoding="utf-8")
            storage.put_file(saved, key)
        with session_scope() as db:
            db.add(Transcript(source_id=source_id, origin="asr", engine="bench", status="completed", word_level=True,
                              storage_key=key, word_count=len(words), language="en"))
    else:
        report["jobs"]["transcribe"] = _run_job("media.transcribe", {"source_id": str(source_id)})["seconds"]
        from clipforge.handlers.media_jobs import load_words

        words_out.write_text(json.dumps(load_words(source_id)), encoding="utf-8")
    report["jobs"]["analyze"] = _run_job("media.analyze", {"source_id": str(source_id)})["seconds"]

    aspects = [a.strip() for a in args.aspects.split(",") if a.strip()]
    windows = [tuple(float(x) for x in w.split(":")) for w in args.clips.split(",")]
    with session_scope() as db:
        project = Project(title="Render benchmark", source_id=source_id, status="ready", analysis_level="full_media",
                          request={"aspects": aspects, "platforms": ["youtube"]})
        db.add(project)
        db.flush()
        clip_ids = []
        for rank, (a, b) in enumerate(windows, start=1):
            clip = Clip(project_id=project.id, source_id=source_id, rank=rank, start_s=a, end_s=b,
                        title=f"Clip {rank}", hook=f"Clip {rank}", status="selected")
            db.add(clip)
            db.flush()
            clip_ids.append(clip.id)

    keep_dir = args.out.with_name(args.out.stem + "_renders")
    shutil.rmtree(keep_dir, ignore_errors=True)
    keep_dir.mkdir(parents=True)
    for round_no in range(args.rounds):
        for one_look in ((False, True) if round_no % 2 == 0 else (True, False)):
            with session_scope() as db:
                app_settings.update_section(db, "clips", {"one_look": one_look})
            for rank, (clip_id, (a, b)) in enumerate(zip(clip_ids, windows, strict=True), start=1):
                with session_scope() as db:  # as before its first render
                    db.execute(delete(Render).where(Render.clip_id == clip_id))
                    clip = db.get(Clip, clip_id)
                    clip.start_s, clip.end_s, clip.shorts, clip.status = a, b, {}, "selected"
                clipscan.clear_cache()
                job = _run_job("media.render", {"clip_id": str(clip_id), "options": {}})
                with session_scope() as db:
                    renders = db.execute(select(Render).where(Render.clip_id == clip_id)).scalars().all()
                    outputs = []
                    for render in renders:
                        decisions = render.edit_decisions or {}
                        path = storage.local_path(db.get(MediaAsset, render.video_asset_id).storage_key)
                        if round_no == 0:
                            kept = keep_dir / f"clip{rank}_{render.aspect.replace(':', 'x')}_{'on' if one_look else 'off'}.mp4"
                            shutil.copyfile(path, kept)
                        outputs.append({"aspect": render.aspect, "qc_passed": (render.quality_report or {}).get("passed"),
                                        "one_look": decisions.get("one_look"),
                                        "framing": decisions.get("crop_strategies"),
                                        "segments": decisions.get("crop_segments"),
                                        "notes": decisions.get("notes")})
                row = {"round": round_no, "one_look": one_look, "clip": rank, "window": [a, b],
                       "seconds": round(job["seconds"], 2), "outputs": outputs}
                report["runs"].append(row)
                print(json.dumps(row), flush=True)

    summary = {}
    for one_look in (False, True):
        per_clip = [r["seconds"] for r in report["runs"] if r["one_look"] is one_look]
        summary["on" if one_look else "off"] = {"mean_s": round(statistics.mean(per_clip), 2),
                                                "median_s": round(statistics.median(per_clip), 2),
                                                "runs": len(per_clip)}
    summary["saved_share"] = round(1 - summary["on"]["mean_s"] / summary["off"]["mean_s"], 3)
    summary["ssim_off_vs_on"] = {}
    for rank in range(1, len(windows) + 1):
        for aspect in aspects:
            tag = aspect.replace(":", "x")
            off, on = keep_dir / f"clip{rank}_{tag}_off.mp4", keep_dir / f"clip{rank}_{tag}_on.mp4"
            if off.exists() and on.exists():
                summary["ssim_off_vs_on"][f"clip{rank}_{tag}"] = _ssim(off, on)
    report["summary"] = summary
    args.out.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
