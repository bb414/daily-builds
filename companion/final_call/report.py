"""Views shared by the command line and the printable HTML report.

board_rows() mirrors the Departures board in the browser app (src/ui.js), text_table()
lays rows out for a terminal, and html_report() writes a standalone page for a careers
adviser: no JavaScript, no outside requests, inline CSS only.
"""

import html
import re
import textwrap
from typing import Dict, List, Optional

from . import model as M

LEVEL_WORDS = {'meets': 'Meets', 'short': 'Short', 'check': 'Check', 'info': 'Note'}


def out(s) -> str:
    """A model string made ready for printing or writing (real characters, not UTF-16 halves)."""
    return M.from_js(M.jstr(s)) if s is not None else ''


def no_year(day: str) -> str:
    return re.sub(r' \d{4}$', '', day)


def zone_city(tz: str) -> str:
    z = M.zone_info(tz)
    m = re.search(r'\(([^)]+)\)', z['label']) if z else None
    return m.group(1) if m else (z['label'] if z else tz)


def zone_label(tz: str) -> str:
    return (M.zone_info(tz) or {}).get('label') or tz


def programme_name(p: dict) -> str:
    """University and programme title, leaving out whichever is blank (a repaired plan may have no university)."""
    return ', '.join(x for x in (M.jstr(p.get('institution') or ''), M.jstr(p.get('title') or '')) if x)


def sorted_items(a: dict) -> List[dict]:
    """Open programmes with a date first (soonest first), then open ones without, then the rest."""
    def rank(it):
        return 0 if it['status']['open'] and it['bindingMs'] else 1 if it['status']['open'] else 2
    return sorted(a['items'], key=lambda it: (rank(it), it['bindingMs'] or 9e15))


def board_clock(project: dict, a: dict) -> str:
    l = a['asOfLocal']
    return '%s, %s %s %s%s' % (zone_city(a['zone']), M.fmt_day(l), M.fmt_time(l), l['abbr'], ' (fixed date)' if project.get('asOf') else '')


def board_rows(a: dict) -> List[Dict[str, str]]:
    """One row per programme: closes (your time), their time, left, programme, why, next step."""
    rows = []
    for it in sorted_items(a):
        p, b, st = it['p'], it['bindingMs'], it['status']
        closed = it['deadline']['closed'] or (b and b < a['asOfMs'])
        yours, theirs = 'No date', ''
        if b:
            bz = it.get('bindingZone') or p['zone']  # the binding date's own zone, as the browser's board shows it
            w, t = M.utc_to_local(a['zone'], b), M.utc_to_local(bz, b)
            yours = no_year(M.fmt_day(w)) + ' ' + M.fmt_time(w) + ' ' + w['abbr']
            if M.offset_at(bz, b) != M.offset_at(a['zone'], b):
                same_day = (w['y'], w['m'], w['d']) == (t['y'], t['m'], t['d'])
                theirs = ('' if same_day else no_year(M.fmt_day(t)) + ' ') + M.fmt_time(t) + ' ' + t['abbr']
            else:
                theirs = 'same as yours'
        if not st['open']:
            left = st['label']
        elif closed:
            left = 'Closed'
        elif b:
            left = M.fmt_left(it['leftMs'])
        else:
            left = 'Add a date' if it['deadline']['kind'] == 'none' else M.jstr(it['deadline']['kind'])
        short = it['deadline']['short']
        why = short[:1].upper() + short[1:] if short else M.jstr(it['deadline']['reason'])
        nx = it['next']
        if not st['open']:
            nxt = 'Reply to the offer' if p.get('status') == 'offer' else 'Nothing to do'
        elif nx:
            nxt = nx['title'] + (', overdue since ' if nx['overdue'] else ', by ') + no_year(M.fmt_day(M.tt_local(nx['day'])))
        else:
            nxt = 'Add the deadline'
        rows.append({'id': p['id'], 'closes': out(yours), 'theirs': out(theirs), 'left': out(left), 'programme': out(programme_name(p)),
                     'why': out(why), 'next': out(nxt), 'closed': bool(closed or not st['open'])})
    return rows


BOARD_COLUMNS = [('closes', 'Closes (your time)'), ('theirs', 'Their time'), ('left', 'Left'), ('programme', 'Programme'), ('why', 'Why this date'), ('next', 'Next step')]


