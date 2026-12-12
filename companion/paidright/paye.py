"""PAYE income tax, following HMRC's "Specification for PAYE tax table routines".
Amounts in pence."""
import math

from .jscompat import S, floor_div, jsre, test, trunc_div
from .money import money
from .rates import INF, RATES, freq_info
from .taxcode import parse_tax_code, tax_d_rate

_D_KIND = jsre(r'^D\d$')


def week1_value(num, P):
    """Tax-free pay (or K-code additional pay) for one week (P=52) or one month (P=12),
    built from HMRC's 500-blocks and rounded up to the penny."""
    if num <= 0:
        return 0
    q, r = num // 500, num % 500
    if r == 0:
        q -= 1
        r = 500
    part = math.ceil(((r * 10 + 9) * 100) / P - 1e-9)
    block = 9616 if P == 52 else 41667
    return part + q * block


def tax_on_taxable(T, n, P, bands):
    """Tax due on cumulative taxable pay T (whole pounds) in period n of P: band
    limits are pro-rated and truncated at four decimal places of a pound, and the
    tax is rounded down to the penny."""
    if T <= 0:
        return 0
    prev_c = prev_kq = cum_k = 0  # cum_k: annual tax on full bands below, in pence
    for i, (C, R) in enumerate(bands):
        v = INF if C == INF else floor_div(C * n + P - 1, P)
        if T <= v or C == INF:
            Tq = T * 10000 - prev_c
            Lq = prev_kq + trunc_div(Tq * R, 100)
            return floor_div(Lq, 100)
        width = C - (bands[i - 1][0] if i else 0)
        cum_k += width * R  # pence: pounds * percent = pence
        prev_c = trunc_div(C * 10000 * n, P)
        prev_kq = trunc_div(cum_k * 100 * n, P)
    return 0


def bands_for(year_key, region):
    r = RATES[year_key]
    return r['bands']['S'] if region == 'S' else r['bands']['rUK']


def paye_tax(o):
    """Tax for one payday.

    o: {'code': parsed or text, 'freq': weekly | fortnightly | fourweekly | monthly,
        'period': tax week (weekly-based) or tax month, 'pay': taxable pay this period,
        'prevPay' / 'prevTax': taxable pay and tax to date before this period, 'yearKey'}
    Returns {'tax', 'taxToDate', 'payToDate', 'basis', 'period', 'steps', 'code'}.
    """
    c = parse_tax_code(o['code']) if isinstance(o.get('code'), str) else o.get('code')
    f = freq_info(o.get('freq'))
    P = 12 if f['base'] == 'm' else 52
    cumulative = c['cumulative']
    week53 = f['base'] == 'w' and (o.get('period') or 0) > 52 and c['kind'] != 'NT'
    if week53:
        cumulative = False
    n = max(1, o.get('period') or 1) if cumulative else (1 if f['base'] == 'm' else f['weeks'])
    unit_word = 'month' if f['base'] == 'm' else 'week'
    pay = o.get('pay') or 0
    prev_pay = (o.get('prevPay') or 0) if cumulative else 0
    prev_tax = (o.get('prevTax') or 0) if cumulative else 0
    pay_to_date = prev_pay + pay
    steps = []
    year_key = o['yearKey'] if o.get('yearKey') in RATES else '2026-27'
    bands = bands_for(year_key, c['region'])
    if not c['valid']:
        return {'tax': None, 'steps': ['The tax code could not be read, so tax cannot be checked.']}
    if week53:
        steps.append('Week ' + S(o.get('period')) + " pay is taxed on its own (a week 1 basis), as HMRC's rules say"
                     ' for the extra week at the end of some tax years.')
    if cumulative:
        steps.append('Taxable pay since 6 April: ' + money(prev_pay) + ' before this payday + ' + money(pay) + ' now = '
                     + money(pay_to_date) + '.')
    else:
        steps.append('Non-cumulative basis: this payday is taxed on its own as ' + unit_word + ' ' + S(n)
                     + ', ignoring earlier pay and tax.')
    kind = c['kind']
    if kind == 'NT':
        L = 0
        steps.append('Code NT: no tax is due.')
    elif kind == 'BR' or test(_D_KIND, kind):
        rate = 20 if kind == 'BR' else tax_d_rate(c)
        Tp = floor_div(pay_to_date, 100)
        L = Tp * rate
        steps.append('Code ' + kind + ': ' + S(rate) + '% of ' + money(Tp * 100, whole=True)
                     + ' (pay rounded down to the pound) = ' + money(L) + '.')
    else:
        w1 = 0 if kind == '0T' else week1_value(c['number'], P)
        adj = w1 * n
        if kind == 'K':
            U = pay_to_date + adj
            steps.append('K code: ' + money(adj) + ' added (' + S(n) + ' × ' + money(w1) + ' for each '
                         + unit_word + ').')
        else:
            U = pay_to_date - adj
            if kind == '0T':
                steps.append('Code 0T: no tax-free pay.')
            else:
                steps.append('Tax-free pay ' + ('to date' if cumulative else 'for this payday') + ': ' + S(n) + ' × '
                             + money(w1) + ' = ' + money(adj) + ' (code ' + S(c['number'])
                             + ", worked out as HMRC's tables do).")
        T = floor_div(U, 100)
        if U <= 0:
            L = 0
            steps.append('Taxable pay ' + ('to date ' if cumulative else '') + 'is ' + money(U) + ', so no tax is due'
                         + (' so far this year.' if cumulative else '.'))
        else:
            L = tax_on_taxable(T, n, P, bands)
            steps.append('Taxable pay ' + ('to date ' if cumulative else '') + money(T * 100, whole=True)
                         + ' (rounded down to the pound), taxed through the ' + ('Scottish ' if c['region'] == 'S' else '')
                         + 'bands for ' + S(n) + ' ' + unit_word + ('s' if n > 1 else '') + ' = ' + money(L) + '.')
    tax = L - prev_tax if cumulative else L
    if cumulative:
        steps.append('Tax due to date ' + money(L) + ' − tax already taken ' + money(prev_tax) + ' = ' + money(tax)
                     + (' (a refund through your pay)' if tax < 0 else '') + '.')
    limit = floor_div(max(0, pay) * 50, 100)
    if tax > limit:
        steps.append("Capped at half of this payday's pay (" + money(limit) + "), HMRC's overriding limit; the rest"
                     ' carries forward.')
        tax = limit
    if kind == 'NT' and cumulative and prev_tax > 0:
        steps.append('With NT applied cumulatively, tax taken earlier in the year is refunded.')
    return {'tax': tax, 'taxToDate': prev_tax + tax if cumulative else tax, 'payToDate': pay_to_date,
            'basis': 'cumulative' if cumulative else 'non-cumulative', 'period': n, 'steps': steps, 'code': c}


def annual_tax(income, year_key, region, allowance=None):
    """Income tax for a whole year on total taxable income (pence), with the
    personal allowance (pounds) tapered above £100,000."""
    r = RATES.get(year_key) or RATES['2026-27']
    pa = r['pa'] if allowance is None else allowance
    if income > 10000000:
        pa = max(0, pa - floor_div(income - 10000000, 200))
    taxable = max(0, income - pa * 100)
    bands = r['bands']['S' if region == 'S' else 'rUK']
    tax, lower = 0, 0
    for C, R in bands:
        upper = INF if C == INF else C * 100
        if taxable > lower:
            tax += (min(taxable, upper) - lower) * R / 100
        lower = upper
    return {'tax': math.floor(tax), 'allowance': pa * 100, 'taxable': taxable}
