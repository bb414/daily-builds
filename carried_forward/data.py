"""Bank exports: the CSV, OFX and QIF files online banking offers for recent
months. They are read into the same shape as a PDF statement so they can be
joined on to the PDFs of earlier months, checked against their balances
where they have them, and saved together. Newest-first downloads are turned
round, columns are found by their headings, and text in old Windows code
pages or UTF-16 is read as well as UTF-8.
"""

import re

from .bytesutil import utf8_decode, utf16be_decode
from .check import file_key, reconcile
from .fonts import WIN_ANSI
from .jscompat import jsre, lower, parse_int, squash, test, trim, units, upper
from .values import date_order, decimal_style, iso, parse_date, valid_date


def decode_text(b):
    """Text from a download: UTF-16 with a byte order mark, UTF-8 (with or
    without one), or else Windows-1252. The result is UTF-16 code units."""
    b = bytes(b)
    if len(b) >= 2 and b[0] == 0xff and b[1] == 0xfe:
        return units(b[2:2 + (len(b) - 2) // 2 * 2].decode('utf-16-le', 'surrogatepass'))
    if len(b) >= 2 and b[0] == 0xfe and b[1] == 0xff:
        return utf16be_decode(b, 2)
    body = b[3:] if b[:3] == b'\xef\xbb\xbf' else b
    u = utf8_decode(body)
    if '\ufffd' not in u:
        return u
    return body.decode('latin-1').translate(_WIN_ANSI_TEXT)


_WIN_ANSI_TEXT = {i: chr(c) for i, c in enumerate(WIN_ANSI)}


_LINE_BREAK = re.compile('\r?\n')


def parse_delimited(txt):
    """Splits delimited text into rows of cells, honouring quotes. Returns
    (rows, the delimiter found)."""
    first_lines = _first_lines(txt, 12)
    delim = ','
    best = -1
    for d in (',', ';', '\t', '|'):
        counts = [l.count(d) for l in first_lines]
        last = counts[-1] if counts else None
        common = len([c for c in counts if c > 0 and c == last])
        score = common * 10 + max(counts + [0])
        if any(c > 0 for c in counts) and score > best:
            best = score
            delim = d
    rows = []
    row = []
    cell = []
    quoted = False
    special = re.compile('["\r\n' + re.escape(delim) + ']')
    i = 0
    n = len(txt)
    # the browser app goes a character at a time; this jumps from one quote,
    # delimiter or line end to the next, with the same result
    while i < n:
        if quoted:
            j = txt.find('"', i)
            if j < 0:
                cell.append(txt[i:])
                break
            cell.append(txt[i:j])
            if j + 1 < n and txt[j + 1] == '"':
                cell.append('"')
                i = j + 2
            else:
                quoted = False
                i = j + 1
            continue
        m = special.search(txt, i)
        if m is None:
            cell.append(txt[i:])
            break
        j = m.start()
        cell.append(txt[i:j])
        c = txt[j]
        i = j + 1
        if c == '"':
            if trim(''.join(cell)) == '':
                quoted = True
                cell = []
            else:
                cell.append(c)
        elif c == delim:
            row.append(''.join(cell))
            cell = []
        else:
            if c == '\r' and i < n and txt[i] == '\n':
                i += 1
            row.append(''.join(cell))
            cell = []
            if any(trim(x) != '' for x in row):
                rows.append(row)
            row = []
    row.append(''.join(cell))
    if any(trim(x) != '' for x in row):
        rows.append(row)
    return rows, delim


def _first_lines(txt, k):
    """The first k lines that are not blank (lines end at \\n or \\r\\n)."""
    out = []
    start = 0
    for m in _LINE_BREAK.finditer(txt):
        if trim(txt[start:m.start()]):
            out.append(txt[start:m.start()])
            if len(out) == k:
                return out
        start = m.end()
    if trim(txt[start:]):
        out.append(txt[start:])
    return out[:k]


DATA_ROLES = [
    ('date', jsre('^(transaction |trans |booking |posting |posted |completed |value |effective |started )?date'
                  '( posted| of transaction)?$|^datum|^dátum|^buchungstag$|^(date|time) ?(and|&) ?time$')),
    ('type', jsre('^(transaction |trans )?type$|^typ$')),
    ('account', jsre('^account( number| no\\.?)?$|^číslo účtu$')),
    ('sortcode', jsre('^sort ?code$')),
    ('currency', jsre('^currency$|^měna$')),
    ('out', jsre('^(debit|debits|debit amount|paid out|money out|out|outflow|withdrawals?|amount out|spent)$')),
    ('in', jsre('^(credit|credits|credit amount|paid in|money in|in|inflow|deposits?|amount in|received)$')),
    ('amount', jsre('^(amount|value|transaction amount|amount \\(?gbp\\)?|amount gbp|částka|betrag)$')),
    ('balance', jsre('^(running )?balance( after)?$|^balance (gbp|\\(gbp\\))$|^zůstatek$|^saldo$')),
    ('desc', jsre('^(transaction )?(description|details|narrative|payee|name|merchant|memo|reference|counter ?party|'
                  'particulars|notes|category|popis|buchungstext|verwendungszweck)$')),
]
ROLE_WORDS = {'date': 'date', 'type': 'type', 'account': 'account', 'sortcode': 'sort code', 'currency': 'currency',
              'out': 'paid out', 'in': 'paid in', 'amount': 'amount', 'balance': 'balance', 'desc': 'details'}

_HEAD_PUNCT = jsre('[\\u00a3*:]')


def data_role(t):
    """What a download's column heading means, or None."""
    t = trim(squash(_HEAD_PUNCT.sub(' ', lower(t or ''))))
    if not t:
        return None
    for role, regex in DATA_ROLES:
        if test(regex, t):
            return role
    return None


_CURRENCY = jsre('[\\u00a3$\\u20ac]|\\b(GBP|EUR|USD|CZK)\\b')
_MARK = jsre('\\s*(CR|DR|D|OD)\\.?$', 'i')
_BRACKETED = jsre('^\\(.*\\)$')
_LEADING_MINUS = jsre('^[-\\u2212\\u2013]')
_TRAILING_MINUS = jsre('[-\\u2212]$')
_DECIMAL_TAIL = jsre("^([\\d.,\\s\\u00a0\\u202f']*?)[.,](\\d{1,2})$")
_GROUPING = jsre("[.,\\s\\u00a0\\u202f']")
_DIGITS = jsre('^\\d+$')


def cell_amount(t, style='uk'):
    """A number from a spreadsheet cell: 1234.56, -12, 12.5, (3.00), 1,234.56
    CR. Returns {'pence', 'neg', 'mark'} or None."""
    s = trim(_CURRENCY.sub('', trim(t or '')))
    if not s:
        return None
    neg = False
    mark = ''
    m = _MARK.search(s)
    if m:
        mark = 'CR' if upper(m.group(1)) == 'CR' else 'DR'
        s = trim(s[:m.start()])
    if test(_BRACKETED, s):
        neg = True
        s = trim(s[1:-1])
    if test(_LEADING_MINUS, s):
        neg = True
        s = trim(s[1:])
    if test(_TRAILING_MINUS, s):
        neg = True
        s = trim(s[:-1])
    if s.startswith('+'):
        s = s[1:]
    # a point or comma followed by one or two digits at the end is the
    # decimal mark, whichever the file uses; any other point, comma or space
    # groups thousands
    dm = _DECIMAL_TAIL.search(s)
    whole = _GROUPING.sub('', dm.group(1) if dm else s)
    if not test(_DIGITS, whole):
        return None
    pence = parse_int(whole) * 100 + (int((dm.group(2) + '0')[:2]) if dm else 0)
    return {'pence': pence, 'neg': neg, 'mark': mark}


def data_statement(name, data, source):
    return {'id': file_key(data), 'fileName': name, 'source': source, 'problem': None, 'message': '', 'notes': [],
            'pages': [], 'layout': [], 'rows': [], 'allRows': [], 'account': {}, 'period': None, 'summary': {},
            'checks': None, 'verdict': 'unread', 'size': len(data)}


def finish_data(st, rows):
    """Puts a download's rows in date order, gives them ids and checks them."""
    if not rows:
        st['problem'] = 'no-rows'
        st['message'] = 'No payments were found in this file.'
        st['verdict'] = 'problem'
        return st
    first, last = rows[0]['date'], rows[-1]['date']
    if first and last and first > last:
        rows.reverse()
        st['notes'].append('The download lists the newest payment first, so it was turned round to run oldest first.')
    for i, r in enumerate(rows):
        r['id'] = st['id'] + '-r' + str(i + 1)
        r['check'] = {'status': 'unchecked'}
        r['edited'] = False
    ds = sorted(r['date'] for r in rows if r['date'])
    st['period'] = {'start': ds[0], 'end': ds[-1], 'how': 'rows'} if ds else None
    st['allRows'] = rows
    st['rows'] = [r for r in rows if not r.get('special')]
    reconcile(st)
    if not st['checks']['checkpoints'] and st['verdict'] == 'unchecked':
        st['notes'].append('This file has no running balance, so its payments cannot be checked one by one here. Where '
                           'it overlaps a PDF statement of the same account, its payments are matched against that.')
    return st


_AMOUNT_END = jsre('[.,]\\d{2}$')
_DATE_TIME = re.compile('[ T]')
_NOT_DIGITS = jsre('[^0-9]')
_CURRENCY_CODE = jsre('^[A-Z]{3}$')


def read_csv(data, name):
    """A CSV (or TSV) download, read by its column headings."""
    st = data_statement(name, data, 'csv')
    table, _ = parse_delimited(decode_text(data))
    head_at = -1
    roles = None
    for i in range(min(len(table), 20)):
        rs = [data_role(c) for c in table[i]]
        if 'date' in rs and ('amount' in rs or 'out' in rs or 'in' in rs):
            head_at = i
            roles = rs
            break
    if head_at < 0:
        st['problem'] = 'no-table'
        st['message'] = ('This spreadsheet has no heading row naming a date and an amount, so its columns could not be '
                         'found. Check it is a download of transactions.')
        st['verdict'] = 'problem'
        return st
    header = table[head_at]
    used = [trim(h) + ' \u2192 ' + ROLE_WORDS[roles[i]] for i, h in enumerate(header) if roles[i]]
    st['layout'] = [{'n': 0, 'how': 'headings', 'columns': None, 'header': None, 'mapping': used}]
    body = table[head_at + 1:]

    def cells(row, role):
        return [trim(row[i]) for i, r in enumerate(roles) if r == role and i < len(row) and trim(row[i])]

    amounts = [c for row in body for role in ('amount', 'out', 'in', 'balance') for c in cells(row, role)]
    style = decimal_style([a if test(_AMOUNT_END, a) else a + '.00' for a in amounts])
    date_texts = [_DATE_TIME.split(c)[0] for row in body for c in cells(row, 'date')]
    order = date_order(date_texts)
    rows = []
    skipped = 0
    for k, row in enumerate(body):
        found = cells(row, 'date')
        dt = _DATE_TIME.split(found[0])[0] if found else ''
        d = parse_date(dt, order)
        if not d or d['y'] is None or not valid_date(d['y'], d['m'], d['d']):
            skipped += 1
            continue
        value = None
        a, o, n = (cells(row, 'amount') or [None])[0], (cells(row, 'out') or [None])[0], (cells(row, 'in') or [None])[0]
        if a is not None:
            v = cell_amount(a, style)
            if v:
                value = -v['pence'] if (v['mark'] == 'DR' or v['neg']) else v['pence']
        if value is None and (o is not None or n is not None):
            vo = cell_amount(o, style) if o is not None else None
            vi = cell_amount(n, style) if n is not None else None
            if vo or vi:
                value = ((-vi['pence'] if vi['neg'] else vi['pence']) if vi else 0) - (vo['pence'] if vo else 0)
        if value is None:
            skipped += 1
            continue
        b = (cells(row, 'balance') or [None])[0]
        bv = cell_amount(b, style) if b is not None else None
        desc = cells(row, 'desc')
        rows.append({'n': k + 1, 'page': 0, 'line': head_at + k + 2, 'date': iso(d['y'], d['m'], d['d']),
                     'type': trim((cells(row, 'type') or [''])[0]), 'desc': trim(squash(' '.join(desc))),
                     'descLines': desc if desc else [''], 'value': value, 'signSure': True,
                     'balance': (-bv['pence'] if (bv['neg'] or bv['mark'] == 'DR') else bv['pence']) if bv else None})
    first_row = body[0] if body else []
    acct = (cells(first_row, 'account') or [None])[0]
    sort = (cells(first_row, 'sortcode') or [None])[0]
    cur = (cells(first_row, 'currency') or [None])[0]
    st['account'] = {'kind': 'current'}
    if acct:
        num = _NOT_DIGITS.sub('', acct)
        sc = _NOT_DIGITS.sub('', sort) if sort else ''
        if len(sc) == 6 and len(num) >= 6:
            acc = st['account']
            acc['sortCode'] = sc[0:2] + '-' + sc[2:4] + '-' + sc[4:6]
            acc['number'] = num
            acc['key'] = acc['sortCode'] + ' ' + num
            acc['label'] = acc['sortCode'] + ' \u2026' + num[-4:]
        elif len(num) >= 4:
            st['account']['other'] = trim(acct)
            st['account']['label'] = trim(acct)
    st['currency'] = upper(trim(cur)) if cur and test(_CURRENCY_CODE, upper(trim(cur))) else 'GBP'
    st['account']['currency'] = st['currency']
    st['notes'].append('A bank download read by its headings: ' + ', '.join(used) + '.')
    if skipped:
        st['notes'].append('%d line%s left out because %s no date or amount (totals, notes or pending payments).' % (
            skipped, ' was' if skipped == 1 else 's were', 'it has' if skipped == 1 else 'they have'))
    return finish_data(st, rows)


_TAG_CACHE = {}


def ofx_tag(block, tag):
    """The value of an OFX tag (the first one), or None."""
    regex = _TAG_CACHE.get(tag)
    if regex is None:
        regex = _TAG_CACHE[tag] = jsre('<' + tag + '>([^<\\r\\n]*)', 'i')
    m = regex.search(block)
    if not m:
        return None
    return trim(m.group(1)).replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')


_STMTTRN = jsre('<STMTTRN>', 'i')
_STMTTRN_END = jsre('<\\/STMTTRN>', 'i')
_CC = jsre('<CCACCTFROM>', 'i')
_EIGHT_DIGITS = jsre('^\\d{8}')
_COMMA_DECIMALS = jsre('\\d,\\d{1,2}$')
_SAVINGS = jsre('SAVINGS', 'i')


def _ofx_date(s):
    return s[0:4] + '-' + s[4:6] + '-' + s[6:8]


def read_ofx(data, name):
    """An OFX (or QFX) download."""
    st = data_statement(name, data, 'ofx')
    txt = decode_text(data)
    blocks = _STMTTRN.split(txt)[1:]
    card = test(_CC, txt)
    rows = []
    for k, b0 in enumerate(blocks):
        b = _STMTTRN_END.split(b0)[0]
        dp = ofx_tag(b, 'DTPOSTED') or ''
        amt = ofx_tag(b, 'TRNAMT')
        if not test(_EIGHT_DIGITS, dp) or amt is None:
            continue
        v = cell_amount(amt, 'eu' if test(_COMMA_DECIMALS, amt) else 'uk')
        if not v:
            continue
        nm = ofx_tag(b, 'NAME') or ''
        memo = ofx_tag(b, 'MEMO') or ''
        parts = [x for x in (nm, memo) if x]
        rows.append({'n': k + 1, 'page': 0, 'line': k + 1, 'date': _ofx_date(dp), 'type': '', 'desc': ' '.join(parts),
                     'descLines': parts, 'value': -v['pence'] if v['neg'] else v['pence'], 'signSure': True,
                     'balance': None, 'fitid': ofx_tag(b, 'FITID')})
    acct_id = ofx_tag(txt, 'ACCTID') or ''
    bank_id = ofx_tag(txt, 'BANKID') or ''
    st['account'] = {'kind': 'card' if card else 'savings' if test(_SAVINGS, ofx_tag(txt, 'ACCTTYPE') or '')
                     else 'current'}
    digits = _NOT_DIGITS.sub('', acct_id)
    acc = st['account']
    if card and len(digits) >= 4:
        acc['cardEnding'] = digits[-4:]
        acc['label'] = 'card ending ' + digits[-4:]
    elif len(_NOT_DIGITS.sub('', bank_id)) == 6 and len(digits) >= 6:
        sc = _NOT_DIGITS.sub('', bank_id)
        acc['sortCode'] = sc[0:2] + '-' + sc[2:4] + '-' + sc[4:6]
        acc['number'] = digits
        acc['key'] = acc['sortCode'] + ' ' + digits
        acc['label'] = acc['sortCode'] + ' \u2026' + digits[-4:]
    elif acct_id:
        acc['other'] = acct_id
        acc['label'] = acct_id
    st['currency'] = upper(ofx_tag(txt, 'CURDEF') or 'GBP')
    acc['currency'] = st['currency']
    bal = ofx_tag(txt, 'BALAMT')
    bv = cell_amount(bal, 'uk') if bal is not None else None
    if bv:
        st['endBalance'] = -bv['pence'] if bv['neg'] else bv['pence']
    st['notes'].append('An OFX download from online banking' + (' for a card' if card else '') + '.')
    finish_data(st, rows)
    ds, de = ofx_tag(txt, 'DTSTART'), ofx_tag(txt, 'DTEND')
    if st['period'] and ds and de and test(_EIGHT_DIGITS, ds) and test(_EIGHT_DIGITS, de):
        st['period'] = {'start': _ofx_date(ds), 'end': _ofx_date(de), 'how': 'download'}
    if 'endBalance' in st and st['rows']:
        st['notes'].append('The file gives only the balance at the end, so the balance at the start was worked back '
                           'from it; joined to the statement before, that is checked too.')
    return st


_QIF_TYPE = jsre('^!Type:(\\w+)', 'i')
_TRAILING_SPACE = jsre('\\s+$')
_ANY_SPACE = jsre('\\s')
_SHORT_CODE = jsre('^[A-Z]{2,4}$')
_CCARD = jsre('ccard', 'i')


def read_qif(data, name):
    """A QIF download; dates may be written month first, as Quicken does."""
    st = data_statement(name, data, 'qif')
    txt = decode_text(data)
    recs = []
    cur = {}
    kind = 'Bank'
    for raw in _LINE_BREAK.split(txt):
        line = _TRAILING_SPACE.sub('', raw, count=1)
        if not line:
            continue
        if line[0] == '!':
            m = _QIF_TYPE.search(line)
            if m:
                kind = m.group(1)
            continue
        if line == '^':
            if cur.get('D') or cur.get('T'):
                recs.append(cur)
            cur = {}
            continue
        k, v = line[0], trim(line[1:])
        if k in 'DTUPMN' and k not in cur:
            cur[k] = v
    if cur.get('D') or cur.get('T'):
        recs.append(cur)
    dates = [_ANY_SPACE.sub('', (r.get('D') or '').replace("'", '/')) for r in recs]
    order = date_order(dates)
    rows = []
    for k, r in enumerate(recs):
        d = parse_date(dates[k], order)
        v = cell_amount(r.get('T') or r.get('U') or '', 'uk')
        if not d or d['y'] is None or not v or not valid_date(d['y'], d['m'], d['d']):
            continue
        p, m = r.get('P'), r.get('M')
        rows.append({'n': k + 1, 'page': 0, 'line': k + 1, 'date': iso(d['y'], d['m'], d['d']),
                     'type': r['N'] if r.get('N') and test(_SHORT_CODE, r['N']) else '',
                     'desc': ' '.join(x for x in (p, m) if x), 'descLines': [x for x in (p or '', m or '') if x],
                     'value': -v['pence'] if v['neg'] else v['pence'], 'signSure': True, 'balance': None})
    st['account'] = {'kind': 'card' if test(_CCARD, kind) else 'current'}
    st['currency'] = 'GBP'
    st['account']['currency'] = 'GBP'
    st['notes'].append('A QIF download' + (', with dates written month first' if order == 'mdy' else '') + '.')
    return finish_data(st, rows)


_OFX_HEAD = jsre('OFXHEADER|<OFX>', 'i')
_QIF_HEAD = jsre('^\\s*!(Type|Account|Option)', 'i')


def read_data(data, name):
    """Reads any of the three kinds of download by looking at what is inside.
    name is the file name as UTF-16 code units."""
    data = bytes(data)
    head = decode_text(data[:min(len(data), 2000)])
    try:
        if test(_OFX_HEAD, head):
            return read_ofx(data, name)
        if test(_QIF_HEAD, head):
            return read_qif(data, name)
        return read_csv(data, name)
    except Exception:
        st = data_statement(name, data, 'csv')
        st['problem'] = 'damaged'
        st['message'] = 'This download could not be read. Check it opens in a spreadsheet.'
        st['verdict'] = 'problem'
        return st
