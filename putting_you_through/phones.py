"""Phone numbers: reading them as written, by country, and writing them out."""

from .jsc import exec_, js_re, split, sub, test, trim

# Country calling codes are prefix-free: 1 and 7 stand alone, these are the
# two-digit ones, and everything else is three digits long.
TWO_DIGIT_CC = ' 20 27 30 31 32 33 34 36 39 40 41 43 44 45 46 47 48 49 51 52 53 54 55 56 57 58 60 61 62 63 64 65 66 81 82 84 86 90 91 92 93 94 95 98 '


def split_calling_code(d):
    if d[:1] == '1' or d[:1] == '7':
        return d[:1]
    if (' ' + d[:2] + ' ') in TWO_DIGIT_CC:
        return d[:2]
    return d[:3]


def _r(src):
    return js_re(src) if src else None


def _country(id_, cc, name, trunk, length, valid=None, mobile=None, nongeo=None, fmt=()):
    return {'id': id_, 'cc': cc, 'name': name, 'trunk': trunk, 'len': length, 'valid': _r(valid), 'mobile': _r(mobile),
            'nongeo': _r(nongeo), 'fmt': [(js_re(p), sizes) for p, sizes in fmt]}


# What the model knows about each country's numbers: the calling code, the
# prefix dialled at home (trunk), how long the number after the code is, which
# ones are mobiles, and how the digits are grouped when written out.
COUNTRIES = [
    _country('GB', '44', 'United Kingdom', '0', [9, 10], valid=r'^(1\d{8,9}|[23789]\d{9}|5[56]\d{8}|800\d{6})$', mobile=r'^7([1-57-9]\d{8}|624\d{6})$', nongeo=r'^([389]|7[06])',
             fmt=[(r'^2', [2, 4, 4]), (r'^1(1\d|\d1)', [3, 3, 4]), (r'^1', [4, 0]), (r'^7', [4, 6]), (r'^[389]', [3, 3, 4])]),
    _country('IE', '353', 'Ireland', '0', [7, 9], mobile=r'^8[35-9]\d{7}$', fmt=[(r'^8', [2, 3, 4]), (r'^1', [1, 3, 0]), (r'.', [2, 3, 0])]),
    _country('US', '1', 'United States or Canada', '1', [10, 10], valid=r'^[2-9]\d{2}[2-9]\d{6}$', fmt=[(r'.', [3, 3, 4])]),
    _country('SG', '65', 'Singapore', '', [8, 8], valid=r'^[3689]\d{7}$', mobile=r'^[89]', fmt=[(r'.', [4, 4])]),
    _country('HK', '852', 'Hong Kong', '', [8, 8], mobile=r'^[5-79]', fmt=[(r'.', [4, 4])]),
    _country('CZ', '420', 'Czechia', '', [9, 9], mobile=r'^(60[1-8]|7[2-9])', fmt=[(r'.', [3, 3, 3])]),
    _country('SK', '421', 'Slovakia', '0', [9, 9], mobile=r'^9', fmt=[(r'^9', [3, 3, 3]), (r'^2', [1, 4, 4]), (r'.', [2, 3, 4])]),
    _country('PL', '48', 'Poland', '', [9, 9], mobile=r'^(45|5[0137]|6[069]|7[2389]|88)', fmt=[(r'.', [3, 3, 3])]),
    _country('DE', '49', 'Germany', '0', [6, 11], mobile=r'^1[5-7]\d{8,9}$', fmt=[(r'^1[5-7]', [3, 0]), (r'^(30|40|69|89)', [2, 0]), (r'.', [4, 0])]),
    _country('FR', '33', 'France', '0', [9, 9], mobile=r'^[67]', fmt=[(r'.', [1, 2, 2, 2, 2])]),
    _country('ES', '34', 'Spain', '', [9, 9], mobile=r'^[67]', fmt=[(r'^[67]', [3, 2, 2, 2]), (r'.', [3, 3, 3])]),
    _country('IT', '39', 'Italy', '', [6, 11], mobile=r'^3\d{8,9}$', fmt=[(r'^3', [3, 3, 0]), (r'^0[26]', [2, 0]), (r'.', [3, 0])]),
    _country('NL', '31', 'Netherlands', '0', [9, 9], mobile=r'^6', fmt=[(r'^6', [1, 8]), (r'.', [2, 3, 4])]),
    _country('BE', '32', 'Belgium', '0', [8, 9], mobile=r'^4\d{8}$', fmt=[(r'^4', [3, 2, 2, 2]), (r'.', [1, 3, 2, 2])]),
    _country('CH', '41', 'Switzerland', '0', [9, 9], mobile=r'^7[5-9]', fmt=[(r'.', [2, 3, 2, 2])]),
    _country('AT', '43', 'Austria', '0', [4, 13], mobile=r'^6[5-9]', fmt=[(r'.', [3, 0])]),
    _country('PT', '351', 'Portugal', '', [9, 9], mobile=r'^9', fmt=[(r'.', [3, 3, 3])]),
    _country('SE', '46', 'Sweden', '0', [7, 9], mobile=r'^7[02369]', fmt=[(r'.', [2, 3, 2, 2])]),
    _country('NO', '47', 'Norway', '', [8, 8], mobile=r'^[49]', fmt=[(r'.', [3, 2, 3])]),
    _country('DK', '45', 'Denmark', '', [8, 8], fmt=[(r'.', [2, 2, 2, 2])]),
    _country('GR', '30', 'Greece', '', [10, 10], mobile=r'^69', fmt=[(r'.', [3, 3, 4])]),
    _country('RO', '40', 'Romania', '0', [9, 9], mobile=r'^7', fmt=[(r'.', [3, 3, 3])]),
    _country('TR', '90', 'Turkey', '0', [10, 10], mobile=r'^5', fmt=[(r'.', [3, 3, 4])]),
    _country('RU', '7', 'Russia or Kazakhstan', '8', [10, 10], mobile=r'^9', fmt=[(r'.', [3, 3, 2, 2])]),
    _country('NG', '234', 'Nigeria', '0', [8, 10], mobile=r'^[789][01]\d{8}$', fmt=[(r'.', [3, 3, 4])]),
    _country('GH', '233', 'Ghana', '0', [9, 9], mobile=r'^[25]', fmt=[(r'.', [2, 3, 4])]),
    _country('KE', '254', 'Kenya', '0', [9, 9], mobile=r'^[17]', fmt=[(r'.', [3, 6])]),
    _country('ZA', '27', 'South Africa', '0', [9, 9], mobile=r'^[6-8]', fmt=[(r'.', [2, 3, 4])]),
    _country('IN', '91', 'India', '0', [10, 10], mobile=r'^[6-9]', fmt=[(r'.', [5, 5])]),
    _country('PK', '92', 'Pakistan', '0', [9, 10], mobile=r'^3\d{9}$', fmt=[(r'.', [3, 7])]),
    _country('CN', '86', 'China', '0', [9, 11], mobile=r'^1[3-9]\d{9}$', fmt=[(r'^1', [3, 4, 4]), (r'.', [2, 0])]),
    _country('MY', '60', 'Malaysia', '0', [8, 10], mobile=r'^1', fmt=[(r'^1\d{9}$', [2, 4, 4]), (r'.', [2, 3, 0])]),
    _country('AU', '61', 'Australia', '0', [9, 9], mobile=r'^4', fmt=[(r'^4', [3, 3, 3]), (r'.', [1, 4, 4])]),
    _country('NZ', '64', 'New Zealand', '0', [8, 10], mobile=r'^2', fmt=[(r'.', [2, 3, 0])]),
    _country('AE', '971', 'United Arab Emirates', '0', [8, 9], mobile=r'^5', fmt=[(r'.', [2, 3, 4])]),
    _country('JP', '81', 'Japan', '0', [9, 10], mobile=r'^[789]0', fmt=[(r'.', [2, 4, 4])]),
    _country('KR', '82', 'South Korea', '0', [9, 10], mobile=r'^1', fmt=[(r'.', [2, 4, 4])]),
]
BY_ID = {}
BY_CC = {}
for _c in COUNTRIES:
    BY_ID[_c['id']] = _c
    BY_CC.setdefault(_c['cc'], _c)


