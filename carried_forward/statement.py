"""From the words on the pages to the statement's rows. Finds the table's
headings (on one line or two), works out where each column sits from the
headings and the way the amounts line up, reads each line into date,
payment type, details, money out, money in and balance, joins details that
run onto a second line, carries a date down when a bank prints it once a
day, and reads the summary box, the period and the account.
"""

import math
from functools import cmp_to_key

from .jscompat import INF, js_max, js_min, jsre, lower, squash, test, trim, truthy, upper
from .values import date_order, decimal_style, iso, parse_amount, parse_date

# Headings in English, and in Czech, Slovak and German for accounts held abroad.
ROLE_TESTS = [
    ('date2', jsre('^(date posted|posted|posting date|posted date|date entered|entry date|datum zaúčtování|valuta|'
                   'wertstellung)$')),
    ('date', jsre('^((transaction|trans|txn|value|effective|payment) )?date( of transaction)?$|'
                  '^(datum|dátum)( operace| transakce| pohybu| transakcie)?$|^buchungstag$|^buchungsdatum$')),
    ('type', jsre('^(type|code|tran type|transaction type|payment type|pay type|typ|druh)$')),
    ('out', jsre('^(paid out|money out|out|debits?|withdrawals?|payments( out)?|spent|outgoings|amount out|dr|'
                 'debit amount|withdrawn|outgoing|výdaje?|výdavky|debet|soll|ausgang)$')),
    ('in', jsre('^(paid in|money in|in|credits?|deposits?|receipts?|received|amount in|cr|credit amount|incoming|'
                'příjmy?|príjmy?|kredit|haben|eingang)$')),
    ('balance', jsre('^(running )?balance( after)?$|^balance (b\\/f )?$|^(zůstatek|zostatok|saldo|kontostand)$')),
    ('amount', jsre('^(amount|value|transaction amount|sum|amount in currency|částka|čiastka|suma|betrag|objem)$')),
    ('desc', jsre('details|description|particulars|narrative|^transactions?$|payee|merchant|reference|memo|'
                  '^payment type and details$|^transaction details$|^what$|^popis|účel|zpráva|protistrana|^názov|'
                  'buchungstext|verwendungszweck|beschreibung')),
]

_CURRENCY_HEAD = jsre('\\(?\\s*[\\u00a3$\\u20ac]\\s*\\)?')
_CODE_HEAD = jsre('\\b(gbp|eur|usd)\\b')
_PUNCT_HEAD = jsre('[():*.]')


def clean_head(t):
    t = lower(t)
    t = _CURRENCY_HEAD.sub(' ', t)
    t = _CODE_HEAD.sub(' ', t)
    t = _PUNCT_HEAD.sub(' ', t)
    return trim(squash(t))


def role_of(t):
    t = clean_head(t)
    if not t or len(t) > 40:
        return None
    for role, regex in ROLE_TESTS:
        if test(regex, t):
            return role
    return None


# a line whose details are exactly one of these is a balance line, whatever
# column its figure sits in; one that only starts with a balance phrase is a
# balance line only when no money moved on it
EXACT_OPEN = jsre('^(balance brought forward|brought forward|balance b\\/?f|opening balance|previous (statement )?balance|'
                  'start(ing)? balance|balance from previous statement)$', 'i')
EXACT_CLOSE = jsre('^(balance carried forward|carried forward|balance c\\/?f|closing balance|end(ing)? balance)$', 'i')
OPEN_RE = jsre('^(balance brought forward|brought forward|balance b\\/?f|opening balance|previous balance|'
               'balance from previous( statement| page)?|start(ing)? balance|balance at start( of period)?|'
               'bal(ance)? b\\/fwd|b\\/f)\\b', 'i')
CLOSE_RE = jsre('^(balance carried forward|carried forward|balance c\\/?f|closing balance|balance at end( of period)?|'
                'end(ing)? balance|bal(ance)? c\\/fwd|c\\/f)\\b|^(totals?|total for (this )?(page|period)|'
                'sub ?totals?)$', 'i')


