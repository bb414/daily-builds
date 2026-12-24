"""Reading events out of a table or a list of lines, once the layout is known
(a port of src/model/45-extract.js). Every event remembers the cell it came
from, and every cell remembers what was made of it.
"""

import unicodedata

from .core import WD3, clean, day_num, iso_date, hm, lower, monday_of, tidy, valid_date, weekday
from .jscompat import (at, jdiv, jfloor, jmod, js_keys, js_round, jslen, replace, replace_first, rx, split, test,
                       trim, truthy)
from .layout import TOTAL_RE, cell_looks, cell_str, dateish_row, enough_dates, find_codes, read_shift_cell, settle_header_dates
from .parse import (find_context, is_tbc, month_word, parse_date, parse_duration, parse_time, parse_time_range,
                    parse_weeks, resolve_year, settle_range, vote_order, weekday_word)
from .sheets import blank_cell, serial_to_cell


def make_event(o):
    ev = {
        'id': o.get('id'), 'key': o.get('key'), 'calendar': tidy(o.get('calendar')) or '',
        'title': tidy(o.get('title')) or 'Untitled',
        'day': o.get('day'), 'start': o.get('start'), 'endDay': o.get('day'), 'end': None,
        'allDay': truthy(o.get('allDay')), 'tentative': truthy(o.get('tentative')), 'openEnd': truthy(o.get('openEnd')),
        'guessedEnd': truthy(o.get('guessedEnd')),
        'location': tidy(o.get('location')), 'notes': tidy(o.get('notes')), 'category': tidy(o.get('category')),
        'kind': o.get('kind') or 'event', 'status': o.get('status') or 'CONFIRMED', 'src': o.get('src') or None,
        'code': o.get('code') or '', 'homeaway': o.get('homeaway') or '', 'opponent': o.get('opponent') or '',
        'uid': o.get('uid') or '', 'seq': o.get('seq') if truthy(o.get('seq')) else 0, 'flags': [],
    }
    if 'alarm' in o:
        ev['alarm'] = o['alarm']
    if ev['start'] is not None and o.get('end') is not None:
        ev['endDay'] = o['day'] + jfloor(jdiv(o['end'], 1440))
        ev['end'] = jmod(o['end'], 1440)
    elif o.get('endDay') is not None and o.get('allDay'):
        ev['endDay'] = o['endDay']
    if ev['start'] is None and not ev['allDay']:
        ev['allDay'] = True
    # all-day events end at the start of the next day, as calendar files have it
    if ev['allDay'] and ev['endDay'] <= ev['day']:
        ev['endDay'] = ev['day'] + 1
    return ev


_PEOPLE_SPLIT = rx('\\s*(?:,|&|\\band\\b|\\s\\/\\s|\\+|;)\\s*', 'i')


def split_people(t):
    return [x for x in (clean(p) for p in _PEOPLE_SPLIT.split(clean(t))) if x and jslen(x) < 60]


_COMBINING = rx('[\\u0300-\\u036f]', 'g')
_NON_ALNUM = rx('[^a-z0-9]+', 'g')


def norm_key(s):
    t = unicodedata.normalize('NFKD', lower(s))
    return trim(_NON_ALNUM.sub(' ', _COMBINING.sub('', t)))


# --- staff rota, people down the side -------------------------------------------
_LEGEND_A = rx('^\\s*(?:key|legend|codes?)\\b\\s*:?', 'i')
_LEGEND_B = rx('^[A-Za-z][A-Za-z0-9/]{0,4}\\s*(?:=|:)\\s*\\S')


