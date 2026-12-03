"""Replaying past weeks to see which spare-stock setting would have worked best.

For each service level, the same weeks are played again day by day:

  1. Deliveries due that day arrive (with a best-before date of the delivery day plus
     the shelf life, less a day) and stock past its best-before date is thrown away.
  2. On a supplier's order day (or a van day, when there is a stockroom) the model's
     own plan() runs on the sales up to the day before and the replayed stock, with the
     orders already placed counted as on order. Its moves between shops happen at
     once, its van sends happen when their day is today, and the orders for the
     suppliers who take orders today are placed, to arrive after the lead time.
  3. The real units sold that day are taken off the shelf, oldest stock first. Anything
     a customer bought when the shelf was empty is a lost sale.

Every line starts the first day holding its order-up-to level: what the model's plan
for that day, run with empty shelves, says it needs until the delivery after next
plus its spare stock. For suppliers who deliver to the stockroom, the shops start with
enough until the van after next and the stockroom holds the rest.

Three things are simplified on purpose. Sales in the files are what was sold, not what
customers wanted, so days the real shop ran out count as no demand. Products marked
discontinued or end of season are treated as on sale, as they were then. And each run
uses one level for every category (they share minimum-order top-ups), so the advice
for a category is read from those runs rather than from runs varying it alone.

The model's plan() is fast enough (a few hundredths of a second) to run on every
order day, so nothing is approximated there; the sales cut to each day are worked out
once and shared by every level.
"""

import bisect
import math

from . import history as H
from . import model as M

TARGET = 0.97  # the share of demand a recommended level should meet


# ----- the data, cut to the days before a plan --------------------------------------

class Timeline:
    """The assembled data with every sale in date order, ready to be cut at any day."""

    def __init__(self, data):
        self.data = data
        self.sales = {k: sorted(m.items()) for k, m in data['sales'].items()}
        self.shop_days = {s: sorted(m.items()) for s, m in data['shopDays'].items()}
        self.cache = {}

    def before(self, d):
        """A copy of the data with only the sales before day d; every shop counted, every product on sale."""
        hit = self.cache.get(d)
        if hit is not None:
            return hit
        base = self.data
        sales = {}
        first_sale = {}
        for k, items in self.sales.items():
            cut = items[:bisect.bisect_left(items, (d, -math.inf))]
            if not cut:
                continue
            sales[k] = dict(cut)
            first = next((day for day, q in cut if q > 0), None)
            if first is not None:
                first_sale[k] = first
        shop_days = {}
        shops = []
        for i, s in enumerate(base['shops']):
            items = self.shop_days.get(i, [])
            cut = items[:bisect.bisect_left(items, (d, -math.inf))]
            if cut:
                shop_days[i] = dict(cut)
            shops.append(dict(s, counted=True, first=cut[0][0] if cut else None, last=cut[-1][0] if cut else None))
        days = [day for m in shop_days.values() for day in m]
        out = dict(base)
        out.update({'sales': sales, 'firstSale': first_sale, 'shopDays': shop_days, 'shops': shops, 'stock': {},
                    'products': [dict(p, status='active') for p in base['products']], 'warnings': [],
                    'unmatched': [], 'firstDay': min(days) if days else None, 'lastDay': max(days) if days else None})
        self.cache[d] = out
        return out


# ----- the replay ---------------------------------------------------------------------

def _new_tally():
    return {'sold': 0, 'short': 0, 'shortNew': 0, 'emptyDays': 0, 'cases': 0, 'spendP': 0, 'heldUnits': 0,
            'heldValueP': 0, 'wasteUnits': 0, 'wasteP': 0, 'days': 0}


def every_category(data, level):
    """The level for every category by name, as a saved settings file would give it.

    Without this, fresh lines would be held at 90% whatever the level, and the figures for
    a higher level would not be what writing that level into the settings file does.
    """
    return {c: level for c in sorted(set(p.get('category') for p in data['products'] if p.get('category')))}


