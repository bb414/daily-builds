"""The Python companion must give the same answers as the browser model.

Runs the browser model under Node.js (tests/dump_model.js) and the Python port
(putting_you_through.dump) on the same files and compares what they decided:
files, cards, doubles, people, the summary and every export. A further check
covers what the dump does not reach: single functions on awkward input, and the
person's decisions, choices and edits with every export option.

Run from the repository root:
    python3 -m unittest discover -s tests -p 'test_*.py' -v
"""

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import putting_you_through as P  # noqa: E402
from putting_you_through.dates import UNREADABLE  # noqa: E402
from putting_you_through.dump import dump, to_json  # noqa: E402

NODE = shutil.which('node')
NO_NODE = 'Node.js is not installed, so the browser model cannot be run to compare against'

MAIN = ['samples/old-android-contacts.vcf', 'samples/outlook-contacts.csv', 'samples/rugby-squad-2026.xlsx', 'samples/google-contacts.csv']
AWKWARD = sorted('samples/awkward/' + n for n in os.listdir(os.path.join(ROOT, 'samples', 'awkward'))
                 if os.path.isfile(os.path.join(ROOT, 'samples', 'awkward', n)))


def first_difference(js, py, path='$'):
    """Where the two first differ: (path, js value, python value), or None."""
    if isinstance(js, bool) or isinstance(py, bool):
        return None if js is py else (path, js, py)
    if isinstance(js, (int, float)) and isinstance(py, (int, float)):
        return None if js == py else (path, js, py)
    if type(js) is not type(py):
        return (path, js, py)
    if isinstance(js, dict):
        for k in js:
            if k not in py:
                return (path + '.' + k, js[k], '(missing)')
            d = first_difference(js[k], py[k], path + '.' + k)
            if d:
                return d
        for k in py:
            if k not in js:
                return (path + '.' + k, '(missing)', py[k])
        return None
    if isinstance(js, list):
        for i, (a, b) in enumerate(zip(js, py)):
            d = first_difference(a, b, '%s[%d]' % (path, i))
            if d:
                return d
        if len(js) != len(py):
            return (path + ' (length)', len(js), len(py))
        return None
    return None if js == py else (path, js, py)


def _short(v, limit=400):
    text = json.dumps(v, ensure_ascii=False)
    return text if len(text) <= limit else text[:limit] + '...'


def _where(obj, path):
    """A little context for a path such as $.cards[12].phones[0][1]: the id or
    name of the card, person or file it sits in."""
    m = re.match(r'\$\.(cards|people|files)\[(\d+)\]', path)
    if not m:
        return ''
    item = obj.get(m.group(1), [])[int(m.group(2))]
    return ' (%s %s)' % (m.group(1)[:-1], item.get('id') or item.get('name'))


class _Agreement(unittest.TestCase):
    maxDiff = None

    def run_js(self, paths, country='GB'):
        proc = subprocess.run([NODE, os.path.join('tests', 'dump_model.js'), '--country', country] + paths, cwd=ROOT, capture_output=True)
        if proc.returncode:
            self.fail('the browser model failed under Node.js:\n' + proc.stderr.decode('utf-8', 'replace'))
        return proc.stdout.decode('utf-8')

    def run_py(self, paths, country='GB'):
        return to_json(dump([os.path.join(ROOT, p) for p in paths], country))

    def assert_agree(self, paths, country='GB'):
        js_text = self.run_js(paths, country)
        py_text = self.run_py(paths, country)
        js = json.loads(js_text)
        py = json.loads(py_text)
        diff = first_difference(js, py)
        if diff:
            path, a, b = diff
            self.fail('the Python port disagrees with the browser model on %s (country %s)\n'
                      'first difference at %s%s\n  browser: %s\n  python:  %s'
                      % (', '.join(paths), country, path, _where(js, path), _short(a), _short(b)))
        # Same objects; the JSON text should then be the same too.
        if js_text != py_text:
            at = next((i for i, (x, y) in enumerate(zip(js_text, py_text)) if x != y), min(len(js_text), len(py_text)))
            self.fail('same objects but the JSON text differs from character %d:\n  browser: %r\n  python:  %r'
                      % (at, js_text[max(0, at - 40):at + 40], py_text[max(0, at - 40):at + 40]))
        return js


