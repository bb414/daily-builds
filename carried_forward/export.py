"""Taking the rows away: a spreadsheet CSV, the CSV layouts Xero, QuickBooks,
FreeAgent and YNAB import, a real Excel workbook (dates as dates, money as
numbers, with a sheet of checks), OFX and QIF for money apps (OFX with the
closing balance when the rows show none, as on a card), and a work file that
reopens everything with the person's corrections.

Text here is UTF-16 code units, as in the rest of the model; jsjson and
clean_text turn it into ordinary text when it is written out.
"""

import base64
import json
import re
import unicodedata

from .bytesutil import crc32, hex8, utf8_encode, zip_files
from .jscompat import is_num, jsre, js_str, lower, num_str, squash, test, text, to_fixed, trim, units, upper
from .values import day_number, money

MONTHS_LOWER = ['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec']


def uk_date(s):
    if not s:
        return ''
    return s[8:10] + '/' + s[5:7] + '/' + s[0:4]


_CSV_SPECIAL = jsre('[",\\r\\n]')
_CSV_EDGE_SPACE = jsre('^\\s|\\s$')


def csv_cell(v):
    s = '' if v is None else js_str(v)
    if test(_CSV_SPECIAL, s) or test(_CSV_EDGE_SPACE, s):
        return '"' + s.replace('"', '""') + '"'
    return s


_FORMULA_START = jsre('^[=+\\-@\\t\\r]')


def safe_text(s):
    """Keeps spreadsheet programs from treating a cell as a formula."""
    s = s or ''
    return "'" + s if test(_FORMULA_START, s) else s


def plain_money(p):
    return '' if p is None else money(p, plain=True)


def check_word(r):
    s = (r.get('check') or {}).get('status')
    by_totals = (r.get('check') or {}).get('how') == 'totals'
    how = {'ok': 'agrees with statement totals' if by_totals else 'agrees with balance',
           'fixed': 'sign corrected by balance', 'mismatch': 'balance differs',
           'totals': 'statement totals differ' if by_totals else 'not checked'}.get(s, 'not checked')
    if r.get('added'):
        return 'added by hand, ' + how
    return 'changed by hand, ' + how if r.get('edited') else how


def payee_of(r):
    """The payee is the first line of the details; the rest is a reference."""
    lines = r['descLines'] if r.get('descLines') else [r['desc']]
    return lines[0] or r['desc'], ' '.join(lines[1:])


TYPE_WORDS = jsre('^(card payment|card purchase|debit card payment|contactless payment|direct debit|standing order|'
                  'faster payment (to|from)|bank giro credit|cash withdrawal|transfer (to|from)|bill payment to)\\s+',
                  'i')


def clean_payee(r):
    """For accounts apps: the payee without the bank's payment-type words in
    front, which go to the description instead."""
    payee, rest = payee_of(r)
    m = TYPE_WORDS.match(payee or '')
    if not m or len(payee) == len(m.group(0)):
        return payee, rest
    return payee[len(m.group(0)):], m.group(1) + (' ' + rest if rest else '')


def _plain_row(r, date):
    v = r['value']
    return [date(r['date']), safe_text(r['type']), safe_text(r['desc']), plain_money(-v) if v < 0 else '',
            plain_money(v) if v > 0 else '', plain_money(r['balance']), safe_text(r['accountLabel']),
            safe_text(r['fileName']), '' if r.get('added') else r['page'] or '', check_word(r)]


def _signed_row(r, date):
    return [date(r['date']), safe_text(r['desc']), plain_money(r['value']), plain_money(r['balance']),
            safe_text(r['accountLabel'])]


# the import layouts keep the text as it is: an accounts app is not a
# spreadsheet, and a leading apostrophe would show up in its records

def _xero_row(r, date):
    payee, rest = clean_payee(r)
    return [uk_date(r['date']), plain_money(r['value']), payee, rest, r['type']]


def _quickbooks_row(r, date):
    return [uk_date(r['date']), r['desc'], plain_money(r['value'])]


def _freeagent_row(r, date):
    return [uk_date(r['date']), plain_money(r['value']), squash(r['desc'].replace(',', ' '))]


