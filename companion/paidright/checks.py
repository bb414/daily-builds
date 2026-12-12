"""Checking one payslip, finding the likely reason for a difference, and
comparing hours worked with hours paid."""
import math

from .dates import add_days, add_months, age_on, days_between, nice_date, pad2, period_for, tax_year_key
from .deductions import loan_deduction, ni_employee, nmw_rate, pension_deduction
from .jscompat import S, is_num, js_round, jsre, sum_left, test
from .money import lc, money
from .paye import paye_tax
from .payslips import item_amount, pay_of_type, slip_gross
from .rates import AE_PERIOD, FREQ, HOLIDAY_RATE, LOAN_LABEL, RATES, TOL_CLOSE, TOL_OK, YEARS, freq_info
from .shifts import fmt_hours
from .taxcode import explain_code, parse_tax_code


def verdict_for(shown, expected):
    if expected is None:
        return 'info'
    if shown is None:
        return 'ok' if expected == 0 else 'missing'
    d = abs(shown - expected)
    return 'ok' if d <= TOL_OK else 'close' if d <= TOL_CLOSE else 'differs'


def slip_freq(s, job):
    return (job and job.get('freq')) or s.get('freq') or 'monthly'


def slip_period(s, job):
    return s.get('period') or (period_for(slip_freq(s, job), s['payDate']) if s.get('payDate') else None)


def slip_taxable(s, job):
    if s['totals'].get('taxable') is not None:
        return s['totals']['taxable']
    g = slip_gross(s)
    if g is None:
        return None
    pen = item_amount(s, 'pension') or 0
    net_pay = not job or not job.get('pension') or job['pension'].get('method') != 'ras'
    return g - (pen if net_pay else 0)


_CUTOFF = jsre(r'^cutoff:(\d+)$')


def slip_period_dates(s, job):
    """The dates a payslip pays for: {'start', 'end', 'stated'}."""
    f = freq_info(slip_freq(s, job))
    if s.get('periodStart') and s.get('periodEnd'):
        return {'start': s['periodStart'], 'end': s['periodEnd'], 'stated': True}
    if s.get('periodEnd'):
        start = (add_days(add_months(s['periodEnd'], -1), 1) if f['base'] == 'm'
                 else add_days(s['periodEnd'], -7 * f['weeks'] + 1))
        return {'start': start, 'end': s['periodEnd'], 'stated': True}
    if not s.get('payDate'):
        return None
    lag = job['payLag'] if job and is_num(job.get('payLag')) else (0 if f['base'] == 'm' else 5)
    if f['base'] == 'm':
        ref = add_days(s['payDate'], -lag)
        basis = (job and job.get('monthBasis')) or 'calendar'
        y, m = int(ref[:4]), int(ref[5:7])
        if basis == 'previous':
            pm = add_months(ref[:8] + '01', -1)
            y, m = int(pm[:4]), int(pm[5:7])
        cm = _CUTOFF.search(basis)
        if cm:
            day = min(28, max(1, int(cm.group(1))))
            end = ref[:8] + pad2(day)
            if ref < end:
                end = add_months(end, -1)
            return {'start': add_days(add_months(end, -1), 1), 'end': end, 'stated': False}
        start = S(y) + '-' + pad2(m) + '-01'
        return {'start': start, 'end': add_days(add_months(start, 1), -1), 'stated': False}
    e = add_days(s['payDate'], -lag)
    return {'start': add_days(e, -7 * f['weeks'] + 1), 'end': e, 'stated': False}


def prior_figures(slip, job, earlier):
    """What was earned and taxed in this job earlier in the tax year, as the payroll
    would have it. Prefers the payslip's own year-to-date figures."""
    taxable_now = slip_taxable(slip, job)
    tax_now = item_amount(slip, 'tax') or 0
    ledger_pay, ledger_tax = 0, 0
    for e in earlier:
        ledger_pay += slip_taxable(e, job) or 0
        ledger_tax += item_amount(e, 'tax') or 0
    out = {'pay': ledger_pay, 'tax': ledger_tax, 'source': 'ledger', 'notes': []}
    ytd = slip['ytd']
    if ytd.get('taxable') is not None and taxable_now is not None:
        out['pay'] = ytd['taxable'] - taxable_now
        out['source'] = 'ytd'
        if earlier and abs(out['pay'] - ledger_pay) > 100:
            more = out['pay'] > ledger_pay
            out['notes'].append("The payslip's taxable pay to date is " + money(ytd['taxable']) + ', '
                                + money(abs(out['pay'] - ledger_pay)) + (' more' if more else ' less')
                                + ' than the payslips loaded add up to. '
                                + ('An earlier payslip may be missing, or pay from a previous job (your P45) is included.'
                                   if more else 'Check the figures.'))
    if ytd.get('tax') is not None:
        out['tax'] = ytd['tax'] - tax_now
        out['taxSource'] = 'ytd'
        if earlier and abs(out['tax'] - ledger_tax) > 100:
            out['notes'].append('Tax to date on the payslip (' + money(ytd['tax']) + ') does not match the payslips loaded ('
                                + money(ledger_tax + tax_now) + ').')
    return out


