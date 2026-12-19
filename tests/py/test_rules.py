"""Rules files, the redaction record, output names and kinds of file."""

import json
import unittest

from underneath import rules as R


class RulesFiles(unittest.TestCase):
    def test_round_trip(self):
        r = R.default_rules()
        r.update(words=['Mira Okafor'], purpose='public', templates=[{'x': 0.5, 'y': 0.1, 'w': 0.2, 'h': 0.05, 'pages': 'all'}])
        back = R.parse_rules(R.rules_to_json(r))
        self.assertTrue(back['ok'])
        self.assertEqual(back['rules']['words'], ['Mira Okafor'])
        self.assertEqual(len(back['rules']['templates']), 1)
        text = R.rules_to_json(R.default_rules())
        self.assertTrue(text.startswith('{\n  "tool": "nothing-underneath",\n  "version": 1,'))
        self.assertIn('"jpegQuality": 0.82', text)
        self.assertFalse(R.default_rules()['extras']['links'], 'links are kept unless asked')
        self.assertIn('Unknown purpose "constructor"', R.parse_rules({'purpose': 'constructor'})['notes'][0])

    def test_bad_input(self):
        self.assertFalse(R.parse_rules('{not json')['ok'])
        self.assertEqual(R.parse_rules('null')['notes'], ['That file is empty.'])
        odd = R.parse_rules({'purpose': 'nope', 'kinds': {'email': False, 'wizard': True}, 'quality': {'dpi': 9000}, 'templates': [{'x': 3}]})
        self.assertEqual(odd['rules']['purpose'], 'landlord')
        self.assertFalse(odd['rules']['kinds']['email'])
        self.assertEqual(odd['rules']['quality']['dpi'], 200)
        self.assertEqual(odd['rules']['templates'], [])
        self.assertTrue(any('wizard' in n for n in odd['notes']))

    def test_values_are_read_as_the_app_reads_them(self):
        r = R.parse_rules({'purpose': 'official', 'words': [' Ada ', 5, None, ''], 'quality': {'dpi': '299.5', 'jpegQuality': '0.5'},
                           'style': {'fill': 'white', 'label': 'yes'}, 'extras': {'forms': 'weird', 'links': 0}})['rules']
        self.assertEqual(r['words'], ['Ada', '5', 'null'])
        self.assertEqual(r['quality'], {'dpi': 300, 'format': 'jpeg', 'jpegQuality': 0.5})
        self.assertEqual(r['style'], {'fill': 'white', 'label': True})
        self.assertEqual(r['extras']['forms'], 'flatten')
        self.assertFalse(r['extras']['links'])
        self.assertEqual(r['statement'], 'all')


class Record(unittest.TestCase):
    def test_the_record_never_holds_removed_words_unless_asked(self):
        rows = [{'file': 'a.pdf', 'where': 'page 1', 'kind': 'account', 'why': 'Labelled', 'text': '31926604'}]
        plain = R.redaction_log(rows, False)
        self.assertNotIn('31926604', plain)
        self.assertTrue(plain.startswith('\ufeffFile,Page or part,What'))
        self.assertTrue(plain.endswith('a.pdf,page 1,Account number,Labelled,8\r\n'))
        self.assertIn('31926604', R.redaction_log(rows, True))

    def test_formulas_and_quotes_are_defused(self):
        out = R.to_csv([{'a': '=SUM(A1)'}, {'a': 'say "hi", twice'}], [{'label': 'A', 'key': 'a'}])
        self.assertEqual(out, '\ufeffA\r\n"\'=SUM(A1)"\r\n"say ""hi"", twice"\r\n')


class HandingOver(unittest.TestCase):
    def test_summary_most_first(self):
        log = [{'kind': 'phone'}, {'kind': 'txn'}, {'kind': 'phone'}, {'kind': 'box'}, {'kind': 'email'}]
        self.assertEqual([(x['label'], x['count']) for x in R.summarise_log(log)],
                         [('Phone', 2), ('Box drawn by hand', 1), ('Payment description', 1), ('Email', 1)], 'ties go in the order of the kinds')

    def test_note_says_what_kind_of_thing_went_never_the_thing(self):
        note = R.handover_note([{'outName': 'statement redacted.pdf', 'log': [{'kind': 'account', 'text': '31926604'}, {'kind': 'txn', 'text': 'Rent'}]}], 'landlord')
        self.assertEqual(note, 'Attached is statement redacted.pdf. Before sending, I took out what my payments were for and account numbers. '
                               'My name, address, the dates and the amounts are as they were. '
                               'The copy was checked afterwards: the details are removed from the file, not just covered over.')
        self.assertNotIn('31926604', note)
        self.assertIn('I took out National Insurance numbers.', R.handover_note([{'outName': 'p.pdf', 'log': [{'kind': 'ni'}]}], 'landlord'))
        two = R.handover_note([{'outName': 'a.pdf', 'log': []}, {'outName': 'b.docx', 'log': []}], 'nonsense')
        self.assertEqual(two, 'Attached are a.pdf and b.docx. Each copy was checked afterwards: the details are removed from the file, not just covered over.')


class Names(unittest.TestCase):
    def test_kinds_and_output_names(self):
        self.assertEqual(R.file_kind('a.pdf', b'%PDF-1.7'), 'pdf')
        self.assertEqual(R.file_kind('a.pdf', b'hello'), 'pdf-broken')
        self.assertEqual(R.file_kind('a.docx', b'PK\x03\x04'), 'docx')
        self.assertEqual(R.file_kind('a.doc', b'\xd0\xcf\x11\xe0'), 'ole')
        self.assertEqual(R.file_kind('x.png', b'\x89PNG'), 'png')
        self.assertEqual(R.output_name('statement-march.pdf'), 'statement-march redacted.pdf')
        self.assertEqual(R.output_name('a/b:c?.pdf'), 'abc redacted.pdf')
        self.assertEqual(R.output_name('Résumé (final).docx', 'fixed'), 'Résumé final fixed.docx')
        self.assertEqual(R.output_name('two\nlines.pdf'), 'two lines redacted.pdf')

    def test_unsupported_wording(self):
        self.assertIn('.doc', R.UNSUPPORTED['ole'])
        self.assertEqual(json.loads(json.dumps(R.UNSUPPORTED)), R.UNSUPPORTED)


if __name__ == '__main__':
    unittest.main()
