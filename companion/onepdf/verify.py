"""Judging a PDF somebody else made against the request. Nothing here knows how the file was put
together, so it goes by what is in it: its size, its pages, the words on them, its bookmarks and its
details. Anything it cannot be sure of is left for a person, and says so.
"""
import re
from datetime import date

from . import ask as asking
from . import plan
from .build import boxed, mul, turn_matrix
from .core import Problem, get, list_of, plural, size as say_size, trim
from .files import open_file
from .pack import names_in
from .shrink import has_colour

NUMBERED = re.compile(r'(?:page |p\.? ?|- ?)?(\d{1,4})(?: ?(?:of|/) ?\d{1,4})?(?: ?-)?', re.I)
AT_AN_END = re.compile(rf'(?:{NUMBERED.pattern})(?=\s)|.*\s(?:{NUMBERED.pattern})', re.I)


def verify(name, data, ask_text, fields=None, password=''):
    """(record, checks, remarks) for one finished PDF."""
    rec, doc = open_file('f1', name, data, password)
    asked, fields, remarks = asking.read(ask_text), fields or {}, []
    if rec['kind'] not in ('pdf', 'empty'):
        raise Problem('usage', f'{name} is not a PDF, whatever its name says.')
    pages, checks = rec['pages'], []

    def put(rule, state, says):
        checks.append({'kind': rule['kind'], 'from': rule['from'], 'quote': rule.get('quote') or rule['label'], 'state': state, 'says': says})
    if rec.get('problem'):
        locked = next((r for r in asked['rules'] if r['kind'] == 'open'), {'kind': 'open', 'from': 0, 'quote': 'a PDF that opens'})
        put(locked, 'broken', rec['problem'])
        return rec, checks, ['Nothing else can be checked until it opens.']
    for r in asked['rules']:
        put(r, *RULES[r['kind']](r, rec, doc, fields))
    for item, (state, says) in zip(asked['items'], find_items(asked['items'], rec, doc)):
        put({**item, 'kind': 'item'}, state, says)
    for word, key in (('blank', 'blank'), ('lying on its side', 'turn')):
        odd = [i for i, p in enumerate(pages, 1) if p.get(key)]
        if odd:
            remarks.append(f'{pages_named(odd)} {"looks" if len(odd) == 1 else "look"} {word}.')
    return rec, sorted(checks, key=lambda c: c['from']), remarks + rec['notes']


# ---- one function for each kind of rule, each giving (state, what to say) ------------------------

def yes(ok, good, bad):
    return ('met', good) if ok else ('broken', bad)


def pages_named(numbers, most=12):
    """"Page 3" or "Pages 2, 3 and 7"."""
    return f'{"Page" if len(numbers) == 1 else "Pages"} {list_of(map(str, numbers[:most]))}{" and others" if len(numbers) > most else ""}'


def unread(facts):
    """A page that shows something, none of it in words that can be read: a scan or a photo."""
    return not facts['words'].strip() and not facts['blank']


def check_size(r, rec, doc, fields):
    n, most = rec['size'], r['value']
    return yes(n <= most, f'It is {say_size(n)}. The limit is {say_size(most)}.', f'It is {say_size(n)}, which is {say_size(n - most)} over their limit.')


def check_pages(r, rec, doc, fields):
    n, most = len(rec['pages']), r['value']
    return yes(n <= most, f'{plural(n, "page")}. The most they will take is {most}.', f'{n} pages is {n - most} too many.')


def check_paper(r, rec, doc, fields):
    a, b = plan.PAPER[r['value']]
    odd = [i for i, p in enumerate(rec['pages'], 1) if not any(abs(p['w'] - w) < 3 and abs(p['h'] - h) < 3 for w, h in ((a, b), (b, a)))]
    return yes(not odd, f'Every page is {r["value"]}.', f'{pages_named(odd)} {"is" if len(odd) == 1 else "are"} another size.')


def printed_numbers(rec, doc):
    """(first number, where) when the pages that can be read carry a run of numbers, else (None, '')."""
    runs, readable = {}, sum(1 for p in rec['pages'] if not unread(p))
    for i, (facts, pg) in enumerate(zip(rec['pages'], doc.pages)):
        for line in facts['words'].split('\n'):
            line = trim(line)
            m = NUMBERED.fullmatch(line)
            if not m and readable > 2:                      # "Case 12   Page 3": only believable as part of a longer run
                m = AT_AN_END.fullmatch(line) or AT_AN_END.match(line)
            if m:
                runs.setdefault(int(next(filter(None, m.groups()))) - i, set()).add(i)
    best = max(runs, key=lambda k: len(runs[k]), default=None)
    if best is None or len(runs[best]) < 0.9 * readable:
        return None, ''
    i = min(runs[best])
    where = spot(doc.pages[i], best + i)
    return (None, '') if where is None else (best, where)