_WORK_DEDUCTION = jsre(r'uniform|shortage|breakage|equipment|training', 'i')
_WORK_DEDUCTION_NMW = jsre(r'uniform|shortage|breakage|equipment', 'i')
_ORDER = {'differs': 4, 'missing': 3, 'close': 1, 'ask': 2, 'ok': 0, 'info': 0}
_DEFAULT_PENSION = {'status': 'enrolled', 'basis': 'qualifying', 'eePct': 5, 'method': 'net'}


def check_slip(slip, job, ctx=None):
    """Check every line of one payslip against the rules. Returns {'lines', 'notes', 'overall', ...}."""
    ctx = ctx or {}
    person = ctx.get('person') or {}
    year_key = tax_year_key(slip['payDate']) if slip.get('payDate') else None
    lines, notes = [], []
    freq = slip_freq(slip, job)
    period = period_for(freq, slip['payDate']) if slip.get('payDate') else slip_period(slip, job)
    printed_period = slip.get('period')
    gross = slip_gross(slip)
    taxable = slip_taxable(slip, job)
    code_text = slip.get('code') or job.get('code')
    code = parse_tax_code(code_text)
    pdts = slip_period_dates(slip, job) or {}
    age = age_on(person['dob'], pdts.get('start') or slip.get('payDate')) if person.get('dob') else None

    def add(l):
        l['diff'] = l['shown'] - l['expected'] if l.get('shown') is not None and l.get('expected') is not None else None
        l['verdict'] = l.get('verdict') or verdict_for(l.get('shown'), l.get('expected'))
        lines.append(l)
        return l

    if not slip.get('payDate'):
        return {'lines': [{'key': 'date', 'label': 'Pay date', 'verdict': 'differs',
                           'explain': ['No pay date, so this payslip cannot be placed in a tax year or checked.']}],
                'overall': 'differs', 'yearKey': None}
    if year_key not in RATES:
        return {'lines': [{'key': 'year', 'label': 'Tax year', 'verdict': 'info',
                           'explain': ['This payslip is in the ' + year_key + ' tax year. Paid right has rates for '
                                       + ', '.join(YEARS) + ' only, so it is kept but not checked.']}],
                'overall': 'info', 'yearKey': year_key}

    # Pay lines
    pay_notes, pay_expected, pay_ok = [], 0, True
    for i in slip['items']:
        if i.get('group') != 'pay':
            continue
        if is_num(i.get('units')) and is_num(i.get('rate')) and is_num(i.get('amount')):
            e = js_round(i['units'] * i['rate'])
            pay_expected += e
            if abs(e - i['amount']) > TOL_OK:
                pay_ok = False
                pay_notes.append(i['label'] + ': ' + S(i['units']) + ' × ' + money(i['rate']) + ' = ' + money(e)
                                 + ', but ' + money(i['amount']) + ' was paid.')
        elif is_num(i.get('amount')):
            pay_expected += i['amount']
    basic_items = [i for i in slip['items'] if i.get('group') == 'pay' and i.get('type') == 'basic']
    basic_rate = basic_items[0]['rate'] if basic_items and basic_items[0].get('rate') else None
    if job.get('rate') and basic_rate and abs(job['rate'] - basic_rate) > 0:
        pay_notes.append('Basic rate on the payslip is ' + money(basic_rate) + ' an hour; your job settings say '
                         + money(job['rate']) + '.')
    nmw = nmw_rate(pdts.get('start') or slip['payDate'], age, job.get('apprentice'))
    if basic_rate and basic_rate < nmw['rate']:
        if age is None:
            low = nmw_rate(pdts.get('start') or slip['payDate'], 17, False)
            if basic_rate < low['rate']:
                pay_ok = False
                pay_notes.append('The hourly rate of ' + money(basic_rate) + ' is below every minimum wage rate (the lowest,'
                                 ' for under-18s and apprentices, is ' + money(low['rate']) + ').')
            else:
                pay_notes.append('The hourly rate of ' + money(basic_rate) + ' is below the ' + money(nmw['rate'])
                                 + ' minimum wage for people aged 21 and over. Add your date of birth under About you'
                                 ' to check it for your age.')
        else:
            pay_ok = False
            pay_notes.append('The hourly rate of ' + money(basic_rate) + ' is below the minimum wage of '
                             + money(nmw['rate']) + ' for your age group (' + nmw['band'] + ') from '
                             + nice_date(nmw['from']) + '.')
    if not any(i.get('group') == 'pay' for i in slip['items']):
        add({'key': 'pay', 'label': 'Pay lines', 'shown': gross, 'expected': None,
             'explain': pay_notes + ['Only the total gross pay is shown, so there are no pay lines to add up.'],
             'verdict': 'info' if pay_ok else 'differs'})
    else:
        add({'key': 'pay', 'label': 'Pay lines', 'shown': gross, 'expected': pay_expected,
             'explain': pay_notes if pay_notes else ['Each pay line adds up (hours × rate where both are shown).'],
             'verdict': ('info' if gross is None else verdict_for(gross, pay_expected)) if pay_ok else 'differs'})

    if printed_period and period and printed_period != period:
        unit = 'month ' if freq == 'monthly' else 'week '
        notes.append('The payslip prints ' + unit + S(printed_period) + ', but a payment on ' + nice_date(slip['payDate'])
                     + ' falls in ' + unit + S(period) + ' of the tax year, which is what PAYE uses. The check uses '
                     + S(period) + '.')
    # Gross
    sums = slip.get('sums') or {}
    if slip['totals'].get('gross') is not None and sums.get('pay') is not None \
            and abs(slip['totals']['gross'] - sums['pay']) > TOL_OK:
        notes.append('Gross pay printed (' + money(slip['totals']['gross']) + ') is not the sum of the pay lines ('
                     + money(sums['pay']) + ').')

    # Tax
    earlier = ctx.get('earlier') or []
    prior = prior_figures(slip, job, earlier) if code['cumulative'] else {'pay': 0, 'tax': 0, 'notes': []}
    tax_shown = item_amount(slip, 'tax')
    tax_line = {'key': 'tax', 'label': 'Income tax', 'shown': tax_shown, 'expected': None, 'explain': [], 'cause': None}
    if not code['valid']:
        tax_line['explain'].append('Tax code "' + (code_text or '') + '" could not be read. Add the code from the payslip'
                                   ' to check the tax.')
        tax_line['verdict'] = 'info'
    elif taxable is None:
        tax_line['explain'].append('No gross or taxable pay found.')
        tax_line['verdict'] = 'info'
    else:
        calc = paye_tax({'code': code, 'freq': freq, 'period': period, 'pay': taxable, 'prevPay': prior['pay'],
                         'prevTax': prior['tax'], 'yearKey': year_key})
        tax_line['expected'] = calc['tax']
        tax_line['explain'] = list(calc['steps'])
        if (code['cumulative'] and prior.get('source') == 'ledger' and not earlier
                and period > (1 if freq == 'monthly' else FREQ[freq]['weeks']) and slip['ytd'].get('taxable') is None):
            tax_line['explain'].append('No earlier payslips or year-to-date figures for this job, so this assumes nothing'
                                       ' was paid here earlier in the tax year.')
            tax_line['assumed'] = True
        notes.extend(prior['notes'])
        if tax_shown is not None and abs(tax_shown - calc['tax']) > TOL_OK:
            tax_line['cause'] = find_tax_cause(slip, job, {'taxable': taxable, 'prior': prior, 'period': period,
                                                           'freq': freq, 'yearKey': year_key, 'shown': tax_shown,
                                                           'code': code})
        tax_line['code'] = code['canonical']
    add(tax_line)

    # NI
    letter = slip.get('niLetter') or job.get('niLetter') or 'A'
    ni_shown = item_amount(slip, 'ni')
    ni_pay = gross
    ni_calc = ni_employee({'pay': ni_pay or 0, 'freq': freq, 'letter': letter, 'yearKey': year_key})
    ni_line = add({'key': 'ni', 'label': 'National Insurance', 'shown': ni_shown, 'expected': ni_calc['ni'],
                   'explain': list(ni_calc['steps'])})
    if age is not None and age < 21 and letter == 'A':
        ni_line['explain'].append('You are under 21, so the letter should be M. It makes no difference to your pay (only'
                                  ' the employer pays less), but you can mention it.')
    if ni_shown is not None and ni_calc['ni'] is not None and abs(ni_shown - ni_calc['ni']) > TOL_OK:
        ni_line['cause'] = find_ni_cause(slip, {'pay': ni_pay, 'freq': freq, 'yearKey': year_key, 'shown': ni_shown,
                                                'letter': letter})

    # Student and postgraduate loans
    plan = job['plan'] if job.get('plan') and job['plan'] != 'none' else (person.get('loanPlan') or 'none')
    sl_shown = item_amount(slip, 'sl')
    if (plan != 'none' and plan != 'pgl') or sl_shown:
        use_plan = plan if plan not in ('none', 'pgl') else 'plan2'
        sl = loan_deduction({'pay': ni_pay or 0, 'plan': use_plan, 'freq': freq, 'yearKey': year_key})
        sl_line = add({'key': 'sl', 'label': 'Student loan', 'shown': sl_shown,
                       'expected': 0 if sl['amount'] is None else sl['amount'], 'explain': list(sl['steps'])})
        if plan in ('none', 'pgl'):
            sl_line['explain'].insert(0, 'No plan is set for you, so Plan 2 is assumed: set your plan in the job details.')
        if person.get('studying') and sl_shown:
            sl_line['verdict'] = 'differs'
            sl_line['explain'].append('You said you are still studying. Repayments only start from the April after you'
                                      ' leave your course, so deductions taken now can be refunded by the Student Loans'
                                      ' Company.')
            sl_line['studying'] = True
        if sl_shown and abs(sl_shown - (sl['amount'] or 0)) > TOL_OK:
            sl_line['cause'] = find_loan_cause({'pay': ni_pay, 'freq': freq, 'yearKey': year_key, 'shown': sl_shown,
                                                'plan': use_plan})
    pgl_shown = item_amount(slip, 'pgl')
    if job.get('pgl') or plan == 'pgl' or person.get('pgl') or pgl_shown:
        pg = loan_deduction({'pay': ni_pay or 0, 'plan': 'pgl', 'freq': freq, 'yearKey': year_key})
        add({'key': 'pgl', 'label': 'Postgraduate loan', 'shown': pgl_shown, 'expected': pg['amount'],
             'explain': list(pg['steps'])})

    # Pension
    pen_shown = item_amount(slip, 'pension')
    pen = job.get('pension') or {}
    enrolled = bool(pen.get('status')) and pen.get('status') != 'none'
    if enrolled or pen_shown:
        pd = pension_deduction({'pay': gross or 0, 'basicPay': sum_left(i.get('amount') or 0 for i in basic_items),
                                'freq': freq, 'pension': pen if enrolled else _DEFAULT_PENSION})
        pen_line = add({'key': 'pension', 'label': 'Pension', 'shown': pen_shown, 'expected': pd['amount'],
                        'explain': list(pd['steps'])})
        if not enrolled:
            pen_line['verdict'] = 'info'
            pen_line['explain'].insert(0, 'A pension deduction is on the payslip but your job details say you are not in a'
                                          ' pension. Set the scheme details to check it.')
        elif pen_shown is not None and abs(pen_shown - pd['amount']) > TOL_OK:
            pen_line['cause'] = find_pension_cause({'pay': gross, 'freq': freq, 'shown': pen_shown, 'pension': pen})
    else:
        th = AE_PERIOD.get(freq) or AE_PERIOD['monthly']
        ae = {'key': 'pension', 'label': 'Pension', 'shown': None, 'expected': None, 'verdict': 'info', 'explain': []}
        unit = FREQ[freq]['unit']
        if age is not None and age >= 22 and (gross or 0) >= th['trigger']:
            ae['verdict'] = 'differs'
            ae['explain'].append('You earned ' + money(gross) + ' this ' + unit + ', over the ' + money(th['trigger'])
                                 + ' automatic enrolment trigger, and you are 22 or over, so the employer should have put'
                                 ' you into a workplace pension (they may postpone for up to three months). Ask payroll.')
            ae['aeDue'] = True
        elif (gross or 0) >= th['low']:
            ae['explain'].append('You earned more than ' + money(th['low']) + ' this ' + unit + ', so you can ask to join'
                                 ' the workplace pension and the employer must pay in too (at least 3% of qualifying'
                                 ' earnings).')
            ae['canOptIn'] = True
        else:
            ae['explain'].append('Below ' + money(th['low']) + ' this ' + unit + ': you can still ask to join a pension,'
                                 ' but the employer does not have to pay in.')
        lines.append(ae)

    # Other deductions
    kinds = job.get('deductionKinds') or {}
    for i in slip['items']:
        if i.get('group') != 'ded' or i.get('type') != 'other':
            continue
        kind = kinds.get(lc(i['label'])) or ('work' if test(_WORK_DEDUCTION, i['label']) else 'ask')
        ex = [i['label'] + ': ' + money(i['amount']) + '.']
        if kind == 'work':
            ex.append('Deductions for things you need for the job (uniform, tools, till shortages) count against the'
                      ' minimum wage: your pay after them must still reach it.')
        elif kind == 'personal':
            ex.append('You have marked this as your own purchase, so it does not affect the minimum wage check.')
        else:
            ex.append('Check you agreed to this in writing. If it is for something you need for the job, it counts against'
                      ' the minimum wage.')
        lines.append({'key': 'other', 'label': i['label'], 'shown': i['amount'], 'expected': None,
                      'verdict': 'ask' if kind == 'ask' else 'info', 'explain': ex, 'deductionLabel': i['label'],
                      'kind': kind})

    # Net
    ded_total = sum_left(i.get('amount') or 0 for i in slip['items'] if i.get('group') == 'ded')
    add_total = sum_left(i.get('amount') or 0 for i in slip['items'] if i.get('group') == 'add')
    net_expected = gross - ded_total + add_total - 0 if gross is not None else None
    add({'key': 'net', 'label': 'Take-home pay', 'shown': slip['totals'].get('net'), 'expected': net_expected,
         'explain': [('Gross ' + money(gross) + ' − deductions ' + money(ded_total)
                      + (' + expenses ' + money(add_total) if add_total else '') + ' = ' + money(net_expected) + '.')
                     if gross is not None else 'No gross pay to work from.']})

    # Tax code note
    code_notes = explain_code(code, year_key)
    prev_code = (earlier[-1].get('code') or None) if earlier else None
    if prev_code and slip.get('code') and parse_tax_code(prev_code)['canonical'] != code['canonical']:
        code_notes.insert(0, 'Your code changed from ' + parse_tax_code(prev_code)['canonical'] + ' to '
                          + code['canonical'] + ' on this payslip.')
    lines.append({'key': 'code', 'label': 'Tax code ' + (code['canonical'] if code['valid'] else (code_text or '?')),
                  'verdict': ('ask' if not code['cumulative'] or code['kind'] == '0T' else 'info') if code['valid']
                  else 'differs', 'explain': code_notes, 'shown': None, 'expected': None})

    worst = 'ok'
    for l in lines:
        if (_ORDER.get(l['verdict']) or 0) > (_ORDER.get(worst) or 0):
            worst = l['verdict']
    problems = [l for l in lines if l['verdict'] in ('differs', 'missing')]
    return {'lines': lines, 'notes': notes, 'overall': worst, 'problems': problems, 'yearKey': year_key,
            'period': period, 'freq': freq, 'age': age, 'nmw': nmw, 'gross': gross, 'taxable': taxable,
            'code': code.get('canonical')}


