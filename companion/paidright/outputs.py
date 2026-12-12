"""Files to take away: the payslip ledger, every check with its working, the
shifts, calendar reminders and ready-to-send emails."""
from .checks import hours_paid, slip_taxable
from .csvio import to_csv
from .dates import add_days, days_between, nice_date, tax_year_key, year_end
from .jscompat import S, is_num, js_round, jsre
from .money import money, plain
from .payslips import item_amount, slip_gross
from .project import job_by_id, new_job
from .rates import NMW
from .shifts import fmt_hours, fmt_time
from .year import next_paydays

VERDICT_WORDS = {'ok': 'Matches', 'close': 'Within £1 (rounding)', 'differs': 'Differs', 'missing': 'Missing',
                 'ask': 'Question to ask', 'info': 'Noted'}


def verdict_word(v):
    return VERDICT_WORDS.get(v, '')


def _by_pay_date(project):
    return sorted(project['payslips'], key=lambda s: s.get('payDate') or '')


def ledger_csv(project, an):
    rows = [['Job', 'Pay date', 'Tax year', 'Period', 'Tax code', 'NI letter', 'Hours paid', 'Gross', 'Taxable pay', 'Tax',
             'Tax expected', 'NI', 'NI expected', 'Student loan', 'Pension', 'Other deductions', 'Net pay', 'Net expected',
             'Result']]
    for s in _by_pay_date(project):
        job = job_by_id(project, s.get('jobId')) or {'name': s.get('employer') or 'Not in a job', 'code': '', 'niLetter': ''}
        c = an['slips'].get(s['id']) or {'lines': []}

        def line(k):
            return next((l for l in c['lines'] if l['key'] == k), {})
        other = 0
        for i in s['items']:
            if i.get('group') == 'ded' and i.get('type') == 'other':
                other += i['amount']
        hp = hours_paid(s)
        rows.append([job['name'], s.get('payDate') or '', tax_year_key(s['payDate']) if s.get('payDate') else '',
                     c.get('period') or s.get('period') or '', s.get('code') or job.get('code'),
                     s.get('niLetter') or job.get('niLetter'), '' if hp is None else hp, plain(slip_gross(s)),
                     plain(slip_taxable(s, job)), plain(item_amount(s, 'tax')), plain(line('tax').get('expected')),
                     plain(item_amount(s, 'ni')), plain(line('ni').get('expected')), plain(item_amount(s, 'sl')),
                     plain(item_amount(s, 'pension')), plain(other), plain(s['totals'].get('net')),
                     plain(line('net').get('expected')), verdict_word(c.get('overall'))])
    return to_csv(rows)


def checks_csv(project, an):
    rows = [['Job', 'Pay date', 'Check', 'On payslip', 'Expected', 'Difference', 'Result', 'Working', 'Likely reason']]
    for s in _by_pay_date(project):
        job = job_by_id(project, s.get('jobId')) or {'name': s.get('employer') or ''}
        c = an['slips'].get(s['id'])
        if not c:
            continue
        for l in c['lines']:
            rows.append([job['name'], s.get('payDate') or '', l['label'], plain(l.get('shown')), plain(l.get('expected')),
                         plain(l.get('diff')), verdict_word(l['verdict']), ' '.join(l.get('explain') or []),
                         l.get('cause') or ''])
    for jr in an['jobs']:
        for h in jr['hours']['rows']:
            if h['worked'] is not None or (h['nmw'] and h['nmw']['short']):
                rows.append([jr['job']['name'], h['payDate'], 'Hours ' + h['start'] + ' to ' + h['end'],
                             '' if h['paid'] is None else h['paid'], '' if h['worked'] is None else h['worked'],
                             '' if h['gap'] is None else h['gap'], verdict_word(h['verdict']), ' '.join(h['explain']), ''])
    return to_csv(rows)


def shifts_csv(project):
    rows = [['Job', 'Date', 'Start', 'End', 'Break (minutes)', 'Hours', 'Source', 'Note']]
    for s in sorted(project['shifts'], key=lambda s: s.get('date') or ''):
        job = job_by_id(project, s.get('jobId'))
        rows.append([job['name'] if job else (s.get('employer') or 'Not matched'), s.get('date'),
                     fmt_time(s['start']) if is_num(s.get('start')) else '',
                     fmt_time(s['end']) if is_num(s.get('end')) else '', s.get('breakMins') or 0,
                     '' if s.get('hours') is None else js_round(s['hours'] * 100) / 100, s.get('source'),
                     s.get('note') or ''])
    return to_csv(rows)


