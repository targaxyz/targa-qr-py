"""Read the QR codes in avatars and posted images, so a platform can check
the links and contact details they carry.

Scammers put links and contact details in QR codes because a text filter
never sees them. This package finds the codes in an image and returns each
payload as a :class:`targa_finding.Finding`, labelled ``link``, ``email``,
``phone``, ``wifi``, ``contact_card`` or ``text``. It decodes with zxing-cpp
and adds two things around it: image preparation (colour channels, contrast
stretch, thresholds, inversion, scaling, a quiet zone, windows of the image)
so hard codes are read too, and safety limits (a time budget per call, file
size and pixel limits checked before decoding) so it is safe on uploads.

>>> import targa_qr
>>> report = targa_qr.scan(open("avatar.png", "rb").read())  # doctest: +SKIP
>>> [(f.label, f.value) for f in report.findings]            # doctest: +SKIP
[('link', 'https://t.me/+AbCdEf')]
"""

from __future__ import annotations

import time
from typing import Optional, Union

from targa_finding import Confidence, Finding, Kind, Reason, Span

from ._classify import label as _label
from ._load import load as _load
from ._scan import gray_input as _gray_input
from ._scan import search as _search
from ._types import (
    BadDimensions,
    EncodedTooLarge,
    Error,
    Options,
    Oversize,
    QrCode,
    Report,
    SideTooLong,
    Step,
    TooManyPixels,
    Undecodable,
    UnsupportedFormat,
)

__all__ = [
    "scan",
    "scan_with",
    "scan_luma",
    "label",
    "Options",
    "Oversize",
    "Step",
    "QrCode",
    "Report",
    "Error",
    "EncodedTooLarge",
    "TooManyPixels",
    "SideTooLong",
    "UnsupportedFormat",
    "Undecodable",
    "BadDimensions",
    "Finding",
    "Kind",
    "Confidence",
    "Span",
    "Reason",
]

__version__ = "0.1.0"

BytesLike = Union[bytes, bytearray, memoryview]


def scan(data: BytesLike) -> Report:
    """Scans an image file (PNG, JPEG, WebP, or the first frame of a GIF)
    with the default :class:`Options`.

    Raises an :class:`Error` subclass when the file is not a supported image,
    cannot be decoded, or is over a limit. An image without a code gives an
    empty report, not an error.
    """
    return scan_with(data, Options())


def scan_with(data: BytesLike, options: Optional[Options] = None) -> Report:
    """Scans an image file under the given limits and time budget. The budget
    covers the whole call, reading the file included; the limits on file size
    and pixel count are checked before the image is decoded."""
    options = options or Options()
    start = time.monotonic()
    return _search(_load(bytes(data), options), options, start)


def scan_luma(width: int, height: int, luma: BytesLike, options: Optional[Options] = None) -> Report:
    """Scans an image the caller has already decoded: ``luma`` holds one grey
    byte per pixel, row by row, ``width * height`` in all (for a Pillow image,
    ``im.convert("L").tobytes()``).

    The colour-channel passes need colour, so a coloured code whose two
    colours are equally bright is read by :func:`scan` and not here. Raises
    :class:`BadDimensions`, :class:`TooManyPixels` or :class:`SideTooLong`.
    """
    options = options or Options()
    start = time.monotonic()
    size = len(luma)
    if width <= 0 or height <= 0 or width * height != size:
        raise BadDimensions(width, height, size)
    if width * height > options.max_pixels:
        raise TooManyPixels(width, height, options.max_pixels)
    if options.oversize == Oversize.REJECT and max(width, height) > options.max_side:
        raise SideTooLong(width, height, options.max_side)
    return _search(_gray_input(luma, width, height), options, start)


def label(text: str) -> str:
    """The label a payload gets: ``link``, ``email``, ``phone``, ``wifi``,
    ``contact_card`` or ``text``."""
    return _label(text)