def extract_grid(rows, an, opts, source_id, map_cell=None):
    events, issues, cells = [], [], {}
    order = an['order']
    codes = dict(an['codes'])
    codes.update(opts.get('codes') or {})
    ref = opts.get('ref')
    header = None
    last_day = None
    ctx_rows = []
    unknown_codes = {}
    seq = [0]

    def mark(r, c, info):
        p = map_cell(r, c) if map_cell else {'r': r, 'c': c}
        cells[str(p['r']) + ',' + str(p['c'])] = info

    def src_of(r, c, t):
        s = {'sourceId': source_id, 'text': t}
        s.update(map_cell(r, c) if map_cell else {'r': r, 'c': c})
        return s

    per_person_day = {}

    def name_col_for(hdr):
        first = hdr['cols'][0]['c']
        best, best_n = 0, -1
        for c in range(first):
            # the column with the most different names: a merged title repeated down the side does not win
            seen = set()
            for r in range(hdr['r'] + 1, min(len(rows), hdr['r'] + 40)):
                cell = at(rows[r], c)
                if cell and cell.get('text') and not cell.get('merged') and cell_looks(cell, order) == 'text':
                    seen.add(lower(cell['text']))
            if len(seen) > best_n:
                best_n, best = len(seen), c
        return best

    for r, row in enumerate(rows):
        hits = [h for h in dateish_row(row, order) if h['c'] > 0]
        # two dates make a header only until a wider one has been found
        if enough_dates(row, hits) and not (header and len(hits) < 3 and len(hits) < len(header['cols'])):
            ctx = find_context(list(ctx_rows), order)
            week_start_day = opts.get('weekStart') if opts.get('weekStart') is not None and not header else None
            cw = ctx.get('weekStart') or (an['context'].get('weekStart') if not header else None)
            if week_start_day is None and cw:
                ry = {'y': cw['y']} if cw.get('y') is not None else resolve_year(cw['m'], cw['d'], cw.get('wd'), {'ref': ref})
                if ry:
                    week_start_day = day_num(ry['y'], cw['m'], cw['d'])
            if week_start_day is None and last_day is not None:
                week_start_day = last_day + 1
            settled = settle_header_dates(hits, {'weekStartDay': week_start_day, 'ref': ref, 'fallbackWeek': monday_of(ref + 7)})
            if settled['needWeek']:
                issues.append({'type': 'need-week', 'r': r, 'text': ', '.join(h['text'] for h in hits)})
            header = {'r': r, 'cols': settled['cols']}
            header['nameCol'] = name_col_for(header)
            for x in settled['cols']:
                mark(r, x['c'], {'role': 'header', 'day': x['day']})
                if x['wdMismatch'] is not None:
                    issues.append({'type': 'weekday', 'r': r, 'c': x['c'], 'text': x['text'], 'day': x['day'], 'wd': x['wdMismatch'], 'where': 'header'})
                if x['day'] is not None:
                    last_day = x['day']
            ctx_rows = []
            continue
        if not header:
            for ci, c in enumerate(row):
                if c.get('text'):
                    ctx_rows.append(c['text'])
                    mark(r, ci, {'role': 'title'})
            continue
        # the key to the codes, or a note, sitting under the grid
        key_row = not map_cell and any(codes[k] and (codes[k].get('where') or {}).get('r') == r for k in js_keys(codes))
        if key_row or any(_LEGEND_A.search(c.get('text') or '') or _LEGEND_B.search(c.get('text') or '') for c in row):
            for ci, c in enumerate(row):
                if c.get('text'):
                    mark(r, ci, {'role': 'skip', 'legend': True})
            continue
        name = clean(cell_str(at(row, header['nameCol'])))
        grid_texts = [cell_str(at(row, x['c'])) for x in header['cols']]
        filled = len([g for g in grid_texts if g])
        if not name and not filled:
            ctx_rows = []
            continue
        if not filled or TOTAL_RE.search(name) or ('=' in name and not filled):
            for ci, c in enumerate(row):
                if c.get('text'):
                    ctx_rows.append(c['text'])
                    mark(r, ci, {'role': 'skip'})
            continue
        if name and TOTAL_RE.search(name):
            continue
        person = name or ('Row ' + str(r + 1))
        if not name:
            issues.append({'type': 'no-name', 'r': r})
        mark(r, header['nameCol'], {'role': 'name', 'calendar': person})
        for x in header['cols']:
            cell = at(row, x['c'])
            t = cell_str(cell)
            if x['day'] is None:
                if t:
                    mark(r, x['c'], {'role': 'unread', 'reason': 'no date for this column'})
                continue
            if cell and cell['kind'] == 'time':
                k = {'status': 'unread', 'reason': 'a single time with no finish'}
            else:
                k = read_shift_cell(t, codes)
            if k['status'] == 'blank':
                continue
            if k['status'] == 'off':
                mark(r, x['c'], {'role': 'off', 'calendar': person})
                continue
            if k['status'] == 'leave':
                if opts.get('includeLeave') is False:
                    mark(r, x['c'], {'role': 'leave', 'calendar': person, 'skipped': True})
                    continue
                eid = source_id + ':' + str(seq[0])
                seq[0] += 1
                events.append(make_event({'id': eid, 'key': person + '|' + iso_date(x['day']) + '|leave', 'calendar': person,
                                          'title': k['leave'], 'day': x['day'], 'allDay': True, 'kind': 'leave',
                                          'src': src_of(r, x['c'], t)}))
                mark(r, x['c'], {'role': 'leave', 'calendar': person, 'ids': [eid]})
                continue
            if k['status'] == 'unread':
                if k.get('code'):
                    unknown_codes.setdefault(k['code'], []).append({'r': r, 'c': x['c'], 'calendar': person, 'day': x['day']})
                else:
                    issues.append({'type': 'unread', 'r': r, 'c': x['c'], 'text': t, 'reason': k['reason'], 'calendar': person})
                mark(r, x['c'], {'role': 'unread', 'reason': k['reason'], 'calendar': person})
                continue
            ids = []
            for s in k['shifts']:
                eid = source_id + ':' + str(seq[0])
                seq[0] += 1
                label = (s['label'] + ' shift') if s.get('label') else ((s['code'] + ' shift') if s.get('code') else 'Shift')
                pd = person + '|' + str(x['day'])
                per_person_day[pd] = per_person_day.get(pd, 0) + 1
                end = s['start'] + (opts.get('openEndMinutes') or 240) if s.get('openEnd') else s.get('end')
                ev = make_event({'id': eid, 'key': person + '|' + iso_date(x['day']) + '|' + str(per_person_day[pd] - 1),
                                 'calendar': person, 'title': label, 'day': x['day'], 'start': s.get('start'), 'end': end,
                                 'kind': 'shift', 'code': s.get('code') or '', 'openEnd': bool(s.get('openEnd')),
                                 'notes': k.get('note') or '', 'src': src_of(r, x['c'], t)})
                if s.get('notes'):
                    ev['readNotes'] = list(s['notes'])
                events.append(ev)
                ids.append(eid)
            mark(r, x['c'], {'role': 'shift', 'calendar': person, 'ids': ids})
    for code in js_keys(unknown_codes):
        issues.append({'type': 'unknown-code', 'code': code, 'cells': unknown_codes[code]})
    return {'events': events, 'issues': issues, 'cells': cells, 'codes': codes}


# --- one event per row -------------------------------------------------------------
_SPLIT_WHO = rx('^(?:who|name|names|person|people|staff|employee|driver|assigned to|volunteer|player|attendees|worker)$')
_TITLE_TIME_A = rx('\\b(?:ko|k\\.o\\.?|kick[- ]off|from|at|@|starts?)\\s*:?\\s*(\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm)?)\\b', 'i')
_TITLE_TIME_B = rx('\\b(\\d{1,2}(?:[:.]\\d{2})\\s*(?:am|pm)?|\\d{1,2}\\s*(?:am|pm))\\b', 'i')
_FIXTURE = rx('^(?:(.*?)\\s+)?(?:v|vs\\.?|versus)\\s+(.+)$', 'i')
_POSTPONED_NOTE = rx('\\bp\\s*-\\s*p\\b\\s*,?\\s*|postponed\\s*,?\\s*', 'gi')


