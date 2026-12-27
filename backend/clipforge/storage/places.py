"""0.10.0: where the videos are kept: which drive, which folder, and what happens when a drive is full.

A *place* is a folder on some drive with ``media/`` (originals and finished clips) and ``work/`` (files needed only while a
video is being made) inside. The data folder of the installation is the first place; the owner adds more. New files go to the
chosen place, and files are found wherever they lie: changing the place breaks nothing and moves nothing by itself.

The choice lives in ``<data_dir>/places.json``, not in the database: the API, every worker and the command line read it, and
a restored backup of another PC doesn't bring drives along that don't exist here.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import string
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger(__name__)

GB = 1024**3
FILE = "places.json"
MARK = ".clipforge-place"  # in every folder that is a place: tells an unplugged drive from an empty folder
FOLDER = "ClipForge Videos"  # made inside a folder that already holds other things
#: What the owner can keep in different places. Clips are the finished videos; everything else is "videos".
CLIPS_RE = re.compile(r"^projects/[^/]+/clips/|^studio/exports/")

_lock = threading.Lock()
_cache: tuple[Path, float, int, Places] | None = None


class PlaceError(OSError):
    """The folder can't be used. The message is for the owner."""


@dataclass
class Places:
    """Folders as text; None stands for the data folder (``videos``), "same as videos" (``clips``) or "none"."""

    videos: str | None = None
    clips: str | None = None
    #: Goes on here when the chosen drive has less than ``keep_free_gb`` left.
    spare: str | None = None
    keep_free_gb: float = 5.0
    #: Every finished clip is also put here under its title (the owner's own copies: never tidied away).
    copies: str | None = None
    #: Every place ever used, so nothing stored there is lost from sight.
    known: list[str] = field(default_factory=list)


def _file(data_dir: Path) -> Path:
    return data_dir / FILE


def load(data_dir: Path) -> Places:
    """The choice; read again only when the file changed (asked for on every file access)."""
    global _cache
    path = _file(data_dir)
    try:
        stat = path.stat()
    except OSError:
        return Places()
    with _lock:
        if _cache is not None and _cache[0] == path and _cache[1:3] == (stat.st_mtime_ns, stat.st_size):
            return _cache[3]
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        value = Places(**{k: v for k, v in raw.items() if k in Places.__dataclass_fields__})
    except (OSError, ValueError, TypeError) as exc:
        log.warning("The list of storage places can't be read (%s); using the data folder", exc)
        return Places()
    with _lock:
        _cache = (path, stat.st_mtime_ns, stat.st_size, value)
    return value


