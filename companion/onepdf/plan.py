"""The pack: which page goes where, what gets printed on it, what the file is called, and whether the
finished thing is what they asked for. Pure decisions on plain data, following src/model/08-plan.js.
"""
import math
import re
import unicodedata

from . import ask as asking
from .core import SPECIAL, js, list_of, natural, page_range, pages_named, plural, rounded, size as say_size, trim

PAPER = {'A4': [595.28, 841.89], 'Letter': [612, 792]}
BAND = 34                                                   # room kept clear for a page number or header


# ---- first pass: sort the files out and say what was decided -----------------------------------

def start(ask_text, files, old=None):
    found, old = asking.read(ask_text), old or {}
    rules = found['rules']

    def has(kind):
        return any(r['kind'] == kind for r in rules)
    job = {
        'ask': ask_text, 'rules': rules, 'items': found['items'], 'files': files, 'sections': [], 'aside': [], 'said': [],
        'marks': marks_from(rules, old.get('marks')), 'fields': dict(old.get('fields') or {}),
        'size': {'mode': 'limit', 'keep': [], 'mono': False, 'limit': limit_from(rules), **(old.get('size') or {}), 'colour': has('colour'), 'grey': has('grey')},
        'split': 'sections' if has('separate') else 'one',
    }
    if old.get('size'):
        job['size']['limit'] = limit_from(rules) or old['size'].get('limit') or 0
    job['name'] = next((r['value'] for r in rules if r['kind'] == 'name'), None) or old.get('name') or ''
    sort(job)
    return job


def limit_from(rules):
    return min((r['value'] for r in rules if r['kind'] == 'size'), default=0)


def marks_from(rules, old=None):
    def has(kind):
        return next((r for r in rules if r['kind'] == kind and r['value']), None)
    n, h, paper, labels = has('numbers'), has('header'), has('paper'), has('labels')
    marks = {
        'numbers': {'on': bool(n), 'pos': (n and n['corner']) or 'bottom-centre', 'style': (n and n['style']) or 'plain', 'start': 1},
        'header': {'on': bool(h), 'text': (h or {}).get('given', ''), 'pos': 'top-left' if n and n['corner'] == 'top-right' else 'top-right'},
        'labels': {'on': bool(labels), 'word': '', 'kind': 'A', **(labels['value'] if labels else {})},
        'contents': bool(has('contents')), 'titles': bool(has('titles')), 'bookmarks': True, 'paper': paper['value'] if paper else 'keep', 'comments': 'keep',
    }
    if old:
        was = old.get('header') or {}
        marks['header']['text'] = was.get('text') or marks['header']['text']
        if not h and was.get('on'):
            marks['header'] = dict(was)
    return marks


