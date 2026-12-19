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
    failed += colour_check(work)
    failed += stabilize_check(work)
    failed += finishing_check(work)
    failed += qc_check(work)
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


def colour_check(work: Path) -> int:
    """0.8.1 standard colour with the shipped FFmpeg: an HLG video (made here from a standard one, mastered
    as ITU-R BT.2408 asks) becomes a BT.709 edit copy that looks like the standard original (SSIM, against
    the 0.8.0 way), and a 90 fps Short made from it is tagged BT.709, as is its 60 fps upload copy.
    Returns the number of failures."""
    import re

    from clipforge.media import colour, ffmpeg_tools, render

    if not colour.can_convert():
        print("colour: FAILED - this FFmpeg lacks zscale or tonemap")
        return 1
    ref, hlg = work / "colour_ref.mp4", work / "colour_hlg.mp4"
    tags_hlg = ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc", "-color_range", "tv"]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=4",
                    "-f", "lavfi", "-i", "sine=frequency=220:sample_rate=48000:duration=4",
                    "-vf", "lutyuv=y=16+(val-16)*0.55", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10",
                    "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                    "-color_range", "tv", "-c:a", "aac", "-shortest", str(ref)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(ref), "-vf",
                    ("zscale=tin=bt709:min=bt709:pin=bt709:rin=tv:t=linear,format=gbrpf32le,"
                     "zscale=p=bt2020:t=arib-std-b67:m=bt2020nc:r=tv:npl=203,format=yuv420p10le"),
                    "-c:v", "libx265", "-preset", "ultrafast", "-crf", "10", "-x265-params", "log-level=error",
                    *tags_hlg, "-c:a", "copy", str(hlg)], check=True)

    def ssim(a: Path) -> float:
        out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(a), "-i", str(ref), "-lavfi",
                              "[0:v][1:v]ssim", "-f", "null", "-"], capture_output=True, text=True, check=True).stderr
        return float(re.search(r"All:([0-9.]+)", out).group(1))

    def tags(info) -> tuple:
        return info.color_primaries, info.color_transfer, info.color_space, info.color_range

    failed = 0
    report: dict = {}
    try:
        new = ffmpeg_tools.make_mezzanine(hlg, work / "colour_new.mp4", ffmpeg_tools.probe(hlg), standard_colour=True,
                                          report=report)
        ffmpeg_tools.make_mezzanine(hlg, work / "colour_old.mp4", ffmpeg_tools.probe(hlg))  # the 0.8.0 way
        s_new, s_old = ssim(work / "colour_new.mp4"), ssim(work / "colour_old.mp4")
        ok = report == {"colour": "HDR (HLG)"} and tags(new) == ("bt709", "bt709", "bt709", "tv") and s_new > s_old + 0.04
        print(f"colour hlg edit copy: {'OK' if ok else 'FAILED'} {report} SSIM vs the standard original "
              f"{s_new:.4f} (0.8.0 way {s_old:.4f}) tags={tags(new)}")
        failed += 0 if ok else 1
        plan = render.plan_edits(0.5, 3.5, [], [], remove_silences=False, aspect="9:16", burn_captions=False, fps=90.0)
        plan.standard_colour = True
        out = work / "colour_short.mp4"
        decisions = render.render(work / "colour_new.mp4", plan, [], out, work / "wc", has_video=True, has_audio=True)
        short = ffmpeg_tools.probe(out)
        copy = ffmpeg_tools.probe(ffmpeg_tools.limit_frame_rate(out, work / "colour_short_60.mp4", 60.0))
        ok = tags(short) == tags(copy) == ("bt709", "bt709", "bt709", "tv") and decisions["colour"]["standard"]
        print(f"colour short: {'OK' if ok else 'FAILED'} tags={tags(short)} 60 fps upload copy={tags(copy)}")
        failed += 0 if ok else 1
    except Exception:  # noqa: BLE001 - report everything
        failed += 1
        print("colour: FAILED")
        traceback.print_exc(limit=3)
    return failed