def cells_of(line):
    """Header cells: words on a line grouped by small gaps."""
    cells = []
    cur = None
    for w in line.words:
        if cur is not None and w.x0 - cur['x1'] < 0.9 * line.size:
            cur['words'].append(w)
            cur['x1'] = js_max(cur['x1'], w.x1)
            cur['text'] += ' ' + w.text
        else:
            cur = {'words': [w], 'x0': w.x0, 'x1': w.x1, 'text': w.text, 'y': line.y}
            cells.append(cur)
    return cells


def _by_x0(p, q):
    d = p['x0'] - q['x0']
    return 0 if d != d else (-1 if d < 0 else (1 if d > 0 else 0))


def find_header(lines):
    """Finds a table heading on a page: one line, or two lines whose cells
    stack. Returns {'cells': [{'role', 'x0', 'x1', 'text'}], 'y0', 'y1',
    'lineIndex', ...} or None."""
    best = None
    for i in range(len(lines)):
        tries = [[i]]
        if i + 1 < len(lines) and lines[i + 1].y - lines[i].y < 2.2 * lines[i].size:
            tries.append([i, i + 1])
        for st in tries:
            if len(st) == 1:
                cells = cells_of(lines[i])
            else:
                top = cells_of(lines[i])
                bottom = cells_of(lines[i + 1])
                cells = [dict(c, parts=[c]) for c in top]
                for b in bottom:
                    hit = next((c for c in cells if b['x0'] < c['x1'] + 2 and b['x1'] > c['x0'] - 2), None)
                    if hit is not None:
                        hit['text'] += ' ' + b['text']
                        hit['x0'] = js_min(hit['x0'], b['x0'])
                        hit['x1'] = js_max(hit['x1'], b['x1'])
                        hit['words'] = hit['words'] + b['words']
                    else:
                        cells.append(dict(b, parts=[b]))
                cells.sort(key=cmp_to_key(_by_x0))
            roles = [role_of(c['text']) for c in cells]
            known = len([r for r in roles if r])
            if any(r is None for r in roles) and known < 3:
                continue
            money = len([r for r in ('out', 'in', 'amount', 'balance') if r in roles])
            if not ('date' in roles or 'date2' in roles) or not money or known < 3:
                continue
            unknown = len([r for r in roles if not r])
            if unknown > 1:
                continue
            score = known * 10 - unknown * 5 + (1 if len(st) == 1 else 0)
            if best is None or score > best['score'] or \
                    (score == best['score'] and len(st) > len(best['set']) and len(st) == 2):
                out = [{'role': roles[k] or 'ignore', 'x0': c['x0'], 'x1': c['x1'], 'text': c['text']}
                       for k, c in enumerate(cells)]
                best = {'score': score, 'set': st, 'cells': out, 'y0': lines[i].y - lines[i].size,
                        'y1': lines[st[-1]].y + 2, 'lineIndex': st[-1]}
        if best is not None and best['set'][0] == i:
            break
    if best is None:
        return None
    seen_date = False
    for c in best['cells']:
        if c['role'] in ('date', 'date2'):
            if not seen_date:
                c['role'] = 'date'
                seen_date = True
            else:
                c['role'] = 'date2'
    return best


SUFFIX_RE = jsre('^(CR|DR|D|OD|C)\\.?$', 'i')
NUMERIC_RE = jsre('^[(\\-\\u2212\\u2013]?[\\u00a3$\\u20ac]?[(\\-\\u2212\\u2013]?\\d(?:[\\d,.\\s]*\\d)?'
                  '[)\\-\\u2212\\u2013]?(CR|DR|D|OD|C)?$', 'i')
_CURRENCY_ONLY = jsre('^[\\u00a3$\\u20ac]$')
_CURRENCY_OR_OPEN = jsre('^[\\u00a3$\\u20ac(\\-]$')
_TRAILING_SIGN = jsre('^[\\-\\u2212)]$')
_THOUSANDS_HEAD = jsre('^[(\\-\\u2212]?\\d{1,3}$')
_THOUSANDS_TAIL = jsre('^\\d{3}(?:,\\d{2})?$')
_DECIMALS_END = jsre(',\\d{2}$')


