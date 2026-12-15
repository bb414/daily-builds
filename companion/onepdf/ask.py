"""Reading the request itself: "a single PDF, no larger than 2 MB, in this order...".

Every rule keeps the place it was found (from, to), so a report can quote their own words. This file
follows src/model/07-ask.js function by function; tests hold the two together.
"""
import re

from .core import half_up, js, trim, units, whole

NUMBER = {'one': 1, 'two': 2, 'three': 3, 'four': 4, 'five': 5, 'six': 6, 'seven': 7, 'eight': 8, 'nine': 9, 'ten': 10, 'twelve': 12,
          'fifteen': 15, 'twenty': 20, 'thirty': 30, 'fifty': 50, 'a': 1, 'an': 1, 'both': 2}
NUM = r'(\d{1,4}|one|two|three|four|five|six|seven|eight|nine|ten|twelve|fifteen|twenty|thirty|fifty)'


def to_number(s):
    return int(s) if s[0] in '0123456789' else NUMBER.get(s)


# Kinds of document people get asked for, with the words that give each away.
TYPES = {kind: js(f'(?:^|[^a-z])({words})(?=$|[^a-z])') for kind, words in (
    ('passport', 'passport'),
    ('id', r'photo id|proof of identity|identity card|id card|driving licen[cs]e|student card|\bid\b'),
    ('transcript', 'transcripts?|academic record|record of marks|module marks|grade report'),
    ('certificate', 'degree certificate|certificates?|diploma|award letter'),
    ('cv', r'\bcv\b|curriculum vitae|\bresume\b|\brésumé\b'),
    ('statement', r'personal statement|statement of purpose|motivation(?: letter| statement)?|supporting statement|\bsop\b'),
    ('cover-letter', 'cover(?:ing)? letter'),
    ('reference', 'references?|referees?|recommendations?|testimonials?'),
    ('english', 'ielts|toefl|english (?:language|test|certificate|qualification|proficiency)[a-z ]*|language certificate|duolingo'),
    ('proposal', 'research proposal|proposal'),
    ('bank', 'bank statements?'),
    ('payslip', 'pay ?slips?|wage slips?'),
    ('address', 'proof of address|utility bill|council tax(?: bill)?'),
    ('tenancy', 'tenancy agreement|rental agreement|lease'),
    ('invoice', 'invoices?'),
    ('receipt', 'receipts?|till roll'),
    ('cover-sheet', 'cover ?sheet|submission form|front sheet'),
    ('form', r'application form|claim form|consent form|expenses? form|registration form|order form|\bform\b'),
    ('report', 'report|essay|dissertation|assignment|coursework'),
    ('appendix', 'appendix|appendices|annex(?:es)?'),
    ('insurance', 'insurance(?: certificate| policy| document)?|public liability'),
    ('photo', 'photographs?|photos?|headshot'),
    ('offer', 'offer letter|letter of offer|employment contract'),
    ('quote', 'quotations?|quotes?|estimates?'),
    ('portfolio', 'portfolio|work samples?|writing samples?'),
    ('visa', 'visa|share code|residence permit'),
    ('minutes', 'minutes|agenda'),
    ('accounts', 'accounts|balance sheet|budget'),
    ('risk', 'risk assessment|method statement'),
)}


def types_in(text):
    """Kind -> length of the longest phrase that matched."""
    out = {}
    for kind, pattern in TYPES.items():
        for m in pattern.finditer(text):
            out[kind] = max(out.get(kind, 0), len(m[1]))
    if 'english' in out or 'insurance' in out:              # "English language certificate"
        out.pop('certificate', None)
    if 'id' in out or 'passport' in out:
        out.pop('photo', None)
    return out