def extract_list(rows, an, opts, source_id):
    pick = an['pick'] if an.get('pick') and an['pick']['layout'] == 'list' else next(
        (c for c in (an.get('candidates') or []) if c['layout'] == 'list'), None)
    roles = opts.get('roles') or (pick['roles'] if pick else [])
    if opts.get('roles'):
        header = opts['header'] if opts.get('header') is not None else (pick['header'] if pick else -1)
    else:
        header = pick['header'] if pick else -1
    col = {}
    for x in roles:
        if x['role'] != 'ignore' and col.get(x['role']) is None:
            col[x['role']] = x['c']
    notes_cols = [x['c'] for x in roles if x['role'] == 'notes']
    events, issues, cells = [], [], {}
    order = an['order']
    ref = opts.get('ref')
    prev_day = None
    section = ''
    month_ctx = None
    seq = 0
    year_guessed = year_by_weekday = carried = 0
    key_count = {}

    def head_of(c):
        x = next((r for r in roles if r['c'] == c), None)
        return lower(x['header']) if x else ''
    # one calendar per person when the column names who works it; a lead, host or lecturer goes in the notes
    split_who = (col.get('who') is not None and col.get('weeks') is None and col.get('day') is None
                 and bool(_SPLIT_WHO.search(head_of(col['who']))))
    if opts.get('calendarBy'):
        calendar_by = opts['calendarBy']
    elif split_who:
        calendar_by = 'who'
    elif col.get('category') is not None and test('team|squad|group', head_of(col['category']), 'i'):
        calendar_by = 'category'
    else:
        calendar_by = 'none'
    default_cal = opts.get('calendarName') or opts.get('defaultCalendarName') or 'Calendar'
    key_cal = default_cal
    if opts.get('termStart') is not None:
        term_start = monday_of(opts['termStart'])
    else:
        term_start = term_day(an['context']['termStart'], ref) if an['context'].get('termStart') else None
    need_term = False
    header_texts = '|'.join(lower(c.get('text')) for c in rows[header]) if header >= 0 else None
    for r in range(header + 1, len(rows)):
        row = rows[r]
        non_blank = [c for c in row if c.get('text')]
        if not non_blank:
            continue
        if header_texts and '|'.join(lower(c.get('text')) for c in row) == header_texts:
            cells[r] = {'role': 'header'}
            continue

        def get(role):
            return (at(row, col[role]) or blank_cell()) if col.get(role) is not None else blank_cell()
        # a heading row: a month, or a team or section name (even when it sits in the date column)
        lone = non_blank[0]['text'] if (len(non_blank) == 1 or all(c['text'] == non_blank[0]['text'] for c in non_blank)) else None
        if lone:
            if non_blank[0]['kind'] in ('date', 'datetime'):
                lone_is_date = True
            else:
                pd0 = parse_date(lone, order)
                lone_is_date = bool(pd0 and not parse_date(lone, order).get('weekdayOnly'))
        else:
            lone_is_date = False
        if lone and not lone_is_date:
            t = non_blank[0]['text']
            mw = rx('^([a-z]+)\\s*(\\d{4})?$', 'i').search(t)
            if mw and month_word(mw.group(1)):
                month_ctx = {'m': month_word(mw.group(1)), 'y': int(mw.group(2)) if mw.group(2) else None}
                cells[r] = {'role': 'section'}
                continue
            section = t
            cells[r] = {'role': 'section', 'section': t}
            continue
        # when
        day = start = end_min = None
        tentative = False
        wd_given = None
        date_text = ''
        time_from_date = None
        invalid = None
        dcell = get('datetime') if col.get('datetime') is not None else get('date')
        if (not dcell.get('text') and prev_day is not None and (col.get('date') is not None or col.get('datetime') is not None)
                and (get('title').get('text') or get('opponent').get('text'))):
            day = prev_day
            carried += 1
        elif dcell['kind'] in ('date', 'datetime'):
            day = dcell['day']
            if dcell['kind'] == 'datetime' and truthy(dcell.get('min')):
                time_from_date = dcell['min']
        elif dcell['kind'] == 'number' and 20000 < dcell['num'] < 80000:
            sc = serial_to_cell(dcell['num'], 'datetime', False)
            day = sc['day']
            if truthy(sc.get('min')):
                time_from_date = sc['min']
        elif dcell.get('text'):
            date_text = dcell['text']
            p = parse_date(dcell['text'], order)
            if p and p.get('invalid'):
                invalid = p
            elif p and p.get('weekdayOnly') and truthy(p.get('dayOfMonth')) and month_ctx:
                ry = {'y': month_ctx['y']} if month_ctx['y'] else resolve_year(month_ctx['m'], p['dayOfMonth'], p['wd'], {'ref': ref, 'prev': prev_day})
                if ry and valid_date(ry['y'], month_ctx['m'], p['dayOfMonth']):
                    day = day_num(ry['y'], month_ctx['m'], p['dayOfMonth'])
                else:
                    invalid = {'text': dcell['text']}
                wd_given = p['wd']
            elif p and not p.get('weekdayOnly'):
                y = p['y']
                if y is None:
                    ry = resolve_year(p['m'], p['d'], p['wd'], {'ref': ref, 'prev': prev_day})
                    if ry:
                        y = ry['y']
                        year_guessed += 1
                        if ry['byWeekday']:
                            year_by_weekday += 1
                if y is not None:
                    day = day_num(y, p['m'], p['d'])
                else:
                    invalid = {'text': dcell['text']}
                wd_given = p['wd']
                if p.get('rest'):
                    rr = parse_time_range(p['rest'])
                    if rr:
                        start = rr['start']
                        end_min = None if rr['openEnd'] else rr['end']
                    else:
                        tt = parse_time(p['rest'])
                        if tt:
                            time_from_date = tt['min']
                        elif is_tbc(p['rest']):
                            tentative = True
        if invalid:
            issues.append({'type': 'invalid-date', 'r': r, 'text': dcell.get('text')})
            cells[r] = {'role': 'unread', 'reason': 'there is no ' + dcell.get('text')}
            continue
        day_cell = get('day')
        if day_cell.get('text'):
            w = weekday_word(day_cell['text'])
            if w is not None:
                wd_given = w
        # weekly timetable rows: a weekday and a weeks pattern, no date
        week_days = None
        if day is None and wd_given is not None and (col.get('weeks') is not None or col.get('day') is not None):
            wk = parse_weeks(get('weeks')['text'], opts.get('termWeeks') or 11) if col.get('weeks') is not None and get('weeks').get('text') else None
            weeks = wk or list(range(1, (opts.get('termWeeks') or 11) + 1))
            if term_start is None:
                need_term = True
            ts = term_start if term_start is not None else monday_of(ref + 7)
            week_days = [{'day': ts + (w - 1) * 7 + wd_given, 'week': w} for w in weeks]
        if day is None and not week_days:
            if dcell.get('text') or date_text:
                txt = dcell.get('text') or date_text
                issues.append({'type': 'unread', 'r': r, 'text': txt, 'reason': 'could not read "' + txt + '" as a date'})
                cells[r] = {'role': 'unread', 'reason': 'could not read the date'}
            else:
                cells[r] = {'role': 'skip'}
            continue
        # times
        range_cell, start_cell, end_cell = get('range'), get('start'), get('end')
        if start is None and range_cell.get('text'):
            if is_tbc(range_cell['text']):
                tentative = True
            else:
                rr = parse_time_range(range_cell['text'])
                if rr:
                    start = rr['start']
                    end_min = None if rr['openEnd'] else rr['end']
                else:
                    tt = parse_time(range_cell['text'])
                    if tt:
                        start = tt['min']
                    else:
                        issues.append({'type': 'unread', 'r': r, 'c': col.get('range'), 'text': range_cell['text'],
                                       'kept': True, 'reason': 'could not read "' + range_cell['text'] + '" as a time'})
        if start is None and (start_cell.get('text') or start_cell['kind'] in ('time', 'number')):
            if start_cell['kind'] == 'time':
                start = start_cell['min']
            elif start_cell['kind'] == 'number' and 0 <= start_cell['num'] < 1:
                start = js_round(start_cell['num'] * 1440)
            elif is_tbc(start_cell.get('text')):
                tentative = True
            else:
                rr = parse_time_range(start_cell.get('text'))
                if rr:
                    start = rr['start']
                    end_min = None if rr['openEnd'] else rr['end']
                else:
                    tt = parse_time(start_cell.get('text'))
                    if tt:
                        start = tt['min']
        if start is None and time_from_date is not None:
            start = time_from_date
        if start is not None and end_min is None and (end_cell.get('text') or end_cell['kind'] == 'time'):
            em = None
            if end_cell['kind'] == 'time':
                em = end_cell['min']
            elif end_cell['kind'] == 'number' and 0 <= end_cell['num'] < 1:
                em = js_round(end_cell['num'] * 1440)
            else:
                tt = parse_time(end_cell.get('text'))
                if tt:
                    s = settle_range({'min': start, 'half': 'pm' if start >= 720 else None, 'exact': True}, tt)
                    em = s['end'] if s else None
            if em is not None:
                end_min = em + 1440 if em <= start else em
        if start is not None and end_min is None and get('duration').get('text'):
            d = parse_duration(get('duration')['text'])
            if truthy(d):
                end_min = start + d
        # words
        title_text, opp_text = get('title').get('text') or '', get('opponent').get('text') or ''
        ha = ''
        ha_text = lower(get('homeaway').get('text'))
        if test('^(?:h|home)$', ha_text):
            ha = 'H'
        elif test('^(?:a|away)$', ha_text):
            ha = 'A'
        elif test('^(?:n|neutral)$', ha_text):
            ha = 'N'
        title, opponent = title_text, ''
        if start is None and not tentative and title_text:
            tm = _TITLE_TIME_A.search(title_text) or _TITLE_TIME_B.search(title_text)
            if tm:
                tt = parse_time(tm.group(1))
                if tt:
                    start = tt['min']
        if not opp_text and title_text:
            fm = _FIXTURE.search(title_text)
            if fm:
                opponent = clean(replace('\\s*\\((?:h|a|home|away|n)\\)\\s*$', fm.group(2), '', 'i'))
                hm3 = rx('\\((h|a|home|away|n)\\)\\s*$', 'i').search(title_text)
                if hm3 and not ha:
                    ha = hm3.group(1)[0].upper()
        opp_note = ''
        if opp_text:
            opponent = replace('^(?:v|vs\\.?|versus)\\s+', opp_text, '', 'i')
            hm2 = rx('\\s*\\((h|a|home|away|n)\\)\\s*$', 'i').search(opponent)
            if hm2:
                ha = ha or hm2.group(1)[0].upper()
                opponent = opponent[:hm2.start()]
            # "Portslade Pirates (P-P, new date to follow)": the note comes off the name
            pm = rx('\\s*\\(([^)]*)\\)\\s*$').search(opponent)
            if pm:
                opp_note = clean(pm.group(1))
                opponent = clean(opponent[:pm.start()])
            if test('\\bp\\s*-\\s*p\\b|postpon', opp_note, 'i'):
                tentative = True
                rest_note = _POSTPONED_NOTE.sub('', opp_note)
                opp_note = 'Postponed' + ((': ' + rest_note) if rest_note else '')
            title = ((title_text + ' ') if title_text else '') + 'v ' + opponent + ((' (' + ha + ')') if ha else '')
        if title and get('subtitle').get('text') and not opponent:
            title = title + ': ' + get('subtitle')['text']
        if not title:
            title = (get('subtitle').get('text') or get('category').get('text') or section or opts.get('titleFallback')
                     or get('location').get('text') or 'Event')
        status_text = lower(get('status').get('text'))
        status = 'TENTATIVE' if tentative else 'CONFIRMED'
        if test('cancel', status_text):
            status = 'CANCELLED'
        elif test('postpon|tbc|provisional|pencil|tentative|maybe', status_text):
            status = 'TENTATIVE'
            tentative = True
        if test('\\b(?:postponed|cancelled|called off)\\b', title, 'i'):
            status = 'CANCELLED' if test('cancel|called off', title, 'i') else 'TENTATIVE'
        note_bits = [t for t in ((at(row, c) or {}).get('text') for c in notes_cols) if t]
        if opp_note:
            note_bits.insert(0, opp_note)
        if col.get('who') is not None and calendar_by != 'who' and get('who').get('text'):
            h = next(x for x in roles if x['c'] == col['who'])['header']
            note_bits.insert(0, ((h[0].upper() + h[1:].lower()) if h else 'With') + ': ' + get('who')['text'])
        notes = ' \u00b7 '.join(note_bits)
        location = get('location').get('text') or ''
        if not location and ha == 'H' and opts.get('homeVenue'):
            location = opts['homeVenue']
        category = get('category').get('text') or section
        kind = 'fixture' if (opponent or ha) else ('class' if week_days else 'event')
        guessed_end = False
        if start is not None and end_min is None:
            dm = opts.get('defaultMinutes')
            mins = dm.get(kind) if dm else None
            if not truthy(mins):
                mins = 120 if kind == 'fixture' else (60 if kind == 'class' else 120)
            end_min = start + mins
            guessed_end = True
        people = [default_cal]
        if calendar_by == 'who' and get('who').get('text'):
            people = split_people(get('who')['text'])
        elif calendar_by == 'who' and col.get('who') is not None:
            people = [opts.get('unassignedName') or 'Not assigned']
        elif calendar_by == 'category' and category:
            people = [category]
        ids = []
        instances = week_days or [{'day': day, 'week': None}]
        for inst in instances:
            for person in people:
                eid = source_id + ':' + str(seq)
                seq += 1
                kp = key_cal if person == default_cal else person
                if opponent:
                    base_key = kp + '|v|' + norm_key(opponent) + '|' + ha
                elif inst['week'] is not None:
                    base_key = (kp + '|' + norm_key(title) + '|' + WD3[wd_given] + '|' + (hm(start) if start is not None else '')
                                + '|w' + str(inst['week']))
                else:
                    base_key = kp + '|' + iso_date(inst['day']) + '|' + norm_key(title)
                key_count[base_key] = key_count.get(base_key, 0) + 1
                key = base_key + '|' + str(key_count[base_key]) if key_count[base_key] > 1 else base_key
                src_c = col['date'] if col.get('date') is not None else (col['datetime'] if col.get('datetime') is not None else 0)
                ev = make_event({'id': eid, 'key': key, 'calendar': person, 'title': title, 'day': inst['day'], 'start': start,
                                 'end': end_min if start is not None else None, 'allDay': start is None, 'tentative': tentative,
                                 'guessedEnd': guessed_end, 'location': location, 'notes': notes, 'category': category,
                                 'kind': kind, 'status': status, 'homeaway': ha, 'opponent': opponent,
                                 'src': {'sourceId': source_id, 'r': r, 'c': src_c, 'text': dcell.get('text') or day_cell.get('text')}})
                if inst['week'] is not None:
                    ev['week'] = inst['week']
                if wd_given is not None and inst['week'] is None and weekday(inst['day']) != wd_given:
                    issue_c = col['day'] if (col.get('day') is not None and day_cell.get('text')) else (col['date'] if col.get('date') is not None else 0)
                    issue_text = (dcell.get('text') or '') + ((' (' + day_cell['text'] + ')') if (day_cell.get('text') and col.get('day') is not None) else '')
                    issues.append({'type': 'weekday', 'r': r, 'c': issue_c, 'text': issue_text, 'day': inst['day'], 'wd': wd_given,
                                   'ids': [eid], 'where': 'row'})
                events.append(ev)
                ids.append(eid)
        cells[r] = {'role': 'event', 'ids': ids}
        if day is not None:
            prev_day = day
    if year_guessed:
        issues.append({'type': 'year-guessed', 'count': year_guessed, 'byWeekday': year_by_weekday})
    if carried:
        issues.append({'type': 'carried-date', 'count': carried})
    if need_term:
        issues.append({'type': 'need-term'})
    return {'events': events, 'issues': issues, 'cells': cells, 'columns': roles, 'header': header, 'calendarBy': calendar_by}


