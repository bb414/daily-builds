import unittest

from helpers import REQUEST

from onepdf import ask


def rules(text):
    return {r['kind']: r for r in ask.read(text)['rules']}


def labels(text):
    return [(i['label'], i['n'], i['max'], i['optional']) for i in ask.read(text)['items']]


class Reading(unittest.TestCase):
    def test_the_sample_request(self):
        found = ask.read(REQUEST)
        self.assertEqual([(r['kind'], r['value']) for r in found['rules']], [('single', True), ('size', 1000000), ('paper', 'A4'), ('numbers', True), ('open', True), ('name', 'Surname_Firstname_ApplicationNumber')])
        self.assertEqual([(i['label'], i['n'], i['max']) for i in found['items']], [('Degree transcript', 1, 0), ('Degree certificate', 1, 0), ('CV', 1, 2), ('English language certificate', 1, 0), ('References', 2, 0)])

    def test_every_rule_quotes_their_own_words(self):
        for r in ask.read(REQUEST)['rules']:
            self.assertEqual(REQUEST[r['from']:r['to']], r['quote'])

    def test_places_are_counted_the_way_the_browser_counts(self):
        plain, smiling = ask.read('Max 2 MB')['rules'][0], ask.read('\U0001f600 Max 2 MB')['rules'][0]
        self.assertEqual((smiling['from'], smiling['quote']), (plain['from'] + 3, 'Max 2 MB'))

    def test_sizes(self):
        for text, value, per in (('no larger than 500 KB', 500000, 'file'), ('must not exceed 1,5 MB', 1500000, 'file'), ('20 MB in total', None, None), ('up to 20 MB in total', 20000000, 'total'),
                                 ("We can't accept anything over 4MB", 4000000, 'file'), ('at least 1 MB', None, None), ('max 2 MB. Files no bigger than 1 MB', 1000000, 'file')):
            found = rules(text).get('size', {})
            self.assertEqual((found.get('value'), found.get('per')), (value, per), text)

    def test_page_numbers(self):
        self.assertEqual(rules('paginated at the top right')['numbers']['corner'], 'top-right')
        self.assertEqual(rules('Numbered as page x of y')['numbers']['style'], 'of')
        self.assertFalse(rules('Do not add page numbers')['numbers']['value'])

    def test_other_rules(self):
        self.assertEqual(rules('Put your candidate number on every page')['header']['value'], 'candidate number')
        self.assertIn('anonymous', rules('Do not include your name'))
        self.assertIn('colour', rules('not in black and white'))
        self.assertIn('grey', rules('Scans in greyscale'))
        self.assertEqual(rules('US letter only')['paper']['value'], 'Letter')
        self.assertEqual(rules('Scan at 300 dpi')['dpi']['value'], 300)
        self.assertNotIn('separate', rules('One file, rather than separate files'))
        self.assertEqual(rules('Send them by 14 January 2027')['yours']['value'], 'deadline')

    def test_nothing_to_read(self):
        for text in ('', '   \n\n', 'Hello there', '\U0001f4ce'):
            self.assertEqual(ask.read(text), {'rules': [], 'items': []})


class Lists(unittest.TestCase):
    def test_bullets(self):
        text = 'Please send:\n\n1. Passport (photo page)\n2. Two recent payslips\n3) Proof of address (max 1 page)\n• a portfolio, if applicable\n'
        self.assertEqual(labels(text), [('Passport', 1, 0, False), ('Payslips', 2, 0, False), ('Proof of address', 1, 1, False), ('Portfolio', 1, 0, True)])

    def test_a_limit_for_each(self):
        self.assertEqual([i[2] for i in labels('Please send a CV and cover letter (two sides each).')], [2, 2])

    def test_and_inside_a_name_does_not_split_it(self):
        self.assertEqual([i[0] for i in labels('Include the signed health and safety policy, risk assessment and insurance certificate')], ['Health and safety policy', 'Risk assessment', 'Insurance certificate'])


class Matching(unittest.TestCase):
    items = ask.read(REQUEST)['items']

    def test_names_and_words_both_count(self):
        files = [{'id': 'a', 'name': 'scan0001.pdf', 'text': 'Curriculum vitae\nTereza'}, {'id': 'b', 'name': 'Reference - Dr Okafor.pdf', 'text': ''}, {'id': 'c', 'name': 'TranscriptFinal.pdf', 'text': ''}]
        found = ask.match(self.items, files)
        self.assertEqual(found['items'], [['c'], [], ['a'], [], ['b']])
        self.assertEqual(found['spare'], [])

    def test_the_last_file_goes_to_the_last_gap(self):
        files = [{'id': str(i), 'name': n, 'text': ''} for i, n in enumerate(('transcript.pdf', 'cv.pdf', 'ielts.pdf', 'reference.pdf', 'IMG_5521.JPG'))]
        self.assertEqual(ask.match(self.items, files)['items'][1], ['4'])

    def test_a_stranger_is_spare(self):
        files = [{'id': 'a', 'name': 'holiday.jpg', 'text': ''}, {'id': 'b', 'name': 'cv.pdf', 'text': ''}]
        self.assertEqual(ask.match(self.items, files)['spare'], ['a'])


if __name__ == '__main__':
    unittest.main()
