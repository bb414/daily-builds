"""Names: folding for comparison, nicknames, kin words, Jaro-Winkler,
recasing and splitting a whole name into its parts."""

import unicodedata

from .jsc import exec_, jlen, sub, test, trim

FOLD_MAP = {'\u0142': 'l', '\u0141': 'L', '\u00f8': 'o', '\u00d8': 'O', '\u0111': 'd', '\u0110': 'D', '\u00df': 'ss', '\u00e6': 'ae',
            '\u00c6': 'AE', '\u0153': 'oe', '\u0152': 'OE', '\u0131': 'i', '\u00fe': 'th', '\u00de': 'Th', '\u00f0': 'd', '\u00d0': 'D'}
_FOLD_TABLE = {ord(k): v for k, v in FOLD_MAP.items()}
_COMBINING = {c: None for c in range(0x300, 0x370)}


def fold(s):
    s = str(s or '').translate(_FOLD_TABLE)
    s = unicodedata.normalize('NFD', s).translate(_COMBINING)
    return s.lower()


def tokens(s):
    return [t for t in trim(sub(r'[^a-z0-9]+', ' ', fold(s), 'g')).split(' ') if t]


NICK_GROUPS = [
    'alexander alex alec sandy xander', 'alexandra alex lexi sandra', 'alan al', 'albert al bert', 'alistair ali al',
    'andrew andy drew', 'anthony tony ant', 'benjamin ben benji benny', 'william will bill billy willy liam wills',
    'robert rob bob bobby robbie bert', 'charles charlie chas chuck', 'christopher chris kit topher', 'daniel dan danny',
    'david dave davey', 'edward ed eddie ted ned', 'frederick fred freddie freddy', 'henry harry hal hank', 'james jim jimmy jamie jamesy',
    'jonathan jon jonny jonno johnny', 'john jack johnny jon', 'joseph joe joey', 'joshua josh', 'kenneth ken kenny', 'kevin kev',
    'lawrence larry laurie', 'matthew matt matty', 'michael mike mick mickey mikey', 'nicholas nick nicky', 'patrick pat paddy',
    'peter pete', 'philip phil pip', 'raymond ray', 'richard rich rick ricky richie dick', 'ronald ron ronnie', 'samuel sam sammy',
    'stephen steve stevie', 'steven steve stevie', 'stuart stu', 'thomas tom tommy', 'timothy tim timmy', 'victor vic', 'zachary zach zak',
    'oliver ollie olly', 'theodore theo', 'archibald archie', 'alfred alfie alf', 'jacob jake', 'nathan nate', 'nathaniel nate nat',
    'gregory greg', 'jeffrey jeff', 'gerald gerry', 'leonard leo len lenny', 'callum cal', 'cameron cam', 'dominic dom', 'gareth gaz',
    'abigail abby abi', 'rebecca becky becca bex', 'elizabeth liz lizzie libby eliza beth betty bess', 'catherine cathy kate katie kat cath',
    'katherine kathy kate katie kat', 'kathryn kathy kate katie', 'christine chrissy', 'christina chrissy tina', 'deborah debbie deb',
    'eleanor ellie nell nora', 'ellen ellie nell', 'emily em emmy', 'emma em emmy', 'frances fran', 'francesca fran frankie', 'gabrielle gabby',
    'jennifer jen jenny', 'jessica jess jessie', 'joanna jo', 'joanne jo', 'josephine jo josie', 'margaret maggie meg peggy', 'amanda mandy',
    'nicola nicky nikki', 'nicole nicky nikki', 'pamela pam', 'samantha sam sammie', 'susan sue suzy', 'suzanne sue suzy', 'natasha tash tasha',
    'natalie nat', 'victoria vicky vic tori', 'melanie mel', 'melissa mel', 'olivia liv livvy', 'isabella izzy bella', 'isabel izzy bella',
    'rosemary rosie', 'rose rosie', 'matilda tilly', 'harriet hattie', 'florence flo', 'evelyn evie', 'amelia millie', 'imogen immy', 'charlotte lottie charlie',
    'jan honza', 'josef pepa pepik', 'jiri jirka', 'jakub kuba', 'petr peta petrik', 'petra peta', 'antonin tonda', 'frantisek franta',
    'zuzana zuzka', 'michal misa', 'michaela misa', 'veronika verca', 'katerina katka kata', 'barbora bara', 'ondrej ondra', 'vaclav vasek',
    'stanislav standa', 'miroslav mira mirek', 'tomas tom tomik', 'lukas luky',
]
NICK = {}
for _gi, _g in enumerate(NICK_GROUPS):
    for _n in _g.split(' '):
        NICK.setdefault(_n, []).append(_gi)


def same_first_name(a, b):
    if not a or not b:
        return False
    if a == b:
        return True
    ga = NICK.get(a)
    gb = NICK.get(b)
    if not ga or not gb:
        return False
    return any(g in gb for g in ga)


KIN = ' mum mom mummy mommy mother mam mammy ma dad daddy father pa papa pops nan nana nanna nanny gran granny grandma grandmother grandad granddad grandpa grandfather wife husband hubby wifey bro brother sis sister son daughter auntie aunty aunt uncle home babicka babi deda dedecek mama mamka maminka tata tatka tatinek nonna nonno oma opa amma appa abba ammi abbu baba '
KIN_EXTRA = ' mobile mob work home phone new old landline uk cz sk cell '


