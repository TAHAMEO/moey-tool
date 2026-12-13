"""In-app updates (0.8): a notice when a newer CLIPFORGE is out, and an updater for yt-dlp.

**A newer CLIPFORGE.** Each release publishes ``dist/windows/latest.json`` next to its installer
(``installer/windows/build.sh`` writes it): the version, the installer's file name and its SHA-256.
CLIPFORGE reads that file at most once a day while *Check for new versions* is on (Settings →
Advanced), and when the owner presses *Check now*. It is a plain GET: nothing about the person, their
videos or their settings is sent. The answer only shows a notice with a download link; nothing is
installed by itself (the owner runs the new installer, which keeps videos and settings).

**yt-dlp, the downloader.** Video sites change their pages often, and an older yt-dlp then stops
downloading from them. *Update the downloader* fetches the newest yt-dlp from PyPI: its wheel, checked
against the size and SHA-256 PyPI publishes for it, unpacked into ``<data>/tools/python/`` (only the
package folder; nothing is installed into CLIPFORGE itself). A separate Python then imports it and
reports its version; only a copy that passes is used. The next download uses it, and a download that
is running is never touched. The yt-dlp-ejs scripts (YouTube's player challenge) come along when the
new yt-dlp needs another version of them.

The copy built into CLIPFORGE stays where it is: *Use the built-in version* goes back to it, a newer
built-in copy (after a CLIPFORGE update) wins by itself, and a copy that fails to import is dropped and
the built-in one used instead. The download step runs in the media worker, which holds no secrets.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from contextlib import contextmanager
from importlib import metadata
from pathlib import Path
from typing import Any

import httpx

from ..config import get_settings

log = logging.getLogger(__name__)

#: Published with every release by installer/windows/build.sh (CLIPFORGE_UPDATE_URL overrides it).
APP_MANIFEST_URL = "https://raw.githubusercontent.com/TAHAMEO/moey-tool/main/dist/windows/latest.json"
#: Where the installers are; the notice links the installer the manifest names (or this page).
DOWNLOAD_PAGE = "https://github.com/TAHAMEO/moey-tool/tree/main/dist/windows"
INSTALLER_BASE = "https://github.com/TAHAMEO/moey-tool/raw/main/dist/windows/"
#: A check at most this often by itself (Check now always asks).
CHECK_EVERY_S = 24 * 3600
TIMEOUT = httpx.Timeout(20.0, connect=10.0)
HEADERS = {"User-Agent": "CLIPFORGE-updates", "Accept": "application/json"}
#: A yt-dlp wheel is about 3 MB; anything far bigger isn't one.
MAX_WHEEL_BYTES = 60 * 1024 * 1024
#: Distribution name -> the package folder it brings (the only part unpacked).
PACKAGES = {"yt-dlp": "yt_dlp", "yt-dlp-ejs": "yt_dlp_ejs"}
UPDATE_JOB = "tools.update_downloader"
_VERSION = re.compile(r"^\d{1,6}(\.\d{1,6}){0,3}([a-z]+\d{0,4})?(\.post\d{1,4})?$")


class UpdateError(RuntimeError):
    """An update that could not be done; ``code`` says which step (offline, verify, unpack, import, python)."""

    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.code = code


# ----------------------------------------------------------------------------- versions
def parse_version(text: Any):
    """A comparable version, or None for anything that isn't a plain release number."""
    from packaging.version import InvalidVersion, Version

    if not isinstance(text, str) or not _VERSION.match(text.strip()):
        return None
    try:
        return Version(text.strip())
    except InvalidVersion:
        return None


def is_newer(candidate: str | None, than: str | None) -> bool:
    a, b = parse_version(candidate), parse_version(than)
    return a is not None and b is not None and a > b


def app_version() -> str:
    from .error_report import app_version as version

    return version()


# ----------------------------------------------------------------------------- stored state
def _data() -> Path:
    return get_settings().data_dir


def _state_path() -> Path:
    return _data() / "updates.json"


