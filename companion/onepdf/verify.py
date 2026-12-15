"""Judging a PDF somebody else made against the request. Nothing here knows how the file was put
together, so it goes by what is in it: its size, its pages, the words on them, its bookmarks and its
details. Anything it cannot be sure of is left for a person, and says so.
"""
import re
from datetime import date

from . import ask as asking
from . import plan
from .build import boxed, mul, turn_matrix
from .core import Problem, get, list_of, pages_named, plural, size as say_size, trim
from .files import open_file
from .pack import names, words_on
from .shrink import has_colour

NUMBERED = re.compile(r'(?:page |p\.? ?|- ?)?(\d{1,4})(?: ?(?:of|/) ?\d{1,4})?(?: ?-)?', re.I)
AT_AN_END = re.compile(rf'(?:{NUMBERED.pattern})(?=\s)|.*\s(?:{NUMBERED.pattern})', re.I)
CONTENTS = re.compile(r'^\s*(?:table of contents|list of contents|contents|index)\b.{0,12}$', re.I | re.M)


def verify(name, data, ask_text, fields=None, password=''):
    """(record, checks, remarks) for one finished PDF."""
    rec, doc = open_file('f1', name, data, password)
    asked, checks = asking.read(ask_text), []
    if rec['kind'] not in ('pdf', 'empty'):
        raise Problem('usage', f'{name} is not a PDF, whatever its name says.')

    def put(rule, state, says):
        checks.append({'kind': rule.get('kind', 'item'), 'from': rule['from'], 'quote': rule.get('quote') or rule['label'], 'state': state, 'says': says})
    if rec.get('problem'):
        put(next((r for r in asked['rules'] if r['kind'] == 'open'), {'kind': 'open', 'from': 0, 'quote': 'a PDF that opens'}), 'broken', rec['problem'])
        return rec, checks, ['Nothing else can be checked until it opens.']
    judge = Judge(rec, doc, fields or {})
    for item, answer in zip(asked['items'], judge.find_items(asked['items'])):
        put(item, *answer)
    for r in asked['rules']:
        put(r, *getattr(judge, f'on_{r["kind"].replace("-", "_")}')(r))
    odd = [(word, [i for i, p in enumerate(rec['pages'], 1) if p.get(key)]) for word, key in (('blank', 'blank'), ('lying on its side', 'turn'))]
    remarks = [f'{pages_named(at).capitalize()} {"looks" if len(at) == 1 else "look"} {word}.' for word, at in odd if at]
    return rec, sorted(checks, key=lambda c: c['from']), remarks + rec['notes']


def yes(ok, good, bad):
    return ('met', good) if ok else ('broken', bad)


def unread(facts):
    """A page that shows something, none of it in words that can be read: a scan or a photo."""
    return not facts['words'].strip() and not facts['blank']