def find_tax_cause(slip, job, o):
    """When the tax taken does not match, try the usual reasons and say which one
    reproduces the figure."""
    tries = []
    c = o['code']

    def t(label, code, extra=None):
        tries.append({'label': label, 'code': code, 'extra': extra or {}})
    if c['cumulative']:
        t('your code ' + c['canonical'] + ' on a week 1 or month 1 basis (each payday taxed on its own)',
          parse_tax_code(c['canonical'] + ' X'))
    else:
        t('your code on a cumulative basis', parse_tax_code(_MARK_END.sub('', c['canonical'], count=1)))
    t('the emergency code 1257L on a week 1 or month 1 basis', parse_tax_code('1257L X'))
    t('code BR (20% of everything)', parse_tax_code('BR'))
    t('code BR on a week 1 or month 1 basis (20% of each payday on its own)', parse_tax_code('BR X'))
    t('code 0T (no allowance)', parse_tax_code('0T'))
    t('code 0T on a week 1 or month 1 basis', parse_tax_code('0T X'))
    t('code D0 (40% of everything)', parse_tax_code('D0'))
    if job.get('code') and parse_tax_code(job['code'])['valid'] and parse_tax_code(job['code'])['canonical'] != c['canonical']:
        t('the code in your job details (' + parse_tax_code(job['code'])['canonical'] + ')', parse_tax_code(job['code']))
    if c['region'] != 'S' and c['valid']:
        t('Scottish rates (an S code)', parse_tax_code('S' + c['canonical']))
    if c['region'] == 'S':
        t('rates for England, Wales and Northern Ireland (no S)', parse_tax_code(c['canonical'][1:]))
    if o['period'] > 1:
        t('the previous period number', c, {'period': o['period'] - 1})
    t('the next period number', c, {'period': o['period'] + 1})
    if o['prior'].get('source') == 'ytd':
        t('the payslips loaded rather than the year-to-date figures', c, {'ledger': True})
    for tr in tries:
        if not tr['code'] or not tr['code']['valid']:
            continue
        prior = {'pay': 0, 'tax': 0} if tr['extra'].get('ledger') else o['prior']
        r = paye_tax({'code': tr['code'], 'freq': o['freq'], 'period': tr['extra'].get('period') or o['period'],
                      'pay': o['taxable'], 'prevPay': prior['pay'], 'prevTax': prior['tax'], 'yearKey': o['yearKey']})
        if r['tax'] is not None and abs(r['tax'] - o['shown']) <= TOL_OK:
            return 'The tax taken (' + money(o['shown']) + ') matches ' + tr['label'] + '.'
    pct = js_round(o['shown'] * 1000 / o['taxable']) / 10 if o['taxable'] else None
    return ('None of the usual reasons reproduces ' + money(o['shown'])
            + (' (' + S(pct) + '% of taxable pay)' if pct is not None else '') + '. Ask payroll how it was worked out.')