def tools_dir() -> Path:
    return _data() / "tools" / "python"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _write_json(path: Path, value: dict[str, Any]) -> None:
    """Written whole and then moved into place: another process never reads half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    temp.write_text(json.dumps(value, indent=1, sort_keys=True), encoding="utf-8")
    os.replace(temp, path)


def read_state() -> dict[str, Any]:
    return _read_json(_state_path())


def _save_state(**parts: dict[str, Any]) -> dict[str, Any]:
    state = read_state()
    state.update(parts)
    _write_json(_state_path(), state)
    return state


# ----------------------------------------------------------------------------- checking
def _get_json(url: str) -> dict[str, Any]:
    try:
        response = httpx.get(url, headers=HEADERS, timeout=TIMEOUT, follow_redirects=True)
        response.raise_for_status()
        value = response.json()
    except httpx.HTTPStatusError as exc:
        raise UpdateError(f"{url.split('/')[2]} answered {exc.response.status_code}", code="offline") from exc
    except (httpx.HTTPError, ValueError) as exc:
        raise UpdateError(f"Couldn't reach {url.split('/')[2]} ({type(exc).__name__})", code="offline") from exc
    if not isinstance(value, dict):
        raise UpdateError("The answer wasn't what was expected", code="offline")
    return value


def manifest_url() -> str:
    return get_settings().update_url or APP_MANIFEST_URL


def _check_app() -> dict[str, Any]:
    """The newest CLIPFORGE, from the release manifest."""
    found = _get_json(manifest_url())
    version = found.get("version")
    if parse_version(version) is None:
        raise UpdateError("The release file has no version number", code="offline")
    installer = found.get("installer")
    url = None
    if isinstance(installer, str) and re.fullmatch(r"ClipForge-Setup-[0-9A-Za-z.\-]+\.exe", installer):
        url = INSTALLER_BASE + installer
    sha = found.get("sha256")
    notes = found.get("notes") if isinstance(found.get("notes"), str) else None
    return {"latest": version.strip(), "installer_url": url,
            "sha256": sha if isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha) else None,
            "notes": notes[:600] if notes else None, "download_page": DOWNLOAD_PAGE}


def _release(dist: str, version: str | None = None) -> dict[str, Any]:
    """PyPI's record of a release of ``dist`` (the newest one without ``version``)."""
    base = get_settings().pypi_url.rstrip("/")
    return _get_json(f"{base}/{dist}/{version}/json" if version else f"{base}/{dist}/json")


def _check_downloader() -> dict[str, Any]:
    info = _release("yt-dlp").get("info") or {}
    version = info.get("version")
    if parse_version(version) is None:
        raise UpdateError("PyPI gave no version number for yt-dlp", code="offline")
    return {"latest": version}


def check(*, force: bool = False, now: float | None = None) -> dict[str, Any]:
    """Ask for the newest CLIPFORGE and yt-dlp (at most once a day unless ``force``). Never raises:
    a check that fails keeps what the last good one found and records why."""
    now = time.time() if now is None else now
    state = read_state()
    last = float(state.get("checked_at") or 0)
    if not force and now - last < CHECK_EVERY_S:
        return state
    parts: dict[str, Any] = {"checked_at": now}
    for key, fetch in (("app", _check_app), ("downloader", _check_downloader)):
        previous = state.get(key) if isinstance(state.get(key), dict) else {}
        try:
            parts[key] = {**fetch(), "error": None, "at": now}
        except UpdateError as exc:
            log.info("Update check (%s): %s", key, exc)
            parts[key] = {**previous, "error": str(exc)}
    return _save_state(**parts)


# ----------------------------------------------------------------------------- the downloader in use
def bundled_version(dist: str) -> str | None:
    """The copy installed with CLIPFORGE. Updated copies carry no package metadata, so this is never one."""
    try:
        return metadata.version(dist)
    except metadata.PackageNotFoundError:
        return None


def _active_path() -> Path:
    return tools_dir() / "active.json"


def _usable(dist: str, record: Any) -> Path | None:
    """The folder of an updated copy of ``dist`` that may be used: there, and for yt-dlp newer than the
    built-in one (yt-dlp-ejs is whatever version that yt-dlp asks for, so only "there")."""
    if not isinstance(record, dict) or parse_version(record.get("version")) is None:
        return None
    if dist == "yt-dlp" and not is_newer(record.get("version"), bundled_version(dist)):
        return None
    name = str(record.get("dir") or "")
    if not re.fullmatch(r"[A-Za-z0-9_.\-]+", name):
        return None
    folder = tools_dir() / name
    return folder if (folder / PACKAGES[dist] / "__init__.py").is_file() else None


def active() -> dict[str, dict[str, Any]]:
    """The updated copies that are used (distribution -> {version, dir, path}); empty: the built-in ones."""
    found = _read_json(_active_path())
    if _usable("yt-dlp", found.get("yt-dlp")) is None:
        return {}  # yt-dlp-ejs only ever comes with an updated yt-dlp
    out = {}
    for dist in PACKAGES:
        folder = _usable(dist, found.get(dist))
        if folder is not None:
            out[dist] = {**found[dist], "path": str(folder)}
    return out