def spot(pg, n):
    """Where in the margins a page number is printed, as the page is read: "bottom right", or only "top"
    when it shares a line. None when that number is only in the body of the page, '' when it cannot be told."""
    found, t = [], turn_matrix(pg['box'], pg['rotate'])

    def visit(part, cm, tm, font, size):
        if any(tm[4:]) and re.search(rf'(?<!\d){n}(?!\d)', part):
            found.append((*mul(mul(tm, cm), t)[4:], trim(part)))
    pg['obj'].extract_text(visitor_text=visit)
    w, h = boxed(t, pg['box'])[2:]
    margins = [f for f in found if not h * 0.1 < f[1] < h * 0.9]
    if not margins:
        return None if found else ''
    x, y, text = margins[-1]
    across = 'left' if x < w * 0.3 else 'right' if x > w * 0.7 else 'centre'
    return f'{"top" if y > h / 2 else "bottom"}{f" {across}" if NUMBERED.fullmatch(text) else ""}'


def check_numbers(r, rec, doc, fields):
    (first, where), scans = printed_numbers(rec, doc), sum(map(unread, rec['pages']))
    n, want = len(rec['pages']), r['corner'].replace('-', ' ')
    if not r['value']:
        return yes(first is None, 'No page numbers were found.', f'The pages are numbered from {first}, and they asked for no numbers.')
    if first is None:
        return ('you', f'{plural(scans, "page is a scan", "pages are scans")}, so numbers there cannot be read. Look for yourself.') if scans else ('broken', 'No run of page numbers was found on the pages.')
    if want and not want.startswith(where):
        return 'broken', f'The numbers are at the {where}. They asked for the {want}.'
    blind = f' The numbers on {plural(scans, "scanned page")} could not be read.' if scans else ''
    return 'met', f'Numbered {first} to {first + n - 1}{f", {where}" if where else ""}.{blind}'


def check_header(r, rec, doc, fields):
    text = fields.get('id', '')
    if not text:
        return 'you', f'Give your {r["value"]} with --set id=... and every page is searched for it.'
    without = [i for i, p in enumerate(rec['pages'], 1) if text.lower() not in p['words'].lower()]
    scans = [i for i in without if unread(rec['pages'][i - 1])]
    if without and without == scans:
        return 'you', f'{pages_named(scans)} cannot be read, so look for "{text}" there yourself.'
    return yes(not without, f'"{text}" is on every page.', f'"{text}" is not on {pages_named(without).lower()}.')


def check_anonymous(r, rec, doc, fields):
    typed = ' '.join(v for v in (fields.get('firstname'), fields.get('surname')) if v)
    if not typed:
        return 'you', 'Give the name with --set surname=... --set firstname=... and every page is searched for it.'
    hits = names_in([p['words'] for p in rec['pages']], typed)
    about = get(doc.reader.trailer, '/Info', {})
    details = [k[1:].lower() for k in ('/Title', '/Author', '/Subject') if names_in([str(get(about, k, ''))], fields.get('surname', typed))]
    if hits or details or names_in([rec['name']], fields.get('surname', typed)):
        places = [f'on {pages_named([i + 1 for i in hits]).lower()}'] * bool(hits) + [f'in the file\'s details ({", ".join(details)})'] * bool(details) + ['in the file name'] * bool(names_in([rec['name']], fields.get('surname', typed)))
        return 'broken', f'The name is {list_of(places)}.'
    scans = sum(map(unread, rec['pages']))
    return ('you', f'The name is not in any text it can read, but {plural(scans, "page is a picture", "pages are pictures")}, so look at those yourself.') if scans else ('met', 'The name is not on any page or in the file\'s details.')


def check_bookmarks(r, rec, doc, fields):
    n = len(doc.outline())
    return yes(n, f'It has {plural(n, "bookmark")}.', 'It has no bookmarks.')


