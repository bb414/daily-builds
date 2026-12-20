"""Reading contact files: vCard, Thunderbird LDIF, tables (CSV, TSV, .xlsx;
Google, Outlook or any spreadsheet), pasted lists and zips of these.

Every reader returns raw contacts as dicts with the same keys as the browser
model's (n, fn, nick, org, dept, title, phones, emails, addrs, urls, bday, ...).
"""

from . import textio
from .dates import pad2
from .jsc import exec_, jlen, jslice, js_re, match_all, parse_int, split, sub, test, trim
from .names import PREFIXES, display_name, fold
from .phones import split_phones
from .textio import ModelError


def blank_contact():
    return {
        'n': {'prefix': '', 'given': '', 'middle': '', 'family': '', 'suffix': ''}, 'fn': '', 'nick': [], 'org': '', 'dept': '', 'title': '',
        'phones': [], 'emails': [], 'addrs': [], 'urls': [], 'bday': '', 'bdayOmit': '', 'anniv': '', 'annivOmit': '', 'note': '', 'cats': [],
        'photo': None, 'phonetic': {'given': '', 'family': ''}, 'extras': [], 'company': False, 'src': None,
    }


def add_unique(lst, v):
    v = trim(str(v or ''))
    if v and v not in lst:
        lst.append(v)


def add_note(c, text):
    text = trim(str(text or ''))
    if text:
        c['note'] = c['note'] + '\n' + text if c['note'] else text


def _issue(level, where, msg):
    return {'level': level, 'where': where, 'msg': msg}


# ----------------------------------------------------------------- vCard

def index_unquoted(s, ch):
    q = False
    for i, c in enumerate(s):
        if c == '"':
            q = not q
        elif c == ch and not q:
            return i
    return -1


def split_unquoted(s, sep):
    out = []
    cur = []
    q = False
    for c in s:
        if c == '"':
            q = not q
            cur.append(c)
        elif c == sep and not q:
            out.append(''.join(cur))
            cur = []
        else:
            cur.append(c)
    out.append(''.join(cur))
    return out


def split_escaped(s, sep):
    out = []
    cur = []
    i = 0
    n = len(s)
    while i < n:
        c = s[i]
        if c == '\\' and i + 1 < n:
            cur.append(c + s[i + 1])
            i += 1
        elif c == sep:
            out.append(''.join(cur))
            cur = []
        else:
            cur.append(c)
        i += 1
    out.append(''.join(cur))
    return out


def unescape_v(s):
    return sub(r'\\(.)', lambda m: '\n' if m.group(1) in ('n', 'N') else m.group(1), str(s), 'g')


def clean(s):
    return trim(sub('[\\u0000-\\u0008\\u000b\\u000c\\u000e-\\u001f\\u007f]', '', unescape_v(s), 'g'))


def parse_prop(line):
    ci = index_unquoted(line, ':')
    if ci < 1:
        return None
    head = line[:ci]
    parts = split_unquoted(head, ';')
    name = trim(parts[0])
    group = ''
    if not test(r'^[A-Za-z0-9.\-_]+$', name):
        return None
    dot = name.rfind('.')
    if dot >= 0:
        group = name[:dot]
        name = name[dot + 1:]
    params = {'types': [], 'raw': ';'.join(parts[1:])}
    for p in parts[1:]:
        p = trim(p)
        if not p:
            continue
        eq = p.find('=')
        if eq < 0:
            up = p.upper()
            if test(r'^(QUOTED-PRINTABLE|BASE64|B|8BIT|7BIT)$', up):
                params['ENCODING'] = up
            else:
                params['types'].append(p.lower())
            continue
        k = trim(p[:eq]).upper()
        v = sub(r'^"|"$', '', trim(p[eq + 1:]), 'g')
        if k == 'TYPE':
            for t in v.split(','):
                if trim(t):
                    params['types'].append(trim(t).lower())
        elif k == 'PREF':
            params['types'].append('pref')
        elif k == 'ENCODING':
            params[k] = v.upper()
        else:
            params[k] = v
    return {'group': group.lower(), 'name': name.upper(), 'params': params, 'value': line[ci + 1:]}


def prop_text(p):
    if (p['params'].get('ENCODING') or '') == 'QUOTED-PRINTABLE':
        return textio.bytes_to_text(textio.qp_decode_bytes(p['value']), p['params'].get('CHARSET') or 'utf-8')
    return p['value']


def apple_label(lab):
    m = exec_(r'^_\$!<(.+)>!\$_$', lab or '')
    return m.group(1).lower() if m else None


def custom_label(lab):
    return lab if lab and not apple_label(lab) else ''


def tel_type(types, lab):
    a = apple_label(lab)
    if a:
        if a in ('mobile', 'iphone'):
            return 'mobile'
        if 'fax' in a:
            return 'fax'
        if a in ('home', 'work', 'main', 'pager', 'other'):
            return a
    t = ' ' + ' '.join(types) + ' '
    if test(r' (cell|mobile|iphone|cellular) ', t):
        return 'mobile'
    for word in ('fax', 'pager', 'home', 'work', 'main', 'other'):
        if ' ' + word + ' ' in t:
            return word
    return ''


def place_type(types, lab):
    a = apple_label(lab)
    if a in ('home', 'work', 'other'):
        return a
    t = ' ' + ' '.join(types) + ' '
    if ' home ' in t:
        return 'home'
    if ' work ' in t:
        return 'work'
    return 'other' if lab else ''


def sniff_image(b):
    if len(b) > 3 and b[0] == 0xff and b[1] == 0xd8:
        return 'image/jpeg'
    if len(b) > 8 and b[0] == 0x89 and b[1] == 0x50 and b[2] == 0x4e and b[3] == 0x47:
        return 'image/png'
    if len(b) > 6 and b[0] == 0x47 and b[1] == 0x49 and b[2] == 0x46:
        return 'image/gif'
    return ''


def read_photo(p, c, issues, where):
    v = trim(p['value'])
    data = None
    m = exec_(r'^data:([^;,]+)?(;base64)?,(.*)$', v, 'i')
    if m:
        data = textio.b64_decode(m.group(3)) if m.group(2) else None
    elif test(r'^https?:', v, 'i'):
        issues.append(_issue('info', where, 'a photo kept as a web link was left out'))
        return
    else:
        data = textio.b64_decode(v)
    mime = sniff_image(data) if data else ''
    if not mime:
        issues.append(_issue('warn', where, 'its photo could not be read, so the contact was kept without it'))
        return
    c['photo'] = {'mime': mime, 'b64': textio.b64_encode(data), 'size': len(data)}