def downloader_versions() -> dict[str, Any]:
    used = active()
    built_in = bundled_version("yt-dlp")
    return {"built_in": built_in, "in_use": (used.get("yt-dlp") or {}).get("version") or built_in,
            "updated": "yt-dlp" in used}


_swap = threading.Lock()
_running = 0
#: The folders this process imported yt-dlp and yt-dlp-ejs from ("" = built in), once it has.
_loaded: dict[str, str] = {}


def _purge(module: str) -> None:
    for name in [n for n in sys.modules if n == module or n.startswith(module + ".")]:
        del sys.modules[name]


def _load(wanted: dict[str, str]) -> None:
    """Make ``import yt_dlp`` give the copies in ``wanted`` (package -> folder, "" = built in)."""
    for module in PACKAGES.values():
        _purge(module)
    for folder in set(_loaded.values()) | set(wanted.values()):
        if folder:
            while folder in sys.path:
                sys.path.remove(folder)
    for folder in wanted.values():
        if folder:
            sys.path.insert(0, folder)
    importlib.invalidate_caches()
    for module in PACKAGES.values():
        try:
            importlib.import_module(module)
        except ImportError:
            pass  # yt-dlp-ejs is optional; a missing yt-dlp shows when the download imports it
    _loaded.clear()
    _loaded.update(wanted)


def _use_newest() -> None:
    """Switch this process to the newest good yt-dlp; only called while no download runs here."""
    used = active()
    wanted = {PACKAGES[dist]: (used.get(dist) or {}).get("path", "") for dist in PACKAGES}
    if not _loaded and not any(wanted.values()):
        return  # nothing updated and nothing loaded from elsewhere: the built-in copy, as always
    if wanted == _loaded:
        return
    try:
        _load(wanted)
        import yt_dlp  # noqa: F401  (the copy that was asked for)

        if wanted["yt_dlp"]:
            log.info("Downloads use the updated yt-dlp %s", used["yt-dlp"]["version"])
    except Exception as exc:  # noqa: BLE001 - never fail a download over an update: go back to the built-in copy
        log.warning("The updated yt-dlp could not be used (%s); using the built-in one", exc)
        drop_updated(reason=f"it did not load: {exc}")
        _load({module: "" for module in PACKAGES.values()})


@contextmanager
def downloader():
    """Wrap each yt-dlp download: it then uses the newest good copy. The copy is only switched while
    no other download runs in this process (two downloads never mix two versions)."""
    global _running
    with _swap:
        if _running == 0:
            _use_newest()
        _running += 1
    try:
        yield
    finally:
        with _swap:
            _running -= 1


def drop_updated(*, reason: str = "asked") -> bool:
    """Go back to the built-in yt-dlp (Use the built-in version, or an update that doesn't work)."""
    path = _active_path()
    if not path.exists():
        return False
    log.info("Using the built-in yt-dlp again (%s)", reason)
    path.unlink(missing_ok=True)
    return True


# ----------------------------------------------------------------------------- updating
def _wheel(release: dict[str, Any]) -> dict[str, Any]:
    """The pure-Python wheel of a PyPI release (from an https:// address, unless the PyPI address set in
    CLIPFORGE_PYPI_URL is itself http://, such as a mirror on the same network)."""
    schemes = ("https://",) if get_settings().pypi_url.startswith("https://") else ("https://", "http://")
    for item in release.get("urls") or []:
        name = str(item.get("filename") or "")
        if item.get("packagetype") == "bdist_wheel" and name.endswith("-py3-none-any.whl"):
            sha = (item.get("digests") or {}).get("sha256")
            size = item.get("size")
            url = str(item.get("url") or "")
            if not (isinstance(sha, str) and re.fullmatch(r"[0-9a-f]{64}", sha)):
                continue
            if not url.startswith(schemes) or not isinstance(size, int) or not 0 < size <= MAX_WHEEL_BYTES:
                continue
            return {"url": url, "sha256": sha, "size": size, "filename": name}
    raise UpdateError("PyPI has no wheel for this release", code="offline")


def _python_ok(release: dict[str, Any]) -> bool:
    from packaging.specifiers import InvalidSpecifier, SpecifierSet

    wanted = (release.get("info") or {}).get("requires_python")
    if not wanted:
        return True
    try:
        return SpecifierSet(wanted).contains(".".join(map(str, sys.version_info[:3])))
    except InvalidSpecifier:
        return True


