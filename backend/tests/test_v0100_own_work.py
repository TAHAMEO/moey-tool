"""0.10.0: is a clip original enough, and the version edited by hand becomes the clip and goes out with its posts."""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from clipforge.db.base import session_scope
from clipforge.db.models import Clip, MediaAsset, OutputPackage, Project, Render, Source
from clipforge.services import clip_edits, covers, editor, own_work
from tests.test_publishing import _make_package


@pytest.fixture
def clip(tmp_path):
    """A clip with a post, cut from somebody else's video."""
    package_id = _make_package(tmp_path, "youtube", seconds=4.0)
    with session_scope() as db:
        c = db.get(Clip, db.get(OutputPackage, package_id).clip_id)
        source = db.get(Source, c.source_id)
        source.platform, source.access_detail = "youtube", {"owned": False}
        project = db.get(Project, c.project_id)
        project.source_id, project.request = source.id, {}
        return SimpleNamespace(id=c.id, package=package_id, project=c.project_id, source=source.id)


def _check(ref) -> dict:
    with session_scope() as db:
        return own_work.check(db, db.get(Clip, ref.id), db.get(Project, ref.project), db.get(Source, ref.source), covers.newest(db, ref.id))


def _added(name: str, mime: str = "audio/webm", kind: str = "upload") -> str:
    with session_scope() as db:
        row = MediaAsset(kind=kind, storage_key=f"test/{uuid.uuid4()}", mime=mime, size_bytes=1, info={"filename": name})
        db.add(row)
        db.flush()
        return str(row.id)


def _edited(ref, *more: dict) -> None:
    """The clip as it is after the owner put these things on it in the editor."""
    with session_scope() as db:
        old = covers.newest(db, ref.id)
        doc = {"kind": "video", "w": 1080, "h": 1920, "fps": 30, "tracks": [
            {"type": "visual", "items": [{"type": "video", "asset": str(old.video_asset_id), "start": 0, "duration": 20, "in": 0}]},
            {"type": "visual", "items": [i for i in more if i["type"] != "audio"]}, {"type": "audio", "items": [i for i in more if i["type"] == "audio"]}]}
        row = editor.new(db, doc, clip_id=ref.id)
        old.edit_decisions = {**(old.edit_decisions or {}), "by_hand": {"studio_id": str(row.id)}}


def test_plain_clip_of_someone_else_is_too_little(clip):
    out = _check(clip)
    assert (out["whose"], out["level"], out["points"]) == ("others", "little", 0)
    assert out["add"][0]["key"] == "voice" and len(out["add"]) == 3 and out["note"]


@pytest.mark.parametrize("change", [
    {"caption_style": "bold", "edit_style": "hype", "music": "auto", "punch_in": True, "template": "comic"},
    {"speech": {"mode": "over", "text": "short words"}},
])
def test_looks_and_captions_count_nothing(clip, change):
    with session_scope() as db:
        c = db.get(Clip, clip.id)
        c.features = {**(c.features or {}), "adjust": change}
    assert _check(clip)["points"] == 0


def test_computer_voice_alone_is_never_enough(clip):
    with session_scope() as db:
        c = db.get(Clip, clip.id)
        c.features = {**(c.features or {}), "adjust": {"speech": {"mode": "over", "text": "word " * 60}}}
    out = _check(clip)
    assert 0 < out["points"] < own_work.ENOUGH and out["level"] != "enough"


def test_own_voice_makes_it_enough(clip):
    _edited(clip, {"type": "audio", "asset": _added("My voice 10-22-01.webm"), "start": 2, "duration": 6, "in": 0})
    out = _check(clip)
    assert out["level"] == "enough" and "Your own voice in 30 %" in out["has"][0] and not out["add"]


def test_a_song_or_a_downloaded_video_is_not_own_work(clip):
    _edited(clip, {"type": "audio", "asset": _added("song.mp3"), "start": 0, "duration": 20, "in": 0},
            {"type": "video", "asset": _added("other.mp4", "video/mp4", "mezzanine"), "start": 0, "duration": 15, "in": 0})
    assert _check(clip)["points"] == 0


