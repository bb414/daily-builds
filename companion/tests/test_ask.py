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
        self.assertEqual([(r['kind'], r['value']) for r in found['rules']], [('single', True), ('size', 1000000), ('order', True), ('paper', 'A4'), ('numbers', True), ('open', True), ('name', 'Surname_Firstname_ApplicationNumber')])
        self.assertEqual([(i['label'], i['n'], i['max']) for i in found['items']], [('Degree transcript', 1, 0), ('Degree certificate', 1, 0), ('CV', 1, 2), ('English language certificate', 1, 0), ('References', 2, 0)])

    def test_every_rule_quotes_their_own_words(self):
        for r in ask.read(REQUEST)['rules']:
            self.assertEqual(REQUEST[r['from']:r['to']], r['quote'])

    def test_places_are_counted_the_way_the_browser_counts(self):
        plain, smiling = ask.read('Max 2 MB')['rules'][0], ask.read('\U0001f600 Max 2 MB')['rules'][0]
        self.assertEqual((smiling['from'], smiling['quote']), (plain['from'] + 3, 'Max 2 MB'))

    def test_sizes(self):
        for text, value, per in (('no larger than 500 KB', 500000, 'file'), ('must not exceed 1,5 MB', 1500000, 'file'), ('20 MB in total', None, None), ('up to 20 MB in total', 20000000, 'total'),
                                 ("We can't accept anything over 4MB", 4000000, 'file'), ('at least 1 MB', None, None), ('max 2 MB. Files no bigger than 1 MB', 1000000, 'file'),
                                 ('max 1,024 KB', 1024000, 'file'), ("Anything over 3 MB can't be accepted", 3000000, 'file')):
            found = rules(text).get('size', {})
            self.assertEqual((found.get('value'), found.get('per')), (value, per), text)

    def test_page_numbers(self):
        self.assertEqual(rules('paginated at the top right')['numbers']['corner'], 'top-right')
        self.assertEqual([rules(t)['numbers']['style'] for t in ('Numbered as page x of y', 'Numbered 1 of 12', 'Numbered')], ['page-of', 'of', ''])
        self.assertFalse(rules('Do not add page numbers')['numbers']['value'])

    def test_other_rules(self):
        self.assertEqual(rules('Put your candidate number on every page')['header']['value'], 'candidate number')
        self.assertIn('anonymous', rules('Do not include your name'))
        self.assertIn('colour', rules('not in black and white'))
        self.assertIn('grey', rules('Scans in greyscale'))
        self.assertEqual(rules('US letter only')['paper']['value'], 'Letter')
        self.assertEqual(rules('Scan at 300 dpi')['dpi']['value'], 300)
        self.assertNotIn('separate', rules('One file, rather than separate files'))
        self.assertNotIn('single', rules('One PDF per document'))
        self.assertEqual(rules('Send them by 14 January 2027')['yours']['value'], 'deadline')

    def test_what_they_have_already_told_you(self):
        self.assertEqual(rules('Put your candidate number (Z0418) on every page')['header']['given'], 'Z0418')
        self.assertEqual(rules('Please call it PETRAUSKAS Flat 4, and send it to us.')['name']['value'], 'PETRAUSKAS Flat 4')
        self.assertNotIn('given', rules('Quote job reference 48213. Put your candidate number on every page')['header'])
        self.assertEqual(rules('Call the file Flat 4 and email it to us')['name']['value'], 'Flat 4')
        for text in ('Call it with your surname in front', 'Please save it as PDF and email it to us.'):
            self.assertNotIn('name', rules(text))
        self.assertEqual([rules(t)['pages']['per'] for t in ('max 4 pages per file', 'max 4 pages')], ['file', 'total'])
        self.assertEqual(rules('By close of play on Friday, 18th December.')['yours']['quote'], 'By close of play on Friday, 18th December')

    def test_saying_no(self):
        self.assertIn('separate', rules('Do not combine your documents into one file.'))
        self.assertFalse(rules('Pages should not be numbered.')['numbers']['value'])
        self.assertIn('grey', rules('Colour scans are not accepted.'))
        self.assertIn('anonymous', rules('Give your student number but not your name on every page.'))

    def test_labels_and_limits_on_one_document(self):
        self.assertEqual(rules('Label each appendix A, B, C')['labels']['value'], {'word': 'Appendix', 'kind': 'A'})
        self.assertEqual(rules('Exhibits must be numbered')['labels']['value'], {'word': 'Exhibit', 'kind': '1'})
        found = ask.read('Send your CV and a cover letter. Your CV should be no more than 2 pages.')
        self.assertEqual([i['max'] for i in found['items']], [2, 0])
        self.assertEqual([(r['kind'], r['item']) for r in found['rules']], [('itempages', 0)])

    def test_nothing_to_read(self):
        for text in ('', '   \n\n', 'Hello there', '\U0001f4ce'):
            self.assertEqual(ask.read(text), {'rules': [], 'items': []})


class Lists(unittest.TestCase):
    def test_lists_inside_a_sentence(self):
        for text in ('Start with the cover sheet, then your CV and lastly your passport.', 'Send one PDF under 2 MB with your cover sheet, CV and passport.'):
            self.assertEqual([i[0] for i in labels(text)], ['Cover sheet', 'CV', 'Passport'], text)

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


class Dividing(unittest.TestCase):
    items = ask.read('Please send your CV, degree transcript and two references.')['items']

    def file(self, *words, **more):
        return {'id': 'f1', 'name': 'application.pdf', 'pages': [{'w': 595, 'h': 842, 'scan': False, 'blank': not w, 'words': w} for w in words], **more}

    def test_by_headings(self):
        file = self.file('Curriculum vitae\nTereza', 'Volunteering', 'Transcript of academic record', 'To whom it may concern\nReference for Tereza')
        self.assertEqual(ask.starts(file, self.items), [0, 2, 3])
        self.assertEqual(ask.divide(file, self.items, True), [{'pages': [0, 1], 'item': 0}, {'pages': [2], 'item': 1}, {'pages': [3], 'item': 2}])

    def test_by_bookmarks(self):
        file = self.file('Tereza', 'More', 'Marks', outline=[{'title': 'CV', 'page': 0}, {'title': 'Transcript', 'page': 2}])
        self.assertEqual([r['pages'] for r in ask.divide(file, self.items, True)], [[0, 1], [2]])

    def test_scans_by_blank_sheets_but_only_when_the_count_is_right(self):
        file = self.file('', '', '', '', '')
        for i in (0, 2, 4):
            file['pages'][i]['blank'] = False
        self.assertEqual([r['pages'] for r in ask.divide(file, self.items, True)], [[0], [2], [4]])
        self.assertIsNone(ask.divide(file, self.items[:2], True))

    def test_one_document_stays_whole(self):
        self.assertIsNone(ask.divide(self.file('Curriculum vitae\nTereza', 'page 2 of 2\nReferences on request'), self.items, True))


if __name__ == '__main__':
    unittest.main()
