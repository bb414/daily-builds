"""Rules files, the redaction record and file names.

A port of the first part of the app's app/src/model-files.js. A rules file
saved by the app ("Save these choices for next time") works here unchanged,
and one written here works in the app.
"""

import copy
import json
import unicodedata

from . import js
from .finders import KIND_BY_ID, PRIORITY, PURPOSE_BY_ID, PURPOSES, VERSION, kinds_for_purpose
from .page import kind_short


def default_rules():
    return {
        'tool': 'nothing-underneath', 'version': VERSION,
        'purpose': 'landlord',
        'kinds': kinds_for_purpose('landlord'),
        'words': [], 'keep': [],
        'statement': 'spending', 'statementKeep': [],
        'templates': [],
        'style': {'fill': 'black', 'label': False},
        'quality': {'dpi': 200, 'format': 'jpeg', 'jpegQuality': 0.82},
        'extras': {'metadata': True, 'comments': True, 'changes': True, 'hidden': True, 'attachments': True, 'forms': 'flatten',
                   'links': False, 'bookmarks': True, 'scripts': True, 'layers': True, 'earlier': True, 'rebuildHidden': True,
                   'flattenAll': False},
    }


def _no_constants(name):
    raise ValueError('JSON has no ' + name)


def _str_list(v):
    if not isinstance(v, list):
        return []
    return [s for s in (js.trim(js.string(x)) for x in v) if s][:500]


def _keys(obj):
    """Object.keys: the names of an object, or the positions of an array."""
    if isinstance(obj, dict):
        return list(obj.items())
    if isinstance(obj, list):
        return [(str(i), x) for i, x in enumerate(obj)]
    return []


def parse_rules(source):
    """Read a saved rules file (from the app or from here), keeping only
    settings we know and reporting anything we had to ignore. ``source`` is
    the file's text or an already parsed value. Returns
    ``{'rules', 'notes', 'ok'}``."""
    base = default_rules()
    notes = []
    if isinstance(source, str):
        try:
            obj = json.loads(source, parse_constant=_no_constants)
        except ValueError:
            return {'rules': base, 'notes': ['That file is not a rules file (it is not valid JSON).'], 'ok': False}
    else:
        obj = source
    if not js.truthy(obj) or not isinstance(obj, (dict, list)):
        return {'rules': base, 'notes': ['That file is empty.'], 'ok': False}
    get = lambda k: js.get(obj, k)  # noqa: E731
    tool, purpose = get('tool'), get('purpose')
    if js.truthy(tool) and tool != 'nothing-underneath':
        notes.append('This file was made by another tool; using what fits.')
    found = PURPOSE_BY_ID.get(js.string(purpose)) if js.truthy(purpose) and isinstance(purpose, (str, list)) else None
    if found:
        base['purpose'] = purpose
        base['kinds'] = kinds_for_purpose(found['id'])
        base['statement'] = found['statement']
    elif js.truthy(purpose):
        notes.append('Unknown purpose "' + js.string(purpose) + '"; using "' + PURPOSES[0]['short'] + '".')
    kinds = get('kinds')
    if js.truthy(kinds) and isinstance(kinds, (dict, list)):
        for k, v in _keys(kinds):
            if k in KIND_BY_ID:
                base['kinds'][k] = js.truthy(v)
            else:
                notes.append('Ignored unknown kind "' + k + '".')
    base['words'] = _str_list(get('words'))
    base['keep'] = _str_list(get('keep'))
    base['statementKeep'] = _str_list(get('statementKeep'))
    if get('statement') in ('none', 'spending', 'all'):
        base['statement'] = get('statement')
    templates = get('templates')
    if isinstance(templates, list):
        def fraction(v):
            return isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= 1.0001
        base['templates'] = [{
            'x': t['x'], 'y': t['y'], 'w': t['w'], 'h': t['h'],
            'pages': js.string(t.get('pages') if js.truthy(t.get('pages')) else 'all'),
            'file': js.string(t['file']) if js.truthy(t.get('file')) else '',
            'label': js.string(t['label']) if js.truthy(t.get('label')) else ''}
            for t in templates if isinstance(t, dict) and all(fraction(t.get(k)) for k in 'xywh')]
    style = get('style')
    if js.truthy(style):
        if js.get(style, 'fill') in ('black', 'white'):
            base['style']['fill'] = style['fill']
        base['style']['label'] = js.truthy(js.get(style, 'label'))
    quality = get('quality')
    if js.truthy(quality):
        d = js.number(js.get(quality, 'dpi'))
        if 72 <= d <= 600:
            base['quality']['dpi'] = js.js_round(d)
        if js.get(quality, 'format') in ('jpeg', 'png'):
            base['quality']['format'] = quality['format']
        q = js.number(js.get(quality, 'jpegQuality'))
        if 0.3 <= q <= 1:
            base['quality']['jpegQuality'] = q
    extras = get('extras')
    if js.truthy(extras) and isinstance(extras, dict):
        for k in base['extras']:
            if k in extras:
                if k == 'forms':
                    base['extras'][k] = extras['forms'] if extras['forms'] in ('flatten', 'remove', 'keep') else base['extras'][k]
                else:
                    base['extras'][k] = js.truthy(extras[k])
    return {'rules': base, 'notes': notes, 'ok': True}