def sort(job):
    files, items, said = job['files'], job['items'], []
    job.update(sections=[], aside=[], said=said)
    seen, use = {}, []
    for f in files:
        if not f.get('pages'):
            continue
        twin = seen.get(f.get('hash'))
        if twin:
            said.append({'kind': 'twin', 'file': f['id'], 'says': f'{f["name"]} is the same file as {twin["name"]}, so it is set aside.'})
            job['aside'] += [{'file': f['id'], 'index': i, 'turn': 0, 'why': 'twin'} for i in range(len(f['pages']))]
        else:
            seen[f.get('hash')] = f
            use.append(f)

    def pages_of(f, only=None):
        out, many = [], len(f['pages']) > 1
        for index, p in enumerate(f['pages']):
            if only and index not in only:
                continue
            here = f'Page {index + 1} of {f["name"]}' if many else f['name']
            if p.get('blank') and many:
                job['aside'].append({'file': f['id'], 'index': index, 'turn': 0, 'why': 'blank'})
                said.append({'kind': 'blank', 'file': f['id'], 'index': index, 'says': f'{here} is blank, so it is left out.'})
                continue
            if p.get('turn'):
                sure = p.get('sure') is not False
                said.append({'kind': 'turn', 'file': f['id'], 'index': index, 'sure': sure,
                             'says': f'{here} was lying on its side, so it has been turned{" upright" if sure else ". Check it is the right way up"}.'})
            if p.get('spread'):
                said.append({'kind': 'spread', 'file': f['id'], 'index': index, 'says': f'{here} looks like two pages side by side. You can cut it down the middle under Pages.'})
            out.append({'file': f['id'], 'index': index, 'turn': p.get('turn') or 0})
        return out

    def by_name(ids):
        return [next(f for f in files if f['id'] == i) for i in ids]
    if items:
        runs = []                                           # files that hold several of the documents
        for f in use if len(items) > 1 and not job.get('whole') else []:
            parts_of = asking.divide(f, items, len(use) == 1) if len(f['pages']) > 1 else None
            if parts_of:
                runs.append((f, parts_of))
        divided, stretches = [f['id'] for f, _ in runs], [x for _, r in runs for x in r]
        m = asking.match(items, [{'id': f['id'], 'name': f['name'], 'text': f.get('text') or '', 'picture': f.get('picture')} for f in use if f['id'] not in divided])
        loose, gaps = [x for x in stretches if 'item' not in x], [i for i in range(len(items)) if not m['items'][i] and not any(x.get('item') == i for x in stretches)]
        if len(loose) == 1 and len(gaps) == 1:              # one stretch of pages, one gap
            loose[0]['item'] = gaps[0]
        for i, it in enumerate(items):
            own = sorted(by_name(m['items'][i]), key=lambda f: natural(f['name']))
            pages = [p for f in own for p in pages_of(f)] + [p for f, r in runs for x in r if x.get('item') == i for p in pages_of(f, x['pages'])]
            # "Appendices" in three files are three appendices, each with its own label and bookmark.
            each = len(own) > 1 and it['n'] == 1 and 'appendix' in kinds_in(it['label'])
            apart = [(title_of(f), [p for p in pages if p['file'] == f['id']]) for f in own] if each else []
            rest = [p for p in pages if not each or p['file'] not in m['items'][i]]        # each: an appendix found inside a longer file
            for title, mine in apart + ([(it['label'], rest)] if rest or not each else []):
                job['sections'].append({'id': f's{len(job["sections"]) + 1}', 'title': title, 'item': i, 'pages': mine})
        for f, r in runs:
            places = [(page_range(x['pages'][0] + 1, x['pages'][-1] + 1), x) for x in r]
            placed = list_of(f'{at} as {items[x["item"]]["label"]}' for at, x in places if 'item' in x)
            said.insert(0, {'kind': 'split', 'file': f['id'], 'says': f'{f["name"]} holds several documents, so it has been divided: {placed}.'})
            for at, x in places:
                if 'item' not in x:
                    many = len(x['pages']) > 1
                    said.append({'kind': 'spare', 'file': f['id'], 'says': f'P{at[1:]} of {f["name"]} {"match" if many else "matches"} nothing they asked for, so {"they are" if many else "it is"} set aside.'})
                    job['aside'] += [{**p, 'why': 'spare'} for p in pages_of(f, x['pages'])]
        for f in by_name(m['spare']):
            said.append({'kind': 'spare', 'file': f['id'], 'says': f'{f["name"]} does not match anything they asked for, so it is set aside.'})
            job['aside'] += [{**p, 'why': 'spare'} for p in pages_of(f)]
    else:
        job['sections'] = [{'id': f's{i + 1}', 'title': title_of(f), 'item': None, 'pages': pages_of(f)} for i, f in enumerate(use)]
    job['serial'] = len(job['sections']) + 1
    return job


def kinds_in(title):
    return asking.types_in(f' {asking.plain(title)} ')


def title_of(f):
    base = js(r'\.[A-Za-z0-9]{2,5}$').sub('', f['name'])
    if js(r'^(?:img|dsc|dscn|pxl|scan|photo|image|p|screenshot)?[ _-]?\d[\d _.-]*$', re.I).match(base):
        line = next((s for s in map(trim, (f.get('text') or '').split('\n')) if 3 < len(s) < 60), None)
        return line or re.sub('_+', ' ', base)
    t = re.sub('_+', ' ', base if js('[ _]').search(base) else js('([A-Za-z])-(?=[A-Za-z])').sub(r'\1 ', base))
    t = trim(js(r'\s+').sub(' ', js('([a-z])([A-Z])').sub(r'\1 \2', t)))
    return t[0].upper() + t[1:] if t else 'Document'


def pages_for(job, i):
    """The pages that answer the thing they asked for at place i, which may be several documents."""
    return [p for s in job['sections'] if s['item'] == i for p in s['pages']]


def place_of(job, i, found):
    """Where those pages are in the finished file, or how many there are when that is not known."""
    spans = [found[s['id']] for s in job['sections'] if s['item'] == i and found.get(s['id'])]
    return page_range(min(a for a, _ in spans), max(b for _, b in spans)) if spans else plural(len(pages_for(job, i)), 'page')


