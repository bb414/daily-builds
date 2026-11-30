"""Printable HTML pages: team sheets with a referee's sheet, and the season report.

Both pages are standalone files with inline styles and inline SVG, so they open
in any browser, work offline and print on A4.
"""

import html

from . import model as M

_MIDDOT = ' \u00b7 '


def esc(value):
    return html.escape('' if value is None else M.js_string(value), quote=True)


_BASE_CSS = """
:root{color-scheme:light;--page:#f9f9f9;--surface:#ffffff;--ink:#191919;--ink-2:#666666;--grid:#e7e7e7;--axis:#c2c2c2;
  --ring:rgba(11,11,11,.10);--accent:#0f2346;--fr:#006c10;--s1:#257de0;--s2:#f47230;--s3:#00b894;--red:#dc3c3d;--yellow:#fbb315}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;
  --ink-2:#9c9c9c;--grid:#303030;--axis:#474747;--ring:rgba(255,255,255,.10);--accent:#c9d7f2;--fr:#53c556;--s1:#338ced;--s2:#e76624;--s3:#00a888}}
:root[data-theme="dark"]{color-scheme:dark;--page:#0b0b0b;--surface:#191919;--ink:#efefef;--ink-2:#9c9c9c;--grid:#303030;--axis:#474747;
  --ring:rgba(255,255,255,.10);--accent:#c9d7f2;--fr:#53c556;--s1:#338ced;--s2:#e76624;--s3:#00a888}
*{box-sizing:border-box}
body{margin:0;background:var(--page);color:var(--ink);font:400 15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
h1,h2,h3{margin:0;line-height:1.15}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:5px 8px;border-bottom:1px solid var(--grid);vertical-align:top}
th{font-size:12px;font-weight:600;color:var(--ink-2)}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.muted{color:var(--ink-2)}
@media print{
  :root,:root[data-theme="dark"]{color-scheme:light;--page:#fff;--surface:#fff;--ink:#000;--ink-2:#444;--grid:#ccc;--axis:#999;--accent:#0f2346;--fr:#006c10;
    --s1:#257de0;--s2:#f47230;--s3:#00b894}
  body{background:#fff;font-size:11pt}
}
"""

_SHEET_CSS = """
@page{size:A4;margin:14mm}
.sheet{background:var(--surface);max-width:210mm;margin:24px auto;padding:18mm 16mm;border-radius:6px;box-shadow:0 0 0 1px var(--ring)}
.kicker{font-size:12px;font-weight:600;letter-spacing:.08em;text-transform:uppercase;color:var(--ink-2);margin-bottom:6px}
.sheet h1{font-size:30px;font-weight:800;color:var(--accent)}
.meta{color:var(--ink-2);margin:6px 0 18px}
.sheet td.n{width:52px;font-weight:800;font-size:17px;color:var(--accent);font-variant-numeric:tabular-nums}
.sheet tr.split td{padding-top:14px;font-size:12px;font-weight:600;color:var(--ink-2);border-bottom:1px solid var(--axis)}
.fr{font-weight:700;color:var(--fr)}
.foot{margin-top:18px}
.sign{margin-top:28px;display:grid;grid-template-columns:1fr 1fr;gap:28px}
.sign div{border-top:1px solid var(--axis);padding-top:6px;font-size:12px;color:var(--ink-2)}
@media print{.sheet{margin:0;padding:0;max-width:none;box-shadow:none;border-radius:0;break-after:page;page-break-after:always}
  .sheet:last-child{break-after:auto;page-break-after:auto}
  .sheet h1{font-size:22pt}.meta{margin:4px 0 10px}.sheet td,.sheet th{padding:3px 6px}.sheet td.n{font-size:13pt}
  .sheet tr.split td{padding-top:8px}.foot{margin-top:10px}.sign{margin-top:18px}}
"""


def _doc(title, body, css):
    return ('<!doctype html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
            '<title>' + esc(title) + '</title>\n<style>' + _BASE_CSS + css + '</style>\n</head>\n<body>\n' + body + '\n</body>\n</html>\n')


def _fixture_meta(t, fx):
    bits = [M.fixture_title(t, fx).replace(t['label'], '', 1).strip(), M.fixture_line(fx), M.js_string(fx.get('venue') or '')]
    text = _MIDDOT.join(b for b in bits if b)
    return text if text.startswith('v ') else text[:1].upper() + text[1:]  # 'v Opponents' stays lower case