def test_own_pictures_count_by_how_long_they_show(clip):
    _edited(clip, {"type": "video", "asset": _added("me.mp4", "video/mp4"), "start": 0, "duration": 4, "in": 0},
            {"type": "image", "asset": _added("proof.png", "image/png"), "start": 2, "duration": 3})  # overlaps: 5 s together, not 7
    out = _check(clip)
    assert "25 %" in out["has"][0] and out["level"] == "some"


def test_own_video_and_uploads_need_nothing(clip):
    for change, said in (({"access_detail": {"owned": True}}, "yours"), ({"platform": "upload", "access_detail": {}}, "file")):
        with session_scope() as db:
            for k, v in change.items():
                setattr(db.get(Source, clip.source), k, v)
        out = _check(clip)
        assert (out["whose"], out["level"], out["add"]) == (said, "yours", [])


def test_permission_does_not_make_it_original_and_the_owner_can_say_whose_it_is(clip, owner_client):
    with session_scope() as db:
        db.get(Project, clip.project).request = {"automation": {"rights": "permission"}, "keep": 1}
    assert _check(clip)["level"] == "little"
    assert owner_client.patch(f"/api/projects/{clip.project}", json={"mine": True}).status_code == 200
    seen = owner_client.get(f"/api/projects/{clip.project}").json()
    assert seen["clips"][0]["own_work"]["level"] == "yours" and seen["request"]["keep"] == 1
    owner_client.patch(f"/api/projects/{clip.project}", json={"mine": False})
    assert _check(clip)["level"] == "little"


def test_put_together_anew_counts_something(clip):
    with session_scope() as db:
        db.get(Clip, clip.id).editorial = {"segments": [{"start_s": a, "end_s": a + 6} for a in (100, 20, 300)]}
    out = _check(clip)
    assert "3 places" in out["has"][0] and out["level"] != "enough"


# ------------------------------------------------------------------ the edited version is the one that is posted
def test_the_version_edited_by_hand_goes_out_and_undo_brings_the_old_one_back(clip, owner_client):
    with session_scope() as db:
        old = covers.newest(db, clip.id).id
        row = editor.from_clip(db, db.get(Clip, clip.id))
        doc = {**row.doc, "w": 1080, "h": 1920}
        doc["tracks"][1]["items"] = [{"type": "text", "text": "My view", "start": 0, "duration": 2}]
        row.doc = doc
        studio = row.id
    assert owner_client.post(f"/api/editor/projects/{studio}/use").json()["error"]["code"] == "not_exported"
    made = editor.export_video(studio, quality="good", progress=lambda *_: None, stop=lambda: False)
    r = owner_client.post(f"/api/editor/projects/{studio}/use")
    assert r.status_code == 200 and r.json()["posts"] == 1, r.text
    with session_scope() as db:
        render = db.get(Render, db.get(OutputPackage, clip.package).render_id)
        assert str(render.video_asset_id) == made["asset_id"] and render.quality_report["passed"]
        assert db.get(Render, old).status == "superseded"
        assert clip_edits.step_version(db, db.get(Clip, clip.id)) is None  # nothing has to be made again
    with session_scope() as db:
        assert db.get(OutputPackage, clip.package).render_id == old
        assert clip_edits.step_version(db, db.get(Clip, clip.id), redo=True) is None
    with session_scope() as db:
        assert str(db.get(Render, db.get(OutputPackage, clip.package).render_id).video_asset_id) == made["asset_id"]


def test_a_quick_look_cannot_be_posted(clip, owner_client):
    with session_scope() as db:
        studio = editor.from_clip(db, db.get(Clip, clip.id)).id
        db.get(editor.StudioProject, studio).doc = {**db.get(editor.StudioProject, studio).doc, "w": 1080, "h": 1920}
    editor.export_video(studio, quality="draft", progress=lambda *_: None, stop=lambda: False)
    r = owner_client.post(f"/api/editor/projects/{studio}/use")
    assert r.status_code == 409 and "Good" in r.json()["error"]["message"]
