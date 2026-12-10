"""One export from several taken on the same day.

Teams on different CRMs (or one CRM split by region) each export their deals;
this combines them into one file in the app's template layout, with a Source
column, amounts converted to one currency where a rate is given (every amount
written with two decimal places), any probability column kept, exact repeats
dropped and likely duplicates across files reported.
"""

import re

from . import model as wm
from .rebuild import TEMPLATE_HEADER

TAIL = ['Source', 'Original amount', 'Original currency']
SIMILAR = 0.85  # the model's own threshold for a possible duplicate


_DATE_IN_NAME = re.compile(r'(20\d{2}[-_.]?[01]\d[-_.]?[0-3]\d|[0-3]?\d[-_.][01]?\d[-_.]20\d{2})')


def source_tag(name):
    """A short, week-to-week stable tag for a source file: 'us-2026-12-07.csv' gives 'us'."""
    stem = re.sub(r'\.[A-Za-z0-9]+\Z', '', name)
    return _DATE_IN_NAME.sub('', stem).strip(' -_.') or stem


def two_places(value):
    """An amount with two decimal places, rounded half up as the model rounds pence: 1250 gives 1250.00."""
    return wm.pounds(wm.round_half_up(value * 100))


def percent(p):
    """A probability (0 to 1) as the percentage an export writes: 0.125 gives 12.5%."""
    return wm.js_num_str(wm.round_half_up(p * 10000) / 100) + '%'


def _stage(d):
    status = wm.status_from_raw(d['statusRaw'])
    if status == 'won':
        return 'Closed won'
    if status == 'lost':
        return 'Closed lost'
    return d['stage'] or d['statusRaw']


def merge(tables, base=None, rates=None):
    """Merges read_table snapshots. Returns {'csv', 'rows', 'base', 'dropped', 'clashes', 'similar', 'unconverted'}."""
    rates = rates or {}
    counts = {}
    for t in tables:
        for d in t['deals']:
            if d['currency']:
                counts[d['currency']] = counts.get(d['currency'], 0) + 1
    base = base or (sorted(counts, key=lambda c: (-counts[c], wm._u16(c)))[0] if counts else 'GBP')
    has_prob = any(t['mapping'].get('prob') is not None for t in tables)
    rows, kept = [TEMPLATE_HEADER + (['Probability'] if has_prob else []) + TAIL], []
    seen_ids = {}
    dropped, clashes, unconverted = [], [], {}
    for t in tables:
        for d in t['deals']:
            if wm.status_from_raw(d['statusRaw']) == 'deleted':
                continue
            key = wm.norm_key(d['name']) + '|' + wm.norm_key(d['account'])
            did = d['id']
            if did:
                earlier = seen_ids.get(did)
                if earlier and earlier['key'] == key:
                    dropped.append({'id': did, 'name': d['name'], 'source': t['name'], 'kept': earlier['source']})
                    continue
                if earlier:
                    # Another deal under the same ID: tag this one with its source, so both survive a re-read.
                    did = did + '@' + source_tag(t['name'])
                    clashes.append({'id': d['id'], 'newId': did, 'name': d['name'], 'source': t['name'],
                                    'other': earlier['name'], 'otherSource': earlier['source']})
                seen_ids.setdefault(did, {'key': key, 'name': d['name'], 'source': t['name']})
            cur = d['currency'] or base
            original = '' if d['amount'] is None else two_places(d['amount'])
            if d['amount'] is None or cur == base:
                amount, currency = original, (base if d['amount'] is not None else d['currency'] or '')
            elif cur in rates:
                amount, currency = two_places(d['amount'] * rates[cur]), base
            else:
                amount, currency = original, cur
                unconverted[cur] = unconverted.get(cur, 0) + 1
            prob = ([''] if d['crmProb'] is None else [percent(d['crmProb'])]) if has_prob else []
            rows.append([did, d['name'], d['account'], d['owner'], _stage(d), amount, currency, d['close'] or '',
                         d['created'] or '', d['lastActivity'] or '', d['nextStep'], d['forecastRaw']] + prob
                        + [t['name'], original, d['currency'] or ''])
            kept.append((t['name'], d))
    similar = []
    by_company = {}
    for source, d in kept:
        by_company.setdefault(wm.norm_key(d['account']), []).append((source, d))
    for group in by_company.values():
        for i, (source_a, a) in enumerate(group):
            for source_b, b in group[i + 1:]:
                if source_a != source_b and wm.similarity(a['name'], b['name']) >= SIMILAR:
                    similar.append({'a': a['name'], 'sourceA': source_a, 'b': b['name'], 'sourceB': source_b,
                                    'account': a['account']})
    return {'csv': wm.to_csv(rows), 'rows': len(rows) - 1, 'base': base, 'dropped': dropped, 'clashes': clashes,
            'similar': similar, 'unconverted': unconverted}
