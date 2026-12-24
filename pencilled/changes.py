"""Changes since the version people were sent, the update file that moves
their calendar entries rather than adding copies, and hours counted back out
of any calendar (a port of src/model/80-changes.js).
"""

from .checks import real_minutes
from .core import MON3, WD3, clean, day_num, from_day_num, hm, iso_date, lower, monday_of, short_date, weekday
from .jscompat import js_keys, js_str, jdiv, join, js_round, nz, replace, sort_cmp, str_lt, to_fixed, truthy
from .output import first_name, to_csv, to_ics, uid_for


def live_only(evs):
    return [e for e in evs if e.get('status') != 'CANCELLED']


def same_time(a, b):
    return (a.get('allDay') == b.get('allDay') and a['day'] == b['day']
            and (truthy(a.get('allDay')) or (a.get('start') == b.get('start') and a.get('end') == b.get('end') and a.get('endDay') == b.get('endDay'))))


def _by_day_start(p, q):
    return (p['day'] - q['day']) or ((p.get('start') or 0) - (q.get('start') or 0))


def diff_events(old_events, new_events):
    """Returns {'calendars': {name: {'added', 'removed', 'changed', 'same'}}, 'counts'}."""
    def by_key(lst):
        m = {}
        for e in live_only(lst):
            k = js_str(e['calendar']) + '\u0001' + js_str(e.get('key'))
            n = 1
            while m.get(k):
                n += 1
                k = js_str(e['calendar']) + '\u0001' + js_str(e.get('key')) + '#' + str(n)
            m[k] = e
        return m
    a, b = by_key(old_events), by_key(new_events)
    cals = {}

    def slot(name):
        if not cals.get(name):
            cals[name] = {'added': [], 'removed': [], 'changed': [], 'same': []}
        return cals[name]
    for k in js_keys(b):
        n, o = b[k], a.get(k)
        if not o:
            slot(n['calendar'])['added'].append(n)
            continue
        what = []
        if o['day'] != n['day']:
            what.append('day')
        if not same_time(o, n) and o['day'] == n['day']:
            what.append('time')
        elif o['day'] != n['day'] and (o.get('start') != n.get('start') or o.get('end') != n.get('end')):
            what.append('time')
        if o.get('title') != n.get('title'):
            what.append('title')
        if (o.get('location') or '') != (n.get('location') or ''):
            what.append('place')
        if truthy(o.get('tentative')) != truthy(n.get('tentative')):
            what.append('confirmed')
        if what:
            slot(n['calendar'])['changed'].append({'from': o, 'to': n, 'what': what})
        else:
            slot(n['calendar'])['same'].append(n)
    for k in js_keys(a):
        if not b.get(k):
            slot(a[k]['calendar'])['removed'].append(a[k])
    counts = {'added': 0, 'removed': 0, 'changed': 0, 'same': 0, 'people': 0}
    for c in js_keys(cals):
        x = cals[c]
        for k in ('added', 'removed', 'changed', 'same'):
            counts[k] += len(x[k])
        if x['added'] or x['removed'] or x['changed']:
            counts['people'] += 1
        sort_cmp(x['added'], _by_day_start)
        sort_cmp(x['removed'], _by_day_start)
        sort_cmp(x['changed'], lambda p, q: p['to']['day'] - q['to']['day'])
    return {'calendars': cals, 'counts': counts}


def real_uid(ev):
    # our own earlier files carry the UID we gave them; reuse it so the update lands on the same entry
    if ev.get('uid') and ev.get('kind') == 'imported' and '|' not in ev['uid']:
        return ev['uid']
    return None


