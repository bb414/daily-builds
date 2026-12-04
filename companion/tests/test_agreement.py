"""The Python model must give the same answers as the JavaScript one.

Node runs src/model (through tools/build.js) on the sample project, on each file
in data/messy as a project of its own, and on the invented edge-case projects;
Python runs the port on the same text. The digests must match as JSON, the
exported files must match byte for byte, and so must the whole run result.
Skipped when Node is not installed.
"""

import json
import random
import unittest

import base64
import os

import support
from support import M
import edge_projects
import workbooks

NODE_SCRIPT = r"""
(async function () {
const out = { projects: {} };
input.projects.forEach(function (item) {
  const r = S.run(item.project, { asOf: item.asOf });
  const years = {};
  let ev = [];
  r.yearList.forEach(function (y) {
    years[y] = { computation: S.computationCSV(r.match.disposals, y), summary: S.summaryText(r, y) };
    ev = ev.concat(S.remindersFor(r, y));
  });
  ev = ev.concat(S.planReminders(r));
  out.projects[item.label] = {
    digest: S.digest(r), run: r, roundTrip: S.readProject(S.projectFile(item.project)),
    readiness: r.yearList.concat(['1999-00']).map(function (y) { return S.readiness(r, y); }), coverage: S.coverage(r.reads),
    exports: { computation: S.computationCSV(r.match.disposals), pool: S.poolCSV(r.match), ledger: S.ledgerCSV(r.ledger), ledgerMatch: S.ledgerCSV(r.ledger, r.match),
      template: S.templateCSV(),
      ics: S.icsFile(ev, '20261204T000000Z'), icsDefault: S.icsFile(ev), project: S.projectFile(item.project), years: years,
      explain: r.match.disposals.map(function (d) { return d.matches.map(function (m) { return S.explainMatch(d, m); }); }),
      explainText: r.match.disposals.map(function (d) { return d.matches.map(function (m) { return S.explainMatchText(d, m); }); }),
      headline: [S.headline(r, true), S.headline(r, false)] }
  };
});
out.numbers = input.values.map(function (v) {
  return [v.toFixed(0), v.toFixed(1), v.toFixed(2), v.toFixed(8), String(v), Math.round(v), S.fmtMoney(v), S.fmtMoney(v, { whole: true }), S.fmtQty(v), S.r2(v), S.r8(v)];
});
out.amounts = input.amounts.map(function (s) {
  return [S.parseAmount(s), S.parseAmount(s, { full: true }), S.parseAmount(s, { decimalComma: true }), S.parseAmount(s, { allowDecimalComma: true })];
});
out.dates = input.dates.map(function (s) { return [S.parseDate(s), S.parseDate(s, 'mdy')]; });
out.isoDates = input.isoDates.map(function (s) {
  return [S.taxYearOf(s), S.addDays(s, 30), S.addDays(s, -400), S.dayNum(s), S.longDate(s), S.shortDate(s), S.filingDeadline(S.taxYearOf(s))];
});
out.names = input.names.map(function (p) { return S.nameSimilarity(p[0], p[1]); });
out.cgt = input.cgt.map(function (c) { return S.cgtDue(S.RULES[c[4]], c[0], c[1], c[2], c[3]); });
out.sfg = input.sfg.map(function (c) { return S.sharesForGain(c[0], c[1], c[2], c[3], c[4]); });
out.projectTexts = input.projectTexts.map(function (t) { return S.readProject(t); });
out.csv = input.csvTexts.map(function (t) { return [S.sniffDelimiter(t), S.parseCSV(t)]; });
// Workbooks: the sheets as CSV (or the error), and the sheets run as a project.
out.workbooks = [];
for (const w of input.workbooks) {
  const bytes = Buffer.from(w.b64, 'base64');
  const item = { isZip: S.isZip(bytes) };
  try {
    const sheets = await S.xlsxToCsv(bytes);
    item.sheets = sheets;
    const project = { files: sheets.map(function (s) { return { name: S.sheetFileName(w.name, s.sheet, sheets.length), text: s.csv }; }) };
    const r = S.run(project, { asOf: input.asOf });
    item.digest = S.digest(r); item.headline = S.headline(r, false); item.ledger = S.ledgerCSV(r.ledger, r.match);
  } catch (e) { item.error = e.message; }
  out.workbooks.push(item);
}
out.sheetNames = input.sheetNames.map(function (a) { return S.sheetFileName(a[0], a[1], a[2]); });
process.stdout.write(JSON.stringify(out));
})();
"""

