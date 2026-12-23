"""Lists of people: reading them from whatever file they are in, and tidying them."""
import copy
import functools
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from .jslike import (number_text, ordered_keys, rx, sub, sub1, test, to_digits, to_number, trim, units)
from .textio import Encrypted, UserError, decode_text, from_utf8, qp_bytes, read_zip
from .values import excel_date, format_number, parse_date
from .xmltree import attr, child, children, find_all, is_el, parse_xml, text_of


@dataclass
class Sheet:
    name: str
    rows: list
    hidden: bool = False


@dataclass
class ListFile:
    """What a list file held before its header row was found."""
    format: str
    sheets: list
    encoding: str = None
    notes: list = field(default_factory=list)


@dataclass
class Column:
    name: str
    kind: str
    date_order: str = None      # mdy when the dates in it can only be month first


@dataclass
class Record:
    n: int          # row number in the file, counting from 1
    values: dict
    edited: tuple = ()      # columns whose value was typed over


@dataclass
class PeopleList:
    header_row: int
    columns: list
    records: list
    notes: list
    format: str = ''
    encoding: str = None
    sheet: str = ''

    def column_names(self):
        return [c.name for c in self.columns]


@dataclass
class Person:
    id: int
    n: int
    values: dict
    held: str = None        # test, filtered, duplicate or grouped
    held_note: str = ''
    label: str = ''
    rows: list = None       # all their rows, when rows are grouped


@dataclass
class Roles:
    """The columns that hold people's names, emails and sign-up times."""
    first: str = None
    last: str = None
    full: str = None
    email: str = None
    stamp: str = None


# ---------------------------------------------------------------- CSV

def csv_rows(text, delim):
    rows, row, cell, quoted = [], [], [], False
    blank = True        # only spaces so far in this cell
    i, size = 0, len(text)
    special = re.compile('["\r\n' + re.escape(delim) + ']')
    while i < size:
        if quoted:
            end = text.find('"', i)
            if end < 0:
                cell.append(text[i:])
                break
            cell.append(text[i:end])
            if text.startswith('""', end):
                cell.append('"')
                i = end + 2
            else:
                quoted, blank, i = False, not ''.join(cell).strip(' \t'), end + 1
            continue
        m = special.search(text, i)
        stop = m.start() if m else size
        if stop > i:
            cell.append(text[i:stop])
            blank = blank and not text[i:stop].strip(' \t')
        i = stop + 1
        if not m:
            break
        ch = m.group()
        if ch == '"':
            if blank:
                quoted, cell = True, []
            else:
                cell.append('"')
            continue
        row.append(''.join(cell))
        cell, blank = [], True
        if ch != delim:
            if ch == '\r' and text.startswith('\n', i):
                i += 1
            rows.append(row)
            row = []
    if ''.join(cell) or row:
        rows.append(row + [''.join(cell)])
    # Excel writes ="00123" to keep leading zeros
    return [[c[2:-1] if c.startswith('="') and test(r'^="(.*)"$', c) else c for c in r] for r in rows]


def sniff_delimiter(text):
    best, best_score = ',', -1
    for d in '\t,;|':
        rows = [r for r in csv_rows(text[:20000], d)[:30] if any(map(trim, r))]
        if not rows:
            continue
        counts = {}
        for r in rows:
            counts[len(r)] = counts.get(len(r), 0) + 1
        mode = max(counts, key=lambda k: (counts[k], k))
        score = counts[mode] * 10 + mode
        if mode >= 2 and score > best_score:
            best, best_score = d, score
    return best


# ---------------------------------------------------------------- Excel (.xlsx)

def plain_number(v):
    n = to_number(v)
    return number_text(to_digits(n)) if math.isfinite(n) else str(v)


def col_index(ref):
    m = re.match(r'[A-Z]+', ref or '')
    n = 0
    for ch in m.group() if m else '':
        n = n * 26 + ord(ch) - 64
    return n - 1


def col_letter(i):
    s, i = '', i + 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def styled_number(raw, style):
    """A number as its cell shows it: 0.15 as 15%, 25 as £25.00."""
    n = to_number(raw)
    if not style or raw == '' or not math.isfinite(n):
        return plain_number(raw)
    if style == 'percent':
        return number_text(to_digits(n * 100, 12)) + '%'
    sign, places = style
    return format_number(n, f"{sign}#,##0{'.' + '0' * places if places else ''}")


def _whole(s, default):
    """A count or position from an attribute; the default when it is missing, blank or not a number."""
    n = to_number(s) if s else default
    return int(n) if math.isfinite(n) else default


