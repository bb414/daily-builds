"""The Section 104 model in Python: a line-by-line port of src/model/*.js.

The sections below follow the JavaScript files in order, with the same function
names in snake_case, so the two can be read side by side:

  01 Basics     CSV reading, dates, amounts, rounding, tax-year rules
  02 Read       recognise each export layout and read its rows
  03 Ledger     one list of every trade in pounds, holdings recognised
  04 Match      same day, next 30 days, then the Section 104 pool
  05 Tax        tax-year totals, reporting reasons and the tax estimate
  06 Plan       holdings now, regular purchases, what-if sales, reconcile
  07 Export     CSVs, the summary, calendar reminders, the project file
  08 Xlsx       Excel workbooks to CSV text, without any library
  09 Run        files in, the whole working out, headline() and digest()

Objects are O dicts (see jscompat) with the same camelCase keys as the
JavaScript, so run() and digest() give the same structure as S104.run() and
S104.digest(). Where JavaScript semantics differ from Python (truthiness of NaN
and empty objects, toFixed, Math.round, array reads past the end, \\s and . in
regexes, null arithmetic) the code uses the helpers in jscompat.

To bring a change in the JavaScript across: find the function of the same name
here, make the same change, and run companion/tests/test_agreement.py, which
compares the two on the sample project and every messy file.
"""

import re
import zlib
from datetime import date as _date
from functools import cmp_to_key

from .jscompat import (O, to_o, js_str, to_fixed, js_round, js_floor, js_ceil, js_number, num_field,
                       js_parse_float, js_parse_int, to_int32, from_char_codes, truthy, jor, jmin, jmax, js_div, js_mod, at, index_of, jkeys,
                       u16len, u16slice, u16key, jlt, is_num, WS_CHARS, S, DOT, NAN, INF,
                       json_stringify, json_parse, UNDEFINED)

_A = re.A
_AI = re.A | re.I


def _rx(p, flags=_A):
    return re.compile(p, flags)


# ---------------------------------------------------------------------------
# 01 Basics: CSV reading, dates, amounts, rounding and the tax-year rules.
# ---------------------------------------------------------------------------

VERSION = '1.0.0'
EPS = 1e-9


def r2(x):
    """Round to pence, half away from zero, the same way in JavaScript and Python."""
    if x is None or (is_num(x) and x != x):
        return x
    s = -1 if x < 0 else 1
    return s * js_floor(abs(x) * 100 + 0.5 + 1e-7) / 100


def r8(x):
    s = -1 if x < 0 else 1
    return s * js_floor(abs(x) * 1e8 + 0.5) / 1e8


def near(a, b, tol=None):
    return abs(a - b) <= (1e-7 if tol is None else tol)


def clean(s):
    if s is None:
        return ''
    return js_str(s).replace('\xa0', ' ').strip(WS_CHARS)


_SQUASH = _rx('[^a-z0-9£$%]+')


def squash(s):
    """Lower-case, letters and digits only: used to compare column names."""
    return _SQUASH.sub('', clean(s).lower())


def strip_bom(text):
    return text[1:] if text[:1] == '\ufeff' else text


_LINE_SPLIT = _rx('\r\n|\n|\r')


def sniff_delimiter(text):
    """Pick the delimiter that splits the first lines most consistently."""
    lines = [l for l in _LINE_SPLIT.split(text) if clean(l) != ''][:25]
    best, best_score = ',', -1
    for d in [',', ';', '\t', '|']:
        counts = [len(split_line(l, d)) for l in lines]
        many = [c for c in counts if c > 1]
        if not many:
            continue
        freq = {}
        for c in many:
            freq[c] = freq.get(c, 0) + 1
        top, top_n = 0, 0
        for k in sorted(freq):  # Object.keys of integer keys runs in numeric order
            if freq[k] > top_n or (freq[k] == top_n and k > top):
                top, top_n = k, freq[k]
        score = top_n * 10 + top
        if score > best_score:
            best_score, best = score, d
    return best


def split_line(line, d):
    out, cur, q = [], '', False
    i, n = 0, len(line)
    while i < n:
        ch = line[i]
        if q:
            if ch == '"':
                if line[i + 1:i + 2] == '"':
                    cur += '"'
                    i += 1
                else:
                    q = False
            else:
                cur += ch
        elif ch == '"':
            q = True
        elif ch == d:
            out.append(cur)
            cur = ''
        else:
            cur += ch
        i += 1
    out.append(cur)
    return out


def parse_csv(text, delim=None):
    """Full CSV parse: quoted fields, doubled quotes, newlines inside quotes, CRLF,
    and a lone CR (old Mac files) as a line end.
    Returns rows [{cells, line}] with 1-based line numbers of each record's start."""
    text = strip_bom(text or '')
    d = delim or sniff_delimiter(text)
    rows, cur, field, q, line, start = [], [], [], False, 1, 1
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if q:
            if ch == '"':
                if text[i + 1:i + 2] == '"':
                    field.append('"')
                    i += 1
                else:
                    q = False
            else:
                if ch == '\n' or (ch == '\r' and text[i + 1:i + 2] != '\n'):
                    line += 1
                field.append(ch)
            i += 1
            continue
        if ch == '"':
            q = True
        elif ch == d:
            cur.append(''.join(field))
            field = []
        elif ch == '\r' and text[i + 1:i + 2] == '\n':
            pass
        elif ch == '\n' or ch == '\r':
            cur.append(''.join(field))
            rows.append(O(cells=cur, line=start))
            cur, field = [], []
            line += 1
            start = line
        else:
            field.append(ch)
        i += 1
    if field or cur:
        cur.append(''.join(field))
        rows.append(O(cells=cur, line=start))
    return O(rows=rows, delimiter=d)


def is_blank_row(cells):
    return all(clean(c) == '' for c in cells)


# ---- Dates -----------------------------------------------------------------
MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12,
          'january': 1, 'february': 2, 'march': 3, 'april': 4, 'june': 6, 'july': 7, 'august': 8, 'september': 9, 'october': 10,
          'november': 11, 'december': 12}


def pad2(n):
    return ('0' if n < 10 else '') + js_str(n)


def valid_ymd(y, m, d):
    if not (1990 <= y <= 2100 and 1 <= m <= 12 and d >= 1):
        return False
    leap = y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)
    dim = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][int(m) - 1]
    return d <= dim


def ymd(y, m, d):
    return js_str(y) + '-' + pad2(m) + '-' + pad2(d) if valid_ymd(y, m, d) else None


def full_year(y):
    y = js_number(y)
    return (2000 + y if y < 70 else 1900 + y) if y < 100 else y


_DP_YMD = _rx(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})(?:[T ,]+' + DOT + r'*)?\Z')
_DP_COMPACT = _rx(r'^(\d{4})(\d{2})(\d{2})(?:[;, T]' + DOT + r'*)?\Z')
_DP_XX = _rx(r'^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})(?:[T ,]+' + DOT + r'*)?\Z')
_DP_DMONY = _rx(r'^(\d{1,2})(?:st|nd|rd|th)?[ \-/]+([A-Za-z]{3,9})\.?,?[ \-/]+(\d{2,4})(?:[T ,]+' + DOT + r'*)?\Z')
_DP_MONDY = _rx(r'^(?:[A-Za-z]{3,9},? )?([A-Za-z]{3,9})\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})(?:[T ,]+' + DOT + r'*)?\Z')
_QUOTE_ENDS = _rx(r'^"|"\Z')


def date_parts(s):
    """Split a date string into its parts; 'order' decides day/month for slashed dates."""
    s = _QUOTE_ENDS.sub('', clean(s))
    if not s:
        return None
    m = _DP_YMD.match(s)
    if m:
        return O(kind='ymd', a=js_number(m.group(1)), b=js_number(m.group(2)), c=js_number(m.group(3)))
    m = _DP_COMPACT.match(s)
    if m:
        return O(kind='ymd', a=js_number(m.group(1)), b=js_number(m.group(2)), c=js_number(m.group(3)))
    m = _DP_XX.match(s)
    if m:
        return O(kind='xx', a=js_number(m.group(1)), b=js_number(m.group(2)), c=full_year(m.group(3)))
    m = _DP_DMONY.match(s)
    if m and MONTHS.get(m.group(2).lower()):
        return O(kind='dmy', a=js_number(m.group(1)), b=MONTHS[m.group(2).lower()], c=full_year(m.group(3)))
    m = _DP_MONDY.match(s)
    if m and MONTHS.get(m.group(1).lower()):
        return O(kind='dmy', a=js_number(m.group(2)), b=MONTHS[m.group(1).lower()], c=js_number(m.group(3)))
    return None


_TIME = _rx(r'(\d{1,2}):(\d{2})(?::(\d{2}))?')
_LEADING_ISO = _rx(r'^\d{4}-\d{2}-\d{2}')


def time_part(s):
    """Read a time of day if one follows the date (used only for display and sorting)."""
    m = _TIME.search(_LEADING_ISO.sub('', clean(s), count=1))
    return pad2(js_number(m.group(1))) + ':' + m.group(2) + ':' + (m.group(3) or '00') if m else ''


def decide_order(values, pref):
    """Decide day-first or month-first for a column of dates."""
    if pref == 'dmy' or pref == 'mdy':
        return O(order=pref, reason='set by you')
    day_first = month_first = ambiguous = 0
    for v in values:
        p = date_parts(v)
        if not p or p.kind != 'xx':
            continue
        if p.a > 12 and p.b <= 12:
            day_first += 1
        elif p.b > 12 and p.a <= 12:
            month_first += 1
        else:
            ambiguous += 1
    if month_first > 0 and day_first == 0:
        return O(order='mdy', reason='some dates have a day over 12 in second place, so they are US style (month first)')
    if day_first > 0:
        return O(order='dmy', reason='some dates have a day over 12 in first place, so they are UK style (day first)')
    if ambiguous > 0:
        return O(order='dmy', reason='every date could be read either way, so they are read UK style (day first)', guessed=True)
    return O(order='dmy', reason='')


def parse_date(s, order=None):
    p = date_parts(s)
    if not p:
        return None
    if p.kind == 'ymd':
        return ymd(p.a, p.b, p.c)
    if p.kind == 'dmy':
        return ymd(p.c, p.b, p.a)
    return ymd(p.c, p.a, p.b) if order == 'mdy' else ymd(p.c, p.b, p.a)


def _days_from_civil(y, m, d):
    y -= 1 if m <= 2 else 0
    era = y // 400
    yoe = y - era * 400
    mp = m - 3 if m > 2 else m + 9
    doy = (153 * mp + 2) // 5 + d - 1
    doe = yoe * 365 + yoe // 4 - yoe // 100 + doy
    return era * 146097 + doe - 719468


