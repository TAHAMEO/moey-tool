"""Faster Shorts: the graphics card when it really works, the processor otherwise (media/hardware.py).

There is no graphics card on the test machine, so a "working" card is simulated by making the
probe say "ok". The real encode on it then fails (FFmpeg cannot load the card's library), which is
exactly the case the fallback is for: the Short must still be made, on the processor.
"""

from __future__ import annotations

import subprocess

import numpy as np
import pytest

from clipforge.db.base import session_scope
from clipforge.media import ffmpeg_tools, hardware, render, transcription
from clipforge.services import app_settings
from clipforge.vendor.autoclip import ffmpeg as vff


@pytest.fixture(autouse=True)
def _fresh_state():
    hardware.reset_for_tests()
    yield
    hardware.reset_for_tests()


def _card_says(monkeypatch, answers: dict[str, str]) -> list[str]:
    probed: list[str] = []

    def fake_probe(encoder):
        probed.append(encoder.name)
        return answers.get(encoder.name, "Cannot load the driver")

    monkeypatch.setattr(hardware, "_test_encode", fake_probe)
    return probed


def _source(tmp_path, seconds: int = 3):
    src = tmp_path / "src.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size=1280x720:rate=25:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=220:duration={seconds}", "-c:v", "libx264", "-preset",
                    "ultrafast", "-c:a", "aac", "-shortest", str(src)], check=True, timeout=120)
    return src


# ------------------------------------------------------------------ choosing
def test_without_a_working_card_the_processor_encodes_with_the_faster_preset(monkeypatch):
    probed = _card_says(monkeypatch, {})
    args, encoder = hardware.encode_args("short")
    assert encoder is None and probed == ["h264_nvenc", "h264_qsv", "h264_amf"]
    assert args[:6] == ["-c:v", "libx264", "-preset", "faster", "-crf", "20"] and "yuv420p" in args
    assert hardware.encode_args("mezzanine")[0][:6] == ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18"]
    hardware.encode_args("short")
    assert len(probed) == 3  # checked once, not before every Short
    assert hardware.status()["video"]["tried"]["h264_nvenc"] == "Cannot load the driver"


def test_the_first_card_that_passes_the_test_encode_is_used(monkeypatch):
    probed = _card_says(monkeypatch, {"h264_qsv": "ok", "h264_amf": "ok"})
    args, encoder = hardware.encode_args("short")
    assert encoder.name == "h264_qsv" and probed == ["h264_nvenc", "h264_qsv"]
    assert args[:2] == ["-c:v", "h264_qsv"] and args[-2:] == ["-pix_fmt", "nv12"]
    status = hardware.status()
    assert status["video"] == {"device": "gpu", "label": "Intel graphics (Quick Sync)",
                               "tried": {"h264_nvenc": "Cannot load the driver", "h264_qsv": "ok"}}


def test_the_card_is_not_used_when_switched_off(monkeypatch):
    _card_says(monkeypatch, {"h264_nvenc": "ok"})
    with session_scope() as db:
        app_settings.update_section(db, "clips", {"use_gpu": False})
    hardware.reset_for_tests()
    assert hardware.encode_args("short")[1] is None
    status = hardware.status()
    assert status["allowed"] is False and status["video"]["device"] == "cpu" and status["speech"]["device"] == "cpu"


def test_the_real_probe_reports_why_a_card_cannot_be_used():
    # Real FFmpeg on a machine without the card: a short, plain reason, never an exception.
    reason = hardware._test_encode(hardware.HARDWARE[0])
    assert reason != "ok" and 0 < len(reason) <= 200


