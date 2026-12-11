"""The public types: options, steps, codes, the report and the errors."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from enum import Enum
from typing import Tuple, Union

from targa_finding import Confidence, Finding, Kind

from ._classify import label as _label


class Oversize(str, Enum):
    """What to do with an image whose longest side is over ``Options.max_side``."""

    #: Search a smaller copy, then windows of the full-size image for as long
    #: as the time budget lasts.
    DOWNSCALE = "downscale"
    #: Raise :class:`SideTooLong` without searching.
    REJECT = "reject"

    def __str__(self) -> str:
        return self.value


@dataclass(frozen=True)
class Options:
    """The limits and the time budget of a scan.

    The defaults suit a server that scans uploads: 250 ms per call, files up
    to 16 MiB and 25 megapixels. Pass fields to the constructor or chain the
    ``with_*`` methods, which return a new ``Options``.
    """

    #: How long a call may search, in seconds (a ``timedelta`` is accepted
    #: too). Checked between passes: when it runs out the call returns what it
    #: has with ``Report.timed_out`` set. The first pass always starts.
    time_budget: float = 0.25
    #: The largest file accepted, in bytes.
    max_encoded_bytes: int = 16 << 20
    #: The largest image accepted, in pixels (width times height), read from
    #: the file's header before anything is decoded.
    max_pixels: int = 25_000_000
    #: The longest side, in pixels, that is searched whole. Values under 64
    #: count as 64.
    max_side: int = 1280
    #: What happens to an image over ``max_side``.
    oversize: Oversize = Oversize.DOWNSCALE
    #: Stop after this many codes. Set it to 1 to stop at the first code.
    max_codes: int = 16

    def __post_init__(self) -> None:
        if isinstance(self.time_budget, timedelta):
            object.__setattr__(self, "time_budget", self.time_budget.total_seconds())
        object.__setattr__(self, "time_budget", max(float(self.time_budget), 0.0))
        if not isinstance(self.oversize, Oversize):
            object.__setattr__(self, "oversize", Oversize(self.oversize))

    def with_time_budget(self, budget: Union[float, timedelta]) -> Options:
        """The same options with another time budget (seconds or ``timedelta``)."""
        return replace(self, time_budget=budget)

    def with_max_encoded_bytes(self, size: int) -> Options:
        """The same options with another file-size limit."""
        return replace(self, max_encoded_bytes=size)

    def with_max_pixels(self, pixels: int) -> Options:
        """The same options with another pixel limit."""
        return replace(self, max_pixels=pixels)

    def with_max_side(self, side: int) -> Options:
        """The same options with another longest side searched whole."""
        return replace(self, max_side=side)

    def with_oversize(self, oversize: Oversize) -> Options:
        """The same options with another rule for images over ``max_side``."""
        return replace(self, oversize=oversize)

    def with_max_codes(self, codes: int) -> Options:
        """The same options with another number of codes to stop at."""
        return replace(self, max_codes=codes)


_DETAILS = {
    "decoded_directly": "the code was read without preparing the image",
    "colour_channel": "the code was read in a single colour channel",
    "contrast_stretched": "the code was read after stretching the image's contrast",
    "thresholded": "the code was read after turning the image black and white",
    "sharpened": "the code was read after sharpening the image",
    "inverted": "the code is light on a dark background",
    "upscaled": "the code was read after enlarging the image",
    "downscaled": "the code was read in a smaller copy of the image",
    "quiet_zone_added": "the code was read after adding a margin around the image",
    "cropped_region": "the code was read in a part of the image",
}


class Step(str, Enum):
    """A preparation applied to the image before a code could be read. The
    value is the stable code used for the reasons of a finding."""

    DIRECT = "decoded_directly"
    COLOUR_CHANNEL = "colour_channel"
    CONTRAST_STRETCHED = "contrast_stretched"
    THRESHOLDED = "thresholded"
    SHARPENED = "sharpened"
    INVERTED = "inverted"
    UPSCALED = "upscaled"
    DOWNSCALED = "downscaled"
    QUIET_ZONE_ADDED = "quiet_zone_added"
    CROPPED_REGION = "cropped_region"

    def __str__(self) -> str:
        return self.value

    @property
    def detail(self) -> str:
        """One sentence for a moderator. The wording may change between releases."""
        return _DETAILS[self.value]


Point = Tuple[int, int]


@dataclass(frozen=True)
class QrCode:
    """One QR code read from an image, with more detail than its finding."""

    #: The decoded payload, byte for byte.
    payload: bytes
    #: The payload as text. Bytes that are not valid UTF-8 are replaced with
    #: U+FFFD; :meth:`is_lossy` says whether that happened.
    text: str
    #: The four corners of the code in the original image, ``(x, y)`` in
    #: pixels. Approximate after a preparation that resizes the image; their
    #: order depends on the decoder.
    bounds: Tuple[Point, Point, Point, Point]
    #: The preparations applied before the code was read; ``(Step.DIRECT,)``
    #: in the simplest case. When several passes read the same code, these
    #: are the steps of the first.
    steps: Tuple[Step, ...]

    @classmethod
    def _new(cls, payload: bytes, bounds: Tuple[Point, Point, Point, Point], steps: Tuple[Step, ...]) -> QrCode:
        return cls(payload, payload.decode("utf-8", "replace"), bounds, steps)

    def label(self) -> str:
        """What the payload is: ``link``, ``email``, ``phone``, ``wifi``,
        ``contact_card`` or ``text``."""
        return _label(self.text)

    def is_lossy(self) -> bool:
        """True when the payload is not valid UTF-8, so ``text`` is not
        exactly what the code holds."""
        try:
            self.payload.decode("utf-8")
        except UnicodeDecodeError:
            return True
        return False

    def rect(self) -> Tuple[int, int, int, int]:
        """The box around the code in the original image: left, top, width, height."""
        xs = [x for x, _ in self.bounds]
        ys = [y for _, y in self.bounds]
        return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)

    def finding(self) -> Finding:
        """The code as a finding: kind ``QR_CODE``, the label, the text as
        value, and one reason per preparation step. Confidence ``HIGH`` (a
        payload is returned only when the code's error correction checks out),
        ``MEDIUM`` with the reason ``lossy_text`` when the text is lossy."""
        finding = Finding(Kind.QR_CODE, self.label(), self.text)
        for step in self.steps:
            finding = finding.because(step.value, step.detail)
        if self.is_lossy():
            return finding.with_confidence(Confidence.MEDIUM).because(
                "lossy_text", "the payload is not valid UTF-8; unreadable bytes were replaced"
            )
        return finding.with_confidence(Confidence.HIGH)


@dataclass(frozen=True)
class Report:
    """What a scan found. An image without a code gives an empty report."""

    #: One finding per code, in the order the codes were found.
    findings: Tuple[Finding, ...] = ()
    #: The same codes with payload bytes, position and steps.
    codes: Tuple[QrCode, ...] = ()
    #: True when the time budget ran out before every pass had run. The
    #: findings are valid; a longer budget might find more.
    timed_out: bool = False
    #: How many prepared images were given to the decoder.
    passes: int = 0


class Error(Exception):
    """Why an image was not scanned. ``str(error)`` is one plain sentence."""

    def __eq__(self, other: object) -> bool:
        return type(self) is type(other) and self.args == other.args  # type: ignore[union-attr]

    def __hash__(self) -> int:
        return hash((type(self), self.args))


class EncodedTooLarge(Error):
    """The file is larger than ``Options.max_encoded_bytes``."""

    def __init__(self, size: int, max: int) -> None:
        super().__init__(size, max)
        self.bytes, self.max = size, max

    def __str__(self) -> str:
        return f"the file is {self.bytes} bytes, over the limit of {self.max}"


class TooManyPixels(Error):
    """The image has more pixels than ``Options.max_pixels``; for a file this
    is read from the header, before the image is decoded."""

    def __init__(self, width: int, height: int, max: int) -> None:
        super().__init__(width, height, max)
        self.width, self.height, self.max = width, height, max

    def __str__(self) -> str:
        return f"the image is {self.width} by {self.height} pixels, over the limit of {self.max} pixels"


class SideTooLong(Error):
    """The longest side is over ``Options.max_side`` and ``Options.oversize``
    is ``Oversize.REJECT``."""

    def __init__(self, width: int, height: int, max: int) -> None:
        super().__init__(width, height, max)
        self.width, self.height, self.max = width, height, max

    def __str__(self) -> str:
        return f"the image is {self.width} by {self.height} pixels, over the limit of {self.max} for a side"


class UnsupportedFormat(Error):
    """The file is not a PNG, JPEG, WebP or GIF image."""

    def __str__(self) -> str:
        return "not a PNG, JPEG, WebP or GIF image"


class Undecodable(Error):
    """The file is one of the supported formats but could not be decoded:
    truncated, corrupted, or over a decoder limit. ``why`` says what the image
    reader reported and may change between releases."""

    def __init__(self, why: str) -> None:
        super().__init__(why)
        self.why = why

    def __str__(self) -> str:
        return f"the image could not be decoded: {self.why}"


class BadDimensions(Error):
    """The buffer given to ``scan_luma`` does not hold ``width * height``
    bytes, or a dimension is zero."""

    def __init__(self, width: int, height: int, len: int) -> None:
        super().__init__(width, height, len)
        self.width, self.height, self.len = width, height, len

    def __str__(self) -> str:
        return f"{self.len} bytes do not make a {self.width} by {self.height} grey image"