def money_tokens(words, style):
    """Joins a number with the bits printed next to it (a pound sign, a CR or
    D mark, a minus sign) into money tokens: {'text', 'x0', 'x1', 'words',
    'amount'}."""
    out = []
    i = 0
    n = len(words)
    while i < n:
        w = words[i]
        if not test(NUMERIC_RE, w.text) and not test(_CURRENCY_ONLY, w.text):
            i += 1
            continue
        t = w.text
        x0 = w.x0
        x1 = w.x1
        used = [w]
        # 18 430,50 printed with a space between the thousands
        if style == 'eu' and test(_THOUSANDS_HEAD, t):
            while i + 1 < n and test(_THOUSANDS_TAIL, words[i + 1].text) and words[i + 1].x0 - x1 < 0.45 * w.size \
                    and not test(_DECIMALS_END, t):
                i += 1
                t += ' ' + words[i].text
                x1 = words[i].x1
                used.append(words[i])
        if test(_CURRENCY_OR_OPEN, w.text) and i + 1 < n and words[i + 1].x0 - w.x1 < 0.6 * w.size:
            i += 1
            t += words[i].text
            x1 = words[i].x1
            used.append(words[i])
        nx = words[i + 1] if i + 1 < n else None
        if nx is not None and nx.x0 - x1 < 0.8 * nx.size and (test(SUFFIX_RE, nx.text) or test(_TRAILING_SIGN, nx.text)):
            i += 1
            t += ' ' + nx.text
            x1 = nx.x1
            used.append(nx)
        a = parse_amount(t, style)
        if a:
            out.append({'text': t, 'x0': x0, 'x1': x1, 'words': used, 'amount': a})
        i += 1
    return out


MONEY_ROLES = ('out', 'in', 'amount', 'balance')


def columns_for(header, lines, style):
    """Builds column zones for a page from its heading and the amounts below it."""
    start_y = header['y1']
    money_cells = [c for c in header['cells'] if c['role'] in MONEY_ROLES]
    below = [l for l in lines if l.y > start_y]
    clusters = []
    for ln in below:
        for t in money_tokens(ln.words, style):
            if t['x0'] < header['cells'][0]['x0'] - 2:
                continue
            c = next((k for k in clusters if abs(k['right'] - t['x1']) < 3.5), None)
            if c is None:
                c = {'right': t['x1'], 'x0': t['x0'], 'x1': t['x1'], 'n': 0}
                clusters.append(c)
            c['x0'] = js_min(c['x0'], t['x0'])
            c['x1'] = js_max(c['x1'], t['x1'])
            c['n'] += 1
    zones = [{'role': c['role'], 'head': c, 'x0': c['x0'], 'x1': c['x1'],
              'money': any(c is m for m in money_cells)} for c in header['cells']]
    for k in clusters:
        if k['n'] < 1:
            continue
        best_z = None
        best_d = INF
        for z in zones:
            if not z['money']:
                continue
            overlap = js_min(k['x1'], z['head']['x1']) - js_max(k['x0'], z['head']['x0'])
            d = -overlap if overlap > 0 else js_min(abs(k['x1'] - z['head']['x1']), abs(k['x0'] - z['head']['x0']))
            if d < best_d:
                best_d = d
                best_z = z
        if best_z is not None and best_d < 60:
            best_z['dataX0'] = js_min(best_z.get('dataX0', INF), k['x0'])
            best_z['dataX1'] = js_max(best_z.get('dataX1', -INF), k['x1'])
    zones.sort(key=cmp_to_key(_by_x0))
    for z in zones:
        if z['money']:
            z['l'] = js_min(z['head']['x0'], z.get('dataX0', z['head']['x0']))
            z['r'] = js_max(z['head']['x1'], z.get('dataX1', z['head']['x1']))
        else:
            z['l'] = z['head']['x0']
            z['r'] = z['head']['x1']
    cols = []
    for i, z in enumerate(zones):
        n = zones[i + 1] if i + 1 < len(zones) else None
        divider = None
        if n is not None:
            if n['money'] and z['money']:
                divider = (z['r'] + n['l']) / 2
            elif n['money']:
                divider = n['l'] - 2
            elif z['money']:
                divider = (z['r'] + n['l']) / 2
            else:
                divider = n['l'] - 2
            if divider < z['l'] + 4:
                divider = (z['l'] + n['l']) / 2
        cols.append({'role': z['role'], 'x1': INF if divider is None else divider})
    left = -INF
    for c in cols:
        c['x0'] = left
        left = c['x1']
    return [{'role': c['role'], 'x0': c['x0'], 'x1': c['x1']} for c in cols]


