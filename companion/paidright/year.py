"""The tax year across every job, the whole analysis, and the to-do list with the
messages to send."""
import math

from .checks import check_slip, hours_for_job, slip_period_dates, slip_taxable
from .deductions import loan_deduction, ni_employee, pension_deduction
from .dates import add_days, add_months, days_in_month, dow, nice_date, pad2, period_for, tax_year_key, year_end
from .jscompat import S, is_num, js_round, js_trim, jsre, sum_left, test, truthy
from .money import lc, money
from .paye import annual_tax, paye_tax
from .payslips import item_amount, slip_gross
from .project import job_by_id, latest_date
from .rates import FREQ, HOLIDAY_RATE, RATES, TOL_OK
from .shifts import fmt_hours, fmt_time
from .taxcode import parse_tax_code


# Bank holidays in England and Wales, 2024 to 2029 (GOV.UK, https://www.gov.uk/bank-holidays.json).
BANK_HOLIDAYS = ['2024-01-01', '2024-03-29', '2024-04-01', '2024-05-06', '2024-05-27', '2024-08-26', '2024-12-25',
                 '2024-12-26', '2025-01-01', '2025-04-18', '2025-04-21', '2025-05-05', '2025-05-26', '2025-08-25',
                 '2025-12-25', '2025-12-26', '2026-01-01', '2026-04-03', '2026-04-06', '2026-05-04', '2026-05-25',
                 '2026-08-31', '2026-12-25', '2026-12-28', '2027-01-01', '2027-03-26', '2027-03-29', '2027-05-03',
                 '2027-05-31', '2027-08-30', '2027-12-27', '2027-12-28',
                 '2028-01-03', '2028-04-14', '2028-04-17', '2028-05-01', '2028-05-29', '2028-08-28',
                 '2028-12-25', '2028-12-26', '2029-01-01', '2029-03-30', '2029-04-02', '2029-05-07',
                 '2029-05-28', '2029-08-27', '2029-12-25', '2029-12-26']


def is_working_day(iso):
    d = dow(iso)
    return d != 0 and d != 6 and iso not in BANK_HOLIDAYS


def _working_day_on_or_before(iso):
    d, g = iso, 0
    while not is_working_day(d) and g < 10:
        g += 1
        d = add_days(d, -1)
    return d


def _last_day_of_month(y, m):
    return S(y) + '-' + pad2(m) + '-' + pad2(days_in_month(y, m))


def _last_friday(y, m):
    d = _last_day_of_month(y, m)
    while dow(d) != 5:
        d = add_days(d, -1)
    return d


def payday_pattern(dates):
    """How an employer picks its monthly payday, from the paydays so far."""
    ds = sorted(d for d in (dates or []) if d)
    if len(ds) < 2:
        return {'kind': 'day', 'day': int(ds[0][8:10])} if ds else None
    if all(d == _working_day_on_or_before(_last_friday(int(d[0:4]), int(d[5:7]))) for d in ds):
        return {'kind': 'last-friday'}
    if all(d == _working_day_on_or_before(_last_day_of_month(int(d[0:4]), int(d[5:7]))) for d in ds):
        return {'kind': 'last-working-day'}
    count = {}
    for d in ds:
        k = int(d[8:10])
        count[k] = count.get(k, 0) + 1
    best, bc = 0, -1
    for k in sorted(count):
        if count[k] > bc or (count[k] == bc and k > best):
            bc, best = count[k], k
    return {'kind': 'day', 'day': best}


def _monthly_payday(pattern, y, m):
    if pattern and pattern['kind'] == 'last-friday':
        return _working_day_on_or_before(_last_friday(y, m))
    if pattern and pattern['kind'] == 'last-working-day':
        return _working_day_on_or_before(_last_day_of_month(y, m))
    dim = days_in_month(y, m)
    return _working_day_on_or_before(S(y) + '-' + pad2(m) + '-' + pad2(min(dim, pattern['day'] if pattern else 28)))


def next_paydays(last, freq, until, history=None):
    """The paydays after the last one, up to a date. Monthly paydays follow the employer's
    pattern (a day of the month, the last Friday or the last working day) and move to the
    working day before when they fall on a weekend or bank holiday."""
    out, guard = [], 0
    if freq == 'monthly':
        pattern = payday_pattern(history if history else [last])
        y, m = int(last[0:4]), int(last[5:7])
        while guard < 60:
            guard += 1
            m += 1
            if m > 12:
                m, y = 1, y + 1
            pd = _monthly_payday(pattern, y, m)
            if pd <= last:
                continue
            if pd > until:
                break
            out.append(pd)
        return out
    nominal = last
    while guard < 60:
        guard += 1
        nominal = add_days(nominal, 7 * FREQ[freq]['weeks'])
        d = _working_day_on_or_before(nominal) if nominal in BANK_HOLIDAYS else nominal
        if d > until:
            break
        out.append(d)
    return out


