"""0.10.0: the editing section through its API, as the screen uses it."""

from __future__ import annotations

import base64
import subprocess
import uuid

import cv2
import numpy as np
import pytest

import clipforge.handlers  # noqa: F401 - registers the jobs
from clipforge.db.base import session_scope
from clipforge.db.models import MediaAsset
from clipforge.jobs.worker import Worker
from clipforge.services import editor, editor_tools
from clipforge.storage import get_storage


def _store(path, kind="upload", **info) -> str:
    key = f"uploads/test/{uuid.uuid4().hex}{path.suffix}"
    size = get_storage().put_file(path, key)
    with session_scope() as db:
        row = MediaAsset(kind=kind, storage_key=key, mime={".mp4": "video/mp4", ".png": "image/png", ".wav": "audio/wav", ".webm": "video/webm"}[path.suffix], size_bytes=size, info={"filename": path.name, **info})
        db.add(row)
        db.flush()
        return str(row.id)


@pytest.fixture
def video(tmp_path) -> str:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-f", "lavfi", "-i", "sine=440:d=3", "-af", "volume='if(between(t,1,2),0,1)':eval=frame", "-pix_fmt", "yuv420p", "-c:v", "libx264", "-c:a", "aac", str(tmp_path / "holiday film.mp4")], check=True)
    return _store(tmp_path / "holiday film.mp4")


@pytest.fixture
def photo(tmp_path) -> str:
    im = np.zeros((600, 900, 3), np.uint8)
    im[:] = (60, 90, 40)
    cv2.circle(im, (450, 300), 120, (40, 60, 220), -1)
    cv2.imwrite(str(tmp_path / "photo.png"), im)
    return _store(tmp_path / "photo.png")


def _im(data: str) -> np.ndarray:
    return cv2.imdecode(np.frombuffer(base64.b64decode(data.split(",")[1]), np.uint8), cv2.IMREAD_UNCHANGED)


def _work(client, answer) -> dict:
    Worker(["default"], worker_id=f"ed-{uuid.uuid4().hex[:4]}").run(max_jobs=1)
    job = client.get(f"/api/jobs/{answer.json()['job_id']}").json()
    assert job["status"] == "completed", job["error"]
    return job["result"]


def test_everything_to_choose_from(owner_client):
    o = owner_client.get("/api/editor/options").json()
    assert len(o["effects"]) >= 30 and len(o["transitions"]) >= 25 and len(o["designs"]) >= 25 and len(o["fonts"]) >= 40 and len(o["looks"]) >= 20
    for d in o["designs"][:2]:
        for shape in ("tall", "wide"):
            r = owner_client.get(f"/api/editor/designs/{d['key']}/{shape}.jpg")
            assert r.status_code == 200 and cv2.imdecode(np.frombuffer(r.content, np.uint8), 1).shape[:2] == ((480, 270) if shape == "tall" else (270, 480))
    for kind in ("icons", "backgrounds", "sounds"):
        assert owner_client.get(f"/api/editor/files/{o[kind][0]['asset']}/play").status_code == 200
    assert owner_client.get("/api/editor/files/icon:..%2F..%2Fconfig/play").status_code == 404
    assert owner_client.get("/api/editor/designs/nothing/tall.jpg").status_code == 404


def test_a_video_from_the_first_click_to_the_file(owner_client, video):
    p = owner_client.post("/api/editor/projects", json={"kind": "video", "asset": video}).json()
    assert p["title"] == "holiday film" and (p["width"], p["height"]) == (640, 360) and p["duration"] == pytest.approx(3, abs=0.1)
    doc = p["doc"]
    doc["tracks"][2]["items"].append({"id": "words", "type": "text", "text": "Hello", "start": 0, "duration": 1, "size": 0.2})
    saved = owner_client.put(f"/api/editor/projects/{p['id']}", json={"doc": doc, "revision": p["revision"], "title": "My film"})
    assert saved.status_code == 200 and saved.json()["title"] == "My film"
    late = owner_client.put(f"/api/editor/projects/{p['id']}", json={"doc": doc, "revision": p["revision"]})
    assert late.status_code == 409 and late.json()["error"]["code"] == "changed"

    at = f"/api/editor/projects/{p['id']}"
    shot = owner_client.post(f"{at}/frame", json={"doc": doc, "t": 0.5, "width": 320}).json()
    assert _im(shot["image"]).shape[:2] == (180, 320) and shot["boxes"]["words"][:2] == [0.5, 0.5]
    bare = owner_client.post(f"{at}/frame", json={"doc": doc, "t": 0.5, "width": 320, "without": ["words"]}).json()
    assert "words" not in bare["boxes"] and np.abs(_im(bare["image"]).astype(float) - _im(shot["image"])).max() > 60
    alone = owner_client.post(f"{at}/item", json={"doc": doc, "item": "words", "width": 320}).json()
    im = _im(alone["image"])
    assert im.shape[2] == 4 and im[0, 0, 3] == 0 and im[..., 3].max() == 255 and alone["w"] < 0.9

    made = _work(owner_client, owner_client.post(f"{at}/export", json={"quality": "draft", "start": 0, "end": 1.5}))
    assert made["duration"] == pytest.approx(1.5, abs=0.05)
    r = owner_client.get(made["url"], params={"download": True})
    assert r.status_code == 200 and "My%20film.mp4" in r.headers["content-disposition"] or "My film.mp4" in r.headers["content-disposition"]
    assert owner_client.get(at).json()["result_url"] == made["url"]