def _shared_strings(zf):
    data = zf.get('xl/sharedStrings.xml')
    if not data:
        return []
    out = []
    for si in find_all(parse_xml(from_utf8(data)), 'si'):
        # plain text, or rich text runs; skip phonetic guides
        out.append(''.join(text_of(c) if is_el(c, 't') else text_of(child(c, 't')) if is_el(c, 'r') else '' for c in si.c))
    return out


def _cell_styles(zf):
    """How each cell style shows a number: 'date', 'percent', (currency sign, decimal places) or None."""
    data = zf.get('xl/styles.xml')
    if not data:
        return []
    st = parse_xml(from_utf8(data))
    custom = {attr(f, 'numFmtId'): attr(f, 'formatCode') or '' for f in find_all(st, 'numFmt')}
    out = []
    for xf in children(next(iter(find_all(st, 'cellXfs')), None), 'xf'):
        num = _whole(attr(xf, 'numFmtId'), 0)
        code = custom.get(str(num), '')
        stripped = re.sub(r'\[[^\]]*\]', '', re.sub(r'"[^"]*"', '', code))
        # £#,##0.00 and 0% are part of what the cell says, so they are kept
        sign = re.search('[£$€]', re.sub(r'\[\$([^\]-]*)[^\]]*\]', r'\1', code))
        if (14 <= num <= 22 or 45 <= num <= 47 or 27 <= num <= 36
                or test('[dmyhs]', stripped, 'i') and not test(r'^[#0.,%\s]*$', stripped)):
            out.append('date')
        elif num in (9, 10) or '%' in stripped:
            out.append('percent')
        elif sign:
            places = re.search(r'0\.(0+)', code)
            out.append((sign.group(), len(places[1]) if places else 0))
        else:
            out.append(('£', 2 if num >= 7 else 0) if 5 <= num <= 8 else None)
    return out


def _xlsx_cell(c, strings, styles, date1904):
    t, v = attr(c, 't'), child(c, 'v')
    if t == 's':
        at = _whole(text_of(v) or '0', -1)
        return strings[at] if 0 <= at < len(strings) else ''
    if t == 'inlineStr':
        return text_of(child(c, 'is'))
    if t == 'str':
        return text_of(v)
    if t == 'b':
        return 'TRUE' if text_of(v) == '1' else 'FALSE'
    if t == 'e' or v is None:
        return ''
    raw = text_of(v)
    at = _whole(attr(c, 's'), 0)
    style = styles[at] if at < len(styles) else None
    if style == 'date':
        return excel_date(to_number(raw), date1904) if raw != '' and math.isfinite(to_number(raw)) else plain_number(raw)
    return styled_number(raw, style)


def read_xlsx(zf):
    data = zf.get('xl/workbook.xml')
    wb = parse_xml(from_utf8(data))
    date1904 = any(attr(n, 'date1904') in ('1', 'true') for n in find_all(wb, 'workbookPr'))
    rels_xml = zf.get('xl/_rels/workbook.xml.rels')
    rels = {attr(r, 'Id'): attr(r, 'Target') or '' for r in find_all(parse_xml(from_utf8(rels_xml)), 'Relationship')} if rels_xml else {}
    strings, styles = _shared_strings(zf), _cell_styles(zf)
    sheets = []
    for s in find_all(wb, 'sheet'):
        target = rels.get(attr(s, 'r:id') or attr(s, 'id'), '').removeprefix('/').removeprefix('xl/')
        xml = zf.get('xl/' + target)
        if not xml:
            continue
        rows = []
        for r in find_all(parse_xml(from_utf8(xml)), 'row'):
            rn = _whole(attr(r, 'r'), len(rows) + 1)
            cells, pos = [], 0
            for c in children(r, 'c'):
                ci = col_index(attr(c, 'r')) if attr(c, 'r') else pos
                pos = ci + 1
                if ci >= 0:
                    cells += [''] * (ci + 1 - len(cells))
                    cells[ci] = _xlsx_cell(c, strings, styles, date1904)
            rows += [[] for _ in range(rn - len(rows))]
            if rn > 0:
                rows[rn - 1] = cells
        sheets.append(Sheet(attr(s, 'name') or 'Sheet', rows, attr(s, 'state') == 'hidden'))
    notes = [] if sheets else ['The workbook has no sheets this page could read.']
    return ListFile('Excel workbook', sheets, notes=notes)


# ---------------------------------------------------------------- OpenDocument (.ods)

def _ods_text(cell):
    def walk(n):
        out = ''
        for c in n.c:
            if isinstance(c, str):
                out += c
            elif is_el(c, 'text:s'):
                out += ' ' * _whole(attr(c, 'text:c'), 1)
            elif is_el(c, 'text:tab'):
                out += '\t'
            elif is_el(c, 'text:line-break'):
                out += '\n'
            elif is_el(c):
                out += walk(c)
        return out
    return '\n'.join(walk(p) for p in children(cell, 'text:p'))