def zone_of(cols, x):
    for i, c in enumerate(cols):
        if c['x0'] <= x < c['x1']:
            return i
    return 0 if x < cols[0]['x0'] else len(cols) - 1


def cells_by_column(line, cols, style):
    """Splits a line into cells by the page's columns. Money tokens go by their
    right edge (figures line up on the right); words by their middle."""
    cells = [{'words': [], 'money': []} for _ in cols]
    tokens = money_tokens(line.words, style)
    used = set()
    for t in tokens:
        i = zone_of(cols, t['x1'] - 1)
        if cols[i]['role'] in MONEY_ROLES:
            cells[i]['money'].append(t)
            for w in t['words']:
                used.add(id(w))
    for w in line.words:
        if id(w) in used:
            continue
        i = zone_of(cols, (w.x0 + w.x1) / 2)
        cells[i]['words'].append(w)
    return cells


TYPE_CODES = jsre('^(DD|SO|BGC|BP|FPI|FPO|FP|DEB|DPC|CHQ|ATM|CPT|CR|DR|TFR|CHG|INT|VIS|POS|BAC|BACS|FT|IBP|OBP|PAY|'
                  'SAL|COM|MPI|MPO|\\)\\)\\))$')
_FIRST_WORD = jsre('^\\S+\\s+')
_LONE_CURRENCY = jsre('^[\u00a3$\u20ac]$')


def _num_or_none(v):
    return v if math.isfinite(v) else None