@unittest.skipUnless(NODE, NO_NODE)
class TestDumpAgreement(_Agreement):

    def test_a_main_samples_together(self):
        out = self.assert_agree(MAIN)
        self.assertEqual(len(out['files']), 4)
        self.assertGreater(len(out['doubles']['groups']), 0)

    def test_b_awkward_files_together(self):
        self.assertTrue(AWKWARD)
        self.assert_agree(AWKWARD)

    def test_c_each_awkward_file_alone(self):
        for p in AWKWARD:
            with self.subTest(file=p):
                self.assert_agree([p])

    def test_d_template(self):
        self.assert_agree(['samples/template.csv'])

    def test_e_main_samples_as_czech(self):
        self.assert_agree(MAIN, 'CZ')


# ---------------------------------------------------------------------------
# Beyond the dump: single functions on awkward input, and the person's own
# decisions, choices and edits with every export option.

CALLS_JS = r"""
'use strict';
const { M } = require(process.argv[1]);
let input = '';
process.stdin.on('data', (d) => { input += d; });
process.stdin.on('end', () => {
  const calls = JSON.parse(input);
  const out = calls.map(([fn, args]) => {
    let r;
    args = args.map((a) => (a && a.bytes ? new Uint8Array(a.bytes) : a));
    try { r = M[fn].apply(null, args); } catch (e) { return { err: String(e.message) }; }
    if (r === undefined) return { r: '(undefined)' };
    if (r instanceof Uint8Array) return { r: Array.from(r) };
    if (fn === 'parseCSV') return { r: r, unclosed: !!r.unclosedQuote };
    return { r: r };
  });
  process.stdout.write(JSON.stringify(out));
});
"""

SCENARIO_JS = r"""
'use strict';
const { M, sample, SAMPLE_FILES } = require(process.argv[1]);
const plan = JSON.parse(process.argv[2]);
function run(state, style) {
  const files = SAMPLE_FILES.map((name, i) => ({ id: 'f' + (i + 1), name, result: M.readFile(name, sample(name)), country: plan.countries[i], label: plan.labels[i] }));
  return M.build(files, Object.assign({ phoneStyle: style }, state));
}
const first = run({}, 'national');
const g = first.doubles.groups, a = first.doubles.apart, merged = first.people.filter((p) => p.merged);
const decisions = {}, choices = {}, edits = {};
decisions[g[0].id] = { action: 'apart' };
decisions[g[1].id] = { action: 'merge', out: [g[1].cards[0]] };
if (a[0]) decisions[a[0].id] = { action: 'merge' };
choices[merged[0].id] = { name: 1, org: 1, bday: 1 };
choices[merged[3].id] = { name: 0, org: 5, bday: 9 };
// Edits go to people on one card that the decisions above leave alone.
const singles = first.people.filter((p) => !p.merged && !(a[0] && (p.id === a[0].a || p.id === a[0].b)));
edits[singles[0].id] = { omit: true };
edits[singles[4].id] = { given: 'Zed', family: 'Zulu' };
const withEmail = singles.slice(5).find((p) => p.emails.length);
edits[withEmail.id] = { emailFix: { [withEmail.emails[0].value]: 'Fixed.Person@Gmail.com' } };
const book = run({ decisions, choices, edits }, 'e164');
const out = { people: book.people.map((p) => ({ id: p.id, display: p.display, name: p.name, omit: p.omit, phones: p.phones.map((x) => x.value),
  emails: p.emails.map((x) => [x.value, x.key, x.status]), org: p.org, title: p.title, bday: M.isoDate(p.bday), nick: p.nick,
  alternatives: p.alternatives, problems: p.problems.map((x) => x.msg), cardIds: p.cardIds })), summary: book.summary, exports: [] };
plan.exports.forEach((o) => {
  const ex = M.exportPeople(book.people, o);
  out.exports.push({ notes: ex.notes, count: ex.count, files: ex.files.map((f) => [f.name, f.mime, Buffer.from(f.data).toString('base64')]) });
});
const back = M.readFile('back.csv', M.exportPeople(book.people, { dest: 'google' }).files[0].data);
const after = M.build([{ id: 'b1', name: 'back.csv', result: back, country: 'GB' }], {}).people
  .filter((p, i) => i % 9 !== 0).map((p, i) => (i % 7 === 0 ? Object.assign({}, p, { bday: null, org: '' }) : p));
out.compare = M.compareBooks(book.people.filter((p) => !p.omit), after);
process.stdout.write(JSON.stringify(out));
"""

