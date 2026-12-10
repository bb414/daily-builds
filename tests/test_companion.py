"""Direct tests of the Python companion (companion/whatmoved).

These check the port on its own terms: reading messy exports, dates and
amounts in their many forms, matching deals between weeks, the bridge, and
the command line. tests/test_agreement.py checks it against the app.
"""

import base64
import contextlib
import io
import math
import os
import random
import subprocess
import sys
import tempfile
import unittest
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
COMPANION = os.path.join(ROOT, 'companion')
sys.path.insert(0, COMPANION)

from whatmoved import cli  # noqa: E402
from whatmoved import model as wm  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'sample')


def sample(*parts):
    with open(os.path.join(SAMPLE, *parts), 'rb') as f:
        return {'name': parts[-1], 'text': f.read().decode('utf-8')}


def amount(raw, decimal_comma=False):
    return wm.parse_amount(raw, decimal_comma)


# ------------------------------------------------------------ text and JavaScript behaviour

class TextTests(unittest.TestCase):
    def test_clean_collapses_odd_spaces(self):
        self.assertEqual(wm.clean('\u00a0 Acme\t\u2007Ltd \u202f'), 'Acme Ltd')
        self.assertEqual(wm.clean(None), '')
        self.assertEqual(wm.clean(12), '12')

    def test_norm_key_drops_company_endings_and_accents(self):
        self.assertEqual(wm.norm_key('Café Crème Ltd.'), 'cafe creme')
        self.assertEqual(wm.norm_key('Bravo & Sons PLC'), 'bravo and sons')
        self.assertEqual(wm.norm_key('ACME Limited'), wm.norm_key('Acme Ltd'))

    def test_norm_header_strips_deal_prefixes(self):
        self.assertEqual(wm.norm_header('Deal - Title'), 'title')
        self.assertEqual(wm.norm_header('Opportunity Name'), 'name')
        self.assertEqual(wm.norm_header('Probability (%)'), 'probability')

    def test_similarity(self):
        self.assertEqual(wm.similarity('Acme renewal', 'ACME  renewal'), 1)
        self.assertEqual(wm.similarity('', ''), 1)
        self.assertEqual(wm.similarity('ab', 'cd'), 0)
        self.assertAlmostEqual(wm.similarity('Acme renewal', 'Acme renewals'), 20 / 21)

    def test_owner_key_reads_each_way_of_writing_a_name(self):
        for raw in ('Callum Reid', 'Reid, Callum', 'callum.reid@example.com', '  CALLUM   REID '):
            self.assertEqual(wm.owner_key(raw), 'callum reid', raw)
        self.assertEqual(wm.owner_key(''), '')


class JavaScriptBehaviourTests(unittest.TestCase):
    def test_round_half_up_is_not_bankers_rounding(self):
        self.assertEqual(round(2.5), 2)  # Python's own rounding, which the port must not use
        self.assertEqual(wm.round_half_up(2.5), 3)
        self.assertEqual(wm.round_half_up(0.5), 1)
        self.assertEqual(wm.round_half_up(-2.5), -2)

    def test_numbers_print_as_javascript_prints_them(self):
        cases = [(67500.0, '67500'), (0.1 + 0.2, '0.30000000000000004'), (1e21, '1e+21'), (1e-7, '1e-7'), (-0.0, '0'),
                 (123456789012345680000.0, '123456789012345680000'), (1234.565, '1234.565'), (0.000001, '0.000001')]
        for value, text in cases:
            self.assertEqual(wm.js_num_str(value), text)

    def test_parse_float_reads_a_numeric_prefix(self):
        self.assertEqual(wm.parse_float('12abc'), 12)
        self.assertEqual(wm.parse_float('  .5e1x'), 5)
        self.assertTrue(math.isnan(wm.parse_float('abc')))

    def test_to_fixed_rounds_exact_halves_up(self):
        self.assertEqual('%.2f' % 0.125, '0.12')
        self.assertEqual(wm.js_to_fixed(0.125, 2), '0.13')
        self.assertEqual(wm.js_to_fixed(1.005, 2), '1.00')  # 1.005 is just below the half in binary
        self.assertEqual(wm.js_to_fixed(-0.0, 1), '0.0')

    def test_text_order_follows_utf16_code_units(self):
        rocket, wide = '\U0001F680', '！'
        self.assertLess(wide, rocket)  # code point order
        self.assertEqual(wm.cmp_text(rocket, wide), -1)  # JavaScript's order
        self.assertEqual(wm.cmp_text('a', 'a'), 0)

    def test_money_and_pounds(self):
        self.assertEqual(wm.money(1234567, 'GBP'), '£12,346')
        self.assertEqual(wm.money(-150, 'GBP'), '-£1')
        self.assertEqual(wm.money(-50, 'GBP'), '£0')
        self.assertEqual(wm.money(123456789, 'CHF'), '1,234,568 CHF')
        self.assertEqual(wm.money(100, None), '£1')
        self.assertEqual(wm.money(250000, 'USD'), '$2,500')
        self.assertEqual(wm.pounds(-5), '-0.05')
        self.assertEqual(wm.pounds(1234567), '12345.67')


# ------------------------------------------------------------ dates

class DateTests(unittest.TestCase):
    def test_uk_order_by_default(self):
        self.assertEqual(wm.parse_date('03/04/2026'), '2026-04-03')
        self.assertEqual(wm.parse_date('7.12.26'), '2026-12-07')

    def test_us_order_when_asked(self):
        self.assertEqual(wm.parse_date('03/04/2026', 'mdy'), '2026-03-04')
        self.assertEqual(wm.parse_date('12/31/2026', 'mdy'), '2026-12-31')
        self.assertIsNone(wm.parse_date('12/31/2026'))

    def test_iso_and_compact_forms(self):
        for raw in ('2026-12-07', '2026-12-07 10:15', '2026-12-07T10:15:00Z', '2026/12/7', '20261207'):
            self.assertEqual(wm.parse_date(raw), '2026-12-07', raw)

    def test_written_forms(self):
        for raw in ('7 Dec 2026', '7th December 2026', 'Dec 7, 2026', 'December 7th 2026', 'Monday, 7 December 2026',
                    '07-Dec-26', 'Mon 7 Dec 2026'):
            self.assertEqual(wm.parse_date(raw), '2026-12-07', raw)

    def test_excel_serial_numbers(self):
        self.assertEqual(wm.parse_date('46363'), '2026-12-07')
        self.assertEqual(wm.parse_date('46363.75'), '2026-12-07')
        self.assertIsNone(wm.parse_date('12345'))

    def test_impossible_dates_are_refused(self):
        for raw in ('31/02/2026', '13/13/2026', 'soon', '', None, '2026-02-30', '1899-12-31'):
            self.assertIsNone(wm.parse_date(raw), raw)

    def test_guess_date_order(self):
        self.assertEqual(wm.guess_date_order(['12/31/2026', '01/02/2026'])['order'], 'mdy')
        uk = wm.guess_date_order(['31/12/2026', '01/02/2026'])
        self.assertEqual((uk['order'], uk['sure']), ('dmy', True))
        unsure = wm.guess_date_order(['03/04/2026'])
        self.assertEqual((unsure['order'], unsure['sure'], unsure['ambiguous']), ('dmy', False, 1))

    def test_day_counts(self):
        self.assertEqual(wm.days_between('2026-12-31', '2027-01-01'), 1)
        self.assertEqual(wm.days_between('2024-02-28', '2024-03-01'), 2)
        self.assertEqual(wm.days_between('2026-12-07', '2026-11-30'), -7)
        self.assertIsNone(wm.days_between(None, '2026-12-07'))
        self.assertEqual(wm.add_days('2026-12-31', 1), '2027-01-01')
        self.assertEqual(wm.add_days('2024-03-01', -1), '2024-02-29')
        self.assertEqual(wm.weekday('2026-11-30'), 'Monday')
        self.assertEqual(wm.fmt_date('2026-12-07'), '7 Dec 2026')
        self.assertEqual(wm.fmt_date('2026-12-07', False), '7 Dec')
        self.assertEqual(wm.fmt_date(None), 'no date')

    def test_quarters_with_a_financial_year(self):
        self.assertEqual(wm.quarter_of('2026-12-07', 1), {'start': '2026-10-01', 'end': '2026-12-31', 'label': 'Q4 2026'})
        self.assertEqual(wm.quarter_of('2026-12-07', 4), {'start': '2026-10-01', 'end': '2026-12-31', 'label': 'Q3 2026-27'})
        self.assertEqual(wm.quarter_of('2027-02-01', 4), {'start': '2027-01-01', 'end': '2027-03-31', 'label': 'Q4 2026-27'})

    def test_window_modes(self):
        ref = '2026-12-07'

        def w(mode, fy=1, **extra):
            return wm.window_for({'window': dict(mode=mode, **extra), 'fyStart': fy}, ref)
        self.assertEqual((w('quarter')['label'], w('quarter')['span']), ('Q4 2026', 'Oct to Dec 2026'))
        self.assertEqual(w('next-quarter')['label'], 'Q1 2027')
        self.assertEqual((w('month')['start'], w('month')['end'], w('month')['label']), ('2026-12-01', '2026-12-31', 'December 2026'))
        half = w('half', 4)
        self.assertEqual((half['start'], half['end'], half['label']), ('2026-10-01', '2027-03-31', 'H2 2026-27'))
        self.assertEqual((w('year')['start'], w('year')['end'], w('year')['label']), ('2026-01-01', '2026-12-31', 'FY 2026'))
        self.assertEqual(w('all')['label'], 'all open deals')
        custom = w('custom', start='2026-12-01', end='2027-01-31')
        self.assertEqual(custom['label'], '1 Dec 2026 to 31 Jan 2027')

    def test_snapshot_date_from_file_name(self):
        for name in ('deals-2026-12-07.csv', 'export_20261207.csv', 'pipeline 07.12.2026.csv', 'Pipeline 7 Dec 2026.xlsx'):
            self.assertEqual(wm.snapshot_date_from_name(name), '2026-12-07', name)
        self.assertIsNone(wm.snapshot_date_from_name('deals.csv'))