def rules_to_json(rules):
    r = copy.deepcopy(rules)
    r['tool'] = 'nothing-underneath'
    r['version'] = VERSION
    return js.stringify(r) + '\n'


# ------------------------------------------------------------ the record

def csv_cell(v):
    s = '' if v is None else js.string(v)
    formula = s[:1] in ('=', '+', '-', '@')
    if formula or any(c in s for c in '",\n\r'):
        return '"' + ("'" if formula else '') + s.replace('"', '""') + '"'
    return s


def to_csv(rows, cols):
    """Rows as CSV: a byte order mark (so spreadsheet programs read the
    accents right), CRLF line ends, and cells that start like a formula
    defused with a leading apostrophe."""
    def cell(r, c):
        return csv_cell(c['get'](r) if 'get' in c else r.get(c['key']))
    lines = [','.join(csv_cell(c['label']) for c in cols)] + [','.join(cell(r, c) for c in cols) for r in rows]
    return '\ufeff' + '\r\n'.join(lines) + '\r\n'


def redaction_log(entries, with_text=False):
    """The record of what was taken out. By default it says what kind of
    thing went and where, never the thing itself, so the record is safe to
    keep with the file."""
    cols = [{'label': 'File', 'key': 'file'}, {'label': 'Page or part', 'key': 'where'},
            {'label': 'What', 'get': lambda r: kind_short(r.get('kind'))},
            {'label': 'Why', 'key': 'why'},
            {'label': 'Characters removed', 'get': lambda r: js.utf16_len(r['text']) if js.truthy(r.get('text')) else ''}]
    if with_text:
        cols.append({'label': 'Original text (keep this file private)', 'key': 'text'})
    return to_csv(entries, cols)


# ------------------------------------------------------------ handing over

KIND_PHRASE = {
    'word': 'some names and words', 'covered': 'details someone had blacked out but left in the file', 'txn': 'what my payments were for',
    'email': 'email addresses', 'phone': 'phone numbers', 'iban': 'IBANs', 'card': 'card numbers', 'cardend': 'the last digits of cards and accounts',
    'sortcode': 'sort codes', 'account': 'account numbers', 'ni': 'my National Insurance number', 'nhs': 'NHS numbers', 'dob': 'dates of birth',
    'ref': 'reference numbers', 'postcode': 'postcodes', 'address': 'addresses', 'name': 'names', 'money': 'amounts', 'date': 'dates',
    'url': 'web addresses', 'ip': 'IP addresses', 'box': 'areas I covered by hand',
}

KEEP_SENTENCE = {
    'landlord': 'My name, address, the dates and the amounts are as they were.',
    'official': 'Everything else, including my name, is as it was.',
    'public': 'Names, addresses and contact details are covered as well.',
    'anonymise': 'People, places and dates have been replaced with blocks.',
}


def _list_words(items):
    if len(items) <= 1:
        return ''.join(items)
    return ', '.join(items[:-1]) + ' and ' + items[-1]


