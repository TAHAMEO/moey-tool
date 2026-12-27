"""0.10.0: the owner chooses the drive for the videos; nothing gets lost when it changes, fills up or is unplugged."""

from __future__ import annotations

import shutil

import pytest

from clipforge.config import get_settings
from clipforge.storage import LocalStorage, StorageError, places


@pytest.fixture
def data(tmp_path):
    folder = tmp_path / "data"
    (folder / "media").mkdir(parents=True)
    return folder


def store(data) -> LocalStorage:
    return LocalStorage(data / "media", data_dir=data)


def put(storage, tmp_path, key, content=b"video"):
    src = tmp_path / "new.bin"
    src.write_bytes(content)
    storage.put_file(src, key)


CLIP, ORIGINAL = "projects/p1/clips/c1/clip01.mp4", "sources/s1/original.mp4"


def test_new_videos_go_to_the_chosen_drive_and_old_ones_are_still_found(data, tmp_path):
    s = store(data)
    put(s, tmp_path, ORIGINAL, b"old")
    places.choose(data, videos=str(tmp_path / "E"))
    put(s, tmp_path, CLIP, b"new")
    assert s.local_path(ORIGINAL) == data / "media" / ORIGINAL
    assert s.local_path(CLIP) == tmp_path / "E" / "media" / CLIP
    assert places.work_dir(data) == tmp_path / "E" / "work"
    s.delete(ORIGINAL)
    assert not s.exists(ORIGINAL)


def test_finished_clips_can_have_their_own_drive(data, tmp_path):
    places.choose(data, videos=str(tmp_path / "E"), clips=str(tmp_path / "F"))
    s = store(data)
    put(s, tmp_path, ORIGINAL)
    put(s, tmp_path, CLIP)
    assert (tmp_path / "E/media" / ORIGINAL).is_file() and (tmp_path / "F/media" / CLIP).is_file()


def test_a_folder_with_other_things_in_it_gets_its_own_subfolder(data, tmp_path):
    (tmp_path / "Holidays").mkdir()
    (tmp_path / "Holidays" / "beach.jpg").write_bytes(b"x")
    assert places.prepare(data, str(tmp_path / "Holidays")) == tmp_path / "Holidays" / places.FOLDER
    assert places.prepare(data, str(tmp_path / "Holidays" / places.FOLDER)) == tmp_path / "Holidays" / places.FOLDER


@pytest.mark.parametrize(("text", "why"), [("", "first"), ("Videos", "whole path"), ("/etc/videos", "system folder"), ("/usr", "system folder")])
def test_folders_that_cannot_be_used_say_why(data, text, why):
    with pytest.raises(places.PlaceError, match=why):
        places.prepare(data, text)


def test_a_folder_inside_our_own_data_is_refused(data):
    with pytest.raises(places.PlaceError, match="belongs to CLIPFORGE"):
        places.prepare(data, str(data / "media"))


def test_an_unplugged_drive_is_named_and_never_made_anew(data, tmp_path):
    places.choose(data, videos=str(tmp_path / "USB"))
    s = store(data)
    put(s, tmp_path, ORIGINAL)
    shutil.move(tmp_path / "USB", tmp_path / "pulled-out")
    assert not s.exists(ORIGINAL)
    with pytest.raises(StorageError, match="isn't connected"):
        s.local_path(ORIGINAL)
    with pytest.raises(StorageError, match="Connect that drive"):
        put(s, tmp_path, CLIP)
    with pytest.raises(OSError, match="isn't connected"):
        s.delete(ORIGINAL)  # the clean-up tries again later instead of forgetting the file
    assert not (tmp_path / "USB").exists()
    assert places.work_dir(data) == data / "work"  # the app still starts
    shutil.move(tmp_path / "pulled-out", tmp_path / "USB")
    assert s.exists(ORIGINAL)


