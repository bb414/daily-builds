"""Text clean-up and money. Money is always whole pence (int)."""
from .jscompat import S, is_num, js_round, js_string, js_trim, jsre, test, to_fixed

_WS_RUN = jsre(r'\s+')
_THOUSANDS = jsre(r'\B(?=(\d{3})+(?!\d))')


def clean(s):
    """Collapse whitespace (including non-breaking spaces) and trim."""
    t = '' if s is None else js_string(s)
    return js_trim(_WS_RUN.sub(' ', t.replace('\xa0', ' ')))


def lc(s):
    return clean(s).lower()


def pad2(n):
    return ('0' if n < 10 else '') + S(n)


def money(p, whole=False, sign=False):
    """Format whole pence as money: 123456 -> '£1,234.56'."""
    if not is_num(p):
        return ''
    neg = p < 0
    a = abs(js_round(p))
    pounds, pence = a // 100, a % 100
    out = '£' + _THOUSANDS.sub(',', str(pounds)) + ('' if whole and pence == 0 else '.' + pad2(pence))
    if neg:
        out = '−' + out
    elif sign and p > 0:
        out = '+' + out
    return out


def plain(p):
    """Pence as a plain decimal for spreadsheets: 123456 -> '1234.56'."""
    return to_fixed(p / 100, 2) if is_num(p) else ''


_PARENS = jsre(r'^\(.*\)$')
_GBP_START = jsre(r'^(gbp|£|£)\s*', 'i')
_GBP_END = jsre(r'\s*(gbp)$', 'i')
_MINUS_START = jsre(r'^[-−–]')
_MINUS_END = jsre(r'-$')
_CR = jsre(r'\s*(cr)$', 'i')
_CR_STRIP = jsre(r'\s*cr$', 'i')
_DR = jsre(r'\s*(dr)$', 'i')
_DR_STRIP = jsre(r'\s*dr$', 'i')
_ALL_WS = jsre(r'\s')
_EURO_STYLE = jsre(r'^\d{1,3}(\.\d{3})+,\d{1,2}$')
_COMMA_DECIMAL = jsre(r'^\d+,\d{1,2}$')
_THOUSANDS_COMMA = jsre(r',(?=\d{3}(\D|$))')
_DECIMAL = jsre(r'^\d*\.?\d+$')


def parse_money(v):
    """Parse money as written on payslips and in exports. Returns pence or None."""
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return js_round(v * 100) if is_num(v) else None
    s = clean(v)
    if not s:
        return None
    neg = False
    if test(_PARENS, s):
        neg = True
        s = s[1:-1]
    s = _GBP_END.sub('', _GBP_START.sub('', s, count=1), count=1)
    if test(_MINUS_START, s):
        neg = not neg
        s = js_trim(s[1:])
    s = _GBP_START.sub('', s, count=1)
    if test(_MINUS_END, s):
        neg = not neg
        s = js_trim(s[:-1])
    if test(_CR, s):
        s = _CR_STRIP.sub('', s, count=1)
    if test(_DR, s):
        neg = not neg
        s = _DR_STRIP.sub('', s, count=1)
    s = _ALL_WS.sub('', s)
    if test(_EURO_STYLE, s):
        s = s.replace('.', '').replace(',', '.', 1)
    elif test(_COMMA_DECIMAL, s):
        s = s.replace(',', '.', 1)
    else:
        s = _THOUSANDS_COMMA.sub('', s)
    if not test(_DECIMAL, s):
        return None
    parts = s.split('.')
    whole = int(parts[0]) if parts[0] else 0
    frac = parts[1] if len(parts) > 1 else ''
    if len(frac) <= 2:
        pence = whole * 100 + int((frac + '00')[:2])
    else:
        pence = js_round(float(s) * 100)
    return -pence if neg else pence


_NUM_POUND = jsre(r'^(£|£)')
_COMMA_ANY = jsre(r'^\d+,\d+$')
_NUMBER = jsre(r'^[-−]?\d*\.?\d+$')


def parse_number(v):
    """Parse a plain number (hours, rates, units). Returns a float or None."""
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v if is_num(v) else None
    s = _THOUSANDS_COMMA.sub('', _NUM_POUND.sub('', clean(v), count=1))
    if test(_COMMA_ANY, s):
        s = s.replace(',', '.', 1)
    if not test(_NUMBER, s):
        return None
    return float(s.replace('−', '-', 1))
