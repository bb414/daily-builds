"""Reading payslips: text copied from a payslip (or a PDF), and payslip tables
(one row per payslip, or one row per payslip line)."""
import random
import time

from .csvio import NL_SPLIT, find_header, first_filled_row, parse_csv
from .dates import parse_date, tax_year_key
from .jscompat import S, is_num, js_len, js_round, js_string, js_trim, jsre, test
from .money import clean, lc, money, parse_money, parse_number
from .rates import NI_LETTERS

# Each label: (pattern, field, group, type). Groups: meta, pay, ded (deduction),
# add (paid on top after tax), er (employer only), total, ytd, skip.
# Order matters: longer and more specific labels come first.
YTD = r'(?:\s*(?:to\s+date|ytd|y\.?t\.?d\.?|year\s+to\s+date|td|cumulative|cum\.?))'
_LABEL_SOURCES = [
    (r'(?:ni|nat(?:ional)?\.?\s*ins(?:urance)?)\s*(?:no\.?|number)', 'niNumber', 'skip'),
    (r'employee\s*(?:no\.?|number|id|ref)|payroll\s*(?:no\.?|number|id)|staff\s*(?:no\.?|number|id)|works\s*no\.?',
     'employeeNo', 'skip'),
    (r'tax\s*code', 'code', 'meta'),
    (r'(?:ni|nic|nat(?:ional)?\.?\s*ins(?:urance)?)\s*(?:letter|category|cat\.?|table|code)', 'niLetter', 'meta'),
    (r'(?:pay(?:ment)?|process(?:ed)?|paid)\s*date|date\s*(?:of\s*payment|paid)|pay\s*day', 'payDate', 'meta'),
    (r'period\s*(?:end(?:ing)?|to)|pay\s*period\s*end|week\s*ending|w\/e|period\s*end\s*date', 'periodEnd', 'meta'),
    (r'period\s*(?:start|from|beginning)', 'periodStart', 'meta'),
    (r'tax\s*(?:period|week|month|wk|mth)|pay\s*period|period\s*(?:no\.?|number)|week\s*no\.?|month\s*no\.?',
     'period', 'meta'),
    (r'pay\s*(?:frequency|freq\.?|basis)|frequency', 'freq', 'meta'),
    (r'tax\s*year', 'taxYear', 'meta'),
    (r'(?:taxable\s*(?:pay|gross)|gross\s*for\s*tax|tax(?:able)?\s*gross)' + YTD, 'taxable', 'ytd'),
    (r'(?:gross\s*for\s*ni|ni(?:c|\s*)?able\s*(?:pay|gross|earnings)?|earnings\s*for\s*ni)' + YTD, 'niable', 'ytd'),
    (r'(?:total\s*)?gross(?:\s*pay)?' + YTD, 'gross', 'ytd'),
    (r'(?:paye|income)?\s*tax(?:\s*paid)?' + YTD, 'tax', 'ytd'),
    (r'(?:employee\s*|ee\s*)?(?:ni|nic|nat(?:ional)?\.?\s*ins(?:urance)?)(?:\s*\(ee\))?' + YTD, 'ni', 'ytd'),
    (r'student\s*loan' + YTD, 'sl', 'ytd'),
    (r'(?:pg|postgrad(?:uate)?)\s*loan' + YTD, 'pgl', 'ytd'),
    (r'(?:employee\s*|ee\s*)?pension' + YTD, 'pension', 'ytd'),
    (r'net\s*pay' + YTD, 'net', 'ytd'),
    (r'taxable\s*pay(?:\s*this\s*period)?|gross\s*for\s*tax', 'taxablePay', 'total'),
    (r'ni(?:c|\s*)?able\s*pay|earnings\s*for\s*ni|gross\s*for\s*ni', 'niablePay', 'total'),
    (r"(?:employer|er|employer's)\s*(?:pension|pens\.?)(?:\s*contribution)?", 'erPension', 'er'),
    (r"(?:employer|er|employer's)\s*(?:ni|nic|national\s*insurance)", 'erNI', 'er'),
    (r'total\s*deductions', 'deductions', 'total'),
    (r'net\s*pay|take[\s-]*home(?:\s*pay)?|net\s*(?:payment|amount|wage|salary)|amount\s*paid|net\b', 'net', 'total'),
    (r'(?:total\s*)?gross\s*pay|total\s*(?:gross|pay(?:ments)?|earnings|payments)|gross\s*(?:earnings|wages)|gross\b',
     'gross', 'total'),
    (r'salary\s*sacrifice(?:\s*pension)?|pension\s*(?:salary\s*)?sacrifice', 'sacrifice', 'pay', 'sacrifice'),
    (r'statutory\s*sick\s*pay|\bssp\b', 'ssp', 'pay', 'ssp'),
    (r'statutory\s*(?:maternity|paternity|adoption)\s*pay|\bs[mpa]p\b', 'smp', 'pay', 'smp'),
    (r'holiday\s*pay|hol(?:iday)?\.?\s*(?:pay|accrued|rolled[\s-]*up)|annual\s*leave|holiday', 'holiday', 'pay',
     'holiday'),
    (r'overtime|o\/t\b|extra\s*hours', 'overtime', 'pay', 'overtime'),
    (r'sunday\s*(?:premium|pay|rate)?|bank\s*hol(?:iday)?\s*(?:premium|pay|rate)?|night\s*(?:premium|shift|rate)'
     r'|unsocial(?:\s*hours)?|premium|enhancement|late\s*shift', 'premium', 'pay', 'premium'),
    (r'bonus|commission|incentive', 'bonus', 'pay', 'bonus'),
    (r'tips|tronc|service\s*charge|gratuit(?:y|ies)', 'tips', 'pay', 'tips'),
    (r'back\s*pay|arrears|pay\s*adjustment|underpayment', 'backpay', 'pay', 'backpay'),
    (r'training(?:\s*pay)?|induction', 'training', 'pay', 'training'),
    (r'sick\s*pay|company\s*sick', 'sick', 'pay', 'sick'),
    (r'basic\s*(?:pay|hours|salary|rate)?|hourly\s*(?:pay|rate)?|hours\s*worked|standard\s*hours|salary|wages'
     r'|normal\s*hours', 'basic', 'pay', 'basic'),
    (r'tax\s*(?:refund|rebate)|(?:paye|income)\s*tax(?:\s*(?:refund|rebate))?|\bpaye\b|tax\s*deducted|\btax\b',
     'tax', 'ded', 'tax'),
    (r'(?:employee\s*|ee\s*)?(?:national\s*insurance|nat\.?\s*ins\.?|\bnic\b|\bnics\b|\bni\b)(?:\s*\(?ee\)?)?|ee\s*ni',
     'ni', 'ded', 'ni'),
    (r'student\s*loan(?:\s*(?:plan\s*\d|deduction))?|\bslc\b|\bsl\b', 'sl', 'ded', 'sl'),
    (r'postgrad(?:uate)?\s*loan|pg\s*loan|\bpgl\b', 'pgl', 'ded', 'pgl'),
    (r'(?:employee\s*|ee\s*)?pension(?:\s*(?:ee|contribution|contrib\.?|deduction))?|workplace\s*pension'
     r'|auto[\s-]*enrol(?:ment)?', 'pension', 'ded', 'pension'),
    (r'expenses|mileage|reimbursement', 'expenses', 'add', 'expenses'),
    (r'staff\s*(?:tab|meal|food|purchase|discount\s*purchase)s?|uniform|canteen|meals?|union(?:\s*fees?)?|advance'
     r'|loan\s*repayment|attachment(?:\s*of\s*earnings)?|parking|cycle\s*to\s*work|till\s*shortage|shortage|breakage'
     r'|deduction|charity|give\s*as\s*you\s*earn', 'other', 'ded', 'other'),
]
LABELS = [{'re': jsre(r'(?:^|[^a-z0-9])(' + l[0] + r')(?![a-z])', 'ig'), 'field': l[1], 'group': l[2],
           'type': l[3] if len(l) > 3 else l[1]} for l in _LABEL_SOURCES]