def _civil_from_days(z):
    z += 719468
    era = z // 146097
    doe = z - era * 146097
    yoe = (doe - doe // 1460 + doe // 36524 - doe // 146096) // 365
    doy = doe - (365 * yoe + yoe // 4 - yoe // 100)
    mp = (5 * doy + 2) // 153
    d = doy - (153 * mp + 2) // 5 + 1
    m = mp + 3 if mp < 10 else mp - 9
    return yoe + era * 400 + (1 if m <= 2 else 0), m, d


def _date_utc_days(y, m, d):
    """Date.UTC(y, m, d) / 86400000, with months and days past the end rolling over."""
    if any(v != v or v in (INF, -INF) for v in (y, m, d)):
        return NAN
    y, m, d = int(y), int(m), int(d)
    if 0 <= y <= 99:
        y += 1900
    ym = y + m // 12
    mn = m % 12
    days = _days_from_civil(ym, mn + 1, 1) + d - 1
    if abs(days) > 100000000:
        return NAN
    return float(days)


def day_num(iso):
    y, m, d = js_number(iso[0:4]), js_number(iso[5:7]), js_number(iso[8:10])
    return js_round(_date_utc_days(y, m - 1, d))


def iso_from_day_num(n):
    n = float(n)
    if n != n or abs(n) > 100000000:
        return 'NaN-NaN-NaN'
    y, m, d = _civil_from_days(int(js_floor(n)))
    return js_str(y) + '-' + pad2(m) + '-' + pad2(d)


def add_days(iso, n):
    return iso_from_day_num(day_num(iso) + n)


MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
MON3 = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']


def _month_name(names, iso):
    i = js_number(iso[5:7]) - 1
    if i != i or i < 0 or i >= len(names) or not float(i).is_integer():
        return 'undefined'
    return names[int(i)]


def long_date(iso):
    return js_str(js_number(iso[8:10])) + ' ' + _month_name(MONTH_NAMES, iso) + ' ' + iso[0:4] if iso else ''


def short_date(iso):
    return js_str(js_number(iso[8:10])) + ' ' + _month_name(MON3, iso) + ' ' + iso[0:4] if iso else ''


# ---- Amounts ---------------------------------------------------------------
CCY_SIGNS = {'£': 'GBP', '$': 'USD', '€': 'EUR', '¥': 'JPY'}
_PA_NA = _rx(r'^n/?a\Z', _AI)
_PA_BRACKETS = _rx(r'^\(' + DOT + r'*\)\Z')
_PA_TRAILING_MINUS = _rx(r'-\Z')
_PA_CODE_FIRST = _rx(r'^([A-Z]{3})' + S + r'*(' + DOT + r'*)\Z')
_PA_CODE_LAST = _rx(r'^(' + DOT + r'*?)' + S + r'*([A-Z]{3})\Z')
_PA_MINUS = _rx(r'^' + S + r'*-' + S + r'*')
_PA_SIGN = _rx(r'^[£$€¥]')
_PA_PENCE = _rx(r'p\Z', _AI)
_PA_LETTERS = _rx(r'[a-oq-z]', _AI)
_PA_SPACE = _rx(S)
_PA_DEC_COMMA = _rx(r'^\d{1,3}(\.\d{3})*(,\d+)?\Z|^\d+,\d+\Z')
_PA_THOUSANDS = _rx(r'^\d{1,3}(,\d{3})+(\.\d+)?\Z')
_PA_SHORT_COMMA = _rx(r'^\d+,\d{1,2}\Z')
_PA_NUMBER = _rx(r'^\d*\.?\d+(e[-+]?\d+)?\Z', _AI)


def parse_amount(raw, full=False, decimal_comma=False, allow_decimal_comma=False):
    """Read a number written the way exports and people write them.
    Handles currency signs and codes, thousands separators, brackets and trailing
    minus, and 'p' for pence."""
    s = clean(raw)
    if not s or s == '-' or _PA_NA.match(s):
        return None
    neg, pence, ccy = False, False, None
    if _PA_BRACKETS.match(s):
        neg = True
        s = s[1:-1]
    s = _QUOTE_ENDS.sub('', s)
    if _PA_TRAILING_MINUS.search(s) and not s.startswith('-'):
        neg = True
        s = s[:-1]
    m = _PA_CODE_FIRST.match(s)
    if m:
        ccy, s = m.group(1), m.group(2)
    m = _PA_CODE_LAST.match(s)
    if m:
        ccy, s = ccy or m.group(2), m.group(1)
    m = _PA_MINUS.match(s)
    if m:
        neg = not neg
        s = s[m.end():]
    if _PA_SIGN.match(s):
        ccy = ccy or CCY_SIGNS[s[0]]
        s = s[1:]
    m = _PA_MINUS.match(s)
    if m:
        neg = not neg
        s = s[m.end():]
    if _PA_PENCE.search(s) and not _PA_LETTERS.search(s[:-1]):
        pence = True
        s = s[:-1]
    s = _PA_SPACE.sub('', s)
    if decimal_comma and _PA_DEC_COMMA.match(s):
        s = s.replace('.', '').replace(',', '.', 1)
    elif _PA_THOUSANDS.match(s):
        s = s.replace(',', '')
    elif _PA_SHORT_COMMA.match(s) and allow_decimal_comma:
        s = s.replace(',', '.', 1)
    if not _PA_NUMBER.match(s):
        return None
    v = js_parse_float(s)
    if v != v:
        return None
    if neg:
        v = -v
    if pence:
        v = v / 100
        ccy = ccy or 'GBP'
    if full:
        return O(value=v, ccy=ccy, pence=pence)
    return v


def amount_ccy(raw):
    a = parse_amount(raw, full=True)
    return a.ccy if a else None


_THOUSANDS_SEP = _rx(r'\B(?=(\d{3})+(?!\d))')
_TRAILING_ZEROS = _rx(r'0+\Z')
_TRAILING_DOT = _rx(r'\.\Z')


def fmt_money(v, whole=False):
    if v is None:
        return ''
    if not is_num(v):
        v = js_number(v)
    if v != v:
        return ''
    neg = v < 0
    a = abs(v)
    dp = 0 if whole else 2
    s = _THOUSANDS_SEP.sub(',', to_fixed(a, dp))
    return ('-' if neg else '') + '£' + s


def fmt_qty(q):
    if q is None:
        return ''
    s = _TRAILING_DOT.sub('', _TRAILING_ZEROS.sub('', to_fixed(r8(q), 8)))
    parts = s.split('.')
    parts[0] = _THOUSANDS_SEP.sub(',', parts[0])
    return '.'.join(parts)


# ---- Tax years and the rules for each -------------------------------------
# Annual exempt amount, personal allowance, basic rate band, rates on gains
# (from shares, funds and cryptoassets) and the proceeds level that means you
# must report even when gains are small. 2024-25 rates changed on 30 October 2024.
RULES = O([
    ('2019-20', O(aea=12000, pa=12500, brb=37500, lower=0.10, higher=0.20, proceedsLimit=48000, divAllowance=2000)),
    ('2020-21', O(aea=12300, pa=12500, brb=37500, lower=0.10, higher=0.20, proceedsLimit=49200, divAllowance=2000)),
    ('2021-22', O(aea=12300, pa=12570, brb=37700, lower=0.10, higher=0.20, proceedsLimit=49200, divAllowance=2000)),
    ('2022-23', O(aea=12300, pa=12570, brb=37700, lower=0.10, higher=0.20, proceedsLimit=49200, divAllowance=2000)),
    ('2023-24', O(aea=6000, pa=12570, brb=37700, lower=0.10, higher=0.20, proceedsLimit=50000, divAllowance=1000)),
    ('2024-25', O(aea=3000, pa=12570, brb=37700, lower=0.10, higher=0.20, proceedsLimit=50000, divAllowance=500,
                  change=O(**{'from': '2024-10-30', 'lower': 0.18, 'higher': 0.24}))),
    ('2025-26', O(aea=3000, pa=12570, brb=37700, lower=0.18, higher=0.24, proceedsLimit=50000, divAllowance=500)),
    ('2026-27', O(aea=3000, pa=12570, brb=37700, lower=0.18, higher=0.24, proceedsLimit=50000, divAllowance=500)),
])
FIRST_RULE_YEAR, LAST_RULE_YEAR = 2019, 2026


def tax_year_start(iso):
    y, md = js_number(iso[0:4]), iso[5:]
    return y if md >= '04-06' else y - 1


def tax_year_label(start):
    return js_str(start) + '-' + pad2(js_mod(start + 1, 100))


def tax_year_of(iso):
    return tax_year_label(tax_year_start(iso))


def tax_year_bounds(label):
    s = js_number(label[0:4])
    return O(start=js_str(s) + '-04-06', end=js_str(s + 1) + '-04-05')


def rules_for(label):
    s = js_number(label[0:4])
    if label in RULES:
        return O(rules=RULES[label], assumed=False)
    if s > LAST_RULE_YEAR:
        return O(rules=RULES[tax_year_label(LAST_RULE_YEAR)], assumed=True,
                 note='Figures for ' + label + ' are not set yet, so the ' + tax_year_label(LAST_RULE_YEAR) + ' allowance and rates are used.')
    return O(rules=RULES[tax_year_label(FIRST_RULE_YEAR)], assumed=True,
             note='Years before ' + tax_year_label(FIRST_RULE_YEAR) + ' use the ' + tax_year_label(FIRST_RULE_YEAR) + ' figures, which may be wrong for that year.')


def filing_deadline(label):
    return js_str(js_number(label[0:4]) + 2) + '-01-31'


def loss_claim_deadline(label):
    return js_str(js_number(label[0:4]) + 5) + '-04-05'


def long_year(label):
    b = tax_year_bounds(label)
    return '6 April ' + b.start[0:4] + ' to 5 April ' + b.end[0:4]


# ---------------------------------------------------------------------------
# 02 Reading files: recognise the layout, find the header, read every row into
# one transaction shape, and say plainly which rows could not be read and why.
# ---------------------------------------------------------------------------

# What people call each column, squashed (lower case, letters and digits only).
SYN = O(
    date=['date', 'tradedate', 'time', 'datetime', 'timestamp', 'transactiondate', 'executiontime', 'filltime', 'dealdate',
          'executed', 'vestdate', 'releasedate', 'purchasedate', 'saledate', 'transactiontime', 'datetimeutc', 'orderdate', 'when'],
    side=['action', 'side', 'type', 'buysell', 'transactiontype', 'bs', 'direction', 'activity', 'event', 'transaction', 'ordertype', 'deal', 'operation'],
    asset=['ticker', 'symbol', 'instrument', 'epic', 'asset', 'stock', 'security', 'code', 'investment', 'coin', 'tidm', 'sedol', 'stockcode'],
    name=['name', 'title', 'description', 'instrumentname', 'securityname', 'company', 'stockname', 'fund', 'holdingname', 'investmentname', 'product'],
    isin=['isin', 'securityid', 'isincode'],
    qty=['noofshares', 'quantity', 'qty', 'shares', 'units', 'quantitytransacted', 'numberofshares', 'volume', 'holding', 'unitsheld',
         'sharesheld', 'noofunits', 'amountofshares', 'quantityheld', 'position'],
    price=['pricepershare', 'price', 'unitprice', 'priceshare', 'tprice', 'priceattransaction', 'executionprice', 'dealprice', 'fillprice',
           'avgprice', 'spotpriceattransaction', 'unitcost', 'unitcostp', 'saleprice', 'purchaseprice', 'pricegbp', 'priceusd', 'sharepricegbp', 'pricep', 'price£'],
    priceCcy=['currencypricepershare', 'pricecurrency', 'currency', 'ccy', 'spotpricecurrency', 'tradecurrency', 'instrumentcurrency'],
    fx=['exchangerate', 'fxrate', 'fx', 'ratetogbp', 'gbprate'],
    total=['total', 'totalamount', 'value', 'value£', 'consideration', 'netamount', 'amount', 'totalgbp', 'gbpvalue', 'total£',
           'amountgbp', 'valuegbp', 'netconsideration', 'cashamount', 'totalcost', 'proceeds', 'amount£', 'cost£', 'totalpaid£'],
    fees=['fees', 'fee', 'commission', 'charges', 'commfee', 'stampdutyreservetax', 'stampduty', 'currencyconversionfee', 'fxfeeamount',
          'transactionfee', 'finrafee', 'frenchtransactiontax', 'feesandorspread', 'feescommissions', 'dealingcharge', 'ptmlevy', 'sdrt',
          'brokerage', 'costs', 'dealingcharges', 'fxfee', 'feegbp', 'feesgbp', 'fee£', 'fees£', 'transactionandorthirdpartyfees', 'feescomm', 'feecomm',
          'commissionsandfees', 'commissionfees', 'feesandcommissions', 'commissionandfees', 'tradingfees', 'stampdutysdrt'],
    account=['account', 'accounttype', 'wrapper', 'portfolio', 'accountname'],
    id=['id', 'orderid', 'reference', 'ref', 'transactionid', 'tradeid', 'dealreference', 'contractnote', 'contractnoteref'],
    fmv=['fmv', 'fairmarketvalue', 'marketvalue', 'vestfmv', 'releasefmv', 'marketprice', 'fmvpershare', 'vestprice'],
    ratio=['ratio', 'splitratio'],
    xd=['exdate', 'xddate', 'exdividenddate', 'xdate', 'exdistributiondate', 'xd'],
    perUnit=['perunit', 'penceperunit', 'pencepershare', 'amountperunit', 'rateperunit', 'distributionperunit', 'dividendperunit', 'distributionrate',
             'ratepershare', 'pershare', 'accumulationperunit', 'perunitp', 'perunit£', 'distributionperunitp', 'incomeperunit', 'distributionpenceperunit'],
    asAt=['asat', 'valuationdate', 'statementdate', 'asof', 'pricedate'],
    result=['result', 'realisedpl', 'realizedpl', 'realisedgain', 'realizedgain', 'realisedgainloss', 'realizedgainloss', 'profitloss', 'gainloss',
            'realisedprofit', 'pl', 'pnl', 'realisedpnl', 'realizedpnl'],
)
FIELD_LABELS = O(date='date', side='buy or sell', asset='ticker or symbol', name='name', isin='ISIN', qty='quantity',
                 price='price', priceCcy='currency', fx='exchange rate', total='total in pounds', fees='fees', account='account',
                 id='reference', fmv='market value at vest', ratio='split ratio')

# headerScore builds this map on every call; it is the same each time.
_SYN_ALL = {}
for _k in SYN:
    for _s in SYN[_k]:
        _SYN_ALL[_s] = _k


_BARE = _rx(r'(£|\$|€|gbp|usd|eur)\Z')


def bare(h):
    """A heading's name without a currency marker on the end: 'Charges (£)' is 'charges'."""
    return _BARE.sub('', h, count=1)


def find_col(headers, field, used=None):
    sq = [squash(h) for h in headers]
    lst = SYN[field]
    for j in range(len(lst)):
        for i in range(len(sq)):
            if sq[i] == lst[j] and not (used and used.get(i)):
                return i
    for j in range(len(lst)):
        for i in range(len(sq)):
            if bare(sq[i]) == lst[j] and bare(sq[i]) != sq[i] and not (used and used.get(i)):
                return i
    return -1


def find_cols(headers, field):
    return [i for i, h in enumerate(squash(x) for x in headers) if h in SYN[field] or bare(h) in SYN[field]]


_XUDL = _rx(r'^xudl')


# Column names that only rates files use (HMRC monthly rates, Bank of England downloads).
RATE_HEADS = {'currencycode': 'ccy', 'currencyunitsper£1': 'rate', 'unitsper£1': 'rate', 'currencyunitsperpound': 'rate', 'spotrate': 'rate',
              'startdate': 'date', 'enddate': 'end'}


def header_score(cells, wanted=None):
    fields = {}
    for c in cells:
        s = squash(c)
        if s in _SYN_ALL:
            fields[_SYN_ALL[s]] = 1
        if s in RATE_HEADS:
            fields[RATE_HEADS[s]] = 1
        if _XUDL.search(s):
            fields['rate'] = 1
    n = len(fields)
    # Columns you chose yourself count too, so a layout it does not know can still be read.
    if wanted:
        hits = len([c for c in cells if clean(c) in wanted])
        if hits >= min(2, len(wanted)):
            n = max(n, 2)
    return n


def has(sq, s):
    return s in sq


def has_any(sq, lst):
    return any(s in sq for s in lst)


LAYOUTS = O(
    t212=O(label='Trading 212-style export', short='Trading 212'),
    freetrade=O(label='Freetrade-style export', short='Freetrade'),
    ibkr=O(label='Interactive Brokers activity statement', short='Interactive Brokers'),
    hl=O(label='Hargreaves Lansdown-style statement', short='Hargreaves Lansdown'),
    equity=O(label='Share plan history (RSUs and ESPP)', short='Share plan'),
    coinbase=O(label='Coinbase-style crypto history', short='Coinbase'),
    generic=O(label='Trades in your own layout', short='Trades'),
    income=O(label='Fund distributions (accumulation income)', short='Distributions'),
    rates=O(label='Exchange rates', short='Rates'),
    holdings=O(label='Holdings statement', short='Holdings'),
    prices=O(label='Price list', short='Prices'),
)

_INTOSTERLING = _rx(r'intosterling')


def detect_layout(headers):
    sq = [squash(h) for h in headers]
    if has(sq, 'action') and has(sq, 'noofshares'):
        return 't212'
    if has(sq, 'buysell') and has_any(sq, ['totalamount', 'pricepershareinaccountcurrency']):
        return 'freetrade'
    if has(sq, 'unitcostp') or (has(sq, 'description') and has_any(sq, ['value£', 'value']) and has(sq, 'tradedate') and not find_col_any(sq, 'side')):
        return 'hl'
    if has_any(sq, SYN.fmv):
        return 'equity'
    if has(sq, 'transactiontype') and has(sq, 'quantitytransacted'):
        return 'coinbase'
    if find_col_any(sq, 'xd') and any(h in SYN.perUnit or bare(h) in SYN.perUnit for h in sq):
        return 'income'
    if any(_XUDL.search(h) or _INTOSTERLING.search(h) for h in sq):
        return 'rates'
    if (has_any(sq, ['currencyunitsper£1', 'unitsper£1', 'currencyunitsperpound', 'rate', 'exchangerate', 'spotrate'])
            and has_any(sq, ['currencycode', 'currency', 'ccy']) and not has_any(sq, SYN.qty)):
        return 'rates'
    has_side, has_qty = find_col_any(sq, 'side'), find_col_any(sq, 'qty')
    has_asset = find_col_any(sq, 'asset') or find_col_any(sq, 'isin') or find_col_any(sq, 'name')
    has_date, has_price = find_col_any(sq, 'date'), find_col_any(sq, 'price') or find_col_any(sq, 'total')
    if has_asset and find_col_any(sq, 'price') and not has_qty and not has_side and not has_date:
        return 'prices'
    if has_qty and has_asset and not has_side and (not has_date or not has_price or has_any(sq, SYN.asAt)):
        return 'holdings'
    if has_date and has_qty and has_asset:
        return 'generic'
    return None


def find_col_any(sq, field):
    return any(s in sq for s in SYN[field])


_SIDES = [
    (_rx(r'split|consolidat'), 'split'),
    (_rx(r'income added|accumulation|notional|reinvested income'), 'income'),
    (_rx(r'dividend|distribution'), 'dividend'),
    (_rx(r'lapse|forfeit|cancel'), 'ignore'),
    (_rx(r'sell to cover|^sale|\bsell|\bsold\b|\bsld\b|^s\Z|disposal|short'), 'sell'),
    (_rx(r'release|\bvest'), 'vest'),
    (_rx(r'espp'), 'espp'),
    (_rx(r'reward|staking|airdrop|earn|interest income|learning'), 'reward'),
    (_rx(r'\bbuy|\bbought\b|purchase|^b\Z|\bbot\b|acquire|subscription|reinvest'), 'buy'),
    (_rx(r'transfer in|stock transfer' + DOT + r'*in|^receive|shares in\b'), 'transfer-in'),
    (_rx(r'transfer out|stock transfer' + DOT + r'*out|^send|shares out\b'), 'transfer-out'),
    (_rx(r'deposit|withdraw|interest|fee|top' + DOT + r'?up|cash|card|conversion|lending|charge'), 'cash'),
]


def side_of(raw):
    """Words in a buy/sell column."""
    s = clean(raw).lower()
    if not s:
        return None
    for pat, kind in _SIDES:
        if pat.search(s):
            return kind
    return None


_NOT_ALNUM_UP = _rx(r'[^A-Z0-9]')
_ISIN = _rx(r'^[A-Z]{2}[A-Z0-9]{9}\d\Z')


def norm_isin(s):
    t = _NOT_ALNUM_UP.sub('', clean(s).upper())
    return t if _ISIN.match(t) else ''


_TK_SUFFIX = _rx(S + r'+(LN|US|GB|L)\Z')
_TK_DOT_SUFFIX = _rx(r'\.(L|LON|LSE|US|N|O|OQ|K)\Z')
_TK_PREFIX = _rx(r'^(LSE|LON|NASDAQ|NYSE)[:.]')
_TK_KEEP = _rx(r'[^A-Z0-9.\-]')


def norm_ticker(s):
    t = _TK_PREFIX.sub('', _TK_DOT_SUFFIX.sub('', _TK_SUFFIX.sub('', clean(s).upper(), count=1), count=1), count=1)
    return _TK_KEEP.sub('', t)


_CRYPTO = _rx(r'^(BTC|ETH|SOL|ADA|XRP|DOGE|DOT|LTC|MATIC|POL|AVAX|LINK|USDC|USDT|BNB|XLM|ATOM|UNI|SHIB|TRX|BCH|ALGO|XTZ|ETC|FIL|NEAR|APE|ARB|OP)\Z')


def looks_crypto(t):
    return bool(_CRYPTO.match(t))


def new_txn(base):
    t = O(id='', ref='', file='', line=0, date='', time='', kind='', sub='', isin='', ticker='', name='', cls='share',
          qty=0, price=None, ccy='GBP', gross=None, fees=0, feesGbp=0, gbpGross=None, gbpFees=None, fx=None, ratio=None, perUnit=None, amount=None, account='', note='',
          broker=None, brokerCcy='', brokerGbp=None)
    for k in base:
        t[k] = base[k]
    return t


_ACC_ISA = _rx(r'(^|[^a-z])(s&s|stocks' + DOT + r'?(and|&)' + DOT + r'?shares' + DOT + r'?)?(j?isa|lisa)([^a-z]|\Z)')
_ACC_VISA = _rx(r'visa')
_ACC_SIPP = _rx(r'sipp|pension|retire')
_ACC_GIA = _rx(r'(^|[^a-z])(gia|general|trading|invest(ment)? account|dealing)([^a-z]|\Z)')


def guess_account_type(text):
    """Give each file its account: a tax-free wrapper (ISA, SIPP) is left out of the gains."""
    s = clean(text).lower()
    if _ACC_ISA.search(s) and not _ACC_VISA.search(s):
        return 'ISA'
    if _ACC_SIPP.search(s):
        return 'SIPP'
    if _ACC_GIA.search(s):
        return 'GIA'
    return ''


_CTRL = _rx('[\x00-\x08\x0e-\x1f]')
_PK = _rx(r'^PK')
_IBKR_HEAD = _rx('(?:\\A|(?<=[\n\r\u2028\u2029]))(Statement|Trades|Account Information),Header,')
_TOTAL_LINE = _rx(r'^(total|totals|sub ?total|grand total|closing|opening balance|end of|balance)\b')


def read_file(name, text, opts=None):
    opts = opts if isinstance(opts, O) else to_o(opts or {})
    res = O(name=name, kind='unknown', layout=None, layoutLabel='', account=None, txns=[], skipped=[], notes=[], headers=[],
            mapping=O(), rows=0, preamble=0, blank=0, rates=None, holdings=None, statementDate='', dateOrder=None, cash=0, dividends=0)
    text = strip_bom(js_str(text) if truthy(text) else '')
    if not clean(text):
        res.error = 'The file is empty.'
        return res
    if _CTRL.search(u16slice(text, 0, 2000)):
        res.error = ('This is an Excel workbook or zip file with the wrong name. Load the .xlsx file itself, or save it as CSV (File, Save as, CSV).'
                     if _PK.match(text) else 'This does not look like a text or CSV file.')
        return res
    if _IBKR_HEAD.search(text):
        return read_ibkr(name, text, opts, res)
    parsed = parse_csv(text)
    rows = parsed.rows
    res.delimiter = parsed.delimiter
    # Find the header: the first row that names at least two columns we know.
    hi = -1
    wanted = [v for v in (clean(opts.mapping[k]) for k in jkeys(opts.mapping)) if v] if (truthy(opts.mapping) and isinstance(opts.mapping, dict)) else []
    for i in range(min(len(rows), 40)):
        if header_score(rows[i].cells, wanted) >= 2:
            hi = i
            break
    if hi < 0:
        res.error = 'No header row found. The first row should name the columns (for example Date, Type, Ticker, Quantity, Price). Download the template to see the layout.'
        return res
    res.preamble = len([r for r in rows[:hi] if not is_blank_row(r.cells)])
    if res.preamble:
        res.notes.append('Skipped ' + js_str(res.preamble) + ' line' + ('s' if res.preamble > 1 else '') + ' above the header.')
    headers = [clean(c) for c in rows[hi].cells]
    res.headers = headers
    body = rows[hi + 1:]
    layout = opts.layout if truthy(opts.layout) else detect_layout(headers)
    if truthy(opts.mapping) and len(jkeys(opts.mapping)) and layout != 'rates' and layout != 'holdings':
        layout = 'generic'
    if not layout:
        res.error = 'The columns (' + ', '.join(headers[:8]) + ') do not match a layout this tool knows. Choose the columns yourself, or use the template.'
        return res
    res.layout = layout
    res.layoutLabel = LAYOUTS[layout].label
    if layout == 'rates':
        return read_rates(res, headers, body)
    if layout == 'holdings':
        return read_holdings(res, headers, body, opts)
    if layout == 'prices':
        return read_prices(res, headers, body)
    res.kind = 'trades'
    # Decide the date order from every date in the file.
    dc = index_of(headers, opts.mapping.date) if (truthy(opts.mapping) and truthy(opts.mapping.date)) else find_col(headers, 'xd' if layout == 'income' else 'date')
    if layout == 'hl':
        dc = find_col(headers, 'date')
    date_vals = [at(r.cells, dc) for r in body] if dc >= 0 else []
    order = decide_order(date_vals, opts.dateOrder)
    res.dateOrder = order
    # The dates the file runs over, cash lines included: what the export covers.
    span = sorted(d for d in (parse_date(v, order.order) for v in date_vals) if d)
    if span:
        res.span = O(**{'from': span[0], 'to': span[-1]})
    if order.reason and order.guessed:
        res.notes.append('Dates: ' + order.reason + '.')
    reader = {'t212': row_t212, 'freetrade': row_freetrade, 'hl': row_hl, 'equity': row_equity, 'coinbase': row_coinbase,
              'generic': row_generic, 'income': row_income}.get(layout)
    ctx = O(headers=headers, sq=[squash(h) for h in headers], order=order.order, name=name, res=res, splits=O(),
            mapping=jor(opts.mapping, O()), decimalComma=parsed.delimiter == ';')

    col_cache, cols_cache = {}, {}

    def col(field):
        if field in col_cache:
            return col_cache[field]
        k = -1
        if truthy(ctx.mapping.get(field)):
            k = index_of(headers, ctx.mapping[field])
        if k < 0:
            k = find_col(headers, field)
        col_cache[field] = k
        return k

    def cols(field):
        if field not in cols_cache:
            cols_cache[field] = find_cols(headers, field)
        return cols_cache[field]
    ctx.col = col
    ctx.cols = cols

    for r in body:
        if is_blank_row(r.cells):
            res.blank += 1
            continue
        res.rows += 1
        first = clean(at(r.cells, 0)).lower()
        if _TOTAL_LINE.search(first) or (len(r.cells) < 3 and len(headers) > 3):
            res.skipped.append(O(line=r.line, reason='too few columns to be a transaction' if len(r.cells) < 3 else 'a total or balance line, not a transaction',
                                 raw=u16slice(', '.join(r.cells), 0, 120)))
            continue
        try:
            out = reader(r.cells, ctx, r.line)
        except Exception as e:  # the JavaScript catches any error in a row reader the same way
            out = O(skip='could not be read (' + str(e) + ')')
        if out is None:
            continue
        if not isinstance(out, list) and truthy(out.skip):
            res.skipped.append(O(line=r.line, reason=out.skip, raw=u16slice(', '.join(r.cells), 0, 120)))
            continue
        if not isinstance(out, list) and truthy(out.cash):
            res.cash += 1
            continue
        for t in (out if isinstance(out, list) else [out]):
            t.file = name
            t.line = r.line
            t.id = name + '#' + js_str(r.line) + (t.idSuffix or '')
            t.pop('idSuffix', None)
            if t.kind == 'dividend':
                res.dividends += 1
            res.txns.append(t)
    finish_splits(ctx, res)
    if layout == 'generic':
        used = set(col(f) for f in ('date', 'side', 'asset', 'name', 'isin', 'qty', 'price', 'priceCcy', 'fx', 'total', 'id', 'account', 'ratio', 'result'))
        used.update([index_of(headers, ctx.mapping.fees)] if truthy(ctx.mapping.fees) else cols('fees'))
        for i, hd in enumerate(headers):
            if i not in used and _COST_LIKE.search(hd):
                res.notes.append('The column "' + hd + '" looks like costs but was not used: if it holds fees, choose the columns yourself.')
    fm = _NAME_SPAN.search(name)
    if fm:
        old = res.span
        res.span = O(**{'from': old['from'] if (old and old['from'] < fm.group(1)) else fm.group(1),
                        'to': old.to if (old and old.to > fm.group(2)) else fm.group(2)})
    res.account = account_for(res, name, ctx)
    for t in res.txns:
        if not truthy(t.account):
            t.account = res.account.label
    if not res.txns and not truthy(res.error):
        res.error = 'No trades could be read from this file.' + (' See the rows it could not read.' if res.skipped else '')
    return res


_COST_LIKE = _rx(r'(^|[^a-z])(fees?|commissions?|comm|charges?|stamp|dealing|brokerage)([^a-z]|\Z)', _AI)
_NAME_SPAN = _rx(r'from[_ -](\d{4}-\d{2}-\d{2})[_ -]to[_ -](\d{4}-\d{2}-\d{2})', _AI)
_SAYS_SIPP = _rx(r'\b(sipp|pension)\b', _AI)
_EXT_ALPHA = _rx(r'\.[a-z]+\Z', _AI)
_EXT_ALNUM = _rx(r'\.[a-z0-9]+\Z', _AI)
_TRAILING_SPACE = _rx(S + r'+\Z')


def account_for(res, name, ctx):
    from_content = res.accountHint if truthy(res.accountHint) else ''
    t = guess_account_type(from_content) or guess_account_type(_EXT_ALPHA.sub('', name, count=1))
    src = 'the file' if (from_content and guess_account_type(from_content)) else ('the file name' if t else '')
    short = LAYOUTS[res.layout].short if res.layout in LAYOUTS else 'Account'
    if res.layout == 'generic':
        # A file in your own layout is named after the file (two brokers' files are two accounts);
        # an account column that says ISA or pension on every row sets the type.
        raws = {}
        for x in (res.txns or []):
            if truthy(x.accountRaw):
                raws[x.accountRaw] = 1
        one = jkeys(raws)
        short = _EXT_ALNUM.sub('', name, count=1)
        if len(one) == 1 and not t:
            t = guess_account_type(one[0])
            if t:
                src = 'the account column'
    typ = t or 'GIA'
    # The type is added to the name unless the name already says it ('Stocks and Shares ISA').
    says = _SAYS_SIPP if typ == 'SIPP' else _rx(r'\b' + typ + r'\b', _AI)
    label = short + ' ' + (('' if res.layout == 'generic' else 'general account') if typ == 'GIA' else ('' if says.search(short) else typ))
    label = _TRAILING_SPACE.sub('', label, count=1)
    return O(label=label, type=typ, source=src or 'assumed', taxFree=typ != 'GIA')


def cell(cells, i):
    return clean(cells[i]) if 0 <= i < len(cells) else ''


def ccy_after(cells, headers, i):
    """Some exports put a value's currency in the unnamed column straight after it."""
    if i < 0 or i + 1 >= len(headers) or clean(headers[i + 1]) != '':
        return ''
    v = cell(cells, i + 1).upper()
    return v if _THREE_UPPER.match(v) else ''


_HEAD_CCY = _rx(r'\b(USD|EUR|GBP|GBX|CHF|JPY|CAD|AUD|HKD|SGD|SEK|NOK|DKK)\b', _AI)
_HEAD_PENCE = _rx(r'\(p\)|pence', _AI)


def ccy_in_header(h):
    """A currency named in a column heading, such as Price (USD) or Fee (£)."""
    h = clean(h)
    m = _HEAD_CCY.search(h)
    if m:
        return m.group(1).upper()
    if _HEAD_PENCE.search(h):
        return 'GBX'
    if '£' in h:
        return 'GBP'
    if '$' in h:
        return 'USD'
    if '€' in h:
        return 'EUR'
    return ''


def num(cells, i, ctx=None):
    return parse_amount(at(cells, i), decimal_comma=bool(ctx and ctx.decimalComma)) if i >= 0 else None


# ---- Trading 212 style ---------------------------------------------------
_SPLIT_LINE = _rx(r'stock split (open|close)')
_OPEN = _rx(r'open')


def row_t212(c, ctx, line=None):
    sq = ctx.sq
    action = cell(c, index_of(sq, 'action'))
    kind = side_of(action)
    al = action.lower()
    date = parse_date(cell(c, index_of(sq, 'time')), ctx.order)
    if not date:
        return O(skip='no date it could read')
    isin, ticker, name = norm_isin(cell(c, index_of(sq, 'isin'))), norm_ticker(cell(c, index_of(sq, 'ticker'))), cell(c, index_of(sq, 'name'))
    qty = num(c, index_of(sq, 'noofshares'), ctx)
    if _SPLIT_LINE.search(al):
        key = date + '|' + (isin or ticker)
        if key not in ctx.splits:
            ctx.splits[key] = O(date=date, isin=isin, ticker=ticker, name=name)
        sp = ctx.splits[key]
        sp['open' if _OPEN.search(al) else 'close'] = abs(jor(qty, 0))
        if _OPEN.search(al):
            sp.line = line
        return None
    if kind == 'dividend':
        dv = num(c, index_of(sq, 'total') if index_of(sq, 'total') >= 0 else index_of(sq, 'totalgbp'), ctx)
        return new_txn(O(kind='dividend', date=date, isin=isin, ticker=ticker, name=name, gbpGross=0 if dv is None else abs(dv), qty=0))
    if kind == 'cash' or not action:
        return O(cash=True)
    if kind != 'buy' and kind != 'sell':
        return O(skip='action "' + action + '" is not a buy or sell')
    if not truthy(qty):
        return O(skip='no number of shares')
    price_i = index_of(sq, 'priceshare') if index_of(sq, 'priceshare') >= 0 else index_of(sq, 'pricepershare')
    pccy_i = index_of(sq, 'currencypriceshare') if index_of(sq, 'currencypriceshare') >= 0 else index_of(sq, 'currencypricepershare')
    price, pccy = num(c, price_i, ctx), cell(c, pccy_i).upper() or 'GBP'
    fx = num(c, index_of(sq, 'exchangerate'), ctx)
    fees = 0
    for f in ['stampdutyreservetax', 'stampduty', 'currencyconversionfee', 'transactionfee', 'finrafee', 'frenchtransactiontax', 'ptmlevy']:
        v = num(c, index_of(sq, f), ctx)
        if truthy(v):
            fees += abs(v)
    # Newer exports have Total and Currency (Total); older ones have Total (GBP).
    tot_i = index_of(sq, 'total') if index_of(sq, 'total') >= 0 else index_of(sq, 'totalgbp')
    total = num(c, tot_i, ctx)
    tccy = (cell(c, index_of(sq, 'currencytotal')).upper() or 'GBP') if index_of(sq, 'total') >= 0 else 'GBP'
    t = new_txn(O(kind=kind, date=date, time=time_part(cell(c, index_of(sq, 'time'))), isin=isin, ticker=ticker, name=name, qty=abs(qty),
                  ref=cell(c, index_of(sq, 'id')), note=action))
    # The broker's own result on a sale, kept to compare with the figure worked out here.
    bres = num(c, index_of(sq, 'result'), ctx) if kind == 'sell' else None
    if bres is not None:
        t.broker = bres
        t.brokerCcy = cell(c, index_of(sq, 'currencyresult')).upper() or 'GBP'
    if pccy in ('GBX', 'GBP'):
        t.ccy = 'GBP'
        t.price = price if pccy == 'GBP' else (None if price is None else price / 100)
    else:
        t.ccy = pccy
        t.price = price
    if total is not None and tccy == 'GBP':
        t.gbpFees = r2(fees)
        t.gbpGross = r2(abs(total) - fees if kind == 'buy' else abs(total) + fees)
        t.fx = fx
    elif price is not None:
        t.gross = abs(qty) * t.price
        t.fees = fees
        if t.ccy == 'GBP':
            t.gbpGross = r2(t.gross)
            t.gbpFees = r2(fees)
        elif truthy(fx):
            t.gbpGross = r2(js_div(t.gross, fx))
            t.gbpFees = r2(fees)
            t.fx = fx
        else:
            t.gbpFees = r2(fees)
    else:
        return O(skip='no price or total')
    return t


def finish_splits(ctx, res):
    for k in jkeys(ctx.splits):
        s = ctx.splits[k]
        if truthy(s.open) and truthy(s.close):
            res.txns.append(new_txn(O(kind='split', date=s.date, isin=s.isin, ticker=s.ticker, name=s.name, ratio=js_div(s.open, s.close),
                                      file=res.name, line=jor(s.line, 0), id=res.name + '#split-' + k,
                                      note='Stock split: ' + fmt_qty(s.close) + ' shares became ' + fmt_qty(s.open))))
        else:
            res.notes.append('A stock split on ' + short_date(s.date) + ' (' + (s.ticker or s.isin) + ') has only one of its two lines; add the split by hand under Corrections.')


# ---- Freetrade style --------------------------------------------------------
_FT_DIVIDEND = _rx(r'DIVIDEND')
_FT_ORDER = _rx(r'ORDER|TRADE')


def row_freetrade(c, ctx, line=None):
    sq = ctx.sq
    typ = cell(c, index_of(sq, 'type')).upper()
    date = parse_date(cell(c, index_of(sq, 'timestamp')), ctx.order)
    if not date:
        return O(skip='no date it could read')
    isin, ticker, name = norm_isin(cell(c, index_of(sq, 'isin'))), norm_ticker(cell(c, index_of(sq, 'ticker'))), cell(c, index_of(sq, 'title'))
    if _FT_DIVIDEND.search(typ):
        dv = num(c, index_of(sq, 'totalamount'), ctx)
        return new_txn(O(kind='dividend', date=date, isin=isin, ticker=ticker, name=name, gbpGross=abs(jor(dv, 0))))
    if typ and not _FT_ORDER.search(typ):
        return O(cash=True)
    side = side_of(cell(c, index_of(sq, 'buysell')))
    if side != 'buy' and side != 'sell':
        return O(skip='no BUY or SELL')
    qty = num(c, index_of(sq, 'quantity'), ctx)
    if not truthy(qty):
        return O(skip='no quantity')
    price = num(c, index_of(sq, 'pricepershareinaccountcurrency'), ctx)
    total = num(c, index_of(sq, 'totalamount'), ctx)
    fees = 0
    for f in ['stampduty', 'fxfeeamount']:
        v = num(c, index_of(sq, f), ctx)
        if truthy(v):
            fees += abs(v)
    t = new_txn(O(kind=side, date=date, time=time_part(cell(c, index_of(sq, 'timestamp'))), isin=isin, ticker=ticker, name=name, qty=abs(qty),
                  ref=cell(c, index_of(sq, 'orderid')), price=price))
    if price is not None:
        t.gbpGross = r2(abs(qty) * price)
    elif total is not None:
        t.gbpGross = r2(abs(total) - fees if side == 'buy' else abs(total) + fees)
    else:
        return O(skip='no price or total')
    t.gbpFees = r2(fees)
    return t


# ---- Hargreaves Lansdown style: prices in pence, the trade in the description
_HL_DESC = _rx(r'^(bought|purchase|buy|sold|sale|sell)' + S + r'+([\d,.]+)' + S + r'+(' + DOT + r'*)\Z', _AI)
_HL_DIV = _rx(r'dividend|distribution', _AI)
_HL_DIV_PREFIX = _rx(r'^(dividend|distribution)' + S + r'*(on|from)?' + S + r'*', _AI)
_HL_BUY = _rx(r'^(bought|purchase|buy)', _AI)
_HL_AT_PRICE = _rx(S + r'+@' + S + r'*[\d.,]+p?\Z', _AI)
_HL_CLASS = _rx(S + r'+(ordinary|ord|common|units?)\b' + DOT + r'*\Z', _AI)


def row_hl(c, ctx, line=None):
    sq = ctx.sq
    date = parse_date(cell(c, index_of(sq, 'tradedate')), ctx.order) or parse_date(cell(c, ctx.col('date')), ctx.order)
    if not date:
        return O(skip='no date it could read')
    desc = cell(c, index_of(sq, 'description'))
    m = _HL_DESC.match(desc)
    if not m:
        if _HL_DIV.search(desc):
            dv = num(c, index_of(sq, 'value£') if has_any(sq, ['value£']) else index_of(sq, 'value'), ctx)
            return new_txn(O(kind='dividend', date=date, name=_HL_DIV_PREFIX.sub('', desc, count=1), gbpGross=abs(jor(dv, 0))))
        return O(cash=True)
    side = 'buy' if _HL_BUY.match(m.group(1)) else 'sell'
    qty = jor(parse_amount(m.group(2)), num(c, index_of(sq, 'quantity'), ctx))
    name = _HL_CLASS.sub('', _HL_AT_PRICE.sub('', m.group(3), count=1), count=1)
    unit_p = num(c, index_of(sq, 'unitcostp'), ctx)
    val = num(c, index_of(sq, 'value£') if index_of(sq, 'value£') >= 0 else index_of(sq, 'value'), ctx)
    if not truthy(qty):
        return O(skip='no quantity in "' + desc + '"')
    t = new_txn(O(kind=side, date=date, name=name, qty=abs(qty), ref=cell(c, index_of(sq, 'reference')),
                  price=unit_p / 100 if unit_p is not None else None, note=desc))
    if val is not None:
        t.gbpGross = r2(abs(val))
        t.gbpFees = 0
        t.feesIncluded = True
    elif unit_p is not None:
        t.gbpGross = r2(abs(qty) * unit_p / 100)
        t.gbpFees = 0
    else:
        return O(skip='no value or unit cost')
    return t


# ---- Share plan (RSU releases, ESPP purchases, sales) ----------------------
_PURCHASE = _rx(r'^purchase\Z', _AI)

def row_equity(c, ctx, line=None):
    col = ctx.col
    date = parse_date(cell(c, col('date')), ctx.order)
    if not date:
        return O(skip='no date it could read')
    action = cell(c, col('side'))
    kind = side_of(action)
    if kind == 'buy' and _PURCHASE.match(action):
        kind = 'espp'
    # Plan histories describe the event, not the company, so the ticker names the holding.
    ticker = norm_ticker(cell(c, col('asset')))
    name = ticker
    if kind in ('ignore', 'cash', 'dividend'):
        return O(cash=True)
    qty = num(c, col('qty'), ctx)
    if not truthy(qty):
        return O(skip='no quantity')
    fmv_i = find_col(ctx.headers, 'fmv')
    fmv_raw = cell(c, fmv_i)
    fmv, price = parse_amount(fmv_raw), num(c, col('price'), ctx)
    ccy = (cell(c, col('priceCcy')) or amount_ccy(fmv_raw) or amount_ccy(cell(c, col('price'))) or 'USD').upper()
    fees = 0
    for i in find_cols(ctx.headers, 'fees'):
        v = num(c, i, ctx)
        if truthy(v):
            fees += abs(v)
    t = new_txn(O(date=date, ticker=ticker, name=name, qty=abs(qty), ccy=ccy, ref=cell(c, col('id')), note=action))
    if kind == 'vest' or kind == 'espp':
        mv = fmv if fmv is not None else price
        if mv is None:
            return O(skip='no market value for this ' + ('release' if kind == 'vest' else 'purchase'))
        t.kind = 'buy'
        t.sub = kind
        t.price = mv
        t.gross = abs(qty) * mv
        t.fees = 0
        if kind == 'espp' and price is not None and fmv is not None:
            t.note = 'ESPP purchase: paid ' + js_str(price) + ' a share, market value ' + js_str(fmv) + '; the cost used is the market value'
    elif kind == 'sell':
        if price is None:
            return O(skip='no sale price')
        t.kind = 'sell'
        t.price = price
        t.gross = abs(qty) * price
        t.fees = fees
    elif kind == 'buy':
        p = price if price is not None else fmv
        if p is None:
            return O(skip='no price')
        t.kind = 'buy'
        t.price = p
        t.gross = abs(qty) * p
        t.fees = fees
    else:
        return O(skip='action "' + action + '" is not a release, purchase or sale')
    if ccy == 'GBP':
        t.gbpGross = r2(t.gross)
        t.gbpFees = r2(t.fees)
    return t


# ---- Coinbase style --------------------------------------------------------
_CB_CONVERT = _rx(r'convert')
_CB_CONVERTED = _rx(r'([\d.,]+)' + S + r'+([A-Z0-9]+)' + S + r'+to' + S + r'+([\d.,]+)' + S + r'+([A-Z0-9]+)', _AI)
_CB_MOVE = _rx(r'^(send|receive|withdrawal|deposit)\Z')
_CB_IN = _rx(r'receive|deposit|in\Z')


def row_coinbase(c, ctx, line=None):
    sq = ctx.sq
    date = parse_date(cell(c, index_of(sq, 'timestamp')), ctx.order)
    if not date:
        return O(skip='no date it could read')
    typ = cell(c, index_of(sq, 'transactiontype'))
    kind, tl = side_of(typ), typ.lower()
    asset = cell(c, index_of(sq, 'asset')).upper()
    qty = num(c, index_of(sq, 'quantitytransacted'), ctx)
    pccy = (cell(c, index_of(sq, 'pricecurrency')) or cell(c, index_of(sq, 'spotpricecurrency')) or 'GBP').upper()
    price = num(c, index_of(sq, 'priceattransaction') if has_any(sq, ['priceattransaction']) else index_of(sq, 'spotpriceattransaction'), ctx)
    sub = num(c, index_of(sq, 'subtotal'), ctx)
    fees = num(c, index_of(sq, 'feesandorspread'), ctx)
    notes = cell(c, index_of(sq, 'notes'))
    ref = cell(c, index_of(sq, 'id'))
    if not asset:
        return O(skip='no asset')
    if qty is None:
        return O(skip='no quantity')
    gross = abs(sub) if sub is not None else (abs(qty) * price if price is not None else None)
    base = O(date=date, time=time_part(cell(c, index_of(sq, 'timestamp'))), ticker=asset, name=asset, cls='crypto', ref=ref, ccy=pccy, price=price)

    def money(t, g, f):
        t.gross = g
        t.fees = jor(f, 0)
        if pccy == 'GBP':
            t.gbpGross = r2(g)
            t.gbpFees = r2(jor(f, 0))
        return t

    def extend(extra):
        o = O(base)
        o.update(extra)
        return o

    if _CB_CONVERT.search(tl):
        m = _CB_CONVERTED.search(notes)
        if not m:
            return O(skip='a conversion without "Converted X ABC to Y XYZ" in its notes')
        if gross is None:
            return O(skip='a conversion with no value in pounds')
        out = money(new_txn(extend(O(kind='sell', ticker=m.group(2).upper(), name=m.group(2).upper(), qty=parse_amount(m.group(1)),
                                     note='Converted to ' + m.group(4).upper()))), gross, abs(jor(fees, 0)))
        inn = money(new_txn(extend(O(kind='buy', ticker=m.group(4).upper(), name=m.group(4).upper(), qty=parse_amount(m.group(3)), sub='convert',
                                     note='Converted from ' + m.group(2).upper(), idSuffix='b', ref=ref + '-in' if ref else ''))), gross, 0)
        inn.price = js_div(gross, js_number(inn.qty))
        out.price = js_div(gross, js_number(out.qty))
        return [out, inn]
    if kind == 'reward':
        if gross is None:
            return O(skip='a reward with no value in pounds')
        return money(new_txn(extend(O(kind='buy', sub='reward', qty=abs(qty), note=typ + ' (also income for tax)'))), gross, 0)
    if kind == 'transfer-in' or kind == 'transfer-out' or _CB_MOVE.match(tl):
        return new_txn(extend(O(kind='transfer-in' if (_CB_IN.search(tl) or kind == 'transfer-in') else 'transfer-out', qty=abs(qty), note=typ)))
    if kind != 'buy' and kind != 'sell':
        return O(skip='type "' + typ + '" is not a buy, sell, conversion or reward')
    if gross is None:
        return O(skip='no price or subtotal')
    return money(new_txn(extend(O(kind=kind, qty=abs(qty), note=typ))), gross, abs(jor(fees, 0)))


# ---- Fund distributions: accumulation income per unit, by ex-dividend date ----
# For accumulation units the income stays in the fund, is taxed as income, and is
# added to the cost of the pool, so it is not taxed again as a gain.
_HAS_SPACE = _rx(S)
_INC_PENCE = _rx(r'pence|\(p\)|p\Z', _AI)
_INC_TYPE = _rx(r'\binc(ome)?\b(?!' + DOT + r'*acc)', _AI)
_ACC = _rx(r'acc', _AI)


def row_income(c, ctx, line=None):
    sq, xd_i, pu_i = ctx.sq, find_col(ctx.headers, 'xd'), -1
    for i, h in enumerate(sq):
        if h in SYN.perUnit or bare(h) in SYN.perUnit:
            pu_i = i
            break
    date = parse_date(cell(c, xd_i), ctx.order)
    if not date:
        return O(skip='no ex-dividend date it could read')
    raw = cell(c, pu_i)
    amt = parse_amount(raw, full=True, decimal_comma=bool(ctx.decimalComma))
    if not amt or not (amt.value > 0):
        return O(skip='no amount per unit')
    pence = amt.pence or bool(_INC_PENCE.search(clean(at(ctx.headers, pu_i)))) or ccy_in_header(at(ctx.headers, pu_i)) == 'GBX'
    typ = cell(c, find_col(ctx.headers, 'side'))
    if typ and _INC_TYPE.search(typ) and not _ACC.search(typ):
        return O(cash=True)
    isin, tk, nm = norm_isin(cell(c, find_col(ctx.headers, 'isin'))), cell(c, find_col(ctx.headers, 'asset')), cell(c, find_col(ctx.headers, 'name'))
    if not isin and norm_isin(tk):
        isin = norm_isin(tk)
        tk = ''
    if _HAS_SPACE.search(tk) and u16len(tk) > 8:
        nm = nm or tk
        tk = ''
    if not isin and not tk and not nm:
        return O(skip='no fund named')
    return new_txn(O(kind='income', date=date, isin=isin, ticker=norm_ticker(tk), name=nm or tk,
                     perUnit=amt.value / 100 if (pence and not amt.pence) else amt.value, note='Accumulation income'))


# ---- Any other layout: columns found by name, or chosen by the user --------
_GEN_RATIO = _rx(r'^([\d.]+)' + S + r'*(?:[:/]|for)' + S + r'*([\d.]+)\Z', _AI)


def row_generic(c, ctx, line=None):
    col = ctx.col
    date_raw = cell(c, col('date'))
    date = parse_date(date_raw, ctx.order)
    if not date:
        return O(skip='date "' + date_raw + '" could not be read' if date_raw else 'no date')
    qty = num(c, col('qty'), ctx)
    side_raw = cell(c, col('side'))
    kind = side_of(side_raw) if col('side') >= 0 else None
    if col('side') < 0 and qty is not None:
        kind = 'sell' if qty < 0 else 'buy'
    if not kind and qty is not None and qty < 0:
        kind = 'sell'
    isin = norm_isin(cell(c, col('isin')))
    ticker_raw = cell(c, col('asset'))
    # A 'ticker' column holding several words is really a name (HARBOUR RAIL PLC ORD 10P).
    wordy = bool(_HAS_SPACE.search(ticker_raw)) and u16len(ticker_raw) > 8
    ticker, name = '' if wordy else norm_ticker(ticker_raw), cell(c, col('name')) or ticker_raw
    if not isin and norm_isin(ticker_raw):
        isin = norm_isin(ticker_raw)
        ticker = ''
    if not isin and not ticker and not name:
        return O(skip='no ticker, ISIN or name')
    if kind == 'cash' or kind == 'ignore':
        return O(cash=True)
    if kind == 'dividend':
        dv = num(c, col('total'), ctx)
        return new_txn(O(kind='dividend', date=date, isin=isin, ticker=ticker, name=name, gbpGross=abs(jor(dv, 0))))
    if kind == 'income':
        ia = parse_amount(cell(c, col('total')), decimal_comma=bool(ctx.decimalComma))
        if not (abs(jor(ia, 0)) > 0):
            return O(skip='income added to cost needs an amount in pounds')
        return new_txn(O(kind='income', date=date, isin=isin, ticker=ticker, name=name, amount=r2(abs(ia)), note=side_raw))
    if kind == 'split':
        ratio_raw = cell(c, col('ratio')) or cell(c, col('qty'))
        rm = _GEN_RATIO.match(ratio_raw)
        ratio = js_div(js_parse_float(rm.group(1)), js_parse_float(rm.group(2))) if rm else parse_amount(ratio_raw)
        if not truthy(ratio) or ratio <= 0:
            return O(skip='a split without a ratio such as 4:1')
        return new_txn(O(kind='split', date=date, isin=isin, ticker=ticker, name=name, ratio=ratio, note='Split ' + ratio_raw))
    sub = None
    if kind in ('vest', 'espp', 'reward'):
        sub = kind
        kind = 'buy'
    if kind == 'transfer-in' or kind == 'transfer-out':
        return new_txn(O(kind=kind, date=date, isin=isin, ticker=ticker, name=name, qty=abs(jor(qty, 0)), note=side_raw))
    if kind != 'buy' and kind != 'sell':
        return O(skip='"' + side_raw + '" is not a buy or sell' if side_raw else 'no buy or sell')
    if not truthy(qty):
        return O(skip='no quantity')
    price_raw = cell(c, col('price'))
    pr = parse_amount(price_raw, full=True, decimal_comma=bool(ctx.decimalComma))
    price = pr.value if pr else None
    price_i = col('price')
    ccy_col = cell(c, col('priceCcy')).upper() or ccy_after(c, ctx.headers, price_i) or ccy_in_header(at(ctx.headers, price_i) or '')
    ccy = ccy_col or (pr and pr.ccy) or 'GBP'
    if ccy == 'GBX':
        ccy = 'GBP'
        if price is not None and not (pr and pr.pence):
            price = price / 100
    if pr and pr.pence:
        ccy = 'GBP'
    # Fee columns are in pounds when their name says so, otherwise in the trade's currency.
    fees, fees_gbp = 0, 0
    fee_cols = [index_of(ctx.headers, ctx.mapping.fees)] if truthy(ctx.mapping.fees) else ctx.cols('fees')
    for i in fee_cols:
        v = num(c, i, ctx)
        if not truthy(v):
            continue
        fc = ccy_after(c, ctx.headers, i) or ccy_in_header(at(ctx.headers, i) or '')
        if fc == 'GBP' or (not fc and ccy == 'GBP'):
            fees_gbp += abs(v)
        else:
            fees += abs(v)
    fx = num(c, col('fx'), ctx)
    tot_i = col('total')
    tot = parse_amount(cell(c, tot_i), full=True, decimal_comma=bool(ctx.decimalComma))
    if tot and not tot.ccy:
        tot.ccy = ccy_after(c, ctx.headers, tot_i) or ccy_in_header(at(ctx.headers, tot_i) or '') or None
    tot_gbp = abs(tot.value) if (tot and (tot.ccy == 'GBP' or (not tot.ccy and ccy == 'GBP'))) else None
    t = new_txn(O(kind=kind, sub=sub or '', date=date, time=time_part(date_raw), isin=isin, ticker=ticker, name=name, qty=abs(qty), price=price, ccy=ccy,
                  ref=cell(c, col('id')), cls='crypto' if looks_crypto(ticker) else 'share', note=side_raw))
    acct = cell(c, col('account'))
    if acct:
        t.accountRaw = acct
    res_i = col('result')
    if kind == 'sell' and res_i >= 0 and cell(c, res_i) != '':
        rr = parse_amount(cell(c, res_i), full=True, decimal_comma=bool(ctx.decimalComma))
        if rr:
            t.broker = rr.value
            t.brokerCcy = rr.ccy or ccy_after(c, ctx.headers, res_i) or ccy_in_header(at(ctx.headers, res_i)) or 'GBP'
    if price is not None and ccy == 'GBP':
        t.gross = abs(qty) * price
        t.gbpGross = r2(t.gross)
        t.gbpFees = r2(fees_gbp)
    elif price is not None and truthy(fx):
        t.gross = abs(qty) * price
        t.fx = fx
        t.gbpGross = r2(js_div(t.gross, fx))
        t.gbpFees = r2(fees_gbp + js_div(fees, fx))
    elif tot_gbp is not None:
        # A total in pounds already has the exchange rate in it: for a buy it includes fees, for a sale fees are taken off.
        all_fees = fees_gbp + (js_div(fees * tot_gbp, abs(qty) * price) if (truthy(fees) and truthy(price)) else fees)
        t.gbpFees = r2(all_fees)
        t.gbpGross = r2(tot_gbp - all_fees if kind == 'buy' else tot_gbp + all_fees)
        if truthy(price):
            t.gross = abs(qty) * price
    elif price is not None:
        # Priced in another currency with no rate in the file: converted later at the day's rate.
        t.gross = abs(qty) * price
        t.fees = fees
        t.feesGbp = fees_gbp
        t.gbpFees = None
    elif tot:
        t.ccy = tot.ccy or ccy
        t.gross = abs(tot.value)
        t.fees = fees
    else:
        return O(skip='no price or total')
    if t.gbpGross is not None and t.gbpGross < 0:
        return O(skip='fees are larger than the total')
    return t


# ---- Interactive Brokers activity statement (sections in one CSV) ---------
_IB_ACCOUNT_TYPE = _rx(r'account type', _AI)
_IB_PERIOD = _rx(r'period', _AI)
_IB_RANGE = _rx(r'^(' + DOT + r'+?)' + S + r'+-' + S + r'+(' + DOT + r'+)\Z')
_IB_SPLIT = _rx(r'^([A-Z0-9.]+)\(([A-Z0-9]{12})\)' + S + r'+Split' + S + r'+(\d+(?:\.\d+)?)' + S + r'+for' + S + r'+(\d+(?:\.\d+)?)', _AI)
_IB_DISC = _rx(r'^(Order|Trade)\Z', _AI)
_IB_CASH = _rx(r'forex|cash', _AI)
_IB_OTHER = _rx(r'option|future|warrant|bond', _AI)
_IB_CRYPTO = _rx(r'crypto', _AI)


def read_ibkr(name, text, opts, res):
    parsed = parse_csv(text, ',')
    res.layout = 'ibkr'
    res.layoutLabel = LAYOUTS.ibkr.label
    res.kind = 'trades'
    heads, info, splits = O(), O(), []
    for r in parsed.rows:
        c = r.cells
        sec, what = clean(at(c, 0)), clean(at(c, 1))
        if what == 'Header':
            heads[sec] = [clean(x) for x in c[2:]]
            continue
        if what != 'Data':
            continue
        h = heads.get(sec) or []

        def get(n, h=h, c=c):
            i = index_of(h, n)
            return clean(at(c, i + 2)) if i >= 0 else ''
        if sec == 'Statement' and _IB_PERIOD.search(js_str(at(c, 2)) if at(c, 2) is not None else 'undefined'):
            pm = _IB_RANGE.match(clean(at(c, 3)))
            if pm and parse_date(pm.group(1)) and parse_date(pm.group(2)):
                res.span = O(**{'from': parse_date(pm.group(1)), 'to': parse_date(pm.group(2))})
            continue
        if sec == 'Account Information':
            if _IB_ACCOUNT_TYPE.search(js_str(at(c, 2)) if at(c, 2) is not None else 'undefined'):
                res.accountHint = clean(at(c, 3))
            continue
        if sec == 'Financial Instrument Information':
            sym = get('Symbol')
            if sym:
                info[sym] = O(name=get('Description'), isin=norm_isin(get('Security ID')))
            continue
        if sec == 'Corporate Actions':
            d = get('Description')
            m = _IB_SPLIT.match(d)
            if m:
                splits.append(O(line=r.line, date=parse_date(get('Date/Time') or get('Report Date'), 'dmy'), ticker=m.group(1), isin=norm_isin(m.group(2)),
                                ratio=js_div(js_parse_float(m.group(3)), js_parse_float(m.group(4))), text=d))
            elif d:
                res.notes.append('A corporate action it does not handle was left out: ' + u16slice(d, 0, 80))
            continue
        if sec != 'Trades':
            continue
        res.rows += 1
        disc = get('DataDiscriminator')
        if disc and not _IB_DISC.match(disc):
            res.rows -= 1
            continue
        cat = get('Asset Category')
        if _IB_CASH.search(cat):
            res.cash += 1
            continue
        if _IB_OTHER.search(cat):
            res.skipped.append(O(line=r.line, reason=cat + ' are not handled (shares, funds and crypto only)', raw=u16slice(', '.join(c), 0, 120)))
            continue
        date = parse_date(get('Date/Time'), 'dmy')
        q, p, fee, ccy = parse_amount(get('Quantity')), parse_amount(get('T. Price')), jor(parse_amount(get('Comm/Fee')), 0), get('Currency').upper() or 'USD'
        if not date or not truthy(q) or p is None:
            res.skipped.append(O(line=r.line, reason='no date it could read' if not date else 'no quantity or price', raw=u16slice(', '.join(c), 0, 120)))
            continue
        sym = get('Symbol')
        t = new_txn(O(kind='buy' if q > 0 else 'sell', date=date, time=time_part(get('Date/Time')), ticker=norm_ticker(sym), qty=abs(q), price=p, ccy=ccy,
                      gross=abs(q) * p, fees=abs(fee), cls='crypto' if _IB_CRYPTO.search(cat) else 'share', file=name, line=r.line,
                      id=name + '#' + js_str(r.line)))
        if ccy == 'GBP':
            t.gbpGross = r2(t.gross)
            t.gbpFees = r2(t.fees)
        t._sym = sym
        rpl = parse_amount(get('Realized P/L')) if q < 0 else None
        if rpl is not None:
            t.broker = rpl
            t.brokerCcy = ccy
        res.txns.append(t)
    for t in res.txns:
        i = info.get(t._sym)
        if i:
            t.name = i.name
            t.isin = i.isin
        t.pop('_sym', None)
    for s in splits:
        if not s.date:
            continue
        res.txns.append(new_txn(O(kind='split', date=s.date, ticker=norm_ticker(s.ticker), isin=s.isin, ratio=s.ratio, file=name, line=s.line,
                                  id=name + '#' + js_str(s.line), note=u16slice(s.text, 0, 80))))
    res.account = account_for(res, name, None)
    for t in res.txns:
        t.account = res.account.label
    if not res.txns:
        res.error = 'No share trades found in the Trades section.'
    return res


# ---- Exchange rates --------------------------------------------------------
BOE_CODES = {'US': 'USD', 'ER': 'EUR', 'JY': 'JPY', 'SF': 'CHF', 'CD': 'CAD', 'AD': 'AUD', 'ND': 'NZD', 'SK': 'SEK', 'DK': 'DKK', 'NK': 'NOK',
             'HD': 'HKD', 'SG': 'SGD', 'IN': 'INR', 'CY': 'CNY', 'ZR': 'ZAR'}
CCY_WORDS = [(_rx(r'us' + S + r'*\$|dollar' + DOT + r'*us|\busd\b', _AI), 'USD'), (_rx(r'euro|\beur\b', _AI), 'EUR'),
             (_rx(r'yen|\bjpy\b', _AI), 'JPY'), (_rx(r'swiss|\bchf\b', _AI), 'CHF'), (_rx(r'canad|\bcad\b', _AI), 'CAD'),
             (_rx(r'austral|\baud\b', _AI), 'AUD'), (_rx(r'hong kong|\bhkd\b', _AI), 'HKD'), (_rx(r'singapore|\bsgd\b', _AI), 'SGD'),
             (_rx(r'swedish|\bsek\b', _AI), 'SEK'), (_rx(r'danish|\bdkk\b', _AI), 'DKK'), (_rx(r'norweg|\bnok\b', _AI), 'NOK')]
_BOE_HEADER = _rx(r'XUDL([A-Z]{2})S', _AI)
_THREE_UPPER = _rx(r'^[A-Z]{3}\Z')


def ccy_from_header(h):
    m = _BOE_HEADER.search(h)
    if m and m.group(1).upper() in BOE_CODES:
        return BOE_CODES[m.group(1).upper()]
    for pat, code in CCY_WORDS:
        if pat.search(h):
            return code
    if _THREE_UPPER.match(clean(h)) and clean(h) != 'GBP':
        return clean(h)
    return None


def read_rates(res, headers, body):
    res.kind = 'rates'
    sq = [squash(h) for h in headers]
    rates = O()
    n = [0]

    def add(ccy, frm, to, rate):
        if not ccy or not frm or not (rate is not None and rate > 0):
            return False
        rates.setdefault(ccy, []).append(O(**{'from': frm, 'to': to or '', 'rate': rate}))
        n[0] += 1
        return True
    ccy_col = index_of(sq, 'currencycode') if index_of(sq, 'currencycode') >= 0 else (index_of(sq, 'ccy') if index_of(sq, 'ccy') >= 0 else index_of(sq, 'currency'))
    rate_col = -1
    for k in ['currencyunitsper£1', 'unitsper£1', 'currencyunitsperpound', 'rate', 'exchangerate', 'spotrate']:
        rate_col = index_of(sq, k)
        if rate_col >= 0:
            break
    date_col, start_col, end_col, period_col = index_of(sq, 'date'), index_of(sq, 'startdate'), index_of(sq, 'enddate'), index_of(sq, 'period')
    long_ = ccy_col >= 0 and rate_col >= 0
    dates = [at(r.cells, date_col if date_col >= 0 else (start_col if start_col >= 0 else 0)) for r in body]
    order = decide_order(dates, None).order
    for r in body:
        if is_blank_row(r.cells):
            continue
        res.rows += 1
        c = r.cells
        if long_:
            ccy, rate = clean(at(c, ccy_col)).upper(), parse_amount(at(c, rate_col))
            frm = parse_date(cell(c, start_col if start_col >= 0 else (date_col if date_col >= 0 else period_col)), order)
            to = parse_date(cell(c, end_col), order) if end_col >= 0 else ''
            if frm and not to and (start_col < 0 and date_col < 0):
                to = month_end(frm)
            if not add(ccy if _THREE_UPPER.match(ccy) else ccy_from_header(ccy), frm, to, rate):
                res.skipped.append(O(line=r.line, reason='no currency, date or rate it could read', raw=u16slice(', '.join(c), 0, 100)))
            continue
        d = parse_date(cell(c, date_col if date_col >= 0 else 0), order)
        if not d:
            res.skipped.append(O(line=r.line, reason='no date it could read', raw=u16slice(', '.join(c), 0, 100)))
            continue
        for i, h in enumerate(headers):
            if i == (date_col if date_col >= 0 else 0):
                continue
            ccy, v = ccy_from_header(h), parse_amount(at(c, i))
            if ccy and truthy(v):
                add(ccy, d, '', v)
    for k in jkeys(rates):
        rates[k].sort(key=lambda e: e['from'])
    res.rates = rates
    res.rateCount = n[0]
    res.currencies = jkeys(rates)
    if not n[0]:
        res.error = 'No exchange rates could be read. Expected a Bank of England download (DATE and XUDLUSS columns), HMRC monthly rates, or Date, Currency, Rate.'
    return res


def month_end(iso):
    y, m = js_number(iso[0:4]), js_number(iso[5:7])
    return iso_from_day_num(day_num(ymd(y + 1 if m == 12 else y, 1 if m == 12 else m + 1, 1)) - 1)


# ---- Price list: today's prices, used to plan sales (not part of the gains) -------
def read_prices(res, headers, body):
    res.kind = 'prices'
    asset_i, isin_i, name_i, price_i = find_col(headers, 'asset'), find_col(headers, 'isin'), find_col(headers, 'name'), find_col(headers, 'price')
    hc = ccy_in_header(at(headers, price_i) or '')
    pence = hc == 'GBX'
    ccy_i = find_col(headers, 'priceCcy')
    lst = []
    for r in body:
        if is_blank_row(r.cells):
            continue
        res.rows += 1
        c = r.cells
        pr = parse_amount(at(c, price_i), full=True)
        if not pr or not (pr.value > 0):
            res.skipped.append(O(line=r.line, reason='no price it could read', raw=u16slice(', '.join(c), 0, 100)))
            continue
        # Planning works in pounds: a price in another currency is left out rather than misread.
        ccy = cell(c, ccy_i).upper() or pr.ccy or ('GBP' if hc == 'GBX' else hc) or 'GBP'
        if ccy != 'GBP' and ccy != 'GBX':
            res.skipped.append(O(line=r.line, reason='the price is in ' + ccy + ': give prices in pounds', raw=u16slice(', '.join(c), 0, 100)))
            continue
        row_pence = pence or ccy == 'GBX'
        isin, tk, nm = norm_isin(cell(c, isin_i)), cell(c, asset_i), cell(c, name_i)
        if not isin and norm_isin(tk):
            isin, tk = norm_isin(tk), ''
        lst.append(O(isin=isin, ticker=norm_ticker(tk), name=nm,
                     price=(pr.value if pr.pence else js_div(pr.value, 100)) if (row_pence or pr.pence) else pr.value))
    res.prices = lst
    res.notes.append('A price list: used for planning sales, not for the gains.')
    if not lst:
        res.error = 'No prices could be read.'
    return res


# ---- Holdings statement: what the broker says you hold --------------------
_HOLD_SKIP = _rx(r'^(total|cash|grand total)')
_ISO_IN_NAME = _rx(r'(\d{4}-\d{2}-\d{2})')


def read_holdings(res, headers, body, opts=None):
    res.kind = 'holdings'
    asset_i, isin_i, name_i, qty_i = find_col(headers, 'asset'), find_col(headers, 'isin'), find_col(headers, 'name'), find_col(headers, 'qty')
    date_i = find_col(headers, 'asAt')
    if date_i < 0:
        date_i = find_col(headers, 'date')
    lst, dates = [], []
    for r in body:
        if is_blank_row(r.cells):
            continue
        res.rows += 1
        c = r.cells
        q = parse_amount(at(c, qty_i))
        first = clean(at(c, 0)).lower()
        if _HOLD_SKIP.search(first):
            continue
        if q is None:
            res.skipped.append(O(line=r.line, reason='no quantity it could read', raw=u16slice(', '.join(c), 0, 100)))
            continue
        isin, tk, nm = norm_isin(cell(c, isin_i)), cell(c, asset_i), cell(c, name_i)
        if not isin and norm_isin(tk):
            isin = norm_isin(tk)
            tk = ''
        if _HAS_SPACE.search(tk) and u16len(tk) > 8:
            nm = nm or tk
            tk = ''
        lst.append(O(line=r.line, isin=isin, ticker=norm_ticker(tk), name=nm, qty=q))
        if date_i >= 0:
            d = parse_date(cell(c, date_i), 'dmy')
            if d:
                dates.append(d)
    m = _ISO_IN_NAME.search(res.name)
    res.statementDate = sorted(dates)[-1] if dates else (m.group(1) if m else '')
    res.holdings = lst
    res.account = account_for(res, res.name, None)
    if not lst:
        res.error = 'No holdings could be read.'
    return res


# ---------------------------------------------------------------------------
# 03 The ledger: one list of every buy, sell and split in your taxable
# accounts, in pounds, with each holding recognised across brokers and every
# duplicate, gap and guess written down.
# ---------------------------------------------------------------------------

STOP = {'plc', 'inc', 'ltd', 'limited', 'the', 'ordinary', 'ord', 'shares', 'share', 'class', 'a', 'acc', 'accumulation', 'dist',
        'corp', 'corporation', 'co', 'sa', 'ag', 'nv', 'se', 'of', 'and', '&', 'gbp', 'usd', 'etf', 'ucits', 'adr'}
_NAME_CHARS = _rx(r'[^a-z0-9& ]+')
_WS_SPLIT = _rx(S + r'+')
_PENCE_WORD = _rx(r'^\d+(\.\d+)?p\Z')
_DIGITS = _rx(r'^\d+\Z')


def name_tokens(s):
    return [w for w in _WS_SPLIT.split(_NAME_CHARS.sub(' ', clean(s).lower()))
            if w and w not in STOP and not _PENCE_WORD.match(w) and not _DIGITS.match(w)]


def name_similarity(a, b):
    A, B = name_tokens(a), name_tokens(b)
    if not A or not B:
        return 0
    set_b = set(B)
    inter = len(set(w for w in A if w in set_b))
    union = len(set_b | set(A))
    return inter / union


def norm_name(s):
    return ' '.join(name_tokens(s))


_THREE_CAPS = _rx(r'[A-Z]{3}')
_SPLIT_KEEP_WS = _rx('(' + S + '+)')
_ALL_WS = _rx('^' + S + r'+\Z')
_PRETTY_KEEP = {'PLC': 'plc', 'ETF': 'ETF', 'UK': 'UK', 'US': 'US', 'USA': 'USA', 'ADR': 'ADR', 'REIT': 'REIT', 'ESG': 'ESG', 'FTSE': 'FTSE',
                'MSCI': 'MSCI', 'S&P': 'S&P'}


def pretty_name(s):
    """'OSTLER ROBOTICS CORP' reads better as 'Ostler Robotics Corp'."""
    s = clean(s)
    if not s or s != s.upper() or u16len(s) <= 5 or not _THREE_CAPS.search(s):
        return s
    return ''.join(_PRETTY_KEEP.get(w) or (w if _ALL_WS.match(w) else w[:1] + w[1:].lower()) for w in _SPLIT_KEEP_WS.split(s))


def lookup_rate(rates, ccy, date):
    lst = rates.get(ccy)
    if not lst:
        return None
    lo, hi, best = 0, len(lst) - 1, -1
    while lo <= hi:
        mid = (lo + hi) >> 1
        if lst[mid]['from'] <= date:
            best = mid
            lo = mid + 1
        else:
            hi = mid - 1
    i = best
    while i >= 0 and i >= best - 40:
        e = lst[i]
        if e.to:
            if e.to >= date:
                return O(rate=e.rate, date=e['from'], ranged=True)
            i -= 1
            continue
        if day_num(date) - day_num(e['from']) <= 7:
            return O(rate=e.rate, date=e['from'], ranged=False)
        return None
    return None


def _rate_cmp(a, b):
    if a['from'] < b['from']:
        return -1
    if a['from'] > b['from']:
        return 1
    return -1 if (a.to or '') < (b.to or '') else 1


def merge_rates(reads):
    out = O()
    for r in reads:
        if r.kind != 'rates' or not r.rates:
            continue
        for c in jkeys(r.rates):
            out[c] = (out.get(c) or []) + r.rates[c]
    for c in jkeys(out):
        out[c].sort(key=cmp_to_key(_rate_cmp))
    return out


KIND_ORDER = {'split': 0, 'income': 0.5, 'buy': 1, 'transfer-in': 2, 'sell': 3, 'transfer-out': 4, 'dividend': 5}


def txn_sort(a, b):
    if a.date != b.date:
        return -1 if a.date < b.date else 1
    ka = KIND_ORDER[a.kind] if a.kind in KIND_ORDER else 9
    kb = KIND_ORDER[b.kind] if b.kind in KIND_ORDER else 9
    if ka != kb:
        return ka - kb
    if a.file != b.file:
        return -1 if jlt(a.file, b.file) else 1
    return a.line - b.line


TXN_KEY = cmp_to_key(txn_sort)


def build_ledger(reads, project=None):
    project = project if project is not None else O()
    man = jor(project.manual, O())
    accounts = jor(project.accounts, O())
    problems, decisions = [], []
    all_, tax_free, duplicates, transfers, dividends = [], [], [], [], []
    rates = merge_rates(reads)

    # 1. Accounts: tax-free wrappers are left out of the gains, as HMRC does.
    for r in reads:
        if r.kind != 'trades' or not r.account:
            continue
        ov = accounts.get(r.name) if isinstance(accounts, dict) else None
        if not isinstance(ov, dict):
            ov = None
        if ov is not None and truthy(ov):
            if truthy(ov.type):
                r.account.type = ov.type
                r.account.taxFree = ov.type != 'GIA'
                r.account.source = 'you'
            if truthy(ov.label):
                r.account.label = ov.label
        if ov is not None and truthy(ov) and truthy(ov.type) and not truthy(ov.label):
            r.account.label = LAYOUTS[r.layout].short + ' ' + ('general account' if ov.type == 'GIA' else js_str(ov.type))
        for t in r.txns:
            copy = O(t)
            copy.account = r.account.label
            row_free = guess_account_type(t.accountRaw) if truthy(t.accountRaw) else ''
            free = (row_free != 'GIA') if row_free else r.account.taxFree
            if truthy(man.ignore) and truthy(man.ignore.get(t.id) if isinstance(man.ignore, dict) else None):
                copy.ignored = True
            if free:
                copy.taxFree = True
            all_.append(copy)

    # 2. Hand-entered corrections: holdings bought before your first export, and splits.
    for i, o in enumerate(jor(man.openings, [])):
        if not (num_field(o, 'qty') > 0) or not (num_field(o, 'cost') >= 0) or not truthy(o.date):
            problems.append(O(level='warn', where='corrections', text='Opening position ' + js_str(i + 1) + ' needs a date, a quantity and a cost.'))
            continue
        all_.append(new_txn(O(kind='buy', sub='opening', date=o.date, ticker=norm_ticker(jor(o.ticker, '')), isin=norm_isin(jor(o.isin, '')),
                              name=jor(o.name, o.ticker, ''), qty=num_field(o, 'qty'), gbpGross=r2(num_field(o, 'cost')), gbpFees=0, file='Corrections',
                              line=i + 1, id='opening-' + js_str(jor(o.id, i)), account=jor(o.account, 'Added by you'),
                              note=jor(o.note, 'Opening position added by you'), presetAsset=jor(o.asset, ''))))
    for i, s in enumerate(jor(man.splits, [])):
        if not (num_field(s, 'ratio') > 0) or not truthy(s.date):
            problems.append(O(level='warn', where='corrections', text='Split ' + js_str(i + 1) + ' needs a date and a ratio.'))
            continue
        all_.append(new_txn(O(kind='split', date=s.date, ticker=norm_ticker(jor(s.ticker, '')), isin=norm_isin(jor(s.isin, '')), name=jor(s.name, ''),
                              ratio=num_field(s, 'ratio'), file='Corrections', line=i + 1, id='split-' + js_str(jor(s.id, i)), note='Split added by you',
                              presetAsset=jor(s.asset, ''))))
    for i, o in enumerate(jor(man.income, [])):
        if not truthy(o.date) or not truthy(o.asset) or not (num_field(o, 'perUnit') > 0 or num_field(o, 'amount') > 0):
            problems.append(O(level='warn', where='corrections', text='Fund income ' + js_str(i + 1) + ' needs a holding, a date and an amount.'))
            continue
        all_.append(new_txn(O(kind='income', date=o.date, presetAsset=o.asset, perUnit=num_field(o, 'perUnit') if num_field(o, 'perUnit') > 0 else None,
                              amount=r2(num_field(o, 'amount')) if num_field(o, 'amount') > 0 else None, file='Corrections', line=i + 1,
                              id='income-' + js_str(jor(o.id, i)), note='Accumulation income added by you')))
    all_ = [t for t in all_ if not truthy(t.ignored)]

    # 3. Recognise each holding across files: by ISIN, then ticker, then name.
    groups, by_ticker, order = O(), O(), []

    def group(key, t):
        if key not in groups:
            groups[key] = O(key=key, isin='', tickers=O(), names=O(), cls=t.cls, files=O(), accounts=O(), merged=[])
            order.append(key)
        g = groups[key]
        if truthy(t.isin):
            g.isin = t.isin
        if truthy(t.ticker):
            g.tickers[t.ticker] = (g.tickers.get(t.ticker) or 0) + 1
        if truthy(t.name):
            g.names[t.name] = (g.names.get(t.name) or 0) + 1
        if t.cls == 'crypto':
            g.cls = 'crypto'
        if not truthy(t.taxFree):
            g.taxable = True
        g.files[t.file] = 1
        if truthy(t.account):
            g.accounts[t.account] = 1
        t.asset = key
        return g

    srt = sorted(all_, key=lambda t: -(2 if truthy(t.isin) else 1 if truthy(t.ticker) else 0))
    presets = []
    for t in srt:
        if truthy(t.presetAsset):
            presets.append(t)
            continue
        if t.cls == 'crypto':
            group('C:' + (t.ticker or norm_name(t.name).upper()), t)
            continue
        if truthy(t.isin):
            group('I:' + t.isin, t)
            if truthy(t.ticker):
                by_ticker.setdefault(t.ticker, O())['I:' + t.isin] = 1
            continue
        if truthy(t.ticker):
            isin_groups = jkeys(by_ticker.get(t.ticker) or O())
            if len(isin_groups) == 1:
                group(isin_groups[0], t)
                continue
            group('T:' + t.ticker, t)
            continue
        nn = norm_name(t.name)
        if not nn:
            t.asset = ''
            continue
        group('N:' + nn, t)
    for t in presets:
        group(t.presetAsset, t)
    # Name-only holdings (statements that give no ticker) join the holding whose name matches.
    sep = {}
    for p in jor(man.separate, []):
        sep[js_str(p[0]) + '|' + js_str(p[1])] = 1
        sep[js_str(p[1]) + '|' + js_str(p[0])] = 1
    suggestions = []

    def display_name(g):
        best, n = '', -1
        for k in jkeys(g.names):
            score = g.names[k] + (1000 if k != k.upper() else 0)
            if score > n or (score == n and u16len(k) > u16len(best)):
                best, n = k, score
        return pretty_name(best)

    def merge_groups(into, frm):
        a, b = groups.get(into), groups.get(frm)
        if not a or not b:
            return
        for t in all_:
            if t.asset == frm:
                t.asset = into
        for x in jkeys(b.tickers):
            a.tickers[x] = (a.tickers.get(x) or 0) + b.tickers[x]
        for x in jkeys(b.names):
            a.names[x] = (a.names.get(x) or 0) + b.names[x]
        for x in jkeys(b.files):
            a.files[x] = 1
        for x in jkeys(b.accounts):
            a.accounts[x] = 1
        if not a.isin:
            a.isin = b.isin
        if truthy(b.taxable):
            a.taxable = True
        a.merged.append(frm)
        del groups[frm]
        order.remove(frm)

    for k in [k for k in order if k[0:2] == 'N:']:
        g, best_key, best_s = groups.get(k), '', 0
        for k2 in list(order):
            if k2 == k or k2[0:2] == 'N:' or k2 not in groups or (k + '|' + k2) in sep:
                continue
            s = 0
            for nm in jkeys(groups[k2].names):
                s = jmax(s, name_similarity(k[2:], nm))
            if s > best_s:
                best_s, best_key = s, k2
        if best_key and best_s >= 0.75:
            merge_groups(best_key, k)
            decisions.append(O(text='"' + display_name(g) + '" (no ticker in its file) was taken to be ' + display_name(groups[best_key]) + ', because the names match.',
                               keys=[k, best_key], undo='separate'))
        elif best_key and best_s >= 0.4:
            suggestions.append(O(a=k, b=best_key, aName=display_name(g), bName=display_name(groups[best_key]), score=best_s))
    for p in jor(man.merges, []):
        p0, p1 = at(p, 0), at(p, 1)
        if p0 in groups and p1 in groups and p0 != p1:
            merge_groups(p0, p1)
            decisions.append(O(text=display_name(groups[p0]) + ' and ' + js_str(jor(at(p, 2), p1)) + ' are treated as one holding, as you chose.',
                               keys=[p1, p0], undo='unmerge'))
    # Share exchanges (a takeover paid in shares, a new ticker, a fund conversion): the old
    # holding's pool carries over to the new one, with no disposal, at the ratio given.
    for i, o in enumerate(jor(man.reorgs, [])):
        ratio, frm = num_field(o, 'ratio'), o.get('from')
        if not truthy(frm) or frm not in groups or not truthy(o.date) or not (ratio > 0):
            if truthy(frm):
                problems.append(O(level='warn', where='corrections', text='Share exchange ' + js_str(i + 1) + ' needs the old holding, a date and a ratio.'))
            continue
        to = o.to if (truthy(o.to) and o.to in groups) else ''
        from_name = display_name(groups[frm])
        if not to:
            to = 'T:' + (norm_ticker(jor(o.toTicker, '')) or 'NEW' + js_str(i + 1))
            if to not in groups:
                group(to, O(cls=groups[frm].cls, ticker=norm_ticker(jor(o.toTicker, '')), name=jor(o.toName, o.toTicker, from_name + ' (new)'),
                            file='Corrections', account='', taxFree=False))
        early = len([t for t in all_ if t.asset == to and t.date <= o.date and t.kind in ('buy', 'sell')])
        if early and not near(ratio, 1):
            problems.append(O(level='warn', where='corrections', text=display_name(groups[to]) + ' has trades on or before the exchange date, which the ratio would scale too. Check the exchange.'))
        merge_groups(to, frm)
        all_.append(new_txn(O(kind='split', sub='exchange', date=o.date, asset=to, ratio=ratio, file='Corrections', line=i + 1,
                              id='exchange-' + js_str(jor(o.id, i)),
                              note=from_name + ' exchanged for ' + display_name(groups[to]) + ('' if near(ratio, 1) else ', ' + fmt_qty(ratio) + ' new for each old'))))
        decisions.append(O(text=from_name + ' became ' + display_name(groups[to]) + ' on ' + short_date(o.date) + ': one pool, as you entered.'))
    suggestions = [s for s in suggestions if s.a in groups and s.b in groups]
    kept_all = []
    for t in all_:
        if not truthy(t.asset):
            problems.append(O(level='warn', where=t.file, text='Line ' + js_str(t.line) + ' has no ticker, ISIN or name, so it was left out.'))
            continue
        kept_all.append(t)
    all_ = kept_all

    # 4. Duplicates: overlapping exports list the same trade twice.
    seen_ref, seen_sig = {}, {}
    kept, keep_both = [], jor(man.keep, O())
    layout_of = {}
    for r in reads:
        layout_of[r.name] = r.layout
    all_.sort(key=TXN_KEY)
    for t in all_:
        if t.kind == 'income':
            ik = 'I|' + t.asset + '|' + t.date
            if seen_sig.get(ik):
                duplicates.append(O(txn=t, of=seen_sig[ik]))
                continue
            seen_sig[ik] = t
            kept.append(t)
            continue
        if t.kind == 'split':
            # Brokers date the same split a few days apart: one split per holding and ratio within ten days.
            twin = next((k for k in kept if k.kind == 'split' and k.asset == t.asset and near(k.ratio, t.ratio, 1e-9)
                         and day_num(t.date) - day_num(k.date) <= 10), None)
            if twin is not None:
                duplicates.append(O(txn=t, of=twin))
                continue
            kept.append(t)
            continue
        ref_key = t.kind + '|' + t.asset + '|' + js_str(t.ref) if truthy(t.ref) else ''
        sig = (t.kind + '|' + t.asset + '|' + t.date + '|' + js_str(r8(t.qty)) + '|'
               + js_str(js_round(t.gbpGross) if t.gbpGross is not None else js_round(jor(t.gross, 0) * 100)))
        prev = (seen_ref.get(ref_key) if ref_key else None) or seen_sig.get(sig)
        # The same trade in two files: overlapping exports of one account, or a hand-kept
        # log that repeats a broker's line. Identical trades in two real accounts are kept.
        same_source = prev is not None and (prev.account == t.account or layout_of.get(prev.file) == 'generic' or layout_of.get(t.file) == 'generic')
        keep = truthy(keep_both.get(t.id)) if isinstance(keep_both, dict) else False
        if prev is not None and prev.file != t.file and same_source and not keep:
            duplicates.append(O(txn=t, of=prev))
            continue
        if ref_key:
            seen_ref[ref_key] = t
        if sig not in seen_sig:
            seen_sig[sig] = t
        kept.append(t)
    tax_free = [t for t in kept if truthy(t.taxFree)]
    all_ = [t for t in kept if not truthy(t.taxFree)]

    # 5. Pounds: convert anything priced in another currency at the day's rate.
    fx_needed, approx = O(), O()
    fallback = jor(man.fx, O())
    for t in all_:
        if t.kind in ('split', 'transfer-in', 'transfer-out', 'income'):
            continue
        if t.kind == 'dividend':
            dividends.append(t)
            continue
        if t.broker is not None and truthy(t.brokerCcy) and t.brokerCcy != 'GBP':
            if t.brokerCcy == t.ccy and truthy(t.fx):
                br = O(rate=t.fx)
            else:
                br = lookup_rate(rates, t.brokerCcy, t.date) or (O(rate=num_field(fallback, t.brokerCcy)) if num_field(fallback, t.brokerCcy) > 0 else None)
            t.brokerGbp = r2(js_div(t.broker, br.rate)) if br else None
        elif t.broker is not None:
            t.brokerGbp = r2(t.broker)
        if t.gbpGross is not None and t.gbpFees is not None:
            continue
        r, src = lookup_rate(rates, t.ccy, t.date), 'rates file'
        if not r and num_field(fallback, t.ccy) > 0:
            r = O(rate=num_field(fallback, t.ccy), date='')
            src = 'one rate you typed'
            approx[t.ccy] = (approx.get(t.ccy) or 0) + 1
        if not r:
            fx_needed.setdefault(t.ccy, []).append(t)
            t.needsFx = True
            continue
        if t.gbpGross is None:
            t.gbpGross = r2(js_div(t.gross if t.gross is not None else 0, r.rate))
        if t.gbpFees is None:
            t.gbpFees = r2(jor(t.feesGbp, 0) + js_div(jor(t.fees, 0), r.rate))
        t.fxUsed = r.rate
        t.fxDate = r.date
        t.fxSource = src
    for c in jkeys(fx_needed):
        l = fx_needed[c]
        many = len(l) > 1
        problems.append(O(level='block', where='rates', ccy=c, count=len(l),
                          text=js_str(len(l)) + ' trade' + ('s are' if many else ' is') + ' priced in ' + c + ' with no rate to turn ' + ('them' if many else 'it')
                          + ' into pounds (' + short_date(l[0].date) + (' to ' + short_date(l[-1].date) if many else '')
                          + '). Add a Bank of England rates file or type one rate to use.'))
    for c in jkeys(approx):
        problems.append(O(level='warn', where='rates', text=js_str(approx[c]) + ' ' + c + ' trade' + ('s use' if approx[c] > 1 else ' uses')
                          + ' the single rate you typed, not the rate on the day. Fine for a rough answer; use daily rates for your return.'))

    trades = [t for t in all_ if t.kind in ('buy', 'sell', 'split', 'income') and not truthy(t.needsFx)]
    for t in all_:
        if t.kind == 'transfer-in' or t.kind == 'transfer-out':
            transfers.append(t)
    for t in transfers:
        problems.append(O(level='info', where=t.file, text=('Received ' if t.kind == 'transfer-in' else 'Sent ') + fmt_qty(t.qty) + ' ' + jor(t.ticker, t.name)
                          + ' on ' + short_date(t.date) + ': a transfer is not a sale or a purchase, so it is left out. '
                          + ("If these came from somewhere else you own, their cost is in that account's history; if they were a gift or payment, add them under Corrections."
                             if t.kind == 'transfer-in' else 'If you sent them to your own wallet they are still yours.')))
    if duplicates:
        many = len(duplicates) > 1
        decisions.append(O(text=js_str(len(duplicates)) + ' trade' + ('s appear' if many else ' appears') + ' in more than one file (overlapping exports), so '
                           + ('they were' if many else 'it was') + ' counted once.'))

    assets, names = O(), jor(man.names, O())
    for k in order:
        g = groups.get(k)
        if not g:
            continue
        tks = jkeys(g.tickers)
        tks.sort(key=lambda x: -g.tickers[x])
        tk = tks[0] if tks else ''
        nm = clean(names.get(k) if isinstance(names, dict) else None)
        assets[k] = O(key=k, name=nm or display_name(g) or tk or k[2:], renamed=bool(nm), ticker=tk, isin=g.isin, cls=g.cls,
                      files=jkeys(g.files), accounts=jkeys(g.accounts), merged=g.merged, taxable=bool(truthy(g.taxable)))
    trades.sort(key=TXN_KEY)
    tax_free.sort(key=TXN_KEY)
    return O(trades=trades, all=all_, taxFree=tax_free, duplicates=duplicates, transfers=transfers, dividends=dividends, assets=assets,
             problems=problems, decisions=decisions, suggestions=suggestions, rates=rates, fxNeeded=fx_needed)


# ---------------------------------------------------------------------------
# 04 Matching: the share identification rules (TCGA 1992 s105, s106A).
# Each sale is matched, in this order, with
#   1. shares of the same holding bought the same day,
#   2. shares bought in the 30 days after the sale, earliest first,
#   3. the Section 104 pool: everything else bought before, at its average cost.
# Shares bought on one day count as one purchase, and sales on one day as one sale.
# Quantities are worked in units after any later split, then shown in the units
# of the day.
# ---------------------------------------------------------------------------

RULE_LABEL = O(**{'same-day': 'Same day', '30-day': 'Next 30 days', 'pool': 'Section 104 pool'})


def match_asset(asset, txns):
    splits = [O(date=t.date, ratio=t.ratio, txn=t) for t in txns if t.kind == 'split']
    incomes = [t for t in txns if t.kind == 'income']

    def factor_after(date):
        f = 1
        for s in splits:
            if s.date > date:
                f *= s.ratio
        return f

    days, dates = {}, []
    for t in txns:
        if t.kind != 'buy' and t.kind != 'sell':
            continue
        d = days.get(t.date)
        if not d:
            d = days[t.date] = O(date=t.date, acq=None, dis=None)
            dates.append(t.date)
        f = factor_after(t.date)
        if t.kind == 'buy':
            if not d.acq:
                d.acq = O(date=t.date, qty=0, cost=0, txns=[], subs=O())
            a = d.acq
            a.qty += t.qty * f
            a.cost += t.gbpGross + t.gbpFees
            a.txns.append(t)
            if truthy(t.sub):
                a.subs[t.sub] = 1
        else:
            if not d.dis:
                d.dis = O(date=t.date, qty=0, gross=0, fees=0, txns=[])
            s = d.dis
            s.qty += t.qty * f
            s.gross += t.gbpGross
            s.fees += t.gbpFees
            s.txns.append(t)
    dates.sort()
    acqs, diss = [], []
    for d in dates:
        if days[d].acq:
            a = days[d].acq
            a.rem = a.qty
            a.remCost = a.cost
            a.used = []
            acqs.append(a)
        if days[d].dis:
            s = days[d].dis
            s.rem = s.qty
            s.matches = []
            diss.append(s)

    def take(a, m):
        c = a.remCost if a.rem - m <= EPS * jmax(1, a.qty) else js_div(a.remCost * m, a.rem)
        a.rem -= m
        a.remCost -= c
        if a.rem < EPS * jmax(1, a.qty):
            a.rem = 0
            a.remCost = 0
        return c

    # 1. Same day.
    for s in diss:
        a = days[s.date].acq
        if not a or a.rem <= 0:
            continue
        m = jmin(a.rem, s.rem)
        c = take(a, m)
        s.rem -= m
        if s.rem < EPS * jmax(1, s.qty):
            s.rem = 0
        s.matches.append(O(rule='same-day', date=a.date, qty=m, cost=c))
        a.used.append(O(rule='same-day', date=s.date, qty=m))
    # 2. The next 30 days, earliest purchase first, earlier sales first.
    first = 0
    for s in diss:
        while first < len(acqs) and acqs[first].date <= s.date:
            first += 1
        if s.rem <= 0:
            continue
        last = add_days(s.date, 30)
        i = first
        while i < len(acqs) and s.rem > 0 and acqs[i].date <= last:
            a = acqs[i]
            i += 1
            if a.rem <= 0:
                continue
            m = jmin(a.rem, s.rem)
            c = take(a, m)
            s.rem -= m
            if s.rem < EPS * jmax(1, s.qty):
                s.rem = 0
            s.matches.append(O(rule='30-day', date=a.date, qty=m, cost=c))
            a.used.append(O(rule='30-day', date=s.date, qty=m))
    # 3. Walk through time with the Section 104 pool.
    pool, ledger, events = O(qty=0, cost=0), [], []
    for a in acqs:
        events.append(O(date=a.date, k=1, a=a))
    for s in diss:
        events.append(O(date=s.date, k=2, s=s))
    for sp in splits:
        events.append(O(date=sp.date, k=0, sp=sp))
    for t in incomes:
        events.append(O(date=t.date, k=0.5, inc=t))
    events.sort(key=lambda e: (e.date, e.k))
    for e in events:
        f = factor_after(e.date)
        if e.k == 0:
            ex = e.sp.txn.sub == 'exchange'
            ledger.append(O(date=e.date, what='exchange' if ex else 'split', ratio=e.sp.ratio, qty=0, cost=0, poolQty=js_div(pool.qty, f), poolCost=pool.cost,
                            note=(e.sp.txn.note + '. The pool keeps its cost and now holds ' + fmt_qty(js_div(pool.qty, f)) + '.') if ex else
                            ('Split: every share became ' + fmt_qty(e.sp.ratio) + '. The pool keeps its cost and now holds ' + fmt_qty(js_div(pool.qty, f)) + ' shares.')))
            continue
        if e.k == 0.5:
            # Units held on the ex-dividend date are the pool before that day's purchases.
            units = js_div(pool.qty, f)
            amt = e.inc.amount if e.inc.amount is not None else r2(units * e.inc.perUnit)
            if not (units > EPS):
                amt = 0
            pool.cost += amt
            if units > EPS:
                if truthy(e.inc.perUnit):
                    note = (fmt_money(amt) + ' of accumulation income (' + js_str(js_round(e.inc.perUnit * 1e6) / 1e4) + 'p a unit on ' + fmt_qty(units)
                            + ' units) added to the cost.')
                else:
                    note = fmt_money(amt) + ' of accumulation income added to the cost.'
            else:
                note = 'No units in the pool on this date, so nothing is added.'
            ledger.append(O(date=e.date, what='income', qty=0, cost=amt, poolQty=units, poolCost=pool.cost, txns=[e.inc.id], note=note))
            continue
        if e.k == 1:
            a = e.a
            if a.rem > 0:
                pool.qty += a.rem
                pool.cost += a.remCost
            subs = a.subs
            what = 'opening' if subs.opening else ('vest' if subs.vest else 'espp' if subs.espp else 'reward' if subs.reward else 'convert' if subs.convert else 'buy')
            ledger.append(O(date=a.date, what=what, qty=js_div(a.rem, f), boughtQty=js_div(a.qty, f), cost=a.remCost, boughtCost=a.cost,
                            poolQty=js_div(pool.qty, f), poolCost=pool.cost,
                            used=[O(rule=u.rule, date=u.date, qty=js_div(u.qty, f)) for u in a.used], txns=[t.id for t in a.txns]))
            continue
        s = e.s
        if s.rem > 0:
            have = pool.qty
            m = jmin(have, s.rem)
            c = 0
            if have > 0 and m > 0:
                c = pool.cost if (have - m) <= EPS * jmax(1, have) else js_div(pool.cost * m, have)
                s.matches.append(O(rule='pool', date='', qty=m, cost=c, avg=js_div(pool.cost, have) * f))
                pool.qty -= m
                pool.cost -= c
                if pool.qty < EPS * jmax(1, have):
                    pool.qty = 0
                    pool.cost = 0
            s.short = s.rem - m if s.rem - m > EPS * jmax(1, s.qty) else 0
            s.rem = 0
        pool_taken = [x for x in s.matches if x.rule == 'pool']
        ledger.append(O(date=s.date, what='sell', qty=js_div(-(pool_taken[0].qty if pool_taken else 0), f), soldQty=js_div(s.qty, f),
                        cost=-(pool_taken[0].cost if pool_taken else 0), poolQty=js_div(pool.qty, f), poolCost=pool.cost,
                        short=js_div(s.short, f) if truthy(s.short) else 0,
                        matches=[O(rule=x.rule, date=x.date, qty=js_div(x.qty, f)) for x in s.matches], txns=[t.id for t in s.txns]))

    # The same sales matched to the pool only, to show what the rules changed.
    p2, pool_only = O(qty=0, cost=0), {}
    for e in events:
        if e.k == 0.5 and p2.qty > EPS:
            f2 = factor_after(e.date)
            p2.cost += e.inc.amount if e.inc.amount is not None else r2(js_div(p2.qty, f2) * e.inc.perUnit)
        if e.k == 1:
            p2.qty += e.a.qty
            p2.cost += e.a.cost
        if e.k == 2:
            s = e.s
            m = jmin(p2.qty, s.qty)
            c = js_div(p2.cost * m, p2.qty) if p2.qty > 0 else 0
            p2.qty -= m
            p2.cost -= c
            pool_only[s.date] = O(cost=c, matched=m)

    # What was known about the holding by each sale's date, gathered in one pass (sales are in date order).
    seen = O(held={}, nHeld=0, foreign=False, fees=False, income=False)
    ordered = sorted(txns, key=lambda t: t.date)
    ptr = [0]

    def up_to(date):
        while ptr[0] < len(ordered) and ordered[ptr[0]].date <= date:
            t = ordered[ptr[0]]
            ptr[0] += 1
            if t.kind == 'buy' and not seen.held.get(js_str(t.account)):
                seen.held[js_str(t.account)] = 1
                seen.nHeld += 1
            if t.kind in ('buy', 'sell') and truthy(t.ccy) and t.ccy != 'GBP':
                seen.foreign = True
            if t.kind == 'buy' and (t.gbpFees or 0) > 0:
                seen.fees = True
            if t.kind == 'income':
                seen.income = True

    disposals = []
    for s in diss:
        up_to(s.date)
        f = factor_after(s.date)
        # The sale's cost is the sum of its matches as shown, so the printed working adds up to the penny.
        cost = 0
        for m in s.matches:
            cost += r2(m.cost)
        short = jor(s.short, 0)
        frac = js_div(s.qty - short, s.qty) if s.qty > 0 else 1
        proceeds, fees = r2(s.gross * frac), r2(s.fees * frac)
        allowable = r2(cost + fees)
        gain = r2(proceeds - allowable)
        po = pool_only.get(s.date)
        pool_only_gain = r2(proceeds - fees - po.cost) if po else None
        accts = O()
        for t in s.txns:
            accts[js_str(t.account)] = 1
        # The broker's own figure, when every trade in this sale has one.
        broker = r2(sum((t.brokerGbp for t in s.txns), 0)) if all(t.brokerGbp is not None for t in s.txns) else None
        flags = O(accounts=seen.nHeld, foreign=seen.foreign, fees=s.fees > 0 or seen.fees, income=seen.income, short=(s.short or 0) > 0,
                  matched=any(m.rule != 'pool' for m in s.matches))
        disposals.append(O(
            asset=asset.key, assetName=asset.name, ticker=asset.ticker, cls=asset.cls, date=s.date, taxYear=tax_year_of(s.date),
            qty=js_div(s.qty, f), proceeds=proceeds, fees=fees, acqCost=r2(cost), allowable=allowable, gain=gain,
            matches=[O(rule=m.rule, date=m.date, qty=js_div(m.qty, f), cost=r2(m.cost), avg=m.avg if 'avg' in m else None,
                       perShare=js_div(m.cost, js_div(m.qty, f)) if m.qty > 0 else 0) for m in s.matches],
            short=js_div(short, f), shortProceeds=r2(s.gross - proceeds), txns=[t.id for t in s.txns], accounts=jkeys(accts),
            poolOnlyGain=pool_only_gain, ruleEffect=0 if pool_only_gain is None else r2(gain - pool_only_gain),
            broker=broker, brokerWhy=None if broker is None else broker_why(gain, pool_only_gain, broker, flags),
            grossTotal=r2(s.gross)))
    last_f = factor_after('9999-12-31')
    return O(asset=asset, disposals=disposals, ledger=ledger, pool=O(qty=js_div(pool.qty, last_f), cost=r2(pool.cost)),
             splits=[O(date=s.date, ratio=s.ratio) for s in splits])


def broker_why(gain, pool_only, broker, f):
    """Why the broker's figure differs: the matching rules, then pooling, costs and exchange rates."""
    diff = r2(gain - broker)
    out = O(diff=diff, rules=0, rest=0, reasons=[])
    if abs(diff) < 0.5:
        out.reasons.append("The same as your broker's figure, give or take rounding.")
        return out
    out.rules = 0 if pool_only is None else r2(gain - pool_only)
    if abs(out.rules) < 0.5:
        out.rules = 0
    out.rest = r2(diff - out.rules)
    if abs(out.rules) >= 0.5:
        move = fmt_money(abs(out.rules)) + (' off' if out.rules < 0 else ' onto')
        out.reasons.append('The same-day and 30-day rules move ' + move + ' this sale: a broker matches every sale with its average cost.' if f.matched
                           else 'An earlier sale of this holding was matched under the same-day or 30-day rules, which left a different pool behind: that moves '
                           + move + ' this sale.')
    if abs(out.rest) >= 0.5:
        why = []
        if f.accounts > 1:
            why.append('one pool across ' + js_str(f.accounts) + ' accounts, where your broker sees only its own')
        if f.foreign:
            why.append("each purchase turned into pounds at its own day's rate, where a broker often uses one rate")
        if f.fees:
            why.append('dealing costs and stamp duty counted as allowable costs')
        if f.income:
            why.append('accumulation fund income added to the cost')
        if f.short:
            why.append('shares your files do not show you buying')
        out.reasons.append(fmt_money(abs(out.rest)) + ' comes from ' + ('; '.join(why) if why else 'the cost your broker used, which these files do not explain') + '.')
    return out


def _disposal_cmp(a, b):
    if a.date < b.date:
        return -1
    if a.date > b.date:
        return 1
    return -1 if jlt(a.assetName, b.assetName) else 1


def match_all(ledger_result):
    by_asset = O()
    for t in ledger_result.trades:
        by_asset.setdefault(t.asset, []).append(t)
    out, disposals = O(), []
    for k in sorted(jkeys(by_asset), key=u16key):
        a = ledger_result.assets.get(k)
        if not a:
            continue
        by_asset[k].sort(key=TXN_KEY)
        r = match_asset(a, by_asset[k])
        out[k] = r
        disposals = disposals + r.disposals
    disposals.sort(key=cmp_to_key(_disposal_cmp))
    for i, d in enumerate(disposals):
        d.n = i + 1
    return O(byAsset=out, disposals=disposals)


def explain_match(d, m):
    """One plain-English sentence per match, for the computation and the screen."""
    q = fmt_qty(m.qty)
    if m.rule == 'same-day':
        return q + ' matched with shares bought the same day, costing ' + fmt_money(m.cost) + '.'
    if m.rule == '30-day':
        gap = day_num(m.date) - day_num(d.date)
        return (q + ' matched with shares bought ' + js_str(gap) + ' day' + ('' if gap == 1 else 's') + ' later, on ' + short_date(m.date)
                + ', costing ' + fmt_money(m.cost) + ' (the 30-day rule).')
    return q + ' taken from the Section 104 pool at its average cost of ' + fmt_money(m.perShare) + (' each' if d.cls == 'crypto' else ' a share') + ': ' + fmt_money(m.cost) + '.'


explain_match_text = explain_match  # the JavaScript exports it under both names


# ---------------------------------------------------------------------------
# 05 Tax years: what goes on the return, whether you must report, and an
# estimate of the tax. Losses from earlier years are carried forward in order.
# ---------------------------------------------------------------------------

def personal_allowance(rules, income):
    pa = rules.pa
    if income > 100000:
        pa = jmax(0, pa - js_floor((income - 100000) / 2))
    return pa


def cgt_due(rules, A, B, deduction, band):
    """Tax on the taxable gain. In 2024-25 rates rose on 30 October 2024, so gains
    before (A) and from (B) that day are charged differently; losses, the
    allowance and the basic rate band are set against them in the way that gives
    the lowest tax, as the rules allow."""
    low_a, high_a = rules.lower, rules.higher
    low_b = rules.change.lower if rules.change else rules.lower
    high_b = rules.change.higher if rules.change else rules.higher
    D = jmin(A + B, deduction)
    lo, hi = jmax(0, D - B), jmin(D, A)
    cands = [x for x in [lo, hi, A - band, A] if lo - 1e-9 <= x <= hi + 1e-9]
    best = None
    for dA in cands:
        dA = jmin(hi, jmax(lo, dA))
        tA, tB = A - dA, B - (D - dA)
        rA = jmin(band, tA)
        rB = jmin(band - rA, tB)
        tax = rA * low_a + (tA - rA) * high_a + rB * low_b + (tB - rB) * high_b
        if best is None or tax < best.tax - 1e-9:
            best = O(tax=tax, tA=tA, tB=tB, rA=rA, rB=rB)
    parts = []
    if best.rA > 0:
        parts.append(O(amount=r2(best.rA), rate=low_a, label='Before 30 Oct 2024, in your basic rate band' if rules.change else 'In your basic rate band'))
    if best.tA - best.rA > 0:
        parts.append(O(amount=r2(best.tA - best.rA), rate=high_a, label='Before 30 Oct 2024, above the band' if rules.change else 'Above the basic rate band'))
    if best.rB > 0:
        parts.append(O(amount=r2(best.rB), rate=low_b, label='From 30 Oct 2024, in your basic rate band'))
    if best.tB - best.rB > 0:
        parts.append(O(amount=r2(best.tB - best.rB), rate=high_b, label='From 30 Oct 2024, above the band'))
    for p in parts:
        p.tax = r2(p.amount * p.rate)
    total = 0
    for p in parts:
        total += p.tax
    return O(tax=r2(total), parts=parts)


def year_span(labels):
    if not labels:
        return []
    a, b = js_number(labels[0][0:4]), js_number(labels[-1][0:4])
    out = []
    y = a
    while y <= b:
        out.append(tax_year_label(y))
        y += 1
    return out


def summarise_years(disposals, ledger, person=None, extra_years=None, match_res=None):
    person = person if person is not None else O()
    seen = {}
    for d in disposals:
        seen[d.taxYear] = 1
    for y in (extra_years or []):
        if y:
            seen[y] = 1
    labels = year_span(sorted(jkeys(seen), key=u16key))
    bf = jmax(0, jor(js_number(person.get('lossesBefore')) if 'lossesBefore' in person else NAN, 0))
    out = O()
    income = None if ('income' not in person or person.income is None or person.income == '') else js_number(person.income)
    for Y in labels:
        R = rules_for(Y)
        rules, b = R.rules, tax_year_bounds(Y)
        lst = [d for d in disposals if d.taxYear == Y]
        cats = O()
        gains = losses = proceeds = costs = A = B = LA = LB = rule_effect = 0
        short_count = rule_sales = 0
        bk = O(sales=0, broker=0, ours=0)
        for d in lst:
            ck = 'crypto' if d.cls == 'crypto' else 'shares'
            if ck not in cats:
                cats[ck] = O(key=ck, count=0, proceeds=0, costs=0, gains=0, losses=0)
            c = cats[ck]
            c.count += 1
            c.proceeds += d.proceeds
            c.costs += d.allowable
            proceeds += d.proceeds
            costs += d.allowable
            after = bool(rules.change) and d.date >= rules.change['from']
            if d.gain >= 0:
                gains += d.gain
                c.gains += d.gain
                if after:
                    B += d.gain
                else:
                    A += d.gain
            else:
                losses -= d.gain
                c.losses -= d.gain
                if after:
                    LB -= d.gain
                else:
                    LA -= d.gain
            rule_effect += d.ruleEffect
            if d.broker is not None:
                bk.sales += 1
                bk.broker += d.broker
                bk.ours += d.gain
            if d.short > 0:
                short_count += 1
            if any(m.rule != 'pool' for m in d.matches):
                rule_sales += 1
        for k in jkeys(cats):
            c = cats[k]
            c.proceeds, c.costs, c.gains, c.losses = r2(c.proceeds), r2(c.costs), r2(c.gains), r2(c.losses)
            c.label = 'Listed shares and securities' if k == 'shares' else ('Cryptoassets' if Y >= '2024-25' else 'Other property, assets and gains (cryptoassets)')
            c.whole = O(proceeds=js_floor(c.proceeds), costs=js_ceil(c.costs), gains=js_floor(c.gains), losses=js_ceil(c.losses))
        gains, losses, proceeds, costs = r2(gains), r2(losses), r2(proceeds), r2(costs)
        net, aea = r2(gains - losses), rules.aea
        bf_used = r2(jmin(bf, net - aea)) if net > aea else 0
        taxable = r2(jmax(0, net - aea - bf_used))
        cf = r2(bf - bf_used + jmax(0, -net))
        aea_used = r2(jmin(aea, jmax(0, net)))
        tax = None
        if income is not None and income == income:
            pa = personal_allowance(rules, income)
            taxable_income = jmax(0, income - pa)
            band_ext = jor(js_number(person.get('bandExtension')) if 'bandExtension' in person else NAN, 0)
            band = jmax(0, rules.brb + band_ext - taxable_income)
            est = cgt_due(rules, A if rules.change else gains, B if rules.change else 0, losses + aea + bf_used, band)
            tax = O(total=est.tax, parts=est.parts, band=r2(band), taxableIncome=r2(taxable_income), pa=pa)
        # Do you have to report?
        reasons, must = [], False
        if net > aea:
            must = True
            reasons.append(O(must=True, text="Your gains after this year's losses, " + fmt_money(net, whole=True) + ', are over the ' + fmt_money(aea, whole=True)
                             + ' annual exempt amount.' + (' Report them and pay the tax.' if taxable > 0 else
                                                          ' Losses from earlier years cover the rest, so there is no tax, but you report to use them.')))
        if proceeds > rules.proceedsLimit:
            reasons.append(O(must='sa' if not must else True, text='You sold ' + fmt_money(proceeds, whole=True) + ' in total, over '
                             + fmt_money(rules.proceedsLimit, whole=True) + ': if you are registered for Self Assessment, report these disposals even if the gains are small.'))
        if net < 0:
            reasons.append(O(must=False, text='You made a net loss of ' + fmt_money(-net, whole=True) + '. You need not report it now, but claim it by '
                             + long_date(loss_claim_deadline(Y)) + ' to set it against future gains.'))
        if not reasons:
            reasons.append(O(must=False, text=('Gains are within the ' + fmt_money(aea, whole=True) + ' allowance and proceeds are under '
                                               + fmt_money(rules.proceedsLimit, whole=True) + ', so there is nothing you have to report for these disposals.')
                             if lst else 'No disposals in this year.'))
        divs = 0
        for t in (ledger.dividends or []):
            if t.date >= b.start and t.date <= b.end and truthy(t.gbpGross):
                divs += t.gbpGross
        acc_inc = 0
        if match_res:
            for k in jkeys(match_res.byAsset):
                for e in match_res.byAsset[k].ledger:
                    if e.what == 'income' and e.date >= b.start and e.date <= b.end:
                        acc_inc += e.cost
        incomplete = []
        if short_count:
            incomplete.append(js_str(short_count) + ' sale' + ('s' if short_count > 1 else '') + ' sold more than the files show you holding: add the missing purchases or an opening position.')
        # A trade with no rate leaves the pool short, so sales of that holding up to 30 days later are unsure.
        for ccy in jkeys(ledger.fxNeeded or O()):
            hits = [t for t in ledger.fxNeeded[ccy]
                    if any(d.asset == t.asset and t.date <= add_days(d.date, 30) for d in lst) or (t.kind == 'sell' and t.date >= b.start and t.date <= b.end)]
            if hits:
                many = len(hits) > 1
                incomplete.append(js_str(len(hits)) + ' ' + ccy + ' trade' + ('s' if many else '') + ' affecting this year still need' + ('' if many else 's') + ' an exchange rate.')
        out[Y] = O(
            year=Y, bounds=b, long=long_year(Y), rules=rules, rulesAssumed=R.note if R.assumed else '', disposals=len(lst), ids=[d.n for d in lst],
            proceeds=proceeds, costs=costs, gains=gains, losses=losses, net=net, aea=aea, aeaUsed=aea_used, aeaLeft=r2(jmax(0, aea - jmax(0, net))),
            bf=r2(bf), bfUsed=bf_used, taxable=taxable, cf=cf, tax=tax, reasons=reasons, mustReport=must, categories=cats,
            gainsBefore=r2(A), gainsAfter=r2(B), lossesBefore=r2(LA), lossesAfter=r2(LB), ruleEffect=r2(rule_effect), ruleSales=rule_sales,
            deadline=filing_deadline(Y), lossDeadline=loss_claim_deadline(Y), dividends=r2(divs), divAllowance=rules.divAllowance, accIncome=r2(acc_inc),
            incomplete=incomplete, brokerCheck=O(sales=bk.sales, broker=r2(bk.broker), ours=r2(bk.ours), diff=r2(bk.ours - bk.broker)))
        bf = cf
    return out


# ---------------------------------------------------------------------------
# 06 Planning ahead and checking: what you hold now, how much of this year's
# allowance is left, what selling would do, the purchases that would catch a
# sale under the 30-day rule, and whether your files agree with a statement.
# ---------------------------------------------------------------------------

def median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return 0
    return s[(n - 1) // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2


def regular_buys(trades, asset, as_of):
    """Regular purchases (a monthly investment plan, quarterly share-plan releases) that
    will probably happen again, found from the dates of past purchases."""
    buys = [t for t in trades if t.asset == asset and t.kind == 'buy' and t.date <= as_of and t.sub != 'opening']
    out = []
    for k in [O(sub='vest', label='share-plan release'), O(sub='espp', label='ESPP purchase'), O(sub='', label='regular purchase')]:
        ds = {}
        for t in buys:
            if (k.sub and t.sub == k.sub) or (not k.sub and not truthy(t.sub)):
                ds[t.date] = 1
        dates = [d for d in sorted(jkeys(ds), key=u16key) if day_num(as_of) - day_num(d) <= 400]
        if len(dates) < 3:
            continue
        recent, gaps = dates[-6:], []
        for i in range(1, len(recent)):
            gaps.append(day_num(recent[i]) - day_num(recent[i - 1]))
        g = median(gaps)
        every = ('month' if 26 <= g <= 35 else 'week' if 6 <= g <= 8 else 'quarter' if 85 <= g <= 96 else 'half-year' if 175 <= g <= 190 else '')
        if not every:
            continue
        spread = jmax(*gaps) - jmin(*gaps)
        if spread > (3 if every == 'week' else 7 if every == 'month' else 20):
            continue
        last = recent[-1]
        nxt, step = last, js_round(g)
        if day_num(as_of) - day_num(last) > step * 2.5:
            continue
        nexts = []
        while len(nexts) < 6:
            nxt = add_days(nxt, step)
            if nxt > as_of:
                nexts.append(nxt)
            if nxt > add_days(as_of, 400):
                break
        out.append(O(asset=asset, every=every, label=k.label, last=last, step=step, next=nexts, count=len(dates)))
    return out


def holdings_now(match_res, ledger):
    out = []
    for k in jkeys(match_res.byAsset):
        r, a = match_res.byAsset[k], match_res.byAsset[k].asset
        last_trade = None
        for t in ledger.trades:
            if t.asset == k and t.kind in ('buy', 'sell') and (t.gbpGross or 0) > 0 and t.qty > 0:
                last_trade = t
        f = 1
        for s in r.splits:
            if last_trade is not None and s.date > last_trade.date:
                f *= s.ratio
        out.append(O(asset=k, name=a.name, ticker=a.ticker, isin=a.isin, cls=a.cls, qty=r8(r.pool.qty), cost=r.pool.cost,
                     avg=js_div(r.pool.cost, r.pool.qty) if r.pool.qty > EPS else 0,
                     lastPrice=js_div(js_div(last_trade.gbpGross, last_trade.qty), f) if last_trade is not None else None,
                     lastDate=last_trade.date if last_trade is not None else ''))
    out.sort(key=lambda h: -h.cost)
    return out


def shares_for_gain(h, price, target, fee=0, pct=0):
    """Shares to sell so the gain comes to the target (the allowance left), with a
    rough dealing cost: a fixed fee plus a percentage of the sale."""
    fee = jor(js_number(fee), 0)
    pct = jor(js_number(pct), 0)
    price = js_number(price)
    per_share = price * (1 - pct) - h.avg
    if not (price > 0) or not (h.qty > 0):
        return None
    if per_share <= 0:
        return O(loss=True, perShare=per_share, qty=h.qty, gain=r2(h.qty * per_share - fee))
    q = js_div(target + fee, per_share)
    whole = js_floor(q * 1e6) / 1e6 if h.cls == 'crypto' else js_floor(q)
    if whole > h.qty:
        whole = h.qty
    gain = whole * per_share - (fee if whole > 0 else 0)
    return O(loss=False, perShare=per_share, qty=whole, gain=r2(gain), proceeds=r2(whole * price), all=whole >= h.qty - EPS)


def typical_qty(trades, asset, sub):
    q = [t.qty for t in trades if t.asset == asset and t.kind == 'buy' and (t.sub or '') == (sub or '')][-3:]
    return median(q) if q else 0


def planned_txns(ledger, planned, as_of, with_expected):
    """What-if: add planned sales to the ledger and match everything again with the
    real rules. Purchases that look regular (a monthly plan, quarterly releases)
    are added as expected purchases at the planned price, so a sale they would
    catch under the 30-day rule shows the gain it would really have."""
    extra, expected = [], []
    for i, p in enumerate(planned or []):
        if not truthy(p.asset) or not (num_field(p, 'qty') > 0) or not (num_field(p, 'price') > 0) or not truthy(p.date):
            continue
        a = ledger.assets.get(p.asset)
        if not a:
            continue
        gross = num_field(p, 'qty') * num_field(p, 'price')
        fee = jor(num_field(p, 'fee'), 0) + gross * jor(num_field(p, 'pct'), 0)
        extra.append(new_txn(O(kind='sell', date=p.date, asset=p.asset, ticker=a.ticker, isin=a.isin, name=a.name, cls=a.cls, qty=num_field(p, 'qty'),
                               gbpGross=r2(gross), gbpFees=r2(fee), file='Plan', line=i + 1, id='plan-' + js_str(i), account='Planned', planned=True)))
        if not with_expected:
            continue
        end = add_days(p.date, 30)
        for rg in regular_buys(ledger.trades, p.asset, as_of):
            for d in rg.next:
                if d < p.date or d > end:
                    continue
                sub = 'vest' if rg.label == 'share-plan release' else 'espp' if rg.label == 'ESPP purchase' else ''
                q = typical_qty(ledger.trades, p.asset, sub)
                if not (q > 0):
                    continue
                key = p.asset + '|' + d
                if any(e.key == key for e in expected):
                    continue
                t = new_txn(O(kind='buy', sub=sub, date=d, asset=p.asset, ticker=a.ticker, isin=a.isin, name=a.name, cls=a.cls, qty=q,
                              gbpGross=r2(q * num_field(p, 'price')), gbpFees=0, file='Expected', line=i + 1, id='expected-' + js_str(i) + '-' + d,
                              account='Expected', planned=True))
                t.key = key
                expected.append(t)
    return extra + expected


_PLAN_ID = _rx(r'^plan-')


def plan_sales(ledger, planned, person, as_of, base=None):
    plan_year = tax_year_of(as_of)

    # Only the holdings with a planned sale are matched again; the rest come from the main result.
    def sim(with_expected):
        extra = planned_txns(ledger, planned, as_of, with_expected)
        touched = {}
        for t in extra:
            touched[t.asset] = 1
        if base is not None and not touched:
            m2 = base
        else:
            l2 = O(ledger)
            l2.trades = sorted([t for t in ledger.trades if base is None or t.asset in touched] + extra, key=TXN_KEY)
            part = match_all(l2)
            if base is not None:
                by_asset = O()
                for k in jkeys(base.byAsset):
                    by_asset[k] = part.byAsset.get(k) if k in touched else base.byAsset[k]
                for k in jkeys(part.byAsset):
                    by_asset[k] = part.byAsset[k]
                ds = []
                for k in sorted(jkeys(by_asset), key=u16key):
                    ds = ds + by_asset[k].disposals
                ds.sort(key=cmp_to_key(_disposal_cmp))
                # Copies, numbered as a full match would number them, so the main result is untouched.
                copies = []
                for i, d in enumerate(ds):
                    c = O(d)
                    c.n = i + 1
                    copies.append(c)
                m2 = O(byAsset=by_asset, disposals=copies)
            else:
                m2 = part
        return O(match=m2, years=summarise_years(m2.disposals, ledger, person, [plan_year], m2), expected=[t for t in extra if t.file == 'Expected'])
    clean_sim, real = sim(False), sim(True)

    def pick(m):
        return [d for d in m.disposals if any(_PLAN_ID.search(i) for i in d.txns)]
    results, ignoring = pick(real.match), pick(clean_sim.match)
    for d in results:
        twin = next((x for x in ignoring if ','.join(x.txns) == ','.join(d.txns)), None)
        d.ifPool = twin.gain if twin is not None else d.gain
        d.plan = js_number([i for i in d.txns if _PLAN_ID.search(i)][0][5:])
    warnings = []
    for i, p in enumerate(planned or []):
        if not truthy(p.asset) or not truthy(p.date):
            continue
        end = add_days(p.date, 30)
        name = (ledger.assets.get(p.asset) or O()).name or p.asset
        for rg in regular_buys(ledger.trades, p.asset, as_of):
            hit = [d for d in rg.next if d >= p.date and d <= end]
            if not hit:
                continue
            head = ('Your ' + rg.label + ' of ' + name + ' comes round every ' + rg.every + ' (last on ' + short_date(rg.last)
                    + '), so the next one, around ' + short_date(hit[0]) + ', falls '
                    + ('on the day of this sale' if hit[0] == p.date else 'inside the 30 days after this sale')
                    + '. The sale would be matched with those new shares instead of the pool. ')
            plan = ('Pause it until ' + short_date(add_days(p.date, 31)) + ', or make it in an ISA instead.' if rg.label == 'regular purchase'
                    else 'You cannot move a ' + rg.label + ', so sell after it, from ' + short_date(add_days(hit[0], 1))
                    + ': shares received before a sale go into the pool, while shares received the same day or in the 30 days after are matched with it.')
            warnings.append(O(plan=i, asset=p.asset, date=hit[0], kind='regular', text=head + plan))
        for t in ledger.trades:
            if t.asset == p.asset and t.kind == 'buy' and t.date > p.date and t.date <= end:
                warnings.append(O(plan=i, asset=p.asset, date=t.date, kind='actual', text='Your files already have a purchase of ' + name + ' on '
                                  + short_date(t.date) + ', within 30 days after this sale; the sale is matched with it first.'))
        if p.date < as_of:
            warnings.append(O(plan=i, asset=p.asset, date=p.date, kind='past', text='This date is in the past.'))
    return O(year=real.years.get(plan_year), years=real.years, yearIgnoring=clean_sim.years.get(plan_year), results=results, warnings=warnings,
             planYear=plan_year, expected=real.expected)


def reconcile(reads, ledger):
    """Compare a broker's holdings statement with what the files add up to in that
    account on the statement date. Splits are recorded once per holding, so they
    are applied to this account's running totals too."""
    out = []
    for r in reads:
        if r.kind != 'holdings' or not r.holdings:
            continue
        acct = r.matchAccount or ''
        pool = [t for t in ledger.all + ledger.taxFree if truthy(t.asset) and t.kind != 'dividend']
        as_of = r.statementDate or ''
        if not as_of:
            for t in pool:
                if (not acct or t.account == acct) and t.date > as_of:
                    as_of = t.date
        qty = O()
        for t in sorted([t for t in pool if t.date <= as_of and (t.kind == 'split' or not acct or t.account == acct)], key=TXN_KEY):
            if t.kind == 'split':
                if t.asset in qty:
                    qty[t.asset] *= t.ratio
                continue
            s = 1 if t.kind in ('buy', 'transfer-in') else -1 if t.kind in ('sell', 'transfer-out') else 0
            if s:
                qty[t.asset] = jor(qty.get(t.asset), 0) + s * t.qty
        rows, matched = [], {}
        for h in r.holdings:
            key = ''
            for k in jkeys(ledger.assets):
                a = ledger.assets[k]
                if ((h.isin and a.isin == h.isin) or (h.ticker and (a.ticker == h.ticker or k == 'T:' + h.ticker or k == 'C:' + h.ticker))
                        or (not h.ticker and not h.isin and h.name and name_similarity(h.name, a.name) >= 0.75)):
                    key = k
                    break
            mine = r8(jor(qty.get(key), 0)) if key else 0
            if key:
                matched[key] = 1
            diff = r8(h.qty - mine)
            ok = abs(diff) < 1e-6
            rows.append(O(asset=key, name=ledger.assets[key].name if key else (h.name or h.ticker or h.isin), statement=h.qty, files=mine, diff=diff, ok=ok,
                          text='Agrees' if ok else ('The statement shows ' + fmt_qty(diff) + ' more than your files: a purchase or transfer in is missing.' if diff > 0
                                                    else 'Your files show ' + fmt_qty(-diff) + ' more than the statement: a sale or transfer out is missing.')))
        for k in jkeys(qty):
            if k not in matched and abs(qty[k]) > 1e-6:
                rows.append(O(asset=k, name=ledger.assets[k].name if k in ledger.assets else k, statement=0, files=r8(qty[k]), diff=r8(-qty[k]), ok=False,
                              text='Your files show ' + fmt_qty(qty[k]) + ' but the statement does not list it.'))
        out.append(O(file=r.name, account=acct or 'all accounts', asOf=as_of, rows=rows, ok=all(x.ok for x in rows)))
    return out


def coverage(reads):
    """What each account's files cover: the first and last trade in each file. Trades
    are all a file can tell us, so the dates are the trades, not the export's own range."""
    acc = O()
    for r in reads:
        if r.kind != 'trades' or not r.account or r.account.taxFree or not r.txns:
            continue
        ds = sorted(t.date for t in r.txns if t.kind in ('buy', 'sell'))
        if not ds:
            continue
        frm = r.span['from'] if (r.span and r.span['from'] < ds[0]) else ds[0]
        to = r.span.to if (r.span and r.span.to > ds[-1]) else ds[-1]
        acc.setdefault(r.account.label, []).append(O(**{'file': r.name, 'from': frm, 'to': to, 'n': len(ds)}))
    out = []
    for k in sorted(jkeys(acc), key=u16key):
        files = sorted(acc[k], key=lambda f: f['from'])
        gaps = []
        for i in range(1, len(files)):
            prev_end = ''
            for f in files[:i]:
                if f.to > prev_end:
                    prev_end = f.to
            if day_num(files[i]['from']) - day_num(prev_end) > 31:
                gaps.append(O(**{'from': prev_end, 'to': files[i]['from'], 'after': files[i - 1].file, 'before': files[i].file}))
        last = ''
        for f in files:
            if f.to > last:
                last = f.to
        out.append(O(**{'account': k, 'files': files, 'from': files[0]['from'], 'to': last, 'gaps': gaps}))
    return out


_ACC_NAME = _rx(r'\bacc(umulation)?\b', _AI)


def plural0(n, w):
    return js_str(n) + ' ' + w + ('' if n == 1 else 's')


def readiness(res, year):
    """Before you copy the figures: the checks that catch the usual mistakes, for one tax year."""
    y, items = res.years.get(year), []
    if not y:
        return O(items=items, ok=0, total=0)
    b = tax_year_bounds(year)

    def item(level, title, text, go=''):
        items.append(O(level=level, title=title, text=text, go=go or ''))
    bad = [r for r in res.reads if truthy(r.error)]
    item('block' if bad else 'ok', plural0(len(bad), 'file') + ' could not be read' if bad else 'Every file was read',
         ' '.join(r.name + ': ' + r.error for r in bad) if bad else js_str(len(res.reads)) + ' files, ' + js_str(res.counts.trades) + ' trades.', 'statements')
    skipped = res.counts.skipped
    item('warn' if skipped else 'ok', plural0(skipped, 'row') + ' could not be read' if skipped else 'No rows left out',
         'Check they are not trades: open each file in Statements to see the line numbers and reasons.' if skipped else
         'Every row in every file was a trade, a cash line or a heading.', 'statements')
    fx = jkeys(res.ledger.fxNeeded or O())
    item('block' if fx else 'ok', 'Exchange rates missing for ' + ', '.join(fx) if fx else 'Every amount is in pounds',
         'Add a Bank of England rates download covering the dates of those trades.' if fx else 'Foreign trades were converted at the rate on the day of each trade.',
         'statements')
    shorts = [d for d in res.match.disposals if d.short > 0 and d.taxYear == year]
    item('block' if shorts else 'ok', plural0(len(shorts), 'sale') + ' sold more than the files hold' if shorts else 'Every sale is covered by purchases',
         '; '.join(d.assetName + ' on ' + short_date(d.date) for d in shorts) + '. Add the earlier export or an opening position.' if shorts else
         'No sale relies on shares the files do not show you buying.', 'statements')
    # The 30 days after each sale must be in the files, or a purchase that would catch it is missing.
    cov, late = coverage(res.reads), []
    sells = {}  # the first pool entry for a sale on each date, by holding: what filter(...)[0] finds
    for d in res.match.disposals:
        if d.taxYear != year:
            continue
        need = add_days(d.date, 30)
        if need > res.asOf:
            need = res.asOf
        # Only where an export stops inside the 30 days, and the holding was not sold out.
        if d.asset not in sells:
            first_sell = sells[d.asset] = {}
            for e in (res.match.byAsset[d.asset].ledger if d.asset in res.match.byAsset else []):
                if e.what == 'sell' and e.date not in first_sell:
                    first_sell[e.date] = e
        after = sells[d.asset].get(d.date)
        if after is not None and after.poolQty <= EPS:
            continue
        for a in (res.ledger.assets[d.asset].accounts if d.asset in res.ledger.assets else []):
            c = next((x for x in cov if x.account == a), None)
            if c is not None and c.to >= d.date and c.to < need:
                late.append(d.assetName + ' sold ' + short_date(d.date) + ': the ' + a + ' files end ' + short_date(c.to))
    item('warn' if late else 'ok', 'The 30 days after ' + plural0(len(late), 'sale') + ' are not fully in your files' if late else 'The 30 days after every sale are covered',
         '; '.join(late[:4]) + '. If you bought more of the same in those days, that purchase changes the gain: export up to at least 30 days after your last sale.' if late
         else "Each account's files run past the 30 days after its sales, so no purchase that would be matched is missing.", 'statements')
    gaps = []
    for c in cov:
        for g in c.gaps:
            gaps.append(c.account + ': nothing between ' + short_date(g['from']) + ' and ' + short_date(g.to))
    item('warn' if gaps else 'ok', plural0(len(gaps), 'gap') + ' between exports of one account' if gaps else 'No gaps between exports',
         '; '.join(gaps) + '. If you traded then, add that export.' if gaps else 'Where an account has several files, they meet or overlap.', 'statements')
    rec = res.reconcile
    if rec:
        all_ok = all(r.ok for r in rec)
        item('ok' if all_ok else 'warn', 'Holdings statements agree' if all_ok else 'A holdings statement disagrees',
             '; '.join(r.file + ': ' + ('agrees' if r.ok else js_str(len([x for x in r.rows if not x.ok])) + ' holdings differ') for r in rec) + '.', 'statements')
    else:
        item('warn', 'No holdings statement to check against',
             'Add a positions or holdings download from each broker: if what it says you hold matches your files, no trade is missing.', 'statements')
    acc_funds = [k for k in jkeys(res.ledger.assets) if res.ledger.assets[k].taxable and _ACC_NAME.search(res.ledger.assets[k].name)]
    with_income = {}
    for t in res.ledger.trades:
        if t.kind == 'income':
            with_income[t.asset] = 1
    no_inc = [k for k in acc_funds if k not in with_income]
    if acc_funds:
        item('warn' if no_inc else 'ok', 'Accumulation income not added for ' + ', '.join(res.ledger.assets[k].name for k in no_inc) if no_inc
             else 'Accumulation fund income is added to cost',
             "Without it the gain is too high, so you pay tax twice on that income. Add the fund's distribution history (from its factsheet or annual report)."
             if no_inc else 'Income kept in your accumulation funds is in the pool cost.', 'statements')
    trs = [t for t in res.ledger.transfers if t.kind == 'transfer-in' and t.date <= b.end]
    if trs:
        item('warn', plural0(len(trs), 'transfer') + ' in with no cost',
             'Shares or coins received from elsewhere: if they came from an account you have not loaded, add that export or an opening position so their cost is counted.',
             'statements')
    free = [r for r in res.reads if r.account and r.account.taxFree]
    if free:
        item('ok', plural0(len(free), 'tax-free account') + ' left out',
             '; '.join(r.name + ' (' + js_str(r.account.type) + ', from ' + js_str(r.account.source) + ')' for r in free)
             + '. If one is really a general account, change it in Statements.', 'statements')
    has_income = y.tax is not None
    if has_income or y.taxable <= 0:
        item('ok', 'Income given for the tax estimate' if has_income else 'No income needed',
             'The estimate uses your basic rate band for ' + year + '.' if has_income else 'There is no taxable gain, so there is no tax to estimate.', 'year')
    else:
        item('warn', 'No income given yet', 'Give your income for the year so the gain is split between the ' + js_str(js_round(y.rules.lower * 100)) + '% and '
             + js_str(js_round(y.rules.higher * 100)) + '% rates.', 'year')
    bc = y.brokerCheck
    if bc and bc.sales and abs(bc.diff) >= 1:
        item('ok', "Not your broker's figures", "Your broker's own results for " + plural0(bc.sales, 'sale') + ' add up to ' + fmt_money(bc.broker)
             + '; the rules give ' + fmt_money(bc.ours) + ". Use these figures, not the broker's.", 'year')
    ok = len([x for x in items if x.level == 'ok'])
    return O(items=items, ok=ok, total=len(items), blocks=len([x for x in items if x.level == 'block']),
             warns=len([x for x in items if x.level == 'warn']), coverage=cov)


# ---------------------------------------------------------------------------
# 07 Things to take away: CSVs, a plain-text summary, calendar reminders,
# the template and the project file.
# ---------------------------------------------------------------------------

_FORMULA_START = _rx('^[=+@\\-\t]')
_CSV_QUOTE = _rx('[",\r\n]')
_PLAIN_NUMBER = _rx(r'^-?\d+(\.\d+)?\Z')


def csv_cell(v, text=False):
    if v is None:
        return ''
    s = js_str(v)
    # Guard against spreadsheet formulas in text, but leave plain numbers alone.
    if text and _FORMULA_START.search(s) and not is_num(v) and not _PLAIN_NUMBER.match(s):
        s = "'" + s
    return '"' + s.replace('"', '""') + '"' if _CSV_QUOTE.search(s) else s


def to_csv(header, rows):
    out = [','.join(csv_cell(h, True) for h in header)]
    for r in rows:
        out.append(','.join(csv_cell(num2(v) if is_num(v) else v, not is_num(v)) for v in r))
    return '\r\n'.join(out) + '\r\n'


def num2(v):
    return to_fixed(js_round(v * 100) / 100, 2)


def num_q(v):
    return fmt_qty(v).replace(',', '')


def computation_csv(disposals, year=None):
    rows = []
    for d in disposals:
        if year and d.taxYear != year:
            continue
        first = True
        ms = d.matches if d.matches else [O(rule='', date='', qty=0, cost=0)]
        for m in ms:
            rows.append([js_str(d.n), d.assetName, d.ticker or '', 'Cryptoasset' if d.cls == 'crypto' else 'Listed share or fund', d.date, d.taxYear,
                         num_q(d.qty) if first else '', d.proceeds if first else '', d.fees if first else '', RULE_LABEL.get(m.rule) or '', m.date or '',
                         num_q(m.qty), m.cost, d.allowable if first else '', d.gain if first else '',
                         num_q(d.short) if (first and truthy(d.short)) else '', '; '.join(d.accounts) if first else '',
                         d.broker if (first and d.broker is not None) else ''])
            first = False
    return to_csv(['Sale', 'Holding', 'Ticker', 'Type', 'Date sold', 'Tax year', 'Quantity sold', 'Proceeds (GBP)', 'Disposal costs (GBP)', 'Matched by', 'Bought on',
                   'Quantity matched', 'Cost of shares matched (GBP)', 'Allowable costs (GBP)', 'Gain or loss (GBP)', 'Quantity not matched', 'Accounts',
                   "Broker's own figure (GBP)"], rows)


LEDGER_WHAT = O(buy='Bought', opening='Opening position', vest='Share-plan release', espp='ESPP purchase', reward='Reward received',
                convert='Received in a conversion', sell='Sold', split='Split', exchange='Share exchange', income='Accumulation income added to cost')


def pool_csv(match_res):
    rows = []
    for k in jkeys(match_res.byAsset):
        r = match_res.byAsset[k]
        for e in r.ledger:
            note = e.note or ''
            if e.used:
                note = '; '.join(fmt_qty(u.qty) + ' matched with the sale on ' + u.date + ' (' + RULE_LABEL[u.rule].lower() + ')' for u in e.used)
            if e.what == 'sell' and e.matches is not None:
                note = ('; '.join(fmt_qty(m.qty) + ' ' + RULE_LABEL[m.rule].lower() + (' (' + m.date + ')' if m.date else '') for m in e.matches)
                        + ('; ' + fmt_qty(e.short) + ' not matched' if truthy(e.short) else ''))
            rows.append([r.asset.name, r.asset.ticker or '', e.date, LEDGER_WHAT.get(e.what) or e.what,
                         num_q(-e.soldQty if e.what == 'sell' else jor(e.boughtQty, 0)),
                         num_q(e.qty), e.cost, num_q(e.poolQty), r2(e.poolCost), r2(js_div(e.poolCost, e.poolQty)) if e.poolQty > EPS else 0, note])
    return to_csv(['Holding', 'Ticker', 'Date', 'Event', 'Quantity in the trade', 'Change to the pool (quantity)', 'Change to the pool (GBP)', 'Pool quantity',
                   'Pool cost (GBP)', 'Average cost (GBP)', 'Notes'], rows)


def ledger_csv(ledger, match_res=None):
    rows, income_amt = [], {}
    if match_res:
        for k in jkeys(match_res.byAsset):
            for e in match_res.byAsset[k].ledger:
                if e.what == 'income' and e.txns:
                    income_amt[e.txns[0]] = e.cost
    for t in ledger.trades:
        a = ledger.assets.get(t.asset) or O()
        if t.kind == 'income':
            amt = t.amount if t.amount is not None else income_amt.get(t.id)
            if truthy(amt):
                rows.append([t.date, 'Income added to cost', a.ticker or '', a.isin or '', a.name or t.name, '', '', r2(amt), '', '', '',
                             t.file + (' line ' + js_str(t.line) if truthy(t.line) else '')])
            continue
        if t.sub == 'exchange' and near(t.ratio, 1):
            continue
        split = t.kind == 'split'
        typ = 'Split' if split else (('Vest' if t.sub == 'vest' else 'Reward' if t.sub == 'reward' else 'Buy') if t.kind == 'buy' else 'Sell')
        rows.append([t.date, typ, a.ticker or t.ticker or '', a.isin or t.isin or '', a.name or t.name,
                     '' if split else num_q(t.qty), '' if split else (_TRAILING_DOT.sub('', _TRAILING_ZEROS.sub('', to_fixed(js_div(t.gbpGross, t.qty), 8))) if t.qty > 0 else ''),
                     '' if split else t.gbpGross, '' if split else t.gbpFees,
                     fmt_qty(t.ratio) + ':1' if split else '', t.account or '', t.file + (' line ' + js_str(t.line) if truthy(t.line) else '')])
    return to_csv(['Date', 'Type', 'Ticker', 'ISIN', 'Name', 'Quantity', 'Price (GBP)', 'Total (GBP)', 'Fees (GBP)', 'Ratio', 'Account', 'Source'], rows)


def template_csv():
    return to_csv(['Date', 'Type', 'Ticker', 'ISIN', 'Name', 'Quantity', 'Price', 'Currency', 'Fees', 'Ratio', 'Account'], [
        ['14/05/2025', 'Buy', 'ABCD', 'GB00B0000001', 'Example Holdings plc', '100', '4.125', 'GBP', '7.06', '', 'General account'],
        ['02/09/2025', 'Buy', 'WXYZ', '', 'Example Corp', '10', '182.40', 'USD', '1.50', '', 'General account'],
        ['11/03/2026', 'Sell', 'ABCD', 'GB00B0000001', 'Example Holdings plc', '40', '5.02', 'GBP', '5.95', '', 'General account'],
        ['20/03/2026', 'Split', 'WXYZ', '', 'Example Corp', '', '', '', '', '4:1', 'General account'],
    ])


def money0(v):
    return fmt_money(v, whole=True)


def summary_text(run_res, year):
    y = run_res.years.get(year)
    if not y:
        return ''
    L = []
    L.append('Capital gains for the ' + year + ' tax year (' + y.long + ')')
    L.append('Worked out with the share matching rules: same day, the next 30 days, then the Section 104 pool.')
    L.append('')
    for k in sorted(jkeys(y.categories), key=u16key, reverse=True):
        c = y.categories[k]
        L.append(c.label)
        L.append('  Number of disposals: ' + js_str(c.count))
        L.append('  Disposal proceeds: ' + money0(c.whole.proceeds))
        L.append('  Allowable costs (including purchase price): ' + money0(c.whole.costs))
        L.append('  Gains in the year, before losses: ' + money0(c.whole.gains))
        L.append('  Losses in the year: ' + money0(c.whole.losses))
        L.append('')
    L.append('All disposals')
    L.append('  Gains ' + fmt_money(y.gains) + ', losses ' + fmt_money(y.losses) + ', net ' + fmt_money(y.net))
    L.append('  Annual exempt amount ' + money0(y.aea) + (', losses brought forward used ' + fmt_money(y.bfUsed) if truthy(y.bfUsed) else ''))
    L.append('  Taxable gain ' + fmt_money(y.taxable))
    if y.tax:
        L.append('  Estimated tax ' + fmt_money(y.tax.total) + ' (' + ', '.join(fmt_money(p.amount) + ' at ' + js_str(js_round(p.rate * 100)) + '%' for p in y.tax.parts) + ')')
    if truthy(y.cf):
        L.append('  Losses to carry forward ' + fmt_money(y.cf))
    if truthy(y.accIncome):
        L.append('  Accumulation fund income added to cost this year ' + fmt_money(y.accIncome) + ' (declare it as income too)')
    if y.rules.change:
        L.append('  Gains before 30 October 2024 ' + fmt_money(y.gainsBefore) + ', from 30 October 2024 ' + fmt_money(y.gainsAfter))
    L.append('')
    L.append('Do you need to report?')
    for r in y.reasons:
        L.append('  - ' + r.text)
    L.append('  Online return and payment due by ' + long_date(y.deadline) + '.')
    if y.incomplete:
        L.append('')
        L.append('Not finished:')
        for t in y.incomplete:
            L.append('  - ' + t)
    L.append('')
    L.append('Each disposal')
    for d in run_res.match.disposals:
        if d.taxYear != year:
            continue
        L.append('  ' + js_str(d.n) + '. ' + short_date(d.date) + '  ' + d.assetName + '  sold ' + fmt_qty(d.qty) + ' for ' + fmt_money(d.proceeds)
                 + (' (costs ' + fmt_money(d.fees) + ')' if truthy(d.fees) else '')
                 + ('  loss ' + fmt_money(-d.gain) if d.gain < 0 else '  gain ' + fmt_money(d.gain)))
        for m in d.matches:
            L.append('       ' + explain_match(d, m))
        if truthy(d.short):
            L.append('       ' + fmt_qty(d.short) + ' could not be matched: no purchase in your files covers them.')
    L.append('')
    L.append('This is a working, not tax advice. Check it against HMRC helpsheet HS284 and your own records.')
    return '\n'.join(L) + '\n'


def ics_escape(s):
    return _rx('\r?\n').sub('\\\\n', js_str(s).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,'))


def ics_fold(line):
    out, cur = [], line
    while u16len(cur) > 74:
        out.append(u16slice(cur, 0, 74))
        cur = ' ' + u16slice(cur, 74)
    out.append(cur)
    return '\r\n'.join(out)


def ics_file(events, stamp=None):
    L = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Section 104//Capital gains reminders//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH']
    st = stamp or '20260101T000000Z'
    for i, e in enumerate(events):
        d, d2 = e.date.replace('-', ''), add_days(e.date, 1).replace('-', '')
        L.append('BEGIN:VEVENT')
        L.append('UID:s104-' + d + '-' + js_str(i) + '-' + u16slice(squash(e.title), 0, 20) + '@section-104.invalid')
        L.append('DTSTAMP:' + st)
        L.append('DTSTART;VALUE=DATE:' + d)
        L.append('DTEND;VALUE=DATE:' + d2)
        L.append(ics_fold('SUMMARY:' + ics_escape(e.title)))
        if truthy(e.text):
            L.append(ics_fold('DESCRIPTION:' + ics_escape(e.text)))
        L.append('TRANSP:TRANSPARENT')
        L.append('END:VEVENT')
    L.append('END:VCALENDAR')
    return '\r\n'.join(L) + '\r\n'


def reminders_for(run_res, year):
    y, ev = run_res.years.get(year), []
    if y and (y.mustReport or y.net < 0):
        ev.append(O(date=add_days(y.deadline, -14), title='Capital gains: two weeks to file the ' + year + ' return',
                    text='Section 104 working: taxable gain ' + fmt_money(y.taxable) + (', estimated tax ' + fmt_money(y.tax.total) if y.tax else '')
                    + '. Return and payment due ' + long_date(y.deadline) + '.'))
        ev.append(O(date=y.deadline, title='Self Assessment deadline (' + year + ')', text='Online return and payment of capital gains tax for ' + year + ' are due today.'))
    if y and y.net < 0:
        ev.append(O(date=add_days(y.lossDeadline, -30), title='Claim ' + year + ' capital losses by ' + short_date(y.lossDeadline),
                    text='Net loss ' + fmt_money(-y.net) + ' must be claimed within four years to use it later.'))
    return ev


def plan_reminders(run_res):
    ev = []
    for i, p in enumerate(run_res.planInput or []):
        if not truthy(p.asset) or not truthy(p.date):
            continue
        a = run_res.ledger.assets.get(p.asset) or O()
        nm = a.name or p.asset
        ev.append(O(date=p.date, title='Planned sale: ' + fmt_qty(num_field(p, 'qty')) + ' ' + nm, text="Planned in Section 104 to use this year's allowance."))
        ev.append(O(date=add_days(p.date, 31), title='From today you can buy ' + nm + ' again outside an ISA',
                    text='The 30 days after your sale on ' + short_date(p.date) + " are over, so a new purchase no longer changes that sale's gain."))
    py = run_res.plan.planYear if run_res.plan else None
    if py:
        ev.append(O(date=tax_year_bounds(py).end, title='Last day of the ' + py + ' tax year',
                    text="Sales from tomorrow count in the next tax year and use next year's allowance."))
    return ev


PROJECT_KIND = 'section-104-project'


def project_file(project):
    project = project if project is not None else O()
    return json_stringify(O(kind=PROJECT_KIND, version=1, saved=jor(project.get('saved'), ''), files=project.get('files', UNDEFINED),
                            manual=jor(project.get('manual'), O()), accounts=jor(project.get('accounts'), O()), person=jor(project.get('person'), O()),
                            plan=jor(project.get('plan'), O()), settings=jor(project.get('settings'), O())), 1)


def read_project(text):
    try:
        o = json_parse(strip_bom(text))
    except (ValueError, TypeError):
        return O(error='This is not a Section 104 project file (it is not valid JSON).')
    if not isinstance(o, dict) or o.get('kind') != PROJECT_KIND or not isinstance(o.get('files'), list):
        return O(error='This file is JSON but not a Section 104 project.')
    files = [f for f in o.files if isinstance(f, dict) and isinstance(f.get('name'), str) and isinstance(f.get('text'), str)]
    return O(project=O(files=files, manual=jor(o.get('manual'), O()), accounts=jor(o.get('accounts'), O()), person=jor(o.get('person'), O()),
                       plan=jor(o.get('plan'), O()), settings=jor(o.get('settings'), O()), saved=jor(o.get('saved'), '')))


# ---------------------------------------------------------------------------
# 08 Excel workbooks (.xlsx), read without any library: the file is a zip of
# XML parts. Each worksheet becomes CSV text, which the readers above take as
# they would any export. Cells formatted as dates become ISO dates.
#
# The zip directory is read byte by byte as the JavaScript does (not with the
# zipfile module), so damaged files fail with the same messages, and the XML
# is picked apart with the same regular expressions rather than a parser.
# ---------------------------------------------------------------------------

class XlsxError(ValueError):
    """A workbook that cannot be read; the message is the JavaScript's."""


def _byte(b, i):
    # A typed array read outside its bounds gives undefined, which bit operations treat as 0.
    return b[i] if 0 <= i < len(b) else 0


def _u16(b, i):
    return _byte(b, i) | (_byte(b, i + 1) << 8)


def _u32(b, i):
    return (_byte(b, i) | (_byte(b, i + 1) << 8) | (_byte(b, i + 2) << 16) | (_byte(b, i + 3) << 24)) & 0xFFFFFFFF


def is_zip(data):
    return bool(data) and len(data) > 4 and data[0] == 0x50 and data[1] == 0x4B and data[2] == 0x03 and data[3] == 0x04


def zip_entries(b):
    """The zip's central directory: name, method, sizes and where each part starts."""
    end = -1
    i = len(b) - 22
    while i >= max(0, len(b) - 66000):
        if _u32(b, i) == 0x06054b50:
            end = i
            break
        i -= 1
    if end < 0:
        raise XlsxError('not a complete zip file')
    n, off, out = _u16(b, end + 10), _u32(b, end + 16), {}
    for _ in range(n):
        if _u32(b, off) != 0x02014b50:
            raise XlsxError('damaged zip directory')
        method, csize, nlen, xlen, clen, lho = _u16(b, off + 10), _u32(b, off + 20), _u16(b, off + 28), _u16(b, off + 30), _u16(b, off + 32), _u32(b, off + 42)
        name = ''.join(chr(_byte(b, off + 46 + j)) for j in range(nlen))
        start = lho + 30 + _u16(b, lho + 26) + _u16(b, lho + 28)
        out[name] = O(method=method, start=start, size=csize)
        off += 46 + nlen + xlen + clen
    return out


def _utf8(data):
    # TextDecoder('utf-8'): invalid bytes become U+FFFD and one leading byte order mark is dropped.
    t = bytes(data).decode('utf-8', 'replace')
    return t[1:] if t[:1] == '\ufeff' else t


def _inflate_raw(data):
    try:
        d = zlib.decompressobj(-15)
        return d.decompress(bytes(data)) + d.flush()
    except zlib.error as e:
        raise XlsxError('the compressed data was not valid (%s)' % e)


def zip_text(b, entries, name):
    e = entries.get(name)
    if not e:
        return None
    data = b[e.start:e.start + e.size]
    if e.method == 0:
        return _utf8(data)
    if e.method == 8:
        return _utf8(_inflate_raw(data))
    raise XlsxError('unsupported compression in ' + name)


_XML_ENTITY = _rx(r'&(lt|gt|amp|quot|apos|#\d+|#x[0-9a-f]+);', _AI)
_XML_NAMED = {'lt': '<', 'gt': '>', 'amp': '&', 'quot': '"', 'apos': "'"}


def _parse_code(digits, base):
    """parseInt(digits, base) for digits the entity pattern has already checked."""
    try:
        return float(int(digits, base))
    except OverflowError:
        return INF


def xml_decode(s):
    def one(m):
        l = m.group(1).lower()
        if l in _XML_NAMED:
            return _XML_NAMED[l]
        cp = _parse_code(l[2:], 16) if l[1] == 'x' else _parse_code(l[1:], 10)
        if cp > 0xFFFF:
            x = to_int32(cp - 0x10000)
            return from_char_codes(0xD800 + (x >> 10), 0xDC00 + (x & 0x3FF))
        return from_char_codes(cp)
    return _XML_ENTITY.sub(one, s)


_ATTR_CACHE = {}


def attr(tag, name):
    rx = _ATTR_CACHE.get(name)
    if rx is None:
        rx = _ATTR_CACHE[name] = _rx(S + re.escape(name) + '="([^"]*)"')
    m = rx.search(tag)
    return xml_decode(m.group(1)) if m else ''


_TEXT_RUN = _rx(r'<t(?:' + S + r'[^>]*)?>([\s\S]*?)</t>|<t' + S + r'*/>')


def text_runs(xml):
    """All the text in <t> elements inside one shared string or inline string (rich text has several)."""
    return ''.join(xml_decode(m.group(1)) if m.group(1) else '' for m in _TEXT_RUN.finditer(xml))


DATE_FMT_IDS = {'14': 1, '15': 1, '16': 1, '17': 1, '18': 0, '19': 0, '20': 0, '21': 0, '22': 1, '27': 1, '30': 1, '36': 1, '45': 0, '46': 0, '47': 0, '50': 1, '57': 1}
_NUM_FMT = _rx(r'<numFmt' + S + r'[^>]*>')
_FMT_QUOTED = _rx(r'"[^"]*"|\[[^\]]*\]|\\' + DOT)
_FMT_DY = _rx(r'[dy]', _AI)
_FMT_M = _rx(r'm', _AI)
_FMT_HS = _rx(r'[hs]', _AI)
_FMT_SEP = _rx(r'[/\-.]')
_CELL_XFS = _rx(r'<cellXfs[^>]*>([\s\S]*?)</cellXfs>')
_XF = _rx(r'<xf' + S + r'[^>]*?(?:/>|>)')


def date_styles(styles_xml):
    custom, out = {}, []
    if not styles_xml:
        return out
    for m in _NUM_FMT.finditer(styles_xml):
        code = _FMT_QUOTED.sub('', attr(m.group(0), 'formatCode'))
        custom[attr(m.group(0), 'numFmtId')] = bool(_FMT_DY.search(code) or (_FMT_M.search(code) and not _FMT_HS.search(code) and _FMT_SEP.search(code)))
    xfs = _CELL_XFS.search(styles_xml)
    if not xfs:
        return out
    for m in _XF.finditer(xfs.group(1)):
        i = attr(m.group(0), 'numFmtId')
        out.append(DATE_FMT_IDS.get(i) == 1 or custom.get(i) is True)
    return out


_COL_LETTERS = _rx(r'^([A-Z]+)')


def col_index(ref):
    m = _COL_LETTERS.search(ref or '')
    if not m:
        return -1
    n = 0
    for ch in m.group(1):
        n = n * 26 + (ord(ch) - 64)
    return n - 1


def serial_to_iso(v):
    days = js_floor(v + 1e-9)
    if days < 1 or days > 80000:
        return None
    return iso_from_day_num(days - 25569)


_HAS_E = _rx(r'e', _AI)


def num_text(v):
    if abs(v - js_round(v)) < 1e-9:
        return js_str(js_round(v))
    s = js_str(js_round(v * 1e10) / 1e10)
    return _TRAILING_ZEROS.sub('', to_fixed(v, 10)) if _HAS_E.search(s) else s


_ROW = _rx(r'<row\b([^>]*?)/>|<row\b([^>]*)>([\s\S]*?)</row>')
_CELL = _rx(r'<c\b([^>]*?)(?:/>|>([\s\S]*?)</c>)')
_VALUE = _rx(r'<v>([\s\S]*?)</v>')


def _list_at(lst, v):
    """lst[+v]: undefined unless +v is a whole index inside the list."""
    n = js_number(v)
    if n != n or n < 0 or not float(n).is_integer() or n >= len(lst):
        return None
    return lst[int(n)]


def sheet_rows(xml, shared, is_date):
    # Excel leaves empty rows out, so each row goes where its number says (line numbers then match the sheet).
    rows = []
    for m in _ROW.finditer(xml):
        rattr = m.group(1) if m.group(1) is not None else m.group(2)
        rn = js_parse_int(attr('<row ' + rattr, 'r'))
        if 0 < rn <= 1048576:
            while len(rows) < rn - 1:
                rows.append([])
        cells, body, nxt = [], m.group(3) or '', 0
        for c in _CELL.finditer(body):
            a, inner = c.group(1), c.group(2) or ''
            idx = col_index(attr('<c ' + a, 'r'))
            if idx < 0:
                idx = nxt
            nxt = idx + 1
            t, s = attr('<c ' + a, 't'), attr('<c ' + a, 's')
            vm = _VALUE.search(inner)
            v = xml_decode(vm.group(1)) if vm else ''
            out = ''
            if t == 's':
                out = _list_at(shared, v) or ''
            elif t == 'inlineStr':
                out = text_runs(inner)
            elif t == 'str' or t == 'e':
                out = v
            elif t == 'b':
                out = 'TRUE' if v == '1' else 'FALSE'
            elif v != '':
                n = js_parse_float(v)
                if _list_at(is_date, s) and n == n:
                    out = serial_to_iso(n) or num_text(n)
                else:
                    out = v if n != n else num_text(n)
            while len(cells) < idx:
                cells.append('')
            if idx < len(cells):
                cells[idx] = out
            else:
                cells.append(out)
        rows.append(cells)
    return rows


def rows_to_csv(rows):
    width = 0
    for r in rows:
        w = len(r)
        while w > 0 and clean(r[w - 1]) == '':
            w -= 1
        width = max(width, w)
    lines = []
    for r in rows:
        out = []
        for i in range(width):
            v = '' if i >= len(r) else js_str(r[i])
            out.append('"' + v.replace('"', '""') + '"' if _CSV_QUOTE.search(v) else v)
        lines.append(','.join(out))
    return '\r\n'.join(lines) + '\r\n'


_SHARED = _rx(r'<si>([\s\S]*?)</si>|<si' + S + r'*/>')
_REL = _rx(r'<Relationship' + S + r'[^>]*>')
_SHEET = _rx(r'<sheet' + S + r'[^>]*>')
_DOT_SLASH = _rx(r'^\./')
_HIDDEN = _rx(r'hidden', _AI)


def xlsx_to_csv(data):
    """Workbook bytes in, one CSV text per sheet that has anything in it out:
    [{sheet, csv}]. Raises XlsxError with the JavaScript's message."""
    b = bytes(data)
    entries = zip_entries(b)
    if 'xl/workbook.xml' not in entries:
        raise XlsxError('this is a Word document, not a spreadsheet' if 'word/document.xml' in entries else 'this zip is not an Excel workbook')
    wb = zip_text(b, entries, 'xl/workbook.xml')
    rels = zip_text(b, entries, 'xl/_rels/workbook.xml.rels') or ''
    ss = zip_text(b, entries, 'xl/sharedStrings.xml') or ''
    is_date = date_styles(zip_text(b, entries, 'xl/styles.xml'))
    shared = [text_runs(m.group(1)) if m.group(1) else '' for m in _SHARED.finditer(ss)]
    target = {}
    for m in _REL.finditer(rels):
        target[attr(m.group(0), 'Id')] = attr(m.group(0), 'Target')
    sheets = []
    for m in _SHEET.finditer(wb or ''):
        tgt = target.get(attr(m.group(0), 'r:id')) or ''
        path = tgt[1:] if tgt[:1] == '/' else 'xl/' + _DOT_SLASH.sub('', tgt, count=1)
        sheets.append(O(name=attr(m.group(0), 'name'), path=path, hidden=bool(_HIDDEN.search(attr(m.group(0), 'state')))))
    xmls = [zip_text(b, entries, s.path) for s in sheets]
    out = []
    for s, xml in zip(sheets, xmls):
        if not xml or s.hidden:
            continue
        rows = sheet_rows(xml, shared, is_date)
        if not any(clean(c) != '' for r in rows for c in r):
            continue
        out.append(O(sheet=s.name, csv=rows_to_csv(rows)))
    return out


_XLSX_EXT = _rx(r'\.xlsx?\Z', _AI)


def sheet_file_name(book, sheet, count):
    stem = _XLSX_EXT.sub('', book, count=1)
    return stem + ' (' + sheet + ').csv' if count > 1 else stem + '.csv'


# ---------------------------------------------------------------------------
# 09 Run everything: files in, the whole working out.
# ---------------------------------------------------------------------------

def today_iso():
    d = _date.today()
    return js_str(d.year) + '-' + pad2(d.month) + '-' + pad2(d.day)


_TOK_EXT = _rx(r'\.[a-z]+\Z')
_TOK_SPLIT = _rx(r'[^a-z]+')
_TOK_SKIP = _rx(r'^(csv|export|statement|positions|holdings|history|transactions)\Z')


def guess_statement_account(r, reads):
    accts = O()
    for x in reads:
        if x.kind == 'trades' and x.account and not truthy(x.error):
            accts.setdefault(x.account.label, []).append(x.name)
    labels = jkeys(accts)

    def tok(s):
        return [w for w in _TOK_SPLIT.split(_TOK_EXT.sub('', s.lower(), count=1)) if u16len(w) > 2 and not _TOK_SKIP.match(w)]
    mine, best, best_n = tok(r.name), '', 0
    for l in labels:
        n = 0
        for f in accts[l]:
            t = tok(f)
            for w in mine:
                if w in t:
                    n += 1
        if n > best_n:
            best_n, best = n, l
    if best:
        return best
    taxable = [l for l in labels if any(x.account and x.account.label == l and not x.account.taxFree for x in reads)]
    return taxable[0] if len(taxable) == 1 else ''


def run(project, as_of=None):
    """S104.run(project, {asOf}). as_of may be a date string or an options dict
    such as {'asOf': '2026-12-04'}."""
    project = to_o(project) if project is not None else O()
    opts = to_o(as_of) if isinstance(as_of, dict) else O(asOf=as_of)
    as_of = opts.asOf if truthy(opts.asOf) else (project.asOf if truthy(project.asOf) else today_iso())
    files = jor(project.files, [])
    settings_files = project.settings.files if (truthy(project.settings) and isinstance(project.settings, dict) and truthy(project.settings.files)) else None
    reads = []
    for f in files:
        o = jor(settings_files.get(f.name) if isinstance(settings_files, dict) else None, O())
        r = read_file(f.name, f.text, o)
        r.opts = o
        reads.append(r)
    ledger = build_ledger(reads, project)
    for r in reads:
        if r.kind != 'holdings':
            continue
        ov = (jor(project.accounts, O())).get(r.name)
        r.matchAccount = ov.matches if (truthy(ov) and isinstance(ov, dict) and 'matches' in ov) else guess_statement_account(r, reads)
    match = match_all(ledger)
    # Prices from a price list, by holding, for planning.
    price_list = O()
    for r in reads:
        if r.kind != 'prices' or not truthy(r.prices):
            continue
        for pr in r.prices:
            for k in jkeys(ledger.assets):
                a = ledger.assets[k]
                if ((truthy(pr.isin) and a.isin == pr.isin) or (truthy(pr.ticker) and (a.ticker == pr.ticker or k == 'C:' + pr.ticker))
                        or (not truthy(pr.ticker) and not truthy(pr.isin) and truthy(pr.name) and name_similarity(pr.name, a.name) >= 0.75)):
                    price_list[k] = O(price=pr.price, file=r.name)
                    break
    plan_year = tax_year_of(as_of)
    last_done = tax_year_label(tax_year_start(as_of) - 1)
    # Years with fund income but no sales are summarised too, so the income shows somewhere.
    income_years = [tax_year_of(t.date) for t in ledger.trades if t.kind == 'income']
    years = summarise_years(match.disposals, ledger, jor(project.person, O()) if project.person is not None else None, [plan_year] + income_years, match)
    holdings = holdings_now(match, ledger)
    recon = reconcile(reads, ledger)
    regular = []
    for k in jkeys(ledger.assets):
        regular = regular + regular_buys(ledger.trades, k, as_of)
    plan_input = (project.plan.sales if truthy(project.plan) and isinstance(project.plan, dict) else None) or []
    plan = plan_sales(ledger, plan_input, project.person if project.person is not None else None, as_of, match)
    year_list = sorted(jkeys(years), key=u16key)
    with_disposals = [y for y in year_list if years[y].disposals]
    focus = last_done if (last_done in years and years[last_done].disposals) else (with_disposals[-1] if with_disposals else plan_year)
    problems = list(ledger.problems)
    for r in reads:
        if truthy(r.error):
            problems.insert(0, O(level='block', where=r.name, text=r.error))
        if r.skipped:
            n = len(r.skipped)
            problems.append(O(level='warn', where=r.name, text=js_str(n) + ' row' + ('s' if n > 1 else '') + ' in ' + r.name + ' could not be read.', file=r.name))
    for d in match.disposals:
        if truthy(d.short):
            problems.append(O(level='block', where='match', asset=d.asset, text=d.assetName + ': the sale on ' + short_date(d.date) + ' sold ' + fmt_qty(d.short)
                              + ' more than your files show you holding. Add the missing export or an opening position under Corrections.'))
    counts = O(files=len(reads), trades=len([t for t in ledger.trades if t.kind in ('buy', 'sell')]), taxFree=len(ledger.taxFree),
               disposals=len(match.disposals), assets=len(jkeys(match.byAsset)), duplicates=len(ledger.duplicates),
               skipped=sum(len(r.skipped) for r in reads), blocks=len([p for p in problems if p.level == 'block']))
    return O(version=VERSION, asOf=as_of, reads=reads, ledger=ledger, match=match, years=years, yearList=year_list, focusYear=focus, planYear=plan_year,
             lastDone=last_done, holdings=holdings, reconcile=recon, regular=regular, plan=plan, planInput=plan_input, problems=problems, counts=counts,
             priceList=price_list)


def headline(res, sample=False):
    """The one-sentence result under the headline, as HTML (only figures and fixed words go in it)."""
    Y = res.focusYear
    y = res.years.get(Y)
    if not y or not y.disposals:
        return 'Load your broker exports and every sale is matched the way HMRC matches them, ready for your Self Assessment return.'
    who = "For the sample investor's " + Y + ' tax year' if truthy(sample) else 'For your ' + Y + ' tax year'
    one = y.disposals == 1
    n = js_str(y.disposals) + ' sale' + ('' if one else 's')

    def v(pl, sg):
        return sg if one else pl
    due = '<span class="due">due by ' + long_date(y.deadline) + '</span>'
    if y.incomplete:
        k = len(y.incomplete)
        return who + ', ' + n + ' ' + v('are', 'is') + ' matched so far, but ' + js_str(k) + ' thing' + ('s need' if k > 1 else ' needs') + ' fixing before the figures are final.'
    if y.taxable > 0 and y.tax:
        return (who + ', ' + n + ' ' + v('come', 'comes') + ' to a taxable gain of <strong>' + fmt_money(y.taxable) + '</strong> and about <strong>' + fmt_money(y.tax.total)
                + '</strong> of tax, ' + due + '.')
    if y.taxable > 0:
        return who + ', ' + n + ' ' + v('come', 'comes') + ' to a taxable gain of <strong>' + fmt_money(y.taxable) + '</strong>, to report <span class="due">by ' + long_date(y.deadline) + '</span>.'
    if y.net < 0:
        return who + ', ' + n + ' ' + v('make', 'makes') + ' a net loss of <strong>' + fmt_money(-y.net) + '</strong> to claim and carry forward.'
    if y.mustReport:
        return who + ', ' + n + ' must be reported ' + due + ', though losses from earlier years leave <strong>no tax</strong> to pay.'
    return who + ', ' + n + ' ' + v('make', 'makes') + ' a net gain of <strong>' + fmt_money(y.net) + '</strong>, inside the ' + fmt_money(y.aea, whole=True) + ' allowance: nothing to pay.'


def digest(res):
    """A short, stable summary used to compare the browser and Python versions."""
    years = O()
    for y in jkeys(res.years):
        s = res.years[y]
        years[y] = O(disposals=s.disposals, proceeds=s.proceeds, costs=s.costs, gains=s.gains, losses=s.losses, net=s.net, taxable=s.taxable, cf=s.cf,
                     bfUsed=s.bfUsed, tax=s.tax.total if s.tax else None, mustReport=s.mustReport, ruleEffect=s.ruleEffect, dividends=s.dividends)
    return O(
        counts=res.counts,
        years=years,
        disposals=[O(n=d.n, asset=d.asset, date=d.date, qty=r8(d.qty), proceeds=d.proceeds, fees=d.fees, allowable=d.allowable, gain=d.gain, short=r8(d.short),
                     poolOnlyGain=d.poolOnlyGain, matches=[[m.rule, m.date, r8(m.qty), m.cost] for m in d.matches]) for d in res.match.disposals],
        holdings=[O(asset=h.asset, qty=r8(h.qty), cost=h.cost) for h in res.holdings],
        reconcile=[O(file=r.file, account=r.account, ok=r.ok, rows=[[x.asset, r8(x.statement), r8(x.files)] for x in r.rows]) for r in res.reconcile],
        regular=[[g.asset, g.label, g.every, at(g.next, 0)] for g in res.regular],
        skipped=[[r.name, r.kind, r.layout, len(r.skipped), r.error or ''] for r in res.reads],
    )
