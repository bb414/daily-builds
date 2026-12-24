"""Reading the dates and times people actually write: "Sat 9th Jan", "04/01",
"7-3", "KO 2.30pm", "10 till late", "TBC", weekday-only headings and years
left off (a port of src/model/30-parse.js). Each reader says what it assumed.
"""

from .core import MONTHS, WEEKDAYS, clean, day_num, days_in_month, from_day_num, hm, lower, valid_date, weekday
from .jscompat import js_number, js_round, replace, rx, sort_cmp, split, test, trim

MONTH_WORDS = {}
for _i, _m in enumerate(MONTHS):
    _l = _m.lower()
    MONTH_WORDS[_l] = _i + 1
    MONTH_WORDS[_l[:3]] = _i + 1
    if len(_l) > 4:
        MONTH_WORDS[_l[:4]] = _i + 1
MONTH_WORDS['sept'] = 9
WD_WORDS = {}
for _i, _w in enumerate(WEEKDAYS):
    _l = _w.lower()
    WD_WORDS[_l] = _i
    WD_WORDS[_l[:3]] = _i
    WD_WORDS[_l[:2]] = _i
WD_WORDS.update({'tues': 1, 'weds': 2, 'thur': 3, 'thurs': 3, 'sa': 5, 'su': 6})
WD_WORDS.update({'mo': 0, 'tu': 1, 'we': 2, 'th': 3, 'fr': 4})

TBC_RE = rx('^(?:tbc|tba|tbd|t\\.b\\.c\\.?|t\\.b\\.a\\.?|to be (?:confirmed|arranged|decided)|time tbc|ko tbc|tbc ko|\\?+|-)$', 'i')


def weekday_word(s):
    w = replace('[.,:]$', lower(s), '')
    return WD_WORDS[w] if w in WD_WORDS and len(w) >= 2 else None


def month_word(s):
    w = replace('[.,]$', lower(s), '')
    return MONTH_WORDS.get(w)


def full_year(y):
    if y is None:
        return None
    y = js_number(y)
    if y < 100:
        return 2000 + y if y < 70 else 1900 + y
    return y


_TIME_PREFIX = rx('^(?:ko|k\\.o\\.?|kick[- ]?off|start(?:s)?|from|at|@|meet(?: at)?|doors(?: open)?|time)\\s*:?\\s*')
_TIME_SUFFIX = rx('\\s*(?:ko|k\\.o\\.?|kick[- ]?off)$')
_WS_RUN = rx('\\s+', 'g')
_TIME_A = rx('^(\\d{1,2})(?:\\s*[:.h]\\s*(\\d{2}))?\\s*(a\\.?m\\.?|p\\.?m\\.?|a|p)?$')
_TIME_B = rx('^(\\d{2})(\\d{2})(?:\\s*(?:hrs|h|hours))?$')
_TIME_C = rx('^(\\d{1,2})(\\d{2})\\s*(a\\.?m\\.?|p\\.?m\\.?)$')


