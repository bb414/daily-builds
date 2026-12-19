"""Excel workbooks (.xlsx): reading, what they hide, finding and redacting.

An exact port of the app's app/src/model-xlsx.js. A workbook is a zip of
XML parts like a Word file, so it uses the same tokeniser (docx.py); given
the same input and rules every part comes out byte for byte the same as the
app makes it. Text is in UTF-16 units, as in the Word pipeline.
"""

import datetime
import functools

from . import js
from .docx import (PROP_PARTS, attr, block_for, clean_props_part, decode_xml, drop_elements, element_end, encode_xml, merge_finds,
                   part_text, prop_values, set_attr, text_nodes, utf8, xml_join, xml_tokens)
from .finders import digits_only, find_all
from .js import trim

_rx = functools.lru_cache(maxsize=256)(js.jsre)
NAN = float('nan')  # one NaN, so a set of row numbers holds it once, as a JavaScript Set does


class WorkbookError(Exception):
    """A workbook that cannot be read, with the reason in plain English."""


# Column headings that say what a whole column holds, so a membership list's
# "Email" column is taken out cell by cell even where the cells alone would
# not be recognised (a phone number saved as a number loses its leading 0).
COLUMN_LABELS = [(_rx(src, 'i'), kind) for src, kind in [
    (r'e-?mail', 'email'), (r'\b(phone|mobile|tel|telephone|contact number)\b', 'phone'), (r'sort\s*code', 'sortcode'),
    (r'\b(account\s*(no|number|num)|acc\s*no|bank account)\b', 'account'), (r'\b(national insurance|ni\s*(no|number))\b', 'ni'),
    (r'\b(date of birth|dob|birth\s*date|birthday)\b', 'dob'), (r'\b(post\s*code|zip)\b', 'postcode'),
    (r'^(address|home address|street|address line \d|address \d|town|city)$', 'address'),
    (r'^(name|full name|first name|forename|given name|surname|last name|family name|student name|member name|employee name|contact name|player)$', 'name'),
    (r'\biban\b', 'iban'), (r'\bcard\s*(no|number)\b', 'card'), (r'\bnhs\b', 'nhs'),
    (r'\b(student\s*(id|no|number)|employee\s*(id|no|number)|staff\s*(id|no|number)|membership\s*(no|number|id)|member\s*(no|number|id)|passport|'
     r'customer\s*(id|no|number)|payroll\s*(no|number))\b', 'ref')]]


def column_kind(header):
    t = trim(js.string(header) if js.truthy(header) else '')
    if not t or len(t) > 40:
        return None
    return next((kind for rx, kind in COLUMN_LABELS if rx.search(t)), None)


def _has_digit(v):
    return any('0' <= ch <= '9' for ch in v)


# What a cell under a heading must look like to count: a "Membership no"
# column's "Paid members" total is not a membership number.
COLUMN_VALUE = {
    'email': lambda v: '@' in v, 'phone': lambda v: len(digits_only(v)) >= 9, 'ref': _has_digit, 'card': lambda v: len(digits_only(v)) >= 12,
    'account': lambda v: len(digits_only(v)) >= 6, 'sortcode': lambda v: len(digits_only(v)) == 6, 'ni': _has_digit,
    'nhs': lambda v: len(digits_only(v)) == 10, 'iban': _has_digit, 'dob': _has_digit, 'postcode': _has_digit,
    'name': lambda v: bool(_rx(r'[A-Za-z]').search(v)) and not _rx(r'\d').search(v)
    and not _rx(r'\b(total|totals|subtotal|members|count|sum|average)\b', 'i').search(v),
}


def excel_date(n):
    """Excel keeps dates as day numbers counted from 30 December 1899."""
    d = datetime.date(1899, 12, 30) + datetime.timedelta(days=js.js_round(float(n)))
    return '%02d/%02d/%d' % (d.day, d.month, d.year)


def parse_int(s):
    """parseInt(s, 10): the whole number at the start, or NaN."""
    m = _rx(r'^[+-]?\d+').search(js.trim_start(js.string(s)))
    return int(m.group(0)) if m else NAN


def _col_letters(ref):
    m = _rx('^([A-Z]+)').search(ref or '')
    return m.group(1) if m else ''


def _col_index(letters):
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _row_number(ref):
    m = _rx(r'(\d+)$').search(ref or '')
    return parse_int(m.group(1)) if m else 0


