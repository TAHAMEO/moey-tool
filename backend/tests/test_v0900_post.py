"""0.9.0: LinkedIn, Threads and Bluesky through Zernio, clips from the owner's own new videos, what works for other channels,
and a clip handed over to Premiere Pro or DaVinci Resolve."""

from __future__ import annotations

import io
import subprocess
import uuid
import zipfile
from xml.etree import ElementTree as ET

import numpy as np
import pytest

from clipforge import automation
from clipforge.db.models import AutomationRun, Clip, Job, MediaAsset, OutputPackage, Project, Render, Source
from clipforge.handlers.video_workflow import apply_variant
from clipforge.media.metadata import PlatformCopy
from clipforge.platforms import zernio
from clipforge.platforms.names import TEXT_MAX, fit_text
from clipforge.publishing import by_hand, zernio_publish
from clipforge.services import app_settings, channels, packaging
from clipforge.storage import get_storage
from tests.test_publishing import _make_package, _publish
from tests.test_zernio import _through, ended, fake, go, sign_in  # noqa: F401

LONG = "I lost forty thousand dollars in one year and nobody told me the truth about it. " * 9


# ------------------------------------------------------------------ the texts
def test_a_text_is_cut_at_a_word_and_keeps_its_hashtags():
    out = fit_text(LONG + "\n\n#money #truth", 300)
    assert len(out) <= 300 and out.endswith("#money #truth") and "…\n\n" in out and "  " not in out
    assert fit_text("short", 300) == "short"


@pytest.mark.parametrize(("platform", "tags"), [("linkedin", 3), ("threads", 1), ("bluesky", 2)])
def test_each_place_gets_a_text_of_its_length(platform, tags):
    fields = {f: "" for f in PlatformCopy.__dataclass_fields__}
    copy = PlatformCopy(**{**fields, "youtube_title": "How I lost it all #shorts", "youtube_tags": [], "instagram_caption": f"{LONG}\n\n#a #b #c #d", "instagram_hashtags": ["#a", "#b", "#c", "#d"]})
    got = copy.for_platform(platform)
    assert len(got["caption"]) <= TEXT_MAX[platform] and got["caption"].endswith(" ".join(["#a", "#b", "#c"][:tags])) and len(got["hashtags"]) == tags
    if platform == "bluesky":
        assert got["caption"].startswith("How I lost it all") and "#shorts" not in got["caption"]
    package = OutputPackage(platform=platform, title="x", caption="y")
    apply_variant(package, {"title": "Another", "instagram_caption": f"{LONG}\n\n#a #b #c #d", "youtube_description": "", "hashtags": {"instagram": ["#a", "#b", "#c", "#d"]}})
    packaging._add(package, "#ad")
    assert len(package.caption) <= TEXT_MAX[platform] and package.caption.endswith("#ad") and len(package.hashtags) == tags


# ------------------------------------------------------------------ connecting and posting
def test_three_more_places_with_the_same_sign_in(owner_client, fake):  # noqa: F811
    fake.card = True
    url = sign_in(owner_client, fake, "linkedin", "threads", "bluesky")
    for platform in ("linkedin", "threads", "bluesky"):
        assert fake.connections[url.rsplit("/", 1)[-1]]["platform"] == platform
        url = go(owner_client, fake.approve(url))
    assert ended(url) == {"connected": "linkedin,threads,bluesky"}


@pytest.mark.parametrize("platform", ["linkedin", "threads", "bluesky"])
def test_a_clip_goes_out_there(owner_client, fake, tmp_path, platform):  # noqa: F811
    account = _through(owner_client, fake, platform)
    job = _publish(_make_package(tmp_path, platform))
    assert job.status_label == "Published"
    (post,) = fake.posts.values()
    (leg,) = post["request"]["platforms"]
    assert leg["platform"] == platform and leg["accountId"] == zernio.remote_id(account) and post["request"]["content"]
    assert set(leg["platformOptions"]) <= ({"langs"} if platform == "bluesky" else set())


def test_a_big_clip_is_made_smaller_for_bluesky(tmp_path, monkeypatch):
    big = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=360x640:r=30:d=6", "-f", "lavfi", "-i", "sine=d=6", "-c:v", "libx264", "-b:v", "6M", "-minrate", "6M", "-c:a", "aac", str(big)], check=True)
    monkeypatch.setattr(zernio_publish, "BLUESKY_BYTES", 1_200_000)
    small = zernio_publish._light(big)
    assert small != big and small.stat().st_size <= 1_200_000 and zernio_publish._light(big) == small
    monkeypatch.setattr(zernio_publish, "BLUESKY_BYTES", 10**9)
    assert zernio_publish._light(big) == big
    assert by_hand.UPLOAD_PAGES.keys() == by_hand.LINKS.keys() == TEXT_MAX.keys()


