"""0.12.0: what only the large programs could do: drawings (pen and SVG), several things as one, RAW photos, many pictures at once,
print pages, HDR videos."""

from __future__ import annotations

import io
import re
import struct
import subprocess
import zipfile

import cv2
import numpy as np
import pytest
from PIL import Image

import clipforge.handlers  # noqa: F401 - registers the jobs
from clipforge.db.base import session_scope
from clipforge.media import ffmpeg_tools, raw_photo
from clipforge.services import editor, editor_pro, editor_smart
from clipforge.studio import document, drawing, print_pdf, vector
from clipforge.studio.compose import Composer

from .test_v0100_editor import _store
from .test_v0110_engine import scene
from .test_v0110_smart import _job, film  # noqa: F401 - the fixture


def _shape(rings, **more) -> dict:
    return document.item({"type": "shape", "shape": "free", "w": 0.5, "h": 0.5, "x": 0.5, "y": 0.5, "rings": rings, "fill": {"colour": "#FF0000"}, **more}, picture=True)


def _drawn(*items, w=400, h=400, back="#000000") -> np.ndarray:
    doc = document.clean({"kind": "picture", "w": w, "h": h, "background": {"type": "colour", "colour": back}, "tracks": [{"type": "visual", "items": list(items)}]})
    with editor.sources() as src:
        return Composer(doc, src).frame(0.0)


# ------------------------------------------------------------------ own shapes
SQUARE = [[0, 0], [1, 0], [1, 1], [0, 1]]


def test_a_shape_of_your_own_with_a_hole():
    im = _drawn(_shape([SQUARE, [[0.3, 0.3], [0.7, 0.3], [0.7, 0.7], [0.3, 0.7]]]))
    assert tuple(im[120, 120]) == (255, 0, 0) and tuple(im[200, 200]) == (0, 0, 0) and tuple(im[50, 50]) == (0, 0, 0)
    line = _drawn(_shape([SQUARE], filled=False, thick=0.1))
    assert line[200, 105, 0] > 200 and line[200, 200, 0] == 0


def test_round_corners_go_through_the_points():
    ring = [[0, 0.5], [0.5, 0], [1, 0.5], [0.5, 1]]
    round_ = drawing.smooth(ring)
    assert all(min(np.hypot(x - a, y - b) for a, b in round_) < 1e-9 for x, y in ring)
    a, b = (_drawn(_shape([ring], smooth=s))[..., 0].astype(int).sum() for s in (False, True))
    assert b > a * 1.2  # a circle is larger than the square standing on its corner


def test_an_open_line():
    it = _shape([[[0, 0], [1, 1]]], open=True, thick=0.05)
    assert it["open"] and len(it["rings"][0]) == 2
    im = _drawn(it)
    assert im[200, 200, 0] > 200 and im[120, 280, 0] == 0


def test_a_shape_without_lines_is_nothing():
    assert _shape([]) is None and _shape([[[0, 0], [1, 1]]]) is None and _shape("x") is None
    assert "free" not in [s["key"] for s in __import__("clipforge.services.editor_tools", fromlist=["x"])._fixed()["shapes"]]


# ------------------------------------------------------------------ SVG
def _svg(body: str, box: str = "0 0 100 100", head: str = "") -> bytes:
    return f'<?xml version="1.0" encoding="UTF-8"?>{head}<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="{box}">{body}</svg>'.encode()


def _covered(d: vector.Drawing, n: int = 0, size: int = 200) -> np.ndarray:
    m = np.zeros((size, size), np.uint8)
    cv2.fillPoly(m, [np.round(np.array(r) * size / d.width).astype(np.int32) for r in d.shapes[n].rings], 1)
    return m


@pytest.mark.parametrize(("d", "share"), [
    ("M10 10H90V90H10Z", 0.64), ("m10,10 80,0 0,80 -80,0z", 0.64), ("M10 50A40 40 0 1 1 90 50A40 40 0 1 1 10 50Z", 0.5027), ("M10 50a40 40 0 1180 0a40 40 0 11-80 0z", 0.5027),
    ("M50 10C94 10 94 90 50 90S6 10 50 10", 0.4224), ("M10 50Q50-30 90 50T170 50", 0.21)])