AMOUNTS = ['£1,234.56', '(12.50)', '12.50-', '-£3', '£-3', 'USD 1,000', '1,000 USD', '123.4p', '12p', 'GBX 5', '1.234,56', '1,5', '12,345',
           '1,23', '€7', '¥100', '$ 9.99', 'n/a', 'N/A', '-', '', '  4 500 ', '1e3', '.5', '5.', 'abc', '£', '"12"', '0', '-0', 'GBP',
           '12.5 p', '1.000.000,25', '3,4567', 'apple', '(£1,000.00)', '12 USD-', '\u00a01\u00a0234']
DATES = ['2024-04-05', '2024/4/6', '2024.12.31 10:00', '20240105', '20240105;x', '05/04/2024', '04/05/2024', '13/01/24', '01/13/24',
         '5 April 2024', '5th Apr 2024', '6-Apr-24', 'Apr 6, 2024', 'Monday, April 8 2024', 'Sept 9, 2024', '31/02/2024', '29/02/2024',
         '29/02/2023', '1989-12-31', '2101-01-01', '"2024-04-05"', 'sometime in March', '', '2024-04-05T10:00:00Z', '06 Jan 70', '06 Jan 69']
ISO_DATES = ['2024-04-05', '2024-04-06', '2025-01-31', '2024-02-29', '2000-03-01', '2026-12-04', '2099-12-31', '2019-04-06']
NAMES = [('Fenwick Water plc', 'FENWICK WATER PLC ORD 50P'), ('Example Holdings', 'Example Holdings plc'), ('The Constructor Co', 'Constructor Group'),
         ('A B C', 'A B'), ('', 'x'), ('S&P 500 ETF', 'S&P 500 UCITS ETF Acc'), ('Meridian Global Index', 'Meridian Global Equity Index Fund Acc')]
CGT = [(5000, 0, 3000, 10000, '2025-26'), (20000, 0, 3000, 16270, '2025-26'), (10000, 8000, 5000, 6000, '2024-25'), (0, 8000, 3000, 0, '2024-25'),
       (3000, 4000, 9000, 1000, '2024-25'), (12000, 500, 3000, 37700, '2024-25'), (100, 100, 0, 50, '2024-25'), (5000, 0, 1000, 0, '2019-20')]
SFG = [({'qty': 100, 'avg': 2, 'cls': 'share'}, 3, 50, 0, 0), ({'qty': 100, 'avg': 2, 'cls': 'share'}, 3, 500, 5, 0.01),
       ({'qty': 0.5, 'avg': 20000, 'cls': 'crypto'}, 50000, 3000, 2, 0), ({'qty': 10, 'avg': 5, 'cls': 'share'}, 4, 3000, 0, 0),
       ({'qty': 10, 'avg': 5, 'cls': 'share'}, 0, 3000, 0, 0), ({'qty': 10, 'avg': 5, 'cls': 'share'}, '7', 3000, '1', '')]
PROJECT_TEXTS = ['{x', '[]', '{"kind":"section-104-project"}', '\ufeff{"kind":"section-104-project","files":[{"name":"a","text":"b"},{"name":1},null]}',
                 '{"kind":"section-104-project","files":[],"manual":0,"person":[],"saved":"2026"}', 'NaN', '{"kind":"section-104-project","files":[],"x":NaN}']