def save(data_dir: Path, places: Places) -> None:
    global _cache
    path = _file(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    used = [p for p in (places.videos, places.clips, places.spare) if p]
    places.known = list(dict.fromkeys([*places.known, *used]))
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(places.__dict__, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
    with _lock:
        _cache = None


# ------------------------------------------------------------------ which folder
def _root(data_dir: Path, text: str | None) -> Path:
    return Path(text) if text else data_dir


def there(data_dir: Path, root: Path) -> bool:
    """Is the place reachable? An unplugged drive isn't (its folder would be made anew, empty, on the wrong disk)."""
    return root == data_dir or (root / MARK).is_file()


def free_gb(path: Path) -> float | None:
    try:
        return shutil.disk_usage(path).free / GB
    except OSError:
        return None


def roots(data_dir: Path) -> list[Path]:
    """Every reachable place, the chosen ones first."""
    places = load(data_dir)
    wanted = [_root(data_dir, places.clips or places.videos), _root(data_dir, places.videos),
              *([Path(places.spare)] if places.spare else []), *(Path(p) for p in places.known), data_dir]
    return [r for r in dict.fromkeys(wanted) if there(data_dir, r)]


def in_use(data_dir: Path) -> list[Path]:
    """The places new files may go to now."""
    p = load(data_dir)
    return list(dict.fromkeys([_root(data_dir, p.videos), _root(data_dir, p.clips or p.videos), *([Path(p.spare)] if p.spare else [])]))


def root_for(data_dir: Path, *, clip: bool = False, need_gb: float = 0.0) -> Path:
    """Where a new file goes: the chosen place, or the spare one when the chosen drive is (nearly) full or not connected."""
    places = load(data_dir)
    chosen = _root(data_dir, (places.clips if clip else None) or places.videos)
    spare = Path(places.spare) if places.spare and places.spare != str(chosen) else None
    here = there(data_dir, chosen)
    if here and spare is None:
        return chosen
    if here:
        free = free_gb(chosen)
        if free is None or free >= max(places.keep_free_gb, need_gb):
            return chosen
        if there(data_dir, spare) and (free_gb(spare) or 0.0) > free:
            return spare
        return chosen
    if spare is not None and there(data_dir, spare):
        return spare
    raise PlaceError(f"The folder for your videos isn't there: {chosen}. Connect that drive, or choose another folder in "
                     f"Settings, Storage.")


def work_dir(data_dir: Path) -> Path:
    """Files needed while a video is made. They go with the videos; an unplugged drive never stops the app from starting."""
    try:
        root = root_for(data_dir)
    except PlaceError:
        root = data_dir
    return root / "work"


def work_dirs(data_dir: Path) -> list[Path]:
    return [r / "work" for r in roots(data_dir) if (r / "work").is_dir()]


# ------------------------------------------------------------------ choosing a folder
def _inside(path: Path, other: Path) -> bool:
    return path == other or path.is_relative_to(other)


_SYSTEM = re.compile(r"^(?:[a-z]:\\(?:windows|program files|program files \(x86\)|programdata|\$recycle\.bin|system volume information)"
                     r"(?:\\|$)|/(?:bin|boot|dev|etc|lib|lib64|proc|run|sbin|sys|usr)(?:/|$))", re.IGNORECASE)


def prepare(data_dir: Path, text: str, *, own_folder: bool = True) -> Path:
    """Make a folder the owner named ready as a place, and return the folder really used.

    A drive root or a folder with other things in it gets its own subfolder, so CLIPFORGE's files never mix with the
    owner's. Raises :class:`PlaceError` with a plain reason."""
    text = (text or "").strip().strip('"')
    if not text:
        raise PlaceError("Choose a folder first.")
    if re.fullmatch(r"[A-Za-z]:", text):
        text += "\\"
    path = Path(text).expanduser()
    if not path.is_absolute():
        raise PlaceError("Give the whole path, from the drive on (for example D:\\Videos).")
    path = Path(os.path.normpath(path))
    if _SYSTEM.match(str(path)):
        raise PlaceError("That is a system folder. Choose a folder of your own.")
    drive = Path(path.anchor)
    if not drive.exists():
        raise PlaceError(f"There is no drive {path.anchor} on this PC right now.")
    if path == data_dir:
        return data_dir
    if _inside(path, data_dir):
        raise PlaceError("That folder belongs to CLIPFORGE itself. Choose one outside it.")
    if own_folder and path.is_dir() and not (path / MARK).is_file():
        try:
            busy = path == drive or any(path.iterdir())
        except OSError as exc:
            raise PlaceError(f"Windows doesn't let CLIPFORGE look into {path}. Choose another folder.") from exc
        if busy:
            path = path / FOLDER
    if path.exists() and not path.is_dir():
        raise PlaceError(f"{path} is a file, not a folder.")
    probe = path / f".test-{uuid.uuid4().hex[:8]}"
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe.write_bytes(b"x" * 4096)
        probe.unlink()
        if own_folder and not (path / MARK).is_file():
            (path / MARK).write_text("CLIPFORGE keeps videos in this folder. Please leave this file here.\n", encoding="utf-8")
    except OSError as exc:
        raise PlaceError(f"CLIPFORGE can't write into {path} ({exc.strerror or exc.__class__.__name__}). "
                         "Choose another folder.") from exc
    return path


def choose(data_dir: Path, *, videos=..., clips=..., spare=..., copies=..., keep_free_gb: float | None = None) -> Places:
    """Change where new files go. ``None`` or "" sets one back; what is left out stays."""
    now = load(data_dir)
    new = Places(**{**now.__dict__, "known": list(now.known)})

    def ready(text: str | None) -> str | None:
        if not text:
            return None
        root = prepare(data_dir, text)
        return None if root == data_dir else str(root)

    if videos is not ...:
        new.videos = ready(videos)
    if clips is not ...:
        new.clips = ready(clips)
        if clips and new.clips is None:
            new.clips = str(data_dir)
    if spare is not ...:
        new.spare = str(prepare(data_dir, spare)) if spare else None
    if copies is not ...:
        new.copies = str(prepare(data_dir, copies, own_folder=False)) if copies else None
    if keep_free_gb is not None:
        new.keep_free_gb = min(500.0, max(1.0, float(keep_free_gb)))
    if new.clips == new.videos:
        new.clips = None
    save(data_dir, new)
    return new


# ------------------------------------------------------------------ what the owner sees
def drives() -> list[Path]:
    """The drives of this PC (Windows letters; elsewhere the mounted disks)."""
    if os.name == "nt":  # pragma: no cover - Windows only
        try:
            import ctypes

            mask = ctypes.windll.kernel32.GetLogicalDrives()
            kinds = ctypes.windll.kernel32.GetDriveTypeW
            letters = [f"{c}:\\" for i, c in enumerate(string.ascii_uppercase) if mask >> i & 1]
            return [Path(d) for d in letters if kinds(d) in (2, 3, 4, 6)]  # removable, fixed, network, RAM disk
        except (OSError, AttributeError):
            return [Path(f"{c}:\\") for c in string.ascii_uppercase if Path(f"{c}:\\").exists()]
    found = [Path("/")]
    for base in ("/mnt", "/media", "/Volumes"):
        try:
            for child in sorted(Path(base).iterdir()):
                found += [child] if child.is_mount() else [g for g in (sorted(child.iterdir()) if child.is_dir() else []) if g.is_mount()]
        except OSError:
            continue
    return found


def drive_view(path: Path) -> dict | None:
    try:
        usage = shutil.disk_usage(path)
    except OSError:
        return None
    return {"path": str(path), "name": str(path).rstrip("\\") or "/", "free": usage.free, "total": usage.total}


def subfolders(path: Path) -> list[dict]:
    out = []
    try:
        with os.scandir(path) as entries:
            for entry in entries:
                try:
                    if entry.is_dir() and not entry.name.startswith((".", "$")) and not _SYSTEM.match(entry.path):
                        out.append({"name": entry.name, "path": entry.path})
                except OSError:
                    continue
    except OSError as exc:
        raise PlaceError(f"{path} can't be opened.") from exc
    return sorted(out, key=lambda e: e["name"].casefold())[:500]


def size_of(folder: Path) -> tuple[int, int]:
    """Bytes and number of files."""
    total = count = 0
    for base, _, files in os.walk(folder):
        for name in files:
            try:
                total += os.stat(os.path.join(base, name)).st_size
                count += 1
            except OSError:
                continue
    return total, count


# ------------------------------------------------------------------ moving
@dataclass
class Moving:
    files: int = 0
    bytes: int = 0
    total_files: int = 0
    total_bytes: int = 0
    left: list[str] = field(default_factory=list)


def to_move(data_dir: Path) -> list[tuple[Path, Path, int]]:
    """(from, to, bytes) of every stored file that isn't in the place chosen for it."""
    out = []
    places = load(data_dir)
    for root in roots(data_dir):
        media = root / "media"
        for base, _, files in os.walk(media):
            for name in files:
                src = Path(base) / name
                key = src.relative_to(media).as_posix()
                if name.endswith(".moving"):
                    continue
                target = _root(data_dir, (places.clips if CLIPS_RE.match(key) else None) or places.videos)
                if target == root:
                    continue
                try:
                    out.append((src, target / "media" / key, src.stat().st_size))
                except OSError:
                    continue
    return out


def move_all(data_dir: Path, *, progress=None, stop=None, busy=None) -> Moving:
    """Bring every stored file to its chosen place. One file at a time: copied, compared, and only then removed from the old
    place, so stopping it, a crash or a pulled plug never loses a video. A file in use stays and is named in ``left``; so does one ``busy(name)`` says a running job needs."""
    plan = to_move(data_dir)
    waiting = [p for p in plan if busy is not None and busy(p[0].as_posix())]
    plan = [p for p in plan if p not in waiting]
    state = Moving(total_files=len(plan), total_bytes=sum(p[2] for p in plan), left=[p[0].name for p in waiting])
    for target in {p[1].drive or p[1].anchor for p in plan}:
        here = [p for p in plan if (p[1].drive or p[1].anchor) == target]
        root = next(r for r in (_root(data_dir, load(data_dir).videos), _root(data_dir, load(data_dir).clips)) if here[0][1].is_relative_to(r))
        if not there(data_dir, root):
            raise PlaceError(f"The new folder isn't there: {root}. Connect that drive and start again.")
    needed: dict[int, int] = {}
    for src, dest, size in plan:
        probe = dest
        while not probe.exists():
            probe = probe.parent
        device = probe.stat().st_dev
        if src.stat().st_dev != device:
            needed[device] = needed.get(device, 0) + size
            if shutil.disk_usage(probe).free < needed[device] + GB:
                raise PlaceError(f"There isn't enough room on {dest.anchor}: about {sum(p[2] for p in plan) / GB:.1f} GB is needed. "
                                 "Free some space there, or choose another drive.")
    for src, dest, size in plan:
        if stop is not None and stop():
            break
        try:
            move_file(src, dest)
        except FileNotFoundError:
            pass  # deleted meanwhile
        except OSError as exc:
            log.warning("Could not move %s: %s", src, exc)
            state.left.append(src.name)
            continue
        state.files += 1
        state.bytes += size
        if progress is not None:
            progress(state)
    for root in roots(data_dir):
        _drop_empty(root / "media")
    return state


def move_file(src: Path, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not dest.exists():
        tmp = dest.with_name(dest.name + ".moving")
        size = src.stat().st_size
        try:
            shutil.copy2(src, tmp)
            with open(tmp, "rb+") as handle:
                os.fsync(handle.fileno())
            if tmp.stat().st_size != size or src.stat().st_size != size:
                raise OSError("the copy isn't complete")
            if not dest.exists():  # a newer version may have been written meanwhile
                os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    for attempt in range(4):
        try:
            src.unlink(missing_ok=True)
            return
        except PermissionError:  # Windows: the file is open (being played); the copy is in place already
            if attempt == 3:
                raise
            time.sleep(0.3)


def _drop_empty(folder: Path) -> None:
    for base, _, _ in os.walk(folder, topdown=False):
        if Path(base) != folder:
            try:
                os.rmdir(base)
            except OSError:
                continue


# ------------------------------------------------------------------ the owner's own copies
def put_copy(data_dir: Path, video: Path, *, group: str, name: str) -> Path | None:
    """A finished clip under its own title in the folder the owner chose; costs no space on the same drive (a hard link)."""
    folder = load(data_dir).copies
    if not folder:
        return None
    base = Path(folder)
    if not base.is_dir():
        log.warning("The folder for copies isn't there: %s", base)
        return None
    target = base / group if group else base
    target.mkdir(parents=True, exist_ok=True)
    stem, suffix = Path(name).stem, Path(name).suffix or video.suffix
    dest = target / f"{stem}{suffix}"
    for n in range(2, 100):
        if not dest.exists():
            break
        if os.path.samefile(dest, video):
            return dest
        dest = target / f"{stem} ({n}){suffix}"
    try:
        os.link(video, dest)
    except OSError:
        tmp = dest.with_name(dest.name + ".part")
        try:
            shutil.copyfile(video, tmp)
            os.replace(tmp, dest)
        finally:
            tmp.unlink(missing_ok=True)
    return dest
