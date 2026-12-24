"""Plain, self-contained HTML reports: one page, no scripts, no fonts or
images fetched from anywhere, readable on screen and on paper."""

import html
import os

from . import checks, core

CSS = """
body{font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;color:#1d1d1f;background:#fff;
max-width:60rem;margin:2rem auto;padding:0 1.25rem}
h1{font-size:1.6rem;margin:0 0 .25rem}h2{font-size:1.2rem;margin:2rem 0 .5rem;border-bottom:2px solid #1d1d1f;padding-bottom:.2rem}
h3{font-size:1.05rem;margin:1.5rem 0 .25rem}p.lede{color:#4a4a4f;margin:0 0 1rem}
table{border-collapse:collapse;width:100%;margin:.25rem 0 1rem}th,td{text-align:left;padding:.3rem .5rem;border-bottom:1px solid #d9d9de;vertical-align:top}
th{font-weight:600;background:#f4f4f6}td.n,th.n{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}
tr.week td{background:#f4f4f6;font-weight:600}tr.total td{font-weight:700;border-top:2px solid #1d1d1f}
.muted{color:#4a4a4f}.tag{display:inline-block;min-width:3.2rem;text-align:center;font-size:.75rem;font-weight:700;
text-transform:uppercase;border-radius:3px;padding:.05rem .35rem;margin-right:.4rem}
.fix{background:#b3261e;color:#fff}.check{background:#f2c94c;color:#1d1d1f}.note{background:#e4e4e8;color:#1d1d1f}
ul.findings{list-style:none;padding:0}ul.findings li{margin:0 0 .75rem}ul.findings p{margin:.15rem 0 0 3.9rem}
nav ul{columns:3;padding-left:1.1rem}.bar{display:inline-block;height:.7rem;background:#3d5a80;vertical-align:middle;margin-right:.4rem}
@media print{body{margin:0;max-width:none}h2{break-after:avoid}section{break-inside:avoid-page}}
"""


def esc(s):
    return html.escape(s if isinstance(s, str) else ('' if s is None else str(s)), quote=True)


def page(title, body):
    return ('<!DOCTYPE html>\n<html lang="en-GB"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>' + esc(title) + '</title><style>' + CSS + '</style></head>\n<body>\n' + body + '\n</body></html>\n')


def hours2(minutes):
    """Hours to two places, rounded as the model's CSV rounds them."""
    from .changes import _h
    return _h(minutes) if minutes else ''


def findings_html(findings, source_names=None):
    """The findings as a list; source_names ({source id: file name}) says which file each reading problem is in."""
    if not findings:
        return '<p>Nothing to fix or check.</p>'
    out = ['<ul class="findings">']
    for f in sorted(findings, key=lambda x: {'fix': 0, 'check': 1, 'note': 2}.get(x['level'], 3)):
        where = (source_names or {}).get(f.get('sourceId'))
        out.append('<li><span class="tag %s">%s</span><strong>%s</strong>%s<p>%s</p></li>'
                   % (esc(f['level']), esc(f['level']), esc(f['title']),
                      (' <span class="muted">(in %s)</span>' % esc(where)) if where else '', esc(f['detail'])))
    out.append('</ul>')
    return '\n'.join(out)


def _event_minutes(e, tz):
    return checks.real_minutes(e, tz)


def person_section(cal, events, tz, file_name):
    live = [e for e in events if e.get('status') != 'CANCELLED']
    live.sort(key=lambda e: (e['day'], e.get('start') or 0))
    weeks = {}
    for e in live:
        weeks.setdefault(core.monday_of(e['day']), []).append(e)
    total = sum(_event_minutes(e, tz) for e in live)
    anchor = 'p-' + core.slug(cal['name'])
    out = ['<section id="%s"><h3>%s</h3>' % (esc(anchor), esc(cal['name'])),
           '<p class="muted">%s, %s in all. Calendar file: <code>%s</code></p>'
           % (esc(core.plural(len(live), 'event')), esc(core.hours_text(total)), esc(file_name)),
           '<table><thead><tr><th>Date</th><th>Time</th><th>What</th><th>Where</th><th class="n">Hours</th></tr></thead><tbody>']
    for w in sorted(weeks):
        evs = weeks[w]
        wmins = sum(_event_minutes(e, tz) for e in evs)
        out.append('<tr class="week"><td colspan="4">Week commencing %s</td><td class="n">%s</td></tr>'
                   % (esc(core.short_date(w, True)), esc(hours2(wmins))))
        for e in evs:
            what = e['title'] + (' (to be confirmed)' if e.get('tentative') else '')
            out.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td class="n">%s</td></tr>'
                       % (esc(core.short_date(e['day'])), esc(core.time_range(e)), esc(what), esc(e.get('location') or ''),
                          esc(hours2(_event_minutes(e, tz)))))
    out.append('<tr class="total"><td colspan="4">Total</td><td class="n">%s</td></tr>' % esc(hours2(total)))
    out.append('</tbody></table></section>')
    return '\n'.join(out)


