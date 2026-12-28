"""A picture for the print shop (0.12.0): a PDF in the four printing colours, in its real size, with 3 mm to cut off if wanted.

The colours are worked out by a general rule (black taken out of the grey parts, at most 300 % ink). No printer's own profile is used,
and the window says so: a shop with its own profile gets the best result from the PNG."""

from __future__ import annotations

from pathlib import Path

import numpy as np

#: The long and the short side in millimetres.
PAPERS: dict[str, tuple[str, float, float]] = {"a3": ("A3 poster", 420, 297), "a4": ("A4 page", 297, 210), "a5": ("A5 flyer", 210, 148), "a6": ("A6 postcard", 148, 105), "card": ("Business card", 85, 55), "photo": ("Photo 10 × 15 cm", 152, 102)}
DPI = 300
MOST_INK = 3.0


def size_mm(w: int, h: int, paper: str) -> tuple[float, float]:
    """How large the picture is on that paper, in its own shape."""
    long, short = PAPERS[paper][1:]
    pw, ph = (long, short) if w >= h else (short, long)
    k = min(pw / w, ph / h)
    if abs((pw / ph) / (w / h) - 1) < 0.025:  # the same shape but for a hair: exactly the paper
        return pw, ph
    return w * k, h * k


def inks(im: np.ndarray) -> np.ndarray:
    """RGB as cyan, magenta, yellow and black (0-255). Grey is printed mostly with black, so it stays grey and dries."""
    out = np.empty((*im.shape[:2], 4), np.uint8)
    for a in range(0, im.shape[0], 512):  # in strips: a large poster would need gigabytes at once
        cmy = 1 - im[a:a + 512, :, :3].astype(np.float32) / 255
        least = cmy.min(2)
        k = np.clip((least - 0.25) / 0.75, 0, 1) ** 1.25
        c = (cmy - k[..., None] * 0.92) / np.maximum(1e-3, 1 - k[..., None] * 0.92)
        c = np.clip(c, 0, 1)
        total = c.sum(2) + k
        over = total > MOST_INK
        c[over] *= ((MOST_INK - k[over]) / np.maximum(1e-3, c[over].sum(1)))[:, None]
        out[a:a + 512] = np.dstack([c, k]) * 255 + 0.5
    return out


def bleed(im: np.ndarray, px: int) -> np.ndarray:
    """The edge mirrored outwards, so that no white line shows where the paper is cut."""
    return np.pad(im, ((px, px), (px, px), (0, 0)), mode="reflect") if px else im


def save(im: np.ndarray, dest: Path, mm: tuple[float, float], *, edge: float = 0.0, title: str = "") -> None:
    """``im``: the page in RGB without its edge; ``mm``: its real size; ``edge``: millimetres to be cut off, on every side."""
    import io

    from PIL import Image

    im = bleed(im, round(edge * im.shape[1] / mm[0]))
    jpg = io.BytesIO()
    Image.fromarray(inks(im), "CMYK").save(jpg, "JPEG", quality=95, subsampling=0)
    body = jpg.getvalue()
    pt = 72 / 25.4
    w, h, e = (mm[0] + 2 * edge) * pt, (mm[1] + 2 * edge) * pt, edge * pt
    draw = f"q {w:.3f} 0 0 {h:.3f} 0 0 cm /Im0 Do Q".encode()
    name = title.encode("utf-16-be").hex().upper()
    parts = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w:.3f} {h:.3f}] /BleedBox [0 0 {w:.3f} {h:.3f}] /TrimBox [{e:.3f} {e:.3f} {w - e:.3f} {h - e:.3f}] "
              "/Resources << /XObject << /Im0 5 0 R >> >> /Contents 4 0 R >>").encode(),
             b"<< /Length %d >>\nstream\n%s\nendstream" % (len(draw), draw),
             # what Pillow writes is turned round (0 = full ink), as Photoshop does it; "Decode" turns it back
             b"<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /DeviceCMYK /BitsPerComponent 8 /Decode [1 0 1 0 1 0 1 0] /Filter /DCTDecode /Length %d >>\nstream\n%s\nendstream" % (im.shape[1], im.shape[0], len(body), body),
             f"<< /Title <FEFF{name}> /Producer (CLIPFORGE AI) >>".encode()]
    out, places = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"), []
    for n, part in enumerate(parts, 1):
        places.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (n, part)
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(parts) + 1) + b"".join(b"%010d 00000 n \n" % x for x in places)
    out += b"trailer\n<< /Size %d /Root 1 0 R /Info 6 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(parts) + 1, start)
    dest.write_bytes(out)