class Replay:
    """One service level played over the replay days."""

    def __init__(self, timeline, settings, level, start, end):
        self.tl = timeline
        self.data = timeline.data
        self.products = self.data['products']
        self.settings = dict(settings, serviceLevel=level, categoryService=every_category(self.data, level),
                             overrides={}, planDate='')
        self.start = start
        self.end = end
        sm = M.js_num(settings.get('sellByMargin') or 0)
        self.margin = max(0, int(round(sm))) if sm == sm else 0
        rooms = [i for i, s in enumerate(self.data['shops']) if s['isStockroom']]
        self.room = rooms[0] if rooms else -1
        self.stock = {}  # (shop, product) -> [{'qty', 'expiry'}], oldest first
        self.pending = []  # deliveries not yet arrived: {'day', 'shop', 'product', 'qty'}
        self.tally = {}  # category -> totals
        self.demand = self._demand()
        # lines that first sold during the replay: nothing could have been stocked for them before
        self.new_lines = set()
        for s, p in self.demand:
            first = self.data['firstSale'].get(str(s) + '|' + str(p))
            if first is None or first >= start:
                self.new_lines.add((s, p))

    # -- small helpers --

    def _category(self, p):
        return self.products[p]['category'] or 'Other'

    def _t(self, p):
        cat = self._category(p)
        t = self.tally.get(cat)
        if t is None:
            t = self.tally[cat] = _new_tally()
        return t

    def _cost(self, p):
        return self.products[p]['costP'] or 0

    def _expiry_for(self, p, day):
        life = self.products[p]['shelfLife']
        return day + life - 1 if life else None

    def _demand(self):
        """{(shop, product): {day: units}} for the replay days; refunds never make a day's demand negative."""
        out = {}
        for k, m in self.data['sales'].items():
            s, p = (int(x) for x in k.split('|'))
            days = {d: q for d, q in m.items() if self.start <= d <= self.end and q > 0}
            if days:
                out[(s, p)] = days
        return out

    def _add(self, s, p, qty, expiry):
        """Put stock on a shelf, keeping the batches in best-before order (undated last)."""
        if qty <= 1e-9:
            return
        batches = self.stock.setdefault((s, p), [])
        batches.append({'qty': qty, 'expiry': expiry})
        batches.sort(key=lambda b: 1e9 if b['expiry'] is None else b['expiry'])

    def _take(self, s, p, qty, freshest=False):
        """Take up to qty from a shelf, oldest first (or freshest first); returns the batches taken."""
        batches = self.stock.get((s, p)) or []
        order = list(reversed(batches)) if freshest else batches
        taken = []
        left = qty
        for b in order:
            if left <= 1e-9:
                break
            t = min(b['qty'], left)
            b['qty'] -= t
            left -= t
            taken.append({'qty': t, 'expiry': b['expiry']})
        self.stock[(s, p)] = [b for b in batches if b['qty'] > 1e-9]
        return taken

    def _move(self, frm, to, p, qty, freshest=False):
        for b in self._take(frm, p, qty, freshest):
            self._add(to, p, b['qty'], b['expiry'])

    # -- the day's steps --

    def open_shelves(self, levels):
        """The first morning: each shop line holds its order-up-to level."""
        for (s, p), units in levels.items():
            self._add(s, p, units, self._expiry_for(p, self.start))

    def arrive(self, d):
        keep = []
        for x in self.pending:
            if x['day'] <= d:
                self._add(x['shop'], x['product'], x['qty'], self._expiry_for(x['product'], x['day']))
            else:
                keep.append(x)
        self.pending = keep

    def throw_away(self, d):
        for (s, p), batches in self.stock.items():
            keep = []
            for b in batches:
                if b['expiry'] is not None and b['expiry'] - self.margin < d:
                    t = self._t(p)
                    t['wasteUnits'] += b['qty']
                    t['wasteP'] += b['qty'] * self._cost(p)
                else:
                    keep.append(b)
            self.stock[(s, p)] = keep

    def stock_for_plan(self):
        """The replayed stock in the shape assemble() gives: batches, orders on the way, no count date."""
        out = {}
        for (s, p), batches in self.stock.items():
            if batches:
                out[str(s) + '|' + str(p)] = {'batches': [dict(b) for b in batches], 'onOrder': [], 'counted': None}
        for x in self.pending:
            key = str(x['shop']) + '|' + str(x['product'])
            e = out.setdefault(key, {'batches': [], 'onOrder': [], 'counted': None})
            e['onOrder'].append({'qty': x['qty'], 'due': x['day']})
        return out

    def plan(self, d):
        data = dict(self.tl.before(d))
        data['stock'] = self.stock_for_plan()
        return M.plan(data, dict(self.settings, planDate=M.iso_day(d)))

    def follow(self, result, d):
        """Do what the plan says for today: moves, van sends due today and today's orders."""
        for m in result['moves']:
            self._move(m['from'], m['to'], m['product'], m['qty'], freshest=m['kind'] == 'spare')
        for x in result['sends']:
            if x['day'] == d and self.room >= 0:
                self._move(self.room, x['to'], x['product'], x['qty'])
        for o in result['orders']:
            if not o['lines'] or not o['sched']['today']:
                continue
            for l in o['lines']:
                to = l['shop'] if l['shop'] is not None and l['shop'] >= 0 else self.room
                if to is None or to < 0:
                    continue
                self.pending.append({'day': o['sched']['delivery'], 'shop': to, 'product': l['product'],
                                     'qty': l['units']})
                t = self._t(l['product'])
                t['cases'] += l['cases']
                t['spendP'] += l['lineP'] or 0

    def sell(self, d):
        for (s, p), days in self.demand.items():
            want = days.get(d)
            if not want:
                continue
            got = sum(b['qty'] for b in self._take(s, p, want))
            t = self._t(p)
            t['sold'] += got
            if want - got > 1e-9:
                t['short'] += want - got
                t['emptyDays'] += 1
                if (s, p) in self.new_lines:
                    t['shortNew'] += want - got

    def count_held(self):
        """Add the stock left at the end of the day (shops and stockroom) to the running totals."""
        for (_, p), batches in self.stock.items():
            units = sum(b['qty'] for b in batches)
            if units > 0:
                t = self._t(p)
                t['heldUnits'] += units
                t['heldValueP'] += units * self._cost(p)