def group(nsn, sizes):
    out = []
    p = 0
    i = 0
    while i < len(sizes) and p < len(nsn):
        if sizes[i] == 0:
            out.append(nsn[p:])
            p = len(nsn)
            break
        out.append(nsn[p:p + sizes[i]])
        p += sizes[i]
        i += 1
    if p < len(nsn):
        out.append(nsn[p:])
    return out


def groups_for(country, nsn):
    if not country:
        g = [nsn[i:i + 3] for i in range(0, len(nsn), 3)]
        if len(g) > 1 and len(g[-1]) == 1:
            last = g.pop()
            g[-1] += last
        return g
    for rx, sizes in country['fmt']:
        if rx.search(nsn):
            return group(nsn, sizes)
    return [nsn]


EXT_RE = r'^(.*?\d.*?)[\s,]*(?:ext\.?|extn\.?|extension|x|#)\s*(\d{1,6})\s*$'


def _digits(s):
    return sub(r'\D', '', s, 'g')


def fits(country, nsn):
    if len(nsn) < country['len'][0] or len(nsn) > country['len'][1]:
        return False
    if country['valid'] and not country['valid'].search(nsn):
        return False
    if country['mobile'] and nsn[:1] == '0' and country['trunk'] == '0':
        return False
    if country['id'] == 'GB' and nsn[:1] == '7' and len(nsn) != 10:
        return False
    return True