def find_ni_cause(slip, o):
    tries = [('J', 'letter J (deferred, 2%)'), ('B', 'letter B (reduced rate, 1.85%)'), ('C', 'letter C (nothing due)'),
             ('X', 'letter X (nothing due)')]
    for letter, label in tries:
        if letter == o['letter']:
            continue
        r = ni_employee({'pay': o['pay'], 'freq': o['freq'], 'letter': letter, 'yearKey': o['yearKey']})
        if abs(r['ni'] - o['shown']) <= TOL_OK:
            return 'The NI taken matches ' + label + '.'
    for f in ['weekly', 'fortnightly', 'fourweekly', 'monthly']:
        if f == o['freq']:
            continue
        r2 = ni_employee({'pay': o['pay'], 'freq': f, 'letter': o['letter'], 'yearKey': o['yearKey']})
        if abs(r2['ni'] - o['shown']) <= TOL_OK:
            return ('The NI taken matches the thresholds for ' + FREQ[f]['label']
                    + ' pay: check the pay frequency payroll has for you.')
    for k in YEARS:
        if k == o['yearKey']:
            continue
        r3 = ni_employee({'pay': o['pay'], 'freq': o['freq'], 'letter': o['letter'], 'yearKey': k})
        same = ni_employee({'pay': o['pay'], 'freq': o['freq'], 'letter': o['letter'], 'yearKey': o['yearKey']})
        if abs(r3['ni'] - o['shown']) <= TOL_OK and r3['ni'] != same['ni']:
            return 'The NI taken matches the ' + RATES[k]['label'] + ' thresholds.'
    return ('None of the usual reasons reproduces ' + money(o['shown'])
            + '. Ask payroll which NI letter and pay frequency they use.')


