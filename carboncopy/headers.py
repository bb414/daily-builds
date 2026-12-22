"""Header blocks, encoded words, parameters, addresses and dates."""

import re

from . import core
from .core import DOT, WS, rx, trim, squash


def find_header_end(b, start, end=None):
    """Where the header block ends: (header_end, body_start)."""
    end = len(b) if end is None else end
    if b[start:start + 2] == b'\r\n':
        return start, start + 2
    if b[start:start + 1] == b'\n':
        return start, start + 1
    i = b.find(b'\n\n', start, end + 1)
    k = b.find(b'\n\r\n', start, end + 2)
    if k >= 0 and (i < 0 or k < i):
        return k + 1, k + 3
    if i >= 0:
        return i + 1, i + 2
    return end, end


def header_text(data):
    data = bytes(data)
    if not core.has_high_bytes(data):
        return core.latin1(data)
    if core.is_valid_utf8(data):
        return core.get_decoder('utf-8')(data)
    return core.get_decoder('windows-1252')(data)


class Header:
    __slots__ = ('name', 'lname', 'value')

    def __init__(self, name, value):
        self.name, self.lname, self.value = name, name.lower(), value

    def __repr__(self):
        return 'Header(%r, %r)' % (self.name, self.value)


_NAME = re.compile(r'[!-9;-~]+')
_LINES = re.compile(r'\r?\n')


def _no_cr(s):
    return s[:-1] if s.endswith('\r') else s


def parse_header_text(text):
    """A header block as an ordered list of Header(name, lname, value)."""
    out = []
    for k, line in enumerate(_LINES.split(text)):
        if not line:
            continue
        if line[0] in ' \t' and out:
            out[-1].value += _no_cr(line)
            continue
        colon = line.find(':')
        if colon > 0 and _NAME.fullmatch(trim(line[:colon])):
            out.append(Header(trim(line[:colon]), _no_cr(line[colon + 1:])))
        elif k == 0 and line.startswith('From '):
            continue  # a mbox separator left at the top of a saved message
        elif out:
            out[-1].value += ' ' + trim(line)
    for h in out:
        h.value = trim(h.value)
    return out


def header_get(headers, lname):
    for h in headers:
        if h.lname == lname:
            return h.value
    return None


def header_all(headers, lname):
    return [h.value for h in headers if h.lname == lname]


def q_decode(s):
    u = core.units(s)
    out = bytearray()
    i = 0
    while i < len(u):
        c = u[i]
        if c == 95:
            out.append(32)
        elif c == 61 and i + 2 < len(u) and core.hex_val(u[i + 1]) >= 0 and core.hex_val(u[i + 2]) >= 0:
            out.append(core.hex_val(u[i + 1]) << 4 | core.hex_val(u[i + 2]))
            i += 2
        else:
            out.append(c & 0xFF)
        i += 1
    return bytes(out)


_WORD = re.compile(r'=\?([^?' + WS + r']+)\?([bBqQ])\?([^?' + WS + r']*)\?=')
_GAP = re.compile(r'[ \t\r\n]*')


def decode_words(s):
    """RFC 2047 encoded words. Adjacent words in the same character set are
    joined as bytes first, because mail programs often split one character across two."""
    if not s or '=?' not in s:
        return s or ''
    out, last, pending = [], 0, None

    def flush():
        if pending:
            out.append(core.decode_text(b''.join(pending[1]), pending[0])[0])
        return None

    for m in _WORD.finditer(s):
        between = s[last:m.start()]
        if not (pending and _GAP.fullmatch(between)):
            pending = flush()
            out.append(between)
        charset = m.group(1).split('*')[0]
        data = core.base64_decode(m.group(3))[0] if m.group(2).upper() == 'B' else q_decode(m.group(3))
        if pending and core.normalise_charset(pending[0]) == core.normalise_charset(charset):
            pending[1].append(data)
        else:
            pending = flush()
            pending = (charset, [data])
        last = m.end()
    flush()
    return ''.join(out) + s[last:]


_ESCAPED = re.compile(r'\\(' + DOT + ')')


def unquote(v):
    v = trim(v)
    if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
        v = v[1:-1]
    elif v[:1] == '"':
        v = v[1:]
    return _ESCAPED.sub(r'\1', v)


def pct_bytes(s):
    """%XX escapes as bytes, everything else as UTF-8. (The model encodes one UTF-16 unit at a
    time, which turns a raw character outside the BMP into two U+FFFD; here it stays whole.)"""
    out = bytearray()
    i = 0
    while i < len(s):
        if s[i] == '%' and i + 2 < len(s) and core.hex_val(ord(s[i + 1])) >= 0 and core.hex_val(ord(s[i + 2])) >= 0:
            out.append(core.hex_val(ord(s[i + 1])) << 4 | core.hex_val(ord(s[i + 2])))
            i += 3
            continue
        out += core.utf8_bytes(s[i])
        i += 1
    return bytes(out)


_CONT = re.compile(r'([^*]+)\*([0-9]+)(\*?)')
_PARAM_SPECIAL = re.compile(r'["\\;]')
_WS_ALL = re.compile('[' + WS + ']+')