def test_paths(d, share):
    got = _covered(vector.read(_svg(f'<path d="{d}" fill="#123456"/>')))
    assert abs(float(got.mean()) - share) < 0.02, float(got.mean())


def test_colours_come_from_everywhere():
    d = vector.read(_svg('<style>.a{fill:#0f0} /* x */ #b{fill:rgb(1,2,3)}</style><g fill="red" opacity=".5"><rect width="10" height="10"/><rect class="a" width="10" height="10"/><rect id="b" width="10" height="10"/>'
                         '<rect style="fill:#abcdef80" width="10" height="10"/><circle r="0" fill="blue"/></g><path d="M0 0H5V5Z"/>'))
    assert [s.colour for s in d.shapes] == ["#FF0000", "#00FF00", "#010203", "#ABCDEF", "#000000"]
    assert d.shapes[0].opacity == 0.5 and abs(d.shapes[3].opacity - 0.25) < 0.01 and d.shapes[4].opacity == 1


def test_holes_and_overlaps():
    ring = '<path {} d="M10 10H90V90H10Z M30 30{}"/>'
    same, against = "H70V70H30Z", "V70H70V30Z"
    assert abs(_covered(vector.read(_svg(ring.format("", same)))).mean() - 0.64) < 0.02  # the same way round: no hole
    assert abs(_covered(vector.read(_svg(ring.format("", against)))).mean() - 0.48) < 0.02
    assert abs(_covered(vector.read(_svg(ring.format('fill-rule="evenodd"', same)))).mean() - 0.48) < 0.02


def test_moved_turned_and_used_again():
    d = vector.read(_svg('<defs><rect id="r" width="10" height="10"/><linearGradient id="g"><stop stop-color="red"/><stop offset="1" style="stop-color:#00f"/></linearGradient></defs>'
                         '<g transform="translate(20 30) scale(2)"><use xlink:href="#r" x="5" fill="url(#g)"/></g><rect width="10" height="10" transform="rotate(90 50 50)"/><line x1="0" y1="50" x2="100" y2="50" stroke="#fff" stroke-width="10" fill="none"/>'))
    a, b, c = (np.array(s.rings[0]) for s in d.shapes)
    assert np.allclose([a.min(0), a.max(0)], [[30, 30], [50, 50]]) and d.shapes[0].gradient == ["#FF0000", "#0000FF"]
    assert np.allclose([b.min(0), b.max(0)], [[90, 0], [100, 10]])
    assert abs(c[:, 1].min() - 45) < 0.6 and abs(c[:, 1].max() - 55) < 0.6


def test_what_is_left_out_is_said():
    d = vector.read(_svg('<text>Hi</text><image href="x"/><rect width="5" height="5" display="none"/><rect width="5" height="5"/>'))
    assert len(d.shapes) == 1 and d.left_out == ["photos", "words"]


@pytest.mark.parametrize("data", [b"", b"hello", b"\xff\xfe<\x00", _svg(""), _svg("<text>x</text>"), b"<html/>",
                                  _svg("&b;", head='<!DOCTYPE x [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'), _svg("<text>&b;</text>", head='<!DOCTYPE x [<!ENTITY b SYSTEM "file:///etc/passwd">]>')])
def test_bad_drawings_are_refused(data):
    with pytest.raises(vector.BadFile):
        vector.read(data)


def test_a_drawing_from_illustrator_with_a_doctype_opens():
    head = '<!DOCTYPE svg PUBLIC "-//W3C//DTD SVG 1.1//EN" "http://www.w3.org/Graphics/SVG/1.1/DTD/svg11.dtd" [<!ENTITY ns_svg "http://www.w3.org/2000/svg">]>'
    assert vector.read(_svg('<rect width="5" height="5"/>', head=head)).shapes


def test_a_drawing_as_items_looks_like_the_drawing(owner_client):
    svg = _svg('<rect width="100" height="100" fill="#0000ff"/><circle cx="50" cy="50" r="25" fill="#ffff00"/>')
    r = owner_client.post("/api/editor/drawing?w=400&h=400", files={"file": ("a.svg", svg, "image/svg+xml")})
    assert r.status_code == 200, r.text
    items = r.json()["items"]
    assert len(items) == 2 and items[0]["group"] == items[1]["group"] and all(document.item(i, picture=True) for i in items)
    im = _drawn(*items)
    assert tuple(im[200, 200]) == (255, 255, 0) and tuple(im[80, 80]) == (0, 0, 255) and tuple(im[40, 200]) == (0, 0, 0)
    assert owner_client.post("/api/editor/drawing", files={"file": ("a.svg", b"nothing", "image/svg+xml")}).status_code == 400


