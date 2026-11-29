"""Fair hearing: the model, in Python.

This module mirrors src/model.js step by step: the same functions (in
snake_case), the same dict keys (camelCase, as in the JavaScript objects), the
same messages and the same numbers, so project files and results are
interchangeable between the browser app and this package.
tests/test_agreement.py runs both on the same inputs and checks they agree.

Everything here is pure: text in, plain dicts and lists out. Standard library
only. Where JavaScript and Python differ (rounding, number formatting,
truthiness, regular expressions, sorting, key order), small helpers below
reproduce the JavaScript behaviour.
"""

import decimal
import functools
import json
import math
import re
import unicodedata

VERSION = 1

# ----------------------------------------------------------------------
# JavaScript semantics
# ----------------------------------------------------------------------
_M32 = 0xFFFFFFFF
_INF = float("inf")
_NAN = float("nan")

# JavaScript's \s and String.prototype.trim(): spaces, line ends, Unicode
# spaces and the byte order mark (Python's \s differs slightly).
_SC = r"\t\n\x0b\x0c\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000\ufeff"
_S = "[" + _SC + "]"
_WS_CHARS = ("\t\n\x0b\x0c\r \u00a0\u1680" + "".join(chr(c) for c in range(0x2000, 0x200B))
             + "\u2028\u2029\u202f\u205f\u3000\ufeff")
# JavaScript's . (anything but a line end)
_DOT = r"[^\n\r\u2028\u2029]"


def _re(pattern, flags=0):
    # JavaScript's \d, \w and \b are ASCII only, as is its /i matching here.
    return re.compile(pattern, re.ASCII | flags)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _js_float_str(v):
    # Number.prototype.toString for a finite, non-integral (or huge) float.
    r = repr(v)
    sign = ""
    if r[0] == "-":
        sign, r = "-", r[1:]
    if "e" in r:
        mant, ex = r.split("e")
        ex = int(ex)
    else:
        mant, ex = r, 0
    if "." in mant:
        ip, fp = mant.split(".")
    else:
        ip, fp = mant, ""
    digits = ip + fp
    point = len(ip) + ex
    stripped = digits.lstrip("0")
    point -= len(digits) - len(stripped)
    digits = stripped.rstrip("0") or "0"
    k, n = len(digits), point
    if k <= n <= 21:
        out = digits + "0" * (n - k)
    elif 0 < n <= 21:
        out = digits[:n] + "." + digits[n:]
    elif -6 < n <= 0:
        out = "0." + "0" * (-n) + digits
    else:
        e = n - 1
        out = digits[0] + ("." + digits[1:] if k > 1 else "") + "e" + ("+" if e >= 0 else "-") + str(abs(e))
    return sign + out