def _ynab_row(r, date):
    payee, rest = clean_payee(r)
    v = r['value']
    return [uk_date(r['date']), payee, rest, plain_money(-v) if v < 0 else '', plain_money(v) if v > 0 else '']


PRESETS = {
    'plain': {
        'label': 'Spreadsheet (CSV)', 'ext': 'csv', 'spreadsheet': True,
        'note': 'Opens in Excel, Numbers, LibreOffice or Google Sheets. Money out and money in in separate columns, '
                'with the balance and where each row came from.',
        'header': ['Date', 'Type', 'Description', 'Money out', 'Money in', 'Balance', 'Account', 'Statement', 'Page',
                   'Check'],
        'row': _plain_row,
    },
    'signed': {
        'label': 'One amount column (CSV)', 'ext': 'csv', 'spreadsheet': True,
        'note': 'Money out as minus amounts, as most budgeting sheets and apps expect.',
        'header': ['Date', 'Description', 'Amount', 'Balance', 'Account'],
        'row': _signed_row,
    },
    'xero': {
        'label': 'Xero bank statement import', 'ext': 'csv',
        'note': 'Xero\u2019s statement CSV: Date, Amount, Payee, Description, Reference, dates as dd/mm/yyyy. In Xero: '
                'Accounting, Bank accounts, Import a statement.',
        'header': ['*Date', '*Amount', 'Payee', 'Description', 'Reference'],
        'row': _xero_row,
    },
    'quickbooks': {
        'label': 'QuickBooks Online (3 columns)', 'ext': 'csv',
        'note': 'QuickBooks\u2019 three-column bank upload: Date, Description, Amount, dates as dd/mm/yyyy. In '
                'QuickBooks: Transactions, Bank transactions, Upload transactions.',
        'header': ['Date', 'Description', 'Amount'],
        'row': _quickbooks_row,
    },
    'freeagent': {
        'label': 'FreeAgent bank upload', 'ext': 'csv',
        'note': 'FreeAgent wants exactly three columns and no heading row: date, amount, description (commas taken '
                'out of descriptions, as FreeAgent asks).',
        'header': None,
        'row': _freeagent_row,
    },
    'ynab': {
        'label': 'YNAB file import', 'ext': 'csv',
        'note': 'YNAB\u2019s import layout: Date, Payee, Memo, Outflow, Inflow.',
        'header': ['Date', 'Payee', 'Memo', 'Outflow', 'Inflow'],
        'row': _ynab_row,
    },
}


def _iso_or_blank(d):
    return d or ''


def to_csv(rows, preset='plain', iso_dates=False, bom=None):
    """CSV text in one of the PRESETS layouts, lines ending CR LF. A byte
    order mark (so spreadsheet programs read it as UTF-8) starts the
    spreadsheet layouts, not the import ones; bom True or False overrides."""
    p = PRESETS.get(preset) or PRESETS['plain']
    date = _iso_or_blank if iso_dates else uk_date
    lines = []
    if p['header']:
        lines.append(','.join(csv_cell(h) for h in p['header']))
    for r in rows:
        lines.append(','.join(csv_cell(c) for c in p['row'](r, date)))
    body = '\r\n'.join(lines) + '\r\n'
    if bom is None:
        bom = bool(p.get('spreadsheet'))
    return ('\ufeff' if bom else '') + body


# ---- Excel ----------------------------------------------------------------------

