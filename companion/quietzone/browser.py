"""The few places where Python and a browser disagree about basics: rounding,
trimming, the length of text, how numbers are written and how an address is
taken apart. Everything that has to match the app goes through here."""

import ipaddress
import math
import re
import unicodedata
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import parse_qsl, quote, unquote_to_bytes

# What a browser counts as white space, for use inside a regular expression.
SPACE = "\\t\\n\\v\\f\\r \\u00a0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff"
SPACES = re.compile(f"[{SPACE}]+")
_EDGES = re.compile(f"^[{SPACE}]+|[{SPACE}]+\\Z")


def trim(text):
    return _EDGES.sub("", text)


def half_up(value):
    """Round to the nearest whole number, with halves going up."""
    return math.floor(value + 0.5)


def number_text(value):
    """A number as a browser prints it: no trailing .0, no padded exponent."""
    if value == int(value) and abs(value) < 1e21:
        return str(int(value))
    text = repr(float(value))
    if "e" in text:
        digits, power = text.split("e")
        power = int(power)
        if -7 < power < 0:
            return format(Decimal(text), "f")
        return f"{digits}e{power:+d}"
    return text


def to_fixed(value, places):
    """Exact halves go up here, where Python would send them to the even side."""
    return str(Decimal(value).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP))


def units(text):
    """Length as a browser counts it, where an emoji is two."""
    return len(text) + sum(ch > "￿" for ch in text)


def cut(text, limit):
    """The first `limit` units, never splitting a character in half."""
    if units(text) <= limit:
        return text
    used = 0
    for at, ch in enumerate(text):
        used += 2 if ch > "￿" else 1
        if used > limit:
            return text[:at]
    return text


def utf8(text):
    """UTF-8, with any broken half character written as the usual mark."""
    try:
        return text.encode("utf-8")
    except UnicodeEncodeError:
        return text.encode("utf-16", "surrogatepass").decode("utf-16", "replace").encode("utf-8")


def counted(n, one, many):
    return f"{n:,} {one if n == 1 else many}"


def percent_decoded(text):
    """Undoes %20 and friends, or leaves the text alone if they are broken."""
    if re.search("%(?![0-9a-fA-F]{2})", text):
        return text
    try:
        return unquote_to_bytes(text).decode("utf-8")
    except UnicodeDecodeError:
        return text


def percent_encoded(text):
    return quote(text, safe="!*'()")


@dataclass
class Address:
    """The parts of a web address that the checks look at."""
    scheme: str
    host: str
    path: str
    query: str

    def value(self, name):
        return next((v for k, v in parse_qsl(self.query, keep_blank_values=True) if k == name), None)


def web_address(text):
    """Takes an address apart as a browser would. Raises ValueError where the
    browser would refuse to open it."""
    m = re.fullmatch(r"([a-z][a-z0-9+.-]*):([^?#]*)(?:\?([^#]*))?(?:#.*)?", text.strip("\0\t\n\r "), re.I | re.S)
    if not m:
        raise ValueError("no scheme")
    scheme, rest, query = m[1].lower(), m[2], m[3] or ""
    if scheme in ("http", "https", "ftp", "ws", "wss"):
        rest = rest.replace("\\", "/").lstrip("/")
        place, slash, path = rest.partition("/")
        return Address(scheme, _host(place), "/" + path, query)
    if rest.startswith("//"):
        place, slash, path = rest[2:].partition("/")
        host = re.sub(r":\d*\Z", "", place.rpartition("@")[2])
        if re.search(r"[\0\t\n\r #/:<>?@\[\\\]^|]", host):
            raise ValueError("bad host")
        return Address(scheme, host, slash + path, query)
    return Address(scheme, "", rest, query)


def _host(place):
    place = place.rpartition("@")[2]
    if place.startswith("["):
        inner, _, port = place[1:].partition("]")
        host, port = f"[{ipaddress.IPv6Address(inner).compressed}]", port.removeprefix(":")
    else:
        host, _, port = place.partition(":")
        host = ".".join(map(_label, re.split("[.。]", unquote_to_bytes(host).decode("utf-8"))))
        if not host or re.search(r"[\0-\x20#%/:<>?@\[\\\]^|\x7f]", host):
            raise ValueError("bad host")
        last = host.removesuffix(".").rpartition(".")[2]
        if re.fullmatch(r"\d+|0x[0-9a-f]*", last):
            host = _number_host(host.removesuffix("."))
    if port and not (re.fullmatch(r"[0-9]+", port) and int(port) < 65536):
        raise ValueError("bad port")
    return host


def _label(label):
    label = unicodedata.normalize("NFKC", re.sub("[\u00ad\u200b\u2060\ufeff]", "", label.lower()))
    return label if label.isascii() else "xn--" + label.encode("punycode").decode("ascii")


def _number_host(host):
    """192.168.1 and 0x7f.1 are ways of writing a numbered address."""
    parts = [int(p, 16 if p.startswith("0x") else 8 if p.startswith("0") and len(p) > 1 else 10) for p in host.split(".")]
    whole = parts[-1] + sum(p << 8 * (3 - i) for i, p in enumerate(parts[:-1]))
    if len(parts) > 4 or any(p > 255 for p in parts[:-1]) or parts[-1] >= 256 ** (5 - len(parts)):
        raise ValueError("bad number")
    return str(ipaddress.IPv4Address(whole))