def next_payslip(project, job, as_of):
    """What the next payslip from a job should say, from the shifts not paid yet."""
    person = project.get('person') or {}
    slips = sorted([s for s in project['payslips'] if s.get('jobId') == job['id'] and s.get('payDate')],
                   key=lambda s: s['payDate'])
    last = slips[-1] if slips else None
    if not last or truthy(job.get('stopped')):
        return None
    dates = next_paydays(last['payDate'], job['freq'], add_days(as_of or last['payDate'], 400),
                         [s['payDate'] for s in slips])
    later = [d for d in dates if d > last['payDate']]
    if not later:
        return None
    pay_date = later[0]
    pd = slip_period_dates({'payDate': pay_date, 'totals': {}, 'items': [], 'ytd': {}}, job)
    if last.get('periodEnd'):
        # The payslips print their own dates: the next period starts the day after the last one ended.
        fq = FREQ.get(job['freq']) or FREQ['monthly']
        pd = {'start': add_days(last['periodEnd'], 1),
              'end': add_months(last['periodEnd'], 1) if fq['base'] == 'm' else add_days(last['periodEnd'], 7 * fq['weeks'])}
    shifts = [s for s in project['shifts'] if s.get('jobId') == job['id'] and pd['start'] <= s['date'] <= pd['end']]
    hours = sum_left([s.get('hours') or 0 for s in shifts])
    basic = next((i for i in last['items'] if i.get('type') == 'basic' and i.get('rate')), None)
    rate = job.get('rate') or (basic['rate'] if basic else None)
    notes = []
    ended = bool(as_of) and pd['end'] > as_of
    if shifts and rate:
        gross, basis = js_round(hours * rate), 'shifts'
        notes.append(fmt_hours(hours) + ' from ' + S(len(shifts)) + ' shift' + ('' if len(shifts) == 1 else 's') + ' at '
                     + money(rate) + ' an hour. Premiums, tips and holiday pay are not included.')
        if ended:
            notes.append('The pay period runs to ' + nice_date(pd['end']) + ', so shifts still to come will add to this.')
    else:
        window = {'weekly': 8, 'fortnightly': 4, 'fourweekly': 2, 'monthly': 3}.get(job['freq']) or 3
        recent = [slip_gross(s) or 0 for s in slips[-window:]]
        gross = job['expectedPay'] if is_num(job.get('expectedPay')) else js_round(sum_left(recent) / max(1, len(recent)))
        basis = 'average'
        notes.append('No hourly rate is set, so this uses your recent average pay.' if shifts else
                     'No shifts loaded for ' + nice_date(pd['start'], year=False) + ' to '
                     + nice_date(pd['end'], year=False) + ', so this uses your recent average pay.')
    yk = tax_year_key(pay_date)
    if yk not in RATES:
        return None
    same_year = tax_year_key(last['payDate']) == yk
    prev_pay = prev_tax = 0
    if same_year:
        for s in slips:
            if tax_year_key(s['payDate']) == yk:
                prev_pay += slip_taxable(s, job) or 0
                prev_tax += item_amount(s, 'tax') or 0
        if last['ytd'].get('taxable') is not None:
            prev_pay = last['ytd']['taxable']
        if last['ytd'].get('tax') is not None:
            prev_tax = last['ytd']['tax']
    else:
        notes.append('This is the first payday of the ' + RATES[yk]['label'] + ' tax year, so the year starts again.')
    code = parse_tax_code(last.get('code') or job.get('code'))
    pen = pension_deduction({'pay': gross, 'basicPay': gross, 'freq': job['freq'], 'pension': job.get('pension')})
    taxable = gross - (pen['amount'] if job.get('pension') and job['pension'].get('method') != 'ras' else 0)
    tax = paye_tax({'code': code, 'freq': job['freq'], 'period': period_for(job['freq'], pay_date), 'pay': taxable,
                    'prevPay': prev_pay, 'prevTax': prev_tax, 'yearKey': yk})['tax'] if code['valid'] else 0
    ni = ni_employee({'pay': gross, 'freq': job['freq'], 'letter': last.get('niLetter') or job.get('niLetter'),
                      'yearKey': yk})['ni'] or 0
    plan = job['plan'] if job.get('plan') and job['plan'] != 'none' else (person.get('loanPlan') or 'none')
    sl = (loan_deduction({'pay': gross, 'plan': plan, 'freq': job['freq'], 'yearKey': yk})['amount'] or 0) \
        if plan != 'none' and not truthy(person.get('studying')) else 0
    net = gross - tax - ni - sl - pen['amount']
    if tax < 0:
        notes.append('The tax is a refund of ' + money(-tax) + ' through your pay: your code gives back allowance you did'
                     ' not use earlier in the year.')
    return {'jobId': job['id'], 'name': job['name'], 'payDate': pay_date, 'start': pd['start'], 'end': pd['end'],
            'shifts': len(shifts), 'hours': js_round(hours * 100) / 100, 'rate': rate, 'basis': basis, 'gross': gross,
            'tax': tax, 'ni': ni, 'sl': sl, 'pension': pen['amount'], 'net': net,
            'code': code['canonical'] if code['valid'] else (last.get('code') or job.get('code')), 'notes': notes}


_D_KIND = jsre(r'^D')
_WINDOW = {'weekly': 8, 'fortnightly': 4, 'fourweekly': 2, 'monthly': 3}


