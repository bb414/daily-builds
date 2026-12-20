"""Focused tests of the Python companion's own behaviour.

These do not need Node.js: they check the port does what the browser model is
meant to do, on small hand-made inputs whose right answers are known.

Run from the repository root:
    python3 -m unittest discover -s tests -p 'test_*.py' -v
"""

import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import putting_you_through as P  # noqa: E402
from putting_you_through import textio  # noqa: E402
from putting_you_through.book import tidy_contact  # noqa: E402
from putting_you_through.dates import UNREADABLE  # noqa: E402
from putting_you_through.writers import esc_v, fold75  # noqa: E402

SAMPLES = os.path.join(ROOT, 'samples')
MAIN = ['old-android-contacts.vcf', 'outlook-contacts.csv', 'rugby-squad-2026.xlsx', 'google-contacts.csv']
PNG = bytes.fromhex('89504e470d0a1a0a0000000d4948445200000001000000010806000000') + bytes(20)


def sample(name):
    with open(os.path.join(SAMPLES, name), 'rb') as fh:
        return fh.read()


def contact(fn='', phones=(), emails=(), at=1, **fields):
    """A raw contact as a reader would give it."""
    c = P.blank_contact()
    c['fn'] = fn
    c['phones'] = [{'value': v, 'type': t, 'label': ''} for v, t in phones]
    c['emails'] = [{'value': v, 'type': '', 'label': ''} for v in emails]
    c.update(fields)
    c['src'] = {'file': 'hand.vcf', 'at': at, 'where': 'card %d' % at}
    return c


def cards_of(*raw, country='GB'):
    return [tidy_contact(c, {'country': country}, 't:%d' % (i + 1)) for i, c in enumerate(raw)]


def phone(raw, country='GB'):
    return P.parse_phone(raw, country)


# --------------------------------------------------------------- phones

class TestPhones(unittest.TestCase):

    def assert_phone(self, raw, e164, typ=None, fixes=None, country='GB', status='ok'):
        p = phone(raw, country)
        self.assertEqual(p['status'], status, raw)
        self.assertEqual(p['e164'], e164, raw)
        if typ is not None:
            self.assertEqual(p['type'], typ, raw)
        if fixes is not None:
            self.assertEqual(p['fixes'], fixes, raw)
        return p

    def test_uk_mobile_written_nationally(self):
        p = self.assert_phone('07700 900461', '+447700900461', 'mobile', [])
        self.assertEqual(P.format_phone(p, 'international'), '+44 7700 900461')
        self.assertEqual(P.format_phone(p, 'national', 'GB'), '07700 900461')
        self.assertEqual(P.format_phone(p, 'e164'), '+447700900461')

    def test_missing_leading_zero_is_put_back(self):
        self.assert_phone('7700900461', '+447700900461', 'mobile', ['zero'])
        self.assertEqual(P.PHONE_WHY['zero'], 'the 0 at the start had gone (spreadsheets drop it)')

    def test_00_instead_of_plus(self):
        self.assert_phone('0044 7700 900461', '+447700900461', 'mobile', ['00'])
        self.assert_phone('00420603099617', '+420603099617', 'mobile', ['00'])

    def test_plus_44_with_bracketed_zero(self):
        p = self.assert_phone('+44 (0)20 7946 0000', '+442079460000', 'landline', [])
        self.assertEqual(P.format_phone(p, 'international'), '+44 20 7946 0000')
        self.assertEqual(P.format_phone(p, 'national', 'GB'), '020 7946 0000')

    def test_trunk_zero_after_country_code(self):
        self.assert_phone('+44 07700 900461', '+447700900461', 'mobile', ['trunk'])

    def test_excel_scientific_notation_recoverable(self):
        # All twelve digits are still there, only written as a power of ten.
        self.assert_phone('4.47700900461E+11', '+447700900461', 'mobile', ['sci', 'plus'])

    def test_excel_scientific_notation_lost(self):
        for raw in ['4.47701E+11', '7.7009E+9', '4,47701E+11']:
            self.assertEqual(phone(raw)['status'], 'lost', raw)
        card = cards_of(contact('Ann Lee', [('4.47701E+11', '')]))[0]
        self.assertEqual(card['problems'][0]['level'], 'error')
        self.assertIn('rounded number', card['problems'][0]['msg'])

    def test_short_numbers(self):
        for raw in ['123', '999', '12345', '123456']:
            p = phone(raw)
            self.assertEqual((p['status'], p['type']), ('short', 'short'), raw)
        self.assertEqual(phone('12')['status'], 'invalid')
        self.assertEqual(phone('')['status'], 'empty')

    def test_extensions(self):
        p = self.assert_phone('0161 496 0000 ext 123', '+441614960000', 'landline')
        self.assertEqual(p['ext'], '123')
        self.assertEqual(P.format_phone(p, 'international'), '+44 161 496 0000 ext. 123')
        self.assertEqual(P.format_phone(p, 'e164'), '+441614960000;ext=123')
        self.assertEqual(phone('0161 496 0000 x12')['ext'], '12')
        self.assertEqual(phone('0161 496 0000 #4')['ext'], '4')
        # Too few digits before it: not an extension, so the letters stay.
        self.assertEqual(phone('123 x 4')['status'], 'words')

    def test_labels_and_words(self):
        self.assert_phone('mobile: 07700 900461', '+447700900461')
        self.assert_phone('tel:+447700900461', '+447700900461')
        self.assertEqual(phone('call me')['status'], 'words')

    def test_too_short_uk_number_is_invalid(self):
        self.assertEqual(phone('+44 7700 9004')['status'], 'invalid')
        card = cards_of(contact('Tamsin Greaves', [('07700 9009', '')]))[0]
        self.assertEqual(card['problems'][0]['msg'], '07700 9009 is too short for a United Kingdom number. Kept as written.')

    def test_czech(self):
        p = self.assert_phone('603 099 617', '+420603099617', 'mobile', [], country='CZ')
        self.assertEqual(P.format_phone(p, 'international'), '+420 603 099 617')
        self.assertEqual(P.format_phone(p, 'national', 'CZ'), '603 099 617')
        self.assert_phone('234 567 890', '+420234567890', 'landline', country='CZ')
        # A Czech number in a British file needs its +420.
        self.assertEqual(phone('603 099 617', 'GB')['status'], 'invalid')
        self.assert_phone('+420 603 099 617', '+420603099617', 'mobile', country='GB')

    def test_singapore(self):
        p = self.assert_phone('+65 9123 4567', '+6591234567', 'mobile')
        self.assertEqual(P.format_phone(p, 'international'), '+65 9123 4567')
        self.assert_phone('6123 4567', '+6561234567', 'landline', country='SG')
        self.assertEqual(phone('1234 5678', 'SG')['status'], 'invalid')

    def test_united_states(self):
        p = self.assert_phone('(212) 555-0123', '+12125550123', 'phone', country='US')
        self.assertEqual(P.format_phone(p, 'national', 'US'), '(212) 555-0123')
        self.assertEqual(P.format_phone(p, 'international'), '+1 212 555 0123')
        self.assert_phone('1 212 555 0123', '+12125550123', country='US')
        self.assert_phone('011 44 20 7946 0000', '+442079460000', 'landline', ['00'], country='US')

    def test_unknown_calling_code_grouped_in_threes(self):
        p = self.assert_phone('+999 1234 5678', '+99912345678', 'phone')
        self.assertEqual(P.format_phone(p, 'international'), '+999 123 456 78')

    def test_several_numbers_in_one_box(self):
        self.assertEqual(P.split_phones('07700 900123 / 01632 960456'), ['07700 900123', '01632 960456'])
        self.assertEqual(P.split_phones('07700 900123 or 0161'), ['07700 900123 or 0161'])
        card = cards_of(contact('Yusuf Ahmed', [('07700 900 344 / 0113 496 0911', '')]))[0]
        self.assertEqual([p['type'] for p in card['phones']], ['mobile', 'other'])

    def test_same_number_twice_in_a_contact(self):
        card = cards_of(contact('Ann Lee', [('07700 900461', 'other'), ('+44 7700 900461', 'mobile')]))[0]
        self.assertEqual(len(card['phones']), 1)
        self.assertEqual(card['phones'][0]['type'], 'mobile')
        self.assertEqual(card['changes'][-1]['why'], 'the same number was in this contact twice')


