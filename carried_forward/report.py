"""A printable check report as one self-contained HTML page: for every account
and statement, the period, the opening and closing balances, how each
statement joins the next (gaps and balances that do not carry over), the
totals checks, the notes, and every row with its check mark. Plain HTML and
CSS, no scripts and nothing loaded from elsewhere, so it opens and prints
anywhere and can be kept with the accounts.
"""

import datetime
import html

from .check import nice_date
from .export import verdict_words
from .jscompat import clean_text
from .values import money

KIND_WORDS = {'current': 'current account', 'savings': 'savings account', 'card': 'credit card'}
VERDICT_CLASS = {'agrees': 'good', 'fixed': 'good', 'mismatch': 'bad', 'incomplete': 'warn', 'unchecked': 'warn',
                 'problem': 'bad'}
MARKS = {
    'ok': ('\u2713', 'agrees with the balance', 'good'),
    'fixed': ('\u2713', 'sign corrected by the balance', 'good'),
    'mismatch': ('\u2717', 'disagrees with the balance', 'bad'),
}

CSS = """
:root { --ink: #16191d; --muted: #59616b; --line: #d5d9de; --good: #1f6b3a; --bad: #a3261e; --warn: #8a5a00;
  --band: #f3f5f7; }
* { box-sizing: border-box; }
body { margin: 0; background: #fff; color: var(--ink); font: 14px/1.45 -apple-system, "Segoe UI", Roboto,
  "Helvetica Neue", Arial, sans-serif; }
main { max-width: 1060px; margin: 0 auto; padding: 32px 24px 64px; }
h1 { font-size: 30px; line-height: 1.15; margin: 0 0 6px; letter-spacing: -0.01em; }
h2 { font-size: 21px; margin: 40px 0 4px; padding-top: 18px; border-top: 3px solid var(--ink); }
h3 { font-size: 16px; margin: 28px 0 6px; overflow-wrap: anywhere; }
p { margin: 4px 0 10px; }
.muted { color: var(--muted); }
.figures { display: flex; flex-wrap: wrap; gap: 8px 28px; margin: 18px 0 6px; padding: 0; list-style: none; }
.figures li b { display: block; font-size: 22px; font-variant-numeric: tabular-nums; }
.verdict { display: inline-block; font-weight: 700; padding: 1px 8px; border-radius: 3px; border: 1px solid; }
.good { color: var(--good); }
.bad { color: var(--bad); }
.warn { color: var(--warn); }
table { border-collapse: collapse; width: 100%; margin: 8px 0 14px; }
th, td { text-align: left; padding: 4px 8px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: 12px; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); font-weight: 600; }
td.n, th.n { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
td.d { white-space: nowrap; }
tr.dup td { color: var(--muted); }
.mark { font-weight: 700; white-space: nowrap; }
.why { display: block; font-size: 12px; color: var(--muted); }
dl.facts { display: grid; grid-template-columns: max-content 1fr; gap: 2px 16px; margin: 6px 0 10px; }
dl.facts dt { color: var(--muted); }
dl.facts dd { margin: 0; font-variant-numeric: tabular-nums; }
ul.notes { margin: 6px 0 12px; padding-left: 20px; }
.box { background: var(--band); padding: 10px 14px; margin: 10px 0; }
footer { margin-top: 48px; padding-top: 12px; border-top: 1px solid var(--line); color: var(--muted); font-size: 12px; }
@media print {
  main { max-width: none; padding: 0; }
  body { font-size: 11px; }
  h2 { break-before: page; }
  h2.first { break-before: avoid; }
  tr, .box, dl.facts { break-inside: avoid; }
  thead { display: table-header-group; }
}
"""


def _e(s):
    return html.escape(clean_text('' if s is None else s), quote=True)


def _money(p):
    return '' if p is None else money(p)


def _bal(p, card):
    """A balance as a person reads it: overdrawn current accounts with D, and
    card balances as what is owed."""
    if p is None:
        return ''
    if card:
        return money(p) + ' in credit' if p > 0 else money(-p)
    return money(abs(p)) + (' D' if p < 0 else '')


def _plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def _long_date(iso):
    return nice_date(iso) if iso else ''


def _period(p):
    if not p:
        return 'no dates found'
    if p.get('start') and p.get('end'):
        return _long_date(p['start']) + ' to ' + _long_date(p['end'])
    return 'up to ' + _long_date(p.get('end'))


def _stretch(gap):
    """A stretch of days in words: one date, or the first to the last."""
    if gap['start'] == gap['end']:
        return _long_date(gap['start'])
    return _long_date(gap['start']) + ' to ' + _long_date(gap['end'])


def joins_up(st, book):
    """Whether a download with no running balance of its own joined an account
    whose statements all join up (each closing balance is the next opening),
    so it counts as agreeing."""
    if not st.get('source') or st['verdict'] != 'unchecked':
        return False
    acc = next((a for a in book['accounts'] if any(s is st for s in a['statements'])), None)
    if acc is None or all(s.get('source') for s in acc['statements']):
        return False
    return bool(acc['chain']) and all(l.get('ok') is True for l in acc['chain'])


