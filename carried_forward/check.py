"""One statement, start to finish: open the file, read the rows, give each row
a full date and a signed amount, then check every row against the balance
the bank printed beside it and the statement against its own summary box.
When a balance disagrees by exactly twice one row's amount, that row was
read the wrong way round and is turned back, and the row says so.
"""

from .bytesutil import crc32, hex8
from .jscompat import is_num, jsre, squash, trim
from .pdf import PdfError
from .statement import find_currency, read_account, read_summary, read_table
from .text import read_pdf
from .values import day_number, find_period, iso, money, place_year, valid_date

MONTHS_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def file_key(data):
    """Six hex digits from the file's CRC-32: the start of every row id."""
    return hex8(crc32(data))[:6]


def blank_statement(name, key):
    return {'id': key, 'fileName': name, 'problem': None, 'message': '', 'notes': [], 'pages': [], 'rows': [],
            'account': {}, 'period': None, 'summary': {}, 'checks': None, 'verdict': 'unread'}


_PAGE_OF = jsre('\\bpage\\s+(\\d+)\\s+of\\s+(\\d+)\\b', 'i')


def read_statement(data, name, password='', columns=None, keep_guess=False, on_page=None):
    """Reads one PDF statement into a dictionary of rows, checks and notes.
    name is the file name as UTF-16 code units; columns, if given, are used
    instead of the ones found ({'all': cols} or {'page number': cols}).
    on_page(page number, page count) is called before each page is read."""
    key = file_key(data)
    st = blank_statement(name, key)
    st['size'] = len(data)
    try:
        doc = read_pdf(data, password or '', on_page)
    except PdfError as e:
        st['problem'] = e.code
        st['message'] = e.message
        st['verdict'] = 'problem'
        return st
    except Exception:
        st['problem'] = 'damaged'
        st['message'] = 'The file could not be read: it may be damaged.'
        st['verdict'] = 'problem'
        return st
    return _read_opened_pages(st, doc, columns, keep_guess, data, password, on_page)


def _plural_pages(pages, one, many):
    return 'Page' + ('s ' if len(pages) > 1 else ' ') + ', '.join(str(p['n']) for p in pages) + \
        (many if len(pages) > 1 else one)


def _read_opened_pages(st, doc, columns, keep_guess, data, password, on_page=None):
    """Notes about the file as a whole, then the rest of reading, where
    anything going wrong becomes a plain problem."""
    st['locked'] = doc['locked']
    st['cutShort'] = doc['cutShort']
    st['notes'] = list(doc['notes'])
    st['pages'] = [{'n': p['n'], 'width': p['width'], 'height': p['height'], 'rotate': p['rotate'], 'kind': p['kind'],
                    'complete': p['complete'], 'unknownGlyphs': p['unknownGlyphs'], 'lines': p['lines']}
                   for p in doc['pages']]
    if doc['locked']:
        st['notes'].append('Opened with the password you gave.' if doc['locked']['needed'] else
                           'Locked against changes by the bank, but it opens without a password, so it was read '
                           'as normal.')
    pages = doc['pages']
    pictures = [p for p in pages if p['kind'] == 'picture']
    if len(pictures) == len(pages) and pages:
        st['problem'] = 'picture'
        st['message'] = ('This page is a picture of a statement with no words in it, so there is nothing to read.'
                         if len(pages) == 1 else
                         'Every page is a picture of a statement with no words in it, so there is nothing to read.')
        st['verdict'] = 'problem'
        return st
    if pictures:
        many = len(pictures) > 1
        st['notes'].append(_plural_pages(pictures, ' is a picture', ' are pictures') + ' with no words in, so nothing on '
                           + ('them' if many else 'it') + ' could be read.')
    if any(p['kind'] == 'scan-text' for p in pages):
        st['notes'].append('This is a scan with a text layer added by the scanner, and that layer is what was read. '
                           'Scanners sometimes misread letters, so the balance checks matter more than usual here.')
    if doc['cutShort']:
        st['notes'].append('The file stops part way through, as a download that was cut short does. Everything '
                           'before the break was read.')
    missing = [p for p in pages if not p['complete']]
    if missing:
        st['notes'].append(_plural_pages(missing, '', '') + ' could only be read in part.')
    printed_pages = 0
    for p in pages:
        for l in p['lines']:
            m = _PAGE_OF.search(l.text)
            if m and int(m.group(2)) < 500:
                printed_pages = max(printed_pages, int(m.group(2)))
    if printed_pages > len(pages):
        st['missingPages'] = printed_pages - len(pages)
        st['notes'].append('The statement says it has ' + str(printed_pages) + ' pages but only ' + str(len(pages))
                           + (' is' if len(pages) == 1 else ' are') + ' in the file.')
    from_font = sum(p.get('fontFileGlyphs') or 0 for p in pages)
    if from_font > 20:
        st['notes'].append('The file does not say which letter each shape in its font is (copying text out of it '
                           'gives nonsense), so the letters were read from the font itself.')
    unknown = sum(p['unknownGlyphs'] for p in pages)
    if unknown > 20:
        st['notes'].append(str(unknown) + ' letters could not be decoded because the file does not say which letters '
                           'its font draws; they show as \ufffd.')
    try:
        return read_opened(st, doc, columns, keep_guess, data, password, on_page)
    except Exception:
        st['problem'] = 'damaged'
        st['message'] = ('Something in this file stopped it being read. It may be damaged, or laid out in a way this '
                         'cannot follow.')
        st['verdict'] = 'problem'
        st['rows'] = []
        return st


