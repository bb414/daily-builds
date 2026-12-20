"""Writing the people out: vCard 2.1, 3.0 and 4.0, Google and Outlook CSV,
spreadsheet rows (as CSV or .xlsx), the record of changes and the blank
template."""

import datetime

from .dates import iso_date, pad2
from .jsc import sub, test, trim
from .names import cap_word, display_name, fold
from .phones import format_phone
from .readers import add_unique
from .textio import crc32, csv_text, qp_encode, utf8_encode, write_xlsx


def esc_v(s):
    return sub(r'\r?\n', '\\n', str(s or '').replace('\\', '\\\\'), 'g').replace(';', '\\;').replace(',', '\\,')


def utf8_len(ch):
    c = ord(ch)
    return 1 if c < 0x80 else 2 if c < 0x800 else 3 if c < 0x10000 else 4


def fold75(line):
    out = []
    cur = []
    length = 0
    for ch in line:
        n = utf8_len(ch)
        if length + n > 75:
            out.append(''.join(cur))
            cur = [' ']
            length = 1
        cur.append(ch)
        length += n
    out.append(''.join(cur))
    return '\r\n'.join(out)


def is_ascii(s):
    return test(r'^[\x00-\x7f]*$', s)


DEFAULT_INCLUDE = {'photos': True, 'notes': True, 'birthdays': True, 'addresses': True, 'work': True, 'nicknames': True, 'labels': True, 'websites': True}


def phone_out(ph, o):
    if not ph['e164']:
        return ph['raw']
    p = {'e164': ph['e164'], 'cc': ph['cc'], 'nsn': ph['nsn'], 'ext': ph['ext'], 'country': ph['country'], 'raw': ph['raw']}
    return format_phone(p, o.get('phoneStyle') or 'international', o.get('home') or 'GB')


_TEL21 = {'mobile': 'CELL', 'home': 'HOME', 'work': 'WORK', 'main': 'VOICE', 'fax': 'FAX', 'pager': 'PAGER', 'other': 'VOICE'}
_TEL30 = {'mobile': 'CELL', 'home': 'HOME,VOICE', 'work': 'WORK,VOICE', 'main': 'MAIN', 'fax': 'WORK,FAX', 'pager': 'PAGER', 'other': 'VOICE'}
_TEL40 = {'mobile': 'cell', 'home': 'home,voice', 'work': 'work,voice', 'main': 'voice', 'fax': 'fax', 'pager': 'pager', 'other': 'voice'}