def year_summary(project, year_key, as_of):
    """Every job's pay and tax for one tax year, projected to 5 April, against what
    is owed on the total; with what the codes are doing and a suggested split."""
    person = project.get('person') or {}
    r = RATES.get(year_key)
    if not r:
        return None
    region = 'S' if person.get('region') == 'S' else 'rUK'
    end = year_end(year_key)
    jobs = []
    tot = {'taxable': 0, 'tax': 0, 'ni': 0, 'sl': 0, 'pension': 0, 'gross': 0, 'projTaxable': 0, 'projTax': 0}
    for job in project['jobs']:
        slips = sorted([s for s in project['payslips'] if s.get('jobId') == job['id'] and s.get('payDate')
                        and tax_year_key(s['payDate']) == year_key], key=lambda s: s['payDate'])
        if not slips:
            continue
        t = {'taxable': 0, 'tax': 0, 'ni': 0, 'sl': 0, 'pension': 0, 'gross': 0}
        for s in slips:
            t['taxable'] += slip_taxable(s, job) or 0
            t['tax'] += item_amount(s, 'tax') or 0
            t['ni'] += item_amount(s, 'ni') or 0
            t['sl'] += (item_amount(s, 'sl') or 0) + (item_amount(s, 'pgl') or 0)
            t['pension'] += item_amount(s, 'pension') or 0
            t['gross'] += slip_gross(s) or 0
        last = slips[-1]
        notes = []
        if last['ytd'].get('taxable') is not None and abs(last['ytd']['taxable'] - t['taxable']) > 100:
            notes.append("Using the latest payslip's taxable pay to date (" + money(last['ytd']['taxable'])
                         + ') rather than the sum of the payslips loaded (' + money(t['taxable']) + ').')
            t['taxable'] = last['ytd']['taxable']
        if last['ytd'].get('tax') is not None and abs(last['ytd']['tax'] - t['tax']) > 100:
            notes.append("Using the latest payslip's tax to date (" + money(last['ytd']['tax']) + ').')
            t['tax'] = last['ytd']['tax']
        code_now = parse_tax_code(last.get('code') or job.get('code'))
        recent = [slip_taxable(s, job) or 0 for s in slips[-(_WINDOW.get(job.get('freq')) or 3):]]
        avg = js_round(sum_left(recent) / len(recent)) if recent else 0
        per = 0 if job.get('stopped') else (job['expectedPay'] if is_num(job.get('expectedPay')) else avg)
        until = job['left'] if job.get('left') and job['left'] < end else end
        future = [] if job.get('stopped') else next_paydays(last['payDate'], job.get('freq'), until,
                                                            [s['payDate'] for s in slips])
        cum_pay, cum_tax = t['taxable'], t['tax']
        for d in future:
            res = paye_tax({'code': code_now, 'freq': job.get('freq'), 'period': period_for(job.get('freq'), d),
                            'pay': per, 'prevPay': cum_pay, 'prevTax': cum_tax, 'yearKey': year_key})
            cum_pay += per
            cum_tax += res['tax'] or 0
        jobs.append({'job': job, 'slips': len(slips), 'last': last, 'totals': t, 'code': code_now, 'perPeriod': per,
                     'avg': avg, 'future': len(future), 'nextPay': future[0] if future else None,
                     'projTaxable': cum_pay, 'projTax': cum_tax, 'notes': notes})
        for k in ('taxable', 'tax', 'ni', 'sl', 'pension', 'gross'):
            tot[k] += t[k]
        tot['projTaxable'] += cum_pay
        tot['projTax'] += cum_tax
    other = person.get('otherIncome') or 0
    earlier = [e for e in (person.get('earlier') or []) if e and e.get('yearKey') == year_key]
    earlier_pay = sum(e.get('pay') or 0 for e in earlier)
    earlier_tax = sum(e.get('tax') or 0 for e in earlier)
    tot['taxable'] += earlier_pay
    tot['tax'] += earlier_tax
    tot['projTaxable'] += earlier_pay
    tot['projTax'] += earlier_tax
    allowance = person['allowance'] if is_num(person.get('allowance')) else r['pa']
    liab_now = annual_tax(tot['taxable'] + other, year_key, region, allowance)
    liab_year = annual_tax(tot['projTaxable'] + other, year_key, region, allowance)
    over_now = tot['tax'] - liab_now['tax']
    over_year = tot['projTax'] - liab_year['tax']
    out = {'yearKey': year_key, 'label': r['label'], 'region': region, 'asOf': as_of, 'jobs': jobs, 'totals': tot,
           'other': other, 'allowance': allowance * 100, 'earlier': earlier, 'earlierPay': earlier_pay,
           'earlierTax': earlier_tax, 'liabilityNow': liab_now['tax'],
           'liabilityYear': liab_year['tax'], 'overNow': over_now, 'overYear': over_year, 'findings': [], 'split': None}
    _year_findings(out, jobs, allowance, region, over_now, over_year, person, tot)
    return out