CALLS = [
    ['parsePhone', [x, c]] for x in [
        '07700 900461', '7700900461', '0044 7700 900461', '+44 (0)20 7946 0000', '+44 (0) 7700 900461', '4.47700900461E+11', '4,47701E+11',
        '7.7009E+9', '123', '12', '999', '0161 496 0000 ext 123', '0161 496 0000 x12', '0161 496 0000 #4', 'mobile: 07700 900461', 'tel:+447700900461',
        'call me', '+44 7700 9004', '603 099 617', '+420 603 099 617', '00420603099617', '+65 9123 4567', '6123 4567', '(212) 555-0123',
        '011 44 20 7946 0000', '1 212 555 0123', '+1 212 555 0123', '+353 (0)85 555 0142', '+49 0151 55501234', '+999 1234 5678', '+7 912 345 67 89',
        '', '   ', '\u00a0+44\u00a07700\u00a0900461', '++44 7700 900461', '+44 7700 900461 / 07700 900462',
    ] for c in ['GB', 'CZ', 'US', 'SG', 'IE']
] + [
    ['splitPhones', [x]] for x in ['07700 900123 / 01632 960456', '07700 900123 or 0161', '07700 900123; 07700 900124, 07700 900125', 'a & b', '']
] + [
    ['parseDate', [x, o]] for x in [
        '01/04/1980', '04/13/1980', '--04-01', '--0401', '1604-07-22', '0/0/00', '00.00.0000', '1/1/4501', '31/02/1999', '29/02/2000', '29/02/1900',
        '4th April 1985', 'April 4th, 1985', 'Sept 3', 'Decimal 3', '12 OCT 1985', '12 AUGUST 1985', '1985-04-01T00:00:00Z', '15/6/85', '15/6/25',
        '19850401', '1985/4/1', '1799-01-01', 'soon', '---04-01', '1980-4-1', '',
    ] for o in ['', '1604', '1985']
] + [
    ['readEmail', [x]] for x in [
        'kate@gmial.com', 'anna@hotmail.co', '/o=ExchangeLabs/ou=Exchange/cn=Recipients/cn=kate', 'EX:/O=ORG/OU=X', 'Rob.Hartley+tag@GoogleMail.com',
        'Kate <kate@Example.COM>', 'x@example,com', 'not an email', 'mailto:eve@example.net;', '"q@example.org"', 'a@b', 'a@b.c', '@example.org',
        'x@@example.org', '  spaced@example.org  ',
    ]
] + [
    ['splitName', [x]] for x in [
        'HARTLEY, Robert', 'Ludwig van Beethoven', 'Dr Robert J. Hartley PhD', 'Robert Hartley, Jr.', 'Smith, Jr', 'Cher', 'Mr. and Mrs Smith',
        'de la Cruz, Maria', 'Anna  Maria   de  Souza', 'Hartley, Robert, James', '',
    ]
] + [
    [fn, [x]] for fn in ['recase', 'needsRecase', 'kinWord', 'tokens', 'fold'] for x in [
        'MACLEOD', "o'brien", "D\u2019ARCY", 'van der berg', 'VAN DER BERG', 'mcdonald', 'McDONALD', 'jj smith', 'mary-jane SMITH',
        'ji\u0159\u00ed nov\u00e1k', '\u0141UKASZ \u017b\u00d3\u0141W', 'Mum', 'My Dad', 'Nan mobile', 'Mum Smith', 'MUM WORK', 'henry iii', 'S\u00f8ren \u00c6rb\u00f8',
    ]
] + [
    ['jaroWinkler', [a, b]] for a, b in [('martha', 'marhta'), ('dixon', 'dicksonx'), ('jellyfish', 'smellyfish'), ('', 'a'), ('kate', 'katie'), ('robert', 'rob')]
] + [
    ['parseCSV', [x]] for x in [
        'a,b,c\r\n1,2,3\r\n', 'a;b;c\n"x;y";2;3\n', ' "lead",x\n', '"un,closed\nnext', 'd"e,f\n', '"a""b",c\r', 'a\tb\tc\n1\t2\t3', '', '\n\n',
    ]
] + [
    ['guessHeading', [x]] for x in [
        'E-mail Address', 'Work email', 'Mobile', 'Handynummer', 'Player No', 'Player #', 'Home Phone', 'Next of kin', 'Title', 'Job title', 'Post code',
        'DOB', 'Tags', 'Squad', 'Address line 2', 'Contact no', 'ID', 'no.', 'Nickname', 'Surname', 'First_name', 'Position', 'Role', '',
    ]
] + [
    ['b64Decode', [x]] for x in ['QQ==', 'QUJD', 'QUI', 'Q', 'a-b_', '!!', 'Q Q = =', '', 'SGVsbG8gd29ybGQ']
] + [
    ['qpDecodeBytes', [x]] for x in ['=C3=A9t=C3=A9', 'abc=', '=4', '=ZZx', 'caf\u00e9', 'a=3d=3D']
] + [
    ['qpEncode', [x]] for x in ['caf\u00e9 au lait ' * 6, 'plain ', 'x=y', '\u00e9' * 40]
] + [
    ['sameFirstName', [a, b]] for a, b in [('rob', 'constructor'), ('constructor', 'rob'), ('constructor', 'constructor'), ('rob', 'bob')]
] + [
    ['parseLdif', [x, 'tb.ldif']] for x in [
        'dn: cn=A B\nobjectclass: person\ngivenName: A\nsn: B\nbirthmonth: 04\nbirthday: 01\n',
        'dn: cn=C D\nobjectclass: person\ngivenName: C\nsn: D\nbirthyear: 1980\nbirthmonth: 4\nbirthday: 1\n',
        'dn: cn=E F\nobjectclass: person\ngivenName: E\nsn: F\nbirthyear: 1980\nbirthmonth: 4\n',
        'dn: cn=G H\nobjectclass: person\ncn: G H\nbirthmonth: x\nbirthday: 3\n',
    ]
] + [
    ['parseVCards', [x, 'x.vcf']] for x in [
        'BEGIN:VCARD\r\nVERSION:2.1\r\nN:;Ann;;;\r\nNOTE;ENCODING=quoted-printable;CHARSET=UTF-8:caf=C3=A9\r\nEND:VCARD\r\n',
        'BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Constructor Smith\r\nitem1.TEL:07700 900461\r\nconstructor.X-ABLabel:Odd\r\nEND:VCARD\r\n',
    ]
] + [
    ['readXlsx', [{'bytes': list(P.zip_store([
        {'name': 'xl/workbook.xml', 'data': b'<workbook><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>'},
        {'name': 'xl/_rels/workbook.xml.rels', 'data': b'<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'},
        {'name': 'xl/worksheets/sheet1.xml', 'data': b'<worksheet><sheetData>' + rows + b'</sheetData></worksheet>'},
        {'name': 'xl/sharedStrings.xml', 'data': b'<sst><si/><si><t>Name</t></si><si><t>Mobile</t></si><si><t>Ann Lee</t></si></sst>'}]))}]]
    for rows in [
        b'<row r="1"><c r="A1" t="s"><v>1</v></c><c r="B1" t="s"><v>2</v></c></row><row r="2" ht="20"/><row r="3"><c r="A3" t="s"><v>3</v></c></row>',
        b'<row r="1"/><row r="2"/><row r="4"><c r="A4" t="s"><v>0</v></c><c r="C4" t="s"><v>3</v></c></row><row/>',
    ]
]