SKIP_PROPS = ' VERSION BEGIN END X-ABLABEL X-ABADR PRODID REV LABEL SORT-STRING X-ABUID SOURCE NAME MAILER CLASS X-ABSHOWAS X-IMAGETYPE X-IMAGEHASH X-SHAREDPHOTODISPLAYPREF X-ACCOUNT '


def parse_vcards(text, file_name):
    raw = sub(r'\r\n?', '\n', text, 'g').split('\n')
    logical = []
    i = 0
    while i < len(raw):
        line = raw[i]
        if line[:1] in (' ', '\t') and line and logical and trim(line):
            logical[-1]['text'] += line[1:]
            i += 1
            continue
        entry = {'text': line, 'line': i + 1}
        colon = index_unquoted(line, ':')
        if colon > 0 and test(r'QUOTED-PRINTABLE', line[:colon], 'i'):
            while entry['text'].endswith('=') and i + 1 < len(raw) and not test(r'^(BEGIN|END):VCARD', raw[i + 1], 'i'):
                i += 1
                entry['text'] = entry['text'][:-1] + sub(r'^[ \t]', '', raw[i])
        logical.append(entry)
        i += 1

    cards = []
    issues = []
    cur = None
    last_prop = None
    unreadable = []
    versions = {}
    for L in logical:
        t = sub(r'^\ufeff', '', L['text'])
        if not trim(t):
            continue
        if test(r'^BEGIN:VCARD\s*$', trim(t), 'i'):
            if cur:
                issues.append(_issue('warn', 'line ' + str(cur['line']), 'a card had no end line, so it was read up to where the next one starts'))
                cards.append(cur)
            cur = {'line': L['line'], 'props': []}
            last_prop = None
            continue
        if test(r'^END:VCARD\s*$', trim(t), 'i'):
            if cur:
                cards.append(cur)
                cur = None
            continue
        if not cur:
            continue
        p = parse_prop(t)
        if not p:
            if last_prop and last_prop.get('b64') and test(r'^[A-Za-z0-9+\/=]+$', trim(t)):
                last_prop['value'] += trim(t)
                continue
            unreadable.append(L['line'])
            continue
        if p['name'] == 'PHOTO':
            p['b64'] = test(r'^(B|BASE64)$', (p['params'].get('ENCODING') or '').upper())
        cur['props'].append(p)
        last_prop = p
    if cur:
        issues.append(_issue('warn', 'line ' + str(cur['line']), 'the file stops part way through its last card; that card was read as far as it goes'))
        cards.append(cur)
    if unreadable:
        many = len(unreadable) > 1
        issues.append(_issue('warn', 'line' + ('s ' if many else ' ') + ', '.join(str(x) for x in unreadable[:5])
                             + (' and ' + str(len(unreadable) - 5) + ' more' if len(unreadable) > 5 else ''),
                             ('these lines are' if many else 'this line is') + ' not in the vCard form and ' + ('were' if many else 'was') + ' skipped'))

    contacts = []
    groups_skipped = 0
    empties = 0
    group_cards = []
    for idx, card in enumerate(cards):
        c = blank_contact()
        labels = {}
        where = 'card ' + str(idx + 1) + ' (line ' + str(card['line']) + ')'
        version = ''
        for p in card['props']:
            if p['name'] == 'X-ABLABEL' and p['group']:
                labels[p['group']] = clean(prop_text(p))
        for p in card['props']:
            v = prop_text(p)
            t = p['params']['types']
            lab = (labels.get(p['group']) or '') if p['group'] else ''
            name = p['name']
            if name == 'VERSION':
                version = trim(v)
            elif name == 'FN':
                c['fn'] = clean(v)
            elif name == 'N':
                parts = [trim(sub(r'\s*,\s*', ' ', clean(x), 'g')) for x in split_escaped(v, ';')]
                c['n'] = {'family': _at(parts, 0), 'given': _at(parts, 1), 'middle': _at(parts, 2), 'prefix': _at(parts, 3), 'suffix': _at(parts, 4)}
            elif name == 'NICKNAME':
                for x in split_escaped(v, ','):
                    add_unique(c['nick'], clean(x))
            elif name == 'ORG':
                parts = [clean(x) for x in split_escaped(v, ';')]
                c['org'] = _at(parts, 0)
                c['dept'] = ', '.join(x for x in parts[1:] if x)
            elif name == 'TITLE':
                c['title'] = clean(v)
            elif name == 'ROLE':
                if not c['title']:
                    c['title'] = clean(v)
            elif name == 'TEL':
                if clean(v):
                    c['phones'].append({'value': sub(r'^tel:', '', clean(v), 'i'), 'type': tel_type(t, lab), 'label': custom_label(lab), 'pref': 'pref' in t})
            elif name == 'EMAIL':
                if clean(v):
                    c['emails'].append({'value': sub(r'^mailto:', '', clean(v), 'i'), 'type': place_type([x for x in t if x != 'internet'], lab),
                                        'label': custom_label(lab), 'pref': 'pref' in t})
            elif name == 'ADR':
                parts = [clean(x) for x in split_escaped(v, ';')]
                if ''.join(parts):
                    c['addrs'].append({'type': place_type(t, lab), 'label': custom_label(lab), 'pobox': _at(parts, 0), 'ext': _at(parts, 1),
                                       'street': _at(parts, 2), 'city': _at(parts, 3), 'region': _at(parts, 4), 'postcode': _at(parts, 5),
                                       'country': _at(parts, 6)})
            elif name == 'URL':
                if clean(v):
                    c['urls'].append({'value': clean(v), 'type': place_type(t, lab)})
            elif name == 'BDAY':
                c['bday'] = clean(v)
                c['bdayOmit'] = p['params'].get('X-APPLE-OMIT-YEAR') or ''
            elif name in ('ANNIVERSARY', 'X-ANNIVERSARY'):
                c['anniv'] = clean(v)
            elif name == 'X-ABDATE':
                if test(r'anniversary', lab, 'i'):
                    c['anniv'] = clean(v)
                    c['annivOmit'] = p['params'].get('X-APPLE-OMIT-YEAR') or ''
            elif name == 'NOTE':
                add_note(c, clean(v))
            elif name == 'CATEGORIES':
                for x in split_escaped(v, ','):
                    x = clean(x)
                    if not test(r'^(mycontacts|starred)$', x, 'i'):
                        add_unique(c['cats'], x)
            elif name == 'UID':
                c['uid'] = sub(r'^urn:uuid:', '', clean(v), 'i').lower()
            elif name in ('X-ADDRESSBOOKSERVER-MEMBER', 'MEMBER'):
                c.setdefault('members', []).append(sub(r'^urn:uuid:', '', clean(v), 'i').lower())
            elif name == 'PHOTO':
                read_photo(p, c, issues, where)
            elif name == 'X-ANDROID-CUSTOM':
                parts = split_escaped(v, ';')
                if 'nickname' in parts[0] and len(parts) > 1 and parts[1]:
                    add_unique(c['nick'], clean(parts[1]))
            elif name == 'X-PHONETIC-FIRST-NAME':
                c['phonetic']['given'] = clean(v)
            elif name == 'X-PHONETIC-LAST-NAME':
                c['phonetic']['family'] = clean(v)
            elif name in ('KIND', 'X-ADDRESSBOOKSERVER-KIND'):
                if test(r'group', v, 'i'):
                    c['isGroup'] = True
            else:
                if (' ' + name + ' ') in SKIP_PROPS:
                    continue
                if test(r'^(X-|IMPP$|RELATED$|GENDER$)', name) and p['params'].get('ENCODING') != 'QUOTED-PRINTABLE':
                    c['extras'].append({'name': name, 'params': p['params']['raw'], 'value': p['value']})
        if test(r'company', ''.join(p['value'] for p in card['props'] if p['name'] == 'X-ABSHOWAS'), 'i'):
            c['company'] = True
        if c.get('isGroup'):
            groups_skipped += 1
            if c['fn'] and c.get('members'):
                group_cards.append(c)
            continue
        if not c['fn'] and not display_name(c['n']) and not c['org'] and not c['phones'] and not c['emails']:
            empties += 1
            continue
        vk = version or '?'
        versions[vk] = versions.get(vk, 0) + 1
        c['src'] = {'file': file_name, 'at': len(contacts) + 1, 'where': where}
        contacts.append(c)
    if group_cards:
        by_uid = {}
        used = []
        for c in contacts:
            if c.get('uid'):
                by_uid[c['uid']] = c
        for g in group_cards:
            n = 0
            for u in g['members']:
                if u in by_uid:
                    add_unique(by_uid[u]['cats'], g['fn'])
                    n += 1
            if n:
                used.append(g['fn'] + ' (' + str(n) + ')')
        if used:
            issues.append(_issue('info', '', 'contact groups became labels: ' + ', '.join(used)))
    if groups_skipped:
        issues.append(_issue('info', '', str(groups_skipped) + ' contact group card' + _plural(groups_skipped, 's were', ' was')
                             + ' left out (they list members, not people)'))
    if empties:
        issues.append(_issue('info', '', str(empties) + ' empty card' + _plural(empties, 's were', ' was') + ' left out'))
    vs = sorted((k for k in versions if k != '?'), key=lambda k: k.encode('utf-16-be', 'surrogatepass'))
    return {'contacts': contacts, 'issues': issues, 'what': 'vCard' + (' ' + ' and '.join(vs) if vs else '')}