def _year_findings(out, jobs, allowance, region, over_now, over_year, person, tot):
    findings = out['findings']
    no_code = [j for j in jobs if not j['code']['valid']]
    if no_code:
        findings.append({'kind': 'no-code', 'verdict': 'ask',
                         'text': 'No tax code for ' + ' and '.join(j['job']['name'] for j in no_code) + ': add it in the'
                                 ' job details (it is on every payslip and in the HMRC app) to see whether the year will'
                                 ' come out right.'})
        return
    full_codes = [j for j in jobs if j['code']['valid'] and j['code']['kind'] == 'L'
                  and j['code']['number'] * 10 >= allowance - 10]
    br_jobs = [j for j in jobs if j['code']['valid'] and (j['code']['kind'] in ('BR', '0T') or test(_D_KIND, j['code']['kind']))]
    non_cum = [j for j in jobs if j['code']['valid'] and not j['code']['cumulative']]
    if len(full_codes) >= 2:
        findings.append({'kind': 'double-allowance', 'verdict': 'differs',
                         'text': 'Two jobs are both using the full personal allowance ('
                                 + ', '.join(j['job']['name'] + ' ' + j['code']['canonical'] for j in full_codes)
                                 + '). Too little tax is being taken, and HMRC will want it back. Tell HMRC about both jobs.'})
    if jobs and len(br_jobs) == len(jobs) and over_year > 0:
        findings.append({'kind': 'no-allowance', 'verdict': 'differs',
                         'text': 'No job is using your personal allowance ('
                                 + ', '.join(j['job']['name'] + ' ' + j['code']['canonical'] for j in br_jobs)
                                 + '). Ask HMRC to give your allowance to your main job.'})
    for j in non_cum:
        findings.append({'kind': 'non-cumulative', 'verdict': 'ask', 'jobId': j['job']['id'],
                         'text': j['job']['name'] + ' is using ' + j['code']['canonical'] + ', a week 1 or month 1 basis.'
                                 ' Any allowance you did not use earlier in the year is not being given back. If you gave'
                                 ' them a P45, or HMRC has a cumulative code for you, ask payroll to switch.'})
    if len(jobs) >= 2 and over_year > 2000:
        order = sorted(jobs, key=lambda j: (0 if j['code']['kind'] == 'L' else 1, -j['projTaxable']))
        left, split = max(0, allowance - math.ceil(out['earlierPay'] / 100)), []
        for i, j in enumerate(order):
            last = i == len(order) - 1
            want = math.ceil(max(0, j['projTaxable']) / 100 / 10) * 10 + (0 if last else 200)
            give = left if last else min(left, want)
            left -= give
            num = math.floor(give / 10)
            pre = 'S' if region == 'S' else ''
            split.append({'jobId': j['job']['id'], 'name': j['job']['name'], 'allowance': give * 100,
                          'code': pre + S(num) + 'L' if num > 0 else pre + 'BR', 'projTaxable': j['projTaxable']})
        out['split'] = split
        findings.append({'kind': 'split', 'verdict': 'differs',
                         'text': 'At this rate about ' + money(over_year) + ' too much tax will be taken by 5 April. Ask'
                                 ' HMRC to split your allowance: ' + ', '.join(s['name'] + ' ' + s['code'] for s in split)
                                 + '.' + ((' The ' + money(out['earlierPay']) + ' you were paid in jobs you have left'
                                           ' already used part of it.') if out['earlierPay'] else '')})
    elif over_year > 2000:
        findings.append({'kind': 'over', 'verdict': 'differs',
                         'text': 'At this rate about ' + money(over_year) + ' too much tax will be taken by 5 April. Check'
                                 ' your tax code with HMRC.'})
    elif over_year < -2000:
        findings.append({'kind': 'under', 'verdict': 'differs',
                         'text': 'At this rate about ' + money(-over_year) + ' too little tax will be taken by 5 April.'
                                 " HMRC usually collects it through next year's tax code; telling them now avoids a bigger"
                                 ' bill.'})
    elif jobs:
        findings.append({'kind': 'on-track', 'verdict': 'ok',
                         'text': 'Tax for the year looks about right: within ' + money(max(abs(over_year), 2000))
                                 + ' of what you owe.'})
    if over_now > 2000 and jobs:
        findings.append({'kind': 'stop-now', 'verdict': 'info',
                         'text': 'If you stopped working now and earned nothing else this tax year, you would be owed about '
                                 + money(over_now) + '. You can claim it with form P50 (or wait for HMRC to send a P800'
                                 ' after 5 April).'})
    if person.get('studying') and tot['sl'] > 0:
        findings.append({'kind': 'slc', 'verdict': 'differs',
                         'text': money(tot['sl']) + ' of student loan repayments were taken while you are studying. The'
                                 ' Student Loans Company refunds repayments taken before the April after you leave.'})


