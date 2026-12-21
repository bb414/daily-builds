"""Several statements at once: grouped by account, put in date order, checked
end to start (each closing balance should be the next opening balance, and
a month with no statement shows up as a gap), with payments that appear on
two overlapping statements kept once. The person's own corrections (a row
edited, removed or added, a sign turned) are applied here and every check
is run again.
"""

from functools import cmp_to_key

from .check import nice_date, read_statement, reconcile
from .jscompat import is_num, jsre, js_str, lower, lt, squash, trim, upper
from .values import day_number, from_day_number


def _clone_row(r):
    c = dict(r)
    c['check'] = dict(r.get('check') or {})
    if r.get('descLines') is not None:
        c['descLines'] = list(r['descLines'])
    return c


def apply_edits(st, edits):
    """Applies edits to a statement and checks it again. edits: {'rows': {id:
    {date, desc, value, type, deleted, balance}}, 'added': [{id, statement,
    after, date, desc, value, balance}]}"""
    if st.get('problem') or st.get('allRows') is None:
        return st
    out = dict(st)
    out['notes'] = list(st['notes'])
    rows_edits = (edits or {}).get('rows') or {}
    added = [a for a in ((edits or {}).get('added') or []) if a.get('statement') == st['id']]
    all_rows = [_clone_row(r) for r in st['allRows']]
    for r in all_rows:
        if r.get('flipped'):
            r['value'] = -r['value']
            r['flipped'] = False
    changed = 0
    for r in all_rows:
        e = rows_edits.get(r.get('id')) if r.get('id') is not None else None
        if not e:
            continue
        changed += 1
        r['edited'] = True
        if e.get('deleted'):
            r['deleted'] = True
        if e.get('date'):
            r['date'] = e['date']
        if isinstance(e.get('desc'), str):
            r['desc'] = e['desc']
        if isinstance(e.get('type'), str):
            r['type'] = e['type']
        if is_num(e.get('value')):
            r['value'] = e['value']
        if 'balance' in e and (e['balance'] is None or is_num(e['balance'])):
            r['balance'] = e['balance']
    for a in added:
        row = {'id': a['id'], 'page': 0, 'line': 0, 'date': a.get('date'), 'desc': a.get('desc') or '',
               'descLines': [a.get('desc') or ''], 'type': a.get('type') or '', 'value': a.get('value') or 0,
               'balance': a['balance'] if is_num(a.get('balance')) else None, 'signSure': True,
               'check': {'status': 'unchecked'}, 'edited': True, 'added': True}
        at = len(all_rows)
        if a.get('after'):
            k = next((i for i, r in enumerate(all_rows) if r.get('id') == a['after']), -1)
            if k >= 0:
                at = k + 1
        elif 'after' in a and a['after'] is None:
            at = next((i for i, r in enumerate(all_rows) if not r.get('special')), -1)
        if at < 0:
            at = len(all_rows)
        before = all_rows[max(0, at - 1)] if all_rows else None
        row['page'] = before['page'] if before else 1
        all_rows.insert(at, row)
        changed += 1
    out['allRows'] = all_rows
    out['rows'] = [r for r in all_rows if not r.get('special') and not r.get('deleted')]
    out['editCount'] = changed
    reconcile(out)
    out['rows'] = [r for r in all_rows if not r.get('special') and not r.get('deleted')]
    return out


# ---- remembered layouts -------------------------------------------------------------
# Columns set by hand for one statement are kept under the bank's name, so next
# month's statement from the same bank is read the same way.

_NOT_KEY = jsre('[^a-z0-9\\u00c0-\\u024f]+')


def issuer_key(st):
    """The name a bank's remembered columns are kept under."""
    a = (st or {}).get('account') or {}
    name = trim(_NOT_KEY.sub(' ', lower(a.get('issuer') or '').replace('&', ' and ')))
    return name or lower(a.get('key') or '')


def read_with_layouts(data, name, password='', layouts=None, columns=None):
    """Reads a statement, then again with a remembered layout for its bank if
    there is one. layouts: {issuer key: {'issuer', 'columns', 'saved'}}. A
    layout is used as the person set it, unless it would turn a readable
    statement into one that cannot be read."""
    st = read_statement(data, name, password, columns)
    if columns or not layouts or st['problem'] in ('password', 'wrong-password', 'picture'):
        return st
    key = issuer_key(st)
    lay = layouts.get(key) if key and key in layouts else None
    if not isinstance(lay, dict) or not isinstance(lay.get('columns'), list) or not lay['columns']:
        return st
    again = read_statement(data, name, password, {'all': lay['columns']})
    if again['problem'] and not st['problem']:
        return st
    again['layoutFrom'] = key
    who = lay.get('issuer') or st['account'].get('issuer') or 'this bank'
    again['notes'].insert(0, 'Read with the columns you set for ' + who
                          + (' on ' + nice_date(lay['saved']) if lay.get('saved') else '') + '.')
    return again


def _period_start(st):
    p = st.get('period')
    if not p:
        return ''
    return p.get('start') or p.get('end')


def _statement_order(a, b):
    sa = _period_start(a)
    sb = _period_start(b)
    if lt(sa, sb):
        return -1
    if lt(sb, sa):
        return 1
    return -1 if a['fileName'] < b['fileName'] else 1