# ------------------------------------------------------------------ the owner's own new videos
def _rows(*ids: str, seconds: float = 900, live=None) -> list[dict]:
    return [{"id": i, "title": f"Video {i}", "seconds": seconds, "views": 10, "live": live, "url": f"https://www.youtube.com/watch?v={i}", "channel": "Omar", "channel_id": "UC" + "a" * 22} for i in ids]


def test_only_videos_that_are_new_become_clips(owner_client, db, monkeypatch):
    app_settings.update_section(db, "automation", {"new_uploads": True, "own_channel": "https://www.youtube.com/@omar/videos", "auto_publish": True})
    db.commit()
    first = automation.own_channel(lister=lambda *a, **k: _rows("old00000001", "old00000002"))
    assert first["new"] == 0 and "Watching Omar" in first["note"], "switching it on starts nothing old"
    assert automation.own_channel(lister=lambda *a, **k: _rows("old00000001"))["new"] == 0
    page = [*_rows("live0000001", live="is_live"), *_rows("short000001", seconds=40), *_rows("new00000002", "new00000001"), *_rows("old00000001")]
    got = automation.own_channel(lister=lambda *a, **k: page)
    assert got["new"] == 2
    db.expire_all()
    made = [db.get(Project, uuid.UUID(p)) for p in got["projects"]]
    assert [p.title for p in made] == ["Video new00000001", "Video new00000002"], "the older one first"
    assert made[0].request["auto_publish"] is True and made[0].request["rights_cleared"] == "owned" and "credit" not in made[0].request and made[0].request["focus"] is None
    assert automation.own_channel(lister=lambda *a, **k: page)["new"] == 0, "never twice"
    assert automation.own_channel(lister=lambda *a, **k: _rows("live0000001"))["new"] == 1, "the live stream, once it is a finished video"
    assert db.query(AutomationRun).filter_by(trigger="new_video").count() == 2 and automation.due(db) is False


def test_a_new_video_that_could_not_start_is_tried_again(db, owner_client, monkeypatch):
    app_settings.update_section(db, "automation", {"new_uploads": True, "own_channel": "@omar"})
    db.commit()
    automation.own_channel(lister=lambda *a, **k: _rows("old00000001"))
    real = automation._start
    monkeypatch.setattr(automation, "_start", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no disk")))
    assert automation.own_channel(lister=lambda *a, **k: _rows("new00000009"))["new"] == 0
    monkeypatch.setattr(automation, "_start", real)
    assert automation.own_channel(lister=lambda *a, **k: _rows("new00000009"))["new"] == 1


def test_the_routes_say_what_is_missing(owner_client, db):
    assert owner_client.post("/api/automation/own-channel").status_code == 409
    owner_client.patch("/api/settings/automation", json={"new_uploads": True})
    r = owner_client.post("/api/automation/own-channel")
    assert r.status_code == 422 and "link of your channel" in r.json()["error"]["message"]
    owner_client.patch("/api/settings/automation", json={"own_channel": "youtube.com/@omar"})
    assert owner_client.post("/api/automation/own-channel").status_code == 200
    assert owner_client.get("/api/automation").json()["own_channel"] == {"channel": None, "name": None, "looked_at": None}


@pytest.mark.parametrize(("link", "page"), [("@omar", "https://www.youtube.com/@omar"), ("youtube.com/@omar/shorts?x=1", "https://www.youtube.com/@omar"),
                                            ("UC" + "b" * 22, "https://www.youtube.com/channel/UC" + "b" * 22), ("https://m.youtube.com/c/Omar", "https://www.youtube.com/c/Omar")])
def test_channel_links(link, page):
    assert channels.page(link) == page
    for bad in ("https://www.youtube.com/watch?v=abcdefghijk", "https://evil.example/@omar", "omar", ""):
        with pytest.raises(channels.ChannelError):
            channels.page(bad)


# ------------------------------------------------------------------ what works for others
def test_the_strong_videos_of_other_channels_and_what_they_share(owner_client, db):
    dull = [{"id": f"d{k}", "title": f"My day in the city part {k} with all my good friends", "seconds": 900, "views": 1000 + k, "url": "u", "channel": "A"} for k in range(20)]
    hot = [{"id": f"h{k}", "title": f"Why did I lose ${k}000?", "seconds": 300, "views": 9000 + k * 1000, "url": "u", "channel": "A"} for k in range(5)]
    report = channels.look(["@a", "@broken"], lister=lambda link, tab, most: (_ for _ in ()).throw(channels.ChannelError("gone")) if link == "@broken" else ([*dull, *hot] if tab == "videos" else dull[:4]))
    videos = report["videos"]
    assert [r["id"] for r in videos["strong"]] == ["h4", "h3", "h2", "h1", "h0"] and videos["strong"][0]["times"] > 10
    said = " ".join(videos["shared"])
    assert "a question" in said and "shorter than the others: 5 minutes instead of 15 minutes" in said and "Their titles are shorter" in said
    assert report["shorts"]["strong"] == [], "four videos are too few to say anything"
    assert report["channels"][1]["error"] == "gone"
    assert owner_client.get("/api/automation/channels").json()["report"]["videos"]["strong"][0]["id"] == "h4"
    r = owner_client.post("/api/automation/channels", json={"links": ["@omar", "youtube.com/@omar", "@sana"]})
    db.expire_all()
    assert db.get(Job, uuid.UUID(r.json()["job_id"])).payload["links"] == ["https://www.youtube.com/@omar", "https://www.youtube.com/@sana"]
    assert owner_client.post("/api/automation/channels", json={"links": ["nonsense"]}).status_code == 422


# ------------------------------------------------------------------ for Premiere and DaVinci
def _picture(path, at: float) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{at:.3f}", "-i", str(path), "-frames:v", "1", "-vf", "scale=64:36", "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).astype(float)


