"""The spoken language (0.8.0, part C): detected once per video from samples across it, kept for the
whole transcript, a saved transcript reused only when its language, engine and model match, "Transcribe
again", and the languages YouTube is told (the audio's, the captions', the title's own).
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import numpy as np
import pytest

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, Job, Project, Source, Transcript
from clipforge.handlers import media_jobs
from clipforge.jobs import queue
from clipforge.media import ffmpeg_tools, transcription
from clipforge.media.lang_markers import text_language
from clipforge.services import app_settings


# ------------------------------------------------------------- detection
def _engine_with(monkeypatch, answers, *, duration=600.0):
    """A faster-whisper engine whose model answers ``answers`` (one per sample: a list of
    (language, probability) pairs, or an exception), on a file of ``duration`` seconds."""
    seen = []

    class FakeModel:
        def detect_language(self, audio, vad_filter=False):
            answer = answers[len(seen)]
            seen.append(audio.size)
            if isinstance(answer, Exception):
                raise answer
            best = max(answer, key=lambda pair: pair[1])
            return best[0], best[1], answer

    engine = transcription.FasterWhisperEngine()
    monkeypatch.setattr(engine, "_local_model", lambda: "fake")
    monkeypatch.setattr(engine, "_load", lambda ref: FakeModel())
    monkeypatch.setattr(ffmpeg_tools, "wav_duration", lambda wav: duration)
    reads = []

    def read(wav, start, end):
        reads.append((start, end))
        return np.zeros(int((end - start) * ffmpeg_tools.ASR_RATE), dtype=np.int16)

    monkeypatch.setattr(ffmpeg_tools, "read_wav", read)
    return engine, seen, reads


def test_the_language_is_detected_once_from_five_samples_across_the_file(monkeypatch, tmp_path):
    # An English intro, then Urdu: one sample at the start (0.7's way, per part) would say English.
    answers = [[("en", 0.9), ("ur", 0.1)], [("ur", 0.8), ("hi", 0.2)], [("ur", 0.7), ("hi", 0.3)],
               RuntimeError("no speech"), [("ur", 0.9), ("en", 0.1)]]
    engine, seen, reads = _engine_with(monkeypatch, answers)
    found = engine.detect_file_language(tmp_path / "a.wav")
    assert len(seen) == 5 and [round(s) for s, _ in reads] == [45, 165, 285, 405, 525]  # spread over 10 min
    assert all(round(e - s) == 30 for s, e in reads)
    assert found["language"] == "ur"
    assert found["probability"] == pytest.approx((0.1 + 0.8 + 0.7 + 0.9) / 4, abs=1e-3)  # the failed sample is left out
    assert [s["language"] for s in found["samples"]] == ["en", "ur", "ur", "ur"]


def test_a_short_file_is_sampled_once_and_no_speech_says_so(monkeypatch, tmp_path):
    engine, seen, _ = _engine_with(monkeypatch, [[("ur", 0.95)]], duration=40.0)
    assert engine.detect_file_language(tmp_path / "a.wav")["language"] == "ur" and len(seen) == 1
    engine, _, _ = _engine_with(monkeypatch, [RuntimeError("silence")] * 5, duration=300.0)
    assert engine.detect_file_language(tmp_path / "a.wav") is None


class _Ctx:
    def __init__(self, checkpoint=None):
        self.checkpoint = dict(checkpoint or {})
        self.events: list[str] = []

    def progress(self, *a, **kw):
        pass

    def event(self, message, **kw):
        self.events.append(message)

    def save_checkpoint(self, **values):
        self.checkpoint.update(values)

    def stopping(self):
        return False

    def check(self):
        pass


class _Detecting:
    name, model_label = "faster-whisper", "large-v3-turbo"

    def __init__(self, result):
        self.result, self.calls = result, 0

    def detect_file_language(self, wav):
        self.calls += 1
        return self.result


def _clips(monkeypatch, **values):
    real = media_jobs._clips_setting
    monkeypatch.setattr(media_jobs, "_clips_setting", lambda name, default: values.get(name, real(name, default)))


def test_detect_once_is_kept_for_a_resumed_job_and_can_be_switched_off(monkeypatch, tmp_path):
    transcript_id = uuid.uuid4()
    sure = {"language": "ur", "probability": 0.86, "samples": [{"at": 15.0, "language": "ur", "probability": 0.9}] * 5}
    engine, ctx = _Detecting(sure), _Ctx()
    assert media_jobs._detect_once(ctx, transcript_id, tmp_path / "a.wav", "auto", engine)["language"] == "ur"
    assert ctx.checkpoint["language_detection"]["transcript_id"] == str(transcript_id)
    assert any("Spoken language: Urdu (86% sure, from 5 samples" in e for e in ctx.events)
    # Paused and resumed: the same answer, without detecting again.
    resumed = media_jobs._detect_once(_Ctx(ctx.checkpoint), transcript_id, tmp_path / "a.wav", "auto", engine)
    assert resumed["language"] == "ur" and resumed["resumed"] and engine.calls == 1
    # A language was chosen: nothing to detect. Unsure: each part detects its own (0.7's way).
    assert media_jobs._detect_once(_Ctx(), transcript_id, tmp_path / "a.wav", "en", engine) is None
    unsure = _Ctx()
    assert media_jobs._detect_once(unsure, transcript_id, tmp_path / "a.wav", "auto",
                                   _Detecting({**sure, "probability": 0.4})) is None
    assert unsure.checkpoint["language_detection"]["unclear"] and "unclear" in unsure.events[0]
    # Settings → Detect the spoken language once per video off: 0.7's way.
    _clips(monkeypatch, detect_language_once=False)
    off = _Detecting(sure)
    assert media_jobs._detect_once(_Ctx(), transcript_id, tmp_path / "a.wav", "auto", off) is None and off.calls == 0


def test_the_setting_defaults_detect_the_language():
    clips = app_settings.ClipSettings()
    assert clips.languages == ["auto"] and clips.detect_language_once and clips.reuse_same_speech_model


# ------------------------------------------------------------------ reuse
def _source_with(*transcripts) -> uuid.UUID:
    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        for language, engine, model in transcripts:
            db.add(Transcript(source_id=source.id, origin="asr", engine=engine, model=model, language=language,
                              status="completed", word_count=10))
            db.flush()
        return source.id


def _engine(name="faster-whisper", model="large-v3-turbo"):
    return SimpleNamespace(name=name, model_label=model)


def test_a_transcript_is_reused_only_from_the_same_language_engine_and_model():
    source_id = _source_with(("en", "faster-whisper", "medium"), ("ur", "faster-whisper", "large-v3-turbo"))
    reuse = media_jobs._reusable
    assert reuse(source_id, "ur", _engine(), strict=True).language == "ur"
    assert reuse(source_id, "en", _engine(), strict=True) is None  # English was made by an older model
    assert reuse(source_id, "en", _engine(model="medium"), strict=True).language == "en"
    assert reuse(source_id, "ur", _engine("whisperx"), strict=True) is None
    assert reuse(source_id, "auto", _engine(), strict=True).language == "ur"  # any language, same model
    assert reuse(source_id, "hi", _engine(), strict=True) is None
    # No engine usable right now: the language still has to match.
    assert reuse(source_id, "en", None, strict=True).model == "medium"
    # Setting off: 0.7's rule, the newest, in the asked language only after Change… to another language.
    assert reuse(source_id, "en", _engine(), strict=False).language == "ur"
    assert reuse(source_id, "en", _engine(), strict=False, language_changed=True).language == "en"


def test_transcribe_again_never_reuses(monkeypatch):
    source_id = _source_with(("ur", "faster-whisper", "large-v3-turbo"))
    monkeypatch.setattr(transcription, "select_engine", lambda language, preference="auto": _engine())
    monkeypatch.setattr(transcription, "release_models", lambda: None)
    made = []
    monkeypatch.setattr(media_jobs, "_transcribe",
                        lambda ctx, sid, language, engine, same_model=False: made.append((language, same_model)) or {"new": True})
    ctx = _Ctx()
    ctx.payload = {"source_id": str(source_id), "language": "ur"}
    assert media_jobs.transcribe_job(ctx)["reused"] is True and not made
    ctx.payload = {"source_id": str(source_id), "language": "ur", "force_new": True}
    assert media_jobs.transcribe_job(ctx) == {"new": True} and made == [("ur", True)]
    ctx.payload = {"source_id": str(source_id)}  # no language given: detected (0.7 assumed English)
    assert media_jobs.transcribe_job(ctx)["reused"] is True


# --------------------------------------------------------- Transcribe again
def _done_video(db, *, clips=True, transcribed=True) -> Job:
    project = Project(title="Talk", status="completed", request={"count": 3, "languages": ["ur"]})
    db.add(project)
    db.flush()
    job = queue.enqueue(db, "workflow.video", {"project_id": str(project.id)}, project_id=project.id)
    job.status = "completed" if clips else "waiting"
    if transcribed:
        child = queue.ensure_child(db, job.id, "transcribe", "media.transcribe", {}, queue="media",
                                   wait_group="understand")
        child.status = "completed"
    if clips:
        db.add(Clip(project_id=project.id, rank=1, start_s=0, end_s=20, status="rendered"))
    db.flush()
    return job


def test_transcribe_again_from_change(owner_client):
    with session_scope() as db:
        done = _done_video(db).id
        early = _done_video(db, clips=False, transcribed=False).id
    answer = owner_client.post(f"/api/jobs/{done}/change", json={"retranscribe": True})
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert body["replaced"] is True and body["changed"] == {"retranscribe": True}
    assert "recognising the speech again with the current speech model" in body["runs_again"]
    assert "the transcript" not in body["reuses"] and "the download" in body["reuses"]
    with session_scope() as db:
        new = db.get(Job, uuid.UUID(body["job"]["id"]))
        assert new.payload["change"]["force_transcribe"] is True and new.payload["change"]["transcribe"] is True
        assert db.get(Project, new.project_id).request["languages"] == ["ur"]  # the language is kept
    refused = owner_client.post(f"/api/jobs/{early}/retranscribe")
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "not_yet"
    with session_scope() as db:
        other = _done_video(db).id
    again = owner_client.post(f"/api/jobs/{other}/retranscribe")  # its own endpoint, for API users
    assert again.status_code == 200 and again.json()["changed"] == {"retranscribe": True}, again.text


def test_a_changed_run_asks_for_a_new_transcript(monkeypatch):
    from clipforge.handlers import video_workflow as vw

    with session_scope() as db:
        project = Project(title="Talk", status="running", request={"languages": ["ur"]})
        db.add(project)
        db.flush()
        project_id = str(project.id)
    asked = []

    def children(config, group, specs, label=None):
        asked.append({spec.key: spec.payload for spec in specs})
        return {spec.key: SimpleNamespace(ok=True, result={"transcript_id": "t"}, error=None) for spec in specs}

    monkeypatch.setattr(vw, "_progress", lambda *a, **kw: None)
    monkeypatch.setattr(vw, "await_children", children)
    state = {"project_id": project_id, "source_id": str(uuid.uuid4()), "prepared": {"has_video": True}}
    vw.transcribe_analyze_node({**state, "change": {"transcribe": True, "force_transcribe": True}}, {})
    vw.transcribe_analyze_node({**state, "change": {"reselect": True}}, {})
    first, second = asked[0]["transcribe"], asked[1]["transcribe"]
    assert first["force_new"] is True and first["language"] == "ur" and first["language_changed"] is True
    assert "force_new" not in second and "language_changed" not in second


def test_transcribe_it_again_in_chat(owner_client):
    from clipforge.brain import intents

    for text in ("transcribe it again", "can you re-transcribe this video", "retranscribe",
                 "please transcribe this video again"):
        parsed = intents.parse(text)
        assert (parsed.intent, parsed.job_action, parsed.retranscribe) == ("job_control", "change", True), text
    for text in ("don't transcribe it again", "should I transcribe it again?", "transcribe this"):
        assert intents.parse(text).intent != "job_control", text
    conversation = owner_client.post("/api/chat/conversations", json={}).json()["id"]
    with session_scope() as db:
        job = _done_video(db)
        db.get(Project, job.project_id).conversation_id = uuid.UUID(conversation)
        job_id = job.id
    reply = owner_client.post(f"/api/chat/conversations/{conversation}/messages", json={"text": "transcribe it again"})
    card = reply.json()["meta"]["cards"][0]
    assert card["type"] == "job_action" and card["action"] == "change" and card["changes"] == {"retranscribe": True}
    with session_scope() as db:
        assert not (db.get(Job, job_id).checkpoint or {}).get("replaced_by")  # asked first, nothing done


# ---------------------------------------------------------------- YouTube
@pytest.mark.parametrize(("text", "spoken", "expected"), [
    ("یہ غلطی آپ بھی کر رہے ہیں", "ur", "ur"),
    ("یہ غلطی آپ بھی کر رہے ہیں", "auto", "ur"),  # Urdu letters (ی ے ہ)
    ("هذا الفيديو سيغير حياتك", "auto", "ar"),
    ("The biggest mistake new founders make", "ur", "en"),  # an English title on an Urdu talk
    ("Ye galti aap bhi kar rahe hain! #shorts", "ur", "ur"),  # Roman Urdu is Urdu
    ("Ye galti aap bhi kar rahe hain! #shorts", "hi", "hi"),
    ("यह वीडियो आपकी जिंदगी बदल देगा", "auto", "hi"),
    ("La mejor receta de paella", "es", "es"),
    ("The best paella recipe you will ever make", "es", "en"),
    ("#shorts 2024", "ur", None),  # can't tell: YouTube gets the spoken language
])
def test_the_title_language_is_read_from_the_title(text, spoken, expected):
    assert text_language(text, spoken) == expected


def test_youtube_gets_the_videos_own_language_not_the_settings_one():
    from clipforge.db.models import OutputPackage
    from clipforge.publishing import service

    with session_scope() as db:
        source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex)
        db.add(source)
        db.flush()
        db.add(Transcript(source_id=source.id, origin="asr", engine="faster-whisper", model="m", language="ur",
                          status="completed"))
        chosen = Project(source_id=source.id, title="Talk", request={"languages": ["pa"]})
        detected = Project(source_id=source.id, title="Talk", request={"languages": ["auto"]})
        unset = Project(source_id=source.id, title="Talk", request={})  # made before languages were kept
        db.add_all([chosen, detected, unset])
        db.flush()
        packages = {}
        for name, project in (("chosen", chosen), ("detected", detected), ("unset", unset)):
            clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=0, end_s=20, status="rendered")
            db.add(clip)
            db.flush()
            package = OutputPackage(clip_id=clip.id, platform="youtube", status="ready",
                                    title="The one mistake that cost me everything")
            db.add(package)
            db.flush()
            packages[name] = package.id
    with session_scope() as db:
        package = {name: db.get(OutputPackage, pid) for name, pid in packages.items()}
        # Settings say English: 0.7 sent that; the video's own language wins (Change… may have set it).
        assert service._package_language(db, package["chosen"], "en") == "pa"
        assert service._package_language(db, package["detected"], "en") == "ur"
        assert service._package_language(db, package["unset"], "en") == "en"  # nothing else to go by
        assert service._package_language(db, package["unset"], "auto") == "ur"
        assert service._title_language(package["detected"], "ur") == "en"
