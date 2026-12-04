"""report.html: one self-contained, printable page covering every tax year.

Nothing in the page is fetched from elsewhere: the styles are inline and the
fonts are the reader's own system fonts.
"""

import html

from . import model as M

CSS = """
:root {
  --ink: #1c2330; --muted: #5a6474; --line: #dde2ea; --panel: #f5f7fa; --page: #ffffff;
  --accent: #0d6464; --accent-soft: #e3f1f0; --good: #1d6f3a; --good-soft: #e5f3ea;
  --warn: #8a5a00; --warn-soft: #fbf0d9; --bad: #a3261c; --bad-soft: #fbe6e3;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --ink: #e7ebf2; --muted: #a3acba; --line: #333b48; --panel: #1b212b; --page: #12161d;
    --accent: #6cc5c0; --accent-soft: #163332; --good: #7bd197; --good-soft: #17301f;
    --warn: #f0c26b; --warn-soft: #382c14; --bad: #f29a90; --bad-soft: #3a1c19;
  }
}
* { box-sizing: border-box; }
html { -webkit-text-size-adjust: 100%; }
body { margin: 0; background: var(--page); color: var(--ink);
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
main { max-width: 1120px; margin: 0 auto; padding: 32px 20px 64px; }
h1 { font-size: 30px; line-height: 1.15; margin: 0 0 6px; letter-spacing: -0.01em; }
h2 { font-size: 22px; margin: 44px 0 6px; padding-top: 10px; border-top: 2px solid var(--ink); }
h3 { font-size: 17px; margin: 26px 0 8px; }
p { margin: 6px 0 10px; }
p.headline { font-size: 19px; line-height: 1.4; margin: 4px 0 10px; max-width: 60em; }
p.headline strong { font-weight: 700; }
p.headline .due { white-space: nowrap; color: var(--accent); font-weight: 600; }
.muted { color: var(--muted); }
.small { font-size: 13px; }
.meta { color: var(--muted); margin: 0 0 18px; }
nav.toc { display: flex; flex-wrap: wrap; gap: 6px 14px; margin: 14px 0 6px; font-size: 14px; }
nav.toc a { color: var(--accent); text-decoration: none; border-bottom: 1px solid transparent; }
nav.toc a:hover { border-bottom-color: var(--accent); }
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; margin: 18px 0; }
.card { background: var(--panel); border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; }
.card .k { color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.05em; }
.card .v { font-size: 22px; font-weight: 650; font-variant-numeric: tabular-nums; }
.banner { border-radius: 8px; padding: 12px 16px; margin: 16px 0; border: 1px solid; }
.banner.ok { background: var(--good-soft); border-color: var(--good); color: var(--good); }
.banner.bad { background: var(--bad-soft); border-color: var(--bad); color: var(--bad); }
.scroll { overflow-x: auto; margin: 10px 0 16px; }
table { border-collapse: collapse; width: 100%; font-size: 14px; }
th, td { padding: 7px 9px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
th { font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); font-weight: 600;
  border-bottom: 2px solid var(--line); }
a { color: var(--accent); }
table.years { font-size: 13.5px; }
td.nw { white-space: nowrap; }
table.years th, table.years td { padding: 7px 6px; }
table.years tr.why td { border-bottom: 1px solid var(--line); padding-top: 0; color: var(--muted); font-size: 13px; }
table.years tr.fig td { border-bottom: none; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
tr.total td { font-weight: 650; border-top: 2px solid var(--line); }
tr.inc td { background: var(--accent-soft); }
details.checklist { border: 1px solid var(--line); border-radius: 8px; padding: 8px 14px; margin: 10px 0 14px; background: var(--panel); }
details.checklist summary { cursor: pointer; }
details.checklist ul { list-style: none; padding: 0; margin: 8px 0 2px; }
details.checklist li { margin: 6px 0; font-size: 14px; }
p.broker { border-top: 1px dotted var(--line); padding-top: 6px; margin-bottom: 2px; }
tr.exch td { background: var(--warn-soft); }
table.pool { font-size: 13px; }
table.pool td { padding: 5px 7px; }
table.pool td:first-child { white-space: nowrap; }
.neg { color: var(--bad); }
.pill { display: inline-block; padding: 1px 9px; border-radius: 999px; font-size: 12px; font-weight: 600; white-space: nowrap; }
.pill.yes { background: var(--bad-soft); color: var(--bad); }
.pill.sa { background: var(--warn-soft); color: var(--warn); }
.pill.no { background: var(--good-soft); color: var(--good); }
.pill.loss { background: var(--accent-soft); color: var(--accent); }
.figures { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 0 28px; margin: 10px 0 14px; }
.figures div { display: flex; justify-content: space-between; gap: 12px; padding: 5px 0; border-bottom: 1px dotted var(--line); }
.figures span:last-child { font-variant-numeric: tabular-nums; font-weight: 600; }
ul.reasons { margin: 6px 0 12px; padding-left: 20px; }
ul.reasons li { margin: 3px 0; }
.note { background: var(--warn-soft); border-left: 3px solid var(--warn); padding: 8px 12px; margin: 10px 0; border-radius: 0 6px 6px 0; }
.disposal { border: 1px solid var(--line); border-radius: 8px; padding: 12px 14px; margin: 10px 0; break-inside: avoid; page-break-inside: avoid; }
.disposal header { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 16px; align-items: baseline; }
.disposal header strong { font-size: 15px; }
.disposal .nums { display: flex; flex-wrap: wrap; gap: 4px 20px; margin: 6px 0; font-size: 14px; font-variant-numeric: tabular-nums; }
.disposal .nums b { font-weight: 650; }
.disposal ol { margin: 6px 0 2px; padding-left: 22px; }
.disposal ol li { margin: 2px 0; }
.level { font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.05em; }
.level.block { color: var(--bad); } .level.warn { color: var(--warn); } .level.info { color: var(--muted); }
footer { margin-top: 48px; padding-top: 14px; border-top: 1px solid var(--line); color: var(--muted); font-size: 13px; }
@media (max-width: 640px) {
  main { padding: 20px 16px 48px; }
  h1 { font-size: 25px; }
  .card .v { font-size: 19px; }
}
@media print {
  @page { margin: 14mm 12mm; }
  :root { --page: #fff; --ink: #000; --panel: #fff; }
  body { font-size: 11pt; }
  main { max-width: none; padding: 0; }
  nav.toc { display: none; }
  h2 { break-before: page; page-break-before: always; }
  h2.first { break-before: auto; page-break-before: auto; }
  .scroll { overflow: visible; }
  a { color: inherit; text-decoration: none; }
  tr, .card, .figures div { break-inside: avoid; page-break-inside: avoid; }
}
"""