def _plural(n, many, one):
    return many if n > 1 else one


def _at(lst, i):
    return (lst[i] if i < len(lst) else '') or ''


# ------------------------------------------------------------------ LDIF

def parse_ldif(text, file_name):
    lines = sub(r'\r\n?', '\n', text, 'g').split('\n')
    recs = []
    cur = []
    last = None
    issues = []
    for l in lines:
        if l[:1] == '#':
            continue
        if l[:1] == ' ' and last:
            last['v'] += l[1:]
            continue
        if not trim(l):
            if cur:
                recs.append(cur)
            cur = []
            last = None
            continue
        m = exec_(r'^([A-Za-z0-9;\-]+)(::|:<|:)\s?(.*)$', l)
        if not m:
            continue
        last = {'k': m.group(1).lower().split(';')[0], 'sep': m.group(2), 'v': m.group(3)}
        cur.append(last)
    if cur:
        recs.append(cur)
    contacts = []
    lists = 0
    for idx, rec in enumerate(recs):
        a = {}
        for x in rec:
            v = x['v']
            if x['sep'] == '::':
                b = textio.b64_decode(v)
                v = textio.utf8_decode(b) if b is not None else ''
            elif x['sep'] == ':<':
                v = ''
            a.setdefault(x['k'], []).append(trim(v))
        oc = ' '.join(a.get('objectclass', [])).lower()
        if test(r'groupofnames|mozillaaddrbooklist', oc):
            lists += 1
            continue

        def one(k):
            vals = a.get(k) or []
            return (vals[0] if vals else '') or ''

        c = blank_contact()
        c['n']['given'] = one('givenname')
        c['n']['family'] = one('sn') or one('surname')
        c['fn'] = one('cn') or one('displayname')
        add_unique(c['nick'], one('mozillanickname'))
        c['org'] = one('o')
        c['dept'] = one('ou')
        c['title'] = one('title')
        for v in a.get('mail', []):
            if v:
                c['emails'].append({'value': v, 'type': '', 'label': ''})
        for v in a.get('mozillasecondemail', []):
            if v:
                c['emails'].append({'value': v, 'type': 'other', 'label': ''})
        for key, typ in [['mobile', 'mobile'], ['homephone', 'home'], ['telephonenumber', 'work'], ['pager', 'pager'], ['facsimiletelephonenumber', 'fax']]:
            for v in a.get(key, []):
                if v:
                    c['phones'].append({'value': v, 'type': typ, 'label': ''})
        home = {'type': 'home', 'label': '', 'pobox': '', 'ext': '', 'street': one('mozillahomestreet'), 'city': one('mozillahomelocalityname'),
                'region': one('mozillahomestate'), 'postcode': one('mozillahomepostalcode'), 'country': one('mozillahomecountryname')}
        work = {'type': 'work', 'label': '', 'pobox': '', 'ext': '', 'street': one('street'), 'city': one('l'), 'region': one('st'),
                'postcode': one('postalcode'), 'country': one('c')}
        for ad in (home, work):
            if ad['street'] + ad['city'] + ad['postcode']:
                c['addrs'].append(ad)
        if one('birthmonth') and one('birthday'):
            c['bday'] = ((one('birthyear') + '-') if one('birthyear') else '--') + pad2(parse_int(one('birthmonth')) or 0) + '-' + pad2(parse_int(one('birthday')) or 0)
        add_note(c, one('description'))
        for k in ('mozillaworkurl', 'mozillahomeurl'):
            if one(k):
                c['urls'].append({'value': one(k), 'type': 'work' if k == 'mozillaworkurl' else 'home'})
        if not c['fn'] and not display_name(c['n']) and not c['emails'] and not c['phones']:
            continue
        c['src'] = {'file': file_name, 'at': len(contacts) + 1, 'where': 'entry ' + str(idx + 1)}
        contacts.append(c)
    if lists:
        issues.append(_issue('info', '', str(lists) + ' mailing list' + _plural(lists, 's were', ' was') + ' left out (they list members, not people)'))
    return {'contacts': contacts, 'issues': issues, 'what': 'Thunderbird address book (LDIF)'}


