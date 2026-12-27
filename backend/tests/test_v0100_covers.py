"""0.10.0: the thumbnail makes itself, attaches itself and is published with the video, on every platform."""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import cv2
import numpy as np
import pytest
from sqlalchemy import select

from clipforge.db.base import session_scope
from clipforge.db.models import (
    Clip,
    MediaAsset,
    OutputPackage,
    Publication,
    Render,
    StudioProject,
    StudioVersion,
)
from clipforge.media import ffmpeg_tools
from clipforge.publishing import service
from clipforge.services import app_settings, covers, editor
from clipforge.storage import get_storage
from clipforge.studio import auto, templates
from tests.conftest import connect
from tests.test_publishing import _make_package, _publish
from tests.test_social_platforms import _account, _later, social  # noqa: F401 - a fixture


def _clip_of(package_id: uuid.UUID) -> uuid.UUID:
    with session_scope() as db:
        return db.get(OutputPackage, package_id).clip_id


def _file(asset_id: str) -> Path:
    with session_scope() as db:
        return get_storage().local_path(db.get(MediaAsset, uuid.UUID(asset_id)).storage_key)


def _frame(video: Path, t: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=270:480", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(480, 270, 3).astype(np.float32)


def _picture(path: Path) -> np.ndarray:
    return cv2.resize(cv2.imread(str(path))[..., ::-1], (270, 480), interpolation=cv2.INTER_AREA).astype(np.float32)


def _far(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.abs(a - b).mean())


@pytest.fixture
def made(tmp_path):
    """Makes a clip with a post for a platform and gives it its designed thumbnail."""
    def go(platform: str, seconds: float = 2.0):
        package_id = _make_package(tmp_path, platform, seconds=seconds)
        return package_id, covers.make(_clip_of(package_id))
    return go


def test_it_attaches_itself_to_the_video_and_the_post(owner_client, made):
    package_id, out = made("instagram")
    assert "compete" in out["headline"].lower() and out["design"] in templates.DESIGNS and out["packages"] == 1
    with session_scope() as db:
        package = db.get(OutputPackage, package_id)
        render = db.get(Render, package.render_id)
        assert str(package.cover_asset_id) == str(render.thumbnail_asset_id) == out["tall"]["asset_id"]
        tall, wide = (db.get(MediaAsset, uuid.UUID(out[k]["asset_id"])) for k in ("tall", "wide"))
        assert (tall.width, tall.height) == (1080, 1920) and (wide.width, wide.height) == (1280, 720)
        assert tall.info["frame_time"] == 0.5 and tall.size_bytes < 2_000_000
        assert {p.cover for p in db.execute(select(StudioProject)).scalars()} == {"tall", "wide"}
    assert owner_client.get(out["tall"]["url"]).status_code == 200


def test_the_thumbnail_inside_the_video(made):
    package_id, out = made("tiktok")
    with session_scope() as db:
        render = db.get(Render, db.get(OutputPackage, package_id).render_id)
        video = get_storage().local_path(db.get(MediaAsset, render.video_asset_id).storage_key)
    cover = _file(out["tall"]["asset_id"])
    sent, at = covers.into_video(video, cover)
    before, after = ffmpeg_tools.probe(video), ffmpeg_tools.probe(sent)
    assert (after.width, after.height, after.audio_codec) == (before.width, before.height, before.audio_codec) and abs(after.fps - before.fps) < 0.01
    assert 0.1 < after.duration_s - before.duration_s < 0.3 and before.duration_s < at < after.duration_s
    assert _far(_frame(sent, at), _picture(cover)) < 6  # the cover, in its own colours
    assert _far(_frame(sent, 1.0), _frame(video, 1.0)) < 6  # the video itself looks as before
    assert _far(_frame(sent, 1.9), _picture(cover)) > 20  # and the cover is not in it before its end
    stamp = sent.stat().st_mtime_ns
    assert covers.into_video(video, cover) == (sent, at) and sent.stat().st_mtime_ns == stamp  # made once


def test_youtube_gets_it_after_processing(platforms, made):
    connect("youtube", "UC_OWNER")
    package_id, out = made("youtube")
    job = _publish(package_id)
    assert job.status == "completed", job.error
    (sent,) = platforms.thumbnails.values()
    assert sent == _file(out["tall"]["asset_id"]).read_bytes()  # upright, as Shorts show it
    paths = [r["path"] for r in platforms.requests]
    asked = [i for i, r in enumerate(platforms.requests) if r["path"] == "/youtube/v3/videos" and "processingDetails" in r["query"].get("part", "")]
    assert asked and asked[0] < paths.index("/upload/youtube/v3/thumbnails/set")
    with session_scope() as db:
        assert db.execute(select(Publication)).scalar_one().verification["thumbnail_set"] is True


def test_instagram_gets_it_inside_the_reel(platforms, made, monkeypatch):
    monkeypatch.setattr(service, "IG_POLL_INTERVAL_S", 0.05)
    connect("instagram", platforms.ig_user_id, meta={"account_type": "BUSINESS", "username": "owner_reels"})
    package_id, out = made("instagram")
    job = _publish(package_id)
    assert job.status == "completed", job.error
    params = next(iter(platforms.containers.values()))["params"]
    sent, at = covers.into_video(*_both(package_id, out))
    assert "cover_url" not in params and params["thumb_offset"] == str(int(at * 1000)) and at > 2
    assert next(r for r in platforms.requests if r["path"].startswith("/rupload/"))["size"] == sent.stat().st_size
    with session_scope() as db:
        assert db.execute(select(Publication)).scalar_one().verification["thumbnail"] == "designed"


def _both(package_id, out) -> tuple[Path, Path]:
    with session_scope() as db:
        render = db.get(Render, db.get(OutputPackage, package_id).render_id)
        return get_storage().local_path(db.get(MediaAsset, render.video_asset_id).storage_key), _file(out["tall"]["asset_id"])


def test_tiktok_gets_it_inside_the_video(social, made):  # noqa: F811
    _account("tiktok", "tt-open-1", {"access_token": "tt-access", "refresh_token": "tt-refresh", "expires_at": _later()}, {"username": "moey"})
    with session_scope() as db:
        app_settings.update_section(db, "publishing", {"tiktok_mode": "direct", "tiktok_privacy": "PUBLIC_TO_EVERYONE"})
    package_id, out = made("tiktok")
    job = _publish(package_id)
    assert job.status == "completed", job.error
    _sent, at = covers.into_video(*_both(package_id, out))
    assert next(iter(social.tiktok_uploads.values()))["post_info"]["video_cover_timestamp_ms"] == int(at * 1000) > 2000


def test_facebook_gets_the_picture_and_a_refusal_never_stops_the_reel(social, made):  # noqa: F811
    _account("facebook", "111", {"access_token": "fb-page-111"}, {"page_name": "Moey Clips"})
    package_id, out = made("facebook")
    assert _publish(package_id).status == "completed"
    assert _file(out["tall"]["asset_id"]).read_bytes() in next(iter(social.facebook_reels.values()))["cover"]
    social.facebook_no_covers = True
    second, _ = made("facebook", 2.4)
    assert _publish(second).status == "completed"
    with session_scope() as db:
        row = db.execute(select(Publication).where(Publication.package_id == second)).scalar_one()
        assert row.status == "published" and "Thumbnails" in row.verification["thumbnail_error"]


def test_a_broken_thumbnail_never_stops_a_post(platforms, made, monkeypatch):
    monkeypatch.setattr(service, "IG_POLL_INTERVAL_S", 0.05)
    monkeypatch.setattr(covers, "into_video", lambda *_: (_ for _ in ()).throw(covers.CoverError("no")))
    connect("instagram", platforms.ig_user_id, meta={"account_type": "BUSINESS", "username": "owner_reels"})
    package_id, _ = made("instagram")
    assert _publish(package_id).status == "completed"
    assert next(iter(platforms.containers.values()))["params"]["thumb_offset"] == "500"


def test_changed_by_hand_it_stays_when_the_clip_is_made_again(made):
    package_id, out = made("instagram")
    clip_id = _clip_of(package_id)
    with session_scope() as db:
        row = editor.get(db, uuid.UUID(out["tall"]["studio_id"]))
        doc = editor.describe(row, full=True)["doc"]
        words = next(i for t in doc["tracks"] for i in t["items"] if i["type"] == "text")
        words["text"] = "MY OWN WORDS"
        editor.save(db, row.id, doc, revision=row.revision)
    mine = editor.export_picture(uuid.UUID(out["tall"]["studio_id"]))
    assert mine["posts"] == 1 and mine["asset_id"] != out["tall"]["asset_id"]
    assert covers.after_render(clip_id, automatic=True) == "kept"
    with session_scope() as db:
        assert str(db.get(OutputPackage, package_id).cover_asset_id) == mine["asset_id"]
        assert db.execute(select(StudioVersion)).scalars().first() is not None
    again = covers.make(clip_id, choice=1)  # asked for on purpose: a new one, and the old one stays among the versions
    with session_scope() as db:
        assert str(db.get(OutputPackage, package_id).cover_asset_id) == again["tall"]["asset_id"]
        assert any(v.label == "Before it was made anew" for v in db.execute(select(StudioVersion)).scalars())


def test_after_a_render_it_is_made_unless_switched_off(tmp_path, monkeypatch):
    clip_id = _clip_of(_make_package(tmp_path, "youtube"))
    assert covers.after_render(clip_id, automatic=False) == "off"
    assert covers.after_render(clip_id, automatic=True) == "made"
    monkeypatch.setattr(covers, "make", lambda *_a, **_k: 1 / 0)
    with session_scope() as db:
        clip = db.get(Clip, clip_id)
        clip.features = {}
    assert covers.after_render(clip_id, automatic=True) == "failed"  # said, never raised
    assert covers.after_render(uuid.uuid4(), automatic=True) == "gone"


@pytest.mark.parametrize(("texts", "words"), [
    (["The secret nobody tells you about money"], "The secret *nobody* tells you about money"),
    (["#viral Most people think AI will take their job, but it won't | Podcast"], "Most people think AI will take their *job*"),
    (["So yeah I think that was kind of the thing", "When I was nineteen I lost everything I owned in one night"], "I lost *everything* I owned in one night"),
    (["", ""], ""),
])
def test_headlines(texts, words):
    assert auto.headline(*texts) == words


@pytest.mark.parametrize(("words", "design"), [("5 mistakes that keep you poor", "number"), ("Why does nobody talk about this?", "question"), ("He made 40 lakh in a year", "money")])
def test_the_design_suits_the_words(words, design):
    photo = templates.Photo("00000000-0000-0000-0000-000000000001", 1920, 1080, (0.4, 0.3, 0.6, 0.6), person=0.3)
    assert design in auto.choose(words, photo, faces=1)[:2]
    assert auto.choose("The last level", photo, faces=1, game=auto.is_game("GTA 6 gameplay"))[0] == "neon"


@pytest.mark.parametrize("key", list(templates.DESIGNS))
@pytest.mark.parametrize("size", [(270, 480), (480, 270), (300, 300)])
def test_every_design_keeps_its_words_on_the_picture(key, size):
    """In every shape, with long and short words, also without a face: no line reaches over the edge."""
    from clipforge.studio import drawing

    photo = templates.Photo("background:spotlight", 1920, 1080, None)
    for headline in ("Go", "Nobody ever told me *why* the first year of a business is the hardest one"):
        doc = templates.make(key, templates.Ask(size[0] * 4, size[1] * 4, headline, "Small line", photos=[photo, photo]))
        for it in doc["tracks"][0]["items"]:
            if it["type"] == "text" and it.get("name") == "Headline":
                wide = drawing.layout(it, round(it["size"] * doc["h"]), 10 ** 6)[1]
                assert it["x"] * doc["w"] - wide / 2 > -0.02 * doc["w"] and it["x"] * doc["w"] + wide / 2 < 1.02 * doc["w"], (key, headline)
                assert it["size"] > 0.02, (key, headline)