def read_table(doc, columns=None, keep_guess=False):
    """Reads every page's table rows. columns may give columns to use instead
    of the ones found: {'all': cols} or {'page number': cols}. keep_guess
    marks such columns as guessed rather than set by the person."""
    all_texts = [w.text for p in doc['pages'] for l in p['lines'] for w in l.words]
    style = decimal_style(all_texts)
    order = date_order(all_texts)
    pages = []
    rows = []
    last_cols = None
    last_header = None
    pending = None
    current = None
    for page in doc['pages']:
        info = {'n': page['n'], 'header': None, 'columns': None, 'how': None, 'rows': 0, 'kind': page['kind'],
                'specials': []}
        pages.append(info)
        if not page['lines']:
            continue
        forced = None
        if columns:
            forced = columns.get(str(page['n']))
            if not truthy(forced):
                forced = columns.get('all')
        header = find_header(page['lines'])
        cols = None
        if truthy(forced):
            cols = [{'role': c['role'], 'x0': -INF if c.get('x0') is None else c['x0'],
                     'x1': INF if c.get('x1') is None else c['x1']} for c in forced]
            info['how'] = 'guessed' if keep_guess else 'yours'
            if header is None and last_header is not None:
                header = {'y1': 0, 'cells': last_header['cells'], 'lineIndex': -1}
            if header is None:
                header = {'y1': 0, 'cells': [], 'lineIndex': -1}
        elif header is not None:
            cols = columns_for(header, page['lines'], style)
            info['how'] = 'headings'
        elif last_cols is not None:
            cols = last_cols
            header = {'y1': 0, 'cells': last_header['cells'], 'lineIndex': -1}
            info['how'] = 'previous page'
        else:
            g = guess_columns(page['lines'], style)
            if g:
                cols = g['cols']
                header = {'y1': g['y1'], 'cells': [], 'lineIndex': -1}
                info['how'] = 'guessed'
        if cols is None:
            continue
        info['header'] = {'y': header['y1'], 'cells': header['cells']} if header['lineIndex'] >= 0 else None
        info['columns'] = [{'role': c['role'], 'x0': _num_or_none(c['x0']), 'x1': _num_or_none(c['x1'])}
                           for c in cols]
        last_cols = cols
        if header['cells']:
            last_header = header
        last_row_y = None
        line_gap = 0
        for li, line in enumerate(page['lines']):
            if line.y <= header['y1']:
                continue
            cells = cells_by_column(line, cols, style)

            def get(role):
                parts = []
                for i, c in enumerate(cols):
                    if c['role'] == role:
                        parts.extend(w.text for w in cells[i]['words'])
                    elif role == 'desc' and c['role'] in MONEY_ROLES:
                        # the end of a long description that runs on into a money column
                        parts.extend(w.text for w in cells[i]['words']
                                     if not test(SUFFIX_RE, w.text) and not test(_LONE_CURRENCY, w.text)
                                     and all(w.x1 < t['x0'] for t in cells[i]['money']))
                return ' '.join(parts)

            def money_of(role):
                found = None
                for i, c in enumerate(cols):
                    if c['role'] == role and cells[i]['money']:
                        found = cells[i]['money'][-1]
                return found

            date_text = get('date')
            date = parse_date(date_text, order)
            date2_text = get('date2')
            desc_text = get('desc')
            type_text = get('type')
            out = money_of('out')
            inn = money_of('in')
            amt = money_of('amount')
            bal = money_of('balance')
            full_text = line.text
            # a balance line, not a payment: either its words are exactly a
            # balance phrase, or they start with one and nothing moved
            still = not out and not inn and not amt
            dt0 = trim(desc_text)
            if test(EXACT_OPEN, dt0) or (still and (test(OPEN_RE, dt0)
                                                    or test(OPEN_RE, _FIRST_WORD.sub('', full_text, count=1)))):
                special = 'open'
            elif test(EXACT_CLOSE, dt0) or (still and test(CLOSE_RE, dt0)):
                special = 'close'
            else:
                special = None
            has_move = bool(out or inn or amt)
            gap = 0 if last_row_y is None else line.y - last_row_y
            if not line_gap and last_row_y is not None and gap > 0:
                line_gap = gap
            if special:
                v = bal or amt or inn or out
                info['specials'].append({'kind': special, 'y': line.y, 'text': desc_text or full_text,
                                         'balance': v['amount'] if v else None})
                if special == 'open' and date:
                    current = date
                rows.append({'special': special, 'page': page['n'], 'y': line.y, 'line': li,
                             'balance': v['amount'] if v else None, 'text': trim(desc_text or full_text),
                             'date': date or current})
                last_row_y = line.y
                pending = None
                continue
            if has_move:
                if date:
                    current = date
                row = {
                    'page': page['n'], 'y': line.y, 'line': li, 'date': date or current,
                    'dateText': date_text or (pending['dateText'] if pending else ''),
                    'dateShown': bool(date) or bool(pending and pending['date']),
                    'posted': parse_date(date2_text, order), 'type': type_text, 'desc': [],
                    'out': out['amount'] if out else None, 'in': inn['amount'] if inn else None,
                    'amount': amt['amount'] if amt else None, 'balance': bal['amount'] if bal else None,
                }
                if pending:
                    row['desc'] = pending['desc'] + row['desc']
                    if not date and pending['date']:
                        row['date'] = pending['date']
                        current = pending['date']
                    if not row['type'] and pending['type']:
                        row['type'] = pending['type']
                    pending = None
                if desc_text:
                    row['desc'].append(desc_text)
                if not row['type']:
                    first = (row['desc'][0] if row['desc'] else '').split(' ')[0]
                    if test(TYPE_CODES, first) and len(row['desc'][0]) > len(first):
                        row['type'] = first
                        row['desc'][0] = row['desc'][0][len(first) + 1:]
                rows.append(row)
                info['rows'] += 1
                last_row_y = line.y
                continue
            if bal and not desc_text and not type_text:
                prev = rows[-1] if rows else None
                if prev and not prev.get('special') and prev['balance'] is None and prev['page'] == page['n'] \
                        and gap < 2.2 * line.size:
                    prev['balance'] = bal['amount']
                last_row_y = line.y
                continue
            txt = trim(' '.join(x for x in (type_text, desc_text) if x))
            if not txt:
                continue
            near = last_row_y is not None and gap <= js_max(2.1 * line.size, line_gap * 1.6 + 1)
            if date and desc_text:
                pending = {'date': date, 'dateText': date_text, 'desc': [desc_text], 'type': type_text}
                last_row_y = line.y
                continue
            if pending and near:
                pending['desc'].append(txt)
                last_row_y = line.y
                continue
            prev = rows[-1] if rows else None
            if near and prev and not prev.get('special') and prev['page'] == page['n'] and not date_text:
                prev['desc'].append(txt)
                last_row_y = line.y
    return {'rows': rows, 'pages': pages, 'style': style, 'order': order}