def make_book(statements, edits=None):
    """Puts statements together. Returns {'accounts', 'problems',
    'statements', 'counts', 'gaps'}."""
    good = []
    problems = []
    for st0 in statements:
        if st0.get('problem'):
            problems.append(st0)
            continue
        good.append(apply_edits(st0, edits))
    by_key = {}
    for st in good:
        k = st['account'].get('key') or st['fileName']
        by_key.setdefault(k, []).append(st)
    accounts = []
    for key, lst in by_key.items():
        lst.sort(key=cmp_to_key(_statement_order))
        chain = []
        seen = {}
        for i, st in enumerate(lst):
            for r in st['rows']:
                r['dup'] = False
                sig = '|'.join([js_str(r['date']), js_str(r['value']), squash(upper(r['desc'])),
                                '' if r['balance'] is None else js_str(r['balance'])])
                prior = seen.get(sig)
                if prior is not None and prior['st'] is not st:
                    r['dup'] = True
                    r['dupOf'] = prior['st']['fileName']
                elif prior is None:
                    seen[sig] = {'st': st, 'row': r}
            if i == 0:
                continue
            a = lst[i - 1]
            link = {'from': a['id'], 'to': st['id'], 'fromName': a['fileName'], 'toName': st['fileName']}
            if a.get('period') and st.get('period') and a['period'].get('end') and st['period'].get('start'):
                gap = day_number(st['period']['start']) - day_number(a['period']['end']) - 1
                link['gapDays'] = gap
                if gap > 0:
                    link['gap'] = {'start': from_day_number(day_number(a['period']['end']) + 1),
                                   'end': from_day_number(day_number(st['period']['start']) - 1)}
                if gap < 0:
                    link['overlapDays'] = -gap
            if a.get('closing') is not None and st.get('opening') is not None:
                link['closing'] = a['closing']
                link['opening'] = st['opening']
                link['ok'] = a['closing'] == st['opening']
                link['diff'] = st['opening'] - a['closing']
            chain.append(link)
        rows = []
        for st in lst:
            for r in st['rows']:
                rows.append(dict(r, statement=st['id'], fileName=st['fileName'], account=key))
        first = lst[0]
        accounts.append({
            'key': key, 'issuer': first['account'].get('issuer'), 'label': first['account'].get('label'),
            'kind': first['account'].get('kind'), 'statements': lst, 'chain': chain, 'rows': rows,
            'start': lst[0]['period']['start'] if lst[0].get('period') else None,
            'end': lst[-1]['period']['end'] if lst[-1].get('period') else None,
            'dups': len([r for r in rows if r.get('dup')]),
        })
    accounts.sort(key=lambda a: -len(a['rows']))
    counts = {'statements': len(good), 'rows': 0, 'ok': 0, 'bad': 0, 'fixed': 0, 'unchecked': 0, 'dups': 0}
    for a in accounts:
        for r in a['rows']:
            if r.get('dup'):
                counts['dups'] += 1
                continue
            counts['rows'] += 1
            s = r['check']['status']
            if s == 'ok':
                counts['ok'] += 1
            elif s == 'mismatch':
                counts['bad'] += 1
            elif s == 'fixed':
                counts['fixed'] += 1
            else:
                counts['unchecked'] += 1
    gaps = []
    for a in accounts:
        for link in a['chain']:
            if link.get('gap') or link.get('ok') is False:
                gaps.append(dict({'account': a['key']}, **link))
    return {'accounts': accounts, 'problems': problems, 'statements': good, 'counts': counts, 'gaps': gaps}


def _export_order(p, q):
    if p['account'] == q['account']:
        if lt(p['date'], q['date']):
            return -1
        if lt(q['date'], p['date']):
            return 1
        return p['order'] - q['order']
    return -1 if p['account'] < q['account'] else 1


def export_rows(book, accounts=None, date_from=None, date_to=None, keep_duplicates=False):
    """The rows to take away, in date order, for the chosen accounts (keys)
    and dates (ISO, either end may be left open)."""
    out = []
    for a in book['accounts']:
        if accounts is not None and a['key'] not in accounts:
            continue
        for i, r in enumerate(a['rows']):
            if r.get('dup') and not keep_duplicates:
                continue
            if date_from and r['date'] and r['date'] < date_from:
                continue
            if date_to and r['date'] and r['date'] > date_to:
                continue
            row = {'order': i, 'accountLabel': a['label'] or a['issuer'], 'issuer': a['issuer'], 'kind': a['kind']}
            row.update(r)
            out.append(row)
    out.sort(key=cmp_to_key(_export_order))
    return out


def period_choices(book):
    """UK tax years and calendar years that the rows touch."""
    lo = hi = None
    for a in book['accounts']:
        for r in a['rows']:
            if not r['date']:
                continue
            if not lo or r['date'] < lo:
                lo = r['date']
            if not hi or r['date'] > hi:
                hi = r['date']
    out = [{'id': 'all', 'label': 'Everything', 'from': None, 'to': None}]
    if not lo:
        return out
    y0, y1 = int(lo[:4]), int(hi[:4])
    for y in range(y0 - 1, y1 + 1):
        f, t = '%d-04-06' % y, '%d-04-05' % (y + 1)
        if t < lo or f > hi:
            continue
        label = 'Tax year %d to %s (6 Apr %d to 5 Apr %d)' % (y, str(y + 1)[2:], y, y + 1)
        out.append({'id': 'tax%d' % y, 'label': label, 'from': f, 'to': t})
    for y in range(y0, y1 + 1):
        out.append({'id': 'cal%d' % y, 'label': 'Calendar year %d' % y, 'from': '%d-01-01' % y, 'to': '%d-12-31' % y})
    return out