def esc(s):
    return html.escape('' if s is None else str(s), quote=True)


def money(v, whole=False):
    if v is None:
        return ''
    t = esc(M.fmt_money(v, whole=whole))
    return '<span class="neg">%s</span>' % t if v < 0 else t


def qty(v):
    return esc(M.fmt_qty(v))


def table(headers, rows, numeric=(), total=None, cls=''):
    """headers: list of labels; rows: lists of HTML cells; numeric: indexes to right-align."""
    out = ['<div class="scroll"><table%s><thead><tr>' % (' class="%s"' % cls if cls else '')]
    for i, h in enumerate(headers):
        out.append('<th%s>%s</th>' % (' class="n"' if i in numeric else '', esc(h)))
    out.append('</tr></thead><tbody>')
    for r in rows + ([total] if total else []):
        if isinstance(r, str):  # a whole row given as HTML
            out.append(r)
            continue
        rc = ' class="total"' if total is not None and r is total else ''
        out.append('<tr%s>' % rc + ''.join('<td%s>%s</td>' % (' class="n"' if i in numeric else '', c) for i, c in enumerate(r)) + '</tr>')
    out.append('</tbody></table></div>')
    return ''.join(out)


def verdict(y):
    """A short answer to 'do I have to report this year?'."""
    if y.mustReport:
        return 'yes', 'Must report'
    if any(r.must == 'sa' for r in y.reasons):
        return 'sa', 'Report if in Self Assessment'
    if y.net < 0:
        return 'loss', 'Loss to claim'
    if not y.disposals:
        return 'no', 'No disposals'
    return 'no', 'Nothing to report'


def _pill(y):
    cls, text = verdict(y)
    return '<span class="pill %s">%s</span>' % (cls, esc(text))