# ------------------------------------------------------------------ falling back
def test_a_short_is_still_made_when_the_card_fails_while_rendering(monkeypatch, tmp_path):
    _card_says(monkeypatch, {"h264_nvenc": "ok"})  # the test encode "worked", the real one won't
    src = _source(tmp_path)
    words = [{"text": w, "start": 0.2 + i * 0.4, "end": 0.5 + i * 0.4, "conf": 1.0}
             for i, w in enumerate(["the", "card", "fails", "but", "the", "short", "is", "made"])]
    plan = render.plan_edits(0.0, 3.0, [], words, remove_silences=False, aspect="9:16", caption_style="bold_pop",
                             burn_captions=True, punch_in=False, loudness_lufs=-14.0, music=None, music_db=-22.0,
                             watermark=None, watermark_position="top_right")
    out = tmp_path / "clip.mp4"
    decisions = render.render(src, plan, words, out, tmp_path / "work", has_video=True, has_audio=True)
    info = ffmpeg_tools.probe(out)
    assert info.has_video and info.width == 1080 and info.height == 1920 and info.duration_s > 2.5
    assert decisions["encoder"] == "Processor (x264)"
    # The card is not tried again until CLIPFORGE restarts.
    assert hardware.encode_args("short")[1] is None
    assert hardware.status()["video"]["tried"]["h264_nvenc"].startswith("failed in a render")


def test_the_edit_copy_is_still_made_when_the_card_fails(monkeypatch, tmp_path):
    _card_says(monkeypatch, {"h264_nvenc": "ok"})
    src = _source(tmp_path)
    mez = ffmpeg_tools.make_mezzanine(src, tmp_path / "mez.mp4", ffmpeg_tools.probe(src))
    assert mez.has_video and mez.has_audio and mez.duration_s > 2.5
    assert hardware.encode_args("mezzanine")[1] is None


def test_the_card_is_not_blamed_for_an_error_that_is_not_its_own(monkeypatch):
    _card_says(monkeypatch, {"h264_nvenc": "ok"})
    calls = []

    def run(args, **_kw):
        calls.append(args[1])
        raise ffmpeg_tools.MediaError("FFmpeg failed: No space left on device", code="ffmpeg")

    with pytest.raises(ffmpeg_tools.MediaError):
        hardware.run_encode(lambda video: video, run=run)
    assert calls == ["h264_nvenc", "libx264"]
    assert hardware.encode_args("short")[1].name == "h264_nvenc"  # still trusted


def test_cancelling_on_the_card_is_not_redone_on_the_processor(monkeypatch):
    _card_says(monkeypatch, {"h264_nvenc": "ok"})
    calls = []

    def run(args, **_kw):
        calls.append(args[1])
        raise vff.Cancelled("Render cancelled.")

    with pytest.raises(vff.Cancelled):
        hardware.run_encode(lambda video: video, run=run)
    assert calls == ["h264_nvenc"]


def test_a_working_card_is_used_for_the_render(monkeypatch):
    _card_says(monkeypatch, {"h264_amf": "ok"})
    seen = []
    used = hardware.run_encode(lambda video: ["-i", "x", *video, "out.mp4"], run=lambda args, **kw: seen.append(args))
    assert used.name == "h264_amf" and seen[0][3] == "h264_amf" and seen[0][-1] == "out.mp4"


# ------------------------------------------------------------------ speech
def _settings(monkeypatch, **values):
    from clipforge.config import get_settings

    for key, value in values.items():
        monkeypatch.setattr(get_settings(), key, value)


def test_speech_uses_an_nvidia_card_when_there_is_one(monkeypatch):
    _settings(monkeypatch, faster_whisper_device="auto", faster_whisper_compute_type="int8")
    monkeypatch.setattr(hardware, "cuda_available", lambda: (True, "1 NVIDIA card(s) found"))
    assert transcription.FasterWhisperEngine.device() == ("cuda", "int8_float16")
    monkeypatch.setattr(hardware, "cuda_available", lambda: (False, "no NVIDIA card found"))
    assert transcription.FasterWhisperEngine.device() == ("cpu", "int8")
    _settings(monkeypatch, faster_whisper_device="cpu")  # forced: the card is never used
    monkeypatch.setattr(hardware, "cuda_available", lambda: (True, "1 NVIDIA card(s) found"))
    assert transcription.FasterWhisperEngine.device() == ("cpu", "int8")