def analyse(project, opts=None):
    """Everything at once: every payslip checked, hours per job, each tax year, the to-do list."""
    opts = opts or {}
    person = project.get('person') or {}
    settings = project.get('settings')
    as_of = (settings.get('asOf') if settings else None) or opts.get('asOf') or latest_date(project) or '2026-12-12'
    out = {'asOf': as_of, 'jobs': [], 'slips': {}, 'years': {}, 'actions': [],
           'counts': {'slips': len(project['payslips']), 'shifts': len(project['shifts']), 'problems': 0, 'asks': 0,
                      'ok': 0}}
    for job in project['jobs']:
        slips = sorted([s for s in project['payslips'] if s.get('jobId') == job['id']], key=lambda s: s.get('payDate') or '')
        by_year = {}
        for s in slips:
            yk = tax_year_key(s['payDate']) if s.get('payDate') else 'unknown'
            chk = check_slip(s, job, {'person': person, 'earlier': list(by_year.get(yk) or [])})
            out['slips'][s['id']] = chk
            by_year.setdefault(yk, []).append(s)
            if chk['overall'] in ('differs', 'missing'):
                out['counts']['problems'] += 1
            elif chk['overall'] == 'ask':
                out['counts']['asks'] += 1
            else:
                out['counts']['ok'] += 1
        out['jobs'].append({'job': job, 'slips': slips, 'hours': hours_for_job(job, slips, project['shifts'], person, as_of)})
    years = {}
    for s in project['payslips']:
        if s.get('payDate') and tax_year_key(s['payDate']) in RATES:
            years[tax_year_key(s['payDate'])] = True
    for e in (person.get('earlier') or []):
        if e and e.get('yearKey') in RATES:
            years[e['yearKey']] = True
    for yk in sorted(years):
        out['years'][yk] = year_summary(project, yk, as_of)
    out['currentYear'] = (sorted(years)[-1] if years else None) or tax_year_key(as_of)
    out['actions'] = build_actions(project, out)
    out['headline'] = headline(project, out)
    out['unassignedShifts'] = len([s for s in project['shifts'] if not s.get('jobId')])
    out['next'] = [n for n in (next_payslip(project, j, as_of) for j in project['jobs']) if n]
    return out


_WS_RUN = jsre(r'\s+')
_HOLIDAY_START = jsre(r'^None of these payslips shows holiday pay\. ')
_HMRC_KINDS = ('split', 'no-allowance', 'over', 'under', 'double-allowance')


def _slip_items(an, s, items):
    chk = an['slips'].get(s['id'])
    if not chk:
        return
    when = nice_date(s['payDate'])
    on = nice_date(s['payDate'], year=False)
    for l in chk['lines']:
        bad = l['verdict'] in ('differs', 'missing')
        why = (l.get('cause') or '').replace(' Ask payroll how it was worked out.', ' How was it worked out?').replace(
            ' Ask payroll which NI letter and pay frequency they use.', ' Which NI letter and pay frequency do you use for me?')
        if l['key'] == 'tax' and bad:
            items.append({'kind': 'tax', 'slipId': s['id'], 'amount': l['diff'],
                          'text': 'Payslip ' + when + ': tax taken ' + money(l['shown'] or 0) + ', but '
                                  + money(l['expected']) + ' looks right for code ' + S(l.get('code')) + '. ' + why,
                          'short': 'The tax on my ' + on + ' payslip looks wrong: ' + money(l['shown'] or 0) + ' taken, '
                                   + money(l['expected']) + ' expected for code ' + S(l.get('code')) + '.',
                          'evidence': list(l['explain'])})
        if l['key'] == 'ni' and bad:
            items.append({'kind': 'ni', 'slipId': s['id'], 'amount': l['diff'],
                          'text': 'Payslip ' + when + ': National Insurance ' + money(l['shown'] or 0) + ', but '
                                  + money(l['expected']) + ' looks right. ' + why,
                          'short': 'The NI on my ' + on + ' payslip looks wrong: ' + money(l['shown'] or 0) + ' taken, '
                                   + money(l['expected']) + ' expected.',
                          'evidence': list(l['explain'][:1])})
        if l['key'] == 'pay' and l['verdict'] == 'differs':
            items.append({'kind': 'pay', 'slipId': s['id'], 'amount': None,
                          'text': 'Payslip ' + when + ': ' + ' '.join(l['explain']),
                          'short': 'My pay lines on the ' + on + ' payslip do not add up: ' + l['explain'][0]})
        if l['key'] == 'net' and l['verdict'] == 'differs':
            items.append({'kind': 'net', 'slipId': s['id'], 'amount': l['diff'],
                          'text': 'Payslip ' + when + ': take-home pay is ' + money(l['shown']) + ' but the lines add up to '
                                  + money(l['expected']) + '.',
                          'short': 'My ' + on + ' take-home is ' + money(l['shown']) + ' but the lines add up to '
                                   + money(l['expected']) + '.',
                          'evidence': list(l['explain'])})
        if l['key'] == 'pension' and l['verdict'] == 'differs' and l.get('shown') is not None:
            items.append({'kind': 'pension', 'slipId': s['id'], 'amount': l['diff'],
                          'text': 'Payslip ' + when + ': pension ' + money(l['shown']) + ', but ' + money(l['expected'])
                                  + ' matches the scheme details. ' + (l.get('cause') or ''),
                          'short': 'The pension on my ' + on + ' payslip is ' + money(l['shown']) + '; I expected '
                                   + money(l['expected']) + '.',
                          'evidence': list(l['explain'])})
        if l['key'] == 'pension' and l.get('aeDue'):
            items.append({'kind': 'ae', 'slipId': s['id'], 'amount': None, 'once': 'ae',
                          'text': 'I earn over the automatic enrolment trigger and am 22 or over. Please confirm when I'
                                  ' will be enrolled in the workplace pension.',
                          'short': 'When will I be put into the workplace pension? I earn over the trigger and I am 22 or'
                                   ' over.'})
        if l['key'] == 'other' and l['verdict'] == 'ask':
            items.append({'kind': 'deduction', 'slipId': s['id'], 'amount': None, 'once': 'ded:' + lc(l['deductionLabel']),
                          'text': 'What is the "' + l['deductionLabel'] + '" deduction (' + money(l['shown']) + ' on '
                                  + when + '), and where did I agree to it?',
                          'short': 'What is the ' + money(l['shown']) + ' "' + l['deductionLabel'] + '" taken on ' + on + '?'})
        if l['key'] == 'sl' and bad and l.get('shown') is not None and l.get('expected') is not None \
                and abs(l['shown'] - l['expected']) > TOL_OK:
            items.append({'kind': 'loan', 'slipId': s['id'], 'amount': l['diff'],
                          'text': 'Payslip ' + when + ': student loan ' + money(l['shown']) + ' taken, but '
                                  + money(l['expected']) + ' looks right for my pay. ' + (l.get('cause') or ''),
                          'short': 'The student loan on my ' + on + ' payslip is ' + money(l['shown']) + '; I expected '
                                   + money(l['expected']) + '.',
                          'evidence': list(l['explain'])})
        if l['key'] == 'sl' and l.get('studying'):
            items.append({'kind': 'sl', 'slipId': s['id'], 'amount': l['shown'],
                          'text': 'Student loan of ' + money(l['shown']) + ' taken on ' + when + ' while I am still studying.'})


