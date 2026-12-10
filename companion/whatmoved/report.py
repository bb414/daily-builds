"""report.html for the history command: one self-contained page.

No outside requests: system fonts, inline SVG charts drawn from the computed
numbers, and the app's colours. Charts use a phone-sized viewBox so their
text stays legible when the page is narrow.
"""

import html
import math

from . import model as wm

COLOURS = {'bg': '#0f1c16', 'plate': '#172a21', 'text': '#e7efe9', 'muted': '#a8bcb1', 'blue': '#7fc3ec',
           'yellow': '#e9d25a', 'green': '#6ad49c', 'red': '#f07a80', 'grid': '#2a4237'}
LEFT = [('pushed', 'yellow'), ('won', 'green'), ('lost', 'red'), ('gone', 'muted'), ('decreased', 'muted')]
CAME_IN = [('new', 'blue'), ('pulled', 'blue'), ('back', 'blue'), ('increased', 'blue')]
LEGEND = [('Came in (new, pulled in, back in, increased)', 'blue'), ('Pushed out', 'yellow'), ('Won', 'green'),
          ('Lost', 'red'), ('Gone or decreased', 'muted')]
W, H = 360, 240  # chart viewBox: about a phone's width, so 12-unit text stays legible
PAD_L, PAD_R, PAD_T, PAD_B = 66, 18, 14, 38

CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; padding: 16px; background: %(bg)s; color: %(text)s;
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
main { max-width: 760px; margin: 0 auto; }
h1 { font-size: 1.5rem; margin: 0 0 4px; }
h2 { font-size: 1.15rem; margin: 0 0 8px; }
p { margin: 0 0 10px; }
.muted { color: %(muted)s; }
.plate { background: %(plate)s; border-radius: 12px; padding: 16px; margin: 0 0 16px; }
svg { width: 100%%; max-width: 620px; height: auto; display: block; margin: 0 auto; }
.legend { display: flex; flex-wrap: wrap; gap: 6px 14px; margin: 0 0 8px; font-size: 0.85rem; color: %(muted)s; }
.legend span::before { content: ""; display: inline-block; width: 10px; height: 10px; border-radius: 2px;
  margin-right: 5px; background: var(--c); vertical-align: -1px; }