_XML_SPECIAL = jsre('[&<>"]')
_XML_CONTROL = jsre('[\\u0000-\\u0008\\u000b\\u000c\\u000e-\\u001f\\ufffe\\uffff]')
_LONE_SURROGATE = re.compile('[\ud800-\udbff](?![\udc00-\udfff])|(?<![\ud800-\udbff])[\udc00-\udfff]')
_XML_ENTITIES = {'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}


def xml_esc(s):
    s = '' if s is None else js_str(s)
    s = _XML_SPECIAL.sub(lambda m: _XML_ENTITIES[m.group(0)], s)
    # an unpaired surrogate is not allowed in XML; a pair is one character
    return _LONE_SURROGATE.sub('\ufffd', _XML_CONTROL.sub('', s))


def col_name(i):
    s = ''
    i += 1
    while i:
        m = (i - 1) % 26
        s = chr(65 + m) + s
        i = (i - 1) // 26
    return s


def excel_serial(s):
    return day_number(s) + 25569


def _cell_xml(c, ref):
    if c is None or c.get('v') in ('', None):
        return ''
    t = c['t']
    if t == 'n':
        return '<c r="' + ref + '"><v>' + num_str(c['v']) + '</v></c>'
    if t == 'm':
        return '<c r="' + ref + '" s="2"><v>' + to_fixed(c['v'] / 100, 2) + '</v></c>'
    if t == 'd':
        return '<c r="' + ref + '" s="1"><v>' + num_str(excel_serial(c['v'])) + '</v></c>'
    return '<c r="' + ref + '" t="inlineStr"' + (' s="3"' if c.get('h') else '') + \
        '><is><t xml:space="preserve">' + xml_esc(c['v']) + '</t></is></c>'


def sheet_xml(rows, widths, freeze):
    """cells: {'t': 's'|'n'|'d'|'m', 'v'}; styles: 0 normal, 1 date, 2 money, 3 heading."""
    out = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
           '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
           'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">']
    if freeze:
        out.append('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
                   'state="frozen"/></sheetView></sheetViews>')
    out.append('<cols>' + ''.join('<col min="%d" max="%d" width="%s" customWidth="1"/>' % (i + 1, i + 1, num_str(w))
                                  for i, w in enumerate(widths)) + '</cols>')
    out.append('<sheetData>')
    for ri, cells in enumerate(rows):
        r = ri + 1
        out.append('<row r="%d">' % r + ''.join(_cell_xml(c, col_name(ci) + str(r)) for ci, c in enumerate(cells))
                   + '</row>')
    out.append('</sheetData>')
    if freeze and len(rows) > 1:
        out.append('<autoFilter ref="A1:' + col_name(len(rows[0]) - 1) + str(len(rows)) + '"/>')
    out.append('</worksheet>')
    return ''.join(out)


def _s(v, h=False):
    return {'t': 's', 'v': v, 'h': h}


CONTENT_TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/'
                 'package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-'
                 'package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override '
                 'PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.'
                 'sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.'
                 'openxmlformats-officedocument.spreadsheetml.worksheet+xml"/><Override PartName="/xl/worksheets/'
                 'sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                 '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                 'spreadsheetml.styles+xml"/></Types>')
ROOT_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.'
             'org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
             'officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
WORKBOOK_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.'
                 'openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.'
                 'openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
                 '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
                 'worksheet" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Type="http://schemas.'
                 'openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><styleSheet xmlns="http://schemas.openxmlformats.org/'
          'spreadsheetml/2006/main"><numFmts count="2"><numFmt numFmtId="164" formatCode="dd/mm/yyyy"/><numFmt '
          'numFmtId="165" formatCode="#,##0.00;[Red]-#,##0.00"/></numFmts><fonts count="2"><font><sz val="11"/><name '
          'val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts><fills count="2"><fill>'
          '<patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills><borders '
          'count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders><cellStyleXfs count="1"><xf '
          'numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs><cellXfs count="4"><xf numFmtId="0" '
          'fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" '
          'applyNumberFormat="1"/><xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
          '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/></cellXfs><cellStyles count="1">'
          '<cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def to_xlsx(rows, book=None, when=None):
    """An Excel workbook (bytes): a Transactions sheet and a Checks sheet."""
    head = [_s(h, True) for h in ['Date', 'Type', 'Description', 'Money out', 'Money in', 'Amount', 'Balance',
                                  'Account', 'Statement', 'Page', 'Check']]
    data = [head]
    for r in rows:
        v = r['value']
        data.append([{'t': 'd', 'v': r['date']}, _s(r['type']), _s(r['desc']),
                     {'t': 'm', 'v': -v} if v < 0 else None, {'t': 'm', 'v': v} if v > 0 else None,
                     {'t': 'm', 'v': v}, None if r['balance'] is None else {'t': 'm', 'v': r['balance']},
                     _s(r['accountLabel']), _s(r['fileName']), {'t': 'n', 'v': r['page']} if r['page'] else None,
                     _s(check_word(r))])
    checks = [[_s(h, True) for h in ['Statement', 'Account', 'From', 'To', 'Rows', 'Opening', 'Closing', 'Result']]]
    if book:
        for a in book['accounts']:
            for st in a['statements']:
                p = st.get('period')
                checks.append([_s(st['fileName']), _s(a['label'] or a['issuer']),
                               {'t': 'd', 'v': p['start']} if p and p.get('start') else None,
                               {'t': 'd', 'v': p['end']} if p and p.get('end') else None,
                               {'t': 'n', 'v': len(st['rows'])},
                               None if st.get('opening') is None else {'t': 'm', 'v': st['opening']},
                               None if st.get('closing') is None else {'t': 'm', 'v': st['closing']},
                               _s(verdict_words(st))])
        for p in book['problems']:
            checks.append([_s(p['fileName']), None, None, None, {'t': 'n', 'v': 0}, None, None, _s(p['message'])])
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.'
                'org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/'
                'relationships"><sheets><sheet name="Transactions" sheetId="1" r:id="rId1"/><sheet name="Checks" '
                'sheetId="2" r:id="rId2"/></sheets><definedNames><definedName name="_xlnm._FilterDatabase" '
                'localSheetId="0" hidden="1">Transactions!$A$1:$K$' + str(max(1, len(data)))
                + '</definedName></definedNames></workbook>')
    files = [
        {'name': '[Content_Types].xml', 'data': CONTENT_TYPES},
        {'name': '_rels/.rels', 'data': ROOT_RELS},
        {'name': 'xl/workbook.xml', 'data': workbook},
        {'name': 'xl/_rels/workbook.xml.rels', 'data': WORKBOOK_RELS},
        {'name': 'xl/styles.xml', 'data': STYLES},
        {'name': 'xl/worksheets/sheet1.xml', 'data': sheet_xml(data, [11, 7, 44, 12, 12, 12, 12, 18, 30, 6, 22], True)},
        {'name': 'xl/worksheets/sheet2.xml', 'data': sheet_xml(checks, [34, 18, 11, 11, 7, 12, 12, 60], True)},
    ]
    return zip_files(files, when)