# ---------------------------------------------------------------- names

class TestNames(unittest.TestCase):

    def test_recasing(self):
        cases = {'MACLEOD': 'MacLeod', 'mcdonald': 'McDonald', "o'brien": "O'Brien", 'D\u2019ARCY': "D'Arcy", 'VAN DER BERG': 'Van der Berg',
                 'jj smith': 'JJ Smith', 'henry iii': 'Henry III', 'mary-jane SMITH': 'Mary-Jane Smith', 'ji\u0159\u00ed nov\u00e1k': 'Ji\u0159\u00ed Nov\u00e1k'}
        for raw, want in cases.items():
            self.assertEqual(P.recase(raw), want, raw)

    def test_only_all_capitals_or_all_small_letters_are_recased(self):
        self.assertTrue(P.needs_recase('HARTLEY'))
        self.assertTrue(P.needs_recase('hartley'))
        self.assertFalse(P.needs_recase('McDONALD'))
        self.assertFalse(P.needs_recase('X'))

    def test_surname_first_with_a_comma(self):
        self.assertEqual(P.split_name('HARTLEY, Robert'),
                         {'prefix': '', 'given': 'Robert', 'middle': '', 'family': 'HARTLEY', 'suffix': '', 'flipped': True})
        card = cards_of(contact('HARTLEY, ROBERT JAMES'))[0]
        self.assertEqual(card['display'], 'Robert James Hartley')
        self.assertEqual(card['name']['middle'], 'James')
        self.assertEqual(card['changes'], [{'what': 'name', 'from': 'HARTLEY, ROBERT JAMES', 'to': 'Robert James Hartley',
                                            'why': 'written surname first, in capitals'}])

    def test_particles_prefixes_and_suffixes(self):
        self.assertEqual(P.split_name('Ludwig van Beethoven')['family'], 'van Beethoven')
        n = P.split_name('Dr Robert J. Hartley PhD')
        self.assertEqual((n['prefix'], n['given'], n['middle'], n['family'], n['suffix']), ('Dr', 'Robert', 'J.', 'Hartley', 'PhD'))
        self.assertEqual(P.split_name('Cher')['given'], 'Cher')

    def test_van_der_berg_in_small_letters_is_left_alone(self):
        raw = contact(n={'prefix': '', 'given': 'pieter', 'middle': '', 'family': 'van der berg', 'suffix': ''})
        card = cards_of(raw)[0]
        self.assertEqual(card['display'], 'Pieter van der berg')
        self.assertEqual(card['changes'][0]['why'], 'written in small letters')

    def test_kin_words(self):
        cases = {'Mum': 'mum', 'My Dad': 'dad', 'Nan mobile': 'nan', 'MUM WORK': 'mum', 'Grandma new': 'grandma', 'Babi\u010dka': 'babicka',
                 'Mum Smith': '', 'Robert': ''}
        for raw, want in cases.items():
            self.assertEqual(P.kin_word(raw), want, raw)
        self.assertEqual(cards_of(contact('Dad', [('07700 900548', '')]))[0]['kin'], 'dad')

    def test_folding_and_nicknames(self):
        self.assertEqual(P.fold('\u0141UKASZ \u017b\u00d3\u0141W'), 'lukasz zolw')
        self.assertEqual(P.tokens('S\u00f8ren \u00c6rb\u00f8, Jr.'), ['soren', 'aerbo', 'jr'])
        self.assertTrue(P.same_first_name('robert', 'bob'))
        self.assertTrue(P.same_first_name('jiri', 'jirka'))
        self.assertFalse(P.same_first_name('robert', 'richard'))

    def test_jaro_winkler(self):
        self.assertAlmostEqual(P.jaro_winkler('martha', 'marhta'), 0.9611111111111111)
        self.assertAlmostEqual(P.jaro_winkler('dixon', 'dicksonx'), 0.8133333333333332)
        self.assertEqual(P.jaro_winkler('', 'a'), 0)
        self.assertEqual(P.jaro_winkler('same', 'same'), 1)


