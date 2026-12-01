"""The Python companion must review every deck exactly as src/model.js does.

For each sample in samples/ and each settings variant, and for a set of
awkward inputs written to a temporary folder, this runs tests/parity_dump.js
under Node and ghostdeck.dump in Python, and compares the two summaries.
Skipped when Node is not installed.
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'companion'))

from ghostdeck import dump, model, versions  # noqa: E402

NODE = shutil.which('node')
SAMPLES = os.path.join(ROOT, 'samples')
DUMP_JS = os.path.join(ROOT, 'tests', 'parity_dump.js')
VARIANTS = [
    {},
    {'mode': 'read'},
    {'minutes': 7, 'speakers': ['Ava', 'Ben', 'Cara']},
    {'brief': open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'samples', 'case-brief.txt'), encoding='utf-8').read()},
    {'brief': 'Questions:\n- Estimate the market size?\n- Recommend a launch city\n(a) What should we charge? And how many members will join?\nPlease present for 8 minutes.'},
    {'appendixFrom': 'none', 'includeHidden': True},
]


def first_difference(a, b, path='$'):
    """The path and the two values where a and b first differ, or None."""
    numbers = (int, float)
    if isinstance(a, numbers) and isinstance(b, numbers) and not isinstance(a, bool) and not isinstance(b, bool):
        return None if a == b else (path, a, b)
    if type(a) is not type(b):
        return (path, a, b)
    if isinstance(a, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                return (path + '.' + k, a.get(k, '<missing>'), b.get(k, '<missing>'))
            d = first_difference(a[k], b[k], path + '.' + k)
            if d:
                return d
        return None
    if isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_difference(x, y, '%s[%d]' % (path, i))
            if d:
                return d
        return None if len(a) == len(b) else (path + '.length', len(a), len(b))
    return None if a == b else (path, a, b)


def sample_files():
    return [os.path.join(SAMPLES, f) for f in sorted(os.listdir(SAMPLES))
            if f.lower().endswith(('.pptx', '.odp', '.md', '.txt', '.csv'))]


def zip_bytes(parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return buf.getvalue()


def without_slide_relationship(pptx_path, rid):
    """A copy of the deck whose presentation no longer finds one slide's file."""
    out = io.BytesIO()
    with zipfile.ZipFile(pptx_path) as src, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == 'ppt/_rels/presentation.xml.rels':
                text = data.decode('utf-8')
                start = text.index('<Relationship Id="%s"' % rid)
                data = (text[:start] + text[text.index('/>', start) + 2:]).encode('utf-8')
            dst.writestr(info, data)
    return out.getvalue()


def with_utf16_part(pptx_path, part):
    """A copy of the deck with one XML part saved as UTF-16 (with a byte order mark)."""
    out = io.BytesIO()
    with zipfile.ZipFile(pptx_path) as src, zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info)
            if info.filename == part:
                data = data.decode('utf-8').replace('encoding="UTF-8"', 'encoding="utf-16"', 1).encode('utf-16')
            dst.writestr(info, data)
    return out.getvalue()


PROTOTYPE_WORDS_MD = (
    '# Constructor review\n'
    '## The constructor market grew 20% in 2025\n'
    '- toString and valueOf run on every hasOwnProperty check\n'
    '- isPrototypeOf, propertyIsEnumerable and toLocaleString too\n'
    '- The Constructor (CONSTRUCTOR) budget is £5m and the constructor budget is £6m\n'
    '## Constructor\n'
    '- toString\n'
    'Notes: constructor valueOf toString __proto__\n')
AUDIT_OUTLINE = (
    '## Agenda\n- Market\n- Riders\n- Plan\n- Next steps\n'
    '## What we offer students in Brighton\n- Bikes for students\n'
    '## What we do\n- Rent bikes\n'
    '## Why Brighton is the best first city\n- Most students per mile\n'
    '## Riders\n- Share 40% of riders in Brighton\n- Churn 12% among riders in Brighton\n'
    '## Riders\n- Share 45% of the cost of rent in Leeds\n- Churn 15% among riders in Brighton\n'
    'Notes: We will walk through the numbers on this slide and say why churn matters today.\n'
    '## Who should run the pilot\n- The society\n'
    '## Next steps: book the rooms by Friday\n'
    'Notes: Agree the dates, book the rooms and tell the committee before the end of term please.\n')
AUDIT_CSV = ('Slide no.,Title,Key points,Talking points,Description,Extra.\r\n'
             '1,Costs rose 18% while income stayed flat,Room hire up; Catering up,Say it plainly and move on,More detail,x\r\n'
             '2,What we offer,Bikes,,,\r\n')