EXPORTS = [
    {'dest': 'iphone', 'split': 'each'}, {'dest': 'android', 'split': 7}, {'dest': 'oldphone', 'phoneStyle': 'national', 'home': 'CZ'},
    {'dest': 'vcard4', 'extraLabel': 'Imported', 'fileName': 'mine.txt'}, {'dest': 'outlook', 'include': {'work': False, 'notes': False}},
    {'dest': 'google', 'include': {'addresses': False, 'websites': False, 'labels': False}, 'extraLabel': 'X'}, {'dest': 'csv', 'phoneStyle': 'e164'},
    {'dest': 'sheet'}, {'dest': 'oldphone', 'include': {'photos': True}}, {'dest': 'nowhere', 'include': {'nicknames': False, 'birthdays': False}},
]
PLAN = {'countries': ['GB', 'GB', 'GB', 'CZ'], 'labels': ['', '', 'Rugby', ''], 'exports': EXPORTS}

PY_FUNCTIONS = {
    'parsePhone': P.parse_phone, 'splitPhones': P.split_phones, 'parseDate': P.parse_date, 'readEmail': P.read_email, 'splitName': P.split_name,
    'recase': P.recase, 'needsRecase': P.needs_recase, 'kinWord': P.kin_word, 'tokens': P.tokens, 'fold': P.fold, 'jaroWinkler': P.jaro_winkler,
    'parseCSV': P.parse_csv, 'guessHeading': P.guess_heading, 'b64Decode': P.b64_decode, 'qpDecodeBytes': P.qp_decode_bytes, 'qpEncode': P.qp_encode,
    'sameFirstName': P.same_first_name, 'parseLdif': P.parse_ldif, 'parseVCards': P.parse_vcards, 'readXlsx': P.read_xlsx,
}