def verdict_words(st):
    """A statement's result in a few plain words."""
    if st.get('problem'):
        return st['message']
    n = len(st['rows'])
    rows = '%d %s' % (n, 'row' if n == 1 else 'rows')
    v = st['verdict']
    if v == 'agrees':
        with_balance = any(r.get('balance') is not None for r in st['rows'])
        return '%s (%s)' % ('Every balance agrees' if with_balance else 'Agrees with its own totals', rows)
    if v == 'fixed':
        f = st['checks']['fixed']
        return 'Agrees after %d sign%s corrected (%s)' % (f, '' if f == 1 else 's', rows)
    if v == 'mismatch':
        b = st['checks']['bad']
        if not b:
            return 'The rows do not add up to the statement\u2019s own totals'
        return '%d %s with the balance' % (b, 'row disagrees' if b == 1 else 'rows disagree')
    if v == 'incomplete':
        return 'Part of the statement is missing; what is here agrees'
    if v == 'unchecked':
        return 'No balances or totals to check against (%s)' % rows
    return v


# ---- OFX and QIF ---------------------------------------------------------------------

def ofx_text(s, n=255):
    return xml_esc(trim(squash(js_str(s) if s else ''))[:n or 255])


_NO_SPACE = jsre('\\s+')
_PRINTABLE_ASCII = re.compile('[\x20-\x7e]*\\Z')


def _plain_ascii(r):
    """Whether a row's details and id are all printable ASCII."""
    lines = ''.join('' if x is None else js_str(x) for x in (r.get('descLines') or []))
    return bool(_PRINTABLE_ASCII.match((r.get('desc') or '') + lines + (js_str(r['id']) if r.get('id') else '')))


