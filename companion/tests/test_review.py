"""Problems found by the fresh-eyes review, each with the test that would have
caught it: the Python side of tests/test_model_review.js."""

import re
import unittest

from in_their_words import model as M

TALK = ('Interviewer: How did the repair go?\n'
        'Callum Price: I took it to Chainwheel Cycles on Leith Walk. I didn\'t get a quote first, and the bill was a '
        'shock.\n'
        'Interviewer: What mattered most?\n'
        'Callum Price: Price, mostly. Price was the main thing, and Tomasz there was kind about it.\n')


def study():
    p = M.new_project('Review')
    M.add_transcript(p, 'callum.txt', TALK)
    M.add_transcript(p, 'second.txt', 'Interviewer: Hello?\nSiobhan Kerr: The shop was fine. They fixed it the same day.\n')
    return p


class FilesThatAreNotTranscripts(unittest.TestCase):
    def test_empty_files_pictures_and_pdfs_are_refused_with_a_reason(self):
        png = bytes([0x89, 0x50, 0x4e, 0x47, 13, 10, 26, 10, 0, 0, 0, 13])
        pdf = bytes([0x25, 0x50, 0x44, 0x46, 0x2d, 0x31, 0x2e, 0x37, 10])
        self.assertEqual(M.file_problem('a.txt', ''), 'The file is empty.')
        self.assertEqual(M.file_problem('a.txt', ' \n \n'), 'The file is empty.')
        self.assertIn('picture', M.file_problem('shot.txt', png))
        self.assertIn('picture', M.file_problem('shot.txt', M.decode_bytes(png)['text']))
        self.assertTrue(M.file_problem('notes.docx', pdf).startswith('This is a PDF'))
        self.assertTrue(M.file_problem('notes.txt', pdf).startswith('This is a PDF'))
        self.assertIn('not a Word file', M.file_problem('notes.docx', bytes([1, 2, 3])))
        self.assertIn('not a text file', M.file_problem('x.txt', '\u0001\u0002\u0003abc\u0004\u0005'))
        self.assertEqual(M.file_problem('a.txt', 'Sam: Hello.'), '')
        self.assertEqual(M.file_problem('a.docx', bytes([0x50, 0x4b, 3, 4])), '')

    def test_refused_files_take_no_number_so_the_real_interview_stays_p01(self):
        p = M.build_from_files([{'name': 'a-empty.txt', 'data': ''}, {'name': 'b-empty.vtt', 'data': 'WEBVTT\n\n'},
                                {'name': 'c.txt', 'data': 'Interviewer: How?\nPriya: Fine.\nInterviewer: Why?\nPriya: Because.'}],
                               'G')
        self.assertEqual([(t['file'], t['pid']) for t in p['transcripts']], [('c.txt', 'P01')])
        self.assertEqual([(e['file'], e['kind']) for e in p['log']],
                         [('a-empty.txt', 'error'), ('b-empty.vtt', 'error'), ('c.txt', 'transcript')])
        self.assertEqual(p['log'][0]['note'], 'The file is empty.')
        self.assertEqual(p['log'][1]['note'], 'No speech found in this file, so it was not added.')
        with self.assertRaisesRegex(ValueError, 'The file is empty'):
            M.add_transcript(M.new_project('T'), 'a.txt', '')


class CodebooksWithTheirOwnColumnNames(unittest.TestCase):
    CSV = ('Area,Tag,What we mean,Use it when,Do not use when,Trigger words,Owner\n'
           'Trust,Fixed the same day,Repair finished on the day it came in,They say it was done that day,Only promised,'
           'same day; today,Ali\n')

    def test_recognised_as_a_codebook_not_participant_details(self):
        self.assertEqual(M.classify('codes.csv', self.CSV), 'codebook')
        self.assertEqual(M.classify('people.csv', 'Name,Role,Sector\nAli,Owner,Retail\n'), 'participants')
        self.assertEqual(M.classify('book.csv', 'Name,Definition,Keywords\nTrust,Feeling safe,trust\n'), 'codebook')

    def test_every_column_is_read_and_the_one_left_over_is_named(self):
        r = M.parse_codebook(self.CSV)
        self.assertEqual([t['name'] for t in r['codebook']['themes']], ['Trust'])
        c = r['codebook']['codes'][0]
        self.assertEqual([c['name'], c['definition'], c['include'], c['exclude'], c['keywords']],
                         ['Fixed the same day', 'Repair finished on the day it came in', 'They say it was done that day',
                          'Only promised', ['same day', 'today']])
        self.assertEqual(len(r['warnings']), 1)
        self.assertEqual(r['warnings'][0]['text'], 'Owner')
        self.assertTrue(r['warnings'][0]['reason'].startswith('This column was not used'))
        two = M.parse_codebook('Code,Owner,Notes on use\nA,Ali,x\n')['warnings']
        self.assertEqual((two[0]['text'], two[0]['reason']),
                         ('Owner, Notes on use', 'These columns were not used. Rename to Theme, Code, Definition, '
                          'Include when, Exclude when or Keywords to bring them in.'))

    def test_do_not_use_when_is_never_read_as_the_include_column(self):
        r = M.parse_codebook('Code,Do not use when,Use when\nA,never,always\n')
        self.assertEqual([r['codebook']['codes'][0]['include'], r['codebook']['codes'][0]['exclude']], ['always', 'never'])


