"""The owner's own fonts (0.8.6): a .ttf, .otf or .woff file, or the ZIP a font site gives, becomes a caption font.

What a font needs to work in a render is made sure of here: letters of a script CLIPFORGE writes captions in, one
fixed weight (a variable font would be drawn in its thin default) and a name no other font has. The file and a small
JSON with its name lie in ``<data_dir>/fonts``; ``captions.load_own_fonts`` puts them next to the built-in ones.
"""

from __future__ import annotations

import io
import json
import logging
import re
import unicodedata
import zipfile
from pathlib import Path

from ..vendor.autoclip import captions as vcaptions

log = logging.getLogger(__name__)

#: What can be given.
TYPES = {".ttf", ".otf", ".woff", ".zip"}
MAX_BYTES = 40 * 1024 * 1024
#: A family has many weights; captions want a heavy one.
HEAVY = 800
#: At most this many families from one ZIP.
FAMILIES = 6
_SAYS = {"latin": "English", "devanagari": "Hindi", "arabic": "Urdu"}


class FontError(ValueError):
    """Why a file can't be used, in words for the owner."""


def folder() -> Path:
    path = vcaptions.own_font_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


def _open(data: bytes, *, lazy: bool = True):
    from fontTools.ttLib import TTFont

    if data[:4] == b"wOF2":
        raise FontError("That is a WOFF2 file, made for websites. Give me the TTF or OTF of the same font.")
    if data[:4] == b"ttcf":
        raise FontError("That is a collection of fonts (TTC). Give me the single TTF or OTF of the weight you want.")
    try:
        font = TTFont(io.BytesIO(data), lazy=lazy)
        font.getBestCmap()
        font["name"], font["OS/2"], font["head"], font["hhea"]
        return font
    except Exception as exc:
        raise FontError("That file isn't a font I can read. Give me a TTF or OTF file.") from exc


def _names(font) -> tuple[str, str]:
    """(family, style) as the maker wrote them."""
    table = font["name"]
    family = table.getDebugName(16) or table.getDebugName(1) or ""
    style = table.getDebugName(17) or table.getDebugName(2) or ""
    return _tidy(family), _tidy(style)


def _tidy(text: str) -> str:
    text = "".join(c for c in unicodedata.normalize("NFKC", text) if c.isalnum() or c in " -" or unicodedata.category(c)[0] == "M")
    return re.sub(r"[\s-]+", " ", text).strip()[:32].strip()


def scripts(font) -> list[str]:
    """The scripts it has the letters of: latin, devanagari, arabic."""
    from .speech import _SCRIPT_LETTERS

    known = font.getBestCmap() or {}
    return [name for name, letters in _SCRIPT_LETTERS.items() if all(ord(c) in known for c in letters)]


def _weight(font) -> int:
    if "fvar" in font and (axis := next((a for a in font["fvar"].axes if a.axisTag == "wght"), None)):
        return round(min(axis.maxValue, HEAVY))
    return int(font["OS/2"].usWeightClass or 400)


def _italic(font) -> bool:
    return bool(font["head"].macStyle & 2 or font["OS/2"].fsSelection & 1)


def _pick(archive: Path) -> list[tuple[str, bytes]]:
    """From a ZIP (Google Fonts and font sites give one): of each family the upright font whose weight suits captions best."""
    best: dict[str, tuple[tuple, str, bytes]] = {}
    try:
        with zipfile.ZipFile(archive) as pack:
            inside = [i for i in pack.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in TYPES - {".zip"}
                      and not Path(i.filename).name.startswith("._") and 0 < i.file_size <= MAX_BYTES][:200]
            if sum(i.file_size for i in inside) > 12 * MAX_BYTES:
                raise FontError("That ZIP is too large. Give me the one TTF or OTF you want.")
            for info in inside:
                data = pack.read(info)
                try:
                    font = _open(data)
                    if not scripts(font):
                        continue
                    family = _names(font)[0].casefold()
                    rank = (not _italic(font), -abs(_weight(font) - HEAVY), "fvar" not in font)
                except FontError:
                    continue
                if family not in best or rank > best[family][0]:
                    best[family] = (rank, Path(info.filename).name, data)
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as exc:
        raise FontError("That ZIP can't be opened. Unpack it and give me the TTF or OTF inside.") from exc
    if not best:
        raise FontError("There is no usable font in that ZIP. Give me a TTF or OTF file.")
    return [(name, data) for _, name, data in list(best.values())[:FAMILIES]]


def _one_weight(font):
    """A variable font fixed at a heavy weight, every other axis at its normal place."""
    from fontTools.varLib import instancer

    where = {a.axisTag: min(a.maxValue, max(a.minValue, HEAVY)) if a.axisTag == "wght" else a.defaultValue for a in font["fvar"].axes}
    return instancer.instantiateVariableFont(font, where)