def _ods_cell(c):
    kind = attr(c, 'office:value-type')
    if kind == 'date':
        v = (attr(c, 'office:date-value') or '').replace('T', ' ', 1)
        return sub1(r' 00:00$', '', sub1(r':\d\d(\.\d+)?$', '', v))
    if kind in ('float', 'currency', 'percentage'):
        return _ods_text(c) or plain_number(attr(c, 'office:value'))
    return _ods_text(c)


def read_ods(zf):
    sheets = []
    for t in find_all(parse_xml(from_utf8(zf.get('content.xml'))), 'table:table'):
        rows = []
        for r in find_all(t, 'table:table-row'):
            cells = []
            for c in r.c:
                if is_el(c, 'table:table-cell') or is_el(c, 'table:covered-table-cell'):
                    cells += [_ods_cell(c)] * min(_whole(attr(c, 'table:number-columns-repeated'), 1), 200)
            while cells and cells[-1] == '':
                cells.pop()
            again = min(_whole(attr(r, 'table:number-rows-repeated'), 1), 1000 if cells else 1)
            rows += [cells[:] for _ in range(again)]
        while rows and not rows[-1]:
            rows.pop()
        sheets.append(Sheet(attr(t, 'table:name') or 'Sheet', rows))
    return ListFile('OpenDocument spreadsheet', sheets)


# ---------------------------------------------------------------- contacts (.vcf) and web page tables

VCF_HEADER = ['Full name', 'Title', 'First name', 'Last name', 'Organisation', 'Email', 'Phone',
              'Address 1', 'Address 2', 'Town', 'County', 'Postcode', 'Country']


def _vcf_text(s):
    return re.sub(r'\\([,;\\])', r'\1', re.sub(r'\\[nN]', '\n', s))


def read_vcf(text, encoding):
    text = text.replace('\r\n', '\n').replace('=\n', '\0QP\0')
    text = re.sub(r'\n[ \t]', '', text).replace('\0QP\0', '=\n')
    rows, card = [VCF_HEADER[:]], None
    for line in text.split('\n'):
        m = rx(r'^(?:[A-Za-z0-9-]+\.)?([A-Za-z-]+)((?:;[^:]*)?):(.*)$').search(line)
        if not m:
            continue
        key, params, value = m[1].upper(), m[2].upper(), m[3]
        if 'ENCODING=QUOTED-PRINTABLE' in params:
            value = decode_text(qp_bytes(value, cut=True))[0]
        if key == 'BEGIN':
            card = {'FN': '', 'N': [], 'EMAIL': '', 'TEL': '', 'ORG': '', 'ADR': []}
        elif card is None:
            continue
        elif key == 'END':
            n = card['N'] + [''] * (4 - len(card['N']))
            a = card['ADR'] + [''] * (7 - len(card['ADR']))
            name = card['FN'] or ' '.join(filter(None, [n[3], n[1], n[2], n[0]]))
            rows.append([name, n[3], n[1], n[0], card['ORG'], card['EMAIL'], card['TEL'], a[2], a[1], *a[3:7]])
            card = None
        elif key == 'FN':
            card['FN'] = _vcf_text(value)
        elif key == 'N':
            card['N'] = [_vcf_text(p) for p in value.split(';')]
        elif key == 'EMAIL' and (not card['EMAIL'] or 'PREF' in params):
            card['EMAIL'] = _vcf_text(value)
        elif key == 'TEL' and (not card['TEL'] or 'PREF' in params or 'CELL' in params):
            card['TEL'] = _vcf_text(value)
        elif key == 'ORG':
            card['ORG'] = ', '.join(filter(None, map(_vcf_text, value.split(';'))))
        elif key == 'ADR' and (not card['ADR'] or 'PREF' in params or 'HOME' in params):
            adr = card['ADR'] = [_vcf_text(p) for p in value.split(';')]
            # street lines can arrive as one field with line breaks
            if len(adr) > 2 and '\n' in adr[2] and not adr[1]:
                first, *rest = adr[2].split('\n')
                adr[2], adr[1] = first, ', '.join(rest)
    return ListFile('contacts (vCard)', [Sheet('Contacts', rows)], encoding)


def read_html_table(text, encoding):
    doc = parse_xml(sub(r'<br\s*\/?>', '\n', text, 'i'))
    table = next(iter(find_all(doc, 'table') or find_all(doc, 'TABLE')), None)
    rows = [[trim(sub(r'\s+', ' ', text_of(c))) for c in tr.c if is_el(c, 'td') or is_el(c, 'th')]
            for tr in find_all(table, 'tr')]
    return ListFile('web page table', [Sheet('Table', rows)], encoding)


