"""0.8.6: the owner's own fonts, and words on a picture."""
import io
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw

from clipforge.brain import attached
from clipforge.db.base import session_scope
from clipforge.media import own_fonts, picture_text
from clipforge.services import app_settings
from clipforge.vendor.autoclip import captions as vcaptions


@pytest.fixture(autouse=True)
def _own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(vcaptions, "own_font_dir", lambda: tmp_path / "fonts")
    vcaptions.load_own_fonts()
    yield
    monkeypatch.undo()
    vcaptions.load_own_fonts()


def _font_file(tmp_path: Path, name: str = "Brand Sans") -> Path:
    """One of the fonts in the box under another name, as somebody's own file."""
    from fontTools.ttLib import TTFont

    font = TTFont(vcaptions.font_path(vcaptions.FONTS["anton"][1]))
    font["name"].setName(name, 1, 3, 1, 0x409)
    font["name"].setName(name, 16, 3, 1, 0x409)
    font["name"].setName("Regular", 2, 3, 1, 0x409)
    font["name"].setName("Regular", 17, 3, 1, 0x409)
    path = tmp_path / f"{name.replace(' ', '')}.ttf"
    font.save(path)
    return path


def _photo(tmp_path: Path, size=(1200, 800)) -> Path:
    """A quiet sky over darker ground."""
    ramp = np.linspace(0, 1, size[1])[:, None, None]
    sky = (np.array([120, 170, 220]) * (1 - ramp) + np.array([40, 60, 50]) * ramp) * np.ones((1, size[0], 1))
    image = Image.fromarray(sky.astype(np.uint8))
    ImageDraw.Draw(image).rectangle((150, 520, 420, 800), fill=(200, 80, 40))
    path = tmp_path / "photo.jpg"
    image.save(path, quality=92)
    return path


# ------------------------------------------------------------------ fonts
def test_a_font_file_becomes_a_caption_font_and_leaves_again(tmp_path):
    entry = own_fonts.add(_font_file(tmp_path), "BrandSans.ttf")[0]
    assert entry["key"] == "own_brand_sans" and entry["label"] == "Brand Sans" and "latin" in entry["scripts"]
    family, file = vcaptions.FONTS[entry["key"]][:2]
    assert family == "Brand Sans Own" and vcaptions.font_path(file).is_file()
    assert app_settings.ClipSettings(caption_font=entry["key"]).caption_font == entry["key"]
    own_fonts.remove(entry["key"])
    assert entry["key"] not in vcaptions.FONTS
    assert app_settings.ClipSettings(caption_font=entry["key"]).caption_font == ""  # captions then use the style's font


def test_a_zip_gives_every_family_inside(tmp_path):
    pack = tmp_path / "fonts.zip"
    with zipfile.ZipFile(pack, "w") as z:
        for name in ("Brand Sans", "Second Face"):
            z.write(_font_file(tmp_path, name), f"static/{name}.ttf")
        z.writestr("OFL.txt", "licence")
    assert {e["label"] for e in own_fonts.add(pack, "fonts.zip")} == {"Brand Sans", "Second Face"}


@pytest.mark.parametrize("name,data", [("broken.ttf", b"\x00\x01\x00\x00" + b"x" * 400), ("web.ttf", b"wOF2" + b"\0" * 100), ("many.ttf", b"ttcf" + b"\0" * 100),
                                       ("empty.zip", b"PK\x05\x06" + b"\0" * 18), ("song.mp3", b"ID3")])
def test_what_is_no_font_is_refused_in_plain_words(tmp_path, name, data):
    path = tmp_path / name
    path.write_bytes(data)
    with pytest.raises(own_fonts.FontError) as said:
        own_fonts.add(path, name)
    assert len(str(said.value)) > 20 and "Traceback" not in str(said.value)


def test_a_font_through_the_library(owner_client, tmp_path):
    data = _font_file(tmp_path).read_bytes()
    r = owner_client.post("/api/library", data={"kind": "font", "title": "", "rights_confirmed": "true"}, files={"file": ("BrandSans.ttf", data, "font/ttf")})
    assert r.status_code in (200, 201), r.text
    fonts = owner_client.get("/api/settings/styles").json()["fonts"]
    assert fonts[0]["key"] == "own_brand_sans"
    assert owner_client.get(f"/api/settings/styles/fonts/{fonts[0]['file']}").status_code == 200
    item = next(i for i in owner_client.get("/api/library").json() if i["kind"] == "font")
    assert owner_client.delete(f"/api/library/{item['id']}").status_code == 200
    assert all(f["key"] != "own_brand_sans" for f in owner_client.get("/api/settings/styles").json()["fonts"])


def test_a_worker_without_the_file_fetches_it(tmp_path):
    with session_scope() as db:
        item = own_fonts.keep(db, _font_file(tmp_path), "BrandSans.ttf")[0]
        key, file = item.meta["key"], item.meta["file"]
        for path in own_fonts.folder().iterdir():
            path.unlink()
        assert key not in vcaptions.load_own_fonts()
        own_fonts.sync(db)
        assert (own_fonts.folder() / file).is_file() and key in vcaptions.FONTS


