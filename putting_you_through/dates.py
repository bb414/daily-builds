"""Dates (birthdays and anniversaries) as people and programs write them."""

from .jsc import exec_, parse_int, test, to_number, trim

MONTHS = {'jan': 1, 'feb': 2, 'mar': 3, 'apr': 4, 'may': 5, 'jun': 6, 'jul': 7, 'aug': 8, 'sep': 9, 'sept': 9, 'oct': 10, 'nov': 11, 'dec': 12}

class _Unreadable:
    """parse_date's answer for text that is there but cannot be read (the
    model's undefined, as against null for "no date at all"). Falsy, as
    undefined is."""

    def __bool__(self):
        return False

    def __repr__(self):
        return 'UNREADABLE'


UNREADABLE = _Unreadable()


def valid_date(y, m, d):
    if not (1 <= m <= 12 and 1 <= d <= 31):
        return False
    leap = y is None or (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0))
    dim = [31, 29 if leap else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return d <= dim


def month_of(w):
    w = w.lower()
    return MONTHS.get(w[:4]) or MONTHS.get(w[:3]) or 0


def full_year(y):
    y = parse_int(y)
    return (2000 + y if y < 30 else 1900 + y) if y < 100 else y


def parse_date(raw, omit_year=None):
    """Returns {y, m, d} (y None when the year is not known), None when there is
    no date, or UNREADABLE when there is text that is not a date."""
    s = trim(str(raw or ''))
    y = None
    if not s or test(r'^0?0[\/.-]0?0[\/.-]0?0+$', s) or test(r'^1\/1\/4501$', s):
        return None
    m = exec_(r'T\d{1,2}:?\d{2}.*$', s)
    if m:
        s = s[:m.start()]
    while True:
        m = exec_(r'^(\d{4})-?(\d{2})-?(\d{2})$', s)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            break
        m = exec_(r'^--(\d{2})-?(\d{2})$', s)
        if m:
            mo, d = int(m.group(1)), int(m.group(2))
            break
        m = exec_(r'^(\d{1,2})[\/.\-](\d{1,2})[\/.\-](\d{2,4})$', s)
        if m:
            d, mo, y = int(m.group(1)), int(m.group(2)), full_year(m.group(3))
            if mo > 12 and d <= 12:
                d, mo = mo, d
            break
        m = exec_(r'^(\d{4})[\/.](\d{1,2})[\/.](\d{1,2})$', s)
        if m:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            break
        m = exec_(r'^(\d{1,2})(?:st|nd|rd|th)?\s+([A-Za-z]{3,9})\.?,?(?:\s+(\d{2,4}))?$', s)
        if m and month_of(m.group(2)):
            d, mo = int(m.group(1)), month_of(m.group(2))
            y = full_year(m.group(3)) if m.group(3) else None
            break
        m = exec_(r'^([A-Za-z]{3,9})\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?(?:\s+(\d{2,4}))?$', s)
        if m and month_of(m.group(1)):
            mo, d = month_of(m.group(1)), int(m.group(2))
            y = full_year(m.group(3)) if m.group(3) else None
            break
        return UNREADABLE
    if y is not None and (y == 1604 or (omit_year and y == to_number(omit_year)) or y < 1800):
        y = None
    if not valid_date(y, mo, d):
        return UNREADABLE
    return {'y': y, 'm': mo, 'd': d}


def pad2(n):
    return ('0' if n < 10 else '') + str(n)


def iso_date(b):
    if not b:
        return ''
    return (str(b['y']) + '-' if b.get('y') else '--') + pad2(b['m']) + '-' + pad2(b['d'])
