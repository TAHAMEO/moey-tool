"""Add CLIPFORGE to Claude Desktop's config with one click (Windows app: Settings → Claude (MCP)).

Claude Desktop reads its MCP servers from ``claude_desktop_config.json``. Instead of asking the owner
to find that file and merge JSON by hand, the desktop app (which runs as the signed-in Windows user)
merges one entry, ``mcpServers.clipforge``, into it:

* every other setting and server in the file is kept exactly;
* the previous file is copied to ``claude_desktop_config.json.clipforge-backup`` first;
* a file that isn't valid JSON is never overwritten (the owner is told to fix or empty it);
* the write is atomic (a temporary file, then a rename), so Claude never reads half a file.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ENTRY = "clipforge"
BACKUP_SUFFIX = ".clipforge-backup"


class ConfigProblem(Exception):
    """The config file exists but can't be changed safely; the message says what to do."""


def candidates() -> list[Path]:
    """Where Claude Desktop keeps its config on this computer, most likely first."""
    home = Path.home()
    if sys.platform == "win32" or os.environ.get("APPDATA"):
        found: list[Path] = []
        appdata = os.environ.get("APPDATA")
        if appdata:
            found.append(Path(appdata) / "Claude" / "claude_desktop_config.json")
        local = os.environ.get("LOCALAPPDATA")
        if local:  # the Microsoft Store build keeps its files in its package folder
            packages = Path(local) / "Packages"
            try:
                found += sorted(p / "LocalCache" / "Roaming" / "Claude" / "claude_desktop_config.json"
                                for p in packages.glob("Claude_*") if p.is_dir())
            except OSError:
                pass
        return found
    if sys.platform == "darwin":
        return [home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
    return [Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config") / "Claude" / "claude_desktop_config.json"]


def config_path() -> Path | None:
    """The config file Claude Desktop uses: an existing one, else where a fresh install puts it.

    ``None`` when Claude Desktop doesn't seem to be installed for this user (no folder at all).
    """
    options = candidates()
    for path in options:
        if path.is_file():
            return path
    for path in options:
        if path.parent.is_dir():
            return path
    return None


def _read(path: Path) -> dict:
    if not path.is_file():
        return {}
    text = path.read_text(encoding="utf-8-sig")
    if not text.strip():
        return {}
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ConfigProblem(
            f"Claude Desktop's config file isn't valid JSON (line {exc.lineno}), so CLIPFORGE didn't touch it. "
            f"Open {path} in Notepad, fix it or delete everything in it, save, and try again.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("mcpServers", {}), dict):
        raise ConfigProblem(f"Claude Desktop's config file has an unexpected shape, so CLIPFORGE didn't touch it: {path}")
    return data


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.is_file():
        backup = path.with_name(path.name + BACKUP_SUFFIX)
        backup.write_bytes(path.read_bytes())
    temporary = path.with_name(path.name + ".clipforge-tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def status(path: Path | None, server: dict) -> dict:
    """What the Settings page shows: is Claude Desktop there, and is CLIPFORGE in its config?"""
    if path is None:
        return {"found": False, "path": None, "installed": False, "current": False}
    try:
        existing = _read(path).get("mcpServers", {}).get(ENTRY)
        problem = None
    except (ConfigProblem, OSError) as exc:
        existing, problem = None, str(exc)
    return {"found": True, "path": str(path), "installed": existing is not None,
            "current": existing == server, "problem": problem}


def install(path: Path, server: dict) -> bool:
    """Add (or update) the CLIPFORGE entry. True when the file changed."""
    data = _read(path)
    servers = dict(data.get("mcpServers") or {})
    if servers.get(ENTRY) == server:
        return False
    servers[ENTRY] = server
    _write(path, {**data, "mcpServers": servers})
    return True


def uninstall(path: Path) -> bool:
    """Take the CLIPFORGE entry out again (everything else stays). True when the file changed."""
    data = _read(path)
    servers = dict(data.get("mcpServers") or {})
    if ENTRY not in servers:
        return False
    del servers[ENTRY]
    _write(path, {**data, "mcpServers": servers})
    return True