# ------------------------------------------------------------ amounts

class AmountTests(unittest.TestCase):
    def test_pound_sign_and_thousands(self):
        self.assertEqual(amount('£12,500'), {'value': 12500.0, 'currency': 'GBP'})

    def test_gbp_prefix_with_pence(self):
        self.assertEqual(amount('GBP 6,250.00'), {'value': 6250.0, 'currency': 'GBP'})

    def test_k_m_and_bn_suffixes(self):
        self.assertEqual(amount('12.5k')['value'], 12500)
        self.assertEqual(amount('£1.2m')['value'], 1200000)
        self.assertEqual(amount('3bn')['value'], 3e9)
        self.assertEqual(amount('GBP 10.5k'), {'value': 10500.0, 'currency': 'GBP'})

    def test_brackets_and_minus_signs_are_negative(self):
        self.assertEqual(amount('(1,200)')['value'], -1200)
        self.assertEqual(amount('-£300')['value'], -300)
        self.assertEqual(amount('300-')['value'], -300)

    def test_decimal_commas(self):
        self.assertEqual(amount('1.234,56')['value'], 1234.56)
        self.assertEqual(amount('12,5')['value'], 12.5)
        self.assertEqual(amount('12.500', True)['value'], 12500)
        self.assertEqual(amount('12.500')['value'], 12.5)
        self.assertEqual(amount('1,250')['value'], 1250)
        self.assertEqual(amount('1,250', True)['value'], 1.25)
        self.assertEqual(amount("1'250.50")['value'], 1250.5)

    def test_currency_marks(self):
        self.assertEqual(amount('$100')['currency'], 'USD')
        self.assertEqual(amount('€ 3.000', True), {'value': 3000.0, 'currency': 'EUR'})
        self.assertEqual(amount('100 CHF')['currency'], 'CHF')
        self.assertEqual(amount('5 zł')['currency'], 'PLN')

    def test_dollar_marks_are_told_apart(self):
        self.assertEqual(amount('US$ 2.5k'), {'value': 2500.0, 'currency': 'USD'})
        self.assertEqual(amount('US$1,200'), {'value': 1200.0, 'currency': 'USD'})
        self.assertEqual(amount('CA$300'), {'value': 300.0, 'currency': 'CAD'})
        self.assertEqual(amount('C$300')['currency'], 'CAD')
        self.assertEqual(amount('S$50'), {'value': 50.0, 'currency': 'SGD'})
        self.assertEqual(amount('A$75'), {'value': 75.0, 'currency': 'AUD'})
        self.assertEqual(amount('HK$10')['currency'], 'HKD')
        self.assertEqual(amount('NZ$10')['currency'], 'NZD')

    def test_several_commas_after_the_last_dot_are_refused(self):
        self.assertEqual(amount('1.234,567,89'), {'error': 'not an amount'})
        self.assertEqual(amount('1.234,56')['value'], 1234.56)

    def test_blanks_and_words(self):
        for raw in ('', '-', 'n/a', 'TBC', None):
            self.assertEqual(amount(raw), {'empty': True}, raw)
        for raw in ('call me', '12abc', '£'):
            self.assertEqual(amount(raw), {'error': 'not an amount'}, raw)

    def test_detect_decimal_comma(self):
        self.assertTrue(wm.detect_decimal_comma(['12.500,00', '1.250,5', '750']))
        self.assertFalse(wm.detect_decimal_comma(['12,500.00', '1,250.50']))
        self.assertFalse(wm.detect_decimal_comma([]))

    def test_probability(self):
        self.assertEqual(wm.parse_prob('75%'), 0.75)
        self.assertEqual(wm.parse_prob('0,2', 'fraction'), 0.2)
        self.assertEqual(wm.parse_prob('150'), 1)
        self.assertIsNone(wm.parse_prob('high'))


# ------------------------------------------------------------ CSV and XLSX