def _sheet(t, fx, fmt, by_id, club, ref):
    named = [s['id'] for s in t['starters'] if s['id']] + [b['id'] for b in t['bench']]
    rows = []
    for s in t['starters']:
        p = by_id.get(s['id']) if s['id'] else None
        who = esc(p['name']) + (' (' + esc(p['role']) + ')' if p and p['role'] else '') if p else '<span class="muted">TBC</span>'
        last = ('<span class="fr">FR</span>' if p and p['fr'] else '') if ref else esc(s['pos']['name'])
        rows.append('<tr><td class="n">' + esc(s['n']) + '</td><td>' + who + '</td><td>' + last + '</td></tr>')
    if t['bench']:
        rows.append('<tr class="split"><td></td><td colspan="2">Replacements</td></tr>')
    for b in t['bench']:
        p = by_id[b['id']]
        pos = M.pos_by_n(fmt, b['cover'])
        if ref:
            last = '<span class="fr">FR' + (' (' + esc(pos['code']) + ')' if pos and pos.get('fr') else '') + '</span>' if p['fr'] else ''
        else:
            last = 'Replacement' + (', ' + esc(pos['name'].lower()) if pos else '')
        rows.append('<tr><td class="n">' + esc(b['n']) + '</td><td>' + esc(p['name']) + (' (' + esc(p['role']) + ')' if p['role'] else '') + '</td><td>' + last + '</td></tr>')
    meta = _fixture_meta(t, fx)
    head = ('<div class="kicker">' + ("Referee's sheet" if ref else 'Team sheet') + '</div><h1>' + esc((club + ' ' if club else '') + M.js_string(t['label'])) + '</h1>'
            + ('<p class="meta">' + esc(meta) + '</p>' if meta else '<p class="meta"></p>'))
    table = ('<table><thead><tr><th>No.</th><th>Player</th><th>' + ('Front row' if ref else 'Position') + '</th></tr></thead><tbody>'
             + ''.join(rows) + '</tbody></table>')
    foot = ''
    if ref:
        fr_n = len([i for i in named if by_id[i]['fr']])
        law = ''
        if fmt['frontRowLaw']:
            law = ' Law 3.8 asks for at least ' + str(M.front_row_needed(len(named))) + ' in a squad of this size.'
        captain = next((by_id[i]['name'] for i in named if by_id[i]['role'] == 'C'), '')
        foot = ('<p class="foot">' + str(fr_n) + ' front-row trained players named in a squad of ' + str(len(named)) + '.' + esc(law) + '</p>'
                '<div class="sign"><div>Captain: ' + (esc(captain) if captain else '') + '</div><div>Signed</div></div>')
    elif fx.get('notes'):
        foot = '<p class="foot">' + esc(fx['notes']) + '</p>'
    return '<section class="sheet">' + head + table + foot + '</section>'


def team_sheets_html(sel, players, fixtures, club=''):
    """Every team on its own A4 page, each followed (for rugby) by a referee's sheet with front-row marks."""
    fmt = M.get_format(sel['format'])
    by_id = {p['id']: p for p in players}
    rugby = fmt['frontRowLaw'] or bool(fmt.get('minFrontRow'))
    pages = []
    for t in sel['teams']:
        fx = fixtures[t['index']] if isinstance(fixtures, list) and t['index'] < len(fixtures) and fixtures[t['index']] else {}
        pages.append(_sheet(t, fx, fmt, by_id, club, False))
        if rugby:
            pages.append(_sheet(t, fx, fmt, by_id, club, True))
    title = (club + ' team sheets') if club else 'Team sheets'
    return _doc(title, '\n'.join(pages), _SHEET_CSS)