def parse_time(s):
    """One time of day: {'min', 'half': 'am'|'pm'|None, 'exact'} or None.

    exact means the writer used a 24-hour form (07:00, 1930, 19:30).
    """
    t = _TIME_PREFIX.sub('', lower(s), count=1)
    t = _TIME_SUFFIX.sub('', t, count=1)
    t = trim(_WS_RUN.sub(' ', t))
    if not t:
        return None
    if test('^(?:noon|midday|12 noon)$', t):
        return {'min': 720, 'half': 'pm', 'exact': True}
    if test('^midnight$', t):
        return {'min': 0, 'half': 'am', 'exact': True, 'midnight': True}
    m = _TIME_A.search(t)
    if m:
        h = int(m.group(1))
        mi = int(m.group(2)) if m.group(2) else 0
        if mi > 59:
            return None
        half = ('am' if m.group(3)[0] == 'a' else 'pm') if m.group(3) else None
        if half:
            if h < 1 or h > 12:
                return None
            if half == 'am' and h == 12:
                h = 0
            if half == 'pm' and h != 12:
                h += 12
            return {'min': h * 60 + mi, 'half': half, 'exact': True}
        if h > 24:
            return None
        if h == 24 and mi == 0:
            return {'min': 1440, 'half': None, 'exact': True}
        if h > 23:
            return None
        # 07:00, 19:30 and 10:00 are 24-hour times; a bare 7 or 7:30 may be shorthand for 7pm
        g1 = m.group(1)
        exact = (h >= 13 or (len(g1) == 2 and g1[0] == '0') or (m.group(2) is not None and h == 0)
                 or (len(g1) == 2 and m.group(2) is not None and test('[:h]', t)))
        return {'min': h * 60 + mi, 'half': None, 'exact': exact, 'bare': not m.group(2)}
    m = _TIME_B.search(t)
    if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
        return {'min': int(m.group(1)) * 60 + int(m.group(2)), 'half': None, 'exact': True}
    m = _TIME_C.search(t)
    if m and int(m.group(2)) < 60 and 1 <= int(m.group(1)) <= 12:
        h = int(m.group(1)) % 12
        if m.group(3)[0] == 'p':
            h += 12
        return {'min': h * 60 + int(m.group(2)), 'half': 'am' if m.group(3)[0] == 'a' else 'pm', 'exact': True}
    return None


OPEN_END_RE = rx('^(?:late|close|closing|finish|end|eod|lates|til close|till close)$')
_RANGE_SPLIT = rx('^(.*?\\d.*?|noon|midday|midnight)\\s*-\\s*(.+)$')


def parse_time_range(s):
    """A range of time: "7-3", "07:00-15:00", "9am - 5pm", "10 till 6", "6pm-late".

    Returns {'start', 'end' (minutes, may pass 1440 for the next day), 'openEnd', 'notes'} or None.
    """
    t0 = replace('[\\u2013\\u2014]', lower(s), '-', 'g')
    t0 = replace('\\s*(?:till|til|until|to|->|>)\\s*', t0, '-', 'g')
    m = _RANGE_SPLIT.search(t0)
    if not m:
        return None
    a = parse_time(m.group(1))
    if not a:
        return None
    raw_end = trim(m.group(2))
    if OPEN_END_RE.search(raw_end):
        return {'start': a['min'], 'end': None, 'openEnd': True, 'notes': ['no finish time given']}
    b = parse_time(raw_end)
    if not b:
        return None
    return settle_range(a, b)


def settle_range(a, b):
    notes = []
    start, end = a['min'], b['min']
    if b.get('midnight'):
        end = 1440
    if not a.get('half') and not a.get('exact') and b.get('half'):
        # "9-5pm", "2-5pm", "10-2pm": start takes the end's half if it fits before it.
        as_pm, as_am = start % 720 + 720, start % 720
        if b['half'] == 'pm':
            start = as_pm if as_pm <= end else as_am
        else:
            start = as_am
    elif a.get('half') and not b.get('half') and not b.get('exact'):
        # "7pm-11" ends at 23:00; "11am-1" ends at 13:00
        if end < 12 * 60 and end + 720 > start and (a['half'] == 'pm' or end <= start):
            end += 720
    elif not a.get('half') and not b.get('half') and not (a.get('exact') and b.get('exact')):
        # Shift shorthand with no am or pm: "7-3", "2-10", "9-5", "10-10".
        if not a.get('exact') and start < 6 * 60 and start + 720 < 24 * 60:
            start += 720
            notes.append('read ' + hm(a['min']) + ' as ' + hm(start))
        if not b.get('exact') and end <= start and end < 720 and end + 720 > start:
            end += 720
            notes.append('finish read as ' + hm(end))
        elif not b.get('exact') and end == 720 and start >= 720:
            end = 1440
            notes.append('finish read as midnight')
    if end <= start:
        end += 1440
        notes.append('finishes the next day')
    if end - start > 24 * 60:
        return None
    return {'start': start, 'end': end, 'openEnd': False, 'notes': notes}


def is_tbc(s):
    return TBC_RE.search(clean(s)) is not None