# ---------------------------------------------------------------- any file

def file_ext(name):
    m = rx(r'\.([a-z0-9]+)$', 'i').search(name or '')
    return m[1].lower() if m else ''


def read_list_file(name, data):
    """Read a list from a CSV or text export, a pasted table, a workbook or phone contacts."""
    if isinstance(data, bytes):
        if data.startswith(b'\xd0\xcf\x11\xe0') and len(data) >= 8:
            raise UserError(f'{name} is an older Excel workbook (.xls). Open it in Excel, Numbers or LibreOffice and save it as .xlsx or CSV, then bring that in.')
        if data.startswith(b'%PDF'):
            raise UserError(f'{name} is a PDF. A list needs to be a spreadsheet or CSV: export it from wherever it came from, or copy the table and paste it in.')
        if len(data) > 4 and data[:2] == b'PK' and data[2] in (3, 5, 7):
            return _read_zipped_list(name, data)
    text, encoding = decode_text(data)
    text = text.removeprefix('\ufeff')
    if file_ext(name) == 'vcf' or test(r'^BEGIN:VCARD', text[:2000], 'im'):
        return read_vcf(text, encoding)
    if not trim(text):
        raise UserError(f"{name or 'The pasted text'} is empty.")
    if test(r'^\s*<', text) and '<table' in text.lower():
        return read_html_table(text, encoding)
    delim = sniff_delimiter(text)
    label = {'\t': 'tab-separated', ',': 'comma-separated', ';': 'semicolon-separated', '|': 'bar-separated'}[delim]
    return ListFile(f'{label} text', [Sheet(name or 'Pasted', csv_rows(text, delim))], encoding)


def _read_zipped_list(name, data):
    try:
        zf = read_zip(data)
    except Encrypted:
        raise UserError(f'{name} is password-protected. Open it, remove the password (File, Info, Protect Workbook in Excel) and save a copy.') from None
    if zf.get('xl/workbook.xml'):
        return read_xlsx(zf)
    if zf.get('content.xml'):
        return read_ods(zf)
    if zf.get('word/document.xml'):
        raise UserError(f'{name} is a Word document, so it goes in as the letter rather than the list.')
    raise UserError(f'{name} is a zip file with no spreadsheet inside.')


# ---------------------------------------------------------------- header row and columns

TOTAL_ROW = r'^(totals?|grand total|sum|count|total entries|number of)\b'


def looks_numeric(s):
    return test(r'^[\s£$€¥]*[-+]?[\d,.\s]+%?\s*$', s) and test(r'\d', s)


def pick_sheet(read):
    for s in read.sheets:
        if not s.hidden and any(trim(c) for r in s.rows for c in r):
            return s
    return read.sheets[0] if read.sheets else Sheet('Sheet', [])


def _find_header(rows, width):
    for k, (_, cells) in enumerate(rows[:15]):
        filled = [c for c in cells if trim(c)]
        texty = [c for c in filled if not looks_numeric(c) and not parse_date(c, 'dmy')]
        if len(filled) >= max(1 if width == 1 else 2, math.ceil(width * 0.5)) and len(texty) >= len(filled) * 0.6:
            return k
    return 0