# ---------------------------------------------------------------- tables

FIELDS = [
    ['name', 'Whole name'], ['given', 'First name'], ['middle', 'Middle name'], ['family', 'Last name'], ['nick', 'Nickname'], ['prefix', 'Title (Mr, Dr)'],
    ['mobile', 'Mobile'], ['phone', 'Phone'], ['home', 'Home phone'], ['work', 'Work phone'], ['fax', 'Fax'],
    ['email', 'Email'], ['email_work', 'Work email'], ['org', 'Company'], ['dept', 'Department'], ['title', 'Job title'],
    ['address', 'Whole address'], ['street', 'Street'], ['city', 'Town or city'], ['region', 'County or region'], ['postcode', 'Postcode'], ['country', 'Country'],
    ['bday', 'Birthday'], ['url', 'Website'], ['note', 'Notes'], ['label', 'Group or label'], ['tonote', 'Add to notes'], ['skip', 'Leave out'],
]
FIELD_LABEL = {f[0]: f[1] for f in FIELDS}

HEADING_RULES = [
    (r'emergency|next of kin|\bice\b|parent|guardian|carer', 'tonote'),
    (r'(member(ship)?|student|staff|account|customer|invoice|order|reference|ref|row|record|player)\s*(no|num|number|id|#)\b|^id$|^#$|^no\.?$', 'skip'),
    (r'(work|business|office).*e-?mail|e-?mail.*(work|business|office)', 'email_work'),
    (r'e-?mail|^mail$', 'email'),
    (r'mobile|\bcell\b|\bmob\b|handy|mobil', 'mobile'),
    (r'fax', 'fax'),
    (r'home.*(phone|tel|number)|^home$|landline', 'home'),
    (r'(work|business|office|company).*(phone|tel|number)|^work$|direct line', 'work'),
    (r'phone|\btel\b|telephone|number|contact no|^no\.?$', 'phone'),
    (r'nick|known as|preferred name|goes by', 'nick'),
    (r'first|forename|given|christian', 'given'),
    (r'^middle', 'middle'),
    (r'surname|last ?name|family ?name|^last$', 'family'),
    (r'^(name|full name|display name|contact|contact name|player|member|person|student|attendee|guest|participant|customer|who|player name|member name|student name)$', 'name'),
    (r'^(salutation|prefix|honorific)$', 'prefix'),
    (r'^title$', 'title?'),
    (r'job|occupation|^role$|role title', 'title'),
    (r'position', 'tonote'),
    (r'company|organi[sz]ation|employer|business|firm|^org$', 'org'),
    (r'department|dept', 'dept'),
    (r'address line ?2|line 2|street 2', 'street'),
    (r'street|address line ?1|line 1|^address 1$', 'street'),
    (r'town|city|locality', 'city'),
    (r'county|region|state|province', 'region'),
    (r'post ?code|postal|\bzip\b', 'postcode'),
    (r'country', 'country'),
    (r'address', 'address'),
    (r'birth|dob|bday', 'bday'),
    (r'web|url|site|linkedin', 'url'),
    (r'note|comment|remarks|info|about', 'note'),
    (r'group|label|categor|tag|list|team|squad|role', 'label'),
]
_HEADING_RULES = [(js_re(p), f) for p, f in HEADING_RULES]


def guess_heading(h):
    f = trim(sub(r'\s+', ' ', sub(r'[_.]+', ' ', fold(h), 'g'), 'g'))
    if not f:
        return ''
    for rx, field in _HEADING_RULES:
        if rx.search(f):
            return field
    return ''


PHONEISH = r'^[+(]?[\d][\d\s().\-\/]{5,}\d$|^\d(\.\d+)?E\+\d+$'
EMAILISH = r'^[^\s@]+@[^\s@]+\.[^\s@]+$'


def looks_like(values, src, flags=''):
    n = 0
    hit = 0
    for v in values:
        v = trim(str(v or ''))
        if not v:
            continue
        n += 1
        if test(src, v, flags):
            hit += 1
    return n > 0 and hit / n >= 0.6


def find_header_row(rows):
    best = -1
    best_score = 1
    for i in range(min(len(rows), 15)):
        r = rows[i] or []
        score = 0
        filled = 0
        for c in r:
            c = trim(str(c or ''))
            if not c:
                continue
            filled += 1
            if test(EMAILISH, c) or test(PHONEISH, c, 'i'):
                score -= 2
            elif guess_heading(c) and guess_heading(c) != 'skip':
                score += 1
        if filled >= 2 and score > best_score:
            best = i
            best_score = score
    return best


def table_kind(headers):
    h = {trim(str(x)).lower() for x in headers}
    if 'phone 1 - value' in h and ('first name' in h or 'labels' in h):
        return 'google'
    if 'given name' in h and ('group membership' in h or 'phone 1 - value' in h):
        return 'google'
    if ('mobile phone' in h or 'business phone' in h or 'home phone' in h) and ('e-mail address' in h or 'e-mail 2 address' in h) and 'last name' in h:
        return 'outlook'
    return 'generic'


def _cell(r, ci):
    return r[ci] if ci < len(r) else None


def is_linked_in(headers):
    h = [trim(str(x)).lower() for x in headers]
    return 'connected on' in h and 'position' in h and 'url' in h


def _linked_heading(h, linked):
    low = trim(str(h)).lower()
    if linked and low == 'position':
        return 'title'
    if linked and low == 'connected on':
        return 'tonote'
    return guess_heading(h)