def rel_targets(entries, rels_path, base_dir):
    """A relationships part as {Id: {'target', 'type', 'external'}}, with
    internal targets made into part names."""
    e = {x['name']: x for x in entries}.get(rels_path)
    out = {}
    if not e:
        return out
    for x in xml_tokens(part_text(e)):
        if x.get('text') or x['tag'] != 'Relationship':
            continue
        t = attr(x['t'], 'Target') or ''
        external = 'External' in (attr(x['t'], 'TargetMode') or '')
        if not external:
            t = t[1:] if t.startswith('/') else base_dir + t
        out[js.string(attr(x['t'], 'Id'))] = {'target': _rx(r'\/[^/]+\/\.\.\/').sub('/', t), 'type': attr(x['t'], 'Type') or '', 'external': external}
    return out


def si_text(toks, a, b):
    """The text of a shared string or note, leaving out phonetic guides."""
    t, in_ph, in_t = '', 0, False
    for i in range(a, b + 1):
        x = toks[i]
        if not x.get('text') and x['tag'] == 'rPh' and not x['self']:
            in_ph += -1 if x['close'] else 1
        elif not x.get('text') and x['tag'] == 't' and not x['self']:
            in_t = not x['close']
        elif x.get('text') and in_t and not in_ph:
            t += decode_xml(x['t'])
    return t


def _hidden_attr(tag):
    return bool(_rx(r'\bhidden="(1|true)"').search(tag))


def xlsx_read(entries):
    """Read a workbook: its sheets (with hidden state), cells with their text,
    hidden rows and columns, shared strings and which column headings mean
    what. Returns {'sheets', 'shared'}; hiddenRows is an ordered set (a dict)."""
    m = {e['name']: e for e in entries}
    wb = m.get('xl/workbook.xml')
    if not wb:
        raise WorkbookError('This zip is not an Excel workbook (it has no xl/workbook.xml inside).')
    rels = rel_targets(entries, 'xl/_rels/workbook.xml.rels', 'xl/')
    shared = []
    if m.get('xl/sharedStrings.xml'):
        toks = xml_tokens(part_text(m['xl/sharedStrings.xml']))
        i = 0
        while i < len(toks):
            x = toks[i]
            if not x.get('text') and x['tag'] == 'si' and not x['close']:
                if x['self']:
                    shared.append('')
                else:
                    end = element_end(toks, i)
                    shared.append(si_text(toks, i, end))
                    i = end
            i += 1
    sheets = []
    for x in xml_tokens(part_text(wb)):
        if x.get('text') or x['tag'] != 'sheet' or x['close']:
            continue
        rel = rels.get(js.string(attr(x['t'], 'r:id')))
        sheets.append({'name': attr(x['t'], 'name') or 'Sheet', 'state': attr(x['t'], 'state') or 'visible', 'path': rel['target'] if rel else None,
                       'cells': [], 'hiddenRows': {}, 'hiddenCols': []})
    for sh in sheets:
        e = m.get(sh['path']) if sh['path'] else None
        if not e:
            sh['missing'] = True
            continue
        cell, in_v, in_f, in_is, in_t, in_ph = None, False, False, 0, False, 0
        for x in xml_tokens(part_text(e)):
            if x.get('text'):
                if cell is None:
                    continue
                if in_v:
                    cell['v'] += decode_xml(x['t'])
                elif in_f:
                    cell['f'] += decode_xml(x['t'])
                elif in_is and in_t and not in_ph:
                    cell['is'] += decode_xml(x['t'])
                continue
            tag, close, self_ = x['tag'], x['close'], x['self']
            if tag == 'row' and not close and _hidden_attr(x['t']):
                r = parse_int(attr(x['t'], 'r') or '')
                if r > 0:
                    sh['hiddenRows'][r] = True
            elif tag == 'col' and not close and _hidden_attr(x['t']):
                sh['hiddenCols'].append([parse_int(attr(x['t'], 'min')), parse_int(attr(x['t'], 'max'))])
            elif tag == 'c':
                if close:
                    if cell is not None:
                        sh['cells'].append(cell)
                    cell = None
                elif not self_:
                    cell = {'ref': attr(x['t'], 'r') or '', 'type': attr(x['t'], 't') or 'n', 'v': '', 'f': '', 'is': ''}
            elif tag == 'v' and not self_:
                in_v = not close
            elif tag == 'f' and not self_:
                in_f = not close
            elif tag == 'is' and not self_:
                in_is += -1 if close else 1
            elif tag == 't' and not self_ and in_is:
                in_t = not close
            elif tag == 'rPh' and not self_ and in_is:
                in_ph += -1 if close else 1
        for c in sh['cells']:
            c['row'], c['col'] = _row_number(c['ref']), _col_index(_col_letters(c['ref']))
            if c['type'] == 's':
                n = parse_int(c['v'])
                c['text'] = (shared[n] if isinstance(n, int) and 0 <= n < len(shared) else '') or ''
            else:
                c['text'] = c['is'] if c['type'] == 'inlineStr' else c['v']
            c['hidden'] = (sh['state'] != 'visible' or c['row'] in sh['hiddenRows']
                           or any(a <= c['col'] <= b for a, b in sh['hiddenCols']))
        # The heading row: the first of the top five rows with two or more words in it.
        sh['columnKinds'] = {}
        by_row = {}
        for c in sh['cells']:
            if c['row'] <= 5 and c['type'] in ('s', 'inlineStr', 'str') and trim(c['text']):
                by_row.setdefault(c['row'], []).append(c)
        head = next((r for r in sorted(by_row) if len(by_row[r]) >= 2), None)
        if head:
            sh['headRow'] = head
            for c in by_row[head]:
                k = column_kind(c['text'])
                if k:
                    sh['columnKinds'][c['col']] = {'kind': k, 'label': trim(c['text'])}
    return {'sheets': sheets, 'shared': shared}