def build_list(rows, header_row=None):
    """Turn raw rows into named columns and records.

    Finds the real header row under any title rows, and leaves out blank,
    repeated-header and total rows. header_row 0 means there is no such row.
    """
    notes = []
    indexed = [(i + 1, r) for i, r in enumerate(rows) if any(map(trim, r))]
    if not indexed:
        raise UserError('There are no rows in this list.')
    if header_row:
        h = next((k for k, (n, _) in enumerate(indexed) if n == header_row), 0)
    else:
        h = _find_header(indexed, max(sum(1 for c in r if trim(c)) for _, r in indexed[:50]))
    # a first row that is already somebody: name the columns from what they hold
    if header_row == 0 or header_row is None and any(valid_email(trim(c)) for c in indexed[h][1]):
        h = 0 if header_row == 0 else h
        names = _name_columns([r for _, r in indexed[h:]])
        indexed.insert(h, (0, names))
        notes.append(f"There is no row of headings, so the columns were named from what is in them: {', '.join(n or f'Column {col_letter(i)}' for i, n in enumerate(names))}.")
    elif h > 0:
        notes.append(f"Started at row {indexed[h][0]}: the {'row' if h == 1 else f'{h} rows'} above {'is a title' if h == 1 else 'are titles'}, not people.")
    head, below = indexed[h][1], indexed[h + 1:]
    last_col = max(c for _, r in indexed[h:] for c, v in enumerate(r) if trim(v))

    def cell(r, c):
        return r[c] if c < len(r) else ''

    columns, seen = [], set()       # columns: (name, position)
    for c in range(last_col + 1):
        name = trim(sub(r'\s+', ' ', cell(head, c)))
        if not name:
            if not any(trim(cell(r, c)) for _, r in below):
                continue
            name = f'Column {col_letter(c)}'
        if name == '__proto__':
            name = '_proto_'        # as the app has it: JavaScript keeps the name for itself
        plain, k = name, 2
        while name.lower() in seen:
            name, k = f'{plain} ({k})', k + 1
        seen.add(name.lower())
        columns.append((name, c))
    records, repeats = [], 0
    for n, r in below:
        filled = [c for c in r if trim(c)]
        if len(filled) <= 2 and any(test(TOTAL_ROW, trim(c), 'i') for c in filled):
            notes.append(f'Left out row {n} ("{trim(" ".join(filled))}"): it is a totals row.')
            continue
        if len(columns) > 1 and all(trim(cell(r, c)).lower() == sub1(r' \(\d+\)$', '', name.lower()) for name, c in columns):
            repeats += 1
            continue
        records.append(Record(n, {name: cell(r, c) for name, c in columns}))
    if repeats:
        notes.append(f"Left out {repeats} repeated header {'row' if repeats == 1 else 'rows'}.")
    inside = sum(1 for r in rows[:indexed[-1][0]] if not any(map(trim, r)))
    if inside and len(rows) > len(indexed):
        notes.append(f"Skipped {inside} blank {'row' if inside == 1 else 'rows'}.")
    cols = [Column(name, column_kind(name, [r.values[name] for r in records])) for name, _ in columns]
    for c in cols:
        _find_date_order(c, [r.values[c.name] for r in records], notes)
    return PeopleList(indexed[h][0], cols, records, notes)


def _name_columns(rows):
    """Headings for a list that has none: Email, Name, or nothing for the rest."""
    names = []
    for c in range(max(map(len, rows))):
        values = [trim(r[c]) if c < len(r) else '' for r in rows]
        filled = [v for v in values if v]
        if filled and sum(map(valid_email, filled)) > len(filled) / 2:
            names.append('Email')
        else:
            names.append('Name' if 'Name' not in names and reads_like_names(values) else '')
    return names


def _find_date_order(column, values, notes):
    """12/25/2026 can only be month first, so the rest of its column is too."""
    found = [(int(m[1]) > 12, int(m[2]) > 12) for m in map(rx(r'^\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4}|\d{2})\b').search, values) if m]
    if (False, True) not in found:
        return
    if (True, False) in found:
        notes.append(f'{column.name} mixes dates written day first and month first. Dates that could be either are read as day first; check them.')
    else:
        column.date_order = 'mdy'
        notes.append(f'The dates in {column.name} are written month first, so 12/05/2026 is read as 5 December.')


NAME_HEADERS = (r'^(full name|name|your name|first name|firstname|forename|given name|last name|lastname|surname|family name|'
                r'participant|attendee|attendee name|contact name|display name|preferred name|name for .*certificate.*|'
                r'certificate name|name on certificate|contact|.* (surname|forename))$')
NOT_A_PERSON = ('team|company|organi[sz]ation|business|file|user ?name|event|school|college|university|course|module|society|club|department|venue|'
                'city|town|product|item|project|ticket name|pet|dog|cat|house|street|bank|brand|room|table')


@functools.lru_cache(maxsize=4096)
def norm_header(s):
    s = re.sub("[_\\-.:'’()]+", ' ', fold_accents(s).lower())
    return trim(sub(r'\s+', ' ', sub(r'[^\p{L}\p{M}\p{N} ]', '', s)))


def column_kind(name, values):
    h = norm_header(name)
    filled = [v for v in map(trim, values) if v]

    def share(fn):
        return sum(1 for v in filled if fn(v)) / len(filled) if filled else 0

    emails = share(lambda v: test(r'@[^\s@]+\.[^\s@]', v))
    if (not filled or emails > 0.5) if test('e ?mail', h) else emails > 0.6:      # not "OK to email you?"
        return 'email'
    if test(NAME_HEADERS, h, 'i') or test(r'\bname\b', h) and not test(NOT_A_PERSON, h):
        return 'name'
    if test(r'\b(date|time|timestamp|submitted|created|dob|birthday|born|pledged on|joined)\b', h) and share(lambda v: parse_date(v, 'dmy')) > 0.6:
        return 'date'
    if test(r'\b(amount|price|fee|cost|total|paid|owed|balance|donation|gift|subs)\b', h) or share(lambda v: test(r'^[-\s]*[£$€]', v)) > 0.6:
        return 'money'
    if share(looks_numeric) > 0.8:
        return 'number'
    return 'postcode' if test('post ?code|zip', h) else 'text'