def guess_mapping(headers, body):
    linked = is_linked_in(headers)
    first = [_linked_heading(h, linked) for h in headers]
    mapping = []
    for ci, f in enumerate(first):
        vals = [_cell(r, ci) for r in body[:200]]
        if f == 'title?':
            pref = 0
            n = 0
            for v in vals:
                v = trim(str(v or ''))
                if not v:
                    continue
                n += 1
                if (' ' + v.lower().replace('.', '') + ' ') in PREFIXES:
                    pref += 1
            mapping.append('prefix' if n and pref / n > 0.5 else 'title')
            continue
        if f in ('skip', 'tonote'):
            mapping.append(f)
            continue
        if not f or f == 'note' or f == 'label':
            if looks_like(vals, EMAILISH):
                mapping.append('email')
                continue
            if looks_like(vals, PHONEISH, 'i'):
                mapping.append('phone')
                continue
        mapping.append(f or 'skip')
    has_name = any(f in ('name', 'given', 'family') for f in mapping)
    if not has_name:
        for ci in range(len(mapping)):
            if mapping[ci] != 'skip':
                continue
            vals = [x for x in (trim(str(_cell(r, ci) or '')) for r in body[:200]) if x]
            words = len([v for v in vals if test(r'^[^\d@]{2,}$', v) and len(split(r'\s+', v)) <= 4])
            if vals and words / len(vals) >= 0.7:
                mapping[ci] = 'name'
                break
    return mapping


def multi(v):
    return [x for x in (trim(x) for x in split(r'\s*:::\s*', str(v or ''))) if x]


def google_type(lab):
    l = trim(sub(r'^\*\s*', '', str(lab or ''))).lower()
    if not l:
        return ['', '']
    if l in ('mobile', 'cell'):
        return ['mobile', '']
    if 'fax' in l:
        return ['fax', '']
    if l in ('home', 'work', 'main', 'pager', 'other'):
        return [l, '']
    return ['other', trim(sub(r'^\*\s*', '', str(lab)))]


def _index(headers):
    idx = {}
    for i, h in enumerate(headers):
        k = trim(str(h)).lower()
        if k not in idx:
            idx[k] = i
    return idx


def _getter(idx):
    def get(r, k):
        if k not in idx:
            return ''
        return trim(str(_cell(r, idx[k]) or ''))
    return get


def rows_to_google(headers, body, file_name, start_row):
    get = _getter(_index(headers))
    contacts = []
    issues = []
    for ri, r in enumerate(body):
        if not trim(''.join(r)):
            continue
        c = blank_contact()
        c['n']['given'] = get(r, 'first name') or get(r, 'given name')
        c['n']['middle'] = get(r, 'middle name') or get(r, 'additional name')
        c['n']['family'] = get(r, 'last name') or get(r, 'family name')
        c['n']['prefix'] = get(r, 'name prefix')
        c['n']['suffix'] = get(r, 'name suffix')
        c['fn'] = get(r, 'name') or ''
        add_unique(c['nick'], get(r, 'nickname'))
        c['phonetic']['given'] = get(r, 'phonetic first name') or get(r, 'given name yomi')
        c['phonetic']['family'] = get(r, 'phonetic last name') or get(r, 'family name yomi')
        c['org'] = get(r, 'organization name') or get(r, 'organization 1 - name')
        c['title'] = get(r, 'organization title') or get(r, 'organization 1 - title')
        c['dept'] = get(r, 'organization department') or get(r, 'organization 1 - department')
        c['bday'] = get(r, 'birthday')
        add_note(c, get(r, 'notes'))
        for l in multi(get(r, 'labels') or get(r, 'group membership')):
            l = sub(r'^\*\s*', '', l)
            if not test(r'^(mycontacts|my contacts|starred|other contacts)$', l, 'i'):
                add_unique(c['cats'], l)
        for n in range(1, 21):
            ev = get(r, 'e-mail ' + str(n) + ' - value')
            el = get(r, 'e-mail ' + str(n) + ' - label') or get(r, 'e-mail ' + str(n) + ' - type')
            for k, v in enumerate(multi(ev)):
                gt = google_type(el)
                c['emails'].append({'value': v, 'type': 'other' if gt[0] == 'mobile' else gt[0], 'label': gt[1], 'pref': el[:1] == '*' and k == 0})
            pv = get(r, 'phone ' + str(n) + ' - value')
            pl = get(r, 'phone ' + str(n) + ' - label') or get(r, 'phone ' + str(n) + ' - type')
            for v in multi(pv):
                gt = google_type(pl)
                c['phones'].append({'value': v, 'type': gt[0], 'label': gt[1], 'pref': pl[:1] == '*'})
            at = 'address ' + str(n) + ' - '
            if get(r, at + 'formatted') or get(r, at + 'street') or get(r, at + 'city'):
                gt2 = google_type(get(r, at + 'label') or get(r, at + 'type'))
                c['addrs'].append({'type': 'other' if gt2[0] == 'mobile' else gt2[0], 'label': gt2[1], 'pobox': get(r, at + 'po box'),
                                   'ext': get(r, at + 'extended address'),
                                   'street': get(r, at + 'street') or ('' if get(r, at + 'city') else get(r, at + 'formatted')),
                                   'city': get(r, at + 'city'), 'region': get(r, at + 'region'), 'postcode': get(r, at + 'postal code'),
                                   'country': get(r, at + 'country')})
            wv = get(r, 'website ' + str(n) + ' - value')
            for v in multi(wv):
                c['urls'].append({'value': v, 'type': ''})
        if not c['fn'] and not display_name(c['n']) and not c['org'] and not c['phones'] and not c['emails']:
            continue
        c['src'] = {'file': file_name, 'at': len(contacts) + 1, 'where': 'row ' + str(start_row + ri + 1)}
        contacts.append(c)
    return {'contacts': contacts, 'issues': issues}


OUTLOOK_PHONES = [['mobile phone', 'mobile', ''], ['home phone', 'home', ''], ['home phone 2', 'home', ''], ['business phone', 'work', ''], ['business phone 2', 'work', ''],
                  ['company main phone', 'main', ''], ['primary phone', 'main', ''], ['other phone', 'other', ''], ['car phone', 'other', 'Car'], ['pager', 'pager', ''], ['business fax', 'fax', ''],
                  ['home fax', 'fax', ''], ['other fax', 'fax', ''], ["assistant's phone", 'other', 'Assistant'], ['callback', 'other', 'Callback'], ['radio phone', 'other', 'Radio'],
                  ['isdn', 'other', 'ISDN'], ['tty/tdd phone', 'other', 'TTY'], ['telex', 'other', 'Telex']]