PROTOTYPE_WORDS_CSV = ('Slide,Title,Body,constructor\r\n'
                       '1,toString costs rose 10% in 2025,"valueOf; hasOwnProperty; constructor",x\r\n'
                       '2,Constructor,__proto__ and toLocaleString,y\r\n')


def synthetic_inputs():
    """Awkward inputs: name -> bytes."""
    outline_breaks = ('Market overview\n- UK market worth £420m\n- Growing 25% a year since 2023\n---\n'
                      'We should launch in Brighton first\n- Most students per mile\nNotes: say why Brighton\n'
                      '***\nNext steps: agree the budget by 31 January\n- Owner: Ava\n___\nThank you\n')
    numbered = ('1. Executive summary\n   - Launch in Brighton\n2) Costs rose 18% while income stayed flat\n'
                'Slide 3: Sponsorship\n    - Partner firm A paid £1,500\n4 - Next steps: vote in January\n')
    semicolons = ('Slide;Title;Body;Notes\r\n1;Society finances: a review;Treasurer\'s report;\r\n'
                  '2;Costs rose 18% while income stayed flat;"Room hire up £1,200; Catering up £900";Costs went up.\r\n'
                  '3;Income;Membership £4,800;\r\n')
    no_header = ('1,Opening,Society finances,Treasurer report,\r\n2,Money,Costs rose 18% while income stayed flat,'
                 'Room hire up; Catering up,Say it plainly\r\n3,Money,Income,Membership £4800,\r\n')
    whitespace = ('# Deck\u00a0title\r\n\r\n## Part one\r\n\r\n### The market grew\u00a025% a year since 2023 \U0001F680\r\n'
                  '\u00a0\u00a0- Revenue rose every year\u2028and again\r\n\t- Tab indented point\r\n'
                  '### ' + 'A title with an emoji \U0001F4C8 that keeps running on and on ' * 3 + '\r\n'
                  '- Short point\r\n> Quote style note\r\n')
    return {
        'breaks-outline.md': outline_breaks.encode('utf-8'),
        'numbered-titles.txt': numbered.encode('utf-8'),
        'semicolons.csv': semicolons.encode('cp1252'),
        'no-header.csv': no_header.encode('utf-8'),
        'empty.txt': b'',
        'blank.md': b'  \n\t\n',
        'report.pdf': b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n1 0 obj\n<<>>\nendobj\n',
        'old-deck.ppt': b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\x00' * 504,
        'not-a-deck.zip': zip_bytes({'hello.txt': 'hello'}),
        'letter.docx': zip_bytes({'[Content_Types].xml': '<Types/>', 'word/document.xml': '<w:document/>'}),
        'talk.key': zip_bytes({'Index/Document.iwa': 'x'}),
        'cut-short.pptx': zip_bytes({'ppt/presentation.xml': '<p:presentation/>'})[:40],
        'no-slides.pptx': zip_bytes({'ppt/presentation.xml': '<p:presentation><p:sldIdLst/></p:presentation>'}),
        'notes.rtf': b'{\\rtf1\\ansi Hello}',
        'image.bin': b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR',
        'utf16-outline.txt': '\ufeff# Plan\n## Costs fell 10% after the switch\n- Supplier change in March\n'.encode('utf-16-le'),
        'whitespace.md': whitespace.encode('utf-8'),
        'audit-outline.md': AUDIT_OUTLINE.encode('utf-8'),
        'audit-headings.csv': AUDIT_CSV.encode('utf-8'),
        'prototype-words.md': PROTOTYPE_WORDS_MD.encode('utf-8'),
        'prototype-words.csv': PROTOTYPE_WORDS_CSV.encode('utf-8'),
        'missing-slide.pptx': without_slide_relationship(os.path.join(SAMPLES, 'canva-export.pptx'), 'rId11'),
        'utf16-part.pptx': with_utf16_part(os.path.join(SAMPLES, 'canva-export.pptx'), 'ppt/slides/slide2.xml'),
        'unclosed.csv': 'Title,Body\r\nCosts rose 18%,"Room hire\r\nCatering\r\n'.encode('utf-8'),
        'lone-cr.csv': 'Title,Body\r\nCosts rose 18% while income stayed flat,"Room hire up\rCatering up Socials"\r\nIncome,\r\n'.encode('utf-8'),
        'blank-rows.csv': 'Title,Body,Speaker\r\n\r\nFirst point here,x,Ava\r\n,,Ben\r\nThird point,y,Cara\r\n'.encode('utf-8'),
        'quarters.pptx': quarter_chart_deck(),
        'chart-claims.pptx': chart_claims_deck(),
    }