PLAIN = {**{ord(c): c.lower() for c in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'}, **dict.fromkeys(map(ord, '‘’ʼ'), "'"), **dict.fromkeys(map(ord, '“”'), '"'),
         **dict.fromkeys(range(0x2010, 0x2016), '-'), 0xa0: ' ', 0x9: ' ', 0xd: ' '}


def plain(text):
    """Same length as the original, so positions still point at the right words."""
    return text.translate(PLAIN)


MOST = (r'no (?:larger|bigger|more|longer|greater) than|not (?:be )?(?:larger|bigger|more|longer|greater) than|(?:must|should|can|may|do) ?not (?:exceed|be (?:larger|bigger|more|longer|greater) than|be over|go over)'
        r'|cannot (?:exceed|be (?:larger|bigger|more|longer) than|be over)|not exceed(?:ing)?|(?:a |the )?max(?:imum)?\.?(?: file)?(?: size| length)?(?: of| is|:)?|up to|under|below|less than|fewer than|smaller than'
        r'|within|(?:file )?(?:size )?limit(?:ed)?(?: of| is| to|:)?|at most|(?:file )?size:?')
AFTER = 'or (?:less|smaller|under|fewer)|max(?:imum)?|limit|at most|or below'
SIZE = js(rf'(?:({MOST}|at least|minimum(?: of)?|more than|over) )?(?:a )?(\d{{1,3}}(?:,\d{{3}})+|\d+(?:[.,]\d+)?) ?-?(mb|mib|megabytes?|megs?|kb|kib|kilobytes?|gb|gigabytes?)\b(?:[ ,(]{{1,2}}({AFTER}))?')
PAGES = js(rf'(?:({MOST}|at least|minimum(?: of)?|exactly) )?(?:a )?(?:total of )?{NUM}(?: \(\d+\))?[ -](?:single[- ]sided |a4 |printed )?(pages?|sides?|pp)\b(?: of a4)?(?: in (?:total|length))?(?:[ ,(]{{1,2}}({AFTER}))?')
AT_LEAST = js('^(?:at least|min)')


def sentence(t, at):
    """The sentence around a position: from the last full stop, semicolon or new line to the next."""
    ends, space = '.!?', js(r'\s')
    a = b = at
    while a > 0 and not (t[a - 1] in '\n;' or (t[a - 1] in ends and space.match(t[a:a + 1] or ' '))):
        a -= 1
    while b < len(t) and not (t[b] in '\n;' or (t[b] in ends and (b + 1 >= len(t) or space.match(t[b + 1])))):
        b += 1
    return a, b, t[a:b]


def read(text):
    text = units(text)
    t, rules, items = plain(text), [], []

    def add(kind, start, end, value, **extra):
        while start < end and js(r'[\s,(:]').match(text[start]):
            start += 1
        while end > start and js(r'[\s,(:;]').match(text[end - 1]):
            end -= 1
        rules.append({'kind': kind, 'value': whole(value) if isinstance(value, str) else value, 'from': start, 'to': end, 'quote': whole(text[start:end]), **extra})

    def first(pattern, then):
        m = js(pattern).search(t)
        if m:
            then(m)

    def simple(kind, pattern, value=True):
        first(pattern, lambda m: add(kind, m.start(), m.end(), value))

    def has(kind):
        return any(r['kind'] == kind for r in rules)

    def before(m, n, pattern):
        return js(pattern).search(t[max(0, m.start() - n):m.start()])

    def around(m, pattern):
        return js(pattern).search(sentence(t, m.start())[2])

    find_items(text, t, items)

    # One file or several
    single = js(r'\b(?:(?:as |into |in |to |be )?(?:a |one |1 )?(?:single|combined|merged)(?: combined| merged)? (?:pdf|file|document|attachment|upload)(?: file| document)?|(?:as|into|in|to) (?:one|1) (?:pdf|file|document|attachment)(?: file| document)?|one pdf(?: file| document)?|(?:merge|combine)d? (?:them |everything |all [a-z ]{0,24})?(?:into|in|as|to) (?:a single|one)(?: pdf| file| document)*)\b').search(t)
    apart = None
    if single and not js(r'^ (?:each|per|for (?:each|every))\b').match(t[single.end():]):       # "one PDF per document" is several
        start, end, _ = sentence(t, single.start())
        if js(r"\b(?:do not|don't|not|never|cannot|rather than|instead of)\b[^.,;]{0,40}$").search(t[start:single.start()]):
            apart = (start, end)
        else:
            add('single', single.start(), single.end(), True)

    def separate(m):
        if not before(m, 40, r"\b(?:not|don't|no|rather than|instead of)\b[^.]{0,24}$"):
            add('separate', m.start(), m.end(), True)
    first(r'\b(?:(?:as |in )?(?:separate|individual) (?:pdfs?|files?|documents?|attachments?|uploads?)|(?:one|a) (?:pdf|file|document) (?:per|for each) [a-z]+|each (?:document|file|item) (?:separately|as a separate (?:pdf|file|document)|in its own (?:pdf|file)))\b', separate)

    if apart and not has('separate'):                       # "do not combine them" asks for separate files too
        add('separate', *apart, True)

    # File size. "Each" or "per file" limits one file; "in total" limits everything together.
    for m in SIZE.finditer(t):
        lead = m[1] or ''
        if AT_LEAST.match(lead):
            continue
        if (lead.startswith(('more', 'over')) and not before(m, 50, r"\b(?:not|n't|won't|can't|cannot|nothing|reject(?:s|ed)?|never|don't|unable)\b[^.]{0,40}$")
                and not js(r"[^.]{0,40}\b(?:reject|refus|(?:not|never|can't|won't|cannot) (?:be )?(?:accept|allow|permit|process|open|upload|go through)|returned|bounce|fail|too (?:big|large))").match(t[m.end():])):
            continue
        unit = {'k': 1e3, 'g': 1e9}.get(m[3][0], 1e6)
        value = half_up(float(m[2].replace(',', '') if js(r',\d{3}$').search(m[2]) else m[2].replace(',', '.', 1)) * unit)     # "1,024 KB" and "1,5 MB"
        if not (m[1] or m[4]) and not around(m, r'\b(?:size|limit|max|maximum|exceed|larger|bigger|less than|under|attachments?|upload)\b'):
            continue
        if value < 1e4 or value > 5e9:
            continue
        total = (js(r'\W{0,3}(?:in total|total|altogether|combined|overall|per email|for everything)\b').match(t[m.end():m.end() + 30])
                 or (around(m, r'\b(?:in total|total|combined size|altogether|per email|overall)\b') and not around(m, r'\b(?:each|per file|per document)\b')))
        add('size', m.start(), m.end(), value, per='total' if total else 'file')

    # Page limits for the whole file (limits on one item were read with the item)
    for m in PAGES.finditer(t):
        if any(i['from'] <= m.start() < i['to'] for i in items) or AT_LEAST.match(m[1] or '') or not (m[1] or m[4]):
            continue
        about, most = types_in(f' {sentence(t, m.start())[2]} '), to_number(m[2])
        named = [k for k, i in enumerate(items) if about.keys() & types_in(f' {plain(i["label"])} ').keys()]
        if len(named) != 1 or around(m, r'\b(?:in total|altogether|overall|whole|entire|combined|single|one pdf|one file|one document)\b'):
            add('pages', m.start(), m.end(), most, per='file' if js(r' ?\(?(?:each|per (?:file|document|pdf))\b').match(t[m.end():m.end() + 24]) else 'total')
        else:                                               # "Your CV should be two pages at most", in a sentence of its own
            items[named[0]]['max'] = most
            add('itempages', m.start(), m.end(), most, item=named[0])

    def paper(m):
        if not before(m, 14, '(?:sides?|pages?) of $') or not has('pages'):
            add('paper', m.start(), m.end(), 'A4')
    first(r'\b(?:(?:in |on |to |all )?a4(?:[- ]sized?)?(?: pages?| paper| format| portrait)?)\b', paper)
    if not has('paper'):
        simple('paper', r'\b(?:us letter|letter[- ]sized?|8\.5 ?(?:x|by) ?11)\b', 'Letter')

    # Page numbers, and where they said to put them
    def numbers(m):
        top = around(m, r'\btop\b')
        across = next((name for name, word in (('right', r'\bright\b'), ('left', r'\bleft\b'), ('centre', r'\bcent(?:re|er)\b')) if around(m, word)), '')
        off = before(m, 24, r"\b(?:do not|don't|no|without) (?:add |include |use )?$") or js(r'\bnot\b').search(m[0])
        corner = f'{"top" if top else "bottom"}-{across or "centre"}' if across or top else ''
        style = 'page-of' if around(m, r'\bpage (?:x|1) of (?:y|\d+)\b') else 'of' if around(m, r'\bx of y\b|\b1 of \d+\b') else ''
        add('numbers', m.start(), m.end(), not off, corner=corner, style=style)
    first(r'\b(?:page numbers?|(?:pages? (?:(?:must|should|to|need to|are to|will) )?(?:not )?(?:be )?(?:clearly |consecutively |sequentially )?)?(?:numbered|paginated)(?: consecutively| sequentially)?(?: pages?)?|number (?:all |the |each |every |your )*pages?|pagination)\b', numbers)

    simple('contents', r'\b(?:(?:an? |the )?(?:contents page|table of contents|list of contents|contents list|index page|index of (?:the )?documents|index))\b')
    simple('bookmarks', r'\bbookmark(?:s|ed)?\b')
    simple('titles', r'\b(?:divider|separator|section title|title sheet)(?: pages?| sheets?)?s?\b')
    if len(items) > 1:
        simple('order', r'\bin (?:this|that|the following|the given|the same) order\b')

    # "Label each appendix A, B, C", "exhibits must be marked"
    def labels(m):
        stem = (m[1] or m[2])[:3]
        word = {'app': 'Appendix', 'exh': 'Exhibit', 'ann': 'Annex', 'enc': 'Enclosure', 'tab': 'Tab', 'sch': 'Schedule'}[stem]
        add('labels', m.start(), m.end(), {'word': word, 'kind': 'A' if around(m, r'\b(?:a, b|letters?|lettered)\b') or stem in ('app', 'ann') else '1'})
    things = 'appendix|appendices|exhibits?|annex(?:es)?|enclosures?|tabs?|schedules?'
    first(rf'\b(?:label|mark|number|letter)(?:led|ed)? (?:up )?(?:each |every |all |any |your |the |of )*({things})\b|\b({things}),?(?: which| that)? (?:must|should|need to|needs to|to|are to) (?:all |each )?be (?:clearly )?(?:label|mark|number|letter)(?:led|ed)\b', labels)
    tag = next((i for i in items if i.get('mark')), None)   # "Appendix A: the letter" asks for a label without the word
    if tag and not has('labels'):
        m = TAG.match(text[tag['from']:])
        add('labels', tag['from'], tag['from'] + len(m[1]) + len(m[2]) + 1, {'word': m[1].capitalize(), 'kind': '1' if tag['mark'].isdigit() else 'A'})

    # A number or name to print on every page, and names that must not appear
    def header(m):
        add('header', m.start(), m.end(), m[1])
    first(r'\b(?:your |the )?((?:candidate|student|exam|examination|registration|application|applicant|case|claim|reference|membership|order) (?:number|no\.?|id|reference)|student id|candidate id)\b[^.\n]{0,40}\b(?:on|at the top of|in the header of|to) (?:each|every|all)(?: of the)?(?: single)? pages?\b', header)
    if not has('header'):
        first(r'\b(?:each|every|all) pages? (?:must|should|needs? to|to)? ?(?:show|carry|include|have|bear|be (?:marked|labelled) with)s? (?:your |the )?((?:candidate|student|exam|registration|application|case|claim|reference) (?:number|no\.?|id)|student id)\b', header)
    # "... your candidate number (Z0418)": they have already said what it is
    asked = next((r for r in rules if r['kind'] == 'header'), None)
    given = asked and js(rf'{asked["value"]}\)?(?: is|:)? ?\(?([a-z]{{0,4}}-?\d{{3,12}}[a-z]?)\b').search(t)
    if given:
        asked['given'] = text[given.start(1):given.end(1)]
    simple('anonymous', r"\b(?:(?:do not|don't|must not|should not|never) (?:include|put|write|state|give|show|add) your (?:own )?name|your name (?:must|should|does|may|can|is) ?not (?:to )?(?:appear|be (?:included|shown|on)|included|shown)|(?:but|and) not your (?:own )?name|(?:without|remove) your name|anonymous(?:ly)?(?: marking| marked)?|marked anonymously)\b")

    simple('open', r'\b(?:(?:(?:must |should |do )?(?:not|never)|(?:is|are|must|should|do)n\'t) (?:be )?(?:password(?:[- ]?protect(?:ed|ion)?)?|encrypt(?:ed)?|lock(?:ed)?|secured|protected)(?: with a password)?|(?:(?:do )?(?:not|never)|don\'t) [^.\n]{0,24}\bwith a password|(?:no|without)(?: a)? passwords?(?: protection)?|unlocked|unprotected|not have a password|remove any passwords?)\b')

    first(r'\b(?:black and white|black-and-white|gr[ae]yscale|monochrome)\b',
          lambda m: add('colour' if before(m, 30, r'\b(?:not|no|never)\b[^.]{0,20}$') else 'grey', m.start(), m.end(), True))
    if not has('colour'):
        first(r'\b(?:(?:in |full )colou?r|colou?r (?:scans?|copy|copies|pdf))\b',
              lambda m: add('grey' if js(r'[^.]{0,24}\bnot (?:be )?(?:accepted|allowed|permitted|needed)').match(t[m.end():]) else 'colour', m.start(), m.end(), True))
    first(r'\b(\d{2,4}) ?(?:dpi|ppi)\b', lambda m: add('dpi', m.start(), m.end(), int(m[1])))
    simple('pdfa', r'\bpdf/a(?:-\d[abu]?)?\b')
    if not js(r'\bpdf').search(t):
        first(r'\b(?:word (?:document|file|format)|\.?docx?|jpe?g|\.?png|excel)\b', lambda m: add('other-format', m.start(), m.end(), m[0]))

    find_name(text, t, add)

    # Things only a person can check
    for pattern, why in YOURS:
        first(pattern, lambda m: None if any(m.start() < r['to'] and m.end() > r['from'] for r in rules) else add('yours', m.start(), m.end(), why))

    rules.sort(key=lambda r: (r['from'], -r['to']))
    # One answer per question: keep the strictest size and the first of anything else.
    out = []
    for r in rules:
        twin = next((k for k, o in enumerate(out) if o['kind'] == r['kind'] and o.get('per') == r.get('per') and (r['kind'] != 'yours' or o['value'] == r['value']) and o.get('item') == r.get('item')), None)
        if twin is None:
            out.append(r)
        elif r['kind'] in ('size', 'pages') and r['value'] < out[twin]['value']:
            out[twin] = r
    return {'rules': out, 'items': items}


YOURS = (
    (r'\bcertified(?: true)? (?:cop(?:y|ies)|translations?)\b', 'certified'), (r'\b(?:notari[sz]ed|apostilled?)\b', 'notarised'), (r'\b(?:must be |should be |be )?signed(?: and dated)?\b', 'signed'),
    (r'\btranslat(?:ed|ions?)(?: into english)?\b', 'translated'), (r'\b(?:dated|issued) (?:with)?in the (?:last|past) [a-z0-9 ]{3,14}', 'recent'), (r'\b(?:clear(?:ly)?|legible|readable)(?: and legible)?\b', 'legible'),
    (r'\b(?:before|by|no later than|deadline(?: is)?:?|due(?: on| by)?:?) (?:(?:close of (?:play|business)|(?:the )?end of (?:the )?day|\d{1,2}[:.]\d\d ?(?:[ap]m)?|noon|midday|midnight|\d{1,2} ?(?:[ap]m|noon|midday))[ ,]{0,2})?(?:on )?(?:(?:mon|tues|wednes|thurs|fri|satur|sun)(?:day)?,? ?)?(?:the )?\d{1,2}(?:st|nd|rd|th)? (?:of )?(?:january|february|march|april|may|june|july|august|september|october|november|december)(?: \d{4})?', 'deadline'),
)


# ---- what to call the file -------------------------------------------------------------------

NAMING = js(r'\b(?:file ?names?|names?|named|call(?:ed)?|sav(?:e|ed|ing)|titled?|label(?:led)?)\b')
NAMES = (js('["“‘\']([^"”’\']{3,80})["”’\']'), js(r'([A-Za-z0-9[\]<>{}()+&-]+(?:[_ ,-]+[A-Za-z0-9[\]<>{}()+&-]+){0,7}\.pdf)\b', re.I),
         js(r'((?:[A-Za-z0-9[\]<>{}()-]+_)+[A-Za-z0-9[\]<>{}()-]+)'), js(r'((?:[[<{][^\]>}\n]{2,30}[\]>}][ _-]*){2,6})'))
NAME_LEAD = js('^(?:(?:it|the|this|your|file|files|pdf|document|as|is|must|should|be|in|format|using|please|following|convention|to|of|combined) )+', re.I)


# "Please call it PETRAUSKAS Flat 4": no underscores and no quotes, so only a direct instruction counts.
CALL_IT = js(r'^ (?:it|the (?:file|pdf|document|attachment)|your (?:file|pdf|document|attachment))(?: as)? (?!(?:with|using|after|by|in|so|A |I |(?:PDF|Word|JPE?G|DOCX?)\b))((?=[A-Z0-9]|your |surname|last|first)[^.,;:!?\n]{3,60})')


THEN = js(r' (?:and|so|then|when|before|by|to|for|please|if|because)\b.*$')


def find_name(text, t, add):
    plainly = None
    for m in NAMING.finditer(t):
        s = sentence(t, m.start())[1]
        if t[s:s + 4] == '.pdf':
            s = sentence(t, s + 1)[1]
        rest = text[m.end():min(s + 5, m.start() + 160)]
        hit = next(filter(None, (p.search(rest) for p in NAMES)), None)
        if not hit:
            loose = m[0] in ('call', 'name', 'title', 'save') and CALL_IT.match(text[m.end():m.end() + 110])
            if loose and not plainly:
                value = THEN.sub('', js('^your ').sub('', trim(loose[1])))
                start = m.end() + loose[0].find(value, 3)
                plainly = start, start + len(value), value
            continue
        value = js(r'\.pdf$', re.I).sub('', trim(hit[1]))
        lead = NAME_LEAD.match(value)
        value = value[lead.end():] if lead else value
        if len(value) < 3:
            continue
        start = m.end() + hit.start() + hit[0].find(value)
        end = start + len(value)
        add('name', start, end + (4 if text[end:end + 4].lower() == '.pdf' else 0), value)
        return
    if plainly:
        add('name', *plainly)


# ---- what to put in, and in which order ------------------------------------------------------

START = js(r'\b(?:in (?:this|the following|the) order(?: (?:given|shown|listed))?(?: below)?|the following(?: (?:documents|items|files|evidence|supporting documents|information))?(?: in (?:this|the following|the) order)?|(?:documents|evidence|items) (?:required|needed)|(?:supporting |required )?(?:documents|items|evidence|attachments)(?= ?:)|(?:please )?(?:include|including|includes|containing|contains|contain|comprising|consisting of|made up of|attach|provide|submit|upload|send(?: us| me)?|enclose|scan(?: in)?|(?:start(?:ing)?|begin(?:ning)?) with|(?:we|you)(?:\x27ll| will)?(?: also)? (?:need|require)))\b')
PROTECT = js(r'\b(?:front and back|terms and conditions|black and white|name and address|health and safety|profit and loss|research and development|signed and dated|terms & conditions|both sides)\b')
LABEL_LEAD = js(r'^(?:your|the|a|an|any|all|clear|certified|full|complete|most recent|latest|recent|up-to-date|current|signed|completed|relevant|(?:a )?(?:scanned |certified |clear |colour )?(?:scans?|cop(?:y|ies)|photocop(?:y|ies)) of(?: both sides of)?) (?=\S)', re.I)
LABEL_PAGES = js(rf'[ ,]*(?:of |that is |which is )?(?:{MOST})? ?(?:a )?{NUM}[ -](?:single[- ]sided |a4 |printed )?(?:pages?|sides?)\b.*$', re.I)
COUNT = js(rf'^(?:(?:last|past|previous) )?{NUM}(?: ?x)? (?!(?:months?|weeks?|years?|days?|pages?|sides?)\b)(?:recent |academic |signed |professional )?(?=[a-z])', re.I)
WRAPPER = js(r'^[^,;\n]*\b(?:pdf|file|document|mb|kb|attachment)\b[^,;\n]*?\b(?:with|containing|including|includes|of)\s+(?=\S)')
BULLET = js(r'^\s*(?:[-*•·▪●–]|\(?\d{1,2}[.):]|\(?[a-z][.)])\s+(?=\S)', re.I)


def tidy_label(raw):
    s = js(r'''^[\s"'(]+|[\s"'.;:,]+$''').sub('', trim(js(r'\s+').sub(' ', raw)))
    s = js('^(?:and|then|plus|finally|followed by|also|lastly|or) ', re.I).sub('', s)
    for _ in range(3):
        s = LABEL_LEAD.sub('', s)
    return js(r' your (?=\S)', re.I).sub(' ', s)           # "photo page of your passport" is a heading in the pack, and the pack is yours


JOINED = js(r' (?:(?:as|in|into|to) (?:a |an |one |1 )?(?:single|separate|combined|individual|one|pdf)|(?:by|before|no later than) (?:noon|midday|midnight|(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d+(?:st|nd|rd|th| ?[ap]m)?))\b[^()]*$', re.I)


TAG = js(r'^(appendix|annex|exhibit|schedule|enclosure|tab) ([a-z]|\d{1,2})\b[:.)]?\s*(?:[-\u2013] )?(?=\(?[a-z])', re.I)
TAGGED = js(r'\b(?:appendix|annex|exhibit|schedule|enclosure) (?:[a-z]|\d{1,2})\b[:.)]? *(?:- )?(?!(?:and|or|to|must|should|in|on|for|of|is|at)\b)\(?[a-z](?:(?! (?:and|plus|then) (?:appendix|annex|exhibit|schedule|enclosure) )[^.,;:\n]){2,60}')
FAMILY = js(r'^(?:appendix|appendices|annex(?:es)?|exhibits?|enclosures?|schedules?)$', re.I)
MAIN = js(r'(?:^|\n|[.:] |\b(?:your|the|an?) )((?:essay|report|dissertation|coursework|assignment|portfolio|proposal))\b')


def make_item(text, start, end):
    while start < end and js(r'[\s,;]').match(text[start]):
        start += 1
    joined = JOINED.search(text[start:end])                 # "... and references as a single PDF of ten pages"
    if joined:
        end = start + joined.start()
    which = js(r'^which (?:should|must|need to|are to)\b[^:]*:\s*', re.I).match(text[start:end])      # "..., which should be lettered: Appendix A ..."
    if which:
        start += which.end()
    while end > start and js(r'[\s,;.]').match(text[end - 1]):
        end -= 1
    raw = text[start:end]
    low = plain(raw)
    item, tag = {'from': start, 'to': end, 'n': 1, 'max': 0, 'optional': False}, TAG.match(raw)
    if tag:
        item['mark'] = tag[2].upper()
    item['optional'] = bool(js(r'\b(?:optional|if (?:applicable|relevant|available|you have)|where (?:applicable|relevant|available))\b').search(low))
    p = PAGES.search(low)
    if p and not AT_LEAST.match(p[1] or ''):
        item['max'] = to_number(p[2])
    label = js(r' in (?:this|that|the same|the given) order\b.*$', re.I).sub('', js(r'\s*[([][^)\]]*[)\]]').sub('', js(r'^\(([^)]*)\)?').sub(r'\1 ', raw[tag.end():], 1) if tag else raw), 1)
    label = js(r'(?:,| -| –|:)\s.*$').sub('', label, 1)
    if p:
        item['each'] = bool(js(r'\beach\b').search(low))
        label = LABEL_PAGES.sub('', label, 1)
    label = tidy_label(label)
    c = COUNT.match(label)
    n = to_number(c[1].lower()) if c else 0
    if n and n <= 12:
        item['n'] = n
        label = label[c.end():]
    label = tidy_label(label)
    item['label'] = whole(label[:1].upper() + label[1:])
    if js(r'^(?:in (?:this|that|the) (?:[a-z]+ )?order$|which |(?:call|ring|phone|e-?mail|let|contact|reply|speak|tell|write|text|message|thank|thanks)(?: |$))', re.I).search(label):
        return None
    return item if 2 <= len(label) <= 90 else None


def find_items(text, t, items):
    """A bulleted or numbered list, one thing per line; failing that, a list inside a sentence."""
    best, run, pick, at = [], [], None, 0
    for line in t.split('\n'):
        m = BULLET.match(text[at:at + len(line)])
        if m:
            run.append((at + m.end(), at + len(line)))
            best = run if len(run) > len(best) else best
        elif trim(line):
            run = []
        at += len(line) + 1

    def known(parts):
        return sum(1 for i in parts if types_in(f' {plain(i["label"])} '))
    if len(best) >= 2:
        found = [i for i in (make_item(text, a, b) for a, b in best) if i]
        if known(found) * 2 >= len(found):
            pick = (99, found)
    # "... in this order: your passport, a transcript and two references."
    for m in START.finditer(t):
        if pick and pick[0] == 99:
            break
        a = m.end()
        gap = t[a:sentence(t, m.start())[1]]
        colon = gap.find(':')
        if 0 <= colon < 70 and ',' not in gap[:colon]:
            a += colon + 1
        elif not trim(gap):
            solid = js(r'\S').search(t, a)
            if not solid:
                continue
            a = solid.start()
        b = max(a, min(sentence(t, min(a + 1, len(t)))[1], len(t)))
        wrapper = WRAPPER.match(t[a:b])                     # "one PDF under 2 MB with your payslip, ..."
        a += wrapper.end() if wrapper else 0
        parts = [i for i in (make_item(text, x, y) for x, y in split_list(t, a, b)) if i]
        right = known(parts)
        score = right * 2 + (1 if js('order|following|required|needed').search(m[0]) else 0) + (1 if colon >= 0 else 0)
        if len(parts) >= 2 and right >= max(1, (len(parts) + 1) // 2) and (not pick or score > pick[0]):
            pick = (score, parts)
    items.extend(pick[1] if pick else [])
    # "Appendix A: questionnaire. Appendix B: interview transcript." names each one, wherever it stands.
    tagged = [] if any('mark' in i for i in items) else [i for i in (make_item(text, m.start(), m.end()) for m in TAGGED.finditer(t)) if i and 'mark' in i]
    if len(tagged) > 1:
        main = None if items else MAIN.search(t[:tagged[0]['from']])
        if main:
            items.append(make_item(text, main.start(1), main.end(1)))
        items.extend(tagged)
    if any('mark' in i for i in items):
        items[:] = [i for i in items if 'mark' in i or not FAMILY.match(i['label'])]
    shared = next((i for i in items if i['max'] and i.get('each')), None)      # "a CV and cover letter (two sides each)"
    for i in items:
        if shared:
            i['max'] = i['max'] or shared['max']
        i.pop('each', None)


CUT = js(r'\s*(?:[,;]\s*(?:and )?(?:then |finally |lastly |plus |followed by )?| and (?:then |finally |lastly )?| then | plus | followed by | & )\s*')


def split_list(t, a, b):
    s, depth, flat = PROTECT.sub(lambda m: re.sub('[ ,&]', '_', m[0]), t[a:b]), 0, []
    for c in s:                                             # commas inside brackets do not split
        depth = depth + 1 if c in '([' else max(0, depth - 1) if c in ')]' else depth
        flat.append('_' if depth and c in ',; ' else c)
    s, out, p = ''.join(flat), [], 0
    for m in CUT.finditer(s):
        if m.start() > p:
            out.append((a + p, a + m.start()))
        p = m.end()
    if p < len(s):
        out.append((a + p, b))
    return out


# ---- which of your files is which ------------------------------------------------------------

STOP = set('your with from that this copy scan file document documents most recent page pages signed both sides each final version draft image photo scanned'.split())


def words(text):
    s = js(r'\.[a-z0-9]{2,5}$').sub('', plain(js('([a-z])([A-Z])').sub(r'\1 \2', text)))
    return js('[^a-zÀ-ɏ]+').sub(' ', s).strip()


def keywords(s):
    return dict.fromkeys(w for w in words(s).split(' ') if len(w) >= 4 and w not in STOP)


def score(label, file):
    """How well a file ({name, text, picture}) fits one thing they asked for."""
    text = units(file['text'][:1500])
    want, name, head, body = types_in(f' {plain(label)} '), words(file['name']), words(text[:220]), words(text[:1500])
    in_name, in_head, in_body = types_in(f' {name} '), types_in(f' {head} '), types_in(f' {body} ')
    s = 0
    for kind, length in want.items():
        if kind in in_name:
            s += 6 + min(in_name[kind], length) / 20
        if kind in in_head:
            s += 5 + min(in_head[kind], length) / 20
        elif kind in in_body:
            s += 2
    for w in keywords(label):
        stem = js('(?:ies|s)$').sub('', w)
        s += 2 if stem in name else 0
        s += 1.5 if stem in head else 0.5 if stem in body else 0
    # Some documents never say what they are, but a CV has its headings and a letter its "I am applying".
    if 'cv' in want and len(set(js(r'\b(?:education|experience|employment|skills|languages|interests|volunteering|referees|projects|achievements)\b').findall(body))) >= 3:
        s += 5
    if 'cover-letter' in want and js(r'\bdear\b').search(body) and js(r'\b(?:apply|applying|application)\b').search(body):
        s += 5
    if 'photo' in want and file.get('picture'):
        s += 4
    return half_up(s * 100) / 100


def match(items, files):
    """Give every file to the item it fits best. Anything that fits nothing is returned as spare."""
    out, spare, why = [[] for _ in items], [], {}
    for f in files:
        marks = [score(it['label'], f) for it in items]
        best = max(range(len(marks)), key=marks.__getitem__, default=-1)         # the first of equals
        if best < 0 or marks[best] < 3:
            spare.append(f['id'])
        else:
            out[best].append(f['id'])
            why[f['id']] = marks[best]
    # One file left over and one item still empty: they almost certainly belong together.
    empty = [k for k, got in enumerate(out) if not got and not items[k]['optional']]
    if len(spare) == 1 and len(empty) == 1:
        why[spare[0]] = 0
        out[empty[0]].append(spare.pop())
    return {'items': out, 'spare': spare, 'why': why}


# ---- one long file that holds several of the documents ---------------------------------------

FIRST_OF = js(r'\bpage 1 (?:of|/) ?\d+\b|(?:^|\n) *1 ?(?:of|/) ?\d+ *(?:\n|$)')
LATER_OF = js(r'\bpage (?:[2-9]|\d\d+) (?:of|/) ?\d+\b')
OPENING = js(r'\bdear [a-z]|\bto whom it may concern\b')


def starts(file, items=()):
    """Where does each document begin inside one long file? Clues are added up page by page: a bookmark,
    "page 1 of 3", a new kind of heading, a letter's opening, a blank page before it."""
    marks, out, kinds = {o['page'] for o in file.get('outline') or []}, [0], None
    wanted = {k for i in items for k in types_in(f' {plain(i["label"])} ')}
    for i, p in enumerate(file['pages']):
        said = units(p.get('words') or '')
        text, head = plain(said), types_in(f' {words(said[:220])} ')
        top = ' '.join([line for line in map(trim, said.split('\n')) if line][:3])
        up = types_in(f' {words(top)} ')
        if not i:
            kinds = up
        if not i or p.get('blank'):
            continue
        prev = file['pages'][i - 1]
        s = 5 if len(marks) > 1 and i in marks else 0
        s += 4 if FIRST_OF.search(text) else 0
        s -= 6 if LATER_OF.search(text) else 0
        s += 2 if prev.get('blank') else 0
        s += 1.5 if abs(prev['w'] - p['w']) > 20 or abs(prev['h'] - p['h']) > 20 else 0
        s += 1.5 if prev.get('scan') != p.get('scan') else 0
        s += 2 if OPENING.search(text[:500]) else 0
        # A heading counts in full only at the very top, and "References" alone is a section of a CV.
        fresh = set() if js(r'^(?:references|referees)\b', re.I).search(top) else head.keys() - kinds.keys()
        s += 0 if not fresh else 1.5 if not fresh & up.keys() else 4.5 if fresh & wanted else 3
        if s >= 4:
            out.append(i)
            kinds = up
    return out


def divide(file, items, alone):
    """Divide a file that holds several of the documents asked for: [{pages, item}], the item missing
    where nothing fits. None means "leave it whole"."""
    pages, titles, runs = file['pages'], {o['page']: o['title'] for o in file.get('outline') or []}, []
    if not any(trim(p.get('words') or '') for p in pages):  # nothing to read: trust blank sheets between documents
        for i, p in enumerate(pages):
            if not p.get('blank') and (not i or pages[i - 1].get('blank')):
                runs.append({'pages': []})
            if not p.get('blank'):
                runs[-1]['pages'].append(i)
        return [{**r, 'item': k} for k, r in enumerate(runs)] if alone and len(runs) == len(items) and len(runs) > 1 else None
    at = starts(file, items)
    for start, end in zip(at, [*at[1:], len(pages)]):
        here = {'name': titles.get(start) or '', 'text': '\n'.join(p.get('words') or '' for p in pages[start:min(start + 2, end)])}
        marks = [score(it['label'], here) for it in items]
        best = marks.index(max(marks))
        item, mine = best if marks[best] >= 3 else -1, list(range(start, end))
        if runs and item in (-1, runs[-1]['item']):
            runs[-1]['pages'] += mine
        else:
            runs.append({'pages': mine, 'item': item})
    several = len({r['item'] for r in runs} - {-1}) > 1
    return [r if r['item'] >= 0 else {'pages': r['pages']} for r in runs] if several else None