def kin_word(display):
    t = tokens(display)
    while len(t) > 1 and (' ' + t[-1] + ' ') in KIN_EXTRA:
        t.pop()
    if len(t) == 2 and t[0] == 'my':
        t.pop(0)
    return t[0] if len(t) == 1 and (' ' + t[0] + ' ') in KIN else ''


def jaro_winkler(a, b):
    if a == b:
        return 1
    la = len(a)
    lb = len(b)
    if not la or not lb:
        return 0
    rng = max(0, max(la, lb) // 2 - 1)
    ma = [False] * la
    mb = [False] * lb
    m = 0
    for i in range(la):
        lo = max(0, i - rng)
        hi = min(lb - 1, i + rng)
        for j in range(lo, hi + 1):
            if not mb[j] and a[i] == b[j]:
                ma[i] = mb[j] = True
                m += 1
                break
    if not m:
        return 0
    t = 0
    k = 0
    for i in range(la):
        if ma[i]:
            while not mb[k]:
                k += 1
            if a[i] != b[k]:
                t += 1
            k += 1
    jaro = (m / la + m / lb + (m - t / 2) / m) / 3
    p = 0
    while p < 4 and p < la and p < lb and a[p] == b[p]:
        p += 1
    return jaro + p * 0.1 * (1 - jaro)


PARTICLES = ' van von de der den da di du la le del della dos das bin binti al el ter ten st '
PREFIXES = ' mr mrs ms miss mx dr prof sir dame rev revd fr '
SUFFIXES = ' jr jnr sr snr ii iii iv phd md mbe obe cbe qc kc '
MAC_NAMES = ' macleod macdonald mackenzie mackintosh macintosh macmillan macarthur macaulay macgregor mackay maclean macneil macfarlane macpherson macrae macaskill macbeth macdougall maclennan '


def cap_word(w):
    if not w:
        return w
    if ord(w[0]) > 0xffff:
        # JavaScript upper-cases only the first half of the pair, which changes nothing.
        return w
    return w[0].upper() + w[1:]


def title_word(w, first):
    def one(part):
        low = part.lower()
        if not low:
            return part
        if not first and (' ' + low + ' ') in PARTICLES:
            return low
        if test(r'^(ii|iii|iv)$', low):
            return low.upper()
        if jlen(low) <= 2 and not test('[aeiouy\u00e1\u00e9\u00ed\u00f3\u00fa\u016f\u00fd]', low):
            return low.upper()
        if test(r'^mc.', low):
            return 'Mc' + cap_word(low[2:])
        if (' ' + low + ' ') in MAC_NAMES:
            return 'Mac' + cap_word(low[3:])
        ap = exec_("^([od])['\u2019](.+)$", low)
        if ap:
            return cap_word(ap.group(1)) + "'" + cap_word(ap.group(2))
        return cap_word(low)
    return '-'.join(one(part) for part in w.split('-'))


def needs_recase(s):
    letters = sub('[^A-Za-z\u00c0-\u024f]', '', str(s or ''), 'g')
    return jlen(letters) > 1 and (s == s.upper() or s == s.lower())


def recase(s):
    return ' '.join(title_word(w, i == 0) for i, w in enumerate(str(s).split(' ')))


def split_name(full):
    """"Hartley, Robert" / "Dr Robert J. Hartley" / "Ludwig van Beethoven"."""
    s = trim(sub(r'\s+', ' ', str(full or ''), 'g'))
    r = {'prefix': '', 'given': '', 'middle': '', 'family': '', 'suffix': ''}
    if not s:
        return r
    m = exec_(r'^([^,]+),\s*([^,]+)$', s)
    if m and (' ' + m.group(2).lower().replace('.', '') + ' ') not in SUFFIXES:
        rest = split_name(m.group(2))
        r['prefix'] = rest['prefix']
        r['given'] = rest['given']
        r['middle'] = ' '.join(x for x in [rest['middle'], rest['family']] if x)
        r['family'] = trim(m.group(1))
        r['suffix'] = rest['suffix']
        r['flipped'] = True
        return r
    parts = s.split(' ')
    while len(parts) > 1 and (' ' + parts[0].lower().replace('.', '') + ' ') in PREFIXES:
        r['prefix'] = (r['prefix'] + ' ' if r['prefix'] else '') + parts.pop(0)
    while len(parts) > 1 and (' ' + sub(r'[.,]', '', parts[-1].lower(), 'g') + ' ') in SUFFIXES:
        r['suffix'] = sub(r',$', '', parts.pop()) + (' ' + r['suffix'] if r['suffix'] else '')
    if r['suffix']:
        parts[-1] = sub(r',$', '', parts[-1])
    if len(parts) == 1:
        r['given'] = parts[0]
        return r
    at = -1
    for i in range(1, len(parts) - 1):
        if (' ' + parts[i].lower() + ' ') in PARTICLES:
            at = i
            break
    if at < 0:
        at = len(parts) - 1
    r['given'] = parts[0]
    r['middle'] = ' '.join(parts[1:at])
    r['family'] = ' '.join(parts[at:])
    return r


def display_name(n):
    return ' '.join(x for x in [n.get('given'), n.get('middle'), n.get('family')] if x) + (' ' + n['suffix'] if n.get('suffix') else '')

