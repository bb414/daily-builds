"""Several statements at once: grouped by account, put in date order, checked
end to start (each closing balance should be the next opening balance, and
a month with no statement shows up as a gap), with payments that appear on
two overlapping statements kept once. The person's own corrections (a row
edited, removed or added, a sign turned) are applied here and every check
is run again.
"""

from functools import cmp_to_key

from .check import nice_date, read_statement, reconcile
from .jscompat import is_num, jsre, js_str, lower, lt, trim
from .values import day_number, from_day_number, money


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


def read_with_layouts(data, name, password='', layouts=None, columns=None, on_page=None):
    """Reads a statement, then again with a remembered layout for its bank if
    there is one. layouts: {issuer key: {'issuer', 'columns', 'saved'}}. A
    layout is used as the person set it, unless it would turn a readable
    statement into one that cannot be read. on_page is passed to each read."""
    st = read_statement(data, name, password, columns, on_page=on_page)
    if columns or not layouts or st['problem'] in ('password', 'wrong-password', 'picture'):
        return st
    key = issuer_key(st)
    lay = layouts.get(key) if key and key in layouts else None
    if not isinstance(lay, dict) or not isinstance(lay.get('columns'), list) or not lay['columns']:
        return st
    again = read_statement(data, name, password, {'all': lay['columns']}, on_page=on_page)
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


def _le(a, b):
    """a <= b for ISO dates, where either may be null (then never)."""
    return a is not None and b is not None and a <= b


def _same_payment(c, st, r):
    """Whether an earlier row (c) is this row (r) seen again on an overlapping
    statement: not yet matched, from another statement that runs at least to
    this one's start, and with the same balance where both show one."""
    if c['used'] or c['st'] is st:
        return False
    cp, p = c['st'].get('period'), st.get('period')
    if not cp or not p or not _le(p.get('start') or p.get('end'), cp.get('end')):
        return False
    b1, b2 = c['row'].get('balance'), r.get('balance')
    return b1 is None or b2 is None or b1 == b2


def _by_start(a, b):
    """Two downloads by when their periods start, compared as the browser app
    compares them (a missing start is equal to anything)."""
    sa = a['period'].get('start') if a.get('period') else ''
    sb = b['period'].get('start') if b.get('period') else ''
    if sa is None or sb is None:
        return 0
    return -1 if sa < sb else 1 if sa > sb else 0