NUM_RE = jsre(r'\(?[-−]?\s?(?:£|£)?\s?\d{1,3}(?:,\d{3})+(?:\.\d+)?\)?-?|\(?[-−]?\s?(?:£|£)?\s?\d+(?:\.\d+)?\)?-?')
CODE_RE = jsre(r'\b([SC]?(?:\d{1,4}[LMNT]|K\d{1,4}|BR|D[0-3]|NT|0T)(?:\s*[\/-]?\s*(?:W1|M1|X|WK1|MTH1))?)\b', 'i')
DATE_SRC = (r'\b(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}[\/.\-]\d{1,2}[\/.\-]\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9}\.?,?'
            r'\s+\d{2,4}|[A-Za-z]{3,9}\.?\s+\d{1,2},?\s+\d{4})\b')
DATE_RE = jsre(DATE_SRC)
_RANGE_RE = jsre(DATE_SRC + r'\s*(?:to|-|–|until|\/)\s*' + DATE_SRC, 'i')

_BOM = jsre('^\ufeff')
_DIGIT = jsre(r'\d')
_NON_DIGIT = jsre(r'\D')
_WS_RUN = jsre(r'\s+')
_YTD_HEAD = jsre(r'(year\s*to\s*date|\bytd\b|to\s*date|cumulative)', 'i')
_AMOUNT_HEAD = jsre(r'(amount|this\s*period|current|payments|deductions|description|value)', 'i')
_UNITS_HEAD = jsre(r'\b(units|hours|hrs|qty|quantity)\b', 'i')
_RATE_HEAD = jsre(r'\brate\b', 'i')
_PERIOD_WORDS = jsre(r'period|week|dates|from|pay\s*for', 'i')
_PAID_WORDS = jsre(r'pay(ment)?\s*date|paid', 'i')
_NOT_EMPLOYER = jsre(r'^(payslip|pay\s*slip|pay\s*advice|pay\s*statement|statement|private|confidential|employee'
                     r'|payments?|deductions?)\b', 'i')
_LOOSE_PERIOD = jsre(r'\b(?:tax\s*)?(month|mth|week|wk)\s*\.?\s*(\d{1,2})\b|\b(M|W|Wk|Mth)(\d{1,2})\b', 'i')
_W1M1 = jsre(r'W1|M1', 'i')
_STARTS_M = jsre(r'^m', 'i')
_FREQ_WORDS = jsre(r'\b(pay|paid|frequency|weekly|monthly|fortnightly)\b', 'i')
_CELL_RUN = jsre(r'[^\t |]+(?: [^\t |]+)*', 'g')