# ---------------------------------------------------------------- tidying people

_FOLD = str.maketrans({'Ł': 'L', 'ł': 'l', 'ø': 'o', 'Ø': 'O', 'æ': 'ae', 'Æ': 'Ae', 'ß': 'ss'})


def fold_accents(s):
    return re.sub('[\u0300-\u036f]', '', unicodedata.normalize('NFKD', s.translate(_FOLD)))


def tidy_spaces(s):
    lines = [trim(re.sub('[\t \u00a0]+', ' ', line)) for line in re.split('\r\n|\r|\n|\x0b', s)]
    return trim('\n'.join(l for i, l in enumerate(lines) if l or 0 < i < len(lines) - 1))


PARTICLES = ['van', 'von', 'der', 'den', 'de', 'du', 'da', 'di', 'dos', 'das', 'la', 'le', 'ap', 'ter', 'ten', 'bin', 'binti', 'y']


def _title_word(w):
    if re.fullmatch('ii|iii|iv|vi|vii|viii', w):
        return w.upper()
    parts = re.split("([-'’./&])", w)
    out = []
    for i, part in enumerate(parts):
        possessive = i > 0 and parts[i - 1] in "'’" and units(part) == 1 and units(parts[i - 2]) > 1
        if part and part not in "-'’./&" and not possessive:      # the s in Ada's stays small
            part = part[0].upper() + part[1:]
            if re.match('Mc[a-z]{2,}', part):
                part = 'Mc' + part[2].upper() + part[3:]
        out.append(part)
    return ''.join(out)


def title_case_name(s):
    return ' '.join(w if i > 0 and w in PARTICLES else _title_word(w) for i, w in enumerate(s.lower().split(' ')))


def needs_case_fix(s):
    letters = ''.join(ch for ch in s if unicodedata.category(ch)[0] == 'L')
    return units(letters) >= 3 and letters in (letters.upper(), letters.lower())


TEST_WORDS = {'test', 'testing', 'tester', 'asdf', 'qwerty', 'dummy', 'xxx', 'abc', 'foo', 'bar', 'sample', 'example', 'aaa', 'ignore'}


def is_test_name(s):
    words = re.sub('[^a-z ]', ' ', fold_accents(s).lower()).split()
    return bool(words) and all(w in TEST_WORDS for w in words)


def clean_email(s):
    v = trim(s)
    m = re.search('<([^<>]+@[^<>]+)>', v)
    if m:
        v = m[1]
    v = sub(r'\s+', '', sub1('^mailto:', '', v, 'i'))
    return re.sub(r'[.,;]+\Z', '', v).lower()


def valid_email(s):
    return test(r'^[^\s@<>(),;:"]+@[^\s@<>(),;:"]+\.[a-z]{2,}$', s, 'i') and '..' not in s


PERSON_HEADERS = (r'^(player|member|student|pupil|child|guest|customer|client|volunteer|speaker|judge|delegate|employee|staff|'
                  r'staff member|candidate|applicant|winner|teacher|parent|tenant|patient|passenger|recipient|person|people|who|'
                  r'names|players|members|students|guests)$')


def reads_like_names(values):
    v = [t for t in map(tidy_spaces, values) if t]
    if len(v) < 2:
        return False
    ok = [x for x in v if test(r"^\p{Lu}[\p{L}'’.-]*(?: [\p{L}][\p{L}'’.-]*){1,4}$", x)
          and sum(1 for w in x.split(' ') if test(r'^\p{Lu}', w)) >= 2 and units(x) < 45]
    return len(ok) >= len(v) * 0.8 and len(set(v)) >= len(v) * 0.6


BUYER = r'\b(buyer|purchaser|payer|billing|booker|booked by|emergency|next of kin|referrer)\b'


@functools.lru_cache(maxsize=4096)
def person_header(name):
    """A heading without the words that only say whose it is: Attendee surname is a surname."""
    return re.sub('^(attendees?|ticket ?holders?|participants?|guests?|delegates?|contact|customers?|players?|students?|members?|child|childs|'
                  'recipients?|applicants?|buyers?|purchasers?|billing) (?=(e ?mail|(first|last|full|given|family|sur|fore) ?name|surname|forename)(?![a-z0-9_]))',
                  '', norm_header(name))