.rate { margin: 0 0 14px; }
.rate b { font-weight: 600; }
.rate .bar { background: %(grid)s; border-radius: 4px; height: 12px; overflow: hidden; margin: 4px 0; }
.rate .bar i { display: block; height: 100%%; background: %(green)s; }
.rate small { color: %(muted)s; font-size: 0.85rem; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%%; font-size: 0.85rem; }
th, td { padding: 4px 6px; text-align: right; white-space: nowrap; border-bottom: 1px solid %(grid)s; }
th:first-child, td:first-child { text-align: left; }
th { color: %(muted)s; font-weight: 600; white-space: normal; min-width: 6.5rem; vertical-align: bottom; }
td.closest { color: %(green)s; font-weight: 600; }
""" % COLOURS


def esc(t):
    return html.escape(wm.js_str(t), quote=True)


def short_money(pence, base):
    """£1.2m, £350k or £900 (or 350k CHF where there is no symbol), for chart axes."""
    a = abs(pence) / 100
    if a >= 1e6:
        figure = ('%.1fm' % (a / 1e6)).replace('.0m', 'm')
    elif a >= 1e3:
        figure = '%dk' % wm.round_half_up(a / 1e3)
    else:
        figure = '%d' % wm.round_half_up(a)
    sym = wm._SYMBOLS.get(base or 'GBP')
    sign = '-' if pence < 0 else ''
    return sign + (sym + figure if sym is not None else figure + ' ' + base)


def nice_step(top, ticks=4):
    """A round tick step (1, 2, 2.5 or 5 times a power of ten) giving about `ticks` steps up to `top`."""
    if top <= 0:
        return 1
    raw = top / ticks
    power = 10 ** math.floor(math.log10(raw))
    for m in (1, 2, 2.5, 5, 10):
        if raw <= m * power:
            return m * power
    return 10 * power


def _x_labels(dates, x_of):
    """About six date labels along the bottom, always including the first and the last."""
    every = max(1, math.ceil(len(dates) / 6))
    shown = list(range(0, len(dates), every))
    last = len(dates) - 1
    if shown and shown[-1] != last:
        if last - shown[-1] < every / 2:
            shown[-1] = last
        else:
            shown.append(last)
    def anchor(i):
        return 'start' if i == 0 and len(dates) > 1 else 'end' if i == last and len(dates) > 1 else 'middle'
    return ['<text x="%.1f" y="%d" text-anchor="%s">%s</text>' % (
        x_of(i), H - PAD_B + 15, anchor(i), esc(wm.fmt_date(dates[i], False))) for i in shown]


def _frame(lo, hi, step, base, y_of, y_label, x_label):
    parts = []
    v = math.ceil(lo / step) * step
    while v <= hi + 1e-9:
        y = y_of(v)
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="%s"/>' % (
            PAD_L, W - PAD_R, y, y, COLOURS['grid'], '1.2' if v == 0 else '0.6'))
        parts.append('<text x="%d" y="%.1f" text-anchor="end" dominant-baseline="middle">%s</text>' % (
            PAD_L - 5, y, esc(short_money(v, base))))
        v += step
    parts.append('<text x="10" y="%.1f" text-anchor="middle" transform="rotate(-90 10 %.1f)">%s</text>' % (
        (PAD_T + H - PAD_B) / 2, (PAD_T + H - PAD_B) / 2, esc(y_label)))
    parts.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % ((PAD_L + W - PAD_R) / 2, H - 3, esc(x_label)))
    return parts


def _svg(title, parts):
    return ('<svg viewBox="0 0 %d %d" role="img" aria-label="%s" font-size="12" fill="%s"><title>%s</title>%s</svg>'
            % (W, H, esc(title), COLOURS['muted'], esc(title), ''.join(parts)))


def pipeline_chart(weeks, base):
    """Each week's own-window pipeline and what had been won to date in that window."""
    dates = [w['to'] for w in weeks]
    pipe = [w['own']['bridge']['end'] for w in weeks]
    won = [w['own']['won'] for w in weeks]
    top = max(pipe + won + [1])
    step = nice_step(top)
    hi = math.ceil(top / step) * step
    n = len(dates)

    def x_of(i):
        return PAD_L + (W - PAD_L - PAD_R) * (i / (n - 1) if n > 1 else 0.5)

    def y_of(v):
        return PAD_T + (H - PAD_T - PAD_B) * (1 - v / hi)
    parts = _frame(0, hi, step, base, y_of, 'Value in ' + base, 'Export date (each window is that week\'s own)')
    parts += _x_labels(dates, x_of)
    for values, colour in ((pipe, COLOURS['blue']), (won, COLOURS['green'])):
        points = ' '.join('%.1f,%.1f' % (x_of(i), y_of(v)) for i, v in enumerate(values))
        parts.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2"/>' % (points, colour))
        for i, v in enumerate(values):
            parts.append('<circle cx="%.1f" cy="%.1f" r="2" fill="%s"><title>%s: %s</title></circle>' % (
                x_of(i), y_of(v), colour, esc(wm.fmt_date(dates[i])), esc(wm.money(v, base))))
    # Where a new window starts, a faint marker and its label.
    for i in range(1, n):
        if weeks[i]['ownLabel'] != weeks[i - 1]['ownLabel']:
            x = (x_of(i) + x_of(i - 1)) / 2
            parts.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" stroke="%s" stroke-dasharray="3 3"/>' % (
                x, x, PAD_T, H - PAD_B, COLOURS['muted']))
            parts.append('<text x="%.1f" y="%d">%s</text>' % (x + 3, PAD_T + 9, esc(weeks[i]['ownLabel'])))
    return _svg('Window pipeline and won to date, week by week', parts)


def movement_chart(weeks, base):
    """A bar per week: what came into the window above the line, what left below it."""
    dates = [w['to'] for w in weeks]
    ins = [sum(w['own']['bridge'][f] for f, _ in CAME_IN) for w in weeks]
    outs = [sum(w['own']['bridge'][f] for f, _ in LEFT) for w in weeks]
    step = nice_step(max(ins + outs + [1]), 3)
    hi = math.ceil(max(ins + [1]) / step) * step
    lo = -math.ceil(max(outs + [1]) / step) * step
    n = len(dates)
    slot = (W - PAD_L - PAD_R) / max(n, 1)
    bar = max(2.0, slot * 0.7)

    def x_of(i):
        return PAD_L + slot * (i + 0.5)

    def y_of(v):
        return PAD_T + (H - PAD_T - PAD_B) * (hi - v) / (hi - lo)
    parts = _frame(lo, hi, step, base, y_of, 'In (up), out (down), ' + base, 'Export date')
    parts += _x_labels(dates, x_of)
    for i, w in enumerate(weeks):
        for group, sign in ((CAME_IN, 1), (LEFT, -1)):
            level = 0
            for flow, colour in group:
                v = w['own']['bridge'][flow]
                if not v:
                    continue
                y1, y2 = y_of(level), y_of(level + sign * v)
                parts.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="%s" stroke="%s" '
                             'stroke-width="0.4"><title>%s, %s: %s</title></rect>' % (
                                 x_of(i) - bar / 2, min(y1, y2), bar, abs(y2 - y1), COLOURS[colour], COLOURS['plate'],
                                 esc(wm.fmt_date(dates[i])), esc(wm.FLOW_LABEL[flow]), esc(wm.money(v, base))))
                level += sign * v
    return _svg('What came into and left the window each week', parts)


def legend(items):
    return '<div class="legend">%s</div>' % ''.join(
        '<span style="--c:%s">%s</span>' % (colour, esc(label)) for label, colour in items)


