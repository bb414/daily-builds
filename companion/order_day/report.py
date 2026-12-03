"""report.html: the whole plan on one printable page.

The page is self-contained (inline CSS, no fonts, scripts or images fetched from
anywhere) so it can be emailed, opened offline or printed. When printed, every
supplier's order starts on a fresh sheet, so each one can go in its own folder or be
handed to whoever takes the delivery.
"""

import html

from . import model as M


# Warnings written for the app's pages, said the command line's way.
_APP_PHRASES = [
    ('Match them on the first page.', 'The check command lists them: match them in the app (open plan.json) or '
                                      'add them to the product list.'),
]


def warning_text(text):
    """A model warning with any mention of the app's pages put the command line's way."""
    for app, here in _APP_PHRASES:
        text = text.replace(app, here)
    return text

CSS = """
pre.brief { white-space: pre-wrap; font: inherit; margin: 0 0 18px; }
:root {
  --night: #17121c; --ink: #1b1622; --ink-2: #4a4156; --ink-3: #7a6f88; --line: #ddd5e6; --soft: #f5f2f8;
  --rasp: #d6336c; --rasp-soft: #fde4ec; --lemon: #f0d65a; --lemon-soft: #fbf4cf; --mint: #2f9e7d;
  --mint-soft: #ddf3ec; --lilac: #7a5cf0; --lilac-soft: #ebe5ff; --dust: #7f7193; --dust-soft: #eeebf2;
  color-scheme: light;
}
* { box-sizing: border-box; }
body { margin: 0; background: #ece8f1; color: var(--ink);
  font: 400 15px/1.5 ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
  font-variant-numeric: tabular-nums; }
main { max-width: 980px; margin: 0 auto; padding: 0 16px 48px; }
header.top { background: var(--night); color: #f4eff9; padding: 36px 16px 40px; border-bottom: 6px solid var(--rasp); }
header.top .inner { max-width: 980px; margin: 0 auto; padding: 0 16px; }
.brand { font-size: 13px; letter-spacing: 0.14em; text-transform: uppercase; color: #cdc2da; margin: 0 0 18px; }
h1 { font-size: clamp(28px, 5vw, 44px); line-height: 1.08; margin: 0 0 14px; letter-spacing: -0.02em; }
.hero { font-size: 18px; color: #e8e0f1; margin: 0; max-width: 46em; }
.hero strong { color: var(--lemon); font-weight: 700; }
h2 { font-size: 24px; margin: 0 0 6px; letter-spacing: -0.01em; }
h3 { font-size: 16px; margin: 22px 0 8px; }
section { background: #fff; border: 1px solid var(--line); border-radius: 14px; padding: 24px 24px 20px;
  margin: 22px 0 0; box-shadow: 3px 6px 18px -12px rgba(23, 18, 28, 0.45); }
.lede { color: var(--ink-2); margin: 0 0 14px; }
.facts { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px 18px; margin: 14px 0 4px;
  padding: 0; list-style: none; }
.facts li { border-left: 3px solid var(--line); padding: 2px 0 2px 10px; }
.facts b { display: block; font-size: 12px; text-transform: uppercase; letter-spacing: 0.08em; color: var(--ink-3);
  font-weight: 600; }
.glance { margin: 0; padding: 0; list-style: none; }
.glance li { padding: 9px 0; border-top: 1px solid var(--line); }
.glance li:first-child { border-top: 0; }
.chip { display: inline-block; font-size: 12px; font-weight: 700; padding: 3px 9px; border-radius: 99px;
  vertical-align: middle; margin-left: 8px; white-space: nowrap; }
.chip.today { background: var(--lemon-soft); color: #6b5800; border: 1px solid var(--lemon); }
.chip.later { background: var(--lilac-soft); color: #4527b8; border: 1px solid #c6b8ff; }
.chip.under { background: var(--rasp-soft); color: #9c1747; border: 1px solid #f4a5c0; }
.chip.none { background: var(--dust-soft); color: #4d4359; border: 1px solid #cfc6d9; }
.order-head { display: flex; flex-wrap: wrap; align-items: baseline; gap: 6px 0; }
.order-head h2 { margin-right: 4px; }
.notes { margin: 12px 0 0; padding: 10px 14px; background: var(--soft); border-radius: 10px; color: var(--ink-2); }
.notes p { margin: 2px 0; }
.table-wrap { overflow-x: auto; margin: 0 -4px; padding: 0 4px; }
table { width: 100%; border-collapse: collapse; font-size: 14px; }
th, td { text-align: left; padding: 7px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: 12px; text-transform: uppercase; letter-spacing: 0.06em; color: var(--ink-3); font-weight: 600;
  border-bottom: 2px solid var(--ink-2); }
td.n, th.n { text-align: right; white-space: nowrap; }
td.sku { color: var(--ink-3); white-space: nowrap; font-size: 13px; }
tr.total td { font-weight: 700; border-bottom: 0; border-top: 2px solid var(--ink-2); }
.mark { display: inline-block; font-size: 11px; color: var(--ink-3); margin-left: 6px; }
table.van { table-layout: fixed; }
col.c-tick { width: 34px; } col.c-units { width: 72px; } col.c-sku { width: 120px; }
td.place { white-space: nowrap; }
p.stop { margin: 0 0 4px; } p.stop span { color: var(--ink-3); font-size: 13px; margin-left: 6px; }
.box { display: inline-block; width: 14px; height: 14px; border: 1.5px solid var(--ink-2); border-radius: 3px;
  vertical-align: -2px; }
.why { color: var(--ink-2); font-size: 13px; }
ul.warn { margin: 0; padding: 0; list-style: none; }
ul.warn li { padding: 9px 12px 9px 14px; margin: 8px 0 0; border-radius: 10px; background: var(--soft);
  border-left: 4px solid var(--dust); }
ul.warn li.warn { background: var(--rasp-soft); border-left-color: var(--rasp); }
.empty { color: var(--ink-3); margin: 6px 0 0; }
.van-stop { margin-top: 16px; break-inside: avoid; page-break-inside: avoid; }
footer { color: var(--ink-3); font-size: 13px; margin: 26px 0 0; text-align: center; }
@media (max-width: 600px) {
  section { padding: 18px 14px 14px; border-radius: 12px; }
  th, td { padding: 6px 5px; }
  td.sku, th.sku, td.opt, th.opt { display: none; }
  td.place { white-space: normal; }
  col.c-sku { width: 0; }
}
@media print {
  @page { size: A4; margin: 14mm 13mm; }
  body { background: #fff; font-size: 10pt; }
  table { font-size: 9.5pt; }
  th, td { padding: 4px 6px; }
  h3 { margin: 14px 0 6px; break-after: avoid; page-break-after: avoid; }
  .order .table-wrap { break-inside: avoid; page-break-inside: avoid; }
  .facts { margin: 10px 0 2px; }
  header.top { background: #fff; color: #000; padding: 0 0 10px; border-bottom: 3px solid #000; }
  header.top .inner, main { padding: 0; max-width: none; }
  .brand, .hero { color: #333; }
  .hero strong { color: #000; }
  h1 { font-size: 22pt; }
  section { box-shadow: none; border: 0; border-radius: 0; padding: 0; margin: 16px 0 0; }
  section.order, section.page { break-before: page; page-break-before: always; }
  thead { display: table-header-group; }
  tr, .notes, .facts li, ul.warn li { break-inside: avoid; page-break-inside: avoid; }
  .chip { border-color: #000 !important; background: #fff !important; color: #000 !important; }
  ul.warn li { background: #fff; border: 1px solid #999; border-left-width: 4px; }
  .table-wrap { overflow: visible; }
  td.sku, th.sku, td.opt, th.opt { display: table-cell; }
  footer { margin-top: 18px; }
}
"""