# --------------------------------------------------------------- emails

class TestEmails(unittest.TestCase):

    def test_typos_are_flagged_with_a_suggestion(self):
        r = P.read_email('kate@gmial.com')
        self.assertEqual((r['status'], r['suggestion']), ('typo', 'kate@gmail.com'))
        self.assertEqual(P.read_email('anna@hotmail.co')['suggestion'], 'anna@hotmail.co.uk')
        card = cards_of(contact('Kate', emails=['kate@gmial.com']))[0]
        self.assertEqual(card['problems'][0]['fix'], 'kate@gmail.com')

    def test_exchange_addresses_are_dropped(self):
        for raw in ['/o=ExchangeLabs/ou=Exchange Administrative Group/cn=Recipients/cn=kate', 'EX:/O=ORG/OU=X']:
            self.assertEqual(P.read_email(raw)['status'], 'exchange', raw)
        card = cards_of(contact('Kate Lee', emails=['/o=ExchangeLabs/ou=Exchange Administrative Group/cn=Recipients/cn=kate']))[0]
        self.assertEqual(card['emails'], [])
        self.assertEqual(card['changes'][0]['why'], 'an Outlook address that only works inside one organisation')
        self.assertTrue(card['changes'][0]['from'].endswith('\u2026'))

    def test_tidying_and_keys(self):
        r = P.read_email('Rob.Hartley+tag@GoogleMail.com')
        self.assertEqual((r['value'], r['key']), ('Rob.Hartley+tag@googlemail.com', 'robhartley@gmail.com'))
        self.assertEqual(P.read_email('Kate <kate@Example.COM>')['value'], 'kate@example.com')
        self.assertEqual(P.read_email('x@example,com')['value'], 'x@example.com')
        self.assertEqual(P.read_email('mailto:eve@example.net;')['value'], 'eve@example.net')
        self.assertEqual(P.read_email('not an email')['status'], 'invalid')

    def test_two_addresses_in_one_box(self):
        card = cards_of(contact('Ann', emails=['ann@example.org; ann@example.com, ANN@example.org']))[0]
        self.assertEqual([e['value'] for e in card['emails']], ['ann@example.org', 'ann@example.com'])


# ---------------------------------------------------------------- dates

class TestDates(unittest.TestCase):

    def test_uk_order_first(self):
        self.assertEqual(P.parse_date('01/04/1980'), {'y': 1980, 'm': 4, 'd': 1})
        self.assertEqual(P.parse_date('15.6.85'), {'y': 1985, 'm': 6, 'd': 15})
        self.assertEqual(P.parse_date('15/6/25'), {'y': 2025, 'm': 6, 'd': 15})
        # A month over 12 means the file was written month first.
        self.assertEqual(P.parse_date('04/13/1980'), {'y': 1980, 'm': 4, 'd': 13})

    def test_no_year(self):
        self.assertEqual(P.parse_date('--04-01'), {'y': None, 'm': 4, 'd': 1})
        self.assertEqual(P.parse_date('--0401'), {'y': None, 'm': 4, 'd': 1})
        self.assertEqual(P.iso_date({'y': None, 'm': 4, 'd': 1}), '--04-01')

    def test_apple_1604_and_omit_year(self):
        self.assertEqual(P.parse_date('1604-07-22'), {'y': None, 'm': 7, 'd': 22})
        self.assertEqual(P.parse_date('2000-07-22', '2000'), {'y': None, 'm': 7, 'd': 22})
        self.assertEqual(P.parse_date('2000-07-22', '1604'), {'y': 2000, 'm': 7, 'd': 22})

    def test_outlook_empty_dates(self):
        for raw in ['0/0/00', '00.00.0000', '1/1/4501', '']:
            self.assertIsNone(P.parse_date(raw), raw)

    def test_words_and_times(self):
        self.assertEqual(P.parse_date('4th April 1985'), {'y': 1985, 'm': 4, 'd': 4})
        self.assertEqual(P.parse_date('Sept 3'), {'y': None, 'm': 9, 'd': 3})
        self.assertEqual(P.parse_date('1985-04-01T00:00:00Z'), {'y': 1985, 'm': 4, 'd': 1})
        self.assertEqual(P.parse_date('19850401'), {'y': 1985, 'm': 4, 'd': 1})

    def test_unreadable_dates(self):
        for raw in ['31/02/1999', '29/02/2001', 'soon']:
            self.assertIs(P.parse_date(raw), UNREADABLE, raw)
        self.assertFalse(UNREADABLE)
        card = cards_of(contact('Ann Lee', bday='31/02/1999'))[0]
        self.assertIsNone(card['bday'])
        self.assertEqual(card['problems'][0]['msg'], 'The birthday "31/02/1999" could not be read, so it was left out.')


# ---------------------------------------------------------------- vCard