def guess_columns(lines, style):
    """Columns for a table with no headings: dates on the left, then figures
    lined up on their right edges."""
    order = 'dmy'
    clusters = []
    date_left = INF
    date_right = -INF
    first_y = None
    for ln in lines:
        first = [w.text for w in ln.words[:3]]
        date_end = -1
        for k in range(1, min(3, len(first)) + 1):
            if parse_date(' '.join(first[:k]), order):
                date_end = k
        toks = money_tokens(ln.words, style)
        if date_end < 0 or not toks:
            continue
        if first_y is None:
            first_y = ln.y - ln.size
        date_left = js_min(date_left, ln.words[0].x0)
        date_right = js_max(date_right, ln.words[date_end - 1].x1)
        for t in toks:
            if t['x0'] < ln.words[date_end - 1].x1 + 20:
                continue
            c = next((k for k in clusters if abs(k['right'] - t['x1']) < 3.5), None)
            if c is None:
                c = {'right': t['x1'], 'x0': t['x0'], 'n': 0}
                clusters.append(c)
            c['x0'] = js_min(c['x0'], t['x0'])
            c['n'] += 1
    good = sorted([c for c in clusters if c['n'] >= 2],
                  key=cmp_to_key(lambda a, b: _sign(a['right'] - b['right'])))
    if not good or date_left in (INF, -INF) or date_left != date_left:
        return None
    roles = ['out', 'in', 'balance'] if len(good) >= 3 else ['amount', 'balance'] if len(good) == 2 else ['amount']
    use = good[-len(roles):]
    cols = [{'role': 'date', 'x0': -INF, 'x1': date_right + 3}]
    desc_end = use[0]['x0'] - 3
    cols.append({'role': 'desc', 'x0': date_right + 3, 'x1': desc_end})
    left = desc_end
    for i, c in enumerate(use):
        nxt = use[i + 1] if i + 1 < len(use) else None
        right = (c['right'] + nxt['x0']) / 2 if nxt else INF
        cols.append({'role': roles[i], 'x0': left, 'x1': right})
        left = right
    return {'cols': cols, 'y1': 0 if first_y is None else first_y - 1}


def _sign(v):
    return 0 if v != v else (-1 if v < 0 else (1 if v > 0 else 0))


# ---- the summary box, the account and who issued it --------------------------------

SUMMARY_LABELS = [
    ('opening', jsre('^(opening balance|previous (statement )?balance|start(ing)? balance|balance at start|'
                     'balance from (your )?previous statement|last statement balance|balance on \\S.*|'
                     'balance as at \\S.*|počáteční zůstatek|počiatočný zostatok|anfangssaldo|alter kontostand)$')),
    ('closing', jsre('^(closing balance|new balance|end(ing)? balance|balance at end|'
                     'statement balance|outstanding balance|current balance|amount (now )?owed|konečný zůstatek|'
                     'konečný zostatok|endsaldo|neuer kontostand)$')),
    ('in', jsre('^(total )?(paid in|money in|credits|deposits|payments in|payments and credits|payments & credits|'
                'payments ?\\/ ?credits|receipts|total in|total credits|total deposits|in|příjmy|príjmy|'
                'kreditní obraty|haben)$')),
    ('out', jsre('^(total )?(paid out|money out|debits|withdrawals|payments out|total out|total debits|'
                 'total withdrawals|new spending|purchases|spending|new transactions|out|výdaje|výdavky|'
                 'debetní obraty|soll)$')),
    ('interest', jsre('^(interest( charged| on purchases)?|total interest)$')),
    ('fees', jsre('^(fees( and charges)?|charges|fees & charges|total fees)$')),
    ('minimum', jsre('^(minimum (payment|amount)( due)?)$')),
    ('limit', jsre('^(credit limit)$')),
]