def esc(x):
    return html.escape('' if x is None else str(x), quote=True)


def _money(result, p):
    return M.money(p, result['settings']['currency']) if p is not None else ''


# ----- the top of the page ------------------------------------------------------------

def unassigned(result):
    """The order for lines with no supplier, when there is one (the headline leaves it out)."""
    return next((o for o in result['orders'] if o['placeholder'] and o['lines']), None)


def unassigned_sentence(result, o):
    """A sentence for the lines with no supplier, which the model's headline does not count."""
    real = [x for x in result['orders'] if x['lines'] and not x['placeholder']]
    return (('There are also ' if real else 'But ') + M.plural(len(o['lines']), 'line') + ' (' +
            M.plural(o['units'], 'unit') + ') need buying and have no supplier yet: add a product list with a '
            'Supplier column to turn them into orders.')


def _header(result):
    hero = M.hero_line(result)
    extra = unassigned(result)
    return ('<header class="top"><div class="inner"><p class="brand">Order day &middot; plan for ' +
            esc(M.long_day(result['planDate'])) + '</p><h1>' + esc(M.headline(result)) + '</h1>' +
            '<p class="hero">' + hero['html'] + (' ' + esc(unassigned_sentence(result, extra)) if extra else '') +
            '</p></div></header>')


def _glance(result):
    """A short list of what to do, in the order it needs doing."""
    real = [o for o in result['orders'] if o['lines'] and not o['placeholder']]
    today = [o for o in real if o['sched']['today']]
    later = [o for o in real if not o['sched']['today']]
    s = result['summary']
    items = []
    if today:
        items.append('<b>Send today:</b> ' + ', '.join(esc(o['name']) + ' (' + esc(_money(result, o['totalP'])) + ')'
                                                     for o in today) + '.')
    if later:
        items.append('<b>Order later:</b> ' + ', '.join(
            esc(o['name']) + ' on ' + esc(M.short_day(o['sched']['orderDay'])) + ' (' +
            esc(_money(result, o['totalP'])) + ')' for o in later) + '.')
    extra = unassigned(result)
    if extra:
        items.append('<b>No supplier yet:</b> ' + esc(M.plural(len(extra['lines']), 'line')) + ' (' +
                     esc(M.plural(extra['units'], 'unit')) + ') to buy, listed under (No supplier given).')
    elif not real:
        items.append('Nothing needs ordering: every shop has enough until its next deliveries.')
    if result['moves']:
        items.append('<b>Move between shops today:</b> ' + esc(M.fmt_units(s['movedUnits'])) + ' units in ' +
                     esc(M.plural(len(result['moves']), 'move')) +
                     ', listed with the reasons under Moves between shops.')
    if result['sends']:
        items.append('<b>Van from the stockroom:</b> ' + esc(M.plural(s['sentUnits'], 'unit')) + ' on ' +
                     esc(M.long_day(result['sends'][0]['day'])) + ', listed on the van sheet.')
    if s['shortLines']:
        items.append('<b>Running short:</b> ' + esc(M.plural(s['shortLines'], 'shop line')) +
                     ' will likely run out before their next delivery or van.')
    if result['expiry']:
        items.append('<b>Out-of-date watch:</b> ' + esc(M.plural(s['atRiskUnits'], 'unit')) +
                     (' (' + esc(_money(result, s['atRiskValueP'])) + ' at cost)' if s['atRiskValueP'] else '') +
                     ' likely to pass their best-before date.')
    return ('<section><h2>Today\'s jobs</h2><ul class="glance">' + ''.join('<li>' + i + '</li>' for i in items) +
            '</ul></section>')


