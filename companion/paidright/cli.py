"""The Paid right companion's commands.

    check PATH...           read payslips, shifts and saved checks, check everything
    payday CHECK.json FILE...   add this week's or month's files to a saved check
    tables CODE             HMRC's tax-free pay for each period, and the tax on a given pay
    merge A.json B.json -o OUT.json   combine two saved checks
    report PATH... -o report.html     the whole history as one HTML page
    pdf FILE.pdf            the text inside a PDF payslip

Exit codes: 0 when nothing needs raising, 1 when something differs, is missing or
needs asking, 2 for a usage or reading error.
"""
import argparse
import os
import sys

from . import inputs, pdftext, report
from .dates import nice_date, parse_date, tax_year_key
from .jscompat import S, js_round
from .money import money, parse_money
from .outputs import checks_csv, ledger_csv, make_eml, make_ics, reminders, verdict_word
from .paye import paye_tax, week1_value
from .project import import_file, save_project
from .rates import FREQ, RATES, YEARS
from .shifts import fmt_hours
from .taxcode import explain_code, parse_tax_code
from .year import analyse

EXIT_OK, EXIT_RAISE, EXIT_ERROR = 0, 1, 2
KIND_WORDS = {'payslip-text': 'payslip text', 'payslips': 'payslip table', 'shifts': 'timesheet', 'calendar': 'calendar',
              'rota': 'rota lines', 'project': 'saved check', 'setup': 'setup', 'unknown-table': 'table',
              'unknown': 'not read'}


def say(text=''):
    print(text)


def plural(n, word, many=None):
    return S(n) + ' ' + (word if n == 1 else (many or word + 's'))


def _out(path, text, bom=False):
    with open(path, 'w', encoding='utf-8-sig' if bom else 'utf-8', newline='') as f:
        f.write(text)


def _as_of(value):
    if value is None:
        return None
    d = parse_date(value)
    if not d:
        raise inputs.InputError('--as-of should be a date such as 2026-12-12, not "' + value + '".')
    return d


# --------------------------------------------------------------------------
# What the terminal shows
# --------------------------------------------------------------------------
def print_files(built):
    say('Files read')
    for r in built['reports']:
        what = KIND_WORDS.get(r['kind'], r['kind'])
        if r['kind'] == 'payslip-text' and '.pdf' in r['name'].lower():
            what = 'payslip PDF'
        if r['kind'] in ('shifts', 'calendar', 'rota'):
            added = plural(r['added'], 'shift') + ' added'
        elif r['kind'] == 'setup':
            added = 'person and jobs'
        else:
            added = plural(r['added'], 'payslip') + ' added'
        if r.get('duplicates'):
            added += ', ' + S(r['duplicates']) + ' already loaded'
        if r.get('skipped'):
            added += ', ' + plural(r['skipped'], 'other event') + ' skipped'
        say('  %-36s %-14s %s' % (r['name'], what, added))
        for p in r.get('problems') or []:
            say('      ' + ('row ' + S(p['row']) + ': ' if p.get('row') else '') + p['reason'])
        for w in r.get('warnings') or []:
            say('      ' + w)
    if built['skipped']:
        say('  Not read (not payslips, shifts or checks): ' + ', '.join(os.path.basename(p) for p in built['skipped']))
    for e in built['errors']:
        if not any(r['name'] == os.path.basename(e['path']) for r in built['reports']):
            say('  %-36s %s' % (e['path'], e['reason']))
    say()


def _period(chk):
    if not chk.get('period'):
        return ''
    return ('M' if chk.get('freq') == 'monthly' else 'W') + S(chk['period'])


def _amount(lines, key):
    l = lines.get(key)
    return money(l['shown']) if l and l.get('shown') is not None else '-'


def _short_line(l):
    """One line about a check that did not simply match."""
    if l['key'] in ('tax', 'ni', 'sl', 'pgl', 'pension', 'net', 'pay') and l.get('expected') is not None:
        text = (l['label'] + ': ' + (money(l['shown']) if l.get('shown') is not None else 'none') + ' on the payslip, '
                + money(l['expected']) + ' expected (' + verdict_word(l['verdict']).lower() + ').')
        if l['key'] == 'pay' and l.get('explain'):
            text = l['label'] + ': ' + ' '.join(l['explain'])
    elif l['key'] == 'other':
        text = ' '.join(l.get('explain') or [])
    elif l['key'] == 'code':
        explain = l.get('explain') or []
        changed = [x for x in explain[:1] if x.startswith('Your code changed')]
        text = l['label'] + ': ' + ' '.join(changed + explain[-1:])
    else:
        text = l['label'] + ': ' + ' '.join((l.get('explain') or [])[:2])
    if l.get('cause'):
        text += ' ' + l['cause']
    return text