def _ejs_needed(release: dict[str, Any]) -> str | None:
    """The yt-dlp-ejs version a yt-dlp release asks for (``yt-dlp-ejs==X; extra == "default"``)."""
    for requirement in (release.get("info") or {}).get("requires_dist") or []:
        match = re.match(r"^\s*yt-dlp-ejs\s*==\s*([0-9][0-9A-Za-z.]*)", str(requirement))
        if match:
            return match.group(1)
    return None


def _fetch_wheel(wheel: dict[str, Any], dest: Path, should_stop) -> None:
    digest = hashlib.sha256()
    got = 0
    try:
        with httpx.stream("GET", wheel["url"], headers={"User-Agent": HEADERS["User-Agent"]}, timeout=TIMEOUT,
                          follow_redirects=True) as response:
            response.raise_for_status()
            with open(dest, "wb") as handle:
                for chunk in response.iter_bytes(256 * 1024):
                    got += len(chunk)
                    if got > wheel["size"]:
                        break
                    digest.update(chunk)
                    handle.write(chunk)
                    if should_stop():
                        raise UpdateError("Stopped", code="stopped")
    except httpx.HTTPError as exc:
        raise UpdateError(f"The download from PyPI failed ({type(exc).__name__})", code="offline") from exc
    if got != wheel["size"] or digest.hexdigest() != wheel["sha256"]:
        dest.unlink(missing_ok=True)
        raise UpdateError("The file from PyPI doesn't match its published size and SHA-256, so it wasn't used",
                          code="verify")


def _unpack(wheel_file: Path, package: str, dest: Path) -> None:
    """Unpack only ``package/`` from the wheel into ``dest`` (no other path, nothing outside it)."""
    with zipfile.ZipFile(wheel_file) as archive:
        members = [m for m in archive.infolist() if m.filename.startswith(package + "/")]
        if not any(m.filename == f"{package}/__init__.py" for m in members):
            raise UpdateError(f"The wheel has no {package} package", code="unpack")
        total = 0
        for member in members:
            parts = member.filename.split("/")
            if member.filename.startswith("/") or "\\" in member.filename or ":" in member.filename \
                    or any(p in ("", ".", "..") for p in parts[:-1]) or parts[-1] in (".", ".."):
                raise UpdateError("The wheel has a file outside its package", code="unpack")
            total += member.file_size
            if total > 4 * MAX_WHEEL_BYTES:
                raise UpdateError("The wheel unpacks to far more than expected", code="unpack")
        for member in members:
            target = dest / member.filename
            if member.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(member) as src, open(target, "wb") as out:
                shutil.copyfileobj(src, out)


def _child_env() -> dict[str, str]:
    """A separate Python for the import check: none of CLIPFORGE's settings or keys."""
    keep = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "LC_ALL")
    return {k: v for k, v in os.environ.items() if k in keep}


_IMPORT_CHECK = (
    "import sys\n"
    "sys.path[:0] = [p for p in sys.argv[1:] if p]\n"
    "import yt_dlp, yt_dlp.version\n"
    "from yt_dlp import YoutubeDL\n"
    "YoutubeDL({'quiet': True}).close()\n"
    "print(yt_dlp.version.__version__)\n"
)