# ------------------------------------------------------------------ several things as one
def test_a_layer_of_several_layers():
    doc = document.clean({"kind": "picture", "w": 400, "h": 300, "background": {"type": "colour", "colour": "#FFFFFF"}, "tracks": [{"type": "visual", "items": [
        {"id": "a", "type": "shape", "shape": "rect", "w": 0.5, "h": 0.5, "x": 0.4, "y": 0.4, "fill": {"colour": "#FF0000"}, "opacity": 0.5}, {"id": "b", "type": "text", "text": "HELLO", "size": 0.2, "x": 0.6, "y": 0.6, "fill": {"colour": "#0000FF"}},
        {"id": "c", "type": "shape", "shape": "star", "w": 0.1, "h": 0.1}]}]})
    r = editor_pro.join(editor_smart.Ctx(), doc, ["a", "b"])
    one = {**doc, "tracks": [{**doc["tracks"][0], "items": [document.item({**r["item"], "id": "n"}, picture=True)]}]}
    two = {**doc, "tracks": [{**doc["tracks"][0], "items": doc["tracks"][0]["items"][:2]}]}
    with editor.sources() as src:
        x, y = (Composer(d, src).frame(0.0).astype(int) for d in (one, two))
    assert abs(x - y).mean() < 0.6 and abs(x - y).max() < 14
    back = editor_pro.apart(None, r["item"]["asset"])["tracks"][0]["items"]
    assert [i["id"] for i in back] == ["a", "b"] and back[1]["text"] == "HELLO"
    with pytest.raises(editor.EditorError):
        editor_pro.join(editor_smart.Ctx(), doc, ["a"])
    with pytest.raises(editor.EditorError):
        editor_pro.apart(None, "icon:heart")


def test_a_clip_of_several_clips(film, owner_client):  # noqa: F811
    doc = document.clean({"kind": "video", "w": 320, "h": 180, "fps": 25, "background": {"type": "colour", "colour": "#00FF00"}, "tracks": [
        {"type": "visual", "items": [{"id": "v", "type": "video", "asset": film, "start": 1, "duration": 1.2, "in": 0.4, "scale": 0.5}]},
        {"type": "visual", "items": [{"id": "t", "type": "text", "text": "HEY", "size": 0.3, "start": 1.6, "duration": 1.0, "x": 0.5, "y": 0.2, "fill": {"colour": "#FF0000"}}]}]})
    got = _job(owner_client, what="join", doc=doc, items=["v", "t"])
    it = got["item"]
    assert it["start"] == 1 and abs(it["duration"] - 1.6) < 0.01 and it["cutout"] == "object" and it["matte"]["exact"]
    one = document.clean({**doc, "tracks": [{"type": "visual", "items": [{**it, "id": "n"}]}]})
    assert one["tracks"][0]["items"][0]["matte"]["exact"]
    with editor.sources() as a, editor.sources() as b:
        x, y = Composer(doc, a), Composer(one, b)
        for t in (1.1, 1.8, 2.4):
            d = abs(x.frame(t).astype(int) - y.frame(t).astype(int))
            assert d.mean() < 5, (t, d.mean())
    back = _job(owner_client, what="apart", asset=it["asset"])
    assert [i["start"] for t in back["tracks"] for i in t["items"]] == [0, 0.6]
    with session_scope() as db:  # the files it was made of are not cleaned away
        from clipforge.db.models import StudioProject
        db.add(row := StudioProject(kind="video", title="x", doc=one))
        db.flush()
        assert {film, it["asset"], it["matte"]["asset"]} <= editor.used(db)
        db.delete(row)


def test_a_joined_clip_that_fills_the_picture_needs_no_cut_out(film, owner_client):  # noqa: F811
    doc = {"kind": "video", "w": 320, "h": 180, "fps": 25, "tracks": [{"type": "visual", "items": [{"id": "v", "type": "video", "asset": film, "start": 0, "duration": 0.5}, {"id": "w", "type": "video", "asset": film, "start": 0.5, "duration": 0.5, "in": 1}]}]}
    it = _job(owner_client, what="join", doc=doc, items=["v", "w"])["item"]
    assert "matte" not in it and "cutout" not in it