def print_job(jr, an):
    job, slips = jr['job'], jr['slips']
    say(job['name'] + ': ' + FREQ.get(job.get('freq'), {}).get('label', S(job.get('freq'))) + ', code '
        + S(job.get('code')) + ', NI letter ' + S(job.get('niLetter'))
        + (', ' + money(job['rate']) + ' an hour' if job.get('rate') else ''))
    if not slips:
        say('  No payslips.')
    else:
        say('  %-12s %-7s %11s %10s %9s %11s  %s' % ('Pay date', 'Period', 'Gross', 'Tax', 'NI', 'Take-home', 'Result'))
    for s in slips:
        chk = an['slips'].get(s['id']) or {'lines': [], 'overall': 'info'}
        lines = {l['key']: l for l in chk['lines']}
        say('  %-12s %-7s %11s %10s %9s %11s  %s' % (nice_date(s.get('payDate')) or 'no date', _period(chk),
                                                     _amount(lines, 'pay'), _amount(lines, 'tax'), _amount(lines, 'ni'),
                                                     _amount(lines, 'net'), verdict_word(chk['overall'])))
        for l in chk['lines']:
            if l['verdict'] in ('differs', 'missing', 'ask', 'close'):
                say('      ' + _short_line(l))
    rows = jr['hours']['rows']
    compared = [r for r in rows if r['worked'] is not None and r['paid'] is not None]
    if compared:
        short = [r for r in compared if r['verdict'] == 'differs']
        say('  Hours: ' + plural(len(compared), 'pay period') + ' compared with your shifts; '
            + ('all paid in full.' if not short else plural(len(short), 'period') + ' short (listed below).'))
    elif any(r['worked'] is not None for r in rows):
        say('  Hours: the payslips do not show hours, so they cannot be compared with your shifts.')
    if jr['hours']['notYetPaid']:
        say('  ' + plural(len(jr['hours']['notYetPaid']), 'shift') + ' after the last payslip, not paid yet.')
    say('  Holiday: ' + ' '.join(jr['hours']['holiday']['explain']))
    say()


def print_unpaid(an):
    say('Hours worked but not paid')
    found, hours, owed, short = False, 0, 0, 0
    for jr in an['jobs']:
        for r in jr['hours']['rows']:
            if r['gap'] and r['gap'] > 0 and r['verdict'] == 'differs':
                found = True
                hours += r['gap']
                owed += r['owed'] or 0
                say('  ' + jr['job']['name'] + ', ' + nice_date(r['start'], year=False) + ' to ' + nice_date(r['end'])
                    + ' (paid ' + nice_date(r['payDate']) + '): worked ' + fmt_hours(r['worked']) + ', paid for '
                    + fmt_hours(r['paid']) + ', ' + fmt_hours(r['gap']) + ' short'
                    + (', about ' + money(r['owed']) if r['owed'] else '') + '.')
            if r['nmw'] and r['nmw']['short']:
                found = True
                short += r['nmw']['short']
                say('  ' + jr['job']['name'] + ', ' + nice_date(r['start'], year=False) + ' to ' + nice_date(r['end'])
                    + ': below the minimum wage by ' + money(r['nmw']['short']) + '.')
    if found:
        if hours or owed:
            say('  Total: ' + (fmt_hours(js_round(hours * 100) / 100) + ', ' if hours else '') + 'about '
                + money(owed) + '.')
        if short:
            say('  Below the minimum wage: ' + money(short) + (' more on top.' if hours or owed else ' in all.'))
    else:
        say('  None: every pay period with shifts loaded was paid in full.')
    say()