def _year_table(run):
    rows = []
    for name in run.yearList:
        y = run.years[name]
        cls, text = verdict(y)
        short = {'Report if in Self Assessment': 'If in Self Assessment'}.get(text, text)
        cells = ['<a href="#y%s"><strong>%s</strong></a>' % (esc(name), esc(name)), esc(y.disposals), money(y.gains), money(y.losses),
                 money(y.net), money(y.aeaUsed), money(y.bfUsed), money(y.cf), money(y.taxable),
                 money(y.tax.total) if y.tax else '<span class="muted">-</span>', '<span class="pill %s">%s</span>' % (cls, esc(short))]
        rows.append('<tr class="fig">' + ''.join('<td%s>%s</td>' % (' class="n"' if 0 < i < 10 else (' class="nw"' if i == 0 else ''), c)
                                                  for i, c in enumerate(cells)) + '</tr>')
        rows.append('<tr class="why"><td></td><td colspan="10">%s</td></tr>' % esc(' '.join(r.text for r in y.reasons)))
    return table(['Tax year', 'Sales', 'Gains', 'Losses', 'Net gain', 'Allowance used', 'Losses b/f used', 'Losses carried',
                  'Taxable gain', 'Est. tax', 'Report?'], rows, numeric=(1, 2, 3, 4, 5, 6, 7, 8, 9), cls='years')


def _figures(pairs):
    return '<div class="figures">' + ''.join('<div><span>%s</span><span>%s</span></div>' % (esc(k), v) for k, v in pairs) + '</div>'


def _year_section(run, name):
    y = run.years[name]
    out = ['<h2 id="y%s">%s tax year</h2>' % (esc(name), esc(name)),
           '<p class="meta">%s. Online return and payment due by %s. %s</p>' % (esc(y.long), esc(M.long_date(y.deadline)), _pill(y))]
    if y.rulesAssumed:
        out.append('<div class="note">%s</div>' % esc(y.rulesAssumed))
    out.append(_checklist(run, name))
    pairs = [('Disposal proceeds', money(y.proceeds)), ('Allowable costs', money(y.costs)), ('Gains', money(y.gains)), ('Losses', money(y.losses)),
             ('Net gain or loss', money(y.net)), ('Annual exempt amount', money(y.aea, whole=True)), ('Allowance left', money(y.aeaLeft)),
             ('Losses brought forward', money(y.bf)), ('Losses brought forward used', money(y.bfUsed)), ('Taxable gain', money(y.taxable)),
             ('Losses carried forward', money(y.cf))]
    if y.tax:
        pairs.append(('Estimated tax', money(y.tax.total)))
    if y.rules.change:
        pairs.append(('Gains before 30 October 2024', money(y.gainsBefore)))
        pairs.append(('Gains from 30 October 2024', money(y.gainsAfter)))
    if y.accIncome:
        pairs.append(('Fund income added to cost', money(y.accIncome) + ' <span class="muted small">(declare it as income too)</span>'))
    if y.dividends:
        pairs.append(('Dividends in taxable accounts', money(y.dividends) + ' <span class="muted small">(allowance ' + money(y.divAllowance, whole=True) + ')</span>'))
    out.append(_figures(pairs))
    out.append('<h3>Do you need to report?</h3><ul class="reasons">' + ''.join('<li>%s</li>' % esc(r.text) for r in y.reasons) + '</ul>')
    if y.tax:
        if y.tax.parts:
            rows = [[esc(p.label), money(p.amount), esc(M.js_str(M.js_round(p.rate * 100))) + '%', money(p.tax)] for p in y.tax.parts]
            out.append('<h3>Estimated tax</h3>')
            out.append(table(['Part of the taxable gain', 'Amount', 'Rate', 'Tax'], rows, numeric=(1, 2, 3),
                             total=['Total', '', '', money(y.tax.total)]))
        out.append('<p class="muted small">Worked out with income of %s: personal allowance %s, taxable income %s, basic rate band left %s.</p>'
                   % (money(run.person_income, whole=True) if run.person_income is not None else '', money(y.tax.pa, whole=True),
                      money(y.tax.taxableIncome), money(y.tax.band)))
    if y.categories:
        rows = []
        for k in sorted(M.jkeys(y.categories), reverse=True):
            c = y.categories[k]
            rows.append([esc(c.label), esc(c.count), money(c.whole.proceeds, True), money(c.whole.costs, True), money(c.whole.gains, True), money(c.whole.losses, True)])
        out.append('<h3>For the capital gains pages (whole pounds)</h3>')
        out.append(table(['Category', 'Disposals', 'Proceeds', 'Allowable costs', 'Gains before losses', 'Losses'], rows, numeric=(1, 2, 3, 4, 5)))
    out.append(_income_and_exchanges(run, y))
    out.append(_broker_check(y))
    if y.incomplete:
        out.append('<div class="note"><strong>Not finished.</strong><ul class="reasons">' + ''.join('<li>%s</li>' % esc(t) for t in y.incomplete) + '</ul></div>')
    disposals = [d for d in run.match.disposals if d.taxYear == name]
    if disposals:
        out.append('<h3>Each sale and how it was matched</h3>')
        if y.ruleSales:
            out.append('<p class="muted small">%d of these sales were matched by the same-day or 30-day rule. Compared with taking every sale from the pool, '
                       'the rules changed this year\'s net gain by %s.</p>' % (y.ruleSales, money(y.ruleEffect)))
        for d in disposals:
            out.append(_disposal(d))
    return ''.join(out)