def rows_to_outlook(headers, body, file_name, start_row):
    get = _getter(_index(headers))
    contacts = []
    issues = []
    for ri, r in enumerate(body):
        if not trim(''.join(r)):
            continue
        c = blank_contact()
        c['n']['prefix'] = get(r, 'title')
        c['n']['given'] = get(r, 'first name')
        c['n']['middle'] = get(r, 'middle name')
        c['n']['family'] = get(r, 'last name')
        c['n']['suffix'] = get(r, 'suffix')
        add_unique(c['nick'], get(r, 'nickname'))
        c['org'] = get(r, 'company')
        c['dept'] = get(r, 'department')
        c['title'] = get(r, 'job title')
        for key, typ, label in OUTLOOK_PHONES:
            for v in split_phones(get(r, key)):
                c['phones'].append({'value': v, 'type': typ, 'label': label})
        for i, k in enumerate(['e-mail address', 'e-mail 2 address', 'e-mail 3 address']):
            v = get(r, k)
            if v:
                c['emails'].append({'value': v, 'type': 'other' if i else '', 'label': ''})
        for p, typ in [['business', 'work'], ['home', 'home'], ['other', 'other']]:
            street = '\n'.join(x for x in [get(r, p + ' street'), get(r, p + ' street 2'), get(r, p + ' street 3')] if x)
            ad = {'type': typ, 'label': '', 'pobox': get(r, p + ' address po box'), 'ext': '', 'street': street, 'city': get(r, p + ' city'),
                  'region': get(r, p + ' state'), 'postcode': get(r, p + ' postal code'), 'country': get(r, p + ' country/region')}
            if ad['street'] + ad['city'] + ad['postcode'] + ad['pobox']:
                c['addrs'].append(ad)
        c['bday'] = get(r, 'birthday')
        c['anniv'] = get(r, 'anniversary')
        for x in split(r'[;,]', get(r, 'categories')):
            add_unique(c['cats'], x)
        add_note(c, get(r, 'notes'))
        if get(r, 'web page'):
            c['urls'].append({'value': get(r, 'web page'), 'type': ''})
        if not display_name(c['n']) and not c['org'] and not c['phones'] and not c['emails']:
            continue
        c['src'] = {'file': file_name, 'at': len(contacts) + 1, 'where': 'row ' + str(start_row + ri + 1)}
        contacts.append(c)
    return {'contacts': contacts, 'issues': issues}


UK_POSTCODE = r'\b([A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2})\b'


def _blank_addr():
    return {'type': 'home', 'label': '', 'pobox': '', 'ext': '', 'street': '', 'city': '', 'region': '', 'postcode': '', 'country': ''}


def rows_to_generic(headers, body, mapping, file_name, start_row):
    contacts = []
    issues = []
    left = []
    for ri, r in enumerate(body):
        if not trim(''.join(r)):
            continue
        c = blank_contact()
        ad = None
        name_bits = []
        for ci, f in enumerate(mapping):
            cell = _cell(r, ci)
            v = trim(str('' if cell is None else cell))
            h = trim(str((headers[ci] if ci < len(headers) else '') or 'Column ' + str(ci + 1)))
            if not v or f == 'skip' or not f:
                continue
            if f == 'name':
                name_bits.append(v)
            elif f == 'given':
                c['n']['given'] = (c['n']['given'] + ' ' if c['n']['given'] else '') + v
            elif f == 'middle':
                c['n']['middle'] = v
            elif f == 'family':
                c['n']['family'] = (c['n']['family'] + ' ' if c['n']['family'] else '') + v
            elif f == 'nick':
                add_unique(c['nick'], v)
            elif f == 'prefix':
                c['n']['prefix'] = v
            elif f in ('mobile', 'phone', 'home', 'work', 'fax'):
                for x in split_phones(v):
                    c['phones'].append({'value': x, 'type': '' if f == 'phone' else f, 'label': ''})
            elif f in ('email', 'email_work'):
                for x in split(r'[\s;,]+', v):
                    if x.find('@') > 0:
                        c['emails'].append({'value': x, 'type': 'work' if f == 'email_work' else '', 'label': ''})
                if '@' not in v:
                    c['emails'].append({'value': v, 'type': '', 'label': ''})
            elif f == 'org':
                c['org'] = v
            elif f == 'dept':
                c['dept'] = v
            elif f == 'title':
                c['title'] = v
            elif f in ('street', 'city', 'region', 'postcode', 'country'):
                ad = ad or _blank_addr()
                ad[f] = ad[f] + ('\n' if f == 'street' else ' ') + v if ad[f] else v
            elif f == 'address':
                pc = exec_(UK_POSTCODE, v, 'i')
                rest = v.replace(pc.group(0), '', 1) if pc else v
                lines = [x for x in split(r'\s*[\n,]\s*', rest) if x]
                ad = ad or _blank_addr()
                ad['postcode'] = sub(r'\s*(\d[A-Z]{2})$', lambda m: ' ' + m.group(1), pc.group(1).upper()) if pc else ad['postcode']
                if len(lines) > 1 and pc:
                    ad['city'] = lines.pop()
                ad['street'] = '\n'.join(lines)
            elif f == 'bday':
                c['bday'] = v
            elif f == 'url':
                c['urls'].append({'value': v, 'type': ''})
            elif f == 'note':
                add_note(c, v)
            elif f == 'label':
                for x in split(r'[;,]', v):
                    add_unique(c['cats'], x)
            elif f == 'tonote':
                add_note(c, h + ': ' + v)
        if ad:
            c['addrs'].append(ad)
        if name_bits:
            c['fn'] = ' '.join(name_bits)
        if not c['fn'] and not display_name(c['n']) and not c['phones'] and not c['emails']:
            if not c['org']:
                left.append(start_row + ri + 1)
                continue
        c['src'] = {'file': file_name, 'at': len(contacts) + 1, 'where': 'row ' + str(start_row + ri + 1)}
        contacts.append(c)
    if left:
        many = len(left) > 1
        issues.append(_issue('warn', 'row' + ('s ' if many else ' ') + ', '.join(str(x) for x in left[:6])
                             + (' and ' + str(len(left) - 6) + ' more' if len(left) > 6 else ''),
                             'no name, number or email in the columns being read, so ' + ('they were' if many else 'it was') + ' left out'))
    return {'contacts': contacts, 'issues': issues}