def print_year(ys):
    t = ys['totals']
    say('Tax year ' + ys['label'] + ' (as of ' + nice_date(ys['asOf']) + ')')
    say('  So far: taxable pay ' + money(t['taxable']) + ', tax taken ' + money(t['tax']) + '; tax due on that pay '
        + money(ys['liabilityNow']) + '.')
    say('  For the whole year, if pay carries on at the recent rate: taxable pay about ' + money(t['projTaxable'])
        + ', tax taken about ' + money(t['projTax']) + ', tax due ' + money(ys['liabilityYear']) + '.')
    for f in ys['findings']:
        mark = '!' if f['verdict'] == 'differs' else '?' if f['verdict'] == 'ask' else '-'
        say('  ' + mark + ' ' + f['text'])
    if ys['split']:
        say('  Suggested codes: ' + ', '.join(s['name'] + ' ' + s['code'] for s in ys['split']) + '.')
    for j in ys['jobs']:
        for n in j['notes']:
            say('  ' + j['job']['name'] + ': ' + n)
    say()


def print_actions(an):
    say('To do')
    if not an['actions']:
        say('  Nothing to raise.')
    for n, a in enumerate(an['actions'], 1):
        real = [i for i in a['items'] if not i.get('optional')]
        tail = (' (about ' + money(a['owed']) + ')') if a.get('owed') else (' (optional)' if not real else '')
        say('  ' + S(n) + '. ' + a['title'] + tail)
        for it in a['items']:
            say('     - ' + ('(optional) ' if it.get('optional') else '') + it['text'])
    say()


def needs_raising(an):
    """Anything that differs, is missing or needs asking: a payslip, an hour, a tax code."""
    if an['counts']['problems']:
        return True
    return any(not i.get('optional') for a in an['actions'] for i in a['items'])


def write_outputs(args, built, an):
    project = built['project']
    if getattr(args, 'html', None):
        _out(args.html, report.render(project, an, built['reports']))
        say('Wrote the report to ' + args.html)
    if getattr(args, 'csv', None):
        _out(args.csv, checks_csv(project, an), bom=True)
        say('Wrote every check with its working to ' + args.csv)
    if getattr(args, 'ledger', None):
        _out(args.ledger, ledger_csv(project, an), bom=True)
        say('Wrote the payslip record to ' + args.ledger)
    if getattr(args, 'ics', None):
        items = reminders(project, an)
        _out(args.ics, make_ics(items))
        say('Wrote ' + plural(len(items), 'reminder') + ' to ' + args.ics)
    if getattr(args, 'save', None):
        _out(args.save, save_project(project))
        say('Saved the check to ' + args.save + ' (it opens in the browser app too)')


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------
def print_next(an):
    """What the next payslip from each job should say, from the shifts not paid yet."""
    if not an.get('next'):
        return
    say('Next payslips')
    for n in an['next']:
        say('  ' + n['name'] + ', paid about ' + nice_date(n['payDate'], day=True) + ' for ' + nice_date(n['start'], year=False)
            + ' to ' + nice_date(n['end'], year=False) + ': about ' + money(n['net']) + ' take-home')
        parts = ['gross ' + money(n['gross']), 'tax ' + money(n['tax']) + ' (' + n['code'] + ')', 'NI ' + money(n['ni'])]
        if n['sl']:
            parts.append('student loan ' + money(n['sl']))
        if n['pension']:
            parts.append('pension ' + money(n['pension']))
        say('    ' + ', '.join(parts) + '.')
        for note in n['notes']:
            say('    ' + note)
    say()


def cmd_next(args):
    built = inputs.assemble(args.paths, args.setup, _as_of(args.as_of))
    an = analyse(built['project'])
    print_files(built)
    if not an['next']:
        say('No next payslip to forecast: load at least one payslip for a job you still work in.')
        return EXIT_ERROR if built['errors'] else EXIT_OK
    print_next(an)
    return EXIT_ERROR if built['errors'] else EXIT_OK


def _slug(text):
    out = ''.join(c if c.isalnum() else '-' for c in text.lower())
    while '--' in out:
        out = out.replace('--', '-')
    return out.strip('-') or 'job'