def split_cells(line):
    """Cells of a line laid out in columns (tabs, two or more spaces or bars), with where each starts."""
    return [{'text': m.group(0), 'start': m.start()} for m in _CELL_RUN.finditer(line)]
_SEG_LEAD = jsre(r'^[\s:=]+')
_SEG_DASH = jsre(r'^[\-–.]+(?=\s|$)')
_SEG_SPACE = jsre(r'^\s+')
_PAY_POUND = jsre(r'\u00a3', 'g')
_PAY_NOISE = jsre(r'(^|\s)[@x\u00d7*](?=\s|$)', 'gi')
_REFUND = jsre(r'refund|rebate', 'i')
_R_CR = jsre(r'\bR\b|\bCR\b')
_NI_LETTER = jsre(r'^\(?([A-Z])\)?(\b|$)', 'i')
_PERIOD_VALUE = jsre(r'(?:(month|mth|m|week|wk|w)\s*\.?\s*)?(\d{1,2})\b', 'i')
_TAX_YEAR = jsre(r'(20\d\d)\s*[\/-]\s*(\d{2,4})')
_FOUR_WEEK = jsre(r'four[\s-]*week|4[\s-]*week|4wk|lunar')
_FORTNIGHT = jsre(r'fortnight|2[\s-]*week|bi-?week')
_WEEK = jsre(r'week|wkly')
_MONTH = jsre(r'month|mthly|calendar')


def find_labels(line):
    """Every payslip label on a line, left to right, without overlaps."""
    hits = []
    for idx, lab in enumerate(LABELS):
        for m in lab['re'].finditer(line):
            start = m.start() + m.group(0).find(m.group(1))
            hits.append({'start': start, 'end': start + len(m.group(1)), 'lab': lab, 'idx': idx, 'text': m.group(1)})
    hits.sort(key=lambda h: (h['start'], h['idx'], -h['end']))
    out, last_end = [], -1
    for h in hits:
        if h['start'] >= last_end:
            out.append(h)
            last_end = h['end']
    return out


def numbers_in(seg):
    out = []
    s = DATE_RE.sub(' ', seg, count=1)
    for m in NUM_RE.finditer(s):
        tok = js_trim(m.group(0))
        p = parse_money(tok)
        if p is not None:
            frac = tok.split('.')[1] if '.' in tok else ''
            out.append({'text': tok, 'pence': p, 'value': p / 100, 'decimals': len(_NON_DIGIT.sub('', frac))})
    return out


def parse_freq(s):
    t = lc(s)
    if test(_FOUR_WEEK, t):
        return 'fourweekly'
    if test(_FORTNIGHT, t):
        return 'fortnightly'
    if test(_WEEK, t):
        return 'weekly'
    if test(_MONTH, t):
        return 'monthly'
    return None


_slip_seq = 0


def _base36(n):
    digits = '0123456789abcdefghijklmnopqrstuvwxyz'
    out = ''
    while True:
        n, r = divmod(n, 36)
        out = digits[r] + out
        if not n:
            return out


def _rand4():
    return ''.join(random.choice('0123456789abcdefghijklmnopqrstuvwxyz') for _ in range(4))


def new_slip(o=None):
    global _slip_seq
    _slip_seq += 1
    source = (o or {}).get('source') or {'kind': 'form', 'name': 'Typed in'}
    return {'id': 's' + str(_slip_seq) + '-' + _base36(int(time.time() * 1000)) + '-' + _rand4(), 'jobId': None, 'employer': None,
            'payDate': None, 'period': None, 'periodWord': None, 'periodStart': None, 'periodEnd': None,
            'freq': None, 'code': None, 'niLetter': None, 'items': [],
            'totals': {'gross': None, 'deductions': None, 'net': None, 'taxable': None, 'niable': None}, 'ytd': {},
            'source': source, 'read': [], 'warnings': [], 'note': ''}


def finish_slip(slip):
    """Sum the parts and fill in totals that the payslip did not print."""
    pay = ded = add = 0
    have_pay = False
    for i in slip['items']:
        if not is_num(i.get('amount')):
            continue
        if i.get('group') == 'pay':
            pay += i['amount']
            have_pay = True
        elif i.get('group') == 'ded':
            ded += i['amount']
        elif i.get('group') == 'add':
            add += i['amount']
    slip['sums'] = {'pay': pay if have_pay else None, 'ded': ded, 'add': add}
    totals = slip['totals']
    if totals.get('gross') is None and have_pay:
        totals['gross'] = pay
    if totals.get('deductions') is None:
        totals['deductions'] = ded
    if slip.get('taxYear') is None and slip.get('payDate'):
        slip['taxYear'] = tax_year_key(slip['payDate'])
    return slip


def item_amount(slip, kind):
    """Total of the deduction lines of one type, or None when there are none."""
    t, found = 0, False
    for i in slip['items']:
        if i.get('group') == 'ded' and i.get('type') == kind and is_num(i.get('amount')):
            t += i['amount']
            found = True
    return t if found else None


def pay_of_type(slip, kinds):
    t = 0
    for i in slip['items']:
        if i.get('group') == 'pay' and i.get('type') in kinds and is_num(i.get('amount')):
            t += i['amount']
    return t


def slip_gross(s):
    if s['totals'].get('gross') is not None:
        return s['totals']['gross']
    sums = s.get('sums')
    return sums['pay'] if sums and sums.get('pay') is not None else None


