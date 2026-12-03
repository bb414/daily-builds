"""Merging weekly sales exports into one sales history without counting anything twice.

Tills are usually exported a week or two at a time, so this week's export overlaps
last week's. The rule is simple: when two files both cover a shop on a day, that
shop-day is taken from one file only, the one whose own dates end latest (it is the
most recent export, so it includes refunds and corrections made since). A file
"covers" a shop from its first to its last day of sales for that shop.

The merged history is a plain long CSV (Date, Shop, SKU, Product, Units sold) that the
model reads like any other sales file, so it can be merged again next week.
"""

import os

from . import model as M

HEADER = ['Date', 'Shop', 'SKU', 'Product', 'Units sold']


# ----- which shop each sale belongs to ------------------------------------------

def _naming_order(f, history_name):
    """Sales files in the order their spellings should win: the history, then the oldest export."""
    first = f.get('firstDay')
    return (f['name'] != history_name, first if first is not None else 1e9, f['name'])


def shop_names(read, choices=None, history_name=None):
    """The model's own shop for every spelling, and for every file without a shop column.

    All the readable files are put together with assemble(), so "Station Rd" in one
    export and "Station Road" in another become the same shop, and a file without a
    shop column gets the shop the model would give it (from its title or name). A
    shop keeps the spelling it has in the history (or else in the oldest export),
    whatever order the files come in. Copies of the files are used, so the files
    themselves are left as they were.
    Returns ({spelling: shop}, {file name: shop for its rows with no shop}).
    """
    good = [dict(f) for f in read if not f.get('error') and f.get('kind') and not f.get('ignored')]
    sales = sorted((f for f in good if f['kind'] == 'sales'), key=lambda f: _naming_order(f, history_name))
    good = [f for f in good if f['kind'] != 'sales'] + sales
    data = M.assemble(good, choices or {})
    canon = {}
    for s in data['shops']:
        for spelling in s['spellings']:
            canon.setdefault(spelling, s['name'])
    assigned = {f['name']: f.get('assignedShop') or '' for f in good}
    return canon, assigned


def sales_files(read):
    """The files the model read as sales, with at least one sale in them."""
    return [f for f in read if f.get('kind') == 'sales' and not f.get('error') and not f.get('ignored')
            and f.get('records')]


def _shop_of(names, f, r):
    canon, assigned = names
    if r['shop']:
        return canon.get(r['shop'], r['shop'])
    return assigned.get(f['name']) or ''


# ----- what each file covers ----------------------------------------------------

def _file_info(f, names, history_name):
    """A file's shops with the first and last day it has sales for each, and the days it has rows."""
    shops = {}
    days_with_rows = set()
    for r in f['records']:
        s = _shop_of(names, f, r)
        if not s:
            continue
        rg = shops.get(s)
        if rg is None:
            shops[s] = [r['day'], r['day']]
        else:
            rg[0] = min(rg[0], r['day'])
            rg[1] = max(rg[1], r['day'])
        days_with_rows.add((s, r['day']))
    return {'file': f, 'name': f['name'], 'isHistory': f['name'] == history_name,
            'first': f.get('firstDay'), 'last': f.get('lastDay'), 'shops': shops, 'rowDays': days_with_rows,
            'rows': len(f['records']), 'taken': 0, 'replaced': 0, 'units': 0}


def _rank(info):
    """Which file wins a shared shop-day: the latest end; on a tie an export beats the
    history, then the export that starts later, then the name (so the order the files
    are given in never matters)."""
    return (info['last'], not info['isHistory'], info['first'], info['name'])


def coverage(infos):
    """{(shop, day): [file indexes]} for every shop-day inside a file's own dates for that shop."""
    covered = {}
    for i, info in enumerate(infos):
        for s, (a, b) in info['shops'].items():
            for d in range(a, b + 1):
                covered.setdefault((s, d), []).append(i)
    return covered


def _runs(days):
    """Consecutive days as (first, last) pairs: [1, 2, 3, 7] gives [(1, 3), (7, 7)]."""
    out = []
    for d in sorted(days):
        if out and d == out[-1][1] + 1:
            out[-1][1] = d
        else:
            out.append([d, d])
    return [tuple(x) for x in out]


# ----- the merge ------------------------------------------------------------------

def _units_text(q):
    """Units as written in the history: whole numbers stay whole, otherwise up to three places."""
    if abs(q - round(q)) < 1e-9:
        return str(int(round(q)))
    return ('%.3f' % q).rstrip('0').rstrip('.')