# ------------------------------------------------------------------ RAW photos
def _raw(tmp_path, *, turn: int = 1, sizes=((1600, 1000), (160, 100)), name: str = "IMG_1.CR2"):
    """What a camera writes: a TIFF head, a small and a large finished picture, and the data of the sensor."""
    head = b"II*\0" + struct.pack("<I", 8) + struct.pack("<H", 1) + struct.pack("<HHIHH", 0x0112, 3, 1, turn, 0) + struct.pack("<I", 0)
    body = bytearray(head + b"\0" * 64)
    for w, h in sizes:
        im = np.zeros((h, w, 3), np.uint8)
        im[: h // 2] = (255, 0, 0)
        buf = io.BytesIO()
        Image.fromarray(im).save(buf, "JPEG", quality=90)
        body += buf.getvalue() + b"\0" * 32
    body += b"\xff\xd8\xff\xc3\x00\x0b" + np.random.default_rng(1).integers(0, 255, 60000, np.uint8).tobytes()
    out = tmp_path / name
    out.write_bytes(body)
    return out


def test_the_large_picture_comes_out_of_a_raw_file(tmp_path):
    assert raw_photo.to_jpg(_raw(tmp_path, sizes=((160, 100), (1600, 1000))), tmp_path / "a.jpg") == (1600, 1000)
    assert raw_photo.to_jpg(_raw(tmp_path, turn=6), tmp_path / "b.jpg") == (1000, 1600)
    im = np.asarray(Image.open(tmp_path / "b.jpg"))
    assert im[800, 900, 0] > 200 and im[800, 100, 0] < 50  # held upright: what was on top is on the right in the file
    with pytest.raises(raw_photo.NoPicture):
        raw_photo.to_jpg(_raw(tmp_path, sizes=((160, 100),)), tmp_path / "c.jpg")


def test_a_raw_file_can_be_added_like_a_photo(tmp_path, owner_client):
    r = owner_client.post("/api/chat/upload", files={"file": ("DSC_7.NEF", _raw(tmp_path).read_bytes(), "application/octet-stream")})
    assert r.status_code == 200, r.text
    about = editor.about(r.json()["asset_id"])
    assert r.json()["filename"] == "DSC_7.jpg" and (about["type"], about["width"], about["height"]) == ("image", 1600, 1000)
    bad = owner_client.post("/api/chat/upload", files={"file": ("x.arw", b"II*\0" + b"\0" * 5000, "application/octet-stream")})
    assert bad.status_code == 400 and "RAW" in bad.text


# ------------------------------------------------------------------ the same for many
def test_one_design_for_many_photos_and_names(tmp_path, owner_client):
    photos = []
    for n in range(3):
        im = scene(600, 400)[0].copy()
        im[:] = ((220, 0, 0), (0, 220, 0), (0, 0, 220))[n]
        cv2.imwrite(str(tmp_path / f"p{n}.png"), im[..., ::-1])
        photos.append(_store(tmp_path / f"p{n}.png"))
    doc = {"kind": "picture", "w": 400, "h": 400, "tracks": [{"type": "visual", "items": [{"id": "p", "type": "image", "asset": photos[0]}, {"id": "n", "type": "text", "text": "Ali", "size": 0.1}]}]}
    r = _job(owner_client, what="many", doc=doc, item="p", files=photos)
    assert r["made"] == 3 and not r["failed"]
    z = zipfile.ZipFile(io.BytesIO(owner_client.get(r["url"]).content))
    assert len(set(z.namelist())) == 3
    seen = [np.asarray(Image.open(io.BytesIO(z.read(n))))[20, 20] for n in z.namelist()]
    assert [int(np.argmax(s)) for s in seen] == [0, 1, 2]
    r = _job(owner_client, what="many", doc=doc, item="n", lines=["Sara", "", "Bilal / Khan", "Sara"], how="png")
    z = zipfile.ZipFile(io.BytesIO(owner_client.get(r["url"]).content))
    assert z.namelist() == ["Sara.png", "Bilal Khan.png", "Sara 2.png"]
    assert z.read("Sara.png") == z.read("Sara 2.png") != z.read("Bilal Khan.png")
    with pytest.raises(editor.EditorError):
        editor_pro.many(editor_smart.Ctx(), doc, "n", lines=[" "])


# ------------------------------------------------------------------ print
def test_inks():
    im = np.array([[[255, 255, 255], [0, 0, 0], [128, 128, 128], [255, 0, 0], [0, 0, 120]]], np.uint8)
    white, black, grey, red, navy = print_pdf.inks(im)[0].astype(int)
    assert white.sum() == 0 and black[3] == 255 and black.sum() <= 3 * 255 + 2 and red.tolist() == [0, 255, 255, 0]
    assert np.ptp(grey[:3]) <= 1 and grey[3] > 20 and navy[0] > navy[2]
    assert (print_pdf.inks(np.random.default_rng(0).integers(0, 255, (50, 50, 3), np.uint8)).astype(int).sum(2) <= 3 * 255 + 3).all()


def test_a_page_for_the_print_shop(owner_client):
    p = owner_client.post("/api/editor/projects", json={"kind": "picture", "title": "Flyer"}).json()
    doc = {**p["doc"], "w": 1080, "h": 1528, "background": {"type": "colour", "colour": "#FF0000"}}
    assert owner_client.put(f"/api/editor/projects/{p['id']}", json={"doc": doc, "revision": p["revision"]}).status_code == 200
    r = owner_client.post(f"/api/editor/projects/{p['id']}/export", json={"ending": "pdf", "paper": "a5"})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["filename"] == "Flyer.pdf" and out["print"] == {"mm": [148, 210], "dpi": 300, "edge": 3}
    data = owner_client.get(out["url"]).content
    media, trim = ([float(x) for x in re.search(rb"/%s \[([^\]]+)\]" % k, data).group(1).split()] for k in (b"MediaBox", b"TrimBox"))
    assert abs(media[2] / 72 * 25.4 - 154) < 0.1 and abs((trim[2] - trim[0]) / 72 * 25.4 - 148) < 0.1 and b"/DeviceCMYK" in data
    start = data.index(b"\xff\xd8\xff")
    im = Image.open(io.BytesIO(data[start:]))
    assert im.mode == "CMYK" and abs(im.size[0] - round(154 / 25.4 * 300)) < 5
    plain = owner_client.post(f"/api/editor/projects/{p['id']}/export", json={"ending": "pdf", "paper": "card", "edge": False}).json()
    assert plain["print"]["edge"] == 0 and max(plain["print"]["mm"]) <= 85.1


# ------------------------------------------------------------------ large Photoshop files, HDR
def test_a_photoshop_file_sent_in_pieces(tmp_path, owner_client):
    from clipforge.studio import psd

    layer = psd.Layer("Red", 0, 0, np.dstack([np.full((80, 120), v, np.uint8) for v in (200, 0, 0, 255)]))
    psd.write(tmp_path / "a.psd", 120, 80, [layer], layer.im[..., :3])
    data = (tmp_path / "a.psd").read_bytes()
    s = owner_client.post("/api/uploads", json={"filename": "Poster.psd", "size": len(data), "purpose": "photoshop"}).json()
    assert owner_client.put(f"/api/uploads/{s['upload_id']}?offset=0", content=data).status_code == 200
    r = owner_client.post("/api/editor/photoshop/from-upload", json={"upload_id": s["upload_id"]})
    assert r.status_code == 200 and r.json()["title"] == "Poster" and r.json()["doc"]["tracks"][0]["items"][0]["name"] == "Red"
    assert owner_client.post("/api/uploads", json={"filename": "a.exe", "size": 5, "purpose": "photoshop"}).status_code == 400


def test_words_of_a_photoshop_file_can_be_written_anew(monkeypatch, tmp_path):
    from clipforge.studio import psd

    text = "Summer Sale\\rtoday".replace("\\r", "\r").encode("utf-16-be")
    font = b"\xfe\xff" + "Montserrat-Bold".encode("utf-16-be").replace(b"(", b"\\(")
    engine = b"/EngineDict << /ParagraphRun << /Justification 2 >> /StyleRun << /RunArray [ << /StyleSheet << /StyleSheetData << /Font 1 /FontSize 60.0 /FillColor << /Type 1 /Values [ 1.0 .8 0.0 .2 ] >> >> >> >> ] >> >> /ResourceDict << /FontSet [ << /Name (\xfe\xff\0A) >> << /Name (" + font + b") >> ] >>"
    block = b"\0\1" + b"\0" * 60 + b"\0\0\0\0Txt TEXT" + struct.pack(">I", len(text) // 2 + 1) + text + b"\0\0" + b"\0\0\0\x0aEngineDatatdta" + struct.pack(">I", len(engine)) + engine
    w = psd._words(block)
    assert w == psd.Words("Summer Sale\ntoday", "Montserrat-Bold", "#CC0033", "center")
    assert psd._words(b"nothing") is None and psd._words(b"Txt TEXT\0\0") is None and psd._words(block[:90]) is not None
    im = np.zeros((90, 300, 4), np.uint8)
    im[..., 3] = 255
    monkeypatch.setattr(psd, "read", lambda _p: (800, 600, [psd.Layer("Title", 200, 100, im, words=w)]))
    it = document.clean(editor_smart.open_psd(b"x", "a"))["tracks"][0]["items"][0]
    assert it["type"] == "image" and it["letters"]["font"] == "montserrat" and it["letters"]["fill"]["colour"] == "#CC0033"
    seen = _drawn(document.item({**it["letters"], "type": "text", "x": it["x"], "y": it["y"]}, picture=True), w=800, h=600)
    ys, xs = np.nonzero(seen.max(2) > 60)
    assert xs.min() >= 190 and xs.max() <= 510 and np.ptp(xs) > 200 and abs((ys.min() + ys.max()) / 2 - 145) < 15


@pytest.mark.skipif(not ffmpeg_tools.normal_light("hlg"), reason="this FFmpeg can't convert HDR")
@pytest.mark.parametrize(("kind", "trc"), [("hlg", "arib-std-b67"), ("pq", "smpte2084")])
def test_hdr_from_a_phone_keeps_its_colours(tmp_path, kind, trc):
    im = np.zeros((180, 320, 3), np.uint8)
    im[:, :80], im[:, 80:160], im[:, 160:240], im[:, 240:] = (190, 60, 50), (60, 150, 70), (50, 80, 170), (128, 128, 128)
    Image.fromarray(im).save(tmp_path / "a.png")
    src = tmp_path / "hdr.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(tmp_path / "a.png"), "-t", "1", "-r", "25", "-vf",
                    f"format=gbrp,setparams=color_primaries=bt709:color_trc=bt709:colorspace=gbr:range=pc,zscale=t=linear:npl=203,format=gbrpf32le,zscale=p=bt2020:t={trc}:m=bt2020nc:r=tv:npl=203,format=yuv420p10le",
                    "-c:v", "libx265", "-x265-params", "log-level=error", "-crf", "12", "-color_trc", trc, "-color_primaries", "bt2020", "-colorspace", "bt2020nc", str(src)], check=True)
    info = ffmpeg_tools.probe(src)
    assert info.hdr == kind
    ffmpeg_tools.make_mezzanine(src, tmp_path / "m.mp4", info)
    after = ffmpeg_tools.probe(tmp_path / "m.mp4")
    assert after.hdr == ""
    asset = _store(src)
    assert editor.about(asset)["ready"] is False  # browsers show it pale: they get the light copy
    doc = document.clean({"kind": "video", "w": 320, "h": 180, "fps": 25, "tracks": [{"type": "visual", "items": [{"type": "video", "asset": asset, "start": 0, "duration": 0.8}]}]})
    with editor.sources() as s:
        got = Composer(doc, s).frame(0.4)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp_path / "m.mp4"), "-frames:v", "1", "-vf", "scale=in_color_matrix=bt709,format=rgb24", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    for seen in (got, np.frombuffer(raw, np.uint8).reshape(180, 320, 3)):
        for x in (40, 120, 200, 280):
            assert abs(seen[90, x].astype(int) - im[90, x].astype(int)).max() < 26, (x, seen[90, x], im[90, x])


def test_ordinary_videos_are_left_alone(film):  # noqa: F811
    assert ffmpeg_tools.probe(editor.file_of(film)).hdr == "" and ffmpeg_tools.normal_light("") == ""


