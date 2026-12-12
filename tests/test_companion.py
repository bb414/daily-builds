"""Tests for the Python companion: the port of the model (tax codes, PAYE, NI,
loans, pensions, minimum wage, the readers, the checks and the year), the PDF
reader, and every command of the command line.

Run from the repository root:  python -m unittest discover -s tests -p "test_*.py"
"""
import contextlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'companion'))

import paidright as M  # noqa: E402
from paidright import cli, inputs, pdftext, report  # noqa: E402
from paidright.jscompat import js_json, js_round, js_trim, jsre, json_parse, num_str, sum_left, test, to_fixed, \
    truthy  # noqa: E402

EM_DASH = '\u2014'


def read(rel):
    with open(os.path.join(ROOT, rel), encoding='utf-8') as f:
        return f.read()


def _read(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


def load_pdf_maker():
    spec = importlib.util.spec_from_file_location('make_pdf_sample', os.path.join(ROOT, 'samples', 'make_pdf_sample.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PDF_MAKER = load_pdf_maker()
SETUP = json.loads(read('samples/jordan-setup.json'))


def sample_files():
    files = []
    for sub in ('payslips', 'shifts'):
        for name in sorted(os.listdir(os.path.join(ROOT, 'samples', sub))):
            files.append({'name': name, 'text': read(os.path.join('samples', sub, name))})
    return files


def sample_project():
    return M.build_project(SETUP, sample_files())['project']


def run_cli(*args):
    """Run a command in-process: (exit code, standard output, standard error)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(args))
        except SystemExit as e:
            code = e.code
    return code, out.getvalue(), err.getvalue()


def text_pdf(pages, font_extra='', content_filter=None):
    """A simple PDF with one text page per entry (each a list of (x, y, text))."""
    pdf = PDF_MAKER.PdfWriter()
    catalog = pdf.add('<< /Type /Catalog /Pages 2 0 R >>')
    kids = ' '.join('%d 0 R' % (4 + 2 * i) for i in range(len(pages)))
    pdf.add('<< /Type /Pages /Kids [%s] /Count %d /Resources << /Font << /F1 3 0 R >> >> >>' % (kids, len(pages)))
    pdf.add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding' + font_extra + ' >>')
    for runs in pages:
        page = len(pdf.objects) + 1
        pdf.add('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents %d 0 R >>' % (page + 1))
        body = b'\n'.join(b'BT /F1 10 Tf %d %d Td %s Tj ET' % (x, y, PDF_MAKER.pdf_string(t)) for x, y, t in runs)
        if content_filter == 'hex':
            pdf.stream('/Filter /ASCIIHexDecode', body.hex().encode() + b'>', compress=False)
        else:
            pdf.stream('', body)
    return pdf.write(catalog)


# --------------------------------------------------------------------------
# JavaScript behaviour
# --------------------------------------------------------------------------
class JsCompatTest(unittest.TestCase):
    def test_math_round_rounds_halves_up(self):
        self.assertEqual(js_round(2.5), 3)
        self.assertEqual(js_round(-2.5), -2)
        self.assertEqual(js_round(0.49999999999999994), 0)
        self.assertEqual(js_round(1.005 * 100), 100)  # 100.49999999999999 in binary
        self.assertEqual(js_round(16.5 * 1150), 18975)
        self.assertIsInstance(js_round(3.7), int)

    def test_numbers_print_as_javascript_prints_them(self):
        for value, text in [(50.0, '50'), (16.5, '16.5'), (0.1 + 0.2, '0.30000000000000004'), (1e-7, '1e-7'),
                            (0.000001, '0.000001'), (1e21, '1e+21'), (123456789.125, '123456789.125'), (-3.5, '-3.5'),
                            (-0.0, '0'), (12.07, '12.07'), (8, '8'), (185 / 100, '1.85'), (2.5e-8, '2.5e-8')]:
            self.assertEqual(num_str(value), text, value)

    def test_to_fixed_uses_the_exact_binary_value(self):
        self.assertEqual(to_fixed(1.005, 2), '1.00')
        self.assertEqual(to_fixed(0.125, 2), '0.13')
        self.assertEqual(to_fixed(-0.001, 2), '-0.00')
        self.assertEqual(to_fixed(-0.0, 2), '0.00')
        self.assertEqual(to_fixed(1234.5, 2), '1234.50')
        self.assertEqual(M.plain(-13220), '-132.20')

    def test_trim_and_whitespace_follow_javascript(self):
        self.assertEqual(js_trim('\ufeff\xa0 pay \u2028'), 'pay')
        self.assertEqual(js_trim('\x1cpay'), '\x1cpay')  # Python's strip() would remove it
        self.assertTrue(test(jsre(r'^\s$'), '\ufeff'))
        self.assertFalse(test(jsre(r'^\s$'), '\x1c'))
        self.assertEqual(M.clean('  Basic\xa0\xa0pay \t 12 '), 'Basic pay 12')

    def test_regular_expressions_follow_javascript(self):
        self.assertFalse(test(jsre(r'^\d+$'), '12\n'))  # Python's $ would match before the newline
        self.assertFalse(test(jsre(r'^a.b$'), 'a\u2028b'))
        self.assertFalse(test(jsre(r'^\d$'), '\u0663'))  # an Arabic-Indic digit is not \d in JavaScript
        self.assertTrue(test(jsre(r'^tax$', 'i'), 'TAX'))
        self.assertFalse(test(jsre(r'^k$', 'i'), '\u212a'))  # the Kelvin sign is not k
        self.assertTrue(test(jsre(r'[^a-z]x', 'i'), ' X'))

    def test_truthiness_and_left_to_right_sums(self):
        self.assertTrue(truthy([]))
        self.assertTrue(truthy({}))
        self.assertFalse(truthy(0))
        self.assertFalse(truthy(''))
        self.assertFalse(truthy(float('nan')))
        self.assertEqual(sum_left([0.1] * 10), 0.9999999999999999)

    def test_json_layout_matches_json_stringify(self):
        value = {'b': 1, '10': 'ten', '2': 'two', 'a': [1.0, 2.5, None, True, {}], 'c': {}, 'd': [], 'e': 'é "q"\n',
                 'f': float('nan')}
        self.assertEqual(js_json(value), '{"2":"two","10":"ten","b":1,"a":[1,2.5,null,true,{}],"c":{},"d":[],'
                                         '"e":"é \\"q\\"\\n","f":null}')
        self.assertEqual(js_json({'a': [1, {'b': []}]}, 1), '{\n "a": [\n  1,\n  {\n   "b": []\n  }\n ]\n}')
        with self.assertRaises(ValueError):
            json_parse('{"a": NaN}')


# --------------------------------------------------------------------------
# Money and dates
# --------------------------------------------------------------------------
class MoneyAndDatesTest(unittest.TestCase):
    def test_money_formats(self):
        self.assertEqual(M.money(123456), '£1,234.56')
        self.assertEqual(M.money(-13220), '−£132.20')
        self.assertEqual(M.money(1257000, whole=True), '£12,570')
        self.assertEqual(M.money(500, sign=True), '+£5.00')
        self.assertEqual(M.money(None), '')
        self.assertEqual(M.money(123456789), '£1,234,567.89')

    def test_parse_money_reads_payslip_amounts(self):
        cases = [('£1,234.56', 123456), ('(12.34)', -1234), ('12.34-', -1234), ('12.34 CR', 1234), ('5 DR', -500),
                 ('1.234,56', 123456), ('12,5', 1250), ('GBP 10', 1000), ('−3.00', -300), ('–3.00', -300),
                 ('0.125', 13), ('£ 7', 700), (3.456, 346), ('abc', None), ('', None), (None, None), ('1,2,3', None)]
        for text, pence in cases:
            self.assertEqual(M.parse_money(text), pence, text)

    def test_parse_number(self):
        self.assertEqual(M.parse_number('16.50'), 16.5)
        self.assertEqual(M.parse_number('1,234'), 1234)
        self.assertEqual(M.parse_number('7,5'), 7.5)
        self.assertEqual(M.parse_number('−2'), -2)
        self.assertIsNone(M.parse_number('six'))

    def test_parse_date_reads_the_usual_ways_of_writing_dates(self):
        cases = [('2026-11-25', '2026-11-25'), ('20261125', '2026-11-25'), ('2026/11/25', '2026-11-25'),
                 ('25/11/2026', '2026-11-25'), ('25.11.26', '2026-11-25'), ('11/25/2026', '2026-11-25'),
                 ('1st Dec 2026', '2026-12-01'), ('Fri 13 Nov 2026', '2026-11-13'), ('Dec 1, 2026', '2026-12-01'),
                 ('13-Sept-2026', '2026-09-13'), ('2026-11-25T09:00:00Z', '2026-11-25'), ('46000', '2025-12-09'),
                 ('31/04/2026', None), ('TBC', None), ('29/02/2027', None), ('29/02/2028', '2028-02-29')]
        for text, iso in cases:
            self.assertEqual(M.parse_date(text), iso, text)
        self.assertEqual(M.parse_date('03/04/2026', 'us'), '2026-03-04')

    def test_tax_years_weeks_and_months(self):
        self.assertEqual(M.tax_year_key('2026-04-05'), '2025-26')
        self.assertEqual(M.tax_year_key('2026-04-06'), '2026-27')
        self.assertEqual(M.tax_week('2026-09-11'), 23)
        self.assertEqual(M.tax_week('2027-04-05'), 53)
        self.assertEqual(M.tax_month('2026-05-05'), 1)
        self.assertEqual(M.tax_month('2027-03-06'), 12)
        self.assertEqual(M.period_for('fortnightly', '2026-04-20'), 3)
        self.assertEqual(M.year_end('2024-25'), '2025-04-05')

    def test_date_arithmetic(self):
        self.assertEqual(M.add_months('2026-01-31', 1), '2026-02-28')
        self.assertEqual(M.add_months('2026-03-15', -3), '2025-12-15')
        self.assertEqual(M.add_days('2026-12-31', 1), '2027-01-01')
        self.assertEqual(M.add_days('2026-03-01', -0.5), '2026-02-28')
        self.assertEqual(M.days_between('2026-03-28', '2026-03-30'), 2)
        self.assertEqual(M.nice_date('2026-11-05'), '5 Nov 2026')
        self.assertEqual(M.nice_date('2026-11-05', long=True, day=True, year=False), 'Thu 5 November')
        self.assertEqual(M.age_on('2006-02-14', '2027-02-13'), 20)
        self.assertEqual(M.age_on('2006-02-14', '2027-02-14'), 21)

    def test_uk_clock_changes(self):
        def ms(y, mo, d, h=0, mi=0):
            from paidright.dates import utc_ms
            return utc_ms(y, mo - 1, d, h, mi)
        self.assertEqual(M.uk_offset_minutes(ms(2026, 3, 29, 0, 59)), 0)
        self.assertEqual(M.uk_offset_minutes(ms(2026, 3, 29, 1, 0)), 60)
        self.assertEqual(M.uk_offset_minutes(ms(2026, 10, 25, 0, 59)), 60)
        self.assertEqual(M.uk_offset_minutes(ms(2026, 10, 25, 1, 0)), 0)
        self.assertEqual(M.uk_offset_minutes(ms(2026, 1, 15, 12)), 0)


# --------------------------------------------------------------------------
# Tax codes and PAYE
# --------------------------------------------------------------------------
class TaxCodeTest(unittest.TestCase):
    def test_codes_are_read_in_all_the_ways_payslips_print_them(self):
        cases = [('1257L', 'rUK', 'L', 1257, True), ('1257L M1', 'rUK', 'L', 1257, False),
                 ('1257LW1', 'rUK', 'L', 1257, False), ('1257L X', 'rUK', 'L', 1257, False),
                 ('1257l/m1', 'rUK', 'L', 1257, False), ('S1257L', 'S', 'L', 1257, True), ('C1257L', 'C', 'L', 1257, True),
                 ('K475', 'rUK', 'K', 475, True), ('SK100 W1', 'S', 'K', 100, False), ('BR', 'rUK', 'BR', 0, True),
                 ('SBR', 'S', 'BR', 0, True), ('D0', 'rUK', 'D0', 0, True), ('SD2', 'S', 'D2', 0, True),
                 ('NT', 'rUK', 'NT', 0, True), ('0T M1', 'rUK', '0T', 0, False), ('1100M', 'rUK', 'L', 1100, True),
                 ('1131N', 'rUK', 'L', 1131, True), ('(1257L) Week 1', 'rUK', 'L', 1257, False),
                 ('1257L non-cumulative', 'rUK', 'L', 1257, False)]
        for text, region, kind, number, cumulative in cases:
            c = M.parse_tax_code(text)
            self.assertTrue(c['valid'], text)
            self.assertEqual((c['region'], c['kind'], c['number'], c['cumulative']), (region, kind, number, cumulative), text)
        self.assertTrue(M.parse_tax_code('1257L M1')['emergency'])
        self.assertFalse(M.parse_tax_code('1257L')['emergency'])
        self.assertEqual(M.parse_tax_code('s1257l w1')['canonical'], 'S1257L W1')
        self.assertEqual(M.parse_tax_code('1257L MTH1')['canonical'], '1257L M1')
        self.assertEqual(M.parse_tax_code('1257L NONCUM')['canonical'], '1257L X')
        for bad in ['', 'hello', 'D2', 'L1257', 'K', '12.57L', 'SNT', 'K0']:
            self.assertFalse(M.parse_tax_code(bad)['valid'], bad)
        self.assertNotIn('canonical', M.parse_tax_code(''))

    def test_explanations(self):
        self.assertIn('Scottish rates apply', ' '.join(M.explain_code(M.parse_tax_code('S1257L'), '2026-27')))
        self.assertIn('emergency code', ' '.join(M.explain_code(M.parse_tax_code('1257L M1'), '2026-27')))
        self.assertIn('less than the full', ' '.join(M.explain_code(M.parse_tax_code('931L'), '2026-27')))
        self.assertIn('£4,750', M.explain_code(M.parse_tax_code('K475'), '2026-27')[0])
        self.assertIn('42%', M.explain_code(M.parse_tax_code('SD1'), '2026-27')[0])
        self.assertIn('does not look like', M.explain_code(M.parse_tax_code('XYZ'), '2026-27')[0])


class PayeTest(unittest.TestCase):
    def paye(self, code, freq, period, pay, prev_pay=0, prev_tax=0, year='2026-27'):
        return M.paye_tax({'code': code, 'freq': freq, 'period': period, 'pay': pay, 'prevPay': prev_pay,
                           'prevTax': prev_tax, 'yearKey': year})

    def test_week1_values_follow_the_500_blocks(self):
        self.assertEqual(M.week1_value(1257, 12), 104826)  # 214.92 + 2 x 416.67
        self.assertEqual(M.week1_value(1257, 52), 24192)  # 49.60 + 2 x 96.16
        self.assertEqual(M.week1_value(500, 12), 41742)  # ceil(5009 * 100 / 12)
        self.assertEqual(M.week1_value(1000, 12), 41667 + 41742)  # remainder 0 counts as 500
        self.assertEqual(M.week1_value(501, 52), 9616 + 37)
        self.assertEqual(M.week1_value(0, 12), 0)

    def test_hmrc_worked_example_month_one(self):
        r = self.paye('1257L', 'monthly', 1, 300000)
        self.assertEqual(r['tax'], 39020)  # 3,000 - 1,048.26 = 1,951 whole pounds at 20%
        self.assertEqual(r['basis'], 'cumulative')
        self.assertIn('Taxable pay to date £1,951 (rounded down to the pound)', ' '.join(r['steps']))
        self.assertEqual(self.paye('1257L', 'monthly', 2, 300000, 300000, 39020)['tax'], 39040)

    def test_a_quiet_month_refunds_tax_through_pay(self):
        r = self.paye('1257L', 'monthly', 3, 20000, 600000, 78040)
        self.assertLess(r['tax'], 0)
        self.assertIn('a refund through your pay', r['steps'][-1])
        self.assertEqual(r['taxToDate'], self.paye('1257L', 'monthly', 3, 620000)['taxToDate'])

    def test_higher_rate_and_scottish_bands_are_pro_rated(self):
        self.assertEqual(self.paye('1257L', 'monthly', 1, 500000)['tax'], 95206)
        sc1, sk1 = (3967 * 10000) // 12, (3967 * 19 * 100) // 12
        self.assertEqual(self.paye('S1257L', 'monthly', 1, 200000)['tax'], (sk1 + ((951 * 10000 - sc1) * 20) // 100) // 100)
        self.assertIn('Scottish bands', ' '.join(self.paye('S1257L', 'monthly', 1, 200000)['steps']))
        self.assertEqual(M.tax_on_taxable(0, 1, 12, [[37700, 20]]), 0)

    def test_flat_rate_codes_and_the_overriding_limit(self):
        self.assertEqual(self.paye('BR', 'weekly', 24, 28775, 19575, 3900)['tax'], 9660 - 3900)
        self.assertEqual(self.paye('BR W1', 'weekly', 24, 28775)['tax'], 5740)
        self.assertEqual(self.paye('D0', 'monthly', 1, 100050)['tax'], 40000)
        self.assertEqual(self.paye('SD1', 'monthly', 1, 100000)['tax'], 42000)
        self.assertEqual(self.paye('NT', 'monthly', 1, 500000)['tax'], 0)
        self.assertEqual(self.paye('0T', 'monthly', 1, 100000)['tax'], 20000)
        k = self.paye('K5000', 'monthly', 1, 50000)
        self.assertEqual(k['tax'], 25000)
        self.assertIn('Capped at half', ' '.join(k['steps']))
        self.assertEqual(self.paye('K475', 'weekly', 1, 15000)['tax'], 4820)
        self.assertIsNone(self.paye('XYZ', 'monthly', 1, 100000)['tax'])

    def test_month_one_basis_and_week_53(self):
        m1 = self.paye('1257L M1', 'monthly', 4, 134520, 182400, 0)
        self.assertEqual((m1['tax'], m1['basis']), (5920, 'non-cumulative'))
        w53 = self.paye('1257L', 'weekly', 53, 50000, 1000000, 0)
        self.assertEqual(w53['tax'], ((50000 - 24192) // 100) * 20)
        self.assertIn('Week 53 pay is taxed on its own', w53['steps'][0])
        self.assertEqual(self.paye('1257L X', 'fortnightly', 10, 100000)['period'], 2)

    def test_annual_tax_and_the_allowance_taper(self):
        self.assertEqual(M.annual_tax(1587336, '2026-27', 'rUK')['tax'], (1587336 - 1257000) // 5)
        self.assertEqual(M.annual_tax(11000000, '2026-27', 'rUK')['allowance'], (12570 - 5000) * 100)
        self.assertEqual(M.annual_tax(12514000, '2026-27', 'rUK')['allowance'], 0)
        self.assertEqual(M.annual_tax(3000000, '2026-27', 'S')['tax'], 3967 * 19 + 12989 * 20 + (30000 - 12570 - 16956) * 21)
        self.assertEqual(M.annual_tax(2000000, '2024-25', 'rUK', 10000)['tax'], 200000)


class NiLoansPensionsTest(unittest.TestCase):
    def ni(self, pay, freq='monthly', letter='A', year='2026-27'):
        return M.ni_employee({'pay': pay, 'freq': freq, 'letter': letter, 'yearKey': year})['ni']

    def test_national_insurance_by_letter_with_half_a_penny_rounding_down(self):
        self.assertEqual(self.ni(28775, 'weekly'), 366)
        self.assertEqual(self.ni(134520), 2378)
        self.assertEqual(self.ni(500000), js_round((418900 - 104800) * 0.08 + (500000 - 418900) * 0.02))
        self.assertEqual(self.ni(300000, letter='C'), 0)
        self.assertEqual(self.ni(60000, 'fortnightly', 'M'), 928)
        self.assertEqual(self.ni(24200 + 1069, 'weekly', 'B'), 20)
        self.assertEqual(self.ni(24200 + 25, 'weekly', 'J'), 0)  # exactly half a penny
        self.assertEqual(self.ni(24200 + 26, 'weekly', 'J'), 1)
        self.assertIsNone(M.ni_employee({'pay': 100, 'letter': 'Q'})['ni'])
        self.assertEqual(M.ni_thresholds('2025-26', 'weekly'), {'lel': 12500, 'pt': 24200, 'uel': 96700})
        self.assertEqual(M.ni_thresholds('2024-25', 'fourweekly')['pt'], 96800)

    def test_student_and_postgraduate_loans(self):
        def loan(pay, plan, freq='monthly', year='2026-27'):
            return M.loan_deduction({'pay': pay, 'plan': plan, 'freq': freq, 'yearKey': year})
        self.assertEqual(loan(300000, 'plan2')['amount'], 4900)
        self.assertEqual(M.loan_threshold('2026-27', 'plan1', 'weekly'), 51730)
        self.assertEqual(M.loan_threshold('2026-27', 'plan5', 'monthly'), 208333)
        self.assertIsNone(loan(300000, 'plan5', year='2025-26')['amount'])
        self.assertIn('do not start until April 2026', loan(300000, 'plan5', year='2025-26')['steps'][0])
        self.assertEqual(loan(200000, 'pgl')['amount'], 1500)
        self.assertEqual(loan(50000, 'plan2', 'weekly')['amount'], 0)
        self.assertEqual(loan(50000, 'none')['amount'], 0)

    def test_pensions(self):
        def pension(pay, freq, basis, pct, method):
            return M.pension_deduction({'pay': pay, 'freq': freq, 'pension': {'status': 'enrolled', 'basis': basis,
                                                                              'eePct': pct, 'method': method}})
        self.assertEqual(pension(200000, 'monthly', 'qualifying', 5, 'net')['amount'], 7400)
        self.assertEqual(pension(200000, 'monthly', 'qualifying', 5, 'ras')['amount'], 5920)
        self.assertEqual(pension(30000, 'weekly', 'full', 3, 'net')['amount'], 900)
        self.assertEqual(pension(30000, 'weekly', 'full', 2.5, 'sacrifice')['amount'], 750)
        self.assertEqual(M.pension_deduction({'pay': 100000, 'pension': {'status': 'none'}})['amount'], 0)
        self.assertEqual(M.pension_deduction({'pay': None, 'freq': 'monthly', 'pension': {'status': 'enrolled', 'basis': 'full'}})['amount'], 0)

    def test_minimum_wage(self):
        self.assertEqual(M.nmw_rate('2026-11-09', 20, False)['rate'], 1085)
        self.assertEqual(M.nmw_rate('2026-03-31', 20, False)['rate'], 1000)
        self.assertEqual(M.nmw_rate('2027-04-01', 21, False)['rate'], 1321)
        self.assertEqual(M.nmw_rate('2024-06-01', 17, False)['band'], 'under 18')
        self.assertEqual(M.nmw_rate('2026-06-01', 18, True)['rate'], 800)
        self.assertEqual(M.nmw_rate('2026-06-01', None, False)['band'], '21 and over (age not set)')
        self.assertEqual(M.nmw_rate('2023-01-01', 30, False)['from'], '2024-04-01')


# --------------------------------------------------------------------------
# Readers
# --------------------------------------------------------------------------
WEEKLY_YTD = """Seaview Hotel
Payslip  Pay Statement
Pay Date: 03/04/2027   Tax Week: 52   Pay Frequency: Weekly
Tax Code: 1257L W1   NI Category: M
Description        Units    Rate     This Period   Year to Date
Basic Hours        30.00    12.71    381.30        14,500.00
Holiday Pay                          46.02         1,200.00
PAYE Tax                             30.20         1,080.00
National Insurance                   14.83         700.00
Staff Uniform                        15.00
Total Gross Pay                      427.32        15,700.00
Net Pay                              367.29
"""


class PayslipTextTest(unittest.TestCase):
    def test_every_fernside_payslip(self):
        expected = {'04': (52, 0, 0, 59280), '05': (48, 0, 0, 114000), '06': (60, 0, 0, 182400), '07': (118, 5920, 2378, 316920),
                    '08': (124, 7300, 2925, 458280), '09': (66, -13220, 0, 533520), '10': (54, 0, 0, 595080),
                    '11': (50, 0, 0, 652080)}
        for month, (hours, tax, ni, ytd) in expected.items():
            with self.subTest(month=month):
                slip = M.parse_payslip_text(read('samples/payslips/fernside-2026-%s.txt' % month), 'f.txt')
                self.assertEqual(slip['employer'], 'FERNSIDE LEISURE CENTRE')
                self.assertEqual(slip['taxYear'], '2026-27')
                self.assertEqual(slip['niLetter'], 'A')
                self.assertEqual(slip['periodWord'], 'month')
                basic = slip['items'][0]
                self.assertEqual((basic['type'], basic['units'], basic['rate']), ('basic', hours, 1140))
                self.assertEqual(M.item_amount(slip, 'tax'), tax)
                self.assertEqual(M.item_amount(slip, 'ni'), ni)
                self.assertEqual(slip['ytd']['taxable'], ytd)
                self.assertEqual(slip['warnings'], [])
        july = M.parse_payslip_text(read('samples/payslips/fernside-2026-07.txt'))
        self.assertEqual((july['code'], july['period'], july['payDate']), ('1257L M1', 4, '2026-07-24'))
        self.assertEqual((july['periodStart'], july['periodEnd']), ('2026-06-16', '2026-07-15'))
        self.assertIn({'field': 'niNumber', 'value': '(ignored)', 'line': 'National Insurance number found and ignored:'
                       ' it is not needed and is not kept.', 'label': 'NI Number'}, july['read'])
        self.assertNotIn('QQ', json.dumps(july['read']))

    def test_year_to_date_column_layout(self):
        slip = M.parse_payslip_text(WEEKLY_YTD, 'seaview.txt')
        self.assertEqual(slip['payDate'], '2027-04-03')
        self.assertEqual((slip['code'], slip['niLetter'], slip['freq'], slip['period']), ('1257L W1', 'M', 'weekly', 52))
        self.assertEqual(slip['items'][0]['amount'], 38130)
        self.assertEqual(slip['ytd'], {'tax': 108000, 'ni': 70000, 'gross': 1570000})
        self.assertEqual(slip['totals']['gross'], 42732)
        self.assertEqual([i['label'] for i in slip['items']], ['Basic Hours', 'Holiday Pay', 'PAYE Tax', 'National Insurance',
                                                               'Uniform'])

    def test_labels_are_whole_words(self):
        self.assertEqual(M.find_labels('Taxi fare 5.00'), [])
        self.assertEqual(M.find_labels('Netball club 2.00'), [])
        self.assertEqual([h['lab']['field'] for h in M.find_labels('Tax 12.00 NI 3.00 Net pay 100.00')],
                         ['tax', 'ni', 'net'])
        self.assertEqual(M.find_labels('Tax Paid To Date 59.20')[0]['lab']['group'], 'ytd')

    def test_refunds_and_missing_dates(self):
        slip = M.parse_payslip_text('Riverside Books\nPay date 26/06/2026\nTax refund 25.00\nPAYE 12.00 R\nGross pay 100.00')
        self.assertEqual([i['amount'] for i in slip['items']], [-2500, -1200])
        empty = M.parse_payslip_text('')
        self.assertEqual(empty['warnings'], ['No pay date found. Add it, or the payslip cannot be placed in a tax year.',
                                             'No pay lines or gross pay found.'])
        self.assertNotIn('taxYear', empty)

    def test_pay_line_arithmetic_warning(self):
        slip = M.parse_payslip_text('Cafe\nPay date 01/05/2026\nBasic pay 10 12.00 150.00\n')
        self.assertEqual(slip['warnings'], ['"Basic pay 10 12.00 150.00": 10 × £12.00 is not £150.00.'])


class TablesTest(unittest.TestCase):
    def test_payroll_export(self):
        res = M.import_payslip_csv(read('samples/payslips/northgate-payslips-export.csv'), name='export.csv')
        self.assertEqual((len(res['slips']), res['problems'], res['long'], res['headerRow']), (14, [], False, 1))
        tab = res['slips'][12]
        self.assertEqual((tab['payDate'], tab['period'], tab['periodStart'], tab['code']), ('2026-12-04', 35, '2026-11-23', 'BR'))
        self.assertEqual([(i['type'], i['amount']) for i in tab['items']],
                         [('basic', 18975), ('premium', 550), ('tax', 3900), ('ni', 0), ('other', 1240)])
        self.assertEqual(tab['items'][-1]['label'], 'Staff tab')
        self.assertEqual(tab['ytd'], {'taxable': 295575, 'tax': 59100})

    def test_messy_spreadsheet_kept_by_hand(self):
        res = M.import_payslip_csv(read('samples/messy/northgate-payslips-by-hand.csv'), name='m', employer='Northgate')
        self.assertEqual(len(res['slips']), 15)
        self.assertEqual(res['headerRow'], 4)
        self.assertEqual(res['problems'], [{'row': 21, 'reason': 'Pay date "TBC" could not be read.'},
                                           {'row': 22, 'reason': 'Totals row skipped.'}])
        first = res['slips'][0]
        self.assertEqual((first['payDate'], first['totals']['gross'], first['totals']['net'], first['period']),
                         ('2026-09-11', 19575, 15675, 23))
        project = M.empty_project()
        rep = M.import_file(project, {'name': 'northgate-payslips-by-hand.csv',
                                      'text': read('samples/messy/northgate-payslips-by-hand.csv')})
        self.assertEqual((rep['kind'], rep['added'], rep['duplicates']), ('payslips', 14, 1))
        self.assertEqual(project['jobs'][0]['name'], 'Northgate Tap Room')  # from the title row
        self.assertEqual((project['jobs'][0]['freq'], project['jobs'][0]['code']), ('weekly', 'BR'))

    def test_long_layout_and_unreadable_cells(self):
        text = ('Employer,Pay date,Tax code,Element,Hours,Rate,Amount\nCafe,2026-05-08,1257L,Basic pay,20,12.71,254.20\n'
                'Cafe,2026-05-08,1257L,PAYE tax,,,12.00\nCafe,2026-05-08,1257L,Mystery,,,5.00\n'
                'Cafe,2026-05-08,1257L,Net pay,,,237.20\nCafe,2026-05-15,1257L,Tax refund,,,3.00\n'
                'Cafe,2026-05-15,1257L,Basic pay,10,12.71,lots\n')
        res = M.import_payslip_csv(text, name='lines.csv')
        self.assertTrue(res['long'])
        self.assertEqual(len(res['slips']), 2)
        self.assertEqual(res['slips'][0]['totals']['net'], 23720)
        self.assertEqual([(i['type'], i['amount']) for i in res['slips'][0]['items']],
                         [('basic', 25420), ('tax', 1200), ('other', 500)])
        self.assertEqual(res['slips'][1]['items'][0]['amount'], -300)
        self.assertEqual([p['row'] for p in res['problems']], [4, 7])
        self.assertIn('Amount "lots"', res['problems'][1]['reason'])
        unknown = M.import_payslip_csv('just,some\nwords,here\n')
        self.assertEqual((unknown['problems'][0]['row'], unknown['needsMapping']), (1, True))
        picked = M.import_payslip_csv('When,Paid,Kept\n28/11/2026,120.00,96.00\n', columns=['payDate', 'gross', 'net'])
        self.assertEqual((picked['slips'][0]['totals']['gross'], picked['slips'][0]['totals']['net']), (12000, 9600))
        self.assertTrue(M.import_shifts_csv('When,A,B\n01/12/2026,9am,5pm\n')['needsMapping'])
        shifted = M.import_shifts_csv('When,A,B\n01/12/2026,9am,5pm\n', columns=['date', 'start', 'end'])
        self.assertEqual(shifted['shifts'][0]['hours'], 8)

    def test_templates(self):
        p = M.import_payslip_csv(read('samples/templates/payslips-template.csv'))
        self.assertEqual(len(p['slips']), 1)
        self.assertEqual(p['slips'][0]['items'][0], {'group': 'pay', 'type': 'basic', 'label': 'Basic pay', 'units': 40.0,
                                                     'rate': 1271, 'amount': 50840})
        s = M.import_shifts_csv(read('samples/templates/shifts-template.csv'))
        self.assertEqual([(x['date'], x['start'], x['hours']) for x in s['shifts']],
                         [('2026-11-21', 540, 6.0), ('2026-11-22', None, 6.5)])

    def test_sniffing_every_sample_file(self):
        kinds = {'samples/payslips/fernside-2026-04.txt': 'payslip-text',
                 'samples/payslips/northgate-payslips-export.csv': 'payslips',
                 'samples/messy/northgate-payslips-by-hand.csv': 'payslips',
                 'samples/shifts/northgate-timesheet.csv': 'shifts', 'samples/shifts/fernside-calendar.ics': 'calendar',
                 'samples/templates/rota-lines-example.txt': 'rota', 'samples/templates/shifts-template.csv': 'shifts',
                 'samples/templates/payslips-template.csv': 'payslips', 'samples/jordan-setup.json': 'project'}
        for path, kind in kinds.items():
            self.assertEqual(M.sniff_file(os.path.basename(path), read(path)), kind, path)
        self.assertEqual(M.sniff_file('odd.csv', 'Colour,Size\nred,9\n'), 'unknown-table')
        self.assertEqual(M.sniff_file('pasted.txt', 'Date,Start,End,Break\n1/12/2026,09:00,17:00,30\n2/12/2026,09:00,'
                                      '17:00,30\n'), 'shifts')


class ShiftsTest(unittest.TestCase):
    def test_times_and_durations(self):
        for text, minutes in [('18:00', 1080), ('6pm', 1080), ('6.30 pm', 1110), ('12am', 0), ('1800', 1080),
                              ('noon', 720), ('midnight', 1440), ('25:00', None), ('soon', None)]:
            self.assertEqual(M.parse_time(text), minutes, text)
        for text, hint, minutes in [('7h 30m', None, 450), ('45 mins', None, 45), ('6:30', None, 390), ('6.5', 'hours', 390),
                                    ('30', None, 30), ('1.5', None, 90), ('0.5', 'hours', 30)]:
            self.assertEqual(M.parse_duration(text, hint), minutes, text)
        self.assertEqual(M.fmt_hours(16.5), '16.5 h')
        self.assertEqual(M.fmt_hours(3.25), '3.25 h')
        self.assertEqual(M.fmt_hours(54.0), '54 h')
        self.assertEqual(M.fmt_time(1500), '01:00')

    def test_timesheet_export(self):
        res = M.import_shifts_csv(read('samples/shifts/northgate-timesheet.csv'), name='t.csv')
        self.assertEqual(len(res['shifts']), 50)
        self.assertEqual(res['problems'], [{'row': 50, 'reason': 'Shift marked "Declined": skipped.'}])
        late = res['shifts'][4]
        self.assertEqual((late['date'], late['start'], late['end'], late['breakMins'], late['hours']),
                         ('2026-09-11', 1080, 1500, 30, 6.5))

    def test_timesheet_figure_wins_over_times_with_a_note(self):
        res = M.import_shifts_csv('Date,Start,End,Break,Hours\n01/12/2026,09:00,17:00,30,8\n02/12/2026,,,,\n')
        self.assertEqual(res['shifts'][0]['hours'], 8.0)
        self.assertIn('Timesheet says 8 h; times give 7.5 h', res['shifts'][0]['note'])
        self.assertEqual(res['problems'][0]['reason'], 'No start and end times or hours for 2 Dec 2026.')

    def test_phone_calendar(self):
        res = M.parse_ics(read('samples/shifts/fernside-calendar.ics'), name='c.ics')
        self.assertEqual((len(res['shifts']), res['skipped'], res['events']), (23, 2, 25))
        first = res['shifts'][0]
        self.assertEqual((first['date'], first['start'], first['end'], first['employer']),
                         ('2026-09-17', 900, 1260, 'Fernside Leisure Centre'))

    def test_calendar_times_in_utc_move_to_uk_time(self):
        ics = ('BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20260715T160000Z\r\nDTEND:20260715T220000Z\r\n'
               'SUMMARY:Shift\\, bar\r\nDESCRIPTION:30 min unpaid break\r\nEND:VEVENT\r\nBEGIN:VEVENT\r\n'
               'DTSTART:20261201T090000Z\r\nDTEND:20261201T170000Z\r\nSUMMARY:Work at the\r\n  shop\r\nEND:VEVENT\r\n'
               'BEGIN:VEVENT\r\nDTSTART:20261205T230000Z\r\nDTEND:20261206T070000Z\r\nSUMMARY:Night shift\r\nEND:VEVENT\r\n'
               'BEGIN:VEVENT\r\nDTSTART:20261207T090000Z\r\nSUMMARY:Rota shift\r\nSTATUS:CANCELLED\r\nEND:VEVENT\r\n'
               'BEGIN:VEVENT\r\nDTSTART:20261208T090000Z\r\nSUMMARY:Dentist\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n')
        res = M.parse_ics(ics)
        self.assertEqual(res['skipped'], 2)
        summer, winter, night = res['shifts']
        self.assertEqual((summer['date'], summer['start'], summer['end'], summer['breakMins']), ('2026-07-15', 1020, 1380, 30))
        self.assertEqual(summer['employer'], ', bar')
        self.assertEqual((winter['start'], winter['end'], winter['employer']), (540, 1020, 'Work at the shop'))
        self.assertEqual((night['date'], night['start'], night['end'], night['hours']), ('2026-12-05', 1380, 1860, 8.0))
        only = M.parse_ics(ics, keywords=['dentist'])
        self.assertEqual(len(only['shifts']), 1)

    def test_rota_lines(self):
        res = M.parse_rota_text(read('samples/templates/rota-lines-example.txt'), as_of='2026-12-12')
        self.assertEqual([(s['date'], s['start'], s['end'], s['breakMins'], s['hours'], s['employer']) for s in res['shifts']],
                         [('2026-11-20', 1080, 1470, 30, 6.0, 'Northgate Tap Room'), ('2026-11-21', 1080, 1500, 30, 6.5, None),
                          ('2026-11-22', 720, 1080, 30, 5.5, None)])
        odd = M.parse_rota_text('Mon 4 May 9:00-5pm\nTue lunch\n30 Dec 10:00 to 14:00\n99 Zzz 10:00-12:00\n'
                                'Tue 5 May 9-5pm\n', as_of='2026-12-12')
        self.assertEqual([(s['date'], s['start'], s['end']) for s in odd['shifts']],
                         [('2026-05-04', 540, 1020), ('2026-12-30', 600, 840), ('2026-05-05', 540, 1020)])
        # A bare hour such as "9" in "9-5pm" is read as 9:00.
        self.assertEqual([p['reason'] for p in odd['problems']], ['No date found in "99 Zzz 10:00-12:00".'])
        evening = M.parse_rota_text('Fri 4 Dec 6-11pm', as_of='2026-12-12')['shifts'][0]
        self.assertEqual((evening['start'], evening['end']), (18 * 60, 23 * 60))
        # A date more than 120 days after the as-of date is taken to be last year.
        self.assertEqual(M.parse_rota_text('Sat 3 Jun 10:00-14:00', as_of='2026-01-10')['shifts'][0]['date'], '2025-06-03')


# --------------------------------------------------------------------------
# Projects, checks and the year
# --------------------------------------------------------------------------
class ProjectTest(unittest.TestCase):
    def test_sample_project(self):
        built = M.build_project(SETUP, sample_files())
        p = built['project']
        self.assertEqual((len(p['jobs']), len(p['payslips']), len(p['shifts'])), (2, 22, 73))
        self.assertEqual([r['added'] for r in built['reports']], [1] * 8 + [14, 23, 50])
        self.assertTrue(all(s['jobId'] for s in p['shifts']))

    def test_duplicates_are_skipped_and_empty_new_jobs_removed(self):
        p = sample_project()
        rep = M.import_file(p, {'name': 'again.txt', 'text': read('samples/payslips/fernside-2026-11.txt')})
        self.assertEqual((rep['added'], rep['duplicates'], len(p['jobs'])), (0, 1, 2))
        rep = M.import_file(p, {'name': 'northgate-timesheet.csv', 'text': read('samples/shifts/northgate-timesheet.csv')})
        self.assertEqual(rep['problems'][-1]['reason'], '50 shifts were already loaded: skipped.')

    def test_names_and_jobs(self):
        self.assertEqual(M.name_from_file('northgate-payslips-export.csv'), 'Northgate')
        self.assertEqual(M.name_from_file('my_payslips_2026.txt'), None)
        self.assertEqual(M.name_from_file('the-crown-and-anchor-rota.txt'), 'The Crown And Anchor')
        jobs = [M.new_job({'name': 'Northgate Tap Room Ltd', 'aliases': ['NTR']}), M.new_job({'name': 'Fernside'})]
        self.assertIs(M.match_job(jobs, 'NORTHGATE TAP ROOM'), jobs[0])
        self.assertIs(M.match_job(jobs, 'ntr'), jobs[0])
        self.assertIsNone(M.match_job(jobs, 'Southgate Cafe'))
        job = M.new_job({'name': 'X'})
        # A job with no frequency is monthly, so its pay is matched to the month it is paid in (no lag).
        self.assertEqual((job['freq'], job['code'], job['payLag'], job['pension']['status']), ('monthly', '1257L', 0, 'none'))
        self.assertEqual(M.new_job({'name': 'Y', 'freq': 'monthly'})['payLag'], 0)
        self.assertEqual(M.new_job({'pension': {}})['pension'], {})

    def test_save_and_load_keep_the_browser_format(self):
        p = sample_project()
        text = M.save_project(p)
        data = json.loads(text)
        self.assertEqual(list(data), ['kind', 'version', 'savedAt', 'project'])
        self.assertEqual((data['kind'], data['version'], data['savedAt']), ('paid-right', 1, '2026-12-12'))
        self.assertEqual(list(data['project']), ['version', 'kind', 'person', 'jobs', 'payslips', 'shifts', 'settings', 'marks'])
        slip = data['project']['payslips'][0]
        for key in ('id', 'jobId', 'employer', 'payDate', 'items', 'totals', 'ytd', 'source', 'read', 'warnings', 'sums',
                    'taxYear'):
            self.assertIn(key, slip)
        self.assertTrue(text.startswith('{\n "kind": "paid-right",\n "version": 1,'))
        self.assertIn('"units": 52,', text)  # whole numbers are written as JavaScript writes them
        again = M.load_project(text)['project']
        self.assertEqual(M.save_project(again), text)
        self.assertEqual(M.analyse(again)['counts'], M.analyse(p)['counts'])

    def test_loading_a_check_written_by_the_browser(self):
        browser = {'kind': 'paid-right', 'version': 1, 'savedAt': '2026-12-01', 'project': {
            'person': {'name': 'Ana', 'dob': '2001-05-02'},
            'jobs': [{'id': 'j1k3x9', 'name': 'Harbour Cafe', 'freq': 'weekly', 'code': '1257L', 'payLag': 5,
                      'rate': 1300}],
            'payslips': [{'id': 'smb0x1', 'jobId': 'j1k3x9', 'payDate': '2026-11-27', 'period': 34, 'code': '1257L',
                          'items': [{'group': 'pay', 'type': 'basic', 'label': 'Basic', 'units': 14, 'rate': 1300,
                                     'amount': 18200}, {'group': 'ded', 'type': 'tax', 'label': 'Tax', 'amount': 0}],
                          'totals': {'net': 18200}}],
            'shifts': [{'id': 'h7_20261120', 'jobId': 'j1k3x9', 'date': '2026-11-20', 'start': 600, 'end': 1080,
                        'breakMins': 0, 'hours': 8, 'source': 'Pasted rota line 1', 'note': ''}],
            'settings': {'asOf': '2026-12-01'}}}
        p = M.load_project(json.dumps(browser))['project']
        slip = p['payslips'][0]
        self.assertEqual((slip['totals']['gross'], slip['totals']['deductions'], slip['taxYear']), (18200, 0, '2026-27'))
        self.assertEqual(p['person']['region'], 'rUK')
        an = M.analyse(p)
        self.assertEqual(an['asOf'], '2026-12-01')
        self.assertEqual(an['slips']['smb0x1']['overall'], 'ok')
        new = M.import_file(p, {'name': 'rota.txt', 'text': 'Fri 4 Dec 10:00-18:00 Harbour Cafe\nSat 5 Dec 10:00-18:00'},
                            {'asOf': '2026-12-01'})
        self.assertEqual(new['added'], 2)
        self.assertEqual(len({s['id'] for s in p['shifts']}), 3)  # new ids do not reuse h7_...

    def test_load_errors(self):
        self.assertEqual(M.load_project('{nope')['error'], 'This file is not a Paid right project (it is not valid JSON).')
        self.assertEqual(M.load_project('{"payslips": []}')['error'],
                         'This file is not a Paid right project (no jobs or payslips in it).')
        # A setup file (jobs and about you, no payslips yet) opens as an empty project.
        setup = M.load_project('{"person": {"name": "A. Tester"}, "jobs": [{"name": "Harbour Cafe", "code": "1257L"}]}')
        self.assertEqual(setup['project']['jobs'][0]['name'], 'Harbour Cafe')
        self.assertEqual(setup['project']['payslips'], [])
        self.assertEqual(M.load_project('\ufeff{"jobs": [], "payslips": []}')['project']['jobs'], [])


class ChecksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = sample_project()
        cls.an = M.analyse(cls.project)

    def slip(self, date):
        s = next(s for s in self.project['payslips'] if s['payDate'] == date)
        return s, self.an['slips'][s['id']]

    def test_sample_results(self):
        self.assertEqual(self.an['counts'], {'slips': 22, 'shifts': 73, 'problems': 0, 'asks': 3, 'ok': 19})
        _, july = self.slip('2026-07-24')
        self.assertEqual(july['overall'], 'ask')
        code = july['lines'][-1]
        self.assertEqual(code['label'], 'Tax code 1257L M1')
        self.assertEqual(code['explain'][0], 'Your code changed from 1257L to 1257L M1 on this payslip.')
        _, sept = self.slip('2026-09-25')
        tax = next(l for l in sept['lines'] if l['key'] == 'tax')
        self.assertEqual((tax['shown'], tax['expected'], tax['verdict']), (-13220, -13220, 'ok'))

    def test_hours_and_holiday(self):
        northgate = next(jr for jr in self.an['jobs'] if jr['job']['id'] == 'northgate')
        short = [r for r in northgate['hours']['rows'] if r['verdict'] == 'differs']
        self.assertEqual(len(short), 1)
        self.assertEqual((short[0]['worked'], short[0]['paid'], short[0]['gap'], short[0]['owed']), (16.5, 13, 3.5, 4025))
        self.assertTrue(short[0]['nmw']['belowUntilPaid'])
        self.assertEqual(northgate['hours']['holiday']['verdict'], 'ask')
        self.assertEqual([s['date'] for s in northgate['hours']['notYetPaid']], ['2026-12-07', '2026-12-11'])

    def test_year_position_and_suggested_codes(self):
        ys = self.an['years']['2026-27']
        self.assertEqual((ys['liabilityNow'], ys['liabilityYear'], ys['overNow'], ys['overYear']), (0, 66067, 64520, 69293))
        self.assertEqual([(s['name'], s['code']) for s in ys['split']],
                         [('Fernside Leisure Centre', '931L'), ('Northgate Tap Room', '326L')])
        self.assertEqual([f['kind'] for f in ys['findings']], ['split', 'stop-now'])

    def test_actions_and_messages(self):
        acts = self.an['actions']
        self.assertEqual([(a['who'], a['owed']) for a in acts], [('hmrc', 69293), ('payroll', 4025), ('payroll', 0)])
        self.assertEqual(acts[0]['message']['subject'], 'Tax code for 2026 to 2027')
        self.assertIn('- Northgate Tap Room: 326L (about £3,260 of allowance)', acts[0]['message']['body'])
        body = acts[1]['message']['body']
        self.assertTrue(body.startswith('Hello,\n\nI have checked my recent payslips from Northgate Tap Room and have 3'
                                        ' questions:'))
        self.assertTrue(body.endswith('Thanks,\nJordan Ellery'))
        self.assertIsNone(acts[2]['message'])
        eml = M.make_eml(acts[1]['message'], 'payroll@example.invalid')
        self.assertIn('Subject: Questions about my payslips\r\n', eml)
        self.assertIn('X-Unsent: 1\r\n\r\nHello,\r\n', eml)

    def test_files_to_take_away(self):
        ledger = M.ledger_csv(self.project, self.an).split('\r\n')
        self.assertEqual(ledger[0].split(',')[:4], ['Job', 'Pay date', 'Tax year', 'Period'])
        self.assertEqual(ledger[1], 'Fernside Leisure Centre,2026-04-24,2026-27,1,1257L,A,52,592.80,592.80,0.00,0.00,0.00,'
                                    '0.00,,,0.00,592.80,592.80,Matches')
        checks = M.checks_csv(self.project, self.an)
        self.assertIn('Northgate Tap Room,2026-11-20,Hours 2026-11-09 to 2026-11-15,13,16.5,3.5,Differs,', checks)
        shifts = M.shifts_csv(self.project).split('\r\n')
        self.assertEqual(len(shifts), 75)
        items = M.reminders(self.project, self.an)
        self.assertEqual(items[0], {'date': '2026-12-13', 'title': 'Holiday year ends 31 Dec 2026 at Northgate Tap Room',
                                    'body': 'About 33.49 h of holiday (about £385.14) left to take. Ask your manager when'
                                            ' you can take it.'})
        self.assertEqual(items[1], {'date': '2026-12-18', 'title': 'Check your Northgate Tap Room payslip',
                                    'body': 'Paid right expects about £105.85 take-home (£132.25 gross, £26.40 tax, £0.00 NI). Load'
                                            ' the new payslip into Paid right and check the tax, NI and hours.'})
        self.assertIn({'date': '2027-02-14', 'title': 'Your 21st birthday: minimum wage rate changes',
                       'body': 'From the start of your first pay period after this date, you are entitled to the 21 and'
                               ' over (National Living Wage) rate. Check your hourly rate.'}, items)
        ics = M.make_ics(items)
        self.assertTrue(ics.startswith('BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'))
        self.assertTrue(all(len(line) <= 75 for line in ics.split('\r\n')))
        self.assertEqual(ics.count('BEGIN:VEVENT'), len(items))

    def test_cause_finders(self):
        job = M.new_job({'name': 'Cafe', 'freq': 'monthly', 'code': '1257L'})
        slip = M.parse_payslip_text('Cafe\nPay date 28/08/2026\nTax code 1257L\nBasic pay 1,500.00\nPAYE 90.20\n'
                                    'NI 9.03\nNet pay 1,400.77\n')
        chk = M.check_slip(slip, job, {'person': {}, 'earlier': []})
        lines = {l['key']: l for l in chk['lines']}
        self.assertEqual(lines['tax']['cause'], 'The tax taken (£90.20) matches your code 1257L on a week 1 or month 1'
                                                ' basis (each payday taxed on its own).')
        self.assertTrue(lines['tax']['assumed'])
        self.assertEqual(lines['ni']['cause'], 'The NI taken matches letter J (deferred, 2%).')
        loan = M.check_slip(M.parse_payslip_text('Cafe\nPay date 28/08/2026\nTax code 1257L\nBasic pay 2,500.00\n'
                                                 'Student loan 23.00\n'), job, {'person': {}})
        self.assertIn('matches Plan 1', next(l for l in loan['lines'] if l['key'] == 'sl')['cause'])
        enrolled = dict(job, pension={'status': 'enrolled', 'basis': 'qualifying', 'eePct': 5, 'method': 'net'})
        pen = M.check_slip(M.parse_payslip_text('Cafe\nPay date 28/08/2026\nBasic pay 2,000.00\nPension 35.52\n'),
                           enrolled, {'person': {}})
        self.assertIn('3% of qualifying earnings under relief at source',
                      next(l for l in pen['lines'] if l['key'] == 'pension')['cause'])

    def test_minimum_wage_shortfall_and_studying_loans(self):
        setup = {'person': {'name': 'Sam', 'dob': '2004-01-01', 'studying': True},
                 'jobs': [{'id': 'shop', 'name': 'Corner Shop', 'freq': 'weekly', 'code': 'BR', 'plan': 'plan2',
                           'payLag': 0, 'holiday': 'rolled-up'}], 'settings': {'asOf': '2026-12-12'}}
        slip = ('Corner Shop\nPay date 04/12/2026\nPeriod 30/11/2026 to 06/12/2026\nTax code BR\n'
                'Basic pay 30 10.00 300.00\nTax 60.00\nStudent loan 12.00\nNet pay 228.00\n')
        p = M.build_project(setup, [{'name': 'shop.txt', 'text': slip}])['project']
        an = M.analyse(p)
        row = an['jobs'][0]['hours']['rows'][0]
        self.assertEqual(row['nmw']['short'], 30 * 1271 - 30000)
        chk = an['slips'][p['payslips'][0]['id']]
        self.assertIn('below the minimum wage', ' '.join(next(l for l in chk['lines'] if l['key'] == 'pay')['explain']))
        whos = [a['who'] for a in an['actions']]
        self.assertEqual(sorted(whos), ['hmrc', 'payroll', 'slc'])  # code BR on low pay wastes the allowance too
        self.assertIn('please refund these', an['actions'][whos.index('slc')]['message']['body'])
        self.assertEqual(an['jobs'][0]['hours']['holiday']['verdict'], 'differs')


# --------------------------------------------------------------------------
# PDF payslips
# --------------------------------------------------------------------------
class PdfTest(unittest.TestCase):
    PDF = os.path.join(ROOT, 'samples', 'pdf', 'fernside-2026-11.pdf')

    def test_sample_pdf_is_made_the_same_way_every_time(self):
        with open(self.PDF, 'rb') as f:
            data = f.read()
        self.assertEqual(PDF_MAKER.build(read('samples/payslips/fernside-2026-11.txt')), data)
        self.assertTrue(data.startswith(b'%PDF-1.4'))
        self.assertIn(b'/FlateDecode', data)
        self.assertIn(b'/ToUnicode', data)
        self.assertIn(b'/BaseFont /Helvetica', data)
        self.assertNotIn(b'Jordan', data)  # the text is only inside compressed streams

    def test_sample_pdf_reads_as_the_same_payslip_as_the_text(self):
        text = pdftext.read_pdf(self.PDF)[0]
        lines = text.split('\n')
        self.assertEqual(lines[:2], ['FERNSIDE LEISURE CENTRE', 'Payslip'])
        self.assertEqual(lines[-1].split(), ['Payment', 'method:', 'BACS'])
        self.assertRegex(text, r'Tax Code {2,}NI Letter {2,}Pay Date {2,}Tax Period\n1257L {2,}A {2,}25/11/2026 {2,}Month 8')
        self.assertIn('\n\nPayments', text)  # the gap above the payments table is kept as a blank line
        from_pdf = M.parse_payslip_text(text, 'payslip')
        from_text = M.parse_payslip_text(read('samples/payslips/fernside-2026-11.txt'), 'payslip')
        from_pdf.pop('id')
        from_text.pop('id')
        self.assertEqual(from_pdf, from_text)

    def test_pdf_without_text_says_it_looks_scanned(self):
        pdf = PDF_MAKER.PdfWriter()
        catalog = pdf.add('<< /Type /Catalog /Pages 2 0 R >>')
        pdf.add('<< /Type /Pages /Kids [3 0 R] /Count 1 >>')
        pdf.add('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /XObject << /Im1 5 0 R >> >>'
                ' /Contents 4 0 R >>')
        pdf.stream('', b'q 500 0 0 700 40 60 cm /Im1 Do Q\n')
        pdf.stream('/Type /XObject /Subtype /Image /Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8',
                   b'\x00\xff\xff\x00')
        with self.assertRaises(pdftext.PdfTextError) as e:
            pdftext.extract_text(pdf.write(catalog))
        self.assertIn('looks like a scanned payslip', str(e.exception))

    def test_other_unreadable_pdfs(self):
        with self.assertRaisesRegex(pdftext.PdfTextError, 'not a PDF'):
            pdftext.extract_text(b'Hello, this is text')
        locked = text_pdf([[(50, 700, 'Pay date 28/11/2026')]]).replace(b'/Root 1 0 R', b'/Root 1 0 R /Encrypt 9 0 R')
        with self.assertRaisesRegex(pdftext.PdfTextError, 'encrypted'):
            pdftext.extract_text(locked)
        blank = PDF_MAKER.PdfWriter()
        catalog = blank.add('<< /Type /Catalog /Pages 2 0 R >>')
        blank.add('<< /Type /Pages /Kids [3 0 R] /Count 1 >>')
        blank.add('<< /Type /Page /Parent 2 0 R /Contents 4 0 R >>')
        blank.stream('', b'0 0 m 100 100 l S\n')
        with self.assertRaisesRegex(pdftext.PdfTextError, 'No text was found'):
            pdftext.extract_text(blank.write(catalog))

    def test_columns_lines_hex_streams_and_fallback_encoding(self):
        # Drawn out of order, one figure a little off its label's baseline, through an ASCIIHex stream,
        # with a font that has no ToUnicode map (so the pound sign comes from WinAnsiEncoding).
        data = text_pdf([[(300, 600, '1,234.56'), (50, 600, 'Net pay'), (50, 614, 'Gross pay'), (300, 614.4, '1,500.00'),
                          (50, 560, 'Tax code \xa31257L'), (200, 560, 'later')]], content_filter='hex')
        lines = pdftext.extract_text(data).split('\n')
        self.assertEqual(len(lines), 4)
        self.assertRegex(lines[0], r'^Gross pay {2,}1,500\.00$')
        self.assertRegex(lines[1], r'^Net pay {2,}1,234\.56$')
        self.assertEqual(lines[2], '')
        self.assertRegex(lines[3], r'^Tax code £1257L {2,}later$')

    def test_object_streams_composite_fonts_and_cmap_arrays(self):
        cmap = (b'/CIDInit /ProcSet findresource begin 12 dict begin begincmap\n1 begincodespacerange\n<0000> <FFFF>\n'
                b'endcodespacerange\n2 beginbfchar\n<0004> <0020>\n<0005> <00A3>\nendbfchar\n1 beginbfrange\n'
                b'<0001> <0003> [<0050> <0061> <0079>]\nendbfrange\n1 beginbfrange\n<0010> <0019> <0030>\nendbfrange\n'
                b'endcmap end end\n')
        packed = [b'<< /Type /Catalog /Pages 102 0 R >>', b'<< /Type /Pages /Kids [103 0 R] /Count 1 >>',
                  b'<< /Type /Page /Parent 102 0 R /Resources << /Font << /F1 1 0 R >> >> /Contents 3 0 R >>']
        offsets, body = [], b''
        for obj in packed:
            offsets.append(len(body))
            body += obj + b'\n'
        head = b' '.join(b'%d %d' % (101 + i, off) for i, off in enumerate(offsets)) + b'\n'
        pdf = PDF_MAKER.PdfWriter()
        pdf.add('<< /Type /Font /Subtype /Type0 /BaseFont /AAAAAA+Arial /Encoding /Identity-H /DescendantFonts [4 0 R]'
                ' /ToUnicode 2 0 R >>')
        pdf.stream('', cmap)
        pdf.stream('', b'BT /F1 12 Tf 60 700 Td <0001000200030004> Tj [<0005> -300 <00110012>] TJ ET')
        pdf.add('<< /Type /Font /Subtype /CIDFontType2 /BaseFont /AAAAAA+Arial /DW 500 /W [1 [667 556 500] 4 4 278] >>')
        pdf.stream('/Type /ObjStm /N 3 /First %d' % len(head), head + body)
        self.assertEqual(pdftext.extract_text(pdf.write(101)), 'Pay £ 12')  # a word gap in the TJ array is one space

    def test_fake_bold_rotated_text_and_png_predictors(self):
        run = pdftext.runs_to_text
        base = {'size': 10, 'em': 10, 'space': 2.78}
        runs = [dict(base, x=50, y=700, end=80, text='Total'), dict(base, x=50.4, y=700, end=80.4, text='Total'),
                dict(base, x=81, y=700, end=100, text='pay')]
        self.assertEqual(run(runs), 'Total pay')
        rotated = PDF_MAKER.PdfWriter()
        catalog = rotated.add('<< /Type /Catalog /Pages 2 0 R >>')
        rotated.add('<< /Type /Pages /Kids [3 0 R] /Count 1 >>')
        rotated.add('<< /Type /Page /Parent 2 0 R /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>')
        rotated.stream('', b'BT /F1 40 Tf 0.7 0.7 -0.7 0.7 100 100 Tm (COPY) Tj ET BT /F1 10 Tf 50 700 Td (Net pay 5.00) Tj ET')
        rotated.add('<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>')
        self.assertEqual(pdftext.extract_text(rotated.write(catalog)), 'Net pay 5.00')
        params = {'Predictor': 12, 'Columns': 3}
        doc = pdftext.Document(text_pdf([[(1, 1, 'x')]]))
        self.assertEqual(pdftext._predict(bytes([0, 1, 2, 3, 2, 1, 1, 1]), params, doc), bytes([1, 2, 3, 2, 3, 4]))
        mapping, lengths = pdftext.parse_cmap('1 begincodespacerange <00> <FF> endcodespacerange 1 beginbfchar <41> '
                                              '<00410042> endbfchar')
        self.assertEqual((mapping, lengths), ({b'A': 'AB'}, [1]))

    def test_a_pdf_with_a_payslip_on_each_page_is_split(self):
        pages = [[(50, 700, 'Fernside Leisure Centre'), (50, 680, 'Pay date: %s' % d), (50, 660, 'Basic pay'),
                  (300, 660, '100.00')] for d in ('25/10/2026', '25/11/2026')]
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'two.pdf')
            with open(path, 'wb') as f:
                f.write(text_pdf(pages))
            items = inputs.read_file(path)
            self.assertEqual([i.get('page') for i in items], [1, 2])
            built = inputs.assemble([path], None, '2026-12-12')
            self.assertEqual([r['name'] for r in built['reports']], ['two.pdf (page 1)', 'two.pdf (page 2)'])
            self.assertEqual(sorted(s['payDate'] for s in built['project']['payslips']), ['2026-10-25', '2026-11-25'])


# --------------------------------------------------------------------------
# The command line
# --------------------------------------------------------------------------
HARBOUR_2024 = """Harbour Cafe
Pay date: 28/06/2024
Tax code: 1257L
Tax period: Month 3
Basic pay 80 11.44 915.20
PAYE Tax 0.00
National Insurance 0.00
Net pay 915.20
"""

HARBOUR_2026 = """Harbour Cafe
Pay date: 27/02/2026
Tax code: BR
Tax period: Month 11
Basic pay 100 12.21 1,221.00
PAYE Tax 244.20
National Insurance 13.84
Net pay 962.96
"""


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def path(self, name):
        return os.path.join(self.dir, name)

    def write(self, name, text):
        with open(self.path(name), 'w', encoding='utf-8') as f:
            f.write(text)
        return self.path(name)

    def sample_check(self, *extra):
        return run_cli('check', os.path.join(ROOT, 'samples', 'payslips'), os.path.join(ROOT, 'samples', 'shifts'),
                       '--setup', os.path.join(ROOT, 'samples', 'jordan-setup.json'), *extra)

    def test_check_prints_a_summary_and_exits_1_when_something_needs_raising(self):
        code, out, err = self.sample_check()
        self.assertEqual((code, err), (1, ''))
        for expected in ['Paid right: check as of 12 Dec 2026', 'Jordan Ellery: 2 jobs, 22 payslips, 73 shifts.',
                         'northgate-timesheet.csv', 'row 50: Shift marked "Declined": skipped.',
                         'Northgate Tap Room, 9 Nov to 15 Nov 2026 (paid 20 Nov 2026): worked 16.5 h, paid for 13 h, 3.5 h'
                         ' short, about £40.25.', 'Suggested codes: Fernside Leisure Centre 931L, Northgate Tap Room 326L.',
                         '1. Ask HMRC to correct your tax code (about £692.93)', 'Result: something needs raising']:
            self.assertIn(expected, out)

    def test_check_writes_every_output(self):
        names = {k: self.path(v) for k, v in [('html', 'r.html'), ('csv', 'c.csv'), ('ledger', 'l.csv'), ('ics', 'r.ics'),
                                              ('save', 'check.json')]}
        code, out, _ = self.sample_check(*[x for k, v in names.items() for x in ('--' + k, v)])
        self.assertEqual(code, 1)
        with open(names['ledger'], 'rb') as f:
            ledger = f.read()
        self.assertTrue(ledger.startswith(b'\xef\xbb\xbfJob,Pay date,'))
        self.assertIn(b'\r\n', ledger)
        with open(names['ics'], encoding='utf-8', newline='') as f:
            self.assertEqual(f.read(), M.make_ics(M.reminders(sample_project(), M.analyse(sample_project()))))
        loaded = inputs.load_check(names['save'])
        self.assertEqual(len(loaded['payslips']), 22)
        with open(names['html'], encoding='utf-8') as f:
            self.assertIn('<h1>Payslip check for Jordan Ellery</h1>', f.read())
        self.assertIn('Saved the check to ' + names['save'], out)

    def test_check_exits_0_when_nothing_needs_raising(self):
        code, out, _ = run_cli('check', os.path.join(ROOT, 'samples', 'payslips', 'fernside-2026-04.txt'), '--setup',
                               os.path.join(ROOT, 'samples', 'jordan-setup.json'))
        self.assertEqual(code, 0, out)
        self.assertIn('Result: nothing needs raising.', out)

    def test_check_exits_2_on_reading_errors(self):
        code, out, _ = run_cli('check', self.path('missing.csv'), os.path.join(ROOT, 'samples', 'payslips',
                                                                              'fernside-2026-11.txt'))
        self.assertEqual(code, 2)
        self.assertIn('There is no file or folder with this name.', out)
        sheet = self.write('payslips.xlsx', 'not really')
        code, out, _ = run_cli('check', sheet)
        self.assertEqual(code, 2)
        self.assertIn('Save the spreadsheet as CSV', out)
        code, _, err = run_cli('check', os.path.join(ROOT, 'samples'), '--setup', self.path('nope.json'))
        self.assertEqual(code, 2)
        self.assertIn('Could not read the setup file', err)
        bad_setup = self.write('setup.json', json.dumps({'jobs': [{'name': 'Cafe', 'freq': 'daily'}]}))
        code, _, err = run_cli('check', os.path.join(ROOT, 'samples', 'payslips'), '--setup', bad_setup)
        self.assertEqual(code, 2)
        self.assertIn('the job "Cafe" has "freq": "daily"; use one of weekly, fortnightly, fourweekly, monthly.', err)
        code, _, err = run_cli('check', os.path.join(ROOT, 'samples'), '--as-of', 'soon')
        self.assertEqual(code, 2)
        self.assertIn('--as-of should be a date', err)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(run_cli('check')[0], 2)
            self.assertEqual(run_cli('fly')[0], 2)

    def test_check_reads_a_whole_folder_with_its_setup_and_pdf(self):
        code, out, _ = run_cli('check', os.path.join(ROOT, 'samples'))
        self.assertEqual(code, 1)
        self.assertIn('jordan-setup.json                    setup          person and jobs', out)
        self.assertIn('fernside-2026-11.pdf                 payslip PDF    0 payslips added, 1 already loaded', out)
        self.assertIn('Not read (not payslips, shifts or checks): make_pdf_sample.py, make_samples.py', out)

    def test_scanned_pdf_is_a_reading_error(self):
        pdf = PDF_MAKER.PdfWriter()
        catalog = pdf.add('<< /Type /Catalog /Pages 2 0 R >>')
        pdf.add('<< /Type /Pages /Kids [3 0 R] /Count 1 >>')
        pdf.add('<< /Type /Page /Parent 2 0 R /Resources << /XObject << /Im 5 0 R >> >> /Contents 4 0 R >>')
        pdf.stream('', b'q 100 0 0 100 0 0 cm /Im Do Q')
        pdf.stream('/Subtype /Image /Width 1 /Height 1 /BitsPerComponent 8 /ColorSpace /DeviceGray', b'\x80')
        with open(self.path('scan.pdf'), 'wb') as f:
            f.write(pdf.write(catalog))
        code, out, _ = run_cli('check', self.path('scan.pdf'), os.path.join(ROOT, 'samples', 'payslips',
                                                                           'fernside-2026-11.txt'))
        self.assertEqual(code, 2)
        self.assertIn('it looks like a scanned payslip', out)
        code, _, err = run_cli('pdf', self.path('scan.pdf'))
        self.assertEqual(code, 2)
        self.assertIn('scanned', err)

    def test_payday_adds_new_files_to_a_saved_check(self):
        early = os.path.join(self.dir, 'early')
        os.mkdir(early)
        for month in ('04', '05', '06', '07', '08', '09', '10'):
            self.write(os.path.join('early', 'fernside-2026-%s.txt' % month), read('samples/payslips/fernside-2026-%s.txt' % month))
        self.assertEqual(run_cli('check', early, '--setup', os.path.join(ROOT, 'samples', 'jordan-setup.json'), '--as-of',
                                 '2026-11-01', '--save', self.path('oct.json'))[0], 0)
        new = [os.path.join(ROOT, 'samples', 'payslips', 'fernside-2026-11.txt'), os.path.join(ROOT, 'samples', 'pdf',
                                                                                               'fernside-2026-11.pdf')]
        code, out, _ = run_cli('payday', self.path('oct.json'), *new, '--as-of', '2026-11-28', '--save', self.path('nov.json'))
        self.assertEqual(code, 0, out)
        self.assertIn('Fernside Leisure Centre, paid 25 Nov 2026 (M8): Matches', out)
        self.assertIn('      Tax-free pay to date: 8 × £1,048.26 = £8,386.08 (code 1257, worked out as HMRC\'s tables do).',
                      out)
        self.assertIn('Already loaded (same job, pay date and amounts): skipped.', out)
        self.assertIn('Tax year 2026 to 2027 (as of 28 Nov 2026)', out)
        self.assertEqual(len(inputs.load_check(self.path('nov.json'))['payslips']), 8)
        code, out, _ = run_cli('payday', self.path('nov.json'), new[0], '--as-of', '2026-11-28')
        self.assertEqual(code, 0)
        self.assertIn('No new payslips in these files.', out)

    def test_payday_exits_1_for_a_payslip_that_differs(self):
        self.assertEqual(self.sample_check('--save', self.path('check.json'))[0], 1)
        wrong = self.write('fernside-2026-12.txt', read('samples/payslips/fernside-2026-11.txt').replace(
            '25/11/2026   Month 8', '23/12/2026   Month 9').replace('PAYE Tax                           0.00',
                                                                    'PAYE Tax                           25.00')
            .replace('Taxable Pay To Date   6,520.80', 'Taxable Pay To Date   7,090.80')
            .replace('Tax Paid To Date      0.00', 'Tax Paid To Date      25.00'))
        code, out, _ = run_cli('payday', self.path('check.json'), wrong, '--as-of', '2026-12-23')
        self.assertEqual(code, 1)
        self.assertIn('Income tax: payslip £25.00, expected £0.00. Differs', out)
        self.assertEqual(run_cli('payday', self.path('none.json'), wrong)[0], 2)

    def test_letters(self):
        with tempfile.TemporaryDirectory() as out:
            code, text, _ = run_cli('letters', os.path.join(ROOT, 'samples', 'payslips'), os.path.join(ROOT, 'samples', 'shifts'),
                                    '--setup', os.path.join(ROOT, 'samples', 'jordan-setup.json'), '-o', out)
            self.assertEqual(code, 1)
            self.assertEqual(sorted(os.listdir(out)), ['hmrc.txt', 'payroll-northgate-tap-room-short.txt',
                                                       'payroll-northgate-tap-room.eml'])
            eml = _read(os.path.join(out, 'payroll-northgate-tap-room.eml'))
            self.assertIn('Subject: Questions about my payslips', eml)
            self.assertIn('   My shifts:', eml)
            short = _read(os.path.join(out, 'payroll-northgate-tap-room-short.txt'))
            self.assertTrue(short.startswith('Hi, 3 quick questions about my pay at Northgate Tap Room:'))
            self.assertIn('931L', _read(os.path.join(out, 'hmrc.txt')))

    def test_next(self):
        code, out, _ = run_cli('next', os.path.join(ROOT, 'samples', 'payslips'), os.path.join(ROOT, 'samples', 'shifts'),
                               '--setup', os.path.join(ROOT, 'samples', 'jordan-setup.json'))
        self.assertEqual(code, 0)
        self.assertIn('Northgate Tap Room, paid about Fri 18 Dec 2026 for 7 Dec to 13 Dec: about £105.85 take-home', out)
        self.assertIn('gross £132.25, tax £26.40 (BR), NI £0.00.', out)
        code, out, _ = run_cli('next', os.path.join(ROOT, 'samples', 'shifts'))
        self.assertIn('No next payslip to forecast', out)

    def test_tables(self):
        code, out, _ = run_cli('tables', '1257L', '--pay', '3000', '--year', '2026-27')
        self.assertEqual(code, 0)
        self.assertIn('Tax-free pay for one month: £1,048.26 (code 257 in Tables A: £214.92, plus 2 × £416.67 for each'
                      ' 500 of the code).', out)
        rows = [l.split() for l in out.splitlines() if re.match(r'\s+\d+\s+\d+\s', l)]
        self.assertEqual(rows[0], ['1', '1', '£1,048.26', '£3,000.00', '£390.20', '£390.20'])
        self.assertEqual(rows[1][-1], '£390.40')
        self.assertEqual(len(rows), 12)
        self.assertIn('Total tax for the year on £3,000.00 a month: £4,684.00 on £36,000.00.', out)
        code, out, _ = run_cli('tables', 'K475', '--freq', 'weekly')
        self.assertIn('Additional taxable pay for one week: £91.52', out)
        self.assertEqual(len([l for l in out.splitlines() if re.match(r'\s+\d+\s+\d+\s', l)]), 52)
        code, out, _ = run_cli('tables', 'BR', '--freq', 'fourweekly', '--pay', '400')
        self.assertIn('Total tax for the year on £400.00 a four weeks: £1,040.00', out)
        code, _, err = run_cli('tables', 'Q99')
        self.assertEqual(code, 2)
        self.assertIn('is not a tax code', err)

    def test_merge(self):
        self.assertEqual(run_cli('check', os.path.join(ROOT, 'samples', 'payslips', 'northgate-payslips-export.csv'),
                                 os.path.join(ROOT, 'samples', 'payslips', 'fernside-2026-04.txt'), '--setup',
                                 os.path.join(ROOT, 'samples', 'jordan-setup.json'), '--as-of', '2026-12-01', '--save',
                                 self.path('phone.json'))[0], 1)
        self.assertEqual(run_cli('check', os.path.join(ROOT, 'samples', 'payslips'), '--as-of', '2026-11-30', '--save',
                                 self.path('laptop.json'))[0], 1)
        code, out, _ = run_cli('merge', self.path('laptop.json'), self.path('phone.json'), '-o', self.path('both.json'))
        self.assertEqual(code, 0)
        self.assertIn('Keeping the settings of ' + self.path('phone.json') + ' (as of 1 Dec 2026), the newer check', out)
        self.assertIn('Payslips added: 7 (Fernside Leisure Centre 7); 15 already there.', out)
        both = inputs.load_check(self.path('both.json'))
        self.assertEqual((len(both['payslips']), len(both['jobs']), both['settings']['asOf']), (22, 2, '2026-12-01'))
        self.assertEqual(len({s['id'] for s in both['payslips']}), 22)
        self.assertEqual(run_cli('merge', self.path('both.json'), self.path('gone.json'), '-o', self.path('x.json'))[0], 2)

    def test_report_covers_every_year_and_is_self_contained(self):
        self.write('harbour-2024-06.txt', HARBOUR_2024)
        self.write('harbour-2026-02.txt', HARBOUR_2026)
        code, out, _ = run_cli('report', os.path.join(ROOT, 'samples', 'payslips'), os.path.join(ROOT, 'samples', 'shifts'),
                               self.dir, '--setup', os.path.join(ROOT, 'samples', 'jordan-setup.json'), '-o',
                               self.path('history.html'))
        self.assertEqual(code, 0, out)
        self.assertIn('24 payslips in 3 tax years (2024 to 2025, 2025 to 2026, 2026 to 2027)', out)
        with open(self.path('history.html'), encoding='utf-8') as f:
            html = f.read()
        self.assertNotRegex(html, r'(?i)(src|href)\s*=\s*["\']?\s*https?://')
        self.assertNotIn('http://', html)
        self.assertNotIn('https://', html)
        self.assertNotIn(EM_DASH, html)
        for colour in ('#d2e5da', '#1e4a3b', '#4b3f9e', '#c32d3a'):
            self.assertIn(colour, html)
        for label, deadline in [('2024 to 2025', '5 April 2029'), ('2025 to 2026', '5 April 2030'),
                                ('2026 to 2027', '5 April 2031')]:
            self.assertIn('Tax year ' + label, html)
            self.assertIn(deadline, html)
        self.assertIn('HMRC accepts claims for tax overpaid in 2025 to 2026 until 5 April 2030', html)
        self.assertIn('Harbour Cafe', html)
        self.assertIn('Questions about my payslips', html)
        self.assertLess(html.index('Tax year 2026 to 2027'), html.index('Tax year 2024 to 2025'))
        self.assertEqual(report.refund_deadline('2024-25'), '2029-04-05')

    def test_pdf_command(self):
        code, out, _ = run_cli('pdf', os.path.join(ROOT, 'samples', 'pdf', 'fernside-2026-11.pdf'))
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith('FERNSIDE LEISURE CENTRE\nPayslip\n'))
        code, _, err = run_cli('pdf', os.path.join(ROOT, 'samples', 'payslips', 'fernside-2026-11.txt'))
        self.assertEqual(code, 2)
        self.assertIn('This is not a PDF file.', err)

    def test_entry_point_runs_from_the_repository_root(self):
        res = subprocess.run([sys.executable, os.path.join('companion', 'paid_right.py'), 'tables', '1257L', '--pay', '3000',
                              '--year', '2026-27'], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn('£390.20', res.stdout)
        res = subprocess.run([sys.executable, os.path.join('companion', 'paid_right.py'), '--help'], cwd=ROOT,
                             capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(res.returncode, 0)
        for command in ('check', 'payday', 'tables', 'merge', 'report', 'pdf'):
            self.assertIn(command, res.stdout)


class AuditTest(unittest.TestCase):
    """The same cases as tests/test_audit.js: what the fresh-eyes review found."""
    HARBOUR = '\n'.join([
        'Harbour Cafe Ltd',
        'Name            Payroll No   Pay Date     Tax Code   NI Letter   Tax Period',
        'A Tester        40117        28/11/2026   1257L      A           9',
        'Basic Pay       160.00 hrs @ 12.71                2,033.60',
        'PAYE Tax                                            239.20',
        'National Insurance                                   78.84',
        'Net Pay                                           1,715.56'])

    def from_csv(self, csv, person=None):
        p = M.empty_project()
        p['person'].update(person or {})
        M.import_file(p, {'name': 'harbour.csv', 'text': csv})
        return p, M.analyse(p, {'asOf': '2026-12-12'})

    def test_header_with_extra_column(self):
        s = M.parse_payslip_text(self.HARBOUR, {})
        self.assertEqual([s['payDate'], s['code'], s['period'], s['niLetter'], s['employer']],
                         ['2026-11-28', '1257L', 9, 'A', 'Harbour Cafe Ltd'])

    def test_period_from_pay_date(self):
        p = M.empty_project()
        M.import_file(p, {'name': 'harbour.txt', 'text': self.HARBOUR})
        chk = M.analyse(p, {'asOf': '2026-12-12'})['slips'][p['payslips'][0]['id']]
        self.assertTrue(any('prints month 9, but a payment on 28 Nov 2026 falls in month 8' in n for n in chk['notes']))

    def test_breaks_in_words(self):
        got = M.parse_rota_text('Mon 7 Dec 9:00-17:00 (1 hr break) Lantern')['shifts']
        self.assertEqual([[s['hours'], s['breakMins'], s['employer']] for s in got], [[7, 60, 'Lantern']])
        self.assertEqual([M.parse_break('break 45'), M.parse_break('0.5 h break'), M.parse_break('no break')], [45, 30, None])

    def test_paydays(self):
        self.assertEqual(M.payday_pattern(['2026-09-25', '2026-10-30', '2026-11-27']), {'kind': 'last-friday'})
        self.assertEqual(M.payday_pattern(['2026-09-30', '2026-10-30', '2026-11-30']), {'kind': 'last-working-day'})
        self.assertEqual(M.payday_pattern(['2026-09-15', '2026-10-15', '2026-11-13']), {'kind': 'day', 'day': 15})
        self.assertEqual(M.next_paydays('2026-11-27', 'monthly', '2027-03-31', ['2026-09-25', '2026-10-30', '2026-11-27']),
                         ['2026-12-24', '2027-01-29', '2027-02-26', '2027-03-25'])
        self.assertEqual(M.next_paydays('2026-12-18', 'weekly', '2027-01-08'), ['2026-12-24', '2026-12-31', '2027-01-08'])

    def test_no_code(self):
        p, an = self.from_csv('Pay date,Employer,Hours,Rate,Gross pay,Tax,NI,Net pay\n'
                              '27/11/2026,Harbour Cafe,40,12.71,508.40,0,0,508.40\n')
        self.assertEqual(p['jobs'][0]['code'], '')
        self.assertEqual([f['kind'] for f in an['years'][an['currentYear']]['findings']], ['no-code'])

    def test_age_not_set(self):
        p, an = self.from_csv('Pay date,Employer,Tax code,Hours,Rate,Gross pay,Tax,NI,Net pay\n'
                              '27/11/2026,Harbour Cafe,1257L,40,11.00,440.00,0,0,440.00\n')
        pay = [l for l in an['slips'][p['payslips'][0]['id']]['lines'] if l['key'] == 'pay'][0]
        self.assertEqual(pay['verdict'], 'ok')
        self.assertIn('Add your date of birth', ' '.join(pay['explain']))
        p, an = self.from_csv('Pay date,Employer,Tax code,Hours,Rate,Gross pay,Tax,NI,Net pay\n'
                              '27/11/2026,Harbour Cafe,1257L,40,7.00,280.00,0,0,280.00\n')
        pay = [l for l in an['slips'][p['payslips'][0]['id']]['lines'] if l['key'] == 'pay'][0]
        self.assertEqual(pay['verdict'], 'differs')
        self.assertIn('below every minimum wage rate', ' '.join(pay['explain']))

    def test_gross_only_and_loan(self):
        p, an = self.from_csv('Pay date,Employer,Tax code,Gross pay,Tax,NI,Student loan,Net pay\n'
                              '27/11/2026,Harbour Cafe,1257L,2500.00,0,0,40.00,2460.00\n', {'loanPlan': 'plan2'})
        lines = an['slips'][p['payslips'][0]['id']]['lines']
        self.assertEqual([l for l in lines if l['key'] == 'pay'][0]['verdict'], 'info')
        payroll = [a for a in an['actions'] if a['who'] == 'payroll'][0]
        loan = [i for i in payroll['items'] if i['kind'] == 'loan'][0]
        self.assertIn('student loan £40.00 taken, but £4.00 looks right', loan['text'])

    def test_refund_next(self):
        _, an = self.from_csv('Pay date,Employer,Tax code,Gross pay,Taxable pay to date,Tax,Tax paid to date,NI,Net pay\n'
                              '27/11/2026,Harbour Cafe,1257L,400.00,10000.00,80.00,1200.00,0,320.00\n')
        self.assertEqual(an['next'][0]['payDate'], '2026-12-24')
        self.assertLess(an['next'][0]['tax'], 0)
        self.assertIn('The tax is a refund of', ' '.join(an['next'][0]['notes']))

    def test_setup_columns(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, 'my-payslips.csv'), 'w', encoding='utf-8') as f:
                f.write('When,Ref,Before,HMRC,Nat Ins,Banked\n27/11/2026,x1,508.40,0,0,508.40\n')
            with open(os.path.join(d, 'setup.json'), 'w', encoding='utf-8') as f:
                json.dump({'person': {'name': 'A. Tester'}, 'jobs': [{'name': 'Harbour Cafe', 'code': '1257L'}],
                           'columns': {'my-payslips.csv': ['payDate', None, 'gross', 'tax', 'ni', 'net']}}, f)
            built = inputs.assemble([os.path.join(d, 'my-payslips.csv')], os.path.join(d, 'setup.json'), '2026-12-12')
        slips = built['project']['payslips']
        self.assertEqual([(s['payDate'], s['totals']['net']) for s in slips], [('2026-11-27', 50840)])

    def test_setup_file_opens(self):
        r = M.load_project(json.dumps({'person': {'name': 'A. Tester'}, 'jobs': [{'name': 'Harbour Cafe', 'code': '1257L'}]}))
        self.assertEqual([j['name'] + ' ' + j['code'] for j in r['project']['jobs']], ['Harbour Cafe 1257L'])
        self.assertEqual(r['project']['payslips'], [])


class HouseStyleTest(unittest.TestCase):
    def test_no_em_dashes_in_the_companion_files(self):
        paths = [os.path.join(ROOT, 'samples', 'make_pdf_sample.py'), os.path.join(ROOT, 'tests', 'parity_dump.js')]
        for folder in ('companion', 'tests'):
            for base, dirs, names in os.walk(os.path.join(ROOT, folder)):
                dirs[:] = [d for d in dirs if d != '__pycache__']
                paths += [os.path.join(base, n) for n in names if n.endswith(('.py', '.md', '.js'))]
        for p in paths:
            with open(p, encoding='utf-8') as f:
                self.assertNotIn(EM_DASH, f.read(), p)

    def test_inputs_decode_like_the_browser(self):
        self.assertEqual(inputs.decode('\ufeffPay £5'.encode('utf-8')), 'Pay £5')
        self.assertEqual(inputs.decode(b'Pay \xa35 \x80 \x81'), 'Pay £5 € \x81')


if __name__ == '__main__':
    unittest.main()