def read_opened(st, doc, columns=None, keep_guess=False, data=None, password='', on_page=None):
    """The rest of reading, once the file is open and its pages are known."""
    pages = doc['pages']
    table = read_table(doc, columns, keep_guess)
    st['style'] = table['style']
    st['dateOrder'] = table['order']
    st['layout'] = [{'n': p['n'], 'how': p['how'], 'columns': p['columns'], 'header': p['header'], 'rows': p['rows']}
                    for p in table['pages']]
    txt = '\n'.join('\n'.join(l.text for l in p['lines']) for p in pages)
    st['account'] = read_account(doc)
    st['currency'] = find_currency(txt)
    st['account']['currency'] = st['currency']
    st['period'] = find_period(txt, table['order'])
    st['summary'] = read_summary(doc, st['period'], table['style'])
    real_rows = [r for r in table['rows'] if not r.get('special')]
    if not real_rows:
        st['problem'] = 'no-rows' if any(p['columns'] is not None for p in table['pages']) else 'no-table'
        st['message'] = ('No table of payments was found: no line has both a date heading and a money heading, and '
                         'no dates line up with amounts. If this is a statement, set the columns by hand on its '
                         'page map.' if st['problem'] == 'no-table' else
                         'Headings were found but no rows of payments under them.')
        st['verdict'] = 'problem'
        return st
    settle_statement(st, table['rows'])
    # With no headings, which column is money in and which is money out is a
    # guess. If the balances disagree, try them the other way round and keep
    # whichever the balances agree with.
    guessed = [p for p in st['layout'] if p['how'] == 'guessed' and p['columns'] is not None
               and any(c['role'] == 'out' for c in p['columns']) and any(c['role'] == 'in' for c in p['columns'])]
    if guessed and columns is None and data is not None and (st['checks']['bad'] or st['checks']['fixed']):
        swap = {}
        for p in guessed:
            swap[str(p['n'])] = [{'role': _SWAP.get(c['role'], c['role']), 'x0': c['x0'], 'x1': c['x1']}
                                 for c in p['columns']]
        other = read_statement(data, st['fileName'], password, swap, keep_guess=True, on_page=on_page)
        if not other['problem'] and _score(other) < _score(st):
            other['notes'].append('This statement has no headings this tool knows, so its columns were worked out from '
                                  'how the figures line up. Money in is printed to the left of money out here; the '
                                  'balances confirm it.')
            return other
    return st


