import pytest

from targa_qr import label

# The table of the Rust crate's classify tests, case for case.
CASES = [
    ("https://example.com/a?b=c", "link"),
    ("HTTP://EXAMPLE.COM", "link"),
    ("tg://resolve?domain=someone", "link"),
    ("bitcoin:bc1qxyz?amount=1", "link"),
    ("upi://pay?pa=a@b", "link"),
    ("www.example.com", "link"),
    ("t.me/+AbCd", "link"),
    ("example.com:8080/x", "link"),
    ("пример.рф/путь", "link"),
    ("mailto:a@example.com", "email"),
    ("MATMSG:TO:a@example.com;SUB:Hi;BODY:Yo;;", "email"),
    ("someone@example.com", "email"),
    ("tel:+15550100", "phone"),
    ("SMSTO:+15550100:hello", "phone"),
    ("sms:+15550100?body=hi", "phone"),
    ("WIFI:T:WPA;S:Net;P:pass;;", "wifi"),
    ("BEGIN:VCARD\nVERSION:3.0\nFN:A\nEND:VCARD", "contact_card"),
    ("MECARD:N:Doe,John;TEL:5550100;;", "contact_card"),
    ("  https://example.com\n", "link"),
    ("hello world", "text"),
    ("Note: call me", "text"),
    ("note:later", "text"),
    ("report.pdf", "text"),
    ("example.com", "text"),
    ("3.14/2", "text"),
    ("a@b", "text"),
    ("see https://example.com now", "text"),
    ("BEGIN:VEVENT\nEND:VEVENT", "text"),
    ("://x", "text"),
    ("", "text"),
    ("@", "text"),
    ("/", "text"),
    (":", "text"),
    ("www.", "text"),
]


@pytest.mark.parametrize("text, expected", CASES)
def test_labels(text, expected):
    assert label(text) == expected


def test_long_and_odd_payloads():
    assert label("x" * 100_000) == "text"
    assert label("a." * 50_000 + "com/") == "link"
    assert label("İ" * 10 + ":x") == "text"
    assert label("\x00�") == "text"