def stabilize_check(work: Path) -> int:
    """0.8.1 steady picture with the shipped FFmpeg: it has vid.stab, a still picture shaken by hand-like
    movement is measured as shaky, and its 9:16 Short is stabilized (shake measured again on the Short,
    against the same Short unstabilized) with no black edge; a steady one is left alone. Returns the
    number of failures."""
    import numpy as np

    from clipforge.media import clipscan, ffmpeg_tools, render, stabilize

    if not stabilize.available():
        print("stabilize: FAILED - this FFmpeg lacks vid.stab (vidstabdetect, vidstabtransform)")
        return 1
    picture = "color=c=gray:s=960x540:r=30:d=4,noise=alls=100:allf=u,gblur=sigma=2,eq=contrast=8"
    windows = {"shaky": "crop=640:360:x='160+7*sin(2*PI*t*2.3)+3*sin(2*PI*t*5.1+0.5)'"
                        ":y='90+5*sin(2*PI*t*1.9+1)+3*sin(2*PI*t*4.3)'",
               "steady": "crop=640:360:160:90"}

    def shake(path: Path) -> float:
        info = ffmpeg_tools.probe(path)
        return stabilize.measure(path, start=0.0, end=info.duration_s, info=info).level

    def darkest_edge(path: Path) -> float:
        info = ffmpeg_tools.probe(path)
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "format=gray", "-f", "rawvideo", "-"],
                             capture_output=True, check=True).stdout
        frames = np.frombuffer(raw, np.uint8).reshape(-1, info.height, info.width).astype(float)[15:-15]  # no fades
        return min(float(s.mean(axis=(1, 2)).min()) for s in (frames[:, :, :3], frames[:, :, -3:], frames[:, :3, :],
                                                              frames[:, -3:, :]))

    failed = 0
    try:
        results = {}
        for name, window in windows.items():
            src = work / f"stab_{name}.mp4"
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", picture, "-f", "lavfi", "-i",
                            "sine=frequency=220:sample_rate=48000:duration=4", "-vf", f"{window},format=yuv420p",
                            "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-c:a", "aac", "-shortest",
                            str(src)], check=True)
            for on in (False, True):
                clipscan.clear_cache()
                plan = render.plan_edits(0.0, 4.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False,
                                         fade_in=False)
                plan.stabilize = on
                out = work / f"stab_{name}_{'on' if on else 'off'}.mp4"
                decisions = render.render(src, plan, [], out, work / "ws", has_video=True, has_audio=True)
                results[name, on] = (decisions["stabilize"], shake(out), darkest_edge(out))
        steady_on, shaky_on = results["steady", True][0], results["shaky", True][0]
        before, after, edge = results["shaky", False][1], results["shaky", True][1], results["shaky", True][2]
        ok = bool(shaky_on["stabilized"]) and after < 0.35 * before and edge > 60
        print(f"stabilize shaky: {'OK' if ok else 'FAILED'} shake of the Short {before:.3f}% -> {after:.3f}% "
              f"(measured {shaky_on['shake']}%, margin {shaky_on['margin_px']} px, zoom {shaky_on['zoom']}) "
              f"darkest edge {edge:.0f}")
        failed += 0 if ok else 1
        ok = steady_on["stabilized"] is False and steady_on["reason"] == "steady"
        print(f"stabilize steady: {'OK' if ok else 'FAILED'} shake {steady_on['shake']}% left as it is")
        failed += 0 if ok else 1
    except Exception:  # noqa: BLE001 - report everything
        failed += 1
        print("stabilize: FAILED")
        traceback.print_exc(limit=3)
    return failed


def _vowels(seconds: float, rate: int, rng):
    """Made-up speech for a check (this FFmpeg has no text-to-speech): a voice's pulses through vowel
    resonances that change every syllable, four syllables a second with pauses, after one second of nothing."""
    import numpy as np

    n = int(seconds * rate)
    t = np.arange(n) / rate
    pulses = np.diff(np.floor(np.cumsum((125 + 20 * np.sin(2 * np.pi * 0.7 * t)) / rate)), prepend=0.0)
    freqs = np.fft.rfftfreq(n, 1 / rate)
    source = np.fft.irfft(np.fft.rfft(pulses) / (1 + freqs / 300.0), n)
    voice, step = np.zeros(n), int(0.18 * rate)
    vowels = [(730, 1090, 2440), (270, 2290, 3010), (300, 870, 2240), (530, 1840, 2480), (570, 840, 2410)]
    for start in range(0, n, step):
        piece = source[start: start + step + 2000]
        f = np.fft.rfftfreq(len(piece), 1 / rate)
        shape = sum(gain / (1 + ((f - fc) / (bw / 2)) ** 2)
                    for fc, bw, gain in zip(vowels[rng.integers(len(vowels))], (80, 100, 150), (1.0, 0.6, 0.3)))
        voice[start: start + len(piece)] += np.fft.irfft(np.fft.rfft(piece) * shape, len(piece)) * np.hanning(len(piece))
    voice *= 0.5 * (1 - np.cos(2 * np.pi * 4.0 * t)) * ((t % 1.6) < 1.25) * (t >= 1.0)
    return (0.3 * voice / np.abs(voice).max()).astype(np.float32)