def facts_of(job, p):
    f = next((x for x in job['files'] if x['id'] == p['file']), None)
    return f['pages'][p['index']] if f else None


# ---- laying the pack out -------------------------------------------------------------------------

def number_text(marks, n, total):
    last = marks['numbers']['start'] + total - 1
    return {'of': f'{n} of {last}', 'page': f'Page {n}', 'page-of': f'Page {n} of {last}'}.get(marks['numbers']['style'], f'{n}')


def place_page(facts, turn, marks, need, crop=None):
    """Scale and position that fits a page onto the paper and leaves room for what is printed on it.
    crop: the part of the page to keep, as fractions from its top left."""
    k, fw, fh, clear = turn // 90, facts['w'], facts['h'], facts['clear']
    if crop:
        cut = [crop[1] * fh, (1 - crop[2]) * fw, (1 - crop[3]) * fh, crop[0] * fw]
        fw, fh, clear = fw * (crop[2] - crop[0]), fh * (crop[3] - crop[1]), [max(0, c - gone) for c, gone in zip(clear, cut)]
    w, h = (fh, fw) if turn % 180 else (fw, fh)
    clear = [clear[(i - k + 4) % 4] for i in range(4)]
    W, H = w, h
    if marks['paper'] != 'keep':
        a, b = PAPER[marks['paper']]
        W, H = (b, a) if w > h else (a, b)
    s = min(W / w, H / h)
    if not facts.get('picture'):
        s = min(1, s)
    if abs(W - w) < 3 and abs(H - h) < 3:
        W, H, s = w, h, 1
    y = (H - h * s) / 2
    tight = (need['bottom'] and y + clear[2] * s < need['bottom']) or (need['top'] and y + clear[0] * s < need['top'])
    if tight:
        s = min(s, (H - need['top'] - need['bottom']) / h)
        y = need['bottom'] + (H - need['top'] - need['bottom'] - h * s) / 2
    same = s == 1 and W == w and H == h
    place = None if same and not need['top'] and not need['bottom'] else {'scale': rounded(s, 5), 'x': r2((W - w * s) / 2), 'y': r2(y)}
    return {'size': [r2(W), r2(H)], 'place': place, 'squeezed': bool(tight)}


def r2(v):
    return rounded(v, 2)


def stamps(marks, size, text, header):
    W, H = size

    def at(pos, t):
        v, h = pos.split('-')
        return {'text': t, 'size': 9.5, 'x': 36 if h == 'left' else r2(W - 36) if h == 'right' else r2(W / 2), 'y': r2(H - 25) if v == 'top' else 18, 'align': h}
    return ([at(marks['numbers']['pos'], text)] if marks['numbers']['on'] and text else []) + ([at(marks['header']['pos'], header)] if header else [])


