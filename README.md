# targa-qr

[![Tests](https://github.com/targaxyz/targa-qr-py/actions/workflows/test.yml/badge.svg)](https://github.com/targaxyz/targa-qr-py/actions/workflows/test.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue)](https://github.com/targaxyz/targa-qr-py)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

Read the QR codes in avatars and posted images, so a platform can check the links and contact details they carry, in Python.

Scammers put a link, a phone number or a messenger handle in a QR code
because a text filter never sees it. This package finds the codes in an
uploaded image and returns what each one says, labelled as a link, an e-mail
address, a phone number, Wi-Fi settings, a contact card or plain text. It is
for chat apps, dating apps, job boards, marketplaces and any other place
where people upload pictures.

It does not contain a new decoder. It decodes with
[zxing-cpp](https://pypi.org/project/zxing-cpp/) and adds the two things a
server needs around a decoder: **image preparation**, so more real-world
codes are read, and **safety limits**, so a crafted image cannot stall the
server. It is the Python port of the Rust crate
[targa-qr](https://github.com/targaxyz/targa-qr-rs), with the same passes,
limits, labels and results.

Python 3.10 and up, fully typed. Depends on zxing-cpp and Pillow, both with
wheels for Linux, macOS and Windows, and on
[targa-finding](https://github.com/targaxyz/targa-finding-py).

## Install

```sh
pip install targa-qr
```

## Example

```python
import targa_qr

data = open("avatar.png", "rb").read()       # PNG, JPEG, WebP or GIF

try:
    report = targa_qr.scan(data)
except targa_qr.Error as error:
    print("not scanned:", error)              # too large, not an image, broken file
else:
    for finding in report.findings:
        # link https://t.me/+AbCdEf ['inverted']
        print(finding.label, finding.value, [r.code for r in finding.reasons])
    if report.timed_out:
        pass  # the time budget ran out; what was found so far is in the report
```

Already have the pixels? Pass one grey byte per pixel:

```python
from PIL import Image

im = Image.open("avatar.png").convert("L")
report = targa_qr.scan_luma(im.width, im.height, im.tobytes())

code = report.codes[0]
code.payload        # b'tel:+15550100'
code.label()        # 'phone'
code.steps          # (Step.DIRECT,)
code.rect()         # (12, 12, 63, 63): where it is, in pixels
```

## What it finds

Each result is a `Finding` ([targa-finding](https://github.com/targaxyz/targa-finding-py)),
the result type shared by the Targa tools, re-exported here:

| Field | Value |
|---|---|
| `kind` | `Kind.QR_CODE` |
| `label` | What the payload is: see the table below |
| `value` | The decoded payload as text |
| `span`, `field` | `None`: a code has no position in a text. Its position in the image is in `QrCode.bounds`. Set `field` yourself (`finding.in_field("avatar")`) if you scan several images |
| `confidence` | `HIGH`: a payload is returned only when the code's error correction checks out. `MEDIUM` when the payload is not valid UTF-8 and the text is therefore not exact |
| `reasons` | Which preparation was needed, as stable codes: `decoded_directly`, `inverted`, `colour_channel`, `contrast_stretched`, `thresholded`, `sharpened`, `upscaled`, `downscaled`, `quiet_zone_added`, `cropped_region`; and `lossy_text` |

| Label | Payload |
|---|---|
| `link` | `http://`, `https://` and any other `scheme://`; `bitcoin:`, `tg:`, `geo:` and similar; `www.example.com`; `t.me/abc` |
| `email` | `mailto:`, `MATMSG:`, `SMTP:`, or a bare address |
| `phone` | `tel:`, `sms:`, `smsto:`, `mms:`, `mmsto:` |
| `wifi` | `WIFI:` network settings |
| `contact_card` | vCard, `MECARD:`, `BIZCARD:` |
| `text` | Anything else, including a sentence with a link inside it |

`report.codes` holds the same codes with more detail: `payload` (bytes),
`text`, `bounds` (the four corners in the original image), `steps`, and
`label()`, `is_lossy()`, `rect()`, `finding()`. `targa_qr.label(text)` gives
the label of any payload.

A decoder called once reads a clean, dark-on-light code with a white margin.
Uploaded images are often not like that, so `scan` tries an ordered list of
preparations and gives each result to the decoder: the image as it is; light
and dark swapped; the red, green and blue channels on their own; contrast
stretched; a light margin added, and the light area cut out with a margin;
black and white by one threshold (Otsu) and by a local one; enlarged two to
four times, halved, sharpened; combinations of these; and windows of the
image, enlarged, for a small code in a large picture. A large image is
searched as a smaller copy first, then at full size and in windows. A code
read by several passes is reported once, with the steps of the first pass
that read it.

Measured on the 144 generated hard images of the Rust crate (twelve kinds of
difficulty, twelve each; `scripts/hard_set.py` prints this table):

| Images | Count | zxing-cpp, one call | targa-qr (Rust), no time limit | targa-qr, 250 ms budget | targa-qr, no time limit |
|---|---|---|---|---|---|
| Inverted (light on dark) | 12 | 12 | 12 | 12 | 12 |
| Small code in a large photo | 12 | 9 | 9 | 9 | 9 |
| Tiny modules (image shrunk) | 12 | 9 | 12 | 12 | 12 |
| Low contrast | 12 | 6 | 12 | 12 | 12 |
| Coloured | 12 | 8 | 12 | 12 | 12 |
| Logo in the centre | 12 | 12 | 12 | 12 | 12 |
| Rotated and skewed | 12 | 12 | 12 | 12 | 12 |
| Blurred | 12 | 8 | 9 | 9 | 9 |
| Low-quality JPEG | 12 | 11 | 11 | 11 | 11 |
| No quiet zone | 12 | 7 | 12 | 12 | 12 |
| Two to four codes | 12 | 12 | 12 | 12 | 12 |
| Two difficulties at once | 12 | 8 | 12 | 12 | 12 |
| **All** | **144** | **114** | **137** | **137** | **137** |

An image counts as read when every code in it is read. zxing-cpp 3.2.2 with
its default options on the image turned grey; the seven misses are the same
seven images the Rust crate misses. With the default budget a call took 35 ms
on average and 220 ms at most on an otherwise idle Apple-silicon laptop. These are images
built to be hard, not a sample of real uploads.

## Options

`Options()` suits a server that scans uploads. Pass fields to the
constructor or chain the `with_*` methods, which return new options.

| Option | Default | What it does |
|---|---|---|
| `time_budget` | 0.25 (seconds; a `timedelta` works too) | How long a call may search. The first pass always runs. |
| `max_encoded_bytes` | 16 MiB | Largest file accepted. |
| `max_pixels` | 25,000,000 | Largest image accepted, width times height. |
| `max_side` | 1280 | Longest side searched whole. |
| `oversize` | `Oversize.DOWNSCALE` | What to do over `max_side`: search a smaller copy and windows, or `Oversize.REJECT`. |
| `max_codes` | 16 | Stop after this many codes. Use 1 to stop at the first. |

```python
from targa_qr import Options, Oversize, scan_with

# An avatar check: quick, one code is enough, and nothing large.
options = Options(time_budget=0.06, max_codes=1, max_pixels=4_000_000, oversize=Oversize.REJECT)
report = scan_with(data, options)
```

Errors are for images that were not scanned, all subclasses of
`targa_qr.Error`: `EncodedTooLarge`, `TooManyPixels`, `SideTooLong`,
`UnsupportedFormat`, `Undecodable` and, for `scan_luma`, `BadDimensions`.
`str(error)` is one plain sentence, the same as the Rust crate's.

## Limits

The package is meant to run on uploads from strangers.

- **Time budget.** Every call has one. It is checked between passes: when it
  runs out the call returns what it has found and sets `Report.timed_out`.
  A call can run past it by one pass, tens of milliseconds at most in the
  tests (12 megapixels of noise, sheets of finder patterns). The budget
  covers reading the file too: decoding a 25-megapixel JPEG takes its time
  before the first pass.
- **File size.** Files over `max_encoded_bytes` are refused before they are
  looked at.
- **Pixel count.** The size is read from the file's header (by this
  package, before Pillow sees the file) and images over `max_pixels` are
  refused before anything is decoded, which stops a decompression bomb.
- **Longest side.** An image over `max_side` is searched as a smaller copy,
  at full size where that is under 4.5 megapixels, and in full-size windows;
  or refused with `Oversize.REJECT`. No prepared image is over 4.5
  megapixels.
- **Formats.** Only PNG, JPEG, WebP and GIF are opened; Pillow's other
  readers are never used. Only the first frame of an animated GIF is
  scanned. Decode other formats yourself and call `scan_luma`.
- **Errors.** Any failure of the image reader becomes `Undecodable`, and a
  failure of the decoder becomes "no code" for that pass. Tests feed
  truncated, corrupted and random files.
- Memory: Pillow holds the decoded image (up to four bytes a pixel, 100 MB
  at the default pixel limit) plus a grey copy. Lower `max_pixels` to cap it.
- If you set Pillow's global `ImageFile.LOAD_TRUNCATED_IMAGES`, truncated
  files are read as far as they go instead of raising `Undecodable`.

What it reads, and what it does not:

- QR codes, model 2 (versions 1 to 40), and nothing else: no Micro QR, rMQR,
  Data Matrix, Aztec, PDF417 or 1D barcodes, although zxing-cpp reads them.
- It reads; it does not judge. Whether a link or a number is allowed is your
  decision. A `text` payload can still hold a link or a handle inside a
  sentence: give it to your text checks (targa-links, targa-contacts).
- A code blurred until neighbouring modules run together is not read, nor
  one whose modules are much under one and a half pixels.
- A code with no margin is read when the image is cut at its edge or when it
  sits on a plain area; on a busy background with no margin it is often
  missed.
- `scan_luma` has no colour, so it cannot separate two colours that are
  equally bright; `scan` can.
- The text of a payload that is not UTF-8 is lossy, with the reason
  `lossy_text`; the exact bytes are in `QrCode.payload`. Codes split with
  Structured Append are returned one by one, not joined.
- An image without a code costs the whole pass list or the budget, whichever
  ends first.
- Corner positions are approximate after a pass that resizes the image.

Differences from the Rust crate: the decoder is zxing-cpp rather than rxing,
so the time budget cannot be checked inside a decoder call (zxing-cpp
returned in 50 ms on a 1280-pixel sheet of finder patterns, the case the Rust
crate guards against); box blur and resizing come from Pillow, whose edge
handling and rounding differ slightly. On the hard set the results are the
same.

## Data files

None in the package. The tests read the 144 hard images of the Rust crate
from `tests/data/qr` (`hard_set.json` lists each image with its SHA-256 and
the payloads it holds), copied from the shared test data of the Targa tools
(targa-testdata) and left out of the sdist; the suite also builds 72 hard
images of its own with [segno](https://pypi.org/project/segno/).
`python scripts/hard_set.py` prints the table above.

## Development

```sh
python -m venv .venv
.venv/bin/pip install -e '.[test]'
.venv/bin/pytest
```

## License

MIT, see [LICENSE](LICENSE). The decoder, zxing-cpp, is under the Apache
License 2.0; Pillow under the MIT-CMU licence.

Built and used by [Targa](https://targa.dev)
