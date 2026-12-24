"""Tables in: CSV and TSV in any delimiter, Excel .xlsx, LibreOffice .ods,
tables in a saved web page, and text pasted from an email, a web page or a
PDF (a port of src/model/20-sheets.js). Everything becomes a grid of
cells: {'text', 'kind', 'day'?, 'min'?, 'num'?}.
"""

from .core import clean, day_num, hm, iso_date, tidy, utf8_decode
from .jscompat import (INF, JSError, at, attr_number, jdiv, jfloor, js_number, js_round, js_str, jsslice, num_str,
                       replace, rx, split, test, trim, truthy)
from .zipfiles import zip_entry


def blank_cell():
    return {'text': '', 'kind': 'blank'}


def text_cell(s):
    t = tidy(s)
    return {'text': t, 'kind': 'text'} if t else blank_cell()


_ONLY_WS = rx('^\\s*$')


def split_csv(text, delim):
    rows = []
    row = []
    field = ''
    i, n = 0, len(text)
    in_q = False
    quoted = False
    while i < n:
        c = text[i]
        if in_q:
            if c == '"':
                if i + 1 < n and text[i + 1] == '"':
                    field += '"'
                    i += 2
                    continue
                in_q = False
                i += 1
                continue
            field += c
            i += 1
            continue
        if c == '"' and (field == '' or _ONLY_WS.search(field)):
            in_q = True
            quoted = True
            field = ''
            i += 1
            continue
        if c == delim:
            row.append(field)
            field = ''
            quoted = False
            i += 1
            continue
        if c == '\r' or c == '\n':
            row.append(field)
            rows.append(row)
            row = []
            field = ''
            quoted = False
            if c == '\r' and i + 1 < n and text[i + 1] == '\n':
                i += 1
            i += 1
            continue
        field += c
        i += 1
    if field != '' or row or quoted:
        row.append(field)
        rows.append(row)
    return rows


def sniff_delimiter(text):
    sample = jsslice(text, 0, 20000)
    best, best_score = ',', -1
    for d in [',', ';', '\t', '|']:
        rows = [r for r in split_csv(sample, d) if trim(''.join(r)) != ''][:60]
        if not rows:
            continue
        counts = {}
        for r in rows:
            counts[len(r)] = counts.get(len(r), 0) + 1
        mode, mode_n = 1, 0
        for k in sorted(counts):
            if k > 1 and counts[k] > mode_n:
                mode, mode_n = k, counts[k]
        score = mode_n / len(rows) * min(mode, 12) if mode > 1 else 0
        if score > best_score:
            best_score, best = score, d
    return best


def parse_csv_table(text):
    delim = sniff_delimiter(text)
    rows = [[text_cell(f) for f in r] for r in split_csv(replace('^\\ufeff', text, ''), delim)]
    return {'rows': rows, 'delimiter': delim}


# --- a small XML reader, enough for spreadsheet files ----------------------------
ENTITIES = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'", 'nbsp': '\u00a0', 'ndash': '\u2013', 'mdash': '\u2014',
            'pound': '\u00a3', 'euro': '\u20ac', 'hellip': '\u2026', 'rsquo': '\u2019', 'lsquo': '\u2018',
            'ldquo': '\u201c', 'rdquo': '\u201d', 'eacute': '\u00e9', 'copy': '\u00a9'}
_ENTITY_RE = rx('&(#x[0-9a-f]+|#[0-9]+|[a-z]+);', 'gi')


def _entity(m):
    e = m.group(1)
    if e[0] == '#':
        cp = int(e[2:], 16) if e[1] in 'xX' else int(e[1:], 10)
        return chr(cp) if 0 < cp < 0x110000 else ''
    return ENTITIES.get(e.lower(), m.group(0))


def decode_entities(s):
    return _ENTITY_RE.sub(_entity, s)


_XML_RE = rx('<!\\[CDATA\\[([\\s\\S]*?)\\]\\]>|<!--[\\s\\S]*?-->|<\\?[\\s\\S]*?\\?>|<!DOCTYPE[^>]*>|<\\/([^\\s>]+)\\s*>|'
             '<([^\\s/>]+)((?:\\s+[^\\s=/>]+(?:\\s*=\\s*(?:"[^"]*"|\'[^\']*\'|[^\\s>]+))?)*)\\s*(\\/?)>|([^<]+)', 'g')