def js_str(v):
    """String(v) for a number: 3 -> '3', 3.0 -> '3', 61.1 -> '61.1', 1e-7 -> '1e-7'."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if v != v:
            return "NaN"
        if v == _INF:
            return "Infinity"
        if v == -_INF:
            return "-Infinity"
        if v == 0:
            return "0"
        if v.is_integer() and abs(v) < 1e21:
            return str(int(v))
        return _js_float_str(v)
    return _to_string(v)


def _to_string(v):
    # String(v)
    if isinstance(v, str):
        return v
    if v is None:
        return "null"
    if isinstance(v, (bool, int, float)):
        return js_str(v)
    if isinstance(v, (list, tuple)):
        return ",".join("" if x is None else _to_string(x) for x in v)
    return "[object Object]"


def _cat(d, k):
    # 'text' + obj.k, where a missing property reads as undefined
    if not isinstance(d, dict) or k not in d:
        return "undefined"
    return _to_string(d[k])


def _intish(x):
    if x == x and x not in (_INF, -_INF) and x.is_integer() and abs(x) < 2 ** 53:
        return int(x)
    return x


_NUM_DEC_RE = _re(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_NUM_RADIX_RE = re.compile(r"0([xXoObB])([0-9a-zA-Z]+)")


def js_num(v):
    """Unary plus. None stands for null (0); a missing value would be NaN in JavaScript,
    which only matters where the code then does ``|| default``, giving the same answer."""
    if v is None:
        return 0
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, (int, float)):
        return v
    if isinstance(v, (list, tuple)):
        return js_num(_to_string(v))
    if isinstance(v, str):
        s = v.strip(_WS_CHARS)
        if not s:
            return 0
        if _NUM_DEC_RE.fullmatch(s):
            return _intish(float(s))
        if s in ("Infinity", "+Infinity"):
            return _INF
        if s == "-Infinity":
            return -_INF
        m = _NUM_RADIX_RE.fullmatch(s)
        if m:
            base = {"x": 16, "o": 8, "b": 2}[m.group(1).lower()]
            try:
                return int(m.group(2), base)
            except ValueError:
                return _NAN
        return _NAN
    return _NAN


def js_truthy(v):
    if v is None or v is False:
        return False
    if _is_num(v):
        return not (v == 0 or v != v)
    if isinstance(v, str):
        return v != ""
    return True  # objects and arrays, even empty ones


def js_or(v, d):
    return v if js_truthy(v) else d


def js_floor(x):
    if isinstance(x, int):
        return x
    if x != x or x in (_INF, -_INF):
        return x
    return math.floor(x)


def js_ceil(x):
    if isinstance(x, int):
        return x
    if x != x or x in (_INF, -_INF):
        return x
    return math.ceil(x)


def js_round(x):
    """Math.round: halves go towards +infinity."""
    if isinstance(x, int):
        return x
    if x != x or x in (_INF, -_INF):
        return x
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def js_mod(a, b):
    """The % operator: the result takes the sign of the dividend."""
    if isinstance(a, int) and isinstance(b, int) and b != 0:
        r = abs(a) % abs(b)
        return -r if a < 0 else r
    a, b = float(a), float(b)
    if a != a or b != b or a in (_INF, -_INF) or b == 0:
        return _NAN
    if b in (_INF, -_INF):
        return a
    return math.fmod(a, b)


def _js_max(*xs):
    for x in xs:
        if x != x:
            return _NAN
    return max(xs)


def to_uint32(x):
    x = js_num(x)
    if x != x or x in (_INF, -_INF):
        return 0
    return int(x) & _M32


def js_parse_int(s):
    """parseInt(s, 10): leading digits only."""
    t = _to_string(s).lstrip(_WS_CHARS)
    m = _re(r"[+-]?\d+").match(t)
    return int(m.group(0)) if m else _NAN


_INDEX_KEY_RE = _re(r"0|[1-9][0-9]*")


def js_keys(d):
    """Object.keys order: integer-like keys first in ascending order, then the rest."""
    ints, rest = [], []
    for k in d:
        ks = k if isinstance(k, str) else _to_string(k)
        if _INDEX_KEY_RE.fullmatch(ks) and int(ks) < 4294967295:
            ints.append((int(ks), k))
        else:
            rest.append(k)
    ints.sort(key=lambda p: p[0])
    return [k for _, k in ints] + rest


def _at(lst, i):
    # arr[i], undefined (None) when out of range
    if lst is None or i is None or not isinstance(i, int) or i < 0 or i >= len(lst):
        return None
    return lst[i]


def _get(d, k):
    return d.get(k) if isinstance(d, dict) else None


def _slice_n(v):
    # the end argument of Array.prototype.slice(0, v)
    x = js_num(v)
    if x != x:
        return 0
    if x in (_INF, -_INF):
        return None if x > 0 else 0
    return int(x)


def _utf16_back(s, end, units):
    # where s.slice(end - units, end) starts, counting UTF-16 code units
    i, n = end, 0
    while i > 0 and n < units:
        n += 2 if ord(s[i - 1]) > 0xFFFF else 1
        i -= 1
    return i


# ----------------------------------------------------------------------
# Text helpers
# ----------------------------------------------------------------------
_NBSP_RE = re.compile("[\u00a0\u2007\u202f]")
_WS_RUN_RE = re.compile(_S + "+")
_COMBINING_RE = re.compile("[\u0300-\u036f]")
# letters and digits in any script (Python's \w less the underscore), as the JS \p{L}\p{N}
_NON_ALNUM_RE = re.compile(r"(?:[^\w]|_)+")


def clean(s):
    s = "" if s is None else _to_string(s)
    return _WS_RUN_RE.sub(" ", _NBSP_RE.sub(" ", s)).strip(_WS_CHARS)


def fold(s):
    return _COMBINING_RE.sub("", unicodedata.normalize("NFKD", clean(s))).lower()


def key(s):
    return _NON_ALNUM_RE.sub(" ", fold(s).replace("&", " and ")).strip(_WS_CHARS)


_THE_RE = re.compile(r"^the ")
_TEAM_PREFIX_RE = re.compile(r"^team (no |number )?")
_TEAM_SUFFIX_RE = re.compile(r" team\Z")


# Team names: "Team Kestrel", "kestrel" and "The Kestrel team" all match.
def team_key(s):
    k = key(s)
    k = _TEAM_SUFFIX_RE.sub("", _TEAM_PREFIX_RE.sub("", _THE_RE.sub("", k, count=1), count=1), count=1)
    return k or key(s)


TITLES = _re(r"^(dr|prof|professor|mr|mrs|ms|miss|mx|sir|dame|lord|lady|judge)" + _S + "+")


def person_key(s):
    k = key(s)
    while TITLES.search(k):
        k = TITLES.sub("", k, count=1)
    return k


_TRAILING_DASHES_RE = re.compile(r"-+\Z")


def slugify(s, prefix, taken):
    base = prefix + (_TRAILING_DASHES_RE.sub("", key(s).replace(" ", "-")[:40], count=1) or "x")
    id_ = base
    n = 2
    while taken.get(id_):
        id_ = base + "-" + str(n)
        n += 1
    taken[id_] = True
    return id_


def levenshtein(a, b, cap):
    if a == b:
        return 0
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i]
        row_min = i
        ca = a[i - 1]
        for j in range(1, len(b) + 1):
            cost = 0 if ca == b[j - 1] else 1
            v = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            cur.append(v)
            if v < row_min:
                row_min = v
        if row_min > cap:
            return cap + 1
        prev = cur
    return prev[len(b)]


def free_text(frm, until):
    """ "free 12:00 to 15:00", "free from 14:30", "free until 15:00", "free all day" """
    if frm <= 0 and until >= 1440:
        return "free all day"
    if until >= 1440:
        return "free from " + fmt_clock(frm)
    if frm <= 0:
        return "free until " + fmt_clock(until)
    return "free " + fmt_clock(frm) + " to " + fmt_clock(until)


def plural(n, one, many=None):
    return js_str(n) + " " + (one if n == 1 else (many or one + "s"))


def list_text(items):
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def round1(x):
    return js_round(x * 10) / 10


def to_fixed(x, digits=1):
    """Number.prototype.toFixed: the exact binary value, halves away from zero."""
    if x != x:
        return "NaN"
    if abs(x) >= 1e21:
        return js_str(x)
    if x == 0:
        x = 0.0  # (-0).toFixed(1) is '0.0'
    q = decimal.Decimal(x).quantize(decimal.Decimal(1).scaleb(-digits), rounding=decimal.ROUND_HALF_UP)
    return format(q, "f")


def fmt1(x):
    return to_fixed(js_round(x * 10) / 10, 1)


# ----------------------------------------------------------------------
# Delimited text (CSV, TSV, semicolons, pasted spreadsheet cells)
# ----------------------------------------------------------------------
_LINE_SPLIT_RE = re.compile(r"\r\n|\n|\r")
_BLANK_FIELD_RE = re.compile(_S + r"*\Z")


def count_outside_quotes(line, d):
    n = 0
    q = False
    for c in line:
        if c == '"':
            q = not q
        elif c == d and not q:
            n += 1
    return n


def sniff_delimiter(text):
    lines = [ln for ln in _LINE_SPLIT_RE.split(text) if ln.strip(_WS_CHARS) != ""][:15]
    best, best_score = ",", 0
    for d in [",", "\t", ";", "|"]:
        counts = [count_outside_quotes(ln, d) for ln in lines]
        tally = {}
        mode = mode_n = 0
        for c in counts:
            if c <= 0:
                continue
            tally[c] = tally.get(c, 0) + 1
            if tally[c] > mode_n or (tally[c] == mode_n and c > mode):
                mode, mode_n = c, tally[c]
        if not mode:
            continue
        score = mode_n * 1000 + mode
        if score > best_score:
            best_score, best = score, d
    return best


def parse_delimited(text, delim=None):
    text = "" if text is None else _to_string(text)
    bom = False
    if text[:1] == "\ufeff":
        text = text[1:]
        bom = True
    if not delim:
        delim = sniff_delimiter(text)
    rows, lines = [], []
    row, field, q, line, row_line, field_quoted = [], "", False, 1, 1, False
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    field += '"'
                    i += 1
                else:
                    q = False
            else:
                if c == "\n":
                    line += 1
                field += c
            i += 1
            continue
        if c == '"' and (field == "" or _BLANK_FIELD_RE.match(field)) and not field_quoted:
            q = True
            field_quoted = True
            field = ""
            i += 1
            continue
        if c == delim:
            row.append(field)
            field = ""
            field_quoted = False
            i += 1
            continue
        if c == "\r" or c == "\n":
            if c == "\r" and i + 1 < n and text[i + 1] == "\n":
                i += 1
            row.append(field)
            rows.append(row)
            lines.append(row_line)
            row, field, field_quoted = [], "", False
            line += 1
            row_line = line
            i += 1
            continue
        field += c
        i += 1
    if field != "" or row:
        row.append(field)
        rows.append(row)
        lines.append(row_line)
    return {"rows": rows, "lines": lines, "delimiter": delim, "bom": bom}


def is_blank_row(r):
    return all(clean(c) == "" for c in r)


# Find which header names a file uses for each field we care about.
def match_headers(headers, fields, strict=None):
    """strict["exact"]: fields matched only by an exact heading; strict["start"]: fields whose
    one-word names must start the heading."""
    mp = {}
    used = set()
    exact = (strict or {}).get("exact") or []
    start = (strict or {}).get("start") or []
    keys = [key(h) for h in headers]
    # pass 1: exact matches; pass 2: the header contains a synonym (longest synonym wins)
    for pas in (1, 2):
        for f in fields:
            if mp.get(f) is not None:
                continue
            if pas == 2 and f in exact:
                continue
            best_idx, best_len = -1, 0
            for idx, hk in enumerate(keys):
                if idx in used or not hk:
                    continue
                padded = " " + hk + " "
                for syn in fields[f]:
                    if pas == 1 and hk == syn and len(syn) > best_len:
                        best_idx, best_len = idx, len(syn)
                    if pas == 2 and len(syn) >= 4 and len(syn) > best_len:
                        at = padded.find(" " + syn + " ")
                        if at >= 0 and (at == 0 or " " in syn or f not in start):
                            best_idx, best_len = idx, len(syn)
            if best_idx >= 0:
                mp[f] = best_idx
                used.add(best_idx)
    return mp


def apply_columns(mp, headers, columns):
    """A person can say which heading holds which field: {"team": "Squad", "institution": "(none)"}."""
    out = dict(mp)
    notes = []
    for f in list((columns or {}).keys()):
        want = columns[f]
        if want is None or want == "":
            continue
        if want == "(none)":
            out.pop(f, None)
            continue
        idx = -1
        for i, h in enumerate(headers):
            if idx < 0 and key(h) == key(want):
                idx = i
        if idx < 0:
            notes.append('The column "' + _to_string(want) + '" chosen for ' + _to_string(f) + " is not in this file.")
            continue
        for g in list(out.keys()):
            if out[g] == idx:
                del out[g]
        out[f] = idx
    return {"map": out, "notes": notes}


# ----------------------------------------------------------------------
# Times and dates
# ----------------------------------------------------------------------
_CLOCK_RE = _re(r"(\d{1,2})(?::(\d{2}))?(?::\d{2})?(am|pm|a:m:|p:m:)?")
_CLOCK4_RE = _re(r"(\d{2})(\d{2})")


def parse_clock(s):
    t = _WS_RUN_RE.sub("", fold(s)).replace(".", ":")
    if not t:
        return None
    if t in ("noon", "midday", "12noon"):
        return 720
    m = _CLOCK_RE.fullmatch(t)
    if m:
        h = int(m.group(1))
        mn = int(m.group(2)) if m.group(2) else 0
        ap = m.group(3)[0] if m.group(3) else ""
        if ap == "p" and h < 12:
            h += 12
        if ap == "a" and h == 12:
            h = 0
        if not ap and not m.group(2) and 1 <= h <= 7:
            h += 12
        if not ap and m.group(2) and 1 <= h <= 6:
            h += 12
    else:
        m = _CLOCK4_RE.fullmatch(t)
        if not m:
            return None
        h = int(m.group(1))
        mn = int(m.group(2))
    if h > 23 or mn > 59:
        return None
    return h * 60 + mn


def fmt_clock(mins):
    if mins is None:
        return ""
    v = js_num(mins)
    if v != v:
        return ""
    h = js_floor(v / 60)
    m = js_mod(v, 60)
    return ("0" if h < 10 else "") + js_str(h) + ":" + ("0" if m < 10 else "") + js_str(m)


_DASHES_RE = re.compile("[\u2013\u2012\u2212]")
_WIN_FREE_RE = _re(r"(n ?/ ?a|na|none|no|nope|all day|any ?time|anytime|flexible|fine|ok|any|available all day|free all day|-)\.?")
_T = r"(\d{1,2}(?:[:.]\d{2})?" + _S + r"*(?:am|pm)?|noon|midday)"
_WIN_RANGE_RE = _re(r"(?:^|\b)" + _T + _S + r"*(?:-|to|until|till)" + _S + "*" + _T + r"(?:\b|\Z)")
_NOT_AFTER_RE = _re(r"\bnot (?:available |free )?after\b")
_NOT_BEFORE_RE = _re(r"\bnot (?:available |free )?(?:before|until|till)\b")
_WIN_FROM_RE = _re(r"(?:available after|not before|not until|from|after|arriv\w*(?: at| by)?|available from|starting|start at|only after|earliest)" + _S + "*" + _T)
_WIN_UNTIL_RE = _re(r"(?:until|till|til|by|before|leav\w*(?: at| by)?|must leave by|available until|not after|finish by|latest|gone by|away by|need to go at)" + _S + "*" + _T)
_AMPM_RE = _re("am|pm")
_BUSY_RE = _re("(busy|lecture|seminar|class|exam|lab|tutorial|work|shift|training|match|meeting|placement)")
_UNTILISH_RE = _re("until|till|til")


# "not before 11:00", "until 3pm", "10:00-13:00", "morning only", "must leave by 15:30"
def parse_window(text):
    t = _DASHES_RE.sub("-", fold(text))
    if not t or _WIN_FREE_RE.fullmatch(t):
        return {"from": 0, "until": 1440, "ok": True, "note": ""}
    m = _WIN_RANGE_RE.search(t)
    if m:
        a, b = parse_clock(m.group(1)), parse_clock(m.group(2))
        if a is not None and b is not None:
            if b <= a and b + 720 > a and not _AMPM_RE.search(m.group(2)):
                b += 720
            if b > a:
                return {"from": a, "until": b, "ok": True, "note": ""}
    frm, until, found = 0, 1440, False
    # "not (available) after 3pm" means until then; "not (available) before/until 11" means from then
    t = _NOT_BEFORE_RE.sub("from", _NOT_AFTER_RE.sub("until", t))
    fm = _WIN_FROM_RE.search(t)
    rest = t
    if fm and parse_clock(fm.group(1)) is not None:
        frm = parse_clock(fm.group(1))
        found = True
        rest = t[:fm.start()] + " " + t[fm.end():]
    um = _WIN_UNTIL_RE.search(rest)
    if um and parse_clock(um.group(1)) is not None:
        before = rest[_utf16_back(rest, um.start(), 30):um.start()]
        # "a seminar until 2pm" means busy until then, so free from then
        if _BUSY_RE.search(before) and _UNTILISH_RE.search(um.group(0)):
            frm = max(frm, parse_clock(um.group(1)))
            found = True
        else:
            until = parse_clock(um.group(1))
            found = True
    if found and fm and until <= frm:
        until = 1440
    if not found:
        if "morning" in t:
            until, found = 750, True
        elif "afternoon" in t:
            frm, found = 750, True
        elif "evening" in t:
            frm, found = 1020, True
    if found and until > frm:
        return {"from": frm, "until": until, "ok": True, "note": ""}
    return {"from": 0, "until": 1440, "ok": False, "note": clean(text)}


_STAMP_ISO_RE = _re(r"(\d{4})-(\d{1,2})-(\d{1,2})(?:[ T](\d{1,2}):(\d{2})(?::(\d{2}))?)?")
_STAMP_UK_RE = _re(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})(?:,?" + _S + r"+(\d{1,2}):(\d{2})(?::(\d{2}))?" + _S + r"*(am|pm|AM|PM)?)?")


# A sortable number for submission timestamps (UK day-first unless it can't be).
def parse_stamp(s):
    t = clean(s)
    if not t:
        return None
    m = _STAMP_ISO_RE.match(t)
    h = mi = se = 0
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        h, mi, se = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
    else:
        m = _STAMP_UK_RE.match(t)
        if not m:
            return None
        p1, p2 = int(m.group(1)), int(m.group(2))
        y = int(m.group(3))
        if y < 100:
            y += 2000
        if p2 > 12 and p1 <= 12:
            mo, d = p1, p2
        else:
            d, mo = p1, p2
        h, mi, se = int(m.group(4) or 0), int(m.group(5) or 0), int(m.group(6) or 0)
        ap = (m.group(7) or "").lower()
        if ap == "pm" and h < 12:
            h += 12
        if ap == "am" and h == 12:
            h = 0
    if mo < 1 or mo > 12 or d < 1 or d > 31:
        return None
    return ((((y * 100 + mo) * 100 + d) * 100 + h) * 100 + mi) * 100 + se


MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_DATE_ISO_RE = _re(r"(\d{4})-(\d{1,2})-(\d{1,2})")
_DATE_UK_RE = _re(r"(\d{1,2})[/.-](\d{1,2})[/.-](\d{2,4})")
_DATE_LONG_RE = _re(r"(\d{1,2})(?:st|nd|rd|th)?" + _S + r"+([a-z]+)" + _S + r"+(\d{4})")


def parse_date(s):
    t = fold(s)
    m = _DATE_ISO_RE.fullmatch(t)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    else:
        m = _DATE_UK_RE.fullmatch(t)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if y < 100:
                y += 2000
        else:
            m = _DATE_LONG_RE.search(t)
            if not m:
                return None
            d, y = int(m.group(1)), int(m.group(3))
            mo = 0
            for i in range(12):
                if MONTHS[i].startswith(m.group(2)) and len(m.group(2)) >= 3:
                    mo = i + 1
    if not mo or mo > 12 or d < 1 or d > 31:
        return None
    return js_str(y) + "-" + ("0" if mo < 10 else "") + js_str(mo) + "-" + ("0" if d < 10 else "") + js_str(d)


DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


def day_of_week(iso):
    p = [js_num(x) for x in iso.split("-")]
    y, m, d = p[0], p[1], p[2]
    t = [0, 3, 2, 5, 0, 3, 5, 1, 4, 6, 2, 4]
    if m < 3:
        y -= 1
    return js_mod(y + js_floor(y / 4) - js_floor(y / 100) + js_floor(y / 400) + t[m - 1] + d, 7)


def long_date(iso):
    if not iso:
        return ""
    p = [js_num(x) for x in iso.split("-")]
    mn = _at(MONTHS, p[1] - 1)
    return DAYS[day_of_week(iso)] + " " + js_str(p[2]) + " " + mn[0].upper() + mn[1:] + " " + js_str(p[0])


# ----------------------------------------------------------------------
# Rubrics and the default format
# ----------------------------------------------------------------------
RUBRICS = {
    "case": {"label": "Case competition", "criteria": [
        {"id": "structure", "name": "Problem structuring", "weight": 20, "max": 10},
        {"id": "analysis", "name": "Analysis and evidence", "weight": 25, "max": 10},
        {"id": "recommendation", "name": "Recommendation", "weight": 25, "max": 10},
        {"id": "delivery", "name": "Delivery and slides", "weight": 15, "max": 10},
        {"id": "questions", "name": "Handling questions", "weight": 15, "max": 10}]},
    "pitch": {"label": "Pitch competition", "criteria": [
        {"id": "problem", "name": "Problem and customer", "weight": 20, "max": 10},
        {"id": "solution", "name": "Solution and product", "weight": 20, "max": 10},
        {"id": "market", "name": "Market and business model", "weight": 20, "max": 10},
        {"id": "plan", "name": "Traction and plan", "weight": 15, "max": 10},
        {"id": "team", "name": "Team", "weight": 10, "max": 10},
        {"id": "pitch", "name": "Pitch and questions", "weight": 15, "max": 10}]},
    "moot": {"label": "Moot", "criteria": [
        {"id": "law", "name": "Knowledge of the law", "weight": 30, "max": 10},
        {"id": "application", "name": "Application to the facts", "weight": 25, "max": 10},
        {"id": "structure", "name": "Structure of argument", "weight": 15, "max": 10},
        {"id": "bench", "name": "Response to the bench", "weight": 20, "max": 10},
        {"id": "manner", "name": "Presentation and court manner", "weight": 10, "max": 10}]},
    "hackathon": {"label": "Hackathon", "criteria": [
        {"id": "impact", "name": "Problem and impact", "weight": 25, "max": 10},
        {"id": "technical", "name": "Technical execution", "weight": 25, "max": 10},
        {"id": "creativity", "name": "Creativity", "weight": 20, "max": 10},
        {"id": "design", "name": "Design and usability", "weight": 15, "max": 10},
        {"id": "demo", "name": "Demo", "weight": 15, "max": 10}]},
}


def default_format():
    return {
        "eventName": "Case competition",
        "date": "",
        "rooms": ["Room A", "Room B", "Room C"],
        "panelSize": 3,
        "teamSize": {"min": 2, "max": 5},
        "sameInstitutionConflict": True,
        "heats": {"start": 780, "present": 15, "questions": 10, "changeover": 5, "breaks": [], "rotate": "breaks", "rotateEvery": 3},
        "final": {"enabled": True, "gap": 30, "present": 15, "questions": 10, "changeover": 5, "panelSize": 5, "room": "Main hall"},
        "advance": {"mode": "overall", "count": 4, "perRoom": 1},
        "rubric": [{"id": c["id"], "name": c["name"], "weight": c["weight"], "max": c["max"]} for c in RUBRICS["case"]["criteria"]],
        "method": "adjusted",
        "shrink": 2,
        "excludeConflicted": True,
        "tieBreak": "",
        "items": [],
        "seed": 1,
        "showPanelToTeams": False,
        "anonymiseJudges": True,
    }


def normalise_format(f):
    d = default_format()
    if not js_truthy(f):
        f = {}
    out = {}
    for k in d:
        v = _get(f, k)
        out[k] = v if v is not None else d[k]
    for sub in ("heats", "final", "advance", "teamSize"):
        fs = _get(f, sub)
        part = {}
        for k in d[sub]:
            v = _get(fs, k) if js_truthy(fs) else None
            part[k] = v if v is not None else d[sub][k]
        out[sub] = part
    out["rooms"] = [r for r in (clean(x) for x in (out["rooms"] if js_truthy(out["rooms"]) else [])) if r]
    if not out["rooms"]:
        out["rooms"] = ["Room A"]
    out["panelSize"] = max(1, min(9, js_floor(js_or(js_num(out["panelSize"]), 1))))
    out["final"]["panelSize"] = max(1, min(15, js_floor(js_or(js_num(out["final"]["panelSize"]), 1))))
    out["advance"]["count"] = max(1, js_floor(js_or(js_num(out["advance"]["count"]), 1)))
    out["advance"]["perRoom"] = max(0, js_floor(js_or(js_num(out["advance"]["perRoom"]), 0)))
    sh = js_num(out["shrink"])
    out["shrink"] = 2 if sh != sh else max(0, sh)
    for k in ("present", "questions", "changeover"):
        out["heats"][k] = max(0, js_floor(js_or(js_num(out["heats"][k]), 0)))
        out["final"][k] = max(0, js_floor(js_or(js_num(out["final"][k]), 0)))
    # A start time may be written as a clock time ("13:00", "1pm") in a format file
    hs = out["heats"]["start"]
    hs = parse_clock(hs) if isinstance(hs, str) else js_num(hs)
    out["heats"]["start"] = d["heats"]["start"] if hs is None or hs != hs else js_floor(max(0, min(1439, hs)))
    gp = js_num(out["final"]["gap"])
    out["final"]["gap"] = d["final"]["gap"] if gp != gp else js_floor(max(0, min(600, gp)))
    if out["heats"]["present"] + out["heats"]["questions"] + out["heats"]["changeover"] <= 0:
        out["heats"]["present"] = 15
    if out["final"]["present"] + out["final"]["questions"] + out["final"]["changeover"] <= 0:
        out["final"]["present"] = 15
    breaks = out["heats"]["breaks"] if js_truthy(out["heats"]["breaks"]) else []
    breaks = [{"afterSlot": max(1, js_floor(js_or(js_num(_get(b, "afterSlot")), 1))),
               "minutes": max(0, js_floor(js_or(js_num(_get(b, "minutes")), 0))),
               "label": js_or(clean(_get(b, "label")), "Break")} for b in breaks]
    out["heats"]["breaks"] = sorted(breaks, key=functools.cmp_to_key(lambda a, b: a["afterSlot"] - b["afterSlot"]))
    rubric = out["rubric"]
    if isinstance(rubric, str):
        rubric = RUBRICS[key(rubric)]["criteria"] if key(rubric) in RUBRICS else []
    if not isinstance(rubric, list):
        rubric = []
    out["rubric"] = [{"id": js_or(clean(_get(c, "id")), "c" + str(i + 1)),
                      "name": js_or(clean(_get(c, "name")), "Criterion " + str(i + 1)),
                      "weight": max(0, js_or(js_num(_get(c, "weight")), 0)),
                      "max": max(1, js_or(js_num(_get(c, "max")), 10))} for i, c in enumerate(rubric)]
    if not out["rubric"]:
        out["rubric"] = d["rubric"]
    out["seed"] = js_mod(js_floor(abs(js_or(js_num(out["seed"]), 1))), 4294967296)
    return out


# ----------------------------------------------------------------------
# Teams: sign-up form exports (Google Forms, Microsoft Forms, union
# and ticketing exports), one row per team or one row per person.
# ----------------------------------------------------------------------
TEAM_FIELDS = {
    "timestamp": ["timestamp", "submitted", "submitted at", "submission date", "completion time", "start time", "date submitted", "created", "created at", "response date", "date"],
    "team": ["team name", "team", "name of team", "name of your team", "group name", "group", "team or group name", "your team name", "team title", "team name if known",
             "what is your team called", "squad", "squad name", "entry name", "startup name", "venture name", "business name", "company name", "project name", "project title", "team or project name", "team project name"],
    "institution": ["university", "institution", "uni", "college", "school", "society", "organisation", "organization", "affiliation", "university or institution", "where do you study", "home university", "university college", "which university do you attend", "institution name"],
    "members": ["members", "team members", "member names", "names of team members", "names of all team members", "participants", "team member names", "full names of team members", "who is in your team",
                "people", "names", "members names", "team members names", "student names", "names of students", "who is in the team"],
    "email": ["email", "email address", "e mail", "contact email", "team email", "lead email", "captain email", "your email", "email address of team lead", "contact email address"],
    "contact": ["team lead", "captain", "lead", "contact", "contact name", "your name", "lead contact", "team captain", "team leader", "name of team lead", "lead name"],
    "availability": ["availability", "available", "constraints", "timing constraints", "time constraints", "any timing constraints", "timing", "not available", "unavailable", "any constraints on timing", "when can you present"],
    "earliest": ["earliest", "not before", "available from", "arrival time", "earliest start"],
    "latest": ["latest", "must finish by", "available until", "leave by", "latest finish"],
    "notes": ["notes", "comments", "anything else", "additional information", "other information", "access needs", "anything we should know"],
    "person": ["name", "full name", "student name", "participant name", "attendee name", "participant", "attendee", "your name", "your full name", "name of attendee", "participant full name", "student full name"],
    "first": ["first name", "forename", "given name", "first"],
    "last": ["last name", "surname", "family name", "last"],
    "year": ["year", "year of study", "study year", "current year of study"],
    "course": ["course", "degree", "programme", "program", "subject", "degree programme"],
}
TEAM_STRICT = {"exact": ["person", "first", "last", "year"], "start": []}
JUDGE_STRICT = {"exact": [], "start": ["name"]}
SCORE_STRICT = {"exact": [], "start": ["judge"]}
ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "a": 1, "b": 2, "c": 3, "d": 4, "e": 5, "f": 6}
_MC1_RE = _re(r"(?:team )?(?:member|participant|student|teammate|person)s? ?(\d+|first|second|third|fourth|fifth|sixth|seventh|eighth|one|two|three|four|five|six|[a-f])(?: s)?(?: (" + _DOT + r"*))?")
_MC2_RE = _re(r"(\d+|first|second|third|fourth|fifth|sixth|seventh|eighth)(?: st| nd| rd| th)? (?:team )?(?:member|participant|student|teammate)(?: s)?(?: (" + _DOT + r"*))?")
_MC3_RE = _re(r"(?:name|full name|email|email address)(?: of)? (?:team )?(?:member|participant) ?(\d+)()")
_DIGITS_RE = _re(r"\d+")
_NAME_OR_EMAIL_START_RE = _re(r"(?:name|full name|email|email address)")
_EMAIL_START_RE = _re(r"(?:email|email address)")
_EMAIL_WORD_RE = _re(r"e ?mail")
_OTHER_INFO_RE = _re(r"(year|course|degree|subject|programme|phone|mobile|student id|number)")


# "Member 2 name", "Team member 3 - email", "Second member's full name", "Participant 4"
def member_column(h):
    k = key(h)
    m = _MC1_RE.fullmatch(k) or _MC2_RE.fullmatch(k) or _MC3_RE.fullmatch(k)
    if not m:
        return None
    g1 = m.group(1)
    if len(g1) == 1 and g1 in "abcdef" and (m.group(2) or "").startswith("mail"):
        return None
    n = int(g1) if _DIGITS_RE.fullmatch(g1) else ORDINALS.get(g1)
    if not n:
        return None
    rest = m.group(2) or ""
    if _NAME_OR_EMAIL_START_RE.match(k):
        rest = "email" if _EMAIL_START_RE.match(k) else "name"
    what = "email" if _EMAIL_WORD_RE.search(rest) else ("other" if _OTHER_INFO_RE.search(rest) else "name")
    return {"n": n, "what": what}


EMAIL_RE = re.compile(r"[A-Za-z0-9._%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def _first_email(s):
    # (EMAIL_RE.exec(s) || [''])[0]
    m = EMAIL_RE.search(s)
    return m.group(0) if m else ""
_PEOPLE_SPLIT_RE = re.compile(r"\r?\n|;|\|")
_AND_TEST_RE = _re(r" (and|&) ", re.I)
_AND_SPLIT_RE = _re(r" (?:and|&) ", re.I)
_BRACKETS_RE = re.compile(r"[<>()\[\]]")
_EDGE_PUNCT_RE = re.compile(r"^[-\u2013:," + _SC + r"]+|[-\u2013:," + _SC + r"]+\Z")
_DOTS_UNDERSCORES_RE = re.compile(r"[._]+")


def split_people(text):
    t = "" if text is None else _to_string(text)
    parts = [p for p in (clean(x) for x in _PEOPLE_SPLIT_RE.split(t)) if p]
    if len(parts) == 1:
        p = parts[0]
        if "," in p:
            parts = [x for x in (clean(y) for y in p.split(",")) if x]
        elif _AND_TEST_RE.search(p):
            parts = [x for x in (clean(y) for y in _AND_SPLIT_RE.split(p)) if x]
    out = []
    for p in parts:
        em = EMAIL_RE.search(p)
        email = em.group(0).lower() if em else ""
        name = clean(_EDGE_PUNCT_RE.sub("", _BRACKETS_RE.sub(" ", EMAIL_RE.sub("", p, count=1))))
        if not name and email:
            name = _DOTS_UNDERSCORES_RE.sub(" ", email.split("@")[0])
        if name:
            out.append({"name": name, "email": email})
    return out


# Two team names that are probably the same team typed differently.
def similar_team_key(a, b):
    if len(a) < 4 or len(b) < 4:
        return False
    if a + "s" == b or b + "s" == a or a + "es" == b or b + "es" == a:
        return True
    n = min(len(a), len(b))
    cap = 2 if n >= 10 else (1 if n >= 5 else 0)
    return cap > 0 and levenshtein(a, b, cap) <= cap


# The spelling most rows use (ties: the first seen).
def common_name(recs):
    count = {}
    best = recs[0]["name"]
    for x in recs:
        count[x["name"]] = count.get(x["name"], 0) + 1
    for x in recs:
        if count[x["name"]] > count[best]:
            best = x["name"]
    return best


def header_row_index(rows, fields, need, strict=None, columns=None):
    for i in range(min(len(rows), 12)):
        if is_blank_row(rows[i]):
            continue
        if columns and columns.get(need) and columns.get(need) != "(none)" and any(key(h) == key(columns[need]) for h in rows[i]):
            return i
        mp = match_headers(rows[i], fields, strict)
        n = len(mp)
        member_cols = sum(1 for h in rows[i] if member_column(h))
        if mp.get(need) is not None or (need == "team" and member_cols >= 2 and n >= 1):
            return i
    return -1


def import_teams(text, opts=None):
    opts = opts if js_truthy(opts) else {}
    team_size = js_or(_get(opts, "teamSize"), {"min": 2, "max": 5})
    issues = []
    parsed = parse_delimited(text)
    rows = parsed["rows"]
    if not rows or all(is_blank_row(r) for r in rows):
        return {"teams": [], "issues": [{"level": "error", "message": "The file is empty."}], "layout": "none", "columns": {}}
    columns = _get(opts, "columns") or {}
    hi = header_row_index(rows, TEAM_FIELDS, "team", TEAM_STRICT, columns)
    if hi < 0:
        first_row = next(r for r in rows if not is_blank_row(r))
        return {"teams": [], "issues": [{"level": "error", "message": 'Could not find a team name column. The first row should be headings such as "Team name", "University" and "Member 1 name". Choose the team name column below, or download the template to see the layout.'}], "layout": "none", "columns": {}, "headers": [clean(h) for h in first_row]}
    headers = rows[hi]
    applied = apply_columns(match_headers(headers, TEAM_FIELDS, TEAM_STRICT), headers, columns)
    mp = applied["map"]
    for n_ in applied["notes"]:
        issues.append({"level": "warn", "message": n_})
    if mp.get("team") is None:
        return {"teams": [], "issues": issues + [{"level": "error", "message": "No column is set for the team name. Choose it below."}], "layout": "none", "columns": mp, "headers": [clean(h) for h in headers]}
    taken_cols = set(mp.values())
    member_cols = {}
    for idx, h in enumerate(headers):
        if idx in taken_cols:
            continue
        mc = member_column(h)
        if mc and mc["what"] != "other":
            slot = member_cols.setdefault(mc["n"], {})
            if slot.get(mc["what"]) is None:
                slot[mc["what"]] = idx
    member_nums = sorted(member_cols)
    data_rows = []
    for r in range(hi + 1, len(rows)):
        if is_blank_row(rows[r]):
            continue
        data_rows.append({"cells": rows[r], "line": parsed["lines"][r]})

    def cell(row, f):
        return clean(_at(row["cells"], mp[f])) if mp.get(f) is not None else ""

    # Decide the layout: one row per person if team names repeat and there is a person column.
    has_person = mp.get("person") is not None or mp.get("first") is not None
    seen_names, repeats = {}, 0
    for row in data_rows:
        k = team_key(cell(row, "team"))
        if not k:
            continue
        if seen_names.get(k):
            repeats += 1
        seen_names[k] = True
    layout = "person-per-row" if (has_person and not member_nums and mp.get("members") is None and repeats > 0) else "team-per-row"
    by_key, order = {}, []
    blank_team = 0
    for row in data_rows:
        name = cell(row, "team")
        k = team_key(name)
        if not k:
            blank_team += 1
            issues.append({"level": "error", "line": row["line"], "message": "Row " + js_str(row["line"]) + " has no team name, so it was left out."})
            continue
        stamp = parse_stamp(cell(row, "timestamp"))
        rec = {
            "name": name, "key": k, "line": row["line"], "stamp": stamp, "stampText": cell(row, "timestamp"),
            "institution": cell(row, "institution"), "email": _first_email(cell(row, "email")).lower(),
            "contact": cell(row, "contact"), "availability": cell(row, "availability"),
            "earliest": cell(row, "earliest"), "latest": cell(row, "latest"), "notes": cell(row, "notes"), "members": [],
        }
        if layout == "person-per-row":
            if mp.get("first") is not None and mp.get("last") is not None:
                pname = clean(cell(row, "first") + " " + cell(row, "last"))
            else:
                pname = cell(row, "person") or clean(cell(row, "first") + " " + cell(row, "last"))
            if pname:
                rec["members"].append({"name": pname, "email": rec["email"]})
        else:
            for n in member_nums:
                c = member_cols[n]
                nm = clean(_at(row["cells"], c["name"])) if c.get("name") is not None else ""
                em = clean(_at(row["cells"], c["email"])).lower() if c.get("email") is not None else ""
                if not nm and em:
                    nm = _DOTS_UNDERSCORES_RE.sub(" ", em.split("@")[0])
                if nm:
                    rec["members"].append({"name": nm, "email": em if EMAIL_RE.search(em) else ""})
            if mp.get("members") is not None:
                for p in split_people(_at(row["cells"], mp["members"])):
                    rec["members"].append(p)
            if not rec["members"] and rec["contact"]:
                rec["members"].append({"name": rec["contact"], "email": rec["email"]})
            if not rec["members"] and mp.get("person") is not None and cell(row, "person"):
                rec["members"].append({"name": cell(row, "person"), "email": rec["email"]})
        if k not in by_key:
            by_key[k] = []
            order.append(k)
        by_key[k].append(rec)
    if layout == "person-per-row":
        # A lone row whose team name is a near-miss for a bigger team ("Hawk" for "Hawks") joins it.
        for k in list(order):
            if k not in by_key or len(by_key[k]) >= js_num(team_size["min"]):
                continue
            best, best_n = None, 0
            for k2 in order:
                if k2 == k or k2 not in by_key or len(by_key[k2]) <= len(by_key[k]):
                    continue
                if similar_team_key(k, k2) and len(by_key[k2]) > best_n:
                    best, best_n = k2, len(by_key[k2])
            if best is None:
                continue
            group = by_key[k]
            issues.append({"level": "info", "line": group[0]["line"], "message": 'Read "' + group[0]["name"] + '" (row' + ("s " if len(group) > 1 else " ") + ", ".join(js_str(x["line"]) for x in group) + ") as " + common_name(by_key[best]) + ": it looks like the same team spelt differently."})
            by_key[best] = sorted(by_key[best] + group, key=lambda x: x["line"])
            del by_key[k]
        order = [k for k in order if k in by_key]
    teams = []
    taken = {}
    for k in order:
        recs = by_key[k]
        if layout == "person-per-row":
            canonical = common_name(recs)
            spellings = []
            for x in recs:
                if x["name"] != canonical and x["name"] not in spellings and team_key(x["name"]) == k:
                    spellings.append(x["name"])
            if spellings:
                issues.append({"level": "info", "message": "Rows for " + canonical + " also spell it " + list_text(['"' + x + '"' for x in spellings]) + "; all read as " + canonical + "."})
            team = recs[0]
            team["name"] = canonical
            members = []
            seen = {}
            for rr in recs:
                for m in rr["members"]:
                    mk = person_key(m["name"])
                    if seen.get(mk):
                        continue
                    seen[mk] = True
                    members.append(m)
                for f in ("institution", "email", "contact", "availability", "earliest", "latest", "notes"):
                    if not team[f] and rr[f]:
                        team[f] = rr[f]
            team["members"] = members
        else:
            team = recs[0]
            if len(recs) > 1:
                latest = recs[0]
                all_stamped = all(x["stamp"] is not None for x in recs)
                for x in recs:
                    if (x["stamp"] >= latest["stamp"]) if all_stamped else True:
                        latest = x
                team = latest
                issues.append({"level": "info", "line": latest["line"], "message": "Team " + latest["name"] + " signed up " + plural(len(recs), "time") + " (rows " + ", ".join(js_str(x["line"]) for x in recs) + "); kept the " + ("latest submission" if all_stamped else "last row") + " (row " + js_str(latest["line"]) + ")."})
        win = parse_window(team["availability"])
        frm, until = win["from"], win["until"]
        if team["earliest"]:
            e = parse_clock(team["earliest"])
            if e is not None:
                frm = max(frm, e)
            else:
                win["ok"] = False
        if team["latest"]:
            lt = parse_clock(team["latest"])
            if lt is not None:
                until = min(until, lt)
            else:
                win["ok"] = False
        if not win["ok"]:
            issues.append({"level": "warn", "line": team["line"], "message": "Could not read the timing note for " + team["name"] + ' ("' + clean(team["availability"] or team["earliest"] or team["latest"]) + '"), so it is treated as free all day. Set it by hand if it matters.'})
        id_ = slugify(team["name"], "t-", taken)
        contact_email = team["email"] or next((m["email"] for m in team["members"] if m["email"]), "")
        teams.append({
            "id": id_, "name": team["name"], "institution": team["institution"], "members": team["members"],
            "email": contact_email, "contact": team["contact"] or (team["members"][0]["name"] if team["members"] else ""),
            "earliest": frm, "latest": until, "availabilityText": clean(team["availability"] or " to ".join(x for x in (team["earliest"], team["latest"]) if x)),
            "notes": team["notes"], "line": team["line"],
        })
    # Checks across teams
    who = {}
    for t in teams:
        for m in t["members"]:
            mk = m["email"] or person_key(m["name"])
            if not mk:
                continue
            lst = who.setdefault(mk, [])
            if not any(x is t for x in lst):
                lst.append(t)
        n_members = len(t["members"])
        if n_members < js_num(team_size["min"]) or n_members > js_num(team_size["max"]):
            issues.append({"level": "warn", "line": t["line"], "message": t["name"] + " has " + plural(n_members, "member") + "; the rules allow " + _to_string(team_size["min"]) + " to " + _to_string(team_size["max"]) + "."})
        if not t["email"]:
            issues.append({"level": "warn", "line": t["line"], "message": t["name"] + " has no email address, so you will need another way to send its itinerary."})
        if not t["institution"]:
            issues.append({"level": "info", "line": t["line"], "message": t["name"] + " did not say which university or institution it is from, so same-institution conflicts cannot be checked for it."})
    for mk in js_keys(who):
        if len(who[mk]) > 1:
            nm = next(m for m in who[mk][0]["members"] if (m["email"] or person_key(m["name"])) == mk)["name"]
            issues.append({"level": "warn", "message": nm + " is listed in " + list_text([t["name"] for t in who[mk]]) + ". Check which team they are really in."})
    if blank_team == 0 and not teams:
        issues.append({"level": "error", "message": "No teams found under the headings."})
    return {"teams": teams, "issues": issues, "layout": layout, "columns": mp, "headers": [clean(h) for h in headers], "memberColumns": len(member_nums), "delimiter": parsed["delimiter"], "rowsRead": len(data_rows)}


# ----------------------------------------------------------------------
# Judges
# ----------------------------------------------------------------------
JUDGE_FIELDS = {
    "name": ["name", "judge", "judge name", "full name", "judges", "panellist", "panelist", "assessor", "your name"],
    "organisation": ["organisation", "organization", "firm", "company", "employer", "affiliation", "institution", "university", "from", "works at", "organisation or firm"],
    "email": ["email", "email address", "e mail", "contact email"],
    "role": ["role", "chair", "can chair", "experience", "experienced", "lead judge", "seniority", "happy to chair", "panel chair"],
    "availability": ["availability", "available", "time constraints", "timing", "when available", "times available"],
    "from": ["available from", "arrives", "arrival", "arrival time", "from time", "not before", "earliest"],
    "until": ["available until", "leaves", "departure", "leave by", "until", "latest", "must leave by"],
    "conflicts": ["conflicts", "conflict", "conflicts of interest", "declared interests", "interests", "cannot judge", "connections", "do not assign", "avoid", "connections to teams", "declare any connections"],
    "maxSessions": ["max sessions", "maximum sessions", "sessions", "max panels"],
    "notes": ["notes", "comments"],
}
_YESISH_RE = _re(r"(y|yes|true|1|x|chair|lead|senior|experienced|ok|happy)")
_CHAIR_WORD_RE = _re(r"chair|lead|senior|experienced|partner|director|head")
_NO_RE = _re(r"(no|n|false|0)")
_NOT_CHAIR_RE = _re(r"\b(not|first time|new|never)\b")


def yesish(v):
    return bool(_YESISH_RE.match(key(v)))


def import_judges(text, opts=None):
    opts = opts if js_truthy(opts) else {}
    issues = []
    parsed = parse_delimited(text)
    rows = parsed["rows"]
    if not rows or all(is_blank_row(r) for r in rows):
        return {"judges": [], "issues": [{"level": "error", "message": "The judges list is empty."}]}
    hi = header_row_index(rows, JUDGE_FIELDS, "name", JUDGE_STRICT, _get(opts, "columns") or {})
    if hi < 0:
        # A plain pasted list: "Name, Organisation" or one name per line.
        mp = {"name": 0, "organisation": 1}
        start_row = 0
        issues.append({"level": "info", "message": "No headings found, so the first column is read as names and the second (if any) as organisations."})
    else:
        applied = apply_columns(match_headers(rows[hi], JUDGE_FIELDS, JUDGE_STRICT), rows[hi], _get(opts, "columns") or {})
        mp = applied["map"]
        for n_ in applied["notes"]:
            issues.append({"level": "warn", "message": n_})
        start_row = hi + 1

    def cell(row, f):
        return clean(_at(row, mp[f])) if mp.get(f) is not None else ""

    judges, taken, seen = [], {}, {}
    for r in range(start_row, len(rows)):
        row = rows[r]
        if is_blank_row(row):
            continue
        line = parsed["lines"][r]
        name = cell(row, "name")
        if not name:
            issues.append({"level": "error", "line": line, "message": "Row " + js_str(line) + " has no judge name, so it was left out."})
            continue
        pk = person_key(name)
        if seen.get(pk):
            issues.append({"level": "info", "line": line, "message": name + " is listed twice; kept the first entry (row " + js_str(seen[pk]) + ")."})
            continue
        seen[pk] = line
        role_text = cell(row, "role")
        rk = key(role_text)
        chair = (mp.get("role") is not None and role_text != "" and (yesish(role_text) or bool(_CHAIR_WORD_RE.search(rk)))
                 and not _NO_RE.fullmatch(rk) and not _NOT_CHAIR_RE.search(rk))
        win = parse_window(cell(row, "availability"))
        frm, until, ok = win["from"], win["until"], win["ok"]
        if cell(row, "from"):
            a = parse_clock(cell(row, "from"))
            if a is not None:
                frm = max(frm, a)
            else:
                ok = False
        if cell(row, "until"):
            b = parse_clock(cell(row, "until"))
            if b is not None:
                until = min(until, b)
            else:
                ok = False
        if not ok:
            issues.append({"level": "warn", "line": line, "message": "Could not read when " + name + ' is available ("' + clean(" ".join(x for x in (cell(row, "availability"), cell(row, "from"), cell(row, "until")) if x)) + '"), so they are treated as free all day.'})
        max_s = js_parse_int(cell(row, "maxSessions"))
        avail_parts = [cell(row, "availability"), cell(row, "from") and ("from " + cell(row, "from")), cell(row, "until") and ("until " + cell(row, "until"))]
        judges.append({
            "id": slugify(person_key(name) or name, "j-", taken), "name": name, "organisation": cell(row, "organisation"),
            "email": _first_email(cell(row, "email")).lower(), "chair": bool(chair),
            "from": frm, "until": until, "availabilityText": clean(", ".join(x for x in avail_parts if x)),
            "conflictsText": cell(row, "conflicts"), "maxSessions": max_s if max_s > 0 else 99, "notes": cell(row, "notes"), "line": line,
        })
    if not judges:
        issues.append({"level": "error", "message": "No judges found."})
    if judges and not any(j["chair"] for j in judges):
        issues.append({"level": "info", "message": 'Nobody is marked as able to chair a panel, so panels are built without a named chair. Add a "Role" column with "chair" to mark them.'})
    judge_headers = [clean(h) for h in rows[hi]] if hi >= 0 else []
    return {"judges": judges, "issues": issues, "columns": mp, "headers": judge_headers}


# ----------------------------------------------------------------------
# Conflicts of interest
# ----------------------------------------------------------------------
WEBMAIL = ["gmail.com", "googlemail.com", "outlook.com", "hotmail.com", "hotmail.co.uk", "live.com", "live.co.uk", "yahoo.com", "yahoo.co.uk", "icloud.com", "me.com", "mac.com", "proton.me", "protonmail.com", "aol.com", "msn.com", "btinternet.com", "sky.com", "mail.com", "gmx.com", "gmx.co.uk", "qq.com", "163.com", "example.com", "example.org"]
TWO_LEVEL = ["ac.uk", "co.uk", "org.uk", "gov.uk", "nhs.uk", "edu.au", "com.au", "ac.nz", "co.nz", "com.sg", "edu.sg", "edu.hk", "com.hk", "ac.jp", "co.jp", "edu.cn", "com.cn"]
_DOMAIN_RE = _re(r"@([a-z0-9.-]+)\Z", re.I)
_CONFLICT_SPLIT_RE = re.compile(r"[;,\n/|]| and ")
_NONE_TOKEN_RE = _re(r"(none|n/a|na|no|nil|nothing|-)", re.I)


def email_domain(e):
    m = _DOMAIN_RE.search(clean(e).lower())
    if not m:
        return ""
    parts = m.group(1).split(".")
    last2 = ".".join(parts[-2:])
    dom = ".".join(parts[-3:]) if last2 in TWO_LEVEL else last2
    return "" if (dom in WEBMAIL or m.group(1) in WEBMAIL) else dom


def same_org(a, b):
    x, y = key(a), key(b)
    if not x or not y:
        return False
    if x == y:
        return True
    short = x if len(x) <= len(y) else y
    long_ = y if len(x) <= len(y) else x
    return len(short) >= 6 and (" " + short + " ") in (" " + long_ + " ")


def find_conflicts(teams, judges, opts=None):
    opts = opts if js_truthy(opts) else {}
    manual = js_or(_get(opts, "manual"), {"add": [], "dismiss": []})
    same_inst = _get(opts, "sameInstitution") is not False
    out, order, issues = {}, [], []

    def add(j, t, reason, source):
        k = j["id"] + "|" + t["id"]
        if k not in out:
            out[k] = {"judgeId": j["id"], "teamId": t["id"], "reasons": [], "sources": [], "dismissed": False}
            order.append(k)
        if reason not in out[k]["reasons"]:
            out[k]["reasons"].append(reason)
            out[k]["sources"].append(source)

    team_keys = [team_key(t["name"]) for t in teams]
    for j in judges:
        jd = email_domain(j["email"])
        jp = person_key(j["name"])
        # declared connections
        raw = _to_string(js_or(j.get("conflictsText"), ""))
        tokens = [x for x in (clean(y) for y in _CONFLICT_SPLIT_RE.split(raw)) if x and not _NONE_TOKEN_RE.fullmatch(x)]
        for tok in tokens:
            tk, kk, pk = team_key(tok), key(tok), person_key(tok)
            padded = " " + kk + " "
            hit = False
            for ti, t in enumerate(teams):
                tn = team_keys[ti]
                if tn and (tk == tn or (len(tn) >= 4 and (" " + tn + " ") in padded)):
                    add(j, t, "Declared a connection with " + t["name"] + ' ("' + tok + '")', "declared")
                    hit = True
                elif t["institution"] and same_org(tok, t["institution"]):
                    add(j, t, "Declared a connection with " + t["institution"] + ' ("' + tok + '")', "declared")
                    hit = True
                elif any((lambda mk: mk and (mk == pk or (len(mk) >= 6 and (" " + mk + " ") in padded)))(person_key(m["name"])) for m in t["members"]):
                    add(j, t, "Declared a connection with a member of " + t["name"] + ' ("' + tok + '")', "declared")
                    hit = True
            if not hit:
                issues.append({"level": "info", "message": j["name"] + ' declared "' + tok + '", which does not match any team, institution or team member.'})
        for t in teams:
            if same_inst and j["organisation"] and t["institution"] and same_org(j["organisation"], t["institution"]):
                add(j, t, "Works or studies at " + t["institution"], "institution")
            if jd:
                td = [email_domain(m["email"]) for m in t["members"]] + [email_domain(t["email"])]
                if jd in td and same_inst:
                    add(j, t, "Shares the email domain " + jd + " with a member", "email")
            if any((jp and person_key(m["name"]) == jp) or (j["email"] and m["email"] and m["email"] == j["email"]) for m in t["members"]):
                add(j, t, "Is listed as a member of the team", "person")
    for a in (js_or(_get(manual, "add"), [])):
        j = next((x for x in judges if x["id"] == _get(a, "judgeId")), None)
        t = next((x for x in teams if x["id"] == _get(a, "teamId")), None)
        if j and t:
            add(j, t, js_or(clean(_get(a, "reason")), "Added by hand"), "manual")
    dismiss = set(_to_string(k) for k in js_or(_get(manual, "dismiss"), []))
    lst = []
    for k in order:
        c = out[k]
        c["dismissed"] = k in dismiss and "manual" not in c["sources"]
        lst.append(c)
    return {"conflicts": lst, "issues": issues}


def conflict_matrix(teams, judges, conflicts):
    ti = {t["id"]: i for i, t in enumerate(teams)}
    ji = {j["id"]: i for i, j in enumerate(judges)}
    m = [[0] * len(teams) for _ in judges]
    for c in conflicts:
        if js_truthy(c.get("dismissed")):
            continue
        if ji.get(c["judgeId"]) is not None and ti.get(c["teamId"]) is not None:
            m[ji[c["judgeId"]]][ti[c["teamId"]]] = 1
    return m


# ----------------------------------------------------------------------
# Seeded random numbers (mulberry32): identical in JavaScript and Python
# ----------------------------------------------------------------------
def make_rng(seed):
    state = [to_uint32(seed)]

    def rng():
        a = (state[0] + 0x6D2B79F5) & _M32
        state[0] = a
        t = a
        t = ((t ^ (t >> 15)) * (t | 1)) & _M32
        t = t ^ ((t + (((t ^ (t >> 7)) * (t | 61)) & _M32)) & _M32)
        return (t ^ (t >> 14)) & _M32
    return rng


def rand_int(rng, n):
    return (rng() * n) >> 32


def shuffle(rng, arr):
    a = list(arr)
    for i in range(len(a) - 1, 0, -1):
        j = (rng() * (i + 1)) >> 32
        a[i], a[j] = a[j], a[i]
    return a


# ----------------------------------------------------------------------
# Timing of the heats and the final
# ----------------------------------------------------------------------
def heat_timing(format, n_slots):
    h = format["heats"]
    length = h["present"] + h["questions"] + h["changeover"]
    slots, breaks = [], []
    t = h["start"]
    for k in range(n_slots):
        slots.append({"index": k, "start": t, "presentEnd": t + h["present"], "end": t + h["present"] + h["questions"], "next": t + length})
        t += length
        for b in h["breaks"]:
            if b["afterSlot"] == k + 1 and k + 1 < n_slots and b["minutes"] > 0:
                breaks.append({"label": b["label"], "start": t, "end": t + b["minutes"], "afterSlot": b["afterSlot"]})
                t += b["minutes"]
    cuts = []
    if h["rotate"] == "breaks":
        cuts = [b["afterSlot"] for b in breaks]
    elif h["rotate"] == "every":
        every = max(1, js_floor(js_or(js_num(h["rotateEvery"]), 1)))
        c = every
        while c < n_slots:
            cuts.append(c)
            c += every
    sessions = []
    start_k = 0
    for cut in cuts + [n_slots]:
        if cut <= start_k or cut > n_slots:
            continue
        ks = list(range(start_k, cut))
        sessions.append({"index": len(sessions), "slots": ks, "start": slots[ks[0]]["start"], "end": slots[ks[-1]]["next"]})
        start_k = cut
    if not sessions and n_slots:
        sessions.append({"index": 0, "slots": [s["index"] for s in slots], "start": slots[0]["start"], "end": slots[n_slots - 1]["next"]})
    return {"slots": slots, "breaks": breaks, "sessions": sessions, "end": slots[n_slots - 1]["next"] if n_slots else h["start"]}


def final_timing(format, n_finalists, heats_end):
    f = format["final"]
    length = f["present"] + f["questions"] + f["changeover"]
    start = heats_end + f["gap"]
    slots = []
    for k in range(n_finalists):
        s = start + k * length
        slots.append({"index": k, "start": s, "presentEnd": s + f["present"], "end": s + f["present"] + f["questions"], "next": s + length})
    return {"slots": slots, "start": start, "end": start + n_finalists * length}


# ----------------------------------------------------------------------
# The draw: teams into rooms and slots, judges onto panels
# ----------------------------------------------------------------------
W = {"hard": 1000000, "seat": 100000, "link": 20000, "chair": 5000, "bal": 3000, "org": 400, "gap": 200, "inst": 60, "load": 30}


# A draw repaired on the day keeps its own rooms and slots, even if fewer teams are left.
def draw_shape(draw, teams, format):
    if (not js_truthy(draw) or not js_truthy(_get(draw, "shapeLocked")) or not js_truthy(_get(draw, "cells"))
            or not len(draw["cells"]) or not len(draw["cells"][0])):
        return None
    n_rooms, n_slots = len(draw["cells"]), len(draw["cells"][0])
    if n_rooms > len(format["rooms"]) or n_rooms * n_slots < len(teams):
        return None
    return {"nRooms": n_rooms, "nSlots": n_slots}


def draw_context(teams, judges, conflicts, format, shape=None):
    n_rooms = shape["nRooms"] if shape else max(1, min(len(format["rooms"]), len(teams) or 1))
    n_slots = shape["nSlots"] if shape else max(1, -(-len(teams) // n_rooms))
    timing = heat_timing(format, n_slots)
    inst_ids, org_ids = {}, {}

    def ident(ids, s):
        k = key(s)
        if not k:
            return -1
        if k not in ids:
            ids[k] = len(ids)
        return ids[k]
    inst = [ident(inst_ids, t["institution"]) for t in teams]
    org = [ident(org_ids, j["organisation"]) for j in judges]
    avail_session = [[1 if (j["from"] <= s["start"] and j["until"] >= s["end"]) else 0 for s in timing["sessions"]] for j in judges]
    avail_slot = [[1 if (t["earliest"] <= s["start"] and t["latest"] >= s["end"]) else 0 for s in timing["slots"]] for t in teams]
    return {
        "teams": teams, "judges": judges, "format": format, "nRooms": n_rooms, "nSlots": n_slots, "nSessions": len(timing["sessions"]),
        "P": format["panelSize"], "timing": timing, "inst": inst, "org": org, "chair": [1 if j["chair"] else 0 for j in judges],
        "anyChair": any(j["chair"] for j in judges), "conflict": conflict_matrix(teams, judges, conflicts),
        "availSession": avail_session, "availSlot": avail_slot, "maxSessions": [j["maxSessions"] for j in judges],
        "sessionSlots": [s["slots"] for s in timing["sessions"]],
    }


def _penalty_fn(ctx):
    # penalty() with everything it reads bound to locals, for the search loop
    nT, nJ = len(ctx["teams"]), len(ctx["judges"])
    n_sessions, n_rooms, n_slots = ctx["nSessions"], ctx["nRooms"], ctx["nSlots"]
    avail_session, avail_slot = ctx["availSession"], ctx["availSlot"]
    chair_of, conflict, org_of, inst_of = ctx["chair"], ctx["conflict"], ctx["org"], ctx["inst"]
    max_sessions, session_slots, any_chair = ctx["maxSessions"], ctx["sessionSlots"], ctx["anyChair"]
    wh, ws, wl, wc, wb, wo, wg, wi, wd = (W["hard"], W["seat"], W["link"], W["chair"], W["bal"], W["org"], W["gap"], W["inst"], W["load"])
    rooms_range, slots_range, judges_range = range(n_rooms), range(n_slots), range(nJ)

    def pen(st):
        cells, panels = st["cells"], st["panels"]
        hard = seat = chair = org = inst = link = load = bal = gap = 0
        loads = [0] * nJ
        for s in range(n_sessions):
            seen = [0] * nJ
            ks = session_slots[s]
            for r in rooms_range:
                panel = panels[r][s]
                row = cells[r]
                has_chair = False
                filled = 0
                # a room with no teams in this session needs no panel then
                busy = False
                for k in ks:
                    if row[k] >= 0:
                        busy = True
                        break
                n_panel = len(panel)
                for i in range(n_panel):
                    j = panel[i]
                    if j < 0:
                        if busy:
                            seat += 1
                        continue
                    filled += 1
                    seen[j] += 1
                    loads[j] += 1
                    if not avail_session[j][s]:
                        hard += 1
                    if chair_of[j]:
                        has_chair = True
                    cj = conflict[j]
                    for k in ks:
                        t = row[k]
                        if t >= 0 and cj[t]:
                            hard += 1
                    oj = org_of[j]
                    if oj >= 0:
                        for i2 in range(i + 1, n_panel):
                            j2 = panel[i2]
                            if j2 >= 0 and org_of[j2] == oj:
                                org += 1
                if any_chair and busy and filled > 0 and not has_chair:
                    chair += 1
            for j in judges_range:
                if seen[j] > 1:
                    hard += seen[j] - 1
        for j in judges_range:
            lj = loads[j]
            if lj > max_sessions[j]:
                hard += lj - max_sessions[j]
            load += lj * lj
        min_f, max_f = 1e9, -1
        for r in rooms_range:
            row = cells[r]
            count = empty_seen = 0
            for k in slots_range:
                t = row[k]
                if t < 0:
                    empty_seen += 1
                    continue
                count += 1
                gap += empty_seen
                empty_seen = 0
                if not avail_slot[t][k]:
                    hard += 1
                it = inst_of[t]
                if it >= 0:
                    for k2 in range(k + 1, n_slots):
                        t2 = row[k2]
                        if t2 >= 0 and inst_of[t2] == it:
                            inst += 1
            if count < min_f:
                min_f = count
            if count > max_f:
                max_f = count
        if max_f - min_f > 1:
            bal = max_f - min_f - 1
        if n_sessions > 1:
            parent = list(range(nT + nJ))

            def find(x):
                while parent[x] != x:
                    parent[x] = parent[parent[x]]
                    x = parent[x]
                return x
            for s in range(n_sessions):
                ks = session_slots[s]
                for r in rooms_range:
                    row = cells[r]
                    for jj in panels[r][s]:
                        if jj < 0:
                            continue
                        for k in ks:
                            t = row[k]
                            if t >= 0:
                                a, b = find(t), find(nT + jj)
                                if a != b:
                                    parent[a] = b
            roots, comps = set(), 0
            for r in rooms_range:
                row = cells[r]
                for k in slots_range:
                    t = row[k]
                    if t >= 0:
                        rt = find(t)
                        if rt not in roots:
                            roots.add(rt)
                            comps += 1
            if comps > 1:
                link = comps - 1
        return hard * wh + seat * ws + link * wl + chair * wc + bal * wb + org * wo + gap * wg + inst * wi + load * wd
    return pen


def penalty(st, ctx):
    return _penalty_fn(ctx)(st)


def clone_state(st):
    return {"cells": [r[:] for r in st["cells"]], "panels": [[p[:] for p in rp] for rp in st["panels"]]}


def _is_pinned_cell(pins, r, k):
    return (r, k) in pins["cellSet"]


def _is_pinned_seat(pins, r, s, i):
    return (r, s, i) in pins["seatSet"]


def initial_state(ctx, rng, pins):
    nT, nJ = len(ctx["teams"]), len(ctx["judges"])
    n_rooms, n_slots, n_sessions, P = ctx["nRooms"], ctx["nSlots"], ctx["nSessions"], ctx["P"]
    cells = [[-1] * n_slots for _ in range(n_rooms)]
    panels = [[[-1] * P for _ in range(n_sessions)] for _ in range(n_rooms)]
    placed = [False] * nT
    for pc in pins["cells"]:
        cells[pc["room"]][pc["slot"]] = pc["team"]
        placed[pc["team"]] = True
    # Deal teams so that each institution's teams spread across rooms.
    order = shuffle(rng, list(range(nT)))
    inst = ctx["inst"]
    inst_size = {}
    for x in inst:
        if x >= 0:
            inst_size[x] = inst_size.get(x, 0) + 1
    pos = {t: idx for idx, t in enumerate(order)}

    def cmp(a, b):
        ia, ib = inst[a], inst[b]
        sa = inst_size[ia] if ia >= 0 else 0
        sb = inst_size[ib] if ib >= 0 else 0
        if sa != sb:
            return sb - sa
        if ia != ib:
            return ia - ib
        return pos[a] - pos[b]
    order = sorted(order, key=functools.cmp_to_key(cmp))
    seq = []
    lap = 0
    while len(seq) < n_rooms * n_slots:
        for r in range(n_rooms):
            seq.append(r if lap % 2 == 0 else n_rooms - 1 - r)
        lap += 1
    si = 0
    for t in order:
        if placed[t]:
            continue
        while si < len(seq):
            room = seq[si]
            si += 1
            free = -1
            for k in range(n_slots):
                if cells[room][k] < 0 and not _is_pinned_cell(pins, room, k):
                    free = k
                    break
            if free >= 0:
                cells[room][free] = t
                placed[t] = True
                break
    # Seats: pins first, then greedy by load, chairs in the first seat.
    for ps in pins["seats"]:
        panels[ps["room"]][ps["session"]][ps["seat"]] = ps["judge"]
    judge_order = shuffle(rng, list(range(nJ)))
    loads = [0] * nJ
    for s in range(n_sessions):
        for r in range(n_rooms):
            for j in panels[r][s]:
                if j >= 0:
                    loads[j] += 1
    avail_session, max_sessions, conflict = ctx["availSession"], ctx["maxSessions"], ctx["conflict"]
    chair_of, org_of, any_chair = ctx["chair"], ctx["org"], ctx["anyChair"]
    for s in range(n_sessions):
        busy = [False] * nJ
        for r in range(n_rooms):
            for j in panels[r][s]:
                if j >= 0:
                    busy[j] = True
        for i in range(P):
            for r in range(n_rooms):
                if panels[r][s][i] >= 0 or _is_pinned_seat(pins, r, s, i):
                    continue
                best, best_score = -1, 1e18
                for j in judge_order:
                    if busy[j] or not avail_session[j][s] or loads[j] >= max_sessions[j]:
                        continue
                    bad = 0
                    for kk in ctx["sessionSlots"][s]:
                        t = cells[r][kk]
                        if t >= 0 and conflict[j][t]:
                            bad += 1
                    if bad:
                        continue
                    sc = loads[j] * 100
                    if i == 0 and any_chair and not chair_of[j]:
                        sc += 1000
                    if i > 0 and chair_of[j]:
                        sc += 10
                    for o in panels[r][s]:
                        if o >= 0 and org_of[o] >= 0 and org_of[o] == org_of[j]:
                            sc += 400
                    if sc < best_score:
                        best_score, best = sc, j
                if best >= 0:
                    panels[r][s][i] = best
                    busy[best] = True
                    loads[best] += 1
    return {"cells": cells, "panels": panels}


def resolve_pins(pins_in, ctx):
    ti = {t["id"]: i for i, t in enumerate(ctx["teams"])}
    ji = {j["id"]: i for i, j in enumerate(ctx["judges"])}
    pins = {"cells": [], "seats": [], "cellSet": set(), "seatSet": set()}
    used_t = set()
    for p in js_or(_get(pins_in, "cells"), []):
        if (ti.get(p.get("teamId")) is None or p["room"] < 0 or p["room"] >= ctx["nRooms"]
                or p["slot"] < 0 or p["slot"] >= ctx["nSlots"]):
            continue
        if p["teamId"] in used_t or (p["room"], p["slot"]) in pins["cellSet"]:
            continue
        used_t.add(p["teamId"])
        pins["cells"].append({"room": p["room"], "slot": p["slot"], "team": ti[p["teamId"]]})
        pins["cellSet"].add((p["room"], p["slot"]))
    used_js = set()
    for p in js_or(_get(pins_in, "seats"), []):
        if (ji.get(p.get("judgeId")) is None or p["room"] < 0 or p["room"] >= ctx["nRooms"] or p["session"] < 0
                or p["session"] >= ctx["nSessions"] or p["seat"] < 0 or p["seat"] >= ctx["P"]):
            continue
        if (p["judgeId"], p["session"]) in used_js or (p["room"], p["session"], p["seat"]) in pins["seatSet"]:
            continue
        used_js.add((p["judgeId"], p["session"]))
        pins["seats"].append({"room": p["room"], "session": p["session"], "seat": p["seat"], "judge": ji[p["judgeId"]]})
        pins["seatSet"].add((p["room"], p["session"], p["seat"]))
    return pins


def search_draw(ctx, seed, pins_in):
    rng = make_rng(seed)
    pins = resolve_pins(pins_in, ctx)
    st = initial_state(ctx, rng, pins)
    pen = _penalty_fn(ctx)
    cur = pen(st)
    best, best_state = cur, clone_state(st)
    n_rooms, n_slots, n_sessions, P = ctx["nRooms"], ctx["nSlots"], ctx["nSessions"], ctx["P"]
    cell_set, seat_set = pins["cellSet"], pins["seatSet"]
    free_cells = [(r, k) for r in range(n_rooms) for k in range(n_slots) if (r, k) not in cell_set]
    free_seats = [(r, s, i) for r in range(n_rooms) for s in range(n_sessions) for i in range(P) if (r, s, i) not in seat_set]
    nJ = len(ctx["judges"])
    max_iter = min(20000, 4000 + 150 * (len(ctx["teams"]) + nJ))
    patience = 3000
    since = it = 0
    cells, panels = st["cells"], st["panels"]
    nfc, nfs = len(free_cells), len(free_seats)
    while it < max_iter and since < patience:
        x = (rng() * 3) >> 32
        moved = False
        if (x == 0 or not nfs or not nJ) and nfc >= 2:
            a = free_cells[(rng() * nfc) >> 32]
            b = free_cells[(rng() * nfc) >> 32]
            ta, tb = cells[a[0]][a[1]], cells[b[0]][b[1]]
            if not (a[0] == b[0] and a[1] == b[1]) and not (ta < 0 and tb < 0):
                cells[a[0]][a[1]] = tb
                cells[b[0]][b[1]] = ta
                p1 = pen(st)
                if p1 <= cur:
                    cur, moved = p1, True
                else:
                    cells[a[0]][a[1]] = ta
                    cells[b[0]][b[1]] = tb
        elif nfs and nJ:
            q = free_seats[(rng() * nfs) >> 32]
            j_new = ((rng() * (nJ + 1)) >> 32) - 1
            rr, ss, ii = q
            old = panels[rr][ss][ii]
            if j_new != old:
                at = None
                if j_new >= 0:
                    for r2 in range(n_rooms):
                        p = panels[r2][ss]
                        for i2 in range(P):
                            if p[i2] == j_new:
                                at = (r2, i2)
                                break
                        if at:
                            break
                if not (at and (at[0], ss, at[1]) in seat_set):
                    panels[rr][ss][ii] = j_new
                    if at:
                        panels[at[0]][ss][at[1]] = old
                    p2 = pen(st)
                    if p2 <= cur:
                        cur, moved = p2, True
                    else:
                        panels[rr][ss][ii] = old
                        if at:
                            panels[at[0]][ss][at[1]] = j_new
        if moved and cur < best:
            best, best_state, since = cur, clone_state(st), 0
        else:
            since += 1
        it += 1
    return {"state": best_state, "penalty": best, "iterations": it}


def state_to_draw(st, ctx):
    teams, judges = ctx["teams"], ctx["judges"]
    return {
        "cells": [[teams[t]["id"] if t >= 0 else None for t in row] for row in st["cells"]],
        "panels": [[[judges[j]["id"] if j >= 0 else None for j in p] for p in rp] for rp in st["panels"]],
    }


def draw_to_state(draw, ctx):
    ti = {t["id"]: i for i, t in enumerate(ctx["teams"])}
    ji = {j["id"]: i for i, j in enumerate(ctx["judges"])}
    cells, panels = [], []
    dc, dp = draw["cells"], draw["panels"]
    for r in range(ctx["nRooms"]):
        row = []
        cr = _at(dc, r)
        for k in range(ctx["nSlots"]):
            id_ = _at(cr, k) if js_truthy(cr) else None
            row.append(ti[id_] if id_ is not None and ti.get(id_) is not None else -1)
        cells.append(row)
        ps = []
        pr = _at(dp, r)
        for s in range(ctx["nSessions"]):
            p = []
            ps_r = _at(pr, s) if js_truthy(pr) else None
            for i in range(ctx["P"]):
                jid = _at(ps_r, i) if js_truthy(ps_r) else None
                p.append(ji[jid] if jid is not None and ji.get(jid) is not None else -1)
            ps.append(p)
        panels.append(ps)
    return {"cells": cells, "panels": panels}


# Does a stored draw still fit the teams, judges and format?
def draw_fits(draw, ctx):
    if not js_truthy(draw) or not js_truthy(_get(draw, "cells")) or not js_truthy(_get(draw, "panels")):
        return False
    cells, panels = draw["cells"], draw["panels"]
    if len(cells) != ctx["nRooms"] or len(panels) != ctx["nRooms"]:
        return False
    if any(len(r) != ctx["nSlots"] for r in cells):
        return False
    if any(len(r) != ctx["nSessions"] or any(len(p) != ctx["P"] for p in r) for r in panels):
        return False
    ids = {t["id"]: 0 for t in ctx["teams"]}
    ok = True
    for r in cells:
        for id_ in r:
            if id_ is None:
                continue
            if ids.get(id_) is None:
                ok = False
            else:
                ids[id_] += 1
    return ok and all(v == 1 for v in ids.values())


def make_draw(teams, judges, conflicts, format, opts=None):
    opts = opts if js_truthy(opts) else {}
    ctx = draw_context(teams, judges, conflicts, format, js_or(opts.get("shape"), None))
    if not teams:
        return {"cells": [], "panels": [], "seed": format["seed"], "penalty": 0, "iterations": 0, "pins": {"cells": [], "seats": []}}
    seed = opts["seed"] if opts.get("seed") is not None else format["seed"]
    res = search_draw(ctx, seed, opts.get("pins"))
    d = state_to_draw(res["state"], ctx)
    d["seed"] = seed
    d["penalty"] = res["penalty"]
    d["iterations"] = res["iterations"]
    d["pins"] = js_or(opts.get("pins"), {"cells": [], "seats": []})
    if js_truthy(opts.get("shape")):
        d["shapeLocked"] = True
    return d


# Everything a person needs to know about a draw, in words.
def describe_draw(draw, teams, judges, conflicts, format):
    ctx = draw_context(teams, judges, conflicts, format, draw_shape(draw, teams, format))
    problems = []
    stats = {"conflicts": 0, "unavailable": 0, "doubleBooked": 0, "emptySeats": 0, "noChair": 0, "sameOrg": 0, "sameInst": 0, "components": 0, "judgesUsed": 0, "moving": 0}
    if not teams:
        return {"problems": [{"level": "error", "kind": "empty", "message": "Load the teams first."}], "stats": stats, "ctx": ctx, "penalty": 0, "stale": True}
    if not draw_fits(draw, ctx):
        return {"problems": [{"level": "error", "kind": "stale", "message": "The teams, rooms or timings have changed since this draw was made. Make a new draw."}], "stats": stats, "ctx": ctx, "penalty": 0, "stale": True}
    st = draw_to_state(draw, ctx)
    tm = ctx["timing"]
    rooms = format["rooms"]
    loads = [0] * len(judges)
    rooms_of = [{} for _ in judges]
    for s in range(ctx["nSessions"]):
        seen = [[] for _ in judges]
        sess = tm["sessions"][s]
        label = (" in session " + str(s + 1) + " (" + fmt_clock(sess["start"]) + " to " + fmt_clock(sess["end"]) + ")") if ctx["nSessions"] > 1 else ""
        # free: available then, and not already at their session limit elsewhere
        free = 0
        for ji in range(len(judges)):
            if not ctx["availSession"][ji][s]:
                continue
            elsewhere = 0
            for s2 in range(ctx["nSessions"]):
                if s2 != s:
                    for r3 in range(ctx["nRooms"]):
                        if ji in st["panels"][r3][s2]:
                            elsewhere += 1
            if elsewhere < ctx["maxSessions"][ji]:
                free += 1
        empty = 0
        active_rooms = 0
        for r in range(ctx["nRooms"]):
            panel = st["panels"][r][s]
            filled = [j for j in panel if j >= 0]
            if any(st["cells"][r][k] >= 0 for k in sess["slots"]):
                active_rooms += 1
                empty += len(panel) - len(filled)
            for j in filled:
                seen[j].append(r)
                loads[j] += 1
                rooms_of[j][r] = True
                J = judges[j]
                if not ctx["availSession"][j][s]:
                    stats["unavailable"] += 1
                    problems.append({"level": "error", "kind": "unavailable", "message": J["name"] + " is on the " + rooms[r] + " panel" + label + " but " + (J["dayChange"] if js_truthy(J.get("dayChange")) else "is only " + free_text(J["from"], J["until"])) + "."})
                for k in sess["slots"]:
                    t = st["cells"][r][k]
                    if t >= 0 and ctx["conflict"][j][t]:
                        stats["conflicts"] += 1
                        problems.append({"level": "error", "kind": "conflict", "message": J["name"] + " is on the " + rooms[r] + " panel that hears " + teams[t]["name"] + " at " + fmt_clock(tm["slots"][k]["start"]) + ", despite a conflict of interest. Swap them with another judge or recuse them for that team."})
            if ctx["anyChair"] and filled and not any(ctx["chair"][j] for j in filled):
                stats["noChair"] += 1
                problems.append({"level": "warn", "kind": "chair", "message": "The " + rooms[r] + " panel" + label + " has nobody marked as able to chair."})
            for a in range(len(filled)):
                for b in range(a + 1, len(filled)):
                    if ctx["org"][filled[a]] >= 0 and ctx["org"][filled[a]] == ctx["org"][filled[b]]:
                        stats["sameOrg"] += 1
                        problems.append({"level": "info", "kind": "org", "message": judges[filled[a]]["name"] + " and " + judges[filled[b]]["name"] + " (both " + judges[filled[a]]["organisation"] + ") sit on the same " + rooms[r] + " panel" + label + "."})
        for j, rs in enumerate(seen):
            if len(rs) > 1:
                stats["doubleBooked"] += 1
                problems.append({"level": "error", "kind": "double", "message": judges[j]["name"] + " is on " + str(len(rs)) + " panels at once" + label + "."})
        if empty:
            stats["emptySeats"] += empty
            need = active_rooms * ctx["P"]
            problems.append({"level": "error" if free < need else "warn", "kind": "seats", "message": plural(empty, "panel seat") + " left empty" + label + ": " + plural(need, "seat") + " to fill and " + plural(free, "judge") + " free then" + (", but conflicts of interest rule some of them out" if free >= need else "") + ". Add judges, shrink the panels or use fewer rooms."})
    for j, J in enumerate(judges):
        if loads[j] > ctx["maxSessions"][j]:
            problems.append({"level": "error", "kind": "max", "message": J["name"] + " sits " + plural(loads[j], "session") + " but asked for at most " + _to_string(ctx["maxSessions"][j]) + "."})
        if loads[j]:
            stats["judgesUsed"] += 1
        if len(rooms_of[j]) > 1:
            stats["moving"] += 1
    for r2 in range(ctx["nRooms"]):
        for k in range(ctx["nSlots"]):
            t = st["cells"][r2][k]
            if t < 0:
                continue
            if not ctx["availSlot"][t][k]:
                stats["unavailable"] += 1
                problems.append({"level": "error", "kind": "team-time", "message": teams[t]["name"] + " presents at " + fmt_clock(tm["slots"][k]["start"]) + " but is only " + free_text(teams[t]["earliest"], teams[t]["latest"]) + "."})
            for k2 in range(k + 1, ctx["nSlots"]):
                t2 = st["cells"][r2][k2]
                if t2 >= 0 and ctx["inst"][t] >= 0 and ctx["inst"][t] == ctx["inst"][t2]:
                    stats["sameInst"] += 1
    comp = linkage(st, ctx)
    stats["components"] = comp["count"]
    if ctx["nSessions"] <= 1 and ctx["nRooms"] > 1:
        problems.append({"level": "warn", "kind": "link", "message": 'Each panel stays in one room all day, so the results cannot tell a tough panel from a strong room. Add a break and let panels change rooms at it (in the draw settings, \u201cPanels change rooms: at each break\u201d) so the scores can be compared fairly across rooms.'})
    elif comp["count"] > 1:
        groups = "; ".join(" and ".join(rooms[r] for r in g) for g in comp["groups"])
        problems.append({"level": "warn", "kind": "link", "message": "The rooms split into " + str(comp["count"]) + " groups that never share a judge (" + groups + "), so judges\u2019 tendencies cannot be compared across them. Move one judge between groups at the break."})
    elif ctx["nRooms"] > 1:
        problems.append({"level": "ok", "kind": "link", "message": "Every room is linked to every other through judges who change rooms (" + plural(stats["moving"], "judge") + " move), so tough and lenient judges can be allowed for across the whole competition."})
    span = tm["end"] - tm["slots"][0]["start"]
    if tm["end"] > 1440:
        problems.append({"level": "error", "kind": "too-long", "message": "The heats would run for " + plural(js_round(span / 60), "hour") + " and past midnight: " + plural(ctx["nSlots"], "slot") + " in each of " + plural(ctx["nRooms"], "room") + ". Add rooms, shorten the slots or split the heats across two days."})
    elif tm["end"] > 1320:
        problems.append({"level": "warn", "kind": "too-long", "message": "The heats finish at " + fmt_clock(tm["end"]) + ", late in the evening. Add rooms or shorten the slots if that is too late."})
    if stats["sameInst"]:
        problems.append({"level": "info", "kind": "inst", "message": plural(stats["sameInst"], "pair") + " of teams from the same institution share a room. Unavoidable when one institution sends more teams than there are rooms."})
    if not any(p["level"] == "error" for p in problems):
        problems.insert(0, {"level": "ok", "kind": "clean", "message": "No judge hears a team they have a conflict with, nobody is double-booked and everyone is scheduled inside the times they gave."})
    return {"problems": problems, "stats": stats, "ctx": ctx, "penalty": penalty(st, ctx), "state": st}


def linkage(st, ctx):
    # Rooms are linked when a judge sits in both (in any session).
    parent = list(range(ctx["nRooms"]))

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x
    first_room = {}
    for s in range(ctx["nSessions"]):
        for r in range(ctx["nRooms"]):
            for j in st["panels"][r][s]:
                if j < 0:
                    continue
                if first_room.get(j) is None:
                    first_room[j] = r
                else:
                    a, b = find(first_room[j]), find(r)
                    if a != b:
                        parent[a] = b
    groups, order = {}, []
    for r in range(ctx["nRooms"]):
        if not any(t >= 0 for t in st["cells"][r]):
            continue
        root = find(r)
        if root not in groups:
            groups[root] = []
            order.append(root)
        groups[root].append(r)
    return {"count": len(order), "groups": [groups[g] for g in order]}


# Who sees whom, in plain lists: used by itineraries, score templates and the results.
def heat_schedule(draw, teams, judges, format):
    n_rooms = len(draw["cells"])
    n_slots = len(draw["cells"][0]) if n_rooms else 0
    timing = heat_timing(format, n_slots)
    by_team, by_judge, rows = {}, {}, []
    t_by_id = {t["id"]: t for t in teams}
    j_by_id = {j["id"]: j for j in judges}
    for j in judges:
        by_judge[j["id"]] = []
    panels = draw["panels"]
    for r in range(n_rooms):
        pr = _at(panels, r)
        for k in range(n_slots):
            tid = draw["cells"][r][k]
            s_idx = 0
            for s in timing["sessions"]:
                if k in s["slots"]:
                    s_idx = s["index"]
            raw = (_at(pr, s_idx) if js_truthy(pr) else None) or []
            panel = [x for x in raw if js_truthy(x) and x in j_by_id]
            slot = timing["slots"][k]
            row = {"room": format["rooms"][r], "roomIndex": r, "slot": k, "session": s_idx, "start": slot["start"], "end": slot["end"], "next": slot["next"],
                   "teamId": tid if (js_truthy(tid) and tid in t_by_id) else None, "panel": panel}
            rows.append(row)
            if row["teamId"]:
                by_team[row["teamId"]] = row
        for s in timing["sessions"]:
            panel = (_at(pr, s["index"]) if js_truthy(pr) else None) or []
            for seat, jid in enumerate(panel):
                if not js_truthy(jid) or jid not in by_judge:
                    continue
                by_judge[jid].append({
                    "room": format["rooms"][r], "roomIndex": r, "session": s["index"], "start": s["start"], "end": s["end"],
                    "chair": seat == 0 and j_by_id[jid]["chair"],
                    "teams": [x for x in ({"teamId": draw["cells"][r][k2], "start": timing["slots"][k2]["start"], "end": timing["slots"][k2]["end"]} for k2 in s["slots"]) if js_truthy(x["teamId"]) and x["teamId"] in t_by_id],
                })
    for j in js_keys(by_judge):
        by_judge[j] = sorted(by_judge[j], key=lambda a: a["start"])
    rows.sort(key=lambda a: (a["start"], a["roomIndex"]))
    return {"timing": timing, "rows": rows, "byTeam": by_team, "byJudge": by_judge}


# ----------------------------------------------------------------------
# On the day: withdrawals, judges who cannot come, arrive late or leave early
# ----------------------------------------------------------------------
def _math_max(a, b):
    # Math.max: numbers, and NaN if either is not one
    x, y = js_num(a), js_num(b)
    if x != x or y != y:
        return _NAN
    return x if x >= y else y


def _math_min(a, b):
    x, y = js_num(a), js_num(b)
    if x != x or y != y:
        return _NAN
    return x if x <= y else y


def _js_index(lst, i):
    # lst[i] for a number i, as JavaScript reads an array (None when out of range)
    if not isinstance(lst, list) or not _is_num(i) or not float(i).is_integer() or not 0 <= i < len(lst):
        return None
    return lst[int(i)]


def day_change_text(c):
    if js_truthy(_get(c, "absent")):
        return "cannot come"
    parts = []
    if _get(c, "from") is not None:
        parts.append("arrives at " + fmt_clock(c["from"]))
    if _get(c, "until") is not None:
        parts.append("leaves at " + fmt_clock(c["until"]))
    return " and ".join(parts)


def apply_day_of(teams, judges, day_of):
    day_of = js_or(day_of, {})
    gone = set()
    for w in js_or(_get(day_of, "withdrawn"), []):
        gone.add(_get(w, "teamId"))
    changes_by_id = {}
    for c in js_or(_get(day_of, "judges"), []):
        changes_by_id[_get(c, "judgeId")] = c
    adjusted = []
    for j in judges:
        c = changes_by_id.get(j["id"])
        if not js_truthy(c):
            adjusted.append(j)
            continue
        copy_ = dict(j)
        if js_truthy(_get(c, "absent")):
            copy_["from"] = 1440
            copy_["until"] = 1440
        else:
            if _get(c, "from") is not None:
                copy_["from"] = _math_max(copy_["from"], c["from"])
            if _get(c, "until") is not None:
                copy_["until"] = _math_min(copy_["until"], c["until"])
        copy_["dayChange"] = day_change_text(c)
        adjusted.append(copy_)
    return {"teams": [t for t in teams if t["id"] not in gone], "withdrawn": [t for t in teams if t["id"] in gone], "judges": adjusted}


def _day_of_of(p):
    # p.dayOf = p.dayOf || {withdrawn: [], judges: []}
    if not js_truthy(p.get("dayOf")):
        p["dayOf"] = {"withdrawn": [], "judges": []}
    return p["dayOf"]


# These return a changed copy of the project; the original is left alone.
def withdraw_team(project, team_id):
    p = _json_copy(project)
    day = _day_of_of(p)
    if any(_get(w, "teamId") == team_id for w in day["withdrawn"]):
        return p
    at = {"teamId": team_id, "room": None, "slot": None}
    draw = p.get("draw")
    if js_truthy(draw) and js_truthy(_get(draw, "cells")):
        for r, row in enumerate(draw["cells"]):
            for k, id_ in enumerate(row):
                if id_ == team_id:
                    at["room"], at["slot"] = r, k
                    row[k] = None
        draw["shapeLocked"] = True
        if js_truthy(draw.get("pins")):
            draw["pins"]["cells"] = [x for x in js_or(_get(draw["pins"], "cells"), []) if _get(x, "teamId") != team_id]
    day["withdrawn"].append(at)
    return p


def restore_team(project, team_id):
    p = _json_copy(project)
    day = _day_of_of(p)
    w = next((x for x in day["withdrawn"] if _get(x, "teamId") == team_id), None)
    if w is None:
        return p
    day["withdrawn"] = [x for x in day["withdrawn"] if _get(x, "teamId") != team_id]
    draw = p.get("draw")
    room, slot = _get(w, "room"), _get(w, "slot")
    if js_truthy(draw) and js_truthy(_get(draw, "cells")) and room is not None:
        row = _js_index(draw["cells"], room)
        if js_truthy(row) and isinstance(row, list) and _is_num(slot) and float(slot).is_integer() and 0 <= slot < len(row) and row[int(slot)] is None:
            row[int(slot)] = team_id
    return p


# change: {"absent": True} or {"from": minutes, "until": minutes}, or None to clear
def set_judge_change(project, judge_id, change):
    p = _json_copy(project)
    day = _day_of_of(p)
    day["judges"] = [c for c in day["judges"] if _get(c, "judgeId") != judge_id]
    if js_truthy(change):
        day["judges"].append({"judgeId": judge_id, "absent": js_truthy(_get(change, "absent")),
                              "from": change["from"] if _get(change, "from") is not None else None,
                              "until": change["until"] if _get(change, "until") is not None else None})
    return p


NO_TEAMS_WHY = "there are no teams left to hear in that room then"


def _seat_key(r, s, i):
    return _to_string(r) + "," + _to_string(s) + "," + _to_string(i)


# Mend the draw after changes on the day: keep every team and judge where they are, clear
# the seats judges can no longer fill, and fill the empty seats. Says who needs telling.
def repair_draw(project):
    st = run_all(project)
    f = st["format"]
    old = project.get("draw")

    def early(message):
        out = {"draw": old} if "draw" in project else {}  # an undefined draw is left out of the JSON
        out.update({"changes": [], "moves": [], "tell": [], "problems": [message]})
        return out
    if not js_truthy(old) or not js_truthy(_get(old, "cells")) or not len(old["cells"]) or not js_truthy(old["cells"][0]) or not len(old["cells"][0]):
        return early("There is no draw to repair yet.")
    if not st["teams"]:
        return early("Every team has withdrawn, so there is nothing to draw.")
    n_rooms, n_slots = min(len(old["cells"]), len(f["rooms"])), len(old["cells"][0])
    if n_rooms * n_slots < len(st["teams"]):
        return early("There are more teams than slots in this draw. Make a new draw instead.")
    timing = heat_timing(f, n_slots)
    t_ids, t_by_id, j_by_id = set(), {}, {}
    for t in st["teams"]:
        t_ids.add(t["id"])
        t_by_id[t["id"]] = t
    for t in st["withdrawn"]:
        t_by_id[t["id"]] = t
    for j in st["judges"]:
        j_by_id[j["id"]] = j
    cmap = set(c["judgeId"] + "|" + c["teamId"] for c in st["conflicts"] if not c["dismissed"])
    pins = {"cells": [], "seats": []}
    removed_at = {}
    old_cells, old_panels = old["cells"], old.get("panels")
    for r in range(n_rooms):
        for k in range(n_slots):
            tid = _at(old_cells[r], k)
            if js_truthy(tid) and tid in t_ids:
                pins["cells"].append({"room": r, "slot": k, "teamId": tid})
    sessions = timing["sessions"]

    def old_panel(r, s):
        pr = _at(old_panels, r)
        return (_at(pr, s) if js_truthy(pr) else None) or []
    for r in range(n_rooms):
        for s in range(len(sessions)):
            panel = old_panel(r, s)
            emptied = not any(js_truthy(t3) and t3 in t_ids for t3 in (_at(old_cells[r], kk) for kk in sessions[s]["slots"]))
            for i in range(f["panelSize"]):
                jid = js_or(_at(panel, i), None)
                if not js_truthy(jid):
                    continue
                j, sess = j_by_id.get(jid), sessions[s]
                why = ""
                if emptied:
                    why = NO_TEAMS_WHY
                elif not j:
                    why = "is no longer on the judges list"
                elif not (j["from"] <= sess["start"] and j["until"] >= sess["end"]):
                    why = j["dayChange"] if js_truthy(j.get("dayChange")) else "is not free then"
                elif any(js_truthy(t2) and t2 in t_ids and (jid + "|" + t2) in cmap for t2 in (_at(old_cells[r], kk) for kk in sess["slots"])):
                    why = "has a conflict with a team in this room"
                if why:
                    removed_at[_seat_key(r, s, i)] = {"judgeId": jid, "why": why}
                else:
                    pins["seats"].append({"room": r, "session": s, "seat": i, "judgeId": jid})
    d = make_draw(st["teams"], st["judges"], st["conflicts"], f, {"seed": _get(old, "seed"), "pins": pins, "shape": {"nRooms": n_rooms, "nSlots": n_slots}})
    # a room with nobody left to hear in a session needs no panel then
    for r in range(n_rooms):
        for s in range(len(sessions)):
            if any(js_truthy(d["cells"][r][kk]) for kk in sessions[s]["slots"]):
                continue
            for i in range(f["panelSize"]):
                if not js_truthy(d["panels"][r][s][i]):
                    continue
                k = _seat_key(r, s, i)
                if k not in removed_at:
                    removed_at[k] = {"judgeId": d["panels"][r][s][i], "why": NO_TEAMS_WHY}
                d["panels"][r][s][i] = None
    # keep the organiser's own pins, not the repair's
    user_pins = js_or(_get(old, "pins"), {"cells": [], "seats": []})
    d["pins"] = {"cells": [x for x in js_or(_get(user_pins, "cells"), []) if _get(x, "teamId") in t_ids],
                 "seats": [x for x in js_or(_get(user_pins, "seats"), []) if _seat_key(_get(x, "room"), _get(x, "session"), _get(x, "seat")) not in removed_at]}
    changes, moves = [], []
    for r in range(n_rooms):
        for s in range(len(sessions)):
            for i in range(f["panelSize"]):
                a = js_or(_at(old_panel(r, s), i), None)
                b = js_or(d["panels"][r][s][i], None)
                if a != b:
                    k = _seat_key(r, s, i)
                    changes.append({"room": f["rooms"][r], "roomIndex": r, "session": s, "start": sessions[s]["start"], "end": sessions[s]["end"], "seat": i,
                                    "from": a, "to": b, "why": removed_at[k]["why"] if k in removed_at else ""})
    for r in range(n_rooms):
        for k in range(n_slots):
            ta, tb = js_or(_at(old_cells[r], k), None), js_or(d["cells"][r][k], None)
            if ta != tb and js_truthy(tb):
                moves.append({"teamId": tb, "room": f["rooms"][r], "start": timing["slots"][k]["start"]})
    # who needs telling: one message per judge, every change to them in it
    tell = []
    said, say_order = {}, []

    def say(jid, sentence):
        if jid not in said:
            said[jid] = []
            say_order.append(jid)
        if sentence not in said[jid]:
            said[jid].append(sentence)
    for c in changes:
        if c["to"]:
            names = [t_by_id[t]["name"] for t in (d["cells"][c["roomIndex"]][kk] for kk in sessions[c["session"]]["slots"]) if js_truthy(t)]
            say(c["to"], "Please join the " + c["room"] + " panel from " + fmt_clock(c["start"]) + " to " + fmt_clock(c["end"])
                + ((", in place of " + (j_by_id[c["from"]]["name"] if c["from"] in j_by_id else "another judge")) if c["from"] else "")
                + ". You will hear " + list_text(names) + ".")
        if c["from"] and c["from"] in j_by_id and not js_truthy(j_by_id[c["from"]].get("dayChange")):
            say(c["from"], "You are no longer needed on the " + c["room"] + " panel from " + fmt_clock(c["start"]) + " (" + c["why"] + ").")
        elif c["from"] and c["from"] in j_by_id and js_truthy(j_by_id[c["from"]].get("dayChange")) and j_by_id[c["from"]]["dayChange"] != "cannot come":
            you = re.sub(r" and leaves", " and leave", re.sub(r"^leaves", "leave", re.sub(r"^arrives", "arrive", j_by_id[c["from"]]["dayChange"], count=1), count=1), count=1)
            say(c["from"], "Because you " + you + ", you are no longer on the " + c["room"] + " panel from " + fmt_clock(c["start"]) + " to " + fmt_clock(c["end"]) + ": panels sit for a whole session.")
    # panels left a judge short: tell the judges who remain
    short_done = set()
    for c in changes:
        if c["to"] or not c["why"] or c["why"] == NO_TEAMS_WHY:
            continue
        pk = (c["roomIndex"], c["session"])
        if pk in short_done:
            continue
        short_done.add(pk)
        members = [x for x in d["panels"][c["roomIndex"]][c["session"]] if js_truthy(x)]
        if c["from"] and c["from"] in j_by_id:
            gone = j_by_id[c["from"]]["name"] + " " + (j_by_id[c["from"]].get("dayChange") or "is not available")
        else:
            gone = "A judge cannot sit"
        for jid in members:
            say(jid, gone + " and nobody free could take their place, so the " + c["room"] + " panel from " + fmt_clock(c["start"])
                + " will be " + list_text([j_by_id[m]["name"] for m in members]) + ".")
    for jid in say_order:
        j = j_by_id[jid]
        tell.append({"kind": "judge", "id": jid, "name": j["name"], "email": j["email"],
                     "message": j["name"] + ": a change to your judging for " + f["eventName"] + ". " + " ".join(said[jid])})
    for m in moves:
        t = t_by_id[m["teamId"]]
        tell.append({"kind": "team", "id": m["teamId"], "name": t["name"], "email": t["email"],
                     "message": t["name"] + ": you now present in " + m["room"] + " at " + fmt_clock(m["start"]) + ". Please be outside by " + fmt_clock(m["start"] - 10) + "."})
    st2 = run_all(dict(project, draw=d))
    problems = [x["message"] for x in st2["drawInfo"]["problems"] if x["level"] == "error"] if st2["drawInfo"] else []
    return {"draw": d, "changes": changes, "moves": moves, "tell": tell, "problems": problems}


# ----------------------------------------------------------------------
# The final: drawing lots for the order, choosing a conflict-free panel
# ----------------------------------------------------------------------
def make_final(finalist_ids, teams, judges, conflicts, format, heats_end, opts=None):
    opts = opts if js_truthy(opts) else {}
    seed = (opts["seed"] if opts.get("seed") is not None else format["seed"]) + 7919
    rng = make_rng(to_uint32(seed))
    lots = shuffle(rng, list(finalist_ids))
    timing = final_timing(format, len(lots), heats_end)
    # Lots decide the order, except that a finalist who must leave early (or arrive late) is
    # given a slot inside their times when one is left.
    t_avail = {t["id"]: t for t in teams}
    order, left, time_problems = [], list(lots), []
    for slot in timing["slots"]:
        fits = [i for i in left if i not in t_avail or (t_avail[i]["earliest"] <= slot["start"] and t_avail[i]["latest"] >= slot["end"])]
        if fits:
            pick = fits[0]
            for i in fits:
                if i in t_avail and pick in t_avail and t_avail[i]["latest"] < t_avail[pick]["latest"]:
                    pick = i
        else:
            pick = left[0]
            tp = t_avail.get(pick)
            if tp:
                time_problems.append(tp["name"] + " presents in the final at " + fmt_clock(slot["start"]) + " but is only " + free_text(tp["earliest"], tp["latest"]) + ". Move the final earlier or agree a time with them.")
        order.append(pick)
        left.remove(pick)
    cmap = {}
    for c in conflicts:
        if not js_truthy(c.get("dismissed")):
            cmap[c["judgeId"] + "|" + c["teamId"]] = c
    start, end = timing["start"], timing["end"]
    loads = js_or(opts.get("loads"), {})
    cands = [j for j in judges if j["from"] <= start and j["until"] >= end and js_or(loads.get(j["id"]), 0) < j["maxSessions"]]
    tie = shuffle(rng, [j["id"] for j in cands])
    tie_pos = {}
    for i, id_ in enumerate(tie):
        tie_pos[id_] = i
    chosen = []
    orgs_used = {}
    want = format["final"]["panelSize"]
    manual_panel = [id_ for id_ in js_or(opts.get("panel"), []) if any(j["id"] == id_ for j in judges)]
    if manual_panel:
        chosen = manual_panel[:15]
    else:
        any_chair = any(j["chair"] for j in cands)
        while len(chosen) < want and len(chosen) < len(cands):
            best, best_score = None, 1e18
            for j in cands:
                if j["id"] in chosen:
                    continue
                nc = 0
                for t in order:
                    if (j["id"] + "|" + t) in cmap:
                        nc += 1
                sc = nc * 10000
                if not chosen and any_chair and not j["chair"]:
                    sc += 5000
                ok = key(j["organisation"])
                if ok and orgs_used.get(ok):
                    sc += 400
                if not j["chair"]:
                    sc += 50
                sc = sc * 100 + tie_pos[j["id"]]
                if sc < best_score:
                    best_score, best = sc, j
            if best is None:
                break
            chosen.append(best["id"])
            bk = key(best["organisation"])
            if bk:
                orgs_used[bk] = True
    recusals = []
    for jid in chosen:
        for tid in order:
            c = cmap.get(jid + "|" + tid)
            if c:
                recusals.append({"judgeId": jid, "teamId": tid, "reason": "; ".join(c["reasons"])})
    problems = []
    for m in time_problems:
        problems.append({"level": "error", "message": m})
    if len(chosen) < want:
        problems.append({"level": "warn" if chosen else "error", "message": ("Only " + plural(len(chosen), "judge") if chosen else "No judge is") + " free for the whole final (" + fmt_clock(start) + " to " + fmt_clock(end) + "); the panel should have " + _to_string(want) + ". Move the final earlier, shorten it, or ask judges to stay."})
    for rc in recusals:
        j = next((x for x in judges if x["id"] == rc["judgeId"]), None)
        t = next((x for x in teams if x["id"] == rc["teamId"]), None)
        problems.append({"level": "warn", "message": j["name"] + " sits on the final panel but must not score " + t["name"] + " (" + rc["reason"] + "). Their scores for the other finalists still count."})
    return {"order": order, "panel": chosen, "recusals": recusals, "timing": timing, "seed": seed, "problems": problems, "room": format["final"]["room"]}


# ----------------------------------------------------------------------
# Score sheets
# ----------------------------------------------------------------------
SCORE_FIELDS = {
    "timestamp": ["timestamp", "submitted", "submitted at", "completion time", "start time", "date"],
    "judge": ["judge", "judge name", "your name", "name", "judge s name", "marker", "assessor", "panellist", "panelist", "scored by", "name of judge", "your name judge"],
    "team": ["team", "team name", "team presenting", "which team", "team being scored", "group", "presenting team", "team you are scoring", "which team are you scoring"],
    "criterion": ["criterion", "criteria", "category", "aspect", "measure", "rubric item"],
    "score": ["score", "mark", "marks", "points", "rating", "value"],
    "total": ["total", "total score", "overall", "overall score", "total mark", "overall mark"],
    "outOf": ["out of", "max", "maximum", "max score", "possible"],
    "comment": ["comments", "comment", "feedback", "notes", "feedback for the team", "written feedback", "any feedback for the team", "comments for the team"],
    "round": ["round", "stage", "heat or final", "session"],
    "room": ["room"],
}
_SCORE_BLANK_RE = _re(r"(n ?/ ?a|na|-|none|absent|did not score|dns)", re.I)
_SCORE_FRACTION_RE = _re(r"(-?\d+(?:\.\d+)?)" + _S + r"*(?:/|out of|of)" + _S + r"*(\d+(?:\.\d+)?)", re.I)
_SCORE_PLAIN_RE = _re(r"(-?\d+(?:\.\d+)?)" + _S + r"*(?:%|pts?|points?|marks?)?", re.I)


def parse_score(v, mx):
    t = clean(v).replace(",", ".")
    if not t or _SCORE_BLANK_RE.fullmatch(t):
        return {"value": None, "blank": True}
    m = _SCORE_FRACTION_RE.fullmatch(t)
    if m:
        num, den = js_num(m.group(1)), js_num(m.group(2))
        if den > 0 and js_truthy(mx) and den != mx:
            return {"value": num / den * mx, "scaled": True}
        if den > 0 and not js_truthy(mx):
            return {"value": num, "outOf": den}
        return {"value": num}
    m = _SCORE_PLAIN_RE.fullmatch(t)
    if m:
        return {"value": js_num(m.group(1))}
    return {"value": None, "bad": True}


def match_by_name(name, lst, key_fn):
    k = key_fn(name)
    if not k:
        return None
    exact = [x for x in lst if key_fn(x["name"]) == k]
    if len(exact) == 1:
        return exact[0]
    # surname or first name only, if unique
    parts = k.split(" ")
    if len(parts) == 1 and key_fn is person_key:
        part = [x for x in lst if k in person_key(x["name"]).split(" ")]
        if len(part) == 1:
            return part[0]
    cap = max(1, len(k) // 6)
    best, best_d, tied = None, cap + 1, False
    for x in lst:
        d = levenshtein(k, key_fn(x["name"]), cap)
        if d < best_d:
            best_d, best, tied = d, x, False
        elif d == best_d:
            tied = True
    return best if (best is not None and not tied and best_d <= cap) else None


_PARENS_RE = re.compile(r"\(" + _DOT + r"*?\)")


def criterion_columns(headers, rubric, used):
    cols = {}
    for idx, h in enumerate(headers):
        if used.get(idx):
            continue
        hk = key(_PARENS_RE.sub(" ", h))
        hk_full = key(h)
        for c in rubric:
            if cols.get(c["id"]) is not None:
                continue
            ck, cid = key(c["name"]), key(c["id"])
            first = ck.split(" ")[0]
            if (hk == ck or hk == cid or (len(ck) >= 5 and (" " + ck + " ") in (" " + hk_full + " "))
                    or (len(first) >= 5 and (" " + hk + " ").find(" " + first + " ") == 0)):
                cols[c["id"]] = idx
    return cols


_SEMI_RE = re.compile("semi")
_FINAL_RE = re.compile("final|grand")
_TOTALISH_RE = re.compile("total|overall")


def round_of(v):
    k = key(v)
    if not k:
        return None
    if _SEMI_RE.search(k):
        return "heats"
    if _FINAL_RE.search(k):
        return "final"
    return "heats"


def import_scores(text, ctx):
    teams, judges, rubric = ctx["teams"], ctx["judges"], ctx["rubric"]
    default_round = js_or(ctx.get("round"), "heats")
    issues, entries = [], []
    parsed = parse_delimited(text)
    rows = parsed["rows"]
    if not rows or all(is_blank_row(r) for r in rows):
        return {"entries": [], "issues": [{"level": "error", "message": "The score file is empty."}], "layout": "none"}
    hi, mp = -1, None
    for i in range(min(len(rows), 12)):
        if is_blank_row(rows[i]):
            continue
        m = match_headers(rows[i], SCORE_FIELDS, SCORE_STRICT)
        # matrix: first cell blank or "Team", the other headings are judges' names
        judge_hits = sum(1 for h in rows[i][1:] if clean(h) and match_by_name(h, judges, person_key))
        jcol_is_name = (m.get("judge") is not None and m["judge"] > 0 and clean(rows[i][m["judge"]]) != ""
                        and match_by_name(rows[i][m["judge"]], judges, person_key) is not None)
        if (m.get("judge") is None or jcol_is_name) and judge_hits >= 1 and judge_hits >= (len(rows[i]) - 1) / 2:
            hi, mp = i, {"matrix": True}
            break
        if m.get("team") is not None or m.get("judge") is not None:
            hi, mp = i, m
            break
    if hi < 0:
        return {"entries": [], "issues": [{"level": "error", "message": 'Could not find the headings. A score sheet needs a "Judge" column and a "Team" column, then either one column per criterion, a "Criterion" and "Score" column, or a "Total" column. Download the score template to see the layout.'}], "layout": "none"}
    headers = rows[hi]
    used = {}
    for f in mp:
        if _is_num(mp[f]):
            used[mp[f]] = True
    crit_cols = {} if mp.get("matrix") else criterion_columns(headers, rubric, used)
    if mp.get("matrix"):
        layout = "matrix"
    elif mp.get("criterion") is not None and mp.get("score") is not None:
        layout = "long"
    elif crit_cols:
        layout = "wide"
    elif mp.get("total") is not None or mp.get("score") is not None:
        layout = "total"
    else:
        return {"entries": [], "issues": [{"level": "error", "message": "Found judge and team columns but no scores: name the score columns after the criteria (" + ", ".join(c["name"] for c in rubric) + '), or add a "Total" column.'}], "layout": "none"}
    if layout == "wide":
        missing = [c for c in rubric if crit_cols.get(c["id"]) is None]
        if missing:
            issues.append({"level": "warn", "message": "No column for " + list_text(['"' + c["name"] + '"' for c in missing]) + ", so teams are scored on the other criteria only."})
    max_total, weight_sum = 0, 0
    for c in rubric:
        max_total += c["max"]
        weight_sum += c["weight"]
    unknown_j, unknown_t, matched_loose = {}, {}, {}

    def find_judge(name, line):
        j = match_by_name(name, judges, person_key)
        if not j:
            unknown_j.setdefault(clean(name), []).append(line)
            return None
        if person_key(j["name"]) != person_key(name):
            matched_loose["j|" + clean(name)] = j["name"]
        return j

    withdrawn_hit = {}

    def find_team(name, line):
        t = match_by_name(name, teams, team_key)
        if not t and js_truthy(ctx.get("withdrawn")) and len(ctx["withdrawn"]):
            w = match_by_name(name, ctx["withdrawn"], team_key)
            if w:
                withdrawn_hit[w["name"]] = withdrawn_hit.get(w["name"], 0) + 1
                return None
        if not t:
            unknown_t.setdefault(clean(name), []).append(line)
            return None
        if team_key(t["name"]) != team_key(name):
            matched_loose["t|" + clean(name)] = t["name"]
        return t

    def make_entry(j, t, rnd, line, stamp):
        return {"judgeId": j["id"], "teamId": t["id"], "round": rnd, "scores": {}, "total": None, "comment": "", "line": line, "stamp": stamp}
    long_idx = {}
    matrix_judges = []
    if layout == "matrix":
        for c, h in enumerate(headers):
            matrix_judges.append(find_judge(h, parsed["lines"][hi]) if (c > 0 and clean(h)) else None)
    for r in range(hi + 1, len(rows)):
        row = rows[r]
        if is_blank_row(row):
            continue
        line = parsed["lines"][r]
        if layout == "matrix":
            tm = find_team(_at(row, 0), line)
            if not tm:
                continue
            for c in range(1, len(headers)):
                jm = matrix_judges[c]
                if not jm:
                    continue
                ps = parse_score(_at(row, c), None)
                if ps.get("blank"):
                    continue
                if ps.get("bad"):
                    issues.append({"level": "error", "line": line, "message": "Row " + js_str(line) + ': "' + clean(_at(row, c)) + '" from ' + jm["name"] + " for " + tm["name"] + " is not a number, so it was left out."})
                    continue
                e = make_entry(jm, tm, default_round, line, None)
                e["total"] = ps["value"]
                if js_truthy(ps.get("outOf")):
                    e["outOf"] = ps["outOf"]
                entries.append(e)
            continue
        jn = _at(row, mp["judge"]) if mp.get("judge") is not None else ""
        tn = _at(row, mp["team"]) if mp.get("team") is not None else ""
        if not clean(jn) or not clean(tn):
            issues.append({"level": "error", "line": line, "message": "Row " + js_str(line) + " is missing the " + ("judge" if not clean(jn) else "team") + " name, so it was left out."})
            continue
        J, T = find_judge(jn, line), find_team(tn, line)
        if not J or not T:
            continue
        rnd = (round_of(_at(row, mp["round"])) or default_round) if mp.get("round") is not None else default_round
        stamp = parse_stamp(_at(row, mp["timestamp"])) if mp.get("timestamp") is not None else None
        comment = clean(_at(row, mp["comment"])) if mp.get("comment") is not None else ""
        if layout == "long":
            cname = clean(_at(row, mp["criterion"]))
            crit = match_by_name(cname, [{"name": x["name"], "id": x["id"]} for x in rubric], key)
            if not crit:
                crit = next((x for x in rubric if key(x["id"]) == key(cname)), None)
            if not crit and _TOTALISH_RE.search(key(cname)):
                crit = {"id": "__total"}
            lk = J["id"] + "|" + T["id"] + "|" + rnd
            ent = long_idx.get(lk)
            if not ent:
                ent = make_entry(J, T, rnd, line, stamp)
                long_idx[lk] = ent
                entries.append(ent)
            if comment and comment not in ent["comment"]:
                ent["comment"] = ent["comment"] + " " + comment if ent["comment"] else comment
            if not crit:
                issues.append({"level": "warn", "line": line, "message": "Row " + js_str(line) + ': criterion "' + cname + '" is not in the rubric, so it was ignored.'})
                continue
            cmax = max_total if crit["id"] == "__total" else next(x for x in rubric if x["id"] == crit["id"])["max"]
            sv = parse_score(_at(row, mp["score"]), cmax)
            if sv.get("blank"):
                continue
            if sv.get("bad"):
                issues.append({"level": "error", "line": line, "message": "Row " + js_str(line) + ': "' + clean(_at(row, mp["score"])) + '" is not a number, so it was left out.'})
                continue
            if crit["id"] == "__total":
                ent["total"] = sv["value"]
            else:
                ent["scores"][crit["id"]] = sv["value"]
            continue
        e2 = make_entry(J, T, rnd, line, stamp)
        e2["comment"] = comment
        if layout == "wide":
            for cr in rubric:
                if crit_cols.get(cr["id"]) is None:
                    continue
                raw = _at(row, crit_cols[cr["id"]])
                pv = parse_score(raw, cr["max"])
                if pv.get("blank"):
                    continue
                if pv.get("bad"):
                    issues.append({"level": "error", "line": line, "message": "Row " + js_str(line) + ': "' + clean(raw) + '" for ' + cr["name"] + " is not a number, so that mark was left out."})
                    continue
                e2["scores"][cr["id"]] = pv["value"]
            if mp.get("total") is not None and not e2["scores"]:
                pt = parse_score(_at(row, mp["total"]), max_total)
                if not pt.get("blank") and not pt.get("bad"):
                    e2["total"] = pt["value"]
        else:
            col = mp["total"] if mp.get("total") is not None else mp["score"]
            out_of = parse_score(_at(row, mp["outOf"]), None)["value"] if mp.get("outOf") is not None else None
            pv2 = parse_score(_at(row, col), js_or(out_of, None))
            if pv2.get("blank"):
                issues.append({"level": "warn", "line": line, "message": "Row " + js_str(line) + ": no score from " + J["name"] + " for " + T["name"] + "."})
                continue
            if pv2.get("bad"):
                issues.append({"level": "error", "line": line, "message": "Row " + js_str(line) + ': "' + clean(_at(row, col)) + '" is not a number, so it was left out.'})
                continue
            e2["total"] = pv2["value"]
            if js_truthy(out_of):
                e2["outOf"] = out_of
            elif js_truthy(pv2.get("outOf")):
                e2["outOf"] = pv2["outOf"]
        entries.append(e2)

    def rows_text(lines):
        return "(row" + ("s " if len(lines) > 1 else " ") + ", ".join(js_str(x) for x in lines) + ")"
    for n in js_keys(unknown_j):
        many = len(unknown_j[n]) > 1
        issues.append({"level": "error", "message": '"' + n + '" ' + rows_text(unknown_j[n]) + " is not on the judges list, so " + ("those rows were" if many else "that row was") + " left out. Fix the name or add the judge."})
    for n in js_keys(withdrawn_hit):
        issues.append({"level": "info", "message": "Marks for " + n + " were left out: the team has withdrawn."})
    for n in js_keys(unknown_t):
        many = len(unknown_t[n]) > 1
        issues.append({"level": "error", "message": '"' + n + '" ' + rows_text(unknown_t[n]) + " does not match any team, so " + ("those rows were" if many else "that row was") + " left out."})
    for k in js_keys(matched_loose):
        issues.append({"level": "info", "message": 'Read "' + k[2:] + '" as ' + matched_loose[k] + "."})
    return {"entries": entries, "issues": issues, "layout": layout, "rowsRead": len(rows) - hi - 1}


# Turn every entry into a percentage, drop duplicates and out-of-range marks,
# and compare what came in with what the draw expected.
def check_scores(entries, ctx):
    rubric, issues = ctx["rubric"], []
    t_by_id = {t["id"]: t for t in ctx["teams"]}
    j_by_id = {j["id"]: j for j in ctx["judges"]}
    max_total, weight_sum = 0, 0
    for c in rubric:
        max_total += c["max"]
        weight_sum += c["weight"]
    conf = {}
    for c in (js_or(ctx.get("conflicts"), [])):
        if not js_truthy(c.get("dismissed")):
            conf[c["judgeId"] + "|" + c["teamId"]] = c
    expected = js_or(ctx.get("expected"), {})
    latest, order = {}, []
    for idx, e in enumerate(entries):
        k = e["judgeId"] + "|" + e["teamId"] + "|" + e["round"]
        if k not in latest:
            latest[k] = {"e": e, "idx": idx, "all": [e]}
            order.append(k)
            continue
        cur = latest[k]
        cur["all"].append(e)
        newer = (e.get("stamp") >= cur["e"].get("stamp")) if (e.get("stamp") is not None and cur["e"].get("stamp") is not None) else True
        if newer:
            cur["e"], cur["idx"] = e, idx
    out = []
    for k in order:
        rec = latest[k]
        e = rec["e"]
        J, T = j_by_id.get(e["judgeId"]), t_by_id.get(e["teamId"])
        if len(rec["all"]) > 1:
            issues.append({"level": "info", "message": J["name"] + " sent " + str(len(rec["all"])) + " score sheets for " + T["name"] + (" in the final" if e["round"] == "final" else "") + "; kept the " + ("latest" if all(x.get("stamp") is not None for x in rec["all"]) else "last") + " (row " + _cat(e, "line") + ")."})
        pct, wsum, acc, used, dropped = None, 0, 0, [], []
        scores = {}
        e_scores = e.get("scores") or {}
        for c in rubric:
            if e_scores.get(c["id"]) is None:
                continue
            v = e_scores[c["id"]]
            if v < 0 or v > c["max"]:
                dropped.append(c["name"] + " (" + fmt_num(v) + " is outside 0 to " + _to_string(c["max"]) + ")")
                continue
            scores[c["id"]] = v
            acc += c["weight"] * v / c["max"]
            wsum += c["weight"]
            used.append(c["id"])
        if dropped:
            issues.append({"level": "error", "line": e.get("line"), "message": J["name"] + " for " + T["name"] + ": " + list_text(dropped) + " left out."})
        if used:
            pct = acc / wsum * 100 if wsum > 0 else None
            gaps = [c for c in rubric if c["weight"] > 0 and c["id"] not in used]
            if gaps and not dropped and e_scores:
                issues.append({"level": "warn", "line": e.get("line"), "message": J["name"] + " left " + list_text([c["name"] for c in gaps]) + " blank for " + T["name"] + "; scored on the rest."})
        elif e.get("total") is not None:
            out_of = js_or(e.get("outOf"), max_total if e["total"] <= max_total else 100)
            if e["total"] < 0 or e["total"] > out_of:
                issues.append({"level": "error", "line": e.get("line"), "message": J["name"] + " for " + T["name"] + ": total " + fmt_num(e["total"]) + " is outside 0 to " + _to_string(out_of) + ", so it was left out."})
                continue
            pct = e["total"] / out_of * 100
        if pct is None:
            issues.append({"level": "warn", "line": e.get("line"), "message": J["name"] + " sent no usable marks for " + T["name"] + "."})
            continue
        c = conf.get(e["judgeId"] + "|" + e["teamId"])
        excluded = False
        if c:
            excluded = ctx.get("excludeConflicted") is not False
            issues.append({"level": "warn", "message": J["name"] + " scored " + T["name"] + " despite a conflict of interest (" + c["reasons"][0] + ")" + ("; that score is left out." if excluded else "; it counts because you chose to keep such scores.")})
        exp = expected.get(e["round"])
        if js_truthy(exp) and len(exp) and not js_truthy(exp.get(e["judgeId"] + "|" + e["teamId"])):
            issues.append({"level": "info", "message": J["name"] + " scored " + T["name"] + (" in the final" if e["round"] == "final" else "") + " but was not on that panel in the draw (a swap on the day?). The score is used."})
        out.append({"judgeId": e["judgeId"], "teamId": e["teamId"], "round": e["round"], "scores": scores, "total": e.get("total"), "pct": pct, "comment": e.get("comment"), "line": e.get("line"), "excluded": excluded})
    # missing sheets
    missing = []
    for rnd in js_keys(expected):
        for k in js_keys(expected[rnd]):
            have = any(x["round"] == rnd and x["judgeId"] + "|" + x["teamId"] == k for x in out)
            if not have:
                parts = k.split("|")
                missing.append({"round": rnd, "judgeId": parts[0], "teamId": parts[1], "info": expected[rnd][k]})
    return {"scored": out, "issues": issues, "missing": missing}


def fmt_num(v):
    return js_str(js_round(v * 100) / 100)


# ----------------------------------------------------------------------
# Fair results: raw averages, per-judge standardising, a judge-tendency
# model and judges' rankings, side by side.
# ----------------------------------------------------------------------
METHODS = {
    "adjusted": "Allowing for tough and lenient judges",
    "raw": "Plain average of the judges\u2019 marks",
    "z": "Each judge\u2019s marks standardised",
    "ranks": "Judges\u2019 rankings (Borda)",
}


def compute_results(scored, ctx):
    rnd = js_or(ctx.get("round"), "heats")
    lam = ctx["shrink"] if ctx.get("shrink") is not None else 2
    teams, judges, rubric = ctx["teams"], ctx["judges"], ctx["rubric"]
    data = [x for x in scored if x["round"] == rnd and not js_truthy(x.get("excluded"))]

    def by_ids(a, b):
        if a["judgeId"] < b["judgeId"]:
            return -1
        if a["judgeId"] > b["judgeId"]:
            return 1
        return -1 if a["teamId"] < b["teamId"] else (1 if a["teamId"] > b["teamId"] else 0)
    data = sorted(data, key=functools.cmp_to_key(by_ids))
    t_idx, j_idx = {}, {}
    t_list, j_list = [], []
    team_ids = set(d["teamId"] for d in data)
    judge_ids = set(d["judgeId"] for d in data)
    for t in teams:
        if t["id"] in team_ids:
            t_idx[t["id"]] = len(t_list)
            t_list.append(t)
    for j in judges:
        if j["id"] in judge_ids:
            j_idx[j["id"]] = len(j_list)
            j_list.append(j)
    nT, nJ, N = len(t_list), len(j_list), len(data)
    res = {"round": rnd, "n": N, "teams": [], "judges": [], "sigma": 0, "components": [], "outliers": [], "methods": {}}
    if not N:
        return res
    y = [d["pct"] for d in data]
    ti = [t_idx[d["teamId"]] for d in data]
    ji = [j_idx[d["judgeId"]] for d in data]
    n_team = [0] * nT
    n_judge = [0] * nJ
    for i in range(N):
        n_team[ti[i]] += 1
        n_judge[ji[i]] += 1
    # raw
    raw_sum = [0] * nT
    for i in range(N):
        raw_sum[ti[i]] += y[i]
    raw = [raw_sum[t] / n_team[t] for t in range(nT)]
    # judge means and spreads
    j_sum = [0] * nJ
    j_sq = [0] * nJ
    for i in range(N):
        j_sum[ji[i]] += y[i]
    j_mean = [j_sum[j] / n_judge[j] for j in range(nJ)]
    for i in range(N):
        dv = y[i] - j_mean[ji[i]]
        j_sq[ji[i]] += dv * dv
    j_sd = [math.sqrt(j_sq[j] / (n_judge[j] - 1)) if n_judge[j] > 1 else 0 for j in range(nJ)]
    total = 0
    for i in range(N):
        total += y[i]
    grand = total / N
    all_sq = 0
    for i in range(N):
        all_sq += (y[i] - grand) * (y[i] - grand)
    grand_sd = math.sqrt(all_sq / (N - 1)) if N > 1 else 0
    # z
    z_sum = [0] * nT
    for i in range(N):
        sd = j_sd[ji[i]]
        z = (y[i] - j_mean[ji[i]]) / sd if sd > 1e-9 else 0
        z_sum[ti[i]] += z
    z_score = [grand + (z_sum[t] / n_team[t]) * grand_sd for t in range(nT)]
    # adjusted: y = a_t + b_j + e, with a ridge penalty lam * b_j^2
    a = raw[:]
    b = [0] * nJ
    it = 0
    while it < 5000:
        a_s = [0] * nT
        for i in range(N):
            a_s[ti[i]] += y[i] - b[ji[i]]
        for t in range(nT):
            a[t] = a_s[t] / n_team[t]
        b_s = [0] * nJ
        for i in range(N):
            b_s[ji[i]] += y[i] - a[ti[i]]
        change = 0
        for j in range(nJ):
            nb = b_s[j] / (n_judge[j] + lam)
            dd = abs(nb - b[j])
            if dd > change:
                change = dd
            b[j] = nb
        if change < 1e-10:
            break
        it += 1
    rss = 0
    resid = []
    for i in range(N):
        e = y[i] - a[ti[i]] - b[ji[i]]
        resid.append(e)
        rss += e * e
    df = N - nT - nJ + 1
    sigma = math.sqrt(rss / df) if df > 0 else grand_sd
    if not (sigma > 0):
        sigma = grand_sd if grand_sd > 0 else 1
    res["sigma"] = sigma
    res["iterations"] = it
    # ranks (Borda): each judge's order of the teams they heard, as a percentile
    rk_sum = [0] * nT
    for j in range(nJ):
        mine = [i for i in range(N) if ji[i] == j]
        n = len(mine)
        for ii in mine:
            above = same = 0
            for kk in mine:
                if y[kk] > y[ii]:
                    above += 1
                elif y[kk] == y[ii]:
                    same += 1
            rank = above + (same + 1) / 2
            pctl = (n - rank) / (n - 1) * 100 if n > 1 else 50
            rk_sum[ti[ii]] += pctl
    ranks = [rk_sum[t] / n_team[t] for t in range(nT)]
    # components of the judge-team graph
    parent = list(range(nT + nJ))

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for i in range(N):
        ra, rb = find(ti[i]), find(nT + ji[i])
        if ra != rb:
            parent[ra] = rb
    comp_of, comps = {}, []
    for t in range(nT):
        rt = find(t)
        if rt not in comp_of:
            comp_of[rt] = len(comps)
            comps.append([])
        comps[comp_of[rt]].append(t_list[t]["id"])
    res["components"] = comps
    # criteria means per team (marks on each criterion's own scale)
    crit_means = [{} for _ in t_list]
    for c in rubric:
        s = [0] * nT
        n2 = [0] * nT
        for d in data:
            v = d["scores"].get(c["id"])
            if v is not None:
                s[t_idx[d["teamId"]]] += v
                n2[t_idx[d["teamId"]]] += 1
        for t in range(nT):
            crit_means[t][c["id"]] = s[t] / n2[t] if n2[t] else None
    for t in range(nT):
        judges_here = []
        for i in range(N):
            if ti[i] == t:
                judges_here.append({"judgeId": j_list[ji[i]]["id"], "pct": y[i], "severity": b[ji[i]], "comment": data[i]["comment"], "scores": data[i]["scores"]})
        res["teams"].append({
            "teamId": t_list[t]["id"], "name": t_list[t]["name"], "n": n_team[t], "raw": raw[t], "z": z_score[t], "adjusted": a[t], "ranks": ranks[t],
            "se": sigma / math.sqrt(n_team[t]), "shift": a[t] - raw[t], "judges": judges_here, "criteria": crit_means[t], "component": comp_of[find(t)],
        })
    for j in range(nJ):
        half = 1.96 * sigma / math.sqrt(n_judge[j] + lam)
        res["judges"].append({"judgeId": j_list[j]["id"], "name": j_list[j]["name"], "n": n_judge[j], "mean": j_mean[j], "sd": j_sd[j], "severity": b[j], "lo": b[j] - half, "hi": b[j] + half})
    # A sheet far from what the team's other judges (and this judge's usual pattern) suggest,
    # compared leave-one-out so one wild sheet cannot hide by dragging its team's score with it.
    for i in range(N):
        nt = n_team[ti[i]]
        if nt < 3:
            continue
        others = 0.0
        for k3 in range(N):
            if k3 != i and ti[k3] == ti[i]:
                others += y[k3] - b[ji[k3]]
        expect = others / (nt - 1) + b[ji[i]]
        loo = y[i] - expect
        limit = 2.5 * sigma * math.sqrt(1 + 1 / (nt - 1))
        if abs(loo) > limit:
            res["outliers"].append({"judgeId": j_list[ji[i]]["id"], "teamId": t_list[ti[i]]["id"], "pct": y[i], "expected": expect, "resid": loo, "limit": limit, "line": data[i]["line"]})
    # One wild sheet makes the team's other sheets look odd too: keep only the furthest out per team.
    res["outliers"] = [o for o in res["outliers"]
                       if not any(q["teamId"] == o["teamId"] and abs(q["resid"]) > abs(o["resid"]) for q in res["outliers"])]
    res["grand"] = grand
    res["grandSd"] = grand_sd
    return res


def _field(d, k):
    # d[k] in arithmetic: a missing value is NaN
    v = d.get(k) if isinstance(d, dict) else None
    if v is None:
        return _NAN
    return js_num(v)


def rank_by(res, method, tie_break=None):
    def cmp(p, q):
        d = _field(q, method) - _field(p, method)
        if abs(d) > 1e-9:
            return d
        if js_truthy(tie_break) and p["criteria"].get(tie_break) is not None and q["criteria"].get(tie_break) is not None:
            d2 = q["criteria"][tie_break] - p["criteria"][tie_break]
            if abs(d2) > 1e-9:
                return d2
        d3 = q["raw"] - p["raw"]
        if abs(d3) > 1e-9:
            return d3
        return -1 if p["name"] < q["name"] else (1 if p["name"] > q["name"] else 0)
    return sorted(res["teams"], key=functools.cmp_to_key(cmp))


# Who goes through, and how sure we can be.
def decide_advance(res, ctx):
    method = js_or(ctx.get("method"), "adjusted")
    adv = js_or(ctx.get("advance"), {"mode": "overall", "count": 4, "perRoom": 1})
    room_of = js_or(ctx.get("roomOf"), {})
    ranked = rank_by(res, method, ctx.get("tieBreak"))
    through = []
    reasons = {}
    if adv["mode"] == "per-room":
        rooms, room_order = {}, []
        for t in ranked:
            r = js_or(room_of.get(t["teamId"]), "?")
            if r not in rooms:
                rooms[r] = []
                room_order.append(r)
            rooms[r].append(t)
        room_order.sort()
        for r in room_order:
            for i, t in enumerate(rooms[r][:_slice_n(adv["perRoom"])]):
                through.append(t["teamId"])
                reasons[t["teamId"]] = ("Top" if i == 0 else "Place " + str(i + 1)) + " in " + _to_string(r)
        wild = max(0, js_num(adv["count"]) - len(through))
        for t in ranked:
            if wild > 0 and t["teamId"] not in through:
                through.append(t["teamId"])
                reasons[t["teamId"]] = "Best of the rest (wildcard)"
                wild -= 1
    else:
        for i, t in enumerate(ranked[:_slice_n(adv["count"])]):
            through.append(t["teamId"])
            reasons[t["teamId"]] = "Place " + str(i + 1) + " overall"
    # Close calls: the last team through against the first left out.
    close_calls = []
    in_t = [t for t in ranked if t["teamId"] in through]
    out_t = [t for t in ranked if t["teamId"] not in through]
    if in_t and out_t:
        last, first = in_t[-1], out_t[0]
        if adv["mode"] == "per-room":
            last = sorted(in_t, key=functools.cmp_to_key(lambda p, q: _field(p, method) - _field(q, method)))[0]
        gap = _field(last, method) - _field(first, method)
        noise = math.sqrt(last["se"] * last["se"] + first["se"] * first["se"])
        if method == "ranks":
            noise = noise / _js_max(1e-9, res["grandSd"]) * 28.9
        tied = abs(gap) < 1e-9
        resolved_by = ""
        if tied:
            tb = ctx.get("tieBreak")
            if (tb and last["criteria"].get(tb) is not None and first["criteria"].get(tb) is not None
                    and abs(last["criteria"][tb] - first["criteria"][tb]) > 1e-9):
                resolved_by = "tieBreak"
            elif abs(last["raw"] - first["raw"]) > 1e-9:
                resolved_by = "raw"
            else:
                resolved_by = "name"
        if gap < noise:
            close_calls.append({"inId": last["teamId"], "outId": first["teamId"], "gap": gap, "noise": noise, "tied": tied, "resolvedBy": resolved_by})
    # Which teams go through under some methods but not others?
    under = {}
    for m in METHODS:
        c2 = dict(ctx)
        c2["method"] = m
        under[m] = through if m == method else decide_advance_simple(res, c2)
    disputed = []
    for t in res["teams"]:
        yes = [m for m in METHODS if t["teamId"] in under[m]]
        if yes and len(yes) < len(METHODS):
            disputed.append({"teamId": t["teamId"], "under": yes})
    return {"method": method, "ranked": [t["teamId"] for t in ranked], "through": through, "reasons": reasons, "closeCalls": close_calls, "under": under, "disputed": disputed}


def decide_advance_simple(res, ctx):
    adv = js_or(ctx.get("advance"), {"mode": "overall", "count": 4, "perRoom": 1})
    ranked = rank_by(res, ctx.get("method"), ctx.get("tieBreak"))
    if adv["mode"] != "per-room":
        return [t["teamId"] for t in ranked[:_slice_n(adv["count"])]]
    room_of = js_or(ctx.get("roomOf"), {})
    rooms, room_order, through = {}, [], []
    for t in ranked:
        r = js_or(room_of.get(t["teamId"]), "?")
        if r not in rooms:
            rooms[r] = []
            room_order.append(r)
        rooms[r].append(t)
    room_order.sort()
    for r in room_order:
        for t in rooms[r][:_slice_n(adv["perRoom"])]:
            through.append(t["teamId"])
    wild = max(0, js_num(adv["count"]) - len(through))
    for t in ranked:
        if wild > 0 and t["teamId"] not in through:
            through.append(t["teamId"])
            wild -= 1
    return through


def normal12(rng):
    """A rough standard normal: the sum of twelve uniforms, less 6."""
    total = 0
    for _ in range(12):
        total += rng() / 4294967296
    return total - 6


def advance_chances(res, ctx, runs=None, seed=None):
    """How often each team goes through (and comes first) if the same judges marked again,
    with their fitted tendencies and the disagreement seen (sigma)."""
    runs = js_or(runs, 200)
    out = {"runs": runs, "through": {}, "first": {}, "sigma": res["sigma"]}
    if not js_truthy(res) or not res["n"]:
        return out
    rng = make_rng(to_uint32(1 if seed is None else seed))
    pairs = []
    for t in res["teams"]:
        out["through"][t["teamId"]] = 0
        out["first"][t["teamId"]] = 0
        for x in t["judges"]:
            pairs.append({"judgeId": x["judgeId"], "teamId": t["teamId"], "fit": t["adjusted"] + x["severity"]})
    rctx = {"teams": ctx["teams"], "judges": ctx["judges"], "rubric": [], "shrink": ctx.get("shrink"), "round": res["round"]}
    dctx = {"method": js_or(ctx.get("method"), "adjusted"), "advance": ctx.get("advance"), "roomOf": js_or(ctx.get("roomOf"), {}), "tieBreak": ""}
    for _ in range(runs):
        # comment and line are only copied into the results, never used in the sums
        scored = [{"judgeId": p_["judgeId"], "teamId": p_["teamId"], "round": res["round"], "scores": {}, "pct": p_["fit"] + res["sigma"] * normal12(rng),
                   "excluded": False, "comment": None, "line": None} for p_ in pairs]
        r2 = compute_results(scored, rctx)
        for id_ in decide_advance_simple(r2, dctx):
            out["through"][id_] += 1
        out["first"][rank_by(r2, dctx["method"], "")[0]["teamId"]] += 1
    return out


# ----------------------------------------------------------------------
# Across rounds: a series of practice rounds or a league, combined
# ----------------------------------------------------------------------
# Each project is one round. Teams and judges are matched by name across rounds. Every heat
# sheet is fitted as team strength + judge tendency + round difficulty, so a judge who sits in
# several rounds is measured once, and a harder case in one round counts against nobody.
def series_results(projects, opts=None):
    opts = opts if js_truthy(opts) else {}
    lam = opts["shrink"] if opts.get("shrink") is not None else 2
    rounds, data = [], []
    team_names, team_order, judge_names, judge_order = {}, [], {}, []
    for r, p in enumerate(projects):
        st = run_all(p)
        tb = {t["id"]: t for t in st["teams"]}
        jb = {j["id"]: j for j in st["judges"]}
        n = 0
        for x in (st.get("scored") or []):
            if js_truthy(x.get("excluded")) or x["round"] != "heats":
                continue
            tk, jk = team_key(tb[x["teamId"]]["name"]), person_key(jb[x["judgeId"]]["name"])
            if team_names.get(tk) is None:
                team_order.append(tk)
            team_names[tk] = tb[x["teamId"]]["name"]
            if judge_names.get(jk) is None:
                judge_order.append(jk)
            judge_names[jk] = jb[x["judgeId"]]["name"]
            data.append({"r": r, "t": tk, "j": jk, "y": x["pct"]})
            n += 1
        f = st["format"]
        rounds.append({"index": r, "label": clean(f["eventName"]) + ((", " + long_date(f["date"])) if f["date"] else ""), "sheets": n,
                       "teams": len(st["teams"]), "judges": len(st["judges"])})
    out = {"rounds": rounds, "teams": [], "judges": [], "sigma": 0, "problems": [], "n": len(data)}
    if not data:
        out["problems"].append("None of these rounds has heat score sheets yet.")
        return out
    t_idx = {k: i for i, k in enumerate(team_order)}
    j_idx = {k: i for i, k in enumerate(judge_order)}
    nT, nJ, nR, N = len(team_order), len(judge_order), len(projects), len(data)
    ti = [t_idx[d["t"]] for d in data]
    ji = [j_idx[d["j"]] for d in data]
    ri = [d["r"] for d in data]
    y = [d["y"] for d in data]
    n_team, n_judge, n_round = [0] * nT, [0] * nJ, [0] * nR
    a, b, c = [0] * nT, [0] * nJ, [0] * nR
    for i in range(N):
        n_team[ti[i]] += 1
        n_judge[ji[i]] += 1
        n_round[ri[i]] += 1
    first = -1
    for r in range(nR):
        if n_round[r] and first < 0:
            first = r
    it = 0
    while it < 5000:
        change = 0
        s_a = [0] * nT
        for i in range(N):
            s_a[ti[i]] += y[i] - b[ji[i]] - c[ri[i]]
        for t in range(nT):
            na = s_a[t] / n_team[t]
            if abs(na - a[t]) > change:
                change = abs(na - a[t])
            a[t] = na
        s_b = [0] * nJ
        for i in range(N):
            s_b[ji[i]] += y[i] - a[ti[i]] - c[ri[i]]
        for j in range(nJ):
            nb = s_b[j] / (n_judge[j] + lam)
            if abs(nb - b[j]) > change:
                change = abs(nb - b[j])
            b[j] = nb
        s_c = [0] * nR
        for i in range(N):
            s_c[ri[i]] += y[i] - a[ti[i]] - b[ji[i]]
        for r in range(nR):
            if r == first or not n_round[r]:
                continue
            nc = s_c[r] / n_round[r]
            if abs(nc - c[r]) > change:
                change = abs(nc - c[r])
            c[r] = nc
        if change < 1e-10:
            break
        it += 1
    rss = 0
    for i in range(N):
        e = y[i] - a[ti[i]] - b[ji[i]] - c[ri[i]]
        rss += e * e
    used = sum(1 for r in range(nR) if n_round[r])
    df = N - nT - nJ - (used - 1) + 1
    sigma = math.sqrt(rss / df) if df > 0 else 0
    if not (sigma > 0):
        sigma = 1
    out["sigma"] = sigma
    out["iterations"] = it
    # rounds linked through shared teams or judges?
    parent = list(range(nR))

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x
    seen_t, seen_j = {}, {}
    for i in range(N):
        for k, m in (("t" + str(ti[i]), seen_t), ("j" + str(ji[i]), seen_j)):
            if k not in m:
                m[k] = ri[i]
            else:
                x, z = find(m[k]), find(ri[i])
                if x != z:
                    parent[x] = z
    roots = set(find(r) for r in range(nR) if n_round[r])
    if len(roots) > 1:
        out["problems"].append("Some rounds share no team and no judge with the others, so how hard each round was cannot be told apart from how strong its teams were. Their scores are compared as they stand.")
    for rr, rd in enumerate(rounds):
        rd["difficulty"] = (0 - c[rr]) if n_round[rr] else None
    for t in range(nT):
        per = {}
        for i in range(N):
            if ti[i] == t:
                k = ri[i]
                if k not in per:
                    per[k] = {"sum": 0.0, "raw": 0.0, "n": 0}
                per[k]["sum"] += y[i] - b[ji[i]] - c[ri[i]]
                per[k]["raw"] += y[i]
                per[k]["n"] += 1
        by_round = []
        plain_sum, played = 0.0, 0
        for r in range(nR):
            pr = per.get(r)
            by_round.append({"score": pr["sum"] / pr["n"], "plain": pr["raw"] / pr["n"], "n": pr["n"]} if pr else None)
            if pr:
                plain_sum += pr["raw"] / pr["n"]
                played += 1
        out["teams"].append({"key": team_order[t], "name": team_names[team_order[t]], "strength": a[t], "se": sigma / math.sqrt(n_team[t]), "n": n_team[t],
                             "roundsPlayed": played, "byRound": by_round, "plain": plain_sum / played})

    def by_strength(p_, q):
        d = q["strength"] - p_["strength"]
        if abs(d) > 1e-9:
            return d
        return -1 if p_["name"] < q["name"] else (1 if p_["name"] > q["name"] else 0)
    out["teams"] = sorted(out["teams"], key=functools.cmp_to_key(by_strength))
    for j in range(nJ):
        rs = []
        for i in range(N):
            if ji[i] == j and ri[i] not in rs:
                rs.append(ri[i])
        half = 1.96 * sigma / math.sqrt(n_judge[j] + lam)
        out["judges"].append({"key": judge_order[j], "name": judge_names[judge_order[j]], "tendency": b[j], "lo": b[j] - half, "hi": b[j] + half,
                              "n": n_judge[j], "rounds": len(rs)})

    def by_tendency(p_, q):
        d = p_["tendency"] - q["tendency"]
        if js_truthy(d):
            return d
        return -1 if p_["name"] < q["name"] else (1 if p_["name"] > q["name"] else 0)
    out["judges"] = sorted(out["judges"], key=functools.cmp_to_key(by_tendency))
    top = js_or(opts.get("top"), 0)
    if top > 0 and len(out["teams"]) > top:
        last_in, first_out = out["teams"][top - 1], out["teams"][top]
        gap = last_in["strength"] - first_out["strength"]
        noise = math.sqrt(last_in["se"] * last_in["se"] + first_out["se"] * first_out["se"])
        out["cut"] = {"top": top, "inName": last_in["name"], "outName": first_out["name"], "gap": gap, "noise": noise, "close": gap < noise}
        # what the plain average of each team's round averages would have picked

        def by_plain(p_, q):
            d2 = q["plain"] - p_["plain"]
            if abs(d2) > 1e-9:
                return d2
            return -1 if p_["name"] < q["name"] else (1 if p_["name"] > q["name"] else 0)
        plain_sorted = sorted(out["teams"], key=functools.cmp_to_key(by_plain))
        fit_top = [x["name"] for x in out["teams"][:top]]
        plain_top = [x["name"] for x in plain_sorted[:top]]
        out["cut"]["plainIn"] = [n for n in plain_top if n not in fit_top]
        out["cut"]["plainOut"] = [n for n in fit_top if n not in plain_top]
    return out


def series_csv(series):
    rows = [["Place", "Team", "Rounds played", "Sheets", "Strength across rounds", "Typical noise (+/-)"]
            + ["Round " + str(r["index"] + 1) + ": " + r["label"] for r in series["rounds"]]]
    for i, t in enumerate(series["teams"]):
        rows.append([i + 1, t["name"], t["roundsPlayed"], t["n"], round1(t["strength"]), round1(t["se"])]
                    + [round1(x["score"]) if x else "" for x in t["byRound"]])
    return to_csv(rows)


# Why a team's adjusted score differs from its plain average, in words.
def signed1(x):
    """"+2.7", "\u22129.7", and "0.0" (never "\u22120.0")."""
    t = fmt1(abs(x))
    return "0.0" if t == "0.0" else ("+" if x >= 0 else "\u2212") + t


def explain_team(team_res, res, judges_by_id):
    parts = [(judges_by_id[x["judgeId"]]["name"] if judges_by_id.get(x["judgeId"]) else x["judgeId"]) + " " + signed1(x["severity"]) for x in team_res["judges"]]
    avg_sev = 0
    for x in team_res["judges"]:
        avg_sev += x["severity"]
    avg_sev = avg_sev / len(team_res["judges"]) if team_res["judges"] else 0
    direction = "tougher" if avg_sev < -0.05 else ("more generous" if avg_sev > 0.05 else "about as generous")
    s = "Plain average " + fmt1(team_res["raw"]) + " from " + plural(team_res["n"], "judge") + ". "
    if direction == "about as generous":
        s += "Its judges marked about as generously as the field (" + ", ".join(parts) + "), so the fair score is the same: " + fmt1(team_res["adjusted"]) + "."
    else:
        s += "Its judges were on average " + fmt1(abs(avg_sev)) + " points " + direction + " than the field (" + ", ".join(parts) + "), so its fair score is " + fmt1(team_res["adjusted"]) + "."
    return s


# ----------------------------------------------------------------------
# Files to take away
# ----------------------------------------------------------------------
_CSV_FORMULA_RE = re.compile("^[=+@\t\r]")
_CSV_NEG_NUMBER_RE = _re(r"-\d+(\.\d+)?")
_CSV_QUOTE_RE = re.compile('[",\r\n]')
_CSV_EDGE_SPACE_RE = re.compile("^" + _S + "|" + _S + r"\Z")


def csv_cell(v):
    if v is None:
        return ""
    is_num = _is_num(v)
    s = _to_string(v)
    if not is_num and _CSV_FORMULA_RE.match(s):
        s = "'" + s
    if not is_num and s.startswith("-") and not _CSV_NEG_NUMBER_RE.fullmatch(s):
        s = "'" + s
    if _CSV_QUOTE_RE.search(s) or _CSV_EDGE_SPACE_RE.search(s):
        s = '"' + s.replace('"', '""') + '"'
    return s


def to_csv(rows):
    return "\r\n".join(",".join(csv_cell(v) for v in r) for r in rows) + "\r\n"


_ICS_NEWLINE_RE = re.compile(r"\r?\n")


def ics_escape(s):
    s = "" if s is None else _to_string(s)
    s = s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return _ICS_NEWLINE_RE.sub(lambda m: "\\n", s)


def utf8_len(ch):
    c = ord(ch[0])
    return 1 if c < 0x80 else 2 if c < 0x800 else 3 if c < 0x10000 else 4


def ics_fold(line):
    # fold at 75 octets (counting UTF-8 bytes), continuation lines start with a space
    out, cur, nbytes = [], "", 0
    for ch in line:
        b = utf8_len(ch)
        if nbytes + b > (74 if out else 75):
            out.append(cur)
            cur, nbytes = "", 0
        cur += ch
        nbytes += b
    out.append(cur)
    return "\r\n ".join(out)


def ics_time(date_iso, mins):
    return date_iso.replace("-", "") + "T" + fmt_clock(mins).replace(":", "", 1) + "00"


def make_ics(events, opts=None):
    opts = opts if js_truthy(opts) else {}
    stamp = js_or(opts.get("stamp"), "20260101T000000Z")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Fair hearing//Competition day//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH"]
    if js_truthy(opts.get("name")):
        lines.append("X-WR-CALNAME:" + ics_escape(opts["name"]))
    for ev in events:
        lines.append("BEGIN:VEVENT")
        lines.append("UID:" + _cat(ev, "uid"))
        lines.append("DTSTAMP:" + _to_string(stamp))
        lines.append("DTSTART:" + ics_time(ev["date"], ev["start"]))
        lines.append("DTEND:" + ics_time(ev["date"], ev["end"]))
        lines.append("SUMMARY:" + ics_escape(ev.get("summary")))
        if js_truthy(ev.get("location")):
            lines.append("LOCATION:" + ics_escape(ev["location"]))
        if js_truthy(ev.get("description")):
            lines.append("DESCRIPTION:" + ics_escape(ev["description"]))
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(ics_fold(ln) for ln in lines) + "\r\n"


# ----------------------------------------------------------------------
# The whole pipeline, from a saved project to everything the app shows
# ----------------------------------------------------------------------
def empty_project():
    return {"app": "fair-hearing", "version": VERSION, "format": default_format(), "sources": {"teams": "", "judges": "", "scores": [], "teamsColumns": {}, "judgesColumns": {}},
            "conflicts": {"add": [], "dismiss": []}, "draw": None, "final": {"panel": [], "finalists": None}, "dayOf": {"withdrawn": [], "judges": []}, "savedAt": ""}


def run_all(project):
    p = project if js_truthy(project) else empty_project()
    format = normalise_format(p.get("format"))
    out = {"format": format, "issues": {"teams": [], "judges": [], "conflicts": [], "scores": [], "draw": []}}
    sources = p["sources"]
    ti = import_teams(sources["teams"], {"teamSize": format["teamSize"], "columns": sources.get("teamsColumns")}) if js_truthy(sources.get("teams")) else {"teams": [], "issues": [], "columns": {}, "headers": []}
    ji = import_judges(sources["judges"], {"columns": sources.get("judgesColumns")}) if js_truthy(sources.get("judges")) else {"judges": [], "issues": [], "columns": {}, "headers": []}
    out["teams"] = ti["teams"]
    out["issues"]["teams"] = ti["issues"]
    if "layout" in ti:
        out["teamLayout"] = ti["layout"]
    out["teamColumns"] = {"columns": ti.get("columns") or {}, "headers": ti.get("headers") or []}
    out["judges"] = ji["judges"]
    out["issues"]["judges"] = ji["issues"]
    out["judgeColumns"] = {"columns": ji.get("columns") or {}, "headers": ji.get("headers") or []}
    day = apply_day_of(out["teams"], out["judges"], p.get("dayOf"))
    out["teams"] = day["teams"]
    out["withdrawn"] = day["withdrawn"]
    out["judges"] = day["judges"]
    cf = find_conflicts(out["teams"], out["judges"], {"sameInstitution": format["sameInstitutionConflict"], "manual": p.get("conflicts")})
    out["conflicts"] = cf["conflicts"]
    out["issues"]["conflicts"] = cf["issues"]
    out["draw"] = js_or(p.get("draw"), None)
    out["drawInfo"] = describe_draw(out["draw"], out["teams"], out["judges"], out["conflicts"], format) if js_truthy(out["draw"]) else None
    usable = js_truthy(out["draw"]) and js_truthy(out["drawInfo"]) and not out["drawInfo"].get("stale")
    out["schedule"] = heat_schedule(out["draw"], out["teams"], out["judges"], format) if usable else None
    room_of = {}
    if out["schedule"]:
        for tid in js_keys(out["schedule"]["byTeam"]):
            room_of[tid] = out["schedule"]["byTeam"][tid]["room"]
    out["roomOf"] = room_of
    # scores
    entries = []
    sctx = {"teams": out["teams"], "judges": out["judges"], "rubric": format["rubric"], "withdrawn": out["withdrawn"]}
    score_files = []
    for f in js_or(sources.get("scores"), []):
        r = import_scores(f.get("text"), sctx)
        entries = entries + r["entries"]
        score_files.append({"name": f.get("name"), "layout": r["layout"], "count": len(r["entries"]), "issues": r["issues"]})
    out["scoreFiles"] = score_files
    expected = {"heats": {}}
    if out["schedule"]:
        for row in out["schedule"]["rows"]:
            if not row["teamId"]:
                continue
            for jid in row["panel"]:
                expected["heats"][jid + "|" + row["teamId"]] = {"room": row["room"], "start": row["start"]}
    out["heatResults"] = None
    out["decision"] = None
    out["final"] = None
    out["finalResults"] = None
    checked = check_scores(entries, {"teams": out["teams"], "judges": out["judges"], "rubric": format["rubric"], "conflicts": out["conflicts"], "expected": expected, "excludeConflicted": format["excludeConflicted"]})
    out["scored"] = checked["scored"]
    out["issues"]["scores"] = checked["issues"]
    out["missing"] = [m for m in checked["missing"] if m["round"] == "heats"]
    rctx = {"teams": out["teams"], "judges": out["judges"], "rubric": format["rubric"], "shrink": format["shrink"], "round": "heats"}
    out["heatResults"] = compute_results(out["scored"], rctx)
    if out["heatResults"]["n"]:
        out["decision"] = decide_advance(out["heatResults"], {"method": format["method"], "advance": format["advance"], "roomOf": room_of, "tieBreak": format["tieBreak"]})
    # the final
    p_final = p.get("final")
    p_finalists = _get(p_final, "finalists") if js_truthy(p_final) else None
    finalists = p_finalists if js_truthy(p_finalists) else (out["decision"]["through"] if out["decision"] else None)
    if js_truthy(format["final"]["enabled"]) and finalists and out["schedule"]:
        team_ids = set(t["id"] for t in out["teams"])
        finalists = [id_ for id_ in finalists if id_ in team_ids]
        heat_loads = {}
        for jid in js_keys(out["schedule"]["byJudge"]):
            heat_loads[jid] = len(out["schedule"]["byJudge"][jid])
        out["final"] = make_final(finalists, out["teams"], out["judges"], out["conflicts"], format, out["schedule"]["timing"]["end"],
                                  {"panel": _get(p_final, "panel") if js_truthy(p_final) else None, "loads": heat_loads})
        out["final"]["fromDecision"] = not js_truthy(p_finalists)
        fexp = {"final": {}}
        for jid in out["final"]["panel"]:
            for tid in out["final"]["order"]:
                if not any(rc["judgeId"] == jid and rc["teamId"] == tid for rc in out["final"]["recusals"]):
                    fexp["final"][jid + "|" + tid] = {"room": format["final"]["room"]}
        fchecked = check_scores([e for e in entries if e["round"] == "final"], {"teams": out["teams"], "judges": out["judges"], "rubric": format["rubric"], "conflicts": out["conflicts"], "expected": fexp, "excludeConflicted": format["excludeConflicted"]})
        out["finalScored"] = fchecked["scored"]
        out["finalMissing"] = fchecked["missing"]
        known = out["issues"]["scores"]
        out["issues"]["scores"] = known + [x for x in fchecked["issues"] if all(y["message"] != x["message"] for y in known)]
        out["finalResults"] = compute_results(fchecked["scored"], {"teams": out["teams"], "judges": out["judges"], "rubric": format["rubric"], "shrink": format["shrink"], "round": "final"})
        if out["finalResults"]["n"]:
            out["finalRanking"] = [t["teamId"] for t in rank_by(out["finalResults"], format["method"], format["tieBreak"])]
    return out


# Score-sheet template: one row per judge and team the draw expects.
def score_template(state):
    f = state["format"]
    blanks = ["" for _ in f["rubric"]]
    head = ["Round", "Room", "Time", "Judge", "Team"] + [c["name"] + " (0-" + _to_string(c["max"]) + ")" for c in f["rubric"]] + ["Comments for the team"]
    rows = [head]
    j_by_id = {j["id"]: j for j in state["judges"]}
    t_by_id = {t["id"]: t for t in state["teams"]}
    if state.get("schedule"):
        for j in state["judges"]:
            for s in (state["schedule"]["byJudge"].get(j["id"]) or []):
                for x in s["teams"]:
                    rows.append(["Heats", s["room"], fmt_clock(x["start"]), j["name"], t_by_id[x["teamId"]]["name"]] + blanks + [""])
    final = state.get("final")
    if final:
        for jid in final["panel"]:
            for k, tid in enumerate(final["order"]):
                if any(r["judgeId"] == jid and r["teamId"] == tid for r in final["recusals"]):
                    continue
                rows.append(["Final", final["room"], fmt_clock(final["timing"]["slots"][k]["start"]), j_by_id[jid]["name"], t_by_id[tid]["name"]] + blanks + [""])
    if len(rows) == 1:
        rows.append(["Heats", "", "", "", ""] + blanks + [""])
    return to_csv(rows)


TEAM_TEMPLATE = ("Timestamp,Team name,University,Team lead email,Member 1 name,Member 1 email,Member 2 name,Member 2 email,Member 3 name,Member 3 email,Member 4 name,Member 4 email,Any timing constraints?\r\n"
                 "28/11/2026 14:03,Example Team,Example University,lead@university.example,First Member,first@university.example,Second Member,second@university.example,Third Member,,,,not before 11:00\r\n")
JUDGE_TEMPLATE = ("Name,Organisation,Email,Role,Available from,Available until,Conflicts of interest,Max sessions\r\n"
                  'Example Judge,Example Advisory,judge@advisory.example,Chair,12:00,17:30,"Example Team; Example University",2\r\n')


def order_of_play_csv(state):
    rows = [["Round", "Start", "End", "Room", "Team", "Institution", "Panel"]]
    t_by_id = {t["id"]: t for t in state["teams"]}
    j_by_id = {j["id"]: j for j in state["judges"]}
    if state.get("schedule"):
        for r in state["schedule"]["rows"]:
            if not r["teamId"]:
                continue
            t = t_by_id[r["teamId"]]
            rows.append(["Heats", fmt_clock(r["start"]), fmt_clock(r["end"]), r["room"], t["name"], t["institution"], "; ".join(j_by_id[j]["name"] for j in r["panel"])])
    final = state.get("final")
    if final:
        for k, tid in enumerate(final["order"]):
            s = final["timing"]["slots"][k]
            panel = [j for j in final["panel"] if not any(r["judgeId"] == j and r["teamId"] == tid for r in final["recusals"])]
            rows.append(["Final", fmt_clock(s["start"]), fmt_clock(s["end"]), final["room"], t_by_id[tid]["name"], t_by_id[tid]["institution"], "; ".join(j_by_id[j]["name"] for j in panel)])
    return to_csv(rows)


def _event_title(f):
    return f["eventName"] + ((", " + long_date(f["date"])) if f["date"] else "")


# Lines of an itinerary, in time order (stable, so ties keep the order they were added).
def time_ordered(entries):
    ordered = sorted(entries, key=functools.cmp_to_key(lambda a, b: js_num(a["t"]) - js_num(b["t"])))
    return [e["s"] for e in ordered]


def team_itinerary(state, team_id):
    f = state["format"]
    t = next((x for x in state["teams"] if x["id"] == team_id), None)
    if not t:
        return ""
    j_by_id = {j["id"]: j for j in state["judges"]}
    entries = []
    for it in js_or(f.get("items"), []):
        entries.append({"t": it.get("time"), "s": fmt_clock(it.get("time")) + "  " + _cat(it, "label")})
    sched = state.get("schedule")
    row = sched["byTeam"].get(team_id) if sched else None
    if row:
        line = fmt_clock(row["start"]) + "  You present in " + row["room"] + " (" + _to_string(f["heats"]["present"]) + " minutes, then " + _to_string(f["heats"]["questions"]) + " minutes of questions). Please be outside " + row["room"] + " by " + fmt_clock(row["start"] - 10) + "."
        if js_truthy(f["showPanelToTeams"]) and row["panel"]:
            line += "\n       Your panel: " + ", ".join(j_by_id[j]["name"] for j in row["panel"]) + "."
        entries.append({"t": row["start"], "s": line})
    final = state.get("final")
    if final and team_id in final["order"]:
        k = final["order"].index(team_id)
        start = final["timing"]["slots"][k]["start"]
        entries.append({"t": start, "s": fmt_clock(start) + "  Final in " + final["room"] + " (you present " + ordinal(k + 1) + " of " + str(len(final["order"])) + ")."})
    elif js_truthy(f["final"]["enabled"]) and sched:
        entries.append({"t": sched["timing"]["end"] + 5, "s": fmt_clock(sched["timing"]["end"] + 5) + "  Finalists announced."})
    if not row:
        entries.append({"t": 1440, "s": "Your presentation time is not set yet."})
    return "\n".join([t["name"] + ": your timings for " + _event_title(f)] + time_ordered(entries))


def judge_itinerary(state, judge_id):
    f = state["format"]
    j = next((x for x in state["judges"] if x["id"] == judge_id), None)
    if not j:
        return ""
    t_by_id = {t["id"]: t for t in state["teams"]}
    entries = []
    for it in js_or(f.get("items"), []):
        entries.append({"t": it.get("time"), "s": fmt_clock(it.get("time")) + "  " + _cat(it, "label")})
    sched = state.get("schedule")
    sess = (sched["byJudge"].get(judge_id) or []) if sched else []
    for s in sess:
        line = fmt_clock(s["start"]) + " to " + fmt_clock(s["end"]) + "  " + s["room"] + (" (you chair this panel)" if s["chair"] else "") + ":"
        for x in s["teams"]:
            line += "\n       " + fmt_clock(x["start"]) + "  " + t_by_id[x["teamId"]]["name"]
        entries.append({"t": s["start"], "s": line})
    final = state.get("final")
    if final and judge_id in final["panel"]:
        fl = fmt_clock(final["timing"]["start"]) + " to " + fmt_clock(final["timing"]["end"]) + "  Final panel in " + final["room"] + "."
        for r in final["recusals"]:
            if r["judgeId"] == judge_id:
                fl += "\n       Do not score " + t_by_id[r["teamId"]]["name"] + " (conflict of interest)."
        entries.append({"t": final["timing"]["start"], "s": fl})
    lines = [j["name"] + ": your judging for " + _event_title(f)]
    if not sess:
        lines.append("No heats panels.")
    return "\n".join(lines + time_ordered(entries))


# One row per person, ready for a mail merge (Gmail, Outlook or Word).
def mail_merge(state, kind):
    f = state["format"]
    rows = [["Name", "Email", "Subject", "Message"]]
    if kind == "teams":
        for t in state["teams"]:
            rows.append([t["name"], t["email"], f["eventName"] + ": your timings", team_itinerary(state, t["id"])])
    if kind == "judges":
        for j in state["judges"]:
            rows.append([j["name"], j["email"], f["eventName"] + ": your judging", judge_itinerary(state, j["id"])])
    if kind == "feedback":
        for t in state["teams"]:
            rows.append([t["name"], t["email"], f["eventName"] + ": feedback from your judges", feedback_text(state, t["id"])])
    return to_csv(rows)


_ORDINAL_WORDS = ["first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth"]


def ordinal(n):
    if 1 <= n <= 10:
        return _ORDINAL_WORDS[int(n) - 1]
    t, u = js_mod(n, 100), js_mod(n, 10)
    return js_str(n) + ("th" if 11 <= t <= 13 else "st" if u == 1 else "nd" if u == 2 else "rd" if u == 3 else "th")


def _uid_base(f):
    return "fh-" + key(f["eventName"]).replace(" ", "-") + "-" + f["date"]


def events_for_team(state, team_id):
    f = state["format"]
    evs = []
    if not f["date"]:
        return evs
    t = next((x for x in state["teams"] if x["id"] == team_id), None)
    sched = state.get("schedule")
    row = sched["byTeam"].get(team_id) if sched else None
    base = _uid_base(f)
    if row:
        evs.append({"uid": base + "-" + team_id + "-heat@fair-hearing.invalid", "date": f["date"], "start": row["start"], "end": row["end"], "summary": f["eventName"] + ": " + t["name"] + " presents", "location": row["room"], "description": team_itinerary(state, team_id)})
    final = state.get("final")
    if final and team_id in final["order"]:
        k = final["order"].index(team_id)
        s = final["timing"]["slots"][k]
        evs.append({"uid": base + "-" + team_id + "-final@fair-hearing.invalid", "date": f["date"], "start": s["start"], "end": s["end"], "summary": f["eventName"] + ": " + t["name"] + " in the final", "location": final["room"], "description": "You present " + ordinal(k + 1) + " in the final."})
    return evs


def events_for_judge(state, judge_id):
    f = state["format"]
    evs = []
    if not f["date"]:
        return evs
    t_by_id = {t["id"]: t for t in state["teams"]}
    base = _uid_base(f)
    sched = state.get("schedule")
    for s in ((sched["byJudge"].get(judge_id) or []) if sched else []):
        evs.append({"uid": base + "-" + judge_id + "-s" + str(s["session"]) + "@fair-hearing.invalid", "date": f["date"], "start": s["start"], "end": s["end"], "summary": f["eventName"] + ": judging in " + s["room"] + (" (chair)" if s["chair"] else ""), "location": s["room"], "description": "\n".join(fmt_clock(x["start"]) + " " + t_by_id[x["teamId"]]["name"] for x in s["teams"])})
    final = state.get("final")
    if final and judge_id in final["panel"]:
        evs.append({"uid": base + "-" + judge_id + "-final@fair-hearing.invalid", "date": f["date"], "start": final["timing"]["start"], "end": final["timing"]["end"], "summary": f["eventName"] + ": final panel", "location": final["room"], "description": "\n".join(fmt_clock(final["timing"]["slots"][k]["start"]) + " " + t_by_id[tid]["name"] for k, tid in enumerate(final["order"]))})
    return evs


def events_for_all(state):
    f = state["format"]
    evs = []
    if not f["date"]:
        return evs
    t_by_id = {t["id"]: t for t in state["teams"]}
    j_by_id = {j["id"]: j for j in state["judges"]}
    base = _uid_base(f)
    for i, it in enumerate(js_or(f.get("items"), [])):
        evs.append({"uid": base + "-item" + str(i) + "@fair-hearing.invalid", "date": f["date"], "start": it["time"], "end": it["time"] + 15, "summary": it.get("label")})
    sched = state.get("schedule")
    if sched:
        for r in sched["rows"]:
            if not r["teamId"]:
                continue
            evs.append({"uid": base + "-" + r["teamId"] + "-heat@fair-hearing.invalid", "date": f["date"], "start": r["start"], "end": r["end"], "summary": t_by_id[r["teamId"]]["name"] + " (" + r["room"] + ")", "location": r["room"], "description": "Panel: " + ", ".join(j_by_id[j]["name"] for j in r["panel"])})
        for i, b in enumerate(sched["timing"]["breaks"]):
            evs.append({"uid": base + "-break" + str(i) + "@fair-hearing.invalid", "date": f["date"], "start": b["start"], "end": b["end"], "summary": b["label"]})
    final = state.get("final")
    if final:
        evs.append({"uid": base + "-final@fair-hearing.invalid", "date": f["date"], "start": final["timing"]["start"], "end": final["timing"]["end"], "summary": "Final (" + final["room"] + ")", "location": final["room"], "description": "\n".join(fmt_clock(final["timing"]["slots"][k]["start"]) + " " + t_by_id[tid]["name"] for k, tid in enumerate(final["order"]))})
    return evs


def _place_word(i):
    o = ordinal(i + 1)
    return o[0].upper() + o[1:]


def results_csv(state, rnd=None):
    res = state.get("finalResults") if rnd == "final" else state.get("heatResults")
    f = state["format"]
    if not res or not res["n"]:
        return to_csv([["No scores yet"]])
    ranked = rank_by(res, f["method"], f["tieBreak"])
    through = [] if rnd == "final" else (state["decision"]["through"] if state.get("decision") else [])
    head = (["Place", "Team", "Room", "Judges", "Fair score (judge tendencies allowed for)", "Plain average", "Standardised", "Judges\u2019 rankings (percentile)", "Typical judging noise (+/-)", "Result" if rnd == "final" else "Goes through"]
            + [c["name"] + " (mean of " + _to_string(c["max"]) + ")" for c in f["rubric"]])
    rows = [head]
    for i, t in enumerate(ranked):
        if rnd == "final":
            outcome = "Winner" if i == 0 else _place_word(i) + " place"
        else:
            outcome = "Yes" if t["teamId"] in through else ""
        if rnd == "final":
            room = state["final"]["room"] if state.get("final") else f["final"]["room"]
        else:
            room = state["roomOf"].get(t["teamId"]) or ""
        rows.append([i + 1, t["name"], room, t["n"], round1(t["adjusted"]), round1(t["raw"]), round1(t["z"]), round1(t["ranks"]), round1(t["se"]), outcome]
                    + ["" if t["criteria"].get(c["id"]) is None else round1(t["criteria"][c["id"]]) for c in f["rubric"]])
    return to_csv(rows)


def conflict_register_csv(state):
    t_by_id = {t["id"]: t for t in state["teams"]}
    j_by_id = {j["id"]: j for j in state["judges"]}
    rows = [["Judge", "Organisation", "Team", "Team institution", "Why", "Found by", "Status", "How it was handled"]]
    final = state.get("final")
    for c in state["conflicts"]:
        handled = "Dismissed by the organiser" if c["dismissed"] else "Kept off panels that hear this team"
        if not c["dismissed"] and final and any(r["judgeId"] == c["judgeId"] and r["teamId"] == c["teamId"] for r in final["recusals"]):
            handled = "Sits on the final panel but does not score this team"
        if not c["dismissed"] and state.get("drawInfo") and state.get("schedule"):
            row = state["schedule"]["byTeam"].get(c["teamId"])
            if row and c["judgeId"] in row["panel"]:
                handled = "STILL ON THE PANEL: fix the draw"
        rows.append([j_by_id[c["judgeId"]]["name"], j_by_id[c["judgeId"]]["organisation"], t_by_id[c["teamId"]]["name"], t_by_id[c["teamId"]]["institution"], "; ".join(c["reasons"]), "; ".join(c["sources"]), "Dismissed" if c["dismissed"] else "Applies", handled])
    return to_csv(rows)


def announcement(state):
    f = state["format"]
    t_by_id = {t["id"]: t for t in state["teams"]}

    def with_inst(tid):
        t = t_by_id[tid]
        return t["name"] + ((" (" + t["institution"] + ")") if t["institution"] else "")
    ranking = state.get("finalRanking")
    if ranking:
        lines = ["Results of the " + f["eventName"] + " final" + ((" (" + long_date(f["date"]) + ")") if f["date"] else "") + ":", ""]
        for i, tid in enumerate(ranking):
            lines.append(("Winners" if i == 0 else _place_word(i) + " place") + ": " + with_inst(tid))
        lines += ["", "Thank you to every team, to our judges and to everyone who helped on the day. Every team will receive written feedback from its judges."]
        return "\n".join(lines)
    final = state.get("final")
    if final and final["order"]:
        l2 = ["Finalists for the " + f["eventName"] + ", in the order they will present at " + fmt_clock(final["timing"]["start"]) + " in " + final["room"] + ":", ""]
        for i, tid in enumerate(final["order"]):
            l2.append(str(i + 1) + ". " + with_inst(tid))
        l2 += ["", "The order was drawn by lot. Well done to every team that presented today: written feedback from your judges will follow."]
        return "\n".join(l2)
    if state.get("decision"):
        l3 = ["Going through from the heats of the " + f["eventName"] + ":", ""]
        for tid in state["decision"]["through"]:
            l3.append("- " + t_by_id[tid]["name"])
        return "\n".join(l3)
    return "No results yet."


# Feedback for one team: its marks against the field and what its judges wrote.
def feedback_for(state, team_id):
    f = state["format"]
    res = state.get("heatResults")
    t = next((x for x in state["teams"] if x["id"] == team_id), None)
    if not t or not res:
        return None
    tr = next((x for x in res["teams"] if x["teamId"] == team_id), None)
    if not tr:
        return {"team": t, "scored": False}
    crit = []
    for c in f["rubric"]:
        vals = sorted((v for v in (x["criteria"].get(c["id"]) for x in res["teams"]) if v is not None), key=functools.cmp_to_key(lambda a, b: a - b))
        n = len(vals)
        med = (vals[(n - 1) // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2) if n else None
        q1 = vals[js_floor((n - 1) * 0.25)] if n else None
        q3 = vals[js_ceil((n - 1) * 0.75)] if n else None
        mine = tr["criteria"].get(c["id"])
        if mine is None:
            label = ""
        elif mine >= q3 and mine - med >= c["max"] / 10:
            label = "strength"
        elif mine <= q1 and med - mine >= c["max"] / 10:
            label = "to work on"
        else:
            label = ""
        crit.append({"id": c["id"], "name": c["name"], "max": c["max"], "mine": mine, "median": med, "label": label})
    ranked = rank_by(res, f["method"], f["tieBreak"])
    place = [x["teamId"] for x in ranked].index(team_id) + 1
    comments = []
    j_by_id = {j["id"]: j for j in state["judges"]}
    for i, x in enumerate(tr["judges"]):
        if x["comment"]:
            who = ("Judge " + str(i + 1)) if js_truthy(f["anonymiseJudges"]) else (j_by_id[x["judgeId"]]["name"] if j_by_id.get(x["judgeId"]) else "Judge")
            comments.append({"who": who, "text": x["comment"]})
    decision = state.get("decision")
    through = (team_id in decision["through"]) if decision else decision
    ranking = state.get("finalRanking")
    final_place = (ranking.index(team_id) + 1 if team_id in ranking else 0) if ranking else 0
    return {"team": t, "scored": True, "place": place, "of": len(ranked), "through": through, "finalPlace": final_place, "fair": tr["adjusted"], "raw": tr["raw"],
            "criteria": crit, "comments": comments, "judges": tr["n"], "room": state["roomOf"].get(team_id) or ""}


def feedback_text(state, team_id):
    fb = feedback_for(state, team_id)
    f = state["format"]
    if not fb:
        return ""
    if not fb["scored"]:
        return fb["team"]["name"] + ": no scores were recorded for this team."
    lines = ["Feedback for " + fb["team"]["name"] + ", " + f["eventName"] + ((" (" + long_date(f["date"]) + ")") if f["date"] else ""), ""]
    lines.append("You presented in " + (fb["room"] or "the heats") + " to " + plural(fb["judges"], "judge") + ". You placed " + ordinal(fb["place"]) + " of " + str(fb["of"]) + " in the heats"
                 + ((" and went through to the final" + ((", finishing " + ordinal(fb["finalPlace"])) if fb["finalPlace"] else "")) if fb["through"] else "") + ".")
    lines.append("")
    lines.append("Your marks against the median team:")
    for c in fb["criteria"]:
        if c["mine"] is None:
            continue
        lines.append("- " + c["name"] + ": " + fmt1(c["mine"]) + " out of " + _to_string(c["max"]) + " (median " + fmt1(c["median"]) + ")" + ((", " + c["label"]) if c["label"] else ""))
    if fb["comments"]:
        lines += ["", "What your judges wrote:"]
        for c in fb["comments"]:
            lines.append("- " + c["who"] + ": " + c["text"])
    return "\n".join(lines)


def _json_copy(v):
    # JSON.parse(JSON.stringify(v)): non-finite numbers become null, keys go in JavaScript order
    if isinstance(v, dict):
        return {(k if isinstance(k, str) else _to_string(k)): _json_copy(v[k]) for k in js_keys(v)}
    if isinstance(v, (list, tuple)):
        return [_json_copy(x) for x in v]
    if isinstance(v, float) and (v != v or v in (_INF, -_INF)):
        return None
    return v


def _stringify(v, indent=""):
    # JSON.stringify(v, null, 2), byte for byte. json.dumps escapes strings exactly
    # as JavaScript does; numbers go through js_str so that 0.00001 is not 1e-05.
    if v is None:
        return "null"
    if v is True:
        return "true"
    if v is False:
        return "false"
    if _is_num(v):
        if isinstance(v, float) and (v != v or v in (_INF, -_INF)):
            return "null"
        return js_str(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    inner = indent + "  "
    if isinstance(v, (list, tuple)):
        if not v:
            return "[]"
        return "[\n" + ",\n".join(inner + _stringify(x, inner) for x in v) + "\n" + indent + "]"
    if isinstance(v, dict):
        if not v:
            return "{}"
        parts = [inner + json.dumps(_to_string(k), ensure_ascii=False) + ": " + _stringify(v[k], inner) for k in js_keys(v)]
        return "{\n" + ",\n".join(parts) + "\n" + indent + "}"
    return "null"


def save_project(project):
    p = _json_copy(project)
    p["app"] = "fair-hearing"
    p["version"] = VERSION
    return _stringify(p)


def _reject_constant(name):
    raise ValueError("not JSON: " + name)


def _string_values(c):
    return {k: v for k, v in c.items() if isinstance(v, str)} if isinstance(c, dict) else {}


def load_project(text):
    try:
        raw = _to_string(text)
        if raw[:1] == "\ufeff":
            raw = raw[1:]
        p = json.loads(raw, parse_constant=_reject_constant)
    except (ValueError, TypeError, RecursionError):
        raise ValueError("This is not a Fair hearing project file (it is not valid JSON).") from None
    if not js_truthy(p) or not isinstance(p, dict) or p.get("app") != "fair-hearing":
        raise ValueError("This file is not a Fair hearing project file.")
    if js_num(p.get("version")) > VERSION:
        raise ValueError("This project was saved by a newer version of Fair hearing.")
    e = empty_project()
    e["format"] = normalise_format(p.get("format"))
    src = js_or(p.get("sources"), {})
    e["sources"] = {
        "teams": _to_string(js_or(_get(src, "teams"), "")),
        "judges": _to_string(js_or(_get(src, "judges"), "")),
        "scores": [{"name": _to_string(js_or(_get(f, "name"), "scores.csv")), "text": _to_string(js_or(_get(f, "text"), ""))} for f in js_or(_get(src, "scores"), [])],
        "teamsColumns": _string_values(_get(src, "teamsColumns")),
        "judgesColumns": _string_values(_get(src, "judgesColumns")),
    }
    conflicts = js_or(p.get("conflicts"), {})
    e["conflicts"] = {"add": list(js_or(_get(conflicts, "add"), [])), "dismiss": list(js_or(_get(conflicts, "dismiss"), []))}
    e["draw"] = js_or(p.get("draw"), None)
    final = js_or(p.get("final"), {})
    e["final"] = {"panel": list(js_or(_get(final, "panel"), [])), "finalists": js_or(_get(final, "finalists"), None)}
    raw_day = p.get("dayOf")
    day = raw_day if (js_truthy(raw_day) and isinstance(raw_day, (dict, list))) else {}
    withdrawn = _get(day, "withdrawn")
    judges = _get(day, "judges")
    e["dayOf"] = {
        "withdrawn": [{"teamId": w["teamId"], "room": w.get("room") if _is_num(w.get("room")) else None, "slot": w.get("slot") if _is_num(w.get("slot")) else None}
                      for w in (withdrawn if isinstance(withdrawn, list) else []) if isinstance(w, dict) and isinstance(w.get("teamId"), str)],
        "judges": [{"judgeId": c["judgeId"], "absent": js_truthy(c.get("absent")), "from": c.get("from") if _is_num(c.get("from")) else None,
                    "until": c.get("until") if _is_num(c.get("until")) else None}
                   for c in (judges if isinstance(judges, list) else []) if isinstance(c, dict) and isinstance(c.get("judgeId"), str)],
    }
    e["savedAt"] = js_or(p.get("savedAt"), "")
    return e
