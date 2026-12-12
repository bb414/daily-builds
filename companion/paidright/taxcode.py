"""Tax codes: reading them and saying what they mean."""
from .jscompat import S, js_trim, jsre, test
from .money import clean, money
from .rates import RATES

_BRACKETS = jsre(r'[()\[\]]')
_WS_RUN = jsre(r'\s+')
_NONCUM = jsre(r'(\s|\/|-|^|\d|[A-Z])(W1|M1|WK1|MTH1|WEEK ?1|MONTH ?1|X|NC|NON-?CUM(ULATIVE)?)$')
_NONCUM_STRIP = jsre(r'[\s\/\-]*(W1|M1|WK1|MTH1|WEEK ?1|MONTH ?1|NC|NON-?CUM(ULATIVE)?)$')
_X_STRIP = jsre(r'([0-9LMNTR])[\s\/\-]*X$')
_REGION = jsre(r'^([SC])?(.*)$')
_REGION_BODY = jsre(r'^(\d|K|BR|D\d|0T|NT)')
_L_CODE = jsre(r'^\d+[LMNT]$')
_K_CODE = jsre(r'^K\d+$')
_D_CODE = jsre(r'^D[0-3]$')
_D_KIND = jsre(r'^D\d$')


def _leading_int(s):
    """parseInt(s, 10) for text that starts with digits."""
    digits = ''
    for ch in s:
        if '0' <= ch <= '9':
            digits += ch
        else:
            break
    return int(digits)


_MARK = jsre(r'(W1|M1|WK1|MTH1|WEEK ?1|MONTH ?1|X|NC|NON-?CUM(ULATIVE)?)$')
_MARK_END = jsre(r' (X|W1|M1)$')


def parse_tax_code(text):
    """Read a tax code as printed on a payslip or HMRC letter, for example
    '1257L', '1257L M1', '1257LW1', 'S1257L', 'C1257L X', 'K475', 'BR', 'SD0',
    'NT', '0T W1'. Returns a dict that says what it means."""
    raw = clean(text)
    s = js_trim(_WS_RUN.sub(' ', _BRACKETS.sub(' ', raw.upper())))
    out = {'raw': raw, 'valid': False, 'region': 'rUK', 'kind': None, 'number': 0, 'suffix': '',
           'cumulative': True, 'emergency': False}
    if not s:
        return out
    non_cum = test(_NONCUM, s)
    mark_m = _MARK.search(s) if non_cum else None
    mark = (mark_m.group(1) if mark_m else 'X') if non_cum else ''
    out['basisMark'] = '' if not non_cum else 'W1' if mark.startswith('W') else 'M1' if mark.startswith('M') else 'X'
    s = js_trim(_X_STRIP.sub(r'\1', _NONCUM_STRIP.sub('', s, count=1), count=1))
    s = _WS_RUN.sub('', s)
    out['cumulative'] = not non_cum
    m = _REGION.search(s)
    region = 'rUK'
    if m.group(1) and test(_REGION_BODY, m.group(2)):
        region = 'S' if m.group(1) == 'S' else 'C'
        s = m.group(2)
    out['region'] = region
    if test(_L_CODE, s):
        out['kind'] = 'L'
        out['number'] = _leading_int(s)
        out['suffix'] = s[-1:]
        if out['number'] == 0 and out['suffix'] == 'T':
            out['kind'] = '0T'
        out['valid'] = True
    elif test(_K_CODE, s):
        out['kind'] = 'K'
        out['number'] = int(s[1:])
        out['valid'] = out['number'] > 0
    elif s == 'BR':
        out['kind'] = 'BR'
        out['valid'] = True
    elif test(_D_CODE, s):
        out['kind'] = s
        out['valid'] = True if region == 'S' else s in ('D0', 'D1')
    elif s == 'NT':
        out['kind'] = 'NT'
        out['valid'] = region == 'rUK'
    elif s == '0T':
        out['kind'] = '0T'
        out['valid'] = True
    out['emergency'] = (out['valid'] and out['kind'] == 'L' and out['number'] == 1257 and out['suffix'] == 'L'
                        and not out['cumulative'] and region == 'rUK')
    out['canonical'] = canonical_code(out) if out['valid'] else raw
    return out


