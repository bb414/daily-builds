"""Runs the model on files and prints everything it decided as JSON, in the
same shape as tests/dump_model.js prints for the browser model, so the two can
be compared line by line.

    python3 -m putting_you_through.dump [--country GB] file ...
"""

import json
import os
import sys

from .book import build
from .dates import iso_date
from .jsc import json_text
from .readers import read_file
from .book import preflight, read_back
from .writers import CONTACT_FORMATS, DESTINATIONS, changes_csv, export_people, sheet_rows


def _phone(p):
    return [p['value'], p['e164'], p['type'], p['status'], p['label']]


def _decode(data):
    """What TextDecoder does by default: UTF-8, with a leading BOM dropped."""
    text = data.decode('utf-8', 'replace')
    return text[1:] if text.startswith('\ufeff') else text


def dump(paths, country='GB'):
    files = []
    for p in paths:
        with open(p, 'rb') as fh:
            r = read_file(os.path.basename(p), fh.read())
        lst = r['inner'] if r.get('inner') else [r]
        for x in lst:
            files.append({'id': 'f' + str(len(files) + 1), 'name': x['name'], 'result': x, 'country': country or 'GB', 'label': ''})
    book = build(files, {})
    out = {
        'files': [{
            'name': f['name'], 'what': f['result']['what'], 'encoding': f['result']['encoding'] or '', 'count': len(f['result']['contacts']),
            'failed': bool(f['result']['failed']), 'issues': [[i['level'], i['where'], i['msg']] for i in f['result']['issues']],
            'mapping': f['result']['table']['mapping'] if f['result']['table'] else None,
            'headerRow': f['result']['table']['headerRow'] if f['result']['table'] else None,
        } for f in files],
        'cards': [{
            'id': c['id'], 'display': c['display'], 'name': c['name'], 'nick': c['nick'], 'kin': c['kin'], 'phones': [_phone(p) for p in c['phones']],
            'emails': [[e['value'], e['key'], e['status']] for e in c['emails']], 'org': c['org'], 'title': c['title'], 'bday': iso_date(c['bday']),
            'cats': c['cats'], 'note': c['note'], 'changes': [[x['what'], x['from'], x['to'], x['why']] for x in c['changes']],
            'problems': [[x['level'], x['msg']] for x in c['problems']],
        } for c in book['cards']],
        'doubles': {
            'groups': [[g['id'], g['kind'], g['reasons']] for g in book['doubles']['groups']],
            'apart': [[g['id'], g['kind'], g['reasons']] for g in book['doubles']['apart']],
            'notes': book['doubles']['notes'],
        },
        'people': [{
            'id': p['id'], 'display': p['display'], 'nick': p['nick'], 'phones': [_phone(x) for x in p['phones']], 'emails': [e['value'] for e in p['emails']],
            'org': p['org'], 'title': p['title'], 'bday': iso_date(p['bday']), 'cats': p['cats'], 'note': p['note'],
            'problems': [x['msg'] for x in p['problems']],
        } for p in book['people']],
        'summary': book['summary'],
        'exports': {},
    }
    for d in DESTINATIONS:
        if d['format'] == 'xlsx':
            out['exports'][d['id']] = sheet_rows(book['people'], {'include': None})
        else:
            ex = export_people(book['people'], {'dest': d['id'], 'stamp': '20261220T120000Z', 'reminder': 'before'})
            out['exports'][d['id']] = ''.join(_decode(f['data']) for f in ex['files'])
    out['exports']['changes'] = changes_csv(book['people'])
    out['preflight'] = {d['id']: preflight(book['people'], {'dest': d['id']}) for d in DESTINATIONS}
    out['readBack'] = {}
    for d in [x for x in DESTINATIONS if x['format'] in CONTACT_FORMATS]:
        rb = read_back(export_people(book['people'], {'dest': d['id']})['files'], [p for p in book['people'] if not p['omit']], 'GB')
        out['readBack'][d['id']] = [rb['matched'], [m['display'] for m in rb['missing']], [[c['display'], c['lost']] for c in rb['changed']], len(rb['extra'])]
    return out


def to_json(obj):
    """The same text JSON.stringify writes."""
    return json_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':')))


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    country = 'GB'
    if '--country' in args:
        ci = args.index('--country')
        country = args[ci + 1] if ci + 1 < len(args) else 'GB'
        del args[ci:ci + 2]
    text = to_json(dump(args, country))
    sys.stdout.buffer.write(text.encode('utf-8'))
    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