def rate_rows(rates):
    out = []
    for x in rates:
        if x['winRate'] is None:
            width, figure = 0, 'too few closed'
        else:
            width, figure = wm.round_half_up(x['winRate'] * 100), '%d%%' % wm.round_half_up(x['winRate'] * 100)
        out.append('<div class="rate"><b>%s</b>: %s<div class="bar"><i style="width:%d%%"></i></div>'
                   '<small>Won %d, lost %d, %d still open and %d gone, of %d seen at this stage. '
                   'The stage table says %d%%.</small></div>' % (
                       esc(x['name']), esc(figure), width, x['won'], x['lost'], x['open'], x['gone'], x['deals'],
                       wm.round_half_up(x['stageProb'] * 100)))
    return ''.join(out)


def backtest_tables(results, base, lines):
    out = []
    for res in results:
        w = res['window']
        out.append('<h2>%s <span class="muted">(%s to %s)</span></h2>' % (
            esc(w['label']), esc(wm.fmt_date(w['start'])), esc(wm.fmt_date(w['end']))))
        out.append('<p>Actually won in the window: <strong>%s</strong>. %s</p>' % (
            esc(wm.money(res['actual'], base)), esc(res['verdict'])))
        if not res['rows']:
            continue
        head = '<tr><th>Export</th>%s</tr>' % ''.join('<th>%s</th>' % esc(label) for _k, label in lines)
        body = []
        for x in res['rows']:
            cells = []
            for k, _label in lines:
                cells.append('<td>%s<br><span class="muted">%s%s</span></td>' % (
                    esc(wm.money(x['values'][k], base)), '+' if x['errors'][k] > 0 else '',
                    esc(wm.money(x['errors'][k], base))))
            body.append('<tr><td>%s</td>%s</tr>' % (esc(wm.fmt_date(x['date'])), ''.join(cells)))
        avg = ''.join('<td class="%s">%s</td>' % ('closest' if k == res['closest'] else '',
                                                  esc(wm.money(wm.round_half_up(res['meanError'][k]), base)))
                      for k, _label in lines)
        body.append('<tr><td>Average error</td>%s</tr>' % avg)
        out.append('<div class="scroll"><table>%s%s</table></div>' % (head, ''.join(body)))
    return ''.join(out)


def render(data):
    """The whole page from the history command's results."""
    from .history import LINES  # here, as history imports this module
    r, dated, weeks, rates, tests = data['r'], data['dated'], data['weeks'], data['rates'], data['backtest']
    base = r['base']
    first, last = dated[0]['date'], dated[-1]['date']
    total = r['weekly']['total']
    parts = ['<!doctype html><html lang="en-GB"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>What moved: history</title><style>%s</style></head><body><main>' % CSS,
             '<h1>What moved: history</h1>',
             '<p class="muted">%s, %s to %s. Base currency %s.</p>' % (
                 esc(wm.plural(len(dated), 'export')), esc(wm.fmt_date(first)), esc(wm.fmt_date(last)), esc(base))]
    f = r['forecastB']['total']
    line = 'At the latest export, %s: %s won, %s won plus commit, %s weighted' % (
        r['window']['label'], wm.money(f['won'], base), wm.money(f['commitForecast'], base),
        wm.money(f['weightedForecast'], base))
    if f['target'] is not None:
        line += ', against a target of %s' % wm.money(f['targetPence'], base)
    parts.append('<p>%s.</p>' % esc(line))
    parts.append('<section class="plate"><h2>Pipeline and won to date</h2>')
    parts.append(legend([('Open pipeline in the window', COLOURS['blue']), ('Won to date in the window', COLOURS['green'])]))
    parts.append(pipeline_chart(weeks, base) + '</section>')
    parts.append('<section class="plate"><h2>What came in and what left, each week</h2>')
    parts.append(legend([(label, COLOURS[c]) for label, c in LEGEND]))
    parts.append(movement_chart(weeks, base) + '</section>')
    parts.append('<section class="plate"><h2>Stage win rates</h2>')
    parts.append('<p class="muted">Every deal seen open at a stage, and how it ended by %s. A win rate needs at '
                 'least 5 closed deals.</p>' % esc(wm.fmt_date(last)))
    parts.append(rate_rows(rates) + '</section>')
    parts.append('<section class="plate"><h2>Close dates kept</h2>')
    parts.append('<p>%s deals were due to close before the next export: %s closed, %s were pushed out, %s were left '
                 'with a past date and %s disappeared%s.</p></section>' % (
                     esc(total['due']), esc(total['closed']), esc(total['pushed']), esc(total['overdue']), esc(total['gone']),
                     '' if total['hitRate'] is None else ' (a hit rate of %d%%)' % wm.round_half_up(total['hitRate'] * 100)))
    parts.append('<section class="plate"><h2>Back-test: how good was the forecast?</h2>')
    parts.append('<p class="muted">For each finished window, what each forecast line said at each export, against '
                 'what was actually won in the window by %s. The learned line uses win rates from earlier exports '
                 'only.</p>' % esc(wm.fmt_date(last)))
    if tests:
        parts.append(backtest_tables(tests, base, LINES))
    else:
        parts.append('<p>No window has finished yet within these exports.</p>')
    parts.append('</section></main></body></html>\n')
    return ''.join(parts)