def build_actions(project, an):
    """The to-do list: who to contact about what, with the money at stake."""
    acts = []
    person = project.get('person') or {}
    settings = project.get('settings') or {}
    inc, exc = settings.get('include') or {}, settings.get('exclude') or {}
    shift_by_id = {x['id']: x for x in project['shifts']}
    slip_by_id = {x['id']: x for x in project['payslips']}
    for jr in an['jobs']:
        job, items = jr['job'], []
        for s in jr['slips']:
            _slip_items(an, s, items)
        for h in jr['hours']['rows']:
            if not ((h['gap'] is not None and h['gap'] > 0 and h['verdict'] == 'differs' and h['owed'])
                    or (h['nmw'] and h['nmw']['short'])):
                continue
            s = slip_by_id[h['slipId']]
            shift_lines = [nice_date(x['date'], day=True, year=False)
                           + ((', ' + fmt_time(x['start']) + ' to ' + fmt_time(x['end']))
                              if is_num(x.get('start')) and is_num(x.get('end')) else '')
                           + ((', ' + S(x['breakMins']) + ' min break') if x.get('breakMins') else '')
                           + ': ' + fmt_hours(x.get('hours'))
                           for x in sorted([shift_by_id[i] for i in h['shifts'] if i in shift_by_id],
                                           key=lambda x: (x['date'], x.get('start') or 0))]
            if h['gap'] is not None and h['gap'] > 0 and h['verdict'] == 'differs' and h['owed']:
                items.append({'kind': 'hours', 'slipId': h['slipId'], 'amount': h['owed'],
                              'text': nice_date(h['start'], year=False) + ' to ' + nice_date(h['end']) + ' (paid '
                                      + nice_date(s['payDate']) + '): my shifts add up to ' + fmt_hours(h['worked'])
                                      + ' but I was paid for ' + fmt_hours(h['paid']) + '. Please pay the missing '
                                      + fmt_hours(h['gap']) + ' (' + money(h['owed']) + ').',
                              'short': 'Week of ' + nice_date(h['start'], year=False) + ' (paid '
                                       + nice_date(s['payDate'], year=False) + '): I worked ' + fmt_hours(h['worked'])
                                       + ' but was paid for ' + fmt_hours(h['paid']) + ', so ' + money(h['owed'])
                                       + ' is missing.',
                              'evidence': ['My shifts:'] + shift_lines})
            if h['nmw'] and h['nmw']['short']:
                items.append({'kind': 'nmw', 'slipId': h['slipId'], 'amount': h['nmw']['short'],
                              'text': nice_date(h['start'], year=False) + ' to ' + nice_date(h['end'])
                                      + ': my pay works out at ' + money(h['nmw']['perHour']) + ' an hour, below the '
                                      + money(h['nmw']['rate']) + ' minimum wage for my age. Please make up the '
                                      + money(h['nmw']['short']) + '.',
                              'short': 'For ' + nice_date(h['start'], year=False) + ' to ' + nice_date(h['end'], year=False)
                                       + ' my pay works out below the minimum wage: ' + money(h['nmw']['short'])
                                       + ' short.',
                              'evidence': ['My shifts:'] + shift_lines})
        holiday = jr['hours']['holiday']
        if holiday['verdict'] in ('ask', 'differs'):
            text = _HOLIDAY_START.sub('None of my payslips shows holiday pay. ', ' '.join(holiday['explain']), count=1)
            text = text.replace('Ask how your holiday is recorded and when you can take it or be paid for it.',
                                'How is my holiday recorded, and when can I take it or be paid for it?', 1)
            worked = jr['hours']['totals']['worked'] or jr['hours']['totals']['paid']
            lg = holiday.get('ledger')
            if lg:
                text = (('' if jr['hours']['totals']['holidayPaid'] else 'None of my payslips shows holiday pay. ')
                        + 'By my count I have built up about ' + fmt_hours(lg['accrued']) + ' of holiday ('
                        + S(HOLIDAY_RATE) + '% of the hours I worked) in the holiday year to ' + nice_date(lg['end'])
                        + ((' and taken ' + fmt_hours(lg['taken'])) if lg['taken'] else '') + ', leaving about '
                        + fmt_hours(lg['balance']) + ((' (about ' + money(lg['value']) + ')') if lg['value'] else '')
                        + '. How is my holiday recorded, and when can I take it before the holiday year ends?')
            if lg and lg['balance'] > 0 and lg['daysLeft'] <= 60:
                short = ('I have about ' + fmt_hours(lg['balance']) + ' of holiday left and the holiday year ends '
                         + nice_date(lg['end'], year=False) + '. When can I take it?'
                         + ('' if jr['hours']['totals']['holidayPaid'] else ' None of my payslips show holiday pay.'))
            else:
                short = ('How is my holiday recorded? None of my payslips show holiday pay, and I have worked about '
                         + fmt_hours(worked) + ' so far.')
            items.append({'kind': 'holiday', 'amount': None, 'text': text, 'short': short, 'evidence': []})
        seen_once, kept = set(), []
        for it in items:
            if it.get('once'):
                if it['once'] in seen_once:
                    continue
                seen_once.add(it['once'])
            kept.append(it)
        items = kept
        last_chk = an['slips'].get(jr['slips'][-1]['id']) if jr['slips'] else None
        if last_chk and any(l['key'] == 'pension' and l.get('canOptIn') for l in last_chk['lines']):
            items.append({'kind': 'optin', 'amount': None, 'optional': True,
                          'text': 'I would like to know how to join the workplace pension (I earn above the lower limit, so'
                                  ' you would pay in too).', 'short': 'How do I join the workplace pension?'})
        for it in items:
            it['id'] = job['id'] + ':' + it['kind'] + ':' + (it.get('once') or it.get('slipId') or '')
            it['chosen'] = truthy(inc.get(it['id'])) if it.get('optional') else not truthy(exc.get(it['id']))
        payroll_items = [i for i in items if i['kind'] != 'sl']
        real = [i for i in payroll_items if not i.get('optional')]
        if payroll_items:
            chosen = [i for i in payroll_items if i['chosen']]
            owed = sum_left((i.get('amount') or 0) for i in chosen if i['kind'] in ('hours', 'nmw'))
            acts.append({'id': 'payroll-' + job['id'], 'who': 'payroll', 'jobId': job['id'],
                         'title': 'Ask ' + job['name'] + ' payroll', 'items': payroll_items, 'owed': owed,
                         'priority': 1 if real else 3, 'message': payroll_message(person, job, chosen) if chosen else None,
                         'short': short_message(person, job, chosen) if chosen else None})
        sl_items = [i for i in items if i['kind'] == 'sl']
        if sl_items:
            acts.append({'id': 'slc-' + job['id'], 'who': 'slc', 'jobId': job['id'],
                         'title': 'Ask the Student Loans Company for a refund', 'items': sl_items,
                         'owed': sum_left(i.get('amount') or 0 for i in sl_items), 'priority': 2,
                         'message': slc_message(person, job, sl_items)})
    ys = an['years'].get(an['currentYear'])
    if ys:
        hm = [f for f in ys['findings'] if f['kind'] in _HMRC_KINDS]
        if hm:
            acts.append({'id': 'hmrc', 'who': 'hmrc', 'title': 'Ask HMRC to correct your tax code',
                         'items': [{'kind': f['kind'], 'text': f['text'], 'amount': None if f['kind'] == 'under'
                                    else ys['overYear']} for f in hm],
                         'owed': ys['overYear'] if ys['overYear'] > 0 else 0, 'priority': 1,
                         'message': hmrc_message(person, ys)})
        for f in ys['findings']:
            if f['kind'] != 'non-cumulative':
                continue
            a = next((x for x in acts if x['who'] == 'payroll' and x.get('jobId') == f['jobId']), None)
            it = {'kind': 'code', 'id': f['jobId'] + ':code:', 'chosen': not truthy(exc.get(f['jobId'] + ':code:')),
                  'text': 'My tax code is on a week 1 or month 1 basis. If HMRC has sent you a cumulative code for me,'
                          ' please switch to it so unused allowance from earlier in the year is given back.',
                  'short': 'My tax code is on a week 1 or month 1 basis. Could you check whether HMRC has sent a cumulative'
                           ' one?'}
            if a:
                a['items'].append(it)
                ch = [i for i in a['items'] if i['chosen']]
                a['message'] = payroll_message(person, job_by_id(project, f['jobId']), ch) if ch else None
                a['short'] = short_message(person, job_by_id(project, f['jobId']), ch) if ch else None
            else:
                j = job_by_id(project, f['jobId'])
                acts.append({'id': 'payroll-' + f['jobId'], 'who': 'payroll', 'jobId': f['jobId'],
                             'title': 'Ask ' + j['name'] + ' payroll', 'items': [it], 'owed': 0, 'priority': 2,
                             'message': payroll_message(person, j, [it]) if it['chosen'] else None,
                             'short': short_message(person, j, [it]) if it['chosen'] else None})
    for a in acts:
        for i, it in enumerate(a['items']):
            if not it.get('id'):
                it['id'] = a['id'] + ':' + it['kind'] + ':' + S(i)
                it['chosen'] = not truthy(exc.get(it['id']))
        if a['who'] != 'payroll' and not any(i['chosen'] for i in a['items']):
            a['message'] = None
    acts.sort(key=lambda a: (a['priority'], -(a['owed'] or 0)))
    return acts


