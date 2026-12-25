"""CLIPFORGE 2.0 Stage 3 end to end: Settings → Visual editing on, a B-roll clip in the media
library, then chat link → Perfect 30 clip rendered with motion effects, pacing and B-roll.

REAL: everything as in test_stage2_e2e.py (download, YAMNet, MediaPipe, chapters, editor, FFmpeg),
plus the visual planner, the library upload API and the eased-zoom/B-roll render path.
STAND-IN: speech recognition (reference script; see test_stage2_e2e.py).
"""

from __future__ import annotations

import subprocess
import uuid

import pytest
from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Job, Project, Render
from clipforge.media import transcription
from tests.test_pipeline_e2e import _run_until_done
from tests.test_stage2_e2e import ReferenceEngine, talk  # noqa: F401 - module fixture reused

pytestmark = pytest.mark.slow


def test_visual_editing_from_settings_to_rendered_clip(owner_client, talk, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(transcription, "select_engine", lambda language, preference="auto": ReferenceEngine(talk["script"]))
    ok = owner_client.patch("/api/settings/visual", json={"motion_effects": True, "pacing": True, "broll": True,
                                                          "motion_intensity": "normal"})
    assert ok.status_code == 200, ok.text
    broll = tmp_path / "designer.mp4"
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                    "color=c=red:s=1280x720:r=30:d=5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(broll)], check=True)
    with open(broll, "rb") as handle:
        item = owner_client.post("/api/library", files={"file": ("designer.mp4", handle, "video/mp4")},
                                 data={"kind": "broll", "title": "Designer at her desk with clients",
                                       "tags": "designer, rates, clients, income", "rights_confirmed": "true"})
    assert item.status_code == 200, item.text
    item_id = item.json()["id"]

    conv = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages",
                              json={"text": f"Make 1 perfect 30 second short from this video {talk['url']}"}).json()
    job_id = uuid.UUID(reply["meta"]["cards"][0]["job_id"])
    _run_until_done(job_id)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status in ("completed", "waiting"), job.error
        project = db.get(Project, job.project_id)
        clip = db.execute(select(Clip).where(Clip.project_id == project.id)).scalars().first()
        render = db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars().first()
        assert render is not None
        decisions = render.edit_decisions
        qc = {c["name"]: c["ok"] for c in render.quality_report["checks"]}
        assert qc["dimensions"] and qc["duration"] and qc["video_codec"], render.quality_report["checks"]
        motion = decisions["motion"]
        assert motion and all(m["reason"] for m in motion)
        assert motion[0]["kind"] == "push_in" and motion[0]["start"] == 0.0  # the hook
        assert "pacing" in decisions["visual"] and decisions["visual"]["pacing"]["longest_static_after_s"] > 0
        placed = [b for b in decisions["broll"] if b.get("kind") != "scene"]  # 0.8.3: drawn scenes may stand beside it
        print("MOTION", [(m["kind"], m["start"], m["end"], m["reason"]) for m in motion])
        print("BROLL", placed, decisions["visual"]["notes"])
        if placed:
            assert placed[0]["library_item_id"] == item_id and "path" not in placed[0]
            hook_end = clip.editorial["segments"][0]["end_s"] - clip.editorial["segments"][0]["start_s"]
            assert placed[0]["start"] >= max(3.0, hook_end - 0.5)  # never over the hook
        else:
            assert decisions["visual"]["notes"], "an unused library clip is explained"
    detail = owner_client.get(f"/api/projects/{project.id}").json()
    edits = detail["clips"][0]["renders"][0]["edits"]
    assert edits["motion"] and "visual" in edits