def vcard(p, o):
    """One person as a vCard. o: {version: '2.1'|'3.0'|'4.0', noYear:
    'apple'|'dashes'|'skip', include, phoneStyle, extraLabel}."""
    v = o.get('version') or '3.0'
    inc = o.get('include') or DEFAULT_INCLUDE
    L = []
    item = 0
    skipped = []

    def add(name, value, params=''):
        params = params or ''
        if v == '2.1':
            if not is_ascii(value):
                L.append(name + params + ';CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:' + qp_encode(value))
            else:
                L.append(name + params + ':' + value)
        else:
            L.append(fold75(name + params + ':' + value))

    L.extend(['BEGIN:VCARD', 'VERSION:' + v])
    n = p['name']
    structured = [n['family'], n['given'], n['middle'], n['prefix'], n['suffix']]
    if p['noName'] and not ''.join(x or '' for x in structured):
        structured = ['', '', '', '', '']
    add('N', ';'.join(esc_v(x) for x in structured))
    add('FN', esc_v(p['display'] if p['noName'] else (p['display'] or display_name(n))))
    if inc.get('nicknames') and p['nick'] and v != '2.1':
        add('NICKNAME', ','.join(esc_v(x) for x in p['nick']))
    if inc.get('nicknames') and p['nick'] and v == '2.1':
        add('X-ANDROID-CUSTOM', 'vnd.android.cursor.item/nickname;' + esc_v(p['nick'][0]) + ';1;;;;;;;;;;;;;')
    if inc.get('work') and p['org']:
        add('ORG', esc_v(p['org']) + (';' + esc_v(p['dept']) if p['dept'] else ''))
    if inc.get('work') and p['title']:
        add('TITLE', esc_v(p['title']))
    if p['company'] and v == '3.0':
        L.append('X-ABShowAs:COMPANY')
    first_pref = True
    for ph in p['phones']:
        if (not inc.get('work') and ph['type'] == 'work') or ph.get('status') == 'lost':
            continue
        val = phone_out(ph, o)
        t = ph['type'] or 'other'
        pref = first_pref and len(p['phones']) > 1
        first_pref = False
        if v == '2.1':
            params = ';' + (_TEL21.get(t) or 'VOICE') + (';PREF' if pref else '')
            add('TEL', val, params)
        elif v == '3.0':
            params = ';TYPE=' + (_TEL30.get(t) or 'VOICE') + (',PREF' if pref else '')
            if ph['label']:
                item += 1
                L.append(fold75('item' + str(item) + '.TEL' + params + ':' + val))
                L.append(fold75('item' + str(item) + '.X-ABLabel:' + esc_v(ph['label'])))
            else:
                add('TEL', val, params)
        else:
            params = ';TYPE=' + (_TEL40.get(t) or 'voice') + (';PREF=1' if pref else '')
            if ph['label']:
                item += 1
                L.append(fold75('item' + str(item) + '.TEL' + params + ':' + val))
                L.append(fold75('item' + str(item) + '.X-ABLabel:' + esc_v(ph['label'])))
            else:
                add('TEL', val, params)
    for i, e in enumerate(p['emails']):
        if not inc.get('work') and e['type'] == 'work':
            continue
        t = e['type'] if e['type'] in ('home', 'work') else ''
        pref = i == 0 and len(p['emails']) > 1
        if v == '2.1':
            add('EMAIL', e['value'], ';INTERNET' + (';' + t.upper() if t else '') + (';PREF' if pref else ''))
        elif v == '3.0':
            add('EMAIL', e['value'], ';TYPE=INTERNET' + (',' + t.upper() if t else '') + (',PREF' if pref else ''))
        else:
            add('EMAIL', e['value'], (';TYPE=' + t if t else '') + (';PREF=1' if pref else ''))
    if inc.get('addresses'):
        for a in p['addrs']:
            if not inc.get('work') and a['type'] == 'work':
                continue
            t = a['type'] if a['type'] in ('home', 'work') else ''
            val = ';'.join(esc_v(x) for x in [a['pobox'], a['ext'], a['street'], a['city'], a['region'], a['postcode'], a['country']])
            if t:
                params = ';' + t.upper() if v == '2.1' else ';TYPE=' + t.upper() if v == '3.0' else ';TYPE=' + t
            else:
                params = ''
            add('ADR', val, params)
    if inc.get('websites'):
        for u in p['urls']:
            add('URL', u['value'])
    if inc.get('birthdays') and p['bday']:
        b = p['bday']
        if b.get('y'):
            add('BDAY', str(b['y']) + pad2(b['m']) + pad2(b['d']) if v == '4.0' else str(b['y']) + '-' + pad2(b['m']) + '-' + pad2(b['d']))
        elif v == '4.0':
            add('BDAY', '--' + pad2(b['m']) + pad2(b['d']))
        elif v == '3.0' and o.get('noYear') == 'apple':
            L.append('BDAY;X-APPLE-OMIT-YEAR=1604:1604-' + pad2(b['m']) + '-' + pad2(b['d']))
        elif v == '3.0':
            add('BDAY', '--' + pad2(b['m']) + '-' + pad2(b['d']))
        else:
            skipped.append('birthday with no year')
    if inc.get('birthdays') and p['anniv'] and p['anniv'].get('y') and v != '2.1':
        an = p['anniv']
        add('ANNIVERSARY' if v == '4.0' else 'X-ANNIVERSARY', str(an['y']) + '-' + pad2(an['m']) + '-' + pad2(an['d']))
    if inc.get('notes') and p['note']:
        add('NOTE', esc_v(p['note']))
    cats = list(p['cats']) if inc.get('labels') else []
    if o.get('extraLabel'):
        add_unique(cats, o['extraLabel'])
    if cats and v != '2.1':
        add('CATEGORIES', ','.join(esc_v(x) for x in cats))
    if v != '2.1' and (p['phonetic'].get('given') or p['phonetic'].get('family')):
        if p['phonetic'].get('given'):
            add('X-PHONETIC-FIRST-NAME', esc_v(p['phonetic']['given']))
        if p['phonetic'].get('family'):
            add('X-PHONETIC-LAST-NAME', esc_v(p['phonetic']['family']))
    if inc.get('photos') and p['photo']:
        photo = p['photo']
        kind = 'PNG' if photo['mime'] == 'image/png' else 'GIF' if photo['mime'] == 'image/gif' else 'JPEG'
        if v == '4.0':
            L.append(fold75('PHOTO:data:' + photo['mime'] + ';base64,' + photo['b64']))
        elif v == '3.0':
            L.append(fold75('PHOTO;ENCODING=b;TYPE=' + kind + ':' + photo['b64']))
        else:
            b64 = photo['b64']
            first = 'PHOTO;ENCODING=BASE64;' + kind + ':'
            L.append(first + b64[:76 - len(first)])
            i = 76 - len(first)
            while i < len(b64):
                L.append('  ' + b64[i:i + 74])
                i += 74
            L.append('')
    if v != '2.1':
        for x in p['extras']:
            L.append(fold75(x['name'] + (';' + x['params'] if x['params'] else '') + ':' + x['value']))
    L.append('END:VCARD')
    return {'text': '\r\n'.join(L) + '\r\n', 'skipped': skipped}


