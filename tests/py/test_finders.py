"""The finders, check-digit formulas, purposes and statement lines (the same
expectations as the app's tests/js/model.test.js), and the JavaScript
regular-expression translation underneath them."""

import unittest

from underneath import finders as F
from underneath import js

ALL = F.kinds_for_purpose('anonymise')


def find(text, kinds=None, words=None):
    return [f['kind'] + ':' + f['text'] for f in F.find_all(text, {'kinds': kinds or ALL, 'words': words or []})]


class CheckDigits(unittest.TestCase):
    def test_formulas(self):
        self.assertTrue(F.luhn_valid('4000 0012 3456 7899'))
        self.assertFalse(F.luhn_valid('4000 0012 3456 7898'))
        self.assertTrue(F.iban_valid('GB11 FENM 5241 0831 9266 04'))
        self.assertFalse(F.iban_valid('GB12 FENM 5241 0831 9266 04'))
        self.assertTrue(F.iban_valid('DE89 3704 0044 0532 0130 00'))
        self.assertTrue(F.nhs_valid('943 476 5919'))
        self.assertFalse(F.nhs_valid('943 476 5918'))
        self.assertTrue(F.ni_valid('PX 52 71 06 A'))
        self.assertFalse(F.ni_valid('QQ 12 34 56 C'), 'QQ is the example prefix and never issued')
        self.assertFalse(F.ni_valid('GB 12 34 56 A'))
        self.assertFalse(F.ni_valid('AB 12 34 56 E'))