def layout(job, only=None):
    """Every page of the pack in order. only: {'section': id} lays out one section by itself."""
    marks, only, pages, outline, rows = job['marks'], (only or {}).get('section'), [], [], []
    sections = [s for s in job['sections'] if s['pages'] and (not only or s['id'] == only)]
    wants, per_sheet = bool(marks['contents'] and not only and sections), 26
    contents_pages = math.ceil(len(sections) / per_sheet) if wants else 0
    titled = marks['titles'] and not only
    total = contents_pages + sum(len(s['pages']) + (1 if titled else 0) for s in sections)
    first_number, paper = marks['numbers']['start'], PAPER.get(marks['paper'], PAPER['A4'])
    header, need = trim(marks['header']['text']) if marks['header']['on'] else '', {'top': 0, 'bottom': 0}
    if marks['numbers']['on']:
        need[marks['numbers']['pos'].split('-')[0]] = BAND
    if header:
        need[marks['header']['pos'].split('-')[0]] = BAND

    each, named, short, inside = marks['numbers']['style'] == 'each', tags_of(job) if marks['labels']['on'] else {}, '', 0

    def mark(size):                                         # each: every document is numbered on its own
        return stamps(marks, size, (f'{short}{inside}' if inside else '') if each else number_text(marks, first_number + len(pages), total), header)

    def sheet(kind, section, extra=()):
        pages.append({'kind': kind, 'section': section, 'size': list(paper), 'stamps': [*mark(paper), *extra], 'links': []})
    for _ in range(contents_pages):
        sheet('contents', None)
    filled = [s for s in job['sections'] if s['pages']]
    for s in sections:
        i, mine = filled.index(s), named.get(s['id'])
        first, tag, short, inside = len(pages), label_text(marks, mine) if mine else '', mine or f'{i + 1}.', 0
        if titled:
            sheet('title', s['id'], title_sheet(paper, tag or f'{i + 1}', s['title']))
        for p in s['pages']:
            inside += 1
            if p['file'] is None:
                sheet('blank', s['id'])
                continue
            crop, opens = p.get('crop'), tag and len(pages) == first + (1 if titled else 0)
            at = place_page(facts_of(job, p), p['turn'], marks, {**need, 'top': BAND} if opens else need, crop)
            pages.append({'kind': 'page', 'section': s['id'], 'file': p['file'], 'index': p['index'], 'turn': p['turn'], **at, **({'crop': crop} if crop else {}),
                          'stamps': mark(at['size']) + ([label_stamp(marks, at['size'], tag)] if opens else [])})
        rows.append({'title': s['title'], 'page': first, 'number': first_number + first, 'shown': f'{short}1' if each else f'{first_number + first}', 'mark': short if tag else '' if marks['labels']['on'] else f'{i + 1}'})
        outline.append({'title': f'{tag}: {s["title"]}' if tag else s['title'], 'page': first, 'files': list(dict.fromkeys(p['file'] for p in s['pages'] if p['file']))})
    if wants:
        W, H = paper
        for i, row in enumerate(rows):
            page, k = pages[i // per_sheet], i % per_sheet
            y = r2(H - 138 - k * 24)
            if not k:
                page['stamps'].append({'text': 'Contents, continued' if i else 'Contents', 'bold': True, 'size': 22, 'x': 64, 'y': r2(H - 92), 'align': 'left'})
            page['stamps'] += [{'text': row['mark'], 'size': 11, 'x': 64, 'y': y, 'align': 'left'}, {'text': row['title'], 'size': 11, 'x': 92, 'y': y, 'align': 'left', 'room': r2(W - 64 - 92 - 44)},
                               {'text': row['shown'], 'bold': True, 'size': 11, 'x': r2(W - 64), 'y': y, 'align': 'right'}, {'rule': r2(W - 128), 'x': 64, 'y': r2(y - 8)}]
            page['links'].append({'rect': [64, r2(y - 8), r2(W - 64), r2(y + 14)], 'to': row['page']})
        outline.insert(0, {'title': 'Contents', 'page': 0, 'files': []})
    labels = [{'from': 0, 'style': 'D', 'start': first_number}] if first_number != 1 else []
    return {'pages': pages, 'outline': outline if marks['bookmarks'] else [], 'labels': labels, 'rows': rows, 'total': total}


def labelled(job):
    """The documents that carry a label. "Appendices lettered A, B, C" does not mean the cover sheet. `plain` on
    a section is the person's own choice; without one, label what the request gave a letter ("Appendix B:
    transcript"), or the appendices if it names them, and otherwise everything but cover sheets and the work
    itself."""
    filled = [s for s in job['sections'] if s['pages']]
    kinds = [kinds_in(s['title']) for s in filled]
    behind = job['marks']['labels']['word'] in ('Appendix', 'Annex')
    first = next((i for i, k in enumerate(kinds) if 'appendix' in k), None) if behind else None

    some = any(i.get('mark') for i in job['items'])

    def own(i):
        return bool(given_mark(job, filled[i])) if some else i >= first if first is not None else 'cover-sheet' not in kinds[i] and not (behind and 'report' in kinds[i] and len(filled) > 1)
    return [s for i, s in enumerate(filled) if (own(i) if s.get('plain') is None else not s['plain'])]


def letter(marks, i):
    if marks['labels']['kind'] != 'A':
        return f'{i + 1}'
    return (chr(64 + i // 26) if i > 25 else '') + chr(65 + i % 26)


def label_text(marks, tag):
    return trim(f'{marks["labels"]["word"]} {tag}')


def given_mark(job, section):
    return None if section['item'] is None else job['items'][section['item']].get('mark')


def tags_of(job):
    """The letter each labelled document carries: the one they gave it, or the next one free."""
    named, out, n = labelled(job), {}, 0
    taken = {given_mark(job, s) for s in named}
    for s in named:
        tag = given_mark(job, s)
        while not tag or (tag in taken and not given_mark(job, s)):
            tag, n = letter(job['marks'], n), n + 1
        out[s['id']] = tag
    return out


def label_stamp(marks, size, text):
    """"Appendix B" in a free top corner of the page a document opens on."""
    W, H = size
    taken = [marks['numbers']['pos'] if marks['numbers']['on'] else '', marks['header']['pos'] if marks['header']['on'] and trim(marks['header']['text']) else '']
    pos = next(p for p in ('top-right', 'top-left', 'top-centre') if p not in taken)
    return {'text': text, 'bold': True, 'size': 12, 'x': {'top-left': 36, 'top-right': r2(W - 36), 'top-centre': r2(W / 2)}[pos], 'y': r2(H - 26), 'align': pos[4:]}


def title_sheet(paper, n, title):
    W, H = paper
    return [{'text': n, 'size': 13, 'x': 64, 'y': r2(H / 2 + 46), 'align': 'left'}, {'rule': r2(W - 128), 'x': 64, 'y': r2(H / 2 + 34), 'weight': 1.2, 'ink': True},
            {'text': title, 'bold': True, 'size': 26, 'x': 64, 'y': r2(H / 2), 'align': 'left', 'wrap': r2(W - 128)}]


# ---- the file name -------------------------------------------------------------------------------

FIELDS = [(field, js(pattern), label) for field, pattern, label in (
    ('surname', '^(?:your )?(?:surname|last ?name|family ?name)$', 'Surname'),
    ('firstname', '^(?:your )?(?:first ?names?|forenames?|given ?names?)$', 'First name'),
    ('initials', '^initials?$', 'Initials'),
    ('name', '^(?:your )?(?:full ?)?name$', 'Full name'),
    ('id', '^(?:your )?(?:(?:application|applicant|candidate|student|exam|registration|case|claim|reference|membership|order|ucas|matriculation)[ _-]?(?:number|no|id|ref|num)|id|number|reference|ref)$', 'Number'),
    ('module', '^(?:module|course|unit|subject)(?:[ _-]?(?:code|name|title))?$', 'Module code'),
    ('date', "^(?:today'?s ?)?(?:date|yyyy-?mm-?dd|dd-?mm-?yy(?:yy)?|yyyymmdd|ddmmyy(?:yy)?)$", 'Date'),
    ('title', '^(?:document|doc|file|assignment|essay)?[ _-]?(?:title|type|name)$', 'Document title'),
)]
CAMEL = js('([a-z])([A-Z])')
PIECES = re.compile(r'\[([^\]]+)\]|<([^>]+)>|\{([^}]+)\}|([^\W_]+(?: (?:name|number|code|id|no))?)|((?:(?![\[<{])[\W_])+)', re.I)


def field_for(word):
    ways = [trim(CAMEL.sub(r'\1 \2', word).lower()), trim(word.lower())]
    return next(((field, label) for field, pattern, label in FIELDS if any(map(pattern.search, ways))), None)


def name_parts(pattern):
    """Split a pattern into fields and fixed text."""
    out = []
    for m in PIECES.finditer(pattern):
        inner = m[1] or m[2] or m[3]
        word = inner or m[4]
        f = field_for(word) if word else None
        if not f and not inner and word and ' ' in word:    # "Surname ID" is two fields
            a, b = word.split(' ')
            out += [*name_parts(a), {'text': ' '}, *name_parts(b)]
            continue
        out.append({'field': f[0], 'label': say_label(word) if f[0] == 'id' else f[1], 'as': word} if f else {'text': word or m[5]})
    runs = []
    for p in out:
        if 'text' in p and runs and 'text' in runs[-1]:
            runs[-1]['text'] += p['text']
        else:
            runs.append(p)
    for i in range(1, len(runs) - 1):                       # "surname and first name" is a space, not a word
        if 'field' in runs[i - 1] and 'field' in runs[i + 1] and js('^ *(?:and|&|,) *$', re.I).match(runs[i].get('text', '')):
            runs[i] = {'text': ' '}
    return runs


def say_label(word):
    s = re.sub('[_-]', ' ', CAMEL.sub(r'\1 \2', word)).lower()
    return s[0].upper() + s[1:]


def safe_name(s):
    """File names travel badly with accents and punctuation, so both are flattened."""
    s = re.sub('[̀-ͯ]', '', unicodedata.normalize('NFD', s))
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '-', ''.join(SPECIAL.get(c, c) for c in s))
    return js(r'\s+').sub(' ', s).strip(' .')


def full_name(fields):
    return ' '.join(v for v in (fields.get('firstname'), fields.get('surname')) if v)


def file_name(pattern, fields, today, title=''):
    missing, name = [], ''
    for p in name_parts(pattern or ''):
        if 'text' in p:
            name += p['text']
            continue
        field, given = p['field'], p['as']
        if field == 'date':
            v = date_as(today, given)
        elif field == 'title':
            v = title or fields.get('title') or ''
        elif field == 'name':
            v = full_name(fields)
        elif field == 'initials':
            v = fields.get('initials') or ''.join(fields[k][0] for k in ('firstname', 'surname') if fields.get(k))
        else:
            v = fields.get(field) or ''
        v = trim(v)
        if not v:
            missing.append(p)
            name += given
            continue
        if field != 'date' and len(given) > 2 and given == given.upper() and re.search('[A-Z]', given):
            v = v.upper()
        name += js(r'\s+').sub('-', v) if '_' in pattern else v
    return {'name': f'{safe_name(name) or safe_name(title or "") or "Documents"}.pdf', 'missing': missing}


def date_as(iso, given):
    (y, m, d), a = iso.split('-'), re.sub('[^a-z]', '', given.lower())
    if a == 'ddmmyy':
        return d + m + y[2:]
    if a == 'ddmmyyyy':
        return f'{d}-{m}-{y}' if '-' in given else d + m + y
    if a == 'yyyymmdd' and '-' not in given:
        return y + m + d
    return iso


# ---- does it do what they asked? -----------------------------------------------------------------

def checks(job, result):
    """result: {files: [{name, bytes, pages, sizes}], dpi, grey, mono, inColour, lost, nameHits, nameOwn, unread, missing, found}"""
    marks, out, files = job['marks'], [], result['files']
    total, sizes = sum(f['pages'] for f in files), [f['bytes'] for f in files]
    used, many = [s for s in job['sections'] if s['pages']], len(files) > 1
    apart = many and job['split'] == 'sections'             # separate files share no contents page and no running numbers

    def put(rule, state, short, says, view):
        out.append({'kind': rule['kind'], 'from': rule['from'], 'to': rule['to'], 'quote': rule['quote'], 'state': state, 'short': short, 'says': says, 'view': view})

    def switch(r, on, short, says, off_short, off_says):
        put(r, 'met' if on else 'broken', short if on else off_short, says if on else off_says, 'marks')
    for r in job['rules']:
        kind, want = r['kind'], r['value']
        if kind == 'single':
            put(r, 'broken' if many else 'met', f'{len(files)} files' if many else f'{plural(total, "page")}, one file',
                f'You have chosen to save {len(files)} files. They asked for one.' if many else f'Everything is in one file of {plural(total, "page")}.', 'give')
        elif kind == 'separate':
            put(r, 'met' if many or len(used) < 2 else 'broken', f'{len(files)} files' if many else 'one file',
                f'{len(files)} separate files, one for each document.' if many else 'You have chosen one file. They asked for separate ones.', 'give')
        elif kind == 'size':
            v = sum(sizes) if r['per'] == 'total' else max(sizes, default=0)
            lead = 'The largest file is' if many and r['per'] != 'total' else 'It comes to'
            put(r, 'met' if v <= want else 'broken', say_size(v), f'{lead} {say_size(v)}. The limit is {say_size(want)}.' if v <= want else f'It comes to {say_size(v)}, which is {say_size(v - want)} over their limit.', 'size')
        elif kind == 'pages':
            n = max((f['pages'] for f in files), default=0) if r['per'] == 'file' or apart else total
            lead = 'The longest file is ' if n != total else ''
            put(r, 'met' if n <= want else 'broken', plural(n, 'page'), f'{lead}{plural(n, "page")}. The most they will take is {want}.' if n <= want else f'{lead}{n} pages, which is {n - want} too many.', 'pages')
        elif kind == 'paper':
            a, b = PAPER[want]
            odd = sum(1 for f in files for w, h in f['sizes'] if not (near(w, a) and near(h, b)) and not (near(w, b) and near(h, a)))
            put(r, 'broken' if odd else 'met', f'{odd} not {want}' if odd else f'all {want}',
                f'{plural(odd, "page is", "pages are")} another size. Choose {want} under Numbers to fit them.' if odd else f'Every page is {want}.', 'marks')
        elif kind == 'numbers':
            n, on = marks['numbers']['start'], marks['numbers']['on']
            at, asked, span = marks['numbers']['pos'].replace('-', ' ', 1), r['corner'].replace('-', ' ', 1), f'{n} to {n + total - 1}'
            if want and on and asked not in ('', at):
                put(r, 'broken', at, f'The numbers are {at}. They asked for {asked}.', 'marks')
            elif want != on:
                put(r, 'broken', 'not numbered' if want else 'numbered', 'Page numbers are switched the other way from what they asked.', 'marks')
            elif not want:
                put(r, 'met', 'none added', 'No page numbers have been added.', 'marks')
            else:
                how = f'Each file is numbered from {n}' if apart else 'Each document is numbered on its own' if marks['numbers']['style'] == 'each' else f'Numbered {span}'
                put(r, 'met', 'each file' if apart else span, f'{how}, {at}.', 'marks')
        elif job['split'] == 'sections' and kind in ('contents', 'titles'):
            what, it = ('contents page', 'it') if kind == 'contents' else ('title sheets', 'them')
            put(r, 'broken', 'separate files', f'Separate files have no {what}. Choose one PDF under Hand in to get {it}.', 'give')
        elif kind == 'labels':
            tags, named = tags_of(job), labelled(job)
            run = list(tags.values())
            first = label_text(marks, run[0]) if run else ''
            each = list_of(f'{s["title"]} is {label_text(marks, tags[s["id"]])}' for s in named[:8])
            switch(r, marks['labels']['on'] and named, f'{first} to {run[-1]}' if len(named) > 1 else first, f'{each}.', 'not labelled',
                   'No document has been picked to carry a label. Pick them under Numbers.' if marks['labels']['on'] else 'Labels are switched off under Numbers.')
        elif kind == 'order':
            run = [s['item'] for s in used if s['item'] is not None]
            wrong = next(((b, a) for a, b in zip(run, run[1:]) if b < a), None)
            put(r, 'broken' if wrong else 'met', 'out of order' if wrong else 'in order',
                'They asked for {} before {}.'.format(*(job['items'][i]['label'] for i in wrong)) if wrong else 'The documents are in the order they gave.', 'pages')
        elif kind == 'itempages':
            n, label = len(pages_for(job, r['item'])), job['items'][r['item']]['label']
            put(r, 'met' if n <= want else 'broken', plural(n, 'page'), f'{label} is {plural(n, "page")}.' if n <= want else f'{label} is {n} pages and they will take {want}.', 'pages')
        elif kind == 'contents':
            switch(r, marks['contents'], 'page 1', 'A contents page comes first, and its lines are links.', 'none', 'There is no contents page. Switch it on under Numbers.')
        elif kind == 'bookmarks':
            switch(r, marks['bookmarks'], plural(len(used), 'bookmark'), 'Each document has a bookmark.', 'none', 'Bookmarks are switched off.')
        elif kind == 'titles':
            switch(r, marks['titles'], 'added', 'A title sheet comes before each document.', 'none', 'Title sheets are switched off.')
        elif kind == 'header':
            text, on = trim(marks['header']['text']), marks['header']['on']
            odd = [c for c in result.get('lost') or [] if c in text]
            switch(r, on and text and not odd, text, f'"{text}" is printed on every page.', 'cannot print it' if odd else 'fill it in',
                   f'The tool has no typeface for {list_of(odd[:5])}, so this line would print with question marks.' if odd and on else f'Type your {want} under Numbers and it goes on every page.')
        elif kind == 'anonymous':
            hits, unread = result.get('nameHits'), result.get('unread')
            where = '' if not hits else list_of(hits) if isinstance(hits[0], str) else pages_named(hits)
            if hits is None:
                put(r, 'you', 'your name?', 'Type your name under Hand in and every page is searched for it.', 'give')
            elif result.get('nameOwn'):
                put(r, 'broken', 'in your labels', f'Your name is in {result["nameOwn"]}, and on {where}.' if hits else f'Your name is in {result["nameOwn"]}, which goes into the file. Change it and it is gone.', 'marks')
            elif hits:
                put(r, 'broken', f'on {plural(len(hits), "page")}', f'Your name is on {where}.', 'pages')
            elif unread:
                put(r, 'you', 'check scans', f'Your name is not in any text it can read, but {plural(unread, "page is a picture", "pages are pictures")}, so look at those yourself.', 'pages')
            else:
                put(r, 'met', 'not found', 'Your name is not on any page or in the file\'s details.', 'pages')
        elif kind == 'open':
            put(r, 'met', 'no password', 'The finished file opens without a password.', 'give')
        elif kind == 'grey':
            if not result.get('grey'):
                put(r, 'you', 'has colour', 'Some pages still have colour in them. Choose greys under Size.', 'size')
            elif result.get('inColour'):
                put(r, 'you', 'some coloured print', 'Every picture is in greys, but some typed words or drawings are in colour and stay that way. Print it in greys to a new PDF if that matters.', 'size')
            else:
                put(r, 'met', 'no colour', 'Every picture is stored in greys.', 'size')
        elif kind == 'colour':
            lost = ('black and white', 'black and white') if result.get('mono') else ('no colour', 'grey') if job['size']['grey'] else None
            put(r, 'broken' if lost else 'met', lost[0] if lost else 'colour kept', f'Scans are being made {lost[1]}. Switch that off under Size.' if lost else 'Pages scanned in colour stay in colour.', 'size')
        elif kind == 'dpi':
            dpi = result.get('dpi')
            ok = not dpi or dpi >= want * 0.95
            put(r, 'met' if ok else 'broken', f'{dpi} dpi' if dpi else 'no scans', (f'The coarsest scan is {dpi} dpi.' if dpi else 'There are no scans, so print is sharp at any size.') if ok else f'At least one scan is down to {dpi} dpi. Raise it under Size, or scan it again.', 'size')
        elif kind == 'pdfa':
            put(r, 'broken', 'not PDF/A', 'PDF/A is an archive format this tool does not make. Open the finished file in LibreOffice Draw or Acrobat and export it as PDF/A.', 'give')
        elif kind == 'other-format':
            put(r, 'you', 'this makes PDFs', f'They may want {r["quote"]}, and this tool only makes PDFs. Check before you send it.', 'give')
        elif kind == 'name':
            miss, name = result.get('missing') or [], files[0]['name'] if files else ''
            put(r, 'broken' if miss else 'met', 'fill it in' if miss else name, f'Fill in {list_of(m["label"].lower() for m in miss)} under Hand in.' if miss else f'Saved as {name}.', 'give')
        elif kind == 'yours':
            put(r, 'you', 'yours to meet' if want == 'deadline' else 'for you to check', YOURS.get(want, 'Only you can check this.'), '' if want == 'deadline' else 'pages')
    for i, it in enumerate(job['items']):
        mine, where = pages_for(job, i), place_of(job, i, result.get('found') or {})
        n, sources, rule = len(mine), len({p['file'] for p in mine}), {'kind': 'item', 'from': it['from'], 'to': it['to'], 'quote': it['label']}
        if not n:
            put(rule, 'you' if it['optional'] else 'broken', 'none, optional' if it['optional'] else 'missing', f'No {it["label"]}. They said it is optional.' if it['optional'] else f'Nothing here for {it["label"]} yet.', 'pages')
        elif it['max'] and n > it['max'] * it['n']:
            put(rule, 'broken', f'{n} pages, not {it["max"]}', f'{it["label"]} is {n} pages and they will take {it["max"]}.', 'pages')
        elif it['n'] > 1 and sources < it['n']:
            put(rule, 'you', f'{sources} of {it["n"]}?', f'They asked for {it["n"]} and this comes from {plural(sources, "file")}. Check both are in it.', 'pages')
        else:
            put(rule, 'met', where, f'{it["label"]}: {where}.', 'pages')
    return sorted(out, key=lambda c: c['from'])


def near(a, b):
    return abs(a - b) < 3


YOURS = {
    'certified': 'Certified copies need a stamp or signature from whoever certified them. Check it shows on the page.', 'notarised': 'Check the notary\'s stamp shows on the page.', 'signed': 'Check the signature is there before you send it.',
    'translated': 'Check the translation is in the pack next to the original.', 'recent': 'Check the date on the page is recent enough.', 'legible': 'Look through the pages once at full size before you send them.', 'deadline': 'The tool cannot send it for you. Put it in your calendar.',
}


# ---- splitting into several files that each fit --------------------------------------------------

def parts(pages, weights, limit, spare=4000):
    """Cut a layout into runs that each fit, between documents where it can. weights: bytes per page."""
    out, size, i, n = [], 0, 0, len(pages)
    while i < n:
        j, w = i, 0
        while j < n and pages[j]['section'] == pages[i]['section']:
            w += weights[j]
            j += 1
        if out and size + w <= limit:
            out[-1]['to'], size, i = j, size + w, j
            continue
        if w + spare <= limit:
            out.append({'from': i, 'to': j})
            size, i = spare + w, j
            continue
        if not out or size > spare:
            out.append({'from': i, 'to': i})
            size = spare
        while i < j:
            if out[-1]['to'] > out[-1]['from'] and size + weights[i] > limit:
                out.append({'from': i, 'to': i})
                size = spare
            out[-1]['to'], size, i = i + 1, size + weights[i], i + 1
    return out
