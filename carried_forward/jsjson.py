"""JSON written exactly as JavaScript's JSON.stringify writes it, so the
companion's dump can be compared with the browser app's byte for byte:
numbers as JavaScript prints them (15 not 15.0, 1e-7 not 1e-07), strings as
UTF-16 code units with lone surrogates escaped, and the same indentation.
"""

from .jscompat import is_num, num_str

_ESC = {'"': '\\"', '\\': '\\\\', '\b': '\\b', '\f': '\\f', '\n': '\\n', '\r': '\\r', '\t': '\\t'}


def quote(s):
    """A string (UTF-16 code units) as a JSON string literal."""
    out = ['"']
    n = len(s)
    i = 0
    while i < n:
        ch = s[i]
        c = ord(ch)
        if ch in _ESC:
            out.append(_ESC[ch])
        elif c < 0x20:
            out.append('\\u%04x' % c)
        elif 0xd800 <= c <= 0xdbff:
            if i + 1 < n and 0xdc00 <= ord(s[i + 1]) <= 0xdfff:
                d = ord(s[i + 1])
                out.append(chr(0x10000 + ((c - 0xd800) << 10) + (d - 0xdc00)))
                i += 1
            else:
                out.append('\\u%04x' % c)
        elif 0xdc00 <= c <= 0xdfff:
            out.append('\\u%04x' % c)
        else:
            out.append(ch)
        i += 1
    out.append('"')
    return ''.join(out)


def stringify(value, indent=None):
    """JSON.stringify(value, null, indent). Dictionaries keep their order."""
    gap = ' ' * indent if indent else ''
    parts = []
    _write(value, gap, '', parts)
    return ''.join(parts)


def _write(v, gap, cur, parts):
    if v is None:
        parts.append('null')
    elif v is True:
        parts.append('true')
    elif v is False:
        parts.append('false')
    elif is_num(v):
        parts.append(num_str(v) if v == v and v not in (float('inf'), float('-inf')) else 'null')
    elif isinstance(v, str):
        parts.append(quote(v))
    elif isinstance(v, (list, tuple)):
        if not v:
            parts.append('[]')
            return
        inner = cur + gap
        parts.append('[')
        for i, x in enumerate(v):
            if i:
                parts.append(',')
            if gap:
                parts.append('\n' + inner)
            _write(x, gap, inner, parts)
        if gap:
            parts.append('\n' + cur)
        parts.append(']')
    elif isinstance(v, dict):
        if not v:
            parts.append('{}')
            return
        inner = cur + gap
        parts.append('{')
        first = True
        for k, x in v.items():
            if not first:
                parts.append(',')
            first = False
            if gap:
                parts.append('\n' + inner)
            parts.append(quote(k) + (': ' if gap else ':'))
            _write(x, gap, inner, parts)
        if gap:
            parts.append('\n' + cur)
        parts.append('}')
    else:
        raise TypeError('cannot write %r as JSON' % (v,))