def _prepare(data: bytes, filename: str) -> dict:
    """One font file -> its entry in the folder."""
    import hashlib

    font = _open(data)
    if not (writes := scripts(font)):
        raise FontError("That font has no complete English, Hindi or Urdu alphabet, so captions would have holes.")
    family, style = _names(font)
    variable = "fvar" in font
    if variable:
        try:
            font = _one_weight(_open(data, lazy=False))
        except Exception as exc:
            raise FontError("That is a variable font I can't fix to one weight. Give me the “static” Bold of the same font.") from exc
        style = "" if family.casefold().endswith("bold") else "Bold"
    label = _tidy(f"{family or _tidy(Path(filename).stem)} {'' if style.casefold() in ('regular', 'normal', 'book', 'roman') or style.casefold() in family.casefold() else style}") or "Own font"
    slug = re.sub(r"[^a-z0-9]+", "_", unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode().lower()).strip("_")[:28]
    mark = hashlib.sha256(data).hexdigest()[:8]
    key, name = f"{vcaptions.OWN}{slug or mark}", f"{label} Own"  # a name of its own: a font of the same name on this computer may be another cut
    table = font["name"]
    table.names = [r for r in table.names if r.nameID not in (1, 2, 3, 4, 6, 16, 17, 21, 22, 25)]
    for number, text in ((1, name), (2, "Regular"), (3, f"{name} {mark}"), (4, name), (6, re.sub(r"[^A-Za-z0-9]", "", name) or f"Own{mark}")):
        table.setName(text, number, 3, 1, 0x409)
    font.flavor = None
    file = f"{key}_{mark}{'.otf' if font.sfntVersion == 'OTTO' else '.ttf'}"
    out = io.BytesIO()
    try:
        font.save(out)
        from PIL import ImageFont

        ImageFont.truetype(io.BytesIO(out.getvalue()), 40).getbbox("Aa")
    except Exception as exc:
        raise FontError("That font file is damaged. Download it again, or give me another weight of it.") from exc
    says = " and ".join(_SAYS[s] for s in writes)
    entry = {"key": key, "family": name, "label": label, "file": file, "scripts": writes, "note": f"Your own font, writes {says}"}
    for old in folder().glob(f"{key}_????????.?tf"):
        old.unlink(missing_ok=True)
    (folder() / file).write_bytes(out.getvalue())
    (folder() / f"{key}.json").write_text(json.dumps(entry, ensure_ascii=False), "utf-8")
    return entry


def add(path: Path, filename: str) -> list[dict]:
    """The fonts in a file, ready for captions: ``{"key","family","label","file","scripts","note"}`` each. Raises FontError."""
    if Path(filename).suffix.lower() not in TYPES:
        raise FontError("A font is a TTF, OTF or WOFF file, or the ZIP you downloaded.")
    if path.stat().st_size > MAX_BYTES * 4:
        raise FontError("That file is too large for a font.")
    files = _pick(path) if Path(filename).suffix.lower() == ".zip" else [(filename, path.read_bytes())]
    added, wrong = [], None
    for name, data in files:
        try:
            added.append(_prepare(data, name))
        except FontError as exc:
            wrong = exc
    if not added:
        raise wrong or FontError("There is no usable font in that file.")
    vcaptions.load_own_fonts()
    return added


def remove(key: str) -> None:
    if not re.fullmatch(rf"{vcaptions.OWN}[a-z0-9_]+", key):
        return
    for path in folder().glob(f"{key}_????????.?tf"):
        path.unlink(missing_ok=True)
    (folder() / f"{key}.json").unlink(missing_ok=True)
    vcaptions.load_own_fonts()


# ------------------------------------------------------------------ in the media library
def keep(db, path: Path, filename: str, *, license_note: str = "", tags: list[str] | None = None) -> list:
    """Add a font file to the media library; a font of the same name takes the place of the old one. Returns the items."""
    from sqlalchemy import select

    from ..db.models import LibraryItem, MediaAsset
    from ..storage import get_storage, sha256_file

    items = []
    for entry in add(path, filename):
        for old in db.execute(select(LibraryItem).where(LibraryItem.kind == "font")).scalars():
            if (old.meta or {}).get("key") == entry["key"]:
                asset = db.get(MediaAsset, old.asset_id) if old.asset_id else None
                if asset is not None and not asset.storage_key.endswith(entry["file"]):
                    get_storage().delete(asset.storage_key)
                db.delete(old)
                if asset is not None:
                    db.delete(asset)
        db.flush()
        file, key = folder() / entry["file"], f"library/font/{entry['file']}"
        size = get_storage().put_file(file, key)
        asset = MediaAsset(kind="library", storage_key=key, mime="font/otf" if file.suffix == ".otf" else "font/ttf", size_bytes=size,
                           sha256=sha256_file(file), info={"filename": filename})
        db.add(asset)
        db.flush()
        item = LibraryItem(kind="font", title=entry["label"], asset_id=asset.id, tags=tags or [], license_note=license_note[:2000],
                           rights_confirmed=True, meta=entry)
        db.add(item)
        db.flush()
        items.append(item)
    return items


def sync(db) -> None:
    """Before a render: fonts of the library that aren't in this machine's folder (another worker, a restored backup) are fetched."""
    import shutil

    from sqlalchemy import select

    from ..db.models import LibraryItem, MediaAsset
    from ..storage import get_storage

    for item in db.execute(select(LibraryItem).where(LibraryItem.kind == "font")).scalars():
        entry = item.meta or {}
        if not {"key", "family", "file", "note"} <= set(entry) or (folder() / entry["file"]).is_file():
            continue
        asset = db.get(MediaAsset, item.asset_id) if item.asset_id else None
        try:
            shutil.copyfile(get_storage().local_path(asset.storage_key), folder() / entry["file"])
            (folder() / f"{entry['key']}.json").write_text(json.dumps(entry, ensure_ascii=False), "utf-8")
        except Exception as exc:  # noqa: BLE001 - captions then use the style's own font
            log.warning("The font %s could not be fetched: %s", entry.get("label"), exc)
    vcaptions.load_own_fonts()