def plan_days(data, settings, start, end):
    """The days a plan runs: any supplier's order day, and van days when there is a stockroom."""
    weekdays = set()
    for sup in data['suppliers']:
        weekdays.update(sup['orderDays'])
    if any(s['isStockroom'] for s in data['shops']):
        weekdays.update(M.parse_order_days(settings.get('vanDays') or M.DEFAULTS['vanDays'])['days'])
    return [d for d in range(start, end + 1) if M.weekday(d) in weekdays]


def _expected(line, a, b):
    """Expected sales of a line from day a up to (not including) day b."""
    return sum(line['fday'](d) for d in range(a, b))


def starting_levels(timeline, settings, level, start):
    """Each line's order-up-to level on the first day, from the model's plan run with empty shelves.

    A shop supplied directly holds what it needs until the delivery after next plus its
    spare stock. Where a supplier delivers to the stockroom, each shop holds enough until
    the van after next (with its spare) and the stockroom holds the rest of what all the
    shops need until the delivery after next, as the model's pooled order works it out.
    """
    data = dict(timeline.before(start))
    result = M.plan(data, dict(settings, serviceLevel=level, categoryService=every_category(timeline.data, level),
                               overrides={}, planDate=M.iso_day(start)))
    products = result['products']
    P = result['planDate']
    v2 = result['van']['next']
    out = {}
    pooled = {}
    for line in result['lines']:
        e = line.get('ev')
        if not e:
            continue
        key = (line['shop'], line['product'])
        if line['direct'] or result['room'] < 0:
            out[key] = math.ceil(e['muPre'] + e['muCycle'] + e['floor'] - 1e-9)
            continue
        min_shelf = products[line['product']]['minShelf'] or 0
        mu_van = _expected(line, P, v2)
        out[key] = math.ceil(mu_van + max(line['z'] * math.sqrt(line['phi'] * mu_van), min_shelf) - 1e-9)
        mu_all = _expected(line, P, line['sched']['nextDelivery'])
        g = pooled.setdefault(line['product'], {'mu': 0, 'var': 0, 'min': 0, 'z': line['z'], 'shops': 0})
        g['mu'] += mu_all
        g['var'] += line['phi'] * mu_all
        g['min'] += min_shelf if line['rate'] > 0 else 0
        g['shops'] += out[key]
    for p, g in pooled.items():
        target = g['mu'] + max(g['z'] * math.sqrt(g['var']), g['min'])
        out[(result['room'], p)] = math.ceil(max(0, target - g['shops']) - 1e-9)
    return {k: v for k, v in out.items() if v > 0}