class TestVCard(unittest.TestCase):

    def people(self):
        raw = [
            contact('Ji\u0159\u00ed Nov\u00e1k', [('603 099 617', 'mobile')], ['jiri@example.cz'], at=1, org='Kav\u00e1rna', dept='Sklad',
                    title='Barista', note='First line\nsecond; with, commas \\ and a backslash ' + ' '.join(['long'] * 20), cats=['Family', 'Rugby, 1st XV'],
                    nick=['Jirka'], bday='--07-22'),
            contact('Morag Fairbairn', [('07700 900917', 'mobile')], at=2, bday='1980-04-01', photo={'mime': 'image/png', 'b64': textio.b64_encode(PNG), 'size': len(PNG)},
                    addrs=[{'type': 'home', 'label': '', 'pobox': '', 'ext': '', 'street': '12 Ferry Row\nFlat 2', 'city': 'Lewes', 'region': '',
                            'postcode': 'BN7 2XX', 'country': 'United Kingdom'}], urls=[{'value': 'https://example.org/morag', 'type': ''}]),
        ]
        raw[1]['phones'].append({'value': '01632 960481', 'type': 'other', 'label': 'Allotment shed'})
        return P.resolve(cards_of(*raw, country='CZ'), {'groups': [], 'apart': []})

    def summary_of(self, people):
        return [(p['display'], [(x['e164'], x['type'], x['label']) for x in p['phones']], [e['value'] for e in p['emails']], P.iso_date(p['bday']),
                 p['org'], p['dept'], p['title'], p['note'], p['cats'], p['nick'], p['addrs'], [u['value'] for u in p['urls']],
                 p['photo']['b64'] if p['photo'] else None) for p in people]

    def test_write_3_0_and_read_it_back(self):
        people = self.people()
        text = ''.join(P.vcard(p, {'version': '3.0', 'noYear': 'dashes', 'home': 'CZ'})['text'] for p in people)
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in text.split('\r\n')))
        self.assertIn('item1.X-ABLabel:Allotment shed', text)
        res = P.read_file('back.vcf', text.encode('utf-8'))
        self.assertEqual(res['what'], 'vCard 3.0')
        back = P.build([{'id': 'b', 'name': 'back.vcf', 'result': res, 'country': 'CZ'}])['people']
        self.assertEqual(self.summary_of(back), self.summary_of(people))

    def test_apple_birthday_without_a_year(self):
        p = self.people()[0]
        self.assertIn('BDAY;X-APPLE-OMIT-YEAR=1604:1604-07-22', P.vcard(p, {'version': '3.0', 'noYear': 'apple'})['text'])
        self.assertIn('BDAY:--0722', P.vcard(p, {'version': '4.0'})['text'])
        self.assertEqual(P.vcard(p, {'version': '2.1', 'noYear': 'skip'})['skipped'], ['birthday with no year'])

    def test_2_1_writes_non_ascii_as_quoted_printable(self):
        text = P.vcard(self.people()[0], {'version': '2.1'})['text']
        self.assertIn('N;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Nov=C3=A1k;Ji=C5=99=C3=AD;;;', text)
        back = P.read_file('old.vcf', text.encode('ascii'))
        self.assertEqual(back['contacts'][0]['n']['given'], 'Ji\u0159\u00ed')

    def test_quoted_printable_with_charset_and_soft_breaks(self):
        text = ('BEGIN:VCARD\r\nVERSION:2.1\r\nN;CHARSET=UTF-8;ENCODING=QUOTED-PRINTABLE:Dvo=C5=99=\r\n=C3=A1k;Ond=C5=99ej;;;\r\n'
                'NOTE;CHARSET=windows-1250;ENCODING=QUOTED-PRINTABLE:Kucha=F8 v=20Brn=EC\r\nTEL;CELL:603 555 214\r\nEND:VCARD\r\n')
        c = P.read_file('qp.vcf', text.encode('ascii'))['contacts'][0]
        self.assertEqual((c['n']['family'], c['n']['given']), ('Dvo\u0159\u00e1k', 'Ond\u0159ej'))
        self.assertEqual(c['note'], 'Kucha\u0159 v Brn\u011b')
        self.assertEqual(textio.qp_decode_bytes('caf=C3=A9=\r\n au lait'), 'caf\u00e9 au lait'.encode('utf-8'))

    def test_qp_encode_keeps_lines_short(self):
        enc = textio.qp_encode('caf\u00e9 au lait ' * 10)
        self.assertTrue(all(len(line) <= 76 for line in enc.split('\r\n')))
        self.assertTrue(enc.endswith('=20'))
        self.assertEqual(textio.qp_decode_bytes(enc).decode('utf-8'), 'caf\u00e9 au lait ' * 10)

    def test_folding_and_escaping(self):
        line = 'NOTE:' + '\u00e9' * 60
        folded = fold75(line)
        self.assertTrue(all(len(x.encode('utf-8')) <= 75 for x in folded.split('\r\n')))
        self.assertEqual(folded.replace('\r\n ', ''), line)
        self.assertEqual(esc_v('a;b,c\\d\ne'), 'a\\;b\\,c\\\\d\\ne')

    def test_groups_empty_cards_and_cut_short_files(self):
        text = ('BEGIN:VCARD\nVERSION:3.0\nFN:Book club\nX-ADDRESSBOOKSERVER-KIND:group\nEND:VCARD\n'
                'BEGIN:VCARD\nVERSION:3.0\nEND:VCARD\n'
                'BEGIN:VCARD\nVERSION:3.0\nFN:Ann Lee\nnot a property\nTEL:07700 900123')
        res = P.read_file('odd.vcf', text.encode('ascii'))
        self.assertEqual(len(res['contacts']), 1)
        self.assertEqual([i['msg'] for i in res['issues']], [
            'the file stops part way through its last card; that card was read as far as it goes',
            'this line is not in the vCard form and was skipped',
            '1 contact group card was left out (they list members, not people)',
            '1 empty card was left out'])


# ----------------------------------------------------------- LDIF, text