def text_table(headers: List[str], rows: List[List[str]], width: int = 120, wrap_from: int = 3) -> str:
    """An aligned plain-text table; columns from wrap_from onwards wrap to fit the width."""
    gap = 2
    natural = [max([len(h)] + [len(r[i]) for r in rows]) for i, h in enumerate(headers)]
    widths = natural[:]
    room = width - sum(natural[:wrap_from]) - gap * (len(headers) - 1)
    wrapped = natural[wrap_from:]
    if wrapped and sum(wrapped) > room:
        share = max(room, 16 * len(wrapped))
        total = sum(wrapped)
        for i in range(wrap_from, len(headers)):
            widths[i] = max(16, min(natural[i], share * natural[i] // total))
    lines = []

    def emit(cells):
        parts = [textwrap.wrap(c, widths[i], break_long_words=True) or [''] for i, c in enumerate(cells)]
        for k in range(max(len(x) for x in parts)):
            lines.append((' ' * gap).join((x[k] if k < len(x) else '').ljust(widths[i]) for i, x in enumerate(parts)).rstrip())
    emit([h.upper() for h in headers])
    for r in rows:
        emit(r)
    return '\n'.join(lines)


def board_text(project: dict, a: dict, width: int = 120) -> str:
    rows = board_rows(a)
    head = 'DEPARTURES   ' + out(board_clock(project, a))
    if not rows:
        return head + '\n\nNo departures yet: run extract on a folder of saved programme pages first.\n'
    table = text_table([h for _, h in BOARD_COLUMNS], [[r[k] for k, _ in BOARD_COLUMNS] for r in rows], width)
    s = a['summary']
    foot = [M.jstr(s['open']) + ' still to send' + (', ' + M.jstr(s['submitted']) + ' sent' if s['submitted'] else '') + '.']
    if s['first']:
        foot.append('The first closes in ' + M.fmt_left(s['first']['leftMs']) + '.')
    foot.append((M.jstr(s['tasksThisWeek']) + ' to do this week' if s['tasksThisWeek'] else 'Nothing due this week') + (', ' + M.jstr(s['overdue']) + ' overdue.' if s['overdue'] else '.'))
    if s['crunchWeeks']:
        foot.append(M.jstr(s['crunchWeeks']) + ' crunch week' + ('' if s['crunchWeeks'] == 1 else 's') + ' ahead.')
    return head + '\n\n' + table + '\n\n' + out(' '.join(foot)) + '\n'


# ------------------------------------------------------------------ arrivals: after you apply
_SI_GENERIC = M.jre(r'^(?:university|universit\u00e4t|institute|school|college|the|of|graduate|applied|sciences?|technology|for|and|at)$', 'i')
_SI_BRACKETS = M.jre(r'\s*\([^)]*\)')
_SI_SPLIT = M.jre(r'[\s,]+')


def short_inst(p: dict) -> str:
    """A programme's short name, as shortInst() in src/ui.js gives it: the first word that is not generic,
    and when that word is short the next one too ('Strathlinn', 'Lough Carrig', 'Kowhai Coast')."""
    full = p.get('institution') if M.truthy(p.get('institution')) else p.get('title')
    t = [w for w in _SI_SPLIT.split(M.sub(_SI_BRACKETS, M.jstr(full), '')) if w]
    i = 0
    while i < len(t) and M.test(_SI_GENERIC, t[i]):
        i += 1
    if i >= len(t):
        return out(full)
    # a short first word keeps the word right after it: "Lough Carrig", "Kowhai Coast"
    if len(t[i]) <= 6 and i + 1 < len(t) and not M.test(_SI_GENERIC, t[i + 1]) and len(t[i] + ' ' + t[i + 1]) <= 18:
        return out(t[i] + ' ' + t[i + 1])
    return out(t[i])


def _expected_ms(a: dict, ar: dict):
    if ar['replyByMs']:
        return ar['replyByMs']
    if ar['expected']:
        l = M.tt_local(ar['expected']['day'])
        return M.local_to_utc(a['zone'], l['y'], l['m'], l['d'], 12, 0)
    return 9e15


def arrivals_rows(a: dict) -> List[Dict[str, str]]:
    """One row per application already sent: when to hear or reply by, status, programme and what it says."""
    rows = []
    for it in sorted([it for it in a['items'] if it.get('arrival')], key=lambda it: _expected_ms(a, it['arrival'])):
        p, ar, status = it['p'], it['arrival'], it['p'].get('status')
        if status == 'offer':
            if ar['replyByMs']:
                left = ar['replyByMs'] - a['asOfMs']
                when = 'Reply by ' + no_year(M.fmt_day(M.utc_to_local(a['zone'], ar['replyByMs']))) + (' (%s left)' % M.fmt_left(left) if left > 0 else ' (passed)')
            else:
                when = 'Reply-by date not noted'
            what = ('Conditional on %s (%s)' % (M.jstr(ar['conditions']), ar['conditionsState']) if ar['conditions'] else 'Unconditional, or conditions not noted')
            if ar['net']:
                what += '; you would pay %s in tuition' % M.fmt_money(ar['net']['amount'], ar['net']['currency'])
        elif status in ('submitted', 'interview'):
            ex = ar['expected']
            when = 'Hear by %s (%s)' % (no_year(M.fmt_day(M.tt_local(ex['day']))), 'assumed %s weeks' % M.jstr(ex['weeks']) if ex['basis'] == 'assumed' else 'from the page') if ex else 'Sent date not noted'
            if ar['chase']:
                what = 'No news two weeks after it was due: ask for an update'
            else:
                what = 'Sent' + (' ' + no_year(M.fmt_day(M.tt_local(ar['submittedOn']))) if ar['submittedOn'] else '') + ('; interview stage' if status == 'interview' else '; waiting')
        else:
            when = it['status']['label']
            what = 'Your place' + (': deposit ' + M.fmt_money(ar['deposit']['amount'], ar['deposit']['currency']) if ar['deposit'] else '') if status == 'accepted' else ''
        rows.append({'when': out(when), 'status': it['status']['label'], 'programme': out(programme_name(p)), 'what': out(what)})
    return rows


OFFER_ROWS = [
    ('Tuition (your fee status)', lambda a, ar: M.fmt_money(ar['tuition']['amount'], ar['tuition']['currency']) if ar['tuition'] else 'Not known'),
    ('Scholarship', lambda a, ar: M.fmt_money(ar['scholarship']['amount'], ar['scholarship']['currency']) if ar['scholarship'] else 'None yet'),
    ('You would pay', lambda a, ar: M.fmt_money(ar['net']['amount'], ar['net']['currency']) + (' (scholarship in another currency, not taken off)' if ar['net']['mixed'] else '') if ar['net'] else 'Not known'),
    ('Deposit', lambda a, ar: M.fmt_money(ar['deposit']['amount'], ar['deposit']['currency']) + (' by ' + no_year(M.fmt_day(M.utc_to_local(a['zone'], ar['depositByMs']))) if ar['depositByMs'] else '') if ar['deposit'] else 'None found'),
    ('Reply by', lambda a, ar: M.fmt_day(M.utc_to_local(a['zone'], ar['replyByMs'])) if ar['replyByMs'] else 'Not noted'),
    ('Conditions', lambda a, ar: M.jstr(ar['conditions']) + ': ' + M.jstr(ar['conditionsState']) if ar['conditions'] else 'None noted'),
]


def arrivals_text(project: dict, a: dict, width: int = 120) -> str:
    """The arrivals board, late decisions and offers side by side, as plain text."""
    s, prof = a['summary'], project.get('profile') or {}
    head = 'ARRIVALS   ' + out(board_clock(project, a))
    rows = arrivals_rows(a)
    if not rows:
        return head + '\n\nNothing has come back yet. When you send an application, set its status to Submitted (in the browser app or your tracker) and this board shows when to expect news.\n'
    offers = M.compare_offers(a)
    by_id = {it['p']['id']: it['p'] for it in a['items']}
    first_reply = next((o for o in offers if o['arrival']['replyByMs'] and by_id[o['programmeId']].get('status') == 'offer'), None)
    lead = ' and '.join(x for x in ['%d offer%s' % (s['offers'], '' if s['offers'] == 1 else 's') if s['offers'] else '',
                                    '%d application%s waiting to hear' % (s['waiting'], '' if s['waiting'] == 1 else 's') if s['waiting'] else ''] if x) + '.'
    if first_reply:
        lead += ' Reply to %s by %s.' % (short_inst(by_id[first_reply['programmeId']]), no_year(M.fmt_day(M.utc_to_local(a['zone'], first_reply['arrival']['replyByMs']))))
    if s['toChase']:
        lead += ' %d decision%s late: ask for an update.' % (s['toChase'], ' is' if s['toChase'] == 1 else 's are')
    parts = [head, '', lead.strip(), '', text_table(['When', 'Status', 'Programme', 'What it says'], [[r['when'], r['status'], r['programme'], r['what']] for r in rows], width, wrap_from=2)]
    late = [it for it in a['items'] if it.get('arrival') and it['arrival']['chase']]
    if late:
        parts += ['', 'LATE DECISIONS (export writes each email as a draft in decisions/)']
        for it in late:
            mail = M.decision_chase_email(it['p'], it['arrival'], prof)
            parts += ['', short_inst(it['p']) + ': ask for an update', 'Subject: ' + out(mail['subject']), '', out(mail['body'])]
    if offers:
        table = text_table([''] + [short_inst(by_id[o['programmeId']]) for o in offers], [[label] + [out(f(a, o['arrival'])) for o in offers] for label, f in OFFER_ROWS], width, wrap_from=1)
        status = ('home fees in ' + out(prof['homeCountry'])) if prof.get('homeCountry') else 'set where you pay home fees in your details'
        parts += ['', 'YOUR OFFERS SIDE BY SIDE', '', table, '', "Tuition comes from each programme's page for your fee status (%s). Costs stay in their own currency because exchange rates move." % status]
    return '\n'.join(parts) + '\n'


# ------------------------------------------------------------------ the printable report
CSS = """
body{font:15px/1.5 Georgia,'Times New Roman',serif;color:#1d232a;background:#fff;margin:0;padding:24px}
main{max-width:980px;margin:0 auto}
h1{font:700 28px/1.2 Arial,Helvetica,sans-serif;margin:0 0 4px}
h2{font:700 20px/1.3 Arial,Helvetica,sans-serif;border-bottom:3px solid #1d232a;padding-bottom:4px;margin:32px 0 12px}
h3{font:700 16px/1.3 Arial,Helvetica,sans-serif;margin:22px 0 6px}
p.lead{font-size:17px}.muted{color:#5b6670}
table{border-collapse:collapse;width:100%;margin:8px 0 16px;font-size:14px}
th,td{border:1px solid #c9d0d6;padding:5px 7px;text-align:left;vertical-align:top}
th{background:#eef1f4;font-family:Arial,Helvetica,sans-serif}
tr.closed td{color:#5b6670}
.board th{background:#1d232a;color:#fff}.board td:nth-child(3){white-space:nowrap;font-weight:700}
.scroll{overflow-x:auto}
.tag{display:inline-block;min-width:3.6em;text-align:center;font:700 12px Arial,Helvetica,sans-serif;padding:1px 5px;border-radius:3px;border:1px solid}
.tag.meets{border-color:#2d7a46;color:#2d7a46}.tag.short{border-color:#b3261e;color:#b3261e}.tag.check{border-color:#8a5a00;color:#8a5a00}.tag.info{border-color:#3b5f8a;color:#3b5f8a}
ul.checks{list-style:none;padding:0}ul.checks li{margin:4px 0}
pre{white-space:pre-wrap;font:13px/1.45 'Courier New',monospace;background:#f6f7f9;border:1px solid #d9dee3;padding:10px}
section.prog,section.letter{break-inside:avoid}
footer{margin-top:36px;font-size:13px;color:#5b6670}
@media (max-width:600px){body{padding:16px}table{font-size:13px}}
@media print{body{padding:0}h2{break-after:avoid}.scroll{overflow:visible}}
"""


def esc(s) -> str:
    return html.escape(out(s), quote=True)


def _table(headers: List[str], rows: List[List[str]], cls: str = '', row_classes: Optional[List[str]] = None) -> str:
    head = ''.join('<th scope="col">%s</th>' % esc(h) for h in headers)
    body = ''.join('<tr%s>%s</tr>' % (' class="%s"' % row_classes[i] if row_classes and row_classes[i] else '', ''.join('<td>%s</td>' % c for c in r)) for i, r in enumerate(rows))
    return '<div class="scroll"><table%s><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (' class="%s"' % cls if cls else '', head, body)


def _programme_section(project: dict, a: dict, it: dict) -> str:
    p, dl, tz = it['p'], it['deadline'], a['zone']
    refs = project.get('referees') or []
    parts = ['<section class="prog"><h3>%s<br><span class="muted">%s</span></h3>' % (esc(p.get('institution')), esc(p.get('title')))]
    facts = ['<strong>Status:</strong> ' + esc(it['status']['label'])]
    if it['bindingMs']:
        facts.append('<strong>Date that binds:</strong> %s your time (%s there). %s' % (esc(M.fmt_instant(it['bindingMs'], tz, True)), esc(M.fmt_instant(it['bindingMs'], it.get('bindingZone') or p['zone'])), esc(dl['reason'])))
    else:
        facts.append('<strong>Date that binds:</strong> ' + esc(dl['reason']))
    if dl['alternatives']:
        facts.append('<strong>Other dates still open:</strong> ' + esc('; '.join((x['d']['round']['label'] + ' ' if x['d'].get('round') else '') + M.fmt_instant(x['ms'], tz) for x in dl['alternatives'])))
    fees = p.get('fees') or {}
    if fees.get('application'):
        facts.append('<strong>Application fee:</strong> ' + esc(M.fmt_money(fees['application']['amount'], fees['application']['currency'])))
    elif fees.get('none'):
        facts.append('<strong>Application fee:</strong> none')
    if p.get('url'):
        facts.append('<strong>Page:</strong> ' + esc(p['url']))
    parts.append('<p>' + '<br>'.join(facts) + '</p>')
    checks = it['checks']
    if checks:
        parts.append('<ul class="checks">' + ''.join('<li><span class="tag %s">%s</span> <strong>%s:</strong> %s</li>' % (esc(c['level']), esc(LEVEL_WORDS.get(c['level'], c['level'])), esc(c['title']), esc(c['text'])) for c in checks) + '</ul>')
    else:
        parts.append('<p class="muted">No entry requirements found to check.</p>')
    need = it['refNeed']
    if need['count']:
        names = [M.jstr((M._find(refs, 'id', rid) or {}).get('name') or rid) for rid in it['refIds']]
        line = '<strong>References:</strong> %s needed%s; asked: %s.' % (esc(need['count']), esc(' (%s academic)' % need['academic']) if need['academic'] else '', esc(', '.join(names)) if names else 'nobody yet')
        if it['refShort']:
            line += ' <span class="tag short">Short</span> ' + esc('; '.join(it['refShort'])) + '.'
        parts.append('<p>' + line + '</p>')
    elif p.get('references') and p['references'].get('none'):
        parts.append('<p><strong>References:</strong> none needed.</p>')
    stmt = (p.get('documents') or {}).get('statement')
    if stmt:
        bits = ['<strong>Statement:</strong> ' + esc(M.describe_limit(stmt.get('limit')))]
        for d in it['drafts']:
            c = d['check']
            note = 'draft "%s": %s words' % (d['draft'].get('name'), c['words'])
            if c['limitState'] == 'over':
                note += ', over the limit by %s' % M.jstr(c['over'])
            if c['leftovers']:
                note += ', still names ' + ', '.join(x['name'] for x in c['leftovers'])
            if c['placeholders']:
                note += ', placeholders left: ' + ', '.join(c['placeholders'])
            bits.append(esc(note))
        if p.get('prompts'):
            bits.append('Questions: ' + esc(' / '.join(p['prompts'])))
        parts.append('<p>' + '<br>'.join(bits) + '</p>')
    docs = [(dt['label'], (p.get('documents') or {}).get(dt['key'])) for dt in M.DOC_TYPES if (p.get('documents') or {}).get(dt['key'])]
    if docs:
        parts.append('<p><strong>Documents:</strong> ' + esc('; '.join(label + ' (' + d['status'] + (', ' + ', '.join(d['notes']) if d.get('notes') else '') + ')' for label, d in docs)) + '</p>')
    return ''.join(parts) + '</section>'


def html_report(project: dict, a: dict, plan_name: str = '') -> str:
    """A standalone, printable summary of the plan for a careers adviser."""
    prof = project.get('profile') or {}
    who = M.squash(prof.get('name')) or 'The applicant'
    s = a['summary']
    lead = '%s has %s application%s still to send%s.' % (who, s['open'], '' if s['open'] == 1 else 's', ', %s already sent' % s['submitted'] if s['submitted'] else '')
    if s['first']:
        f = s['first']
        lead += ' The first date that binds is %s, %s at %s %s (%s), for %s.' % (f['institution'], f['yourDay'], f['yourTime'], f['yourAbbr'], M.fmt_left(f['leftMs']) + ' left', f['title'])
    rows = board_rows(a)
    board = _table([h for _, h in BOARD_COLUMNS], [[esc(r[k]) for k, _ in BOARD_COLUMNS] for r in rows], 'board', ['closed' if r['closed'] else '' for r in rows]) if rows else '<p>No programmes in the plan yet.</p>'
    progs = ''.join(_programme_section(project, a, it) for it in sorted_items(a))
    letters = []
    refs = {r['id']: r for r in project.get('referees') or []}
    for l in M.referee_letters(a, prof):
        r = refs.get(l['refereeId']) or {}
        if not l['subject']:
            letters.append('<section class="letter"><h3>%s</h3><p class="muted">No applications assigned to this referee.</p></section>' % esc(r.get('name')))
            continue
        chases = ''.join('<li>%s: %s</li>' % (esc(M.fmt_day(M.tt_local(c['day']))), esc(c['subject'])) for c in l['chases'])
        letters.append('<section class="letter"><h3>%s</h3><p><strong>To:</strong> %s<br><strong>Subject:</strong> %s</p><pre>%s</pre><p><strong>Reminders:</strong></p><ul>%s</ul></section>'
                       % (esc(r.get('name')), esc(r.get('email') or 'no email address given'), esc(l['subject']), esc(l['body']), chases))
    todo_rows = []
    for t in a['tasks']:
        it = M._item_for(a, t['programmeId'])
        day = M.fmt_day(M.tt_local(t['day']))
        todo_rows.append([esc(day) + (' <span class="tag short">Overdue</span>' if t['overdue'] and not t['done'] else ''), esc(t['title']), esc(it['p'].get('institution') if it else ''), esc(t['detail']), 'yes' if t['done'] else ''])
    todo = _table(['Date', 'Task', 'Institution', 'Detail', 'Done'], todo_rows) if todo_rows else '<p>Nothing to do yet.</p>'
    fees = ', '.join(M.fmt_money(v, k) for k, v in s['fees'].items())
    refs_line = '%s referee%s to ask' % (s['requests'], '' if s['requests'] == 1 else 's') + (', with %s request%s already inside the notice they asked for. ' % (s['refsLate'], '' if s['refsLate'] == 1 else 's') if s['refsLate'] else '. ')
    facts = '<p class="muted">Prepared %s. Times are %s. %s%s</p>' % (esc(M.fmt_instant(a['asOfMs'], a['zone'], True)), esc(zone_label(a['zone'])),
                                                                      esc('Application fees (open and sent applications): %s. ' % fees) if fees else '', esc(refs_line) if s['requests'] else '')
    title = 'Applications: %s' % who
    return ('<!doctype html>\n<html lang="en-GB"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            '<title>%s</title><style>%s</style></head><body><main>'
            '<h1>%s</h1><p class="lead">%s</p>%s'
            '<h2>Departures</h2>%s'
            '<h2>Checks per programme</h2>%s'
            '<h2>Referee emails</h2>%s'
            '<h2>To do</h2>%s'
            '<footer>Made by the Final call companion%s. Every date was read from the saved programme pages: check each one on the university\'s own site before relying on it.</footer>'
            '</main></body></html>\n') % (esc(title), CSS.strip(), esc(title), esc(lead), facts, board, progs, ''.join(letters) or '<p>No referees in the plan.</p>', todo,
                                          esc(' from ' + plan_name) if plan_name else '')
