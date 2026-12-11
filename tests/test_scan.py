import json
from datetime import timedelta

from helpers import encode, luma, qr, recolor
from PIL import Image

import targa_qr
from targa_qr import Confidence, Finding, Kind, Options, Oversize, Step, scan, scan_luma, scan_with


def test_plain_code_in_every_format():
    im = qr("https://t.me/+AbCdEf")
    for fmt, kw in [("PNG", {}), ("JPEG", {"quality": 90}), ("WEBP", {"lossless": True}), ("GIF", {})]:
        report = scan(encode(im.convert("RGB") if fmt == "JPEG" else im, fmt, **kw))
        assert [(f.label, f.value) for f in report.findings] == [("link", "https://t.me/+AbCdEf")], fmt
        f = report.findings[0]
        assert f.kind is Kind.QR_CODE and f.confidence is Confidence.HIGH
        assert f.span is None and f.field is None
        assert f.has_reason("decoded_directly")
        assert not report.timed_out and report.passes >= 1


def test_code_details():
    w, h, px = luma(qr("tel:+15550100", module=3))
    report = scan_luma(w, h, px, Options())
    code = report.codes[0]
    assert code.payload == b"tel:+15550100"
    assert code.text == "tel:+15550100"
    assert code.label() == "phone"
    assert code.steps == (Step.DIRECT,)
    x, y, cw, ch = code.rect()
    assert x + cw <= w and y + ch <= h
    # A 21-module code at 3 pixels a module, inside a 4-module margin.
    assert 10 <= x <= 14 and 10 <= y <= 14
    assert 58 <= cw <= 66 and 58 <= ch <= 66
    assert report.findings[0] == code.finding()


def test_inverted_code():
    w, h, px = luma(qr("mailto:deals@example.org", module=3).point(lambda v: 255 - v))
    finding = scan_luma(w, h, px).codes[0].finding()
    assert (finding.kind, finding.label) == (Kind.QR_CODE, "email")
    assert finding.value == "mailto:deals@example.org"
    assert finding.reasons[0].code == "inverted"


def test_json_shape_matches_rust():
    w, h, px = luma(qr("WIFI:T:WPA;S:Cafe;P:secret;;", module=3))
    finding = scan_luma(w, h, px).findings[0]
    assert finding.label == "wifi"
    assert json.dumps(finding.in_field("avatar").to_dict(), separators=(",", ":")) == (
        '{"kind":"qr_code","label":"wifi","value":"WIFI:T:WPA;S:Cafe;P:secret;;","field":"avatar",'
        '"confidence":"high","reasons":[{"code":"decoded_directly",'
        '"detail":"the code was read without preparing the image"}]}'
    )


def test_lossy_payload():
    w, h, px = luma(qr(b"caf\xe9 at 5", module=3))
    code = scan_luma(w, h, px).codes[0]
    assert code.is_lossy()
    assert code.payload == b"caf\xe9 at 5"
    assert code.text == "caf� at 5"
    assert code.finding().has_reason("lossy_text")
    assert code.finding().confidence is Confidence.MEDIUM


def test_several_codes_and_max_codes():
    canvas = Image.new("L", (600, 300), 255)
    canvas.paste(qr("https://example.com/a", module=4), (10, 10))
    canvas.paste(qr("https://example.com/b", module=4), (320, 10))
    data = encode(canvas)
    assert sorted(f.value for f in scan(data).findings) == ["https://example.com/a", "https://example.com/b"]
    assert len(scan_with(data, Options().with_max_codes(1)).findings) == 1
    assert scan_with(data, Options(max_codes=0)).findings == ()


def test_same_payload_twice_apart_is_two_codes():
    canvas = Image.new("L", (600, 300), 255)
    code = qr("same", module=4)
    canvas.paste(code, (10, 10))
    canvas.paste(code, (320, 10))
    assert [f.value for f in scan(encode(canvas)).findings] == ["same", "same"]


def test_coloured_code_needs_a_channel():
    # Red on green of equal brightness: invisible in grey.
    im = recolor(qr("https://example.com/colour", module=4), (200, 60, 60), (60, 140, 60))
    report = scan(encode(im))
    assert [f.value for f in report.findings] == ["https://example.com/colour"]
    assert report.findings[0].has_reason("colour_channel")


def test_white_code_on_transparent_background():
    code = qr("https://example.com/alpha", module=4)
    rgba = Image.new("RGBA", code.size, (0, 0, 0, 0))
    white = Image.new("RGBA", code.size, (255, 255, 255, 255))
    rgba.paste(white, mask=code.point(lambda v: 255 - v))
    assert [f.value for f in scan(encode(rgba)).findings] == ["https://example.com/alpha"]


def test_no_code_is_an_empty_report():
    report = scan_luma(100, 100, b"\xff" * 10_000)
    assert report.findings == () and report.codes == () and not report.timed_out
    assert scan(encode(Image.new("RGB", (640, 480), (30, 90, 200)))).findings == ()


def test_options():
    o = Options().with_time_budget(timedelta(milliseconds=100)).with_max_codes(1)
    assert o.time_budget == 0.1 and o.max_codes == 1 and o.max_pixels == 25_000_000
    assert o == Options(time_budget=0.1, max_codes=1)
    assert Options().with_oversize(Oversize.REJECT).oversize is Oversize.REJECT
    assert Options(oversize="reject").oversize is Oversize.REJECT
    assert Options().with_max_side(800).max_side == 800
    assert Options().with_max_encoded_bytes(5).max_encoded_bytes == 5
    assert Options().with_max_pixels(5).max_pixels == 5
    assert Options() == Options(time_budget=0.25, max_encoded_bytes=16 << 20, max_side=1280, max_codes=16)


def test_steps_and_findings_reexported():
    assert Step.QUIET_ZONE_ADDED.value == "quiet_zone_added"
    assert "light" in Step.INVERTED.detail
    assert targa_qr.Finding is Finding
    assert targa_qr.__version__ == "0.1.0"
