"""National Insurance, student loans, workplace pensions and the minimum wage,
each worked out for one pay period. Amounts in pence."""
import math

from .jscompat import S, floor_div, is_num, js_round
from .money import money
from .rates import AE_PERIOD, FREQ, LOAN_LABEL, NI_LETTERS, NMW, RATES, freq_info


def _unit(freq):
    """FREQ[freq || 'monthly'].unit"""
    return FREQ[freq or 'monthly']['unit']


def ni_thresholds(year_key, freq):
    r = (RATES.get(year_key) or RATES['2026-27'])['ni']
    f = freq_info(freq)

    def per(t):
        return t['m'] * 100 if f['base'] == 'm' else t['w'] * 100 * f['weeks']
    return {'lel': per(r['lel']), 'pt': per(r['pt']), 'uel': per(r['uel'])}


def round_half_down(x):
    f = math.floor(x)
    return f + 1 if x - f > 0.5 + 1e-9 else f


def ni_employee(o):
    """Employee Class 1 NI for one payday: o = {'pay', 'freq', 'letter', 'yearKey'}."""
    letter = (o.get('letter') or 'A').upper()
    rates = NI_LETTERS.get(letter)
    th = ni_thresholds(o.get('yearKey'), o.get('freq'))
    pay = o.get('pay') or 0
    steps = []
    if not rates:
        return {'ni': None, 'steps': ['NI letter ' + letter + ' is not one HMRC uses, so NI cannot be checked.']}
    main = max(0, min(pay, th['uel']) - th['pt'])
    upper = max(0, pay - th['uel'])
    ni = round_half_down(main * rates[0] / 10000 + upper * rates[1] / 10000)
    if pay <= th['pt']:
        steps.append('Pay of ' + money(pay) + ' is not above the ' + money(th['pt']) + ' primary threshold for one '
                     + _unit(o.get('freq')) + ', so no NI is due.'
                     + (' Earnings above ' + money(th['lel']) + ' still count towards your state pension.'
                        if pay >= th['lel'] else ''))
    else:
        steps.append(S(rates[0] / 100) + '% of ' + money(main) + ' (pay between ' + money(th['pt']) + ' and '
                     + money(th['uel']) + ')'
                     + (' + ' + S(rates[1] / 100) + '% of ' + money(upper) + ' above ' + money(th['uel']) if upper else '')
                     + ' = ' + money(ni) + ' (letter ' + letter + ').')
    steps.append('NI is worked out on each payday on its own, and separately in each job: it is never refunded at the'
                 ' end of the year.')
    return {'ni': ni, 'steps': steps, 'thresholds': th}


def loan_threshold(year_key, plan, freq):
    r = RATES.get(year_key) or RATES['2026-27']
    annual = r['loans'].get(plan)
    if annual is None:
        return None
    f = freq_info(freq)
    if f['base'] == 'm':
        return floor_div(annual * 100, 12)
    return floor_div(annual * 100, 52) * f['weeks']


def loan_deduction(o):
    """Student or postgraduate loan for one payday: o = {'pay', 'plan', 'freq', 'yearKey'}."""
    plan = o.get('plan')
    if not plan or plan == 'none':
        return {'amount': 0, 'steps': ['No loan set for this job.']}
    label = LOAN_LABEL.get(plan, 'undefined')
    thr = loan_threshold(o.get('yearKey'), plan, o.get('freq'))
    if thr is None:
        year_label = (RATES.get(o.get('yearKey')) or {}).get('label', 'undefined')
        return {'amount': None, 'steps': [label + ' deductions do not start until April 2026, so none are due in '
                                          + year_label + '.'], 'notYet': True}
    pct = 6 if plan == 'pgl' else 9
    pay = o.get('pay') or 0
    amount = floor_div((pay - thr) * pct, 10000) * 100 if pay > thr else 0
    if pay > thr:
        step = (S(pct) + '% of pay above the ' + label + ' threshold of ' + money(thr) + ': ' + S(pct) + '% of '
                + money(pay - thr) + ', rounded down to the pound = ' + money(amount) + '.')
    else:
        step = ('Pay of ' + money(pay) + ' is below the ' + label + ' threshold of ' + money(thr) + ' for one '
                + _unit(o.get('freq')) + ', so nothing is due.')
    return {'amount': amount, 'threshold': thr, 'steps': [step]}


def _num0(x):
    """null counts as 0 in JavaScript arithmetic."""
    return 0 if x is None else x


def pension_deduction(o):
    """Workplace pension for one payday: o = {'pay', 'basicPay', 'freq', 'pension'}."""
    p = o.get('pension') or {}
    steps = []
    if not p.get('status') or p.get('status') == 'none':
        return {'amount': 0, 'steps': ['Not in the workplace pension in this job.']}
    th = AE_PERIOD.get(o.get('freq')) or AE_PERIOD['monthly']
    pct = p['eePct'] if is_num(p.get('eePct')) else 5
    if p.get('basis') == 'full':
        base = o.get('pay')
        steps.append('Contributions are on all pay: ' + money(base) + '.')
    elif p.get('basis') == 'basic':
        base = o['basicPay'] if o.get('basicPay') is not None else o.get('pay')
        steps.append('Contributions are on basic pay: ' + money(base) + '.')
    else:
        base = max(0, min(_num0(o.get('pay')), th['high']) - th['low'])
        steps.append('Contributions are on qualifying earnings: pay between ' + money(th['low']) + ' and '
                     + money(th['high']) + ' this ' + _unit(o.get('freq')) + ' = ' + money(base) + '.')
    gross = js_round(_num0(base) * pct / 100)
    amount = gross
    if p.get('method') == 'ras':
        amount = js_round(gross * 0.8)
        steps.append(S(pct) + '% = ' + money(gross) + '; under relief at source you pay 80% of it, ' + money(amount)
                     + ', and the pension provider claims the other 20% from HMRC.')
    elif p.get('method') == 'sacrifice':
        steps.append('Salary sacrifice: ' + S(pct) + '% = ' + money(gross)
                     + ' comes off your pay before tax and NI, and is paid in by the employer.')
    else:
        steps.append(S(pct) + '% = ' + money(gross)
                     + ', taken before tax (net pay arrangement), so it also lowers the pay that is taxed.')
    return {'amount': amount, 'gross': gross, 'base': base, 'steps': steps}


def nmw_rate(iso, age, apprentice):
    """The minimum wage (pence an hour) for a date and age."""
    row = None
    for r in NMW:
        if iso is not None and r['from'] <= iso:
            row = r
    if not row:
        row = NMW[0]
    if apprentice and (age is None or age < 19 or apprentice == 'first-year'):
        band, rate = 'apprentice', row['app']
    elif age is None or age >= 21:
        band, rate = ('21 and over (age not set)' if age is None else '21 and over'), row['a21']
    elif age >= 18:
        band, rate = '18 to 20', row['a18']
    else:
        band, rate = 'under 18', row['u18']
    return {'rate': rate, 'band': band, 'from': row['from']}