def _finished_clip(db, tmp_path, keep) -> Clip:
    storage = get_storage()
    source = Source(platform="upload", source_type="file", external_id=uuid.uuid4().hex, source_metadata={"duration": 40})
    db.add(source)
    db.flush()
    project = Project(source_id=source.id, title="Talk", request={}, status="ready")
    db.add(project)
    db.flush()

    def keepfile(kind, name, *args):
        f = tmp_path / name
        subprocess.run(["ffmpeg", "-y", "-v", "error", *args, str(f)], check=True)
        key = f"t/{uuid.uuid4().hex}/{name}"
        storage.put_file(f, key)
        row = MediaAsset(kind=kind, storage_key=key, source_id=source.id, size_bytes=storage.local_path(key).stat().st_size, sha256="x", duration_s=40.0, width=640, height=360, info={})
        db.add(row)
        db.flush()
        return row

    keepfile("mezzanine", "m.mp4", "-f", "lavfi", "-i", "testsrc=s=640x360:r=30000/1001:d=40", "-f", "lavfi", "-i", "sine=d=40", "-c:v", "libx264", "-g", "60", "-pix_fmt", "yuv420p", "-c:a", "aac")
    video = keepfile("clip", "f.mp4", "-f", "lavfi", "-i", "testsrc=s=360x640:r=30:d=9", "-f", "lavfi", "-i", "sine=d=9", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")
    clip = Clip(project_id=project.id, source_id=source.id, rank=1, start_s=keep[0][0], end_s=keep[-1][1], title="My best: tip?")
    db.add(clip)
    db.flush()
    db.add(Render(clip_id=clip.id, aspect="9:16", status="done", video_asset_id=video.id, edit_decisions={"kept_intervals": keep}))
    db.commit()
    return clip


def test_the_cuts_open_in_other_editing_programs(owner_client, db, tmp_path):
    keep = [[17.3, 20.1], [23.0, 26.4], [30.5, 33.3]]
    clip = _finished_clip(db, tmp_path, keep)
    r = owner_client.get(f"/api/clips/{clip.id}/handover")
    assert r.status_code == 200, r.text
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert {n.split("/")[1] for n in z.namelist()} == {"READ ME.txt", "timeline.xml", "recording.mp4", "finished.mp4"} and "?" not in z.namelist()[0]
    z.extractall(tmp_path / "out")
    folder = next((tmp_path / "out").iterdir())
    root = ET.fromstring((folder / "timeline.xml").read_text())
    video = root.find("sequence/media/video")
    items = video.findall("track")[0].findall("clipitem")
    assert len(items) == 3 and root.findtext("sequence/rate/timebase") == "30" and root.findtext("sequence/rate/ntsc") == "TRUE"
    fps = 30000 / 1001
    source = next(p for p in db.query(MediaAsset).filter_by(kind="mezzanine", source_id=clip.source_id))
    at = 0
    for item, (a, b) in zip(items, keep, strict=True):
        start, end, first, last = (int(item.findtext(t)) for t in ("start", "end", "in", "out"))
        assert start == at and end - start == last - first and abs((end - start) / fps - (b - a)) < 0.05
        at = end
        same = _picture(folder / "recording.mp4", (first + 0.5) / fps)
        there = _picture(get_storage().local_path(source.storage_key), a + 0.5 / fps)
        assert np.abs(same - there).mean() < 6, "the cut begins on another picture"
    assert float(items[0].findtext("filter/effect/parameter/value")) == pytest.approx(177.78, abs=0.1), "the recording fills the upright picture"
    top = video.findall("track")[1].find("clipitem")
    assert top.findtext("enabled") == "FALSE" and len(root.findall("sequence/media/audio/track")) == 1
    ids = {e.get("id") for e in root.iter("clipitem")}
    assert all(link.text in ids for link in root.iter("linkclipref")) and len([f for f in root.iter("file") if f.find("pathurl") is not None]) == 2


def test_an_unfinished_clip_cannot_be_handed_over(owner_client, db, tmp_path):
    clip = _finished_clip(db, tmp_path, [[1.0, 5.0]])
    db.query(Render).filter_by(clip_id=clip.id).delete()
    db.commit()
    r = owner_client.get(f"/api/clips/{clip.id}/handover")
    assert r.status_code == 409 and "Finish the clip first" in r.json()["error"]["message"]
