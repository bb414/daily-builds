"""Placeholders in templates: finding them, matching them to columns, and filling them."""
import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import NamedTuple

from .jslike import number_text, round_half_up, rx, sub, test, trim
from .lists import BUYER, PARTICLES, norm_header, person_header, role_columns
from .values import format_date, format_number, ordinal, parse_date, parse_number, round_half_away

# Placeholders people type into letters: {{Field}}, «Field», <<Field>> and
# [Field]. Square brackets only count when they name a column, because legal
# templates use them for blanks of their own.
TYPED_FIELD = (r'\{\{\s*([^{}\u0002]+?)\s*\}\}|«\s*([^«»\u0002]+?)\s*»|<<\s*([^<>\u0002]+?)\s*>>|'
               r'''\[\s*([A-Za-z][A-Za-z '’\-]{0,40}?)\s*\]''')
SYNTAXES = ('braces', 'guillemets', 'angle', 'square')
# marks a line to repeat for every row a person has
EACH = r'\{\{\s*each(?: row)?\s*\}\}|«\s*each(?: row)?\s*»'


def has_each(text):
    return test(EACH, text or '', 'i')


@dataclass
class Ref:
    """One use of a field: its name as written, the key it is matched by, and how to show it."""
    name: str
    key: str
    format: str = ''
    fallback: str = ''
    syntax: str = ''
    case: str = ''


class Value(NamedTuple):
    text: str
    empty: bool


@lru_cache(maxsize=4096)
def field_key(name):
    # a name made only of symbols, such as % or #, is its own key
    return norm_header(name.replace('_', ' ')) or trim(name).lower()


def make_ref(name, syntax='', fmt=''):
    return Ref(name, field_key(name), fmt, '', syntax)


def parse_typed_field(inner, syntax):
    """{{Name:format|words to use when it is blank}}"""
    name, _, fallback = inner.partition('|')
    name, _, fmt = name.partition(':')
    name = trim(sub(r'\s+', ' ', name))
    if name.lower() == 'each row':
        name = 'each'
    return Ref(name, field_key(name), trim(fmt), trim(fallback), syntax)


def typed_fields(text):
    """Every placeholder in some text, as (match, ref)."""
    for m in rx(TYPED_FIELD).finditer(text):
        yield m, parse_typed_field(m[m.lastindex], SYNTAXES[m.lastindex - 1])


# ---------------------------------------------------------------- matching fields to columns

SYNONYMS = [
    ['first name', 'firstname', 'forename', 'given name', 'first', 'christian name', 'fname'],
    ['last name', 'lastname', 'surname', 'family name', 'last', 'lname'],
    ['full name', 'name', 'your name', 'participant', 'attendee', 'attendee name', 'contact name', 'display name', 'contact', 'recipient', 'person'],
    ['email', 'email address', 'e mail', 'e mail address', 'mail', 'email addr', 'emailaddress'],
    ['organisation', 'organization', 'company', 'company name', 'business', 'firm', 'organisation name', 'employer'],
    ['address 1', 'address line 1', 'address1', 'street', 'street address', 'address', 'line 1', 'addressline1'],
    ['address 2', 'address line 2', 'address2', 'line 2', 'addressline2'],
    ['town', 'city', 'town city', 'town or city', 'locality', 'post town'],
    ['county', 'state', 'region', 'province', 'state province'],
    ['postcode', 'post code', 'zip', 'zip code', 'postal code', 'zipcode'],
    ['country', 'country region', 'nation'],
    ['title', 'salutation', 'prefix', 'courtesy title'],
    ['team', 'team name', 'group', 'group name'],
    ['amount paid', 'total paid', 'paid', 'amount', 'price paid', 'order total'],
    ['dietary requirements', 'dietary', 'dietary needs', 'any dietary needs', 'any dietary requirements', 'diet', 'dietary notes'],
    ['meal choice', 'main course', 'meal', 'menu choice', 'main'],
    ['job title', 'role', 'position', 'job'],
    ['phone', 'mobile', 'phone number', 'telephone', 'mobile number', 'tel'],
]
FIRST_NAME, LAST_NAME, FULL_NAME = 0, 1, 2
VIRTUAL = {
    'today': ['today', 'date', 'todays date', 'merge date', 'date today', 'current date'],
    'number': ['number', 'no', 'record number', 'record', 'certificate no', 'certificate number', 'ref', 'reference number',
               'sequence', 'mergerec', 'mergeseq'],
    'initials': ['initials'],
}
COUNT_KEYS = ['count', 'how many', 'number of rows', 'number of items', 'rows', 'items']
# Player name, Name on certificate: the person's name under a longer heading
PERSON_NAME = re.compile(r'(player|member|student|pupil|child|guest|customer|client|volunteer|speaker|judge|delegate|employee|'
                         r'candidate|applicant|winner|recipient|certificate|badge|attendee|participant|preferred|display) name$'
                         r'|name (for|on|as)\b')