def label_pairs(line, style):
    """Label and figure pairs on a line, read left to right, so two boxes side
    by side ("Previous balance 412.60  Minimum payment 25.00") both count."""
    pairs = []
    toks = money_tokens(line.words, style)
    used = set()
    for t in toks:
        for w in t['words']:
            used.add(id(w))
    label = []
    for w in line.words:
        if id(w) in used:
            t = next((k for k in toks if any(x is w for x in k['words'])), None)
            if t is not None and t['words'][0] is w and label:
                pairs.append({'label': ' '.join(label), 'amount': t['amount'], 'x': t['x1']})
                label = []
            continue
        label.append(w.text)
    return pairs


_LABEL_PUNCT = jsre('[:\\u00a3]')
_BALANCE_ON = jsre('^balance (on|as at) ')
_DATED_LABEL = jsre('^(.*?balance|.*?zůstatek|.*?zostatok|.*?saldo) (on|at|as at|as of|k|ke|zum|am) (\\S.*)$')


def read_summary(doc, period, style):
    found = {}
    pages = doc['pages'][:1] + ([doc['pages'][-1]] if len(doc['pages']) > 1 else [])
    for p in pages:
        for ln in p['lines']:
            for pair in label_pairs(ln, style):
                full = trim(squash(_LABEL_PUNCT.sub(' ', lower(pair['label']))))
                # "Closing balance on 30 Sept 2026": the date is not part of the label
                dated = _DATED_LABEL.match(full)
                label = dated.group(1) if dated and dated.group(1) != 'balance' else full
                for key, regex in SUMMARY_LABELS:
                    if not test(regex, label):
                        continue
                    k = key
                    if test(_BALANCE_ON, label):
                        d = parse_date(_BALANCE_ON.sub('', label, count=1).replace(',', ''), 'dmy')
                        if d and period and period.get('start') and d['y'] is not None:
                            k = 'opening' if iso(d['y'], d['m'], d['d']) <= period['start'] else 'closing'
                        elif found.get('opening'):
                            k = 'closing'
                    if k not in found:
                        found[k] = {'amount': pair['amount'], 'label': pair['label'], 'page': p['n']}
                    break
    return found


_CURRENCY_LABEL = jsre('\\b(měna|mena|currency|währung)[:\\s]*(czk|eur|usd|gbp|chf|pln)\\b', 'i')
_CURRENCY_CODE = jsre('\\b(czk|eur|usd|gbp|chf|pln)\\b', 'i')
_CZK = jsre('\\bKč\\b|\\bCZK\\b')
_EUR = jsre('\\u20ac|\\bEUR\\b')
_GBP = jsre('\\u00a3|\\bGBP\\b')


def find_currency(txt):
    """The account's currency: pounds unless the statement says otherwise."""
    t = txt[:4000]
    m = _CURRENCY_LABEL.search(t)
    if m:
        return upper(_CURRENCY_CODE.search(m.group(0)).group(0))
    if test(_CZK, t):
        return 'CZK'
    if test(_EUR, t) and not test(_GBP, t):
        return 'EUR'
    return 'GBP'