def batch_report(st, built, files, stems, unreadable):
    s = st['settings']
    tz = s['tz']
    folder = os.path.dirname(files[0]) if files else ''
    per = built['per']
    body = ['<h1>Schedules in %s</h1>' % esc(os.path.basename(os.path.abspath(folder)) if folder else 'the folder'),
            '<p class="lede">Made on %s from %s. Times are in %s. Where the same event appears in more than one file, '
            'the later file wins (%s replaced).</p>'
            % (esc(core.long_date(s['ref'])), esc(core.plural(len(files), 'file')), esc(tz), esc(core.plural(built['replaced'], 'event'))),
            '<h2>Files</h2><table><thead><tr><th>File</th><th>Read as</th><th class="n">Events</th></tr></thead><tbody>']
    from .jobs import LAYOUT_WORDS
    for src in st['sources']:
        r = per.get(src['id'])
        if src.get('kind') == 'error':
            read_as = 'not read: ' + (src.get('error') or '')
            n = 0
        else:
            read_as = LAYOUT_WORDS.get(r['layout'] if r else 'none', r['layout'] if r else 'none')
            n = len(r['events']) if r else 0
        name = src['name'] + (' (in %s)' % src['fromZip'] if src.get('fromZip') else '')
        body.append('<tr><td>%s</td><td>%s</td><td class="n">%d</td></tr>' % (esc(name), esc(read_as), n))
    for name, why in unreadable:
        if not any(src['name'] == name for src in st['sources']):
            body.append('<tr><td>%s</td><td>not read: %s</td><td class="n">0</td></tr>' % (esc(name), esc(why)))
    body.append('</tbody></table>')
    cals = [c for c in built['calendars'] if c['count']]
    body.append('<h2>People</h2>')
    if not cals:
        body.append('<p>No events were read from these files.</p>')
    else:
        body.append('<nav><ul>' + ''.join('<li><a href="#p-%s">%s</a></li>' % (esc(core.slug(c['name'])), esc(c['name'])) for c in cals)
                    + '</ul></nav>')
        groups = {}
        for e in built['events']:
            groups.setdefault(e['calendar'], []).append(e)
        for c in cals:
            body.append(person_section(c, groups.get(c['name'], []), tz, stems[c['name']] + '.ics'))
    body.append('<h2>Findings</h2>')
    body.append(findings_html(built['findings'], {src['id']: src['name'] for src in st['sources']}))
    return page('Schedules: report', '\n'.join(body))


def hours_report(summary, title='Hours', note=''):
    periods = summary['periods']
    grand = summary['grand'] or 0
    body = ['<h1>%s</h1>' % esc(title)]
    by_word = {'calendar': 'calendar', 'title': 'title', 'category': 'category', 'location': 'place'}.get(summary['by'], summary['by'])
    per_word = {'week': 'week by week', 'month': 'month by month', 'total': 'in total'}.get(summary['period'], summary['period'])
    body.append('<p class="lede">By %s, %s. %s counted%s.%s</p>'
                % (esc(by_word), esc(per_word), esc(core.plural(summary['counted'], 'event')),
                   (', %s left out (all day)' % core.plural(summary['skippedAllDay'], 'all-day event')) if summary['skippedAllDay'] else '',
                   (' ' + esc(note)) if note else ''))
    body.append('<table><thead><tr><th>Group</th>' + ''.join('<th class="n">%s</th>' % esc(p['label']) for p in periods)
                + '<th class="n">Total</th><th class="n">Events</th><th>Share</th></tr></thead><tbody>')
    for r in summary['rows']:
        share = (r['total'] / grand) if grand else 0
        body.append('<tr><td>%s</td>' % esc(r['group']) + ''.join('<td class="n">%s</td>' % esc(hours2(c)) for c in r['cells'])
                    + '<td class="n">%s</td><td class="n">%d</td><td><span class="bar" style="width:%.1frem"></span>%d%%</td></tr>'
                    % (esc(hours2(r['total'])), r['count'], share * 8, round(share * 100)))
    body.append('<tr class="total"><td>Total</td>' + ''.join('<td class="n">%s</td>' % esc(hours2(t)) for t in summary['totals'])
                + '<td class="n">%s</td><td class="n">%d</td><td></td></tr>' % (esc(hours2(grand)), summary['counted']))
    body.append('</tbody></table>')
    body.append('<p class="muted">Hours are real elapsed time, so a shift across a clock change counts the hour it gained or lost. '
                'Cancelled events and free-time (transparent) entries are not counted.</p>')
    return page(title, '\n'.join(body))