SHEET_NAMES = [('book.xlsx', 'Sheet1', 1), ('Book.XLSX', 'Trades', 2), ('old.xls', 'A', 3), ('notes.csv', 'X', 2), ('a.xlsx.xlsx', 'B', 1)]
CSV_TEXTS = ['a,b\r\n1,"2\r\n3"\r\n', 'a;b;c\n1;2;3\n', 'a\tb\n1\t2\n', 'a|b\n"x|y"|z', '"unterminated,1\n2', '', '\ufeffa,b\n', 'x,"a""b",c']


def number_values():
    rnd = random.Random(104)
    vals = [0.0, -0.0, 0.5, 1.5, 2.5, -2.5, 1.005, 2.675, 1.45, 0.125, 1e21, 1e-7, 123456789.125, 0.1 + 0.2, 1234567.891, -0.004, 4.35, 8.345,
            1.0049999999999999, 0.49999999999999994, 2 ** 53, 1e-10, 99.995, 12345.675, 0.045]
    for _ in range(600):
        k = rnd.random()
        if k < 0.4:
            vals.append(round(rnd.uniform(-1e6, 1e6), rnd.randint(0, 6)))
        elif k < 0.7:
            vals.append(rnd.randint(-10 ** 7, 10 ** 7) / rnd.choice([100, 1000, 8, 3, 7, 1e4, 1e8]))
        else:
            vals.append(rnd.uniform(-1, 1) * 10 ** rnd.randint(-9, 15))
    return vals


