"""Render a real clip on Windows with the FFmpeg the app ships (ffmpeg-binaries), the way a
downloaded video is rendered: source -> mezzanine -> multi-piece 9:16 edit with captions, text
hook, loudness normalisation. Run with the installed app's Python:

    <install dir>\\runtime\\venv\\Scripts\\python.exe render_check.py

Prints one line per check and exits 1 if the app's own render fails.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path


def main() -> int:
    from clipforge import desktop

    folder = desktop._ffmpeg_dir()
    if folder:
        os.environ["PATH"] = os.pathsep.join([str(folder), os.environ.get("PATH", "")])
    version = subprocess.run(["ffmpeg", "-hide_banner", "-version"], capture_output=True, text=True, check=True).stdout.splitlines()[0]
    print("ffmpeg:", version)
    hardware_failed = hardware_check()

    from clipforge.media import ffmpeg_tools, render

    work = Path(tempfile.mkdtemp(prefix="cf-render-"))
    src = work / "source.mp4"
    # 44.1 kHz audio with pauses (silence removal makes many pieces), 1280x720 video.
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=40",
                    "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100:duration=40",
                    "-af", "volume='if(between(mod(t\\,6)\\,4\\,5)\\,0\\,1)':eval=frame", "-ac", "2",
                    "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-shortest", str(src)], check=True)
    info = ffmpeg_tools.probe(src)
    mez = work / "mezzanine.mp4"
    ffmpeg_tools.make_mezzanine(src, mez, info)
    print("mezzanine:", ffmpeg_tools.probe(mez).to_dict())

    words, t = [], 0.3
    for n in range(80):
        if 4 <= (t % 6) < 5:
            t += 1.0
        words.append({"text": ("Price" if n % 7 == 0 else "word") + ("." if n % 6 == 5 else ""), "start": round(t, 2),
                      "end": round(t + 0.32, 2), "conf": 1.0})
        t += 0.4
    silences = [(6 * k + 4.0, 6 * k + 5.0) for k in range(7)]
    failed = 0
    for style in ("bold_pop", "kinetic"):
        plan = render.plan_edits(2.0, 32.0, silences, words, aspect="9:16", caption_style=style, burn_captions=True,
                                 punch_in=True, hook_text="BIGGEST MISTAKE", fade_in=False)
        plan.zoom_windows.append([20.0, 21.5])
        plan.overlays.append({"text": "NOW THE IMPORTANT PART", "start": 19.5, "seconds": 2.0, "y": 0.42})
        out = work / f"clip_{style}.mp4"
        try:
            decisions = render.render(mez, plan, words, out, work / "w", has_video=True, has_audio=True)
            qc = render.quality_check(out, expected_duration=plan.output_duration, aspect="9:16",
                                      loudness_target=plan.loudness_lufs)
            ok = qc["passed"]
            print(f"render {style}: {'OK' if ok else 'QC FAILED'} pieces={len(plan.keep)} "
                  f"duration={qc.get('probe', {}).get('duration_s')} captions={decisions['captions_burned']} "
                  f"encoder={decisions.get('encoder')}")
            failed += 0 if ok else 1
        except Exception:  # noqa: BLE001 - report everything
            failed += 1
            print(f"render {style}: FAILED")
            traceback.print_exc(limit=3)
    failed += stage3_check(work, mez, words, silences)
    failed += quality_check_q1(work, src, mez, words, silences)
    print("live:", live_check(work, src))
    return 1 if failed or hardware_failed else 0


def hardware_check() -> int:
    """The graphics-card check with the shipped FFmpeg. A CI runner has no graphics card, so "cannot
    load the driver" is the expected answer and the processor is used; but every card encoder this
    FFmpeg has must at least accept CLIPFORGE's settings for it. Returns the number of failures."""
    from clipforge.media import hardware

    status = hardware.status()
    print(f"hardware: Shorts on {status['video']['label']}; speech on {status['speech']['label']} "
          f"({status['speech']['detail']})")
    listed = subprocess.run(["ffmpeg", "-hide_banner", "-encoders"], capture_output=True, text=True, check=True).stdout
    failed = 0
    for name, reason in status["video"]["tried"].items():
        has_it = f" {name} " in listed
        print(f"hardware {name}: {'in this FFmpeg' if has_it else 'not in this FFmpeg'}; test encode: {reason}")
        if has_it and any(k in reason for k in ("Option not found", "Unrecognized option", "Error splitting")):
            failed += 1
            print(f"hardware {name}: FAILED - this FFmpeg does not accept CLIPFORGE's settings for it")
    return failed


