"""Photoshop files (0.11.0): open a PSD as layers that can be edited here, and save a picture with its layers for Photoshop.

Written from Adobe's published description of the format; nothing else is needed for it. Read: 8 and 16 bit RGB, grey and CMYK,
raw, RLE and ZIP data, groups (their layers one after the other), masks, hidden layers, opacity, blend modes. What Photoshop works
out itself (adjustment layers, live effects, editable words) comes over as the pixels that are in the file, if there are any."""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

import numpy as np

BLENDS = {b"norm": "normal", b"pass": "normal", b"mul ": "multiply", b"scrn": "screen", b"over": "overlay", b"dark": "darken", b"lite": "lighten", b"div ": "dodge", b"idiv": "burn", b"hLit": "hard", b"sLit": "soft",
          b"diff": "difference", b"smud": "exclusion", b"lddg": "add", b"hue ": "hue", b"sat ": "saturation", b"colr": "color", b"lum ": "luminosity"}
_BACK = {v: k for k, v in reversed(list(BLENDS.items()))} | {"normal": b"norm"}
MOST = 120_000_000  # pixels of one layer


class BadFile(ValueError):
    pass


@dataclass
class Layer:
    name: str
    x: int
    y: int
    im: np.ndarray  # RGBA
    opacity: float = 1.0
    blend: str = "normal"
    hidden: bool = False
    words: Words | None = None


@dataclass
class Words:
    """What stands in a text layer (0.12.0), so that it can be written anew."""

    text: str
    font: str = ""
    colour: str = "#000000"
    align: str = "left"


def _words(data: bytes) -> Words | None:
    """The words, the font and the colour out of a text layer's own data (the block "TySh")."""
    at = data.find(b"Txt TEXT")
    if at < 0 or at + 12 > len(data):
        return None
    count = struct.unpack_from(">I", data, at + 8)[0]
    text = data[at + 12:at + 12 + 2 * min(count, 5000)].decode("utf-16-be", "ignore").rstrip("\0")
    text = re.sub(r"[\r\x03\u2028\u2029]", "\n", text).strip("\n")
    if not text.strip():
        return None
    out = Words(text)
    at = data.find(b"EngineDatatdta")
    if at < 0 or at + 18 > len(data):
        return out
    raw = data[at + 18:at + 18 + struct.unpack_from(">I", data, at + 14)[0]]
    run = raw[max(0, raw.find(b"/StyleRun")):]
    if m := re.search(rb"/FillColor\s*<<\s*/Type\s+1\s*/Values\s*\[\s*([\d.\s-]+)\]", run):
        v = [float(x) for x in m.group(1).split()]
        if len(v) == 4:  # how solid it is, then red, green, blue
            out.colour = "#" + "".join(f"{round(min(1.0, max(0.0, x)) * 255):02X}" for x in v[1:])
    if m := re.search(rb"/Justification\s+(\d)", raw):
        out.align = {b"1": "right", b"2": "center"}.get(m.group(1), "left")
    names = [_engine_text(n) for n in re.findall(rb"/Name\s*\(((?:\\.|[^\\)])*)\)", raw[max(0, raw.find(b"/FontSet")):], re.DOTALL)]
    if names and (m := re.search(rb"/Font\s+(\d+)", run)):
        out.font = names[min(int(m.group(1)), len(names) - 1)][:80]
    return out


def _engine_text(raw: bytes) -> str:
    raw = re.sub(rb"\\(.)", rb"\1", raw, flags=re.DOTALL)
    return raw[2:].decode("utf-16-be", "ignore") if raw[:2] == b"\xfe\xff" else raw.decode("latin-1")


class _In:
    def __init__(self, data: bytes):
        self.d, self.at = memoryview(data), 0

    def take(self, n: int) -> bytes:
        if n < 0 or self.at + n > len(self.d):
            raise BadFile("This Photoshop file is cut off or damaged.")
        out = bytes(self.d[self.at:self.at + n])
        self.at += n
        return out

    def get(self, form: str) -> tuple:
        return struct.unpack(">" + form, self.take(struct.calcsize(">" + form)))


