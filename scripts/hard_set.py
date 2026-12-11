"""Measures this package on the hard image set of the Rust crate targa-qr,
family by family, next to the Rust crate (137 of 144, its README) and one
plain zxing-cpp call. The images come from targa-testdata, in tests/data/qr.

    python scripts/hard_set.py
"""

import io
import json
import sys
import time
from pathlib import Path

import zxingcpp
from PIL import Image

import targa_qr


RUST = {"inverted": 12, "small_in_large": 9, "tiny_modules": 12, "low_contrast": 12, "coloured": 12, "logo": 12,
        "rotated": 12, "blurred": 9, "jpeg": 11, "no_quiet_zone": 12, "several": 12, "combined": 12}


def main(folder: str) -> None:
    root = Path(folder)
    index = json.loads((root / "hard_set.json").read_text())["cases"]
    rows: dict[str, list[int]] = {}
    took = []
    missed = []
    for case in index:
        data = (root / case["file"]).read_bytes()
        expect = case["expect"]
        grey = Image.open(io.BytesIO(data)).convert("L")
        plain = [b.text for b in zxingcpp.read_barcodes(grey, formats=zxingcpp.BarcodeFormat.QRCode)]
        patient = [c.text for c in targa_qr.scan_with(data, targa_qr.Options(time_budget=3)).codes]
        start = time.monotonic()
        default = [c.text for c in targa_qr.scan(data).codes]
        took.append(time.monotonic() - start)
        row = rows.setdefault(case["family"], [0, 0, 0, 0, 0])
        row[0] += 1
        row[1] += all(e in plain for e in expect)
        row[3] += all(e in default for e in expect)
        row[4] += all(e in patient for e in expect)
        if not all(e in patient for e in expect):
            missed.append(case["name"])
    print("| Images | Count | zxing-cpp, one call | targa-qr (Rust) | targa-qr, 250 ms | targa-qr, 3 s |")
    print("|---|---|---|---|---|---|")
    total = [0] * 5
    for family, row in rows.items():
        row[2] = RUST.get(family, 0)
        print(f"| {family} | " + " | ".join(map(str, row)) + " |")
        total = [a + b for a, b in zip(total, row)]
    print("| **All** | " + " | ".join(f"**{v}**" for v in total) + " |")
    print(f"default budget: {1000 * sum(took) / len(took):.0f} ms a call on average, {1000 * max(took):.0f} ms the slowest")
    print("missed:", missed)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent.parent / "tests" / "data" / "qr"))