def sign_off(person):
    return 'Thanks,\n' + (person.get('name') or '[your name]')


def payroll_message(person, job, items):
    lines = ['Hello,', '', 'I have checked my recent payslips from ' + job['name'] + ' and have '
             + ('a question' if len(items) == 1 else S(len(items)) + ' questions') + ':', '']
    for i, it in enumerate(items):
        lines.append(S(i + 1) + '. ' + js_trim(_WS_RUN.sub(' ', it['text'])))
    detail = [(i + 1, it.get('evidence') or []) for i, it in enumerate(items) if it.get('evidence')]
    if detail:
        lines += ['', 'The details:']
        for n, ev in detail:
            lines += ['', S(n) + '.'] + ['   ' + e for e in ev]
    lines += ['', 'Could you let me know, and correct anything that is wrong on my next payslip?', '', sign_off(person)]
    return {'subject': 'Questions about my payslips', 'body': '\n'.join(lines)}


def short_message(person, job, items):
    """The short version, for a chat message to a manager (WhatsApp, Teams or a staff app)."""
    lines = ['Hi, ' + ('a quick question' if len(items) == 1 else S(len(items)) + ' quick questions') + ' about my pay at '
             + job['name'] + ':']
    for i, it in enumerate(items):
        lines.append(((S(i + 1) + ') ') if len(items) > 1 else '') + js_trim(_WS_RUN.sub(' ', it.get('short') or it['text'])))
    lines.append('Thanks' + ((', ' + person['name'].split(' ')[0]) if person.get('name') else '') + '.')
    return '\n'.join(lines)