def find_loan_cause(o):
    for plan in ['plan1', 'plan2', 'plan4', 'plan5', 'pgl']:
        if plan == o['plan']:
            continue
        r = loan_deduction({'pay': o['pay'], 'plan': plan, 'freq': o['freq'], 'yearKey': o['yearKey']})
        if r['amount'] is not None and r['amount'] > 0 and abs(r['amount'] - o['shown']) <= TOL_OK:
            return ('The deduction matches ' + LOAN_LABEL[plan]
                    + '. If that is not your plan, tell payroll and the Student Loans Company.')
    return 'None of the plans reproduces ' + money(o['shown']) + '.'


def find_pension_cause(o):
    for pct in range(1, 11):
        for basis in ['qualifying', 'full']:
            for method in ['net', 'ras']:
                r = pension_deduction({'pay': o['pay'], 'freq': o['freq'],
                                       'pension': {'status': 'enrolled', 'basis': basis, 'eePct': pct, 'method': method}})
                if abs(r['amount'] - o['shown']) <= TOL_OK:
                    return ('The pension taken matches ' + S(pct) + '% of '
                            + ('all pay' if basis == 'full' else 'qualifying earnings')
                            + (' under relief at source (80% taken from pay)' if method == 'ras' else '')
                            + '. Update the scheme details if that is your scheme.')
    return 'No common contribution rate reproduces ' + money(o['shown']) + '.'