def summarise_log(log):
    """Count what a redaction record took out, by kind, most first."""
    counts = {}
    for entry in log or []:
        counts[entry.get('kind')] = counts.get(entry.get('kind'), 0) + 1
    out = [{'kind': k, 'count': n, 'label': (KIND_BY_ID.get(k) or {'short': 'Box drawn by hand' if k == 'box' else k})['short']}
           for k, n in counts.items()]
    out.sort(key=lambda x: (-x['count'], PRIORITY.get(x['kind'], -1)))
    return out


def handover_note(files, purpose_id):
    """A short note to paste into the email the files go with, saying what
    was taken out (in words, never the details themselves) and what was not.
    ``files`` are dicts with 'outName' and 'log'."""
    names = [f['outName'] for f in files]
    kinds = []
    for f in files:
        kinds += [k['kind'] for k in summarise_log(f.get('log')) if k['kind'] not in kinds]
    # Only kinds of detail are described; a page that could not be drawn is not one.
    phrases = list(dict.fromkeys(KIND_PHRASE[k] for k in kinds if isinstance(k, str) and KIND_PHRASE.get(k)))
    lines = ['Attached ' + ('is ' if len(names) == 1 else 'are ') + _list_words(names) + '.']
    if phrases:
        lines.append('Before sending, I took out ' + _list_words(phrases) + '.')
    if isinstance(purpose_id, str) and KEEP_SENTENCE.get(purpose_id):
        lines.append(KEEP_SENTENCE[purpose_id])
    lines.append(('The copy was' if len(names) == 1 else 'Each copy was') + ' checked afterwards: the details are removed from the file, not just covered over.')
    return ' '.join(lines)


# ------------------------------------------------------------ names and kinds of file

_rx_breaks = js.jsre(r'[\r\n\t]+')


def output_name(name, suffix=None):
    """'statement-march.pdf' becomes 'statement-march redacted.pdf'. Line
    breaks and tabs become a space, and anything but letters, digits,
    spaces, dots, underscores and hyphens is dropped from the name."""
    name = _rx_breaks.sub(' ', js.string(name) if js.truthy(name) else 'document')
    stem, ext = name, ''
    dot = name.rfind('.')
    if dot >= 0 and 1 <= len(name) - dot - 1 <= 5 and name[dot + 1:].isascii() and name[dot + 1:].isalnum():
        stem, ext = name[:dot], name[dot:]
    stem = js.trim(''.join(c for c in (stem or 'document') if unicodedata.category(c)[0] in 'LN' or c in ' ._-')) or 'document'
    return stem + ' ' + (suffix or 'redacted') + ext


def file_kind(name, data):
    """What a file really is, from its first bytes (the name only breaks ties)."""
    n = js.string(name).lower()
    b = data or b''
    head = b[:1024].decode('latin-1')
    if '%PDF-' in head:
        return 'pdf'
    if b[:2] == b'PK':
        return 'xlsx' if n.endswith('.xlsx') else ('docx' if n.endswith(('.docx', '.docm', '.dotx')) else 'zip')
    if b[:4] == b'\x89PNG':
        return 'png'
    if b[:2] == b'\xff\xd8':
        return 'jpeg'
    if head.startswith('RIFF') and head[8:12] == 'WEBP':
        return 'webp'
    if head.startswith('GIF8'):
        return 'gif'
    if b[:4] == b'\xd0\xcf\x11\xe0':
        return 'ole'
    if any(t in head[4:16] for t in ('ftypheic', 'ftypheix', 'ftypmif1', 'ftyphevc')):
        return 'heic'
    if n.endswith('.pdf'):
        return 'pdf-broken'
    return 'unknown'


UNSUPPORTED = {
    'ole': 'This is an old-style Word, Excel or Outlook file (.doc, .xls, .msg). Open it and save it as .docx or as a PDF, then put that in.',
    'heic': 'This is an iPhone HEIC photo, which this browser cannot draw. Take a screenshot of it, or export it as JPEG, and put that in.',
    'zip': 'This is a zip file. Unzip it and put the documents in one by one.',
    'pdf-broken': 'This file is named .pdf but does not start like a PDF. It may be cut short or not a PDF at all.',
    'unknown': 'Nothing underneath reads PDFs, Word documents (.docx), Excel workbooks (.xlsx) and pictures (PNG, JPEG, WebP, GIF). This file is none of those.',
}
