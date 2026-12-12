"""The whole-history report: one self-contained HTML page covering every tax
year in the files, each year's jobs, payslips and hours, the year position,
refund deadlines and the messages to send. Inline CSS only: the page makes no
requests, so it can be kept, printed or emailed as it is."""
from html import escape

from .dates import nice_date, tax_year_key, year_end, year_start
from .jscompat import S, js_round
from .money import money
from .outputs import verdict_word
from .rates import FREQ, NI_LETTER_NOTES, RATES
from .shifts import fmt_hours

CSS = """
:root { --page: #d2e5da; --ink: #17261f; --head: #1e4a3b; --match: #4b3f9e; --diff: #c32d3a; --ask: #7a4b00;
  --card: #ffffff; --soft: #eef6f1; --line: #bcd3c6; --muted: #4c5f55; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--page); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, "Noto Sans", sans-serif; }
main { max-width: 1060px; margin: 0 auto; padding: 32px 20px 64px; }
h1, h2, h3, h4 { color: var(--head); line-height: 1.2; margin: 0 0 8px; }
h1 { font-size: 2.1rem; letter-spacing: -0.01em; }
h2 { font-size: 1.55rem; margin-top: 40px; padding-bottom: 6px; border-bottom: 3px solid var(--head); }
h2 small, h3 small { font-weight: 400; color: var(--muted); font-size: 0.95rem; margin-left: 8px; }
h3 { font-size: 1.2rem; }
p { margin: 6px 0; }
.eyebrow { text-transform: uppercase; letter-spacing: 0.12em; font-size: 0.8rem; font-weight: 700; color: var(--head); }
.lede { font-size: 1.1rem; max-width: 46em; }
.tiles { display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px; margin: 20px 0 8px; }
.tile { background: var(--card); border-radius: 10px; padding: 12px 16px; }
.tile b { display: block; font-size: 1.5rem; color: var(--head); }
.tile.bad b { color: var(--diff); }
.tile.good b { color: var(--match); }
.card { background: var(--card); border-radius: 12px; padding: 18px 22px; margin: 16px 0; }
.meta { color: var(--muted); }
.wrap { overflow-x: auto; margin: 10px 0; }
table.slips { min-width: 620px; }
table.slips td:first-child { white-space: nowrap; }
table { border-collapse: collapse; width: 100%; font-size: 0.95rem; }
h4 { margin-top: 18px; }
th, td { padding: 6px 8px; border-bottom: 1px solid var(--line); text-align: left; vertical-align: top; }
th { color: var(--head); font-size: 0.85rem; text-transform: uppercase; letter-spacing: 0.04em; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
.ok, .close { color: var(--match); font-weight: 600; }
.differs, .missing { color: var(--diff); font-weight: 700; }
.ask { color: var(--ask); font-weight: 600; }
.info { color: var(--muted); }
.expected { display: block; font-size: 0.8rem; color: var(--diff); }
ul.findings { padding-left: 0; list-style: none; }
ul.findings li { padding: 8px 12px; margin: 6px 0; border-left: 5px solid var(--muted); background: var(--soft); }
ul.findings li.differs { border-color: var(--diff); color: var(--ink); font-weight: 400; }
ul.findings li.ok { border-color: var(--match); color: var(--ink); font-weight: 400; }
ul.findings li.ask { border-color: var(--ask); color: var(--ink); font-weight: 400; }
.refund { background: var(--soft); border-radius: 8px; padding: 10px 14px; margin-top: 12px; }
details { margin: 6px 0; border-top: 1px solid var(--line); padding-top: 6px; }
summary { cursor: pointer; color: var(--head); font-weight: 600; }
ol.working { margin: 6px 0 10px; }
ol.working li { margin: 4px 0; }
ol.working .steps { color: var(--muted); font-size: 0.92rem; }
pre { white-space: pre-wrap; background: var(--soft); border-radius: 8px; padding: 12px 14px; font-size: 0.92rem;
  font-family: ui-monospace, "SF Mono", Menlo, Consolas, monospace; }
footer { margin-top: 48px; color: var(--muted); font-size: 0.9rem; }
@media print { body { background: #fff; } .card, .tile { border: 1px solid var(--line); } details { display: block; } }
"""


def _e(text):
    return escape(S(text) if not isinstance(text, str) else text, quote=True)


def _v(verdict):
    return '<span class="' + _e(verdict or 'info') + '">' + _e(verdict_word(verdict)) + '</span>'


def refund_deadline(year_key):
    """HMRC accepts claims for overpaid tax up to four years after the end of the tax year."""
    return S(int(year_key[:4]) + 5) + '-04-05'