def xlsx_find_list(entries, rules, find_opts):
    """Every find in a workbook, one per stretch of a cell (or the whole cell
    when its column heading says what it holds). Cells that will be emptied
    because they are hidden are not listed: they go anyway."""
    book = xlsx_read(entries)
    ex = (rules or {}).get('extras') or {}
    on = find_opts.get('kinds') or {}
    out = []
    for si, sh in enumerate(book['sheets']):
        for c in sh['cells']:
            if not c['text'] or (js.truthy(ex.get('hidden')) and c['hidden']):
                continue
            where = sh['name'] + '!' + c['ref']
            ck = sh.get('columnKinds', {}).get(c['col'])
            fits = COLUMN_VALUE.get(ck['kind']) if ck else None
            if (ck and js.truthy(on.get(ck['kind'])) and 'headRow' in sh and c['row'] > sh['headRow'] and trim(c['text'])
                    and (fits is None or fits(c['text']))):
                n = len(c['text'])
                why = 'In the "%s" column' % ck['label']
                number = c['type'] == 'n' and bool(_rx(r'^\d+(\.\d+)?$').search(c['text']))
                if ck['kind'] == 'dob' and number and 0 < float(c['text']) < 80000:
                    why += ' (a date saved as a day number: %s)' % excel_date(c['text'])
                elif ck['kind'] == 'phone' and number and not c['text'].startswith('0'):
                    why += ' (saved as a number, so its first 0 is missing)'
                out.append({'kind': ck['kind'], 'start': 0, 'end': n, 'text': c['text'], 'why': why, 'sheet': si,
                            'ref': c['ref'], 'where': where, 'key': '%d|%s|0|%d' % (si, c['ref'], n)})
                continue
            for f in find_all(c['text'], find_opts):
                out.append(dict(f, sheet=si, ref=c['ref'], where=where, key='%d|%s|%d|%d' % (si, c['ref'], f['start'], f['end'])))
    return {'book': book, 'list': out}


def plural0(n, one):
    return js.string(n) + ' ' + one + ('' if n == 1 else 's')