def _unpack_row(data: bytes, wide: int) -> bytes:
    out, i, n = bytearray(), 0, len(data)
    while i < n and len(out) < wide:
        c = data[i]
        i += 1
        if c < 128:
            out += data[i:i + c + 1]
            i += c + 1
        elif c > 128:
            out += data[i:i + 1] * (257 - c)
            i += 1
    return bytes(out[:wide]).ljust(wide, b"\0")


def _pack_row(row: np.ndarray) -> bytes:
    """PackBits: runs of the same value short, the rest as it is."""
    out = bytearray()
    ends = np.flatnonzero(np.diff(row)) + 1
    starts = np.concatenate([[0], ends])
    lengths = np.diff(np.concatenate([starts, [len(row)]]))
    data = row.tobytes()
    plain = 0  # from where plain bytes wait to be written

    def write(a: int, b: int) -> None:
        while a < b:
            n = min(128, b - a)
            out.append(n - 1)
            out.extend(data[a:a + n])
            a += n
    for s, n in zip(starts.tolist(), lengths.tolist(), strict=True):
        if n < 3:
            continue
        write(plain, s)
        left = n
        while left > 0:
            k = min(128, left)
            if k == 1:
                out += bytes((0, data[s]))
            else:
                out += bytes((257 - k, data[s]))
            left -= k
        plain = s + n
    write(plain, len(data))
    return bytes(out)


def _plane(raw: bytes, w: int, h: int, bits: int) -> np.ndarray:
    size = w * h * bits // 8
    if len(raw) < size:
        raw = raw.ljust(size, b"\0")
    return np.frombuffer(raw[:size], np.uint8).reshape(h, w) if bits == 8 else (np.frombuffer(raw[:size], ">u2").reshape(h, w) >> 8).astype(np.uint8)


def _channel(f: _In, w: int, h: int, bits: int, size: int, big: bool) -> np.ndarray:
    end = f.at + size
    how = f.get("H")[0] if size >= 2 else 0
    row = w * bits // 8
    if how == 0:
        raw = f.take(min(end - f.at, row * h))
    elif how == 1:
        counts = f.get(f"{h}{'I' if big else 'H'}")
        raw = b"".join(_unpack_row(f.take(c), row) for c in counts)
    else:
        d = zlib.decompressobj()
        raw = d.decompress(f.take(end - f.at), row * h)
        if how == 3:
            a = np.frombuffer(raw.ljust(row * h, b"\0")[: row * h], np.uint8 if bits == 8 else ">u2").reshape(h, w)
            raw = np.cumsum(a, axis=1, dtype=np.uint8 if bits == 8 else np.uint16).astype(np.uint8 if bits == 8 else ">u2").tobytes()
    f.at = end
    return _plane(raw, w, h, bits)