_ATTR_RE = rx('([^\\s=]+)\\s*=\\s*("([^"]*)"|\'([^\']*)\'|([^\\s>]+))', 'g')


def parse_xml(src):
    """Returns a root node {'name', 'attrs', 'children'}; children are nodes or strings."""
    root = {'name': '#root', 'attrs': {}, 'children': []}
    stack = [root]
    for m in _XML_RE.finditer(src):
        top = stack[-1]
        if m.group(1) is not None:
            top['children'].append(m.group(1))
        elif m.group(2):
            name = m.group(2)
            for k in range(len(stack) - 1, 0, -1):
                if stack[k]['name'] == name:
                    del stack[k:]
                    break
        elif m.group(3):
            node = {'name': m.group(3), 'attrs': {}, 'children': []}
            for a in _ATTR_RE.finditer(m.group(4) or ''):
                v = a.group(3) if a.group(3) is not None else (a.group(4) if a.group(4) is not None else a.group(5))
                node['attrs'][a.group(1)] = decode_entities(v)
            top['children'].append(node)
            if not m.group(5):
                stack.append(node)
        elif m.group(6) is not None:
            top['children'].append(decode_entities(m.group(6)))
    return root


def local_name(n):
    i = n.find(':')
    return n[i + 1:] if i >= 0 else n


def kids(node, name):
    return [c for c in node['children'] if not isinstance(c, str) and (local_name(c['name']) == name or c['name'] == name)]


def kid(node, name):
    k = kids(node, name)
    return k[0] if k else None


def find_all(node, name, out=None):
    if out is None:
        out = []
    for c in node['children']:
        if isinstance(c, str):
            continue
        if local_name(c['name']) == name or c['name'] == name:
            out.append(c)
        find_all(c, name, out)
    return out


def text_of(node):
    if isinstance(node, str):
        return node
    return ''.join(text_of(c) for c in node['children'])


# --- Excel -------------------------------------------------------------------------------
BUILTIN_DATE_FMTS = {14: 'date', 15: 'date', 16: 'date', 17: 'date', 18: 'time', 19: 'time', 20: 'time', 21: 'time',
                     22: 'datetime', 27: 'date', 30: 'date', 36: 'date', 45: 'time', 46: 'time', 47: 'time', 50: 'date',
                     57: 'date'}


def classify_format(code):
    # [h]:mm and [hh]:mm are hours worked, a time
    if test('\\[h+\\]', js_str(code or ''), 'i'):
        return 'time'
    c = js_str(code or '')
    c = replace('"[^"]*"', c, '', 'g')
    c = replace('\\[[^\\]]*\\]', c, '', 'g')
    c = replace('\\\\.', c, '', 'g').lower()
    if test('general|^@$', c) or not c:
        return None
    has_d = test('[dy]', c) or test('mmm', c)
    has_t = test('[hs]', c)
    if has_d and has_t:
        return 'datetime'
    if has_d:
        return 'date'
    if has_t:
        return 'time'
    if test('^m+([^0#?]|$)', c) and not test('[0#]', c):
        return 'date'
    return None


def serial_to_cell(v, kind, date1904):
    serial = js_number(v)
    days = jfloor(serial + 1e-9)
    frac = serial - days
    minutes = js_round(frac * 1440)
    if date1904:
        dn = day_num(1904, 1, 1) + days
    elif days >= 61:
        dn = day_num(1899, 12, 30) + days
    else:
        dn = day_num(1899, 12, 31) + days
    mm, dd = minutes, dn
    if mm >= 1440:
        mm -= 1440
        dd += 1
    if kind == 'time':
        return {'text': hm(mm), 'kind': 'time', 'min': mm, 'num': serial}
    if kind == 'date' and mm == 0:
        return {'text': iso_date(dd), 'kind': 'date', 'day': dd, 'num': serial}
    return {'text': iso_date(dd) + ' ' + hm(mm), 'kind': 'datetime', 'day': dd, 'min': mm, 'num': serial}