def build_report(book, made=None, sources=None):
    """The report as HTML text. made is the date shown (today if not given);
    sources lists the paths that were read."""
    made = made or datetime.date.today()
    c = book['counts']
    out = ['<!doctype html>', '<html lang="en-GB">', '<head>', '<meta charset="utf-8">',
           '<meta name="viewport" content="width=device-width, initial-scale=1">',
           '<title>Statement check report</title>', '<style>' + CSS + '</style>', '</head>', '<body>', '<main>']
    out.append('<h1>Statement check report</h1>')
    out.append('<p class="muted">Made on %d %s %d by Carried forward. Every statement was read on this computer and '
               'checked against the balances and totals the bank printed.</p>'
               % (made.day, made.strftime('%B'), made.year))
    problems = book['problems']
    total_files = len(book['statements']) + len(problems)
    out.append('<ul class="figures">')
    for label, value, cls in [
        ('statements read', '%d of %d' % (len(book['statements']), total_files), ''),
        ('rows', str(c['rows']), ''),
        ('agree with the balance', str(c['ok']), 'good'),
        ('signs corrected', str(c['fixed']), 'good' if c['fixed'] else ''),
        ('rows disagree', str(c['bad']), 'bad' if c['bad'] else ''),
        ('statements to look at', str(c['statementsToLook']), 'bad' if c['statementsToLook'] else ''),
        ('not checked', str(c['unchecked']), 'warn' if c['unchecked'] else ''),
        ('duplicates left out', str(c['dups']), ''),
    ]:
        out.append('<li><b class="%s">%s</b>%s</li>' % (cls, _e(value), _e(label)))
    out.append('</ul>')
    worry = [st for st in book['statements'] if st['verdict'] not in ('agrees', 'fixed') and not joins_up(st, book)]
    breaks = book['breaks']
    gaps = book['gaps']
    if not worry and not problems and not breaks:
        out.append('<p class="box good"><b>Everything agrees.</b> Every statement balances, and each one carries on '
                   'from the one before.</p>')
    else:
        bits = []
        if worry:
            bits.append(_plural(len(worry), 'statement') + (' needs' if len(worry) == 1 else ' need') + ' a look')
        if breaks:
            bits.append(_plural(len(breaks), 'balance') + ' did not carry over between statements')
        if problems:
            bits.append(_plural(len(problems), 'file') + ' could not be read')
        out.append('<p class="box bad"><b>Not everything agrees:</b> ' + _e('; '.join(bits)) + '. Details below.</p>')
    if gaps:
        out.append('<p class="box warn"><b>Missing months:</b> ' + _e(_plural(len(gaps), 'gap'))
                   + ' between statements, listed under each account.</p>')

    for ai, a in enumerate(book['accounts']):
        card = a['kind'] == 'card'
        title = (a['issuer'] or 'Account') + (' ' + a['label'] if a['label'] else '')
        out.append('<h2%s>%s <span class="muted">%s</span></h2>' % (' class="first"' if ai == 0 else '', _e(title),
                                                                    _e(KIND_WORDS.get(a['kind'], 'account'))))
        n_rows = len([r for r in a['rows'] if not r.get('dup')])
        out.append('<p class="muted">%s, %s, %s.</p>' % (
            _e(_long_date(a['start']) + ' to ' + _long_date(a['end']) if a['start'] and a['end'] else 'dates unknown'),
            _e(_plural(len(a['statements']), 'statement')), _e(_plural(n_rows, 'row'))))
        if a['chain']:
            out.append('<table><thead><tr><th>From</th><th>To</th><th class="n">Closing</th><th class="n">Next opening'
                       '</th><th>Carries over</th></tr></thead><tbody>')
            for link in a['chain']:
                if link.get('ok') is None:
                    result = '<span class="warn">not known</span>'
                elif link['ok']:
                    result = '<span class="good">\u2713 yes</span>'
                else:
                    result = '<span class="bad">\u2717 differs by %s</span>' % _e(money(abs(link['diff'])))
                extra = ''
                if link.get('gap') and link.get('quiet'):
                    extra = ('<span class="why">No statement for %s, but the balance carries straight across, so '
                             'nothing moved then.</span>' % _e(_stretch(link['gap'])))
                elif link.get('gap'):
                    extra = '<span class="why warn">No statement for %s (%s).</span>' % (
                        _e(_stretch(link['gap'])), _e(_plural(link['gapDays'], 'day')))
                elif link.get('overlapDays'):
                    extra = '<span class="why">The two overlap by %s; payments on both are kept once.</span>' % _e(
                        _plural(link['overlapDays'], 'day'))
                out.append('<tr><td>%s</td><td>%s</td><td class="n">%s</td><td class="n">%s</td><td>%s%s</td></tr>' % (
                    _e(link['fromName']), _e(link['toName']), _e(_bal(link.get('closing'), card)),
                    _e(_bal(link.get('opening'), card)), result, extra))
            out.append('</tbody></table>')
        for st in a['statements']:
            out.extend(_statement(st, card))
    if problems:
        out.append('<h2>Files that could not be read</h2>')
        out.append('<table><thead><tr><th>File</th><th>Why</th></tr></thead><tbody>')
        for p in problems:
            out.append('<tr><td>%s</td><td>%s</td></tr>' % (_e(p['fileName']), _e(p['message'])))
        out.append('</tbody></table>')
    out.append('<footer>Balances on a current account are shown as the bank prints them, with D for overdrawn. Card '
               'balances are what is owed. A row marked \u2713 agrees with the balance printed beside it or below it; '
               '\u2717 means the balance does not move by that row\u2019s amount; rows with no balance near them are '
               'checked against the statement\u2019s totals instead.')
    if sources:
        out.append('<br>Read from: ' + _e(', '.join(sources)) + '.')
    out.append('</footer>')
    out.append('</main>')
    out.append('</body>')
    out.append('</html>')
    return '\n'.join(out) + '\n'