def hours_paid(slip):
    h, found = 0, False
    for i in slip['items']:
        if i.get('group') == 'pay' and i.get('type') in ('basic', 'overtime', 'training') and is_num(i.get('units')):
            h += i['units']
            found = True
    return h if found else None


def _shift_order(s):
    return (s.get('date'), s.get('start') or 0)


def leave_year(start, ref):
    """The holiday year containing a date, from its start day ("MM-DD", 1 January by default)."""
    md = start if test(_MMDD, start or '') else '01-01'
    s = ref[:4] + '-' + md
    if s > ref:
        s = S(int(ref[:4]) - 1) + '-' + md
    return {'start': s, 'end': add_days(add_months(s, 12), -1)}


def hours_for_job(job, slips, shifts, person, as_of=None):
    """Hours worked (from shifts) against hours paid (from payslips), the minimum
    wage for each pay period, and holiday."""
    mine = sorted([s for s in shifts if s.get('jobId') == job['id']], key=_shift_order)
    rows, used = [], set()
    for slip in slips:
        pdts = slip_period_dates(slip, job)
        if not pdts:
            continue
        in_p = [s for s in mine if s.get('date') is not None and pdts['start'] <= s['date'] <= pdts['end']]
        for s in in_p:
            used.add(s.get('id'))
        worked = sum_left(s.get('hours') or 0 for s in in_p) if in_p else None
        paid = hours_paid(slip)
        basic = next((i for i in slip['items'] if i.get('type') == 'basic' and i.get('rate')), None)
        rate = basic['rate'] if basic else job.get('rate')
        row = {'slipId': slip['id'], 'payDate': slip.get('payDate'), 'start': pdts['start'], 'end': pdts['end'],
               'stated': pdts['stated'], 'shifts': [s.get('id') for s in in_p], 'worked': worked, 'paid': paid,
               'rate': rate, 'gap': None, 'owed': None, 'verdict': 'info', 'explain': []}
        span = nice_date(pdts['start'], year=False) + ' to ' + nice_date(pdts['end'], year=False)
        if worked is not None and paid is not None:
            row['gap'] = js_round((worked - paid) * 100) / 100
            if abs(row['gap']) < 0.25:
                row['verdict'] = 'ok'
                row['explain'].append('Hours paid match your shifts (' + fmt_hours(paid) + ').')
            elif row['gap'] > 0:
                row['verdict'] = 'differs'
                row['owed'] = js_round(row['gap'] * rate) if rate else None
                row['explain'].append('You worked ' + fmt_hours(worked) + ' in ' + span + ' but were paid for '
                                      + fmt_hours(paid) + ': ' + fmt_hours(row['gap']) + ' short'
                                      + (', about ' + money(row['owed']) + ' at ' + money(rate) + ' an hour'
                                         if row['owed'] else '') + '.')
            else:
                row['verdict'] = 'close'
                row['explain'].append('You were paid for ' + fmt_hours(-row['gap']) + ' more than your shifts show. It may'
                                      ' be holiday, a shift missing from your record, or an overpayment the employer'
                                      ' could ask back.')
        elif worked is None and paid is not None:
            row['explain'].append('No shifts loaded for these dates (' + span + ').')
        elif paid is None and worked is not None:
            row['explain'].append('The payslip does not show hours, so they cannot be compared.')
        _nmw_check(row, slip, job, person, pdts, worked, paid, rate)
        hrs = worked if worked is not None else paid
        hol = pay_of_type(slip, ['holiday'])
        base_pay = pay_of_type(slip, ['basic', 'overtime', 'premium'])
        row['holiday'] = {'paid': hol, 'rolledUpExpected': js_round(base_pay * HOLIDAY_RATE / 100),
                          'accruedHours': hrs * HOLIDAY_RATE / 100 if hrs else None}
        rows.append(row)
    unmatched = [s for s in mine if s.get('id') not in used]
    last_end = max((r['end'] for r in rows), default=None)
    not_yet_paid = [s for s in unmatched if last_end and s['date'] > last_end]
    outside = [s for s in unmatched if not last_end or s['date'] <= last_end]
    totals = {'worked': 0, 'paid': 0, 'owed': 0, 'holidayPaid': 0, 'holidayEarnedHours': 0, 'workedRows': 0}
    for r in rows:
        if r['worked'] is not None:
            totals['worked'] += r['worked']
            totals['workedRows'] += 1
        if r['paid'] is not None:
            totals['paid'] += r['paid']
        if r['owed'] and r['gap'] > 0:
            totals['owed'] += r['owed']
        if r['nmw'] and r['nmw']['short']:
            totals['owed'] += r['nmw']['short']
        totals['holidayPaid'] += r['holiday']['paid']
        if r['holiday']['accruedHours']:
            totals['holidayEarnedHours'] += r['holiday']['accruedHours']
    holiday = _holiday(job, slips, rows, totals, as_of)
    return {'rows': rows, 'notYetPaid': not_yet_paid, 'outside': outside, 'totals': totals, 'holiday': holiday,
            'shifts': mine}