def test_a_full_drive_hands_over_to_the_next_one(data, tmp_path, monkeypatch):
    places.choose(data, videos=str(tmp_path / "C"), spare=str(tmp_path / "D"))
    free = {str(tmp_path / "C"): 100.0, str(tmp_path / "D"): 400.0}
    monkeypatch.setattr(places, "free_gb", lambda p: free[str(p)])
    s = store(data)
    path = s.path_for_write(ORIGINAL)
    path.write_bytes(b"half")
    assert path == tmp_path / "C" / "media" / ORIGINAL
    free[str(tmp_path / "C")] = 2.0
    assert s.path_for_write(ORIGINAL) == path and path.read_bytes() == b"half", "a file being written stays"
    put(s, tmp_path, CLIP)
    assert (tmp_path / "D/media" / CLIP).is_file()


def test_moving_brings_everything_over_and_leaves_nothing_behind(data, tmp_path):
    s = store(data)
    keys = {f"sources/s{n}/original.mp4": bytes([n]) * 5000 for n in range(5)} | {CLIP: b"clip"}
    for key, content in keys.items():
        put(s, tmp_path, key, content)
    places.choose(data, videos=str(tmp_path / "E"))
    seen = []
    state = places.move_all(data, progress=lambda m: seen.append(m.files), busy=lambda name: "sources/s3/" in name)
    assert state.files == 5 and state.left == ["original.mp4"] and seen[-1] == 5
    for key, content in keys.items():
        assert s.local_path(key).read_bytes() == content
    assert [p.name for p in (data / "media").rglob("*") if p.is_file()] == ["original.mp4"]
    places.move_all(data)
    assert not list((data / "media").iterdir()) and not places.to_move(data)


def test_moving_stops_before_it_starts_when_there_is_no_room(data, tmp_path, monkeypatch):
    s = store(data)
    put(s, tmp_path, ORIGINAL)
    places.choose(data, videos=str(tmp_path / "E"))
    real = places.Path.stat

    class Other:
        def __init__(self, st):
            self.st = st

        def __getattr__(self, name):
            return 99 if name == "st_dev" else getattr(self.st, name)

    monkeypatch.setattr(places.Path, "stat", lambda p, **k: Other(real(p, **k)) if "E" in p.parts else real(p, **k))
    monkeypatch.setattr(places.shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(10, 10, 0))
    with pytest.raises(places.PlaceError, match="enough room"):
        places.move_all(data)
    monkeypatch.undo()
    assert s.exists(ORIGINAL)


def test_a_clip_is_also_kept_under_its_title(data, tmp_path):
    places.choose(data, copies=str(tmp_path / "My clips"))
    video = tmp_path / "x.mp4"
    video.write_bytes(b"1")
    first = places.put_copy(data, video, group="Podcast 12", name="Best tip.mp4")
    assert first == tmp_path / "My clips" / "Podcast 12" / "Best tip.mp4"
    assert places.put_copy(data, video, group="Podcast 12", name="Best tip.mp4") == first, "the same clip once"
    other = tmp_path / "y.mp4"
    other.write_bytes(b"2")
    assert places.put_copy(data, other, group="Podcast 12", name="Best tip.mp4").name == "Best tip (2).mp4"


def test_the_settings_page(owner_client, tmp_path):
    client, folder = owner_client, tmp_path / "drive"
    try:
        r = client.put("/api/storage", json={"videos": str(folder), "keep_free_gb": 10})
        assert r.status_code == 200, r.text
        assert r.json()["videos"] == str(folder) and r.json()["keep_free_gb"] == 10
        assert client.get("/api/storage/summary").json()["path"] == str(folder)
        r = client.put("/api/storage", json={"videos": "/etc/x"})
        assert r.status_code == 400 and "system folder" in r.json()["error"]["message"]
        assert client.get("/api/storage/folders").json()["drives"]
        inside = client.get("/api/storage/folders", params={"path": str(tmp_path)}).json()
        assert "drive" in [f["name"] for f in inside["folders"]]
        assert client.post("/api/storage/folders", json={"path": str(tmp_path), "name": "New one"}).json()["path"].endswith("New one")
        assert client.post("/api/storage/folders", json={"path": str(tmp_path), "name": "../up"}).status_code == 422
        assert client.post("/api/storage/move").json()["job_id"]
    finally:
        (get_settings().data_dir / places.FILE).unlink(missing_ok=True)