@unittest.skipUnless(support.node_available(), 'Node and tools/build.js are needed to compare with the JavaScript model')
class AgreementTest(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        projects = [('sample', support.sample_project())]
        projects += [('messy/' + n, p) for n, p in support.messy_projects()]
        for label, p in edge_projects.projects():
            p = dict(p, asOf=edge_projects.AS_OF)
            projects.append((label, p))
        cls.projects = projects
        cls.values = number_values()
        with open(os.path.join(support.MESSY, 'broker-download.xlsx'), 'rb') as fh:
            cls.workbooks = [('broker-download.xlsx', fh.read())] + [(label + '.xlsx', data) for label, data in workbooks.cases()]
        payload = {'projects': [{'label': l, 'project': p, 'asOf': p['asOf']} for l, p in projects], 'values': cls.values,
                   'amounts': AMOUNTS, 'dates': DATES, 'isoDates': ISO_DATES, 'names': NAMES, 'cgt': CGT, 'sfg': SFG,
                   'projectTexts': PROJECT_TEXTS, 'csvTexts': CSV_TEXTS, 'asOf': support.AS_OF, 'sheetNames': SHEET_NAMES,
                   'workbooks': [{'name': n, 'b64': base64.b64encode(d).decode('ascii')} for n, d in cls.workbooks]}
        cls.js = support.run_node(NODE_SCRIPT, payload)
        cls.py = {}
        for label, p in projects:
            cls.py[label] = M.run(p, p['asOf'])

    def py_exports(self, label, project):
        r = self.py[label]
        years, ev = {}, []
        for y in r.yearList:
            years[y] = {'computation': M.computation_csv(r.match.disposals, y), 'summary': M.summary_text(r, y)}
            ev += M.reminders_for(r, y)
        ev += M.plan_reminders(r)
        return {'computation': M.computation_csv(r.match.disposals), 'pool': M.pool_csv(r.match), 'ledger': M.ledger_csv(r.ledger),
                'ledgerMatch': M.ledger_csv(r.ledger, r.match),
                'template': M.template_csv(), 'ics': M.ics_file(ev, '20261204T000000Z'), 'icsDefault': M.ics_file(ev),
                'project': M.project_file(M.to_o(project)), 'years': years,
                'explain': [[M.explain_match(d, m) for m in d.matches] for d in r.match.disposals],
                'explainText': [[M.explain_match_text(d, m) for m in d.matches] for d in r.match.disposals],
                'headline': [M.headline(r, True), M.headline(r, False)]}

    def assertSameJson(self, py, js, what):
        diffs = support.differences(py, js)
        self.assertEqual(diffs, [], '%s differs:\n  %s' % (what, '\n  '.join(diffs)))

    def check_digest(self, label):
        py = json.loads(json.dumps(M.digest(self.py[label])))
        self.assertSameJson(py, self.js['projects'][label]['digest'], 'digest for ' + label)

    def check_exports(self, label, project):
        py = self.py_exports(label, project)
        js = self.js['projects'][label]['exports']
        for key in ['computation', 'pool', 'ledger', 'ledgerMatch', 'template', 'ics', 'icsDefault', 'project']:
            self.assertEqual(py[key], js[key], '%s: %s differs from the JavaScript' % (label, key))
        self.assertEqual(sorted(py['years']), sorted(js['years']))
        for y in py['years']:
            self.assertEqual(py['years'][y]['computation'], js['years'][y]['computation'], '%s: computation for %s' % (label, y))
            self.assertEqual(py['years'][y]['summary'], js['years'][y]['summary'], '%s: summary for %s' % (label, y))
        self.assertEqual(py['explain'], js['explain'])
        self.assertEqual(py['explainText'], js['explainText'])
        self.assertEqual(py['headline'], js['headline'], label + ': headline differs')
        rt = support.normalise(support.as_json(M.read_project(M.project_file(M.to_o(project)))))
        self.assertSameJson(rt, support.normalise(self.js['projects'][label]['roundTrip']), label + ': project file read back')

    def check_run(self, label):
        py = support.normalise(support.as_json(self.py[label]))
        js = support.normalise(self.js['projects'][label]['run'])
        self.assertSameJson(py, js, 'whole run result for ' + label)

    # ---- The acceptance test: digests ----

    def test_sample_digest(self):
        self.check_digest('sample')
        d = self.js['projects']['sample']['digest']
        self.assertGreater(d['counts']['disposals'], 0)

    def test_messy_digests(self):
        for label, _ in self.projects:
            if label.startswith('messy/'):
                with self.subTest(file=label):
                    self.check_digest(label)

    def test_edge_project_digests(self):
        for label, _ in self.projects:
            if label.startswith('edge-'):
                with self.subTest(project=label):
                    self.check_digest(label)

    # ---- Exports, byte for byte ----

    def test_sample_exports(self):
        self.check_exports('sample', dict(self.projects)['sample'])

    def test_messy_and_edge_exports(self):
        for label, project in self.projects:
            if label != 'sample':
                with self.subTest(project=label):
                    self.check_exports(label, project)

    def test_headline(self):
        for label, _ in self.projects:
            if label == 'sample' or label.startswith('edge-') or label.startswith('fix-'):
                with self.subTest(project=label):
                    js = self.js['projects'][label]['exports']['headline']
                    self.assertEqual([M.headline(self.py[label], True), M.headline(self.py[label], False)], js)
        self.assertTrue(self.js['projects']['sample']['exports']['headline'][0].startswith("For the sample investor's 2025-26 tax year"))

    def test_workbooks(self):
        for (name, data), js in zip(self.workbooks, self.js['workbooks']):
            with self.subTest(workbook=name):
                self.assertEqual(M.is_zip(data), js['isZip'])
                try:
                    sheets = M.xlsx_to_csv(data)
                except M.XlsxError as e:
                    self.assertEqual(str(e), js.get('error'))
                    continue
                self.assertNotIn('error', js)
                self.assertEqual([(s.sheet, s.csv) for s in sheets], [(s['sheet'], s['csv']) for s in js['sheets']])
                project = {'files': [{'name': M.sheet_file_name(name, s.sheet, len(sheets)), 'text': s.csv} for s in sheets]}
                r = M.run(project, support.AS_OF)
                self.assertSameJson(json.loads(json.dumps(M.digest(r))), js['digest'], 'digest of the sheets of ' + name)
                self.assertEqual(M.headline(r, False), js['headline'])
                self.assertEqual(M.ledger_csv(r.ledger, r.match), js['ledger'])
        self.assertEqual([s['sheet'] for s in self.js['workbooks'][0]['sheets']], ['Transactions', 'Holdings'])
        self.assertEqual([M.sheet_file_name(*a) for a in SHEET_NAMES], self.js['sheetNames'])

    def test_readiness_and_coverage(self):
        for label, _ in self.projects:
            with self.subTest(project=label):
                r = self.py[label]
                py = [support.as_json(M.readiness(r, y)) for y in r.yearList + ['1999-00']]
                self.assertSameJson(support.normalise(py), support.normalise(self.js['projects'][label]['readiness']), 'readiness for ' + label)
                self.assertSameJson(support.as_json(M.coverage(r.reads)), self.js['projects'][label]['coverage'], 'coverage for ' + label)
        sample = self.js['projects']['sample']['readiness']
        self.assertTrue(all(x['total'] > 0 for x in sample[:-1]) and sample[-1]['total'] == 0)

    # ---- Everything else the run returns ----

    def test_whole_run_results(self):
        for label, _ in self.projects:
            with self.subTest(project=label):
                self.check_run(label)

    # ---- The building blocks, on many inputs ----

    def test_number_formatting(self):
        for v, js in zip(self.values, self.js['numbers']):
            py = [M.to_fixed(v, 0), M.to_fixed(v, 1), M.to_fixed(v, 2), M.to_fixed(v, 8), M.js_str(v), M.js_round(v),
                  M.fmt_money(v), M.fmt_money(v, whole=True), M.fmt_qty(v), M.r2(v), M.r8(v)]
            with self.subTest(value=repr(v)):
                self.assertEqual(py[:5], js[:5])
                self.assertEqual(py[6:9], js[6:9])
                for a, b in zip([py[5]] + py[9:], [js[5]] + js[9:]):
                    self.assertEqual(float(a), float(b))

    def test_parse_amount(self):
        for s, js in zip(AMOUNTS, self.js['amounts']):
            py = [M.parse_amount(s), M.parse_amount(s, full=True), M.parse_amount(s, decimal_comma=True), M.parse_amount(s, allow_decimal_comma=True)]
            with self.subTest(text=s):
                self.assertSameJson(json.loads(json.dumps(py)), js, 'parse_amount(%r)' % s)

    def test_dates(self):
        for s, js in zip(DATES, self.js['dates']):
            with self.subTest(text=s):
                self.assertEqual([M.parse_date(s), M.parse_date(s, 'mdy')], js)
        for s, js in zip(ISO_DATES, self.js['isoDates']):
            ty = M.tax_year_of(s)
            py = [ty, M.add_days(s, 30), M.add_days(s, -400), M.day_num(s), M.long_date(s), M.short_date(s), M.filing_deadline(ty)]
            with self.subTest(date=s):
                self.assertSameJson(py, js, 'date helpers for ' + s)

    def test_name_similarity(self):
        for (a, b), js in zip(NAMES, self.js['names']):
            self.assertAlmostEqual(M.name_similarity(a, b), js, places=12, msg='%r and %r' % (a, b))

    def test_cgt_due_and_shares_for_gain(self):
        for c, js in zip(CGT, self.js['cgt']):
            self.assertSameJson(support.as_json(M.cgt_due(M.RULES[c[4]], c[0], c[1], c[2], c[3])), js, 'cgt_due%r' % (c,))
        for c, js in zip(SFG, self.js['sfg']):
            py = M.shares_for_gain(M.to_o(c[0]), c[1], c[2], c[3], c[4])
            self.assertSameJson(support.normalise(support.as_json(py)), support.normalise(js), 'shares_for_gain%r' % (c,))

    def test_read_project_and_csv(self):
        for t, js in zip(PROJECT_TEXTS, self.js['projectTexts']):
            self.assertSameJson(support.normalise(support.as_json(M.read_project(t))), support.normalise(js), 'read_project(%r)' % t)
        for t, js in zip(CSV_TEXTS, self.js['csv']):
            self.assertSameJson([M.sniff_delimiter(t), support.as_json(M.parse_csv(t))], js, 'CSV parse of %r' % t)


if __name__ == '__main__':
    unittest.main()
