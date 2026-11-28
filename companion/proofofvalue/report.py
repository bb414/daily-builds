"""A quarterly portfolio report as one self-contained HTML page: the tray of ideas, the plan for the round, every pilot's
verdict against its agreed rule, the decisions and the reviews coming up. Something to send round before a review meeting."""

import html

from . import model as m

CSS = """
body{margin:0;font-family:'Segoe UI',Arial,sans-serif;color:#2a221b;background:#e3ece1;line-height:1.5}
.page{max-width:1000px;margin:0 auto;padding:28px 22px 40px}
header{background:#24594b;color:#fbf7ec;padding:26px 22px}
header .in{max-width:1000px;margin:0 auto}
h1{font-family:Georgia,'Times New Roman',serif;font-weight:400;font-size:38px;margin:0 0 6px}
h2{font-family:Georgia,'Times New Roman',serif;font-weight:400;font-size:26px;color:#24594b;margin:30px 0 10px;border-bottom:3px double #8aa27e;padding-bottom:4px}
.kicker{font-family:Consolas,'Courier New',monospace;letter-spacing:.14em;text-transform:uppercase;font-size:12px;color:#cbd8bf}
.figs{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:18px 0}
.fig{background:#fbf7ec;border:1px solid #e3d3ad;border-radius:8px;padding:10px 12px}
.fig b{display:block;font-family:Georgia,serif;font-size:30px;font-weight:400;color:#24594b}
.fig span{font-size:13px;color:#5d5044}
table{border-collapse:collapse;width:100%;font-size:13.5px;background:#fbf7ec}
th{background:#24594b;color:#fbf7ec;text-align:left;font-weight:600;padding:7px 8px;font-size:12px}
td{border-bottom:1px dotted #cdb989;padding:6px 8px;vertical-align:top}
td.n{text-align:right;font-family:Consolas,monospace;white-space:nowrap}
.stamp{display:inline-block;border:3px double currentColor;border-radius:6px;padding:2px 8px;font-family:Georgia,serif;text-transform:uppercase;font-size:14px}
.scale{color:#536f4b}.extend{color:#8f7140}.stop{color:#96421f}.waiting{color:#8a7b6b}
.card{background:#fbf7ec;border:1px solid #e3d3ad;border-radius:8px;padding:14px 16px;margin:12px 0}
.bar{position:relative;height:26px;background:#f3ead4;border-radius:4px;margin:8px 0 4px}
.bar .ci{position:absolute;top:8px;height:10px;background:#3b7a64;border-radius:5px}
.bar .pt{position:absolute;top:3px;width:6px;height:20px;margin-left:-3px;background:#bf5f38;border-radius:3px}
.bar .mn{position:absolute;top:0;bottom:0;border-left:2px dashed #3a291e}
.note{font-size:13px;color:#5d5044}
.chip{font-size:11.5px;border-radius:10px;padding:1px 7px;background:#f6dccb;color:#96421f;white-space:nowrap}
footer{font-size:12.5px;color:#5d5044;margin-top:30px}
@media(max-width:700px){.figs{grid-template-columns:1fr 1fr}}
@media print{body{background:#fff}header{background:#fff;color:#24594b}.kicker{color:#536f4b}}
"""



def _day(text):
    """An ISO date as "9 Nov 2026", as the rest of the report writes dates; anything else is shown as it is."""
    day = m.from_iso(text) if text else None
    return m.date_short(day) if day is not None else (text or '')

def e(s):
    return html.escape('' if s is None else str(s), quote=True)