def range_arr(a, b):
    return list(range(a, b + 1))


def term_day(p, ref):
    if not p:
        return None
    ry = {'y': p['y']} if p.get('y') is not None else resolve_year(p['m'], p['d'], p.get('wd'), {'ref': ref})
    # teaching weeks run Monday to Sunday even when the term starts mid-week
    return monday_of(day_num(ry['y'], p['m'], p['d'])) if ry else None


# --- class timetable: times down, weekdays across -------------------------------------
_TT_WEEKS = rx('\\(?\\b(?:weeks?|wks?)\\s*([\\d,\\s\\u2013-]+)\\)?', 'i')
_TT_ROOM = rx('\\s(?:@|room|rm\\.?)\\s*([A-Za-z0-9.\\- ]+)$', 'i')
_TT_PAREN = rx('\\s*\\(([^)]{1,24}\\d[^)]{0,8})\\)\\s*$')


def extract_timetable(rows, an, opts, source_id):
    pick = next((c for c in (an.get('candidates') or []) if c['layout'] == 'timetable'), None)
    events, issues, cells = [], [], {}
    if not pick:
        return {'events': events, 'issues': [{'type': 'layout', 'text': 'no weekday headings found'}], 'cells': cells}
    if opts.get('termStart') is not None:
        term_start = monday_of(opts['termStart'])
    else:
        term_start = term_day(an['context']['termStart'], opts.get('ref')) if an['context'].get('termStart') else None
    if term_start is None:
        issues.append({'type': 'need-term'})
    ts = term_start if term_start is not None else monday_of(opts['ref'] + 7)
    slots = []
    for r in range(pick['header'] + 1, len(rows)):
        c0 = at(rows[r], 0) or blank_cell()
        s = e = None
        if c0['kind'] == 'time':
            s = c0['min']
        else:
            rr = parse_time_range(c0.get('text') or '')
            if rr:
                s, e = rr['start'], rr['end']
            else:
                tt = parse_time(c0.get('text') or '')
                if tt:
                    s = tt['min']
        slots.append({'r': r, 'start': s, 'end': e})
    for i, sl in enumerate(slots):
        if sl['end'] is None and sl['start'] is not None:
            nx = next((x for x in slots[i + 1:] if x['start'] is not None), None)
            sl['end'] = nx['start'] if nx else sl['start'] + 60
    key_count = {}
    continued = set()
    seq = 0
    cal_name = opts.get('calendarName') or opts.get('defaultCalendarName') or 'Timetable'
    term_weeks = opts.get('termWeeks') or 11
    for dc in pick['dayCols']:
        for i, sl in enumerate(slots):
            cell = at(rows[sl['r']], dc['c'])
            if (not cell or not cell.get('text') or cell.get('merged') or sl['start'] is None
                    or (str(sl['r']) + ',' + str(dc['c'])) in continued):
                continue
            end_slot = sl
            span = cell.get('span')
            if span and span['rows'] > 1:
                end_slot = slots[min(len(slots) - 1, i + span['rows'] - 1)]
            else:
                # the same text continuing down in the next slots counts as one longer class
                for k in range(i + 1, len(slots)):
                    nc = at(rows[slots[k]['r']], dc['c'])
                    if nc and nc.get('text') == cell['text'] and not nc.get('merged'):
                        end_slot = slots[k]
                        continued.add(str(slots[k]['r']) + ',' + str(dc['c']))
                    else:
                        break
            text = cell['text']
            weeks = None
            wm = _TT_WEEKS.search(text)
            if wm:
                weeks = parse_weeks(wm.group(1), term_weeks)
                text = clean(replace_first(text, wm.group(0), ''))
            wl = weeks or range_arr(1, term_weeks)
            loc = ''
            lm = _TT_ROOM.search(text)
            if lm:
                loc = clean(replace('^\\s*@\\s*', lm.group(0), ''))
                text = clean(text[:lm.start()])
            pm = _TT_PAREN.search(text) if not loc else None
            if pm and not test('week|wk', pm.group(1), 'i'):
                loc = clean(pm.group(1))
                text = clean(text[:pm.start()])
            ids = []
            for w in wl:
                eid = source_id + ':' + str(seq)
                seq += 1
                base_key = cal_name + '|' + norm_key(text) + '|' + WD3[dc['w']] + '|' + hm(sl['start']) + '|w' + str(w)
                key_count[base_key] = key_count.get(base_key, 0) + 1
                ev = make_event({'id': eid, 'key': base_key + '|' + str(key_count[base_key]) if key_count[base_key] > 1 else base_key,
                                 'calendar': cal_name, 'title': text, 'day': ts + (w - 1) * 7 + dc['w'], 'start': sl['start'],
                                 'end': end_slot['end'], 'location': loc, 'kind': 'class',
                                 'src': {'sourceId': source_id, 'r': sl['r'], 'c': dc['c'], 'text': cell['text']}})
                ev['week'] = w
                events.append(ev)
                ids.append(eid)
            cells[str(sl['r']) + ',' + str(dc['c'])] = {'role': 'shift', 'ids': ids, 'calendar': cal_name}
    return {'events': events, 'issues': issues, 'cells': cells}