def read_table(rows, file_name, settings, res):
    """A table from CSV or a sheet. settings: {headerRow, mapping}."""
    settings = settings or {}
    hr = settings.get('headerRow')
    if hr is None:
        hr = find_header_row(rows)
    width = 0
    for r in rows:
        width = max(width, len(r))
    headers = list(rows[hr] if hr < len(rows) and rows[hr] else []) if hr >= 0 else []
    while len(headers) < width:
        headers.append('')
    headers = [trim(str(h or '')) or ('' if hr >= 0 else 'Column ' + str(i + 1)) for i, h in enumerate(headers)]
    body = rows[hr + 1:]
    kind = table_kind(headers) if hr >= 0 else 'generic'
    if settings.get('mapping'):
        kind = 'generic'
    mapping = None
    if kind == 'google':
        out = rows_to_google(headers, body, file_name, hr + 1)
        res['what'] = 'Google Contacts export (CSV)'
    elif kind == 'outlook':
        out = rows_to_outlook(headers, body, file_name, hr + 1)
        res['what'] = 'Outlook contacts export (CSV)'
    else:
        given = settings.get('mapping')
        mapping = list(given) if given and len(given) == len(headers) else guess_mapping(headers, body)
        out = rows_to_generic(headers, body, mapping, file_name, hr + 1)
        res['what'] = 'LinkedIn connections export (CSV)' if is_linked_in(headers) else (res['what'] or 'Spreadsheet')
    samples = []
    for ci in range(len(headers)):
        vals = []
        for r in body:
            if len(vals) >= 3:
                break
            v = trim(str(_cell(r, ci) or ''))
            if v:
                vals.append(jslice(v, 0, 39) + '\u2026' if jlen(v) > 40 else v)
        samples.append(vals)
    title_rows = [x for x in (' '.join(c for c in r if c) for r in rows[:hr]) if x] if hr > 0 else []
    res['table'] = {'kind': kind, 'headerRow': hr, 'headers': headers, 'mapping': mapping, 'samples': samples, 'rows': len(rows), 'titleRows': title_rows}
    res['contacts'] = out['contacts']
    res['issues'] = res['issues'] + out['issues']
    if hr < 0:
        res['issues'].append(_issue('info', '', 'no heading row was found, so the columns were worked out from what is in them'))
    elif hr > 0:
        res['issues'].append(_issue('info', '', 'the headings are on row ' + str(hr + 1) + '; the rows above (' + jslice('; '.join(title_rows), 0, 80) + ') were taken as a title'))
    if getattr(rows, 'unclosed_quote', False):
        res['issues'].append(_issue('warn', '', 'a quotation mark is never closed, so the end of the file may have run into one box'))


# ---------------------------------------------------------- pasted lists

LINE_PHONE = r'(?:\+|\b00|\b0|\(0)[\d\s().\-\/]{6,}\d|\b\d[\d\s().\-\/]{8,}\d'
LINE_EMAIL = r'[^\s<>(),;:"]+@[^\s<>(),;:"]+\.[A-Za-z]{2,}'


def parse_lines(text, file_name):
    contacts = []
    issues = []
    skipped = []
    for li, line in enumerate(sub(r'\r\n?', '\n', text, 'g').split('\n')):
        t = trim(line)
        if not t:
            continue
        emails = match_all(LINE_EMAIL, t, 'g')
        rest = sub(LINE_EMAIL, ' ', t, 'g')
        phones = []

        def take(m):
            if len(sub(r'\D', '', m.group(0), 'g')) >= 7:
                phones.append(trim(m.group(0)))
                return ' \u0001 '
            return m.group(0)

        rest = sub(LINE_PHONE, take, rest, 'g')
        if not emails and not phones:
            skipped.append(li + 1)
            continue
        segs = [sub('^[-\\u2013:|,\\u2022\\s]+|[-\\u2013:|,\\u2022\\s]+$', '', s, 'g')
                for s in split('\\s+[-\\u2013|:\\u2022]\\s+|:\\s+|\\t+|\\s{2,}|,\\s*|\\u0001', rest)]
        segs = [s for s in segs if test('[A-Za-z\\u00c0-\\u024f]', s)]
        c = blank_contact()
        if len(segs) >= 2 and len(split(r'\s+', segs[0])) <= 3:
            c['title'] = segs[0]
            c['fn'] = ' '.join(segs[1:])
        else:
            c['fn'] = ' '.join(segs)
        for p in phones:
            for x in split_phones(p):
                c['phones'].append({'value': x, 'type': '', 'label': ''})
        for e in emails:
            c['emails'].append({'value': e, 'type': '', 'label': ''})
        c['src'] = {'file': file_name, 'at': len(contacts) + 1, 'where': 'line ' + str(li + 1)}
        contacts.append(c)
    if skipped:
        many = len(skipped) > 1
        issues.append(_issue('info', 'line' + ('s ' if many else ' ') + ', '.join(str(x) for x in skipped[:6]),
                             'no number or email on ' + ('these lines' if many else 'this line') + ', so ' + ('they were' if many else 'it was')
                             + ' taken as a heading or a note and left out'))
    return {'contacts': contacts, 'issues': issues, 'what': 'A pasted list'}


# ------------------------------------------------------------ any file

def starts_with(b, sig):
    return len(b) >= len(sig) and all(b[i] == sig[i] for i in range(len(sig)))


def _message(e):
    return e.message if isinstance(e, ModelError) else str(e)