def xlsx_inventory(entries):
    """Everything a workbook carries besides its visible cells. Returns
    {'items', 'book'} ({'items'} alone when it cannot be read)."""
    items = []

    def add(id_, label, detail, risk, samples=None, count=None):
        items.append({'id': id_, 'label': label, 'detail': detail, 'risk': risk,
                      'samples': [s for s in samples or [] if js.truthy(s)][:6], 'count': 1 if count is None else count})
    try:
        book = xlsx_read(entries)
    except WorkbookError:
        return {'items': items}
    m = {e['name']: e for e in entries}
    hidden_sheets = [s for s in book['sheets'] if s['state'] != 'visible' and any(c['text'] for c in s['cells'])]
    if hidden_sheets:
        n = len(hidden_sheets)
        very = any(s['state'] == 'veryHidden' for s in hidden_sheets)
        add('hiddensheets', 'Hidden sheets', plural0(n, 'sheet') + ' hidden from view' + (" (one so hidden that Excel's Unhide does not list it)" if very else '')
            + ', with everything on ' + ('it' if n == 1 else 'them') + ' still in the file.', 'high',
            ['%s (%d cells)' % (s['name'], sum(1 for c in s['cells'] if c['text'])) for s in hidden_sheets], n)
    hidden_cells, rows, cols = [], 0, 0
    for sh in book['sheets']:
        if sh['state'] != 'visible':
            continue
        rows += len(sh['hiddenRows'])
        for a, b in sh['hiddenCols']:
            cols += b - a + 1
        hidden_cells += ['%s!%s: %s' % (sh['name'], c['ref'], c['text']) for c in sh['cells'] if c['hidden'] and c['text']]
    if (js.truthy(rows) or js.truthy(cols)) and hidden_cells:
        detail = ((plural0(rows, 'row') if js.truthy(rows) else '') + (' and ' if js.truthy(rows) and js.truthy(cols) else '')
                  + (plural0(cols, 'column') if js.truthy(cols) else '') + ' hidden, holding ' + plural0(len(hidden_cells), 'filled cell') + '. Anyone can unhide them.')
        add('hiddencells', 'Hidden rows and columns', detail, 'high' if hidden_cells else 'low', hidden_cells, len(hidden_cells))
    notes, authors = [], {}
    for e in entries:
        if _rx(r'^xl\/comments\d*\.xml$').search(e['name']):
            toks = xml_tokens(part_text(e))
            for i, x in enumerate(toks):
                if x.get('text') and i > 0 and toks[i - 1].get('tag') == 'author' and not toks[i - 1].get('close'):
                    authors[decode_xml(x['t'])] = True
            i = 0
            while i < len(toks):
                x = toks[i]
                if not x.get('text') and x['tag'] == 'comment' and not x['close'] and not x['self']:
                    end = element_end(toks, i)
                    notes.append(si_text(toks, i, end))
                    i = end
                i += 1
        if e['name'].startswith('xl/threadedComments/'):
            toks = xml_tokens(part_text(e))
            notes += [decode_xml(x['t']) for i, x in enumerate(toks)
                      if x.get('text') and i > 0 and toks[i - 1].get('tag') == 'text' and not toks[i - 1].get('close')]
    notes = [n for n in notes if trim(n)]
    if notes:
        add('comments', 'Comments and notes', plural0(len(notes), 'comment') + (' by ' + ', '.join(authors) if authors else '') + '.', 'high', notes, len(notes))
    abs_path = _rx(r'absPath[^>]*url="([^"]*)"').search(part_text(m['xl/workbook.xml']))
    if abs_path:
        where = decode_xml(abs_path.group(1))
        add('abspath', 'Where it was saved', 'The folder the workbook was last saved in, often with a user name: ' + where, 'medium', [where])
    props = dict(prop_values(part_text(m['docProps/core.xml'])) if m.get('docProps/core.xml') else {})
    props.update(prop_values(part_text(m['docProps/app.xml'])) if m.get('docProps/app.xml') else {})
    labels = {'creator': 'Author', 'lastModifiedBy': 'Last saved by', 'Company': 'Company', 'Manager': 'Manager', 'title': 'Title',
              'subject': 'Subject', 'keywords': 'Keywords', 'description': 'Comments field'}
    who = [labels[k] + ': ' + props[k] for k in labels if props.get(k)]
    if who:
        add('metadata', 'Document properties', 'Names and notes saved in File, Info, not on any sheet.', 'medium', who, len(who))
    pivots = [e for e in entries if _rx(r'^xl\/pivotCache\/pivotCacheRecords\d*\.xml$').search(e['name'])]
    if pivots:
        add('pivot', 'Pivot table data store', 'A pivot table keeps its own full copy of the data it was built from, even rows the table does not show.', 'high', [], len(pivots))
    ext = []
    for e in entries:
        if e['name'].startswith('xl/externalLinks/_rels/'):
            t = _rx(r'Target="([^"]*)"').search(part_text(e))
            if t and decode_xml(t.group(1)):
                ext.append(decode_xml(t.group(1)))
    if ext:
        add('extlinks', 'Links to other files', 'Formulas that read other workbooks; the links name where those files are.', 'medium', ext, len(ext))
    thumb = next((e for e in entries if _rx(r'^docProps\/thumbnail\.', 'i').search(e['name'])), None)
    if thumb:
        add('thumbnail', 'Preview picture', 'A small picture of the first sheet as it was when last saved.', 'medium', [thumb['name']])
    return {'items': items, 'book': book}