class TestOtherReaders(unittest.TestCase):

    def test_ldif_base64_and_folded_lines(self):
        text = ('dn: cn=Ale\u0161 Krej\u010d\u00ed,mail=ales@example.cz\nobjectclass: person\n'
                'givenName:: QWxlxaE=\nsn:: S3JlasSNw60=\nmail: ales@example.cz\nmobile: +420 777 555 01\n 2\n'
                'description:: Q2Fmw6kgb24gVHVlc2RheXMsCmJyaW5nIHRoZSBmb3Jtcw==\n\n'
                'dn: cn=Club\nobjectclass: groupOfNames\ncn: Club\n')
        res = P.read_file('tb.ldif', text.encode('utf-8'))
        self.assertEqual(res['what'], 'Thunderbird address book (LDIF)')
        c = res['contacts'][0]
        self.assertEqual((c['n']['given'], c['n']['family']), ('Ale\u0161', 'Krej\u010d\u00ed'))
        self.assertEqual(c['phones'][0]['value'], '+420 777 555 012')
        self.assertEqual(c['note'], 'Caf\u00e9 on Tuesdays,\nbring the forms')
        self.assertEqual(res['issues'][0]['msg'], '1 mailing list was left out (they list members, not people)')

    def test_decoding_text(self):
        self.assertEqual(P.decode_text('Ji\u0159\u00ed'.encode('utf-8'))['encoding'], 'utf-8')
        self.assertEqual(P.decode_text(b'plain')['encoding'], 'ascii')
        self.assertEqual(P.decode_text('Dvo\u0159\u00e1k;Ond\u0159ej'.encode('cp1250'))['encoding'], 'windows-1250')
        self.assertEqual(P.decode_text('Caf\u00e9;Cr\u00e8me'.encode('cp1252'))['encoding'], 'windows-1252')
        self.assertEqual(P.decode_text('BEGIN:VCARD\r\n'.encode('utf-16-le')), {'text': 'BEGIN:VCARD\r\n', 'encoding': 'utf-16le', 'why': 'every other byte empty'})
        self.assertEqual(P.decode_text(b'\xef\xbb\xbfCaf\xe9')['why'], 'marked as UTF-8 but is not')
        # Bytes Windows-1252 leaves undefined become U+FFFD.
        self.assertEqual(P.decode_single_byte(b'\x81\x80', 'windows-1252'), '\ufffd\u20ac')

    def test_base64(self):
        self.assertEqual(P.b64_decode('SGVsbG8gd29ybGQ'), b'Hello world')
        self.assertEqual(P.b64_decode('a-b_'), P.b64_decode('a+b/'))
        self.assertEqual(P.b64_decode('Q Q = ='), b'A')
        self.assertIsNone(P.b64_decode('!!'))
        self.assertIsNone(P.b64_decode('Q'))
        self.assertEqual(P.b64_encode(b'Hello'), 'SGVsbG8=')

    def test_pasted_list(self):
        text = 'Committee 2026/27\nPresident - Kemi Adeyemi 07700 900341\nTreasurer: Callum Ward, 07700900342, callum.ward@example.org\n'
        res = P.read_file('list.txt', text.encode('ascii'))
        self.assertEqual(res['what'], 'A pasted list')
        self.assertEqual([(c['title'], c['fn']) for c in res['contacts']], [('President', 'Kemi Adeyemi'), ('Treasurer', 'Callum Ward')])
        self.assertEqual(res['contacts'][1]['emails'][0]['value'], 'callum.ward@example.org')

    def test_files_that_are_not_address_books(self):
        cases = {b'': 'the file is empty', b'%PDF-1.4': 'this is a PDF, not an address book. Export the contacts from the app they live in instead',
                 b'\xd0\xcf\x11\xe0rest': 'this is an old Excel .xls file. Open it in Excel and save it as .xlsx or CSV, then bring that in',
                 PNG: 'this is a picture, not an address book (it may only have the name of one)',
                 b'<!DOCTYPE html><html></html>': "this is a saved web page, not an export. Use the app's own Export button and bring in that file"}
        for data, msg in cases.items():
            res = P.read_file('x.vcf', data)
            self.assertTrue(res['failed'])
            self.assertEqual(res['issues'][-1]['msg'], msg)

    def test_heading_guesses(self):
        cases = {'E-mail Address': 'email', 'Work email': 'email_work', 'Mobile': 'mobile', 'Handynummer': 'mobile', 'Player No': 'skip',
                 'Next of kin': 'tonote', 'Title': 'title?', 'Job title': 'title', 'Post code': 'postcode', 'DOB': 'bday', 'Squad': 'label',
                 'Surname': 'family', 'First_name': 'given', 'Shoe size': ''}
        for h, want in cases.items():
            self.assertEqual(P.guess_heading(h), want, h)


# ------------------------------------------------------ CSV, xlsx, zip

class TestTablesAndPackages(unittest.TestCase):

    def test_csv_quoting(self):
        rows = [['a', 'b,c', 'q"x', ' lead', 'line\nbreak', '']]
        text = P.csv_text(rows)
        self.assertEqual(text, 'a,"b,c","q""x"," lead","line\nbreak",\r\n')
        self.assertEqual(list(P.parse_csv(text, ',')), [rows[0]])
        self.assertEqual(P.csv_text([['a;b', 'c']], ';'), '"a;b";c\r\n')

    def test_csv_reading_quirks(self):
        self.assertEqual(P.sniff_delimiter('a;b;c\n1;2;3\n'), ';')
        self.assertEqual(list(P.parse_csv(' "lead",x\n', ',')), [['lead', 'x']])
        self.assertEqual(list(P.parse_csv('d"e,f\n', ',')), [['d"e', 'f']])
        rows = P.parse_csv('"un,closed\nnext', ',')
        self.assertTrue(rows.unclosed_quote)
        self.assertEqual(list(rows), [['un,closed\nnext']])

    def test_semicolon_csv_from_czech_excel(self):
        res = P.read_file('excel-semicolons.csv', sample(os.path.join('awkward', 'excel-semicolons.csv')))
        self.assertEqual((res['what'], res['encoding']), ('Table (semicolon-separated)', 'windows-1250'))
        self.assertEqual(res['table']['mapping'], ['family', 'given', 'mobile', 'email', 'note'])
        self.assertEqual(res['contacts'][0]['note'], 'Kucha\u0159; restaurace U L\u00edpy')

    def test_xlsx_write_then_read_back(self):
        rows = [['Name', 'Mobile', 'Notes'], ['Ann Lee', '07700 900123', 'Caf\u00e9 & <cake>'], ['Bob', '', '+44 1632 960000'],
                ['\u017dofie', '00420 603 099 617', 'bell\x07 rang']]
        data = P.write_xlsx('Contacts', rows)
        self.assertTrue(data.startswith(b'PK\x03\x04'))
        z = P.unzip(data)
        self.assertEqual([e['method'] for e in z.entries], [0] * 6)   # stored, not packed
        back = P.read_xlsx(data)
        self.assertEqual([s['name'] for s in back], ['Contacts'])
        self.assertEqual(back[0]['rows'], [rows[0], rows[1], ['Bob', '', '+44 1632 960000'], ['\u017dofie', '00420 603 099 617', 'bell rang']])

    def test_rugby_squad_sheet(self):
        res = P.read_file('rugby-squad-2026.xlsx', sample('rugby-squad-2026.xlsx'))
        self.assertEqual(res['what'], 'Excel workbook')
        self.assertEqual(res['table']['headerRow'], 2)
        self.assertEqual(len(res['contacts']), 28)

    def test_zip_of_contact_files(self):
        vcf = b'BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ann Lee\r\nTEL:07700 900123\r\nEND:VCARD\r\n'
        data = P.zip_store([{'name': 'Takeout/Contacts/All.vcf', 'data': vcf}, {'name': '__MACOSX/._All.vcf', 'data': b'junk'},
                            {'name': 'Takeout/index.html', 'data': b'<html></html>'}])
        self.assertEqual(P.unzip(data).read('takeout/contacts/all.vcf'), vcf)   # names match ignoring case
        self.assertEqual(P.crc32(b'123456789'), 0xcbf43926)
        res = P.read_file('takeout.zip', data)
        self.assertEqual(res['what'], 'Zip file')
        self.assertEqual([r['name'] for r in res['inner']], ['All.vcf'])
        self.assertEqual(res['inner'][0]['contacts'][0]['fn'], 'Ann Lee')
        # A packed (deflated) zip from elsewhere reads the same.
        res2 = P.read_file('takeout.zip', sample(os.path.join('awkward', 'takeout.zip')))
        self.assertEqual([r['name'] for r in res2['inner']], ['My Contacts.vcf'])
        self.assertEqual(len(res2['inner'][0]['contacts']), 5)

    def test_zip_with_no_contact_files(self):
        data = P.zip_store([{'name': 'readme.md', 'data': b'hello'}])
        res = P.read_file('x.zip', data)
        self.assertTrue(res['failed'])
        self.assertIn('there are no contact files inside this zip', res['issues'][0]['msg'])


