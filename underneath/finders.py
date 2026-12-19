"""Finding personal details in text.

An exact port of the app's app/src/model-text.js: the check-digit formulas,
the kinds of detail and the purposes, every finder, findAll with its rules
for overlapping finds, and the reading of statement lines. Given the same
text and options, these functions return the same finds in the same order,
with the same positions and words. The regular expressions are the app's
own, copied character for character and translated by ``js.jsre``.

A find is a dict: ``{'kind', 'start', 'end', 'why', 'text'}``. Positions are
UTF-16 code units in the app and code points here, which agree for any text
without characters beyond U+FFFF (``js.to_units`` makes them agree always).
"""

import functools
import re

from . import js
from .js import all_matches, is_space, trim, trim_start

VERSION = 1

_rx = functools.lru_cache(maxsize=1024)(js.jsre)

# Helvetica widths in thousandths of an em (Adobe's published metrics), used
# to share a run of text's measured width out between its letters.
HELV = dict(zip(
    ' !"#$%&\'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_`abcdefghijklmnopqrstuvwxyz{|}~',
    [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
     556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556, 1015,
     667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611,
     278, 278, 278, 469, 556, 333,
     556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500,
     334, 260, 334, 584]))


def char_width(ch):
    if ch in HELV:
        return HELV[ch]
    if is_space(ch):
        return 278
    if ch in ('£', '€'):
        return 556
    if 'A' <= ch <= 'Z' or '\xc0' <= ch <= '\xde':
        return 667
    return 556


def digits_only(s):
    return re.sub('[^0-9]+', '', s)


def luhn_valid(num):
    d = digits_only(num)
    if len(d) < 12 or len(d) > 19:
        return False
    total = 0
    for i in range(len(d)):
        n = ord(d[len(d) - 1 - i]) - 48
        if i % 2 == 1:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return total % 10 == 0


IBAN_LENGTHS = {'AD': 24, 'AT': 20, 'BE': 16, 'BG': 22, 'CH': 21, 'CY': 28, 'CZ': 24, 'DE': 22, 'DK': 18, 'EE': 20, 'ES': 24,
                'FI': 18, 'FR': 27, 'GB': 22, 'GI': 23, 'GR': 27, 'HR': 21, 'HU': 28, 'IE': 22, 'IS': 26, 'IT': 27, 'LI': 21,
                'LT': 20, 'LU': 20, 'LV': 21, 'MC': 27, 'MT': 31, 'NL': 18, 'NO': 15, 'PL': 28, 'PT': 25, 'RO': 24, 'SE': 24,
                'SI': 19, 'SK': 24, 'SM': 27}


def iban_valid(raw):
    s = _rx(r'\s+').sub('', raw).upper()
    if not _rx(r'^[A-Z]{2}\d{2}[A-Z0-9]+$').search(s):
        return False
    want = IBAN_LENGTHS.get(s[:2])
    if (len(s) != want) if want else (len(s) < 15 or len(s) > 34):
        return False
    rem = 0
    for ch in s[4:] + s[:4]:
        for dch in (str(ord(ch) - 55) if 'A' <= ch <= 'Z' else ch):
            rem = (rem * 10 + ord(dch) - 48) % 97
    return rem == 1


def nhs_valid(raw):
    d = digits_only(raw)
    if len(d) != 10:
        return False
    total = sum((ord(d[i]) - 48) * (10 - i) for i in range(9))
    check = 11 - total % 11
    if check == 11:
        check = 0
    if check == 10:
        return False
    return check == ord(d[9]) - 48


def ni_valid(raw):
    s = _rx(r'\s+').sub('', raw).upper()
    if not _rx(r'^[A-Z]{2}\d{6}[A-D]$').search(s):
        return False
    if s[0] in 'DFIQUV' or s[1] in 'DFIOQUV':
        return False
    return s[:2] not in ('BG', 'GB', 'KN', 'NK', 'NT', 'TN', 'ZZ')


MONTHS = 'jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april|june|july|august|september|october|november|december'
DATE_SRC = (r'(?:\d{1,2}[\/.\-]\d{1,2}[\/.\-]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}(?:st|nd|rd|th)?\s+(?:' + MONTHS +
            r')\.?,?\s+\d{2,4}|(?:' + MONTHS + r')\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})')


def _kind(id_, label, short, reason):
    return {'id': id_, 'label': label, 'short': short, 'reason': reason}