def _disposal(d):
    title = esc(d.assetName) + (' <span class="muted">(%s)</span>' % esc(d.ticker) if d.ticker and d.ticker != d.assetName else '')
    out = ['<section class="disposal"><header><strong>%d. %s</strong><span class="muted">%s</span></header>' % (d.n, title, esc(M.short_date(d.date)))]
    nums = [('Sold', qty(d.qty)), ('Proceeds', money(d.proceeds)), ('Costs of selling', money(d.fees)), ('Cost of the shares', money(d.acqCost)),
            ('Gain or loss', money(d.gain))]
    out.append('<div class="nums">' + ''.join('<span>%s <b>%s</b></span>' % (esc(k), v) for k, v in nums) + '</div>')
    if d.matches:
        out.append('<ol>' + ''.join('<li>%s</li>' % esc(M.explain_match(d, m)) for m in d.matches) + '</ol>')
    if d.short:
        out.append('<div class="note">%s could not be matched: no purchase in your files covers them, so that part of the sale (%s) is left out until you add the missing purchase.</div>'
                   % (qty(d.short), money(d.shortProceeds)))
    extra = []
    if d.poolOnlyGain is not None and any(m.rule != 'pool' for m in d.matches):
        extra.append('Taken from the pool alone the gain would be %s.' % money(d.poolOnlyGain))
    if d.accounts:
        extra.append('Account: %s.' % esc('; '.join(d.accounts)))
    if extra:
        out.append('<p class="muted small">%s</p>' % ' '.join(extra))
    if d.broker is not None:
        w = d.brokerWhy
        out.append('<p class="small broker"><strong>Your broker\'s own figure: %s</strong>%s %s</p>' % (
            money(d.broker), (' (%s %s than here)' % (money(abs(w.diff)), 'more' if w.diff < 0 else 'less')) if abs(w.diff) >= 0.5 else '',
            esc(' '.join(w.reasons))))
    out.append('</section>')
    return ''.join(out)


CHECK_TAGS = {'ok': ('no', 'Clear'), 'warn': ('sa', 'Check'), 'block': ('yes', 'Fix first')}


def _checklist(run, year):
    """The model's checklist for the year, before the figures are copied onto the return."""
    rd = M.readiness(run, year)
    if not rd.total:
        return ''
    out = ['<details class="checklist" open><summary><strong>Before you copy the figures:</strong> %d of %d checks clear%s</summary><ul>'
           % (rd.ok, rd.total,
              (' <span class="pill yes">%d to fix</span>' % rd.blocks if rd.blocks else '') + (' <span class="pill sa">%d to check</span>' % rd.warns if rd.warns else ''))]
    for x in rd['items']:
        cls, tag = CHECK_TAGS.get(x.level, ('no', x.level))
        out.append('<li><span class="pill %s">%s</span> <strong>%s.</strong> %s</li>' % (cls, esc(tag), esc(x.title), esc(x.text)))
    out.append('</ul></details>')
    return ''.join(out)