REIMPORT_JS = r"""
'use strict';
const { M, sampleBook } = require(process.argv[1]);
const { book } = sampleBook();
const ex = M.exportPeople(book.people, { dest: process.argv[2] });
const back = M.readFile(ex.files[0].name, ex.files[0].data);
const after = M.build([{ id: 'b1', name: ex.files[0].name, result: back, country: 'GB' }], {}).people.filter((p) => p.display !== process.argv[3]);
process.stdout.write(JSON.stringify(M.compareBooks(book.people.filter((p) => !p.omit), after)));
"""


def python_reimport(dest, gone):
    names = ['old-android-contacts.vcf', 'outlook-contacts.csv', 'rugby-squad-2026.xlsx', 'google-contacts.csv']
    files = []
    for i, n in enumerate(names):
        with open(os.path.join(ROOT, 'samples', n), 'rb') as fh:
            files.append({'id': 'f%d' % (i + 1), 'name': n, 'result': P.read_file(n, fh.read()), 'country': 'GB', 'label': ''})
    book = P.build(files, {})
    f = P.export_people(book['people'], {'dest': dest})['files'][0]
    back = P.read_file(f['name'], f['data'])
    after = [p for p in P.build([{'id': 'b1', 'name': f['name'], 'result': back, 'country': 'GB'}], {})['people'] if p['display'] != gone]
    return P.compare_books([p for p in book['people'] if not p['omit']], after)


def python_scenario():
    names = ['old-android-contacts.vcf', 'outlook-contacts.csv', 'rugby-squad-2026.xlsx', 'google-contacts.csv']
    data = {}
    for n in names:
        with open(os.path.join(ROOT, 'samples', n), 'rb') as fh:
            data[n] = fh.read()

    def run(state, style):
        files = [{'id': 'f%d' % (i + 1), 'name': n, 'result': P.read_file(n, data[n]), 'country': PLAN['countries'][i], 'label': PLAN['labels'][i]}
                 for i, n in enumerate(names)]
        st = {'phoneStyle': style}
        st.update(state)
        return P.build(files, st)

    first = run({}, 'national')
    g, a = first['doubles']['groups'], first['doubles']['apart']
    merged = [p for p in first['people'] if p['merged']]
    decisions = {g[0]['id']: {'action': 'apart'}, g[1]['id']: {'action': 'merge', 'out': [g[1]['cards'][0]]}}
    if a:
        decisions[a[0]['id']] = {'action': 'merge'}
    choices = {merged[0]['id']: {'name': 1, 'org': 1, 'bday': 1}, merged[3]['id']: {'name': 0, 'org': 5, 'bday': 9}}
    # Edits go to people on one card that the decisions above leave alone.
    singles = [p for p in first['people'] if not p['merged'] and not (a and p['id'] in (a[0]['a'], a[0]['b']))]
    edits = {singles[0]['id']: {'omit': True}, singles[4]['id']: {'given': 'Zed', 'family': 'Zulu'}}
    with_email = next(p for p in singles[5:] if p['emails'])
    edits[with_email['id']] = {'emailFix': {with_email['emails'][0]['value']: 'Fixed.Person@Gmail.com'}}
    book = run({'decisions': decisions, 'choices': choices, 'edits': edits}, 'e164')
    out = {'people': [{'id': p['id'], 'display': p['display'], 'name': p['name'], 'omit': p['omit'], 'phones': [x['value'] for x in p['phones']],
                       'emails': [[x['value'], x['key'], x['status']] for x in p['emails']], 'org': p['org'], 'title': p['title'],
                       'bday': P.iso_date(p['bday']), 'nick': p['nick'], 'alternatives': p['alternatives'], 'problems': [x['msg'] for x in p['problems']],
                       'cardIds': p['cardIds']} for p in book['people']],
           'summary': book['summary'], 'exports': []}
    for o in EXPORTS:
        ex = P.export_people(book['people'], o)
        out['exports'].append({'notes': ex['notes'], 'count': ex['count'],
                               'files': [[f['name'], f['mime'], base64.b64encode(f['data']).decode('ascii')] for f in ex['files']]})
    back = P.read_file('back.csv', P.export_people(book['people'], {'dest': 'google'})['files'][0]['data'])
    after = [p for i, p in enumerate(P.build([{'id': 'b1', 'name': 'back.csv', 'result': back, 'country': 'GB'}], {})['people']) if i % 9 != 0]
    after = [dict(p, bday=None, org='') if i % 7 == 0 else p for i, p in enumerate(after)]
    out['compare'] = P.compare_books([p for p in book['people'] if not p['omit']], after)
    return out