# Each kind of detail the finders can look for, in order of priority.
KINDS = [
    _kind('word', 'Your own words to hide', 'Your words', 'Listed'),
    _kind('covered', 'Already blacked out, but still in the file', 'Under a box', 'Covered'),
    _kind('txn', 'What payments on a statement were for', 'Payment description', 'Payment'),
    _kind('email', 'Email addresses', 'Email', 'Email'),
    _kind('iban', 'IBANs (checked with the bank formula)', 'IBAN', 'IBAN'),
    _kind('card', 'Card numbers (checked with the card formula)', 'Card number', 'Card'),
    _kind('cardend', 'Last four digits of a card or account', 'Ending digits', 'Card'),
    _kind('sortcode', 'Sort codes', 'Sort code', 'Bank'),
    _kind('account', 'Bank account numbers', 'Account number', 'Bank'),
    _kind('ni', 'National Insurance numbers', 'NI number', 'NI'),
    _kind('nhs', 'NHS numbers (checked with the NHS formula)', 'NHS number', 'NHS'),
    _kind('dob', 'Dates of birth', 'Date of birth', 'DOB'),
    _kind('phone', 'Phone numbers', 'Phone', 'Phone'),
    _kind('ref', 'Numbers with a label (customer, policy, employee, student, passport...)', 'Reference', 'Ref'),
    _kind('postcode', 'Postcodes', 'Postcode', 'Address'),
    _kind('address', 'Address lines above a postcode', 'Address', 'Address'),
    _kind('name', 'Names after Mr, Ms, Dr, Dear or Name:', 'Name', 'Name'),
    _kind('money', 'Amounts of money', 'Amount', 'Amount'),
    _kind('date', 'Every date', 'Date', 'Date'),
    _kind('url', 'Web addresses', 'Link', 'Link'),
    _kind('ip', 'IP addresses', 'IP address', 'IP'),
]
KIND_BY_ID = {k['id']: k for k in KINDS}
PRIORITY = {k['id']: i for i, k in enumerate(KINDS)}

_BANK = ['word', 'email', 'iban', 'card', 'cardend', 'sortcode', 'account']
# What the document is for decides what must stay readable.
PURPOSES = [
    {'id': 'landlord', 'label': 'Proof of income, funds or address (a landlord, letting agent or visa office)',
     'short': 'Proof for a landlord or agent', 'kinds': _BANK + ['ni', 'nhs', 'dob', 'phone', 'ref'], 'statement': 'spending',
     'note': 'Your name, address, dates and amounts stay readable, because that is what they are checking. Account numbers and what you spent money on are hidden.'},
    {'id': 'official', 'label': 'One detail for an employer, university or council', 'short': 'For an employer or university',
     'kinds': _BANK + ['nhs', 'dob', 'phone', 'ref'], 'statement': 'all',
     'note': 'Keeps your name and NI number readable for payroll and admissions checks; hides bank details and every transaction description.'},
    {'id': 'public', 'label': 'Sharing with people you do not know (a forum, a group chat, a complaint)', 'short': 'Sharing widely',
     'kinds': _BANK + ['ni', 'nhs', 'dob', 'phone', 'ref', 'postcode', 'address', 'name', 'url', 'ip'], 'statement': 'all',
     'note': 'Hides everything that could identify you or anyone named, including addresses and names.'},
    {'id': 'anonymise', 'label': 'Anonymising for coursework, a case study or research', 'short': 'Anonymising',
     'kinds': _BANK + ['ni', 'nhs', 'dob', 'phone', 'ref', 'postcode', 'address', 'name', 'date', 'url', 'ip'], 'statement': 'none',
     'note': 'Hides people, places, contact details and dates so a reader cannot work out who is involved.'},
]
PURPOSE_BY_ID = {p['id']: p for p in PURPOSES}


def kinds_for_purpose(id_):
    p = PURPOSE_BY_ID.get(id_) if isinstance(id_, str) else None
    p = p or PURPOSES[0]
    return {k['id']: k['id'] in p['kinds'] for k in KINDS}


def _before(text, i, n):
    return text[max(0, i - n):i]


def _after(text, i, n):
    return text[i:min(len(text), i + n)]


def trim_match(text, start, end):
    while end > start and (is_space(text[end - 1]) or text[end - 1] in ',.;:)-'):
        end -= 1
    while start < end and (is_space(text[start]) or text[start] == '('):
        start += 1
    return start, end