_TYPE_WORDS = {'mobile': 'Mobile', 'home': 'Home', 'work': 'Work', 'main': 'Main', 'fax': 'Work Fax', 'pager': 'Pager', 'other': 'Other'}


def type_word(t):
    return _TYPE_WORDS.get(t) or 'Other'


def _usable(p):
    return [ph for ph in p['phones'] if ph.get('status') != 'lost']


def google_csv(people, o):
    inc = o.get('include') or DEFAULT_INCLUDE
    max_p = 1
    max_e = 1
    max_a = 0
    max_u = 0
    for p in people:
        max_p = max(max_p, len(_usable(p)))
        max_e = max(max_e, len(p['emails']))
        if inc.get('addresses'):
            max_a = max(max_a, len(p['addrs']))
        if inc.get('websites'):
            max_u = max(max_u, len(p['urls']))
    head = ['First Name', 'Middle Name', 'Last Name', 'Phonetic First Name', 'Phonetic Middle Name', 'Phonetic Last Name', 'Name Prefix', 'Name Suffix', 'Nickname', 'File As',
            'Organization Name', 'Organization Title', 'Organization Department', 'Birthday', 'Notes', 'Photo', 'Labels']
    for i in range(1, max_e + 1):
        head += ['E-mail ' + str(i) + ' - Label', 'E-mail ' + str(i) + ' - Value']
    for i in range(1, max_p + 1):
        head += ['Phone ' + str(i) + ' - Label', 'Phone ' + str(i) + ' - Value']
    for i in range(1, max_a + 1):
        s = str(i)
        head += ['Address ' + s + ' - Label', 'Address ' + s + ' - Formatted', 'Address ' + s + ' - Street', 'Address ' + s + ' - City', 'Address ' + s + ' - PO Box',
                 'Address ' + s + ' - Region', 'Address ' + s + ' - Postal Code', 'Address ' + s + ' - Country', 'Address ' + s + ' - Extended Address']
    for i in range(1, max_u + 1):
        head += ['Website ' + str(i) + ' - Label', 'Website ' + str(i) + ' - Value']
    rows = [head]
    for p in people:
        n = p['name']
        cats = list(p['cats']) if inc.get('labels') else []
        if o.get('extraLabel'):
            add_unique(cats, o['extraLabel'])
        row = [n['given'] or (p['display'] if p['noName'] else ''), n['middle'], n['family'], p['phonetic'].get('given') or '', '',
               p['phonetic'].get('family') or '', n['prefix'], n['suffix'],
               ' ::: '.join(p['nick']) if inc.get('nicknames') else '', '', p['org'] if inc.get('work') else '',
               p['title'] if inc.get('work') else '', p['dept'] if inc.get('work') else '',
               iso_date(p['bday']) if inc.get('birthdays') and p['bday'] else '', p['note'] if inc.get('notes') else '', '',
               ' ::: '.join(['* myContacts'] + cats)]
        for i in range(max_e):
            e = p['emails'][i] if i < len(p['emails']) else None
            row += [('Work' if e['type'] == 'work' else 'Home' if e['type'] == 'home' else 'Other') if e else '', e['value'] if e else '']
        phs = _usable(p)
        for i in range(max_p):
            ph = phs[i] if i < len(phs) else None
            row += [(ph['label'] or ('Work Fax' if ph['type'] == 'fax' else type_word(ph['type']))) if ph else '', phone_out(ph, o) if ph else '']
        for i in range(max_a):
            a = p['addrs'][i] if i < len(p['addrs']) else None
            if not a:
                row += ['', '', '', '', '', '', '', '', '']
                continue
            row += [a['label'] or ('Work' if a['type'] == 'work' else 'Home' if a['type'] == 'home' else 'Other'),
                    '\n'.join(x for x in [a['street'], a['city'], a['region'], a['postcode'], a['country']] if x),
                    a['street'], a['city'], a['pobox'], a['region'], a['postcode'], a['country'], a['ext']]
        for i in range(max_u):
            u = p['urls'][i] if i < len(p['urls']) else None
            row += ['Website' if u else '', u['value'] if u else '']
        rows.append(row)
    return csv_text(rows)