def _coverage(run):
    cov = M.coverage(run.reads)
    if not cov:
        return '<p class="muted">No trades in taxable accounts, so there is nothing to show.</p>'
    rows = []
    for c in cov:
        files = '<br>'.join('%s <span class="muted small">(%s to %s, %d trade%s)</span>' % (esc(f.file), esc(M.short_date(f['from'])), esc(M.short_date(f.to)),
                                                                                         f.n, '' if f.n == 1 else 's') for f in c.files)
        gaps = '<br>'.join(esc('Nothing between %s and %s' % (M.short_date(g['from']), M.short_date(g.to))) for g in c.gaps) or '<span class="muted">None</span>'
        rows.append([esc(c.account), files, esc(M.short_date(c['from'])), esc(M.short_date(c.to)), gaps])
    return ('<p class="muted small">The first and last trade in each account\'s files (or the period a statement says it covers). A sale needs the 30 days '
            'after it in the files, and a gap may hide trades.</p>' + table(['Account', 'Files', 'From', 'To', 'Gaps'], rows))


def _broker_check(y):
    b = y.brokerCheck
    if not b or not b.sales:
        return ''
    text = ("%d of these sales %s a figure from your broker. Your brokers' figures come to %s; with HMRC's matching rules the same sales come to %s, "
            % (b.sales, 'has' if b.sales == 1 else 'have', esc(M.fmt_money(b.broker)), esc(M.fmt_money(b.ours))))
    if abs(b.diff) < 0.5:
        text += 'the same, give or take rounding.'
    else:
        text += '%s %s. Brokers match every sale with an average cost and see only their own account; use the figures here on your return. Each sale below says why it differs.' % (
            esc(M.fmt_money(abs(b.diff))), 'more' if b.diff > 0 else 'less')
    rows = [[esc(M.js_str(b.sales)), money(b.broker), money(b.ours), money(b.diff)]]
    return ('<h3>Your brokers\' own figures</h3><p>%s</p>' % text) + table(['Sales with a broker figure', "Brokers' total", 'Worked out here', 'Difference'],
                                                                            rows, numeric=(0, 1, 2, 3))


def _events_in(run, y, what):
    """(holding name, pool ledger entry) for each entry of one kind in the tax year."""
    out = []
    for k in M.jkeys(run.match.byAsset):
        r = run.match.byAsset[k]
        for e in r.ledger:
            if e.what == what and y.bounds.start <= e.date <= y.bounds.end:
                out.append((r.asset.name, e))
    return sorted(out, key=lambda x: x[1].date)


def _income_and_exchanges(run, y):
    out = []
    inc = _events_in(run, y, 'income')
    if inc:
        out.append('<h3>Accumulation fund income</h3><p class="muted small">Income kept inside accumulation units is taxed as income in the year, and the '
                   'same amount is added to the cost of the pool, so it is not taxed again when you sell.</p>')
        out.append(table(['Ex-dividend date', 'Holding', 'Added to cost', 'How'], [[esc(M.short_date(e.date)), esc(n), money(e.cost), esc(e.note)] for n, e in inc],
                         numeric=(2,), total=['Total', '', money(y.accIncome), '']))
    ex = _events_in(run, y, 'exchange')
    if ex:
        out.append('<h3>Share exchanges</h3><ul class="reasons">' + ''.join('<li>%s: %s</li>' % (esc(M.short_date(e.date)), esc(e.note)) for n, e in ex) + '</ul>')
    return ''.join(out)


def _pool_note(e):
    """The notes column of pool-ledger.csv, as model.pool_csv writes it."""
    note = e.note or ''
    if e.used:
        note = '; '.join(M.fmt_qty(u.qty) + ' matched with the sale on ' + u.date + ' (' + M.RULE_LABEL[u.rule].lower() + ')' for u in e.used)
    if e.what == 'sell' and e.matches is not None:
        note = ('; '.join(M.fmt_qty(m.qty) + ' ' + M.RULE_LABEL[m.rule].lower() + (' (' + m.date + ')' if m.date else '') for m in e.matches)
                + ('; ' + M.fmt_qty(e.short) + ' not matched' if e.short else ''))
    return note


