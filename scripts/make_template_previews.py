"""Makes the pictures of the templates (0.8.7): people who do not exist, made by open image and video models, talk, and the
app itself edits that video with every template. What the card shows is therefore the whole edit: layout, cuts, zooms,
colours, captions, scenes, sound. Who is where, what is said and which template shows whom: scripts/template_people.json.

    still:    scripts/make_template_previews.py still FOLDER [scene ...]        a picture of each person (RealVisXL V5 Lightning)
    move:     scripts/make_template_previews.py move FOLDER [scene ...]         the picture talks (Wan 2.2 TI2V 5B Turbo)
    host:     scripts/make_template_previews.py host FOLDER [scene ...]         the voice, and the talking picture as long as the voice
    render:   scripts/make_template_previews.py render FOLDER http://127.0.0.1:8000 [template ...]
    fetch:    scripts/make_template_previews.py fetch FOLDER http://127.0.0.1:8000

(with backend/.venv/bin/python). ``still`` and ``move`` need FOLDER/sd (the program of stable-diffusion.cpp) and the models
in FOLDER/models, see MODELS; without a graphics card a scene takes about a quarter of an hour. ``render`` needs a running
app (API and worker) in local mode, empty or not; it adds one video per scene and one clip per template.
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
OUT = ROOT / "frontend" / "public" / "template-previews"
PEOPLE = json.loads((Path(__file__).parent / "template_people.json").read_text())
FPS = 30
#: File in FOLDER/models -> where it is from.
MODELS = {"realvis.safetensors": "SG161222/RealVisXL_V5.0_Lightning (RealVisXL_V5.0_Lightning_fp16.safetensors)",
          "taesdxl.safetensors": "madebyollin/taesdxl (diffusion_pytorch_model.safetensors)",
          "wan5b.gguf": "hum-ma/Wan2.2-TI2V-5B-Turbo-GGUF (Wan2_2-TI2V-5B-Turbo-Q8_0.gguf)",
          "umt5.gguf": "city96/umt5-xxl-encoder-gguf (umt5-xxl-encoder-Q5_K_M.gguf)",
          "taew2_2.safetensors": "lightx2v/Autoencoders (taew2_2.safetensors)"}
WIDE, TALL, MOVING = 1088, 640, 49


def _sd(folder: Path, log: str, *args) -> None:
    with open(folder / f"{log}.log", "w") as out:
        subprocess.run([str(folder.resolve() / "sd"), *map(str, args)], cwd=folder, check=True, stdout=out, stderr=out)


def still(folder: Path, only: list[str]) -> None:
    (folder / "still").mkdir(parents=True, exist_ok=True)
    for name in only or PEOPLE["scenes"]:
        s = PEOPLE["scenes"][name]
        _sd(folder, f"still-{name}", "-m", "models/realvis.safetensors", "--taesd", "models/taesdxl.safetensors", "-p", f"{s['look']}, {PEOPLE['still_end']}",
            "-n", PEOPLE["never"], "-W", WIDE, "-H", TALL, "--steps", 5, "--cfg-scale", 1.0, "--sampling-method", "dpm++2m", "--scheduler", "karras",
            "-s", s["seed"], "--diffusion-fa", "--diffusion-conv-direct", "-o", f"still/{name}.png")
        print(name, "still", flush=True)


def move(folder: Path, only: list[str]) -> None:
    (folder / "vid").mkdir(parents=True, exist_ok=True)
    for name in only or PEOPLE["scenes"]:
        s = PEOPLE["scenes"][name]
        _sd(folder, f"move-{name}", "-M", "vid_gen", "--diffusion-model", "models/wan5b.gguf", "--tae", "models/taew2_2.safetensors", "--t5xxl", "models/umt5.gguf",
            "-p", f"{s['move']}, {PEOPLE['move_end']}", "--cfg-scale", 1.0, "--sampling-method", "euler", "--steps", 4, "--flow-shift", 5.0,
            "-W", WIDE, "-H", TALL, "--video-frames", MOVING, "--fps", 24, "--diffusion-fa", "-i", f"still/{name}.png", "-s", s["seed"], "-o", f"vid/{name}.avi")
        print(name, "moves", flush=True)


def host(folder: Path, only: list[str]) -> None:
    """The voice of every scene, and its picture going forwards and backwards (no jump) for as long as the voice."""
    import numpy as np

    from clipforge.speech import tts

    for name in only or PEOPLE["scenes"]:
        s = PEOPLE["scenes"][name]
        voices = {k: next(v for v in tts.VOICES.values() if v.name == s[key]) for k, key in (("a", "voice"), ("b", "voice_b")) if key in s}
        sound, rate = [np.zeros(4800, np.float32)], 24000
        for line in s["says"]:
            speaker, text = ("b", line[2:]) if line.startswith("b:") else ("a", line)
            audio, rate = tts.speak(text, voices[speaker])
            sound += [np.asarray(audio, np.float32), np.zeros(int(rate * 0.28), np.float32)]
        audio = np.concatenate(sound)
        seconds = len(audio) / rate
        (folder / f"{name}.wav").write_bytes(tts.wav(audio, rate))
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(folder / "vid" / f"{name}.avi"), "-i", str(folder / f"{name}.wav"), "-filter_complex",
                        "[0:v]trim=start_frame=1,setpts=PTS-STARTPTS,split[a][b];[b]reverse,trim=start_frame=1,setpts=PTS-STARTPTS[r];[a][r]concat=n=2:v=1,"
                        f"loop=loop=-1:size=400,setpts=N/24/TB,trim=duration={seconds:.3f},fps={FPS},scale=1920:-2:flags=lanczos,crop=1920:1080,unsharp=5:5:0.5[v]",
                        "-map", "[v]", "-map", "1:a", "-c:v", "libx264", "-crf", "15", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                        str(folder / f"template-{name}.mp4")], check=True)
        print(name, f"{seconds:.1f} s", flush=True)


def render(folder: Path, base: str, only: list[str]) -> None:
    import httpx

    from clipforge import templates

    c = httpx.Client(base_url=base.rstrip("/") + "/api", timeout=300)
    c.headers["X-CSRF-Token"] = c.get("/auth/me").json()["csrf_token"]
    OUT.mkdir(parents=True, exist_ok=True)
    known = folder / "projects.json"
    projects = json.loads(known.read_text()) if known.exists() else {}
    scene_of = {t: scene for scene, group in PEOPLE["templates"].items() for t in group}
    for name in dict.fromkeys(scene_of[t] for t in only or templates.PRESETS):
        if name in projects:
            continue
        with open(folder / f"template-{name}.mp4", "rb") as f:
            asset = c.post("/chat/upload", files={"file": (f"template-{name}.mp4", f, "video/mp4")}).json()
        talk = c.post("/chat/conversations", json={}).json()["id"]
        c.post(f"/chat/conversations/{talk}/messages", json={"text": "Make 1 short from this video", "attachments": [asset.get("asset_id") or asset.get("id")]})
        while name not in projects:
            time.sleep(3)
            mine = [p for p in c.get("/projects").json() if f"template-{name}" in (p.get("title") or "") and p.get("status") in ("ready", "done", "completed")]
            if mine:
                projects[name] = mine[0]["id"]
        known.write_text(json.dumps(projects))
    before = folder / "made.json"
    made = {c: v for c, v in json.loads(before.read_text()).items() if v[0] not in only} if only and before.exists() else {}
    asked = 0
    for key in templates.PRESETS:
        if only and key not in only:
            continue
        name = scene_of[key]
        words = c.get(f"/projects/{projects[name]}/transcript").json()["words"]
        r = c.post(f"/projects/{projects[name]}/clips", json={"start_s": max(0, words[0][0] - 0.1), "end_s": words[-1][1] + 0.3, "adjust": {"template": key}})
        if r.status_code != 200:
            print(key, r.text[:200])
            continue
        made[r.json()["clip_id"]] = (key, projects[name])
        asked += 1
    (folder / "made.json").write_text(json.dumps(made))
    print(asked, "asked for")


def fetch(folder: Path, base: str) -> int:
    """The finished ones, small: a still and a loop with its sound. Returns how many are still being made."""
    import httpx

    c, left = httpx.Client(base_url=base.rstrip("/") + "/api", timeout=300), 0
    c.headers["X-CSRF-Token"] = c.get("/auth/me").json()["csrf_token"]
    made = json.loads((folder / "made.json").read_text())
    clips = {x["id"]: x for p in {p for _, p in made.values()} for x in c.get(f"/projects/{p}").json()["clips"]}
    for clip, (key, _project) in made.items():
        x = clips.get(clip) or {}
        done = next((r for r in x.get("renders") or [] if r.get("status", "done") == "done" and r.get("aspect", "9:16") == "9:16"), None)
        if not done:
            left += x.get("status") not in ("failed", "rendered")
            print(key, x.get("status"))
            continue
        full = folder / f"{key}.mp4"
        if not full.exists():
            full.write_bytes(c.get(done["video_url"].removeprefix("/api")).content)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(full), "-vf", "scale=360:640:flags=lanczos,fps=30", "-c:v", "libx264", "-crf", "28", "-preset", "slow",
                            "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "48k", "-ac", "1", "-movflags", "+faststart", str(OUT / f"{key}.mp4")], check=True)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", "2.6", "-i", str(full), "-frames:v", "1", "-vf", "scale=360:640:flags=lanczos", str(folder / f"{key}.png")], check=True)
            from PIL import Image

            Image.open(folder / f"{key}.png").save(OUT / f"{key}.webp", quality=80, method=6)
    return left


if __name__ == "__main__":
    what, where = sys.argv[1], Path(sys.argv[2])
    if what in ("still", "move", "host"):
        {"still": still, "move": move, "host": host}[what](where, sys.argv[3:])
    elif what == "render":
        render(where, sys.argv[3], sys.argv[4:])
    else:
        print(fetch(where, sys.argv[3]), "still being made")