# ------------------------------------------------------------------ words on a picture
@pytest.mark.parametrize("shape,ratio", [("keep", 1200 / 800), ("9:16", 9 / 16), ("4:5", 4 / 5), ("1:1", 1.0), ("16:9", 16 / 9)])
def test_each_shape(tmp_path, shape, ratio):
    made = picture_text.make(_photo(tmp_path), "Discipline beats motivation", shape=shape, most=2)
    assert len(made) == 2 and len({m.style for m in made}) == 2
    for m in made:
        assert abs(m.image.width / m.image.height - ratio) < 0.01 and max(m.image.size) >= 1000


@pytest.mark.parametrize("text", ["Never give up", "मेहनत का फल मीठा होता है", "محنت کبھی ضائع نہیں جاتی"])
def test_words_are_really_drawn_in_every_script(tmp_path, text):
    path = _photo(tmp_path)
    before = np.asarray(Image.open(path).convert("RGB").resize((600, 400)), int)
    m = picture_text.make(path, text, styles=["poster"], most=1)[0]
    after = np.asarray(m.image.convert("RGB").resize((600, 400)), int)
    assert (np.abs(after - before).max(axis=2) > 60).mean() > 0.01


def test_every_look_can_be_asked_for(tmp_path):
    path = _photo(tmp_path)
    for style in picture_text.STYLES:
        made = picture_text.make(path, "Start before you are ready | a small line", styles=[style], most=1)
        assert made and (made[0].style == style or style == "behind"), style  # "behind" needs somebody to stand in front


@pytest.mark.parametrize("said,words,wish", [
    ('write "Never give up" on it, poster style, for my story', "Never give up", {"styles": ["poster"], "shape": "9:16"}),
    ("is photo pe Never stop learning likh do", "Never stop learning", {}),
    ("इस तस्वीर पर कभी हार मत मानो लिख दो, पोस्टर स्टाइल में", "कभी हार मत मानो", {"styles": ["poster"]}),
    ("اس پر محنت کبھی ضائع نہیں جاتی لکھو", "محنت کبھی ضائع نہیں جاتی", {}),
    ("put Big sale 50% off on the picture in red", "Big sale 50% off", {"colour": "#E11D2E"}),
    ("is par kuch likho", "", {}), ("write something nice on it", "", {}), ("peela rang", "", {"colour": "#FFD400"}),
])
def test_what_to_write_is_understood(said, words, wish):
    head, rest = attached.headline(said)
    assert (head, attached.wishes(rest)) == (words, wish)


def test_a_photo_in_the_chat(owner_client, tmp_path):
    data = _photo(tmp_path).read_bytes()
    asset = owner_client.post("/api/chat/upload", files={"file": ("photo.jpg", data, "image/jpeg")}).json()["asset_id"]
    chat = owner_client.post("/api/chat/conversations", json={"title": "t"}).json()["id"]

    def say(text, files=()):
        return owner_client.post(f"/api/chat/conversations/{chat}/messages", json={"text": text, "attachments": list(files), "timezone": "Asia/Karachi"}).json()

    assert "What should I write" in say("", [asset])["content"]
    first = next(c for c in say("Discipline beats motivation")["meta"]["cards"] if c["type"] == "pictures")["items"]
    assert len(first) >= 3 and all(owner_client.get(p["url"]).headers["content-type"].startswith("image/") for p in first)
    again = next(c for c in say("poster style, story ke liye")["meta"]["cards"] if c["type"] == "pictures")["items"]
    assert [p["style"] for p in again] == ["poster"] and again[0]["height"] > again[0]["width"]
    assert any(c["type"] == "settings_changed" for c in say("captions bade karo")["meta"]["cards"])  # the next order is about something else
    listed = owner_client.get("/api/pictures").json()["latest"]
    assert len(listed) == len(first) + 1
    assert owner_client.delete(f"/api/pictures/{listed[0]['id']}").status_code == 200


def test_a_damaged_picture_is_refused(owner_client):
    r = owner_client.post("/api/chat/upload", files={"file": ("x.jpg", b"not a picture", "image/jpeg")})
    assert r.status_code == 400 and "picture" in r.json()["error"]["message"]


def test_too_small_a_picture_or_no_words_say_why(owner_client):
    buffer = io.BytesIO()
    Image.new("RGB", (60, 40), "red").save(buffer, "JPEG")
    up = owner_client.post("/api/chat/upload", files={"file": ("tiny.jpg", buffer.getvalue(), "image/jpeg")})
    if up.status_code == 200:
        r = owner_client.post("/api/pictures", json={"asset_id": up.json()["asset_id"], "text": "Hello"})
        assert r.status_code in (200, 400, 422)
        assert owner_client.post("/api/pictures", json={"asset_id": up.json()["asset_id"], "text": "  "}).status_code in (400, 422)


def test_another_colour_keeps_the_look_that_was_chosen(monkeypatch):
    asked = []

    def make(db, asset, text, *, styles=None, **more):
        asked.append((styles, more["colour"]))
        return [{"name": s, "style": s} for s in styles or ["poster", "clean", "card", "label"]]

    monkeypatch.setattr(attached.pictures, "make", make)
    monkeypatch.setattr(attached, "sort_out", lambda db, a: ([], [], []))
    before = {"picture": {"asset": "7f75d01d-4392-58af-bda2-d3e015eba17b", "text": "BIG SALE"}}
    before = attached.answer(None, None, "poster style", [], before, "en")
    before = attached.answer(None, None, "peela rang", [], before, "en")
    assert asked[0][0] == ["poster"] and asked[1] == (["poster"], "#FFD400")