def _nmw_check(row, slip, job, person, pdts, worked, paid, rate):
    """Minimum wage for the pay reference period."""
    age = age_on(person['dob'], pdts['start']) if person and person.get('dob') else None
    nm = nmw_rate(pdts['start'], 17 if age is None else age, job.get('apprentice'))
    nm_unknown = age is None
    hrs = worked if worked is not None else paid
    counted = 0
    for i in slip['items']:
        if i.get('group') != 'pay' or not is_num(i.get('amount')):
            continue
        if i.get('type') in ('basic', 'training', 'other'):
            counted += i['amount']
        elif i.get('type') == 'overtime':
            counted += min(i['amount'], js_round(i['units'] * rate)) if rate and is_num(i.get('units')) else i['amount']
    kinds = job.get('deductionKinds') or {}
    work_deds = [i for i in slip['items'] if i.get('group') == 'ded' and i.get('type') == 'other'
                 and (kinds.get(lc(i['label'])) == 'work'
                      or (not kinds.get(lc(i['label'])) and test(_WORK_DEDUCTION_NMW, i['label'])))]
    wd = sum_left(i.get('amount') or 0 for i in work_deds)
    counted -= wd
    row['nmw'] = {'rate': nm['rate'], 'band': 'age not set, so the lowest rate is used' if nm_unknown else nm['band'],
                  'hours': hrs, 'counted': counted, 'perHour': math.floor(counted / hrs) if hrs else None, 'short': None,
                  'workDeductions': wd, 'ageUnknown': nm_unknown}
    if nm_unknown and hrs and counted < js_round(nmw_rate(pdts['start'], 21, False)['rate'] * hrs):
        row['explain'].append('Add your date of birth under About you: the minimum wage for this pay ('
                              + money(math.floor(counted / hrs)) + ' an hour) depends on your age.')
    if hrs:
        need = js_round(nm['rate'] * hrs)
        with_owed = counted + (row['owed'] if row['owed'] and row['gap'] > 0 else 0)
        if counted + 1 < need <= with_owed + 1:
            row['nmw']['belowUntilPaid'] = True
            row['explain'].append('Until the missing hours are paid, pay for these dates works out at '
                                  + money(math.floor(counted / hrs)) + ' an hour, below the ' + money(nm['rate'])
                                  + ' minimum wage for your age (' + nm['band'] + '). Paying the missing hours puts it'
                                  ' right.')
        elif with_owed + 1 < need:
            row['nmw']['short'] = need - with_owed
            row['verdict'] = 'differs'
            row['explain'].append('Pay that counts for the minimum wage is ' + money(counted) + ' for ' + fmt_hours(hrs)
                                  + ' (' + money(math.floor(counted / hrs)) + ' an hour), below ' + money(nm['rate'])
                                  + ' (' + nm['band'] + ')'
                                  + (': even after the missing hours are paid, ' if row['owed'] and row['gap'] > 0
                                     else ': ') + money(need - with_owed) + ' short.')