def test_versions_and_copies(owner_client):
    p = owner_client.post("/api/editor/projects", json={"kind": "picture", "w": 800, "h": 800}).json()
    at = f"/api/editor/projects/{p['id']}"
    doc = p["doc"]
    doc["tracks"][0]["items"] = [{"id": f"s{n}", "type": "shape", "shape": "rect"} for n in range(6)]
    owner_client.put(at, json={"doc": doc})
    doc["tracks"][0]["items"] = doc["tracks"][0]["items"][:1]
    owner_client.put(at, json={"doc": doc})  # most of it deleted at once: kept
    versions = owner_client.get(f"{at}/versions").json()["versions"]
    assert [v["items"] for v in versions] == [6, 0]
    assert len(owner_client.post(f"{at}/versions/{versions[0]['id']}").json()["doc"]["tracks"][0]["items"]) == 6
    copy = owner_client.post(f"{at}/copy").json()
    assert copy["title"].endswith("(copy)") and len(owner_client.get("/api/editor/projects").json()["projects"]) == 2
    assert owner_client.delete(at).status_code == 200 and owner_client.get(at).status_code == 404
    assert owner_client.get(f"/api/editor/projects/{copy['id']}").status_code == 200


def test_a_picture_with_a_design_and_good_colours(owner_client, photo):
    p = owner_client.post("/api/editor/projects", json={"kind": "picture", "asset": photo}).json()
    assert (p["width"], p["height"]) == (900, 600)
    at = f"/api/editor/projects/{p['id']}"
    made = owner_client.post("/api/editor/design", json={"key": "impact", "headline": "The *best* day", "photos": [photo]}).json()["doc"]
    texts = [i["text"] for t in made["tracks"] for i in t["items"] if i["type"] == "text"]
    assert any("best" in t for t in texts) and photo in {i.get("asset") for t in made["tracks"] for i in t["items"]}
    it = p["doc"]["tracks"][0]["items"][0]["id"]
    advice = owner_client.post(f"{at}/suggest", json={"doc": p["doc"], "item": it}).json()
    assert advice["colour"] and advice["why"]
    main = owner_client.get(f"/api/editor/files/{photo}/colours").json()
    assert len(main["colours"]) == 6 and main["accent"].startswith("#")
    owner_client.put(at, json={"doc": made})
    for ending in ("jpg", "png", "webp"):
        out = owner_client.post(f"{at}/export", json={"ending": ending}).json()
        got = cv2.imdecode(np.frombuffer(owner_client.get(out["url"]).content, np.uint8), 1)
        assert got.shape == (1920, 1080, 3) and out["filename"].endswith(ending)
    table = owner_client.post("/api/editor/colour", json={"exposure": 30})
    assert table.headers["content-type"] == "image/png" and cv2.imdecode(np.frombuffer(table.content, np.uint8), 1).shape == (33, 33 * 33, 3)


def test_files_on_the_timeline(owner_client, video, photo):
    info = owner_client.get(f"/api/editor/files/{video}/about").json()
    assert (info["type"], info["width"], info["has_audio"], info["ready"]) == ("video", 640, True, True)
    assert owner_client.get(f"/api/editor/files/{photo}/about").json()["type"] == "image"
    peaks = owner_client.get(f"/api/editor/files/{video}/peaks").json()
    loud, quiet = peaks["peaks"][10:40], peaks["peaks"][55:95]
    assert len(peaks["peaks"]) == pytest.approx(150, abs=5) and min(loud) > 60 and max(quiet) < 5
    strip = owner_client.get(f"/api/editor/files/{video}/strip", params={"start": 0, "end": 3, "count": 5})
    assert cv2.imdecode(np.frombuffer(strip.content, np.uint8), 1).shape == (72, 640, 3)
    ((a, b),) = owner_client.get(f"/api/editor/files/{video}/pauses", params={"start": 0, "end": 3}).json()["pauses"]
    assert a == pytest.approx(1.08, abs=0.1) and b == pytest.approx(1.92, abs=0.1)
    part = owner_client.get(f"/api/editor/files/{video}/play", headers={"range": "bytes=0-99"})
    assert part.status_code == 206 and len(part.content) == 100
    job = owner_client.post(f"/api/editor/files/{video}/light")
    assert _work(owner_client, job)["ready"] and editor.playable(video) != editor.file_of(video)
    assert {f["asset"] for f in owner_client.get("/api/editor/media").json()["files"]} == {video, photo}