# ------------------------------------------------- doubles and merging

class TestDoubles(unittest.TestCase):

    def setUp(self):
        self.cards = cards_of(
            contact('Robert Hartley', [('07700 900461', '')], at=1, bday='1960-03-02', org='Harbourline'),
            contact('Rob Hartley', [('+44 7700 900461', 'mobile')], ['rob@example.com'], at=2, bday='--03-02'),
            contact('Dad', [('07700 900548', 'mobile')], at=3),
            contact('Robert Senior', [('07700 900548', '')], at=4),
            contact('Anna Smith', [('0161 496 0000', 'home')], at=5),
            contact('Tom Smith', [('0161 496 0000', 'home')], at=6),
            contact('Jane Doe', [('07700 900111', '')], at=7),
            contact('Jane Doe', [('07700 900222', '')], at=8),
        )
        self.doubles = P.find_doubles(self.cards)

    def test_certain_same_person_with_nickname_and_same_mobile(self):
        g = self.doubles['groups'][0]
        self.assertEqual((g['id'], g['kind']), ('g:t:1|t:2', 'certain'))
        self.assertEqual(g['reasons'], ['same name, written Robert Hartley and Rob Hartley', 'same number +44 7700 900461'])

    def test_likely_via_a_kin_word(self):
        g = self.doubles['groups'][1]
        self.assertEqual((g['id'], g['kind']), ('g:t:3|t:4', 'likely'))
        self.assertEqual(g['reasons'][0], '"Dad" is what you call Robert Senior')

    def test_shared_landline_is_kept_apart(self):
        pair = self.doubles['apart'][0]
        self.assertEqual((pair['id'], pair['kind'], pair['recommended']), ('p:t:5|t:6', 'shared', 'apart'))

    def test_same_name_different_numbers_is_a_maybe(self):
        pair = self.doubles['apart'][1]
        self.assertEqual((pair['id'], pair['kind'], pair['reasons']), ('p:t:7|t:8', 'maybe', ['same name']))

    def test_name_relations(self):
        a, b = self.cards[0], self.cards[1]
        self.assertEqual(P.name_relation(a, b, P.name_info(a), P.name_info(b)), 'same')
        self.assertEqual(P.names_agree([self.cards[4], self.cards[5]]), 'different')

    def test_resolve_merges_what_is_recommended(self):
        people = P.resolve(self.cards, self.doubles)
        self.assertEqual([p['display'] for p in people], ['Anna Smith', 'Jane Doe', 'Jane Doe', 'Robert Hartley', 'Robert Senior', 'Tom Smith'])
        robert = people[3]
        self.assertEqual((robert['id'], robert['merged'], robert['cardIds']), ('m:t:1|t:2', True, ['t:1', 't:2']))
        self.assertEqual(P.iso_date(robert['bday']), '1960-03-02')   # the one with a year wins
        self.assertEqual([e['value'] for e in robert['emails']], ['rob@example.com'])
        self.assertEqual(people[4]['nick'], ['Dad'])
        s = P.summary(1, self.cards, self.doubles, people)
        self.assertEqual((s['people'], s['merged'], s['folded'], s['toCheck']), (6, 2, 2, 3))

    def test_resolve_with_a_decision_to_keep_apart(self):
        decisions = {'g:t:1|t:2': {'action': 'apart'}, 'p:t:7|t:8': {'action': 'merge'}}
        people = P.resolve(self.cards, self.doubles, decisions)
        self.assertEqual(sorted(p['id'] for p in people), ['m:t:3|t:4', 'm:t:7|t:8', 't:1', 't:2', 't:5', 't:6'])
        # Taking one card out of a group keeps it on its own.
        people = P.resolve(self.cards, self.doubles, {'g:t:3|t:4': {'action': 'merge', 'out': ['t:3']}})
        self.assertEqual(sorted(p['id'] for p in people), ['m:t:1|t:2', 't:3', 't:4', 't:5', 't:6', 't:7', 't:8'])

    def test_choices_and_edits(self):
        choices = {'m:t:1|t:2': {'name': 1, 'bday': 1}}
        edits = {'t:6': {'omit': True}, 't:5': {'given': 'Annabel'}, 'm:t:1|t:2': {'emailFix': {'rob@example.com': 'Rob@Example.org'}}}
        people = {p['id']: p for p in P.resolve(self.cards, self.doubles, None, choices, edits)}
        robert = people['m:t:1|t:2']
        self.assertEqual(robert['display'], 'Rob Hartley')
        self.assertEqual(P.iso_date(robert['bday']), '--03-02')
        self.assertEqual(robert['emails'][0]['value'], 'Rob@example.org')
        self.assertTrue(people['t:6']['omit'])
        self.assertEqual(people['t:5']['display'], 'Annabel Smith')
        out = P.export_people(list(people.values()), {'dest': 'csv'})
        self.assertEqual(out['count'], 5)

    def test_different_birthdays_are_flagged(self):
        a = cards_of(contact('Ann Lee', [('07700 900461', '')], bday='1980-01-02'), contact('Ann Lee', [('07700 900461', '')], at=2, bday='1981-01-02'))
        p = P.merge_cards(a)
        self.assertEqual(p['problems'][-1]['msg'], 'The cards give different birthdays (1980-01-02, 1981-01-02). Pick the right one.')