def blank_text_in(xml, tags):
    toks = xml_tokens(xml)
    return xml_join({'t': '', 'text': True} if x.get('text') and i > 0 and not toks[i - 1].get('text') and not toks[i - 1]['close']
                    and toks[i - 1]['tag'] in tags else x for i, x in enumerate(toks))


def redact_string(text, finds, rules):
    for f in sorted(merge_finds(finds), key=lambda f: -f['start']):
        text = text[:f['start']] + block_for(f, rules) + text[f['end']:]
    return text


def _redact_token(x, find_opts, rules):
    if not x.get('text'):
        return x
    v = decode_xml(x['t'])
    fi = find_all(v, find_opts)
    return {'t': encode_xml(redact_string(v, fi, rules)), 'text': True} if fi else x


def xlsx_redact(entries, rules, find_opts, skip=None):
    """Make the cleaned and redacted workbook. A cell with something taken
    out becomes a plain text cell holding the redacted words (its formula
    goes); hidden cells are emptied when asked; shared strings no cell uses
    any more are emptied so the originals are gone. Returns
    {'entries', 'log', 'counts'}."""
    ex = rules.get('extras') or {}
    on = lambda k: js.truthy(ex.get(k))  # noqa: E731
    found = xlsx_find_list(entries, rules, find_opts)
    book, finds = found['book'], found['list']
    m = {e['name']: e for e in entries}
    log, counts = [], {'cells': 0, 'emptied': 0, 'comments': 0, 'properties': 0}
    active = [f for f in finds if not (skip and f['key'] in skip)]
    whole_values = {f['text'] for f in active if f['start'] == 0 and f['end'] == len(f['text'])}

    def scrub(v):
        """A value shown elsewhere (a pivot table's data store, a chart's
        cache) is blocked when it holds a find, or is the whole of a cell
        being taken out; None when it can stay."""
        fi = find_all(v, find_opts)
        if fi:
            return redact_string(v, fi, rules)
        return block_for({'kind': 'word'}, rules) if v in whole_values else None
    by_cell = {}
    for f in active:
        by_cell.setdefault('%d|%s' % (f['sheet'], f['ref']), []).append(f)
    used_shared, sheet_out = set(), {}
    for si, sh in enumerate(book['sheets']):
        e = m.get(sh['path']) if sh['path'] else None
        if not e:
            continue
        toks = xml_tokens(part_text(e))
        cells = {c['ref']: c for c in sh['cells']}
        out, i = [], 0
        while i < len(toks):
            x = toks[i]
            if not x.get('text') and x['tag'] == 'c' and not x['close']:
                end = element_end(toks, i)
                ref = attr(x['t'], 'r') or ''
                c = cells.get(ref)
                cf = by_cell.get('%d|%s' % (si, ref))
                if c and on('hidden') and c['hidden'] and c['text']:
                    counts['emptied'] += 1
                elif c and cf:
                    opening = _rx(r'\/?>$').sub('', _rx(r'\st="[^"]*"').sub('', x['t'], count=1), count=1) + ' t="inlineStr">'
                    body = '<is><t xml:space="preserve">' + encode_xml(redact_string(c['text'], cf, rules)) + '</t></is>'
                    out += [{'t': opening, 'tag': 'c', 'close': False, 'self': False}, {'t': body, 'text': True}, {'t': '</c>', 'tag': 'c', 'close': True, 'self': False}]
                    log += [{'where': f['where'], 'kind': f['kind'], 'why': f['why'], 'text': f['text']} for f in cf]
                    counts['cells'] += 1
                else:
                    if c and c['type'] == 's':
                        used_shared.add(parse_int(c['v']))
                    out += toks[i:end + 1]
                i = end + 1
                continue
            out.append(x)
            i += 1
        sheet_out[sh['path']] = xml_join(out)
    out_entries = []
    for e in entries:
        name = e['name']
        if name in sheet_out:
            out_entries.append({'name': name, 'data': utf8(sheet_out[name])})
            continue
        if _rx(r'^docProps\/thumbnail\.', 'i').search(name) and on('metadata'):
            continue
        xml = None
        if name == 'xl/sharedStrings.xml':
            toks, kept, idx, i = xml_tokens(part_text(e)), [], 0, 0
            while i < len(toks):
                x = toks[i]
                if not x.get('text') and x['tag'] == 'si' and not x['close']:
                    end = i if x['self'] else element_end(toks, i)
                    kept += toks[i:end + 1] if idx in used_shared else [{'t': '<si><t></t></si>', 'text': True}]
                    idx += 1
                    i = end + 1
                    continue
                kept.append(x)
                i += 1
            xml = xml_join(kept)
        elif _rx(r'^xl\/comments\d*\.xml$').search(name):
            if on('comments'):
                xml = blank_text_in(part_text(e), ('t', 'author'))
                counts['comments'] += 1
            else:
                xml = xml_join(_redact_token(x, find_opts, rules) for x in xml_tokens(part_text(e)))
        elif name.startswith('xl/threadedComments/') and on('comments'):
            xml = blank_text_in(part_text(e), ('text',))
        elif name.startswith('xl/persons/') and on('comments'):
            xml = _rx(r'userId="[^"]*"').sub('userId=""', _rx(r'displayName="[^"]*"').sub('displayName=""', part_text(e)))
        elif _rx(r'^xl\/pivotCache\/pivotCache(Records|Definition)\d*\.xml$').search(name):
            xml = xml_join(_pivot_token(x, scrub) for x in xml_tokens(part_text(e)))
        elif _rx(r'^xl\/charts\/chart\d*\.xml$').search(name):
            xml = xml_join(_chart_token(x, scrub) for x in xml_tokens(part_text(e)))
        elif name == 'xl/workbook.xml':
            xml = _workbook_xml(part_text(e), on('metadata'))
        elif name in PROP_PARTS:
            xml = clean_props_part(part_text(e), ex, find_opts, rules)
            if on('metadata'):
                counts['properties'] += 1
        out_entries.append({'name': name, 'data': utf8(xml)} if xml is not None else dict(e))
    if on('metadata'):
        for e in out_entries:  # each of these is already a fresh copy, so the caller's entries are untouched
            if e['name'] == '_rels/.rels':
                e['data'] = utf8(xml_join(drop_elements(xml_tokens(part_text(e)), lambda tag, x: tag == 'Relationship' and 'thumbnail' in (attr(x['t'], 'Type') or ''))[0]))
            if e['name'] == '[Content_Types].xml':
                e['data'] = utf8(xml_join(drop_elements(xml_tokens(part_text(e)), lambda tag, x: tag == 'Override' and bool(_rx('thumbnail', 'i').search(attr(x['t'], 'PartName') or '')))[0]))
    return {'entries': out_entries, 'log': log, 'counts': counts}


