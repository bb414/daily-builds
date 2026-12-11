"""A one-page progress report: this week against last week, for you or a tutor.

It shows what was drilled, how much was remembered, which accented letters and
tones slipped (and whether that is getting better), the stubborn words, and the
reviews coming up. One self-contained HTML file that prints on A4.
"""
from html import escape

from . import model as M


def _period(project, start, end):
    """Answers between two dates (inclusive), counted the way Patterns counts them."""
    sub = dict(project)
    sub['log'] = [e for e in project['log'] if start <= e['t'] <= end]
    a = M.analyse(sub, end)
    firsts = {}
    for e in sub['log']:
        firsts.setdefault((e['c'], e['d'], e['t']), e)
    f = list(firsts.values())
    new_ids = list(dict.fromkeys(e['c'] for e in sub['log'] if e.get('st') == 'n'))
    return {
        'answers': len(sub['log']), 'days': len({e['t'] for e in sub['log']}), 'first': len(f),
        'right': sum(1 for e in f if e['g'] >= 3), 'new': new_ids,
        'letters': {L['letter']: L for L in a['letters']}, 'tones': a['tones'], 'retention': a['retention'],
    }


def _pct(a, b):
    return f'{round(100 * a / b)}%' if b else 'none yet'


def _bars(values, labels, colour, height=150, width=640):
    top = max([5] + values)
    bw = (width - 30) / max(1, len(values))
    out = [f'<svg viewBox="0 0 {width} {height + 24}" class="chart" role="img">']
    for i, v in enumerate(values):
        h = (height - 10) * v / top
        x = 30 + i * bw
        out.append(f'<rect x="{x + 1:.1f}" y="{height - h:.1f}" width="{max(2, bw - 3):.1f}" height="{h:.1f}" rx="2" fill="{colour}"><title>{escape(labels[i])}: {v}</title></rect>')
        if i % 7 == 0:
            out.append(f'<text x="{x + bw / 2:.1f}" y="{height + 16}" text-anchor="middle">{escape(labels[i])}</text>')
    out.append(f'<text x="24" y="14" text-anchor="end">{top}</text><line x1="28" x2="{width}" y1="{height}" y2="{height}" stroke="#c9b6c1"/></svg>')
    return ''.join(out)


