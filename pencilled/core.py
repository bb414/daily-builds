"""Core helpers: calendar arithmetic on plain day numbers, text decoding and
hashing for stable event IDs (a port of src/model/00-core.js).

Day numbers count days since 1970-01-01; times of day are minutes.
"""

import base64
import collections
import unicodedata

from .jscompat import (UNDEF, at, code_units, from_code_units, jdiv, jfloor, jmod, js_round, js_str,
                       jsslice, replace, rx, trim, truthy)

MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July',
          'August', 'September', 'October', 'November', 'December']
MON3 = [m[:3] for m in MONTHS]
WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']
WD3 = [w[:3] for w in WEEKDAYS]

YMD = collections.namedtuple('YMD', 'y m d')


def pad2(n):
    if n is None:
        return '0null'
    return ('0' if n < 10 else '') + js_str(n)


def pad4(n):
    return ('000' + js_str(n))[-4:]


def day_num(y, m, d):
    """Days since 1970-01-01 for a proleptic Gregorian date (Howard Hinnant's algorithm)."""
    y -= 1 if m <= 2 else 0
    era = jfloor(jdiv(y, 400))
    yoe = y - era * 400
    mp = jmod(m + 9, 12)
    doy = jfloor(jdiv(153 * mp + 2, 5)) + d - 1
    doe = yoe * 365 + jfloor(jdiv(yoe, 4)) - jfloor(jdiv(yoe, 100)) + doy
    return era * 146097 + doe - 719468


def from_day_num(z):
    z += 719468
    era = jfloor(jdiv(z, 146097))
    doe = z - era * 146097
    yoe = jfloor(jdiv(doe - jfloor(jdiv(doe, 1460)) + jfloor(jdiv(doe, 36524)) - jfloor(jdiv(doe, 146096)), 365))
    y = yoe + era * 400
    doy = doe - (365 * yoe + jfloor(jdiv(yoe, 4)) - jfloor(jdiv(yoe, 100)))
    mp = jfloor(jdiv(5 * doy + 2, 153))
    d = doy - jfloor(jdiv(153 * mp + 2, 5)) + 1
    m = mp + 3 if mp < 10 else mp - 9
    return YMD(y + 1 if m <= 2 else y, m, d)


def weekday(dn):
    """0 = Monday ... 6 = Sunday."""
    return jmod(jmod(dn, 7) + 7 + 3, 7)


def is_leap(y):
    return (y % 4 == 0 and y % 100 != 0) or y % 400 == 0


def days_in_month(y, m):
    return at([31, 29 if is_leap(y) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], m - 1)


def valid_date(y, m, d):
    if m is None or d is None:
        return False
    if y is None:
        y = 0
    dim = days_in_month(y, m)
    return 1 <= m <= 12 and d >= 1 and dim is not None and d <= dim


def monday_of(dn):
    return dn - weekday(dn)


def nth_weekday(y, m, wd, n):
    """The nth (1..5) or last (-1) given weekday (0 = Monday) of a month."""
    if n > 0:
        first = day_num(y, m, 1)
        return first + jmod(wd - weekday(first) + 7, 7) + (n - 1) * 7
    last = day_num(y, m, days_in_month(y, m))
    return last - jmod(weekday(last) - wd + 7, 7) + (n + 1) * 7


def iso_date(dn):
    p = from_day_num(dn)
    return pad4(p.y) + '-' + pad2(p.m) + '-' + pad2(p.d)


def uk_date(dn):
    p = from_day_num(dn)
    return pad2(p.d) + '/' + pad2(p.m) + '/' + pad4(p.y)


def us_date(dn):
    p = from_day_num(dn)
    return pad2(p.m) + '/' + pad2(p.d) + '/' + pad4(p.y)


def hm(minutes):
    if minutes is None:
        minutes = 0
    return pad2(jfloor(jdiv(minutes, 60))) + ':' + pad2(jmod(minutes, 60))


def hm12(minutes):
    if minutes is None:
        minutes = 0
    h, mi = jfloor(jdiv(minutes, 60)), jmod(minutes, 60)
    h12 = 12 if jmod(h, 12) == 0 else jmod(h, 12)
    return js_str(h12) + ':' + pad2(mi) + (' AM' if h < 12 else ' PM')


def _undef_text(lst, i):
    v = at(lst, i)
    return 'undefined' if v is None else v


def short_date(dn, with_year=False):
    """'Mon 4 Jan' and 'Mon 4 Jan 2027'."""
    p = from_day_num(dn)
    return (_undef_text(WD3, weekday(dn)) + ' ' + js_str(p.d) + ' ' + _undef_text(MON3, p.m - 1)
            + (' ' + js_str(p.y) if with_year else ''))