# --------------------------------------------- whole books and exports

class TestWholeBook(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        files = [{'id': 'f%d' % (i + 1), 'name': n, 'result': P.read_file(n, sample(n)), 'country': 'GB'} for i, n in enumerate(MAIN)]
        cls.book = P.build(files)

    def key(self, people):
        # Numbers Excel ruined are left out of every file on purpose.
        return sorted((p['display'], tuple(sorted(x['e164'] for x in p['phones'] if x['status'] != 'lost')), tuple(sorted(e['value'] for e in p['emails'])),
                       P.iso_date(p['bday'])) for p in people)

    def test_summary(self):
        self.assertEqual(self.book['summary'], {'files': 4, 'cards': 288, 'people': 168, 'merged': 90, 'folded': 120, 'toCheck': 7, 'numbersFixed': 277,
                                                'numbersRepaired': 63, 'numbersLost': 1, 'nameFixes': 10, 'problems': 5})

    def test_every_destination_round_trips(self):
        want = self.key(self.book['people'])
        for d in [x for x in P.DESTINATIONS if x['format'] in P.CONTACT_FORMATS]:
            with self.subTest(dest=d['id']):
                ex = P.export_people(self.book['people'], {'dest': d['id']})
                f = ex['files'][0]
                self.assertEqual(f['name'], d['file'])
                back = P.read_file(f['name'], f['data'])
                again = P.build([{'id': 'b', 'name': f['name'], 'result': back, 'country': 'GB'}])
                self.assertEqual(self.key(again['people']), want)

    def test_one_file_each_and_split_files(self):
        ex = P.export_people(self.book['people'], {'dest': 'iphone', 'split': 'each'})
        names = [f['name'] for f in ex['files']]
        self.assertEqual(len(names), len(set(n.lower() for n in names)))
        ex = P.export_people(self.book['people'], {'dest': 'android', 'split': 50})
        self.assertEqual([f['name'] for f in ex['files']], ['contacts-for-android-%d.vcf' % i for i in range(1, 5)])

    def test_changes_csv_and_template(self):
        text = P.changes_csv(self.book['people'])
        self.assertTrue(text.startswith('\ufeffContact,What,Was,Now,Why\r\n'))
        self.assertIn(',merged,', text)
        self.assertEqual(P.template_csv().split('\r\n')[0], 'First name,Last name,Mobile,Home phone,Work phone,Email,Company,Job title,Birthday,Notes,Label')
        res = P.read_file('template.csv', sample('template.csv'))
        self.assertEqual(res['contacts'][0]['n']['given'], 'Ada')

    def test_compare_books_finds_a_missing_person(self):
        before = [p for p in self.book['people'] if not p['omit']]
        # Callum Okafor shares no number, email or name with anyone else.
        gone = next(p for p in before if p['display'] == 'Callum Okafor')
        after = [dict(p, bday=None) if p['display'] == 'Ava Young' else p for p in before if p is not gone]
        result = P.compare_books(before, after)
        self.assertEqual((result['before'], result['after']), (len(before), len(before) - 1))
        self.assertIn({'id': gone['id'], 'display': 'Callum Okafor', 'phones': [x['value'] for x in gone['phones']], 'emails': [x['value'] for x in gone['emails']]},
                      result['missing'])
        ava = next(p for p in before if p['display'] == 'Ava Young')
        self.assertIn({'id': ava['id'], 'display': 'Ava Young', 'lost': ['the birthday']}, result['changed'])
        self.assertNotIn({'display': 'Ava Young'}, result['extra'])

    def test_compare_books_finds_someone_extra(self):
        extra = cards_of(contact('Zara Quinn', [('07700 900999', '')]))
        result = P.compare_books(self.book['people'][:3], self.book['people'][:3] + [P.copy_card(extra[0])])
        self.assertEqual((result['matched'], result['missing'], result['extra']), (3, [], [{'display': 'Zara Quinn'}]))



# ------------------------------------- the seven fixes to the browser model

def _workbook(sheet_xml, shared_xml=None):
    files = [{'name': 'xl/workbook.xml', 'data': b'<workbook><sheets><sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>'},
             {'name': 'xl/_rels/workbook.xml.rels', 'data': b'<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>'},
             {'name': 'xl/worksheets/sheet1.xml', 'data': ('<worksheet><sheetData>' + sheet_xml + '</sheetData></worksheet>').encode('utf-8')}]
    if shared_xml is not None:
        files.append({'name': 'xl/sharedStrings.xml', 'data': shared_xml.encode('utf-8')})
    return P.zip_store(files)


class TestModelFixes(unittest.TestCase):

    def test_1_empty_shared_string_does_not_shift_the_others(self):
        data = _workbook('<row r="1"><c r="A1" t="s"><v>1</v></c><c r="B1" t="s"><v>2</v></c></row>'
                         '<row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2" t="s"><v>0</v></c></row>',
                         '<sst><si/><si><t>Name</t></si><si><t>Mobile</t></si><si><t>Ann Lee</t></si></sst>')
        self.assertEqual(P.read_xlsx(data)[0]['rows'], [['Name', 'Mobile'], ['Ann Lee', '']])

    def test_1_self_closing_row_keeps_its_place(self):
        cell = '<c r="{0}" t="inlineStr"><is><t>{1}</t></is></c>'
        data = _workbook('<row r="1">' + cell.format('A1', 'Name') + cell.format('B1', 'Mobile') + '</row>'
                         '<row r="2" ht="20" customHeight="1"/>'
                         '<row r="3">' + cell.format('A3', 'Ann Lee') + cell.format('B3', '07700 900123') + '</row>')
        self.assertEqual(P.read_xlsx(data)[0]['rows'], [['Name', 'Mobile'], [], ['Ann Lee', '07700 900123']])
        res = P.read_file('squad.xlsx', data)
        self.assertEqual(res['contacts'][0]['src']['where'], 'row 3')

    def test_2_capital_t_in_a_month_name_is_not_a_time(self):
        self.assertEqual(P.parse_date('12 OCT 1985'), {'y': 1985, 'm': 10, 'd': 12})
        self.assertEqual(P.parse_date('12 AUGUST 1985'), {'y': 1985, 'm': 8, 'd': 12})
        self.assertEqual(P.parse_date('SEPT 3'), {'y': None, 'm': 9, 'd': 3})
        self.assertEqual(P.parse_date('1985-04-01T09:30:00Z'), {'y': 1985, 'm': 4, 'd': 1})
        self.assertEqual(P.parse_date('1985-04-01T0930'), {'y': 1985, 'm': 4, 'd': 1})

    def test_3_ldif_birthdays_without_a_year_or_padding(self):
        text = ('dn: cn=A B\nobjectclass: person\ngivenName: A\nsn: B\nbirthmonth: 04\nbirthday: 01\n\n'
                'dn: cn=C D\nobjectclass: person\ngivenName: C\nsn: D\nbirthyear: 1980\nbirthmonth: 4\nbirthday: 1\n\n'
                'dn: cn=E F\nobjectclass: person\ngivenName: E\nsn: F\nbirthyear: 1980\nbirthmonth: 4\n')
        contacts = P.parse_ldif(text, 'tb.ldif')['contacts']
        self.assertEqual([c['bday'] for c in contacts], ['--04-01', '1980-04-01', ''])
        cards = cards_of(*contacts)
        self.assertEqual([P.iso_date(c['bday']) for c in cards], ['--04-01', '1980-04-01', ''])
        self.assertEqual([c['problems'] for c in cards], [[], [], []])

    def test_4_compare_books_needs_more_than_a_shared_landline(self):
        robert, helen = cards_of(contact('Robert Hartley', [('0151 496 0091', 'home')], at=1),
                                 contact('Helen Hartley', [('0151 496 0091', 'home'), ('07700 900333', 'mobile')], at=2))
        before = [P.copy_card(robert), P.copy_card(helen)]
        result = P.compare_books(before, [P.copy_card(helen)])
        self.assertEqual([m['display'] for m in result['missing']], ['Robert Hartley'])
        self.assertEqual((result['matched'], result['changed'], result['extra']), (1, [], []))

    def test_4_compare_books_never_reuses_a_match(self):
        a, b = cards_of(contact('Ann Lee', [('07700 900461', '')], ['ann@example.org'], at=1),
                        contact('Ann Lee', [('07700 900461', '')], ['ann@example.org'], at=2))
        result = P.compare_books([P.copy_card(a), P.copy_card(b)], [P.copy_card(a)])
        self.assertEqual((result['matched'], len(result['missing'])), (1, 1))

    def test_4_compare_books_scores(self):
        mobile, = cards_of(contact('Zoe Quinn', [('07700 900461', '')]))
        landline, = cards_of(contact('Max Ward', [('0161 496 0000', '')]))
        renamed_mobile, = cards_of(contact('Zed Q', [('07700 900461', '')]))
        renamed_landline, = cards_of(contact('M W', [('0161 496 0000', '')]))
        by_email, = cards_of(contact('Somebody Else', emails=['zoe@example.org']))
        zoe_email, = cards_of(contact('Zoe Quinn', emails=['zoe@example.org']))
        self.assertEqual(P.compare_books([mobile], [renamed_mobile])['matched'], 1)      # a mobile scores 2
        self.assertEqual(P.compare_books([landline], [renamed_landline])['matched'], 0)  # a landline alone scores 1
        self.assertEqual(P.compare_books([zoe_email], [by_email])['matched'], 1)         # an email scores 2
        self.assertEqual(P.compare_books([mobile], [zoe_email])['matched'], 1)           # the same name scores 2

    def test_5_comma_before_a_suffix_is_dropped(self):
        n = P.split_name('Robert Hartley, Jr.')
        self.assertEqual((n['given'], n['family'], n['suffix']), ('Robert', 'Hartley', 'Jr.'))
        self.assertEqual(P.split_name('Smith, Jr')['given'], 'Smith')

    def test_6_encoding_value_in_small_letters(self):
        text = 'BEGIN:VCARD\r\nVERSION:2.1\r\nN:;Ann;;;\r\nNOTE;ENCODING=quoted-printable;CHARSET=UTF-8:caf=C3=A9\r\nEND:VCARD\r\n'
        self.assertEqual(P.parse_vcards(text, 'x.vcf')['contacts'][0]['note'], 'caf\u00e9')

    def test_7_constructor_is_an_ordinary_word(self):
        self.assertFalse(P.same_first_name('rob', 'constructor'))
        self.assertTrue(P.same_first_name('constructor', 'constructor'))
        a, b = cards_of(contact('Constructor Smith', [('07700 900461', '')], at=1), contact('Constructor Smith', [('07700 900461', '')], at=2))
        self.assertEqual(P.name_info(a), {'tokens': ['constructor', 'smith'], 'key': 'constructor smith'})
        self.assertEqual(P.find_doubles([a, b])['groups'][0]['kind'], 'certain')
        url, = cards_of(contact('Ann Lee', urls=[{'value': 'constructor', 'type': ''}]))
        self.assertEqual(len(url['urls']), 1)


if __name__ == '__main__':
    unittest.main()