def _rgb(planes: list[np.ndarray], mode: int, palette: bytes) -> np.ndarray:
    if mode == 3:
        return np.dstack(planes[:3])
    if mode in (1, 8):
        return np.dstack([planes[0]] * 3)
    if mode == 2:
        return np.frombuffer(palette[:768], np.uint8).reshape(3, 256).T[planes[0]]
    if mode == 4:  # CMYK, stored turned round
        k = planes[3].astype(np.uint16)
        return np.dstack([(p.astype(np.uint16) * k // 255).astype(np.uint8) for p in planes[:3]])
    raise BadFile("This Photoshop file has colours that can't be read here. In Photoshop choose Image, Mode, RGB and save it again.")


def read(path: Path) -> tuple[int, int, list[Layer]]:
    """(width, height, layers from the bottom to the top)"""
    f = _In(path.read_bytes())
    if f.take(4) != b"8BPS":
        raise BadFile("That isn't a Photoshop file.")
    version = f.get("H")[0]
    f.take(6)
    channels, H, W, bits, mode = f.get("HIIHH")
    if version not in (1, 2) or bits not in (8, 16) or not 0 < W * H <= MOST or channels > 56:
        raise BadFile("This Photoshop file can't be read here (only 8 or 16 bits a colour). Save it as 8 bit and try again.")
    big = version == 2
    palette = f.take(f.get("I")[0])
    f.take(f.get("I")[0])
    long = "Q" if big else "I"
    end = f.get(long)[0] + f.at
    layers: list[Layer] = []
    if end > f.at and (info := f.get(long)[0]):
        layers = _layers(f, mode, bits, palette, big, info)
    f.at = end
    if not layers:  # flat: the finished picture
        how = f.get("H")[0]
        row = W * bits // 8
        if how == 1:
            counts = f.get(f"{H * channels}{'I' if big else 'H'}")
            planes = [_plane(b"".join(_unpack_row(f.take(c), row) for c in counts[n * H:(n + 1) * H]), W, H, bits) for n in range(channels)]
        elif how == 0:
            planes = [_plane(f.take(row * H), W, H, bits) for _ in range(channels)]
        else:
            raise BadFile("This Photoshop file can't be read here. Save it again with “Maximize compatibility” on.")
        base = {4: 4, 3: 3}.get(mode, 1)
        a = planes[base] if len(planes) > base else np.full((H, W), 255, np.uint8)
        layers = [Layer("Picture", 0, 0, np.dstack([_rgb(planes, mode, palette), a]))]
    return W, H, layers


def _layers(f: _In, mode: int, bits: int, palette: bytes, big: bool, info: int) -> list[Layer]:
    stop = f.at + info
    count = abs(f.get("h")[0])
    heads = []
    for _ in range(count):
        top, left, bottom, right, n = f.get("iiiiH")
        chans = [f.get("hQ" if big else "hI") for _ in range(n)]
        if f.take(4) != b"8BIM":
            raise BadFile("This Photoshop file is damaged.")
        blend = f.take(4)
        opacity, _clip, flags, _ = f.get("BBBB")
        extra = f.get("I")[0]
        after = f.at + extra
        mask = None
        size = f.get("I")[0]
        if size >= 18:
            at = f.at
            mt, ml, mb, mr, back, mflags = f.get("iiiiBB")
            f.at = at
            if not mflags & 2:
                mask = (mt, ml, mb, mr, back)
        f.take(size)
        f.take(f.get("I")[0])
        name_length = f.get("B")[0]
        name = f.take(name_length).decode("latin-1")
        f.take(-(name_length + 1) % 4)
        section, words = 0, None
        while f.at + 12 <= after:
            sign, key = f.take(4), f.take(4)
            if sign not in (b"8BIM", b"8B64"):
                break
            size = f.get("Q" if big and key in (b"LMsk", b"Lr16", b"Lr32", b"Layr", b"Mt16", b"Mt32", b"Mtrn", b"Alph", b"FMsk", b"lnk2", b"FEid", b"FXid", b"PxSD") else "I")[0]
            data = f.take(size)
            f.take(size % 2 if f.at < after and size % 2 else 0)
            if key == b"luni" and len(data) >= 4:
                name = data[4:4 + 2 * struct.unpack(">I", data[:4])[0]].decode("utf-16-be", "ignore").rstrip("\0") or name
            if key in (b"lsct", b"lsdk") and len(data) >= 4:
                section = struct.unpack(">I", data[:4])[0]
            if key == b"TySh":
                words = _words(data)
        f.at = after
        heads.append((top, left, bottom, right, chans, blend, opacity, flags, mask, name, section, words))
    made: list[Layer] = []
    groups: list[tuple[int, int]] = []  # where a group began in ``made``
    for top, left, bottom, right, chans, blend, opacity, flags, mask, name, section, words in heads:
        w, h = right - left, bottom - top
        got: dict[int, np.ndarray] = {}
        for kind, size in chans:
            cw, ch = (mask[3] - mask[1], mask[2] - mask[0]) if kind == -2 and mask else (w, h)
            if (kind < -1 and not (kind == -2 and mask)) or cw <= 0 or ch <= 0 or cw * ch > MOST:
                f.take(size)
                continue
            got[kind] = _channel(f, cw, ch, bits, size, big)
        if section == 3:  # the bottom end of a group
            groups.append((len(made), 0))
            continue
        if section in (1, 2):  # the group itself: what it does goes for everything in it
            start = groups.pop()[0] if groups else len(made)
            for one in made[start:]:
                one.hidden = one.hidden or bool(flags & 2)
                one.opacity *= opacity / 255
            continue
        base = {4: 4, 3: 3}.get(mode, 1)
        if w <= 0 or h <= 0 or not all(i in got for i in range(base)):
            continue
        a = got.get(-1, np.full((h, w), 255, np.uint8))
        if mask and -2 in got:
            whole = np.full((h, w), mask[4], np.uint8)
            y0, x0 = mask[0] - top, mask[1] - left
            m = got[-2]
            ys, xs, ye, xe = max(0, y0), max(0, x0), min(h, y0 + m.shape[0]), min(w, x0 + m.shape[1])
            if ye > ys and xe > xs:
                whole[ys:ye, xs:xe] = m[ys - y0:ye - y0, xs - x0:xe - x0]
            a = (a.astype(np.uint16) * whole // 255).astype(np.uint8)
        made.append(Layer(name[:80] or "Layer", left, top, np.dstack([_rgb([got[i] for i in range(base)], mode, palette), a]), opacity / 255, BLENDS.get(blend, "normal"), bool(flags & 2), words))
    f.at = stop
    return made


def write(path: Path, w: int, h: int, layers: list[Layer], whole: np.ndarray) -> None:
    """``whole``: the finished picture (RGB), which programs without layers show."""
    def rows(plane: np.ndarray) -> tuple[bytes, bytes]:
        packed = [_pack_row(r) for r in np.ascontiguousarray(plane)]
        return b"".join(struct.pack(">H", len(p)) for p in packed), b"".join(packed)

    heads, bodies = [], []
    for layer in layers:
        im = layer.im
        lh, lw = im.shape[:2]
        datas = []
        for plane in (im[..., 3], im[..., 0], im[..., 1], im[..., 2]):
            counts, data = rows(plane)
            datas.append(struct.pack(">H", 1) + counts + data)
        name = layer.name[:80] or "Layer"
        short = name.encode("latin-1", "replace")[:60]
        pascal = bytes([len(short)]) + short
        pascal += b"\0" * (-len(pascal) % 4)
        wide = name.encode("utf-16-be")
        luni = struct.pack(">I", len(wide) // 2) + wide
        luni += b"\0" * (len(luni) % 2)
        extra = struct.pack(">II", 0, 0) + pascal + b"8BIMluni" + struct.pack(">I", len(luni)) + luni
        heads.append(struct.pack(">iiiiH", layer.y, layer.x, layer.y + lh, layer.x + lw, 4) + b"".join(struct.pack(">hI", c, len(d)) for c, d in zip((-1, 0, 1, 2), datas, strict=True))
                     + b"8BIM" + _BACK.get(layer.blend, b"norm") + struct.pack(">BBBBI", round(max(0.0, min(1.0, layer.opacity)) * 255), 0, 8 | (2 if layer.hidden else 0), 0, len(extra)) + extra)
        bodies += datas
    info = struct.pack(">h", len(layers)) + b"".join(heads) + b"".join(bodies)
    info += b"\0" * (-len(info) % 4)
    section = struct.pack(">I", len(info)) + info + struct.pack(">I", 0)
    flat = [rows(whole[..., c]) for c in range(3)]
    path.write_bytes(b"8BPS" + struct.pack(">H", 1) + b"\0" * 6 + struct.pack(">HIIHH", 3, h, w, 8, 3) + struct.pack(">II", 0, 0) + struct.pack(">I", len(section)) + section
                     + struct.pack(">H", 1) + b"".join(c for c, _ in flat) + b"".join(d for _, d in flat))