def long_date(dn):
    p = from_day_num(dn)
    return _undef_text(WEEKDAYS, weekday(dn)) + ' ' + js_str(p.d) + ' ' + _undef_text(MONTHS, p.m - 1) + ' ' + js_str(p.y)


def time_range(ev):
    """A short, friendly time: 07:00 stays 07:00 so columns line up."""
    if ev.get('allDay'):
        return 'all day'
    s = hm(ev.get('start'))
    if ev.get('end') is not None:
        s += '\u2013' + hm(ev['end']) + (' (next day)' if ev['endDay'] > ev['day'] else '')
    return s


def duration_minutes(ev):
    if ev.get('allDay') or ev.get('end') is None:
        return 0
    return (ev['endDay'] - ev['day']) * 1440 + ev['end'] - ev['start']


def hours_text(minutes):
    total = js_round(minutes)
    h, m = jfloor(jdiv(total, 60)), jmod(total, 60)
    if not truthy(m):
        return js_str(h) + (' hour' if h == 1 else ' hours')
    if not truthy(h):
        return js_str(m) + (' minute' if m == 1 else ' minutes')
    if m == 30:
        return js_str(h) + '\u00bd hours'
    return js_str(h) + 'h ' + pad2(m) + 'm'


def plural(n, one, many=None):
    return js_str(n) + ' ' + (one if n == 1 else (many or one + 's'))


_TIDY_SPACES = rx('[\\u00a0\\u2000-\\u200b\\u202f\\u205f\\u3000]', 'g')


def tidy(s):
    """Display text keeps its own dashes and quotes; only spacing is tidied."""
    t = '' if s is None or s is UNDEF else js_str(s)
    return trim(_CLEAN_WS.sub(' ', _TIDY_SPACES.sub(' ', t)))


_CLEAN_SPACES = rx('[\\u2000-\\u200b\\u202f\\u205f\\u3000]')
_CLEAN_DASHES = rx('[\\u2010-\\u2015\\u2212]')
_CLEAN_WS = rx('\\s+')


def clean(s):
    """Text for reading: dashes become hyphens so "7\u20133" reads like "7-3"."""
    t = '' if s is None or s is UNDEF else js_str(s)
    t = t.replace('\u00a0', ' ')
    t = _CLEAN_SPACES.sub(' ', t)
    t = _CLEAN_DASHES.sub('-', t)
    t = _CLEAN_WS.sub(' ', t)
    return trim(t)


def lower(s):
    return clean(s).lower()


def _to36(n):
    if n == 0:
        return '0'
    digits = '0123456789abcdefghijklmnopqrstuvwxyz'
    out = []
    while n:
        n, r = divmod(n, 36)
        out.append(digits[r])
    return ''.join(reversed(out))


def hash_text(s):
    """32-bit FNV-1a, twice with different seeds, as 13 base-36 characters: stable IDs.

    The text is read in UTF-16 code units, as charCodeAt reads it.
    """
    h1 = 0x811c9dc5
    h2 = 0x01000193 ^ 0x5bd1e995
    for c in code_units(s):
        h1 = ((h1 ^ c) * 0x01000193) & 0xffffffff
        h2 = ((h2 ^ c) * 0x01000193) & 0xffffffff
        h2 = (h2 ^ (h2 >> 15)) & 0xffffffff
    return (_to36(h1) + '000000')[:7] + (_to36(h2) + '000000')[:6]


_COMBINING = rx('[\\u0300-\\u036f]', 'g')
_NON_ALNUM = rx('[^a-z0-9]+', 'g')
_EDGE_DASHES = rx('^-+|-+$', 'g')
_TRAILING_DASHES = rx('-+$')


def slug(s):
    t = unicodedata.normalize('NFKD', clean(s))
    t = _COMBINING.sub('', t).lower()
    t = _NON_ALNUM.sub('-', t)
    t = _EDGE_DASHES.sub('', t)
    return _TRAILING_DASHES.sub('', jsslice(t, 0, 60)) or 'calendar'


# --- bytes to text ------------------------------------------------------------------
# Files arrive as UTF-8, UTF-8 with a byte order mark, UTF-16 (Excel's
# "Unicode text") or an old Windows code page.
CP1252 = [0x20ac, 0, 0x201a, 0x0192, 0x201e, 0x2026, 0x2020, 0x2021, 0x02c6, 0x2030, 0x0160, 0x2039, 0x0152, 0, 0x017d, 0,
          0, 0x2018, 0x2019, 0x201c, 0x201d, 0x2022, 0x2013, 0x2014, 0x02dc, 0x2122, 0x0161, 0x203a, 0x0153, 0, 0x017e, 0x0178]
_CP1252_MAP = {c: chr(CP1252[c - 0x80] or c) for c in range(0x80, 0xa0)}