def quality_check_q1(work: Path, src: Path, mez: Path, words: list[dict], silences: list) -> int:
    """Shorts quality fixes with the shipped FFmpeg: no console window for child processes, cuts
    checked on the waveform, 60 and 90 fps renders (and the 60 fps upload copy), a 60 fps edit copy,
    and a square video framed through a 4:5 window. Returns the number of failures."""
    from clipforge.media import ffmpeg_tools, render

    failed = 0
    patched = bool(getattr(subprocess.Popen, "_clipforge_no_window", False))
    probe = subprocess.run(["ffmpeg", "-hide_banner", "-version"], capture_output=True, text=True, check=False)
    ok = patched and probe.returncode == 0 and probe.stdout.startswith("ffmpeg")
    print(f"console windows: {'hidden (CREATE_NO_WINDOW on every child process)' if ok else 'NOT hidden'}")
    failed += 0 if ok else 1
    wav = work / "asr.wav"
    ffmpeg_tools.extract_asr_audio(src, wav, 40.0)
    cases = {
        "fps60": ({"fps": 60.0}, src, 60.0),
        "fps90": ({"fps": 90.0}, src, 90.0),
    }
    square = work / "square.mp4"
    # A square video with its subject in the middle (a test pattern full of text would be shown whole
    # instead — the rule that protects on-screen text — which is not what this case checks).
    subject = "color=c=0x1e3a5f:s=1080x1080:r=60:d=12,drawbox=x=440:y=300:w=200:h=420:color=white:t=fill"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", subject,
                    "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=12",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(square)], check=True)
    square_mez = work / "square_mez.mp4"
    ffmpeg_tools.make_mezzanine(square, square_mez, ffmpeg_tools.probe(square))
    mez_fps = ffmpeg_tools.probe(square_mez).fps or 0
    print(f"edit copy of a 60 fps video: {mez_fps:.2f} fps")
    failed += 0 if abs(mez_fps - 60) < 0.5 else 1
    for name, (options, _source, fps) in cases.items():
        plan = render.plan_edits(2.0, 22.0, silences, words, aspect="9:16", burn_captions=True, wav=wav, **options)
        out = work / f"clip_{name}.mp4"
        try:
            render.render(mez, plan, words, out, work / "wq", has_video=True, has_audio=True)
            qc = render.quality_check(out, expected_duration=plan.output_duration, aspect="9:16",
                                      loudness_target=plan.loudness_lufs, expected_fps=fps)
            ok = qc["passed"]
            line = f"render {name}: {'OK' if ok else 'QC FAILED'} fps={qc.get('probe', {}).get('fps')}"
            if fps > 60:
                copy = ffmpeg_tools.limit_frame_rate(out, work / f"clip_{name}_60.mp4", 60.0)
                copy_fps = ffmpeg_tools.probe(copy).fps or 0
                ok = ok and abs(copy_fps - 60) < 0.5
                line += f" upload copy={copy_fps:.2f} fps"
            print(line + f" notes={[n for n in plan.notes if 'waveform' in n or 'tidied' in n]}")
            failed += 0 if ok else 1
        except Exception:  # noqa: BLE001 - report everything
            failed += 1
            print(f"render {name}: FAILED")
            traceback.print_exc(limit=3)
    plan = render.plan_edits(1.0, 9.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False, framing="auto",
                             fps=60.0)
    out = work / "clip_square.mp4"
    try:
        decisions = render.render(square_mez, plan, [], out, work / "wq", has_video=True, has_audio=True)
        qc = render.quality_check(out, expected_duration=plan.output_duration, aspect="9:16",
                                  loudness_target=plan.loudness_lufs, expected_fps=60.0)
        widened = any("4:5" in n for n in decisions["notes"])
        ok = qc["passed"] and widened
        print(f"render square: {'OK' if ok else 'FAILED'} widened={widened}")
        failed += 0 if ok else 1
    except Exception:  # noqa: BLE001 - report everything
        failed += 1
        print("render square: FAILED")
        traceback.print_exc(limit=3)
    return failed