OUTLOOK_OUT = ['First Name', 'Middle Name', 'Last Name', 'Title', 'Suffix', 'Nickname', 'E-mail Address', 'E-mail 2 Address', 'E-mail 3 Address',
               'Mobile Phone', 'Home Phone', 'Home Phone 2', 'Business Phone', 'Business Phone 2', 'Primary Phone', 'Other Phone', 'Car Phone', 'Pager', 'Business Fax', 'Home Fax',
               'Company', 'Job Title', 'Department', 'Home Street', 'Home City', 'Home State', 'Home Postal Code', 'Home Country/Region',
               'Business Street', 'Business City', 'Business State', 'Business Postal Code', 'Business Country/Region',
               'Other Street', 'Other City', 'Other State', 'Other Postal Code', 'Other Country/Region', 'Birthday', 'Anniversary', 'Categories', 'Web Page', 'Notes']

_MONTH_NAMES = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
_SLOTS = {'mobile': ['Mobile Phone', 'Other Phone', 'Car Phone'], 'home': ['Home Phone', 'Home Phone 2'], 'work': ['Business Phone', 'Business Phone 2'],
          'main': ['Primary Phone'], 'fax': ['Business Fax', 'Home Fax'], 'pager': ['Pager'], 'other': ['Other Phone', 'Car Phone']}


def outlook_csv(people, o):
    inc = o.get('include') or DEFAULT_INCLUDE
    rows = [OUTLOOK_OUT]
    for p in people:
        r = {}
        extra = []
        n = p['name']
        r['First Name'] = n['given'] or (p['display'] if p['noName'] else '')
        r['Middle Name'] = n['middle']
        r['Last Name'] = n['family']
        r['Title'] = n['prefix']
        r['Suffix'] = n['suffix']
        if inc.get('nicknames'):
            r['Nickname'] = ', '.join(p['nick'])
        es = ['E-mail Address', 'E-mail 2 Address', 'E-mail 3 Address']
        for i, e in enumerate(p['emails']):
            if not inc.get('work') and e['type'] == 'work':
                continue
            if i < 3:
                r[es[i]] = e['value']
            else:
                extra.append('Email: ' + e['value'])
        for ph in p['phones']:
            if (not inc.get('work') and ph['type'] == 'work') or ph.get('status') == 'lost':
                continue
            val = phone_out(ph, o)
            lst = _SLOTS.get(ph['type']) or _SLOTS['other']
            put = False
            for k in lst:
                if not r.get(k):
                    r[k] = val
                    put = True
                    break
            if not put:
                extra.append((ph['label'] or type_word(ph['type'])) + ': ' + val)
        if inc.get('work'):
            r['Company'] = p['org']
            r['Job Title'] = p['title']
            r['Department'] = p['dept']
        if inc.get('addresses'):
            used = set()
            for a in p['addrs']:
                pre = 'Business' if a['type'] == 'work' else 'Home' if a['type'] == 'home' else 'Other'
                if pre == 'Business' and not inc.get('work'):
                    continue
                if pre in used:
                    free = [x for x in ['Home', 'Business', 'Other'] if x not in used]
                    pre = free[0] if free else None
                    if not pre:
                        extra.append('Address: ' + ', '.join(x for x in [a['street'], a['city'], a['postcode']] if x))
                        continue
                used.add(pre)
                r[pre + ' Street'] = a['street']
                r[pre + ' City'] = a['city']
                r[pre + ' State'] = a['region']
                r[pre + ' Postal Code'] = a['postcode']
                r[pre + ' Country/Region'] = a['country']
        if inc.get('birthdays') and p['bday']:
            if p['bday'].get('y'):
                r['Birthday'] = iso_date(p['bday'])
            else:
                extra.append('Birthday: ' + str(p['bday']['d']) + ' ' + _MONTH_NAMES[p['bday']['m'] - 1])
        if inc.get('birthdays') and p['anniv'] and p['anniv'].get('y'):
            r['Anniversary'] = iso_date(p['anniv'])
        cats = list(p['cats']) if inc.get('labels') else []
        if o.get('extraLabel'):
            add_unique(cats, o['extraLabel'])
        r['Categories'] = ';'.join(cats)
        if inc.get('websites') and p['urls']:
            r['Web Page'] = p['urls'][0]['value']
        r['Notes'] = '\n'.join(x for x in [p['note'] if inc.get('notes') else ''] + extra if x)
        rows.append([r.get(h) or '' for h in OUTLOOK_OUT])
    return csv_text(rows)