def finishing_check(work: Path) -> int:
    """0.8.1 sound and picture finishing with the shipped FFmpeg and the noise model the installer downloads:
    a dark 720p clip with hiss under its "speech" is rendered with clean speech, exact loudness and picture
    finishing on, and again with them off. On: the noise model runs and the hiss comes down against the speech
    by 10 dB or more, the de-esser and both loudness passes are used, the Short ends at the loudness target
    (within 0.5 LU, true peak at most -1 dB), and its dark, enlarged picture is brightened and sharpened.
    Returns the number of failures."""
    import wave

    import numpy as np

    from clipforge.media import ffmpeg_tools, render

    missing = sorted({"deesser", "loudnorm", "hqdn3d", "lutyuv", "unsharp"} - ffmpeg_tools.filter_names())
    if missing:
        print(f"finishing: FAILED - this FFmpeg lacks {', '.join(missing)}")
        return 1
    rate, rng = 48000, np.random.default_rng(5)
    sound = _vowels(6.0, rate, rng) + rng.normal(0, 0.02, int(6.0 * rate)).astype(np.float32)
    wav, src = work / "finish.wav", work / "finish_dark.mp4"
    with wave.open(str(wav), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())
    # The detail in the middle (a person's place), so the 9:16 Short crops it and enlarges it 2.7 times.
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0x303030:s=1280x720:r=30:d=6", "-f",
                    "lavfi", "-i", "testsrc2=s=360x640:r=30:d=6", "-i", str(wav), "-filter_complex",
                    "[0:v][1:v]overlay=(W-w)/2:(H-h)/2,lutyuv=y=16+(val-16)*0.5:u=128+(val-128)*0.5:v=128+(val-128)*0.5[v]",
                    "-map", "[v]", "-map", "2:a", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "16", "-pix_fmt",
                    "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", str(src)], check=True)

    def separation(path: Path) -> float:
        """The speech's level over the hiss alone (its first second), in dB."""
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", str(rate), "-f", "f32le",
                              "-"], capture_output=True, check=True).stdout
        audio = np.frombuffer(raw, np.float32)
        speech, hiss = audio[int(1.2 * rate): int(5.8 * rate)], audio[int(0.1 * rate): int(0.9 * rate)]
        return float(10 * np.log10(np.mean(speech ** 2) / (np.mean(hiss ** 2) + 1e-12)))

    def luma(path: Path) -> float:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "3", "-i", str(path), "-frames:v", "1", "-vf", "format=gray",
                              "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        return float(np.frombuffer(raw, np.uint8).mean())

    failed = 0
    try:
        results = {}
        for on in (False, True):
            plan = render.plan_edits(0.0, 6.0, [], [], remove_silences=False, aspect="9:16", burn_captions=False,
                                     fade_in=False)
            plan.fade_out = False
            plan.clean_speech = plan.exact_loudness = plan.finish_picture = on
            out = work / f"finish_{'on' if on else 'off'}.mp4"
            decisions = render.render(src, plan, [], out, work / "wf", has_video=True, has_audio=True)
            measured = ffmpeg_tools.measure_loudness(out)
            results[on] = (decisions, separation(out), (measured["integrated_lufs"], measured["true_peak_dbtp"]),
                           luma(out))
        decisions, apart, (lufs, peak), bright = results[True]
        sound, picture = decisions["sound"], decisions["picture"]
        cleaned = sound["clean_speech"]
        ok = (cleaned["applied"] and apart >= results[False][1] + 10 and sound["de_ess"]
              and sound["loudness"]["passes"] == 2 and abs(lufs - plan.loudness_lufs) <= 0.5 and peak <= -1.0)
        print(f"finishing sound: {'OK' if ok else 'FAILED'} speech over hiss {results[False][1]:.1f} -> {apart:.1f} dB "
              f"(noise {cleaned['snr_db']} dB under the speech, cleaned in {cleaned['seconds']} s); de-esser "
              f"{sound['de_ess']}; loudness {sound['loudness']} -> {lufs:.1f} LUFS, true peak {peak:.1f} dBFS "
              f"(off: {results[False][2][0]:.1f} LUFS)")
        failed += 0 if ok else 1
        ok = bool(picture["brightened"] and picture["sharpened"]) and bright >= results[False][3] + 20
        print(f"finishing picture: {'OK' if ok else 'FAILED'} brightened {picture['brightened']}x, sharpened "
              f"{picture['sharpened']}, grain {picture['grain']}; mean level {results[False][3]:.0f} -> {bright:.0f} "
              f"(measured in {picture['seconds']} s)")
        failed += 0 if ok else 1
    except Exception:  # noqa: BLE001 - report everything
        failed += 1
        print("finishing: FAILED")
        traceback.print_exc(limit=3)
    return failed


