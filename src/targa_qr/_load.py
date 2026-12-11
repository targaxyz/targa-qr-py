"""From an image file to grey planes, with the limits applied before the
pixels are decoded."""

from __future__ import annotations

import io
import struct
import warnings
from typing import Optional, Tuple

from PIL import Image, ImageChops

from ._scan import Input, work_size
from . import _gray as g
from ._types import (
    EncodedTooLarge,
    Options,
    Oversize,
    SideTooLong,
    TooManyPixels,
    Undecodable,
    UnsupportedFormat,
)

_PILLOW_FORMATS = {"png": "PNG", "jpeg": "JPEG", "webp": "WEBP", "gif": "GIF"}


def guess_format(data: bytes) -> Optional[str]:
    """The format from the file's first bytes: png, jpeg, webp, gif or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    return None


def header_size(data: bytes, fmt: str) -> Optional[Tuple[int, int]]:
    """Width and height from the file's header alone, before any decoder runs.
    ``None`` when the header cannot be read."""
    try:
        if fmt == "png" and data[12:16] == b"IHDR":
            return struct.unpack(">II", data[16:24])
        if fmt == "gif":
            return struct.unpack("<HH", data[6:10])
        if fmt == "webp":
            chunk = data[12:16]
            if chunk == b"VP8X":
                w = int.from_bytes(data[24:27], "little") + 1
                h = int.from_bytes(data[27:30], "little") + 1
                return w, h
            if chunk == b"VP8L":
                bits = int.from_bytes(data[21:25], "little")
                return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
            if chunk == b"VP8 ":
                w, h = struct.unpack("<HH", data[26:30])
                return w & 0x3FFF, h & 0x3FFF
        if fmt == "jpeg":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    return None
                marker = data[i + 1]
                if marker == 0xFF:
                    i += 1
                    continue
                length = int.from_bytes(data[i + 2 : i + 4], "big")
                if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                    h, w = struct.unpack(">HH", data[i + 5 : i + 9])
                    return w, h
                i += 2 + length
    except struct.error:
        return None
    return None


def _limits(width: int, height: int, options: Options) -> None:
    if width * height > options.max_pixels:
        raise TooManyPixels(width, height, options.max_pixels)
    if options.oversize == Oversize.REJECT and max(width, height) > options.max_side:
        raise SideTooLong(width, height, options.max_side)


def _flatten(im: Image.Image) -> Image.Image:
    """RGBA to RGB over a plain background: white, or black when what is drawn
    is itself light (a white code on a transparent background)."""
    alpha = im.getchannel("A")
    luma = im.convert("RGB").convert("L")
    weight = sum(v * c for v, c in enumerate(alpha.histogram()))
    weighted = ImageChops.multiply(luma, alpha)  # luma * alpha / 255
    light = sum(v * c for v, c in enumerate(weighted.histogram())) * 255
    background = (0, 0, 0, 255) if weight > 0 and light / weight > 200 else (255, 255, 255, 255)
    base = Image.new("RGBA", im.size, background)
    return Image.alpha_composite(base, im).convert("RGB")


def _to_input(im: Image.Image, options: Options) -> Input:
    mode = im.mode
    if mode in ("I;16", "I;16B", "I;16L", "I;16N", "I"):
        # 16-bit grey: to 8 bits the way a file viewer shows it.
        full = im.convert("I").point(lambda v: v * (1 / 257)).convert("L")
        return Input(full=full)
    if mode == "F":
        return Input(full=im.convert("L"))
    if mode == "P":
        im = im.convert("RGBA" if "transparency" in im.info else "RGB")
    elif mode == "1":
        im = im.convert("L")
    elif mode in ("LA", "La", "PA", "RGBa"):
        im = im.convert("RGBA")
    elif mode not in ("L", "RGB", "RGBA"):
        im = im.convert("RGB")
    if im.mode == "L":
        return Input(full=im)
    rgb = _flatten(im) if im.mode == "RGBA" else im
    full = rgb.convert("L")

    # The colour channels matter only where the image has colour to speak of.
    w, h = rgb.size
    r, gr, b = rgb.split()
    spread = ImageChops.subtract(
        ImageChops.lighter(ImageChops.lighter(r, gr), b),
        ImageChops.darker(ImageChops.darker(r, gr), b),
    )
    colourful = sum(spread.histogram()[41:])
    channels = []
    if colourful * 100 > w * h:
        cw, ch = work_size(w, h, options.max_side)
        for plane in (r, gr, b):
            channels.append(g.resize(plane, cw, ch) if (cw, ch) != (w, h) else plane)
    return Input(full=full, channels=channels)


def load(data: bytes, options: Options) -> Input:
    """Decodes ``data`` under the limits in ``options``."""
    if len(data) > options.max_encoded_bytes:
        raise EncodedTooLarge(len(data), options.max_encoded_bytes)
    fmt = guess_format(data)
    if fmt is None:
        raise UnsupportedFormat()
    # The size from the header, read here before the image reader sees the
    # file; the reader's own header is checked again below.
    declared = header_size(data, fmt)
    if declared is not None and declared[0] > 0 and declared[1] > 0:
        _limits(declared[0], declared[1], options)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            # Opening reads the header only: nothing is decoded yet.
            im = Image.open(io.BytesIO(data), formats=[_PILLOW_FORMATS[fmt]])
    except Image.DecompressionBombError:
        size = header_size(data, fmt) or (0, 0)
        raise TooManyPixels(size[0], size[1], options.max_pixels) from None
    except Exception as error:  # noqa: BLE001 - any reader failure is "undecodable"
        raise Undecodable(str(error) or type(error).__name__) from None
    width, height = im.size
    if width == 0 or height == 0:
        raise Undecodable("the image has no pixels")
    _limits(width, height, options)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", Image.DecompressionBombWarning)
            im.seek(0)
            im.load()
            return _to_input(im, options)
    except (TooManyPixels, SideTooLong):
        raise
    except Exception as error:  # noqa: BLE001
        raise Undecodable(str(error) or type(error).__name__) from None