def _join_downloads(good, edits=None):
    """Downloads with no account details join the account they belong to: the
    same card ending, the account the person chose (edits['joins']: {statement
    id: account key}), one they carry straight on from, or one with payments
    that are also on its statements. Downloads are taken in order of when
    they start, and each that joins can be joined in turn, so November's
    download carries on from October's."""
    keyed = [st for st in good if st['account'].get('key') and not st.get('source')]
    by_start = sorted([st for st in good if st.get('source')], key=cmp_to_key(_by_start))
    for st in by_start:
        acc = st['account']
        if acc.get('key') and any(k['account'].get('key') == acc['key'] for k in keyed):
            keyed.append(st)
            continue
        target = None
        why = ''
        if acc.get('cardEnding'):
            target = next((k for k in keyed if k['account'].get('kind') == 'card'
                           and k['account'].get('cardEnding') == acc['cardEnding']), None)
            if target is not None:
                why = 'the same card ending, ' + acc['cardEnding']
        chosen = ((edits or {}).get('joins') or {}).get(st['id'])
        if chosen:
            target = next((k for k in keyed if k['account'].get('key') == chosen), None)
            if target is not None:
                why = 'you chose it'
        if target is None:
            # carrying straight on: it opens at the balance another statement
            # closed at, within a few days of that statement ending
            for k in keyed:
                if k.get('closing') is None or st.get('opening') is None or not k.get('period') or not st.get('period'):
                    continue
                start, end = day_number(st['period'].get('start')), day_number(k['period'].get('end'))
                if start is None or end is None:
                    continue
                if k['closing'] == st['opening'] and 0 <= start - end <= 10 and (
                        target is None or k['period']['end'] > target['period']['end']):
                    target = k
                    why = 'it opens at %s, the balance %s closed at' % (money(abs(st['opening'])), k['fileName'])
        if target is None:
            best = 0
            for k in keyed:
                have = {}
                for r in k['rows']:
                    kk = js_str(r['date']) + '|' + js_str(r['value'])
                    have[kk] = have.get(kk, 0) + 1
                hits = 0
                for r in st['rows']:
                    kk = js_str(r['date']) + '|' + js_str(r['value'])
                    if have.get(kk):
                        hits += 1
                        have[kk] -= 1
                if hits >= min(3, len(st['rows'])) and hits > best:
                    best = hits
                    target = k
                    why = '%d of its payments are also on %s' % (hits, k['fileName'])
        if target is not None:
            joined = dict(target['account'])
            joined['currency'] = acc.get('currency') or target['account'].get('currency')
            st['account'] = joined
            st['notes'].append('Joined to ' + (target['account'].get('issuer') or 'the account')
                               + (' ' + target['account']['label'] if target['account'].get('label') else '')
                               + ': ' + why + '.')
            keyed.append(st)
        elif not acc.get('key'):
            acc['key'] = 'download ' + st['fileName']
            acc['issuer'] = acc.get('issuer') or 'Bank download'
            st['unjoined'] = True
            if keyed:
                st['notes'].append('This download names no account and shares no payments or balance with the '
                                   'statements here, so it is kept as an account of its own. If it belongs to one of '
                                   'them, choose that account on sheet 2.')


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
    _join_downloads(good, edits)
    by_key = {}
    for st in good:
        k = st['account'].get('key') or st['fileName']
        by_key.setdefault(k, []).append(st)
    accounts = []
    for key, lst in by_key.items():
        lst.sort(key=cmp_to_key(_statement_order))
        chain = []
        # a payment on two overlapping statements (or a statement and a
        # download) is kept once: same date and amount, and the same balance
        # where both show one
        pool = {}
        for i, st in enumerate(lst):
            for r in st['rows']:
                r['dup'] = False
                k = js_str(r['date']) + '|' + js_str(r['value'])
                cands = pool.get(k) or []
                hit = next((c for c in cands if _same_payment(c, st, r)), None)
                if hit is not None:
                    hit['used'] = True
                    r['dup'] = True
                    r['dupOf'] = hit['st']['fileName']
                else:
                    cands.append({'st': st, 'row': r, 'used': False})
                    pool[k] = cands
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
            opening = st.get('opening')
            if link.get('overlapDays'):
                # overlapping: compare the balance each shows at the end of the earlier one
                opening = None
                for r in st['rows']:
                    if _le(r['date'], a['period']['end']) and r.get('balance') is not None:
                        opening = r['balance']
                link['atEndOfEarlier'] = True
            if a.get('closing') is not None and opening is not None:
                link['closing'] = a['closing']
                link['opening'] = opening
                link['ok'] = a['closing'] == opening
                link['diff'] = opening - a['closing']
            chain.append(link)
        rows = []
        for st in lst:
            for r in st['rows']:
                rows.append(dict(r, statement=st['id'], fileName=st['fileName'], account=key))
        first = next((x for x in lst if not x.get('source')), lst[0])
        accounts.append({
            'key': key, 'issuer': first['account'].get('issuer'), 'label': first['account'].get('label'),
            'kind': first['account'].get('kind'), 'statements': lst, 'chain': chain, 'rows': rows,
            'start': lst[0]['period']['start'] if lst[0].get('period') else None,
            'end': lst[-1]['period']['end'] if lst[-1].get('period') else None,
            'dups': len([r for r in rows if r.get('dup')]),
        })
    # accounts stay in the order their statements were fed in
    first_seen = {id(st): i for i, st in enumerate(good)}
    accounts.sort(key=lambda a: min(first_seen[id(s)] for s in a['statements']))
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
    breaks = []
    for a in accounts:
        for link in a['chain']:
            # no statement for a few days, but the balance carries straight
            # across: nothing moved then, so it is not something to look at
            if link.get('gap') and link.get('ok') is True:
                link['quiet'] = True
            if link.get('gap') and not link.get('quiet'):
                gaps.append(dict({'account': a['key']}, **link))
            if link.get('ok') is False:
                breaks.append(dict({'account': a['key']}, **link))
    # statements whose own totals or rows disagree, or that are incomplete
    counts['statementsToLook'] = len([s for s in good if s['verdict'] in ('mismatch', 'incomplete')])
    return {'accounts': accounts, 'problems': problems, 'statements': good, 'counts': counts, 'gaps': gaps,
            'breaks': breaks}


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


def ledger_for(account, to=None):
    """The closing balance of an account at the end of an export, when the
    export runs to the end of its last statement: {'balance', 'date'} or
    None."""
    last = account['statements'][-1] if account['statements'] else None
    if last is None or last.get('closing') is None or not last.get('period') or not last['period'].get('end'):
        return None
    if to and to < last['period']['end']:
        return None
    return {'balance': last['closing'], 'date': last['period']['end']}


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