_SWAP = {'out': 'in', 'in': 'out'}


def _score(st):
    c = st.get('checks')
    return c['bad'] * 2 + c['fixed'] if c else float('inf')


def _iso_of(d):
    return iso(d['y'], d['m'], d['d'])


def settle_statement(st, raw):
    """Dates, signs and checks for a statement's raw rows."""
    kind = st['account'].get('kind')
    anchor = st['period']['end'] if st['period'] else None
    if not anchor:
        for r in raw:
            if r.get('date') and r['date']['y']:
                d = _iso_of(r['date'])
                anchor = anchor if (anchor and anchor > d) else d
    amounts = [r['amount'] for r in raw if r.get('amount')]
    convention = 'columns'
    if amounts:
        neg = any(a['neg'] for a in amounts)
        cr = any(a['mark'] == 'CR' for a in amounts)
        dr = any(a['mark'] == 'DR' for a in amounts)
        if kind == 'card':
            convention = 'card'
        elif neg:
            convention = 'signed'
        elif cr and not dr:
            convention = 'cr-marked'
        elif dr and not cr:
            convention = 'dr-marked'
        elif cr and dr:
            convention = 'marked'
        else:
            convention = 'balance'
    st['convention'] = convention

    def bal_of(a):
        if not a:
            return None
        v = a['pence']
        if kind == 'card':
            return v if (a['mark'] == 'CR' or a['neg']) else -v
        if a['neg'] or a['mark'] == 'DR':
            v = -v
        return v

    yearless = carried = joined = 0
    rows = []
    last_date = None
    prev_day = None
    for r in raw:
        date = None
        rd = r.get('date')
        if rd:
            y = place_year(rd, st['period'], anchor)
            if rd['y'] is None:
                yearless += 1
            if y is not None and valid_date(y, rd['m'], rd['d']):
                date = iso(y, rd['m'], rd['d'])
        if not date:
            date = last_date
        if date and prev_day is not None and day_number(date) < prev_day - 200 and rd and rd['y'] is None:
            date = iso(int(date[:4]) + 1, rd['m'], rd['d'])
        last_date = date
        if date:
            prev_day = day_number(date)
        if r.get('special'):
            rows.append({'special': r['special'], 'page': r['page'], 'line': r['line'], 'y': r['y'], 'date': date,
                         'balance': bal_of(r['balance']), 'text': r['text']})
            continue
        if not r['dateShown']:
            carried += 1
        if len(r['desc']) > 1:
            joined += 1
        value = 0
        sign_sure = True
        if r['out'] or r['in']:
            value = ((-r['in']['pence'] if r['in']['neg'] else r['in']['pence']) if r['in'] else 0) - \
                (r['out']['pence'] if r['out'] else 0)
        elif r['amount']:
            a = r['amount']
            if convention == 'card':
                value = a['pence'] if (a['mark'] == 'CR' or a['neg']) else -a['pence']
            elif a['mark'] == 'CR':
                value = a['pence']
            elif a['mark'] == 'DR' or a['neg']:
                value = -a['pence']
            elif convention == 'cr-marked':
                value = -a['pence']
            elif convention in ('dr-marked', 'signed'):
                value = a['pence']
            else:
                value = a['pence']
                sign_sure = False
        posted = None
        if r.get('posted'):
            p = r['posted']
            py = place_year(p, st['period'], anchor)
            posted = iso(py, p['m'], p['d']) if (py is not None and valid_date(py, p['m'], p['d'])) else None
        rows.append({
            'id': st['id'] + '-' + str(r['page']) + '-' + str(r['line']), 'page': r['page'], 'line': r['line'],
            'y': r['y'], 'date': date, 'posted': posted, 'type': trim(r['type'] or ''),
            'desc': trim(squash(' '.join(r['desc']))), 'descLines': list(r['desc']), 'value': value,
            'signSure': sign_sure, 'balance': bal_of(r['balance']), 'check': {'status': 'unchecked'}, 'edited': False,
        })
    st['allRows'] = rows
    st['rows'] = [r for r in rows if not r.get('special')]
    if yearless:
        if st['period'] and st['period']['how'] == 'range':
            st['notes'].append('Dates are printed without a year, so years come from the statement period ('
                               + nice_date(st['period']['start']) + ' to ' + nice_date(st['period']['end']) + ').')
        else:
            st['notes'].append('Dates are printed without a year, so years were worked out from the latest full '
                               'date on the statement.')
    if carried:
        st['notes'].append('The bank prints each date once a day, so the date was carried down to the '
                           + str(carried) + ' payment' + ('' if carried == 1 else 's') + ' under it.')
    if joined:
        st['notes'].append(str(joined) + (" payment's details run" if joined == 1 else " payments' details run")
                           + ' onto a second line; the lines were joined.')
    if not st['period'] and st['rows']:
        ds = sorted(r['date'] for r in st['rows'] if r['date'])
        if ds:
            st['period'] = {'start': ds[0], 'end': ds[-1], 'how': 'rows'}
    elif st['period'] and not st['period']['start'] and st['rows']:
        ds = sorted(r['date'] for r in st['rows'] if r['date'])
        if ds:
            st['period']['start'] = ds[0] if ds[0] < st['period']['end'] else st['period']['end']
    reconcile(st)
    return st