STOP = {'your', 'the', 'a', 'an', 'of', 'for', 'if', 'different', 'please', 'optional', 'on', 'to', 'be', 'used', 'as'}


def synonym_group(key):
    return next((i for i, names in enumerate(SYNONYMS) if key in names), -1)


def virtual_kind(key):
    return next((kind for kind, names in VIRTUAL.items() if key in names), None)


@lru_cache(maxsize=65536)
def match_score(field_name, column_name):
    """How well a field and a column fit: 1 is the same name, 0 nothing in common."""
    a, b = field_key(field_name), field_key(column_name)
    if not a or not b:
        return 0
    if a == b:
        return 1
    # the buyer's details are second best to the person's own
    less = 0.7 if test(BUYER, b) and not test(BUYER, a) else 1
    ga, gb = synonym_group(a), synonym_group(person_header(b))
    if ga >= 0 and ga == synonym_group(b):
        return 0.9
    if ga >= 0 and gb >= 0:
        return 0.88 * less if ga == gb else 0       # First name and Name share a word, not a meaning
    if b.startswith(a + ' ') or a.startswith(b + ' '):
        return 0.85
    ta, tb = ([w for w in key.split(' ') if w and w not in STOP] for key in (a, b))
    if not ta or not tb:
        return 0
    shared = [w for w in ta if w in tb]
    if shared == ['name']:
        return 0
    j = len(shared) / len(set(ta + tb))
    return (0.6 + 0.3 * j) * less if j >= 0.5 else 0


def names_a_column(name, columns):
    return any(match_score(name, c) >= 0.6 for c in columns)


def match_fields(field_names, people_list, overrides):
    """Decide which column fills each field.

    Choices made by the user win; then exact names, then the usual other names
    for the same thing, then a close match; then values that can be worked out
    (a first name from a full name, today's date, a running number).
    """
    roles = role_columns(people_list)
    mapping = {}
    for name in field_names:
        key = field_key(name)
        if key in mapping:
            continue
        if key in overrides:
            mapping[key] = {'field': name, 'how': 'chosen', **(overrides[key] or {})}
        else:
            mapping[key] = {'field': name, **_best_match(name, key, people_list, roles)}
    return mapping


def _best_match(name, key, people_list, roles):
    best, best_score = None, 0
    for col in people_list.columns:
        s = match_score(name, col.name)
        if s > best_score:
            best, best_score = col, s
    kind = virtual_kind(key)
    worked_out = kind or test(r'^(total|sum)( of)? ', key) or key in COUNT_KEYS
    if best and best_score >= 0.6 and not (worked_out and best_score < 0.9):
        m = {'column': best.name, 'score': best_score,
             'how': 'same name' if best_score == 1 else 'same meaning' if best_score >= 0.85 else 'similar name'}
        # "Name for your certificate (if different)": fall back to the full name
        if test(r'\b(if different|if not|preferred|optional|nickname|known as)\b', field_key(best.name)) or test('if different|preferred', best.name, 'i'):
            if (best.kind == 'name' or 'name' in best.name.lower()) and roles.full and roles.full != best.name:
                m['orColumn'] = roles.full
                m['how'] += ', or the full name when blank'
        return m
    total = re.match('(?:total|sum)(?: of)? (.+)', key)
    if total:
        scores = [(match_score(total[1], c.name), c.name) for c in people_list.columns]
        score, column = max(scores, key=lambda s: s[0], default=(0, None))
        if score >= 0.85:
            return {'derive': 'sum', 'from': column, 'how': f'{column} added up over their rows'}
    if key in COUNT_KEYS:
        return {'derive': 'count', 'how': 'how many rows they have'}
    group = synonym_group(key)
    if group == FIRST_NAME and roles.full:
        return {'derive': 'first-word', 'from': roles.full, 'how': f'first word of {roles.full}'}
    if group == LAST_NAME and roles.full:
        return {'derive': 'last-word', 'from': roles.full, 'how': f'last word of {roles.full}'}
    if group == FULL_NAME and roles.first:
        return {'derive': 'join-name', 'how': ' and '.join(filter(None, [roles.first, roles.last]))}
    if (group == FULL_NAME or PERSON_NAME.match(key)) and roles.full:
        return {'column': roles.full, 'how': 'the column with people’s names', 'score': 0.8}
    if kind == 'today':
        return {'derive': 'today', 'how': 'the date of the run'}
    if kind == 'number':
        return {'derive': 'number', 'how': 'a running number, 1, 2, 3'}
    if kind == 'initials':
        return {'derive': 'initials', 'from': roles.full, 'how': 'initials of the name'}
    return {'column': None, 'how': 'no column matches'}


def has_source(m):
    """Whether anything at all fills this field: a column, something worked out, or words of the user's own."""
    return bool(m and (m.get('column') or m.get('orColumn') or m.get('derive') or m.get('blank')) or m and m.get('fixed') is not None)