def _find(kind, start, end, why):
    return {'kind': kind, 'start': start, 'end': end, 'why': why}


def word_variants(entry):
    """Ways a listed name might appear: "Mira Okafor", "Okafor, Mira",
    "M. Okafor", "M Okafor" and "M.Okafor" (any case)."""
    e = _rx(r'\s+').sub(' ', trim(js.string(entry) if js.truthy(entry) else ''))
    if not e:
        return []
    out = [{'text': e, 'whole': True}]
    parts = e.split(' ')
    if 2 <= len(parts) <= 3 and all(_rx(r"^[A-Z][a-z'’\-]+$").search(p) for p in parts):
        first, last = parts[0], parts[-1]
        for t in (last + ', ' + first, first[0] + '. ' + last, first[0] + ' ' + last, first[0] + '.' + last):
            out.append({'text': t, 'whole': True})
    return out


def find_words(text, words):
    out = []
    for entry in words or []:
        shown = js.string(entry)
        for v in word_variants(entry):
            src = r'[\s\u00a0]+'.join(js.escape_re(p) for p in v['text'].split(' '))
            rx = _rx('(?<![A-Za-z0-9])' + src + '(?![A-Za-z0-9])', 'gi')
            why = 'On your list' if v['text'] == entry else 'Another way of writing "' + shown + '"'
            out.extend(_find('word', m.start(), m.end(), why) for m in all_matches(rx, text))
    return out