def _fake_engine(monkeypatch, loads: list[str]):
    """An engine whose model fails on the card (like a missing cuBLAS) and works on the processor."""

    class Word:
        word, start, end, probability = " hello", 0.1, 0.4, 0.9

    class Segment:
        words = (Word(),)

    class Model:
        def __init__(self, device):
            self.device = device

        def detect_language(self, audio, vad_filter=False):
            return "en", 0.99, []

        def transcribe(self, audio, **kwargs):
            if self.device == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
            return iter([Segment()]), None

    engine = transcription.FasterWhisperEngine()
    monkeypatch.setattr(engine, "_local_model", lambda: "fake")

    def load(ref, device=None):
        name = (device or engine.device())[0]
        loads.append(name)
        return Model(name)

    monkeypatch.setattr(engine, "_load", load)
    monkeypatch.setattr(ffmpeg_tools, "read_wav", lambda wav, a, b: np.zeros(16000 * 2, dtype=np.int16))
    return engine


def test_speech_is_tested_on_the_card_in_a_separate_process_first(monkeypatch, tmp_path):
    _settings(monkeypatch, faster_whisper_device="auto", faster_whisper_compute_type="int8")
    monkeypatch.setattr(hardware, "cuda_available",
                        lambda: (not hardware.cuda_failed(), hardware._state.cuda_detail or "1 NVIDIA card(s) found"))
    probes = []

    def probe(model_ref, compute):
        probes.append((model_ref, compute))
        return False, "Could not locate cudnn_ops64_9.dll"  # what ends a process when it happens in it

    monkeypatch.setattr(hardware, "_run_speech_probe", probe)
    loads: list[str] = []
    engine = _fake_engine(monkeypatch, loads)
    for _ in range(2):
        words = engine.transcribe(tmp_path / "x.wav", 5.0, 7.0, "en")
        assert [w.text for w in words] == ["hello"]
    assert probes == [("fake", "int8_float16")]  # tested once
    assert loads == ["cpu", "cpu"]  # the model was never loaded on the card in this process
    assert "cudnn_ops64_9.dll" in hardware.status()["speech"]["detail"]


def test_the_speech_test_process_reports_why_it_failed(tmp_path):
    # Real subprocess: an empty folder is no model, so the test process stops with a reason.
    ok, reason = hardware._run_speech_probe(str(tmp_path), "int8_float16")
    assert ok is False and 0 < len(reason) <= 200


def test_speech_moves_to_the_processor_when_the_card_fails(monkeypatch, tmp_path):
    _settings(monkeypatch, faster_whisper_device="auto", faster_whisper_compute_type="int8")
    monkeypatch.setattr(hardware, "cuda_available",
                        lambda: (not hardware.cuda_failed(), "1 NVIDIA card(s) found"))
    monkeypatch.setattr(hardware, "_run_speech_probe", lambda ref, compute: (True, "ok"))  # passed the test…

    class Word:
        word, start, end, probability = " hello", 0.1, 0.4, 0.9

    class Segment:
        words = (Word(),)

    class Model:
        def __init__(self, device):
            self.device = device

        def detect_language(self, audio, vad_filter=False):
            return "en", 0.99, []

        def transcribe(self, audio, **kwargs):
            if self.device == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found or cannot be loaded")
            return iter([Segment()]), None

    loads = []
    engine = transcription.FasterWhisperEngine()
    monkeypatch.setattr(engine, "_local_model", lambda: "fake")

    def load(ref, device=None):
        name = (device or engine.device())[0]
        loads.append(name)
        return Model(name)

    monkeypatch.setattr(engine, "_load", load)
    monkeypatch.setattr(ffmpeg_tools, "read_wav", lambda wav, a, b: np.zeros(16000 * 2, dtype=np.int16))
    words = engine.transcribe(tmp_path / "x.wav", 5.0, 7.0, "auto")
    assert [(w.text, w.start) for w in words] == [("hello", 5.1)]
    assert loads == ["cuda", "cpu"]
    assert hardware.cuda_failed() and engine.device()[0] == "cpu"  # the card is not tried again


# ------------------------------------------------------------------ the owner sees it
def test_settings_and_the_error_report_show_what_is_used(owner_client, monkeypatch):
    _card_says(monkeypatch, {})
    r = owner_client.get("/api/settings/hardware")
    assert r.status_code == 200
    body = r.json()
    assert body["video"]["label"] == "Processor (x264)" and body["speech"]["device"] in ("cpu", "gpu")
    assert owner_client.get("/api/diagnostics").json()["hardware"]["video"]["device"] == "cpu"
    assert owner_client.get("/api/settings").json()["clips"]["use_gpu"] is True