_COL_RE = rx('^([A-Z]+)(\\d+)$', 'i')


def col_index(ref):
    m = _COL_RE.search(ref)
    if not m:
        return None
    c = 0
    letters = m.group(1).upper()
    for ch in letters:
        c = c * 26 + (ord(ch) - 64)
    return {'c': c - 1, 'r': js_number(m.group(2)) - 1}


def num_text(n):
    if n != n or n in (INF, -INF):
        return js_str(n)
    r = jdiv(js_round(n * 1e9), 1e9)
    return num_str(r)


def _put(rows, r, c, cell):
    """rows[r][c] = cell on a sparse JS array: only real array indices count."""
    if isinstance(r, float):
        if r != r or not r.is_integer():
            return
        r = int(r)
    if r < 0 or r >= 4294967295:
        return
    rows.setdefault(r, {})[c] = cell


def read_xlsx(entries):
    wb_e = zip_entry(entries, 'xl/workbook.xml')
    if not wb_e:
        raise JSError('This looks like a zip, but not an Excel workbook.')
    wb = parse_xml(utf8_decode(wb_e['bytes']()))
    prs = find_all(wb, 'workbookPr')
    pr = prs[0] if prs else None
    date1904 = bool(pr and pr['attrs'].get('date1904') in ('1', 'true'))
    rels_e = zip_entry(entries, 'xl/_rels/workbook.xml.rels')
    rels = {}
    if rels_e:
        for r in find_all(parse_xml(utf8_decode(rels_e['bytes']())), 'Relationship'):
            rels[r['attrs'].get('Id')] = r['attrs'].get('Target')
    shared = []
    ss_e = zip_entry(entries, 'xl/sharedStrings.xml')
    if ss_e:
        ss = parse_xml(utf8_decode(ss_e['bytes']()))
        for si in find_all(ss, 'si'):
            ts = find_all(si, 't')
            # ignore phonetic runs
            skip = set()
            for r in find_all(si, 'rPh'):
                for t in find_all(r, 't'):
                    skip.add(id(t))
            shared.append(''.join(text_of(t) for t in ts if id(t) not in skip))
    xf_kinds = []
    st_e = zip_entry(entries, 'xl/styles.xml')
    if st_e:
        st = parse_xml(utf8_decode(st_e['bytes']()))
        custom = {}
        for f in find_all(st, 'numFmt'):
            custom[f['attrs'].get('numFmtId')] = f['attrs'].get('formatCode')
        cell_xfs = find_all(st, 'cellXfs')
        if cell_xfs:
            for xf in kids(cell_xfs[0], 'xf'):
                fid = attr_number(xf['attrs'].get('numFmtId'))
                fid = fid if truthy(fid) else 0
                code = custom.get(js_str(fid))
                xf_kinds.append(classify_format(code) if code is not None else (BUILTIN_DATE_FMTS.get(fid) or None))
    sheets = []
    for s in find_all(wb, 'sheet'):
        attrs = s['attrs']
        rid = attrs.get('r:id') or attrs.get('id') or next((attrs[k] for k in attrs if k.endswith(':id')), None)
        target = rels.get(rid)
        if not target:
            continue
        target = replace('^\\/', target, '')
        if not test('^xl\\/', target):
            target = 'xl/' + target
        e = zip_entry(entries, target)
        if not e:
            continue
        x = parse_xml(utf8_decode(e['bytes']()))
        rows = {}
        max_c = 0
        last_row = -1
        for row in find_all(x, 'row'):
            # a row without its number follows the one before it
            r_attr = row['attrs'].get('r')
            r = attr_number(r_attr) - 1 if truthy(r_attr) else last_row + 1
            last_row = r
            next_c = 0
            for c in kids(row, 'c'):
                ref = c['attrs'].get('r')
                if truthy(ref):
                    pos = col_index(ref)
                    if pos is None:
                        raise JSError("Cannot read properties of null (reading 'c')")
                else:
                    pos = {'c': next_c, 'r': r}
                next_c = pos['c'] + 1
                t = c['attrs'].get('t') or 'n'
                v_node = kid(c, 'v')
                v = text_of(v_node) if v_node else ''
                if t == 's':
                    cell = text_cell(at(shared, js_number(v)) or '')
                elif t == 'inlineStr':
                    is_node = kid(c, 'is')
                    cell = text_cell(''.join(text_of(n) for n in find_all(is_node, 't')) if is_node else '')
                elif t == 'str':
                    cell = text_cell(v)
                elif t == 'b':
                    cell = {'text': 'TRUE' if v == '1' else 'FALSE', 'kind': 'bool'}
                elif t == 'e':
                    cell = text_cell(v)
                elif t == 'd':
                    dm = rx('^(\\d{4})-(\\d\\d)-(\\d\\d)(?:T(\\d\\d):(\\d\\d))?').search(v)
                    if dm:
                        dn = day_num(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
                        if dm.group(4):
                            cell = {'text': v, 'kind': 'datetime', 'day': dn, 'min': int(dm.group(4)) * 60 + int(dm.group(5))}
                        else:
                            cell = {'text': v, 'kind': 'date', 'day': dn}
                    else:
                        cell = text_cell(v)
                elif v == '':
                    cell = blank_cell()
                else:
                    si = attr_number(c['attrs'].get('s'))
                    kind = at(xf_kinds, si if truthy(si) else 0)
                    if kind:
                        cell = serial_to_cell(v, kind, date1904)
                    else:
                        num = js_number(v)
                        cell = {'text': num_text(num), 'kind': 'number', 'num': num}
                _put(rows, pos['r'], pos['c'], cell)
                if pos['c'] + 1 > max_c:
                    max_c = pos['c'] + 1
        merges = []
        for mc in find_all(x, 'mergeCell'):
            parts = (mc['attrs'].get('ref') or '').split(':')
            a = col_index(parts[0])
            b = col_index(parts[1] if len(parts) > 1 and parts[1] else parts[0])
            if a and b:
                merges.append({'r1': a['r'], 'c1': a['c'], 'r2': b['r'], 'c2': b['c']})
        sheets.append({'name': attrs.get('name') or 'Sheet', 'rows': finish_grid(rows, max_c, merges), 'merges': merges,
                       'hidden': attrs.get('state') == 'hidden'})
    return sheets


def finish_grid(rows, max_c, merges):
    if isinstance(rows, list):
        rows = {i: {c: v for c, v in enumerate(r)} for i, r in enumerate(rows)}
    length = (max(rows) + 1) if rows else 0
    out = []
    for r in range(length):
        src = rows.get(r) or {}
        out.append([src.get(c) or blank_cell() for c in range(max_c)])
    for m in merges or []:
        if at(out, m['r1']) is None:
            continue
        top = at(out[m['r1']], m['c1'])
        r = m['r1']
        while r <= m['r2'] and r < len(out):
            c = m['c1']
            while c <= m['c2'] and c < max_c:
                if r == m['r1'] and c == m['c1']:
                    top['span'] = {'rows': m['r2'] - m['r1'] + 1, 'cols': m['c2'] - m['c1'] + 1}
                else:
                    cp = dict(top)
                    cp['merged'] = True
                    cp.pop('span', None)
                    out[r][c] = cp
                c += 1
            r += 1
    # drop trailing blank rows
    while out and all(c['kind'] == 'blank' for c in out[-1]):
        out.pop()
    return out


# --- LibreOffice / OpenDocument ---------------------------------------------------------
def _repeat_space(n):
    if n != n or n < 0 or n == INF:
        raise JSError('Invalid count value: ' + js_str(n))
    return ' ' * jfloor(n)


def read_ods(entries):
    e = zip_entry(entries, 'content.xml')
    if not e:
        raise JSError('This looks like a zip, but not a spreadsheet.')
    x = parse_xml(utf8_decode(e['bytes']()))
    sheets = []
    for t in find_all(x, 'table'):
        rows = []
        merges = []
        max_c = 0
        for row in find_all(t, 'table-row'):
            rep = attr_number(row['attrs'].get('table:number-rows-repeated'))
            rep = min(rep if truthy(rep) else 1, 200)
            cells = []
            for c in row['children']:
                if isinstance(c, str):
                    continue
                ln = local_name(c['name'])
                if ln != 'table-cell' and ln != 'covered-table-cell':
                    continue
                crep = attr_number(c['attrs'].get('table:number-columns-repeated'))
                crep = min(crep if truthy(crep) else 1, 400)
                vt = c['attrs'].get('office:value-type')
                ps = []
                for p in kids(c, 'p'):
                    bits = []
                    for k in p['children']:
                        if isinstance(k, str):
                            bits.append(k)
                            continue
                        kn = local_name(k['name'])
                        if kn == 's':
                            n = attr_number(k['attrs'].get('text:c'))
                            bits.append(_repeat_space(n if truthy(n) else 1))
                        elif kn in ('tab', 'line-break'):
                            bits.append(' ')
                        else:
                            bits.append(text_of(k))
                    ps.append(''.join(bits))
                shown = ' '.join(ps)
                if ln == 'covered-table-cell':
                    cell = {'text': '', 'kind': 'blank', 'covered': True}
                elif vt == 'date':
                    dm = rx('^(\\d{4})-(\\d\\d)-(\\d\\d)(?:T(\\d\\d):(\\d\\d))?').search(c['attrs'].get('office:date-value') or '')
                    if dm:
                        dn = day_num(int(dm.group(1)), int(dm.group(2)), int(dm.group(3)))
                        if dm.group(4) and (int(dm.group(4)) or int(dm.group(5))):
                            cell = {'text': shown, 'kind': 'datetime', 'day': dn, 'min': int(dm.group(4)) * 60 + int(dm.group(5))}
                        else:
                            cell = {'text': shown, 'kind': 'date', 'day': dn}
                    else:
                        cell = text_cell(shown)
                elif vt == 'time':
                    tm = rx('PT(\\d+)H(\\d+)M').search(c['attrs'].get('office:time-value') or '')
                    cell = {'text': shown, 'kind': 'time', 'min': (int(tm.group(1)) % 24) * 60 + int(tm.group(2))} if tm else text_cell(shown)
                elif vt in ('float', 'percentage', 'currency'):
                    num = attr_number(c['attrs'].get('office:value'))
                    cell = {'text': shown or num_text(num), 'kind': 'number', 'num': num}
                elif vt == 'boolean':
                    cell = {'text': shown, 'kind': 'bool'}
                else:
                    cell = text_cell(shown)
                span = attr_number(c['attrs'].get('table:number-columns-spanned'))
                span = span if truthy(span) else 1
                rspan = attr_number(c['attrs'].get('table:number-rows-spanned'))
                rspan = rspan if truthy(rspan) else 1
                k = 0
                while k < crep:
                    if span > 1 or rspan > 1:
                        merges.append({'r1': len(rows), 'c1': len(cells), 'r2': len(rows) + rspan - 1, 'c2': len(cells) + span - 1})
                    cells.append(dict(cell))
                    k += 1
            # trim trailing blanks inside the row
            while cells and cells[-1]['kind'] == 'blank':
                cells.pop()
            k = 0
            while k < rep:
                rows.append([dict(c) for c in cells])
                if len(cells) > max_c:
                    max_c = len(cells)
                k += 1
        sheets.append({'name': t['attrs'].get('table:name') or 'Sheet', 'rows': finish_grid(rows, max_c, merges), 'merges': merges})
    return sheets


# --- Word documents ------------------------------------------------------------------------
# Rotas and fixture lists are often typed into Word. Tables come out as grids
# (gridSpan and vMerge become merged cells); the paragraphs come out as lines.
def _run_text(node):
    out = []

    def walk(n):
        for k in n['children']:
            if isinstance(k, str):
                continue
            ln = local_name(k['name'])
            if ln == 't':
                out.append(text_of(k))
            elif ln in ('tab', 'br', 'cr'):
                out.append(' ')
            elif ln in ('delText', 'instrText', 'del'):
                continue
            else:
                walk(k)
    walk(node)
    return ''.join(out)


def _grid_span(pr):
    g = kid(pr, 'gridSpan') if pr else None
    if not g:
        return 1
    n = attr_number(g['attrs'].get('w:val'))
    if not truthy(n):
        return 1
    return int(n) if isinstance(n, float) and n.is_integer() else n


def read_docx(entries):
    e = zip_entry(entries, 'word/document.xml')
    if not e:
        raise JSError('This looks like a zip, but not a Word document.')
    x = parse_xml(utf8_decode(e['bytes']()))
    bodies = find_all(x, 'body')
    body = bodies[0] if bodies else x
    tables, lines = [], []
    for n in body['children']:
        if isinstance(n, str):
            continue
        ln = local_name(n['name'])
        if ln == 'p':
            lines.append(_run_text(n))
            continue
        if ln != 'tbl':
            for p in find_all(n, 'p'):
                lines.append(_run_text(p))
            continue
        rows, merges = [], []
        v_open = {}
        for ri, tr in enumerate(kids(n, 'tr')):
            row = []
            for tc in kids(tr, 'tc'):
                pr = kid(tc, 'tcPr')
                span = _grid_span(pr)
                vm = kid(pr, 'vMerge') if pr else None
                text = ' '.join(_run_text(p) for p in kids(tc, 'p'))
                c0 = len(row)
                restart = vm is not None and vm['attrs'].get('w:val') == 'restart'
                if vm is not None and not restart and v_open.get(c0) is not None:
                    merges[v_open[c0]]['r2'] = ri
                    k = 0
                    while k < span:
                        row.append(blank_cell())
                        k += 1
                    continue
                if restart:
                    merges.append({'r1': ri, 'c1': c0, 'r2': ri, 'c2': c0 + span - 1})
                    v_open[c0] = len(merges) - 1
                else:
                    v_open.pop(c0, None)
                    if span > 1:
                        merges.append({'r1': ri, 'c1': c0, 'r2': ri, 'c2': c0 + span - 1})
                row.append(text_cell(text))
                k = 1
                while k < span:
                    row.append(blank_cell())
                    k += 1
            rows.append(row)
        max_c = max([len(r) for r in rows] + [0])
        if rows:
            tables.append({'name': 'Table ' + str(len(tables) + 1), 'rows': finish_grid(rows, max_c, merges), 'merges': merges})
    return {'tables': tables, 'lines': lines}


# --- tables inside a saved web page --------------------------------------------------------
_TAG_RE = rx('<(\\/?)(table|tr|td|th|br|p|div|li|caption)\\b([^>]*)>', 'gi')
_ANY_TAG = rx('<[^>]+>', 'g')


def read_html_tables(html):
    src = replace('<script[\\s\\S]*?<\\/script>', html, '', 'gi')
    src = replace('<style[\\s\\S]*?<\\/style>', src, '', 'gi')
    src = replace('<!--[\\s\\S]*?-->', src, '', 'g')
    tables = []
    stack = []
    st = {'last': 0, 'cur': None}

    def flush_text(upto):
        cur = st['cur']
        if cur is not None and cur['cell'] is not None:
            cur['cell']['text'] += _ANY_TAG.sub(' ', src[st['last']:upto])
        elif cur is not None and cur['captionOpen']:
            cur['caption'] += _ANY_TAG.sub(' ', src[st['last']:upto])

    def close_cell():
        cur = st['cur']
        if cur is not None and cur['cell'] is not None:
            cur['row'].append(cur['cell'])
            cur['cell'] = None

    def close_row():
        close_cell()
        cur = st['cur']
        if cur is not None and cur['row'] is not None:
            cur['rows'].append(cur['row'])
            cur['row'] = None

    for m in _TAG_RE.finditer(src):
        flush_text(m.start())
        st['last'] = m.end()
        close = bool(m.group(1))
        tag = m.group(2).lower()
        attrs = m.group(3) or ''
        cur = st['cur']
        if tag == 'table':
            if not close:
                if cur is not None:
                    stack.append(cur)
                st['cur'] = {'rows': [], 'row': None, 'cell': None, 'caption': '', 'captionOpen': False}
            elif cur is not None:
                close_row()
                tables.append(cur)
                st['cur'] = stack.pop() if stack else None
        elif cur is None:
            continue
        elif tag == 'caption':
            cur['captionOpen'] = not close
        elif tag == 'tr':
            close_row()
            if not close:
                cur['row'] = []
        elif tag in ('td', 'th'):
            close_cell()
            if not close:
                if cur['row'] is None:
                    cur['row'] = []
                cs = rx('colspan\\s*=\\s*["\']?(\\d+)', 'i').search(attrs)
                rs = rx('rowspan\\s*=\\s*["\']?(\\d+)', 'i').search(attrs)
                cur['cell'] = {'text': '', 'colspan': min(int(cs.group(1)), 50) if cs else 1,
                               'rowspan': min(int(rs.group(1)), 200) if rs else 1}
        elif cur['cell'] is not None and tag in ('br', 'p', 'div', 'li'):
            cur['cell']['text'] += ' '
    out = []
    for t in tables:
        grid = []
        pending = {}
        for r in t['rows']:
            row = []

            def fill_pending():
                ci = len(row)
                while pending.get(ci) and pending[ci]['left'] > 0:
                    cp = dict(pending[ci]['cell'])
                    cp['merged'] = True
                    row.append(cp)
                    pending[ci]['left'] -= 1
                    ci += 1
            for c in r:
                fill_pending()
                cell = text_cell(decode_entities(c['text']))
                k = 0
                while k < c['colspan']:
                    ci = len(row)
                    if k:
                        cp = dict(cell)
                        cp['merged'] = True
                        row.append(cp)
                    else:
                        row.append(cell)
                    if c['rowspan'] > 1:
                        pending[ci] = {'cell': cell, 'left': c['rowspan'] - 1}
                    k += 1
            fill_pending()
            grid.append(row)
        max_c = max([len(r) for r in grid] or [0])
        if len(grid) >= 2:
            out.append({'name': clean(decode_entities(t['caption'])) or 'Table',
                        'rows': [[(r[c] if c < len(r) else blank_cell()) for c in range(max_c)] for r in grid]})
    return out


# --- text pasted from somewhere -------------------------------------------------------------
# Decides between tab-separated, comma-separated, columns lined up with
# spaces (copied out of a PDF) and plain lines (a fixture list).
def read_pasted_text(text):
    t = replace('^\\ufeff', text, '')
    t = replace('\\r\\n?', t, '\n', 'g')
    lines = t.split('\n')
    non_empty = [ln for ln in lines if trim(ln)]
    if not non_empty:
        return {'kind': 'empty', 'rows': []}
    tabbed = len([ln for ln in non_empty if '\t' in ln])
    if tabbed >= max(2, len(non_empty) * 0.5):
        return {'kind': 'table', 'how': 'tab-separated', 'rows': [[text_cell(f) for f in r] for r in split_csv(t, '\t')]}
    delim = sniff_delimiter(t)
    if delim != '\t':
        rows = [r for r in split_csv(t, delim) if trim(''.join(r))]
        multi = len([r for r in rows if len(r) >= 3])
        counts = {}
        for r in rows:
            counts[len(r)] = counts.get(len(r), 0) + 1
        top_count = max(counts.values()) if counts else -INF
        if multi >= len(rows) * 0.6 and top_count >= len(rows) * 0.6 and len(rows) >= 2:
            how = 'comma-separated' if delim == ',' else 'separated by "' + delim + '"'
            return {'kind': 'table', 'how': how, 'rows': [[text_cell(f) for f in r] for r in split_csv(t, delim)]}
    spaced = [ln for ln in non_empty if test('\\S {2,}\\S', trim(ln))]
    if len(spaced) >= len(non_empty) * 0.7 and len(non_empty) >= 2:
        parts = [split(' {2,}', trim(ln)) for ln in non_empty]
        counts = {}
        for r in parts:
            counts[len(r)] = counts.get(len(r), 0) + 1
        mode = sorted(sorted(counts), key=lambda k: -counts[k])[0]
        if mode >= 3 and counts[mode] >= len(parts) * 0.6:
            return {'kind': 'table', 'how': 'columns lined up with spaces',
                    'rows': [[text_cell(x) for x in split(' {2,}', trim(ln))] if trim(ln) else [] for ln in lines]}
    return {'kind': 'lines', 'lines': lines}