def update_ics(diff_cal, opts):
    """The file of just the changes for one person (or everyone): new and moved entries, and cancellations."""
    seqs, uids = {}, {}
    for c in diff_cal['changed']:
        seqs[c['to']['id']] = (c['from'].get('seq') or 0) + 1
        if real_uid(c['from']):
            uids[c['to']['id']] = real_uid(c['from'])
    for e in diff_cal['removed']:
        seqs[e['id']] = (e.get('seq') or 0) + 1
        if real_uid(e):
            uids[e['id']] = real_uid(e)
    evs = diff_cal['added'] + [c['to'] for c in diff_cal['changed']]
    # build with a UID override where the earlier file used a different one
    o = dict(opts)
    o['seqFor'] = lambda e: seqs.get(e['id']) or 0
    o2 = dict(o)
    o2['cancelled'] = diff_cal['removed']
    text = to_ics(evs, o2)
    for i in js_keys(uids):
        ev = next((e for e in evs + diff_cal['removed'] if e['id'] == i), None)
        if not ev:
            continue
        ours = uid_for(ev, opts.get('series'))
        if ours != uids[i]:
            text = text.replace('UID:' + ours + '\r\n', 'UID:' + uids[i] + '\r\n')
    return text


def _t(e):
    if e.get('allDay'):
        return 'time TBC' if e.get('tentative') else 'all day'
    return hm(e['start']) + '\u2013' + hm(e['end'])


def change_line(c):
    frm, to = c['from'], c['to']
    if 'day' in c['what']:
        return to['title'] + ' moves from ' + short_date(frm['day']) + ' ' + _t(frm) + ' to ' + short_date(to['day']) + ' ' + _t(to)
    bits = []
    if 'time' in c['what']:
        bits.append('now ' + _t(to) + ' (was ' + _t(frm) + ')')
    if 'confirmed' in c['what'] and not to.get('tentative'):
        bits.append('time confirmed: ' + _t(to))
    if 'title' in c['what']:
        bits.append('now \u201c' + to['title'] + '\u201d (was \u201c' + frm['title'] + '\u201d)')
    if 'place' in c['what']:
        bits.append('now at ' + (to.get('location') or 'no place given') + ((' (was ' + frm['location'] + ')') if frm.get('location') else ''))
    return short_date(to['day']) + '  ' + ('' if 'title' in c['what'] else to['title'] + ': ') + ', '.join(bits)


def change_message(name, diff_cal):
    fn = first_name(name)
    n = len(diff_cal['added']) + len(diff_cal['removed']) + len(diff_cal['changed'])
    if not n:
        return ''
    lines = [(('Hi ' + fn + ', ') if fn else '') + ('one change' if n == 1 else str(n) + ' changes') + ' to '
             + ('your' if fn else 'the') + ' calendar:']
    entries = []
    for c in diff_cal['changed']:
        entries.append({'d': c['to']['day'], 's': c['to'].get('start') or 0, 'l': change_line(c)})
    for e in diff_cal['added']:
        entries.append({'d': e['day'], 's': e.get('start') or 0,
                        'l': short_date(e['day']) + '  new: ' + ('all day' if e.get('allDay') else hm(e['start']) + '\u2013' + hm(e['end'])) + ' ' + e['title']})
    for e in diff_cal['removed']:
        entries.append({'d': e['day'], 's': e.get('start') or 0,
                        'l': short_date(e['day']) + '  cancelled: ' + ('' if e.get('allDay') else hm(e['start']) + '\u2013' + hm(e['end']) + ' ') + e['title']})
    for x in sort_cmp(entries, lambda a, b: (a['d'] - b['d']) or (a['s'] - b['s'])):
        lines.append(x['l'])
    lines.append('The attached file moves the entries in your calendar; it does not add copies.')
    return '\n'.join(lines)


# --- hours -----------------------------------------------------------------------------
def norm_title(t):
    s = js_str(t) if truthy(t) else ''
    s = replace('^(?:(?:re|fw|fwd|aw|wg|sv)\\s*:\\s*)+', s, '', 'i')
    s = replace('\\s*\\((?:copy|updated|moved|rescheduled)\\)\\s*$', s, '', 'i')
    s = replace('\\s*[-\\u2013]\\s*(?:updated|moved|rescheduled)$', s, '', 'i')
    return clean(s) or '(no title)'


def group_for(e, by, rules=None):
    hay = lower(join([e.get('title'), e.get('location'), e.get('category'), e.get('notes')], ' '))
    for r in rules or []:
        if r.get('match') and lower(r['match']) in hay:
            return r.get('group') or r['match']
    if by == 'title':
        return norm_title(e.get('title'))
    if by == 'category':
        return e.get('category') or '(no category)'
    if by == 'location':
        return e.get('location') or '(no place)'
    return e.get('calendar') or '(no calendar)'