def _warnings(result, extra):
    items = [(c['level'], c['text']) for c in result['checks']] + \
        [(w['level'], warning_text(w['text'])) for w in result['warnings']] + [('warn', t) for t in extra]
    if not items:
        return ''
    lis = ''.join('<li class="' + esc(level) + '">' + esc(text) + '</li>' for level, text in items)
    return '<section><h2>Check before you send</h2><ul class="warn">' + lis + '</ul></section>'


# ----- the orders -----------------------------------------------------------------------

def _status_chip(o):
    if o['placeholder']:
        return '<span class="chip none">No supplier yet</span>'
    chips = []
    if o['sched']['today']:
        chips.append('<span class="chip today">Send today</span>')
    else:
        chips.append('<span class="chip later">Order on ' + esc(M.short_day(o['sched']['orderDay'])) + '</span>')
    if o['status'] == 'undermin':
        chips.append('<span class="chip under">Under the minimum</span>')
    return ''.join(chips)


def _order_facts(result, o):
    facts = [('Order by', M.long_day(o['sched']['orderDay'])), ('Delivery', M.long_day(o['sched']['delivery'])),
             ('Deliver to', M.deliver_to_name(result, o))]
    if o['email']:
        facts.append(('Email', o['email']))
    if o['minOrderP']:
        facts.append(('Minimum order', _money(result, o['minOrderP'])))
    facts.append(('Total', M.plural(o['cases'], 'case') + ', ' + total_text(result, o)))
    return '<ul class="facts">' + ''.join('<li><b>' + esc(k) + '</b>' + esc(v) + '</li>' for k, v in facts) + '</ul>'


