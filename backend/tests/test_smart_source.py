"""0.7.0: keep the original picture when it is edit-ready (media/smart_source.py) — real FFmpeg."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from clipforge.media import ffmpeg_tools, smart_source

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg not installed")


def _make(path: Path, *video: str, size: str = "640x360", rate: int = 30, seconds: float = 4.0) -> Path:
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=size={size}:rate={rate}:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=330:duration={seconds}", *video, "-c:a", "aac",
                    "-shortest", str(path)], check=True)
    return path


H264 = ["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p"]


def test_an_edit_ready_video_is_copied_not_re_encoded(tmp_path):
    src = _make(tmp_path / "src.mp4", *H264)
    info = ffmpeg_tools.probe(src)
    check = smart_source.can_copy(src, info)
    assert check.ok, check.reason
    mez, proxy, asr = tmp_path / "mez.mp4", tmp_path / "proxy.mp4", tmp_path / "asr.wav"
    out = smart_source.prepare_copy(src, mez, proxy, asr, info)
    assert (out.width, out.height, out.video_codec) == (640, 360, "h264") and abs(out.duration_s - 4.0) < 0.2
    # The picture is the original, bit for bit: the decoded frames match exactly.
    def frames(path):
        return subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v:0", "-f", "framemd5", "-"],
                              capture_output=True, text=True, check=True).stdout.splitlines()[-5:]
    assert [line.split(",")[-1] for line in frames(src)] == [line.split(",")[-1] for line in frames(mez)]
    assert ffmpeg_tools.probe(proxy).width == 640 and ffmpeg_tools.wav_duration(asr) == pytest.approx(4.0, abs=0.2)
    assert ffmpeg_tools.probe(mez).audio_codec == "aac"


@pytest.mark.parametrize(("video", "size", "reason"), [
    (["-c:v", "mpeg4", "-q:v", "5"], "640x360", "not H.264"),
    (["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv444p"], "640x360", "pixel format"),
    ([*H264], "2560x1440", "larger than 1080p"),
    ([*H264, "-vf", "setpts='PTS+0.02*mod(N,3)/TB'", "-fps_mode", "passthrough"], "640x360", "variable frame rate"),
])
def test_other_videos_are_prepared_the_classic_way(tmp_path, video, size, reason):
    src = _make(tmp_path / "src.mp4", *video, size=size, seconds=2.0)
    check = smart_source.can_copy(src, ffmpeg_tools.probe(src))
    assert not check.ok and reason in check.reason, check.reason


def test_a_damaged_stream_falls_back_instead_of_reaching_the_analysers(tmp_path):
    src = _make(tmp_path / "src.mp4", *H264, "-g", "15", seconds=6.0)
    data = bytearray(src.read_bytes())
    start = len(data) // 3
    data[start:start + 4000] = bytes(4000)  # zeroes in the middle of the picture data
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(bytes(data))
    info = ffmpeg_tools.probe(broken)
    with pytest.raises(ffmpeg_tools.MediaError):
        smart_source.prepare_copy(broken, tmp_path / "m.mp4", tmp_path / "p.mp4", tmp_path / "a.wav", info)


def test_settings_default_to_the_quality_first_choices():
    from clipforge.services.app_settings import ClipSettings

    cfg = ClipSettings()
    assert (cfg.prepare_mode, cfg.smooth_camera, cfg.render_quality, cfg.batched_speech) == ("smart", True, "best", False)


def test_a_failing_copy_check_falls_back_instead_of_failing_the_job(tmp_path, monkeypatch):
    """0.7 check: can_copy ran outside the fallback, so a stalled ffprobe failed the whole Prepare step."""
    from clipforge.handlers import media_jobs

    def stalled(*_args, **_kwargs):
        raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=120)

    monkeypatch.setattr(smart_source, "can_copy", stalled)
    events: list[str] = []

    class Ctx:
        def event(self, message, **_kw):
            events.append(message)

        def progress(self, *_a, **_kw):
            pass

        def cancelled(self):
            return False

    out = media_jobs._prepare_copy(Ctx(), tmp_path / "in.mp4", object(), tmp_path / "m.mp4", None, tmp_path / "a.wav")
    assert out is None
    assert any("fresh encode" in e for e in events)