def _statement(st, card):
    out = []
    cls = VERDICT_CLASS.get(st['verdict'], '')
    out.append('<h3>%s</h3>' % _e(st['fileName']))
    out.append('<p><span class="verdict %s">%s</span></p>' % (cls, _e(verdict_words(st))))
    out.append('<dl class="facts">')
    out.append('<dt>Period</dt><dd>%s</dd>' % _e(_period(st.get('period'))))
    out.append('<dt>Opening balance</dt><dd>%s</dd>' % _e(_bal(st.get('opening'), card) or 'not printed'))
    out.append('<dt>Closing balance</dt><dd>%s</dd>' % _e(_bal(st.get('closing'), card) or 'not known'))
    checks = st.get('checks') or {}
    out.append('<dt>Rows</dt><dd>%s; %d checked against a balance</dd>' % (
        _e(_plural(len(st['rows']), 'row')), checks.get('ok', 0) + checks.get('fixed', 0)))
    out.append('</dl>')
    if checks.get('totals'):
        out.append('<table><thead><tr><th>Total</th><th class="n">The statement says</th><th class="n">The rows add up '
                   'to</th><th>Result</th></tr></thead><tbody>')
        for t in checks['totals']:
            if t['key'] == 'closing':
                printed, worked = _bal(t['printed'], card), _bal(t['worked'], card)
            else:
                printed, worked = _money(t['printed']), _money(t['worked'])
            res = '<span class="good">\u2713 agrees</span>' if t['ok'] else \
                '<span class="bad">\u2717 differs by %s</span>' % _e(money(abs(t['printed'] - t['worked'])))
            out.append('<tr><td>%s</td><td class="n">%s</td><td class="n">%s</td><td>%s</td></tr>' % (
                _e(t['label']), _e(printed), _e(worked), res))
        out.append('</tbody></table>')
    missing = checks.get('missing')
    if missing:
        bits = []
        if missing.get('in'):
            bits.append(money(missing['in']) + ' paid in')
        if missing.get('out'):
            bits.append(money(missing['out']) + ' paid out')
        if bits:
            out.append('<p class="warn">Missing from this file: ' + _e(' and '.join(bits)) + '.</p>')
    mism = checks.get('mismatches') or []
    if mism:
        out.append('<ul class="notes bad">' + ''.join(
            '<li>%s</li>' % _e(m['text']) if m.get('rows') == [] else
            '<li>Page %s: %s</li>' % (_e(str(m['page'])), _e(m['text'])) for m in mism) + '</ul>')
    if st.get('notes'):
        out.append('<ul class="notes muted">' + ''.join('<li>%s</li>' % _e(n) for n in st['notes']) + '</ul>')
    out.append('<table><thead><tr><th>Date</th><th>Type</th><th>Details</th><th class="n">Money out</th>'
               '<th class="n">Money in</th><th class="n">Balance</th><th>Check</th></tr></thead><tbody>')
    # checked together against the statement's totals, which may not add up;
    # a card download with no totals printed has nothing to differ from
    totals_differ = bool(mism) or any(not t['ok'] for t in checks.get('totals') or [])
    for r in st['rows']:
        status = r['check'].get('status')
        sym, words, mcls = MARKS.get(status, ('\u2013', 'not checked', 'warn'))
        if r['check'].get('how') == 'totals':
            if status == 'ok':
                words = 'agrees with the statement totals'
            elif totals_differ:
                words = 'the statement totals differ'
        why = r['check'].get('note') or ''
        if r.get('dup'):
            why = (why + ' ' if why else '') + 'Also on ' + (r.get('dupOf') or 'another statement') + \
                '; left out of the exports.'
        v = r['value']
        out.append('<tr%s><td class="d">%s</td><td>%s</td><td>%s</td><td class="n">%s</td><td class="n">%s</td>'
                   '<td class="n">%s</td><td><span class="mark %s">%s %s</span>%s</td></tr>' % (
                       ' class="dup"' if r.get('dup') else '', _e(_long_date(r['date'])), _e(r['type']), _e(r['desc']),
                       _e(money(-v) if v < 0 else ''), _e(money(v) if v > 0 else ''), _e(_bal(r['balance'], card)),
                       mcls, sym, _e(words), ('<span class="why">%s</span>' % _e(why)) if why else ''))
    out.append('</tbody></table>')
    return out