def role_columns(people_list):
    """Find the columns that hold people's names and emails, by header and contents."""
    # the buyer's name and address only count when there is no other
    own = [c for c in people_list.columns if not test(BUYER, norm_header(c.name))]
    cols = own + [c for c in people_list.columns if c not in own]

    def by_name(pattern):
        return next((c for c in cols if test(pattern, person_header(c.name))), None)

    first = by_name(r'^(first name|firstname|forename|given name|first)$')
    last = by_name(r'^(last name|lastname|surname|family name|last)$')
    who = by_name(r'^(full name|name|your name|participant|attendee|attendee name|contact name|display name|contact)$')
    if not who and not (first and last):
        who = next(
            (c for c in cols if c.kind == 'name' and c is not first and c is not last and not test('certificate|preferred|nick', norm_header(c.name))), None)
    if not who and not first:
        # "Player", "Member", "Guest": a heading for a person, or a column that
        # simply reads like people's names
        who = by_name(PERSON_HEADERS) or next(
            (c for c in people_list.columns if c.kind == 'text' and reads_like_names([r.values[c.name] for r in people_list.records])), None)
        if who:
            who.kind = 'name'

    def worth(c):
        valid = sum(1 for r in people_list.records if valid_email(clean_email(r.values.get(c.name) or '')))
        return c in own and valid > 0, valid
    email = max((c for c in people_list.columns if c.kind == 'email'), key=worth, default=None)
    stamp = by_name(r'^(timestamp|submitted|submitted at|submission date|created|created at|completion time|start time|date submitted|order date)$')
    return Roles(*(c and c.name for c in (first, last, who, email, stamp)))


def person_label(values, n, roles):
    values = {k: sub(r'\s*\n\s*', ' ', v) for k, v in values.items()}
    if roles.full and values[roles.full]:
        return values[roles.full]
    both = ' '.join(values[c] for c in (roles.first, roles.last) if c and values[c])
    if both:
        return both
    if roles.email and values[roles.email]:
        return values[roles.email]
    return next((values[k] for k in ordered_keys(values) if values[k]), f'Row {n}')


def group_choices(people_list):
    """Columns where the same person, order or team turns up on several rows, most likely first."""
    roles = role_columns(people_list)
    out = []
    for c in people_list.columns:
        if c.kind in ('date', 'money'):
            continue
        filled = [v for v in (tidy_spaces(r.values[c.name]).lower() for r in people_list.records) if v]
        counts = Counter(filled)
        if len(filled) < len(people_list.records) * 0.8 or len(counts) < 2 or len(counts) == len(filled):
            continue
        rank = 0 if c.name == roles.email else 1 if c.name == roles.full else 2 if test(r'\b(id|no|number|ref|invoice|order|team)\b', norm_header(c.name)) else 3
        out.append({'column': c.name, 'groups': len(counts), 'repeats': sum(1 for n in counts.values() if n > 1), 'rank': rank})
    return sorted(out, key=lambda g: g['rank'])


def apply_edits(people_list, edits):
    """Put in values typed over by the user, kept apart from the file: {row: {column: value}}."""
    if not edits:
        return people_list
    out = copy.copy(people_list)
    out.records = [Record(r.n, {**r.values, **edits[str(r.n)]}, tuple(edits[str(r.n)])) if edits.get(str(r.n)) else r for r in people_list.records]
    return out


@dataclass
class Tidied:
    people: list
    roles: Roles
    changes: list       # {row, column, from, to, why}
    notes: list         # people who share an address


def tidy_people(people_list, settings):
    """Tidy a list for merging: spaces, name capitals and email addresses.

    Then hold back test entries and rows outside the chosen group, and either
    join one person's rows or hold back double sign-ups (keeping the latest answer).
    """
    roles = role_columns(people_list)
    changes, people = [], []
    for i, r in enumerate(people_list.records):
        values = {}
        for col in people_list.columns:
            raw = r.values.get(col.name) or ''
            v = tidy_spaces(raw)

            def change(new, why):
                changes.append({'row': r.n, 'column': col.name, 'from': raw if why == 'spaces' else v, 'to': new, 'why': why})
                return new
            if trim(raw) != v:
                change(v, 'spaces')
            typed = col.name in r.edited        # the user's own wording is final
            if not typed and settings['tidyNames'] and col.kind == 'name' and needs_case_fix(v) and title_case_name(v) != v:
                v = change(title_case_name(v), 'capitals' if v == v.upper() else 'lower case')
            if settings['tidyEmails'] and col.kind == 'email' and v and clean_email(v) != v:
                v = change(clean_email(v), 'email')
            values[col.name] = v
        people.append(Person(i, r.n, values, label=person_label(values, r.n, roles)))
    if settings['dropTests']:
        for p in people:
            address = p.values[roles.email] if roles.email else ''
            local = address.split('@')[0]
            if is_test_name(p.label) or re.fullmatch(r'(test|testing|asdf|qwerty|dummy)[0-9]*', local) and (not p.label or p.label == address):
                p.held, p.held_note = 'test', 'looks like someone testing the form'
    chosen = settings.get('filter') or {}
    if chosen.get('column') and chosen.get('values') is not None:
        # before rows are put together, so "unpaid only" means unpaid rows
        for p in people:
            v = trim(p.values.get(chosen['column']) or '')
            if not p.held and v not in chosen['values']:
                p.held, p.held_note = 'filtered', f"not in the chosen group ({chosen['column']} is {v or 'blank'})"
    if settings.get('groupBy') in people_list.column_names():
        _join_rows(people, people_list, settings['groupBy'])
    elif settings['dropDuplicates']:
        _hold_duplicates(people, people_list, roles)
    return Tidied(people, roles, changes, _shared_addresses(people, roles))