def parse_duration(s):
    """"90 mins", "1h30", "1.5 hours", "2 hrs", "45m" -> minutes."""
    t = lower(s)
    m = rx('^(\\d+(?:\\.\\d+)?)\\s*(h|hr|hrs|hour|hours)$').search(t)
    if m:
        return js_round(js_number(m.group(1)) * 60)
    m = rx('^(\\d+)\\s*(m|min|mins|minute|minutes)$').search(t)
    if m:
        return js_number(m.group(1))
    m = rx('^(\\d+)\\s*h(?:rs?|ours?)?\\s*(\\d+)\\s*(?:m|mins?|minutes?)?$').search(t)
    if m:
        return js_number(m.group(1)) * 60 + js_number(m.group(2))
    m = rx('^(\\d+):(\\d{2})$').search(t)
    if m:
        return js_number(m.group(1)) * 60 + js_number(m.group(2))
    return None


def norm_date_text(s):
    """Strip ordinals and filler so "Saturday the 9th of January, 2027" reads simply."""
    t = replace('(\\d)(st|nd|rd|th)\\b', lower(s), '$1', 'g')
    t = replace('\\bthe\\b|\\bof\\b', t, ' ', 'g')
    t = t.replace(',', ' ')
    t = replace('(\\d)\\s*([a-z])', t, '$1 $2', 'g')
    t = replace('([a-z])(\\d)', t, '$1 $2', 'g')
    t = replace('\\s+', t, ' ', 'g')
    return trim(t)


_ISO_DATE = rx('^(\\d{4})-(\\d{1,2})-(\\d{1,2})(?:[t ](.*))?$', 'i')
_COMPACT_DATE = rx('^(\\d{4})(\\d{2})(\\d{2})$')
_NUM_DATE = rx('^(\\d{1,2})[/.-](\\d{1,2})(?:[/.-](\\d{2}|\\d{4}))?(?:\\s+(.*))?$')
_DAY_MONTH = rx('^(\\d{1,2})[\\s-]+([a-z]+)\\.?(?:[\\s-]+(\\d{4}|\\d{2}))?(?:\\s+(.*))?$')
_MONTH_DAY = rx('^([a-z]+)\\.?\\s+(\\d{1,2})(?:\\s+(\\d{4}))?(?:\\s+(.*))?$')