def merge(read, history_name=None, shop=None):
    """Merge the sales files among `read` (files read by the model's read_file).

    history_name is the name of an existing history among them (it loses ties), and
    shop is the shop for files without a shop column (otherwise the model's choice).
    Returns the rows, what each file gave, and which shared shop-days went where.
    """
    files = sales_files(read)
    shop_for = {}
    if shop:
        shop_for = {f['name']: shop for f in files if any(not r['shop'] for r in f['records'])}
    names = shop_names(read, {'shopFor': shop_for}, history_name)
    infos = [_file_info(f, names, history_name) for f in files]
    covered = coverage(infos)
    winner = {k: max(idxs, key=lambda i: _rank(infos[i])) for k, idxs in covered.items()}
    for k, w in winner.items():
        infos[w]['taken'] += 1
        for i in covered[k]:
            if i != w:
                infos[i]['replaced'] += 1

    rows = {}
    overlap_units = {}  # (shop, day) -> {file index: units}
    no_shop = 0
    for i, info in enumerate(infos):
        f = info['file']
        for r in f['records']:
            s = _shop_of(names, f, r)
            if not s:
                no_shop += 1
                continue
            k = (s, r['day'])
            if len(covered[k]) > 1:
                u = overlap_units.setdefault(k, {})
                u[i] = u.get(i, 0) + r['qty']
            if winner[k] != i:
                continue
            info['units'] += r['qty']
            key = (r['day'], s, r['sku'].lower(), M.norm_name(r['name']))
            row = rows.get(key)
            if row is None:
                rows[key] = {'day': r['day'], 'shop': s, 'sku': r['sku'], 'name': r['name'] or r['sku'],
                             'qty': r['qty']}
            else:
                row['qty'] += r['qty']
    ordered = sorted(rows.values(), key=lambda x: (x['day'], x['shop'].lower(), x['name'].lower(),
                                                   x['sku'].lower(), x['name'], x['sku']))
    days = [x['day'] for x in ordered]
    return {'rows': ordered, 'files': infos, 'overlaps': _overlaps(infos, covered, winner, overlap_units),
            'shops': sorted(set(x['shop'] for x in ordered), key=lambda s: (s.lower(), s)),
            'first': min(days) if days else None, 'last': max(days) if days else None, 'noShop': no_shop,
            'others': [f for f in read if f not in files]}


def _overlaps(infos, covered, winner, overlap_units):
    """Shared shop-days grouped by shop and by which file won, as runs of consecutive days."""
    groups = {}
    for k, idxs in covered.items():
        if len(idxs) < 2:
            continue
        s, d = k
        w = winner[k]
        others = tuple(sorted(i for i in idxs if i != w))
        groups.setdefault((s, w, others), []).append(d)
    out = []
    for (s, w, others), days in groups.items():
        units = {}
        for d in days:
            for i, q in overlap_units.get((s, d), {}).items():
                units[i] = units.get(i, 0) + q
        out.append({'shop': s, 'winner': infos[w]['name'], 'others': [infos[i]['name'] for i in others],
                    'days': sorted(days), 'runs': _runs(days),
                    'winnerUnits': units.get(w, 0), 'otherUnits': [units.get(i, 0) for i in others]})
    out.sort(key=lambda g: (g['shop'].lower(), g['days'][0], g['winner']))
    return out


def double_counted(read, choices=None):
    """Shop-days where two or more sales files both have sales: the model adds them together.

    Used by plan and check to warn before the totals are trusted.
    """
    files = sales_files(read)
    if len(files) < 2:
        return []
    names = shop_names(read, choices)
    infos = [_file_info(f, names, None) for f in files]
    seen = {}
    for i, info in enumerate(infos):
        for k in info['rowDays']:
            seen.setdefault(k, []).append(i)
    groups = {}
    for (s, d), idxs in seen.items():
        if len(idxs) > 1:
            groups.setdefault((s, tuple(idxs)), []).append(d)
    out = []
    for (s, idxs), days in groups.items():
        out.append({'shop': s, 'files': [infos[i]['name'] for i in idxs], 'days': sorted(days), 'runs': _runs(days)})
    out.sort(key=lambda g: (g['shop'].lower(), g['days'][0]))
    return out


# ----- writing it -------------------------------------------------------------------

def history_csv(result):
    """The merged rows as CSV text, with the same line endings as the app's exports."""
    rows = [HEADER]
    for x in result['rows']:
        rows.append([M.iso_day(x['day']), x['shop'], x['sku'], x['name'], _units_text(x['qty'])])
    return M.to_csv(rows)


def write_text(path, text):
    """Write a file in one step, so an interrupted run never leaves half a history behind."""
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    tmp = os.path.join(folder, '.' + os.path.basename(path) + '.part')
    with open(tmp, 'w', encoding='utf-8', newline='') as fh:
        fh.write(text)
    os.replace(tmp, path)