def chart_claims_deck():
    """Titles that agree with their charts in different ways (slides 1 to 11, 18 and 19) and seven that do not (12 to 17, 20)."""
    from ghostdeck.pptx_writer import build_pptx
    years = ['2023', '2024', '2025', '2026']

    def ch(cats, vals, name, kind='line'):
        return {'type': kind, 'categories': cats, 'series': [{'name': name, 'values': vals}]}
    cases = [
        ('Satisfaction rose to 81% from 74% last year', ch(years[1:], [70, 74, 81], 'Satisfied (%)')),
        ('Market share grew from 12% to 18%', ch(years[1:], [12, 15, 18], 'Share (%)')),
        ('Churn fell to 4% a month', ch(years[1:], [7, 6, 4], 'Monthly churn (%)')),
        ('Revenue grew 20% to \u00a3120m', ch(years[2:], [100, 120], 'Revenue (\u00a3m)', 'bar')),
        ('Margin rose 3 points to 18%', ch(years[2:], [15, 18], 'Margin (%)', 'bar')),
        ('Sales grew 25% in 2026 alone', ch(years, [100, 104, 128, 160], 'Sales (\u00a3k)', 'bar')),
        ('Bookings rose 30% but cancellations rose faster', {'type': 'bar', 'categories': years, 'series': [
            {'name': 'Cancellations', 'values': [10, 12, 16, 20]}, {'name': 'Bookings', 'values': [100, 110, 120, 130]}]}),
        ('Prices fell 10% while volumes grew', {'type': 'line', 'categories': years, 'series': [
            {'name': 'Volume', 'values': [50, 55, 60, 70]}, {'name': 'Price index', 'values': [100, 96, 93, 90]}]}),
        ('Unemployment fell from 6% to 4%', ch(years, [6, 5.5, 4.8, 4], 'Unemployment (%)')),
        ('Repeat purchase rate fell 5 percentage points to 38%', ch(years, [45, 44, 43, 38], 'Repeat rate (%)')),
        ('Members doubled in three years', ch(years, [40, 52, 66, 81], 'Members', 'bar')),
        ('Revenue grew 30% to \u00a3120m', ch(years[2:], [100, 120], 'Revenue (\u00a3m)', 'bar')),
        ('Membership fell 10% this year', ch(years, [40, 44, 48, 52], 'Members', 'bar')),
        ('Visits tripled after the relaunch', ch(years, [100, 120, 150, 190], 'Visits', 'bar')),
        ('Market share grew 30% in three years', ch(years, [30, 31, 33, 34], 'Share (%)')),
        ('Exchange rate fell 10% over two years', ch(years[1:], [1.20, 1.15, 1.10], 'Exchange rate')),
        ('Room rate rose 90% since 2023', ch(years, [90, 95, 100, 104], 'Room rate (\u00a3)')),
        ('Market share grew to a record 18% in two years', ch(years[1:], [0.12, 0.15, 0.18], 'Market share')),
        ('Satisfaction rose 7% in two years', ch(years[1:], [74, 77, 81], 'Satisfied (%)')),
        ('Churn fell to 12% after the price change', ch(years[1:], [12, 10, 8], 'Churn (%)')),
    ]
    spec = {'title': 'Chart claims', 'slides': [
        {'layout': 'content', 'title': t, 'chart': c, 'bullets': ['From the chart'], 'source': 'Source: test data'} for t, c in cases]}
    with tempfile.TemporaryDirectory() as tmp:
        with open(build_pptx(spec, os.path.join(tmp, 'chart-claims.pptx')), 'rb') as f:
            return f.read()


def quarter_chart_deck():
    """Growth claims over quarters and over years: only years give "a year on average"."""
    from ghostdeck.pptx_writer import build_pptx
    chart_q = {'type': 'line', 'categories': ['Q1', 'Q2', 'Q3', 'Q4'], 'series': [{'name': 'Sales', 'values': [100, 110, 125, 150]}]}
    chart_y = {'type': 'bar', 'categories': ['2022', '2024', '2026'], 'series': [{'name': 'Members', 'values': [80, 100, 120]}]}
    spec = {'title': 'Quarters', 'slides': [
        {'layout': 'content', 'title': 'Sales grew 20% over the year', 'bullets': ['Every quarter beat the last'], 'chart': chart_q},
        {'layout': 'content', 'title': 'Membership grew 80% in four years', 'bullets': ['Two-yearly counts'], 'chart': chart_y},
        {'layout': 'content', 'title': 'Bookings could pay back in 30 months', 'bullets': ['Payback from the model']},
    ]}
    with tempfile.TemporaryDirectory() as tmp:
        with open(build_pptx(spec, os.path.join(tmp, 'quarters.pptx')), 'rb') as f:
            return f.read()