class CsvTests(unittest.TestCase):
    def test_quotes_and_line_endings(self):
        rows = wm.parse_csv('a,"b,c","d ""e"""\r\n1,2,3\r\n')['rows']
        self.assertEqual(rows, [['a', 'b,c', 'd "e"'], ['1', '2', '3']])
        self.assertEqual(wm.parse_csv('x,"line\nbreak"\ny,z')['rows'], [['x', 'line\nbreak'], ['y', 'z']])

    def test_delimiter_is_sniffed(self):
        self.assertEqual(wm.parse_csv('a;b;c\n1;2,5;3\n')['delimiter'], ';')
        self.assertEqual(wm.parse_csv('a\tb\n1\t2\n')['rows'], [['a', 'b'], ['1', '2']])

    def test_byte_order_mark_is_dropped(self):
        self.assertEqual(wm.parse_csv('\ufeffa,b\n')['rows'], [['a', 'b']])

    def test_to_csv_quotes_only_when_needed(self):
        self.assertEqual(wm.to_csv([['a,b', ' x', 'q"', 'plain', None, 12.5]]), '"a,b"," x","q""",plain,,12.5\r\n')

    @staticmethod
    def workbook(rows_xml, shared_xml='<si><t>Deal</t></si><si><r><t>Am</t></r><r><t>ount</t></r></si>'):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr('xl/workbook.xml', '<workbook><sheets><sheet name="Deals" sheetId="1" r:id="rId1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels', '<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                       '</Relationships>')
            z.writestr('xl/sharedStrings.xml', '<sst>%s</sst>' % shared_xml)
            z.writestr('xl/worksheets/sheet1.xml', '<worksheet><sheetData>%s</sheetData></worksheet>' % rows_xml)
        return wm.read_xlsx(buf.getvalue())

    def test_read_xlsx(self):
        sheets = self.workbook('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                               '<row r="2"><c r="A2" t="inlineStr"><is><t>Kite &amp; Co</t></is></c><c r="C2"><v>46363</v></c>'
                               '<c r="D2" t="b"><v>1</v></c></row>')
        self.assertEqual(sheets, [{'name': 'Deals', 'rows': [['Deal', 'Amount'], ['Kite & Co', '', '46363', 'TRUE']]}])
        with self.assertRaises(ValueError):
            wm.read_xlsx(b'not a workbook')

    def test_xlsx_rows_keep_their_numbers(self):
        rows = self.workbook('<row r="1"><c r="A1" t="s"><v>0</v></c></row><row r="2"/>'
                             '<row r="5" spans="1:2"><c r="B5"><v>7</v></c></row><row r="6"><c r="A6"><v>8</v></c></row>')[0]['rows']
        self.assertEqual(rows, [['Deal'], [], [], [], ['', '7'], ['8']])

    def test_xlsx_text_without_phonetic_readings_and_with_any_character(self):
        shared = ('<si><r><t>Kyoto</t></r><rPh sb="0" eb="2"><t>KYOTO</t></rPh><r><t> Tea</t></r></si>'
                  '<si><t>Rocket &#128640; &#x1F680; &#1114112;</t></si>')
        rows = self.workbook('<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>', shared)[0]['rows']
        self.assertEqual(rows, [['Kyoto Tea', 'Rocket \U0001F680 \U0001F680 �']])


# ------------------------------------------------------------ reading a table

REPORT = (
    'Northlight Training: Open opportunities\n'
    'As of 30/11/2026 08:30\n'
    '\n'
    'Owner,ID,Account,Name,Stage,Amount,Close Date\n'
    'Ann Lee,1,Acme Ltd,Acme - renewal,Proposal,"£1,000",15/12/2026\n'
    ',2,Bravo Ltd,Bravo - pilot,Proposal,"£2,000",16/12/2026\n'
    'Subtotal,,,,,"£3,000",\n'
    'EMEA,,,,,,\n'
    'Bob Ray,3,Charlie Ltd,Charlie - training,Demo,lots,soon\n'
    'Bob Ray,1,Acme Ltd,Acme - renewal again,Proposal,£5,17/12/2026\n'
    'Bob Ray,,,,Demo,£5,17/12/2026\n'
    'Grand Total,,,,,"£8,000",\n'
    'Confidential\n'
)


class ReadTableTests(unittest.TestCase):
    def setUp(self):
        self.t = wm.read_table({'name': 'report.csv', 'text': REPORT})

    def test_header_found_below_title_rows(self):
        self.assertEqual(self.t['headers'][:2], ['Owner', 'ID'])
        self.assertEqual(self.t['preamble'], ['Northlight Training: Open opportunities', 'As of 30/11/2026 08:30'])
        self.assertEqual(self.t['layout'], 'Spreadsheet tracker')

    def test_date_taken_from_the_report_heading(self):
        self.assertEqual((self.t['date'], self.t['dateSource']), ('2026-11-30', 'from the report heading'))

    def test_skipped_rows_and_reasons(self):
        got = [(s['line'], s['reason']) for s in self.t['skipped']]
        self.assertEqual(got, [
            (7, 'Totals or footer row'), (8, 'A note or group heading, not a deal'),
            (10, 'Same ID as row 5 (a repeated row)'), (11, 'No deal name or ID'), (12, 'Totals or footer row'),
            (13, 'Totals or footer row')])
        self.assertEqual(self.t['skipped'][3]['text'], 'Bob Ray | Demo | £5 | 17/12/2026')

    def test_grouped_report_carries_owners_down(self):
        self.assertEqual([(d['id'], d['owner']) for d in self.t['deals']], [('1', 'Ann Lee'), ('2', 'Ann Lee'), ('3', 'Bob Ray')])
        self.assertIn('Grouped report: subtotal rows skipped and owners carried down to the rows below them.', self.t['notes'])

    def test_bad_values_are_kept_with_problems(self):
        d = self.t['deals'][2]
        self.assertIsNone(d['amount'])
        self.assertEqual(d['problems'], ['amount "lots" is not a number', 'close date "soon" is not a date'])
        self.assertEqual((self.t['deals'][0]['amount'], self.t['deals'][0]['currency']), (1000.0, 'GBP'))

    def test_messy_sample_footer_rows(self):
        t = wm.read_table(sample('messy', 'report-2026-12-07.csv'))
        texts = [s['text'] for s in t['skipped'] if s['reason'] == 'Totals or footer row']
        self.assertIn('Grand Totals (85 records)', texts)
        self.assertIn('Confidential Information - Do Not Distribute', texts)
        self.assertEqual(t['layout'], 'Salesforce-style opportunity report')

    def test_name_taken_from_company_when_there_is_no_name_column(self):
        t = wm.read_table(sample('sponsors', 'sponsor-tracker-2026-12-07.csv'))
        self.assertIn('No deal name column, so each deal is named after its company.', t['notes'])
        self.assertEqual(t['deals'][0]['name'], t['deals'][0]['account'])

    def test_targets_table_is_recognised(self):
        t = wm.read_table({'name': 't.csv', 'text': 'Owner,Target\nAnn Lee,"£50,000"\nBob Ray,40k\n,\nNobody,\n'})
        self.assertEqual(t['kind'], 'targets')
        self.assertEqual(t['targets'], {'Ann Lee': 50000.0, 'Bob Ray': 40000.0})
        self.assertEqual([s['reason'] for s in t['skipped']], ['Needs an owner and a target'])

    def test_targets_table_found_below_a_title(self):
        t = wm.read_table({'name': 't.csv', 'text': 'Q4 targets\n\nOwner,Target\nAnn Lee,5000\nBob Ray,lots\n'})
        self.assertEqual((t['kind'], t['targets']), ('targets', {'Ann Lee': 5000.0}))
        self.assertEqual([(s['line'], s['reason']) for s in t['skipped']], [(5, 'Needs an owner and a target')])
        self.assertEqual(wm.header_score(['Owner', 'Target']), 3)

    def test_odd_ids_are_ordinary_ids(self):
        t = wm.read_table({'name': 'd.csv', 'text': 'ID,Name,Amount,Close date\nconstructor,A,1,2026-12-01\n'
                                                     '__proto__,B,1,2026-12-01\nconstructor,C,1,2026-12-01\n'})
        self.assertEqual([d['id'] for d in t['deals']], ['constructor', '__proto__'])
        self.assertEqual(t['skipped'][0]['reason'], 'Same ID as row 2 (a repeated row)')

    def test_mapping_can_be_overridden(self):
        f = {'name': 'x.csv', 'text': 'Deal,Amount,Close date,Other\nA,1,2026-12-01,5\n', 'mapping': {'close': '', 'amount': 'Other'}}
        t = wm.read_table(f)
        self.assertIn('close date', t['missing'])
        self.assertEqual(t['deals'][0]['amount'], 5)

    def test_probability_as_a_fraction(self):
        t = wm.read_table({'name': 'x.csv', 'text': 'Deal,Amount,Close,Stage,Probability\nA,1,2026-12-01,P,0.2\nB,1,2026-12-01,P,0.5\n'})
        self.assertEqual([d['crmProb'] for d in t['deals']], [0.2, 0.5])

    def test_stage_age_as_days_or_a_date(self):
        t = wm.read_table({'name': 'x.csv', 'text': 'Deal,Amount,Close,Days in stage\nA,1,2026-12-01,12.5\nB,1,2026-12-01,2026-11-01\n'})
        self.assertEqual([(d['stageDays'], d['stageSince']) for d in t['deals']], [(13, None), (None, '2026-11-01')])

    def test_us_export_is_read_month_first(self):
        t = wm.read_table({'name': 'x.csv', 'text': 'Deal,Amount,Close Date\nA,1,12/31/2026\nB,1,01/02/2027\n'})
        self.assertEqual(t['order'], 'mdy')
        self.assertEqual([d['close'] for d in t['deals']], ['2026-12-31', '2027-01-02'])

    def test_decimal_comma_export(self):
        text = 'Deal - Title;Deal - Value;Deal - Expected close date\nA;12.500,00;15.12.2026\nB;1.250,5;20.12.2026\n'
        t = wm.read_table({'name': 'x.csv', 'text': text})
        self.assertTrue(t['decimalComma'])
        self.assertEqual([d['amount'] for d in t['deals']], [12500.0, 1250.5])
        self.assertEqual(t['layout'], 'Pipedrive-style deals export')

    def test_empty_and_header_only_files(self):
        self.assertEqual(wm.read_table({'name': 'e.csv', 'text': ''})['kind'], 'empty')
        t = wm.read_table({'name': 'h.csv', 'text': 'Deal,Amount,Close date\r\n'})
        self.assertEqual((t['kind'], t['deals'], t['rowsRead']), ('snapshot', [], 0))
        self.assertFalse(wm.analyse({'files': [{'name': 'h.csv', 'text': 'Deal,Amount\n'}]})['ok'])


# ------------------------------------------------------------ stages

class StageTests(unittest.TestCase):
    def test_stage_kind(self):
        self.assertEqual([wm.stage_kind(s) for s in ('Closed Won', 'Closed - Lost', 'Signed', 'No', 'Proposal', 'Dead')],
                         ['won', 'lost', 'won', 'lost', 'open', 'lost'])

    def test_status_from_raw(self):
        self.assertEqual([wm.status_from_raw(s) for s in ('TRUE', 'false', 'Deleted', 'open', 'Won', '')],
                         ['won', None, 'deleted', 'open', 'won', None])

    def test_stages_ordered_by_place_in_the_pipeline(self):
        deals = [{'stage': s, 'statusRaw': '', 'crmProb': None} for s in ('Closed Won', 'Proposal', 'Lead', 'Negotiation')]
        stages = wm.build_stages([{'deals': deals}])
        self.assertEqual([(s['name'], s['kind'], s['prob'], s['order']) for s in stages],
                         [('Lead', 'open', 0.05, 0), ('Proposal', 'open', 0.5, 1), ('Negotiation', 'open', 0.75, 2),
                          ('Closed Won', 'won', 1, 3)])

    def test_stage_key_of(self):
        self.assertEqual(wm.stage_key_of({'stage': 'Négociation / Review', 'statusRaw': 'open'}), 'negociation review')
        self.assertEqual(wm.stage_key_of({'stage': '', 'statusRaw': 'Won'}), 'won')
        self.assertEqual(wm.stage_key_of({'stage': '提案'}), '提案')
        self.assertEqual(wm.stage_key_of({}), '')

    def test_saved_stages_keep_their_order_and_new_ones_follow(self):
        deals = [{'stage': s, 'statusRaw': '', 'crmProb': None}
                 for s in ('Lead', 'Proposal', 'Negotiation', 'Demo', 'Closed Won')]
        self.assertEqual([s['name'] for s in wm.build_stages([{'deals': deals}])],
                         ['Lead', 'Demo', 'Proposal', 'Negotiation', 'Closed Won'])
        stages = wm.build_stages([{'deals': deals}], [{'name': 'Negotiation'}, {'name': 'demo'}])
        self.assertEqual([s['name'] for s in stages], ['Lead', 'Negotiation', 'Closed Won', 'Demo', 'Proposal'])
        self.assertEqual([s['order'] for s in stages], [0, 1, 2, 3, 4])

    def test_crm_probabilities_and_saved_choices_win(self):
        deals = [{'stage': 'Stage A', 'statusRaw': '', 'crmProb': p} for p in (0.3, 0.5, 0.9)]
        stages = wm.build_stages([{'deals': deals}], [{'name': 'stage a', 'prob': 0.6}])
        self.assertEqual((stages[0]['prob'], stages[0]['auto'], stages[0]['probSource']), (0.6, 0.5, 'crm'))


# ------------------------------------------------------------ matching and the bridge

def deal(i, name, account='', **extra):
    d = {'id': i, 'name': name, 'account': account}
    d.update(extra)
    return d


class MatchingTests(unittest.TestCase):
    def test_match_by_id_even_when_renamed(self):
        pairs = wm.match_deals([deal('1', 'Old name')], [deal('1', 'New name')], 0.75)
        self.assertEqual([(p['a']['name'], p['b']['name'], p['how']) for p in pairs], [('Old name', 'New name', 'id')])

    def test_match_by_name_and_company(self):
        pairs = wm.match_deals([deal('', 'Pilot', 'Acme Ltd')], [deal('', 'PILOT', 'ACME Limited')], 0.75)
        self.assertEqual(pairs[0]['how'], 'name')

    def test_match_by_similar_name_at_the_same_company(self):
        a = [deal('', 'Acme renewal', 'Acme'), deal('', 'Acme training', 'Acme')]
        b = [deal('', 'Acme renewals', 'Acme'), deal('', 'Acme training', 'Other Co')]
        pairs = wm.match_deals(a, b, 0.75)
        got = [(p['a'] and p['a']['name'], p['b'] and p['b']['name'], p['how']) for p in pairs]
        self.assertEqual(got, [('Acme renewal', 'Acme renewals', 'similar name'), ('Acme training', None, ''),
                               (None, 'Acme training', '')])

    def test_ids_from_another_system_are_not_trusted(self):
        a = [deal('1', 'Alpha'), deal('2', 'Beta'), deal('3', 'Gamma'), deal('4', 'Delta')]
        b = [deal('9', 'Delta'), deal('8', 'Gamma'), deal('7', 'Beta'), deal('6', 'Alpha')]
        self.assertEqual({p['how'] for p in wm.match_deals(a, b, 0.75)}, {'name'})


WEEK_A = (
    'Deal ID,Deal Name,Company,Owner,Stage,Amount,Close Date\n'
    '1,Alpha,Alpha Ltd,Ann Lee,Proposal,1000,2026-12-15\n'
    '2,Bravo,Bravo Ltd,Ann Lee,Proposal,2000,2026-12-10\n'
    '3,Charlie,Charlie Ltd,Bob Ray,Proposal,3000,2026-12-20\n'
    '4,Delta,Delta Ltd,Bob Ray,Proposal,4000,2026-12-05\n'
    '5,Echo,Echo Ltd,Bob Ray,Proposal,5000,2026-12-18\n'
    '6,Foxtrot,Foxtrot Ltd,Ann Lee,Proposal,6000,2027-02-01\n'
)
WEEK_B = (
    'Deal ID,Deal Name,Company,Owner,Stage,Amount,Close Date\n'
    '1,Alpha,Alpha Ltd,Ann Lee,Proposal,1000,2027-01-10\n'
    '2,Bravo,Bravo Ltd,Ann Lee,Closed Won,2000,2026-12-03\n'
    '3,Charlie,Charlie Ltd,Bob Ray,Closed Lost,3000,2026-12-04\n'
    '5,Echo,Echo Ltd,Bob Ray,Proposal,5500,2026-12-18\n'
    '6,Foxtrot,Foxtrot Ltd,Ann Lee,Proposal,6000,2026-12-30\n'
    '7,Golf,Golf Ltd,Ann Lee,Proposal,700,2026-12-22\n'
)


def two_weeks(**settings):
    return wm.analyse({'files': [{'name': 'deals-2026-11-30.csv', 'text': WEEK_A},
                                 {'name': 'deals-2026-12-07.csv', 'text': WEEK_B}], 'settings': settings})


def balances(bridge):
    total = bridge['start'] + sum(wm.FLOW_SIGN[f] * bridge[f] for f in wm.FLOW_ORDER)
    return total == bridge['end'] and bridge['balanced']


class CompareTests(unittest.TestCase):
    def test_every_kind_of_movement(self):
        r = two_weeks()
        b = r['cmp']['bridge']
        self.assertEqual((b['start'], b['end']), (1500000, 1220000))
        self.assertEqual({f: b[f] for f in wm.FLOW_ORDER},
                         {'new': 70000, 'pulled': 600000, 'back': 0, 'increased': 50000, 'decreased': 0, 'pushed': 100000,
                          'won': 200000, 'lost': 300000, 'gone': 400000})
        flows = {p['key']: p['flow'] for p in r['cmp']['pairs']}
        self.assertEqual(flows, {'id:1': 'pushed', 'id:2': 'won', 'id:3': 'lost', 'id:4': 'gone', 'id:5': 'increased',
                                 'id:6': 'pulled', 'id:7': 'new'})
        self.assertTrue(balances(b))

    def test_headline(self):
        self.assertEqual(wm.headline(two_weeks())['text'],
                         'Since Monday 30 Nov, Q4 2026 pipeline went from £15,000 to £12,200: £4,000 gone from the export '
                         'or re-dated, £3,000 lost and £6,000 pulled in.')

    def test_window_all_has_nothing_pushed_out(self):
        b = two_weeks(window={'mode': 'all'})['cmp']['bridge']
        self.assertEqual(b['pushed'], 0)
        self.assertTrue(balances(b))

    def test_disappeared_deal_is_flagged(self):
        issues = two_weeks()['issues']
        gone = [i for i in issues if i['code'] == 'gone']
        self.assertEqual([(i['key'], i['severity']) for i in gone], [('id:4', 'high')])
        self.assertEqual([i['severity'] for i in issues], sorted((i['severity'] for i in issues), key=wm.SEVERITY.get))

    def test_sample_bridge_and_checks(self):
        files = [sample('weekly', n) for n in sorted(os.listdir(os.path.join(SAMPLE, 'weekly')))[-6:]]
        r = wm.analyse({'files': files + [sample('targets-2026-q4.csv')]})
        self.assertTrue(balances(r['cmp']['bridge']))
        self.assertEqual(wm.headline(r)['text'], 'Since Monday 30 Nov, Q4 2026 pipeline went from £411,750 to £157,000: '
                                                 '£192,500 pushed out, £67,000 won and £20,750 new.')
        self.assertEqual(len(r['issues']), 26)
        total = r['forecastB']['total']
        for k in ('won', 'commit', 'best', 'open', 'weighted'):
            self.assertEqual(total[k], sum(o[k] for o in r['forecastB']['owners'].values()))
        self.assertEqual(total['targetPence'], 26000000)

    def test_bridge_always_balances(self):
        rnd = random.Random(20261210)
        stages = ['Lead', 'Qualified', 'Proposal', 'Negotiation', 'Closed Won', 'Closed Lost']
        for trial in range(40):
            deals = {i: [rnd.choice(stages), rnd.randint(0, 90) * 500, rnd.randint(-60, 200)] for i in range(rnd.randint(1, 20))}
            files = []
            for week in range(rnd.randint(2, 4)):
                if week:
                    for d in list(deals):
                        roll = rnd.random()
                        if roll < 0.1:
                            del deals[d]
                        elif roll < 0.4:
                            k = rnd.randrange(3)
                            deals[d][k] = [rnd.choice(stages), rnd.randint(0, 90) * 500, rnd.randint(-60, 200)][k]
                    deals[100 + week] = ['Lead', 1000, rnd.randint(0, 120)]
                day = 46356 + 7 * week
                lines = ['ID,Deal,Stage,Amount,Close date'] + [
                    '%d,Deal %d,%s,%s,%d' % (i, i, s, a, day + c) for i, (s, a, c) in deals.items()]
                files.append({'name': 'w-%s.csv' % wm.parse_date(str(day)), 'text': '\n'.join(lines)})
            for mode in ('quarter', 'month', 'all', 'year'):
                r = wm.analyse({'files': files, 'settings': {'window': {'mode': mode}}})
                self.assertTrue(balances(r['cmp']['bridge']), (trial, mode))


# ------------------------------------------------------------ exports

class ExportTests(unittest.TestCase):
    def setUp(self):
        self.r = two_weeks()

    def test_csv_exports(self):
        self.assertTrue(wm.movements_csv(self.r).startswith('Deal,Company,Owner,Movement,'))
        lines = wm.movements_csv(self.r).split('\r\n')
        self.assertTrue(lines[1].startswith('Golf,Golf Ltd,Ann Lee,New,,700.00,700.00,'))
        self.assertIn('Total,', wm.forecast_csv(self.r))
        self.assertTrue(wm.issues_csv(self.r, {}).startswith('Severity,Check,Deal,'))
        self.assertEqual(len(wm.deals_csv(self.r['B']).split('\r\n')), 8)

    def test_owner_note_and_email_draft(self):
        note = wm.owner_message(self.r, 'Ann Lee', {})
        self.assertTrue(note.startswith('Hi Ann,\n\nAhead of the pipeline review'))
        self.assertIn('1. Alpha (£1,000, Proposal, closing 10 Jan 2027)', note)
        eml = wm.eml_draft('ann@example.com', 'Pipeline review: Q4 – deals', note)
        head, body = eml.split('\r\n\r\n', 1)
        self.assertIn('To: ann@example.com', head)
        self.assertIn('Subject: =?UTF-8?B?', head)
        self.assertEqual(base64.b64decode(body.replace('\r\n', '')).decode('utf-8'), note.replace('\n', '\r\n'))
        self.assertTrue(all(len(line) <= 76 for line in body.split('\r\n')))

    def test_summary_markdown(self):
        md = wm.summary_markdown(self.r, {})
        self.assertTrue(md.startswith('*Pipeline review: Q4 2026, 30 Nov 2026 to 7 Dec 2026*\n'))
        self.assertIn('- Pulled in: +£6,000 (1 deal)', md)
        self.assertTrue(md.endswith('\n'))

    def test_crm_update_uses_the_exports_own_columns(self):
        out = wm.crm_update_csv(self.r, {'id:1': {'close': '2027-02-01', 'note': 'Agreed'}, 'id:9': {'note': 'missing'}})
        self.assertEqual(out, {'csv': 'Deal ID,Deal Name,Close Date,Note from review\r\n1,Alpha,2027-02-01,Agreed\r\n', 'rows': 1})

    def test_project_round_trip(self):
        project = {'files': [{'name': 'a.csv', 'text': 'x'}], 'settings': {'fyStart': 4, 'rates': {'USD': 0.8}}}
        text = wm.project_json(project)
        self.assertEqual(text, '{"app":"what-moved","version":1,"saved":null,"files":[{"name":"a.csv","text":"x"}],'
                               '"settings":{"fyStart":4,"rates":{"USD":0.8}},"review":{},"agreed":{}}')
        back = wm.read_project(text)
        self.assertEqual((back['files'], back['settings']), (project['files'], project['settings']))
        for bad, message in (('nope', 'not valid JSON'), ('{"app":"x"}', 'not a What moved project'),
                             ('{"app":"what-moved"}', 'no files')):
            with self.assertRaisesRegex(ValueError, message):
                wm.read_project(bad)

    def test_read_rates_file(self):
        text = '{"app":"what-moved","kind":"stage-rates","stages":[{"name":"Proposal","winRate":1.4,"deals":9},{"name":"X"}]}'
        self.assertEqual(wm.read_rates_file(text), [{'name': 'Proposal', 'prob': 1, 'deals': 9}])
        self.assertIsNone(wm.read_rates_file('[]'))


# ------------------------------------------------------------ people, promises, weeks and the calendar

class PeopleTests(unittest.TestCase):
    KEYS = ['p natarajan', 'priya', 'priya n', 'priya natarajan', 'tom', 'tom whitlock']
    DISPLAY = {'p natarajan': 'P Natarajan', 'priya': 'Priya', 'priya n': 'Priya N', 'priya natarajan': 'Priya Natarajan',
               'tom': 'Tom', 'tom whitlock': 'Tom Whitlock'}

    def test_short_forms_merge_into_the_one_full_name(self):
        merges = wm.owner_merges(self.KEYS, self.DISPLAY, ['tom'])
        self.assertEqual([(m['from'], m['to'], m['how']) for m in merges], [
            ('P Natarajan', 'Priya Natarajan', 'initial and surname'), ('Priya', 'Priya Natarajan', 'first name only'),
            ('Priya N', 'Priya Natarajan', 'first name and initial')])
        self.assertIn('tom', [m['key'] for m in wm.owner_merges(self.KEYS, self.DISPLAY)])

    def test_no_merge_when_two_full_names_fit(self):
        keys = self.KEYS + ['priya patel']
        merges = wm.owner_merges(keys, dict(self.DISPLAY, **{'priya patel': 'Priya Patel'}), [])
        self.assertNotIn('priya', [m['key'] for m in merges])
        self.assertIn('p natarajan', [m['key'] for m in merges])

    def test_merged_names_flow_through_the_analysis(self):
        a = ('Deal ID,Deal Name,Owner,Stage,Amount,Close Date\n1,Alpha,Priya Natarajan,Proposal,1000,2026-12-15\n'
             '2,Beta,P Natarajan,Proposal,2000,2026-12-16\n3,Gamma,Tom,Proposal,500,2026-12-16\n'
             '4,Delta,Tom Whitlock,Proposal,500,2026-12-16\n')
        r = wm.analyse({'files': [{'name': 'x-2026-12-07.csv', 'text': a}],
                        'settings': {'ownerKeep': ['Tom'], 'targets': {'P Natarajan': 5000}}})
        self.assertEqual(r['owners'], ['Priya Natarajan', 'Tom', 'Tom Whitlock'])
        self.assertEqual(r['targets'], {'Priya Natarajan': 5000})


AGREED = {
    'id:1': {'on': '2026-11-30', 'close': '2027-01-10'},
    'id:5': {'on': '2026-11-30', 'close': '2026-12-20', 'amount': 5500},
    'id:6': {'on': '2026-11-30', 'stage': 'Negotiation', 'nextStep': 'Send contract'},
    'id:2': {'on': '2026-11-30', 'close': '2026-12-31'},
    'id:4': {'on': '2026-11-30', 'note': 'Ask'},
    'id:7': {'on': '2026-12-07', 'close': '2026-12-31', 'note': 'Agreed today'},
}


def agreed_weeks(agreed=AGREED):
    return wm.analyse({'files': [{'name': 'deals-2026-11-30.csv', 'text': WEEK_A},
                                 {'name': 'deals-2026-12-07.csv', 'text': WEEK_B}], 'agreed': agreed})


class PromiseTests(unittest.TestCase):
    def test_each_agreement_is_checked_against_the_export(self):
        r = agreed_weeks()
        self.assertEqual([(p['key'], p['status']) for p in r['promises']],
                         [('id:6', 'not yet'), ('id:5', 'partly'), ('id:4', 'gone'), ('id:1', 'kept'), ('id:2', 'closed')])
        gone = r['promises'][2]
        self.assertEqual((gone['name'], gone['owner'], gone['deal']), ('id:4', 'No owner', None))

    def test_promise_text_says_what_is_missing(self):
        texts = [wm.promise_text(p, 'GBP') for p in agreed_weeks()['promises'][:2]]
        self.assertEqual(texts, ['Agreed on 30 Nov 2026: stage Negotiation (the CRM says Proposal); next step "Send contract".',
                                 'Agreed on 30 Nov 2026: close date 20 Dec 2026 (the CRM says 18 Dec 2026).'])

    def test_unkept_promises_become_checks(self):
        issues = [i for i in agreed_weeks()['issues'] if i['code'] == 'not-updated']
        self.assertEqual([(i['id'], i['severity'], i['title']) for i in issues],
                         [('not-updated@id:6', 'medium', 'Agreed but not in the CRM'),
                          ('not-updated@id:5', 'medium', 'Agreed but not in the CRM')])

    def test_next_step_counts_as_done_when_it_changed(self):
        r = agreed_weeks({'id:5': {'on': '2026-11-30', 'nextStep': 'Call', 'was': {'nextStep': 'Old'}}})
        self.assertEqual(r['promises'][0]['status'], 'not yet')  # Echo has no next step at all
        p = wm.promises({'date': '2026-12-07', 'deals': [dict(r['B']['deals'][0], nextStep='Book the demo')]},
                        {'id:1': {'on': '2026-11-30', 'nextStep': 'Call', 'was': {'nextStep': 'Old'}}})
        self.assertEqual(p[0]['status'], 'kept')

    def test_crm_update_leaves_out_older_agreements(self):
        out = wm.crm_update_csv(agreed_weeks(), AGREED)
        self.assertEqual(out, {'csv': 'Deal ID,Deal Name,Close Date,Note from review\r\n7,Golf,2026-12-31,Agreed today\r\n',
                               'rows': 1})


class WeekByWeekTests(unittest.TestCase):
    def test_bridge_and_hit_rates_each_week(self):
        weekly = two_weeks()['weekly']
        self.assertEqual(len(weekly['weeks']), 1)
        week = weekly['weeks'][0]
        self.assertEqual((week['from'], week['to'], week['bridge']['start'], week['bridge']['end']),
                         ('2026-11-30', '2026-12-07', 1500000, 1220000))
        self.assertEqual(weekly['people'], [{'name': 'Bob Ray', 'hitRate': 0.0, 'due': 1, 'dueValue': 400000, 'closed': 0,
                                             'won': 0, 'lost': 0, 'pushed': 0, 'overdue': 0, 'gone': 1}])
        self.assertEqual(weekly['total']['due'], 1)

    def test_one_export_has_no_weeks(self):
        r = wm.analyse({'files': [{'name': 'deals-2026-12-07.csv', 'text': WEEK_B}]})
        self.assertEqual(r['weekly'], {'weeks': [], 'people': [], 'total': {
            'hitRate': None, 'due': 0, 'dueValue': 0, 'closed': 0, 'won': 0, 'lost': 0, 'pushed': 0, 'overdue': 0, 'gone': 0}})


class CalendarTests(unittest.TestCase):
    def test_escape_and_fold(self):
        self.assertEqual(wm.ics_escape('a,b;c\\d\r\ne\nf'), 'a\\,b\\;c\\\\d\\ne\\nf')
        line = 'SUMMARY:' + 'x' * 150
        folded = wm.ics_fold(line)
        self.assertTrue(all(len(part.encode('utf-8')) <= 75 for part in folded.split('\r\n')))
        self.assertEqual(folded.replace('\r\n ', ''), line)
        self.assertEqual(wm.ics_fold('x' * 75), 'x' * 75)
        self.assertEqual(wm.ics_fold('x' * 76), 'x' * 75 + '\r\n x')

    def test_fold_counts_utf8_bytes_and_keeps_characters_whole(self):
        line = 'SUMMARY:' + '£' * 40 + '\U0001F680' * 10
        folded = wm.ics_fold(line)
        parts = folded.split('\r\n')
        self.assertTrue(all(len(part.encode('utf-8')) <= 75 for part in parts))
        self.assertEqual(folded.replace('\r\n ', ''), line)
        self.assertEqual(len(parts[0].encode('utf-8')), 74)  # a third byte of £ would not fit

    def test_fnv1a_fingerprint(self):
        self.assertEqual(wm.fnv1a(''), '811c9dc5')
        self.assertEqual(wm.fnv1a('a'), 'e40c292c')
        self.assertEqual(wm.fnv1a('foobar'), 'bf9cf968')
        self.assertNotEqual(wm.fnv1a('id:OPP-1'), wm.fnv1a('id:OPP 1'))

    def test_valid_iso(self):
        for good in ('2026-12-07', ' 2026-12-07 ', '2026-12-7', '07/12/2026', '7 Dec 2026', 20261207):
            self.assertEqual(wm.valid_iso(good), '2026-12-07', good)
        for bad in ('2026-02-30', '31/02/2026', 'soon', '', '  ', None):
            self.assertIsNone(wm.valid_iso(bad), bad)

    def test_follow_ups_calendar(self):
        r = two_weeks()
        plain = wm.follow_ups_ics(r, {}, '20261210T090000Z')
        self.assertEqual(plain['events'], 3)
        out = wm.follow_ups_ics(r, {'id:1': {'on': '2026-12-07', 'close': '2027-01-20'}}, '20261210T090000Z')
        self.assertEqual(out['events'], 4)
        ics = out['ics']
        self.assertTrue(ics.startswith('BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//What moved//Pipeline review//EN\r\n'))
        self.assertIn('X-WR-CALNAME:Dates to watch\\, Q4 2026\r\n', ics)
        self.assertIn('UID:id-1-' + wm.fnv1a('id:1') + '@what-moved\r\nDTSTAMP:20261210T090000Z\r\n'
                      'DTSTART;VALUE=DATE:20270120\r\nDTEND;VALUE=DATE:20270121\r\n', ics)
        self.assertIn('SUMMARY:Due to close: Alpha (Ann Lee\\, £1\\,000)\r\n', ics)
        self.assertIn('DESCRIPTION:Proposal\\, best case. Date agreed in the review on 7 Dec 2026.\r\n', ics)
        self.assertTrue(ics.endswith('END:VCALENDAR\r\n'))
        bad = wm.follow_ups_ics(r, {'id:1': {'on': 'last week', 'close': 'soon'}}, '20261210T090000Z')
        self.assertEqual(bad['events'], 3)  # a date that is not a date is ignored
        uk = wm.follow_ups_ics(r, {'id:1': {'on': '07/12/2026', 'close': '20/01/2027'}}, '20261210T090000Z')
        self.assertIn('DTSTART;VALUE=DATE:20270120', uk['ics'])
        past = wm.follow_ups_ics(r, {'id:1': {'close': '2026-12-01'}, 'id:5': {'close': '2026-12-06'}}, '20261210T090000Z')
        self.assertEqual(past['events'], 2)  # dates before the export are left to the deal checks


PIPELINE_A = ('Record ID,Deal Name,Deal Stage,Amount,Close Date,Deal owner,Pipeline\n'
              '1,Alpha,Proposal,1000,2026-12-15,Ann Lee,Sales\n2,Beta,Proposal,2000,2026-12-16,Ann Lee,Renewals\n'
              '3,Gamma,Proposal,300,2026-12-17,Ann Lee,\n')


class PipelineTests(unittest.TestCase):
    def test_only_chosen_pipelines_count(self):
        r = wm.analyse({'files': [{'name': 'h-2026-12-07.csv', 'text': PIPELINE_A}], 'settings': {'pipelines': ['Renewals']}})
        self.assertEqual(r['pipelines'], [{'name': 'Renewals', 'deals': 1, 'on': True}, {'name': 'Sales', 'deals': 1, 'on': False}])
        self.assertEqual([d['name'] for d in r['B']['deals']], ['Beta', 'Gamma'])

    def test_every_pipeline_counts_by_default(self):
        r = wm.analyse({'files': [{'name': 'h-2026-12-07.csv', 'text': PIPELINE_A}]})
        self.assertEqual([p['on'] for p in r['pipelines']], [True, True])
        self.assertEqual(len(r['B']['deals']), 3)
        self.assertEqual(r['B']['deals'][0]['stageKey'], 'proposal')


class AuditTests(unittest.TestCase):
    """The fixes from the correctness audit, mirrored from the app."""

    def test_any_review_value_takes_a_check_off_the_list(self):
        r = two_weeks()
        gone = next(i for i in r['issues'] if i['code'] == 'gone')
        before = wm.owner_message(r, 'Bob Ray', {})
        for value in ('discussed', 'fixed', 'ok'):
            review = {gone['id']: value}
            self.assertNotIn(gone['text'], wm.owner_message(r, 'Bob Ray', review))
            self.assertIn('*To sort out*: %s open' % wm.plural(len(r['issues']) - 1, 'check'), wm.summary_markdown(r, review))
        self.assertIn(gone['text'], before)
        self.assertEqual(wm.owner_message(r, 'Bob Ray', {gone['id']: ''}), before)  # an empty value is not a decision

    def test_one_next_step_question_per_deal(self):
        r = {'cmp': {'pairs': []}, 'window': {'label': 'Q4 2026'}, 'base': 'GBP', 'issues': [
            {'id': 'a@k', 'owner': 'Ann', 'deal': {'key': 'k', 'pence': 100, 'name': 'Deal'}, 'text': 'No next step.',
             'question': 'What is the next step, and when?', 'severity': 'low'},
            {'id': 'b@k', 'owner': 'Ann', 'deal': {'key': 'k', 'pence': 100, 'name': 'Deal'}, 'text': 'Gone quiet.',
             'question': 'When did you last speak to them, and what is the next step?', 'severity': 'medium'}]}
        items = wm.owner_agenda(r, 'Ann')
        self.assertEqual(items[0]['questions'], ['What is the next step, and when?'])
        self.assertEqual(items[0]['lines'], ['No next step.', 'Gone quiet.'])

    def test_file_name_dates_follow_the_files_own_order(self):
        self.assertEqual(wm.snapshot_date_from_name('deals 03-04-2026.csv'), '2026-04-03')
        self.assertEqual(wm.snapshot_date_from_name('deals 03-04-2026.csv', 'mdy'), '2026-03-04')
        self.assertEqual(wm.snapshot_date_from_name('deals 04-13-2026.csv'), '2026-04-13')  # 13 cannot be a month
        self.assertEqual(wm.snapshot_date_from_name('deals 13-04-2026.csv', 'mdy'), '2026-04-13')
        t = wm.read_table({'name': 'us 12-07-2026.csv', 'text': 'Deal,Amount,Close Date\nA,1,12/31/2026\n'})
        self.assertEqual((t['order'], t['date']), ('mdy', '2026-12-07'))

    def test_date_style_and_dates_written_back(self):
        self.assertEqual(wm.read_table({'name': 'x.csv', 'text': 'Deal,Amount,Close date\nA,1,2026-12-20\nB,1,20/12/2026\n'})
                         ['dateStyle'], 'iso')
        self.assertEqual(wm.read_table({'name': 'x.csv', 'text': 'Deal,Amount,Close date\nA,1,20/12/2026\n'})['dateStyle'], 'dmy')
        self.assertEqual([wm.export_date('2027-01-29', s) for s in ('iso', 'dmy', 'mdy', None)],
                         ['2027-01-29', '29/01/2027', '01/29/2027', '2027-01-29'])
        self.assertEqual(wm.export_date('soon', 'dmy'), 'soon')
        uk_a = HEADER_UK + '1,Alpha,Ann Lee,Proposal,1000,15/12/2026\n'
        uk_b = HEADER_UK + '1,Alpha,Ann Lee,Proposal,1000,22/12/2026\n'
        r = wm.analyse({'files': [{'name': 'deals-2026-11-30.csv', 'text': uk_a}, {'name': 'deals-2026-12-07.csv', 'text': uk_b}]})
        out = wm.crm_update_csv(r, {'id:1': {'close': '2027-01-29'}, 'id:2': {'close': 'x'}})
        self.assertEqual(out['csv'], 'ID,Deal,Close date,Note from review\r\n1,Alpha,29/01/2027,\r\n')

    def test_promise_text_in_the_deals_currency(self):
        r = wm.analyse({'files': [{'name': 'a-2026-11-30.csv', 'text': 'ID,Deal,Amount,Currency,Close date\n1,A,100,USD,2026-12-20\n'
                                                                       '2,B,500,GBP,2026-12-20\n'},
                                  {'name': 'a-2026-12-07.csv', 'text': 'ID,Deal,Amount,Currency,Close date\n1,A,100,USD,2026-12-20\n'
                                                                       '2,B,500,GBP,2026-12-20\n'}],
                        'settings': {'base': 'GBP', 'rates': {'USD': 0.8}}, 'agreed': {'id:1': {'on': '2026-11-30', 'amount': 150}}})
        self.assertEqual(wm.promise_text(r['promises'][0], 'GBP'), 'Agreed on 30 Nov 2026: amount $150 (the CRM says $100).')

    def test_warning_when_exports_are_far_apart(self):
        a = {'name': 'deals-2026-10-05.csv', 'text': WEEK_A}
        b = {'name': 'deals-2026-12-07.csv', 'text': WEEK_B}
        warnings = wm.analyse({'files': [a, b]})['warnings']
        self.assertEqual(warnings, ['deals-2026-10-05.csv (5 Oct 2026) and deals-2026-12-07.csv (7 Dec 2026) are 63 days apart. '
                                    'If they are a week apart, check the dates each export was taken.'])
        self.assertEqual(two_weeks()['warnings'], [])

    def test_forecast_csv_headers(self):
        head = wm.forecast_csv(two_weeks()).split('\r\n')[0].split(',')
        self.assertEqual(head[6:8], ['Omitted from the forecast', 'Weighted open deals'])

    def test_warnings_come_before_the_bridge(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = os.path.join(tmp, 'deals-2026-10-05.csv')
            b = os.path.join(tmp, 'deals-2026-12-07.csv')
            for path, text in ((a, WEEK_A), (b, WEEK_B)):
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(text)
            out, err = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(cli.main(['compare', a, b, '--out', os.path.join(tmp, 'out')]), 0)
            text = out.getvalue()
            self.assertLess(text.index('are 63 days apart'), text.index('  Start'))
            self.assertEqual(text.count('are 63 days apart'), 1)


HEADER_UK = 'ID,Deal,Owner,Stage,Amount,Close date\n'


# ------------------------------------------------------------ command line

class CliTests(unittest.TestCase):
    def run_cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = cli.main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_writes_every_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            weekly = os.path.join(SAMPLE, 'weekly')
            code, out, _ = self.run_cli('compare', os.path.join(weekly, 'deals-2026-11-30.csv'),
                                        os.path.join(weekly, 'deals-2026-12-07.csv'),
                                        '--targets', os.path.join(SAMPLE, 'targets-2026-q4.csv'), '--out', tmp)
            self.assertEqual(code, 0)
            self.assertIn('Q4 2026 pipeline went from £411,750 to £157,000', out)
            self.assertIn('Pushed out', out)
            names = sorted(os.listdir(tmp))
            for name in ('movements.csv', 'checks.csv', 'forecast.csv', 'deals.csv', 'summary.md',
                         'note-aisha-kamara.txt', 'note-aisha-kamara.eml', 'note-tom-whitlock.txt'):
                self.assertIn(name, names)
            self.assertEqual(len(names), 6 + 2 * 4)
            self.assertNotIn('promises.csv', names)  # nothing was agreed
            with open(os.path.join(tmp, 'follow-ups.ics'), 'rb') as f:
                self.assertTrue(f.read().startswith(b'BEGIN:VCALENDAR\r\nVERSION:2.0\r\n'))
            with open(os.path.join(tmp, 'movements.csv'), 'rb') as f:
                self.assertTrue(f.read().startswith('\ufeffDeal,Company,'.encode('utf-8')))
            with open(os.path.join(tmp, 'note-aisha-kamara.eml'), 'rb') as f:
                self.assertTrue(f.read().startswith(b'X-Unsent: 1\r\nTo: \r\nSubject: Pipeline review Q4 2026'))

    def test_agreed_pipelines_and_kept_owners(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = os.path.join(tmp, 'review.json')
            with open(project, 'w', encoding='utf-8') as f:
                f.write(wm.project_json({'files': [], 'agreed': {
                    'id:18240062937': {'on': '2026-11-30', 'close': '2027-01-29'},
                    'id:none': {'on': '2026-11-30', 'name': 'Ghost deal'}}}))
            weekly = os.path.join(SAMPLE, 'weekly')
            out_dir = os.path.join(tmp, 'out')
            code, out, err = self.run_cli('compare', os.path.join(weekly, 'deals-2026-11-30.csv'),
                                          os.path.join(weekly, 'deals-2026-12-07.csv'), '--agreed', project,
                                          '--pipeline', 'New business', '--pipeline', 'Renewals', '--pipeline', 'Nowhere', '--keep-owner', 'Tom',
                                          '--out', out_dir)
            self.assertEqual(code, 0, err)
            self.assertIn('Agreed last time: 1 not yet, 1 gone.', out)
            self.assertIn('no deal is in a pipeline called Nowhere', err)
            with open(os.path.join(out_dir, 'promises.csv'), encoding='utf-8-sig', newline='') as f:
                self.assertEqual(f.read(), 'Deal,Owner,Agreed on,Status,What is missing\r\n'
                                           'Millbrook Brewing - AI coaching retainer,Priya Natarajan,2026-11-30,not yet,'
                                           'close date 29 Jan 2027 (the CRM says 31 Dec 2026).\r\n'
                                           'Ghost deal,No owner,2026-11-30,gone,The deal is not in this export.\r\n')
            with open(os.path.join(out_dir, 'follow-ups.ics'), 'rb') as f:
                ics = f.read().decode('utf-8')
            self.assertIn('DTSTART;VALUE=DATE:20270129', ics)
            with open(os.path.join(out_dir, 'checks.csv'), encoding='utf-8-sig') as f:
                self.assertIn('Agreed but not in the CRM', f.read())
            code, _, err = self.run_cli('compare', weekly, '--agreed', os.path.join(weekly, 'deals-2026-12-07.csv'),
                                        '--out', out_dir)
            self.assertEqual(code, 2)
            self.assertIn('not a What moved project', err)

    def test_folders_expand_and_settings_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = self.run_cli('compare', os.path.join(SAMPLE, 'sponsors'), '--window', 'all',
                                        '--rate', 'usd=0.79', '--base', 'gbp', '--out', tmp)
            self.assertEqual(code, 0)
            self.assertIn('Window: all open deals', out)
            self.assertIn('sponsor-tracker-2026-11-30.csv', out)

    def test_custom_window_and_financial_year(self):
        with tempfile.TemporaryDirectory() as tmp:
            weekly = os.path.join(SAMPLE, 'weekly')
            code, out, _ = self.run_cli('compare', weekly, '--start', '2026-12-01', '--end', '2027-03-31',
                                        '--from', 'deals-2026-11-23.csv', '--out', tmp)
            self.assertEqual(code, 0)
            self.assertIn('Comparing deals-2026-11-23.csv (23 Nov 2026) with deals-2026-12-07.csv', out)
            self.assertIn('1 Dec 2026 to 31 Mar 2027', out)
            code, out, _ = self.run_cli('compare', weekly, '--window', 'year', '--fy-start', '4', '--out', tmp)
            self.assertIn('FY 2026-27', out)

    def test_bad_arguments_are_refused(self):
        weekly = os.path.join(SAMPLE, 'weekly')
        for args in (['--window', 'custom'], ['--start', '2026-13-01', '--end', '2027-01-01'], ['--rate', 'USD'],
                     ['--fy-start', '13'], ['--targets', os.path.join(weekly, 'deals-2026-12-07.csv')]):
            code, _, err = self.run_cli('compare', weekly, *args)
            self.assertEqual(code, 2, args)
            self.assertTrue(err.startswith('whatmoved: '), args)
        self.assertEqual(self.run_cli('compare', os.path.join(SAMPLE, 'no-such-folder'))[0], 2)

    def test_nothing_to_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = os.path.join(tmp, 'empty.csv')
            open(empty, 'w').close()
            code, _, err = self.run_cli('compare', empty, '--out', os.path.join(tmp, 'out'))
            self.assertEqual(code, 1)
            self.assertIn('empty.csv is empty', err)
            self.assertFalse(os.path.exists(os.path.join(tmp, 'out')))

    def test_reads_windows_1252_and_utf16_files(self):
        self.assertEqual(wm.decode_text('Café,£5'.encode('cp1252')), 'Café,£5')
        self.assertEqual(wm.decode_text('\ufeffCafé'.encode('utf-8')), 'Café')
        self.assertEqual(wm.decode_text(b'\xff\xfe' + 'Café'.encode('utf-16-le')), 'Café')

    def test_runs_as_a_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = dict(os.environ, PYTHONPATH=COMPANION)
            weekly = os.path.join('data', 'sample', 'weekly')
            proc = subprocess.run([sys.executable, '-m', 'whatmoved', 'compare', os.path.join(weekly, 'deals-2026-11-30.csv'),
                                   os.path.join(weekly, 'deals-2026-12-07.csv'), '--out', tmp],
                                  cwd=ROOT, env=env, capture_output=True, timeout=120)
            self.assertEqual(proc.returncode, 0, proc.stderr.decode('utf-8', 'replace'))
            self.assertIn('pipeline went from', proc.stdout.decode('utf-8'))
            self.assertIn('summary.md', os.listdir(tmp))


if __name__ == '__main__':
    unittest.main()