# ---------------------------------------------------------------- values

def first_word(s):
    words = rx(r'\s+').split(trim(s))
    while len(words) > 1 and test(r'^(mr|mrs|ms|miss|mx|dr|prof|professor|sir|dame|rev|revd|ing|mgr|bc|judr|mudr)\.?$', words[0], 'i'):
        words.pop(0)
    return words[0]


def last_word(s):
    words = [w for w in rx(r'\s+').split(trim(s)) if not test(r'^(jr|sr|ii|iii|iv|phd|mba|obe|mbe)\.?,?$', w, 'i')]
    return words[-1] if len(words) > 1 else ''


def initials(s):
    return ''.join(w[0].upper() for w in rx(r'[\s-]+').split(trim(s))
                   if test(r'^[\p{Lu}\p{Ll}]', w) and w.lower() not in PARTICLES)


def apply_case(text, how):
    how = how.lower()
    if how == 'upper':
        return text.upper()
    if how == 'lower':
        return text.lower()
    if how in ('caps', 'title'):
        return sub(r"(^|[\s\-'’])(\p{L})", lambda m: m[1] + m[2].upper(), text.lower())
    return text[:1].upper() + text[1:]      # firstcap


def format_value(raw, fmt, date_order=None):
    """Apply a format written in a placeholder ({{Score:0.0}}, {{Date:d MMMM}}, {{Name:upper}}) or a Word field's switch."""
    if not fmt or raw == '':
        return raw
    f = trim(fmt)
    lower = f.lower()
    if lower in ('upper', 'lower', 'caps', 'title', 'firstcap'):
        return apply_case(raw, lower)
    if lower in ('first', 'last', 'initials'):
        return {'first': first_word, 'last': last_word, 'initials': initials}[lower](raw)
    if lower == 'ordinal':
        n = parse_number(raw)
        return raw if n is None else ordinal(round_half_up(n))
    if test('[#0]', f):
        n = parse_number(raw)
        if n is not None and '%' not in f and test(r'%\s*$', raw):
            return format_number(round_half_away(n * 100, 6), f) + '%'
        return raw if n is None else format_number(n, f)
    if test('[dyDYMH]|mmm', sub("'[^']*'", '', f)):
        d = parse_date(raw, date_order)
        return format_date(d, f) if d else raw
    return raw


def sum_column(rows, column):
    """Add up a column over a person's rows, keeping its currency or percent sign."""
    total, found, sign, pence, percent = 0.0, False, '', False, True
    for r in rows:
        v = r.get(column) or ''
        n = parse_number(v)
        if n is None:
            continue
        found = True
        total += n
        currency = re.search('[£$€]', v)
        if currency:
            sign = currency.group()
        pence = pence or n % 1 != 0
        percent = percent and test(r'%\s*$', v)
    if found and percent:
        return format_number(round_half_away(total * 100, 6), '0.##') + '%'
    return format_number(total, f"{sign}#,##0{'.00' if sign or pence else ''}") if found else ''


@dataclass
class ValueContext:
    """What a field needs besides the person: the joins, the run's date and their number."""
    mapping: dict
    roles: object
    date: str
    number: int = 0
    date_order: str = None
    date_orders: dict = field(default_factory=dict)     # columns written another way


def resolve_value(ref, person, ctx, row=None):
    """The text one person gives a field. row is one of their rows, inside a repeated {{each}} line."""
    if ref.key == 'each':
        return Value('', True)
    m = ctx.mapping.get(ref.key, {})
    column, derive = m.get('column'), m.get('derive')
    raw = ''
    if m.get('fixed') is not None:
        raw = m['fixed']
    elif column and (person or row is not None):
        raw = (person.values if row is None else row).get(column) or ''
    if person:
        values = person.values
        rows = person.rows or [values]
        if not raw and m.get('orColumn'):
            raw = values.get(m['orColumn']) or ''
        if not raw and derive in ('first-word', 'last-word', 'initials'):
            source = (values.get(m['from']) or '') if m.get('from') else person.label
            raw = {'first-word': first_word, 'last-word': last_word, 'initials': initials}[derive](source)
        elif not raw and derive == 'join-name':
            raw = ' '.join(filter(None, (values.get(c) for c in (ctx.roles.first, ctx.roles.last))))
        if derive == 'sum':
            raw = sum_column(rows, m.get('from'))
        if derive == 'count':
            raw = str(len(rows))
    if derive == 'today':
        raw = ctx.date
    if derive == 'number':
        raw = number_text(ctx.number or 1)
    text = format_value(raw, ref.format, ctx.date_orders.get(column) or ctx.date_order)
    if ref.case:
        text = apply_case(text, ref.case)
    text = text or m.get('blank') or ref.fallback
    return Value(text, not text)
