"""Makes the pictures of the templates (0.8.5): a drawn speaker (scripts/template_host.html, nobody real) talks, and the app
itself edits that video with every template. What the card shows is therefore the whole edit: layout, cuts, zooms, colours,
captions, scenes, sound.

    host:     backend/.venv/bin/python scripts/make_template_previews.py host FOLDER
    render:   backend/.venv/bin/python scripts/make_template_previews.py render FOLDER http://127.0.0.1:8000 [template ...]

``render`` needs a running app (API and worker) in local mode, empty or not; it adds two videos and one clip per template.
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
FPS = 30
#: What is said: numbers, a list, a question, a surprise, so that every template has something to show.
SOLO = [("a", "This one mistake cost me five thousand dollars!"), ("a", "Number one, I never checked the price."), ("a", "Number two, I trusted the wrong app."),
        ("a", "Unbelievable, right?"), ("a", "Now I check everything twice, and my sales doubled in ten days.")]
DUO = [("b", "So how did you grow so fast?"), ("a", "I stopped guessing, and I asked my customers."), ("b", "Really? Just that?"),
       ("a", "Just that. Sales doubled in ten days."), ("b", "That is unbelievable!")]
VOICES = {"a": "am_michael", "b": "af_heart"}


def host(folder: Path) -> None:
    import numpy as np

    from clipforge.speech import tts

    folder.mkdir(parents=True, exist_ok=True)
    page = (Path(__file__).parent / "template_host.html").as_uri()
    for name, lines in (("solo", SOLO), ("duo", DUO)):
        voices = {k: next(v for v in tts.VOICES.values() if v.name == key) for k, key in VOICES.items()}
        sound, who, rate = [np.zeros(4800, np.float32)], [], 24000
        for speaker, text in lines:
            audio, rate = tts.speak(text, voices[speaker])
            start = sum(map(len, sound))
            sound += [np.asarray(audio, np.float32), np.zeros(int(rate * 0.28), np.float32)]
            who.append((start / rate, (start + len(audio)) / rate, speaker))
        audio = np.concatenate(sound)
        seconds = len(audio) / rate
        n = int(seconds * FPS)
        step = rate / FPS
        loud = np.array([np.sqrt(np.mean(audio[int(i * step):int((i + 1) * step)] ** 2) + 1e-9) for i in range(n)])
        loud = np.clip(loud / np.percentile(loud, 95), 0, 1)
        loud = np.convolve(loud, [0.25, 0.5, 0.25], "same")
        frames = [[i / FPS, round(float(loud[i]), 3), next((w for a, b, w in who if a - 0.05 <= i / FPS <= b + 0.1), "")] for i in range(n)]
        (folder / f"{name}.wav").write_bytes(tts.wav(audio, rate))
        (folder / f"{name}.json").write_text(json.dumps(frames))
        script = folder / f"{name}.js"
        script.write_text("""const {chromium}=require('playwright'),fs=require('fs'),cp=require('child_process');
const [page,frames,out,duo]=process.argv.slice(2);(async()=>{const all=JSON.parse(fs.readFileSync(frames)),parts=4,b=await chromium.launch();
fs.mkdirSync(out,{recursive:true});await Promise.all([...Array(parts).keys()].map(async k=>{const p=await b.newPage({viewport:{width:1920,height:1080}});await p.goto(page);
for(let i=k;i<all.length;i+=parts){const [t,a,w]=all[i];await p.evaluate(([t,a,w,d])=>frame(t,a,w,d),[t,a,w,duo==='duo']);await p.screenshot({path:`${out}/${String(i).padStart(5,'0')}.jpg`,type:'jpeg',quality:95})}}));await b.close()})()""")
        subprocess.run(["node", str(script), page, str(folder / f"{name}.json"), str(folder / name), name], check=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(folder / name / "%05d.jpg"), "-i", str(folder / f"{name}.wav"),
                        "-c:v", "libx264", "-crf", "14", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-shortest", str(folder / f"template-{name}.mp4")], check=True)
        print(name, f"{seconds:.1f} s")


def render(folder: Path, base: str, only: list[str]) -> None:
    import httpx

    from clipforge import templates

    c = httpx.Client(base_url=base.rstrip("/") + "/api", timeout=300)
    c.headers["X-CSRF-Token"] = c.get("/auth/me").json()["csrf_token"]
    OUT.mkdir(parents=True, exist_ok=True)
    known = folder / "projects.json"
    projects = json.loads(known.read_text()) if known.exists() else {}
    for name in ("solo", "duo"):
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
    for key, t in templates.PRESETS.items():
        if only and key not in only:
            continue
        name = "duo" if t.layout == "split" or t.category == "podcast" else "solo"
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
    if what == "host":
        host(where)
    elif what == "render":
        render(where, sys.argv[3], sys.argv[4:])
    else:
        print(fetch(where, sys.argv[3]), "still being made")