def parse_params(value):
    """Content-Type and Content-Disposition: the main value and its parameters,
    including RFC 2231 continuations and character sets. Returns (value, params)."""
    value = value or ''
    parts, cur, q, i = [], [], False, 0
    while i < len(value):
        j = _PARAM_SPECIAL.search(value, i)  # characters in between change nothing
        j = j.start() if j else len(value)
        cur.append(value[i:j])
        if j == len(value):
            break
        ch, i = value[j], j + 1
        if q and ch == '\\':
            cur.append(ch + value[i:i + 1])
            i += 1
            continue
        if ch == '"':
            q = not q
        if ch == ';' and not q:
            parts.append(''.join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append(''.join(cur))
    main = _WS_ALL.sub('', trim(parts.pop(0)).lower())
    plain, star, cont = {}, {}, {}
    for p in parts:
        eq = p.find('=')
        if eq < 0:
            continue
        k = trim(p[:eq]).lower()
        v = trim(p[eq + 1:])
        if v[:1] == '"':
            v = unquote(v)
        m = _CONT.fullmatch(k)
        if m:
            cont.setdefault(m.group(1), {})[int(m.group(2))] = (v, bool(m.group(3)))
        elif k.endswith('*'):
            bits = v.split("'")
            if len(bits) >= 3:
                star[k[:-1]] = core.decode_text(pct_bytes("'".join(bits[2:])), bits[0] or 'utf-8')[0]
            else:
                star[k[:-1]] = core.decode_text(pct_bytes(v), 'utf-8')[0]
        elif k not in plain:
            plain[k] = decode_words(v)
    params = dict(plain)
    params.update(star)
    for name, pieces in cont.items():
        charset, chunks = 'utf-8', []
        for j, n in enumerate(sorted(pieces)):
            v, is_enc = pieces[n]
            if is_enc:
                if j == 0:
                    bits = v.split("'")
                    if len(bits) >= 3:
                        charset, v = bits[0] or 'utf-8', "'".join(bits[2:])
                chunks.append(pct_bytes(v))
            else:
                chunks.append(core.utf8_bytes(v))
        params[name] = decode_words(core.decode_text(b''.join(chunks), charset)[0])
    return main, params


class Address:
    __slots__ = ('name', 'address')

    def __init__(self, name='', address=''):
        self.name, self.address = name, address

    def __repr__(self):
        return 'Address(%r, %r)' % (self.name, self.address)

    def __eq__(self, other):
        return isinstance(other, Address) and (self.name, self.address) == (other.name, other.address)


_ADDR_SPECIAL = re.compile(r'["\\()<>,;:]')


def parse_address_list(value):
    """Address lists: "Name" <a@b>, a@b (Name), groups, undisclosed-recipients:;"""
    out = []
    if not value:
        return out
    cur, q, angle, comment = [], False, 0, 0

    def finish():
        one = parse_mailbox(''.join(cur))
        if one:
            out.append(one)
        cur.clear()

    i = 0
    while i < len(value):
        j = _ADDR_SPECIAL.search(value, i)  # characters in between are simply added
        j = j.start() if j else len(value)
        cur.append(value[i:j])
        if j == len(value):
            break
        ch, i = value[j], j + 1
        if q:
            cur.append(ch)
            if ch == '\\':
                cur.append(value[i:i + 1])
                i += 1
            elif ch == '"':
                q = False
            continue
        if comment:
            cur.append(ch)
            if ch == '(':
                comment += 1
            elif ch == ')':
                comment -= 1
            continue
        if ch == '"':
            q = True
            cur.append(ch)
            continue
        if ch == '(':
            comment = 1
            cur.append(ch)
            continue
        if ch == '<':
            angle += 1
        if ch == '>':
            angle = max(0, angle - 1)
        if not angle and ch in ',;':
            finish()
            continue
        if not angle and ch == ':' and '@' not in ''.join(cur):
            cur.clear()  # a group name
            continue
        cur.append(ch)
    finish()
    return out


_HAS_WS = re.compile('[' + WS + ']')
_ROUTE = re.compile(r'\A@[^:]+:')


def parse_mailbox(s):
    s = trim(s)
    if not s:
        return None
    comments, bare, cbuf = [], [], []
    q, depth = False, 0
    i, n = 0, len(s)
    while i < n:
        ch = s[i]
        i += 1
        if depth:
            if ch == '(':
                depth += 1
            if ch == ')':
                depth -= 1
                if not depth:
                    comments.append(''.join(cbuf))
                    cbuf = []
                    continue
            cbuf.append(ch)
            continue
        if not q and ch == '(':
            depth = 1
            continue
        if q and ch == '\\':
            bare.append(ch + s[i:i + 1])
            i += 1
            continue
        if ch == '"':
            q = not q
        bare.append(ch)
    bare = ''.join(bare)
    lt = bare.rfind('<')
    if lt >= 0:
        gt = bare.find('>', lt)
        address = trim(bare[lt + 1:] if gt < 0 else bare[lt + 1:gt])
        address = _ROUTE.sub('', address)
        name = unquote(trim(bare[:lt]))
    else:
        address = trim(bare.replace('"', ''))
        name = trim(' '.join(comments))
    if not address and not name:
        return None
    if '@' not in address and lt < 0:
        name, address = unquote(trim(bare)), ''
    name = squash(decode_words(name))
    if name == address:
        name = ''
    return Address(name, address)


def format_address(a):
    if not a:
        return ''
    if a.name and a.address:
        return a.name + ' <' + a.address + '>'
    return a.name or a.address or ''


MONTHS = {'jan': 0, 'feb': 1, 'mar': 2, 'apr': 3, 'may': 4, 'jun': 5, 'jul': 6, 'aug': 7, 'sep': 8, 'oct': 9, 'nov': 10, 'dec': 11}
ZONES = {
    'ut': 0, 'utc': 0, 'gmt': 0, 'z': 0, 'est': -300, 'edt': -240, 'cst': -360, 'cdt': -300, 'mst': -420, 'mdt': -360,
    'pst': -480, 'pdt': -420, 'bst': 60, 'cet': 60, 'cest': 120, 'met': 60, 'mest': 120, 'eet': 120, 'eest': 180,
}


def zone_minutes(z):
    if not z:
        return None
    m = re.fullmatch(r'([+-])([0-9]{2}):?([0-9]{2})', z)
    if m:
        v = int(m.group(2)) * 60 + int(m.group(3))
        return -v if m.group(1) == '-' else v
    return ZONES.get(z.lower())


def full_year(y):
    y = int(y)
    if y < 50:
        return 2000 + y
    if y < 1000:
        return 1900 + y
    return y


S_ = '[' + WS + ']'
_DATE1 = rx(r'([0-9]{1,2})[ -]([A-Za-z]{3})[A-Za-z]*\.?[ -]([0-9]{2,4}),? ([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?(?:\.[0-9]+)?'
            + S_ + r'*([+-][0-9]{2}:?[0-9]{2}|[A-Za-z]{1,5})?')
_DATE2 = rx(r'([A-Za-z]{3})[A-Za-z]* +([0-9]{1,2}) +([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))? +(?:([+-][0-9]{4}|[A-Z]{2,5}) +)?([0-9]{4})')
_DATE3 = rx(r'([A-Za-z]{3})[A-Za-z]*\.? ([0-9]{1,2}),? ([0-9]{4}),? ([0-9]{1,2}):([0-9]{2})(?::([0-9]{2}))?' + S_
            + r'*([+-][0-9]{2}:?[0-9]{2}|[A-Za-z]{1,5})?')
_DATE4 = rx(r'([0-9]{4})-([0-9]{2})-([0-9]{2})[T ]([0-9]{2}):([0-9]{2})(?::([0-9]{2}))?(?:\.[0-9]+)?' + S_
            + r'*(Z|[+-][0-9]{2}:?[0-9]{2})?')


def parse_date(value):
    """Returns (ms, offset in minutes east of UTC, guessed) or None."""
    if not value:
        return None
    s = squash(re.sub(r'\([^)]*\)', ' ', str(value)))
    guessed = False
    m = _DATE1.search(s)
    if m:
        d, mo, y, h, mi, sec, zone = m.groups()
    else:
        m = _DATE2.search(s)
        if m:
            mo, d, h, mi, sec, zone, y = m.groups()
            guessed = not zone
        else:
            m = _DATE3.search(s)
            if m:
                mo, d, y, h, mi, sec, zone = m.groups()
                guessed = True
            else:
                m = _DATE4.search(s)
                if not m:
                    return None
                y, mo, d, h, mi, sec, zone = m.groups()
                mo = int(mo) - 1
                guessed = True
    month = MONTHS.get(mo.lower()) if isinstance(mo, str) else mo
    if month is None:
        return None
    offset = zone_minutes(zone)
    if offset is None:
        offset, guessed = 0, True
    ms = core.date_utc(full_year(y), month, int(d), int(h), int(mi), int(sec or 0))
    if ms is None or int(d) < 1 or int(d) > 31 or int(h) > 23 or int(mi) > 59:
        return None
    if core.time_parts(ms)[2] != int(d):  # 31 February and the like
        return None
    return ms - offset * 60000, offset, guessed


def local_parts(ms, offset):
    """The date as the sender's clock showed it: dict(date, time, seconds, zone)."""
    y, mo, d, h, mi, s, _, _ = core.time_parts(ms + offset * 60000)
    a = abs(offset)
    return {'date': '%d-%02d-%02d' % (y, mo, d), 'time': '%02d:%02d' % (h, mi), 'seconds': '%02d' % s,
            'zone': ('-' if offset < 0 else '+') + '%02d%02d' % (a // 60, a % 60)}


DAY_NAMES = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def rfc2822_date(ms, offset):
    y, mo, d, _, _, _, _, wd = core.time_parts(ms + offset * 60000)
    p = local_parts(ms, offset)
    return '%s, %d %s %d %s:%s %s' % (DAY_NAMES[wd], d, MONTH_NAMES[mo - 1], y, p['time'], p['seconds'], p['zone'])