class Finders(unittest.TestCase):
    def test_bank_details_need_their_context(self):
        t = 'Sort code: 52-41-08\nAccount number: 31926604\nStatement date 12-03-26'
        self.assertEqual(find(t, F.kinds_for_purpose('landlord')), ['sortcode:52-41-08', 'account:31926604'])
        self.assertEqual(find('Paid 52-41-08 on Tuesday', {'sortcode': True}), [])
        self.assertEqual(find('sort code 524108 account 31926604', {'sortcode': True, 'account': True}), ['sortcode:524108', 'account:31926604'])
        self.assertEqual(find('Invoice 31926604', {'account': True}), [])

    def test_cards_ibans_and_ni_numbers(self):
        self.assertEqual(find('Card 4000 0012 3456 7899 expires 09/28', {'card': True}), ['card:4000 0012 3456 7899'])
        self.assertEqual(find('Ref 4000 0012 3456 7898', {'card': True}), [])
        self.assertEqual(find('Debit card ending 7899 used', {'cardend': True}), ['cardend:7899'])
        self.assertEqual(find('**** **** **** 1234', {'cardend': True}), ['cardend:**** **** **** 1234'])
        self.assertEqual(find('IBAN: GB11 FENM 5241 0831 9266 04 BIC', {'iban': True}), ['iban:GB11 FENM 5241 0831 9266 04'])
        self.assertEqual(find('NI number PX527106A', {'ni': True}), ['ni:PX527106A'])

    def test_contact_details_postcodes_and_dates_of_birth(self):
        self.assertEqual(find('Call 07700 900461 or 01632 960 418', {'phone': True}), ['phone:07700 900461', 'phone:01632 960 418'])
        self.assertEqual(find('Call +44 (0)7700 900461 now', {'phone': True}), ['phone:+44 (0)7700 900461'])
        self.assertEqual(find('Ring +33 1 23 45 67 89', {'phone': True}), ['phone:+33 1 23 45 67 89'])
        self.assertEqual(find('Paid 1,912.37 on 2026', {'phone': True}), [])
        self.assertEqual(find('Email help@fenmoor.example today', {'email': True}), ['email:help@fenmoor.example'])
        self.assertEqual(find('Hove BN3 9ZX', {'postcode': True}), ['postcode:BN3 9ZX'])
        self.assertEqual(find('DOB: 3 March 1999', {'dob': True}), ['dob:3 March 1999'])
        self.assertEqual(find('Date of birth is 3 March 1999; DOB was 14/07/2003', {'dob': True}), ['dob:3 March 1999', 'dob:14/07/2003'])
        self.assertEqual(find('NHS number 943 476 5919', {'nhs': True}), ['nhs:943 476 5919'])
        self.assertEqual(find('Order 943 476 5919', {'nhs': True}), [])

    def test_references_and_names(self):
        self.assertEqual(find('Employee number: CL-0417', {'ref': True}), ['ref:CL-0417'])
        self.assertEqual(find('Customer reference: none', {'ref': True}), [])
        self.assertEqual(find('Membership number 1234 5678 is active', {'ref': True}), ['ref:1234 5678'], 'single spaces between digits')
        self.assertEqual(find('Reference 1234  5678 and Ref 1234 AB 34', {'ref': True}), ['ref:1234', 'ref:1234'], 'not two spaces, nor beside letters')
        self.assertEqual(find('Ms Mira Okafor   Account 31926604', {'name': True}), ['name:Ms Mira Okafor'])
        self.assertEqual(find('Dear Harriet Lowe,', {'name': True}), ['name:Harriet Lowe'])
        self.assertEqual(find('Dear Sir or Madam', {'name': True}), [])

    def test_addresses_above_a_postcode(self):
        t = 'Ms Mira Okafor\nFlat 3\n27 Larch Row\nHove\nBN3 9ZX\n\nDear Mira'
        self.assertEqual(find(t, {'address': True}), ['address:Flat 3', 'address:27 Larch Row', 'address:Hove', 'address:BN3 9ZX'])
        self.assertEqual(find('She lives at 14 Larch Row, Hove BN3 9ZX now', {'address': True}), ['address:14 Larch Row, Hove BN3 9ZX'])

    def test_your_own_words_in_other_spellings(self):
        t = 'Transfer to A Okafor. Okafor, Ada signed. ADA OKAFOR. Mira Okafor stays.'
        self.assertEqual(find(t, {'word': True}, ['Ada Okafor']), ['word:A Okafor', 'word:Okafor, Ada', 'word:ADA OKAFOR'])
        self.assertEqual(find('Contact Ada\nOkafor', {'word': True}, ['Ada Okafor']), ['word:Ada\nOkafor'])
        self.assertEqual(find('Zoë Brontë, ZOË BRONTË', {'word': True}, ['Zoë Brontë']), ['word:Zoë Brontë', 'word:ZOË BRONTË'])

    def test_never_take_out_and_overlaps(self):
        self.assertEqual(F.find_all('Write to help@fenmoor.example', {'kinds': {'email': True, 'word': True}, 'keep': ['help@fenmoor.example']}), [])
        both = F.find_all('Account number: 31926604', {'kinds': {'account': True, 'word': True}, 'words': ['31926604']})
        self.assertEqual(len(both), 1, 'one find for one stretch of text')
        self.assertEqual(both[0]['kind'], 'word', 'your own words come first')

    def test_purposes_keep_what_the_reader_needs(self):
        k = F.kinds_for_purpose('landlord')
        self.assertFalse(k['name'])
        self.assertTrue(k['account'])
        self.assertTrue(F.kinds_for_purpose('public')['address'])
        self.assertEqual(F.kinds_for_purpose('nonsense'), k)
        self.assertEqual(F.PURPOSE_BY_ID['landlord']['statement'], 'spending')


