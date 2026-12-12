"""CSV reading and writing, as the model does it (not Python's csv module, whose
rules for quotes and line ends differ)."""
from .jscompat import js_string, js_trim, jsre, test

NL_SPLIT = jsre(r'\r?\n')
_BOM = jsre('^\ufeff')
_NEEDS_QUOTES = jsre(r'[",\n\r]')


def split_count(line, d):
    n, q = 0, False
    for c in line:
        if c == '"':
            q = not q
        elif c == d and not q:
            n += 1
    return n


def sniff_delimiter(text):
    lines = [l for l in NL_SPLIT.split(text) if js_trim(l)][:12]
    best, best_score = ',', -1
    for d in [',', ';', '\t', '|']:
        counts = [split_count(l, d) for l in lines]
        if not counts:
            continue
        mode = sorted(counts)[len(counts) // 2]
        agree = counts.count(mode)
        score = agree * 10 + mode if mode > 0 else -1
        if score > best_score:
            best, best_score = d, score
    return best


def parse_csv(text, delim=None):
    """Returns {'rows': [[cell, ...], ...], 'delimiter': d}."""
    text = _BOM.sub('', js_string(text) if text else '', count=1)
    if not delim:
        delim = sniff_delimiter(text)
    rows, row, field, q, i, n = [], [], [], False, 0, len(text)
    while i < n:
        c = text[i]
        if q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    field.append('"')
                    i += 2
                    continue
                q = False
                i += 1
                continue
            field.append(c)
            i += 1
            continue
        if c == '"' and js_trim(''.join(field)) == '':
            q = True
            field = []
            i += 1
            continue
        if c == delim:
            row.append(''.join(field))
            field = []
        elif c == '\n':
            row.append(''.join(field))
            rows.append(row)
            row, field = [], []
        elif c != '\r':
            field.append(c)
        i += 1
    if field or row:
        row.append(''.join(field))
        rows.append(row)
    return {'rows': rows, 'delimiter': delim}


def csv_escape(v):
    s = '' if v is None else js_string(v)
    return '"' + s.replace('"', '""') + '"' if test(_NEEDS_QUOTES, s) else s


def to_csv(rows):
    return '\r\n'.join(','.join(csv_escape(c) for c in r) for r in rows) + '\r\n'


def first_filled_row(rows):
    """Index of the first row with anything in it, or -1."""
    for i, row in enumerate(rows):
        if any(js_trim(js_string(c)) for c in row):
            return i
    return -1


def find_header(rows, matcher, need=2):
    """The header row: the row (within the first twelve) that names the most
    known columns, if it names at least `need` of them."""
    best_idx, best_hits = -1, 0
    for r in range(min(len(rows), 12)):
        hits = sum(1 for cell in rows[r] if matcher(cell))
        if hits > best_hits:
            best_hits, best_idx = hits, r
    return best_idx if best_hits >= (need or 2) else -1