def apply_meta(slip, field, val, line, label, note):
    if not val:
        return
    if field == 'code':
        cm = CODE_RE.search(val) or CODE_RE.search(line)
        if cm:
            slip['code'] = clean(cm.group(1)).upper()
            note('code', slip['code'], line, label)
    elif field == 'niLetter':
        nm = _NI_LETTER.search(val)
        if nm and nm.group(1).upper() in NI_LETTERS:
            slip['niLetter'] = nm.group(1).upper()
            note('niLetter', slip['niLetter'], line, label)
    elif field in ('payDate', 'periodEnd', 'periodStart'):
        dm = DATE_RE.search(val)
        d = parse_date(dm.group(1)) if dm else parse_date(val)
        if d:
            slip[field] = d
            note(field, d, line, label)
    elif field == 'period':
        m = _PERIOD_VALUE.search(val)
        if m and 1 <= int(m.group(2)) <= 54:
            slip['period'] = int(m.group(2))
            if m.group(1):
                slip['periodWord'] = 'month' if test(_STARTS_M, m.group(1)) else 'week'
            note('period', slip['period'], line, label)
        fq = parse_freq(val)
        if fq and not slip['freq']:
            slip['freq'] = fq
    elif field == 'freq':
        f = parse_freq(val)
        if f:
            slip['freq'] = f
            note('freq', f, line, label)
    elif field == 'taxYear':
        ty = _TAX_YEAR.search(val)
        if ty:
            slip['taxYear'] = ty.group(1) + '-' + ty.group(2)[-2:]
            note('taxYear', slip['taxYear'], line, label)


_TOTAL_FIELDS = {'gross': 'gross', 'net': 'net', 'deductions': 'deductions', 'taxablePay': 'taxable',
                 'niablePay': 'niable'}
_TOTAL_YTD = {'gross': 'gross', 'net': 'net', 'taxablePay': 'taxable', 'niablePay': 'niable'}


def parse_payslip_text(text, name=None):
    """Read text copied from a payslip (for example from a PDF). Returns a payslip
    dict, with a list of what was read and from where."""
    lines = NL_SPLIT.split(_BOM.sub('', js_string(text) if text else '', count=1))
    slip = new_slip({'source': {'kind': 'text', 'name': name or 'Pasted payslip'}})
    read, warnings = slip['read'], slip['warnings']
    has_ytd_column = any(not test(_DIGIT, l) and test(_YTD_HEAD, l) and test(_AMOUNT_HEAD, l) for l in lines)
    has_units_rate = any(test(_UNITS_HEAD, l) and test(_RATE_HEAD, l) for l in lines)

    def note(field, value, line, label):
        read.append({'field': field, 'value': value, 'line': clean(line), 'label': label})

    li = 0
    while li < len(lines):
        line = lines[li]
        if not clean(line):
            li += 1
            continue
        rng = _RANGE_RE.search(line)
        if rng and test(_PERIOD_WORDS, line) and not test(_PAID_WORDS, line):
            d1, d2 = parse_date(rng.group(1)), parse_date(rng.group(2))
            if d1 and d2 and d2 >= d1:
                slip['periodStart'], slip['periodEnd'] = d1, d2
                note('periodStart', d1, line, 'period')
                note('periodEnd', d2, line, 'period')
                li += 1
                continue
        cl = clean(line)
        if (slip['employer'] is None and li < 4 and not test(_DIGIT, line) and not find_labels(line)
                and not test(_NOT_EMPLOYER, cl) and 3 <= js_len(cl) <= 60):
            slip['employer'] = cl
            note('employer', slip['employer'], line, '')
            li += 1
            continue
        labs = find_labels(line)
        if not labs:
            pm = _LOOSE_PERIOD.search(line)
            if pm and slip['period'] is None and not test(_W1M1, pm.group(0)):
                pnum = int(pm.group(2) or pm.group(4))
                if 1 <= pnum <= 54:
                    slip['period'] = pnum
                    slip['periodWord'] = 'month' if test(_STARTS_M, pm.group(1) or pm.group(3)) else 'week'
                    note('period', pnum, line, pm.group(0))
            if slip['freq'] is None:
                fq = parse_freq(line)
                if fq and test(_FREQ_WORDS, line):
                    slip['freq'] = fq
                    note('freq', fq, line, '')
            li += 1
            continue
        # Column header row: several meta labels, no values on this line.
        meta_only = len(labs) >= 2 and all(h['lab']['group'] in ('meta', 'skip') for h in labs)
        rest = line
        for h in reversed(labs):
            rest = rest[:h['start']] + ' ' * (h['end'] - h['start']) + rest[h['end']:]
        if meta_only and not test(_DIGIT, rest) and li + 1 < len(lines):
            nxt = lines[li + 1]
            cells = split_cells(nxt)
            if len(cells) == len(labs):
                for k, h in enumerate(labs):
                    apply_meta(slip, h['lab']['field'], cells[k]['text'], nxt, h['text'], note)
                li += 2
                continue
            if len(cells) > 1 and not any(x['lab']['group'] == 'meta' for x in find_labels(nxt)):
                # More or fewer columns than labels: give each label the value that starts nearest to it.
                taken = set()
                for h in labs:
                    best, bd = -1, 1e9
                    for k, c in enumerate(cells):
                        d = abs(c['start'] - h['start'])
                        if k not in taken and d < bd:
                            bd, best = d, k
                    if best >= 0 and bd <= 12:
                        taken.add(best)
                        apply_meta(slip, h['lab']['field'], cells[best]['text'], nxt, h['text'], note)
                li += 2
                continue
        for k, h in enumerate(labs):
            _read_label(slip, line, lines, li, labs, k, h, has_ytd_column, has_units_rate, note)
        li += 1
    if not slip['payDate']:
        warnings.append('No pay date found. Add it, or the payslip cannot be placed in a tax year.')
    if not any(i['group'] == 'pay' for i in slip['items']) and slip['totals']['gross'] is None:
        warnings.append('No pay lines or gross pay found.')
    finish_slip(slip)
    return slip


