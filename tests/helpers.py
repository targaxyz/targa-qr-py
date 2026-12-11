"""Test images: QR codes rendered with segno, then made hard to read."""

from __future__ import annotations

import io
import random

import segno
from PIL import Image, ImageFilter


def qr(payload: "str | bytes", module: int = 4, quiet: int = 4, error: str = "m") -> Image.Image:
    """A dark-on-light code, mode L."""
    code = segno.make_qr(payload, error=error, boost_error=False)
    rows = list(code.matrix_iter(scale=module, border=quiet))
    data = bytes(0 if dark else 255 for row in rows for dark in row)
    return Image.frombytes("L", (len(rows[0]), len(rows)), data)


def encode(im: Image.Image, fmt: str = "PNG", **kw) -> bytes:
    out = io.BytesIO()
    im.save(out, fmt, **kw)
    return out.getvalue()


def luma(im: Image.Image) -> tuple[int, int, bytes]:
    im = im.convert("L")
    return im.size[0], im.size[1], im.tobytes()


def recolor(im: Image.Image, dark: tuple, light: tuple) -> Image.Image:
    """Black becomes ``dark``, white becomes ``light`` (RGB)."""
    l = im.convert("L")
    return Image.merge(
        "RGB", [l.point(lambda v, d=d, li=li: round(d + (li - d) * v / 255)) for d, li in zip(dark, light)]
    )


def noise(w: int, h: int, seed: int) -> bytes:
    return random.Random(seed).randbytes(w * h)


def finder_flood(side: int, module: int) -> bytes:
    """A sheet covered with finder patterns, the squares a decoder looks for first."""
    px = bytearray(b"\xff") * (side * side)
    cell = 9 * module
    for cy in range(side // cell):
        for cx in range(side // cell):
            for y in range(7 * module):
                for x in range(7 * module):
                    mx, my = x // module, y // module
                    ring = mx in (0, 6) or my in (0, 6)
                    core = 2 <= mx <= 4 and 2 <= my <= 4
                    if ring or core:
                        px[(cy * cell + module + y) * side + cx * cell + module + x] = 0
    return bytes(px)


def photo(w: int, h: int, seed: int) -> Image.Image:
    """A busy background: blurred random blocks."""
    rng = random.Random(seed)
    small = Image.frombytes("RGB", (max(w // 16, 1), max(h // 16, 1)), rng.randbytes(max(w // 16, 1) * max(h // 16, 1) * 3))
    return small.resize((w, h), Image.Resampling.BILINEAR).filter(ImageFilter.GaussianBlur(2))