def test_a_file_of_a_project_that_is_gone_is_said_plainly(owner_client):
    gone = str(uuid.uuid4())
    assert owner_client.get(f"/api/editor/files/{gone}/about").status_code == 404
    p = owner_client.post("/api/editor/projects", json={"kind": "picture"}).json()
    p["doc"]["tracks"][0]["items"].append({"type": "image", "asset": gone})
    r = owner_client.post(f"/api/editor/projects/{p['id']}/frame", json={"doc": p["doc"]})
    assert r.status_code == 404 and "isn't there any more" in r.json()["error"]["message"]


def test_something_follows_what_moves(tmp_path):
    rng = np.random.default_rng(3)
    thing = cv2.resize(rng.integers(0, 255, (8, 8, 3)).astype(np.uint8), (48, 48), interpolation=cv2.INTER_NEAREST)
    ground = (cv2.GaussianBlur(rng.integers(0, 255, (360, 640, 3)).astype(np.uint8), (0, 0), 4) * 0.4).astype(np.uint8)
    out = cv2.VideoWriter(str(tmp_path / "w.avi"), cv2.VideoWriter_fourcc(*"MJPG"), 30, (640, 360))
    for n in range(90):
        f = ground.copy()
        f[100 + n:148 + n, 200 + 2 * n:248 + 2 * n] = thing
        out.write(f)
    out.release()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp_path / "w.avi"), "-pix_fmt", "yuv420p", str(tmp_path / "w.mp4")], check=True)
    # upright project, the wide video fills it: only its middle shows; it begins at second 1 of the timeline and runs at double speed
    doc = {"kind": "video", "w": 360, "h": 360, "fps": 30, "tracks": [{"type": "visual", "items": [{"id": "v", "type": "video", "asset": _store(tmp_path / "w.mp4"), "start": 1, "duration": 1.4, "speed": 2}]},
                                                                      {"type": "visual", "items": [{"id": "t", "type": "text", "text": "!", "start": 0, "duration": 3, "x": 0.5, "y": 0.1}]}]}
    got = editor_tools.follow(doc, "v", "t", 1.0, ((200 - 140) / 360, 100 / 360, 48 / 360, 48 / 360))
    assert got["whole"]
    xs, ys = got["keyframes"]["x"], got["keyframes"]["y"]
    assert len(xs) < 12  # straight on: few keyframes say it
    end = xs[-1]
    n = (end["t"] - 1.0) * 2 * 30
    assert end["v"] == pytest.approx(0.5 + 2 * n / 360, abs=0.02) and ys[-1]["v"] == pytest.approx(0.1 + n / 360, abs=0.02)


def test_the_thumbnail_button(owner_client, tmp_path):
    from tests.test_publishing import _make_package
    from tests.test_v0100_covers import _clip_of

    clip = _clip_of(_make_package(tmp_path, "youtube"))
    at = f"/api/editor/clips/{clip}/thumbnail"
    assert owner_client.get(at).json()["tall"] is None
    auto = _work(owner_client, owner_client.post(at, json={}))
    assert auto["designs"]
    mine = _work(owner_client, owner_client.post(at, json={"design": "news", "headline": "Read *this* first"}))
    now = owner_client.get(at).json()
    assert (now["design"], now["headline"], now["by_hand"]) == ("news", "Read *this* first", True) and now["tall"]["url"] == mine["tall"]["url"]
    p = owner_client.get(f"/api/editor/projects/{now['tall']['studio_id']}").json()
    assert p["cover"] == "tall" and p["doc"]["kind"] == "picture"


def test_a_clip_goes_on_in_the_editor(owner_client, tmp_path):
    from tests.test_publishing import _make_package
    from tests.test_v0100_covers import _clip_of

    p = owner_client.post("/api/editor/projects", json={"clip_id": str(_clip_of(_make_package(tmp_path, "youtube")))}).json()
    assert p["kind"] == "video" and p["duration"] == pytest.approx(2, abs=0.1) and p["doc"]["tracks"][0]["items"][0]["type"] == "video"


def test_only_editors_change_things(owner_client):
    for path in ("/api/editor/projects", "/api/editor/design"):
        assert owner_client.post(path, json={"key": "impact"}, headers={"x-csrf-token": "wrong"}).status_code == 403


def _table(path, *, swap: bool) -> bytes:
    """A small .cube look: nothing changes, or red and blue change places."""
    n = [0, 1]
    rows = [f"{b if swap else r} {g} {r if swap else b}" for b in n for g in n for r in n]
    path.write_text('TITLE "x"\nLUT_3D_SIZE 2\n' + "\n".join(rows) + "\n")
    return path.read_bytes()