def total_text(result, o):
    """An order's total, saying so when cost prices are missing rather than showing a false figure."""
    if o['lines'] and o['missingCost'] == len(o['lines']):
        return 'no cost prices'
    t = _money(result, o['totalP'])
    return t + ' and more (some cost prices missing)' if o['missingCost'] else t


def _line_marks(l):
    marks = []
    if l['overridden']:
        marks.append('changed by hand')
    if l['toppedUp']:
        marks.append('+' + M.plural(l['toppedUp'], 'case') + ' for the minimum')
    return ''.join('<span class="mark">' + esc(m) + '</span>' for m in marks)


def _order_table(result, o, lines):
    head = ('<thead><tr><th class="sku">SKU</th><th>Product</th><th class="n">Cases</th><th class="n opt">Case size'
            '</th><th class="n">Units</th><th class="n opt">Unit cost</th><th class="n">Line cost</th></tr></thead>')
    rows = []
    cases = units = 0
    total = 0
    for l in lines:
        cases += l['cases']
        units += l['units']
        total += l['lineP'] or 0
        rows.append('<tr><td class="sku">' + esc(l['sku']) + '</td><td>' + esc(l['name']) + _line_marks(l) +
                    '</td><td class="n">' + esc(l['cases']) + '</td><td class="n opt">' + esc(l['caseSize']) +
                    '</td><td class="n">' + esc(l['units']) + '</td><td class="n opt">' +
                    esc(_money(result, l['costP'])) + '</td><td class="n">' + esc(_money(result, l['lineP'])) +
                    '</td></tr>')
    rows.append('<tr class="total"><td class="sku"></td><td>Total</td><td class="n">' + esc(cases) +
                '</td><td class="opt"></td><td class="n">' + esc(units) + '</td><td class="opt"></td><td class="n">' +
                esc(_money(result, total)) + '</td></tr>')
    return '<div class="table-wrap"><table>' + head + '<tbody>' + ''.join(rows) + '</tbody></table></div>'


def _order(result, o):
    parts = ['<section class="order" id="order-' + esc(M.slug(o['name'])) + '"><div class="order-head"><h2>' +
             esc(o['name']) + '</h2>' + _status_chip(o) + '</div>', _order_facts(result, o)]
    if o['notes']:
        parts.append('<div class="notes">' + ''.join('<p>' + esc(n) + '</p>' for n in o['notes']) + '</div>')
    groups = M.group_by_shop(o)
    for g in groups:
        if len(groups) > 1 or g['name'] is not None:
            parts.append('<h3>Deliver to ' + esc(g['name'] or M.deliver_to_name(result, o)) + '</h3>')
        else:
            parts.append('<h3>Deliver to ' + esc(M.deliver_to_name(result, o)) + ', for all the shops</h3>')
        parts.append(_order_table(result, o, g['lines']))
    parts.append('</section>')
    return ''.join(parts)