def reminders(project, an):
    """Calendar reminders: next paydays to check, the minimum wage rise, an 18th or
    21st birthday, the end of the tax year and the P60 deadline."""
    person = project.get('person') or {}
    out = []
    as_of = an['asOf']
    for jr in an['jobs']:
        dated = [s for s in jr['slips'] if s.get('payDate')]
        last = dated[-1] if dated else None
        if not last or jr['job'].get('stopped'):
            continue
        days = [d for d in next_paydays(last['payDate'], jr['job'].get('freq'), add_days(as_of, 70),
                                        [s.get('payDate') for s in jr['slips']]) if d > as_of]
        for d in days[:3 if jr['job'].get('freq') == 'monthly' else 6]:
            nx = next((n for n in an.get('next') or [] if n['jobId'] == jr['job']['id'] and n['payDate'] == d), None)
            expect = ('Paid right expects about ' + money(nx['net']) + ' take-home (' + money(nx['gross']) + ' gross, '
                      + money(nx['tax']) + ' tax, ' + money(nx['ni']) + ' NI). ') if nx else ''
            out.append({'date': d, 'title': 'Check your ' + jr['job']['name'] + ' payslip',
                        'body': expect + 'Load the new payslip into Paid right and check the tax, NI and hours.'})
    ys = an['years'].get(an['currentYear'])
    if ys:
        end = year_end(ys['yearKey'])
        if end > as_of:
            out.append({'date': end, 'title': 'Last day of the ' + ys['label'] + ' tax year',
                        'body': 'Check your last payslip of the year in Paid right: the year view shows whether you are'
                                ' owed tax.'})
        p60 = S(int(end[:4])) + '-05-31'
        if p60 > as_of:
            out.append({'date': p60, 'title': 'P60 due from each employer you still work for',
                        'body': 'Employers must give you a P60 for ' + ys['label'] + " by 31 May. Check it against Paid"
                                " right's year view."})
    for jr in an['jobs']:
        lg = jr['hours']['holiday'].get('ledger')
        if not lg or lg['balance'] <= 0 or lg['end'] <= as_of or jr['job'].get('stopped'):
            continue
        when = add_days(lg['end'], -28) if add_days(lg['end'], -28) > as_of else add_days(as_of, 1)
        if when > lg['end']:
            continue
        out.append({'date': when, 'title': 'Holiday year ends ' + nice_date(lg['end']) + ' at ' + jr['job']['name'],
                    'body': 'About ' + fmt_hours(lg['balance']) + ' of holiday'
                            + ((' (about ' + money(lg['value']) + ')') if lg['value'] else '')
                            + ' left to take. Ask your manager when you can take it.'})
    for n in NMW:
        if n['from'] > as_of and days_between(as_of, n['from']) < 200:
            out.append({'date': n['from'], 'title': 'Minimum wage goes up',
                        'body': 'From ' + nice_date(n['from']) + ': ' + money(n['a21']) + ' an hour at 21 and over, '
                                + money(n['a18']) + ' at 18 to 20, ' + money(n['u18'])
                                + ' under 18 and for apprentices. Check your rate on the next payslip.'})
    if person.get('dob'):
        for a in (18, 21):
            bd = S(int(person['dob'][:4]) + a) + person['dob'][4:]
            if bd > as_of and days_between(as_of, bd) < 400:
                out.append({'date': bd, 'title': 'Your ' + S(a) + ('st' if a == 21 else 'th')
                            + ' birthday: minimum wage rate changes',
                            'body': 'From the start of your first pay period after this date, you are entitled to the '
                                    + ('21 and over (National Living Wage)' if a == 21 else '18 to 20')
                                    + ' rate. Check your hourly rate.'})
    out.sort(key=lambda r: r['date'])
    return out


def ics_escape(s):
    return S(s).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\n', '\\n')


def ics_fold(line):
    """Fold calendar lines at 75 bytes of UTF-8, never splitting a character."""
    out, cur, size = [], '', 0
    for ch in line:
        n = len(ch.encode('utf-8'))
        if size + n > 75:
            out.append(cur)
            cur, size = ' ', 1
        cur += ch
        size += n
    out.append(cur)
    return '\r\n'.join(out)


def make_ics(items, stamp=None):
    stamp = stamp or '20261212T000000Z'
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Paid right//Payslip reminders//EN', 'CALSCALE:GREGORIAN',
             'METHOD:PUBLISH']
    for i, r in enumerate(items):
        d = r['date'].replace('-', '')
        lines += ['BEGIN:VEVENT', 'UID:paid-right-' + d + '-' + S(i) + '@local', 'DTSTAMP:' + stamp,
                  'DTSTART;VALUE=DATE:' + d, 'DTEND;VALUE=DATE:' + add_days(r['date'], 1).replace('-', ''),
                  ics_fold('SUMMARY:' + ics_escape(r['title'])), ics_fold('DESCRIPTION:' + ics_escape(r['body'])),
                  'BEGIN:VALARM', 'ACTION:DISPLAY', 'TRIGGER:PT9H', ics_fold('DESCRIPTION:' + ics_escape(r['title'])),
                  'END:VALARM', 'END:VEVENT']
    lines.append('END:VCALENDAR')
    return '\r\n'.join(lines) + '\r\n'


_NOT_PRINTABLE_ASCII = jsre(r'[^\x20-\x7e]')


def make_eml(msg, to=None):
    """A draft email file (.eml) that mail programs open ready to send."""
    subj = _NOT_PRINTABLE_ASCII.sub('', msg['subject'])
    return '\r\n'.join(['To: ' + (to or ''), 'Subject: ' + subj, 'MIME-Version: 1.0',
                        'Content-Type: text/plain; charset=utf-8', 'Content-Transfer-Encoding: 8bit', 'X-Unsent: 1', '',
                        msg['body'].replace('\n', '\r\n'), ''])
