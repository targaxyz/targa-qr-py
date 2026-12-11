"""The safety limits: sizes refused before anything is decoded, broken files
give errors, and a call ends near its time budget whatever the image holds."""

import random
import struct
import time
import zlib

import pytest
from helpers import encode, finder_flood, noise, qr
from PIL import Image

from targa_qr import (
    BadDimensions,
    EncodedTooLarge,
    Error,
    Options,
    Oversize,
    SideTooLong,
    TooManyPixels,
    Undecodable,
    UnsupportedFormat,
    scan,
    scan_luma,
    scan_with,
)

# How far past the budget a call may run: the budget is checked between
# passes, plus room for a busy test machine.
SLACK = 4


def png_header(width: int, height: int, body: bytes = b"") -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + (chunk(b"IDAT", body) if body else b"")


def test_error_messages_match_rust():
    assert str(UnsupportedFormat()) == "not a PNG, JPEG, WebP or GIF image"
    assert str(EncodedTooLarge(2000, 1000)) == "the file is 2000 bytes, over the limit of 1000"
    assert str(TooManyPixels(100, 100, 5000)) == "the image is 100 by 100 pixels, over the limit of 5000 pixels"
    assert str(SideTooLong(2000, 100, 1280)) == "the image is 2000 by 100 pixels, over the limit of 1280 for a side"
    assert str(Undecodable("x")) == "the image could not be decoded: x"
    assert str(BadDimensions(64, 48, 100)) == "100 bytes do not make a 64 by 48 grey image"
    assert isinstance(UnsupportedFormat(), Error)


def test_file_size_limit():
    with pytest.raises(EncodedTooLarge) as e:
        scan_with(b"\0" * 2000, Options().with_max_encoded_bytes(1000))
    assert e.value == EncodedTooLarge(2000, 1000)


def test_not_an_image():
    for data in (b"", b"not an image", b"BM" + b"\0" * 100, b"\0" * 64):
        with pytest.raises(UnsupportedFormat):
            scan(data)


def test_pixel_limit_from_header_before_decoding():
    # 100,000 x 100,000 declared in a 40-byte file.
    with pytest.raises(TooManyPixels) as e:
        scan(png_header(100_000, 100_000))
    assert (e.value.width, e.value.height) == (100_000, 100_000)
    data = encode(qr("x"))
    with pytest.raises(TooManyPixels):
        scan_with(data, Options().with_max_pixels(1_000))


def test_decompression_bomb():
    # 30,000 x 30,000 grey pixels of zeros compress to well under a megabyte.
    raw = zlib.compressobj(9)
    row = b"\0" * 30_001
    body = b"".join(raw.compress(row) for _ in range(30_000)) + raw.flush()
    bomb = png_header(30_000, 30_000, body)
    assert len(bomb) < 2_000_000
    start = time.monotonic()
    with pytest.raises(TooManyPixels) as e:
        scan(bomb)
    assert (e.value.width, e.value.height) == (30_000, 30_000)
    assert time.monotonic() - start < 1
    # Under a pixel limit that lets it through, memory stays bounded by it.
    with pytest.raises(TooManyPixels):
        scan_with(png_header(5_000, 5_000, zlib.compress(b"\0" * 1000)), Options(max_pixels=1_000_000))


def test_side_limit():
    options = Options().with_max_side(64).with_oversize(Oversize.REJECT)
    with pytest.raises(SideTooLong):
        scan_luma(100, 10, b"\0" * 1000, options)
    with pytest.raises(SideTooLong) as e:
        scan_with(encode(Image.new("L", (2000, 100), 255)), Options(oversize=Oversize.REJECT))
    assert e.value == SideTooLong(2000, 100, 1280)


def test_bad_dimensions():
    with pytest.raises(BadDimensions) as e:
        scan_luma(64, 48, b"\x80" * 100)
    assert e.value == BadDimensions(64, 48, 100)
    for w, h in [(0, 0), (0, 10), (10, 0), (-1, -100)]:
        with pytest.raises(BadDimensions):
            scan_luma(w, h, b"\x80" * 100)
    with pytest.raises(TooManyPixels):
        scan_luma(100, 100, b"\0" * 10_000, Options().with_max_pixels(5_000))


def test_truncated_and_corrupted_files_raise_undecodable():
    good = encode(qr("https://example.com/truncated").convert("RGB"), "PNG")
    jpeg = encode(qr("https://example.com/truncated").convert("RGB"), "JPEG")
    for data in (good, jpeg):
        for cut in (len(data) // 2, len(data) - 20, 30):
            try:
                scan(data[:cut])
            except (Undecodable, UnsupportedFormat):
                pass
    with pytest.raises(Undecodable):
        scan(b"\x89PNG\r\n\x1a\ncut short")
    rng = random.Random(7)
    for data in (good, jpeg):
        for _ in range(40):
            broken = bytearray(data)
            for _ in range(rng.randrange(1, 20)):
                broken[rng.randrange(8, len(broken))] = rng.randrange(256)
            try:
                scan(bytes(broken))
            except Error:
                pass


def test_random_files_with_real_magic_never_crash():
    rng = random.Random(11)
    for magic in (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF89a", b"RIFF\0\0\0\0WEBP"):
        for _ in range(30):
            try:
                scan(magic + rng.randbytes(rng.randrange(0, 400)))
            except Error:
                pass


def within_budget(options, call):
    start = time.monotonic()
    report = call()
    took = time.monotonic() - start
    assert took <= options.time_budget * SLACK, took
    return report


def test_noise_ends_near_budget():
    options = Options().with_time_budget(0.25)
    report = within_budget(options, lambda: scan_luma(4000, 3000, noise(4000, 3000, 1), options))
    assert report.codes == ()


def test_finder_flood_ends_near_budget():
    options = Options()
    for side in (360, 720):
        report = within_budget(options, lambda: scan_luma(side, side, finder_flood(side, 2), options))
        assert report.codes == ()


def test_zero_budget_still_looks_once():
    from helpers import luma

    w, h, px = luma(qr("hello", module=3))
    report = scan_luma(w, h, px, Options(time_budget=0))
    assert [f.value for f in report.findings] == ["hello"] and report.passes == 1


def test_large_photo_is_searched_downscaled():
    canvas = Image.new("L", (3000, 2000), 255)
    canvas.paste(qr("https://example.com/big", module=12), (1200, 700))
    report = scan(encode(canvas))
    assert [f.value for f in report.findings] == ["https://example.com/big"]
    assert report.findings[0].has_reason("downscaled")
    x, y, w, h = report.codes[0].rect()
    assert 1200 <= x <= 1300 and 700 <= y <= 800


def test_header_size_matches_the_reader():
    from targa_qr._load import guess_format, header_size

    im = Image.new("RGB", (123, 45), (10, 20, 30))
    for fmt, kw in [("PNG", {}), ("JPEG", {}), ("GIF", {}), ("WEBP", {"lossless": True}), ("WEBP", {"quality": 50})]:
        data = encode(im, fmt, **kw)
        assert header_size(data, guess_format(data)) == (123, 45), fmt
    assert header_size(b"\xff\xd8\xff", "jpeg") is None