class StatementLines(unittest.TestCase):
    TEXT = '\n'.join(['Date Description Paid out Paid in Balance', '01 Mar Rent: Larch Row Properties 895.00 525.36',
                      '03 Mar Transfer to A Okafor 400.00 125.36', '   ref 2026-03', '28 Mar Salary Copperleaf Studios Ltd 1,912.37 2,037.73',
                      'Closing balance 2,037.73'])

    def test_money_in_and_out_from_the_running_balance(self):
        rows = F.find_statement_rows(self.TEXT)['rows']
        self.assertEqual([r['direction'] for r in rows], ['?', 'out', 'in'])
        self.assertEqual(rows[1]['description'], 'Transfer to A Okafor')
        self.assertEqual(rows[1]['extra'][0]['text'], 'ref 2026-03')
        self.assertEqual(rows[2]['amount'], 1912.37)
        self.assertEqual([r['date'] for r in F.statement_rows_to_hide(rows, 'spending')], ['01 Mar', '03 Mar'])
        self.assertEqual([r['date'] for r in F.statement_rows_to_hide(rows, 'spending', ['rent'])], ['03 Mar'])
        self.assertEqual(F.statement_rows_to_hide(rows, 'none'), [])

    def test_descriptions_that_run_on_with_the_balance(self):
        text = '\n'.join(['01 Mar Card payment 12.50', 'TESCO STORES HOVE 512.86', '02 Mar Transfer from J SMITH 250.00', 'holiday money 762.86',
                          '03 Mar Gym 29.99', 'Monthly fee 1.00 2.00 3.00', '04 Mar Bus 2.40', '12/03 a line that starts with a date',
                          '05 Mar Rent 895.00', 'Balance carried forward 1.00'])
        rows = F.find_statement_rows(text)['rows']
        self.assertEqual([x['text'] for x in rows[0]['extra']], ['TESCO STORES HOVE'])
        self.assertEqual([a['text'] for a in rows[0]['amounts']], ['12.50', '512.86'], 'the balance at the end of the next line joins the row')
        self.assertEqual((rows[1]['direction'], rows[1]['balance']), ('in', 762.86), 'and the running balance can then be followed')
        self.assertEqual([x['text'] for x in rows[2]['extra']], ['Monthly fee 1.00'], 'at most two amounts are taken from the end')
        self.assertEqual([a['text'] for a in rows[2]['amounts']], ['29.99', '2.00', '3.00'])
        self.assertEqual(rows[3]['extra'], [], 'a line starting with a date is not a continuation')
        self.assertEqual(rows[4]['extra'], [])

    def test_money_tokens(self):
        self.assertEqual(F.parse_money('1,234.56 DR'), -1234.56)
        self.assertEqual(F.parse_money('-12.00'), -12.0)
        self.assertEqual([t['t'] for t in F.split_tokens('x £ 12.00 1.00 CR')], ['x', '£ 12.00', '1.00 CR'])


class JavaScriptPatterns(unittest.TestCase):
    """Python's regular expressions read like JavaScript's."""

    def test_case_folding_is_javascripts(self):
        rx = js.jsre('sort|ki', 'i')
        self.assertTrue(rx.search('SORT'))
        self.assertIsNone(rx.search('ſort'), 'the long s is not an s to JavaScript')
        self.assertIsNone(rx.search('\u212ai'), 'nor is the Kelvin sign a k')
        self.assertTrue(js.jsre('zoë', 'i').search('ZOË'))

    def test_word_edges_digits_and_ends_are_ascii(self):
        self.assertTrue(js.jsre(r'\bDear').search('éDear'), 'é is not a word character in JavaScript')
        self.assertIsNone(js.jsre(r'\d').search('٣'), 'only 0 to 9 are digits')
        self.assertIsNone(js.jsre('a$').search('a\n'), '$ is the very end')
        self.assertTrue(js.jsre(r'\s').search('\ufeff'))
        self.assertEqual(js.trim('\ufeff x \x85'), 'x \x85')

    def test_positions_in_utf16_units(self):
        t = js.to_units('\U0001F600 07700 900461')
        self.assertEqual(F.find_all(t, {'kinds': {'phone': True}})[0]['start'], 3)
        self.assertEqual(js.from_units(t), '\U0001F600 07700 900461')
        self.assertEqual(js.utf16_len('\U0001F600'), 2)

    def test_odd_values(self):
        self.assertEqual(js.string([1, None, 'a']), '1,,a')
        self.assertEqual(js.number_str(1e21), '1e+21')
        self.assertEqual(js.number_str(0.000001), '0.000001')
        self.assertEqual(js.number(' 0x10 '), 16)
        self.assertEqual(js.parse_float('1.5.6'), 1.5)


if __name__ == '__main__':
    unittest.main()