def cmd_letters(args):
    """Write every message as a file: an email draft and a short chat version per employer, and the HMRC text."""
    built = inputs.assemble(args.paths, args.setup, _as_of(args.as_of))
    an = analyse(built['project'])
    print_files(built)
    os.makedirs(args.output, exist_ok=True)
    written = []
    for a in an['actions']:
        if not a.get('message'):
            continue
        job = next((j for j in built['project']['jobs'] if j['id'] == a.get('jobId')), None)
        base = a['who'] + ('-' + _slug(job['name']) if job else '')
        if a['who'] == 'hmrc':
            path = os.path.join(args.output, base + '.txt')
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(a['message']['body'] + '\n')
            written.append(path)
        else:
            path = os.path.join(args.output, base + '.eml')
            with open(path, 'w', encoding='utf-8', newline='') as f:
                f.write(make_eml(a['message'], ''))
            written.append(path)
        if a.get('short'):
            spath = os.path.join(args.output, base + '-short.txt')
            with open(spath, 'w', encoding='utf-8', newline='') as f:
                f.write(a['short'] + '\n')
            written.append(spath)
    if not written:
        say('Nothing to raise, so no messages were written.')
        return EXIT_ERROR if built['errors'] else EXIT_OK
    say('Wrote ' + plural(len(written), 'file') + ' to ' + args.output + ':')
    for w in written:
        say('  ' + os.path.basename(w))
    names = [os.path.basename(w) for w in written]
    tips = []
    if any(n.endswith('.eml') for n in names):
        tips.append('open the .eml files in your mail app to send them')
    if any(n.endswith('-short.txt') for n in names):
        tips.append('paste the -short.txt ones into WhatsApp, Teams or your staff app')
    if 'hmrc.txt' in names:
        tips.append('use hmrc.txt in the HMRC app or when you call')
    if tips:
        say(tips[0][0].upper() + '; '.join(tips)[1:] + '.')
    return EXIT_ERROR if built['errors'] else EXIT_RAISE


def cmd_check(args):
    built = inputs.assemble(args.paths, args.setup, _as_of(args.as_of))
    project = built['project']
    an = analyse(project)
    person = project['person'].get('name') or 'Your payslips'
    say('Paid right: check as of ' + nice_date(an['asOf']))
    say(person + ': ' + plural(len(project['jobs']), 'job') + ', ' + plural(len(project['payslips']), 'payslip') + ', '
        + plural(len(project['shifts']), 'shift') + '.')
    say()
    print_files(built)
    for jr in an['jobs']:
        print_job(jr, an)
    if an['unassignedShifts']:
        say(plural(an['unassignedShifts'], 'shift') + ' could not be matched to a job: name the employer in the file.')
        say()
    print_unpaid(an)
    print_next(an)
    for yk in sorted(an['years']):
        print_year(an['years'][yk])
    print_actions(an)
    write_outputs(args, built, an)
    return _finish(built, needs_raising(an))


def _finish(built, raise_):
    if built['errors']:
        say('Some files could not be read (listed above), so this check is incomplete.')
        return EXIT_ERROR
    if not built['project']['payslips'] and not built['project']['shifts']:
        say('Nothing could be read from these files.')
        return EXIT_ERROR
    say('Result: ' + ('something needs raising (see To do).' if raise_ else 'nothing needs raising.'))
    return EXIT_RAISE if raise_ else EXIT_OK


def cmd_payday(args):
    project = inputs.load_check(args.check)
    project['settings']['asOf'] = _as_of(args.as_of) or inputs.today()
    paths, errors, skipped = inputs.gather(args.files)
    built = {'project': project, 'reports': [], 'errors': errors, 'skipped': skipped}
    new_ids = []
    for path in paths:
        try:
            items = inputs.read_file(path)
        except inputs.InputError as e:
            errors.append({'path': path, 'reason': str(e)})
            continue
        for item in items:
            if item['name'].lower().endswith('.json'):
                try:
                    other = inputs.load_check(path)
                except inputs.InputError as e:
                    errors.append({'path': path, 'reason': str(e)})
                    continue
                res = inputs.merge_into(project, other)
                built['reports'].append({'name': item['name'], 'kind': 'project', 'added': res['payslips'],
                                         'duplicates': res['payslipDuplicates'], 'problems': []})
                new_ids += [s['id'] for s in project['payslips'][len(project['payslips']) - res['payslips']:]]
                continue
            rep = import_file(project, {'name': item['name'], 'text': item['text']}, {'asOf': project['settings']['asOf']})
            built['reports'].append(rep)
            new_ids += [s['id'] for s in rep.get('slips') or []]
    an = analyse(project)
    say('Paid right: payday check as of ' + nice_date(an['asOf']))
    say()
    print_files(built)
    raise_, new_ids = False, set(new_ids)
    if not new_ids:
        say('No new payslips in these files.')
        say()
    for jr in an['jobs']:
        for s in jr['slips']:
            if s['id'] in new_ids:
                raise_ = print_slip_working(jr, s, an) or raise_
    ys = an['years'].get(an['currentYear'])
    if ys:
        print_year(ys)
        raise_ = raise_ or any(f['verdict'] == 'differs' for f in ys['findings'])
    open_items = sum(1 for a in an['actions'] for i in a['items'] if not i.get('optional'))
    say('To do: ' + (plural(open_items, 'thing') + ' to raise in all (run the check command for the full list).'
                     if open_items else 'nothing to raise.'))
    if args.save:
        _out(args.save, save_project(project))
        say('Saved the check to ' + args.save)
    return _finish(built, raise_)