def _figure(line):
    """A money cell: what the payslip shows, and what was expected when they differ."""
    if not line:
        return '<td class="num"></td>'
    shown, expected = line.get('shown'), line.get('expected')
    cell = money(shown) if shown is not None else ('none' if expected else '')
    if line.get('verdict') in ('differs', 'missing') and expected is not None:
        cell = _e(cell) + '<span class="expected">' + _e(money(expected)) + ' expected</span>'
    else:
        cell = _e(cell)
    return '<td class="num">' + cell + '</td>'


def _slip_rows(slips, an):
    rows = []
    for s in slips:
        chk = an['slips'].get(s['id']) or {'lines': [], 'overall': 'info'}
        lines = {l['key']: l for l in chk['lines']}
        word = 'M' if chk.get('freq') == 'monthly' else 'W'
        period = word + S(chk['period']) if chk.get('period') else ''
        rows.append('<tr><td>' + _e(nice_date(s.get('payDate')) or 'No date') + '</td><td>' + _e(period) + '</td>'
                    + _figure(lines.get('pay')) + _figure(lines.get('tax')) + _figure(lines.get('ni'))
                    + _figure(lines.get('net')) + '<td>' + _v(chk['overall']) + '</td></tr>')
    head = ('<tr><th>Pay date</th><th>Period</th><th class="num">Gross</th><th class="num">Tax</th>'
            '<th class="num">NI</th><th class="num">Take-home</th><th>Result</th></tr>')
    return '<div class="wrap"><table class="slips">' + head + ''.join(rows) + '</table></div>'


def _working(slips, an):
    out = []
    for s in slips:
        chk = an['slips'].get(s['id'])
        if not chk:
            continue
        items = []
        for l in chk['lines']:
            figures = ''
            if l.get('shown') is not None or l.get('expected') is not None:
                figures = (' (payslip ' + (money(l['shown']) if l.get('shown') is not None else 'none') + ', expected '
                           + (money(l['expected']) if l.get('expected') is not None else 'not checked') + ')')
            steps = ''.join('<br>' + _e(x) for x in l.get('explain') or [])
            cause = '<br><b>Likely reason:</b> ' + _e(l['cause']) if l.get('cause') else ''
            items.append('<li><b>' + _e(l['label']) + '</b>' + _e(figures) + ': ' + _v(l['verdict'])
                         + '<span class="steps">' + steps + cause + '</span></li>')
        for n in chk.get('notes') or []:
            items.append('<li class="steps">' + _e(n) + '</li>')
        out.append('<details><summary>' + _e(nice_date(s.get('payDate')) or 'Payslip without a date') + ': '
                   + _e(verdict_word(chk['overall'])) + '</summary><ol class="working">' + ''.join(items) + '</ol></details>')
    return ''.join(out)


def _hours_table(rows):
    if not rows:
        return ''
    body = []
    for r in rows:
        owed = money(r['owed']) if r.get('owed') else (money(r['nmw']['short']) if r['nmw'] and r['nmw']['short'] else '')
        body.append('<tr><td>' + _e(nice_date(r['start'], year=False) + ' to ' + nice_date(r['end'])) + '</td><td class="num">'
                    + _e(fmt_hours(r['worked'])) + '</td><td class="num">' + _e(fmt_hours(r['paid'])) + '</td>'
                    + '<td class="num">' + _e(fmt_hours(r['gap']) if r['gap'] else '') + '</td><td class="num">' + _e(owed)
                    + '</td><td>' + _v(r['verdict']) + '<br><span class="info">' + _e(' '.join(r['explain'])) + '</span></td></tr>')
    return ('<h4>Hours worked and paid</h4><div class="wrap"><table><tr><th>Pay period</th><th class="num">Worked</th>'
            '<th class="num">Paid</th><th class="num">Short</th><th class="num">Owed</th><th>Result</th></tr>' + ''.join(body)
            + '</table></div>')