def canonical_code(c):
    pre = 'S' if c['region'] == 'S' else 'C' if c['region'] == 'C' else ''
    body = S(c['number']) + c['suffix'] if c['kind'] == 'L' else 'K' + S(c['number']) if c['kind'] == 'K' else c['kind']
    return pre + body + ('' if c['cumulative'] else ' ' + (c.get('basisMark') or 'X'))


def tax_d_rate(c):
    if c['region'] == 'S':
        return {'D0': 21, 'D1': 42, 'D2': 45, 'D3': 48}.get(c['kind'])
    return {'D0': 40, 'D1': 45}.get(c['kind'])


_SUFFIX_MEANING = {
    'L': 'the standard personal allowance',
    'M': 'the personal allowance plus marriage allowance received from a partner',
    'N': 'the personal allowance less marriage allowance passed to a partner',
    'T': 'an allowance HMRC has adjusted for other items',
}


def explain_code(c, year_key):
    """What the code means, in plain English, as a list of sentences."""
    r = RATES.get(year_key) or RATES['2026-27']
    out = []
    if not c or not c['valid']:
        out.append('This does not look like a UK tax code. Check it against the code on your payslip or in the HMRC app.')
        return out
    where = (' Scottish rates apply (the S at the front).' if c['region'] == 'S' else
             " Welsh rates apply (the C at the front), which are currently the same as England's."
             if c['region'] == 'C' else '')
    kind = c['kind']
    if kind in ('L', '0T'):
        allowance = c['number'] * 10
        if kind == '0T':
            out.append('0T: no tax-free allowance in this job, so every pound is taxed at the normal rates.' + where)
        else:
            out.append(S(c['number']) + c['suffix'] + ': about ' + money(allowance * 100, whole=True)
                       + ' a year tax-free in this job (' + S(_SUFFIX_MEANING.get(c['suffix'])) + ').' + where)
            if allowance == r['pa']:
                out.append('That is the full personal allowance for ' + r['label'] + ', '
                           + money(r['pa'] * 100, whole=True) + '. It should only be used in full in one job at a time.')
            elif allowance < r['pa']:
                out.append('That is less than the full ' + money(r['pa'] * 100, whole=True)
                           + ': HMRC may have split your allowance between jobs, or be collecting something through your pay.')
    elif kind == 'K':
        out.append('K' + S(c['number']) + ': you have no tax-free allowance here and about '
                   + money(c['number'] * 1000, whole=True)
                   + ' a year is added to your taxable pay, usually to collect tax on a benefit or an earlier underpayment.'
                   + ' Tax in any one period is capped at half your pay.' + where)
    elif kind == 'BR':
        out.append('BR: every pound in this job is taxed at the basic rate (20%), with no tax-free allowance.'
                   ' It is normal for a second job, when your allowance is used in your main job.' + where)
    elif test(_D_KIND, kind):
        out.append(_MARK_END.sub('', c['canonical'], count=1) + ': every pound in this job is taxed at ' + S(tax_d_rate(c))
                   + '%, usually because your other income uses up the lower bands.')
    elif kind == 'NT':
        out.append('NT: no tax is taken from this job.')
    if not c['cumulative']:
        out.append(('This is the emergency code. ' if c['emergency'] else '')
                   + "The W1, M1 or X ending means each payday is taxed on its own: you get one week's or month's"
                   + ' allowance each time, and any allowance you did not use earlier in the year is not given back'
                   + ' until the code changes or the year ends.')
    elif kind == 'L':
        out.append('It works cumulatively: each payday looks at your pay and tax since 6 April, so allowance you did'
                   ' not use in quieter weeks is given back later.')
    return out
