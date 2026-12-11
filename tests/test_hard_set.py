"""Hard images: generated here, and the 144-image set of the Rust crate
targa-qr, shared through targa-testdata (tests/data/qr)."""

import hashlib
import json
import random
from pathlib import Path

import pytest
from helpers import encode, photo, qr, recolor
from PIL import Image, ImageDraw, ImageFilter

from targa_qr import Options, scan_with

PAYLOADS = [
    "https://example.com/join?ref=4417",
    "https://t.me/+AbCdEfGh1234",
    "WIFI:T:WPA;S:CafeGuest;P:correct-horse;;",
    "mailto:deals@example.org?subject=Hi",
    "tel:+15550100",
    "Contact me on the other app: user_8842",
]


def cases():
    rng = random.Random(20261211)
    p = lambda i: PAYLOADS[i % len(PAYLOADS)]
    out = []
    for i in range(6):
        out.append(("inverted", encode(qr(p(i), 3 + i % 3).point(lambda v: 255 - v)), [p(i)]))
    for i in range(6):
        code = qr(p(i), 4)
        scale = 0.42 + 0.03 * i  # modules of 1.7 to 2.3 pixels
        out.append(("tiny_modules", encode(code.resize((int(code.size[0] * scale),) * 2, Image.Resampling.BOX)), [p(i)]))
    for i in range(6):
        lo, hi = 110 + 5 * i, 140 + 5 * i
        out.append(("low_contrast", encode(qr(p(i), 4).point(lambda v, lo=lo, hi=hi: lo + (hi - lo) * v // 255)), [p(i)]))
    for i in range(6):
        im = recolor(qr(p(i), 4), (190 + i, 70, 70), (70, 130 + i, 80))
        out.append(("coloured", encode(im), [p(i)]))
    for i in range(6):
        im = qr(p(i), 5, error="h").convert("RGB")
        d = ImageDraw.Draw(im)
        c, r = im.size[0] // 2, int(im.size[0] * 0.11)
        d.rectangle((c - r, c - r, c + r, c + r), fill=(220, 40, 40))
        out.append(("logo", encode(im), [p(i)]))
    for i in range(6):
        im = qr(p(i), 4).rotate(7 + 9 * i, resample=Image.Resampling.BILINEAR, expand=True, fillcolor=255)
        out.append(("rotated", encode(im), [p(i)]))
    for i in range(6):
        out.append(("no_quiet_zone", encode(qr(p(i), 4, quiet=0)), [p(i)]))
    for i in range(6):
        n = 2 + i % 3
        canvas = Image.new("L", (300 * n, 320), 255)
        for k in range(n):
            canvas.paste(qr(p(i + k), 3), (300 * k + 10, 10))
        out.append(("several", encode(canvas), [p(i + k) for k in range(n)]))
    for i in range(6):
        im = qr(p(i), 4, quiet=1).point(lambda v: 150 - 40 * v // 255)  # light-on-dark, faint, thin margin
        out.append(("combined", encode(im), [p(i)]))
    for i in range(6):
        bg = photo(1600, 1200, rng.randrange(1 << 30))
        code = qr(p(i), 3 + i % 2).convert("RGB")
        bg.paste(code, (rng.randrange(0, 1600 - code.size[0]), rng.randrange(0, 1200 - code.size[1])))
        out.append(("small_in_large", encode(bg, "JPEG", quality=85), [p(i)]))
    for i in range(6):
        im = qr(p(i), 4).convert("RGB").filter(ImageFilter.GaussianBlur(0.8 + 0.2 * i))
        out.append(("blurred", encode(im), [p(i)]))
    for i in range(6):
        out.append(("jpeg", encode(qr(p(i), 3).convert("RGB"), "JPEG", quality=8 + 2 * i), [p(i)]))
    return out


def read(data, expect, options):
    texts = [c.text for c in scan_with(data, options).codes]
    for text in texts:
        assert text in expect, text  # nothing is read that is not there
    return all(e in texts for e in expect)


def test_generated_hard_images():
    options = Options(time_budget=3)
    found = {}
    for family, data, expect in cases():
        found.setdefault(family, []).append(read(data, expect, options))
    total = sum(sum(v) for v in found.values())
    summary = {k: f"{sum(v)}/{len(v)}" for k, v in found.items()}
    # Measured 72 of 72 at release; a change that reads fewer is a regression.
    assert total >= 72, summary


HARD_SET = Path(__file__).parent / "data" / "qr" / "hard_set.json"


@pytest.mark.skipif(not (HARD_SET.parent / "images").is_dir(), reason="the images are not in the sdist")
def test_rust_hard_set():
    """The 144 hard images of the Rust crate targa-qr, from targa-testdata."""
    cases = json.loads(HARD_SET.read_text())["cases"]
    assert len(cases) == 144
    options = Options(time_budget=3)
    read_here = []
    for case in cases:
        data = (HARD_SET.parent / case["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == case["sha256"], case["name"]
        if read(data, case["expect"], options):
            read_here.append(case["name"])
    # Measured 137 of 144 at release, as the Rust crate; the seven misses are
    # the same images (small-6, -8, -10, blurred-6, -9, -10, jpeg-9).
    assert len(read_here) >= 137, len(read_here)