def _position(ys, as_of):
    t = ys['totals']
    rows = [('Taxable pay so far', money(t['taxable'])), ('Tax taken so far', money(t['tax'])),
            ('Tax due on that pay', money(ys['liabilityNow'])),
            ('Taxable pay for the whole year, if pay carries on at the recent rate', money(t['projTaxable'])),
            ('Tax that would be taken', money(t['projTax'])), ('Tax due on that', money(ys['liabilityYear'])),
            ('National Insurance taken', money(t['ni'])), ('Student loan taken', money(t['sl']))]
    table = ('<div class="wrap"><table>' + ''.join('<tr><td>' + _e(a) + '</td><td class="num">' + _e(b) + '</td></tr>'
                                                   for a, b in rows) + '</table></div>')
    findings = ''.join('<li class="' + _e(f['verdict']) + '">' + _e(f['text']) + '</li>' for f in ys['findings'])
    split = ''
    if ys['split']:
        split = ('<p><b>Suggested codes:</b> ' + _e(', '.join(s['name'] + ' ' + s['code'] + ' (about '
                                                                 + money(s['allowance'], whole=True) + ' of allowance)'
                                                                 for s in ys['split'])) + '.</p>')
    end, deadline = year_end(ys['yearKey']), refund_deadline(ys['yearKey'])
    if as_of > deadline:
        refund = ('The time to claim back overpaid tax for ' + ys['label'] + ' ended on ' + nice_date(deadline, long=True)
                  + '.')
    elif as_of > end:
        refund = ('Refund claims: HMRC accepts claims for tax overpaid in ' + ys['label'] + ' until '
                  + nice_date(deadline, long=True) + ', four years after the year ended.')
        if ys['overNow'] > 0:
            refund += (' Tax taken was ' + money(ys['overNow']) + ' more than the tax due on the pay shown here; if HMRC'
                       ' has not already refunded it, claim it before then.')
    else:
        refund = ('Refund claims: once this year ends on ' + nice_date(end, long=True) + ', HMRC accepts claims for tax'
                  ' overpaid in it until ' + nice_date(deadline, long=True) + ', four years later.')
    return ('<div class="card"><h3>The year position</h3>' + table + '<ul class="findings">' + findings + '</ul>' + split
            + '<p class="refund">' + _e(refund) + '</p></div>')


def _job_meta(job):
    parts = [FREQ.get(job.get('freq'), {}).get('label', S(job.get('freq'))).capitalize(), 'code ' + S(job.get('code')),
             'NI letter ' + S(job.get('niLetter'))]
    if job.get('rate'):
        parts.append(money(job['rate']) + ' an hour')
    return ', '.join(parts)


def _letter_note(job):
    note = NI_LETTER_NOTES.get(job.get('niLetter'))
    return ('<p class="meta">NI letter ' + _e(job['niLetter']) + ' is for ' + _e(note) + '.</p>') if note else ''


def _year_section(an, yk, ys):
    out = ['<section id="year-' + _e(yk) + '"><h2>Tax year ' + _e(RATES[yk]['label']) + '<small>'
           + _e(nice_date(year_start(yk)) + ' to ' + nice_date(year_end(yk))) + '</small></h2>']
    out.append(_position(ys, an['asOf']))
    for jr in an['jobs']:
        slips = [s for s in jr['slips'] if s.get('payDate') and tax_year_key(s['payDate']) == yk]
        if not slips:
            continue
        rows = [r for r in jr['hours']['rows'] if r.get('payDate') and tax_year_key(r['payDate']) == yk]
        out.append('<div class="card"><h3>' + _e(jr['job']['name']) + '<small>' + _e(_job_meta(jr['job'])) + '</small></h3>'
                   + _letter_note(jr['job']) + _slip_rows(slips, an) + _working(slips, an) + _hours_table(rows) + '</div>')
    return ''.join(out) + '</section>'


def _unchecked(an):
    slips = [s for jr in an['jobs'] for s in jr['slips'] if not s.get('payDate') or tax_year_key(s['payDate']) not in RATES]
    if not slips:
        return ''
    items = []
    for s in slips:
        chk = an['slips'].get(s['id']) or {'lines': []}
        why = ' '.join(' '.join(l.get('explain') or []) for l in chk['lines'][:1])
        items.append('<li>' + _e((s.get('employer') or 'Unknown employer') + ', ' + (nice_date(s.get('payDate')) or 'no pay date')
                                 + ': ' + why) + '</li>')
    return '<section><h2>Payslips not checked</h2><div class="card"><ul>' + ''.join(items) + '</ul></div></section>'


def _holidays(an):
    rows = ''.join('<li><b>' + _e(jr['job']['name']) + ':</b> ' + _v(jr['hours']['holiday']['verdict']) + ' '
                   + _e(' '.join(jr['hours']['holiday']['explain'])) + '</li>' for jr in an['jobs'] if jr['slips'])
    return '<div class="card"><h3>Holiday</h3><ul>' + rows + '</ul></div>' if rows else ''


def _actions(an):
    if not an['actions']:
        return ('<section id="messages"><h2>What to do</h2><div class="card"><p>Nothing to raise: every payslip, hour'
                ' and tax figure checked out.</p></div></section>')
    out = ['<section id="messages"><h2>What to do</h2>']
    for a in an['actions']:
        owed = ' <small>' + _e(money(a['owed']) + (' owed to you' if a['who'] != 'hmrc' else ' too much tax by 5 April'))
        owed = owed + '</small>' if a.get('owed') else ''
        items = ''.join('<li' + (' class="info"' if it.get('optional') else '') + '>' + _e(it['text'])
                        + (' (optional)' if it.get('optional') else '') + '</li>' for it in a['items'])
        msg = ''
        if a.get('message'):
            msg = ('<p><b>Message to send</b> (subject: ' + _e(a['message']['subject']) + ')</p><pre>'
                   + _e(a['message']['body']) + '</pre>')
        out.append('<div class="card"><h3>' + _e(a['title']) + owed + '</h3><ul>' + items + '</ul>' + msg + '</div>')
    return ''.join(out) + '</section>'