def _shared_addresses(people, roles):
    """People who share an address are kept, and said so."""
    shared = {}
    for p in people:
        if roles.email and not p.held and valid_email(p.values[roles.email]):
            shared.setdefault(p.values[roles.email], []).append(f'{p.label} (row {p.n})')
    return [f"{' and '.join(who)} share the address {address}. Their names differ, so each gets their own; untick one if it is the same person."
            for address, who in shared.items() if len(who) > 1]


def _join_rows(people, people_list, column):
    """One letter per person (or invoice, or team): later rows join the first."""
    heads = {}
    for p in people:
        if p.held:
            continue
        key = p.values[column].lower()
        p_rows = dict(p.values)
        if not key:
            p.rows = [p.values]
        elif key not in heads:
            heads[key] = p
            p.rows = [p_rows]
        else:
            head = heads[key]
            head.rows.append(p_rows)
            for c in people_list.column_names():
                head.values[c] = head.values[c] or p.values[c]
            p.held, p.held_note = 'grouped', f'goes in the same letter as row {head.n}'


def _hold_duplicates(people, people_list, roles):
    groups = {}         # by name, then by address
    for p in people:
        if p.held:
            continue
        # the same name, and the same address where there is one: two children
        # with one parent's email are two people
        name = '' if re.fullmatch('Row [0-9]+', p.label) else sub(r'[^\p{L}\p{M}\p{N}]', '', fold_accents(p.label).lower())
        email = p.values[roles.email] if roles.email else ''
        if name:
            groups.setdefault(name, {}).setdefault(email if valid_email(email) else '', []).append(p)
    for by_address in groups.values():
        if len(by_address) == 2 and '' in by_address:
            # once with an address and once without is still one person
            by_address[''] = sorted(sum(by_address.values(), []), key=lambda p: p.id)
            del by_address[next(a for a in by_address if a)]
    order = next((c.date_order for c in people_list.columns if c.name == roles.stamp), None) or 'dmy'

    def stamp(p):
        date = parse_date(p.values[roles.stamp], order)
        return date and date.stamp()

    for g in (g for by_address in groups.values() for g in by_address.values()):
        keep = g[-1]
        if roles.stamp:
            for p in g:
                a, b = stamp(p), stamp(keep)
                if a is not None and (b is None or a > b):
                    keep = p
        for p in g:
            if p is keep:
                continue
            diffs = [f"{c}: {p.values[c] or '(blank)'} then {keep.values[c] or '(blank)'}" for c in people_list.column_names()
                     if c != roles.stamp and p.values[c] != keep.values[c]]
            p.held = 'duplicate'
            p.held_note = (f"signed up twice; row {keep.n} is the {'later' if roles.stamp else 'last'} answer"
                           + (f" ({'; '.join(diffs[:2])})" if diffs else ''))


def load_list(name, data, sheet=None, header_row=None):
    """Build a run's list from a file: read it, find the header, name the columns."""
    read = read_list_file(name, data)
    chosen = next((s for s in read.sheets if sheet and s.name == sheet), None) or pick_sheet(read)
    out = build_list(chosen.rows, header_row)
    out.format, out.encoding, out.sheet = read.format, read.encoding, chosen.name
    out.notes = read.notes + out.notes
    if read.encoding == 'Windows-1252':
        out.notes.insert(0, 'The file was saved in the older Windows-1252 text format; it was read as that, so accents and £ signs come through.')
    if sum(1 for s in read.sheets if not s.hidden and s.rows) > 1:
        out.notes.append(f'The workbook has {len(read.sheets)} sheets; this is "{chosen.name}". Pick another below if that is the wrong one.')
    if read.encoding == 'Windows-1252':
        lost = [r.n for r in out.records if any('?' in v and test(r'\p{L}\?\p{L}|\p{L}\?$|^\?\p{L}', v) for v in r.values.values())]
        if lost:
            out.notes.append(f"{'One row has' if len(lost) == 1 else f'{len(lost)} rows have'} question marks where letters should be (row {', '.join(map(str, lost))}): the program that saved the file could not write those letters. Fix them in the list or below.")
    return out