def to_ofx(rows, account, when=None, ledger=None):
    """OFX 1.02 (SGML) text for one account's rows. ledger: {'balance',
    'date'} for the closing balance when no row shows one (card statements),
    as most importers expect a ledger balance."""
    card = account.get('kind') == 'card'

    def d(s):
        return (s or '').replace('-', '') + '120000'

    now = (when or '2026-01-01').replace('-', '') + '120000'
    dates = sorted(r['date'] for r in rows if r['date'])
    # plain ASCII files say so; anything else is saved as UTF-8 and the header says that
    plain = all(_plain_ascii(r) for r in rows)
    lines = ['OFXHEADER:100', 'DATA:OFXSGML', 'VERSION:102', 'SECURITY:NONE',
             'ENCODING:USASCII' if plain else 'ENCODING:UTF-8', 'CHARSET:1252' if plain else 'CHARSET:NONE',
             'COMPRESSION:NONE', 'OLDFILEUID:NONE', 'NEWFILEUID:NONE', '',
             '<OFX>', '<SIGNONMSGSRSV1><SONRS><STATUS><CODE>0<SEVERITY>INFO</STATUS><DTSERVER>' + now
             + '<LANGUAGE>ENG</SONRS></SIGNONMSGSRSV1>']
    ident = account.get('number') or account.get('cardEnding') or account.get('other') or account.get('key') or 'ACCOUNT'
    acct_id = ofx_text(_NO_SPACE.sub('', ident), 22)
    currency = account.get('currency') or 'GBP'
    if card:
        lines.append('<CREDITCARDMSGSRSV1><CCSTMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><CCSTMTRS>'
                     '<CURDEF>' + currency + '<CCACCTFROM><ACCTID>' + acct_id + '</CCACCTFROM>')
    else:
        bank_id = ofx_text((account.get('sortCode') or '000000').replace('-', ''), 9)
        kind = 'SAVINGS' if account.get('kind') == 'savings' else 'CHECKING'
        lines.append('<BANKMSGSRSV1><STMTTRNRS><TRNUID>1<STATUS><CODE>0<SEVERITY>INFO</STATUS><STMTRS><CURDEF>'
                     + currency + '<BANKACCTFROM><BANKID>' + bank_id + '<ACCTID>' + acct_id + '<ACCTTYPE>' + kind
                     + '</BANKACCTFROM>')
    lines.append('<BANKTRANLIST><DTSTART>' + d(dates[0] if dates else None) + '<DTEND>'
                 + d(dates[-1] if dates else None))
    for r, fitid in zip(rows, payment_ids(rows)):
        payee, rest = payee_of(r)
        name = trim(squash(js_str(payee) if payee else ''))
        # a payee too long for NAME goes whole into MEMO, with the rest after it
        memo = (name + (' ' + rest if rest else '')) if len(name) > 32 else rest
        lines.append('<STMTTRN><TRNTYPE>' + ('DEBIT' if r['value'] < 0 else 'CREDIT') + '<DTPOSTED>' + d(r['date'])
                     + '<TRNAMT>' + plain_money(r['value']) + '<FITID>' + fitid + '<NAME>' + ofx_text(name, 32)
                     + ('<MEMO>' + ofx_text(memo, 255) if memo else '') + '</STMTTRN>')
    lines.append('</BANKTRANLIST>')
    last = next((r for r in reversed(rows) if r.get('balance') is not None), None)
    if last is not None:
        lines.append('<LEDGERBAL><BALAMT>' + plain_money(last['balance']) + '<DTASOF>' + d(last['date'])
                     + '</LEDGERBAL>')
    elif ledger and is_num(ledger.get('balance')):
        lines.append('<LEDGERBAL><BALAMT>' + plain_money(ledger['balance']) + '<DTASOF>'
                     + d(ledger.get('date') or (dates[-1] if dates else None)) + '</LEDGERBAL>')
    lines.append('</CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1>' if card else
                 '</STMTRS></STMTTRNRS></BANKMSGSRSV1>')
    lines.append('</OFX>')
    return '\r\n'.join(lines) + '\r\n'


def payment_ids(rows):
    """An ID for each payment made from the payment itself (date, amount and
    details, and which of several identical ones it is), not from the file, so
    a statement downloaded again gives the same IDs and a money app does not
    import it twice."""
    seen = {}
    out = []
    for r in rows:
        base = (r.get('date') or '') + '|' + js_str(r['value']) + '|' + trim(squash(upper(js_str(r.get('desc') or ''))))
        n = seen.get(base, 0) + 1
        seen[base] = n
        out.append('CF' + upper(hex8(crc32(utf8_encode(base + '|' + str(n))))) + (r.get('date') or '').replace('-', ''))
    return out


