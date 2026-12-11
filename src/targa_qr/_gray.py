"""Grey images (Pillow mode "L") and the preparations applied to them before
the decoder runs. Each is a few Pillow calls; nothing here can fail on any
size the callers pass."""

from __future__ import annotations

from typing import Optional, Tuple

from PIL import Image, ImageChops, ImageFilter, ImageOps

_INVERT = [255 - v for v in range(256)]

Box = Tuple[int, int, int, int]


class Map:
    """Where a pixel of a prepared image sits in the original one:
    ``x' = m0 x + m1 y + m2``, ``y' = m3 x + m4 y + m5``."""

    __slots__ = ("m",)

    def __init__(self, m: Tuple[float, float, float, float, float, float]) -> None:
        self.m = m

    @staticmethod
    def identity() -> Map:
        return Map((1.0, 0.0, 0.0, 0.0, 1.0, 0.0))

    @staticmethod
    def scale(sx: float, sy: float) -> Map:
        return Map((sx, 0.0, 0.0, 0.0, sy, 0.0))

    @staticmethod
    def shift(dx: float, dy: float) -> Map:
        return Map((1.0, 0.0, dx, 0.0, 1.0, dy))

    def apply(self, x: float, y: float) -> Tuple[float, float]:
        m = self.m
        return (m[0] * x + m[1] * y + m[2], m[3] * x + m[4] * y + m[5])

    def then(self, inner: Map) -> Map:
        """The map for an image made from this one by ``inner``, where
        ``inner`` takes the new image's coordinates to this image's."""
        a, b = self.m, inner.m
        return Map(
            (
                a[0] * b[0] + a[1] * b[3],
                a[0] * b[1] + a[1] * b[4],
                a[0] * b[2] + a[1] * b[5] + a[2],
                a[3] * b[0] + a[4] * b[3],
                a[3] * b[1] + a[4] * b[4],
                a[3] * b[2] + a[4] * b[5] + a[5],
            )
        )


def longest_side(im: Image.Image) -> int:
    return max(im.size)


def invert(im: Image.Image) -> Image.Image:
    return im.point(_INVERT)


def value_range(im: Image.Image) -> Tuple[int, int]:
    """The grey values below which 1% and 99% of the pixels lie."""
    histogram = im.histogram()
    cut = (im.size[0] * im.size[1]) // 100
    low, high = 0, 255
    seen = 0
    for value in range(256):
        seen += histogram[value]
        if seen > cut:
            low = value
            break
    seen = 0
    for value in range(255, -1, -1):
        seen += histogram[value]
        if seen > cut:
            high = value
            break
    return low, max(high, low)


def stretch(im: Image.Image) -> Optional[Image.Image]:
    """Spreads the grey values over the whole range; ``None`` when the image
    already uses it or is flat."""
    low, high = value_range(im)
    if high - low < 3 or (low <= 12 and high >= 243):
        return None
    span = high - low
    table = [min(max(v - low, 0), span) * 255 // span for v in range(256)]
    return im.point(table)


def otsu(im: Image.Image) -> Image.Image:
    """Black and white by Otsu's threshold."""
    histogram = im.histogram()
    total = float(im.size[0] * im.size[1])
    total_sum = float(sum(v * c for v, c in enumerate(histogram)))
    below = sum_below = 0.0
    best, threshold = -1.0, 127
    for value, count in enumerate(histogram):
        below += count
        sum_below += value * count
        above = total - below
        if below == 0 or above == 0:
            continue
        gap = sum_below / below - (total_sum - sum_below) / above
        between = below * above * gap * gap
        if between > best:
            best = between
            threshold = value
    return im.point([0 if v <= threshold else 255 for v in range(256)])


def box_blur(im: Image.Image, radius: int) -> Image.Image:
    return im.filter(ImageFilter.BoxBlur(radius))


def local_threshold(im: Image.Image) -> Image.Image:
    """Black and white by comparing each pixel with the average around it."""
    low, high = value_range(im)
    margin = max((high - low) // 10, 1)
    radius = max(min(im.size) // 16, 6)
    average = box_blur(im, radius)
    # average - pixel, floored at 0: dark where it is over the margin.
    darker = ImageChops.subtract(average, im)
    return darker.point([0 if v > margin else 255 for v in range(256)])


def sharpen(im: Image.Image, radius: int) -> Image.Image:
    """Adds back twice the difference from a blurred copy."""
    soft = box_blur(box_blur(im, radius), radius)
    return Image.blend(soft, im, 3.0)


def pad(im: Image.Image, border: int, value: int) -> Image.Image:
    return ImageOps.expand(im, border=border, fill=value)


def edge_value(im: Image.Image) -> int:
    """The median grey value on the image's outer edge."""
    w, h = im.size
    histogram = [0] * 256
    for strip in (
        im.crop((0, 0, w, 1)),
        im.crop((0, h - 1, w, h)),
        im.crop((0, 0, 1, h)),
        im.crop((w - 1, 0, w, h)),
    ):
        for value, count in enumerate(strip.histogram()):
            histogram[value] += count
    half = sum(histogram) // 2
    seen = 0
    for value, count in enumerate(histogram):
        seen += count
        if seen > half:
            return value
    return 255


def _light_counts(binary: Image.Image) -> list[int]:
    w, h = binary.size
    data = binary.tobytes()
    return [w - data.count(0, y * w, (y + 1) * w) for y in range(h)]


def light_box(im: Image.Image) -> Optional[Box]:
    """The box around the light part of an image that is dark around it:
    left, top, width, height. ``None`` when the light part reaches the edge
    all round or is too small to hold a code."""
    w, h = im.size
    binary = otsu(im)
    rows = _light_counts(binary)
    columns = _light_counts(binary.transpose(Image.Transpose.TRANSPOSE))

    def span(counts: list[int], across: int) -> Optional[Tuple[int, int]]:
        enough = max(across // 40, 2)
        hits = [i for i, c in enumerate(counts) if c >= enough]
        if not hits:
            return None
        return hits[0], hits[-1] + 1 - hits[0]

    sx = span(columns, h)
    sy = span(rows, w)
    if sx is None or sy is None:
        return None
    (x, bw), (y, bh) = sx, sy
    whole = bw == w and bh == h
    if whole or bw < 21 or bh < 21:
        return None
    return x, y, bw, bh


def crop(im: Image.Image, x: int, y: int, w: int, h: int) -> Image.Image:
    return im.crop((x, y, x + w, y + h))


def resize(im: Image.Image, w: int, h: int) -> Image.Image:
    """Averages blocks of pixels when shrinking, interpolates between
    neighbours when growing."""
    w, h = max(w, 1), max(h, 1)
    if (w, h) == im.size:
        return im.copy()
    if w <= im.size[0] and h <= im.size[1]:
        return im.resize((w, h), Image.Resampling.BOX)
    return im.resize((w, h), Image.Resampling.BILINEAR)