def check_contents(r, rec, doc, fields):
    at = next((i for i, p in enumerate(rec['pages'][:4], 1) if re.search(r'^\s*(?:table of contents|list of contents|contents|index)\b.{0,12}$', p['words'], re.I | re.M)), 0)
    return yes(at, f'The contents are on page {at}.', 'No contents page was found near the front.') if not all(map(unread, rec['pages'][:4])) else ('you', 'The first pages are scans, so look for a contents page yourself.')


def check_name(r, rec, doc, fields):
    want = plan.file_name(r['value'], fields, date.today().isoformat())
    if not want['missing']:
        return yes(rec['name'].lower() == want['name'].lower(), f'It is called {rec["name"]}.', f'It is called {rec["name"]}. They asked for {want["name"]}.')
    shape = ''.join('.+' if 'field' in p else re.escape(p['text']) for p in plan.name_parts(r['value']))
    return yes(re.fullmatch(shape + r'\.pdf', rec['name'], re.I), f'{rec["name"]} has the right shape.', f'It is called {rec["name"]}. They asked for the pattern {r["value"]}.pdf.')


def coloured(doc):
    """Pages showing a picture with real colour in it, counted from 1."""
    out = []
    for i, look in enumerate(doc.looks, 1):
        if any(im and has_colour(im) for im in (doc.picture(p).open() for p in look['images'])):
            out.append(i)
    return out


def check_grey(r, rec, doc, fields):
    pages = coloured(doc)
    return yes(not pages, 'No picture in it has any colour.', f'There is colour in the pictures on {pages_named(pages).lower()}.')


def check_colour(r, rec, doc, fields):
    return ('met', 'It has pictures in colour.') if coloured(doc) else ('you', 'None of its pictures are in colour. Check the originals were not either.')


def check_dpi(r, rec, doc, fields):
    low = min((p['dpi'] for p in rec['pages'] if p.get('dpi')), default=0)
    return yes(not low or low >= r['value'] * 0.95, f'The coarsest scan is {low} dpi.' if low else 'There are no scans, so print is sharp at any size.', f'At least one scan is only {low} dpi.')


def check_pdfa(r, rec, doc, fields):
    about = get(doc.root, '/Metadata')
    return ('you', 'It says it is PDF/A. Only a validator can prove it.') if about is not None and b'pdfaid' in about.get_data() else ('broken', 'Nothing in the file says it is PDF/A.')


RULES = {
    'single': lambda *_: ('met', 'It is one PDF.'), 'separate': lambda *_: ('you', 'This is one file. They asked for a separate one for each document.'), 'size': check_size, 'pages': check_pages, 'paper': check_paper, 'numbers': check_numbers,
    'contents': check_contents, 'bookmarks': check_bookmarks, 'titles': lambda *_: ('you', 'Look for a title sheet before each document.'), 'header': check_header, 'anonymous': check_anonymous,
    'open': lambda r, rec, doc, fields: yes(not doc.locked, 'It opens without a password.', 'It needs a password to open.'), 'grey': check_grey, 'colour': check_colour, 'dpi': check_dpi, 'pdfa': check_pdfa,
    'other-format': lambda r, *_: ('you', f'They may want {r["quote"]}, and this is a PDF.'), 'name': check_name, 'yours': lambda r, *_: ('you', plan.YOURS[r['value']]),
}


# ---- are the documents in it? --------------------------------------------------------------------

def find_items(items, rec, doc):
    """(state, what to say) for each thing they asked for, going by bookmarks and the words on pages."""
    starts, marks = [], [(o['title'], o['page']) for o in doc.outline()]
    for it in items:
        ranked = [(asking.score(it['label'], {'name': title, 'text': ''}) + 1, page) for title, page in marks]
        ranked += [(asking.score(it['label'], {'name': '', 'text': p['words']}), i) for i, p in enumerate(rec['pages'])]
        top, page = max(ranked, key=lambda x: (x[0], -x[1]), default=(0, 0))
        starts.append(page if top >= 3 else None)
    out, last, scans = [], -1, any(map(unread, rec['pages']))
    for it, at in zip(items, starts):
        if at is None:
            out.append(('you', f'No page reads like {it["label"]}.{" Some pages are scans, which have no words to go by." if scans else ""} Look for it yourself.'))
        elif at < last:
            out.append(('you', f'{it["label"]}: seems to start on page {at + 1}, which is out of the order they gave.'))
        else:
            out.append(('met', f'{it["label"]}: seems to start on page {at + 1}.'))
            last = at
    return out