def hours_summary(events, opts=None):
    """opts: {'tz', 'by': 'calendar'|'title'|'category'|'location', 'period': 'week'|'month'|'total',
    'from', 'to', 'rules', 'allDayMinutes', 'countLeave'}."""
    opts = opts or {}
    tz = opts.get('tz') or 'Europe/London'
    by = opts.get('by') or 'calendar'
    period = opts.get('period') or 'week'

    def keep(e):
        if e.get('transp') == 'TRANSPARENT' and not e.get('allDay'):
            return False
        if opts.get('from') is not None and e['day'] < opts['from']:
            return False
        if opts.get('to') is not None and e['day'] > opts['to']:
            return False
        return True
    lst = [e for e in live_only(events) if keep(e)]

    def key_of(d):
        if period == 'week':
            return monday_of(d)
        if period == 'month':
            p = from_day_num(d)
            return day_num(p.y, p.m, 1)
        return 0
    periods = {}
    groups = {}
    counted = skipped_all_day = 0
    for e in lst:
        if e.get('allDay'):
            if not truthy(opts.get('allDayMinutes')) or (e.get('kind') == 'leave' and not opts.get('countLeave')):
                skipped_all_day += 1
                continue
            mins = opts['allDayMinutes'] * max(1, e['endDay'] - e['day'])
        else:
            mins = real_minutes(e, tz)
        if mins <= 0:
            continue
        pk = key_of(e['day'])
        periods[pk] = True
        g = group_for(e, by, opts.get('rules'))
        row = groups.get(g)
        if not row:
            row = groups[g] = {'group': g, 'by': {}, 'total': 0, 'count': 0}
        row['by'][pk] = (row['by'].get(pk) or 0) + mins
        row['total'] += mins
        row['count'] += 1
        counted += 1
    pkeys = sorted(periods)
    rows = [{'group': groups[g]['group'], 'cells': [groups[g]['by'].get(k) or 0 for k in pkeys],
             'total': groups[g]['total'], 'count': groups[g]['count']} for g in js_keys(groups)]
    sort_cmp(rows, lambda a, b: (b['total'] - a['total']) or (-1 if str_lt(a['group'], b['group']) else 1))
    totals = [sum(r['cells'][i] for r in rows) for i in range(len(pkeys))]

    def label(k):
        if period == 'week':
            return 'w/c ' + short_date(k)
        if period == 'month':
            p = from_day_num(k)
            return MON3[p.m - 1] + ' ' + js_str(p.y)
        return 'Total'
    return {'periods': [{'key': k, 'label': label(k)} for k in pkeys], 'rows': rows, 'totals': totals,
            'grand': sum(r['total'] for r in rows), 'counted': counted, 'skippedAllDay': skipped_all_day, 'by': by, 'period': period}


def _h(m):
    return to_fixed(jdiv(js_round(m / 60 * 100), 100), 2)


def hours_csv(summary):
    rows = [['Group'] + [p['label'] for p in summary['periods']] + ['Total hours', 'Events']]
    for r in summary['rows']:
        rows.append([r['group']] + [_h(c) for c in r['cells']] + [_h(r['total']), r['count']])
    rows.append(['Total'] + [_h(t) for t in summary['totals']] + [_h(summary['grand']), summary['counted']])
    return to_csv(rows)


def timesheet_rows(events, opts):
    tz = opts.get('tz') or 'Europe/London'
    rows = [['Date', 'Day', 'Start', 'End', 'Hours', 'Group', 'Title', 'Calendar', 'Location']]
    lst = [e for e in live_only(events) if not e.get('allDay') and (opts.get('from') is None or e['day'] >= opts['from'])
           and (opts.get('to') is None or e['day'] <= opts['to']) and e.get('transp') != 'TRANSPARENT']
    for e in sort_cmp(lst, lambda a, b: (a['day'] - b['day']) or (nz(a['start']) - nz(b['start']))):
        rows.append([iso_date(e['day']), WD3[weekday(e['day'])], hm(e['start']), hm(e['end']), _h(real_minutes(e, tz)),
                     group_for(e, opts.get('by') or 'calendar', opts.get('rules')), e['title'], e['calendar'], e.get('location')])
    return rows