def parse_phone(raw, def_country=None):
    """Reads one phone number as written. def_country is where a number written
    without a country code is taken to be (the file's setting, usually GB)."""
    res = {'raw': trim(sub(r'\s+', ' ', '' if raw is None else str(raw), 'g')), 'e164': '', 'cc': '', 'country': '', 'nsn': '',
           'ext': '', 'type': 'unknown', 'status': 'invalid', 'fixes': []}
    s = res['raw']
    if not s:
        res['status'] = 'empty'
        return res
    s = sub(r'^tel:', '', s, 'i')
    s = sub(r'^(?:phone|tel|mob|mobile|cell|home|work|other|main|fax|pager|car)\b\.?\s*:?\s*(?=[+(0-9])', '', s, 'i')
    sci = exec_(r'^(\d)[.,](\d+)E\+?(\d+)$', sub(r'\s', '', s, 'g'), 'i')
    if sci:
        mant = sci.group(1) + sci.group(2)
        exp = int(sci.group(3))
        if len(mant) == exp + 1:
            s = mant
            res['fixes'].append('sci')
        else:
            res['status'] = 'lost'
            return res
    em = exec_(EXT_RE, s, 'i')
    if em and len(_digits(em.group(1))) >= 6:
        s = em.group(1)
        res['ext'] = em.group(2)
    if test(r'[A-Za-z]', s):
        res['status'] = 'words'
        return res
    plus = test(r'^\s*\+', s)
    if plus or test(r'^\s*00', s):
        s = sub(r'\(0\)', '', s)
    d = _digits(s)
    df = BY_ID.get(def_country) or BY_ID['GB']
    if not plus and d[:2] == '00':
        plus = True
        d = d[2:]
        res['fixes'].append('00')
    elif not plus and df['id'] == 'US' and d[:3] == '011':
        plus = True
        d = d[3:]
        res['fixes'].append('00')
    if len(d) < 3:
        res['status'] = 'invalid'
        return res
    if not plus and len(d) <= 6:
        res['status'] = 'short'
        res['type'] = 'short'
        return res
    if plus:
        cc = split_calling_code(d)
        nsn = d[len(cc):]
        country = BY_CC.get(cc)
        if (country and country['trunk'] and nsn.startswith(country['trunk'])
                and len(nsn) - len(country['trunk']) >= country['len'][0] and not fits(country, nsn)):
            nsn = nsn[len(country['trunk']):]
            res['fixes'].append('trunk')
    else:
        country = df
        cc = df['cc']
        trunk = df['trunk']
        if trunk and d.startswith(trunk) and fits(df, d[len(trunk):]):
            nsn = d[len(trunk):]
        elif d.startswith(df['cc']) and fits(df, d[len(df['cc']):]) and not (trunk and fits(df, d)):
            nsn = d[len(df['cc']):]
            res['fixes'].append('plus')
        elif trunk == '0' and d[:1] != '0' and fits(df, d) and (df['valid'] or (df['mobile'] and df['mobile'].search(d))):
            nsn = d
            res['fixes'].append('zero')
        else:
            nsn = d[len(trunk):] if trunk and d.startswith(trunk) else d
    res['cc'] = cc
    res['nsn'] = nsn
    if country:
        res['country'] = country['id']
        if not fits(country, nsn):
            res['status'] = 'invalid'
            return res
        if country['mobile']:
            if country['mobile'].search(nsn):
                res['type'] = 'mobile'
            elif country['nongeo'] and country['nongeo'].search(nsn):
                res['type'] = 'other'
            else:
                res['type'] = 'landline'
        else:
            res['type'] = 'phone'
    else:
        if len(nsn) < 4 or len(nsn) + len(cc) > 15:
            res['status'] = 'invalid'
            return res
        res['type'] = 'phone'
    res['e164'] = '+' + cc + nsn
    res['status'] = 'ok'
    return res


def format_phone(p, style=None, home=None):
    """style: 'international' (+44 7700 900461), 'e164' (+447700900461) or
    'national' (07700 900461 for numbers from the home country)."""
    if not p.get('e164'):
        return p.get('raw')
    country = BY_ID.get(p.get('country'))
    ext = ' ext. ' + p['ext'] if p.get('ext') else ''
    if style == 'e164':
        return p['e164'] + (';ext=' + p['ext'] if p.get('ext') else '')
    g = groups_for(country, p['nsn'])
    if style == 'national' and country and p['country'] == (home or 'GB'):
        if country['id'] == 'US':
            return '(' + p['nsn'][0:3] + ') ' + p['nsn'][3:6] + '-' + p['nsn'][6:] + ext
        first = (country['trunk'] or '') + g[0]
        return ' '.join([first] + g[1:]) + ext
    return '+' + p['cc'] + ' ' + ' '.join(g) + ext


PHONE_WHY = {
    'zero': 'the 0 at the start had gone (spreadsheets drop it)',
    'plus': 'the + was missing',
    'trunk': 'a 0 after the country code is not dialled from abroad',
    '00': 'written with 00 instead of +',
    'sci': 'Excel had written it as a power of ten',
}


def split_phones(raw):
    """Several numbers in one box ("07700 900123 / 01632 960456")."""
    s = trim(str(raw or ''))
    if not s:
        return []
    parts = [x for x in split(r'\s*(?:\/|;|,|\bor\b|&|\n|\|)\s*', s, 'i') if x]
    if len(parts) > 1 and all(len(_digits(x)) >= 7 for x in parts):
        return parts
    return [s]