def print_slip_working(jr, s, an):
    """A new payslip line by line, with the working. True when something needs raising."""
    chk = an['slips'][s['id']]
    say(jr['job']['name'] + ', paid ' + (nice_date(s.get('payDate')) or 'on an unknown date')
        + (' (' + _period(chk) + ')' if _period(chk) else '') + ': ' + verdict_word(chk['overall']))
    for l in chk['lines']:
        figures = ''
        if l.get('shown') is not None or l.get('expected') is not None:
            figures = ('payslip ' + (money(l['shown']) if l.get('shown') is not None else 'none') + ', expected '
                       + (money(l['expected']) if l.get('expected') is not None else 'not checked') + '. ')
        say('  ' + l['label'] + ': ' + figures + verdict_word(l['verdict']))
        for step in l.get('explain') or []:
            say('      ' + step)
        if l.get('cause'):
            say('      Likely reason: ' + l['cause'])
    for n in chk.get('notes') or []:
        say('  Note: ' + n)
    raise_ = chk['overall'] in ('differs', 'missing')
    for r in jr['hours']['rows']:
        if r['slipId'] == s['id'] and (r['worked'] is not None or r['nmw']['short']):
            say('  Hours: ' + ' '.join(r['explain']))
            raise_ = raise_ or r['verdict'] == 'differs'
    say()
    return raise_


def cmd_tables(args):
    code = parse_tax_code(args.code)
    if not code['valid']:
        raise inputs.InputError('"' + args.code + '" is not a tax code this tool can read (for example 1257L, '
                                'S1257L, K475, BR, 1257L M1).')
    year = args.year or tax_year_key(inputs.today())
    if year not in RATES:
        year = YEARS[-1]
    f = FREQ[args.freq]
    P = 12 if f['base'] == 'm' else 52
    pay = None
    if args.pay is not None:
        pay = parse_money(args.pay)
        if pay is None or pay < 0:
            raise inputs.InputError('--pay should be an amount of money such as 1500 or 1,234.56.')
    unit = 'month' if f['base'] == 'm' else 'week'
    basis = 'cumulative' if code['cumulative'] else 'week 1 or month 1 basis (each payday on its own)'
    say('Tax code ' + code['canonical'] + ', ' + f['label'] + ' pay, ' + RATES[year]['label'] + ', ' + basis)
    for line in explain_code(code, year)[:1]:
        say(line)
    if code['kind'] in ('L', 'K'):
        whole = week1_value(code['number'], P)
        q, r = code['number'] // 500, code['number'] % 500
        if r == 0:
            q, r = q - 1, 500
        part = week1_value(r, P)
        what = 'Tax-free pay' if code['kind'] == 'L' else 'Additional taxable pay'
        say(what + ' for one ' + unit + ': ' + money(whole) + ' (code ' + S(r) + ' in Tables A: ' + money(part)
            + (', plus ' + S(q) + ' × ' + money(9616 if P == 52 else 41667) + ' for each 500 of the code'
               if q else '') + ').')
    elif code['kind'] == '0T':
        say('No tax-free pay: every pound is taxed through the bands.')
    say()
    periods = f['perYear']
    step = 1 if f['base'] == 'm' else f['weeks']
    head = '%6s %6s' % ('Period', 'Month' if f['base'] == 'm' else 'Week')
    if code['kind'] in ('L', 'K'):
        head += ' %20s' % ('Free pay to date' if code['kind'] == 'L' else 'Added pay to date')
    if pay is not None:
        head += ' %14s %13s %16s' % ('Pay to date', 'Tax to date', 'Tax this period')
    say(head)
    cum_pay = cum_tax = 0
    w1 = week1_value(code['number'], P) if code['kind'] in ('L', 'K') else 0
    for k in range(1, periods + 1):
        n = k * step
        row = '%6d %6d' % (k, n)
        if code['kind'] in ('L', 'K'):
            row += ' %20s' % money(w1 * (n if code['cumulative'] else step))
        if pay is not None:
            res = paye_tax({'code': code, 'freq': args.freq, 'period': n, 'pay': pay, 'prevPay': cum_pay,
                            'prevTax': cum_tax, 'yearKey': year})
            cum_pay += pay
            cum_tax += res['tax']
            row += ' %14s %13s %16s' % (money(cum_pay), money(cum_tax), money(res['tax']))
        say(row)
    say()
    if pay is not None:
        say('Total tax for the year on ' + money(pay) + ' a ' + f['unit'] + ': ' + money(cum_tax) + ' on '
            + money(cum_pay) + '.')
    if code['cumulative'] and code['kind'] == 'L':
        say('The code works cumulatively: each payday gets the tax-free pay for the year so far, less what has already'
            ' been used.')
    if f['base'] == 'w':
        say('In a year with an extra payday (week 53, or week 54 for fortnightly pay), that payday is taxed on its own.')
    return EXIT_OK


