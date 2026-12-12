"""The Windows app's process manager (clipforge/desktop.py): settings, environment, and a full
start/stop with the bundled PostgreSQL when pgserver is installed (it is on Windows)."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from clipforge import desktop


def test_config_is_created_once_and_kept(tmp_path):
    layout = desktop.Layout(tmp_path)
    first = desktop.ensure_config(layout)
    assert len(first["CLIPFORGE_MASTER_KEY"]) > 30 and len(first["CLIPFORGE_DB_PASSWORD"]) > 20
    assert first["CLIPFORGE_WEB_PORT"] == "3000" and first["CLIPFORGE_API_PORT"] == "38100"
    (tmp_path / "config.env").write_text((tmp_path / "config.env").read_text() + "CLIPFORGE_OPENAI_API_KEY=sk-test\n")
    second = desktop.ensure_config(layout)
    assert second["CLIPFORGE_MASTER_KEY"] == first["CLIPFORGE_MASTER_KEY"]  # never replaced: it decrypts your accounts
    assert second["CLIPFORGE_OPENAI_API_KEY"] == "sk-test"
    if os.name != "nt":
        assert (tmp_path / "config.env").stat().st_mode & 0o077 == 0  # private to the user


def test_environment_is_local_and_single_person(tmp_path):
    layout = desktop.Layout(tmp_path)
    config = desktop.ensure_config(layout)
    env = desktop.environment(layout, config)
    assert env["CLIPFORGE_LOCAL_MODE"] == "true"
    assert env["CLIPFORGE_DATABASE_URL"].endswith("@127.0.0.1:38101/clipforge")
    assert config["CLIPFORGE_DB_PASSWORD"] in env["CLIPFORGE_DATABASE_URL"]
    assert "CLIPFORGE_DB_PASSWORD" not in env
    assert env["CLIPFORGE_PUBLIC_BASE_URL"] == "http://localhost:3000"
    assert env["CLIPFORGE_DATA_DIR"] == str(tmp_path / "data")
    assert env["CLIPFORGE_INBOX_DIR"].endswith("ClipForge")
    assert env["CLIPFORGE_COOKIE_SECURE"] == "false"
    assert env["CLIPFORGE_REDIS_URL"] == "none"


def test_the_media_worker_and_web_server_start_without_keys_or_passwords(tmp_path, monkeypatch):
    """0.8: FFmpeg and yt-dlp open untrusted files and inherit the media worker's environment, and the web
    server runs third-party JavaScript: neither gets the master key, the database password or app secrets."""
    layout = desktop.Layout(tmp_path)
    config = desktop.ensure_config(layout)
    env = {**desktop.environment(layout, config), "CLIPFORGE_GOOGLE_CLIENT_SECRET": "g-secret"}
    password, key = config["CLIPFORGE_DB_PASSWORD"], config["CLIPFORGE_MASTER_KEY"]
    media = desktop.part_environment("media-worker", env, layout)
    assert not any(password in value or key in value or value == "g-secret" for value in media.values())
    assert "CLIPFORGE_MASTER_KEY" not in media and "CLIPFORGE_DATABASE_URL" not in media
    url_file = Path(media["CLIPFORGE_DATABASE_URL_FILE"])
    assert url_file.read_text(encoding="utf-8") == env["CLIPFORGE_DATABASE_URL"]
    if os.name != "nt":
        assert url_file.stat().st_mode & 0o077 == 0  # only this user may read it
    assert media["CLIPFORGE_LOCAL_MODE"] == "true" and media["CLIPFORGE_DATA_DIR"] == env["CLIPFORGE_DATA_DIR"]
    web = desktop.part_environment("web", env, layout)
    assert not [k for k in web if k.startswith("CLIPFORGE_")] and web.get("PATH") == env.get("PATH")
    assert desktop.part_environment("worker", env, layout)["CLIPFORGE_MASTER_KEY"] == key  # it publishes

    # The media worker's settings: the database address read from the file, and no key to decrypt with.
    from clipforge.config import get_settings

    for name in [k for k in os.environ if k.startswith("CLIPFORGE_")]:
        monkeypatch.delenv(name)
    for name, value in media.items():
        if name.startswith("CLIPFORGE_"):
            monkeypatch.setenv(name, value)
    get_settings.cache_clear()
    try:
        settings = get_settings()
        assert settings.database_url == env["CLIPFORGE_DATABASE_URL"] and settings.resolved_master_keys() == []
    finally:
        get_settings.cache_clear()


def test_no_redis_means_no_connection_attempts(monkeypatch):
    from clipforge.config import get_settings
    from clipforge.services import redis_client

    monkeypatch.setenv("CLIPFORGE_REDIS_URL", "none")
    get_settings.cache_clear()
    try:
        assert redis_client.get_redis() is None
    finally:
        monkeypatch.delenv("CLIPFORGE_REDIS_URL")
        get_settings.cache_clear()


def test_time_zone_data_for_postgresql(tmp_path):
    share = tmp_path / "share"
    share.mkdir()
    assert desktop.ensure_timezones(share) is True
    zone = share / "timezone"
    assert (zone / "UTC").read_bytes()[:4] == b"TZif" and (zone / "Europe" / "London").exists()
    assert not list(zone.rglob("__init__.py")) and not list(zone.rglob("*.tab"))
    assert desktop.ensure_timezones(share) is False  # already there


@pytest.mark.skipif(importlib.util.find_spec("pgserver") is None, reason="pgserver (bundled PostgreSQL) not installed")
@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="PostgreSQL refuses to run as root")
def test_full_start_and_stop(tmp_path):
    root = tmp_path / "ClipForge"
    (root / "config.env").parent.mkdir(parents=True)
    (root / "config.env").write_text("CLIPFORGE_WEB_PORT=3311\nCLIPFORGE_API_PORT=38111\nCLIPFORGE_DB_PORT=38112\n")
    cli = [sys.executable, "-m", "clipforge.cli", "desktop"]
    assert subprocess.run([*cli, "init", "--root", str(root)], timeout=300, check=False).returncode == 0
    run = subprocess.Popen([*cli, "run", "--root", str(root)])
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen("http://127.0.0.1:38111/api/auth/status", timeout=2) as response:
                    assert b'"local":true' in response.read()
                    break
            except OSError:
                time.sleep(1)
        else:
            pytest.fail("the API did not answer")
    finally:
        assert subprocess.run([*cli, "stop", "--root", str(root)], timeout=120, check=False).returncode == 0
        run.wait(timeout=60)
    assert (root / "run" / "status.txt").read_text() == "stopped"
    assert Path(root / "data" / "postgres" / "PG_VERSION").exists()


# ------------------------------------------------- config.env permissions on Windows (simulated)
class FakeWindows:
    """icacls/whoami/takeown as Windows answers them, and a config.env that can be locked."""

    def __init__(self, sid="S-1-5-21-1111-2222-3333-1001", lock_works=True, reset_works=True):
        self.sid, self.lock_works, self.reset_works = sid, lock_works, reset_works
        self.locked_out = False
        self.calls: list[list[str]] = []

    def run(self, args, **kwargs):
        self.calls.append([str(a) for a in args])
        name, out, code = args[0], "", 0
        if name == "whoami":
            out = f'"desktop-pc\\\\bente","{self.sid}"\r\n' if self.sid else ""
        elif name == "icacls" and "/reset" in args:
            code = 0 if self.reset_works else 5
            if self.reset_works:
                self.locked_out = False
        elif name == "icacls":
            code = 0 if self.lock_works else 1332  # "No mapping between account names and security IDs"
        return subprocess.CompletedProcess(args, code, stdout=out, stderr="")


@pytest.fixture
def windows(monkeypatch):
    fake = FakeWindows()
    monkeypatch.setattr(desktop, "WINDOWS", True)
    monkeypatch.setattr(desktop.subprocess, "run", fake.run)
    real_read_text, real_read_bytes = Path.read_text, Path.read_bytes

    def guard(real):
        def read(self, *args, **kwargs):
            if fake.locked_out and self.name == "config.env":
                raise PermissionError(13, "Permission denied", str(self))
            return real(self, *args, **kwargs)
        return read

    monkeypatch.setattr(Path, "read_text", guard(real_read_text))
    monkeypatch.setattr(Path, "read_bytes", guard(real_read_bytes))
    return fake


def test_settings_are_locked_to_the_account_sid_not_a_name(tmp_path, windows):
    desktop.ensure_config(desktop.Layout(tmp_path))
    lock = next(c for c in windows.calls if c[0] == "icacls")
    assert lock[2:] == ["/inheritance:r", "/grant:r", "*S-1-5-21-1111-2222-3333-1001:F"]
    assert not any(c[0] == "icacls" and "/reset" in c for c in windows.calls)


def test_a_lock_that_fails_is_undone_instead_of_locking_the_owner_out(tmp_path, windows):
    windows.lock_works = False
    desktop.ensure_config(desktop.Layout(tmp_path))
    assert windows.calls[-1][-1] == "/reset"
    windows.calls.clear()
    windows.sid = None  # no identity at all: the folder's permissions are left as they are
    assert desktop._restrict_to_user(tmp_path / "config.env") is False
    assert not any(c[0] == "icacls" for c in windows.calls)


def test_a_file_locked_by_an_older_version_is_repaired(tmp_path, windows):
    layout = desktop.Layout(tmp_path)
    first = desktop.ensure_config(layout)
    windows.locked_out = True  # what 0.4.0 left behind on some PCs
    windows.calls.clear()
    again = desktop.ensure_config(layout)
    assert again["CLIPFORGE_DB_PASSWORD"] == first["CLIPFORGE_DB_PASSWORD"]  # same settings, nothing recreated
    assert ["icacls", str(layout.config), "/reset"] in windows.calls
    assert windows.calls[-1][-1] == "*S-1-5-21-1111-2222-3333-1001:F"  # and locked properly again


def test_unrepairable_settings_say_how_to_fix_them(tmp_path, windows):
    layout = desktop.Layout(tmp_path)
    desktop.ensure_config(layout)
    windows.locked_out, windows.reset_works = True, False
    with pytest.raises(RuntimeError, match="Enable inheritance"):
        desktop.read_config(layout.config)
    assert any(c[0] == "takeown" for c in windows.calls)