def test_a_bought_look_is_added_and_colours_the_picture(owner_client, photo, tmp_path):
    bad = owner_client.post("/api/chat/upload", files={"file": ("broken.cube", b"LUT_3D_SIZE 2\n0 0 0\n", "text/plain")})
    assert bad.status_code == 400 and ".cube" in bad.json()["error"]["message"]
    look = owner_client.post("/api/chat/upload", files={"file": ("swap.cube", _table(tmp_path / "swap.cube", swap=True), "text/plain")}).json()["asset_id"]
    p = owner_client.post("/api/editor/projects", json={"kind": "picture", "asset": photo}).json()
    at = f"/api/editor/projects/{p['id']}/frame"
    before = _im(owner_client.post(at, json={"doc": p["doc"], "width": 900}).json()["image"])[300, 450]
    p["doc"]["tracks"][0]["items"][0]["colour"] = {"lut": look, "lut_strength": 100}
    after = _im(owner_client.post(at, json={"doc": p["doc"], "width": 900}).json()["image"])[300, 450]
    assert before[2] - before[0] > 100 and after[0] - after[2] > 100  # the red dot is blue now


def test_a_project_without_a_picture_shows_its_first_file_in_the_list(owner_client, video):
    p = owner_client.post("/api/editor/projects", json={"kind": "video", "asset": video}).json()
    listed = next(x for x in owner_client.get("/api/editor/projects").json()["projects"] if x["id"] == p["id"])
    assert listed["poster"] == {"asset": video, "type": "video", "t": 0.5} or listed["preview_url"]


def test_the_shape_of_a_mask_over_a_video(owner_client, video):
    p = owner_client.post("/api/editor/projects", json={"kind": "video", "asset": video}).json()
    it = p["doc"]["tracks"][0]["items"][0]
    at = f"/api/editor/projects/{p['id']}/item"
    assert owner_client.post(at, json={"doc": p["doc"], "item": it["id"]}).json()["image"] is None
    it["mask"] = {"shape": "ellipse", "x": 0.5, "y": 0.5, "w": 0.4, "h": 0.4, "feather": 0}
    got = owner_client.post(at, json={"doc": p["doc"], "item": it["id"]}).json()
    im = _im(got["image"])
    assert got["mask"] and im[im.shape[0] // 2, im.shape[1] // 2, 3] == 255 and im[2, 2, 3] == 0
    assert owner_client.post(at, json={"doc": p["doc"], "item": "gone"}).status_code == 404


@pytest.mark.parametrize(("make", "says", "better"), [
    (lambda im: im * 0.3, "dark", lambda a, b: b.mean() > a.mean() * 1.15),
    (lambda im: im * 0.35 + 150, "bright", lambda a, b: b.mean() < a.mean()),
    (lambda im: im * 0.3 + 90, "flat", lambda a, b: b.std() > a.std() * 1.1),
    (lambda im: im * np.array([1.12, 1.0, 0.8]), "orange", lambda a, b: b[..., 0].mean() - b[..., 2].mean() < (a[..., 0].mean() - a[..., 2].mean()) * 0.85),
])
def test_make_it_look_good_corrects_what_is_wrong(make, says, better):
    from clipforge.studio import colour

    rng = np.random.default_rng(1)
    plain = cv2.resize(rng.integers(20, 235, (12, 16, 1)).astype(np.uint8), (640, 480), interpolation=cv2.INTER_CUBIC)
    im = np.clip(make(np.dstack([plain] * 3).astype(np.float32)), 0, 255).astype(np.uint8)
    settings, why = colour.suggest(im)
    assert any(says in w for w in why), why
    assert better(im.astype(float), colour.apply_table(im, colour.table(colour.clean(settings))).astype(float))


def test_make_it_look_good_lifts_a_face_out_of_the_shadow():
    from clipforge.studio import colour

    im = np.full((480, 640, 3), 150, np.uint8)
    im[100:300, 200:400] = (60, 42, 34)
    settings, why = colour.suggest(im, [(200 / 640, 100 / 480, 400 / 640, 300 / 480)])
    assert settings["shadows"] >= 30 and "face" in why[0]
    assert colour.apply_table(im, colour.table(colour.clean(settings)))[200, 300].mean() > 45 * 1.1


def test_a_short_that_is_only_cut_again_gets_nothing_on_top():
    from clipforge.services import app_settings as a

    for name, model in (("clips", a.ClipSettings), ("shorts", a.ShortsSettings), ("visual", a.VisualSettings)):
        done = model().model_copy(update=a.AS_IT_IS[name])
        assert set(a.AS_IT_IS[name]) <= set(model.model_fields), name
        model.model_validate(done.model_dump())  # every value is one the setting knows
