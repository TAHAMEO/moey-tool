"""0.8.1 sound: clean speech (media/denoise.py), the de-esser and exact loudness (media/loudness.py), and
how the render uses them, falling back to the 0.8.0 sound when anything fails."""

from __future__ import annotations

import subprocess
import time

import numpy as np
import pytest

from clipforge.media import denoise, ffmpeg_tools, loudness, models, render
from clipforge.vendor.autoclip import ffmpeg as vff

SENTENCES = ("Welcome back to the channel. Today we are talking about pricing, and why charging too little "
             "is the biggest mistake a small business can make.")


def _speech(path, *, noisy: bool = False, seconds: float = 8.0):
    """A 1280x720 test video whose sound is FFmpeg's own speech (flite), with white noise you clearly hear
    under it when ``noisy``."""
    graph = (f"flite=text='{SENTENCES}':voice=slt,aresample=48000[fl];anullsrc=r=48000:cl=mono,atrim=0:2[sil];"
             f"[sil][fl]concat=n=2:v=0:a=1,apad,atrim=0:{seconds},volume=0.6[sp]")  # the first 2 s: no one speaks
    if noisy:
        graph += (f";anoisesrc=c=white:a=0.03:r=48000:d={seconds}[nz];"
                  "[sp][nz]amix=inputs=2:normalize=0:duration=first[snd]")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"testsrc2=s=1280x720:r=30:d={seconds}",
                    "-filter_complex", graph, "-map", "0:v", "-map", "[snd]" if noisy else "[sp]", "-c:v", "libx264",
                    "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-t", str(seconds),
                    str(path)], check=True)
    return path


def _model_or_skip():
    try:
        return models.ensure(denoise.MODEL_KEY)
    except models.ModelUnavailable as exc:  # no network and no copy: the rest is tested without it
        pytest.skip(f"DeepFilterNet3 not available here: {exc}")


# ------------------------------------------------------------------------- libDF in numpy
def test_libdf_settings_match_deepfilternet3():
    assert denoise.ALPHA == 0.99
    assert denoise.WIDTHS.tolist() == [2] * 13 + [5, 5, 7, 7, 8, 10, 12, 13, 15, 18, 20, 24, 28, 31, 37, 42, 50, 56, 67]
    assert denoise.WIDTHS.sum() == denoise.FFT // 2 + 1 == len(denoise.BAND)


def test_the_stft_gives_the_sound_back():
    sound = np.random.default_rng(0).standard_normal(denoise.SR).astype(np.float32) * 0.1
    back = denoise.synthesis(denoise.analysis(np.concatenate([sound, np.zeros(denoise.FFT, np.float32)])))
    delay = denoise.FFT - denoise.HOP
    assert np.abs(back[delay: delay + len(sound)] - sound).max() < 1e-5


# ------------------------------------------------------------------------- what is left as it is
def test_music_laughter_and_applause_keep_their_own_sound():
    talk = [{"t": float(t), "speech": 0.9} for t in np.arange(0.0, 30.0, denoise.WINDOW_S)]
    assert denoise.held_back_by(talk, 0.0, 30.0) is None
    assert denoise.held_back_by([], 0.0, 30.0) is None
    assert denoise.held_back_by(None, 0.0, 30.0) == "the sound was not analysed"  # music can't be told from noise
    assert denoise.held_back_by([{"t": "?", "music": 0.9}], 0.0, 30.0) == "the sound analysis could not be read"
    some_music = talk + [{"t": t, "music": 0.5} for t in (3.0, 6.0, 9.0, 12.0)]  # 4 of ~31 windows
    assert denoise.held_back_by(some_music, 0.0, 30.0).startswith("music in the clip")
    assert denoise.held_back_by(talk + [{"t": 5.0, "music": 0.5}], 0.0, 30.0) is None  # one window: a jingle
    assert denoise.held_back_by(talk + [{"t": 40.0 + n, "music": 0.9} for n in range(10)], 0.0, 30.0) is None
    assert denoise.held_back_by(talk + [{"t": 8.0, "laughter": 0.6}], 0.0, 30.0) == "laughter in the clip"
    assert denoise.held_back_by(talk + [{"t": 8.0, "applause": 0.2}], 0.0, 30.0) is None  # too faint to count


