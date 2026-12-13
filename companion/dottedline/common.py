"""Small helpers that behave like their JavaScript counterparts.

The browser app's model (src/model.js) rounds with Math.round, trims with
String.prototype.trim, measures strings in UTF-16 units and sorts names with
localeCompare. The companion has to give the same answers, so these helpers
copy that behaviour instead of using Python's own (which differs in small
ways: round() rounds halves to even, for example).
"""
import math
import unicodedata

# What \s matches in a JavaScript regular expression, and what trim() removes.
JS_SPACE_CHARS = ("\t\n\x0b\x0c\r \xa0\u1680\u2000\u2001\u2002\u2003\u2004\u2005\u2006"
                  "\u2007\u2008\u2009\u200a\u2028\u2029\u202f\u205f\u3000\ufeff")
WS = "[" + JS_SPACE_CHARS + "]"


class UserError(Exception):
    """A problem the person running the companion can fix (a bad path, a missing kit)."""


def js_round(v, dp=0):
    """Math.round(v * 10^dp) / 10^dp: halves always round up, as in JavaScript."""
    f = 10.0 ** dp
    x = v * f
    if not math.isfinite(x):
        return x / f
    r = math.floor(x)
    if x - r >= 0.5:
        r += 1
    return r / f


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


def js_trim(s):
    return s.strip(JS_SPACE_CHARS)


def js_len(s):
    """Length in UTF-16 code units, as JavaScript counts it."""
    return len(s.encode("utf-16-le", "surrogatepass")) // 2


def js_slice(s, n):
    """The first n UTF-16 units of s (never splitting a surrogate pair)."""
    out, used = [], 0
    for ch in s:
        size = 2 if ord(ch) > 0xFFFF else 1
        if used + size > n:
            break
        out.append(ch)
        used += size
    return "".join(out)


def js_string(v):
    """String(v) for the values a JSON file can hold."""
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return number_text(v)
    if isinstance(v, list):
        return ",".join("" if x is None else js_string(x) for x in v)
    if isinstance(v, dict):
        return "[object Object]"
    return str(v)


def js_number(v):
    """Number(v) for JSON values: null is 0, text is parsed, anything odd is NaN."""
    if v is None or v is False:
        return 0.0
    if v is True:
        return 1.0
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        t = js_trim(v)
        if not t:
            return 0.0
        if t in ("Infinity", "+Infinity", "-Infinity"):
            return -math.inf if t[0] == "-" else math.inf
        if all(c in "0123456789+-.eE" for c in t):
            try:
                return float(t)
            except ValueError:
                return math.nan
    return math.nan


def number_text(v):
    """How JavaScript writes a number: 12 rather than 12.0."""
    if isinstance(v, float) and not math.isfinite(v):
        return "NaN" if v != v else ("Infinity" if v > 0 else "-Infinity")
    if isinstance(v, float) and v.is_integer() and abs(v) < 1e21:
        return str(int(v))
    return str(v)


def plain(v):
    """Whole floats as ints, so JSON output reads like the app's (124, not 124.0)."""
    if isinstance(v, float) and v.is_integer() and abs(v) < 2 ** 53:
        return int(v)
    if isinstance(v, dict):
        return {k: plain(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v


def unique(seq):
    out = []
    for v in seq:
        if v not in out:
            out.append(v)
    return out


def collate_key(s):
    """A sort key close to localeCompare: base letters first, then accents, then case."""
    decomposed = unicodedata.normalize("NFD", s)
    base = "".join(c for c in decomposed if not unicodedata.combining(c))
    return (base.casefold().replace("'", "/"), decomposed.casefold(), s.swapcase())


def pad(n, width):
    return str(n).rjust(width, "0")