def to_qif(rows, account):
    """QIF text for one account's rows (dates day first)."""
    lines = ['!Type:' + ('CCard' if account.get('kind') == 'card' else 'Bank')]
    for r in rows:
        payee, rest = payee_of(r)
        lines += ['D' + uk_date(r['date']), 'T' + plain_money(r['value']), 'P' + trim(squash(payee))]
        if rest:
            lines.append('M' + trim(squash(rest)))
        if r['type']:
            lines.append('N' + r['type'])
        lines.append('^')
    return '\r\n'.join(lines) + '\r\n'


# ---- names and the work file ---------------------------------------------------------

_CARD_WORD = jsre('\\bcard\\b', 'i')
_CARD_FIRST = jsre('^card ', 'i')


def _name_char(c):
    """Whether a character may stay in a file name: a letter or digit of any
    language (Unicode categories L and N), a space, dot, underscore or hyphen."""
    return c in ' ._-' or unicodedata.category(c)[0] in 'LN'


def safe_name(s):
    """A file name from words: letters and digits of any language kept, & as
    'and', every other run of characters a single hyphen, lower case, at most
    80 characters."""
    s = text(js_str(s) if s else 'statements')
    s = unicodedata.normalize('NFC', s).replace('&', 'and')
    kept = []
    for c in s:
        if _name_char(c):
            kept.append(c)
        elif not kept or kept[-1] != '\x00':
            kept.append('\x00')
    s = units(''.join(kept).replace('\x00', ' '))
    s = trim(squash(s)).replace(' ', '-')
    s = lower(s)[:80]
    return s or 'statements'


def export_name(book, keys=None, date_from=None, date_to=None, ext='csv'):
    """A file name from the account and the months the rows cover."""
    accs = [a for a in book['accounts'] if keys is None or a['key'] in keys]
    if len(accs) == 1:
        label = accs[0]['label'].replace('\u2026', '') if accs[0]['label'] else ''
        issuer = accs[0]['issuer'] or 'account'
        # "Larkspur Card" with "card ending 7392": the word card once
        shown = _CARD_FIRST.sub('', label, count=1) if label and test(_CARD_WORD, issuer) else label
        who = issuer + (' ' + shown if label else '')
    else:
        who = '%d accounts' % len(accs)
    lo, hi = date_from, date_to
    if not lo or not hi:
        for a in accs:
            for r in a['rows']:
                if not r['date']:
                    continue
                if not date_from and (not lo or r['date'] < lo):
                    lo = r['date']
                if not date_to and (not hi or r['date'] > hi):
                    hi = r['date']

    def mon(s):
        return MONTHS_LOWER[int(s[5:7]) - 1] + '-' + s[0:4] if s else ''

    span = (mon(lo) if mon(lo) == mon(hi) else mon(lo) + '-to-' + mon(hi)) if (lo and hi) else ''
    return safe_name(who + ' ' + span) + '.' + ext


def work_file(files, edits=None, columns=None, settings=None, layouts=None):
    """The work file: the statements themselves, the person's changes and the
    columns remembered for each bank."""
    from .jsjson import stringify
    return stringify({
        'app': 'carried-forward', 'version': 1,
        'files': [{'name': f['name'], 'key': f['key'], 'data': to_base64(f['bytes']) if f.get('bytes') else None}
                  for f in files],
        'edits': edits or {'rows': {}, 'added': []}, 'columns': columns or {}, 'layouts': layouts or {},
        'settings': settings or {},
    })


def read_work_file(txt):
    try:
        o = json.loads(txt)
    except ValueError:
        return None
    if not isinstance(o, dict) or o.get('app') != 'carried-forward':
        return None
    return {
        'files': [{'name': f.get('name'), 'key': f.get('key'), 'bytes': from_base64(f['data']) if f.get('data') else None}
                  for f in (o.get('files') or [])],
        'edits': o.get('edits') or {'rows': {}, 'added': []}, 'columns': o.get('columns') or {},
        'layouts': o.get('layouts') or {}, 'settings': o.get('settings') or {},
    }


_NOT_B64 = jsre('[^A-Za-z0-9+/]')


def to_base64(b):
    return base64.b64encode(bytes(b)).decode('ascii')


def from_base64(s):
    s = _NOT_B64.sub('', s)
    s = s[:len(s) - len(s) % 4] if len(s) % 4 == 1 else s
    return base64.b64decode(s + '=' * (-len(s) % 4))