# ---------------------------------------------------------------------------
# Season report
# ---------------------------------------------------------------------------
_SEASON_CSS = """
@page{size:A4;margin:14mm}
main{max-width:980px;margin:0 auto;padding:28px 20px 48px}
header h1{font-size:30px;font-weight:800}
header p{margin:6px 0 0}
.tiles{display:flex;flex-wrap:wrap;gap:12px;margin:22px 0 8px}
.tile{background:var(--surface);box-shadow:0 0 0 1px var(--ring);border-radius:8px;padding:12px 16px;min-width:150px}
.tile .label{font-size:12px;color:var(--ink-2)}
.tile .value{font-size:26px;font-weight:600}
section.card{background:var(--surface);box-shadow:0 0 0 1px var(--ring);border-radius:8px;padding:18px 18px 14px;margin-top:18px;break-inside:avoid}
section.card h2{font-size:18px;font-weight:700}
section.card p.sub{margin:4px 0 12px;color:var(--ink-2)}
.legend{display:flex;flex-wrap:wrap;gap:16px;font-size:13px;color:var(--ink-2);margin-bottom:6px}
.legend span{display:inline-flex;align-items:center;gap:6px}
.key{display:inline-block;width:12px;height:12px;border-radius:3px}
.linekey{display:inline-block;width:16px;height:2px;border-radius:1px}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{fill:var(--ink-2);font:12px system-ui,-apple-system,"Segoe UI",sans-serif}
svg text.name{fill:var(--ink)}
svg .hit{fill:transparent}
svg g.row:hover .seg,svg g.row:focus .seg{opacity:.8}
svg g.row:focus{outline:none}
svg g.row:focus text.name{font-weight:700}
.scroll{overflow-x:auto}
table.wide td{white-space:nowrap}
table.wide th{vertical-align:bottom}
@media print{main{padding:0;max-width:none}.scroll{overflow:visible}table.wide{font-size:9pt}section.card{box-shadow:none;padding:0;margin-top:14px}.tile{box-shadow:0 0 0 1px #ccc}}
"""


def _hbar(x, y, w, h, r):
    """A horizontal bar segment with a rounded data end (right) and a square baseline end."""
    r = min(r, w / 2, h / 2)
    return ('M%.1f %.1fh%.1fq%.1f 0 %.1f %.1fv%.1fq0 %.1f %.1f %.1fh%.1fz'
            % (x, y, w - r, r, r, r, h - 2 * r, r, -r, r, -(w - r)))


def _ticks(top):
    step = 1 if top <= 10 else 2 if top <= 20 else 5 if top <= 50 else 10
    return list(range(0, top + 1, step))


def _appearances_svg(rows, weekends):
    """Stacked bars: started, replacement, available but not picked, per player."""
    left, right, row_h, bar_h, gap = 150, 56, 20, 12, 2
    width = 860
    plot = width - left - right
    top = max(1, weekends)
    scale = plot / top
    height = 22 + row_h * len(rows) + 6
    out = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Appearances per player">' % (width, height)]
    for tv in _ticks(top):
        x = left + tv * scale
        out.append('<line x1="%.1f" x2="%.1f" y1="18" y2="%d" stroke="var(--grid)" stroke-width="1"/>' % (x, x, height - 4))
        out.append('<text x="%.1f" y="12" text-anchor="middle">%d</text>' % (x, tv))
    for i, s in enumerate(rows):
        y = 22 + i * row_h
        by = y + (row_h - bar_h) / 2
        parts = [(s['starts'], 'var(--s1)'), (s['bench'], 'var(--s2)'), (s['availNotPicked'], 'var(--s3)')]
        parts = [(v, c) for v, c in parts if v > 0]
        tip = '%s: %d started, %d as a replacement, %d available but not picked' % (s['name'], s['starts'], s['bench'], s['availNotPicked'])
        out.append('<g class="row" tabindex="0"><title>' + esc(tip) + '</title>')
        out.append('<rect class="hit" x="0" y="%.1f" width="%d" height="%d"/>' % (y, width, row_h))
        out.append('<text class="name" x="%d" y="%.1f" text-anchor="end">%s</text>' % (left - 10, by + bar_h - 2, esc(s['name'])))
        x = left
        for k, (v, colour) in enumerate(parts):
            w = v * scale - (gap if k < len(parts) - 1 else 0)
            if k == len(parts) - 1:
                out.append('<path class="seg" d="%s" fill="%s"/>' % (_hbar(x, by, max(w, 1), bar_h, 4), colour))
            else:
                out.append('<rect class="seg" x="%.1f" y="%.1f" width="%.1f" height="%d" fill="%s"/>' % (x, by, max(w, 1), bar_h, colour))
            x += v * scale
        total = s['picked'] + s['availNotPicked']
        out.append('<text x="%.1f" y="%.1f">%d of %d</text></g>' % (x + 6, by + bar_h - 2, s['picked'], total))
    out.append('</svg>')
    return ''.join(out)