# --- fixture lists and other lines of text -----------------------------------------------
def cut_at(text, m):
    """The text with the match cut out where it was found (a space left in its place)."""
    return text[:m.start()] + ' ' + text[m.end():]


def date_prefix(words, order):
    for n in range(min(6, len(words)), 0, -1):
        p = parse_date(' '.join(words[:n]), order)
        if p and (p.get('invalid') or (not p.get('rest') and (p.get('m') or (p.get('weekdayOnly') and p.get('dayOfMonth') is not None)))):
            return {'n': n, 'p': p}
    return None


_MEET = rx('\\bmeet(?:ing)?(?:\\s+at)?\\s*:?\\s*(\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm)?)', 'i')
_KO_A = rx('\\b(?:ko|k\\.o\\.?|kick[- ]?off)\\s*:?\\s*(tbc|tba|\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm)?)', 'i')
_KO_B = rx('(\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm)?)\\s*(?:ko|k\\.o\\.?|kick[- ]?off)\\b', 'i')
_LINE_RANGE = rx('(\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm)?\\s*(?:-|\\u2013|to|till|until)\\s*(?:\\d{1,2}(?:[:.]\\d{2})?\\s*(?:am|pm)?|late|close))', 'i')
_LINE_TIME = rx('\\b(\\d{1,2}[:.]\\d{2}\\s*(?:am|pm)?|\\d{1,2}\\s*(?:am|pm))(?=$|[\\s,)])', 'i')
_LINE_TBC = rx('\\b(?:time\\s+)?(?:tbc|tba)\\b', 'i')
_HA_A = rx('\\((h|a|home|away|n)\\)', 'i')
_HA_B = rx('(?:^|\\s)(h|a)$', 'i')
_AT_PLACE = rx('\\s@\\s*([^,()]+)$')
_V_BEFORE = rx('\\b(?:v|vs)\\b', 'i')
_NOT_PLACE = rx('\\b(?:postpon\\w*|cancel+ed|called off|abandoned|rearranged|tb[ca]|void|walkover|ref)\\b|[()]', 'i')
_NO_FIXTURE = rx('^(?:no fixture|no game|no match|bye|free (?:week|weekend))\\b', 'i')