def hmrc_message(person, ys):
    lines = ['I would like to update my tax code for ' + ys['label'] + '.', '']
    for j in ys['jobs']:
        lines.append('- ' + j['job']['name'] + ': code ' + j['code'].get('canonical', 'undefined') + ', taxable pay so far '
                     + money(j['totals']['taxable']) + ', expected about ' + money(j['projTaxable'])
                     + ' for the whole year.')
    for e in ys.get('earlier') or []:
        lines.append('- ' + (e.get('name') or 'A job I have left') + ' (from my P45 or P60): pay ' + money(e.get('pay') or 0)
                     + ', tax ' + money(e.get('tax') or 0) + '.')
    if ys['split']:
        lines += ['', 'My personal allowance is not being used in full, so too much tax is being taken (about '
                  + money(ys['overYear']) + ' by 5 April at this rate). Please split it between my jobs, for example:']
        for s in ys['split']:
            lines.append('- ' + s['name'] + ': ' + s['code'] + ' (about ' + money(s['allowance'], whole=True)
                         + ' of allowance)')
    else:
        for f in ys['findings']:
            if f['verdict'] == 'differs':
                lines += ['', f['text']]
    lines += ['', 'You can do this in the HMRC app or your personal tax account ("Check your Income Tax for the current'
              ' year"), or by phone. Have your National Insurance number and your employers\' PAYE references (on your'
              ' payslips) ready.']
    return {'subject': 'Tax code for ' + ys['label'], 'body': '\n'.join(lines)}


def slc_message(person, job, items):
    total = sum_left(i.get('amount') or 0 for i in items)
    lines = ['Hello,', '', 'I am still studying, but my employer ' + job['name'] + ' has taken student loan repayments'
             ' from my pay:', '']
    for it in items:
        lines.append('- ' + it['text'])
    lines += ['', 'That is ' + money(total) + ' in total. As my repayments should not start until the April after I'
              ' leave my course, please refund these and let my employer know.', '', sign_off(person)]
    return {'subject': 'Refund of student loan repayments taken while studying', 'body': '\n'.join(lines)}


def headline(project, an):
    ys = an['years'].get(an['currentYear'])
    owed_pay = sum_left(a.get('owed') or 0 for a in an['actions'] if a['who'] == 'payroll')
    return {'tax': ys['overYear'] if ys else 0, 'owedPay': owed_pay, 'slips': len(project['payslips']),
            'jobs': len(project['jobs']), 'problems': an['counts']['problems']}