# ----- describing it ----------------------------------------------------------------

def day_range(a, b):
    """"Thu 1 Oct to Wed 2 Dec 2026", or one day on its own."""
    if a is None:
        return 'no dates'
    if a == b:
        return M.short_day(a) + ' ' + str(M.civil(a)['y'])
    ya = M.civil(a)['y']
    yb = M.civil(b)['y']
    return M.short_day(a) + (' ' + str(ya) if ya != yb else '') + ' to ' + M.short_day(b) + ' ' + str(yb)


def run_text(runs):
    """Runs of days in words: "8 to 14 Nov and 16 Nov"."""
    parts = []
    for a, b in runs:
        ca = M.civil(a)
        cb = M.civil(b)
        if a == b:
            parts.append(str(ca['d']) + ' ' + M.MONTHS[ca['m'] - 1][:3])
        elif ca['m'] == cb['m']:
            parts.append(str(ca['d']) + ' to ' + str(cb['d']) + ' ' + M.MONTHS[cb['m'] - 1][:3])
        else:
            parts.append(str(ca['d']) + ' ' + M.MONTHS[ca['m'] - 1][:3] + ' to ' + str(cb['d']) + ' ' +
                         M.MONTHS[cb['m'] - 1][:3])
    if len(parts) > 4:
        parts = parts[:3] + [M.plural(len(parts) - 3, 'more stretch', 'more stretches')]
    return parts[0] if len(parts) == 1 else ', '.join(parts[:-1]) + ' and ' + parts[-1]


KIND_NOUNS = {'stock': 'a stock count', 'products': 'a product list', 'suppliers': 'a supplier list',
              'adjustments': 'a list of calendar changes'}


def _pretty_units(q):
    """Units for people: 2,020 or 3.5."""
    return M.count(int(round(q))) if abs(q - round(q)) < 1e-9 else _units_text(q)


def describe(result, others=True):
    """Lines of plain text saying what was merged and where each shared shop-day came from."""
    out = []
    files = result['files']
    out.append('Merged ' + M.plural(len(files), 'sales file') + ':')
    width = min(40, max([len(i['name']) for i in files] + [10]))
    for i in files:
        shops = ', '.join(sorted(i['shops'], key=str.lower)) or 'no shop'
        out.append('  ' + i['name'].ljust(width) + '  ' + day_range(i['first'], i['last']) + ', ' + shops)
        took = M.plural(i['taken'], 'shop-day') + ' used'
        if i['replaced']:
            took += ', ' + M.plural(i['replaced'], 'shop-day') + ' taken from a later export instead'
        out.append('  ' + ' ' * width + '  ' + took)
    if others:
        for f in result['others']:
            if f.get('error'):
                why = f['error'].rstrip('.')
            elif f.get('kind') == 'sales':
                why = 'no sales rows could be read'
            else:
                why = 'it is ' + KIND_NOUNS.get(f.get('kind'), 'not a sales file')
            out.append('  Not merged: ' + f['name'] + ' (' + why + ').')
    if result['overlaps']:
        out.append('')
        out.append('Shop-days in more than one file (each taken from one file only):')
        for g in result['overlaps']:
            out.append('  ' + g['shop'] + ', ' + run_text(g['runs']) + ' (' + M.plural(len(g['days']), 'day') + '): ' +
                       'from ' + g['winner'] + ', not ' + ' or '.join(g['others']) + '.')
            for n, u in zip(g['others'], g['otherUnits']):
                change = g['winnerUnits'] - u
                if abs(change) < 1e-9:
                    continue
                out.append('    ' + _pretty_units(g['winnerUnits']) + ' units sold there in ' + g['winner'] +
                           ', ' + _pretty_units(u) + ' in ' + n + _difference_hint(change, u))
    if result['noShop']:
        out.append('')
        out.append(M.plural(result['noShop'], 'row') + ' with no shop were left out.')
    out.append('')
    out.append('Shops: ' + (', '.join(result['shops']) or 'none') + '.')
    out.append('Dates: ' + day_range(result['first'], result['last']) + '.')
    return out


def _difference_hint(change, other):
    """A word on why two exports of the same days differ."""
    if change < 0 and abs(change) <= max(5, 0.05 * abs(other)):
        return ': late refunds or corrections.'
    if abs(change) > max(5, 0.1 * abs(other)):
        return ('. A big difference: if these are different tills (or the online shop) rather than two exports '
                'of the same till, give one its own shop with --shop or a Shop column.')
    return '.'