def _pivot_token(x, scrub):
    """A pivot cache keeps its own copy of the data, in v attributes."""
    if x.get('text') or x['close'] or (x['tag'] not in ('s', 'n') and x['tag'] != 'cacheField'):
        return x
    v = attr(x['t'], 'v')
    nv = scrub(v) if v is not None else None
    return x if nv is None else dict(x, t=set_attr(x['t'], 'v', nv))


def _chart_token(x, scrub):
    """A chart keeps its own copy of the values it shows, as text."""
    if not x.get('text'):
        return x
    nv = scrub(decode_xml(x['t']))
    return x if nv is None else {'t': encode_xml(nv), 'text': True}


def _workbook_xml(xml, metadata):
    """The workbook part without the folder it was saved in (when asked),
    and set to recalculate on opening so formulas that used a removed value
    show the block."""
    toks = xml_tokens(xml)
    if metadata:
        out, i = [], 0
        while i < len(toks):
            x = toks[i]
            if not x.get('text') and x['tag'] == 'mc:AlternateContent' and not x['close'] and not x['self']:
                end = element_end(toks, i)
                if 'absPath' in xml_join(toks[i:end + 1]):
                    i = end + 1
                    continue
            if not (not x.get('text') and x['tag'].endswith('absPath')):
                out.append(x)
            i += 1
        toks = out
    s = xml_join(toks)
    if _rx(r'<calcPr\b').search(s):
        return _rx(r'<calcPr\b(?![^>]*fullCalcOnLoad)').sub('<calcPr fullCalcOnLoad="1"', s, count=1)
    return s.replace('</workbook>', '<calcPr fullCalcOnLoad="1"/></workbook>', 1)


def xlsx_all_text_from(entries):
    """Every scrap of text a workbook holds: used to prove what was removed has gone."""
    bits = []
    for e in entries:
        if not _rx(r'\.(xml|rels)$').search(e['name']):
            continue
        xml = part_text(e)
        bits += text_nodes(xml)
        for x in xml_tokens(xml):
            if not x.get('text') and not x['close']:
                bits += [v for v in (attr(x['t'], a) for a in ('v', 'url', 'Target', 'displayName', 'name')) if v]
    return '\n'.join(bits)
