"""Weekly exports rebuilt from a field-history export.

A CRM's field-history report has one row per change to a deal: who, which
deal, when, and the deal's stage, amount and close date after the change. Many
teams never saved their Monday exports but can still get this report, so here
it is replayed into one file per week, each holding every deal's last known
state at that weekday and time, in the layout of the app's template.
"""

import re
from datetime import date, timedelta

from . import model as wm

DAYS = ['monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday']
# Normalised header names that hold the time of each change, best first.
EDIT_HEADERS = ['edit date', 'edited date', 'edit date time', 'date edited', 'edited', 'edited on', 'changed on',
                'change date', 'date changed', 'modified date', 'last modified', 'last modified date', 'modified',
                'modified on', 'updated', 'updated at', 'timestamp', 'date']
TEMPLATE_HEADER = ['Deal ID', 'Deal name', 'Company', 'Owner', 'Stage', 'Amount', 'Currency', 'Close date', 'Created',
                   'Last activity', 'Next step', 'Forecast category']
_TIME = re.compile(r'(?:^|[ T])(\d{1,2})[:.](\d{2})(?:[:.](\d{2}))?\s*([AaPp][Mm])?', re.ASCII)
_SERIAL_TIME = re.compile(r'^\d{5}\.(\d+)$', re.ASCII)


def parse_stamp(raw, order=None):
    """A date and time as 'YYYY-MM-DD HH:MM:SS' (sortable text), or None when there is no date."""
    s = wm.clean(raw)
    day = wm.parse_date(s, order)
    if not day:
        return None
    h = mi = sec = 0
    serial = _SERIAL_TIME.match(s)
    if serial:
        minutes = wm.round_half_up(float('0.' + serial.group(1)) * 24 * 60)
        h, mi = divmod(min(minutes, 24 * 60 - 1), 60)
    else:
        rest = s.split(None, 1)[1] if ' ' in s else s.partition('T')[2]
        m = _TIME.search(' ' + rest)
        if m:
            h, mi, sec = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
            if m.group(4):
                h = h % 12 + (12 if m.group(4).lower() == 'pm' else 0)
            if not (h < 24 and mi < 60 and sec < 60):
                h = mi = sec = 0
    return '%s %02d:%02d:%02d' % (day, h, mi, sec)


def edit_column(headers):
    """The index of the column that says when each change was made, or None."""
    norm = [wm.norm_header(h) for h in headers]
    for want in EDIT_HEADERS:
        if want in norm:
            return norm.index(want)
    return None


