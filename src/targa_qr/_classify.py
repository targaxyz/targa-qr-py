"""What a decoded payload is: the finding's label."""

from __future__ import annotations

# Rust's White_Space set (str.isspace also counts U+001C..U+001F).
_WHITE_SPACE = frozenset(
    "\t\n\v\f\r \x85\xa0        "
    "        　"
)

_OPAQUE = frozenset(
    ["bitcoin", "ethereum", "litecoin", "tron", "ton", "upi", "geo", "magnet", "market", "tg", "whatsapp", "skype"]
)


def _strip_start(text: str) -> str:
    i = 0
    while i < len(text) and text[i] in _WHITE_SPACE:
        i += 1
    return text[i:]


def _strip_end(text: str) -> str:
    i = len(text)
    while i > 0 and text[i - 1] in _WHITE_SPACE:
        i -= 1
    return text[:i]


def _starts(text: str, prefix: str) -> bool:
    """ASCII case-insensitive prefix test; ``prefix`` is lower-case ASCII."""
    if len(text) < len(prefix):
        return False
    return all(a == b or (a.isascii() and a.lower() == b) for a, b in zip(text, prefix))


def _alnum(c: str) -> bool:
    return c.isalpha() or c.isnumeric()


def label(text: str) -> str:
    """The label for a payload: ``link``, ``email``, ``phone``, ``wifi``,
    ``contact_card`` or ``text``."""
    text = _strip_start(text)
    if any(_starts(text, p) for p in ("mailto:", "matmsg:", "smtp:")):
        return "email"
    if any(_starts(text, p) for p in ("tel:", "sms:", "smsto:", "mms:", "mmsto:")):
        return "phone"
    if _starts(text, "wifi:"):
        return "wifi"
    if any(_starts(text, p) for p in ("begin:vcard", "mecard:", "bizcard:")):
        return "contact_card"
    token = _strip_end(text)
    if not token or any(c in _WHITE_SPACE for c in token):
        return "text"
    if _has_scheme(token) or _is_bare_link(token):
        return "link"
    if _is_bare_email(token):
        return "email"
    return "text"


def _has_scheme(token: str) -> bool:
    """``scheme://…`` for any scheme, or one of the schemes written without
    the slashes."""
    scheme, sep, rest = token.partition(":")
    if not sep:
        return False
    valid = (
        bool(scheme)
        and scheme[0].isascii()
        and scheme[0].isalpha()
        and all((c.isascii() and c.isalnum()) or c in "+-." for c in scheme)
    )
    return valid and bool(rest) and (rest.startswith("//") or scheme.lower() in _OPAQUE)


def _is_bare_link(token: str) -> bool:
    """``www.example.com`` or ``t.me/+abc``. A bare ``name.ext`` with no path
    is left as text, since it is as likely a file name."""
    at = min((i for i in (token.find("/"), token.find("?"), token.find("#")) if i >= 0), default=-1)
    host, path = (token[:at], True) if at >= 0 else (token, False)
    www = len(host) > 4 and _starts(host, "www.")
    return (path or www) and _is_domain(host)


def _is_domain(host: str) -> bool:
    name, sep, port = host.rpartition(":")
    if sep and port and all("0" <= b <= "9" for b in port):
        host = name
    labels = 0
    last = ""
    for part in host.split("."):
        fine = bool(part) and all(_alnum(c) or c == "-" for c in part) and not part.startswith("-") and not part.endswith("-")
        if not fine:
            return False
        labels += 1
        last = part
    return labels >= 2 and len(last) >= 2 and all(c.isalpha() for c in last)


def _is_bare_email(token: str) -> bool:
    name, sep, host = token.partition("@")
    if not sep:
        return False
    return (
        bool(name)
        and "@" not in host
        and all(_alnum(c) or c in "._%+-" for c in name)
        and _is_domain(host)
    )
