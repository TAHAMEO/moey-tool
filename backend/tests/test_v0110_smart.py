"""0.11.0: the one-click tools of the editor through its API, as the screen uses them."""

from __future__ import annotations

import io
import subprocess
import uuid

import cv2
import numpy as np
import pytest

import clipforge.handlers  # noqa: F401 - registers the jobs
from clipforge.services import editor, editor_smart, editor_tools
from clipforge.studio import document
from clipforge.studio.compose import Composer

from .test_v0100_editor import _store, _work
from .test_v0110_engine import _drums, _wav, needs, scene


@pytest.fixture
def photo(tmp_path) -> str:
    cv2.imwrite(str(tmp_path / "ball.png"), scene()[0][..., ::-1])
    return _store(tmp_path / "ball.png")


@pytest.fixture
def film(tmp_path) -> str:
    """Two shots: a red ball that goes from left to right, then something blue."""
    ground, _ = scene(640, 360)
    ground[:] = cv2.GaussianBlur(ground, (0, 0), 1.5)
    ground = np.roll(ground, 0, 1)
    p = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "640x360", "-r", "30", "-i", "-", "-f", "lavfi", "-i", "sine=440:d=4", "-shortest", "-pix_fmt", "yuv420p", str(tmp_path / "film.mp4")], stdin=subprocess.PIPE)
    base = np.clip(np.full((360, 640, 3), (120, 130, 110), np.float32) + np.random.default_rng(1).normal(0, 4, (360, 640, 3)), 0, 255).astype(np.uint8)
    for n in range(120):
        if n < 90:
            im = base.copy()
            cv2.circle(im, (140 + 4 * n, 180), 55, (215, 30, 40), -1, cv2.LINE_AA)
            cv2.putText(im, "A", (122 + 4 * n, 198), cv2.FONT_HERSHEY_DUPLEX, 1.6, (255, 255, 255), 4, cv2.LINE_AA)
        else:
            im = np.full((360, 640, 3), (30, 60, 180), np.uint8)
            cv2.rectangle(im, (100, 80), (300, 280), (230, 230, 40), -1)
        p.stdin.write(im.tobytes())
    p.stdin.close()
    assert p.wait() == 0
    return _store(tmp_path / "film.mp4")


def _job(client, **body) -> dict:
    r = client.post("/api/editor/smart", json=body)
    assert r.status_code == 200, r.text
    return _work(client, r)


def _pixels(asset: str) -> np.ndarray:
    return cv2.imread(str(editor.file_of(asset)))[..., ::-1]


def test_selecting_by_hand(owner_client, photo):
    square = [[0.2, 0.2], [0.6, 0.2], [0.6, 0.6], [0.2, 0.6]]
    at = "/api/editor/select"
    one = owner_client.post(at, json={"asset": photo, "how": "lasso", "line": square}).json()
    assert one["found"] and one["share"] == pytest.approx(0.16, abs=0.005)
    two = owner_client.post(at, json={"asset": photo, "how": "lasso", "line": [[0.5, 0.2], [0.8, 0.2], [0.8, 0.6], [0.5, 0.6]], "before": one["rings"], "mode": "add"}).json()
    assert two["share"] == pytest.approx(0.24, abs=0.005) and len(two["rings"]) == 1
    less = owner_client.post(at, json={"asset": photo, "how": "lasso", "line": [[0.3, 0.3], [0.4, 0.3], [0.4, 0.4], [0.3, 0.4]], "before": one["rings"], "mode": "less"}).json()
    assert less["share"] == pytest.approx(0.15, abs=0.005) and len(less["rings"]) == 2  # with a hole
    turned = owner_client.post(at, json={"asset": photo, "how": "turn", "before": one["rings"]}).json()
    assert turned["share"] == pytest.approx(0.84, abs=0.01)
    grown = owner_client.post(at, json={"asset": photo, "how": "grow", "before": one["rings"]}).json()
    assert grown["share"] > one["share"] > owner_client.post(at, json={"asset": photo, "how": "shrink", "before": one["rings"]}).json()["share"]
    red = owner_client.post(at, json={"asset": photo, "how": "colour", "x": 0.5, "y": 0.5, "tolerance": 55}).json()
    assert 0.03 < red["share"] < 0.08
    assert owner_client.post(at, json={"asset": photo, "how": "magic"}).status_code == 400
    assert owner_client.post(at, json={"asset": str(uuid.uuid4()), "how": "colour"}).status_code == 404