def replay(timeline, settings, level, start, end):
    """Play one level over the days from start to end; returns the totals per category."""
    r = Replay(timeline, settings, level, start, end)
    r.open_shelves(starting_levels(timeline, settings, level, start))
    days = set(plan_days(timeline.data, settings, start, end))
    for d in range(start, end + 1):
        r.arrive(d)
        r.throw_away(d)
        if d in days:
            r.follow(r.plan(d), d)
            r.arrive(d)  # a supplier who delivers the same day
        r.sell(d)
        r.count_held()
    n = end - start + 1
    for t in r.tally.values():
        t['days'] = n
    return r.tally


# ----- putting the inputs together -------------------------------------------------------

def combine_sales(read, year_hint, notes):
    """Overlapping exports would be counted twice, so they are merged first (as `merge` does)."""
    if not H.double_counted(read):
        return read
    files = H.sales_files(read)
    merged = H.merge(read)
    text = H.history_csv(merged)
    one = M.read_file('sales (merged).csv', text, {'yearHint': year_hint})
    notes.append('Some sales files cover the same shop on the same days, so they were merged first: each shared '
                 'shop-day comes from the export that ends latest.')
    return [f for f in read if f not in files] + [one]


def window(data, weeks, notes):
    """The replay days: the last whole weeks before the last sales day, keeping a week to learn from."""
    first = data['firstDay']
    last = data['lastDay']
    if first is None:
        return None
    room = (last - first + 1 - 7) // 7
    if room < 1:
        return None
    if weeks > room:
        notes.append('Only ' + M.plural(room, 'week') + ' can be replayed: the sales start on ' + M.short_day(first) +
                     ' and the model needs a week to learn from first.')
        weeks = room
    return last - 7 * weeks + 1, last, weeks


def run(data, settings, levels, weeks, notes):
    """Replay every level; returns {'start', 'end', 'weeks', 'levels': [(level, tally)], 'categories'}."""
    span = window(data, weeks, notes)
    if span is None:
        return None
    start, end, weeks = span
    tl = Timeline(data)
    out = []
    for level in levels:
        out.append((level, replay(tl, settings, level, start, end)))
    cats = sorted(set(c for _, t in out for c in t), key=lambda c: (c.lower(), c))
    return {'start': start, 'end': end, 'weeks': weeks, 'levels': out, 'categories': cats}


# ----- the answers -------------------------------------------------------------------------

def total(tally, cats=None):
    """Add up the categories (all of them, or the ones named)."""
    out = _new_tally()
    for c, t in tally.items():
        if cats is not None and c not in cats:
            continue
        for k in out:
            if k != 'days':
                out[k] += t[k]
        out['days'] = t['days']
    return out


def met_share(t):
    demand = t['sold'] + t['short']
    return t['sold'] / demand if demand > 0 else None


def figures(result, cat=None):
    """[(level, tally)] for one category, or for everything when cat is None."""
    return [(level, total(t, None if cat is None else [cat])) for level, t in result['levels']]


def pct(x, places=1):
    return ('%.' + str(places) + 'f') % (x * 100) + '%'


def level_text(level):
    v = level * 100
    return ('%g' % round(v, 1)) + '%'


def _units(x):
    return M.count(int(round(x)))