def _pools(run):
    out = ['<p class="muted small">Every event in each pool, in order: purchases added at cost, sales taken out at the average cost, splits and share '
           'exchanges (no change to cost), and accumulation fund income added to cost. Quantities are in the units of the day.</p>']
    for k in M.jkeys(run.match.byAsset):
        r = run.match.byAsset[k]
        rows = []
        for e in r.ledger:
            trade = -e.soldQty if e.what == 'sell' else (e.boughtQty or 0)
            cls = ' class="inc"' if e.what == 'income' else ' class="exch"' if e.what == 'exchange' else ''
            cells = [esc(M.short_date(e.date)), esc(M.LEDGER_WHAT.get(e.what) or e.what), qty(trade) if trade else '', qty(e.qty) if e.qty else '',
                     money(e.cost) if e.cost else '', qty(e.poolQty), money(e.poolCost), money(e.poolCost / e.poolQty) if e.poolQty > M.EPS else '',
                     '<span class="small">%s</span>' % esc(_pool_note(e))]
            rows.append('<tr%s>' % cls + ''.join('<td%s>%s</td>' % (' class="n"' if 2 <= i <= 7 else '', c) for i, c in enumerate(cells)) + '</tr>')
        label = esc(r.asset.name) + (' <span class="muted">(%s)</span>' % esc(r.asset.ticker) if r.asset.ticker and r.asset.ticker != r.asset.name else '')
        out.append('<h3>%s</h3>' % label)
        out.append(table(['Date', 'Event', 'In the trade', 'Pool change', 'Cost change', 'Pool quantity', 'Pool cost', 'Average', 'Notes'], rows,
                         numeric=(2, 3, 4, 5, 6, 7), cls='pool'))
    return ''.join(out)


def _holdings(run):
    rows = []
    for h in run.holdings:
        if not (h.qty > 1e-9):
            continue
        rows.append([esc(h.name), esc(h.ticker or h.isin), qty(h.qty), money(h.cost), money(h.avg) if h.avg else '',
                     money(h.lastPrice) if h.lastPrice is not None else '', esc(M.short_date(h.lastDate))])
    if not rows:
        return '<p class="muted">No shares or coins are left in your taxable accounts.</p>'
    return table(['Holding', 'Ticker', 'Quantity', 'Pool cost', 'Average cost', 'Last trade price', 'Last trade'], rows, numeric=(2, 3, 4, 5))


def _reconcile(run):
    if not run.reconcile:
        return '<p class="muted">No holdings statement was given, so nothing was compared.</p>'
    out = []
    for r in run.reconcile:
        state = '<span class="pill no">Agrees</span>' if r.ok else '<span class="pill yes">Differs</span>'
        out.append('<p><strong>%s</strong> <span class="muted">(%s, as at %s)</span> %s</p>' % (esc(r.file), esc(r.account), esc(M.short_date(r.asOf)), state))
        rows = [[esc(x.name), qty(x.statement), qty(x.files), qty(x.diff), esc(x.text)] for x in r.rows]
        out.append(table(['Holding', 'Statement', 'Your files', 'Difference', 'Result'], rows, numeric=(1, 2, 3)))
    return ''.join(out)


LEVEL_NAMES = {'block': 'Must fix', 'warn': 'Check', 'info': 'Note'}


def _problems(run, unreadable):
    rows = []
    for name, reason in unreadable:
        rows.append(['<span class="level block">Must fix</span>', esc(name), esc(reason[:1].upper() + reason[1:] + '.')])
    for p in sorted(run.problems, key=lambda p: {'block': 0, 'warn': 1, 'info': 2}.get(p.level, 3)):
        rows.append(['<span class="level %s">%s</span>' % (esc(p.level), esc(LEVEL_NAMES.get(p.level, p.level))), esc(p.where), esc(p.text)])
    for d in run.ledger.decisions:
        rows.append(['<span class="level info">Decision</span>', '', esc(d.text)])
    for s in run.ledger.suggestions:
        rows.append(['<span class="level warn">Check</span>', '', esc('"%s" might be the same holding as %s. If so, merge them in the app.' % (s.aName, s.bName))])
    out = [table(['Level', 'Where', 'What'], rows) if rows else '<p class="muted">No problems found.</p>']
    skipped = [(r.name, s) for r in run.reads for s in r.skipped]
    if skipped:
        out.append('<h3>Rows that could not be read</h3>')
        out.append(table(['File', 'Line', 'Why', 'The row'], [[esc(n), esc(s.line), esc(s.reason), '<span class="small muted">%s</span>' % esc(s.raw)]
                                                               for n, s in skipped], numeric=(1,)))
    return ''.join(out)