class Judge:
    """One method for each kind of rule, each giving (state, what to say)."""

    def __init__(self, rec, doc, fields):
        self.rec, self.doc, self.pages, self.fields = rec, doc, rec['pages'], fields
        self.scans = [i for i, p in enumerate(self.pages, 1) if unread(p)]

    def on_single(self, r):
        return 'met', 'It is one PDF.'

    def on_separate(self, r):
        return 'you', 'This is one file. They asked for a separate one for each document.'

    def on_titles(self, r):
        return 'you', 'Look for a title sheet before each document.'

    def on_order(self, r):
        return ('met', 'The documents seem to run in the order they gave.') if self.ordered else ('you', 'Check the documents run in the order they gave.')

    def on_itempages(self, r):
        return 'you', f'Count the pages of that document yourself: {r["value"]} at most.'

    def on_other_format(self, r):
        return 'you', f'They may want {r["quote"]}, and this is a PDF.'

    def on_yours(self, r):
        return 'you', plan.YOURS[r['value']]

    def on_open(self, r):
        return yes(not self.doc.locked, 'It opens without a password.', 'It needs a password to open.')

    def on_size(self, r):
        n, most = self.rec['size'], r['value']
        return yes(n <= most, f'It is {say_size(n)}. The limit is {say_size(most)}.', f'It is {say_size(n)}, which is {say_size(n - most)} over their limit.')

    def on_pages(self, r):
        n, most = len(self.pages), r['value']
        return yes(n <= most, f'{plural(n, "page")}. The most they will take is {most}.', f'{n} pages, which is {n - most} too many.')

    def on_paper(self, r):
        a, b = plan.PAPER[r['value']]
        odd = [i for i, p in enumerate(self.pages, 1) if not any(plan.near(p['w'], w) and plan.near(p['h'], h) for w, h in ((a, b), (b, a)))]
        return yes(not odd, f'Every page is {r["value"]}.', f'{pages_named(odd).capitalize()} {"is" if len(odd) == 1 else "are"} another size.')

    def on_numbers(self, r):
        (first, where), n, want = self.printed_numbers(), len(self.pages), r['corner'].replace('-', ' ')
        if not r['value']:
            return yes(first is None, 'No page numbers were found.', f'The pages are numbered from {first}, and they asked for no numbers.')
        if first is None:
            return ('you', f'{plural(len(self.scans), "page is a scan", "pages are scans")}, so numbers there cannot be read. Look for yourself.') if self.scans else ('broken', 'No run of page numbers was found on the pages.')
        if want and not want.startswith(where):
            return 'broken', f'The numbers are at the {where}. They asked for the {want}.'
        blind = f' The numbers on {plural(len(self.scans), "scanned page")} could not be read.' if self.scans else ''
        return 'met', f'Numbered {first} to {first + n - 1}{f", {where}" if where else ""}.{blind}'

    def printed_numbers(self):
        """(first number, where) when the pages that can be read carry a run of numbers, else (None, '')."""
        runs, readable = {}, len(self.pages) - len(self.scans)
        for i, facts in enumerate(self.pages):
            for line in map(trim, facts['words'].split('\n')):
                m = NUMBERED.fullmatch(line)
                if not m and readable > 2:                  # "Case 12   Page 3": only believable as part of a longer run
                    m = AT_AN_END.fullmatch(line) or AT_AN_END.match(line)
                if m:
                    runs.setdefault(int(next(filter(None, m.groups()))) - i, set()).add(i)
        best = max(runs, key=lambda k: len(runs[k]), default=None)
        where = self.spot(min(runs[best]), best) if best is not None and len(runs[best]) >= 0.9 * readable else None
        return (None, '') if where is None else (best, where)

    def spot(self, i, first):
        """Where in the margins a page number is printed, as the page is read: "bottom right", or only "top"
        when it shares a line. None when that number is only in the body of the page, '' when it cannot be told."""
        pg, found = self.doc.pages[i], []
        t = turn_matrix(pg['box'], pg['rotate'])

        def visit(part, cm, tm, *_):
            if any(tm[4:]) and re.search(rf'(?<!\d){first + i}(?!\d)', part):
                found.append((*mul(mul(tm, cm), t)[4:], trim(part)))
        pg['obj'].extract_text(visitor_text=visit)
        w, h = boxed(t, pg['box'])[2:]
        margins = [f for f in found if not h * 0.1 < f[1] < h * 0.9]
        if not margins:
            return None if found else ''
        x, y, text = margins[-1]
        across = 'left' if x < w * 0.3 else 'right' if x > w * 0.7 else 'centre'
        return f'{"top" if y > h / 2 else "bottom"}{f" {across}" if NUMBERED.fullmatch(text) else ""}'

    def on_header(self, r):
        text = self.fields.get('id') or r.get('given', '')
        if not text:
            return 'you', f'Give your {r["value"]} with --set id=... and every page is searched for it.'
        without = [i for i, p in enumerate(self.pages, 1) if text.lower() not in p['words'].lower()]
        if without and set(without) <= set(self.scans):
            return 'you', f'{pages_named(without).capitalize()} cannot be read, so look for "{text}" there yourself.'
        return yes(not without, f'"{text}" is on every page.', f'"{text}" is not on {pages_named(without)}.')

    def on_anonymous(self, r):
        typed, about = plan.full_name(self.fields), get(self.doc.reader.trailer, '/Info', {})
        if not typed:
            return 'you', 'Give the name with --set surname=... --set firstname=... and every page is searched for it.'
        last, whole = names(self.fields.get('surname', typed)), names(typed)
        hits = [i for i, p in enumerate(self.pages, 1) if whole(words_on(p))]
        places = [f'on {pages_named(hits)}'] if hits else []
        places += [f'in the file\'s {k[1:].lower()}' for k in ('/Title', '/Author', '/Subject') if last(str(get(about, k, '')))]
        places += ['in the file name'] if last(plan.CAMEL.sub(r'\1 \2', self.rec['name'])) else []
        if places:
            return 'broken', f'The name is {list_of(places)}.'
        return ('you', f'The name is not in any text it can read, but {plural(len(self.scans), "page is a picture", "pages are pictures")}, so look at those yourself.') if self.scans else ('met', 'The name is not on any page or in the file\'s details.')

    def on_bookmarks(self, r):
        return yes(self.doc.outline(), f'It has {plural(len(self.doc.outline()), "bookmark")}.', 'It has no bookmarks.')

    def on_contents(self, r):
        at = next((i for i, p in enumerate(self.pages[:4], 1) if CONTENTS.search(p['words'])), 0)
        return ('you', 'The first pages are scans, so look for a contents page yourself.') if all(map(unread, self.pages[:4])) else yes(at, f'The contents are on page {at}.', 'No contents page was found near the front.')

    def on_labels(self, r):
        first = r['quote'] if asking.TAG.match(r['quote'] + ' x') else f'{r["value"]["word"]} {r["value"]["kind"]}'
        at = next((i for i, p in enumerate(self.pages, 1) if re.search(rf'\b{first}\b', p['words'], re.I)), 0)
        return ('met', f'{first} is on page {at}.') if at else ('you', f'"{first}" was not found in any words it can read. Look for yourself.')

    def on_name(self, r):
        name, want = self.rec['name'], plan.file_name(r['value'], self.fields, date.today().isoformat())
        if not want['missing']:
            return yes(name.lower() == want['name'].lower(), f'It is called {name}.', f'It is called {name}. They asked for {want["name"]}.')
        shape = ''.join('.+' if 'field' in p else re.escape(p['text']) for p in plan.name_parts(r['value']))
        return yes(re.fullmatch(shape + r'\.pdf', name, re.I), f'{name} has the right shape.', f'It is called {name}. They asked for the pattern {r["value"]}.pdf.')

    def coloured(self):
        """Pages showing a picture with real colour in it."""
        return [i for i, look in enumerate(self.doc.looks, 1) if any(im and has_colour(im) for im in (self.doc.picture(p).open() for p in look['images']))]

    def on_grey(self, r):
        pages = self.coloured()
        return yes(not pages, 'No picture in it has any colour.', f'There is colour in the pictures on {pages_named(pages)}.')

    def on_colour(self, r):
        return ('met', 'It has pictures in colour.') if self.coloured() else ('you', 'None of its pictures are in colour. Check the originals were not either.')

    def on_dpi(self, r):
        low = min((p['dpi'] for p in self.pages if p.get('dpi')), default=0)
        return yes(not low or low >= r['value'] * 0.95, f'The coarsest scan is {low} dpi.' if low else 'There are no scans, so print is sharp at any size.', f'At least one scan is only {low} dpi.')

    def on_pdfa(self, r):
        about = get(self.doc.root, '/Metadata')
        return ('you', 'It says it is PDF/A. Only a validator can prove it.') if about is not None and b'pdfaid' in about.get_data() else ('broken', 'Nothing in the file says it is PDF/A.')

    def find_items(self, items):
        """An answer for each thing they asked for, going by bookmarks and the words on pages."""
        out, last = [], -1
        for it in items:
            ranked = [(asking.score(it['label'], {'name': o['title'], 'text': ''}) + 1, -o['page']) for o in self.doc.outline()]
            ranked += [(asking.score(it['label'], {'name': '', 'text': p['words']}), -i) for i, p in enumerate(self.pages)]
            top, at = max(ranked, default=(0, 0))
            if top < 3:
                out.append(('you', f'No page reads like {it["label"]}.{" Some pages are scans, which have no words to go by." if self.scans else ""} Look for it yourself.'))
            elif -at < last:
                out.append(('you', f'{it["label"]}: seems to start on page {1 - at}, which is out of the order they gave.'))
            else:
                last = -at
                out.append(('met', f'{it["label"]}: seems to start on page {1 - at}.'))
        self.ordered = all(state == 'met' for state, _ in out)
        return out