class QuotesFromACodingPack(unittest.TestCase):
    def test_placeholders_in_a_copied_quote_are_gaps(self):
        p = study()
        M.add_redaction(p, 'Chainwheel Cycles', '[redacted]')
        M.import_second_coder(p, 'Participant,Code,Quote\n'
                              'P01,Shop,"I took it to [redacted] on Leith Walk."\n'
                              'P01,Shop,"Price, mostly. Price was the main thing, and Tomasz there was kind about it."\n'
                              'P02,Speed,"They fixed it the same day."\n', 'Colleague')
        self.assertEqual([it['status'] for it in p['second']['items']], ['exact', 'exact', 'exact'])
        self.assertEqual(M.placeholder_gaps(p, 'P01 said [laughs] it'), ' \u2026  said  \u2026  it')

    def test_the_quote_check_csv_hides_names_while_pseudonyms_are_on(self):
        p = study()
        M.add_redaction(p, 'Chainwheel Cycles', '[shop]')
        M.import_second_coder(p, 'Participant,Code,Quote\nCallum Price,Shop,"I took it to Chainwheel Cycles and the bill '
                              'came as a real shock because I hadn\'t been given a quote."\n', 'Colleague')
        p['settings']['anonymise'] = True
        csv = M.quote_check_csv(p)
        self.assertIsNone(re.search('Chainwheel|Callum', csv))
        self.assertIn('[shop]', csv)
        p['settings']['anonymise'] = False
        self.assertIn('Chainwheel', M.quote_check_csv(p))


class NamesThatAreAlsoWords(unittest.TestCase):
    def test_an_everyday_surname_is_found_but_left_unticked(self):
        p = study()
        by_text = {e['text']: e for e in p['redactions']}
        self.assertFalse(by_text['Price']['on'])
        self.assertIn('everyday word (\u201cprice\u201d)', by_text['Price']['reason'])
        self.assertTrue(by_text['Callum']['on'])
        self.assertEqual(M.redact(p, 'Callum Price said: Price, mostly.'), 'P01 said: Price, mostly.')


class ThematicMap(unittest.TestCase):
    def test_a_theme_box_is_wide_enough_for_its_people_line(self):
        p = study()
        M.merge_codebook(p, M.parse_codebook('Theme,Code\nTrust,Kind staff\n')['codebook'])
        t = p['transcripts'][0]
        M.add_coding(p, t['id'], len(t['sentences']) - 1, len(t['sentences']) - 1, p['codebook']['codes'][0]['id'], 'me')
        m = re.search(r'<rect x="[^"]+" y="[^"]+" width="([\d.]+)" height="\d+" rx="4" fill="#(?!0b1934)',
                      M.thematic_map(p))
        self.assertGreaterEqual(float(m.group(1)), len('1 of 2 people') * 6.4 + 28)


if __name__ == '__main__':
    unittest.main()


class SeparatorLines(unittest.TestCase):
    def test_dashes_stars_and_page_numbers_between_turns_are_skipped(self):
        text = ('Interviewer: How is it going?\nAlex: Fine thanks, the rota is a mess.\n-----\n***\n[page 2]\n'
                'Interviewer: Why?\nAlex: Nobody owns it.\n====\nPage 3 of 4\n')
        t = M.parse_transcript('typed.txt', text)
        self.assertEqual([u['text'] for u in t['turns']],
                         ['How is it going?', 'Fine thanks, the rota is a mess.', 'Why?', 'Nobody owns it.'])
        self.assertEqual([s['text'] for s in t['skipped']], ['-----', '***', '[page 2]', '====', 'Page 3 of 4'])
        self.assertTrue(all(s['reason'] == 'A separator or page number, not speech' for s in t['skipped']))
        u = M.parse_transcript('otter.txt', 'Sam  0:01\nHow?\n-----\nPriya  0:05\nFine.\nSam  0:09\nGood.\n*****\nPriya  0:12\nYes.\n')
        self.assertEqual([x['text'] for x in u['turns']], ['How?', 'Fine.', 'Good.', 'Yes.'])