def _files(run):
    rows = []
    for r in run.reads:
        acct = ''
        if r.account:
            acct = esc(r.account.label) + (' <span class="muted small">(tax-free, left out)</span>' if r.account.taxFree and r.kind == 'trades' else '')
        what = esc(r.layoutLabel or ('Not read' if r.error else ''))
        n = (len(r.txns) if r.kind == 'trades' else (r.rateCount or 0) if r.kind == 'rates' else len(r.prices or []) if r.kind == 'prices'
             else len(r.holdings or []))
        rows.append([esc(r.name), what, acct, esc(n), esc(len(r.skipped)), esc(r.error or '')])
    return table(['File', 'Read as', 'Account', 'Items read', 'Rows skipped', 'Problem'], rows, numeric=(3, 4))


def build_html(run, unreadable=(), person_income=None, source=''):
    """The whole report as one HTML string."""
    run.person_income = person_income
    order = run.yearList
    blocks = len([p for p in run.problems if p.level == 'block']) + len(unreadable)
    disagree = len([r for r in run.reconcile if not r.ok])
    held = len([h for h in run.holdings if h.qty > 1e-9])
    out = ['<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
           '<title>Capital Gains Report</title><style>%s</style></head><body><main>' % CSS,
           '<h1>Capital gains report</h1>',
           # The model's one-sentence result: only figures and fixed words, with <strong> and a due-date span.
           '<p class="headline">%s</p>' % M.headline(run, False),
           '<p class="meta">Worked out to %s from %d file%s%s, with the share matching rules: same day, the next 30 days, then the Section 104 pool.</p>'
           % (esc(M.long_date(run.asOf)), run.counts.files, '' if run.counts.files == 1 else 's', (' in ' + esc(source)) if source else '')]
    if blocks or disagree:
        bits = []
        if blocks:
            bits.append('%d problem%s must be fixed' % (blocks, '' if blocks == 1 else 's'))
        if disagree:
            bits.append('%d statement%s disagree%s with your files' % (disagree, '' if disagree == 1 else 's', 's' if disagree == 1 else ''))
        out.append('<div class="banner bad"><strong>Not ready to file:</strong> %s. See <a href="#problems">Problems</a>.</div>' % esc(' and '.join(bits)))
    else:
        out.append('<div class="banner ok"><strong>No blocking problems.</strong> Every sale is matched and every trade is in pounds.</div>')
    out.append('<div class="cards">')
    for k, v in [('Trades', run.counts.trades), ('Sales', run.counts.disposals), ('Holdings now', held), ('Duplicates removed', run.counts.duplicates),
                 ('Rows skipped', run.counts.skipped)]:
        out.append('<div class="card"><div class="k">%s</div><div class="v">%s</div></div>' % (esc(k), esc(v)))
    out.append('</div>')
    out.append('<nav class="toc"><a href="#years">Tax years</a>' + ''.join('<a href="#y%s">%s</a>' % (esc(y), esc(y)) for y in order)
               + '<a href="#holdings">Holdings now</a><a href="#pools">Pools</a><a href="#coverage">Coverage</a><a href="#statements">Statements</a>'
               '<a href="#problems">Problems</a>'
               '<a href="#files">Files</a></nav>')
    out.append('<h2 id="years" class="first">Tax years</h2>')
    out.append(_year_table(run))
    if person_income is None:
        out.append('<p class="muted small">No income was given, so there is no tax estimate. Run again with --income to see one.</p>')
    for y in order:
        out.append(_year_section(run, y))
    out.append('<h2 id="holdings">Holdings now</h2><p class="muted small">What is left in the Section 104 pool for each holding in your taxable accounts, at its average cost.</p>')
    out.append(_holdings(run))
    out.append('<h2 id="pools">Section 104 pools</h2>')
    out.append(_pools(run))
    out.append('<h2 id="coverage">What your exports cover</h2>')
    out.append(_coverage(run))
    out.append('<h2 id="statements">Statements</h2>')
    out.append(_reconcile(run))
    out.append('<h2 id="problems">Problems</h2>')
    out.append(_problems(run, list(unreadable)))
    out.append('<h2 id="files">Files read</h2>')
    out.append(_files(run))
    out.append('<footer>This is a working, not tax advice. Check it against HMRC helpsheet HS284 and your own records. '
               'Made by the Section 104 Python companion, model version %s.</footer>' % esc(run.version))
    out.append('</main></body></html>\n')
    return ''.join(out)
