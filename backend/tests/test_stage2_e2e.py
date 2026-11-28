"""CLIPFORGE 2.0 Stage 2 end to end: chat link -> workflow -> Perfect 30-second clips, rendered.

REAL: the test video (FFmpeg flite speech, a real face, scene cuts), SSRF-safe download, mezzanine,
YAMNet audio events, MediaPipe faces, scene detection, chapter analysis, the rule-based editor,
face-aware FFmpeg rendering with captions, quality checks and packages.

STAND-IN: speech recognition. No Whisper/Vosk model can be downloaded in this environment, so the
transcribe step uses a reference engine that returns the script the speech was synthesised from,
with each sentence's measured audio span (words spread evenly inside it). It is a perfect-ASR
stand-in, labelled ``reference_script`` in the transcript record — it measures nothing about
recognition accuracy.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Job, Project, Render, Transcript
from clipforge.media import transcription
from tests.test_pipeline_e2e import _run_until_done

pytestmark = pytest.mark.slow


class ReferenceEngine(transcription.Engine):
    name = "reference_script"
    quality = 3
    punctuated = True
    languages = ("*",)

    def __init__(self, script: list[dict]):
        self.script = script

    @property
    def model_label(self) -> str:
        return "script"

    def availability(self):
        return True, "reference script"

    def transcribe(self, wav, start_s, end_s, language):
        out = []
        for line in self.script:
            if line["end"] <= start_s or line["start"] >= end_s:
                continue
            tokens = line["text"].split()
            span = (line["end"] - line["start"]) / max(1, len(tokens))
            for i, token in enumerate(tokens):
                a = line["start"] + i * span
                out.append(transcription.WordOut(token, a, a + span * 0.85, 0.95))
        return out


@pytest.fixture(scope="module")
def talk(tmp_path_factory):
    import functools
    import sys
    import threading
    from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

    from tests.test_pipeline_e2e import FIXTURES

    directory = tmp_path_factory.mktemp("stage2")
    sys.path.insert(0, str(FIXTURES))
    from make_test_media import build

    info = build(directory / "talk.mp4")
    handler = functools.partial(SimpleHTTPRequestHandler, directory=str(directory))
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    info["url"] = f"http://127.0.0.1:{httpd.server_address[1]}/talk.mp4"
    yield info
    httpd.shutdown()


def test_perfect30_from_a_chat_link_to_rendered_clips(owner_client, talk, monkeypatch):
    engine = ReferenceEngine(talk["script"])
    monkeypatch.setattr(transcription, "select_engine", lambda language, preference="auto": engine)
    conv = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    reply = owner_client.post(f"/api/chat/conversations/{conv}/messages",
                              json={"text": f"Make 2 perfect 30 second shorts from this video {talk['url']}"}).json()
    job_id = uuid.UUID(reply["meta"]["cards"][0]["job_id"])
    _run_until_done(job_id)
    with session_scope() as db:
        job = db.get(Job, job_id)
        assert job.status in ("completed", "waiting"), job.error
        project = db.get(Project, job.project_id)
        assert project.request["mode"] == "perfect30" and project.request["target_seconds"] == 30
        transcript = db.execute(select(Transcript).where(Transcript.source_id == project.source_id)).scalar_one()
        assert transcript.engine == "reference_script"  # the stand-in, never mistaken for real ASR
        clips = db.execute(select(Clip).where(Clip.project_id == project.id).order_by(Clip.rank)).scalars().all()
        assert 1 <= len(clips) <= 2
        for clip in clips:
            timeline = clip.editorial
            assert timeline and timeline["mode"] == "perfect30" and timeline["segments"][0]["role"] == "hook"
            assert clip.scoring_method.startswith("editorial:perfect30:local")
            spoken = sum(s["end_s"] - s["start_s"] for s in timeline["segments"])
            print("TIMELINE", round(spoken, 1), timeline["warnings"], timeline["rationale"],
                  [(s["role"], s["first"], s["last"]) for s in timeline["segments"]], timeline["chapter"])
            # Within the target ±20 %, or the miss is stated on the clip (never silently).
            assert 24 <= spoken <= 36 or any("outside the target" in w for w in timeline["warnings"]), spoken
            assert "analyse recording" in timeline["steps"]
            render = db.execute(select(Render).where(Render.clip_id == clip.id, Render.status == "done")).scalars().first()
            assert render is not None, "every editorial clip is rendered"
            qc = {c["name"]: c for c in render.quality_report["checks"]}
            assert qc["dimensions"]["ok"] and qc["video_codec"]["ok"] and qc["duration"]["ok"], qc
            kept = render.edit_decisions["kept_intervals"]
            first_seg = timeline["segments"][0]
            assert abs(kept[0][0] - first_seg["start_s"]) < 0.5  # the render opens on the chosen hook
        chapters = owner_client.get(f"/api/projects/{project.id}").json()["chapters"]
        assert chapters and chapters[0]["first"] == 0
