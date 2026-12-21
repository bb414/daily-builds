"""The dump: what the model reads from statements, as JSON in exactly the shape
tests/js/dump.js prints for the browser app, so the two can be compared
line for line.
"""

from .book import export_rows, make_book
from .export import PRESETS, export_name, to_csv, to_ofx, to_qif
from .jsjson import stringify


def dump_statement(st):
    acc = st.get('account')
    period = st.get('period')
    out = {
        'file': st['fileName'], 'id': st['id'], 'verdict': st['verdict'], 'problem': st['problem'],
        'message': st['message'], 'notes': st.get('notes') or [],
        'account': None if acc is None else {'key': acc.get('key') or None, 'kind': acc.get('kind') or None,
                                             'label': acc.get('label') or None, 'issuer': acc.get('issuer') or None},
        'period': None if not period else {'start': period.get('start') or None, 'end': period.get('end') or None},
        'summary': {}, 'rows': [], 'checks': None,
        'layout': [{'n': p['n'], 'how': p['how'], 'columns': p['columns']} for p in (st.get('layout') or [])],
    }
    summary = st.get('summary') or {}
    for k in sorted(summary):
        a = summary[k]['amount']
        out['summary'][k] = [a['pence'], bool(a['neg']), a['mark']]
    for r in st.get('rows') or []:
        out['rows'].append([r['id'], r['date'], r['type'], r['desc'], r['value'], r['balance'], r['check']['status']])
    c = st.get('checks')
    if c:
        out['checks'] = {'ok': c['ok'], 'bad': c['bad'], 'fixed': c['fixed'], 'checkpoints': c['checkpoints'],
                         'opening': c['opening'], 'closing': c['closing'],
                         'totals': [[t['key'], t['printed'], t['worked'], t['ok']] for t in c['totals']],
                         'missing': c.get('missing') or None}
    return out


def dump(statements, book=False, when='2026-12-21'):
    """The whole dump as text, ending with a new line."""
    result = {'statements': [dump_statement(st) for st in statements]}
    if book:
        b = make_book(statements, {'rows': {}, 'added': []})
        rows = export_rows(b)
        result['book'] = {
            'counts': b['counts'],
            'accounts': [{'key': a['key'],
                          'chain': [[l.get('ok'), l.get('gap') or None, l.get('diff')] for l in a['chain']]}
                         for a in b['accounts']],
        }
        exports = {}
        for p in PRESETS:
            exports[p] = to_csv(rows, p)
        if b['accounts']:
            first = b['accounts'][0]
            mine = [r for r in rows if r['account'] == first['key']]
            exports['ofx'] = to_ofx(mine, first['statements'][0]['account'], when)
            exports['qif'] = to_qif(mine, first['statements'][0]['account'])
        exports['name'] = export_name(b, None, None, None, 'csv')
        result['exports'] = exports
    return stringify(result, 1) + '\n'
