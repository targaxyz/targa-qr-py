"""The search: an ordered list of preparations, each followed by the decoder,
until the list or the time budget runs out."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import zxingcpp
from PIL import Image

from . import _gray as g
from ._types import Options, QrCode, Report, Step

#: No image is prepared or given to the decoder above this many pixels, so
#: one pass has a bounded cost whatever the options say.
MAX_PASS_PIXELS = 4_500_000

#: The largest payload a QR code holds is 2,953 bytes (version 40, level L);
#: anything beyond a generous multiple of that is dropped.
MAX_PAYLOAD = 8 * 1024

# QR codes, model 2 (versions 1 to 40): no Micro QR, no rMQR.
_FORMAT = getattr(zxingcpp.BarcodeFormat, "QRCodeModel2", zxingcpp.BarcodeFormat.QRCode)


@dataclass
class Input:
    """What the passes read from."""

    #: The whole image at full size, mode "L".
    full: Image.Image
    #: Red, green and blue on their own, for a colour image, no larger than
    #: the working size.
    channels: List[Image.Image] = field(default_factory=list)


# Sources: ("whole",), ("full",), ("channel", c), ("region", x, y, w, h).
# Ops: ("invert",), ("stretch",), ("otsu",), ("local",), ("sharpen",),
# ("pad",), ("lightbox",), ("scale", f), ("grow", side).
Source = Tuple
Op = Tuple
Pass = Tuple[Source, Tuple[Op, ...]]

_INV, _STR, _OTSU, _LOC, _SHARP, _PAD, _LBOX = (
    ("invert",),
    ("stretch",),
    ("otsu",),
    ("local",),
    ("sharpen",),
    ("pad",),
    ("lightbox",),
)
_WHOLE, _FULL = ("whole",), ("full",)


def _scale(f: float) -> Op:
    return ("scale", f)


def windows(w: int, h: int, size: int) -> List[Source]:
    """Square windows of ``size`` pixels (less where the image is narrower)
    that cover a ``w`` by ``h`` image, each overlapping the next by half."""

    def along(length: int) -> Tuple[int, List[int]]:
        window = min(size, length)
        starts = []
        i = 0
        while i * size // 2 + window < length:
            starts.append(i * size // 2)
            i += 1
        starts.append(length - window)
        return window, starts

    (ww, xs), (wh, ys) = along(w), along(h)
    return [("region", x, y, ww, wh) for y in ys for x in xs]


def plan(inp: Input, work: Image.Image, shrunk: bool) -> List[Pass]:
    """The passes for an image, cheap and likely ones first."""
    channels = range(len(inp.channels))
    side = g.longest_side(work)

    size = side if shrunk else side // 2
    regions: List[Pass] = []
    if size >= 64:
        grow = min(max(side, 640), 1280)
        regions = [(r, (("grow", grow),)) for r in windows(inp.full.size[0], inp.full.size[1], size)]

    passes: List[Pass] = [(_WHOLE, ())]
    if shrunk:
        passes.append((_FULL, ()))
        passes.append((_WHOLE, (_INV,)))
        passes.extend(regions)
        regions = []
    else:
        passes.append((_WHOLE, (_INV,)))
    passes.extend((("channel", c), ()) for c in channels)
    passes.append((_WHOLE, (_STR,)))
    passes.append((_WHOLE, (_PAD,)))
    passes.append((_WHOLE, (_LBOX,)))
    passes.append((_WHOLE, (_OTSU,)))
    if side <= 1000:
        passes.append((_WHOLE, (_scale(2.0),)))
    if side >= 240:
        passes.append((_WHOLE, (_scale(0.5),)))
    passes.append((_WHOLE, (_SHARP,)))
    passes.append((_WHOLE, (_LOC,)))
    passes.append((_WHOLE, (_STR, _INV)))
    passes.extend((("channel", c), (_INV,)) for c in channels)
    passes.append((_WHOLE, (_INV, _PAD)))
    passes.append((_WHOLE, (_INV, _LBOX)))
    passes.extend((("channel", c), (_STR,)) for c in channels)
    if side <= 1000:
        passes.append((_WHOLE, (_scale(2.0), _INV)))
        passes.append((_WHOLE, (_SHARP, _scale(2.0))))
    if side <= 500:
        passes.append((_WHOLE, (_scale(3.0),)))
        passes.append((_WHOLE, (_scale(3.0), _SHARP)))
        passes.append((_WHOLE, (_scale(4.0), _OTSU)))
        passes.append((_WHOLE, (_scale(4.0),)))
    passes.extend(regions)
    return passes


def prepare(
    p: Pass, inp: Input, work: Image.Image, to_full: g.Map, shrunk: bool
) -> Optional[Tuple[Image.Image, g.Map, Tuple[Step, ...]]]:
    """Builds the image for one pass; ``None`` when the pass would repeat an
    earlier one or be too large."""
    source, ops = p
    steps: List[Step] = []

    def add(step: Step) -> None:
        if step not in steps:
            steps.append(step)

    kind = source[0]
    if kind == "whole":
        image, m = work, to_full
    elif kind == "full":
        fw, fh = inp.full.size
        if fw * fh > MAX_PASS_PIXELS:
            return None
        image, m = inp.full, g.Map.identity()
    elif kind == "channel":
        add(Step.COLOUR_CHANNEL)
        if source[1] >= len(inp.channels):
            return None
        image = inp.channels[source[1]]
        m = g.Map.scale(inp.full.size[0] / image.size[0], inp.full.size[1] / image.size[1])
    else:
        add(Step.CROPPED_REGION)
        _, x, y, w, h = source
        w, h = min(w, inp.full.size[0] - x), min(h, inp.full.size[1] - y)
        image, m = g.crop(inp.full, x, y, w, h), g.Map.shift(float(x), float(y))
    if shrunk and kind in ("whole", "channel"):
        add(Step.DOWNSCALED)

    for op in ops:
        name = op[0]
        current = image
        if name == "invert":
            add(Step.INVERTED)
            image = g.invert(current)
        elif name == "stretch":
            add(Step.CONTRAST_STRETCHED)
            stretched = g.stretch(current)
            if stretched is None:
                return None
            image = stretched
        elif name == "otsu":
            add(Step.THRESHOLDED)
            image = g.otsu(current)
        elif name == "local":
            add(Step.THRESHOLDED)
            image = g.local_threshold(current)
        elif name == "sharpen":
            add(Step.SHARPENED)
            image = g.sharpen(current, min(max(g.longest_side(current) // 200, 1), 4))
        elif name == "pad":
            add(Step.QUIET_ZONE_ADDED)
            border = min(max(g.longest_side(current) // 8, 8), 64)
            m = m.then(g.Map.shift(-float(border), -float(border)))
            # A light border for a dark code; after an inversion the code is
            # dark too, so the border is always the light side.
            low, high = g.value_range(current)
            edge = g.edge_value(current)
            fill = edge if edge * 2 > low + high else high
            image = g.pad(current, border, fill)
        elif name == "lightbox":
            found = g.light_box(current)
            if found is None:
                return None
            x, y, w, h = found
            add(Step.CROPPED_REGION)
            add(Step.QUIET_ZONE_ADDED)
            border = min(max(max(w, h) // 8, 8), 64)
            m = m.then(g.Map.shift(float(x - border), float(y - border)))
            _, high = g.value_range(current)
            image = g.pad(g.crop(current, x, y, w, h), border, high)
        else:  # scale or grow
            cw, ch = current.size
            if name == "grow":
                factor = min(op[1] / g.longest_side(current), 4.0)
                if factor <= 1.0:
                    continue
            else:
                factor = op[1]
            w = max(int(cw * factor), 1)
            h = max(int(ch * factor), 1)
            if w * h > MAX_PASS_PIXELS:
                return None
            add(Step.UPSCALED if factor > 1.0 else Step.DOWNSCALED)
            m = m.then(g.Map.scale(cw / w, ch / h))
            image = g.resize(current, w, h)
    if not steps:
        steps.append(Step.DIRECT)
    return image, m, tuple(steps)


def work_size(w: int, h: int, max_side: int) -> Tuple[int, int]:
    """The size at which an image is searched whole: its own, or smaller when
    a side is over ``max_side`` or the image is over ``MAX_PASS_PIXELS``."""
    side = float(max(w, h))
    by_side = min(max(max_side, 64) / side, 1.0)
    by_pixels = min(math.sqrt(MAX_PASS_PIXELS / (float(w) * float(h))), 1.0)
    factor = min(by_side, by_pixels)
    if factor >= 1.0:
        return w, h
    return max(int(w * factor), 1), max(int(h * factor), 1)


Raw = Tuple[bytes, Tuple[Tuple[float, float], ...]]


def decode(image: Image.Image, wanted: int) -> List[Raw]:
    """Every code read in ``image``, up to ``wanted``. Never raises."""
    if image.size[0] < 21 or image.size[1] < 21:
        # Smaller than the smallest code at one pixel per module.
        return []
    try:
        found = zxingcpp.read_barcodes(
            image,
            formats=_FORMAT,
            try_rotate=False,
            try_downscale=False,
            try_invert=False,
        )
    except Exception:  # a decoder failure is "no code", never a crash
        return []
    out: List[Raw] = []
    for code in found:
        if len(out) >= wanted:
            break
        try:
            if not code.valid:
                continue
            payload = bytes(code.bytes)
            pos = code.position
            corners = tuple(
                (float(p.x), float(p.y)) for p in (pos.top_left, pos.top_right, pos.bottom_right, pos.bottom_left)
            )
        except Exception:
            continue
        if not payload or len(payload) > MAX_PAYLOAD:
            continue
        if not all(math.isfinite(c) for xy in corners for c in xy):
            continue
        out.append((payload, corners))
    return out


def _same_code(a: QrCode, b: QrCode) -> bool:
    """Two reads of one printed code: the same payload in overlapping places."""
    if a.payload != b.payload:
        return False
    ax, ay, aw, ah = a.rect()
    bx, by, bw, bh = b.rect()
    acx, acy = ax + aw / 2, ay + ah / 2
    bcx, bcy = bx + bw / 2, by + bh / 2
    reach = max(max(aw, ah, bw, bh) / 2, 4.0)
    return abs(acx - bcx) < reach and abs(acy - bcy) < reach


def search(inp: Input, options: Options, start: float) -> Report:
    """Runs the search on a prepared input. ``start`` is a ``time.monotonic()``."""
    w, h = inp.full.size
    ww, wh = work_size(w, h, options.max_side)
    shrunk = (ww, wh) != (w, h)
    if shrunk:
        work = g.resize(inp.full, ww, wh)
        to_full = g.Map.scale(w / ww, h / wh)
    else:
        work, to_full = inp.full, g.Map.identity()

    deadline = start + options.time_budget
    codes: List[QrCode] = []
    passes = 0
    timed_out = False
    max_codes = max(options.max_codes, 0)
    for p in plan(inp, work, shrunk):
        if len(codes) >= max_codes:
            break
        # The first pass always runs: a call with no time left still looks once.
        if passes > 0 and time.monotonic() >= deadline:
            timed_out = True
            break
        prepared = prepare(p, inp, work, to_full, shrunk)
        if prepared is None:
            continue
        image, m, steps = prepared
        passes += 1
        for payload, corners in decode(image, max_codes + len(codes)):
            bounds = []
            for x, y in corners:
                fx, fy = m.apply(x, y)
                bounds.append((min(max(math.floor(fx + 0.5), 0), w - 1), min(max(math.floor(fy + 0.5), 0), h - 1)))
            code = QrCode._new(payload, tuple(bounds), steps)  # type: ignore[arg-type]
            if len(codes) < max_codes and not any(_same_code(known, code) for known in codes):
                codes.append(code)
    return Report(
        findings=tuple(c.finding() for c in codes),
        codes=tuple(codes),
        timed_out=timed_out,
        passes=passes,
    )


def gray_input(luma: Sequence[int] | bytes, width: int, height: int) -> Input:
    return Input(full=Image.frombytes("L", (width, height), bytes(luma)))