def read_history(file):
    """Every change in a field-history export: {'deals': {key: [change, ...]}, 'skipped': [...], 'notes': [...]}.

    file is a dict like read_table's: {'name', 'text'} or {'name', 'rows'}.
    """
    rows = [['' if c is None else wm.js_str(c) for c in r] for r in file['rows']] if file.get('rows') is not None \
        else wm.parse_csv(file.get('text') or '')['rows']
    h = wm.find_header(rows)
    if h < 0:
        raise ValueError('%s is empty.' % file.get('name'))
    headers = [wm.clean(c) for c in rows[h]]
    edit = edit_column(headers)
    if edit is None:
        raise ValueError('%s has no column saying when each change was made (such as Edit Date or Last Modified).'
                         % file.get('name'))
    mapping = {f: i for f, i in wm.map_columns(headers).items() if i != edit}
    if mapping.get('id') is None and mapping.get('name') is None:
        raise ValueError('%s has no deal ID or deal name column.' % file.get('name'))
    body = rows[h + 1:]

    def col(r, f):
        i = mapping.get(f)
        return '' if i is None or i >= len(r) else wm.clean(r[i])

    def cell(r, i):
        return wm.clean(r[i]) if i < len(r) else ''
    dates = [v for r in body for v in (col(r, 'close'), col(r, 'created'), cell(r, edit)) if v]
    order = wm.guess_date_order(dates)['order']
    decimal_comma = wm.detect_decimal_comma([col(r, 'amount') for r in body if col(r, 'amount')])
    deals, skipped = {}, []
    for k, r in enumerate(body):
        line = h + k + 2
        if not any(wm.clean(c) for c in r):
            continue
        first = next(wm.clean(c) for c in r if wm.clean(c))
        if wm.FOOTER.search(first):
            skipped.append({'line': line, 'reason': 'Totals or footer row'})
            continue
        stamp = parse_stamp(cell(r, edit), order)
        if not stamp:
            skipped.append({'line': line, 'reason': 'No date for the change'})
            continue
        did, name, account = col(r, 'id'), col(r, 'name'), col(r, 'account')
        if not did and not name:
            skipped.append({'line': line, 'reason': 'No deal name or ID'})
            continue
        amount = wm.parse_amount(col(r, 'amount'), decimal_comma)
        stage = col(r, 'stage')
        status = wm.status_from_raw(col(r, 'status'))
        change = {
            'line': line, 'stamp': stamp, 'id': did, 'name': name or 'Deal ' + did, 'account': account,
            'owner': col(r, 'owner'), 'stage': stage, 'amount': amount.get('value'), 'amountText': col(r, 'amount'),
            'currency': wm.norm_currency(col(r, 'currency')) or amount.get('currency'),
            'close': wm.parse_date(col(r, 'close'), order), 'created': parse_stamp(col(r, 'created'), order),
            'nextStep': col(r, 'nextStep'), 'forecast': col(r, 'forecast'),
            'deleted': wm.status_from_raw(stage) == 'deleted' or status == 'deleted',
        }
        key = 'id:' + did if did else 'nm:' + wm.norm_key(name) + '|' + wm.norm_key(account)
        deals.setdefault(key, []).append(change)
    for changes in deals.values():
        changes.sort(key=lambda c: c['stamp'])  # stable, so same-minute changes keep the file's order
        currency = None
        for c in changes:  # a bare number later on is still in the currency written before
            currency = c['currency'] = c['currency'] or currency
    notes = ['Dates read month first (US style).'] if order == 'mdy' else []
    return {'deals': deals, 'skipped': skipped, 'notes': notes}


def state_at(changes, cutoff):
    """A deal's row in the template layout as it stood at cutoff, or None if it did not exist then."""
    state = None
    for c in changes:
        if c['stamp'] > cutoff:
            break
        state = c
    if state is None or state['deleted']:
        return None
    created = next((c['created'] for c in changes if c['created']), None) or changes[0]['stamp']
    if created > cutoff:
        return None
    amount = '' if state['amount'] is None else wm.js_num_str(state['amount'])
    return [state['id'], state['name'], state['account'], state['owner'], state['stage'],
            amount if amount or not state['amountText'] else state['amountText'], state['currency'] or '',
            state['close'] or '', created[:10], state['stamp'][:10], state['nextStep'], state['forecast']]


def cutoffs(history, day='monday', at='08:30', start=None, end=None):
    """The weekday-and-time moments to rebuild, as (date, 'YYYY-MM-DD HH:MM:SS') pairs.

    By default from the first change to the first such moment after the last
    change, so the final week holds every deal's latest state.
    """
    stamps = [c['stamp'] for changes in history['deals'].values() for c in changes]
    if not stamps:
        return []
    weekday = DAYS.index(day.lower())
    clock = at + ':00' if at.count(':') == 1 else at
    first = date.fromisoformat(start) if start else date.fromisoformat(min(stamps)[:10])
    if end:
        last = date.fromisoformat(end)
    else:
        last = date.fromisoformat(max(stamps)[:10])
        while last.weekday() != weekday or '%s %s' % (last.isoformat(), clock) < max(stamps):
            last += timedelta(days=1)
    d = first + timedelta(days=(weekday - first.weekday()) % 7)
    out = []
    while d <= last:
        out.append((d.isoformat(), '%s %s' % (d.isoformat(), clock)))
        d += timedelta(days=7)
    return out


def rebuild(history, moments):
    """{date: CSV text in the template layout} for each moment."""
    out = {}
    for day, moment in moments:
        rows = [TEMPLATE_HEADER]
        for changes in history['deals'].values():
            row = state_at(changes, moment)
            if row:
                rows.append(row)
        out[day] = wm.to_csv(rows)
    return out


def valid_time(text):
    """HH:MM (24-hour clock) or None."""
    m = re.fullmatch(r'(\d{1,2}):(\d{2})', text or '')
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return '%02d:%02d' % (int(m.group(1)), int(m.group(2)))

