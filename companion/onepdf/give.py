"""Handing things over: the covering note and the list of what is where. Follows src/model/11-give.js."""
import re

from .core import list_of, page_range, plural, size


def cell(v):
    v = str(v)
    return '"' + v.replace('"', '""') + '"' if re.search('[",\n]', v) else v


def csv(rows):
    """Comma-separated text that spreadsheets open with the accents intact."""
    return '﻿' + '\r\n'.join(','.join(map(cell, r)) for r in rows) + '\r\n'


def index(job, lay):
    """What is where, for your own records."""
    names, titles = {f['id']: f['name'] for f in job['files']}, {s['id']: s['title'] for s in job['sections']}
    made = {'contents': 'contents page', 'title': 'title sheet', 'blank': 'blank page'}
    rows = [['Page', 'Document', 'From file', 'Page in that file', 'Turned']]
    for i, p in enumerate(lay['pages'], job['marks']['numbers']['start']):
        real = p['kind'] == 'page'
        rows.append([i, 'Contents' if p['kind'] == 'contents' else titles.get(p['section'], ''), names.get(p['file'], '') if real else f'({made[p["kind"]]})',
                     p['index'] + 1 if real else '', f'{p["turn"]} degrees' if real and p['turn'] else ''])
    return csv(rows)


def note(job, result, found):
    """A covering note that says what is attached and where to find each thing."""
    files, filled = result['files'], [s for s in job['sections'] if s['pages']]
    if len(files) > 1:
        lines = ['Hello,', '', f'Please find attached the documents you asked for, as {len(files)} PDFs:', '']
        lines += [f'{i}. {f["name"]} ({plural(f["pages"], "page")})' for i, f in enumerate(files, 1)]
    else:
        f = files[0]
        lines = ['Hello,', '', f'Please find attached the documents you asked for, as one PDF ({f["name"]}, {plural(f["pages"], "page")}, {size(f["bytes"])}):', '']
        lines += [f'{i}. {s["title"]}, {page_range(*found[s["id"]])}' for i, s in enumerate(filled, 1)]
    missing = [it['label'] for i, it in enumerate(job['items']) if not it['optional'] and not any(s['item'] == i for s in filled)]
    if missing:
        lines += ['', f'Still to come: {list_of(missing)}.']
    signed = ' '.join(v for v in (job['fields'].get('firstname'), job['fields'].get('surname')) if v)
    return '\n'.join([*lines, '', 'Please let me know if anything is missing or hard to read.', '', 'Kind regards,', signed]).rstrip()