def _read_label(slip, line, lines, li, labs, k, h, has_ytd_column, has_units_rate, note):
    """What one label on a line says: a detail, a total, a year-to-date figure or a pay or deduction line."""
    seg_end = labs[k + 1]['start'] if k + 1 < len(labs) else len(line)
    seg = _SEG_SPACE.sub('', _SEG_DASH.sub('', _SEG_LEAD.sub('', line[h['end']:seg_end], count=1), count=1), count=1)
    lab = h['lab']
    group = lab['group']
    if group == 'skip':
        if lab['field'] == 'niNumber':
            note('niNumber', '(ignored)', 'National Insurance number found and ignored: it is not needed and is not kept.',
                 h['text'])
        return
    if group == 'meta':
        val = clean(seg)
        if not val and li + 1 < len(lines) and not find_labels(lines[li + 1]) and len(split_cells(lines[li + 1])) == 1:
            val = clean(lines[li + 1])
        apply_meta(slip, lab['field'], val, line, h['text'], note)
        return
    nums = numbers_in(seg)
    if not nums:
        return
    if group == 'ytd':
        slip['ytd'][lab['field']] = nums[-1]['pence']
        note('ytd.' + lab['field'], slip['ytd'][lab['field']], line, h['text'])
        return
    if group == 'total':
        tv = nums[0]['pence']
        if lab['field'] in _TOTAL_FIELDS:
            slip['totals'][_TOTAL_FIELDS[lab['field']]] = tv
        if has_ytd_column and len(nums) >= 2:
            yk = _TOTAL_YTD.get(lab['field'])
            if yk and slip['ytd'].get(yk) is None:
                slip['ytd'][yk] = nums[-1]['pence']
        note(lab['field'], tv, line, h['text'])
        return
    extra = (' ' + _PAY_NOISE.sub(' ', _PAY_POUND.sub(' ', NUM_RE.sub(' ', seg)))) if group == 'pay' else ''
    item = {'group': group, 'type': lab['type'], 'label': js_trim(_WS_RUN.sub(' ', clean(h['text'] + extra))),
            'units': None, 'rate': None, 'amount': None}
    ns = list(nums)
    ytd_val = None
    if has_ytd_column and len(ns) >= 2 and (group != 'pay' or len(ns) >= 4 or not has_units_rate):
        ytd_val = ns.pop()
    if group == 'pay' and len(ns) >= 3:
        u, r, a = ns[-3]['value'], ns[-2]['value'], ns[-1]['pence']
        item['units'], item['rate'], item['amount'] = u, js_round(r * 100), a
        calc = js_round(u * r * 100)
        if abs(calc - a) > 2 and abs(calc - a) > abs(a) * 0.01:
            slip['warnings'].append('"' + clean(line) + '": ' + S(u) + ' × ' + money(js_round(r * 100)) + ' is not '
                                    + money(a) + '.')
    elif group == 'pay' and len(ns) == 2:
        x, y = ns
        if x['value'] <= 120 and y['value'] >= x['value'] and y['pence'] % 1 == 0:
            item['units'], item['amount'] = x['value'], y['pence']
            if x['value'] > 0:
                rr = js_round(y['pence'] / x['value'])
                if abs(rr * x['value'] - y['pence']) <= x['value']:
                    item['rate'] = rr
        else:
            item['amount'] = y['pence']
    else:
        item['amount'] = ns[-1]['pence']
    if lab['type'] == 'sacrifice' and item['amount'] > 0:
        item['amount'] = -item['amount']
    if ytd_val and group == 'ded':
        key = None if lab['type'] == 'other' else lab['type']
        if key and slip['ytd'].get(key) is None:
            slip['ytd'][key] = ytd_val['pence']
    if group == 'ded' and lab['type'] == 'tax' and test(_REFUND, h['text'] + ' ' + seg):
        item['amount'] = -abs(item['amount'])
    elif group == 'ded' and lab['type'] == 'tax' and test(_R_CR, NUM_RE.sub('', seg)):
        item['amount'] = -abs(item['amount'])
    elif group in ('add', 'er') or (group == 'ded' and lab['type'] != 'tax'):
        item['amount'] = abs(item['amount'])
    slip['items'].append(item)
    note(group + '.' + lab['type'], item['amount'], line, h['text'])