@unittest.skipIf(NODE is None, 'Node.js is not installed')
class ParityTest(unittest.TestCase):
    maxDiff = None

    def node_dump(self, path, settings):
        res = subprocess.run([NODE, DUMP_JS, path, json.dumps(settings)], capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(res.returncode, 0, res.stderr)
        return json.loads(res.stdout)

    def assert_same(self, path, settings):
        expected = self.node_dump(path, settings)
        actual = json.loads(json.dumps(dump.dump(path, settings), ensure_ascii=False))
        diff = first_difference(expected, actual)
        if diff:
            self.fail('%s with %s differs at %s\n  JavaScript: %r\n  Python:     %r'
                      % (os.path.basename(path), json.dumps(settings), diff[0], diff[1], diff[2]))
        return actual

    def test_samples(self):
        files = sample_files()
        self.assertGreaterEqual(len(files), 5)
        for path in files:
            for settings in VARIANTS:
                with self.subTest(sample=os.path.basename(path), settings=settings):
                    out = self.assert_same(path, settings)
                    self.assertNotIn('error', out)
                    self.assertTrue(out['slides'])

    def test_synthetic_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in synthetic_inputs().items():
                path = os.path.join(tmp, name)
                with open(path, 'wb') as f:
                    f.write(data)
                for settings in (VARIANTS[0], VARIANTS[2]):
                    with self.subTest(input=name, settings=settings):
                        self.assert_same(path, settings)

    def test_expected_errors(self):
        """Spot checks that the synthetic inputs fail (or not) the way the tool intends."""
        codes = {name: dump.dump_bytes(data, name).get('error', {}).get('code') for name, data in synthetic_inputs().items()}
        self.assertEqual(codes['empty.txt'], 'empty')
        self.assertEqual(codes['report.pdf'], 'pdf')
        self.assertEqual(codes['old-deck.ppt'], 'ole')
        self.assertEqual(codes['not-a-deck.zip'], 'not-pptx')
        self.assertEqual(codes['letter.docx'], 'docx')
        self.assertEqual(codes['talk.key'], 'keynote')
        self.assertEqual(codes['cut-short.pptx'], 'zip')
        self.assertEqual(codes['no-slides.pptx'], 'no-slides')
        self.assertEqual(codes['notes.rtf'], 'rtf')
        self.assertEqual(codes['image.bin'], 'binary')
        for name in ('breaks-outline.md', 'numbered-titles.txt', 'semicolons.csv', 'no-header.csv', 'utf16-outline.txt', 'whitespace.md',
                     'prototype-words.md', 'prototype-words.csv', 'missing-slide.pptx', 'utf16-part.pptx', 'lone-cr.csv', 'blank-rows.csv'):
            self.assertIsNone(codes[name], name)

    def test_fixed_behaviours(self):
        """Behaviours that were once bugs in src/model.js, checked in both languages."""
        inputs = synthetic_inputs()
        outputs = {}
        with tempfile.TemporaryDirectory() as tmp:
            for name in ('prototype-words.md', 'prototype-words.csv', 'missing-slide.pptx', 'lone-cr.csv', 'blank-rows.csv', 'no-header.csv'):
                path = os.path.join(tmp, name)
                with open(path, 'wb') as f:
                    f.write(inputs[name])
                outputs[name] = self.assert_same(path, {})
            outputs['messy-ghost-deck.csv'] = self.assert_same(os.path.join(SAMPLES, 'messy-ghost-deck.csv'), {})
            outputs['case-deck-v1.pptx'] = self.assert_same(os.path.join(SAMPLES, 'case-deck-v1.pptx'), {})

        # Words such as "constructor" and "toString" are ordinary words
        words = outputs['prototype-words.md']
        self.assertEqual([s['verdict'] for s in words['slides']], ['action', 'label'])
        self.assertEqual([i['id'] for i in words['issues']][:2], ['title-figure|constructor-market-grew|20%', 'label-title|constructor|'])
        self.assertEqual([i['id'] for i in outputs['prototype-words.csv']['issues']][:2], ['title-figure|tostr-cost-rose|10%', 'label-title|constructor|'])
        self.assertEqual(model.verb_evidence('Constructor costs rose sharply'), 'rose')
        self.assertEqual(model.figures_in('The constructor budget is £6m', 'body')[0]['anchor'], 'budget')

        # Slides are found by number when one is missing from the deck
        gap = outputs['missing-slide.pptx']
        self.assertEqual([s['n'] for s in gap['slides']], [1, 3, 4])
        self.assertIn('\n3. Stall rota _(label, not a point)_\n4. We need 14 volunteers across two days\n', gap['storylineMarkdown'])
        self.assertEqual(gap['execSummary'], '- We need 14 volunteers across two days.\n')

        # A lone CR (or a line separator) inside a quoted cell is a line break or text, not a crash
        cells = model.read_any(inputs['lone-cr.csv'], 'lone-cr.csv')
        self.assertEqual([p['text'] for p in cells['slides'][0]['paras']], ['Room hire up', 'Catering up Socials'])

        # "Row N" is the spreadsheet row, blank rows included; with no header, record 1 is row 1
        def skipped_rows(out):
            return [w['message'] for w in out['deck']['warnings'] if w['message'].startswith('Row ')]
        self.assertEqual(skipped_rows(outputs['messy-ghost-deck.csv']), ['Row 7 has no title or body, so it was skipped.'])
        self.assertEqual(skipped_rows(outputs['blank-rows.csv']), ['Row 4 has no title or body, so it was skipped.'])
        headerless = model.read_any(b'1,Open,First title,Intro\n2,Open,,\n', 'h.csv')
        self.assertEqual(headerless['warnings'][1]['message'], 'Row 2 has no title or body, so it was skipped.')

        # Plain wording for acronyms and for slides after the close
        fixes = {i['check']: i for i in outputs['case-deck-v1.pptx']['issues']}
        self.assertEqual(fixes['acronym']['fix'], 'Spell it out the first time it appears, with the short form in brackets after it, or add a glossary to the appendix.')
        self.assertEqual(fixes['after-close']['message'], '1 slide (18) comes after the closing slide but is not marked as an appendix, so it counts towards the time.')
        two = model.analyse(model.read_any(b'# Deck\n## Thank you\n## Spare slide one\n## Spare slide two\n', 'x.md'), {})
        self.assertIn('2 slides (2, 3) come after the closing slide but are not marked as an appendix, so they count towards the time.',
                      [i['message'] for i in two['issues']])

    def test_audit_behaviours(self):
        """Issue ids, wh-titles, percentages, agendas, timing floors, figure chips and CSV headings, in both languages."""
        inputs = synthetic_inputs()
        with tempfile.TemporaryDirectory() as tmp:
            outs = {}
            for name in ('audit-outline.md', 'audit-headings.csv'):
                path = os.path.join(tmp, name)
                with open(path, 'wb') as f:
                    f.write(inputs[name])
                outs[name] = self.assert_same(path, {})
        out = outs['audit-outline.md']
        ids = [i['id'] for i in out['issues']]
        # two slides with the same title words, and a title of stop words only, get the slide number
        self.assertIn('label-title|rider@5|', ids)
        self.assertIn('label-title|rider@6|', ids)
        self.assertIn('label-title|blank@3|', ids)
        # "What we offer ..." names a topic; "Why Brighton is ..." makes a point
        self.assertEqual([s['verdict'] for s in out['slides'][1:4]], ['label', 'label', 'action'])
        self.assertFalse(model.looks_like_point('What we offer students in Brighton'))
        self.assertTrue(model.looks_like_point('What we offer: cheaper bikes for students'))
        # churn is quoted two ways; the shares are of different things
        self.assertIn('figure-mismatch|deck|churn|pct', ids)
        self.assertNotIn('figure-mismatch|deck|share|pct', ids)
        self.assertIn('agenda-mismatch|agenda|no-sections', ids)
        # a short note still takes 20 s on a content slide or next steps
        self.assertEqual([(r['n'], r['secs']) for r in out['timing']['rows'] if r['fromNotes']], [(6, 20), (8, 20)])
        self.assertEqual(out['titleHelp'][4]['help']['figures'], ['40% of riders', '12%'])
        csv_out = outs['audit-headings.csv']
        self.assertEqual(csv_out['deck']['warnings'][0]['message'],
                         'Columns not used: description, extra. Columns are read when named Slide, Section, Title, Body, Notes, Source, Speaker or Chart.')
        # a yearly rate only when the chart's categories are consecutive years
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'quarters.pptx')
            with open(path, 'wb') as f:
                f.write(inputs['quarters.pptx'])
            q = self.assert_same(path, {})
        claims = [i['message'] for i in q['issues'] if i['check'] == 'chart-claim']
        self.assertEqual(len(claims), 2, claims)
        self.assertIn('from Q1 to Q4 (14% a period on average)', claims[0])
        self.assertIn('from 2022 to 2026 (22% a period on average)', claims[1])
        self.assertTrue(any(i['message'].startswith('The title figure 30 months cannot be traced') for i in q['issues']))
        # levels, points, the latest step and the series the title names all count as agreeing
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'chart-claims.pptx')
            with open(path, 'wb') as f:
                f.write(inputs['chart-claims.pptx'])
            cc = self.assert_same(path, {})
        flagged = {i['slides'][0]: i['message'] for i in cc['issues'] if i['check'] == 'chart-claim'}
        self.assertEqual(sorted(flagged), [12, 13, 14, 15, 16, 17, 20], flagged)
        self.assertIn('rise 90% from 2023 to 2026 (1.90 times).', flagged[14])
        self.assertNotIn(') (', flagged[14])
        self.assertEqual([i['slides'] for i in cc['issues'] if i['check'] == 'title-figure'], [])
        self.assertEqual(model.a_or_an('8 min'), 'an')
        self.assertEqual([model.a_or_an(t) for t in ('11:00', '18 min', '80 min', '10 min', '110 min', '1 min 8 s')], ['an', 'an', 'an', 'a', 'a', 'a'])

    def test_version_comparison_matches(self):
        """compareVersions and versions.compare pair slides and match issues the same way."""
        v1, v2 = (os.path.join(SAMPLES, n) for n in ('case-deck-v1.pptx', 'case-deck-v2.pptx'))
        with open(v1, 'rb') as f:
            data = f.read()
        retitled = model.retitle_pptx(data, model.read_any(data, 'v1.pptx'),
                                      {'4': 'The UK market will be worth £420m by 2027', '11': 'Competitors have no theft cover'})['bytes']
        script = ("const M=require(process.argv[1]);const fs=require('fs');"
                  "const an=p=>M.analyse(M.readAny(new Uint8Array(fs.readFileSync(p)),'d.pptx'),{});"
                  "const c=M.compareVersions(an(process.argv[2]),an(process.argv[3]));const ids=l=>l.map(i=>i.id);"
                  "process.stdout.write(JSON.stringify([c.retitled,c.goneSlides,c.newSlides,ids(c.fixed),ids(c.added),ids(c.still)]));")
        with tempfile.TemporaryDirectory() as tmp:
            v1b = os.path.join(tmp, 'v1-retitled.pptx')
            with open(v1b, 'wb') as f:
                f.write(retitled)
            for a, b in ((v1, v2), (v2, v1), (v1, v1), (v1, v1b)):
                with self.subTest(before=os.path.basename(a), after=os.path.basename(b)):
                    res = subprocess.run([NODE, '-e', script, os.path.join(ROOT, 'src', 'model.js'), a, b], capture_output=True, text=True, encoding='utf-8')
                    self.assertEqual(res.returncode, 0, res.stderr)
                    reviews = []
                    for path in (a, b):
                        with open(path, 'rb') as f:
                            reviews.append({'name': os.path.basename(path), 'analysis': model.analyse(model.read_any(f.read(), 'd.pptx'), {})})
                    d = versions.compare(*reviews)
                    mine = [[{'was': o['n'], 'n': w['n'], 'from': o['title'], 'to': w['title']} for o, w in d['retitled']],
                            [{'n': o['n'], 'title': o['title']} for o in d['removed']], [{'n': w['n'], 'title': w['title']} for w in d['added']],
                            [i['id'] for i in d['fixed']], [i['id'] for i in d['new']], [i['id'] for i in d['open']]]
                    self.assertEqual(json.loads(res.stdout), mine)
                    if b == v1b:
                        # slide 4 was retitled: its old label issue is fixed, its other issues are still open
                        self.assertEqual([i['id'] for i in d['fixed'] if i['slide'] == 4], ['label-title|market-overview|'])
                        self.assertTrue(any(i['slide'] == 11 and i['check'] == 'dense' for i in d['open']))

    def test_project_file_matches(self):
        """projectFile writes the same JSON text in both languages."""
        script = ("const M=require(process.argv[1]);const fs=require('fs');const p=process.argv[2];"
                  "const b=new Uint8Array(fs.readFileSync(p));const d=M.readAny(b,require('path').basename(p));"
                  "process.stdout.write(M.projectFile({deck:d,settings:{minutes:12,speakers:'Ava, Ben'},"
                  "marks:{'x|y|':{status:'fixed',note:'done'}},newTitles:{10:'Ten',2:'Two'},original:b,savedAt:'2026-12-01'}));")
        for path in sample_files():
            with self.subTest(sample=os.path.basename(path)):
                res = subprocess.run([NODE, '-e', script, os.path.join(ROOT, 'src', 'model.js'), path],
                                     capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(res.returncode, 0, res.stderr)
                with open(path, 'rb') as f:
                    data = f.read()
                deck = model.read_any(data, os.path.basename(path))
                text = model.project_file({'deck': deck, 'settings': {'minutes': 12, 'speakers': 'Ava, Ben'},
                                           'marks': {'x|y|': {'status': 'fixed', 'note': 'done'}},
                                           'newTitles': {'10': 'Ten', '2': 'Two'}, 'original': data, 'savedAt': '2026-12-01'})
                self.assertEqual(res.stdout, text)
                back = model.read_project(text)
                self.assertEqual(back['original'], data)
                self.assertEqual(back['settings']['speakers'], ['Ava', 'Ben'])
                self.assertEqual(model.analyse(back['deck'], back['settings'])['issues'],
                                 model.analyse(deck, back['settings'])['issues'])

    def test_retitle_matches(self):
        """retitlePptx writes the same content into every part."""
        titles = {'1': 'Freshers\' fair <plan> & "rota"', '2': 'Footfall peaks at lunchtime, between 11am and 2pm',
                  '3': 'Two people cover every hour of the stall'}
        script = ("const M=require(process.argv[1]);const fs=require('fs');const b=new Uint8Array(fs.readFileSync(process.argv[2]));"
                  "const r=M.retitlePptx(b,M.readAny(b,'d.pptx'),JSON.parse(process.argv[3]));"
                  "fs.writeFileSync(process.argv[4],r.bytes);process.stdout.write(JSON.stringify([r.changed,r.skipped]));")
        decks = {}
        for name in ('canva-export.pptx', 'case-deck-v1.pptx'):
            with open(os.path.join(SAMPLES, name), 'rb') as f:
                decks[name] = f.read()
        decks['utf16-part.pptx'] = synthetic_inputs()['utf16-part.pptx']
        for name, data in decks.items():
            with self.subTest(deck=name), tempfile.TemporaryDirectory() as tmp:
                path, out = os.path.join(tmp, name), os.path.join(tmp, 'js.pptx')
                with open(path, 'wb') as f:
                    f.write(data)
                res = subprocess.run([NODE, '-e', script, os.path.join(ROOT, 'src', 'model.js'), path, json.dumps(titles), out],
                                     capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)
                mine = model.retitle_pptx(data, model.read_any(data, 'd.pptx'), titles)
                self.assertEqual(json.loads(res.stdout), [mine['changed'], mine['skipped']])
                with zipfile.ZipFile(out) as js, zipfile.ZipFile(io.BytesIO(mine['bytes'])) as py:
                    self.assertEqual(js.namelist(), py.namelist())
                    for part in js.namelist():
                        self.assertEqual(js.read(part), py.read(part), part)
                    if name == 'utf16-part.pptx':
                        # Written back as UTF-8, so the declaration now says UTF-8
                        slide = py.read('ppt/slides/slide2.xml').decode('utf-8')
                        self.assertTrue(slide.startswith('<?xml version="1.0" encoding="UTF-8"'), slide[:60])
                        back = model.read_pptx(mine['bytes'], 'd.pptx')
                        self.assertEqual(back['slides'][1]['title'], 'Footfall peaks at lunchtime, between 11am and 2pm')

    def test_new_title_outputs_match(self):
        """The outputs that take rewritten titles agree too."""
        new_titles = {'2': 'Costs rose 18% while income stayed flat', '4': 'Market overview', '5': '',
                      '10': 'We recommend a pilot in Brighton next September', '3': 'Next steps: agree the budget by Friday'}
        brief = VARIANTS[3]['brief']
        script = ("const M=require(process.argv[1]);const fs=require('fs');const p=process.argv[2];const nt=JSON.parse(process.argv[3]);"
                  "const d=M.readAny(new Uint8Array(fs.readFileSync(p)),require('path').basename(p));const a=M.analyse(d,{});"
                  "const b=M.analyse(d,{brief:process.argv[4],minutes:8},{newTitles:nt});"
                  "process.stdout.write(JSON.stringify([M.storylineMarkdown(a,nt),M.execSummary(a,nt),M.titleChanges(a,nt),M.runSheetCsv(a,nt),"
                  "M.pointsWithNewTitles(a,nt),b.brief,b.issues.map(i=>[i.id,i.message])]));")
        for path in sample_files():
            with self.subTest(sample=os.path.basename(path)):
                res = subprocess.run([NODE, '-e', script, os.path.join(ROOT, 'src', 'model.js'), path, json.dumps(new_titles), brief],
                                     capture_output=True, text=True, encoding='utf-8')
                self.assertEqual(res.returncode, 0, res.stderr)
                with open(path, 'rb') as f:
                    deck = model.read_any(f.read(), os.path.basename(path))
                a = model.analyse(deck, {})
                b = model.analyse(deck, {'brief': brief, 'minutes': 8}, {'newTitles': new_titles})
                self.assertEqual(json.loads(res.stdout), json.loads(json.dumps([
                    model.storyline_markdown(a, new_titles), model.exec_summary(a, new_titles), model.title_changes(a, new_titles),
                    model.run_sheet_csv(a, new_titles), model.points_with_new_titles(a, new_titles), b['brief'],
                    [[i['id'], i['message']] for i in b['issues']]])))

    def test_helpers_match(self):
        """Formatting helpers agree on awkward values."""
        values = [0, 0.05, 0.25, 1.005, 2.5, 9.95, 9.96, 10.5, -1.25, -0.04, 123.456, 59.5, 3599.5, 86399.49]
        script = ("const M=require(process.argv[1]);const v=JSON.parse(process.argv[2]);process.stdout.write(JSON.stringify(["
                  "v.map(x=>[M.fixed(x,0),M.fixed(x,1),M.fixed(x,2),M.fmtPct(x),M.fmtTime(x),M.fmtDuration(x)]),"
                  "[M.fixed(1e21,1),M.fixed(-2e22,2),M.listSlides([5,1,2,3,7,8,8])]]))")
        res = subprocess.run([NODE, '-e', script, os.path.join(ROOT, 'src', 'model.js'), json.dumps(values)],
                             capture_output=True, text=True)
        expected = json.loads(res.stdout)
        actual = [[[model.fixed(x, 0), model.fixed(x, 1), model.fixed(x, 2), model.fmt_pct(x), model.fmt_time(x), model.fmt_duration(x)]
                   for x in values],
                  [model.fixed(1e21, 1), model.fixed(-2e22, 2), model.list_slides([5, 1, 2, 3, 7, 8, 8])]]
        self.assertEqual(expected, actual)


class RehearsalParityTest(unittest.TestCase):
    """Rehearsal summaries and CSVs agree between the two languages."""

    @unittest.skipIf(shutil.which('node') is None, 'node is not installed')
    def test_rehearsal_summaries_agree(self):
        path = os.path.join(SAMPLES, 'case-deck-v1.pptx')
        a = model.analyse(model.read_pptx(open(path, 'rb').read(), 'v1'), {})
        rows = a['timing']['rows']
        runs = [
            {'at': '1', 'slides': [{'n': r['n'], 'secs': r['secs'] + (40 if r['n'] == 4 else 0) + 0.4} for r in rows]},
            {'at': '2', 'slides': [{'n': r['n'], 'secs': r['secs'] - 5} for r in rows if r['n'] != 11 and r['n'] < 16]},
            {'at': '3', 'slides': [{'n': r['n'], 'secs': r['secs'] * 0.9} for r in rows if r['n'] != 7]},
            {'at': '4', 'slides': [{'n': 'bad', 'secs': 2}, {'n': 2, 'secs': 'x'}]},
        ]
        new_titles = {'4': 'The UK market will be worth £420m by 2027', '11': ''}
        script = ("const M = require(process.argv[1]); const fs = require('fs');"
                  "const d = M.readPptx(new Uint8Array(fs.readFileSync(process.argv[2])), 'v1');"
                  "const runs = JSON.parse(process.argv[3]); const nt = JSON.parse(process.argv[4]); const out = {};"
                  "[{}, {minutes: 8}].forEach((st, v) => { const a = M.analyse(d, st);"
                  "for (let k = 1; k <= runs.length; k++) out[v + '-' + k] = { s: M.rehearsalSummary(a, runs.slice(0, k)), c: M.rehearsalCsv(a, runs.slice(0, k), nt) }; });"
                  "process.stdout.write(JSON.stringify(out));")
        res = subprocess.run(['node', '-e', script, os.path.join(ROOT, 'src', 'model.js'), path, json.dumps(runs), json.dumps(new_titles)],
                             capture_output=True, text=True, check=True)
        deck = model.read_pptx(open(path, 'rb').read(), 'v1')
        py = {}
        for v, st in enumerate(({}, {'minutes': 8})):
            a = model.analyse(deck, st)
            for k in range(1, len(runs) + 1):
                py['%d-%d' % (v, k)] = {'s': model.rehearsal_summary(a, runs[:k]), 'c': model.rehearsal_csv(a, runs[:k], new_titles)}
        self.assertEqual(json.loads(json.dumps(py)), json.loads(res.stdout))
        self.assertIn('against an 8:00 slot', py['1-1']['s']['advice'])
        self.assertIn('4,The UK market will be worth £420m by 2027,', py['0-1']['c'])


if __name__ == '__main__':
    unittest.main()