def _saved_at(project, path):
    return (project['settings'].get('asOf') or '', os.path.getmtime(path))


def cmd_merge(args):
    a, b = inputs.load_check(args.first), inputs.load_check(args.second)
    if _saved_at(a, args.first) >= _saved_at(b, args.second):
        newer, newer_path, older, older_path = a, args.first, b, args.second
    else:
        newer, newer_path, older, older_path = b, args.second, a, args.first
    when = newer['settings'].get('asOf')
    say('Keeping the settings of ' + newer_path + (' (as of ' + nice_date(when) + ')' if when else '')
        + ', the newer check, and adding what ' + older_path + ' has that it does not.')
    res = inputs.merge_into(newer, older)
    if res['jobs']:
        say('  New ' + ('job' if len(res['jobs']) == 1 else 'jobs') + ': ' + ', '.join(res['jobs']) + '.')
    detail = ', '.join(name + ' ' + S(n) for name, n in res['byJob'].items())
    say('  Payslips added: ' + S(res['payslips']) + (' (' + detail + ')' if detail else '') + '; '
        + S(res['payslipDuplicates']) + ' already there.')
    say('  Shifts added: ' + S(res['shifts']) + '; ' + S(res['shiftDuplicates']) + ' already there.')
    _out(args.output, save_project(newer))
    say('Saved ' + plural(len(newer['payslips']), 'payslip') + ', ' + plural(len(newer['shifts']), 'shift') + ' and '
        + plural(len(newer['jobs']), 'job') + ' to ' + args.output + '.')
    return EXIT_OK


def cmd_report(args):
    built = inputs.assemble(args.paths, args.setup, _as_of(args.as_of))
    an = analyse(built['project'])
    _out(args.output, report.render(built['project'], an, built['reports']))
    years = sorted(an['years'])
    say('Wrote ' + args.output + ': ' + plural(len(built['project']['payslips']), 'payslip') + ' in '
        + (plural(len(years), 'tax year') + ' (' + ', '.join(RATES[y]['label'] for y in years) + ')' if years
           else 'no supported tax year') + '.')
    for e in built['errors']:
        say('  Not read: ' + e['path'] + ': ' + e['reason'])
    return EXIT_ERROR if built['errors'] else EXIT_OK


def cmd_pdf(args):
    try:
        with open(args.file, 'rb') as f:
            text = pdftext.extract_text(f.read())
    except OSError as e:
        raise inputs.InputError('Could not read ' + args.file + ' (' + (e.strerror or 'error') + ').')
    except pdftext.PdfTextError as e:
        raise inputs.InputError(args.file + ': ' + str(e))
    say(text)
    return EXIT_OK


