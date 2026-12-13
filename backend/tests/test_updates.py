"""In-app updates (0.8 L): the new-version notice and the yt-dlp updater, against a local server that
answers like GitHub's raw files and PyPI's JSON API. Nothing here reaches the internet."""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import sys
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import ClassVar

import pytest
from sqlalchemy import select

import clipforge.handlers  # noqa: F401  (registers the job handlers the worker runs)
from clipforge.config import get_settings
from clipforge.db.base import session_scope
from clipforge.db.models import Job
from clipforge.services import updates

NEW = "2099.1.1"
EJS = "9.9.9"


def _wheel(files: dict[str, str]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def fake_yt_dlp(version: str = NEW, *, init_extra: str = "", reports: str | None = None) -> bytes:
    """A tiny stand-in for the yt-dlp wheel: the same package name and the parts the check uses."""
    return _wheel({
        "yt_dlp/__init__.py": (f"{init_extra}\nfrom .version import __version__\n"
                               "class YoutubeDL:\n"
                               "    def __init__(self, params=None):\n        self.params = params or {}\n"
                               "    def close(self):\n        pass\n"),
        "yt_dlp/version.py": f"__version__ = {reports or version!r}\n",
        f"yt_dlp-{version}.dist-info/METADATA": f"Name: yt-dlp\nVersion: {version}\n",
    })


class Site(BaseHTTPRequestHandler):
    files: ClassVar[dict[str, tuple[int, bytes]]] = {}
    asked: ClassVar[list[str]] = []

    def do_GET(self):
        type(self).asked.append(self.path)
        status, body = type(self).files.get(self.path, (404, b"{}"))
        self.send_response(status)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def site(monkeypatch):
    """GitHub's raw file and PyPI, served locally; the data folder's update files start empty."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    Site.files, Site.asked = {}, []
    settings = get_settings()
    monkeypatch.setattr(settings, "update_url", f"{base}/latest.json")
    monkeypatch.setattr(settings, "pypi_url", f"{base}/pypi")
    data = settings.data_dir
    (data / "updates.json").unlink(missing_ok=True)
    shutil.rmtree(data / "tools", ignore_errors=True)

    def publish(*, app="0.9.0", wheel: bytes | None = None, sha: str | None = None, ejs: bool = False,
                yt_dlp_version: str = NEW):
        Site.files["/latest.json"] = (200, json.dumps({
            "version": app, "installer": f"ClipForge-Setup-{app}.exe", "sha256": "ab" * 32,
            "notes": "Faster and sharper."}).encode())
        wheel = fake_yt_dlp(yt_dlp_version) if wheel is None else wheel
        name = f"yt_dlp-{yt_dlp_version}-py3-none-any.whl"
        Site.files[f"/files/{name}"] = (200, wheel)
        requires = ["websockets>=13.0; extra == \"default\""]
        if ejs:
            requires.append(f"yt-dlp-ejs=={EJS}; extra == \"default\"")
            ejs_wheel = _wheel({"yt_dlp_ejs/__init__.py": f"version = {EJS!r}\n"})
            ejs_name = f"yt_dlp_ejs-{EJS}-py3-none-any.whl"
            Site.files[f"/files/{ejs_name}"] = (200, ejs_wheel)
            Site.files[f"/pypi/yt-dlp-ejs/{EJS}/json"] = (200, json.dumps({
                "info": {"version": EJS, "requires_python": ">=3.10"},
                "urls": [{"packagetype": "bdist_wheel", "filename": ejs_name, "url": f"{base}/files/{ejs_name}",
                          "size": len(ejs_wheel), "digests": {"sha256": hashlib.sha256(ejs_wheel).hexdigest()}}]}).encode())
        Site.files["/pypi/yt-dlp/json"] = (200, json.dumps({
            "info": {"version": yt_dlp_version, "requires_python": ">=3.10", "requires_dist": requires},
            "urls": [{"packagetype": "sdist", "filename": f"yt_dlp-{yt_dlp_version}.tar.gz", "url": f"{base}/x",
                      "size": 1, "digests": {"sha256": "0" * 64}},
                     {"packagetype": "bdist_wheel", "filename": name, "url": f"{base}/files/{name}",
                      "size": len(wheel), "digests": {"sha256": sha or hashlib.sha256(wheel).hexdigest()}}]}).encode())

    yield publish
    server.shutdown()
    # Whatever a test switched to, the rest of the suite downloads with the built-in yt-dlp.
    updates.drop_updated()
    with updates.downloader():
        pass
    (data / "updates.json").unlink(missing_ok=True)
    shutil.rmtree(data / "tools", ignore_errors=True)


def test_the_check_finds_a_newer_clipforge_and_yt_dlp(site):
    site(app="99.0.0")
    state = updates.check(force=True)
    assert state["app"]["latest"] == "99.0.0" and state["app"]["error"] is None
    assert state["app"]["installer_url"].endswith("/dist/windows/ClipForge-Setup-99.0.0.exe")
    assert state["downloader"]["latest"] == NEW
    shown = updates.status(enabled=True)
    assert shown["app"]["newer"] is True and shown["app"]["current"] == updates.app_version()
    assert shown["downloader"]["newer"] is True and shown["downloader"]["updated"] is False
    assert shown["downloader"]["in_use"] == shown["downloader"]["built_in"] is not None

    # Not newer than this copy: no notice.
    site(app="0.0.1")
    assert updates.status(enabled=True)["app"]["newer"] is True  # still the stored answer until the next check
    updates.check(force=True)
    assert updates.status(enabled=True)["app"]["newer"] is False


def test_the_check_is_daily_and_a_failed_one_keeps_the_last_answer(site):
    site(app="99.0.0")
    updates.check(force=True)
    asked = len(Site.asked)
    updates.check()  # within a day: nothing is asked
    assert len(Site.asked) == asked
    later = time.time() + updates.CHECK_EVERY_S + 5
    Site.files["/latest.json"] = (500, b"{}")
    state = updates.check(now=later)
    assert len(Site.asked) > asked
    assert state["app"]["latest"] == "99.0.0" and "500" in state["app"]["error"]
    assert state["checked_at"] == later
    # A release file without a plain version number is not believed.
    Site.files["/latest.json"] = (200, json.dumps({"version": "<script>"}).encode())
    state = updates.check(force=True)
    assert state["app"]["latest"] == "99.0.0" and state["app"]["error"]


def test_update_checks_the_new_yt_dlp_and_the_next_download_uses_it(site):
    site()
    before = updates.downloader_versions()
    result = updates.update_downloader()
    assert result["changed"] is True and result["in_use"] == NEW and result["updated"] is True
    folder = updates.tools_dir() / f"yt-dlp-{NEW}"
    assert (folder / "yt_dlp" / "__init__.py").is_file()
    assert not list(folder.glob("*.dist-info")), "only the package is unpacked: CLIPFORGE's own copy stays as it was"
    assert updates.bundled_version("yt-dlp") == before["built_in"]

    with updates.downloader():
        import yt_dlp

        assert yt_dlp.version.__version__ == NEW
        assert str(folder) in yt_dlp.__file__

    # Pressing it again changes nothing.
    assert updates.update_downloader()["changed"] is False

    # "Use the built-in version": the next download has the original again.
    assert updates.drop_updated() is True
    with updates.downloader():
        import yt_dlp

        assert yt_dlp.version.__version__ == before["built_in"]
        assert str(updates.tools_dir()) not in yt_dlp.__file__


def test_no_switch_while_a_download_runs(site):
    site()
    built_in = updates.downloader_versions()["built_in"]
    started, finish = threading.Event(), threading.Event()
    seen: dict[str, str] = {}

    def download():
        with updates.downloader():
            import yt_dlp

            seen["first"] = yt_dlp.version.__version__
            started.set()
            finish.wait(10)
            import yt_dlp

            seen["still"] = yt_dlp.version.__version__

    running = threading.Thread(target=download)
    running.start()
    assert started.wait(10)
    updates.update_downloader()
    with updates.downloader():  # a second download while the first runs: same copy, no switch
        import yt_dlp

        seen["second"] = yt_dlp.version.__version__
    finish.set()
    running.join(10)
    assert seen == {"first": built_in, "still": built_in, "second": built_in}
    with updates.downloader():  # nothing runs now: the update is used
        import yt_dlp

        assert yt_dlp.version.__version__ == NEW


def test_the_youtube_scripts_come_along_when_needed(site):
    site(ejs=True)
    result = updates.update_downloader()
    assert result["in_use"] == NEW
    used = updates.active()
    assert used["yt-dlp-ejs"]["version"] == EJS
    with updates.downloader():
        import yt_dlp_ejs

        assert yt_dlp_ejs.version == EJS


@pytest.mark.parametrize("problem", ["sha", "traversal", "import_error", "wrong_version", "old"])
def test_a_bad_or_old_yt_dlp_is_never_used(site, problem):
    built_in = updates.downloader_versions()["built_in"]
    if problem == "sha":
        site(sha="0" * 64)
        code = "verify"
    elif problem == "traversal":
        site(wheel=_wheel({"yt_dlp/__init__.py": "", "yt_dlp/../../evil.py": "x"}))
        code = "unpack"
    elif problem == "import_error":
        site(wheel=fake_yt_dlp(init_extra="raise RuntimeError('broken build')"))
        code = "import"
    elif problem == "wrong_version":
        site(wheel=fake_yt_dlp(reports="1.0"))
        code = "import"
    else:
        site(yt_dlp_version="2000.1.1")
        code = None
    if code:
        with pytest.raises(updates.UpdateError) as caught:
            updates.update_downloader()
        assert caught.value.code == code
    else:
        assert updates.update_downloader()["changed"] is False  # older than the built-in copy: nothing to do
    assert updates.active() == {}
    assert updates.downloader_versions() == {"built_in": built_in, "in_use": built_in, "updated": False}
    assert not (updates.tools_dir().parent / "evil.py").exists()
    assert not (updates.tools_dir() / "evil.py").exists()


def test_a_built_in_copy_newer_than_the_update_wins(site):
    built_in = updates.downloader_versions()["built_in"]
    folder = updates.tools_dir() / "yt-dlp-2000.1.1"
    (folder / "yt_dlp").mkdir(parents=True)
    (folder / "yt_dlp" / "__init__.py").write_text("raise SystemExit('never imported')\n")
    (updates.tools_dir() / "active.json").write_text(json.dumps({"yt-dlp": {"version": "2000.1.1", "dir": folder.name}}))
    assert updates.active() == {}
    with updates.downloader():
        import yt_dlp

        assert yt_dlp.version.__version__ == built_in


def test_an_update_that_stops_loading_falls_back_to_the_built_in_copy(site):
    site()
    updates.update_downloader()
    built_in = updates.downloader_versions()["built_in"]
    init = updates.tools_dir() / f"yt-dlp-{NEW}" / "yt_dlp" / "__init__.py"
    init.write_text("raise ImportError('damaged on disk')\n")
    with updates.downloader():  # never fails the download: the built-in copy is used and the update dropped
        import yt_dlp

        assert yt_dlp.version.__version__ == built_in
    assert updates.active() == {}


def test_update_api_and_job(site, owner_client):
    site(app="99.0.0")
    shown = owner_client.get("/api/updates").json()
    assert shown["enabled"] is True and shown["app"]["latest"] is None and shown["job"] is None
    shown = owner_client.post("/api/updates/check").json()
    assert shown["app"]["newer"] is True and shown["downloader"]["latest"] == NEW

    first = owner_client.post("/api/updates/downloader").json()["job"]
    again = owner_client.post("/api/updates/downloader").json()["job"]
    assert first["id"] == again["id"] and first["status"] == "queued"
    with session_scope() as db:
        job = db.execute(select(Job).where(Job.type == updates.UPDATE_JOB)).scalar_one()
        assert job.queue == "media"

    from clipforge.jobs.worker import Worker

    Worker(["media"], worker_id="update-test").run(max_jobs=1, idle_exit_s=5)
    shown = owner_client.get("/api/updates").json()
    assert shown["job"]["status"] == "completed", shown["job"]
    assert shown["downloader"]["in_use"] == NEW and shown["downloader"]["updated"] is True
    assert shown["downloader"]["newer"] is False

    shown = owner_client.post("/api/updates/downloader/built-in").json()
    assert shown["downloader"]["updated"] is False

    # Daily checks can be switched off (Check now still works).
    assert owner_client.patch("/api/settings/updates", json={"check_for_updates": False}).status_code == 200
    assert owner_client.get("/api/updates").json()["enabled"] is False


def test_a_failed_update_says_why(site, owner_client):
    site(sha="0" * 64)
    owner_client.post("/api/updates/downloader")
    from clipforge.jobs.worker import Worker

    Worker(["media"], worker_id="update-test").run(max_jobs=1, idle_exit_s=5)
    job = owner_client.get("/api/updates").json()["job"]
    assert job["status"] == "failed"
    assert job["error"]["code"] == "update_verify" and "SHA-256" in job["error"]["message"]


def test_no_test_reaches_github_or_pypi():
    settings = get_settings()
    assert settings.update_url and settings.update_url.startswith("http://127.0.0.1:9/")
    assert settings.pypi_url.startswith("http://127.0.0.1:9/")


def test_the_import_check_runs_without_clipforge_settings(site, monkeypatch):
    monkeypatch.setenv("CLIPFORGE_MASTER_KEY", "secret-value")
    env = updates._child_env()
    assert not any(k.startswith("CLIPFORGE_") for k in env)
    assert sys.executable  # the same Python as CLIPFORGE