_ISO_PARTS = jsre('^(\\d{4})-(\\d{2})-(\\d{2})')


def nice_date(s):
    """2026-09-01 as 1 Sep 2026."""
    if not s:
        return ''
    m = _ISO_PARTS.search(s)
    return str(int(m.group(3))) + ' ' + MONTHS_SHORT[int(m.group(2)) - 1] + ' ' + m.group(1)


def summary_value(st, key):
    """A figure from the summary box, signed as the rows are."""
    s = st['summary'].get(key)
    if not s:
        return None
    a = s['amount']
    if st['account'].get('kind') == 'card':
        if key in ('opening', 'closing'):
            return a['pence'] if (a['mark'] == 'CR' or a['neg']) else -a['pence']
        return a['pence']
    if key in ('opening', 'closing'):
        return -a['pence'] if (a['neg'] or a['mark'] == 'DR') else a['pence']
    return a['pence']


def reconcile(st):
    """Walks the rows checking each printed balance."""
    rows_all = [r for r in st['allRows'] if not r.get('deleted')]
    opening = None
    first_open = next((r for r in rows_all if r.get('special') == 'open' and r['balance'] is not None), None)
    if first_open is not None and _index(rows_all, first_open) <= 1:
        opening = first_open['balance']
    if opening is None:
        opening = summary_value(st, 'opening')
    if opening is None:
        first = next((r for r in rows_all if not r.get('special')), None)
        if first is not None and first.get('balance') is not None:
            opening = first['balance'] - first['value']
    if opening is None and is_num(st.get('endBalance')):
        # a download that gives only its final balance: work the opening back
        opening = st['endBalance']
        for r in rows_all:
            if not r.get('special'):
                opening -= r['value']
    st['opening'] = opening
    prev = opening
    seg = []
    fixed = bad = ok = checkpoints = 0
    mismatches = []
    for idx, r in enumerate(rows_all):
        if not r.get('special'):
            r['check'] = {'status': 'unchecked'}
            seg.append(r)
        bal = r.get('balance')
        if bal is None:
            continue
        if r.get('special') == 'open' and idx > 1 and prev is not None and not seg:
            if bal != prev:
                mismatches.append({'page': r['page'], 'diff': bal - prev,
                                   'text': 'The balance brought forward on page ' + str(r['page'])
                                           + ' does not match the page before.'})
            prev = bal
            continue
        if prev is None:
            for s in seg:
                s['check'] = {'status': 'unchecked', 'note': 'No balance before this row to check it against.'}
            prev = bal
            seg = []
            continue
        total = sum(s['value'] for s in seg)
        diff = bal - (prev + total)
        checkpoints += 1
        if diff != 0 and seg:
            flip = next((s for s in seg if 2 * s['value'] == -diff and not s.get('edited')), None)
            if flip is not None and not st.get('noFix'):
                flip['value'] = -flip['value']
                flip['flipped'] = True
                diff = 0
                if flip.get('signSure') is False:
                    # the statement never said which way this went; the balance does
                    flip['check'] = {'status': 'ok', 'against': bal, 'note': (
                        'The statement does not mark this as in or out; the balance went down, so it is money out.'
                        if flip['value'] < 0 else
                        'The statement does not mark this as in or out; the balance went up, so it is money in.')}
                    ok += 1
                else:
                    flip['check'] = {'status': 'fixed', 'note': (
                        'Read as money in, but the balance went down by this much, so it is money out.'
                        if flip['value'] < 0 else
                        'Read as money out, but the balance went up by this much, so it is money in.')}
                    fixed += 1
        if diff == 0:
            for s in seg:
                if s['check']['status'] != 'fixed' and not s.get('flipped'):
                    s['check'] = {'status': 'ok', 'against': bal}
                    ok += 1
        else:
            note = mismatch_note(diff, seg)
            for s in seg:
                s['check'] = {'status': 'mismatch', 'diff': diff, 'note': note}
                bad += 1
            mismatches.append({'page': r['page'], 'diff': diff, 'rows': [s['id'] for s in seg],
                               'text': where_note(seg, r) + note})
        prev = bal
        seg = []
    tail = sum(s['value'] for s in seg)
    closing_printed = summary_value(st, 'closing')
    live = [r for r in st['rows'] if not r.get('deleted')]
    sum_in = sum(r['value'] for r in live if r['value'] > 0)
    sum_out = -sum(r['value'] for r in live if r['value'] < 0)
    totals = []
    no_row_balances = not any(not r.get('deleted') and r.get('balance') is not None for r in st['rows'])
    if seg and prev is not None and closing_printed is not None and no_row_balances and \
            st['account'].get('kind') == 'card':
        # a card statement with no running balance: the payments are checked
        # together against the new balance, and no one row is blamed
        diff = closing_printed - (prev + tail)
        checkpoints += 1
        for s in seg:
            s['check'] = ({'status': 'ok', 'against': closing_printed, 'how': 'totals'} if diff == 0 else
                          {'status': 'totals', 'how': 'totals'})
        if diff == 0:
            ok += len(seg)
        else:
            amt = money(abs(diff))
            mismatches.append({'page': seg[0]['page'], 'diff': diff, 'rows': [], 'text': (
                'The new balance owes ' + amt + ' more than these payments explain: a purchase of ' + amt
                + ' may be missing from the list, or one misread.' if diff < 0 else
                'The new balance owes ' + amt + ' less than these payments explain: a payment or refund of ' + amt
                + ' may be missing from the list, or one misread.')})
    elif seg and prev is not None and closing_printed is not None:
        diff = closing_printed - (prev + tail)
        checkpoints += 1
        for s in seg:
            if diff == 0:
                s['check'] = {'status': 'ok', 'against': closing_printed, 'how': 'closing'}
                ok += 1
            else:
                s['check'] = {'status': 'mismatch', 'diff': diff, 'note': mismatch_note(diff, seg)}
                bad += 1
        if diff != 0:
            mismatches.append({'page': seg[0]['page'], 'diff': diff, 'rows': [s['id'] for s in seg],
                               'text': where_note(seg, seg[-1]) + mismatch_note(diff, seg)})
    elif seg and not checkpoints:
        for s in seg:
            s['check'] = {'status': 'totals'}
    closing = None if prev is None else prev + tail
    st['closing'] = closing_printed if closing_printed is not None else closing
    card = st['account'].get('kind') == 'card'

    def want(label, key, got):
        v = summary_value(st, key)
        if v is None:
            return
        totals.append({'label': label, 'printed': v, 'worked': got, 'ok': v == got, 'key': key})

    if card:
        want('Payments and credits', 'in', sum_in)
        spend = summary_value(st, 'out')
        if spend is not None:
            extra = (summary_value(st, 'interest') or 0) + (summary_value(st, 'fees') or 0)
            totals.append({'label': 'New spending, interest and fees', 'printed': spend + extra, 'worked': sum_out,
                           'ok': spend + extra == sum_out, 'key': 'out'})
    else:
        want('Total paid in', 'in', sum_in)
        want('Total paid out', 'out', sum_out)
    if opening is not None and summary_value(st, 'closing') is not None:
        worked = opening + sum_in - sum_out
        totals.append({'label': 'New balance' if card else 'Closing balance', 'printed': summary_value(st, 'closing'),
                       'worked': worked, 'ok': worked == summary_value(st, 'closing'), 'key': 'closing'})
    if card and not checkpoints:
        all_ok = bool(totals) and all(t['ok'] for t in totals)
        for s in st['rows']:
            if s['check']['status'] in ('totals', 'unchecked'):
                # with no totals printed there is nothing to say either way
                s['check'] = {'status': 'ok' if all_ok else 'totals', 'how': 'totals'} if totals else {'status': 'unchecked'}
        if all_ok:
            ok = len(st['rows'])
    st['checks'] = {'ok': ok, 'bad': bad, 'fixed': fixed, 'checkpoints': checkpoints, 'mismatches': mismatches,
                    'totals': totals, 'sumIn': sum_in, 'sumOut': sum_out, 'opening': opening, 'closing': st['closing']}
    totals_ok = all(t['ok'] for t in totals)
    st['checks']['missing'] = None
    if (st.get('missingPages') or st.get('cutShort')) and not totals_ok and not bad:
        tin = next((t for t in totals if t['key'] == 'in'), None)
        tout = next((t for t in totals if t['key'] == 'out'), None)
        st['checks']['missing'] = {'in': tin['printed'] - tin['worked'] if tin else None,
                                   'out': tout['printed'] - tout['worked'] if tout else None}
    if not st['rows']:
        st['verdict'] = 'problem'
    elif st['checks']['missing'] and not bad:
        st['verdict'] = 'incomplete'
    elif bad or not totals_ok:
        st['verdict'] = 'mismatch'
    elif not checkpoints and not totals:
        st['verdict'] = 'unchecked'
    elif fixed:
        st['verdict'] = 'fixed'
    else:
        st['verdict'] = 'agrees'
    return st


def _index(rows, row):
    for i, r in enumerate(rows):
        if r is row:
            return i
    return -1


def where_note(seg, at):
    """Where a disagreement is, in words a person can find on the page."""
    r = seg[-1] if seg else at
    if not r:
        return ''
    what = ' '.join((r.get('desc') or r.get('text') or '').split(' ')[:4])
    return 'At ' + (nice_date(r['date']) if r.get('date') else 'the line') + (', ' + what if what else '') + ': '


def mismatch_note(diff, seg):
    amt = money(abs(diff))
    if not seg:
        return 'The balance moves by ' + amt + ' here with no payment printed to explain it.'
    if len(seg) == 1:
        return 'The balance is ' + amt + (' higher' if diff > 0 else ' lower') + \
            ' than this row explains. A row may be missing above it, or the amount misread.'
    return 'The balance is ' + amt + (' higher' if diff > 0 else ' lower') + ' than these ' + str(len(seg)) + \
        ' rows explain. A payment of ' + amt + ' may be missing or misread here.'