def _orders(result):
    real = [o for o in result['orders'] if o['lines']]
    if not real:
        return '<section><h2>Orders</h2><p class="empty">Nothing needs ordering.</p></section>'
    return ''.join(_order(result, o) for o in real)


# ----- moves, the van sheet and the out-of-date watch -------------------------------------

def _shop(result, i):
    return result['shops'][i]['name'] if i is not None and i >= 0 else 'Stockroom'


def _moves(result):
    """Moves between shops today, with the model's reason for each."""
    out = ['<section class="page"><h2>Moves between shops</h2>']
    if not result['moves']:
        out.append('<p class="empty">No stock needs moving between shops today.</p></section>')
        return ''.join(out)
    out.append('<p class="lede">Do these today, before anything is bought: each one saves buying stock that '
               'another shop already has spare, or saves it going out of date.</p>')
    out.append('<div class="table-wrap"><table><thead><tr><th>From</th><th>To</th><th>Product</th>'
               '<th class="n">Units</th><th>Why</th></tr></thead><tbody>')
    for m in result['moves']:
        p = result['products'][m['product']]
        out.append('<tr><td class="place">' + esc(_shop(result, m['from'])) + '</td><td class="place">' +
                   esc(_shop(result, m['to'])) + '</td><td>' + esc(p['name']) + '</td><td class="n">' +
                   esc(M.fmt_units(m['qty'])) + '</td><td class="why">' + esc(m['reason']) + '</td></tr>')
    out.append('</tbody></table></div></section>')
    return ''.join(out)


def _send_note(reason):
    """The part of a van send's reason worth printing: only when the stockroom could not send it all."""
    i = reason.find('(wanted ')
    return reason[i + 1:reason.find(')', i)] if i >= 0 else ''


def _van_groups(result):
    """Stops for the van in the pick list's order (by day, then from and to), one line per product."""
    groups = {}

    def add(k, qty, p, note):
        items = groups.setdefault(k, {})
        if p in items:
            items[p][0] += qty
        else:
            items[p] = [qty, note]

    for m in result['moves']:
        add((result['planDate'], _shop(result, m['from']), _shop(result, m['to'])), m['qty'], m['product'], '')
    for s in result['sends']:
        add((s['day'], _shop(result, result['room']), _shop(result, s['to'])), s['qty'], s['product'],
            _send_note(s['reason']))
    out = []
    for k in sorted(groups, key=lambda k: (k[0], k[1] + '|' + k[2])):
        out.append((k, [(q, result['products'][p], note) for p, (q, note) in groups[k].items()]))
    return out


def _van_sheet(result):
    out = ['<section class="page"><h2>Van sheet</h2>']
    groups = _van_groups(result)
    if not groups:
        out.append('<p class="empty">No stock to move.</p></section>')
        return ''.join(out)
    out.append('<p class="lede">For whoever drives: tick each line as it goes on the van, and again as it comes '
               'off.</p>')
    last_day = None
    for (day, frm, to), items in groups:
        if day != last_day:
            out.append('<h3>' + esc(M.long_day(day)) + '</h3>')
            last_day = day
        units = sum(q for q, _, _ in items)
        out.append('<div class="van-stop"><p class="stop"><b>' + esc(frm) + ' to ' + esc(to) + '</b> <span>' +
                   esc(M.plural(len(items), 'line')) + ', ' + esc(M.fmt_units(units)) + ' units</span></p>'
                   '<div class="table-wrap"><table class="van"><colgroup><col class="c-tick"><col class="c-units">'
                   '<col><col class="c-sku"></colgroup><thead><tr><th></th><th class="n">Units</th><th>Product</th>'
                   '<th class="sku">SKU</th></tr></thead><tbody>')
        for qty, p, note in items:
            out.append('<tr><td><span class="box"></span></td><td class="n">' + esc(M.fmt_units(qty)) + '</td><td>' +
                       esc(p['name']) + ('<span class="mark">' + esc(note) + '</span>' if note else '') +
                       '</td><td class="sku">' + esc(p['sku']) + '</td></tr>')
        out.append('</tbody></table></div></div>')
    out.append('</section>')
    return ''.join(out)