def _files(reports):
    if not reports:
        return ''
    rows = []
    for r in reports:
        probs = '<br>'.join(_e(('Row ' + S(p['row']) + ': ' if p.get('row') else '') + p['reason']) for p in r.get('problems') or [])
        probs += ''.join('<br>' + _e(w) for w in r.get('warnings') or [])
        rows.append('<tr><td>' + _e(r['name']) + '</td><td>' + _e(r['kind']) + '</td><td class="num">' + _e(S(r.get('added') or 0))
                    + '</td><td>' + probs + '</td></tr>')
    return ('<section id="files"><h2>Files read</h2><div class="card"><div class="wrap"><table><tr><th>File</th>'
            '<th>Read as</th><th class="num">Added</th><th>Not used, or worth checking</th></tr>' + ''.join(rows)
            + '</table></div></div></section>')


def _tiles(an):
    counts = an['counts']
    unpaid_h, unpaid_m = 0, 0
    for jr in an['jobs']:
        for r in jr['hours']['rows']:
            if r['gap'] and r['gap'] > 0 and r['verdict'] == 'differs':
                unpaid_h += r['gap']
                unpaid_m += r['owed'] or 0
            if r['nmw'] and r['nmw']['short']:
                unpaid_m += r['nmw']['short']
    ys = an['years'].get(an['currentYear'])
    tax = 'No payslips in a supported year'
    tax_class = ''
    if ys:
        over = ys['overYear']
        tax = (money(over) + ' too much' if over > 2000 else money(-over) + ' too little' if over < -2000 else 'About right')
        tax_class = ' bad' if abs(over) > 2000 else ' good'
    tiles = [('good', S(counts['ok']), 'payslips that check out'),
             ('bad' if counts['problems'] else 'good', S(counts['problems']), 'payslips with a difference'),
             ('', S(counts['asks']), 'payslips with a question to ask'),
             ('bad' if unpaid_m else 'good', fmt_hours(js_round(unpaid_h * 100) / 100) if unpaid_h else money(unpaid_m),
              ('hours unpaid, about ' + money(unpaid_m)) if unpaid_h else 'owed for hours or minimum wage'),
             (tax_class.strip(), tax, 'tax by 5 April, at this rate')]
    return '<div class="tiles">' + ''.join('<div class="tile ' + c + '"><b>' + _e(big) + '</b>' + _e(small) + '</div>'
                                         for c, big, small in tiles) + '</div>'


def render(project, an, reports=None):
    """The report as a complete HTML document (a string)."""
    person = project.get('person') or {}
    who = person.get('name') or 'your payslips'
    years = sorted(an['years'], reverse=True)
    first = min((s['payDate'] for s in project['payslips'] if s.get('payDate')), default=None)
    span = (' from ' + nice_date(first) + ' to ' + nice_date(max(s['payDate'] for s in project['payslips']
                                                               if s.get('payDate')))) if first else ''
    lede = (S(len(project['payslips'])) + ' payslip' + ('' if len(project['payslips']) == 1 else 's') + span + ', from '
            + S(len(project['jobs'])) + ' job' + ('' if len(project['jobs']) == 1 else 's') + ', with '
            + S(len(project['shifts'])) + ' shift' + ('' if len(project['shifts']) == 1 else 's')
            + ', checked against HMRC\'s rules for each tax year. Figures as of ' + nice_date(an['asOf'], long=True) + '.')
    body = ['<header><p class="eyebrow">Paid right: the whole history</p><h1>' + _e('Payslip check for ' + who) + '</h1>'
            '<p class="lede">' + _e(lede) + '</p>' + _tiles(an) + '</header>']
    body += [_year_section(an, yk, an['years'][yk]) for yk in years]
    body.append(_unchecked(an))
    body.append(_holidays(an))
    body.append(_actions(an))
    body.append(_files(reports or []))
    body.append('<footer><p>Made by the Paid right companion on this computer: nothing was sent anywhere. Tax follows'
                ' HMRC\'s PAYE tax table routines, with the rates for ' + _e(', '.join(RATES[k]['label'] for k in RATES))
                + '. Keep this page with your payslips and P60s.</p></footer>')
    return ('<!doctype html>\n<html lang="en-GB">\n<head>\n<meta charset="utf-8">\n'
            '<meta name="viewport" content="width=device-width, initial-scale=1">\n<title>' + _e('Paid right: ' + who)
            + '</title>\n<style>' + CSS + '</style>\n</head>\n<body>\n<main>\n' + '\n'.join(b for b in body if b)
            + '\n</main>\n</body>\n</html>\n')