def extract_lines(lines, opts, source_id):
    events, issues, cells = [], [], {}
    all_text = '\n'.join(lines)
    order = opts.get('order') or vote_order(lines)['order']
    codes = find_codes(None, lines)
    prev_day = None
    section = ''
    month_ctx = None
    seq = 0
    year_guessed = 0
    last = None
    key_count = {}
    cal_name = opts.get('calendarName') or opts.get('defaultCalendarName') or 'Fixtures'
    title_line = None
    ref = opts.get('ref')
    # a first line with no date names the list; a name chosen by you still wins
    first = next((x for x in (clean(ln) for ln in lines) if x), '')
    is_month = test('^([A-Za-z]+)\\s*(\\d{4})?$', first) and month_word(first.split(' ')[0])
    if first and not is_month and jslen(first) <= 90 and not date_prefix(first.split(' '), order):
        t = clean(split(':|\\s[\\u2013-]\\s', first)[0])
        if t and len(t.split(' ')) <= 8:
            title_line = first
            if not opts.get('calendarName'):
                cal_name = t
    for li, line0 in enumerate(lines):
        line = clean(line0)
        if not line:
            continue
        if title_line and line == title_line and not cells:
            cells[li] = {'role': 'title'}
            continue
        words = line.split(' ')
        dp = date_prefix(words, order)
        if not dp:
            mw = rx('^([A-Za-z]+)\\s*(\\d{4})?$').search(line)
            if mw and month_word(mw.group(1)):
                month_ctx = {'m': month_word(mw.group(1)), 'y': int(mw.group(2)) if mw.group(2) else None}
                cells[li] = {'role': 'section'}
                continue
            if test('^[A-Za-z][A-Za-z0-9/]{0,4}\\s*(?:=|:)\\s*\\d', line) and codes:
                cells[li] = {'role': 'skip'}
                continue
            if len(words) <= 5 and not test('[.!?]$', line) and not test('\\d{1,2}[:.]\\d{2}', line):
                section = trim(replace('[:\\u2013-]+$', line, ''))
                cells[li] = {'role': 'section', 'section': section}
                continue
            if last:
                last['notes'] = clean(((last['notes'] + ' ') if last['notes'] else '') + line)
                cells[li] = {'role': 'note', 'ids': [last['id']]}
                continue
            cells[li] = {'role': 'skip'}
            continue
        p = dp['p']
        if p.get('invalid'):
            issues.append({'type': 'invalid-date', 'r': li, 'text': ' '.join(words[:dp['n']])})
            cells[li] = {'role': 'unread', 'reason': 'there is no such date'}
            continue
        wd_given = p.get('wd')
        if p.get('weekdayOnly'):
            if not month_ctx:
                issues.append({'type': 'unread', 'r': li, 'text': line, 'reason': 'a day with no month'})
                cells[li] = {'role': 'unread', 'reason': 'no month'}
                continue
            ry = {'y': month_ctx['y']} if month_ctx['y'] else resolve_year(month_ctx['m'], p['dayOfMonth'], p['wd'], {'ref': ref, 'prev': prev_day})
            if not ry or not valid_date(ry['y'], month_ctx['m'], p['dayOfMonth']):
                issues.append({'type': 'invalid-date', 'r': li, 'text': line})
                cells[li] = {'role': 'unread', 'reason': 'there is no such date'}
                continue
            day = day_num(ry['y'], month_ctx['m'], p['dayOfMonth'])
        else:
            y = p['y']
            if y is None:
                ry = resolve_year(p['m'], p['d'], p['wd'], {'ref': ref, 'prev': prev_day})
                if not ry:
                    issues.append({'type': 'invalid-date', 'r': li, 'text': ' '.join(words[:dp['n']])})
                    cells[li] = {'role': 'unread', 'reason': 'there is no such date'}
                    continue
                y = ry['y']
                year_guessed += 1
            day = day_num(y, p['m'], p['d'])
        rest = replace('^[\\s,:|\\u2013-]+', ' '.join(words[dp['n']:]), '')
        start = end_min = meet = None
        tentative = meet_bare = False
        ha = ''
        location = ''
        m = _MEET.search(rest)
        if m:
            tt = parse_time(m.group(1))
            if tt:
                meet = tt['min']
                meet_bare = not tt.get('half') and not tt.get('exact')
                rest = cut_at(rest, m)
        m = _KO_A.search(rest) or _KO_B.search(rest)
        if m:
            if test('tb', m.group(1), 'i'):
                tentative = True
            else:
                tt = parse_time(m.group(1))
                if tt:
                    start = tt['min']
            rest = cut_at(rest, m)
        if start is None and not tentative:
            m = _LINE_RANGE.search(rest)
            if m:
                rr = parse_time_range(m.group(1))
                if rr:
                    start = rr['start']
                    end_min = None if rr['openEnd'] else rr['end']
                    rest = cut_at(rest, m)
        if start is None and not tentative:
            m = _LINE_TIME.search(rest)
            if m:
                tt = parse_time(m.group(1))
                if tt:
                    start = tt['min']
                    rest = cut_at(rest, m)
        if start is None and not tentative:
            tb = _LINE_TBC.search(rest)
            if tb:
                tentative = True
                rest = cut_at(rest, tb)
        m = _HA_A.search(rest) or _HA_B.search(trim(rest))
        if m:
            # the second pattern is matched on the trimmed text, and its place used in the untrimmed one, as the JS does
            ha = m.group(1)[0].upper()
            # "v Brighton Belles (A)  Withdean Sports Complex": what follows the mark is the venue
            after = clean(replace('^[\\s,|\\u2013-]+', rest[m.end():], ''))
            after = replace('[\\s,;|]+$', replace('\\s*,(?:\\s*,)+', after, ',', 'g'), '')
            # a status or a note after the mark ("postponed", "ref TBC", "(rearranged)") is not a place
            not_place = bool(_NOT_PLACE.search(after))
            if after and not not_place and '@' not in after and _V_BEFORE.search(rest[:m.start()]):
                if len(after.split(' ')) <= 8:
                    location = after
                    rest = rest[:m.start()]
                else:
                    rest = cut_at(rest, m)
            else:
                rest = cut_at(rest, m)
        padded = ' ' + trim(rest)
        m = _AT_PLACE.search(padded)
        if m:
            location = clean(m.group(1))
            rest = padded[:m.start()]
        if _NO_FIXTURE.search(clean(rest)):
            if p.get('y') is None and not p.get('weekdayOnly'):
                year_guessed -= 1
            cells[li] = {'role': 'skip', 'reason': 'no fixture'}
            continue
        title = clean(replace('^[\\s,|\\u2013-]+|[\\s,|\\u2013-]+$', replace('\\s[|\\u2013-]\\s', rest, ' ', 'g'), '', 'g'))
        opponent = ''
        om = _FIXTURE.search(title)
        if om:
            opponent = clean(om.group(2))
        if opponent and ha:
            title = title + ' (' + ha + ')'
        if not title:
            title = section or 'Event'
        kind = 'fixture' if (opponent or ha) else 'event'
        # "meet 7.30" before an 8.15pm game is half past seven in the evening
        if meet is not None and meet_bare and start is not None and start >= 720 and meet < 720 and meet + 720 <= start:
            meet += 720
        if meet is not None and opts.get('startAtMeet') and start is not None:
            end_min = end_min if end_min is not None else start + 120
            start = meet
        guessed_end = False
        if start is not None and end_min is None:
            dm = opts.get('defaultMinutes')
            mins = dm.get(kind) if dm else None
            end_min = start + (mins if truthy(mins) else 120)
            guessed_end = True
        if end_min is not None and end_min <= (start or 0):
            end_min += 1440
        if not location and ha == 'H' and opts.get('homeVenue'):
            location = opts['homeVenue']
        notes = ('Meet ' + hm(meet)) if meet is not None else ''
        cal = section if (opts.get('calendarBy') == 'category' and section) else cal_name
        # a name taken from the file name stays out of the key, so renaming the file keeps the IDs
        kc = section if (opts.get('calendarBy') == 'category' and section) else cal_name
        eid = source_id + ':' + str(seq)
        seq += 1
        base_key = (kc + '|v|' + norm_key(opponent) + '|' + ha) if opponent else (kc + '|' + iso_date(day) + '|' + norm_key(title))
        key_count[base_key] = key_count.get(base_key, 0) + 1
        ev = make_event({'id': eid, 'key': base_key + '|' + str(key_count[base_key]) if key_count[base_key] > 1 else base_key,
                         'calendar': cal, 'title': title, 'day': day, 'start': start, 'end': end_min if start is not None else None,
                         'allDay': start is None, 'tentative': tentative, 'guessedEnd': guessed_end, 'location': location,
                         'notes': notes, 'category': section, 'kind': kind, 'homeaway': ha, 'opponent': opponent,
                         'status': 'TENTATIVE' if tentative else 'CONFIRMED', 'src': {'sourceId': source_id, 'r': li, 'c': 0, 'text': line}})
        if test('\\b(?:postponed|cancelled|called off)\\b', title, 'i'):
            ev['status'] = 'CANCELLED' if test('cancel|called off', title, 'i') else 'TENTATIVE'
        if wd_given is not None and weekday(day) != wd_given:
            issues.append({'type': 'weekday', 'r': li, 'c': 0, 'text': ' '.join(words[:dp['n']]), 'day': day, 'wd': wd_given,
                           'ids': [eid], 'where': 'line'})
        events.append(ev)
        last = ev
        cells[li] = {'role': 'event', 'ids': [eid]}
        prev_day = day
    if year_guessed:
        issues.append({'type': 'year-guessed', 'count': year_guessed})
    if not events and any(clean(ln) for ln in lines):
        issues.append({'type': 'no-dates', 'text': opts.get('sourceName') or cal_name})
    return {'events': events, 'issues': issues, 'cells': cells, 'order': order, 'allText': all_text}