def parse_date(s, order=None):
    """Read one date.

    Returns {'y' (may be None), 'm', 'd', 'wd' (may be None), 'numeric', 'a', 'b', 'rest'}, a
    weekday-only {'wd', 'weekdayOnly': True, 'dayOfMonth'} or None. order: 'dmy' or 'mdy'.
    """
    raw = clean(s)
    if not raw:
        return None
    m = _ISO_DATE.search(raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not valid_date(y, mo, d):
            return {'invalid': True, 'y': y, 'm': mo, 'd': d, 'text': raw}
        return {'y': y, 'm': mo, 'd': d, 'wd': None, 'numeric': False, 'rest': m.group(4) or ''}
    m = _COMPACT_DATE.search(raw)
    if m and valid_date(int(m.group(1)), int(m.group(2)), int(m.group(3))) and int(m.group(1)) > 1990:
        return {'y': int(m.group(1)), 'm': int(m.group(2)), 'd': int(m.group(3)), 'wd': None, 'numeric': False, 'rest': ''}
    t = norm_date_text(raw)
    words = t.split(' ')
    wd = None
    if words and weekday_word(words[0]) is not None:
        wd = weekday_word(words[0])
        words.pop(0)
    rest_words = ' '.join(words)
    # numeric: 4/1, 04/01/2027, 4.1.27, 4-1-2027
    m = _NUM_DATE.search(rest_words)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        y = full_year(m.group(3)) if m.group(3) else None
        if order == 'mdy':
            mo, d = a, b
        else:
            d, mo = a, b
        if mo > 12 and d <= 12:
            d, mo = mo, d
        if mo < 1 or mo > 12 or d < 1 or d > 31:
            return None
        if y is not None and not valid_date(y, mo, d):
            return {'invalid': True, 'y': y, 'm': mo, 'd': d, 'wd': wd, 'text': raw}
        if y is None and d > days_in_month(2028, mo):
            return {'invalid': True, 'y': None, 'm': mo, 'd': d, 'wd': wd, 'text': raw}
        return {'y': y, 'm': mo, 'd': d, 'wd': wd, 'numeric': True, 'a': a, 'b': b, 'rest': m.group(4) or ''}
    # day month [year]: "4 jan 2027", "4-jan-27"
    m = _DAY_MONTH.search(rest_words)
    if m and month_word(m.group(2)):
        mo, d = month_word(m.group(2)), int(m.group(1))
        y = full_year(m.group(3)) if m.group(3) else None
        rest = m.group(4) or ''
        # "4 jan 19:30" must not read 19 as a year: only take a 2-digit year when nothing time-like follows
        if m.group(3) and len(m.group(3)) == 2 and test('^[:.]\\d', rest):
            y = None
            rest = m.group(3) + rest
        if y is not None and not valid_date(y, mo, d):
            return {'invalid': True, 'y': y, 'm': mo, 'd': d, 'wd': wd, 'text': raw}
        if d < 1 or d > days_in_month(y or 2028, mo):
            return {'invalid': True, 'y': y, 'm': mo, 'd': d, 'wd': wd, 'text': raw}
        return {'y': y, 'm': mo, 'd': d, 'wd': wd, 'numeric': False, 'rest': rest}
    # month day [year]: "jan 4 2027", "january 4"
    m = _MONTH_DAY.search(rest_words)
    if m and month_word(m.group(1)):
        mo, d = month_word(m.group(1)), int(m.group(2))
        y = int(m.group(3)) if m.group(3) else None
        if d < 1 or d > days_in_month(y or 2028, mo):
            return {'invalid': True, 'y': y, 'm': mo, 'd': d, 'wd': wd, 'text': raw}
        return {'y': y, 'm': mo, 'd': d, 'wd': wd, 'numeric': False, 'rest': m.group(4) or ''}
    if wd is not None and (not rest_words or test('^\\d{1,2}$', rest_words)):
        return {'wd': wd, 'weekdayOnly': True, 'dayOfMonth': int(rest_words) if rest_words else None}
    return None


_VOTE_RE = rx('^(?:[a-z]+\\.?\\s+)?(\\d{1,2})([/.-])(\\d{1,2})(?:\\2(\\d{2}|\\d{4}))?$', 'i')


def vote_order(texts):
    """For a column of numeric dates, decide day/month or month/day from the values."""
    dmy = mdy = 0
    for s in texts:
        # a whole date, never a time such as 7.30pm or a range such as 9-5
        m = _VOTE_RE.search(clean(s))
        if not m or (m.group(2) != '/' and not m.group(4)):
            continue
        a, b = int(m.group(1)), int(m.group(3))
        if a > 12 and b <= 12:
            dmy += 1
        if b > 12 and a <= 12:
            mdy += 1
    if mdy > dmy:
        return {'order': 'mdy', 'sure': True}
    return {'order': 'dmy', 'sure': dmy > 0}


def resolve_year(mo, d, wd, ctx=None):
    """Pick a year for a date written without one. ctx: {'ref', 'prev'} as day numbers."""
    ref = ctx['ref'] if ctx and ctx.get('ref') is not None else day_num(2027, 1, 1)
    ref_y = from_day_num(ref).y
    cands = [y for y in (ref_y - 1, ref_y, ref_y + 1) if valid_date(y, mo, d)]
    if not cands:
        # 29 February: the nearest leap years
        cands = [y for y in (ref_y - 3, ref_y - 2, ref_y + 2, ref_y + 3) if valid_date(y, mo, d)]
    if not cands:
        return None
    # first the year that keeps the dates running on in order; the day of the week only
    # decides between years that both fit, so a typo in the day cannot move a date a year
    anchor = ctx['prev'] if ctx and ctx.get('prev') is not None else ref - 45
    scored = []
    for y in cands:
        diff = day_num(y, mo, d) - anchor
        scored.append({'y': y, 'diff': diff, 'score': diff if diff >= -7 else 400 - diff,
                       'wdOK': wd is None or weekday(day_num(y, mo, d)) == wd})
    sort_cmp(scored, lambda a, b: a['score'] - b['score'])
    best = scored[0]
    if best['wdOK']:
        return {'y': best['y'], 'byWeekday': False}
    alt = [c for c in scored if c['wdOK'] and -7 <= c['diff'] <= 200]
    if alt:
        return {'y': alt[0]['y'], 'byWeekday': True}
    return {'y': best['y'], 'byWeekday': False}


def parse_weeks(s, total=None):
    """"1-5, 7-11", "1,3,5", "wk 1-11", "weeks 1 to 10", "all" -> sorted week numbers."""
    n = total or 11
    t0 = lower(s)
    if test('^(?:all|all weeks|every week|weekly)$', t0):
        return list(range(1, int(n) + 1)) if n >= 1 else []
    t = replace('\\b(?:weeks?|wks?|w)\\.?(?=\\s|\\d|$)', t0, ' ', 'g')
    t = trim(replace('\\s*(?:to|-|\\u2013)\\s*', t, '-', 'g'))
    if not t:
        return None
    if test('^(?:all|every week|weekly)$', t):
        return list(range(1, int(n) + 1)) if n >= 1 else []
    if test('^odd$', t) or test('^even$', t):
        o = []
        i = 1 if t == 'odd' else 2
        while i <= n:
            o.append(i)
            i += 2
        return o
    out = {}
    parts = [p for p in split('[,;&+ ]+', t) if p]
    for p in parts:
        m = rx('^(\\d{1,2})-(\\d{1,2})$').search(p)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            if b < a or b - a > 60:
                return None
            for k in range(a, b + 1):
                out[k] = True
            continue
        m = rx('^(\\d{1,2})$').search(p)
        if m:
            out[int(m.group(1))] = True
            continue
        if test('^(?:and)$', p):
            continue
        return None
    return sorted(out) if out else None


_WEEK_OF = rx('(?:w\\/c|w\\.c\\.?|wc|week commencing|week beginning|week starting|w\\/b|week of)\\s*:?\\s*(.+)$')
_WEEK1 = rx('week\\s*1\\s*(?:begins|starts|commences|is|=|:)?\\s*(?:on\\s*)?(.+)$')
_SEASON_A = rx('(?:season|term|year)\\s*(\\d{4})\\s*[/-]\\s*(\\d{2,4})\\b')
_SEASON_B = rx('\\b(20\\d\\d)\\s*[/-]\\s*(\\d{2})\\b')
_YEAR = rx('\\b(20\\d\\d)\\b')


def find_context(texts, order=None):
    """Week context written in a title row: "w/c 4 January 2027", "week commencing 04/01/27",
    "week beginning Mon 4 Jan", "week 1 begins 11 Jan 2027", "season 2026/27"."""
    ctx = {}
    for s in texts:
        t = lower(s)
        m = _WEEK_OF.search(t)
        if m and ctx.get('weekStart') is None:
            words = m.group(1).split(' ')
            for n in range(min(len(words), 5), 0, -1):
                p = parse_date(' '.join(words[:n]), order)
                if p and not p.get('invalid') and p.get('m'):
                    ctx['weekStart'] = p
                    ctx['weekText'] = s
                    break
        m = _WEEK1.search(t)
        if m and ctx.get('termStart') is None:
            words = m.group(1).split(' ')
            for n in range(min(len(words), 5), 0, -1):
                p = parse_date(' '.join(words[:n]), order)
                if p and not p.get('invalid') and p.get('m'):
                    ctx['termStart'] = p
                    ctx['termText'] = s
                    break
        m = _SEASON_A.search(t) or _SEASON_B.search(t)
        if m and ctx.get('season') is None and full_year(m.group(2)) == int(m.group(1)) + 1:
            ctx['season'] = {'from': int(m.group(1)), 'to': int(m.group(1)) + 1}
        m = _YEAR.search(t)
        if m and ctx.get('year') is None:
            ctx['year'] = int(m.group(1))
    return ctx