SHEET_HEAD = ['Name', 'First name', 'Last name', 'Nickname', 'Mobile', 'Home phone', 'Work phone', 'Other numbers', 'Email', 'Other emails', 'Company', 'Job title',
              'Birthday', 'Address', 'Notes', 'Labels', 'Came from']


def sheet_rows(people, o):
    inc = o.get('include') or DEFAULT_INCLUDE
    rows = [SHEET_HEAD]
    for p in people:
        first = {}
        others = []
        for ph in p['phones']:
            if (not inc.get('work') and ph['type'] == 'work') or ph.get('status') == 'lost':
                continue
            slot = 'Mobile' if ph['type'] == 'mobile' else 'Home phone' if ph['type'] == 'home' else 'Work phone' if ph['type'] == 'work' else ''
            val = phone_out(ph, o)
            if slot and not first.get(slot):
                first[slot] = val
            else:
                others.append((ph['label'] or type_word(ph['type'])) + ' ' + val)
        emails = [e['value'] for e in p['emails'] if inc.get('work') or e['type'] != 'work']
        cats = list(p['cats']) if inc.get('labels') else []
        if o.get('extraLabel'):
            add_unique(cats, o['extraLabel'])
        a = p['addrs'][0] if inc.get('addresses') and p['addrs'] else None
        came = []
        for s in p['sources']:
            if s['file'] not in came:
                came.append(s['file'])
        rows.append([p['display'], p['name']['given'], p['name']['family'], ', '.join(p['nick']) if inc.get('nicknames') else '',
                     first.get('Mobile') or '', first.get('Home phone') or '', first.get('Work phone') or '', '; '.join(others),
                     emails[0] if emails else '', '; '.join(emails[1:]), p['org'] if inc.get('work') else '', p['title'] if inc.get('work') else '',
                     iso_date(p['bday']) if inc.get('birthdays') and p['bday'] else '',
                     ', '.join(x for x in [a['street'], a['city'], a['region'], a['postcode'], a['country']] if x).replace('\n', ', ') if a else '',
                     p['note'] if inc.get('notes') else '', ', '.join(cats), ', '.join(came)])
    return rows


# Where the file is going decides its format and its small print.
DESTINATIONS = [
    {'id': 'iphone', 'label': 'iPhone or iCloud', 'format': 'vcard', 'version': '3.0', 'noYear': 'apple', 'photos': True, 'file': 'contacts-for-iphone.vcf'},
    {'id': 'android', 'label': 'Android or Google', 'format': 'vcard', 'version': '3.0', 'noYear': 'dashes', 'photos': True, 'file': 'contacts-for-android.vcf'},
    {'id': 'outlook', 'label': 'Outlook', 'format': 'outlook', 'file': 'contacts-for-outlook.csv'},
    {'id': 'google', 'label': 'Google Contacts CSV', 'format': 'google', 'file': 'contacts-for-google.csv'},
    {'id': 'sheet', 'label': 'Spreadsheet', 'format': 'xlsx', 'file': 'contacts.xlsx'},
    {'id': 'oldphone', 'label': 'Old phone or car', 'format': 'vcard', 'version': '2.1', 'noYear': 'skip', 'photos': False, 'file': 'contacts-for-old-phone.vcf'},
    {'id': 'csv', 'label': 'Plain CSV', 'format': 'csv', 'file': 'contacts.csv'},
    {'id': 'vcard4', 'label': 'vCard 4.0', 'format': 'vcard', 'version': '4.0', 'noYear': 'dashes', 'photos': True, 'file': 'contacts.vcf'},
    {'id': 'mailing', 'label': 'Mailing list', 'format': 'mailing', 'file': 'mailing-list.csv'},
    {'id': 'birthdays', 'label': 'Birthday calendar', 'format': 'ics', 'file': 'birthdays.ics'},
]
DEST = {d['id']: d for d in DESTINATIONS}
CONTACT_FORMATS = {'vcard', 'google', 'outlook', 'csv', 'xlsx'}


