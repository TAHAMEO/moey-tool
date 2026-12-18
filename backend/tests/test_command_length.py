"""0.7.60: renders failed on Windows with "[WinError 206] The filename or extension is too long".

Windows starts no program whose command line passes 32,767 characters; a Short with many cuts,
captions, icons and sound effects built a longer filter graph. Long filter values now go in a file.
"""

from __future__ import annotations

import subprocess

from clipforge.media import ffmpeg_tools, machine
from clipforge.vendor.autoclip import ffmpeg as vff

WINDOWS_LIMIT = 32767


def test_a_filter_graph_longer_than_windows_allows_still_runs(tmp_path, monkeypatch):
    seen: list[int] = []
    real = subprocess.Popen

    class Spy(real):  # type: ignore[misc, valid-type]
        def __init__(self, cmd, *a, **k):
            seen.append(sum(len(str(c)) + 1 for c in cmd))
            super().__init__(cmd, *a, **k)

    monkeypatch.setattr(vff.subprocess, "Popen", Spy)
    graph = "[0:v]" + ",".join(["null"] * 9000) + ",format=yuv420p[v]"  # about 45,000 characters
    assert len(graph) > WINDOWS_LIMIT
    out = tmp_path / "long.mp4"
    ffmpeg_tools.run(["-f", "lavfi", "-i", "testsrc=size=160x120:rate=10:duration=1", "-filter_complex", graph,
                      "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", str(out)], duration_s=1.0,
                     on_progress=lambda f: None)
    assert out.exists() and ffmpeg_tools.probe(out).duration_s > 0.5
    assert seen and max(seen) < 4000  # the graph went in a file, not on the command line


def test_short_filters_stay_on_the_command_line(tmp_path):
    args = ["-i", "x.mp4", "-vf", "scale=640:-2", "-af", "volume=2"]
    assert vff.externalise_long_filters(args, tmp_path) == args


def test_long_filters_use_the_form_this_ffmpeg_understands(tmp_path, monkeypatch):
    long = "null," * 400 + "null"
    monkeypatch.setattr(vff, "_MAJOR", 7)
    assert vff.externalise_long_filters(["-filter_complex", long], tmp_path)[0] == "-/filter_complex"
    monkeypatch.setattr(vff, "_MAJOR", 6)
    new = vff.externalise_long_filters(["-vf", long, "-af", long], tmp_path)
    assert new[0] == "-filter_script:v" and new[2] == "-filter_script:a"
    assert (tmp_path / "filter_0.txt").read_text(encoding="utf-8") == long


def test_machine_tiers_fit_the_pc():
    assert machine.classify(6, 4).tier == "light"
    assert machine.classify(16, 4).tier == "standard"
    strong = machine.classify(16, 12, 6)
    assert strong.tier == "strong" and strong.render_lanes == 2 and strong.speech_threads == 6
    light = machine.classify(8, 2, 2)
    assert light.tier == "light" and light.render_lanes == 1 and light.ffmpeg_threads == 2
    assert machine.classify(64, 32, 16).render_lanes == 3


def test_disk_check_says_what_to_free(tmp_path):
    machine.check_disk(tmp_path, 0.001, what="a test")
    try:
        machine.check_disk(tmp_path, 10 ** 6, what="a test")
    except machine.NotEnoughDisk as exc:
        assert "GB free" in str(exc) and "Try again" in str(exc)
    else:
        raise AssertionError("a million GB should not be free")


def test_every_media_step_is_registered_to_its_own_handler():
    """0.7.60 found in a whole-app run: a helper placed under the decorator took the render's place."""
    import clipforge.handlers  # noqa: F401
    from clipforge.handlers import media_jobs
    from clipforge.jobs.registry import HANDLERS

    assert HANDLERS["media.render"].fn is media_jobs.render_job
    for spec in HANDLERS.values():
        assert not spec.fn.__name__.startswith("_need"), spec.fn.__name__


def test_the_levels_stretch_runs_without_colorlevels(tmp_path):
    """0.7.60: ``colorlevels`` crashed FFmpeg 6.1 and 7.0 in some full renders (every clip failed);
    the same stretch is a lookup table now, and it parses inside a filter graph."""
    from clipforge.media import grading

    stats = grading.Stats(p2=22, p50=120, p98=200, dark_share=0.1, cast_r=1.0, cast_b=1.0, saturation=0.3,
                          sharpness=100)
    chain = ",".join(grading.correction(stats).filters)
    assert "colorlevels" not in chain and "lutrgb" in chain
    out = tmp_path / "graded.mp4"
    ffmpeg_tools.run(["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=10:duration=1", "-filter_complex",
                      f"[0:v]{chain},format=yuv420p[v]", "-map", "[v]", "-c:v", "libx264", "-preset", "ultrafast", str(out)])
    assert out.exists()