def find_emails(text, page=None):
    return [_find('email', m.start(), m.end(), 'An email address')
            for m in all_matches(_rx(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}'), text)]


def find_phones(text, page=None):
    out = []
    uk = _rx(r'(?<![\d+\w])(?:(?:\+|00)44[\s\-]?(?:\(0\)[\s\-]?)?|\(?0)(?:\d[\s\-)]?){8,10}\d(?![\d])')
    for m in all_matches(uk, text):
        s, e = trim_match(text, m.start(), m.end())
        raw = text[s:e]
        d = digits_only(raw)
        if d.startswith('0044'):
            d = d[4:]
        elif d.startswith('44') and _rx(r'^\s*(\+|00)').search(raw):
            d = d[2:]
        if d.startswith('0'):
            d = d[1:]
        if len(d) < 9 or len(d) > 10 or not _rx('^[1237]').search(d) or '\n' in raw:
            continue
        out.append(_find('phone', s, e, 'A UK phone number'))
    intl = _rx(r'(?<![\d\w+])\+(?!44)[1-9]\d{0,2}(?:[\s\-]?\(?\d{1,4}\)?){2,5}(?![\d])')
    for m in all_matches(intl, text):
        d = digits_only(m.group(0))
        if len(d) < 8 or len(d) > 15 or '\n' in m.group(0):
            continue
        out.append(_find('phone', m.start(), m.end(), 'An international phone number'))
    return out


POSTCODE_RE = _rx(r'(?<![A-Za-z0-9])(?:GIR ?0AA|[A-PR-UWYZ](?:[A-HK-Y]?\d[A-Z\d]?|\d[A-HJKPSTUW]?) ?\d[ABD-HJLNP-UW-Z]{2})(?![A-Za-z0-9])')


def find_postcodes(text, page=None):
    return [_find('postcode', m.start(), m.end(), 'A UK postcode') for m in all_matches(POSTCODE_RE, text)]


def address_tail(t):
    """The longest end part of some text that reads as an address line, so
    "She lives at 14 Larch Row, Hove" gives "14 Larch Row, Hove"."""
    for m in all_matches(_rx(r'\S+'), t):
        cand = _rx(r',?\s*$').sub('', t[m.start():], count=1)
        if cand and looks_like_address_line(cand):
            return t[m.start():]
    return ''


def line_bounds(text, i):
    s = js.last_index_of(text, '\n', i - 1) + 1
    e = text.find('\n', i)
    return s, (len(text) if e < 0 else e)


_TITLE = r'^(mr|mrs|ms|miss|mx|dr|prof)\b'


def looks_like_address_line(line):
    t = trim(line)
    if not t or len(t) > 48:
        return False
    if _rx(r'[@:]|£|\d+\.\d{2}').search(t):
        return False
    if _rx(r'^(dear|to|from|re|date|page|statement|account|sort|tel|phone|email)\b', 'i').search(t):
        return False
    if _rx(r'^\d+[a-z]?\s+\S', 'i').search(t) or _rx(r'^(flat|apartment|apt|unit|room)\s', 'i').search(t):
        return True
    words = [w for w in _rx(r'\s+').split(t.replace(',', ' ')) if w]
    if len(words) > 6:
        return False
    word = _rx(r"^[A-Z][A-Za-z'’\-]*$|^[A-Z]{2,}$|^&$|^(?:upon|on|the|of|in|by|under)$")
    return all(word.search(w) for w in words)


def find_addresses(text, page=None):
    """An address is usually the lines just above a postcode, or the part of
    the same line before it ("14 Larch Row, Brighton BN1 4QT")."""
    if page is not None and page.get('lines') is not None and page.get('boxes') is not None:
        return _find_addresses_on_page(text, page)
    out = []
    for m in all_matches(POSTCODE_RE, text):
        ls, _ = line_bounds(text, m.start())
        tail = address_tail(text[ls:m.start()])
        if _rx(r'\S').search(tail):
            out.append(_find('address', m.start() - len(tail), m.end(), 'The address with this postcode'))
        else:
            out.append(_find('address', m.start(), m.end(), 'The postcode of an address'))
        cur = ls
        for _ in range(4):
            if not cur > 0:
                break
            ps, pe = line_bounds(text, cur - 1)
            line = text[ps:pe]
            if not looks_like_address_line(line) or _rx(_TITLE, 'i').search(trim(line)):
                break
            off = len(line) - len(trim_start(line))
            a, b = trim_match(text, ps + off, pe)
            if b > a:
                out.append(_find('address', a, b, 'A line of the address above ' + m.group(0)))
            cur = ps
    return out


def _find_addresses_on_page(text, page):
    """On a laid-out page the lines of an address sit directly above the
    postcode, starting at the same left edge, even beside another block."""
    out = []
    boxes, lines = page['boxes'], page['lines']

    def chunks_of(L):
        t = text[L['start']:L['end']]
        res = []
        for m in all_matches(_rx(r'\S+(?: {1,2}\S+)*'), t):
            s = L['start'] + m.start()
            x = None
            for i in range(s, s + len(m.group(0))):
                if i < len(boxes) and boxes[i]:
                    x = boxes[i][0]
                    break
            res.append({'s': s, 'e': s + len(m.group(0)), 't': m.group(0), 'x': x})
        return res

    for m in all_matches(POSTCODE_RE, text):
        li = next((k for k, L in enumerate(lines) if L['start'] <= m.start() < L['end']), -1)
        if li < 0:
            continue
        chunk = next((c for c in chunks_of(lines[li]) if c['s'] <= m.start() < c['e']), None)
        if not chunk or chunk['x'] is None:
            continue
        tail = address_tail(text[chunk['s']:m.start()])
        if _rx(r'\S').search(tail):
            out.append(_find('address', m.start() - len(tail), m.end(), 'The address with this postcode'))
        else:
            out.append(_find('address', m.start(), m.end(), 'The postcode of an address'))
        y, size, x0 = lines[li]['y'], lines[li].get('size') or 10, chunk['x']
        for _ in range(4):
            best = None
            for k in range(li - 1, -1, -1):
                L = lines[k]
                if L['y'] <= y:
                    continue
                if L['y'] - y > size * 2.3:
                    break
                c = next((c for c in chunks_of(L) if c['x'] is not None and abs(c['x'] - x0) < max(4, size * 0.6)), None)
                if c:
                    best = (c, L)
                    break
            if not best or not looks_like_address_line(best[0]['t']) or _rx(_TITLE, 'i').search(trim(best[0]['t'])):
                break
            out.append(_find('address', best[0]['s'], best[0]['e'], 'A line of the address above ' + m.group(0)))
            y = best[1]['y']
    return out


def find_sort_codes(text, page=None):
    out = []
    for m in all_matches(_rx(r'(?<![\d\-\/.])\d{2}[\- ]\d{2}[\- ]\d{2}(?![\d\-\/.])'), text):
        pre, post = _before(text, m.start(), 36), _after(text, m.end(), 40)
        if _rx(r'sort\s*code|s\/c\b|\bsort\b', 'i').search(pre) or _rx(r'^\D{0,25}\b\d{8}\b').search(post):
            why = 'Labelled as a sort code' if _rx('sort', 'i').search(pre) else 'Six digits followed by an account number'
            out.append(_find('sortcode', m.start(), m.end(), why))
    for m in all_matches(_rx(r'(sort\s*code|s\/c)\s*(?:no\.?|number)?\s*[:#]?\s*(\d{6})(?!\d)', 'gi'), text):
        s = m.end() - 6
        out.append(_find('sortcode', s, s + 6, 'Labelled as a sort code'))
    return out


def find_accounts(text, page=None):
    out = []
    for m in all_matches(_rx(r'(?<![\d\-\/.,£])(\d{8}|\d{4} \d{4})(?![\d\/]|[.,]\d)'), text):
        pre = _before(text, m.start(), 44)
        near = _rx(r'(account|acc(?:t)?\.?\s*(?:no|number)|a\/c)\b[^\n]{0,30}$', 'i').search(pre)
        after_sort = _rx(r'\d{2}[\- ]\d{2}[\- ]\d{2}\D{0,22}$').search(pre)
        if near or after_sort:
            out.append(_find('account', m.start(), m.end(), 'Labelled as an account number' if near else 'Eight digits after a sort code'))
    return out


def find_cards(text, page=None):
    out = []
    for m in all_matches(_rx(r'(?<![\d\-])(?:\d[ \-]?){12,18}\d(?![\d])'), text):
        d = digits_only(m.group(0))
        if len(d) < 13 or not _rx('^[2-6]').search(d) or not luhn_valid(d) or '\n' in m.group(0):
            continue
        out.append(_find('card', m.start(), m.end(), 'Passes the card number check (Luhn)'))
    for m in all_matches(_rx(r'(?:[*xX•·]{4}[ \-]?){1,3}[*xX•·]{0,4}[ \-]?\d{4}(?!\d)'), text):
        out.append(_find('cardend', m.start(), m.end(), 'The end of a card number'))
    rx = _rx(r'\b(card|ending)\s*(?:no\.?|number)?\s*(?:ending\s*(?:in)?)?\s*[:#]?\s*(\d{4})(?!\d)', 'gi')
    for m in all_matches(rx, text):
        if not _rx('ending', 'i').search(m.group(0)):
            continue
        s = m.end() - 4
        out.append(_find('cardend', s, s + 4, 'The end of a card number'))
    return out


def find_ibans(text, page=None):
    out = []
    for m in all_matches(_rx(r'(?<![A-Z0-9])[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}(?![A-Z0-9])'), text):
        s = m.group(0)
        # Trim trailing words that ran into the match until the number checks out.
        while len(s) > 15 and not iban_valid(s):
            s = s[:-1]
            if s.endswith(' '):
                s = s[:-1]
        if iban_valid(s):
            out.append(_find('iban', m.start(), m.start() + len(s), 'Passes the IBAN check digits'))
    return out


def find_ni(text, page=None):
    return [_find('ni', m.start(), m.end(), 'In the National Insurance number format')
            for m in all_matches(_rx(r'(?<![A-Za-z0-9])[A-Z]{2} ?\d{2} ?\d{2} ?\d{2} ?[A-D](?![A-Za-z0-9])'), text)
            if ni_valid(m.group(0))]


def find_nhs(text, page=None):
    return [_find('nhs', m.start(), m.end(), 'Labelled NHS and passes the NHS check digit')
            for m in all_matches(_rx(r'(?<![\d])\d{3}[ \-]?\d{3}[ \-]?\d{4}(?![\d])'), text)
            if nhs_valid(m.group(0)) and _rx('NHS', 'i').search(_before(text, m.start(), 40))]


def find_dob(text, page=None):
    rx = _rx(r'(date\s+of\s+birth|d\.?\s?o\.?\s?b\.?|born(?:\s+on)?|birth\s*date)\s*[:\-]?\s*(?:(?:is|was)\s+)?(' + DATE_SRC + ')', 'gi')
    return [_find('dob', m.end() - len(m.group(2)), m.end(), 'A date next to "' + trim(m.group(1)) + '"')
            for m in all_matches(rx, text)]


REF_LABELS = (r'customer|membership|member|policy|reference|ref|employee|employer|payroll|staff|student|candidate|application|'
              r'applicant|passport|driving\s+licen[cs]e|licence|utr|unique\s+taxpayer\s+reference|tax\s+reference|paye\s+reference|'
              r'works|personnel|patient|claim|tenant|tenancy|roll|registration|matriculation|booking|loan|mortgage|agreement|contract|case')


def find_refs(text, page=None):
    out = []
    rx = _rx(r'\b(' + REF_LABELS + r')\s*(?:number|no\.?|num|id|ref(?:erence)?|code)?\s*[:#.]?\s*(?:is\s+)?([A-Z0-9](?:[A-Z0-9\/\-]|(?<=\d) (?=\d)){3,24})(?![A-Za-z0-9])', 'gi')
    for m in all_matches(rx, text):
        v = m.group(2)
        if not _rx(r'\d').search(v) or _rx(r'^\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}$').search(v) or _rx(r'^(19|20)\d{2}$').search(v):
            continue
        s = m.end() - len(v)
        out.append(_find('ref', s, s + len(v), 'A number labelled "' + _rx(r'\s+').sub(' ', m.group(1)) + '"'))
    return out


NOT_NAME = _rx(r'^(Account|Statement|Page|Number|No|Date|Ref|Reference|Address|Tel|Telephone|Phone|Mobile|Email|Sort|Card|Balance|Continued|Customer|Payslip|Employee|Tenant|Re|Subject|From|To|Dear)$')
NAME = r"[A-Z][a-z'’\-]+(?:[ \-][A-Z][a-z'’\-]+){0,2}"


def trim_name(s):
    parts = _rx(r'(\s+)').split(s)
    while len(parts) > 2 and NOT_NAME.search(parts[-1]):
        del parts[-2:]
    return ''.join(parts)


def find_names(text, page=None):
    out = []
    for m in all_matches(_rx(r'\b(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof)\.?[ \t]+(?:[A-Z]\.?[ \t]+)?' + NAME), text):
        t = trim_name(m.group(0))
        if _rx(r'^(?:Mr|Mrs|Ms|Miss|Mx|Dr|Prof)\.?$').search(trim(t)):
            continue
        out.append(_find('name', m.start(), m.start() + len(t), 'A name after a title'))
    for m in all_matches(_rx(r'\bDear\s+(' + NAME + ')'), text):
        if _rx('^(Sir|Madam|Sirs|All|Team|Colleague)').search(m.group(1)):
            continue
        s = m.end() - len(m.group(1))
        out.append(_find('name', s, s + len(trim_name(m.group(1))), 'The person a letter is addressed to'))
    labelled = _rx(r'\b(?:Name|Full name|Employee|Employee name|Account name|Account holder|Tenant|Signed by)\s*:\s*((?:Mr|Mrs|Ms|Miss|Dr)\.?\s+)?(' + NAME + ')')
    for m in all_matches(labelled, text):
        s = m.end() - len(m.group(2))
        out.append(_find('name', s, s + len(trim_name(m.group(2))), 'Labelled as a name'))
    return out


def find_money(text, page=None):
    rx = _rx(r'(?:[£$€]\s?\d{1,3}(?:,\d{3})*(?:\.\d{2})?|(?<![\d.,])\d{1,3}(?:,\d{3})*\.\d{2}(?![\d]))')
    return [_find('money', m.start(), m.end(), 'An amount of money') for m in all_matches(rx, text)]


def find_dates(text, page=None):
    out = [_find('date', m.start(), m.end(), 'A date') for m in all_matches(_rx(r'(?<![\d])' + DATE_SRC + r'(?![\d])', 'gi'), text)]
    rx = _rx(r'(?<![\d])\d{1,2}\s+(?:' + MONTHS + r')\b(?!\s+\d)', 'gi')
    return out + [_find('date', m.start(), m.end(), 'A date') for m in all_matches(rx, text)]


def find_urls(text, page=None):
    out = []
    for m in all_matches(_rx(r'''\bhttps?:\/\/[^\s<>"')]+|\bwww\.[^\s<>"')]+''', 'gi'), text):
        s, e = trim_match(text, m.start(), m.end())
        out.append(_find('url', s, e, 'A web address'))
    return out


def find_ips(text, page=None):
    rx = _rx(r'(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])')
    return [_find('ip', m.start(), m.end(), 'An IP address') for m in all_matches(rx, text)]


FINDERS = {
    'email': find_emails, 'phone': find_phones, 'postcode': find_postcodes, 'address': find_addresses,
    'sortcode': find_sort_codes, 'account': find_accounts, 'card': find_cards, 'cardend': find_cards, 'iban': find_ibans,
    'ni': find_ni, 'nhs': find_nhs, 'dob': find_dob, 'ref': find_refs, 'name': find_names, 'money': find_money,
    'date': find_dates, 'url': find_urls, 'ip': find_ips,
}


def normalise_for_keep(s):
    return trim(_rx(r'\s+').sub(' ', s.lower()))


def find_all(text, opts=None):
    """Run every switched-on finder over one block of text. Returns finds
    sorted by position, with exact duplicates and finds inside a
    higher-priority find removed. ``opts`` takes kinds, words, keep and page."""
    opts = opts or {}
    on = opts.get('kinds')
    if on is None:
        on = kinds_for_purpose('landlord')
    raw = []
    if on.get('word') is not False:
        raw += find_words(text, opts.get('words') or [])
    done = set()
    for k in KINDS:
        fn = FINDERS.get(k['id'])
        if k['id'] == 'word' or not js.truthy(on.get(k['id'])) or not fn or fn in done:
            continue
        done.add(fn)
        raw += [f for f in fn(text, opts.get('page')) if js.truthy(on.get(f['kind']))]
    keep = [k for k in (normalise_for_keep(js.string(x)) for x in opts.get('keep') or []) if k]
    raw = [f for f in raw if f['end'] > f['start']]
    for f in raw:
        f['text'] = text[f['start']:f['end']]
    if keep:
        def kept(f):
            t = normalise_for_keep(f['text'])
            return any(t == k or (len(k) > 3 and k in t and f['kind'] != 'word') for k in keep)
        raw = [f for f in raw if not kept(f)]
    raw.sort(key=lambda f: (f['start'], -(f['end'] - f['start']), PRIORITY.get(f['kind'], -1)))
    out = []
    for f in raw:
        if any(g['start'] <= f['start'] and g['end'] >= f['end'] and
               (PRIORITY.get(g['kind'], -1) <= PRIORITY.get(f['kind'], -1) or g['start'] < f['start'] or g['end'] > f['end'])
               for g in out):
            continue
        out.append(f)
    return out


# ------------------------------------------------------------ statement lines

MONEY_TOKEN = _rx(r'^-?[£$€]?\d{1,3}(?:,\d{3})*\.\d{2}(?:\s?(?:CR|DR|Cr|Dr))?-?$')
ROW_DATE = _rx(r'^\s*(\d{1,2}[\/.\-]\d{1,2}(?:[\/.\-]\d{2,4})?|\d{4}-\d{2}-\d{2}|\d{1,2}\s+(?:' + MONTHS + r')\.?(?:\s+\d{2,4})?)(?=\s)', 'i')


def parse_money(s):
    neg = bool(_rx(r'^-|-$|DR$', 'i').search(trim(s)))
    v = js.parse_float(re.sub(r'[^0-9.]', '', s))
    return -v if neg else v


def split_tokens(line):
    toks = [{'s': m.start(), 'e': m.end(), 't': m.group(0)} for m in all_matches(_rx(r'\S+'), line)]
    # Join "1,234.56 CR" and "£ 12.00" into one token.
    i = 0
    while i < len(toks) - 1:
        a, b = toks[i], toks[i + 1]
        if (_rx(r'^(CR|DR)$', 'i').search(b['t']) and MONEY_TOKEN.search(a['t'])) or (_rx(r'^[£$€]$').search(a['t']) and _rx(r'^\d').search(b['t'])):
            toks[i] = {'s': a['s'], 'e': b['e'], 't': line[a['s']:b['e']]}
            del toks[i + 1]
        i += 1
    return toks


def find_statement_rows(text, column_of=None):
    """Find transaction lines in a statement: a date first, one to three
    amounts last, the description in between. Whether each is money in or out
    is read from the column it sits under, or from how the running balance
    moved."""
    lines, pos = [], 0
    for t in text.split('\n'):
        lines.append({'s': pos, 't': t})
        pos += len(t) + 1
    rows, header = [], None
    head_rx = _rx(r'\b(paid\s+in|money\s+in|credits?|paid\s+out|money\s+out|debits?|withdrawals?|deposits?)\b', 'i')
    for i, ln in enumerate(lines):
        t = ln['t']
        if head_rx.search(t) and _rx('balance|description|details', 'i').search(t):
            header = {'line': i}
        dm = ROW_DATE.search(t)
        if not dm:
            continue
        toks = split_tokens(t)
        amounts = []
        for k in range(len(toks) - 1, -1, -1):
            if len(amounts) >= 3 or not MONEY_TOKEN.search(toks[k]['t']):
                break
            amounts.insert(0, toks[k])
        if not amounts:
            continue
        desc_s, desc_e = len(dm.group(0)), amounts[0]['s']
        while desc_s < desc_e and is_space(t[desc_s]):
            desc_s += 1
        while desc_e > desc_s and is_space(t[desc_e - 1]):
            desc_e -= 1
        if desc_e <= desc_s:
            continue
        s0 = ln['s']
        rows.append({
            'line': i, 'date': dm.group(1), 'dateStart': s0 + dm.start(), 'dateEnd': s0 + len(dm.group(0)),
            'start': s0 + desc_s, 'end': s0 + desc_e, 'description': t[desc_s:desc_e],
            'amounts': [{'start': s0 + a['s'], 'end': s0 + a['e'], 'text': a['t'], 'value': parse_money(a['t']),
                         'column': column_of(s0 + a['s'], s0 + a['e']) if column_of else None} for a in amounts],
            'extra': []})
    # Lines that continue a description belong to the row above: no date of
    # their own, and at most the amounts that did not fit on the first line
    # (often the balance), which are added to the row.
    for r, row in enumerate(rows):
        nxt = rows[r + 1]['line'] if r + 1 < len(rows) else min(len(lines), row['line'] + 3)
        i = row['line'] + 1
        while i < nxt and i <= row['line'] + 2:
            raw, s0 = lines[i]['t'], lines[i]['s']
            if not trim(raw) or ROW_DATE.search(raw):
                break
            toks = split_tokens(raw)
            tail = []
            for k in range(len(toks) - 1, -1, -1):
                if len(tail) >= 2 or not MONEY_TOKEN.search(toks[k]['t']):
                    break
                tail.insert(0, toks[k])
            t = trim(raw[:tail[0]['s'] if tail else len(raw)])
            if not t or len(t) > 60 or _rx('balance|page|continued|total|brought forward|carried forward', 'i').search(t):
                break
            off = len(raw) - len(trim_start(raw))
            row['extra'].append({'start': s0 + off, 'end': s0 + off + len(t), 'text': t})
            row['amounts'] += [{'start': s0 + a['s'], 'end': s0 + a['e'], 'text': a['t'], 'value': parse_money(a['t']),
                                'column': column_of(s0 + a['s'], s0 + a['e']) if column_of else None} for a in tail]
            i += 1
    # Direction: the column it sits in, else the change in the running balance.
    prev_bal = None
    for row in rows:
        a = row['amounts']
        direction, amount, balance = '?', None, None
        if any(x['column'] for x in a):
            tx = next((x for x in a if x['column'] in ('in', 'out')), None)
            bal = next((x for x in a if x['column'] == 'balance'), None)
            if tx:
                direction, amount = tx['column'], abs(tx['value'])
            if bal:
                balance = bal['value']
        elif len(a) >= 2:
            amount, balance = abs(a[-2]['value']), a[-1]['value']
            if prev_bal is not None:
                if abs(prev_bal + amount - balance) < 0.005:
                    direction = 'in'
                elif abs(prev_bal - amount - balance) < 0.005:
                    direction = 'out'
        else:
            amount = abs(a[0]['value'])
            if _rx('CR', 'i').search(a[0]['text']) or a[0]['text'].startswith('+'):
                direction = 'in'
            elif a[0]['value'] < 0 or _rx('DR', 'i').search(a[0]['text']):
                direction = 'out'
        if direction == '?' and _rx(r'\b(salary|wages|payroll|refund|interest paid|transfer from|from\b|dividend|student loan|maintenance)', 'i').search(row['description']):
            direction = 'in'
        if balance is not None:
            prev_bal = balance
        row.update(direction=direction, amount=amount, balance=balance)
    return {'rows': rows, 'header': header}


def statement_rows_to_hide(rows, rule, keep_words=None, picks=None):
    """Which rows to black out, under each statement rule."""
    keep = [k for k in (normalise_for_keep(w) for w in keep_words or []) if k]
    out = []
    for i, r in enumerate(rows):
        if picks and picks.get(i) is not None:
            if picks[i]:
                out.append(r)
            continue
        if any(k in normalise_for_keep(r['description']) for k in keep):
            continue
        if rule == 'all' or (rule == 'spending' and r['direction'] != 'in'):
            out.append(r)
    return out