# Payslip spreadsheets and payroll exports
COLS = [
    ('payDate', jsre(r'^(pay(ment)?\s*date|date\s*paid|paid\s*(on|date)|process(ed)?\s*date|date|date\s*of\s*payment|pay\s*day|paid)$')),
    ('employer', jsre(r'^(employer|company|organisation|organization|business|job|workplace|employer\s*name|site)$')),
    ('period', jsre(r'^(tax\s*)?(period|week|month|wk|mth|period\s*no\.?|tax\s*period|week\s*no\.?|month\s*no\.?)$')),
    ('periodEnd', jsre(r'^(period\s*end(ing)?(\s*date)?|(week|wk)\s*end(ing)?|w\/e(\s*date)?|period\s*to)$')),
    ('periodStart', jsre(r'^(period\s*start|period\s*from|week\s*start(ing)?)$')),
    ('freq', jsre(r'^(pay\s*)?(frequency|freq|basis)$')),
    ('code', jsre(r'^(tax\s*(code|cd)|code)$')),
    ('niLetter', jsre(r'^(ni|nic)\s*(letter|category|cat|table)$')),
    ('hours', jsre(r'^(hours(\s*paid|\s*worked)?|basic\s*hours|units|hrs|qty)$')),
    ('rate', jsre(r'^(rate|hourly\s*rate|rate\s*per\s*hour|basic\s*rate|pay\s*rate)$')),
    ('basic', jsre(r'^(basic(\s*pay)?|basic\s*amount|salary|wages|hourly\s*pay)$')),
    ('overtime', jsre(r'^(overtime|o\/t|overtime\s*pay)$')),
    ('holiday', jsre(r'^(holiday(\s*pay)?|hol\s*pay|annual\s*leave)$')),
    ('premium', jsre(r'^(premium|sunday\s*premium|enhancements?|night\s*premium|unsocial)$')),
    ('bonus', jsre(r'^(bonus|commission)$')),
    ('tips', jsre(r'^(tips|tronc|service\s*charge)$')),
    ('ssp', jsre(r'^(ssp|statutory\s*sick\s*pay|sick\s*pay)$')),
    ('otherPay', jsre(r'^(other\s*pay|other\s*earnings|additions?|adjustments?)$')),
    ('sacrifice', jsre(r'^(salary\s*sacrifice|sacrifice)$')),
    ('gross', jsre(r'^(gross(\s*pay)?(\s*this\s*period)?|total\s*gross|total\s*pay|gross\s*earnings|total\s*payments|total\s*earnings)$')),
    ('taxable', jsre(r'^(taxable\s*pay|taxable\s*gross|gross\s*for\s*tax)$')),
    ('tax', jsre(r'^(tax|paye|paye\s*tax|income\s*tax|tax\s*deducted|tax\s*paid|income\s*tax\s*paid)$')),
    ('ni', jsre(r"^(ni|nic|nics|national\s*insurance|employee\s*nic?|ees?\s*nic?|nic?\s*\(?ees?\)?|ees?'?\s*nic?)$")),
    ('sl', jsre(r'^(student\s*loan|sl|student\s*loan\s*(deduction|repayment)|sl\s*deduction)$')),
    ('pgl', jsre(r'^(postgrad(uate)?\s*loan|pgl|pg\s*loan)$')),
    ('pension', jsre(r'^(pension|employee\s*pension|ee\s*pension|pension\s*\(ee\)|pension\s*contribution)$')),
    ('erPension', jsre(r'^(employer\s*pension|er\s*pension|pension\s*\(er\))$')),
    ('otherDed', jsre(r'^(other\s*deductions?|deductions?\s*other|misc(ellaneous)?\s*deductions?|staff\s*tab|uniform)$')),
    ('otherDedLabel', jsre(r'^(other\s*deduction\s*(description|label|for)|deduction\s*description|deduction\s*note)$')),
    ('expenses', jsre(r'^(expenses|mileage|reimbursements?)$')),
    ('net', jsre(r'^(nett?(\s*pay)?(\s*this\s*period)?|take\s*home(\s*pay)?|net\s*payment|amount\s*paid)$')),
    ('ytdTaxable', jsre(r'^(taxable(\s*pay)?\s*(ytd|to\s*date|td)|ytd\s*taxable(\s*pay)?|gross\s*for\s*tax\s*(ytd|to\s*date|td))$')),
    ('ytdTax', jsre(r'^(tax\s*(paid\s*)?(ytd|to\s*date|td)|ytd\s*tax|paye\s*(ytd|to\s*date|td))$')),
    ('ytdGross', jsre(r'^(gross\s*(pay\s*)?(ytd|to\s*date)|ytd\s*gross)$')),
    ('ytdNI', jsre(r'^(ni\s*(ytd|to\s*date)|ytd\s*ni|employee\s*ni\s*(ytd|to\s*date))$')),
    ('element', jsre(r'^(element|description|pay\s*element|item|component|payment\s*type|line|pay\s*item)$')),
    ('amount', jsre(r'^(amount|value|total|this\s*period)$')),
    ('note', jsre(r'^(notes?|comments?|memo)$')),
]
_UNDERSCORES = jsre(r'[_]+')
_POUND_OR_PAREN = jsre(r'[££()]')
_EMPTY_PARENS = jsre(r'\s*\(\s*\)\s*')
_TOTALS_FIRST = jsre(r'^(total|totals|sum|grand total)\b', 'i')
_TOTALS_ONLY = jsre(r'^(total|totals)$', 'i')
_BLANKISH = jsre(r'^(-|n\/a|na|none)$', 'i')
_PERIOD_DIGITS = jsre(r'(\d{1,2})')