def test_the_deesser_hears_speech_at_the_target_level_and_gives_it_back():
    assert denoise.voice_filter(-30.0, -14.0) == "volume=16.00dB,deesser=i=0.35:m=0.5:f=0.5,volume=-16.00dB"
    assert denoise.voice_filter(-95.0, -14.0).startswith(f"volume={denoise.MAX_GAIN_DB:.2f}dB")


# ------------------------------------------------------------------------- exact loudness
_MEASURED = """[Parsed_loudnorm_0 @ 0x55] {not this}
{
	"input_i" : "-27.61",
	"input_tp" : "-4.47",
	"input_lra" : "18.06",
	"input_thresh" : "-39.20",
	"output_i" : "-16.58",
	"output_tp" : "-1.50",
	"output_lra" : "14.78",
	"output_thresh" : "-27.71",
	"normalization_type" : "dynamic",
	"target_offset" : "0.58"
}
"""


def test_the_measurement_is_read_and_used_in_the_second_pass():
    measured = loudness.parse(_MEASURED)
    assert measured == {"input_i": -27.61, "input_tp": -4.47, "input_lra": 18.06, "input_thresh": -39.2,
                        "target_offset": 0.58}
    assert loudness.second_pass(-14.0, measured) == (
        "loudnorm=I=-14.0:TP=-1.5:LRA=11:measured_I=-27.61:measured_TP=-4.47:measured_LRA=18.06:"
        "measured_thresh=-39.20:offset=0.58:linear=true")
    assert loudness.one_pass(-14.0) == "loudnorm=I=-14.0:TP=-1.5:LRA=11"  # as before 0.8.1
    assert loudness.mode(-14.0, measured) == "dynamic"  # +13.6 dB would put the peaks at +9 dBTP
    assert loudness.mode(-14.0, {**measured, "input_i": -12.0, "input_tp": -1.0, "input_lra": 6.0}) == "linear"


def test_a_silent_clip_or_a_bad_measurement():
    assert loudness.parse(_MEASURED.replace('"-27.61"', '"-inf"')) is None  # nothing to measure: one pass
    with pytest.raises(loudness.MeasureFailed):
        loudness.parse("no measurement at all")
    with pytest.raises(loudness.MeasureFailed):
        loudness.parse(_MEASURED.replace('"input_tp" : "-4.47",', ""))


# ------------------------------------------------------------------------- cleaning a clip
def test_noisy_speech_is_cleaned_and_clean_speech_is_kept(tmp_path):
    _model_or_skip()
    noisy = _speech(tmp_path / "noisy.mp4", noisy=True)
    clean = _speech(tmp_path / "clean.mp4")
    done = denoise.prepare(noisy, clip_start=1.0, clip_end=7.0, events=[], work_dir=tmp_path / "work")
    assert done.applied and done.snr_db < denoise.MAX_SNR_DB, done
    cleaned = ffmpeg_tools.probe(done.path)
    assert abs(cleaned.duration_s - 6.0) < 0.05  # the clip's own length, timed like the render's input
    again = denoise.prepare(noisy, clip_start=1.0, clip_end=7.0, events=[], work_dir=tmp_path / "work")
    assert again.applied and again.path == done.path and again.seconds < done.seconds  # kept for other shapes

    # Much less noise where no one speaks (the clip's first second).
    def noise(path, *args):
        raw = subprocess.run(["ffmpeg", "-v", "error", *args, "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
                              "-f", "f32le", "pipe:1"], capture_output=True, check=True).stdout
        quiet = np.frombuffer(raw, np.float32)[4800:43200].astype(np.float64)  # 0.1-0.9 s
        return 10 * np.log10(np.mean(quiet ** 2) + 1e-12)

    assert noise(done.path) < noise(noisy, "-ss", "1", "-t", "6") - 15

    kept = denoise.prepare(clean, clip_start=1.0, clip_end=7.0, events=[], work_dir=tmp_path / "work")
    assert not kept.applied and kept.reason == "clean already" and kept.snr_db >= denoise.MAX_SNR_DB


def test_a_failure_keeps_the_clip_s_own_sound(tmp_path, monkeypatch):
    noisy = _speech(tmp_path / "noisy.mp4", noisy=True, seconds=4.0)

    def broken():
        raise RuntimeError("no model")

    monkeypatch.setattr(denoise.Denoiser, "shared", classmethod(lambda cls: broken()))
    monkeypatch.setattr(denoise.log, "disabled", False)
    done = denoise.prepare(noisy, clip_start=0.0, clip_end=4.0, events=[], work_dir=tmp_path / "work")
    assert not done.applied and done.reason.startswith("failed: no model")
    music = [{"t": float(t), "music": 0.8} for t in range(4)]
    held = denoise.prepare(noisy, clip_start=0.0, clip_end=4.0, events=music, work_dir=tmp_path / "work")
    assert not held.applied and held.reason.startswith("music in the clip")