_MMDD = jsre(r'^\d\d-\d\d$')
_MARK_END = jsre(r' (X|W1|M1)$')


def _holiday(job, slips, rows, totals, as_of=None):
    irregular = job.get('freq') != 'monthly' or any(hours_paid(s) is not None for s in slips)
    holiday = {'mode': job.get('holiday'), 'paid': totals['holidayPaid'],
               'earnedHours': js_round(totals['holidayEarnedHours'] * 100) / 100, 'verdict': 'info', 'explain': []}
    rate_now = job.get('rate') or (rows[-1]['rate'] if rows else None)
    worth = (' (worth about ' + money(js_round(holiday['earnedHours'] * rate_now)) + ')') if rate_now else ''
    rate_txt = S(HOLIDAY_RATE)
    if job.get('holiday') == 'rolled-up':
        exp = sum_left(r['holiday']['rolledUpExpected'] for r in rows)
        holiday['expected'] = exp
        paid = totals['holidayPaid']
        holiday['verdict'] = ('ok' if verdict_for(paid, exp) == 'ok' or abs(paid - exp) <= len(rows) * 100
                              else 'differs' if paid < exp else 'close')
        holiday['explain'].append('Rolled-up holiday pay should be ' + rate_txt + '% of pay for the hours worked, shown as'
                                  ' its own line: about ' + money(exp) + ' on these payslips; ' + money(paid)
                                  + ' was paid.')
    elif job.get('holiday') == 'accrued':
        holiday['explain'].append('Holiday builds up at ' + rate_txt + '% of hours worked: about '
                                  + fmt_hours(holiday['earnedHours']) + ' on these payslips' + worth + '. Holiday pay of '
                                  + money(totals['holidayPaid']) + ' has been paid so far, so check your balance with'
                                  ' your manager before the holiday year ends.')
    elif irregular and totals['holidayPaid'] == 0 and rows:
        holiday['verdict'] = 'ask'
        holiday['explain'].append('None of these payslips shows holiday pay. Workers on irregular hours build up holiday'
                                  ' at ' + rate_txt + '% of hours worked: about ' + fmt_hours(holiday['earnedHours'])
                                  + ' so far' + worth + '. Ask how your holiday is recorded and when you can take it or'
                                  ' be paid for it.')
    else:
        holiday['explain'].append('Holiday pay on these payslips: ' + money(totals['holidayPaid']) + '.')
    if job.get('holiday') not in ('rolled-up', 'salaried') and (irregular or job.get('holiday') == 'accrued') and rows:
        ref = as_of or rows[-1]['end']
        ly = leave_year(job.get('leaveYearStart'), ref)
        acc, taken, counted = 0, 0, 0
        for r in rows:
            if r['start'] < ly['start'] or r['start'] > ly['end']:
                continue
            h = r['worked'] if r['worked'] is not None else r['paid']
            if h:
                acc += h * HOLIDAY_RATE / 100
                counted += 1
        for s in slips:
            if not s.get('payDate') or s['payDate'] < ly['start'] or s['payDate'] > ly['end']:
                continue
            for i in s['items']:
                if i.get('group') == 'pay' and i.get('type') == 'holiday':
                    if is_num(i.get('units')):
                        taken += i['units']
                    elif rate_now and is_num(i.get('amount')):
                        taken += i['amount'] / rate_now
        acc = js_round(acc * 100) / 100
        taken = js_round(taken * 100) / 100
        bal = js_round((acc - taken) * 100) / 100
        left = days_between(ref, ly['end'])
        holiday['ledger'] = {'start': ly['start'], 'end': ly['end'], 'accrued': acc, 'taken': taken, 'balance': bal,
                             'value': js_round(bal * rate_now) if rate_now else None, 'daysLeft': left,
                             'periods': counted, 'ref': ref}
        if holiday['verdict'] == 'ask':
            holiday['explain'] = ['None of these payslips shows holiday pay, so ask how your holiday is recorded. Workers'
                                  ' on irregular hours build up holiday at ' + rate_txt + '% of the hours they work.']
        else:
            holiday['explain'] = (['Holiday pay of ' + money(totals['holidayPaid']) + ' is on these payslips.']
                                  if totals['holidayPaid'] else [])
        holiday['explain'].append(
            'Your holiday year runs ' + nice_date(ly['start']) + ' to ' + nice_date(ly['end']) + '. On the payslips loaded'
            ' for it you built up about ' + fmt_hours(acc) + ' and took ' + fmt_hours(taken) + ': about ' + fmt_hours(bal)
            + ((' (worth about ' + money(js_round(bal * rate_now)) + ')') if rate_now else '') + ' left'
            + ((', with ' + S(left) + ' day' + ('' if left == 1 else 's') + ' left to take it. Ask now when you can;'
                ' holiday can only be carried over in limited cases.') if bal > 0 and left <= 60 else '.'))
        if bal > 0 and left <= 60 and holiday['verdict'] == 'info':
            holiday['verdict'] = 'ask'
    return holiday
