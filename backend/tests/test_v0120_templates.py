"""0.12.0: ready-made videos, your own projects as templates, the new effects, transitions, movements and looks."""

from __future__ import annotations

import itertools
import uuid

import cv2
import numpy as np
import pytest

import clipforge.handlers  # noqa: F401 - registers the jobs
from clipforge.services import editor, editor_templates
from clipforge.studio import colour, document, effects, video_templates
from clipforge.studio import templates as designs
from clipforge.studio.compose import Composer

from .test_v0100_editor import _store
from .test_v0110_engine import scene
from .test_v0110_smart import _job, film  # noqa: F401 - the fixture


@pytest.fixture
def photos(tmp_path) -> list[str]:
    out = []
    for n, (w, h) in enumerate(((900, 600), (600, 900), (700, 700))):
        im = scene(w, h)[0].copy()
        im[: h // 3] = ((200, 40, 40), (40, 200, 40), (40, 40, 200))[n]
        cv2.imwrite(str(tmp_path / f"p{n}.png"), im[..., ::-1])
        out.append(_store(tmp_path / f"p{n}.png"))
    return out


def _sample(key: str, size: str, files: int | None = None, **words: str) -> dict:
    t = video_templates.TEMPLATES[key]
    n = max(t.least, min(t.most, 5)) if files is None else files
    give = [video_templates.File(f"background:{b}", "image", 1920, 1080) for b in ("sunset", "library", "neon", "office", "space")]
    w, h = video_templates.SIZES[size]
    return video_templates.make(key, video_templates.Ask(w, h, (give * 4)[:n], words or {k: v for k, _, v in t.fields}))


@pytest.mark.parametrize("key", list(video_templates.TEMPLATES))
def test_every_ready_made_video(key):
    t = video_templates.TEMPLATES[key]
    for size in video_templates.SIZES:
        doc = _sample(key, size)
        assert document.clean(doc) == doc  # opened and saved it stays the same
        length = document.duration(doc)
        assert 3 < length < 60 and len(doc["tracks"]) < document.MAX_TRACKS
        for track in doc["tracks"]:  # one after the other, except what belongs together
            row = sorted(track["items"], key=lambda i: i["start"])
            for a, b in itertools.pairwise(row):
                assert a["start"] + a["duration"] <= b["start"] + 0.01 or (a.get("group") and a.get("group") == b.get("group")), (key, size, track["name"])
        words = " ".join(i["text"] for x in doc["tracks"] for i in x["items"] if i["type"] == "text").replace("\n", " ")
        for _, _, example in t.fields:
            assert key in ("quiz", "days_left", "my_day") or not example or example.split("\n")[0].split()[0] in words, example
    # without a word, and with as few files as it takes, it is still a video
    empty = _sample(key, "9:16", t.least, nothing="")
    assert document.duration(empty) > 1 and any(i["type"] != "audio" for x in empty["tracks"] for i in x["items"])


def test_no_black_holes():
    """At no moment is there nothing to see."""
    with editor.sources() as src:
        for key in video_templates.TEMPLATES:
            if key == "trailer":  # black between the words is how a trailer looks
                continue
            doc = _sample(key, "9:16")
            c, end = Composer(doc, src, (90, 160)), document.duration(doc)
            for i in range(24):
                im = c.frame(end * (i + 0.5) / 24)[..., :3]
                assert im.mean() > 6 and im.std() > 1, (key, i)


def test_making_one_from_your_files(owner_client, photos, film):  # noqa: F811
    listed = owner_client.get("/api/editor/templates").json()
    assert len(listed["templates"]) >= 30 and listed["mine"] == []
    one = next(t for t in listed["templates"] if t["key"] == "travel")
    assert one["least"] == 3 and one["fields"][0] == {"key": "title", "label": "Place", "example": "ISTANBUL", "lines": False}
    made = _job(owner_client, what="template", key="travel", files=[*photos, film], words={"title": "Lahore", "notes": "One\nTwo"}, w=1080, h=1920, music="music:happy", accent="auto")
    doc = made["doc"]
    items = [i for t in doc["tracks"] for i in t["items"]]
    assert {i.get("asset") for i in items} >= {*photos, film, "music:happy"}
    assert "Lahore" in {i.get("text") for i in items} and "Two" in {i.get("text") for i in items}
    clip = next(i for i in items if i.get("asset") == film)
    assert clip["volume"] == 0 and clip["in"] + clip["duration"] <= 4.1
    # the cuts are on the beat of the song
    from clipforge.studio import ears
    beats = np.array(ears.beats(editor.file_of("music:happy"), 0, 30)["beats"])
    cuts = [i["start"] for i in items if i.get("asset") in (*photos, film) and i["start"] > 1]
    assert np.mean([np.abs(beats - c).min() < 0.02 for c in cuts]) > 0.8
    # it opens like any other project and draws
    p = owner_client.post("/api/editor/projects", json={"doc": doc, "title": made["title"]}).json()
    assert p["kind"] == "video" and p["doc"]["tracks"] == doc["tracks"]
    assert owner_client.post(f"/api/editor/projects/{p['id']}/frame", json={"doc": doc, "t": 4.0, "width": 270}).status_code == 200


def test_what_it_says_when_something_is_missing(owner_client, photos):
    r = owner_client.post("/api/editor/smart", json={"what": "template", "key": "travel", "files": photos[:1]})
    from clipforge.jobs.worker import Worker
    Worker(["default"], worker_id="t1").run(max_jobs=1)
    job = owner_client.get(f"/api/jobs/{r.json()['job_id']}").json()
    assert job["status"] == "failed" and "at least 3" in str(job["error"])
    assert owner_client.post("/api/editor/smart", json={"what": "template", "key": "travel", "files": [str(uuid.uuid4())]}).status_code == 404
    assert owner_client.get("/api/editor/templates/nothing/tall.jpg").status_code == 404
    assert owner_client.get("/api/editor/templates/travel/tall.gif").status_code == 404


def test_how_they_look(owner_client):
    r = owner_client.get("/api/editor/templates/kinetic/tall.jpg")
    assert r.status_code == 200 and cv2.imdecode(np.frombuffer(r.content, np.uint8), 1).shape[:2] == (384, 216)
    r = owner_client.get("/api/editor/templates/kinetic/wide.webp")
    from io import BytesIO

    from PIL import Image
    im = Image.open(BytesIO(r.content))
    assert im.size == (384, 216) and im.n_frames >= 15


def test_your_own_project_as_a_template(owner_client, photos, film):  # noqa: F811
    doc = {"kind": "video", "w": 1080, "h": 1920, "tracks": [
        {"type": "visual", "items": [{"type": "image", "asset": photos[0], "start": 0, "duration": 2, "fit": "cover", "keyframes": {"scale": [{"t": 0, "v": 1}, {"t": 2, "v": 1.2}]}},
                                     {"type": "video", "asset": film, "start": 2, "duration": 2, "in": 1, "volume": 0, "transition": {"type": "whip", "duration": 0.3}}]},
        {"type": "visual", "items": [{"type": "image", "asset": photos[1], "start": 0, "duration": 4, "scale": 0.4, "x": 0.3, "y": 0.3, "crop": {"l": 0.1, "r": 0.1, "t": 0.2, "b": 0.2}, "retouch": [{"x": 0.5, "y": 0.5, "size": 0.1, "how": "blur"}]}]},
        {"type": "visual", "items": [{"type": "text", "text": "My *old*\nwords", "size": 0.08, "start": 0, "duration": 4, "x": 0.5, "y": 0.8}]}]}
    p = owner_client.post("/api/editor/projects", json={"doc": doc, "title": "Weekly"}).json()
    assert p["template"] is False
    assert owner_client.post(f"/api/editor/projects/{p['id']}/template").json()["template"] is True
    mine = owner_client.get("/api/editor/templates").json()["mine"]
    assert [m["title"] for m in mine] == ["Weekly"] and mine[0]["places"] == 3 and mine[0]["texts"][0]["text"] == "My *old* words"
    key = mine[0]["texts"][0]["key"]
    made = _job(owner_client, what="again", project=p["id"], files=[film, photos[2], photos[0]], words={key: "Something new and quite a bit longer"})
    a, b = made["doc"]["tracks"][0]["items"]
    small = made["doc"]["tracks"][1]["items"][0]
    text = made["doc"]["tracks"][2]["items"][0]
    assert (a["type"], a["asset"], a["volume"], a["duration"]) == ("video", film, 0, 2) and a["keyframes"]["scale"][1]["v"] == 1.2
    order = {x["asset"] for x in (b, small)}
    assert order == {photos[2], photos[0]} and b["type"] == "image" and "in" not in b and b["transition"]["type"] == "whip"
    assert "retouch" not in small and small["scale"] == 0.4
    # in the frame it has the same shape as the one before it
    w, h = editor_templates._shape(small["asset"])
    c = small.get("crop") or {}
    assert w * (1 - c.get("l", 0) - c.get("r", 0)) / (h * (1 - c.get("t", 0) - c.get("b", 0))) == pytest.approx(600 * 0.8 / (900 * 0.6), rel=0.02)
    assert text["text"].replace("\n", " ") == "Something new and quite a bit longer" and text["text"].count("\n") == 1 and text["size"] < 0.08
    # the project itself is as it was
    assert owner_client.get(f"/api/editor/projects/{p['id']}").json()["doc"]["tracks"][0]["items"][0]["asset"] == photos[0]
    owner_client.post(f"/api/editor/projects/{p['id']}/template?on=false")
    assert owner_client.get("/api/editor/templates").json()["mine"] == []
    bare = owner_client.post("/api/editor/projects", json={"kind": "video"}).json()
    assert owner_client.post(f"/api/editor/projects/{bare['id']}/template").status_code == 400


# ------------------------------------------------------------------ the second set of effects
def _picture(w: int = 160, h: int = 280) -> np.ndarray:
    im = cv2.resize(scene(400, 700)[0], (w, h), interpolation=cv2.INTER_AREA)
    return np.ascontiguousarray(im)


def test_the_new_effects():
    assert len(effects.EFFECTS) >= 75 and len(effects.TRANSITIONS) >= 60 and len(effects.IN) >= 30 and len(effects.LOOP) >= 18
    assert len({v[0] for v in effects.EFFECTS.values()}) == len(effects.EFFECTS)  # no name twice
    im = _picture()
    for key in effects.EFFECTS:
        for t in (0.0, 0.7, 13.37):
            out = effects.apply(im, [{"type": key, "amount": 70}], t, 0.15)
            assert out.shape == im.shape and out.dtype == np.uint8, key
        changed = max(np.abs(effects.apply(im, [{"type": key, "amount": 100}], t, 0.15).astype(int) - im).mean() for t in np.linspace(0, 3, 16))
        assert changed > 0.25, key


def test_the_new_transitions_begin_and_end_clean():
    a, b = _picture(), _picture()[::-1].copy()
    for key in effects.TRANSITIONS:
        first, last, middle = (effects.transition(key, a, b, p, 0.15) for p in (0.0, 1.0, 0.5))
        assert first.shape == a.shape and middle.dtype == np.uint8, key
        if key in effects._MORE["transitions"]:
            assert np.abs(first.astype(int) - a).mean() < 4 and np.abs(last.astype(int) - b).mean() < 4, key
        assert np.abs(middle.astype(int) - a).mean() > 2 or np.abs(middle.astype(int) - b).mean() > 2, key


def test_the_new_movements_come_to_rest():
    for key in effects._MORE["in"]:
        end = effects.pose(key, 1.0)
        rest = {"scale": 1, "wide": 1, "opacity": 1}
        assert all(abs(v - rest.get(k, 0)) < 0.02 for k, v in end.items()), (key, end)
    for key in effects._MORE["loop"]:
        a, b = effects.loop_pose(key, 0.0, 1.0, 1.0), effects.loop_pose(key, 4.0, 1.0, 1.0)
        assert a.keys() == b.keys() and any(effects.loop_pose(key, t, 1.0, 1.0) != a for t in (0.1, 0.25, 0.4, 0.57)), key


def test_the_looks_differ():
    assert len(colour.LOOKS) >= 40
    seen = {}
    with editor.sources() as src:
        for key in colour.LOOKS:
            doc = document.clean({"kind": "picture", "w": 640, "h": 360, "tracks": [{"type": "visual", "items": [{"type": "image", "asset": "background:sunset", "fit": "cover", "colour": {"look": key}}]}]})
            seen[key] = Composer(doc, src, (64, 36)).frame(0)[..., :3].astype(int)
    keys = list(seen)
    for i, a in enumerate(keys):
        for b in keys[i + 1:]:
            assert np.abs(seen[a] - seen[b]).mean() > 0.8, (a, b)


# ------------------------------------------------------------------ picture designs and photos in letters
NEW = [k for k, d in designs.DESIGNS.items() if d.make.__module__.endswith("designs_more")]


@pytest.mark.parametrize("key", NEW)
def test_new_designs_in_every_shape(key: str):
    d = designs.DESIGNS[key]
    photos = [designs.Photo(f"background:{n}", 1600, 900) for n in ("mountains", "city", "beach", "desert")]
    with editor.sources() as src:
        for w, h in designs.SIZES.values():
            doc = designs.make(key, designs.Ask(w, h, *d.words, photos=list(photos)))
            assert document.clean(doc) == doc and len(doc["tracks"][0]["items"]) >= 2
            im = Composer(doc, src, (w // 5, h // 5)).frame(0.0)
            assert im.std() > 8
            for it in doc["tracks"][0]["items"]:
                if it["type"] == "text" and it["text"].strip():
                    assert 0.02 < it["x"] < 0.98 and 0.02 < it["y"] < 0.98, it["text"]
    # emptied fields are left out, long ones still fit, and the photo may be missing
    empty = designs.make(key, designs.Ask(1080, 1350, "One *line* only", "", more={k: "" for k, _, _ in d.fields}))
    texts = [i["text"].replace("*", "") for i in empty["tracks"][0]["items"] if i["type"] == "text"]
    assert not any(example.split("\n")[0] in texts for _, _, example in d.fields)


def test_a_coloured_phrase_keeps_its_colour_over_two_lines():
    assert designs.marked_words("They answered in *ten minutes* and fixed it") == ["They", "answered", "in", "*ten*", "*minutes*", "and", "fixed", "it"]
    assert designs.marked_words("*All of it*") == ["*All*", "*of*", "*it*"] and designs.marked_words("50 * 2") == ["50", "2"] and designs.marked_words("") == [""]


def test_a_photo_in_the_letters_and_in_a_shape():
    base = {"kind": "picture", "w": 640, "h": 360, "background": {"colour": "#FFFFFF"}}
    inside = {"asset": "background:beach", "zoom": 2, "x": 0.2}
    word = {"type": "text", "text": "SEA", "font": "anton", "size": 0.6, "fill": "#FF0000", "stroke": {"colour": "#00FF00", "width": 0.06}, "inside": inside}
    with editor.sources() as src:
        plain, filled = (Composer(document.clean({**base, "tracks": [{"type": "visual", "items": [i]}]}), src).frame(0.0)[..., :3].astype(int) for i in ({**word, "inside": None}, word))
        red = (plain[..., 0] > 240) & (plain[..., 1] < 12) & (plain[..., 2] < 12)
        edge = (plain[..., 1] > 240) & (plain[..., 0] < 12) & (plain[..., 2] < 12)
        assert red.sum() > 5000 and np.abs(filled[red] - [255, 0, 0]).sum(1).mean() > 200, "the photo is in the letters"
        assert np.abs(filled[edge] - plain[edge]).mean() < 6, "their edge stays"
        doc = document.clean({**base, "tracks": [{"type": "visual", "items": [{"type": "shape", "shape": "star", "w": 0.4, "h": 0.7, "inside": inside}]}]})
        im = Composer(doc, src).frame(0.0)
        assert len(np.unique(im[150:210, 290:350].reshape(-1, im.shape[2]), axis=0)) > 50
    own = str(uuid.uuid4())
    assert document.assets(document.clean({**base, "tracks": [{"type": "visual", "items": [{**word, "inside": {"asset": own}}]}]})) == {own}, "the clean-up knows the photo is used"
    assert "inside" not in document.clean({**base, "tracks": [{"type": "visual", "items": [{**word, "inside": {"asset": "/etc/passwd"}}]}]})["tracks"][0]["items"][0]