def _plural(n, one, many=None):
    return '%d %s' % (n, one if n == 1 else (many or one + 's'))


def ics_esc(s):
    return str(s).replace('\\', '\\\\').replace(';', '\\;').replace(',', '\\,').replace('\r\n', '\\n').replace('\n', '\\n')


def _possessive(name):
    return name + "'s birthday"


def birthdays_ics(people, o):
    """A calendar of everyone's birthdays, once a year, for any calendar app.
    o: {reminder: '' | 'day' (9am on the day) | 'before' (9am the day before),
    stamp: the DTSTAMP to write (now, unless given)}."""
    stamp = o.get('stamp') or datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Putting you through//Birthdays//EN', 'CALSCALE:GREGORIAN', 'METHOD:PUBLISH', 'X-WR-CALNAME:Birthdays']
    n = 0
    for p in people:
        b = p.get('bday')
        if not b:
            continue
        y = b['y'] or 2000
        leap = b['m'] == 2 and b['d'] == 29
        n += 1
        uid = '%x%x' % (crc32(utf8_encode(p['id'] + '|' + iso_date(b))), crc32(utf8_encode(p['display'])))
        lines += ['BEGIN:VEVENT', 'UID:birthday-' + uid + '@putting-you-through.invalid', 'DTSTAMP:' + stamp,
                  'DTSTART;VALUE=DATE:' + str(y) + pad2(b['m']) + pad2(b['d']), 'RRULE:FREQ=YEARLY' + (';BYMONTH=2;BYMONTHDAY=-1' if leap else ''),
                  fold75('SUMMARY:' + ics_esc(_possessive(p['display'])))]
        if b['y']:
            lines.append('DESCRIPTION:Born ' + str(b['y']))
        lines.append('TRANSP:TRANSPARENT')
        if o.get('reminder') in ('day', 'before'):
            lines += ['BEGIN:VALARM', 'ACTION:DISPLAY', fold75('DESCRIPTION:' + ics_esc(_possessive(p['display']))),
                      'TRIGGER:' + ('PT9H' if o['reminder'] == 'day' else '-PT15H'), 'END:VALARM']
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return {'text': '\r\n'.join(lines) + '\r\n', 'count': n}


def mailing_csv(people, o):
    """Names and emails only, the way newsletter and mail-merge tools import them."""
    rows = [['Email Address', 'First Name', 'Last Name', 'Name', 'Labels']]
    n = 0
    for p in people:
        e = next((x for x in p['emails'] if x['status'] != 'invalid'), None)
        if not e:
            continue
        cats = list(p['cats'])
        if o.get('extraLabel'):
            add_unique(cats, o['extraLabel'])
        rows.append([e['value'], p['name'].get('given') or '', p['name'].get('family') or '', p['display'], ', '.join(cats)])
        n += 1
    return {'text': csv_text(rows), 'count': n}


def safe_name(s):
    t = trim(sub(r'\s+', ' ', sub(r'[^a-z0-9 ._-]+', ' ', fold(s), 'g'), 'g'))
    return ' '.join(cap_word(w) for w in t.split(' '))[:60] if t else 'Contact'