_SORT_CODE = jsre('sort\\s*code[:\\s]*(\\d{2})[\\s\\-](\\d{2})[\\s\\-](\\d{2})', 'i')
_ACCOUNT_NO = jsre('account\\s*(?:number|no\\.?)[:\\s]*(\\d{6,10})\\b', 'i')
_CARD_ENDING = jsre('(?:card|account)\\s*(?:number\\s*)?ending\\s*(?:in\\s*)?[:\\s]*(\\d{4})\\b', 'i')
_MASKED = jsre('(?:[*x\\u2022]{4}[\\s-]?){3}(\\d{4})\\b', 'i')
_IBAN = jsre('\\b([A-Z]{2}\\d{2}(?:\\s?[A-Z0-9]{4}){3,7}(?:\\s?[A-Z0-9]{1,3})?)\\b')
_IBAN_START = jsre('^GB|^IE|^[A-Z]{2}\\d{2}')
_OTHER_NO = jsre('(?:roll|member(?:ship)?|customer)\\s*(?:number|no\\.?)?[:\\s]*([A-Z0-9\\-]*\\d[A-Z0-9\\-]*)\\b', 'i')
_CZECH_NO = jsre('(?:číslo účtu|číslo účtu\\/kód banky|account)[:\\s]*(\\d{1,6}-?\\d{2,10}\\/\\d{4})', 'i')
_CARD_WORDS = jsre('credit limit|minimum payment|card number|available credit|card ending|new spending')
_SAVINGS_WORDS = jsre('saver|savings|isa\\b|interest rate|roll number')
_ANY_SPACE = jsre('\\s')


def read_account(doc):
    first = doc['pages'][0] if doc['pages'] else None
    txt = '\n'.join('\n'.join(l.text for l in p['lines']) for p in doc['pages'][:2])
    acc = {}
    m = _SORT_CODE.search(txt)
    if m:
        acc['sortCode'] = m.group(1) + '-' + m.group(2) + '-' + m.group(3)
    m = _ACCOUNT_NO.search(txt)
    if m:
        acc['number'] = m.group(1)
    m = _CARD_ENDING.search(txt) or _MASKED.search(txt)
    if m:
        acc['cardEnding'] = m.group(1)
    m = _IBAN.search(txt)
    if m and test(_IBAN_START, m.group(1)):
        acc['iban'] = _ANY_SPACE.sub('', m.group(1))
    m = _OTHER_NO.search(txt) or _CZECH_NO.search(txt)
    if m:
        acc['other'] = m.group(1)
    issuer = ''
    if first:
        top = [l for l in first['lines'] if l.y < first['height'] * 0.22]
        biggest = 0
        for l in top:
            biggest = js_max(biggest, l.size)
        big = [l for l in top if l.size >= biggest - 0.5]
        if big:
            ws = []
            for x in [x for x in big[0].words if x.size >= biggest - 0.5]:
                if ws and x.x0 - ws[-1].x1 > 2 * x.size:
                    break
                ws.append(x)
            issuer = ' '.join(x.text for x in ws)
    acc['issuer'] = trim(squash(issuer))
    top_text = ''
    if first:
        head = find_header(first['lines'])
        cut = head['y0'] if head else first['height'] * 0.35
        top_text = '\n'.join(l.text for l in first['lines'] if l.y < cut)
    low = lower(top_text)
    acc['kind'] = 'card' if test(_CARD_WORDS, low) else 'savings' if test(_SAVINGS_WORDS, low) else 'current'
    if acc.get('sortCode') and acc.get('number'):
        acc['key'] = acc['sortCode'] + ' ' + acc['number']
    elif acc.get('iban'):
        acc['key'] = acc['iban']
    elif acc.get('cardEnding'):
        acc['key'] = (acc['issuer'] or 'card') + ' card ' + acc['cardEnding']
    elif acc.get('other'):
        acc['key'] = (acc['issuer'] or '') + ' ' + acc['other']
    else:
        acc['key'] = acc['issuer'] or 'account'
    if acc.get('sortCode') and acc.get('number'):
        acc['label'] = acc['sortCode'] + ' \u2026' + acc['number'][-4:]
    elif acc.get('cardEnding'):
        acc['label'] = 'card ending ' + acc['cardEnding']
    elif acc.get('iban'):
        acc['label'] = acc['iban'][:4] + ' \u2026' + acc['iban'][-4:]
    elif acc.get('other'):
        acc['label'] = acc['other']
    else:
        acc['label'] = ''
    return acc