def build_report(project, today, days=7, title=None):
    end = today
    start = M.add_days(today, -(days - 1))
    prev_end = M.add_days(start, -1)
    prev_start = M.add_days(start, -days)
    now = _period(project, start, end)
    before = _period(project, prev_start, prev_end)
    a = M.analyse(project, today)
    by_id = {c['id']: c for c in project['cards']}
    title = title or 'Háček progress report'

    rows = []
    letters = sorted(set(now['letters']) | set(before['letters']), key=lambda k: -(now['letters'].get(k, {}).get('slips', 0) + before['letters'].get(k, {}).get('slips', 0)))
    for k in letters[:8]:
        n, b = now['letters'].get(k), before['letters'].get(k)
        if not ((n and n['opp']) or (b and b['opp'])):
            continue
        rate_n = n['slips'] / n['opp'] if n and n['opp'] else None
        rate_b = b['slips'] / b['opp'] if b and b['opp'] else None
        trend = ''
        if rate_n is not None and rate_b is not None:
            trend = 'better' if rate_n < rate_b - 0.03 else 'worse' if rate_n > rate_b + 0.03 else 'about the same'
        mark = (n or b)['mark']
        rows.append(f'<tr><td class="glyph">{escape(k)}</td><td>{escape(mark)}</td>'
                    f'<td>{(str(n["slips"]) + " of " + str(n["opp"])) if n else "not written"}</td>'
                    f'<td>{(str(b["slips"]) + " of " + str(b["opp"])) if b else "not written"}</td><td>{escape(trend)}</td></tr>')

    tone_rows = []
    for s in now['tones']['slips'][:5]:
        wrote = 'no mark' if s['t'] == 0 else ('neutral' if s['t'] == 5 else 'tone ' + str(s['t']))
        tone_rows.append(f'<li>Needed tone {s["e"]}, wrote {wrote}: {s["n"]} {"time" if s["n"] == 1 else "times"}</li>')

    leeches = ''.join(f'<li><b>{escape(l["term"])}</b> {escape(l["meaning"])} <span class="m">({l["fails"]} misses in {l["reviews"]} answers)</span></li>' for l in a['leeches'][:10])
    new_words = ', '.join(escape(by_id[i]['term']) for i in now['new'][:40] if i in by_id)
    fc = a['forecast']
    forecast = _bars([f['due'] for f in fc], ['today' if i == 0 else '+' + str(i) + 'd' for i in range(len(fc))], '#b08a3e')
    act_days = [M.add_days(start, -days + i) for i in range(days * 2)]
    counts = {}
    for e in project['log']:
        counts[e['t']] = counts.get(e['t'], 0) + 1
    activity = _bars([counts.get(d, 0) for d in act_days], [' '.join(M.long_date(d).split()[:2])[:6] for d in act_days], '#7a2341')

    def fig(value, label):
        return f'<div class="fig"><b>{value}</b><span>{escape(label)}</span></div>'

    return f'''<!doctype html>
<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape(title)}</title>
<style>
body {{ margin: 0; font: 15px/1.5 system-ui, -apple-system, 'Segoe UI', sans-serif; color: #2a0d18; background: #f3eef1; }}
main {{ max-width: 860px; margin: 0 auto; padding: 32px 24px 48px; background: #fff; }}
h1 {{ font-size: 30px; margin: 0 0 4px; letter-spacing: -.01em; }}
h2 {{ font-size: 19px; margin: 28px 0 8px; border-bottom: 2px solid #e3b75b; padding-bottom: 4px; }}
.m {{ color: #6b4757; }}
.figs {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin: 18px 0; }}
.fig b {{ display: block; font-size: 28px; }}
.fig span {{ color: #6b4757; font-size: 13px; }}
table {{ border-collapse: collapse; width: 100%; }}
td, th {{ text-align: left; padding: 6px 8px; border-bottom: 1px solid #e6dbe2; }}
th {{ font-weight: 600; color: #6b4757; font-size: 13px; }}
.glyph {{ font-size: 24px; font-weight: 800; width: 40px; }}
.chart {{ width: 100%; height: auto; }}
.chart text {{ font-size: 11px; fill: #6b4757; }}
ul {{ padding-left: 20px; }}
@media print {{ body {{ background: #fff; }} main {{ padding: 0; }} }}
@media (max-width: 600px) {{ .figs {{ grid-template-columns: repeat(2, 1fr); }} }}
</style></head><body><main>
<h1>{escape(title)}</h1>
<p class="m">{M.long_date(start)} to {M.long_date(end)}, compared with the {days} days before. {len(project["cards"])} words in the deck.</p>
<div class="figs">
{fig(now["answers"], f'answers on {now["days"]} day{"" if now["days"] == 1 else "s"} (before: {before["answers"]})')}
{fig(_pct(now["right"], now["first"]), f'right first time (before: {_pct(before["right"], before["first"])})')}
{fig(len(now["new"]), f'new words (before: {len(before["new"])})')}
{fig(a["dueToday"], 'reviews due today')}
</div>
<h2>Accented letters</h2>
{('<table><tr><th></th><th>Mark</th><th>Slips this week</th><th>The week before</th><th>Trend</th></tr>' + ''.join(rows) + '</table>') if rows else '<p class="m">No Czech or Slovak written answers in these two weeks.</p>'}
<h2>Mandarin tones</h2>
{('<ul>' + ''.join(tone_rows) + '</ul>') if tone_rows else '<p class="m">No tone slips this week.</p>'}
<h2>Answers a day, last two weeks</h2>
{activity}
<h2>Reviews coming up, next 30 days</h2>
{forecast}
<h2>Stubborn words</h2>
{('<ul>' + leeches + '</ul>') if leeches else '<p class="m">None.</p>'}
<h2>New this week</h2>
<p>{new_words or '<span class="m">No new words.</span>'}</p>
<p class="m">Made by the Háček companion on {M.long_date(today)}.</p>
</main></body></html>
'''