def parser():
    p = argparse.ArgumentParser(prog='paid_right.py', description='Check UK payslips offline: PAYE tax, National'
                                ' Insurance, student loans, pension, minimum wage and hours paid.',
                                epilog='Exit codes: 0 nothing to raise, 1 something to raise, 2 usage or reading error.')
    sub = p.add_subparsers(dest='command', required=True, metavar='COMMAND')

    c = sub.add_parser('check', help='read files and folders and check everything in them')
    c.add_argument('paths', nargs='+', metavar='PATH', help='payslip text, PDF, CSV or TSV files, .ics calendars, saved'
                   ' checks, or folders of them')
    c.add_argument('--setup', help='a setup file with the person and jobs (as samples/jordan-setup.json)')
    c.add_argument('--as-of', help='the date to check as of, YYYY-MM-DD (default: the setup\'s, or today)')
    c.add_argument('--html', help='also write the whole-history report to this file')
    c.add_argument('--csv', help='also write every check with its working (CSV)')
    c.add_argument('--ledger', help='also write the payslip record (CSV)')
    c.add_argument('--ics', help='also write calendar reminders (.ics)')
    c.add_argument('--save', help='also save the check (JSON that the browser app opens)')
    c.set_defaults(run=cmd_check)

    d = sub.add_parser('payday', help='add new payslips or shifts to a saved check and check the new payslips')
    d.add_argument('check', metavar='CHECK.json', help='a check saved by the browser app or by check --save')
    d.add_argument('files', nargs='+', metavar='FILE', help='new payslip or shift files')
    d.add_argument('--save', metavar='CHECK.json', help='save the updated check (can be the same file)')
    d.add_argument('--as-of', help='the date to check as of, YYYY-MM-DD (default: today)')
    d.set_defaults(run=cmd_payday)

    n = sub.add_parser('next', help='forecast the next payslip from each job, from the shifts not paid yet')
    n.add_argument('paths', nargs='+', metavar='PATH', help='payslips, shifts and saved checks, or folders of them')
    n.add_argument('--setup', help='a setup file with the person and jobs')
    n.add_argument('--as-of', help='the date to forecast from, YYYY-MM-DD (default: the setup\'s, or today)')
    n.set_defaults(run=cmd_next)

    w = sub.add_parser('letters', help='write every message as files: email drafts, short chat versions and the HMRC text')
    w.add_argument('paths', nargs='+', metavar='PATH', help='payslips, shifts and saved checks, or folders of them')
    w.add_argument('-o', '--output', required=True, metavar='FOLDER', help='the folder to write the messages to')
    w.add_argument('--setup', help='a setup file with the person and jobs')
    w.add_argument('--as-of', help='the date to check as of, YYYY-MM-DD')
    w.set_defaults(run=cmd_letters)

    t = sub.add_parser('tables', help="print HMRC's tax-free pay for each period, and the tax on a given pay")
    t.add_argument('code', metavar='CODE', help='a tax code, for example 1257L, S1257L, K475, BR or "1257L M1"')
    t.add_argument('--freq', choices=list(FREQ), default='monthly', help='how often you are paid (default monthly)')
    t.add_argument('--year', choices=YEARS, help='the tax year (default: the current one)')
    t.add_argument('--pay', help='taxable pay each period, to show the tax due on it')
    t.set_defaults(run=cmd_tables)

    m = sub.add_parser('merge', help='merge two saved checks (for example from a phone and a laptop)')
    m.add_argument('first', metavar='A.json')
    m.add_argument('second', metavar='B.json')
    m.add_argument('-o', '--output', required=True, metavar='OUT.json', help='where to save the merged check')
    m.set_defaults(run=cmd_merge)

    r = sub.add_parser('report', help='write the whole history as one HTML page')
    r.add_argument('paths', nargs='+', metavar='PATH')
    r.add_argument('-o', '--output', required=True, metavar='report.html')
    r.add_argument('--setup', help='a setup file with the person and jobs')
    r.add_argument('--as-of', help='the date to report as of, YYYY-MM-DD')
    r.set_defaults(run=cmd_report)

    f = sub.add_parser('pdf', help='print the text inside a PDF payslip')
    f.add_argument('file', metavar='FILE.pdf')
    f.set_defaults(run=cmd_pdf)
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        return args.run(args)
    except inputs.InputError as e:
        print('paid_right.py ' + args.command + ': ' + str(e), file=sys.stderr)
        return EXIT_ERROR
    except BrokenPipeError:
        sys.stdout = open(os.devnull, 'w')  # the reader (for example head) stopped early: not an error
        return EXIT_OK
    except OSError as e:
        print('paid_right.py ' + args.command + ': could not write a file: ' + str(e), file=sys.stderr)
        return EXIT_ERROR