def utf8_decode(b, start=0):
    """The model's lenient UTF-8 reader: a stray byte becomes U+FFFD, and
    sequences a strict decoder refuses (overlong forms, surrogates) are
    decoded arithmetically, as the JavaScript does."""
    b = bytes(b)
    if start:
        b = b[start:]
    try:
        return b.decode('utf-8')
    except UnicodeDecodeError:
        pass
    units = []
    i, n = 0, len(b)
    while i < n:
        c = b[i]
        if c < 0x80:
            cp = c
            i += 1
        elif 0xc2 <= c < 0xe0 and i + 1 < n:
            cp = ((c & 0x1f) << 6) | (b[i + 1] & 0x3f)
            i += 2
        elif 0xe0 <= c < 0xf0 and i + 2 < n:
            cp = ((c & 0x0f) << 12) | ((b[i + 1] & 0x3f) << 6) | (b[i + 2] & 0x3f)
            i += 3
        elif 0xf0 <= c < 0xf5 and i + 3 < n:
            cp = ((c & 0x07) << 18) | ((b[i + 1] & 0x3f) << 12) | ((b[i + 2] & 0x3f) << 6) | (b[i + 3] & 0x3f)
            i += 4
        else:
            cp = 0xfffd
            i += 1
        if cp > 0xffff:
            cp -= 0x10000
            units.append((0xd800 + (cp >> 10)) & 0xffff)
            units.append(0xdc00 + (cp & 0x3ff))
        else:
            units.append(cp)
    return from_code_units(units)


def valid_utf8(b, start=0):
    i, n = start, len(b)
    while i < n:
        c = b[i]
        if c < 0x80:
            i += 1
            continue
        if 0xc2 <= c < 0xe0:
            k = 1
        elif 0xe0 <= c < 0xf0:
            k = 2
        elif 0xf0 <= c < 0xf5:
            k = 3
        else:
            return False
        for j in range(1, k + 1):
            if i + j >= n or (b[i + j] & 0xc0) != 0x80:
                return False
        i += k + 1
    return True


def utf16_decode(b, start, little):
    end = start + ((len(b) - start) // 2) * 2
    return bytes(b[start:end]).decode('utf-16-le' if little else 'utf-16-be', 'surrogatepass')


def cp1252_decode(b):
    return bytes(b).decode('latin-1').translate(_CP1252_MAP)


def decode_text(b):
    """Returns {'text', 'encoding'}."""
    b = bytes(b)
    if len(b) >= 3 and b[0] == 0xef and b[1] == 0xbb and b[2] == 0xbf:
        return {'text': utf8_decode(b, 3), 'encoding': 'UTF-8 (with byte order mark)'}
    if len(b) >= 2 and b[0] == 0xff and b[1] == 0xfe:
        return {'text': utf16_decode(b, 2, True), 'encoding': 'UTF-16'}
    if len(b) >= 2 and b[0] == 0xfe and b[1] == 0xff:
        return {'text': utf16_decode(b, 2, False), 'encoding': 'UTF-16'}
    # UTF-16 without a mark: every other byte zero in the first stretch.
    zero_odd = zero_even = 0
    probe = min(len(b), 400)
    for i in range(probe):
        if b[i] == 0:
            if i % 2:
                zero_odd += 1
            else:
                zero_even += 1
    if probe > 8 and zero_odd > probe / 4 and zero_even < probe / 50:
        return {'text': utf16_decode(b, 0, True), 'encoding': 'UTF-16'}
    if probe > 8 and zero_even > probe / 4 and zero_odd < probe / 50:
        return {'text': utf16_decode(b, 0, False), 'encoding': 'UTF-16'}
    if valid_utf8(b, 0):
        return {'text': utf8_decode(b, 0), 'encoding': 'UTF-8'}
    return {'text': cp1252_decode(b), 'encoding': 'Windows-1252 (an older Windows code page)'}


def utf8_encode(s):
    """Text to UTF-8 bytes; a lone surrogate is written as three bytes, as the JS does."""
    return s.encode('utf-8', 'surrogatepass')


def base64_encode(b):
    return base64.b64encode(bytes(b)).decode('ascii')


_B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'


def base64_decode(s):
    clean64 = replace('[^A-Za-z0-9+/]', s, '', 'g')
    out = bytearray()
    bits = acc = 0
    for ch in clean64:
        acc = ((acc << 6) | _B64.index(ch)) & 0xffffffff
        bits += 6
        if bits >= 8:
            bits -= 8
            out.append((acc >> bits) & 0xff)
    return bytes(out)


def file_ext(name):
    m = rx('\\.([a-z0-9]+)$', 'i').search(name or '')
    return m.group(1).lower() if m else ''


def base_name(name):
    return replace('^.*[\\\\/]', js_str(name or ''), '')


def stem(name):
    return replace('\\.[a-z0-9]+$', base_name(name), '', 'i')