def export_people(people, o):
    """Writes the people out for a destination. o: {dest, include, phoneStyle,
    home, extraLabel, split: 'one'|'each'|number, fileName, version}. Returns
    {files: [{name, mime, data}], notes, count}."""
    d = DEST.get(o.get('dest')) or DEST['iphone']
    lst = [p for p in people if not p['omit']]
    inc = dict(DEFAULT_INCLUDE)
    inc.update(o.get('include') or {})
    if d.get('photos') is False and not (o.get('include') and o['include'].get('photos')):
        inc['photos'] = False
    opts = {'version': o.get('version') or d.get('version'), 'noYear': d.get('noYear'), 'include': inc, 'phoneStyle': o.get('phoneStyle') or 'international',
            'home': o.get('home') or 'GB', 'extraLabel': o.get('extraLabel') or ''}
    files = []
    notes = []
    base = sub(r'\.[a-z0-9]+$', '', o.get('fileName') or d['file'], 'i')
    if d['format'] == 'vcard':
        cards = []
        for p in lst:
            r = vcard(p, opts)
            for s in r['skipped']:
                notes.append(p['display'] + ': ' + s + ' left out')
            cards.append({'p': p, 'text': r['text']})
        split_how = o.get('split') or 'one'
        if split_how == 'each':
            used = set()
            for c in cards:
                nm = safe_name(c['p']['display'])
                k = nm.lower()
                n = 2
                while k in used:
                    k = (nm + ' ' + str(n)).lower()
                    n += 1
                used.add(k)
                files.append({'name': (nm + ' ' + str(n - 1) if n > 2 else nm) + '.vcf', 'mime': 'text/vcard', 'data': utf8_encode(c['text'])})
        elif isinstance(split_how, int) and not isinstance(split_how, bool) and split_how > 0 and len(cards) > split_how:
            for i in range(0, len(cards), split_how):
                files.append({'name': base + '-' + str(i // split_how + 1) + '.vcf', 'mime': 'text/vcard',
                              'data': utf8_encode(''.join(c['text'] for c in cards[i:i + split_how]))})
        else:
            files.append({'name': base + '.vcf', 'mime': 'text/vcard', 'data': utf8_encode(''.join(c['text'] for c in cards))})
    elif d['format'] == 'google':
        files.append({'name': base + '.csv', 'mime': 'text/csv', 'data': utf8_encode(google_csv(lst, opts))})
    elif d['format'] == 'outlook':
        files.append({'name': base + '.csv', 'mime': 'text/csv', 'data': utf8_encode('\ufeff' + outlook_csv(lst, opts))})
    elif d['format'] == 'csv':
        files.append({'name': base + '.csv', 'mime': 'text/csv', 'data': utf8_encode('\ufeff' + csv_text(sheet_rows(lst, opts)))})
    elif d['format'] == 'xlsx':
        files.append({'name': base + '.xlsx', 'mime': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                      'data': write_xlsx('Contacts', sheet_rows(lst, opts))})
    elif d['format'] == 'mailing':
        ml = mailing_csv(lst, opts)
        if ml['count'] < len(lst):
            notes.append(_plural(len(lst) - ml['count'], 'person', 'people') + ' with no email')
        files.append({'name': base + '.csv', 'mime': 'text/csv', 'data': utf8_encode('\ufeff' + ml['text'])})
        return {'files': files, 'notes': notes, 'count': ml['count']}
    elif d['format'] == 'ics':
        ics = birthdays_ics(lst, {'reminder': o.get('reminder') or '', 'stamp': o.get('stamp')})
        if ics['count'] < len(lst):
            notes.append(_plural(len(lst) - ics['count'], 'person', 'people') + ' with no birthday')
        files.append({'name': base + '.ics', 'mime': 'text/calendar', 'data': utf8_encode(ics['text'])})
        return {'files': files, 'notes': notes, 'count': ics['count']}
    return {'files': files, 'notes': notes, 'count': len(lst)}


def changes_csv(people):
    """A record of everything changed, merged and flagged, for the person to keep."""
    rows = [['Contact', 'What', 'Was', 'Now', 'Why']]
    for p in people:
        if p['merged']:
            rows.append([p['display'], 'merged', '; '.join(s['file'] + ' ' + s['where'] for s in p['sources']), str(len(p['cardIds'])) + ' cards into one', ''])
        for c in p['changes']:
            rows.append([p['display'], c['what'], c['from'], c.get('to') or '(removed)', c['why']])
        for c in p['problems']:
            rows.append([p['display'], 'to check', c.get('value') or '', '', c['msg']])
        if p['omit']:
            rows.append([p['display'], 'left out', '', '', 'you chose to leave this contact out'])
    return '\ufeff' + csv_text(rows)


def template_csv():
    """The blank list to fill in for people starting from scratch."""
    return csv_text([['First name', 'Last name', 'Mobile', 'Home phone', 'Work phone', 'Email', 'Company', 'Job title', 'Birthday', 'Notes', 'Label'],
                     ['Ada', 'Example', '07700 900001', '', '', 'ada@example.com', '', '', '1999-04-01', "Met at freshers' fair", 'Society']])