def _import_check(yt_dlp_dir: Path, ejs_dir: Path | None) -> str:
    """Import the new copy in a separate Python and return the version it reports."""
    args = [sys.executable, "-I", "-c", _IMPORT_CHECK, str(yt_dlp_dir), str(ejs_dir) if ejs_dir else ""]
    try:
        done = subprocess.run(args, check=False, capture_output=True, text=True, timeout=120, env=_child_env(),
                              cwd=str(yt_dlp_dir), stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise UpdateError(f"The new yt-dlp could not be checked ({type(exc).__name__})", code="import") from exc
    if done.returncode != 0:
        last = (done.stderr or "").strip().splitlines()[-1:] or ["no message"]
        raise UpdateError(f"The new yt-dlp doesn't start here: {last[0][:200]}", code="import")
    return (done.stdout or "").strip().splitlines()[-1] if done.stdout.strip() else ""


def _install(dist: str, release: dict[str, Any], version: str, should_stop) -> Path:
    """Fetch, check and unpack one release into its own folder; returns the folder."""
    folder = tools_dir() / f"{dist}-{version}"
    if (folder / PACKAGES[dist] / "__init__.py").is_file():
        return folder  # done before (an earlier update, or the same one pressed twice)
    wheel = _wheel(release)
    work = tools_dir() / f".{dist}-{version}.{os.getpid()}.download"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        wheel_file = work / "package.whl"
        _fetch_wheel(wheel, wheel_file, should_stop)
        unpacked = work / "unpacked"
        _unpack(wheel_file, PACKAGES[dist], unpacked)
        shutil.rmtree(folder, ignore_errors=True)
        os.replace(unpacked, folder)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return folder


def update_downloader(*, on_progress=None, should_stop=None) -> dict[str, Any]:
    """Bring in the newest yt-dlp (and the yt-dlp-ejs it asks for). Returns what is used afterwards.
    Raises UpdateError when it couldn't be done; the copy used before stays in use then."""
    report = on_progress or (lambda _fraction, _label: None)
    stop = should_stop or (lambda: False)
    report(0.05, "Asking PyPI for the newest yt-dlp")
    release = _release("yt-dlp")
    version = str((release.get("info") or {}).get("version") or "")
    if parse_version(version) is None:
        raise UpdateError("PyPI gave no version number for yt-dlp", code="offline")
    _save_state(downloader={**(read_state().get("downloader") or {}), "latest": version, "error": None,
                            "at": time.time()})
    in_use = downloader_versions()["in_use"]
    if not is_newer(version, in_use):
        return {**downloader_versions(), "changed": False, "latest": version}
    if not _python_ok(release):
        raise UpdateError(f"yt-dlp {version} needs a newer Python than this CLIPFORGE has; update CLIPFORGE instead",
                          code="python")
    report(0.2, f"Downloading yt-dlp {version}")
    yt_dlp_dir = _install("yt-dlp", release, version, stop)
    ejs_dir = None
    ejs_version = _ejs_needed(release)
    record: dict[str, Any] = {"yt-dlp": {"version": version, "dir": yt_dlp_dir.name, "at": time.time()}}
    if ejs_version and parse_version(ejs_version) != parse_version(bundled_version("yt-dlp-ejs")):
        # yt-dlp only uses the scripts of the version it was made for (major.minor).
        report(0.55, f"Downloading the YouTube scripts {ejs_version}")
        ejs_dir = _install("yt-dlp-ejs", _release("yt-dlp-ejs", ejs_version), ejs_version, stop)
        record["yt-dlp-ejs"] = {"version": ejs_version, "dir": ejs_dir.name, "at": time.time()}
    report(0.8, "Checking the new yt-dlp")
    before = {str(r.get("dir")) for r in _read_json(_active_path()).values() if isinstance(r, dict)}
    try:
        reported = _import_check(yt_dlp_dir, ejs_dir)
        if parse_version(reported) != parse_version(version):
            raise UpdateError(f"The new yt-dlp reported version {reported or 'none'} instead of {version}",
                              code="import")
    except UpdateError:
        for folder in (yt_dlp_dir, ejs_dir):  # never kept: a later try downloads it again
            if folder is not None and folder.name not in before:
                shutil.rmtree(folder, ignore_errors=True)
        raise
    _write_json(_active_path(), record)
    # The copy used until now stays one more round: a download running with it may still load parts of it.
    _tidy(keep={p.name for p in (yt_dlp_dir, ejs_dir) if p is not None} | before)
    report(1.0, f"yt-dlp {version} is ready")
    log.info("yt-dlp %s installed for downloads (was %s)", version, in_use)
    return {**downloader_versions(), "changed": True, "latest": version}


def _tidy(*, keep: set[str]) -> None:
    """Remove older updated copies (a running download keeps its open files on Linux; on Windows a
    folder still in use simply stays until the next update)."""
    root = tools_dir()
    for child in root.iterdir() if root.is_dir() else []:
        if child.is_dir() and child.name not in keep and not child.name.startswith("."):
            shutil.rmtree(child, ignore_errors=True)


# ----------------------------------------------------------------------------- what the app shows
def status(*, enabled: bool) -> dict[str, Any]:
    """Everything Settings and the notice show. Reads only stored state (no network)."""
    state = read_state()
    app = state.get("app") if isinstance(state.get("app"), dict) else {}
    downloader_state = state.get("downloader") if isinstance(state.get("downloader"), dict) else {}
    current = app_version()
    versions = downloader_versions()
    latest_app = app.get("latest")
    return {
        "enabled": enabled,
        "checked_at": state.get("checked_at"),
        "app": {"current": current, "latest": latest_app, "newer": is_newer(latest_app, current),
                "installer_url": app.get("installer_url"), "sha256": app.get("sha256"), "notes": app.get("notes"),
                "download_page": app.get("download_page") or DOWNLOAD_PAGE, "error": app.get("error")},
        "downloader": {**versions, "latest": downloader_state.get("latest"),
                       "newer": is_newer(downloader_state.get("latest"), versions["in_use"]),
                       "error": downloader_state.get("error")},
    }