# ------------------------------------------------------------------------- the render
def _plan(**options) -> render.EditPlan:
    plan = render.EditPlan(clip_start=1.0, clip_end=7.0, keep=[(1.0, 3.5), (4.0, 7.0)], burn_captions=False,
                           punch_in=False, fade_in=False, fade_out=False, render_quality="balanced")
    for key, value in options.items():
        setattr(plan, key, value)
    return plan


@pytest.mark.slow
def test_render_cleans_noisy_speech_and_sets_exact_loudness(tmp_path):
    _model_or_skip()
    noisy = _speech(tmp_path / "noisy.mp4", noisy=True)
    out = tmp_path / "out" / "on.mp4"
    decisions = render.render(noisy, _plan(clean_speech=True, exact_loudness=True), [], out, tmp_path / "work",
                              has_video=True, has_audio=True)
    sound = decisions["sound"]
    assert sound["clean_speech"]["applied"] and sound["de_ess"]
    assert sound["loudness"]["passes"] == 2 and sound["loudness"]["mode"] in ("linear", "dynamic")
    assert any(n.startswith("Speech cleaned") for n in decisions["notes"])
    measured = ffmpeg_tools.measure_loudness(out)
    assert abs(measured["integrated_lufs"] - (-14.0)) <= 0.5 and measured["true_peak_dbtp"] <= -1.0
    assert abs(ffmpeg_tools.probe(out).duration_s - 5.5) < 0.2

    off = render.render(noisy, _plan(), [], tmp_path / "out" / "off.mp4", tmp_path / "work",
                        has_video=True, has_audio=True)
    assert off["sound"] == {"clean_speech": None}  # 0.8.0's sound: one pass, nothing else


@pytest.mark.slow
def test_render_falls_back_when_measuring_fails(tmp_path, monkeypatch):
    noisy = _speech(tmp_path / "noisy.mp4", noisy=True, seconds=4.0)

    def fails(*_args, **_kwargs):
        raise loudness.MeasureFailed("FFmpeg failed: test")

    monkeypatch.setattr(loudness, "measure", fails)
    monkeypatch.setattr(render.log, "disabled", False)
    monkeypatch.setattr(denoise, "prepare", lambda *_a, **_k: denoise.Cleaning(False, reason="failed: test"))
    plan = render.EditPlan(clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)], burn_captions=False, punch_in=False,
                           render_quality="balanced", clean_speech=True, exact_loudness=True)
    out = tmp_path / "out.mp4"
    decisions = render.render(noisy, plan, [], out, tmp_path / "work", has_video=True, has_audio=True)
    assert out.exists() and decisions["sound"]["loudness"] == {"passes": 1} and not decisions["sound"]["de_ess"]
    notes = " ".join(decisions["notes"])
    assert "Cleaning the speech failed" in notes and "Measuring the loudness failed" in notes
    assert "Measuring the speech failed" in notes


def test_an_ffmpeg_without_a_de_esser_leaves_it_out(tmp_path, monkeypatch):
    monkeypatch.setattr(ffmpeg_tools, "has_filters", lambda *names: "deesser" not in names)
    plan = render.EditPlan(clip_start=0.0, clip_end=4.0, keep=[(0.0, 4.0)], burn_captions=False, clean_speech=True)
    cleaning = denoise.Cleaning(True, snr_db=8.0, path=tmp_path / "cleaned.wav")
    voice, loud, report = render._measure_sound(tmp_path / "clip.mp4", plan, [], cleaning=cleaning, held_back=None,
                                                music=False)
    assert voice is None and loud is None and report["de_ess"] is False
    assert plan.notes == ["This FFmpeg has no de-esser; it was left out"]


def test_stop_ends_a_long_loudness_measurement_at_once():
    graph = f"sine=f=440:r=48000:d=3600,{loudness.first_pass(-14.0)}[aout]"  # an hour of sound to measure
    started = time.monotonic()
    with pytest.raises(vff.Cancelled):
        loudness.measure([], graph, "[aout]", cancelled=lambda: time.monotonic() - started > 0.3)
    assert time.monotonic() - started < 2.0