def stage3_check(work: Path, mez: Path, words: list[dict], silences: list) -> int:
    """CLIPFORGE 2.0 visual editing with the shipped FFmpeg: eased zooms (if this FFmpeg evaluates
    `perspective` per frame — reported, the app skips them otherwise), a B-roll cutaway with word-pop
    captions, and a split-screen layout with highlighter captions. Returns the number of failures."""
    from clipforge.media import render
    from clipforge.visual import motion

    failed = 0
    supported = motion.eased_zoom_supported()
    print(f"render motion: per-frame zoom {'supported' if supported else 'NOT supported (the app skips motion effects)'}")
    broll = work / "broll.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=1280x720:r=30:d=4",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(broll)], check=True)
    cases = {
        "visual": {"caption_style": "word_pop",
                   "motion": [{"kind": "push_in", "start": 0.0, "end": 2.5, "scale": 1.06, "attack_s": 2.5,
                               "reason": "hook"},
                              {"kind": "punch_in", "start": 12.0, "end": 14.0, "scale": 1.12, "attack_s": 0.18,
                               "release_s": 0.35, "reason": "payoff"}] if supported else [],
                   "broll": [{"start": 5.0, "end": 7.5, "library_item_id": "check", "path": str(broll), "title": "red"}]},
        "split": {"caption_style": "highlight",
                  "layout": {"kind": "split", "top": {"x": 0, "y": 72, "w": 640, "h": 568},
                             "bottom": {"x": 640, "y": 72, "w": 640, "h": 568}, "coverage": 1.0, "reason": "check"}},
    }
    for name, extra in cases.items():
        plan = render.plan_edits(2.0, 22.0, silences, words, aspect="9:16", caption_style=extra["caption_style"],
                                 burn_captions=True, punch_in=True)
        plan.motion, plan.broll, plan.layout = extra.get("motion", []), extra.get("broll", []), extra.get("layout")
        out = work / f"clip_{name}.mp4"
        try:
            decisions = render.render(mez, plan, words, out, work / "w3", has_video=True, has_audio=True)
            qc = render.quality_check(out, expected_duration=plan.output_duration, aspect="9:16",
                                      loudness_target=plan.loudness_lufs)
            ok = qc["passed"]
            print(f"render {name}: {'OK' if ok else 'QC FAILED'} motion={len(decisions['motion'])} "
                  f"broll={len(decisions['broll'])} layout={(decisions['layout'] or {}).get('kind')} "
                  f"duration={qc.get('probe', {}).get('duration_s')}")
            failed += 0 if ok else 1
        except Exception:  # noqa: BLE001 - report everything
            failed += 1
            print(f"render {name}: FAILED")
            traceback.print_exc(limit=3)
    return failed


def live_check(work: Path, src: Path) -> str:
    """OBS -> app over SRT with a passphrase, with the shipped FFmpeg on both ends (reported, not fatal)."""
    import re
    import socket
    import time

    from clipforge.media import live

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    secret = "abcdefghijklmnopqrstuvwxyz012345"
    out = work / "live"
    out.mkdir(exist_ok=True)
    listener = subprocess.Popen(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "warning", "-i",
                                 live.srt_listen_url(port, secret), "-map", "0:v:0?", "-map", "0:a:0?",
                                 "-c", "copy", "-f", "segment", "-segment_time", "4", "-reset_timestamps", "1",
                                 "-segment_format", "mpegts", str(out / "seg_%06d.ts")],
                                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    time.sleep(2)
    push = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-re", "-t", "10", "-i", str(src),
                           "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", "-f", "mpegts",
                           re.sub(r"^srt://[^:/]+:", "srt://127.0.0.1:", live.srt_publish_url(port, secret))],
                          capture_output=True, text=True, timeout=90, check=False)
    time.sleep(3)
    listener.terminate()
    try:
        _, err = listener.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        listener.kill()
        _, err = listener.communicate()
    segments = sorted(out.glob("seg_*.ts"))
    ok = push.returncode == 0 and segments and sum(p.stat().st_size for p in segments) > 10_000
    detail = f"push exit {push.returncode}, {len(segments)} segment(s), listener exit {listener.returncode}"
    tail = (push.stderr.strip().splitlines() or [""])[-1][:160] + " | " + (err.decode(errors="replace").strip().splitlines() or [""])[-1][:160]
    return ("OK " if ok else "FAILED ") + detail + ("" if ok else f" ({tail})")


if __name__ == "__main__":
    sys.exit(main())