def _depth_svg(depth):
    """Two lines on one axis (both count players): available players and front-row players."""
    width, height, left, right, top_pad, bottom = 860, 260, 40, 120, 14, 34
    plot_w, plot_h = width - left - right, height - top_pad - bottom
    top = max([d['available'] for d in depth] + [1])
    top = ((top + 9) // 10) * 10
    n = len(depth)

    def px(i):
        return left + (plot_w * i / (n - 1) if n > 1 else plot_w / 2)

    def py(v):
        return top_pad + plot_h - plot_h * v / top
    out = ['<svg viewBox="0 0 %d %d" role="img" aria-label="Squad depth per weekend">' % (width, height)]
    for tv in _ticks(top):
        if tv and top > 20 and tv % 10:
            continue
        out.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="var(%s)" stroke-width="1"/>' % (left, left + plot_w, py(tv), py(tv), '--axis' if tv == 0 else '--grid'))
        out.append('<text x="%d" y="%.1f" text-anchor="end">%d</text>' % (left - 8, py(tv) + 4, tv))
    every = max(1, (n + 9) // 10)
    for i, d in enumerate(depth):
        if i % every == 0 or i == n - 1:
            out.append('<text x="%.1f" y="%d" text-anchor="middle">%s</text>' % (px(i), height - 12, esc(M.fmt_date(d['date'])[4:])))
    for key, colour, label in (('available', 'var(--s1)', 'Available'), ('frontRow', 'var(--s2)', 'Front row')):
        pts = ' '.join('%.1f,%.1f' % (px(i), py(d[key])) for i, d in enumerate(depth))
        out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>' % (pts, colour))
        for i, d in enumerate(depth):
            out.append('<circle cx="%.1f" cy="%.1f" r="4" fill="%s" stroke="var(--surface)" stroke-width="2"/>' % (px(i), py(d[key]), colour))
        last = depth[-1]
        out.append('<text class="name" x="%.1f" y="%.1f">%s %d</text>' % (px(n - 1) + 10, py(last[key]) + 4, label, last[key]))
    band = plot_w / max(1, n - 1) if n > 1 else plot_w
    for i, d in enumerate(depth):
        tip = '%s: %d available, %d front-row trained, %s' % (M.fmt_date(d['date']), d['available'], d['frontRow'], M.plural(d['teams'], 'team'))
        out.append('<rect class="hit" x="%.1f" y="%d" width="%.1f" height="%d"><title>%s</title></rect>' % (px(i) - band / 2, top_pad, band, plot_h, esc(tip)))
    out.append('</svg>')
    return ''.join(out)


def _team_counts(s):
    return '; '.join(k + ' ' + str(v) for k, v in s['byTeam'].items())


def season_report_html(history, players, fmt_id='union15', club=''):
    """A standalone season report: charts of appearances and squad depth, players due a game and a full table."""
    fmt = M.get_format(fmt_id)
    st = M.season_stats(history, players)
    depth = M.depth_by_week(history, players)
    by_id = {p['id']: p for p in players}
    rows = [dict(s, name=by_id[s['id']]['name'], team=by_id[s['id']]['team']) for s in st['players'] if s['weeks']]
    rows.sort(key=lambda s: (-s['picked'], -s['starts'], -s['availNotPicked'], s['name']))
    due = [s for s in rows if s['flag']]
    due.sort(key=lambda s: (s['flag'] != 'due a game', -s['availNotPicked'], s['pickRate'], s['name']))
    dates = st['dates']
    span = (M.fmt_date(dates[0], True) + ' to ' + M.fmt_date(dates[-1], True)) if dates else 'No weekends recorded'
    title = (club + ' season report') if club else 'Season report'
    parts = ['<main><header><h1>' + esc(title) + '</h1><p class="muted">' + esc(M.plural(st['weekends'], 'weekend') + ' recorded, ' + span + '.') + '</p></header>']
    parts.append('<div class="tiles">'
                 + ''.join('<div class="tile"><div class="label">' + esc(label) + '</div><div class="value">' + esc(value) + '</div></div>'
                           for label, value in (('Weekends recorded', st['weekends']), ('Players used', len([s for s in rows if s['picked']])),
                                                ('Due a game', len([s for s in due if s['flag'] == 'due a game'])),
                                                ('Left out two weeks or more', len([s for s in due if s['flag'] != 'due a game']))))
                 + '</div>')
    parts.append('<section class="card"><h2>Who is due a game</h2><p class="sub">Available at least three times and picked less than half the time, '
                 'or left out for two weekends running.</p>')
    if due:
        parts.append('<table><thead><tr><th>Player</th><th>Usual team</th><th class="num">Picked</th><th class="num">Available, not picked</th>'
                     '<th class="num">Picked when available</th><th>Last played</th><th>Why</th></tr></thead><tbody>')
        for s in due:
            parts.append('<tr><td>' + esc(s['name']) + '</td><td>' + esc(s['team']) + '</td><td class="num">' + str(s['picked']) + '</td><td class="num">'
                         + str(s['availNotPicked']) + '</td><td class="num">' + str(s['pickRate']) + '%</td><td>' + esc(M.fmt_date(s['lastPlayed']) or 'Not yet')
                         + '</td><td>' + esc(s['flag'][0].upper() + s['flag'][1:]) + '</td></tr>')
        parts.append('</tbody></table>')
    else:
        parts.append('<p>Nobody is due a game: everyone who has been available has had a fair share.</p>')
    parts.append('</section>')
    if rows:
        parts.append('<section class="card"><h2>Appearances per player</h2><p class="sub">Weekends started, on the bench and available but not picked. '
                     'The figure at the end is games out of weekends available.</p><div class="legend">'
                     '<span><i class="key" style="background:var(--s1)"></i>Started</span><span><i class="key" style="background:var(--s2)"></i>Replacement</span>'
                     '<span><i class="key" style="background:var(--s3)"></i>Available, not picked</span></div><div class="scroll">'
                     + _appearances_svg(rows, st['weekends']) + '</div></section>')
    if depth:
        parts.append('<section class="card"><h2>Squad depth per weekend</h2><p class="sub">Players available (picked or not) and how many of them are front-row trained.</p>'
                     '<div class="legend"><span><i class="linekey" style="background:var(--s1)"></i>Available</span>'
                     '<span><i class="linekey" style="background:var(--s2)"></i>Front row</span></div><div class="scroll">' + _depth_svg(depth) + '</div>'
                     '<table style="margin-top:12px"><thead><tr><th>Weekend</th><th class="num">Available</th><th class="num">Front row</th><th class="num">Teams</th></tr></thead><tbody>'
                     + ''.join('<tr><td>' + esc(M.fmt_date(d['date'], True)) + '</td><td class="num">' + str(d['available']) + '</td><td class="num">'
                               + str(d['frontRow']) + '</td><td class="num">' + str(d['teams']) + '</td></tr>' for d in depth)
                     + '</tbody></table></section>')
    parts.append('<section class="card"><h2>Every player</h2><p class="sub">The numbers behind the charts.</p><div class="scroll"><table class="wide"><thead><tr>'
                 '<th>Player</th><th>Usual team</th><th class="num">Started</th><th class="num">Replacement</th><th class="num">Available, not picked</th>'
                 '<th class="num">Unavailable</th><th class="num">No reply</th><th class="num">Picked when available</th><th>Most played</th><th>Teams</th></tr></thead><tbody>')
    for s in rows:
        parts.append('<tr><td>' + esc(s['name']) + '</td><td>' + esc(s['team']) + '</td>' + ''.join('<td class="num">' + str(s[k]) + '</td>' for k in ('starts', 'bench', 'availNotPicked', 'unavailable', 'noReply'))
                     + '<td class="num">' + str(s['pickRate']) + '%</td><td>' + esc(most_played(s, fmt)) + '</td><td>' + esc(_team_counts(s)) + '</td></tr>')
    parts.append('</tbody></table></div></section></main>')
    return _doc(title, '\n'.join(parts), _SEASON_CSS)


def most_played(stats, fmt):
    """The position a player has started at most often ('' if none)."""
    best = None
    for key in M.js_keys(stats['positions']):
        if best is None or stats['positions'][key] > stats['positions'][best]:
            best = key
    if best is None:
        return ''
    pos = M.pos_by_n(fmt, M.js_number(best))
    return pos['name'] if pos else 'Number ' + M.js_string(best)