def header_key(cell, cols):
    h = _UNDERSCORES.sub(' ', lc(cell))
    h = _POUND_OR_PAREN.sub(lambda m: m.group(0) if m.group(0) in '()' else '', h)
    h = _WS_RUN.sub(' ', js_trim(_EMPTY_PARENS.sub('', h)))
    for key, rx in cols:
        if test(rx, h):
            return key
    return None


_WIDE_PAY = [('overtime', 'Overtime'), ('holiday', 'Holiday pay'), ('premium', 'Premium'), ('bonus', 'Bonus'),
             ('tips', 'Tips and tronc'), ('ssp', 'Statutory Sick Pay'), ('otherPay', 'Other pay')]
_WIDE_DED = [('tax', 'Tax'), ('ni', 'National Insurance'), ('sl', 'Student loan'), ('pgl', 'Postgraduate loan'),
             ('pension', 'Pension')]


_DIGIT_ANY = jsre(r'\d')
_TITLE_DASH = jsre(r'\s+[-:|\u2013]\s+.*$')
_TITLE_TAIL = jsre(r'\b(my\s+)?(payslips?|pay\s*slips?|payroll|export|history|report|statement)\b.*$', 'i')


def import_payslip_csv(text, name=None, employer=None, columns=None, fallback=None):
    """Turn CSV text of payslips into payslip dicts."""
    parsed = parse_csv(text)
    rows = parsed['rows']
    problems = []
    hi = find_header(rows, lambda c: bool(header_key(c, COLS)), 2)
    chosen = columns if columns else None
    if hi < 0:
        hi = first_filled_row(rows)
        if hi < 0:
            return {'slips': [], 'problems': [{'row': 0, 'reason': 'The file is empty.'}], 'columns': []}
        if not chosen:
            return {'slips': [], 'problems': [{'row': hi + 1, 'reason': 'Could not tell which column is which. Pick what'
                                               ' each column holds under "Columns" and the file is read again.'}],
                    'columns': [{'name': clean(h), 'key': None} for h in rows[hi]], 'headerRow': hi + 1,
                    'needsMapping': True}
    header = rows[hi]
    if chosen:
        keys = [(chosen[i] if i < len(chosen) else None) or None for i in range(len(header))]
    else:
        keys = [header_key(h, COLS) for h in header]
    columns = [{'name': clean(h), 'key': keys[i]} for i, h in enumerate(header)]
    unused = [c['name'] for c in columns if not c['key'] and c['name']]
    title_guess = None
    for t in range(hi):
        filled = [c for c in (clean(x) for x in rows[t]) if c]
        if len(filled) == 1 and not test(_DIGIT_ANY, filled[0]):
            title_guess = js_trim(_TITLE_TAIL.sub('', _TITLE_DASH.sub('', filled[0], count=1), count=1)) or None
            break
    if 'payDate' not in keys:
        return {'slips': [], 'problems': [{'row': hi + 1, 'reason': 'No column holds the pay date. Pick it under'
                                           ' "Columns".'}], 'columns': columns, 'headerRow': hi + 1, 'needsMapping': True}
    long = 'element' in keys and 'amount' in keys
    slips, by_key = [], {}
    for r in range(hi + 1, len(rows)):
        row = rows[r]
        if not any(clean(c) for c in row):
            continue
        rec = {}
        for i, k in enumerate(keys):
            if k and rec.get(k) is None:
                rec[k] = row[i] if i < len(row) else None
        row_no = r + 1
        if test(_TOTALS_FIRST, clean(row[0])) or test(_TOTALS_ONLY, clean(rec.get('employer') or '')):
            problems.append({'row': row_no, 'reason': 'Totals row skipped.'})
            continue
        pd = parse_date(rec.get('payDate'))
        if not pd:
            problems.append({'row': row_no, 'reason': ('Pay date "' + clean(rec['payDate']) + '" could not be read.')
                             if rec.get('payDate') else 'No pay date.'})
            continue
        emp = clean(rec.get('employer')) or employer or title_guess or fallback or ''
        key = emp + '|' + pd
        slip = by_key.get(key) if long else None
        if not slip:
            slip = new_slip({'source': {'kind': 'csv', 'name': name or 'Spreadsheet', 'row': row_no}})
            slip['payDate'] = pd
            slip['employer'] = emp or None
            slips.append(slip)
            by_key[key] = slip
        _read_row_details(slip, rec)
        bad = []

        def mon(k):
            v = rec.get(k)
            if v is None or clean(v) == '' or test(_BLANKISH, clean(v)):
                return None
            p = parse_money(v)
            if p is None:
                bad.append(columns[keys.index(k)]['name'] + ' "' + clean(v) + '"')
            return p

        if long:
            _read_long_row(slip, rec, mon, problems, row_no)
        else:
            _read_wide_row(slip, rec, mon, bad)
        if bad:
            problems.append({'row': row_no, 'reason': 'Could not read ' + ', '.join(bad) + '; the rest of the row was used.'})
    for s in slips:
        finish_slip(s)
    if not slips and not problems:
        problems.append({'row': hi + 1, 'reason': 'The table has a header row but no payslips under it.'})
    return {'slips': slips, 'problems': problems, 'columns': columns, 'headerRow': hi + 1, 'long': long,
            'delimiter': parsed['delimiter'], 'unused': unused}