def read_file(name, data, settings=None):
    """Reads one file. settings: {sheet, headerRow, mapping}. Returns
    {name, size, what, encoding, contacts, issues, table, sheets, inner, failed}."""
    settings = settings or {}
    b = textio.to_bytes(data)
    lower = str(name).lower()
    m = exec_(r'\.([a-z0-9]+)$', lower)
    ext = (m.group(1) if m else '') or ''
    res = {'name': name, 'size': len(b), 'what': '', 'encoding': '', 'contacts': [], 'issues': [], 'table': None, 'sheets': None, 'inner': None, 'failed': False}

    def fail(msg):
        res['failed'] = True
        res['issues'].append(_issue('error', '', msg))
        return res

    if not b:
        return fail('the file is empty')
    if starts_with(b, [0x50, 0x4b, 0x03, 0x04]) or starts_with(b, [0x50, 0x4b, 0x05, 0x06]):
        try:
            z = textio.unzip(b)
        except Exception as e:  # noqa: BLE001 - the model reports any failure
            return fail('it looks like a zip but could not be opened (' + _message(e) + ')')
        is_ods = bool(z.find('mimetype')) and test(r'opendocument\.spreadsheet', textio.utf8_decode(z.read('mimetype') or b''))
        if z.find('xl/workbook.xml') or is_ods:
            try:
                sheets = textio.read_ods(b) if is_ods else textio.read_xlsx(b)
            except Exception as e2:  # noqa: BLE001
                return fail('this ' + ('spreadsheet' if is_ods else 'Excel file') + ' could not be read (' + _message(e2) + ')')
            res['what'] = 'LibreOffice spreadsheet' if is_ods else 'Excel workbook'
            with_data = [{'i': i, 'n': len([r for r in s['rows'] if trim(''.join(r))])} for i, s in enumerate(sheets)]
            pick = settings.get('sheet')
            if pick is None or not (isinstance(pick, int) and 0 <= pick < len(sheets)):
                pick = -1
            if pick < 0:
                visible = sorted([s for s in with_data if sheets[s['i']]['state'] == 'visible'], key=lambda s: -s['n'])
                best = visible[0] if visible else (with_data[0] if with_data else None)
                pick = best['i'] if best else 0
            res['sheets'] = [s['name'] + (' (hidden)' if s['state'] != 'visible' else '') for s in sheets]
            res['sheet'] = pick
            if not sheets or not sheets[pick]['rows']:
                return fail('the workbook has no filled-in cells')
            read_table(sheets[pick]['rows'], name, settings, res)
            if len(sheets) > 1:
                res['issues'].append(_issue('info', '', 'read the sheet "' + sheets[pick]['name'] + '"; the workbook has ' + str(len(sheets)) + ' sheets'))
            return res
        if z.find('Index/Document.iwa'):
            return fail('this is an Apple Numbers file. In Numbers choose Export To, then CSV, and bring that in')
        if z.find('word/document.xml'):
            return fail('this is a Word document, not an address book. Copy the list out of it and paste it in instead')
        res['what'] = 'Zip file'
        res['inner'] = []
        for en in z.entries:
            if test(r'\/$', en['name']) or test(r'(^|\/)(__MACOSX|\.)', en['name']):
                continue
            if not test(r'\.(vcf|vcard|csv|tsv|txt|xlsx|ods|ldif|ldi)$', en['name'], 'i') and not (test(r'\.zip$', en['name'], 'i') and not settings.get('inZip')):
                continue
            try:
                inner_data = z.read(en)
            except Exception as e3:  # noqa: BLE001
                res['issues'].append(_issue('warn', en['name'], 'could not be unpacked (' + _message(e3) + ')'))
                continue
            r = read_file(en['name'].split('/')[-1], inner_data, {'inZip': True})
            if r.get('inner') is not None:
                for x in r['inner']:
                    x['path'] = en['name'] + '/' + x['name']
                    res['inner'].append(x)
            else:
                r['bytes'] = inner_data
                r['path'] = en['name']
                res['inner'].append(r)
        if not res['inner']:
            return fail('there are no contact files inside this zip (looked for .vcf, .csv, .xlsx, .ods, .ldif and .txt)')
        return res
    if starts_with(b, [0xd0, 0xcf, 0x11, 0xe0]):
        return fail('this Excel file is locked with a password. Take the password off in Excel, or save a copy as CSV, and bring that in'
                    if ext == 'xlsx' else 'this is an old Excel .xls file. Open it in Excel and save it as .xlsx or CSV, then bring that in')
    if starts_with(b, [0x25, 0x50, 0x44, 0x46]):
        return fail('this is a PDF, not an address book. Export the contacts from the app they live in instead')
    if sniff_image(b):
        return fail('this is a picture, not an address book (it may only have the name of one)')
    if starts_with(b, [0x53, 0x51, 0x4c, 0x69, 0x74, 0x65]):
        return fail('this is a phone database. The Python companion reads these from an iPhone or Android backup')
    dt = textio.decode_text(b)
    text = sub(r'^\ufeff', '', dt['text'])
    res['encoding'] = dt['encoding']
    res['encodingWhy'] = dt['why']
    if not trim(text):
        return fail('the file holds no text')
    nul = jslice(text, 0, 2000).count('\u0000')
    if nul > 20:
        return fail('this is not a text file this page can read')
    if test(r'^\s*BEGIN:VCALENDAR', text, 'i') and not test(r'BEGIN:VCARD', text, 'i'):
        return fail('this is a calendar (.ics), not an address book')
    if test(r'BEGIN:VCARD', text, 'i'):
        v = parse_vcards(text, name)
        res['what'] = v['what']
        res['contacts'] = v['contacts']
        res['issues'] = res['issues'] + v['issues']
    elif test(r'^dn:', text, 'im') and test(r'^objectclass:', text, 'im'):
        l = parse_ldif(text, name)
        res['what'] = l['what']
        res['contacts'] = l['contacts']
        res['issues'] = res['issues'] + l['issues']
    elif test(r'^\s*<(!doctype html|html)', jslice(text, 0, 400), 'i'):
        return fail('this is a saved web page, not an export. Use the app\'s own Export button and bring in that file')
    else:
        delim = '\t' if ext == 'tsv' else textio.sniff_delimiter(text)
        rows = textio.parse_csv(text, delim)
        wide = len([r for r in rows if len(r) >= 2 and trim(''.join(r))])
        filled = len([r for r in rows if trim(''.join(r))])
        if (ext == 'csv' or ext == 'tsv' or (filled and wide / filled > 0.7)) and filled:
            if ext == 'tsv' or delim == '\t':
                res['what'] = 'Table (tab-separated)'
            elif delim == ';':
                res['what'] = 'Table (semicolon-separated)'
            else:
                res['what'] = 'Table (CSV)'
            read_table(rows, name, settings, res)
        else:
            pl = parse_lines(text, name)
            res['what'] = pl['what']
            res['contacts'] = pl['contacts']
            res['issues'] = res['issues'] + pl['issues']
    if not res['contacts'] and not res['failed']:
        res['issues'].append(_issue('error', '', 'no contacts were found in it'))
    return res