def _waste(t, currency, verb='threw'):
    """"threw away 257 units (£418.55 at cost)", or "threw nothing away"."""
    if t['wasteUnits'] < 0.5:
        return verb + ' nothing away'
    w = verb + ' away ' + M.plural(int(round(t['wasteUnits'])), 'unit')
    if t['wasteP']:
        w += ' (' + M.money(int(round(t['wasteP'])), currency) + ' at cost)'
    return w


def _held(t):
    return t['heldUnits'] / (t['days'] or 1)


def _higher(lv, t, top_lv, top, currency):
    """What going up to the highest level tried would have bought, and what it would have cost."""
    s = ' At ' + level_text(top_lv) + ' it would have met ' + pct(met_share(top))
    if top['wasteUnits'] - t['wasteUnits'] >= 0.5:
        return s + ' of demand but ' + _waste(top, currency, 'thrown') + '.'
    return s + ', holding about ' + _units(_held(top)) + ' units on average instead of ' + _units(_held(t)) + '.'


def _why_short(rows, t):
    """A plain reason when no level reaches the target."""
    new = t['shortNew'] / t['short'] if t['short'] > 0 else 0
    if new >= 0.3:
        some = 'All' if new > 0.999 else _units(t['shortNew']) + ' of the'
        out = (' ' + some + ' ' + _units(t['short']) + ' units short were for lines that first sold during these '
               'weeks, before anything was stocked for them.')
        if new >= 0.6:
            return out
    else:
        out = ''
    if met_share(rows[-1][1]) - met_share(rows[0][1]) < 0.02:
        out += (' More spare stock made little difference, so the gaps are more likely down to how often it is '
                'ordered (or sent out on the van) than to this setting.')
    return out


def recommend(rows, currency):
    """The lowest level meeting the target, or the best one: (level or None, sentence)."""
    rows = [(lv, t) for lv, t in sorted(rows, key=lambda x: x[0]) if met_share(t) is not None]
    if not rows:
        return None, 'No sales in the replayed weeks, so there is nothing to go on.'
    good = [(lv, t) for lv, t in rows if met_share(t) >= TARGET - 1e-12]
    top_lv, top = rows[-1]
    if good:
        lv, t = good[0]
        s = ('Use ' + level_text(lv) + ': it met ' + pct(met_share(t)) + ' of demand and ' + _waste(t, currency) + '.')
        if top_lv != lv:
            s += _higher(lv, t, top_lv, top, currency)
        return lv, s
    lv, t = max(rows, key=lambda x: (met_share(x[1]), -x[0]))
    s = ('Use ' + level_text(lv) + ', though no level met ' + pct(TARGET, 0) + ' of demand: it came closest at ' +
         pct(met_share(t)) + ' and ' + _waste(t, currency) + '.' + _why_short(rows, t))
    return lv, s


def recommendations(result, currency):
    """[(category, level or None, sentence)] for each category."""
    out = []
    for c in result['categories']:
        lv, s = recommend(figures(result, c), currency)
        out.append((c, lv, s))
    return out


# ----- the table ---------------------------------------------------------------------------

COLUMNS = ['Service level', 'Category', 'Units sold', 'Units short', 'Demand met (%)', 'Days with an empty shelf',
           'Cases bought', 'Spend', 'Average units held', 'Average value held', 'Units thrown away',
           'Cost thrown away']


def _row(level, cat, t):
    share = met_share(t)
    days = t['days'] or 1
    return [level_text(level), cat, M.fmt_units(t['sold']), M.fmt_units(t['short']),
            '' if share is None else '%.1f' % (share * 100), t['emptyDays'], t['cases'],
            M.plain_money(int(round(t['spendP']))), M.fmt_units(t['heldUnits'] / days),
            M.plain_money(int(round(t['heldValueP'] / days))), M.fmt_units(t['wasteUnits']),
            M.plain_money(int(round(t['wasteP'])))]


def table_rows(result):
    """Every level for all products, then every level for each category."""
    rows = []
    for level, t in figures(result):
        rows.append(_row(level, 'All products', t))
    for c in result['categories']:
        for level, t in figures(result, c):
            rows.append(_row(level, c, t))
    return rows


def table_csv(result):
    return M.to_csv([COLUMNS] + table_rows(result))