def _read_row_details(slip, rec):
    period = rec.get('period')
    if period is not None and clean(period):
        pm = _PERIOD_DIGITS.search(clean(period))
        if pm:
            slip['period'] = int(pm.group(1))
        fq0 = parse_freq(period)
        if fq0 and not slip['freq']:
            slip['freq'] = fq0
        if test(_STARTS_M, clean(period)):
            slip['periodWord'] = 'month'
    if rec.get('periodEnd'):
        slip['periodEnd'] = parse_date(rec['periodEnd']) or slip['periodEnd']
    if rec.get('periodStart'):
        slip['periodStart'] = parse_date(rec['periodStart']) or slip['periodStart']
    if rec.get('freq'):
        slip['freq'] = parse_freq(rec['freq']) or slip['freq']
    if rec.get('code') and clean(rec['code']):
        slip['code'] = clean(rec['code']).upper()
    if rec.get('niLetter') and clean(rec['niLetter']):
        nl = clean(rec['niLetter']).upper()[:1]
        if nl in NI_LETTERS:
            slip['niLetter'] = nl
    if rec.get('note'):
        slip['note'] = clean(rec['note'])


def _read_long_row(slip, rec, mon, problems, row_no):
    el = clean(rec.get('element'))
    amt = mon('amount')
    if not el or amt is None:
        return
    labs = find_labels(el)
    lab = labs[0]['lab'] if labs else None
    hrs = parse_number(rec.get('hours'))
    rt = parse_money(rec['rate']) if rec.get('rate') is not None and clean(rec['rate']) else None
    if lab and lab['group'] in ('pay', 'ded', 'add', 'er'):
        if lab['group'] == 'pay':
            amount = -abs(amt) if lab['type'] == 'sacrifice' else amt
        elif lab['type'] == 'tax':
            amount = -abs(amt) if test(_REFUND, el) else amt
        else:
            amount = abs(amt)
        slip['items'].append({'group': lab['group'], 'type': lab['type'], 'label': el, 'units': hrs, 'rate': rt,
                              'amount': amount})
    elif lab and lab['group'] == 'total':
        if lab['field'] == 'gross':
            slip['totals']['gross'] = amt
        elif lab['field'] == 'net':
            slip['totals']['net'] = amt
        elif lab['field'] == 'taxablePay':
            slip['totals']['taxable'] = amt
    elif lab and lab['group'] == 'ytd':
        slip['ytd'][lab['field']] = amt
    else:
        problems.append({'row': row_no, 'reason': 'Line "' + el + '" not recognised; counted as other pay if positive.'
                                                  ' Check it.'})
        slip['items'].append({'group': 'pay' if amt >= 0 else 'ded', 'type': 'other', 'label': el, 'units': None,
                              'rate': None, 'amount': abs(amt)})


def _read_wide_row(slip, rec, mon, bad):
    hours = parse_number(rec['hours']) if rec.get('hours') is not None and clean(rec['hours']) else None
    rate = parse_money(rec['rate']) if rec.get('rate') is not None and clean(rec['rate']) else None
    basic = mon('basic')
    if basic is None and hours is not None and rate is not None:
        basic = js_round(hours * rate)
    if basic is not None:
        slip['items'].append({'group': 'pay', 'type': 'basic', 'label': 'Basic pay', 'units': hours, 'rate': rate,
                              'amount': basic})
    for key, label in _WIDE_PAY:
        v = mon(key)
        if v is not None and v != 0:
            slip['items'].append({'group': 'pay', 'type': 'other' if key == 'otherPay' else key, 'label': label,
                                  'units': None, 'rate': None, 'amount': v})
    sac = mon('sacrifice')
    if sac:
        slip['items'].append({'group': 'pay', 'type': 'sacrifice', 'label': 'Salary sacrifice', 'units': None,
                              'rate': None, 'amount': -abs(sac)})
    for key, label in _WIDE_DED:
        v = mon(key)
        if v is not None:
            slip['items'].append({'group': 'ded', 'type': key, 'label': label, 'units': None, 'rate': None,
                                  'amount': v if key == 'tax' else abs(v)})
    od = mon('otherDed')
    if od:
        slip['items'].append({'group': 'ded', 'type': 'other', 'label': clean(rec.get('otherDedLabel')) or 'Other deduction',
                              'units': None, 'rate': None, 'amount': abs(od)})
    ex = mon('expenses')
    if ex:
        slip['items'].append({'group': 'add', 'type': 'expenses', 'label': 'Expenses', 'units': None, 'rate': None,
                              'amount': abs(ex)})
    erp = mon('erPension')
    if erp:
        slip['items'].append({'group': 'er', 'type': 'erPension', 'label': 'Employer pension', 'units': None,
                              'rate': None, 'amount': abs(erp)})
    for key, target, field in (('gross', 'totals', 'gross'), ('taxable', 'totals', 'taxable'), ('net', 'totals', 'net'),
                               ('ytdTaxable', 'ytd', 'taxable'), ('ytdTax', 'ytd', 'tax'), ('ytdGross', 'ytd', 'gross'),
                               ('ytdNI', 'ytd', 'ni')):
        v = mon(key)
        if v is not None:
            slip[target][field] = v
    if not any(i['group'] == 'pay' for i in slip['items']) and slip['totals']['gross'] is None:
        bad.append('no pay or gross figure')