def matrix_svg(an, settings):
    pts = [s for s in an['scored'] if s['complete']]
    w, h, left, right, top, bottom = 900, 380, 80, 16, 14, 46
    max_e = 6
    max_v = settings['valueLine']
    for s in pts:
        max_e = max(max_e, s['effort'])
        max_v = max(max_v, s['expected'])
    max_e = ((max_e + 2) // 2) * 2
    top_v = max_v * 110 // 100 + 1

    def x(v):
        return left + (w - left - right) * v / max_e

    def y(v):
        return top + (h - top - bottom) * (1 - v / top_v)
    chosen = set(c['id'] for c in an['portfolio']['chosen'])
    out = ['<svg viewBox="0 0 %d %d" width="100%%" role="img" aria-label="Likely value a year against pilot effort" xmlns="http://www.w3.org/2000/svg" style="background:#fbf7ec;border:1px solid #e3d3ad;border-radius:8px">' % (w, h)]
    xl, yl = x(min(settings['effortLine'], max_e)), y(min(settings['valueLine'], top_v))
    out.append('<rect x="%d" y="%d" width="%.1f" height="%.1f" fill="#e5ecdc"/>' % (left, top, xl - left, yl - top))
    out.append('<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" fill="#f6dccb" opacity=".6"/>' % (xl, yl, w - right - xl, h - bottom - yl))
    for t in range(5):
        v = top_v * t // 4
        out.append('<text x="%d" y="%.1f" font-size="12" text-anchor="end" fill="#5d5044">%s</text>' % (left - 6, y(v) + 4, e(m.gbp(v))))
    for t in range(0, max_e + 1, 2):
        out.append('<text x="%.1f" y="%d" font-size="12" text-anchor="middle" fill="#5d5044">%d</text>' % (x(t), h - bottom + 16, t))
    out.append('<text x="%d" y="%d" font-size="13" text-anchor="middle">Pilot effort (people-weeks)</text>' % ((left + w) // 2, h - 8))
    out.append('<line x1="%.1f" x2="%.1f" y1="%d" y2="%d" stroke="#8f7140" stroke-dasharray="5 4"/>' % (xl, xl, top, h - bottom))
    out.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#8f7140" stroke-dasharray="5 4"/>' % (left, w - right, yl, yl))
    for s in pts:
        col = '#bf5f38' if s['id'] in chosen else ('#24594b' if s['status'] != 'idea' else '#8aa27e')
        out.append('<g><title>%s</title><circle cx="%.1f" cy="%.1f" r="7" fill="%s" stroke="#fff" stroke-width="2"/><text x="%.1f" y="%.1f" font-size="12">%s</text></g>' % (
            e('%s %s: %s a year, %d people-weeks' % (s['id'], s['title'], m.gbp(s['expected']), s['effort'])), x(s['effort']), y(s['expected']), col,
            x(s['effort']) + 10, y(s['expected']) + 4, e(s['id'])))
    out.append('</svg>')
    return ''.join(out)


def interval_bar(p, s):
    if p['measure'] == 'sales':
        lo = min(0, s['lo'], p['salesMinimum']) - 50
        hi = max(s['hi'], p['salesTarget'], p['salesMinimum']) + 50

        def xs(v):
            return (v - lo) * 100.0 / (hi - lo)
        return ('<div class="bar"><div class="ci" style="left:%.1f%%;width:%.1f%%"></div><div class="mn" style="left:%.1f%%" title="minimum"></div>'
                '<div class="pt" style="left:%.1f%%"></div></div><div class="note">Extra sales a site a day: interval %s to %s, central %s; minimum worthwhile %s, target %s.</div>') % (
            xs(s['lo']), max(0.5, xs(s['hi']) - xs(s['lo'])), xs(p['salesMinimum']), xs(s['point']), e(m.gbp_pence(s['lo'])), e(m.gbp_pence(s['hi'])),
            e(m.gbp_pence(s['point'])), e(m.gbp_pence(p['salesMinimum'])), e(m.gbp_pence(p['salesTarget'])))
    lo = min(0, s['lo'] // 100, p['minimum']) - 5
    hi = max(s['hi'] // 100 + 1, p['target'], p['minimum']) + 5

    def x(v):
        return (v - lo) * 100.0 / (hi - lo)
    return ('<div class="bar"><div class="ci" style="left:%.1f%%;width:%.1f%%"></div><div class="mn" style="left:%.1f%%" title="minimum"></div>'
            '<div class="pt" style="left:%.1f%%"></div></div><div class="note">Interval %s to %s, central %s; minimum worthwhile %d%%, target %d%%.</div>') % (
        x(s['lo'] / 100.0), max(0.5, x(s['hi'] / 100.0) - x(s['lo'] / 100.0)), x(p['minimum']), x(s['point'] / 100.0),
        m.pct_bp(s['lo']), m.pct_bp(s['hi']), m.pct_bp(s['point']), p['minimum'], p['target'])


def report_html(project, today, title=''):
    an = m.analyse(project)
    st = project['settings']
    org = st['org'] or 'Your organisation'
    pf = an['portfolio']
    under = [p for p in project['pilots'] if p['status'] == 'agreed']
    scaled = [p for p in project['pilots'] if p['status'] == 'scaled']
    stopped = [p for p in project['pilots'] if p['status'] == 'stopped']
    draft_value = sum(c['annual'][1] for c in an['drafts'])
    out = ['<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">',
           '<title>%s</title><style>%s</style></head><body>' % (e(title or 'AI pilot portfolio: ' + org), CSS)]
    out.append('<header><div class="in"><div class="kicker">Proof of value \u00b7 portfolio report \u00b7 %s</div><h1>%s</h1><div>AI ideas, pilots and decisions as of %s. Estimates, not promises.</div></div></header>' % (
        e(m.date_short(today)), e(title or org), e(m.date_text(today))))
    out.append('<div class="page">')
    out.append('<div class="figs"><div class="fig"><b>%d</b><span>ideas in the tray</span></div><div class="fig"><b>%d</b><span>pilots proposed for %s, likely worth %s a year</span></div>'
               '<div class="fig"><b>%d</b><span>pilots under glass</span></div><div class="fig"><b>%d / %d</b><span>scaled / stopped</span></div></div>' % (
                   len(project['ideas']), len(an['drafts']), e(project['round']['name']), e(m.gbp(draft_value)), len(under), len(scaled), len(stopped)))
    ch = m.changes_since(project, an)
    if ch:
        out.append('<h2>What changed since %s</h2><ul>' % e(m.date_short(m.from_iso(ch['since']))))
        for t in m.changes_text(ch):
            out.append('<li>%s</li>' % e(t))
        out.append('</ul>')
    out.append('<h2>Reviews due</h2>')
    due = m.reviews_due(project, today, 90)
    if not due:
        out.append('<p>No reviews due in the next 90 days.</p>')
    else:
        out.append('<table><tr><th>Pilot</th><th>Owner</th><th>Review</th><th>The rule says</th></tr>')
        for d in due:
            v = an['verdicts'][d['ideaId']]
            out.append('<tr><td>%s %s</td><td>%s</td><td>%s%s</td><td><span class="stamp %s">%s</span></td></tr>' % (
                e(d['ideaId']), e(d['title']), e(d['owner']), e(m.date_short(m.from_iso(d['review']))),
                ' <span class="chip">%d days overdue</span>' % -d['daysAway'] if d['overdue'] else '', v['verdict'], e(m.VERDICT_WORDS[v['verdict']])))
        out.append('</table>')
    out.append('<h2>Pilots and their evidence</h2>')
    if not project['pilots']:
        out.append('<p>No pilot has been agreed yet.</p>')
    for p in project['pilots']:
        v = an['verdicts'][p['ideaId']]
        out.append('<div class="card"><div style="display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap"><b>%s %s</b><span class="stamp %s">%s</span></div>' % (
            e(p['ideaId']), e(p['title']), v['verdict'], e(m.VERDICT_WORDS[v['verdict']])))
        out.append('<div class="note">Owner %s; agreed %s; started %s; review %s; status %s.</div>' % (
            e(p['owner']), e(_day(p['agreedOn'])), e(_day(p['start'])), e(_day(p['review'])), e(m.status_text({'agreed': 'pilot'}.get(p['status'], p['status'])))))
        if v['saving']:
            out.append(interval_bar(p, v['saving']))
        out.append('<ul>' + ''.join('<li>%s</li>' % e(r) for r in v['reasons']) + '</ul>')
        if v['value']:
            val = v['value']
            out.append('<div class="note">Value at scale from the measured saving: %s a month net (%s at the low end); payback on scaling %s.</div>' % (
                e(m.gbp(val['netPoint'])), e(m.gbp(val['netLow'])), e(m.months_text(val['paybackPoint']))))
        out.append('</div>')
    out.append('<h2>The plan for %s</h2>' % e(project['round']['name']))
    out.append('<p>%d pilots chosen using %d of %d people-weeks and %s of %s, by an exact search of %s combinations.</p>' % (
        len(pf['chosen']), pf['weeks'], project['round']['capacity'], e(m.gbp(pf['spend'])), e(m.gbp(project['round']['budget'])), e(m.fmt_int(pf['nodes']))))
    out.append('<table><tr><th>Pilot</th><th class="n">Score</th><th class="n">People-weeks</th><th class="n">Likely value a year</th><th class="n">Minimum worthwhile</th><th class="n">Payback</th></tr>')
    for c in an['drafts']:
        s = an['byId'][c['ideaId']]
        bar = m.gbp_pence(c['salesMinimum']) + ' a site a day' if c['measure'] == 'sales' else '%d%% less time' % c['minimum']
        out.append('<tr><td>%s %s</td><td class="n">%d</td><td class="n">%d</td><td class="n">%s</td><td class="n">%s</td><td class="n">%s</td></tr>' % (
            e(c['ideaId']), e(c['title']), s['priority'], c['effort'], e(m.gbp(c['annual'][1])), e(bar), e(m.months_text(c['payback']))))
    out.append('</table>')
    out.append('<ul>' + ''.join('<li>%s</li>' % e(w['text']) for w in m.what_more(project, an['scored'])) + '</ul>')
    out.append('<h2>Value against effort</h2>' + matrix_svg(an, st))
    out.append('<p class="note">Orange: proposed pilots. Dark green: already piloted. Light green: other ideas. Dashed lines: %s a year and %d people-weeks.</p>' % (
        e(m.gbp(st['valueLine'])), st['effortLine']))
    out.append('<h2>Every idea, ranked</h2><table><tr><th class="n">#</th><th>Idea</th><th class="n">Score</th><th class="n">Likely a year</th><th>Why</th></tr>')
    for s in an['scored']:
        out.append('<tr><td class="n">%d</td><td><b>%s</b> %s<br><span class="note">%s</span>%s</td><td class="n">%d</td><td class="n">%s</td><td class="note">%s</td></tr>' % (
            s['rank'], e(s['id']), e(s['title']), e(s['dept'] or 'no team'), ' <span class="chip">governance review</span>' if s['governance'] else '', s['priority'],
            e(m.gbp(s['annual'][1])), e(s['reason'])))
    out.append('</table>')
    if project['decisions']:
        out.append('<h2>Decision log</h2><table><tr><th>Date</th><th>Pilot</th><th>Decision</th><th>By</th><th>Note</th></tr>')
        for d in project['decisions']:
            out.append('<tr><td>%s</td><td>%s %s</td><td><span class="stamp %s">%s</span>%s</td><td>%s</td><td class="note">%s</td></tr>' % (
                e(d['date']), e(d['ideaId']), e(d['title']), d['verdict'], e(m.VERDICT_WORDS[d['verdict']]),
                '' if d['verdict'] == d['ruleSaid'] else '<br><span class="note">rule said %s</span>' % e(m.VERDICT_WORDS[d['ruleSaid']].lower()), e(d['by']), e(d['note'])))
        out.append('</table>')
    out.append('<footer>Made with the Proof of value companion. Value figures are estimates from the people who know the work, not promises; '
               'governance flags are prompts to check, not legal advice.</footer></div></body></html>')
    return '\n'.join(out) + '\n'