def qc_check(work: Path) -> int:
    """0.8.1 automatic check with the shipped FFmpeg, on a deliberately broken clip: two seconds of black in the
    middle (no one speaks over it) and captions in a style that sits low, under the apps' own text. The captions
    must be moved inside the safe area before encoding, and the black found as the video's, cut out, and the
    Short made again without it. Returns the number of failures."""
    from clipforge.media import ffmpeg_tools, qc, render

    src = work / "qc_black.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=10", "-f", "lavfi",
                    "-i", "sine=f=220:r=48000:d=10", "-vf", "drawbox=c=black:t=fill:enable='between(t,4,6)'",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
                    str(src)], check=True)
    words = []
    for a, b in ((0.0, 4.0), (6.0, 10.0)):
        t = a + 0.2
        while t + 0.35 < b:
            words.append({"text": "something", "start": round(t, 2), "end": round(t + 0.3, 2)})
            t += 0.45
    out = work / "qc_clip.mp4"

    def make(edit, crop=None, target=out):
        made = render.render(src, edit, words, target, work / "wq", has_video=True, has_audio=True, crop_path=crop)
        return made, render.quality_check(target, expected_duration=edit.output_duration, aspect="9:16",
                                          loudness_target=edit.loudness_lufs, expected_fps=edit.fps)

    failed = 0
    try:
        plan = render.plan_edits(0.0, 10.0, [], words, remove_silences=False, aspect="9:16", burn_captions=True,
                                 caption_style="clean_lower", fade_in=False)
        plan.fade_out, plan.auto_qc = False, True
        decisions, quality = make(plan)
        captions = decisions["captions_check"] or {}
        ok = bool(captions.get("checked") and captions.get("moved") and captions.get("after") == {})
        print(f"qc captions: {'OK' if ok else 'FAILED'} outside {captions.get('outside')} -> moved "
              f"{captions.get('moved')}, after {captions.get('after')} ({captions.get('seconds')} s)")
        failed += 0 if ok else 1
        new_plan, decisions, quality, _path = qc.run(plan, decisions, quality, short=out, mezzanine=src, words=words,
                                                     look=None, has_video=True, make=make)
        record = quality.get("auto_qc", {})
        found = [(p["kind"], p["in_video"], p["fix"]) for p in record.get("problems", [])]
        black = ffmpeg_tools.detect_black_and_freeze(out, new_plan.output_duration)["black_s"]
        ok = (found == [("black", True, "cut")] and record.get("kept") == "new" and record.get("after") == []
              and abs(new_plan.output_duration - 8.0) < 0.2 and black == 0)
        print(f"qc broken clip: {'OK' if ok else 'FAILED'} found {found}, kept {record.get('kept')}, "
              f"{plan.output_duration:.1f} -> {new_plan.output_duration:.1f} s, black after {black} s "
              f"(checked in {record.get('seconds')} + {record.get('seconds_after')} s)")
        failed += 0 if ok else 1
    except Exception:  # noqa: BLE001 - report everything
        failed += 1
        print("qc: FAILED")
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