@unittest.skipUnless(NODE, NO_NODE)
class TestBeyondTheDump(_Agreement):

    def test_single_functions_on_awkward_input(self):
        proc = subprocess.run([NODE, '-e', CALLS_JS, os.path.join(ROOT, 'tests', 'load_model.js')], input=json.dumps(CALLS).encode('utf-8'),
                              cwd=ROOT, capture_output=True)
        if proc.returncode:
            self.fail(proc.stderr.decode('utf-8', 'replace'))
        js = json.loads(proc.stdout)
        self.assertEqual(len(js), len(CALLS))
        for (fn, args), want in zip(CALLS, js):
            try:
                r = PY_FUNCTIONS[fn](*[bytes(a['bytes']) if isinstance(a, dict) and 'bytes' in a else a for a in args])
                if r is UNREADABLE:
                    got = {'r': '(undefined)'}
                elif fn == 'parseCSV':
                    got = {'r': [list(x) for x in r], 'unclosed': r.unclosed_quote}
                elif isinstance(r, bytes):
                    got = {'r': list(r)}
                else:
                    got = {'r': r}
            except Exception as e:  # noqa: BLE001 - reported as a disagreement
                got = {'err': repr(e)}
            got = json.loads(json.dumps(got))
            diff = first_difference(want, got)
            if diff:
                self.fail('%s(%s) disagrees at %s\n  browser: %s\n  python:  %s'
                          % (fn, ', '.join(_short(a, 80) for a in args), diff[0], _short(diff[1]), _short(diff[2])))

    def test_compare_books_after_a_reimport_with_robert_hartley_removed(self):
        for dest in ['iphone', 'google', 'outlook']:
            with self.subTest(dest=dest):
                proc = subprocess.run([NODE, '-e', REIMPORT_JS, os.path.join(ROOT, 'tests', 'load_model.js'), dest, 'Robert Hartley'],
                                      cwd=ROOT, capture_output=True)
                if proc.returncode:
                    self.fail(proc.stderr.decode('utf-8', 'replace'))
                js = json.loads(proc.stdout)
                py = json.loads(to_json(python_reimport(dest, 'Robert Hartley')))
                diff = first_difference(js, py)
                if diff:
                    self.fail('first difference at %s\n  browser: %s\n  python:  %s' % (diff[0], _short(diff[1]), _short(diff[2])))
                self.assertIn('Robert Hartley', [m['display'] for m in py['missing']])
                self.assertNotIn('Robert Hartley', [c['display'] for c in py['changed']])

    def test_decisions_choices_edits_and_every_export_option(self):
        proc = subprocess.run([NODE, '-e', SCENARIO_JS, os.path.join(ROOT, 'tests', 'load_model.js'), json.dumps(PLAN)], cwd=ROOT, capture_output=True)
        if proc.returncode:
            self.fail(proc.stderr.decode('utf-8', 'replace'))
        js = json.loads(proc.stdout)
        py = json.loads(to_json(python_scenario()))
        diff = first_difference(js, py)
        if diff:
            self.fail('first difference at %s\n  browser: %s\n  python:  %s' % (diff[0], _short(diff[1]), _short(diff[2])))
        # The scenario really did change things.
        self.assertTrue(any(p['omit'] for p in py['people']))
        self.assertTrue(any(p['display'] == 'Zed Zulu' for p in py['people']))
        self.assertGreater(len(py['exports'][0]['files']), 100)   # one file per person
        self.assertTrue(py['compare']['missing'])
        self.assertTrue(any(e[0] == 'Fixed.Person@gmail.com' for p in py['people'] for e in p['emails']))
        self.assertTrue(any(len(p['alternatives']['names']) > 1 for p in py['people'] if p['alternatives']))


if __name__ == '__main__':
    unittest.main()
