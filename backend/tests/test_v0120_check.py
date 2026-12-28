"""0.12.0: “Look it over” finds what is only noticed after posting, and its remedies work."""

from __future__ import annotations

import numpy as np
import pytest
from PIL import Image

from clipforge.services import editor_check, editor_smart
from clipforge.studio import document
from tests.test_v0100_editor import _store
from tests.test_v0110_smart import film  # noqa: F401


def _back(colour: str = "#305080", **more):
    return {"id": "back", "type": "shape", "shape": "rect", "w": 1, "h": 1, "fill": {"colour": colour}, "start": 0, "duration": 6, **more}


def _doc(*items, kind="video", w=1080, h=1920, sounds=(), **more):
    tracks = [{"type": "visual", "items": [i]} for i in items] + [{"type": "audio", "items": [i]} for i in sounds]
    return {"kind": kind, "w": w, "h": h, "fps": 30, "background": {"type": "colour", "colour": "#000000"}, "tracks": tracks, **more}


def _text(text="Hello you", **more):
    return {"id": "t", "type": "text", "text": text, "size": 0.05, "x": 0.5, "y": 0.4, "start": 0, "duration": 6, "fill": {"colour": "#FFFFFF"}, **more}


def _look(doc):
    return {f["key"]: f for f in editor_check.look(editor_smart.Ctx(), doc)["found"]}


def _fixed(doc, fix):
    doc = document.clean(doc)
    for t in doc["tracks"]:
        for i in t["items"]:
            i.update(fix.get("change", {}).get(i["id"], {}))
    return doc


def test_a_good_video_has_nothing_to_say():
    assert _look(_doc(_back(), _text())) == {}


@pytest.mark.parametrize(("key", "item"), [
    ("cutoff", {"x": 0.95}), ("cutoff", {"text": "A very long line that never ends", "size": 0.09, "width": 3}), ("under", {"y": 0.93}), ("under", {"y": 0.03, "size": 0.03}), ("small", {"size": 0.009}),
    ("faint", {"fill": {"colour": "#35558A"}}), ("quick", {"duration": 0.6, "text": "Nobody can read all of this in time"})])
def test_words_nobody_could_read(key, item):
    doc = _doc(_back(), _text(**item))
    got = _look(doc)
    assert key in got and got[key]["item"] == "t" and "“" in got[key]["title"]
    after = _look(_fixed(doc, got[key]["fix"]))
    assert key not in after, after


@pytest.mark.parametrize("more", [{"stroke": {"colour": "#000000", "width": 0.12}}, {"box": {"fill": {"colour": "#000000"}, "opacity": 1, "pad": 0.3, "radius": 0.2, "each_line": False, "slant": 0}}])
def test_an_outline_or_a_box_makes_it_readable(more):
    assert "faint" in _look(_doc(_back("#FFFFFF"), _text()))
    assert "faint" not in _look(_doc(_back("#FFFFFF"), _text(**more)))


def test_words_that_move_may_be_outside():
    keys = {"x": [{"t": 0, "v": -0.2, "ease": "out"}, {"t": 6, "v": 1.2, "ease": "out"}]}
    assert "cutoff" not in _look(_doc(_back(), _text(x=0.95, keyframes=keys)))


def test_a_wide_video_has_no_buttons_over_it():
    assert "under" not in _look(_doc(_back(), _text(y=0.9), w=1920, h=1080))


def test_all_captions_are_one_finding():
    lines = [{**_text(f"word number {n}", y=0.95, start=n, duration=1), "id": f"c{n}", "said": [[0, 0.3], [0.3, 0.6], [0.6, 0.9]]} for n in range(6)]
    doc = _doc(_back())
    doc["tracks"].append({"type": "visual", "name": "Captions", "items": lines})
    got = _look(doc)
    assert got["under"]["title"].startswith("The captions") and len(got["under"]["fix"]["change"]) == 6
    assert "under" not in _look(_fixed(doc, got["under"]["fix"]))


def test_holes_and_an_empty_end():
    song = {"id": "m", "type": "audio", "asset": "music:happy", "start": 0, "duration": 9}
    from clipforge.studio import document as d
    doc = _doc(_back(duration=2), {**_back(start=3, duration=2), "id": "b2"}, sounds=[song])
    if not d.clean(doc)["tracks"][-1]["items"]:
        pytest.skip("this song isn't there")
    got = _look(doc)
    assert got["hole"]["fix"] == {"cut": [2, 3]} and got["end"]["fix"] == {"end": 5}


def test_music_over_a_voice_and_missing_captions(film):  # noqa: F811
    from clipforge.services import editor_tools
    music = editor_tools._fixed()["music"][0]["asset"]
    clip = {"id": "v", "type": "video", "asset": film, "start": 0, "duration": 2}
    song = {"id": "m", "type": "audio", "asset": music, "start": 0, "duration": 2, "volume": 1}
    doc = _doc(clip, sounds=[song], w=320, h=180)
    got = _look(doc)
    assert got["loudmusic"]["item"] == "m" and got["captions"]["fix"] == {"action": "captions"}
    assert "loudmusic" not in _look(_fixed(doc, got["loudmusic"]["fix"]))


def test_a_photo_that_is_too_small(tmp_path):
    Image.fromarray(np.full((200, 300, 3), 90, np.uint8)).save(tmp_path / "s.png")
    asset = _store(tmp_path / "s.png")
    got = _look(_doc({"id": "p", "type": "image", "asset": asset, "start": 0, "duration": 3}, kind="picture"))
    assert got["blurry"]["fix"] == {"action": "larger"} and "300 × 200" in got["blurry"]["text"]


def test_nothing_there_is_said(owner_client):
    from clipforge.services.editor import EditorError
    with pytest.raises(EditorError, match="nothing to look at"):
        _look(_doc())
    r = owner_client.post("/api/editor/smart", json={"what": "look", "doc": _doc(_back())})
    assert r.status_code == 200, r.text