def _expiry(result):
    out = ['<section class="page"><h2>Out-of-date watch</h2><p class="lede">Stock likely to pass its best-before '
           'date before it sells, even after the moves. Put it at the front, or mark it down early.</p>']
    if not result['expiry']:
        out.append('<p class="empty">Nothing is likely to go out of date.</p></section>')
        return ''.join(out)
    out.append('<div class="table-wrap"><table><thead><tr><th>Shop</th><th class="sku">SKU</th><th>Product</th>'
               '<th class="n">Units</th><th>Best before</th><th class="n">Cost value</th></tr></thead><tbody>')
    for x in result['expiry']:
        p = result['products'][x['product']]
        out.append('<tr><td>' + esc(_shop(result, x['shop'])) + '</td><td class="sku">' + esc(p['sku']) +
                   '</td><td>' + esc(p['name']) + '</td><td class="n">' + esc(x['qty']) + '</td><td>' +
                   esc(M.short_day(x['bestBefore'])) + '</td><td class="n">' + esc(_money(result, x['valueP'])) +
                   '</td></tr>')
    s = result['summary']
    out.append('<tr class="total"><td>Total</td><td class="sku"></td><td></td><td class="n">' + esc(s['atRiskUnits']) +
               '</td><td></td><td class="n">' + esc(_money(result, s['atRiskValueP'])) + '</td></tr>')
    out.append('</tbody></table></div></section>')
    return ''.join(out)


# ----- the files ----------------------------------------------------------------------------

def _files(result):
    rows = []
    for f in result['files']:
        if f.get('error'):
            what = 'Not used: ' + f['error']
        elif f.get('ignored'):
            what = 'Left out by choice'
        else:
            what = M.KINDS.get(f['kind'], f['kind'] or '')
            if f.get('assignedShop'):
                what += ' for ' + f['assignedShop'] + ' (no shop column)'
        left = f['rowsRead'] - f['rowsUsed']
        rows.append('<tr><td>' + esc(f['name']) + '</td><td>' + esc(what) + '</td><td class="n">' +
                    esc(M.count(f['rowsUsed'])) + '</td><td class="n">' + esc(M.count(left)) + '</td></tr>')
    return ('<section><h2>Files read</h2><div class="table-wrap"><table><thead><tr><th>File</th><th>Read as</th>'
            '<th class="n">Rows used</th><th class="n">Left out</th></tr></thead><tbody>' + ''.join(rows) +
            '</tbody></table></div></section>')


def _briefings(result):
    """Each shop's week ahead, as the app shows it, ready to print and pin up."""
    briefs = M.shop_briefings(result)
    if not briefs:
        return ''
    return ('<section class="page"><h2>Each shop\'s week</h2>' + ''.join(
        '<h3>' + esc(b['shop']) + '</h3><pre class="brief">' + esc('\n'.join(b['text'].split('\n')[2:]).strip()) + '</pre>'
        for b in briefs) + '</section>')


def render(result, extra_warnings=()):
    """The whole report as one HTML document."""
    title = 'Order day: plan for ' + M.long_day(result['planDate'])
    body = (_header(result) + '<main>' + _glance(result) + _warnings(result, list(extra_warnings)) +
            _orders(result) + _moves(result) + _van_sheet(result) + _expiry(result) + _briefings(result) + _files(result) +
            '<footer>Made by the Order day companion from ' + esc(M.plural(len(result['files']), 'file')) +
            '. Open plan.json in the Order day app to change anything and see why.</footer></main>')
    return ('<!doctype html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>' + esc(title) +
            '</title>\n<style>' + CSS + '</style>\n</head>\n<body>\n' + body + '\n</body>\n</html>\n')