@needs("erase")
def test_click_and_it_is_gone(owner_client, photo):
    rings = owner_client.post("/api/editor/select", json={"asset": photo, "how": "colour", "x": 0.5, "y": 0.5, "tolerance": 70}).json()["rings"]
    circle = [[0.5 + 0.135 * np.cos(a), 0.5 + 0.2 * np.sin(a)] for a in np.linspace(0, 6.28, 40)]
    made = _job(owner_client, what="erase", asset=photo, rings=[*rings, circle] if not rings else [circle])
    out = _pixels(made["asset"])
    assert out.shape == (600, 900, 3) and (out[..., 0].astype(int) - out[..., 1] > 90).mean() < 0.001
    painted = _job(owner_client, what="erase", asset=photo, strokes=[{"points": [[0.5, 0.5]], "size": 0.45, "soft": 0}])
    assert painted["asset"] != photo
    r = owner_client.post("/api/editor/smart", json={"what": "erase", "asset": photo})
    from clipforge.jobs.worker import Worker

    Worker(["default"], worker_id="none").run(max_jobs=1)
    job = owner_client.get(f"/api/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "failed" and "Select what should go" in str(job["error"])


@needs("cutout")
def test_cut_out_in_one_click(owner_client, photo):
    assert 0.05 < _job(owner_client, what="cutout", asset=photo)["share"] < 0.12
    p = owner_client.post("/api/editor/projects", json={"kind": "picture", "asset": photo}).json()
    p["doc"]["tracks"][0]["items"][0]["cutout"] = "object"
    p["doc"]["background"] = {"type": "colour", "colour": "#00FF00"}
    im = editor.look(str(uuid.uuid4()), p["doc"], width=900)
    assert tuple(im[10, 10]) == (0, 255, 0) and im[300, 450, 0] > 120


@needs("larger")
def test_larger_and_sharper(owner_client, photo):
    made = _job(owner_client, what="larger", asset=photo, times=2)
    assert (made["width"], made["height"]) == (1800, 1200) and _pixels(made["asset"]).shape[:2] == (1200, 1800)


def test_straighten_and_red_eyes(owner_client, tmp_path):
    flat = np.full((700, 1000, 3), (150, 190, 230), np.uint8)
    flat[420:] = (60, 110, 60)
    cv2.imwrite(str(tmp_path / "sea.png"), cv2.warpAffine(flat, cv2.getRotationMatrix2D((500, 350), -4, 1.3), (1000, 700)))
    asset = _store(tmp_path / "sea.png")
    got = owner_client.post("/api/editor/straighten", json={"asset": asset}).json()
    assert got["rotate"] == pytest.approx(-4, abs=0.4) and 1.05 < got["scale"] < 1.15
    doc = document.clean({"kind": "picture", "w": 1000, "h": 700, "background": {"colour": "#FF00FF"}, "tracks": [{"items": [{"type": "image", "asset": asset, **got}]}]})
    im = editor.look(str(uuid.uuid4()), doc, width=1000)
    assert not ((im[..., 0] > 200) & (im[..., 1] < 60)).any()  # no empty corner
    assert owner_client.post("/api/editor/red-eyes", json={"asset": asset}).json() == {"marks": [], "faces": 0}


@needs("select")
def test_one_thing_out_of_a_video(owner_client, film):
    made = _job(owner_client, what="matte", asset=film, start=0.0, end=2.9, x=140 / 640 + 0.0, y=0.62, t=0.0)
    doc = document.clean({"kind": "video", "w": 640, "h": 360, "background": {"colour": "#00FF00"}, "tracks": [{"type": "visual", "items": [{"id": "v", "type": "video", "asset": film, "start": 0, "duration": 2.9, "cutout": "object", "matte": made["matte"]}]}]})
    assert made["matte"]["asset"] in document.assets(doc)
    with editor.sources() as src:
        c = Composer(doc, src)
        for t in (0.2, 1.2, 2.4):
            im, x = c.frame(t), int(140 + 4 * 30 * t)
            assert im[205, x, 0] > 150 and im[205, x, 1] < 120, t  # the ball is there
            green = (im[..., 1] > 200) & (im[..., 0] < 90)
            assert green[:, :max(1, x - 90)].mean() > 0.95 and green[:, x + 90:].mean() > 0.95, t


def test_the_cuts_of_a_video(owner_client, film):
    cuts = _job(owner_client, what="shots", asset=film, start=0, end=4)["cuts"]
    assert len(cuts) == 1 and cuts[0] == pytest.approx(3.0, abs=0.04)


def _face_film(monkeypatch, path):
    """The ball counts as a face: where it is found is worked out from its colour."""
    def faces(im):
        on = (im[..., 0] > 170) & (im[..., 1] < 90)
        if on.sum() < 300:
            return []
        ys, xs = np.nonzero(on)
        return [(xs.min() / im.shape[1], ys.min() / im.shape[0], xs.max() / im.shape[1], ys.max() / im.shape[0])]
    monkeypatch.setattr(editor_smart, "_every_face", lambda im, *_: faces(im))


def test_another_shape_keeps_the_face_in_the_picture(owner_client, film, monkeypatch):
    _face_film(monkeypatch, film)
    doc = {"kind": "video", "w": 640, "h": 360, "tracks": [{"type": "visual", "items": [{"id": "v", "type": "video", "asset": film, "start": 1, "duration": 4}]}]}
    made = _job(owner_client, what="reframe", doc=doc, items=["v"], w=360, h=640)
    doc["tracks"][0]["items"][0] |= made["items"]["v"]
    doc = document.clean({**doc, "w": 360, "h": 640})
    with editor.sources() as src:
        c = Composer(doc, src)
        for t in (0.1, 1.5, 2.7):
            im = c.frame(1 + t)
            on = (im[..., 0] > 170) & (im[..., 1] < 90)
            assert on.any() and 0.2 < np.nonzero(on.any(0))[0].mean() / 360 < 0.8, t
        assert not (c.frame(1.1).sum(2) == 0).any()


def test_faces_are_hidden_all_along(owner_client, film, monkeypatch):
    _face_film(monkeypatch, film)
    doc = {"kind": "video", "w": 640, "h": 360, "tracks": [{"type": "visual", "items": [{"id": "v", "type": "video", "asset": film, "start": 0.5, "duration": 4}]}]}
    made = _job(owner_client, what="hide_faces", doc=doc, item="v", how="pixelate")
    assert made["faces"] == 1 and made["items"][0]["start"] == pytest.approx(0.5) and 2.9 < made["items"][0]["duration"] < 3.7
    covered = document.clean({**doc, "tracks": [*doc["tracks"], {"type": "visual", "items": made["items"]}]})
    with editor.sources() as src:
        for t in (0.6, 1.7, 3.2):
            before, after = Composer(document.clean(doc), src).frame(t), Composer(covered, src).frame(t)
            letter = (before.min(2) > 235)
            assert letter.any() and (after.min(2) > 235).sum() < 0.1 * letter.sum(), t  # the "A" on it can't be read any more
    still = {"kind": "video", "w": 640, "h": 360, "tracks": [{"type": "visual", "items": [{"id": "s", "type": "video", "asset": film, "start": 0, "duration": 2, "in": 1.0, "freeze": True}]}]}
    made = _job(owner_client, what="hide_faces", doc=still, item="s", how="pixelate")  # a still picture out of the video too, from its first moment to its last
    assert made["faces"] == 1 and (made["items"][0]["start"], made["items"][0]["duration"]) == (0, 2)
    monkeypatch.setattr(editor_smart, "_every_face", lambda *_: [])
    with pytest.raises(editor.EditorError, match="No face was found"):
        editor_smart.hide_faces(editor_smart.Ctx(), doc, "v")


def test_beats_lining_up_and_a_montage(owner_client, film, photo, tmp_path):
    song = _store(_wav(tmp_path / "song.wav", _drums(120)))
    longer = _job(owner_client, what="fit_song", asset=song, seconds=40)
    assert abs(longer["seconds"] - 40) < 1.5 and longer["asset"] != song
    got = _job(owner_client, what="beats", asset=song)
    assert got["bpm"] == pytest.approx(120, abs=1.5)
    late = _store(_wav(tmp_path / "late.wav", np.concatenate([np.zeros(22050, np.float32), _drums(120)])))
    assert owner_client.post("/api/editor/smart", json={"what": "line_up", "one": song, "two": str(uuid.uuid4())}).status_code == 404
    with pytest.raises(editor.EditorError):
        editor_smart.line_up(editor_smart.Ctx(), song, photo)
    assert late
    made = _job(owner_client, what="montage", files=[film, photo], music=song, seconds=12)
    starts = [i["start"] for i in made["items"]]
    assert 7 <= len(starts) <= 14 and made["duration"] == pytest.approx(12, abs=1.0) and {i["type"] for i in made["items"]} == {"video", "image"}
    beats = np.array(got["beats"])
    assert all(np.abs(beats - s).min() < 0.02 for s in starts[1:])
    assert all(a["start"] + a["duration"] == pytest.approx(b["start"], abs=0.002) for a, b in zip(made["items"], made["items"][1:], strict=False))


def test_what_to_cut_out_of_a_talk(owner_client):
    said = ["So", "um", "today", "I", "show", "you", "uh", "today", "I", "show", "you", "the", "new", "camera", ".", "It", "is", "like", "really", "good"]
    words = [{"text": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(said)]
    got = owner_client.post("/api/editor/spoken", json={"words": words, "language": "en"}).json()
    assert [said[i] for i in got["um"]] == ["um", "uh"] and "like" in [said[i] for i in got["maybe"]]
    assert owner_client.post("/api/editor/spoken", json={"words": [{"text": "a"}]}).status_code == 400


def test_translation_needs_a_model_and_keeps_empty_lines(monkeypatch):
    from clipforge.speech import caption_language

    def fake(said, language, **_):
        for x in said:
            x.translated = x.text.upper()
    monkeypatch.setattr(caption_language, "translate", fake)
    got = editor_smart.translate(editor_smart.Ctx(), ["hello there", "", "you"], next(iter(caption_language.LANGUAGES)))
    assert got["lines"] == ["HELLO THERE", "", "YOU"]


def test_a_picture_goes_to_photoshop_and_comes_back(owner_client, photo):
    p = owner_client.post("/api/editor/projects", json={"kind": "picture", "asset": photo}).json()
    doc = p["doc"]
    doc["tracks"][0]["items"] += [{"type": "text", "text": "SALE", "size": 0.2, "y": 0.2, "opacity": 0.8, "name": "Words", "shadow": {"opacity": 0.6}}, {"type": "adjust", "colour": {"saturation": -100}, "name": "Grey"}]
    owner_client.put(f"/api/editor/projects/{p['id']}", json={"doc": doc})
    made = owner_client.post(f"/api/editor/projects/{p['id']}/export", json={"ending": "psd"}).json()
    assert made["filename"].endswith(".psd") and made["layers"] == 4
    data = owner_client.get(made["url"]).content
    assert data[:4] == b"8BPS"
    assert all(f["asset"] != made["asset_id"] for f in owner_client.get("/api/editor/media").json()["files"])
    back = owner_client.post("/api/editor/photoshop", files={"file": ("poster.psd", io.BytesIO(data), "image/vnd.adobe.photoshop")})
    assert back.status_code == 200, back.text
    again = back.json()
    assert again["title"] == "poster" and [i.get("name") for i in again["doc"]["tracks"][0]["items"]] == ["Background", "ball", "Words", "Grey"]
    a, b = (editor_tools.editor.look(str(uuid.uuid4()), d, width=900).astype(int) for d in (doc, again["doc"]))
    assert np.abs(a - b).mean() < 3
    bad = owner_client.post("/api/editor/photoshop", files={"file": ("x.psd", io.BytesIO(b"8BPS nothing"), "image/vnd.adobe.photoshop")})
    assert bad.status_code == 400 and "Photoshop" in bad.json()["error"]["message"]


def test_export_choices_go_all_the_way(owner_client, film):
    p = owner_client.post("/api/editor/projects", json={"kind": "video", "asset": film}).json()
    made = _work(owner_client, owner_client.post(f"/api/editor/projects/{p['id']}/export", json={"format": "gif", "end": 1.0}))
    assert made["filename"].endswith(".gif") and owner_client.get(made["url"]).headers["content-type"] == "image/gif"
    sound = _work(owner_client, owner_client.post(f"/api/editor/projects/{p['id']}/export", json={"format": "mp3"}))
    assert sound["filename"].endswith(".mp3") and owner_client.get(f"/api/editor/projects/{p['id']}").json()["result_url"] is None
    assert owner_client.post(f"/api/editor/projects/{p['id']}/export", json={"format": "exe"}).status_code == 422


def test_no_tool_without_a_name(owner_client):
    assert owner_client.post("/api/editor/smart", json={"what": "nothing"}).status_code == 404
    assert owner_client.post("/api/editor/smart", json={"what": "erase", "asset": "../x"}).status_code == 422


def test_nothing_behind_it_is_really_nothing(owner_client, photo):
    """A cut-out exported as PNG is see-through (it was black before 0.11.0); a JPG, which can't be, is white."""
    owner_client.post("/api/editor/projects", json={"kind": "picture"})
    _job(owner_client, what="cutout", asset=photo)
    doc = {"kind": "picture", "w": 640, "h": 400, "background": {"type": "none"}, "tracks": [{"type": "visual", "items": [{"id": "p", "type": "image", "asset": photo, "cutout": "object"}, {"id": "s", "type": "shape", "shape": "rect", "w": 0.1, "h": 0.1, "x": 0.1, "y": 0.1, "opacity": 0.5, "fill": {"colour": "#0000FF"}}]}]}
    p = owner_client.post("/api/editor/projects", json={"kind": "picture", "doc": doc}).json()
    seen = {}
    for ending in ("png", "jpg", "webp"):
        made = owner_client.post(f"/api/editor/projects/{p['id']}/export", json={"ending": ending}).json()
        seen[ending] = cv2.imread(str(editor.file_of(f"asset:{made['asset_id']}") if ":" in photo else editor.file_of(made["asset_id"])), cv2.IMREAD_UNCHANGED)
    im = seen["png"]
    assert im.shape[2] == 4 and im[5, 320, 3] == 0 and (im[..., 3] > 250).mean() > 0.02
    assert im[40, 64, 3] == pytest.approx(128, abs=3) and im[40, 64, 0] > 250 and im[40, 64, 2] < 6  # half see-through stays that blue
    assert seen["webp"].shape[2] == 4 and seen["webp"][5, 320, 3] == 0
    assert seen["jpg"].shape[2] == 3 and seen["jpg"][5, 320].min() > 248
    frame = owner_client.post(f"/api/editor/projects/{p['id']}/frame", json={"doc": doc, "width": 320}).json()
    assert frame["image"].startswith("data:image/webp")


def test_painting_over_something_selects_it(owner_client, photo):
    r = owner_client.post("/api/editor/select", json={"asset": photo, "how": "paint", "line": [[0.2, 0.5], [0.8, 0.5]], "size": 0.2}).json()
    assert r["found"] and len(r["rings"]) == 1
    ys = [y for _, y in r["rings"][0]]
    assert 0.38 < min(ys) < 0.42 and 0.58 < max(ys) < 0.62


def test_a_pattern_is_no_face():
    from clipforge.studio import smart

    board = (np.indices((480, 640)).sum(0) // 24 % 2 * 200 + 25).astype(np.uint8)
    assert smart.every_face(np.dstack([board] * 3)) == []


def test_a_recording_from_the_browser_has_its_length(tmp_path):
    """What a browser records doesn't say how long it is; before 0.11.0 it came onto the timeline with no length."""
    from clipforge.media import ffmpeg_tools

    path = tmp_path / "Camera.webm"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=320x240:r=30:d=2.5", "-f", "lavfi", "-i", "sine=440:d=2.5", "-c:v", "libvpx", "-b:v", "300k", "-c:a", "libopus", "-f", "webm", "-live", "1", str(path)], check=True)
    p = ffmpeg_tools.probe(path)
    assert not p.says_length and p.duration_s == pytest.approx(2.5, abs=0.08) and p.fps == pytest.approx(30, abs=1)
    told = editor.about(_store(path))
    assert told["duration"] == pytest.approx(2.5, abs=0.08) and not told["light"]


def test_a_tool_nobody_uses_gives_its_memory_back(monkeypatch):
    import time

    from clipforge.media import models
    from clipforge.studio import smart

    if not models.is_available("smart_larger"):
        pytest.skip("model not here")
    smart.forget()
    monkeypatch.setattr(smart, "IDLE_S", 0.5)
    if smart._rest is not None:
        smart._rest.cancel()
        smart._rest = None
    assert smart.session("smart_larger") is smart.session("smart_larger")
    assert smart._sessions
    for _ in range(60):
        time.sleep(0.1)
        if not smart._sessions:
            break
    assert not smart._sessions and smart._rest is None
    assert smart.session("smart_larger")
    smart.forget()
