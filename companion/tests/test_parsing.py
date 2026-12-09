"""Reading files: bytes, CSV, times, sentences and every transcript format."""

import os
import unittest

from in_their_words import model as M

from .support import TRANSCRIPTS, project_from, read_sample


class Bytes(unittest.TestCase):
    def test_utf8_drops_the_byte_order_mark(self):
        d = M.decode_bytes('\ufeffCaf\u00e9'.encode('utf-8'))
        self.assertEqual(d, {'text': 'Caf\u00e9', 'encoding': 'utf-8'})

    def test_windows_1252_uses_the_model_table_and_passes_undefined_bytes(self):
        d = M.decode_bytes(b'\x93Hi\x94 \x85 \x92 \x81\x8d \xe9')
        self.assertEqual(d['encoding'], 'windows-1252')
        self.assertEqual(d['text'], '\u201cHi\u201d \u2026 \u2019 \x81\x8d \u00e9')

    def test_word_file_text_keeps_tabs_breaks_and_entities(self):
        with open(os.path.join(TRANSCRIPTS, 'Interview 4 Marcus Feld - Transcript.docx'), 'rb') as fh:
            text = M.docx_text(fh.read())
        self.assertIn('Sam Ellery started transcription', text)
        self.assertTrue(text.startswith('Interview 4 Marcus Feld - Transcript'))
        self.assertRaisesRegex(ValueError, 'does not look like a zip', M.docx_text, b'not a zip at all')
        self.assertRaisesRegex(ValueError, 'No document text', M.docx_text, M.make_zip([('a.txt', 'x')]))


class Csv(unittest.TestCase):
    def test_quoted_fields_hold_commas_quotes_and_line_breaks(self):
        rows = M.parse_csv('\ufeffA,B\r\n"one, two","say ""hi""\r\nagain"\r\n,\r\nx,y')
        self.assertEqual(rows, [['A', 'B'], ['one, two', 'say "hi"\nagain'], ['x', 'y']])

    def test_delimiter_is_sniffed_from_the_first_line(self):
        self.assertEqual(M.parse_csv('a;b;c\n1;2;3'), [['a', 'b', 'c'], ['1', '2', '3']])
        self.assertEqual(M.parse_csv('a\tb\n1\t2'), [['a', 'b'], ['1', '2']])
        self.assertEqual(M.sniff_delimiter('"x;y;z",b\n'), ',')

    def test_a_quote_inside_a_field_is_kept_literally(self):
        self.assertEqual(M.parse_csv('a"b,c'), [['a"b', 'c']])

    def test_writing_guards_formulas_and_quotes_when_needed(self):
        self.assertEqual(M.csv_cell('=SUM(A1)'), "'=SUM(A1)")
        self.assertEqual(M.csv_cell('-3'), '-3')
        self.assertEqual(M.csv_cell('a,b'), '"a,b"')
        self.assertEqual(M.csv_cell(None), '')
        self.assertEqual(M.to_csv([['a', 1], ['b', 2.5]]), '\ufeffa,1\r\nb,2.5\r\n')

    def test_columns_are_matched_exactly_first_then_by_contained_words(self):
        cols = M.guess_columns(['Supporting quote', 'Theme', 'Code name'], M.CODING_COLS)
        self.assertEqual((cols['quote'], cols['theme'], cols['code']), (0, 1, 2))
        self.assertEqual(M.guess_columns(['Notes'], M.CODING_COLS)['quote'], -1)


class Times(unittest.TestCase):
    def test_parse_time_reads_captions_and_brackets(self):
        self.assertEqual(M.parse_time('00:01:05.250'), 65.25)
        self.assertEqual(M.parse_time('(1:02:03)'), 3723)
        self.assertEqual(M.parse_time('0:07,5'), 7.5)
        self.assertIsNone(M.parse_time('1:75'))
        self.assertIsNone(M.parse_time('soon'))

    def test_fmt_time(self):
        self.assertEqual(M.fmt_time(65.9), '1:05')
        self.assertEqual(M.fmt_time(3723), '1:02:03')
        self.assertEqual(M.fmt_time(None), '')

    def test_dates_are_read_day_first(self):
        self.assertEqual(M.parse_date('06/10/2026'), '2026-10-06')
        self.assertEqual(M.parse_date('7.3.26'), '2026-03-07')
        self.assertEqual(M.parse_date('2026-3-5 10:00'), '2026-03-05')
        self.assertEqual(M.parse_date('3 March 2026'), '2026-03-03')
        self.assertEqual(M.parse_date('12 Sept, 2026'), '2026-09-12')
        self.assertIsNone(M.parse_date('next Tuesday'))


class Sentences(unittest.TestCase):
    def test_abbreviations_and_initials_do_not_end_sentences(self):
        s = M.split_sentences('Dr. Patel agreed, e.g. for a year. J. Smith did not. We were no. 3 on the list.')
        self.assertEqual(s, ['Dr. Patel agreed, e.g. for a year.', 'J. Smith did not.', 'We were no. 3 on the list.'])

    def test_no_is_only_an_abbreviation_before_a_digit(self):
        self.assertEqual(M.split_sentences('No. It was not.'), ['No.', 'It was not.'])

    def test_ellipses_quotes_and_brackets(self):
        s = M.split_sentences('It failed\u2026 Then \u201cwe stopped.\u201d (Later) it restarted! Why? 2024 was bad.')
        self.assertEqual(s, ['It failed\u2026', 'Then \u201cwe stopped.\u201d', '(Later) it restarted!', 'Why?',
                             '2024 was bad.'])

    def test_a_lower_case_next_word_does_not_start_a_sentence(self):
        self.assertEqual(M.split_sentences('It cost \u00a340k. a lot.'), ['It cost \u00a340k. a lot.'])

    def test_long_sentences_split_at_the_clause_break_nearest_the_middle(self):
        words = ' '.join('w%d' % i for i in range(70))
        text = words.replace('w30 ', 'w30, ', 1).replace('w10 ', 'w10; ', 1)
        parts = M.split_sentences(text)
        self.assertEqual(len(parts), 2)
        self.assertTrue(parts[0].endswith('w30,'))

    def test_words_named_like_object_properties_are_ordinary_words(self):
        self.assertEqual(M.split_sentences('We hired a constructor. Then it rained.'),
                         ['We hired a constructor.', 'Then it rained.'])
        self.assertEqual(M.split_sentences('Bring pens, paper etc. Then start.'), ['Bring pens, paper etc.', 'Then start.'])

    def test_a_lone_i_ends_a_sentence_and_accented_capitals_start_one(self):
        self.assertEqual(M.split_sentences('Nobody else did, so did I. Then we stopped.'),
                         ['Nobody else did, so did I.', 'Then we stopped.'])
        self.assertEqual(M.split_sentences('J. Smith agreed. \u0100dam did not.'), ['J. Smith agreed.', '\u0100dam did not.'])


class Formats(unittest.TestCase):
    def test_detect_format(self):
        self.assertEqual(M.detect_format('a.vtt', '\ufeffWEBVTT\n\n'), 'vtt')
        self.assertEqual(M.detect_format('a.txt', '1\r\n00:00:01,000 --> 00:00:02,000\r\nHi'), 'srt')
        self.assertEqual(M.detect_format('a.csv', 'Speaker,Text'), 'csv')
        self.assertEqual(M.detect_format('a.txt', 'Sam  0:01\nHi\nJo  0:05\nHello\n'), 'speaker-time')
        self.assertEqual(M.detect_format('a.txt', 'Q: Hi?\nA: Hello.\n'), 'labelled')
        self.assertEqual(M.detect_format('a.txt', '00:01:00\nQ: Hi?\nA: Hello.\n'), 'timestamped')
        self.assertEqual(M.detect_format('a.txt', 'Date: today\nJust notes.\n'), 'plain')

    def test_every_sample_transcript(self):
        want = {'interview-01-priya-lund.vtt': ('vtt', 'Priya Lund'), 'interview-06-wexcombe.srt': ('srt', 'Daniel Osei'),
                'Hannah Weir interview (otter).txt': ('speaker-time', 'Hannah Weir'),
                'Interview 4 Marcus Feld - Transcript.docx': ('docx', 'Marcus Feld'),
                'fenwright typed up FINAL v2.txt': ('labelled', 'Aisha Karim'),
                'Interview 7 - Transcript.txt': ('timestamped', 'Elena Novak'),
                'interview-08-sugarloft-notes.md': ('labelled', 'Rob')}
        for name, (fmt, person) in want.items():
            raw = read_sample('transcripts', name)
            t = M.parse_transcript(name, raw if name.endswith('.docx') else M.decode_bytes(raw)['text'])
            self.assertEqual(t['format'], fmt, name)
            self.assertIn(person, [s['label'] for s in t['speakers'] if s['role'] == 'participant'], name)
            self.assertIn('interviewer', [s['role'] for s in t['speakers']], name)
            self.assertEqual(sum(u['n'] for u in t['turns']), len(t['sentences']))

    def test_cues_take_voice_tags_labels_or_the_previous_speaker(self):
        vtt = ('WEBVTT\n\nNOTE skip me\n\n00:01.000 --> 00:02.000\n<v.loud Ana Sousa>Hi &amp; welcome.</v>\n\n'
               '00:02.000 --> 00:03.000\nStill Ana here.\n\n00:03.000 --> 00:04.000\nInterviewer: Thanks.\n')
        t = M.parse_transcript('a.vtt', vtt)
        self.assertEqual([(t['speakers'][int(u['speaker'][1:]) - 1]['label'], u['text']) for u in t['turns']],
                         [('Ana Sousa', 'Hi & welcome. Still Ana here.'), ('Interviewer', 'Thanks.')])
        t2 = M.parse_transcript('b.srt', '1\n00:00:01,000 --> 00:00:02,000\nHello.\n\n2\n00:00:03,000 --> 00:00:04,000\nBye.\n')
        self.assertIn('No speaker names in the captions', t2['warnings'][0]['reason'])

    def test_speaker_time_headings_skip_transcription_notices(self):
        text = ('Header\nSam started transcription\nSam Ellery  0:03\nHi?\n\nJo Fry  0:09\nHello.\n'
                'Sam Ellery  1:02:01\nBye?\nJo Fry  1:02:03\nBye.\n')
        t = M.parse_transcript('otter.txt', text)
        self.assertEqual([s['reason'] for s in t['skipped']],
                         ['Header line before the first speaker', 'Transcription started or stopped'])
        self.assertEqual(t['lastTime'], 3723)

    def test_labels_typed_several_ways_are_one_person(self):
        text = ('Interviewer: Hello?\nAISHA KARIM: Hi.\nInt: Role?\nAisha Karim: Manager.\nAisha: Yes.\n'
                'Interviewer: More?\nAisha Karim: No.\n')
        t = M.parse_transcript('typed.txt', text)
        self.assertEqual([(s['label'], s['aliases']) for s in t['speakers']],
                         [('Interviewer', ['Int']), ('Aisha Karim', ['AISHA KARIM', 'Aisha'])])
        self.assertEqual(len(t['decisions']), 2)

    def test_initials_join_the_full_name(self):
        decisions = []
        merged = M.merge_speakers([{'speaker': 'Sam Ellery'}, {'speaker': 'SE'}, {'speaker': 'Jo'}], decisions)
        self.assertEqual(merged['root']('se'), 'sam ellery')
        self.assertEqual(decisions, ['Read \u201cSE\u201d as the same person as \u201cSam Ellery\u201d.'])

    def test_a_label_used_once_and_unrelated_is_read_as_speech(self):
        t = M.parse_transcript('x.txt', 'Q: Hi?\nA: Hello.\nJB: an aside\nQ: Bye?\nA: Bye.\n')
        self.assertEqual(t['turns'][1]['text'], 'Hello. JB: an aside')

    def test_headers_capital_notes_and_noise_lines(self):
        text = ('My notes\nQ: Hi?\nPHONE RINGS LOUDLY\n[inaudible 00:01:02]\nA: Hello. [crosstalk]\n'
                '> Q: Bullet?\n- A: Yes.\n')
        t = M.parse_transcript('x.txt', text)
        self.assertEqual([s['text'] for s in t['skipped']], ['My notes', 'PHONE RINGS LOUDLY'])
        self.assertEqual(t['noise'], {'inaudible': 1, 'crosstalk': 1, 'lines': 1})
        self.assertEqual(t['turns'][0]['text'], 'Hi? [inaudible 00:01:02]')
        self.assertEqual(len(t['turns']), 4)

    def test_a_csv_transcript_keeps_javascript_speaker_order(self):
        csv = 'Speaker,Start,Text\nResearcher,0:01,"Hello, there?"\n7,0:05,"Hi,\nall."\nResearcher,,\n'
        t = M.parse_transcript('turns.csv', csv)
        self.assertEqual([s['label'] for s in t['speakers']], ['Researcher', '7'])  # in the order they first speak
        self.assertEqual(t['warnings'][0]['reason'], 'No text in this row')
        self.assertEqual(t['turns'][1]['text'], 'Hi, all.')  # line breaks inside a cell are collapsed

    def test_plain_text_is_one_unknown_speaker_with_a_warning(self):
        t = M.parse_transcript('notes.txt', 'First paragraph.\n\nSecond one.\n')
        self.assertEqual(len(t['speakers']), 1)
        self.assertEqual(t['turns'][0]['text'], 'First paragraph. Second one.')  # one speaker's turns join
        self.assertIn('No speaker labels found', t['warnings'][0]['reason'])

    def test_bytes_that_are_not_utf8_get_a_warning(self):
        t = M.parse_transcript('old.txt', b'Q: Caf\xe9?\nA: Yes.\nQ: Sure?\nA: Yes.\n')
        self.assertIn('Windows-1252', t['warnings'][-1]['reason'])
        self.assertEqual(t['turns'][0]['text'], 'Caf\u00e9?')

    def test_the_questioner_becomes_the_interviewer(self):
        t = M.parse_transcript('x.txt', 'Kim: Ready?\nRaj: Yes.\nKim: Why?\nRaj: Because.\n')
        self.assertEqual([(s['label'], s['role']) for s in t['speakers']],
                         [('Kim', 'interviewer'), ('Raj', 'participant')])

    def test_empty_files_have_no_speech(self):
        t = M.parse_transcript('blank.txt', '\r\n  \r\n')
        self.assertEqual(t['warnings'][0]['reason'], 'No speech found in this file.')
        self.assertIsNone(t['lastTime'])


class Projects(unittest.TestCase):
    def test_participant_numbers_come_from_file_names(self):
        p = project_from({'notes.txt': 'Q: a?\nA: b.\n', 'Interview 3.txt': 'Q: a?\nA: b.\n',
                          'p_12 recording.txt': 'Q: a?\nA: b.\n'})
        self.assertEqual([(t['pid'], t['file']) for t in p['transcripts']],
                         [('P01', 'notes.txt'), ('P03', 'Interview 3.txt'), ('P12', 'p_12 recording.txt')])

    def test_repeated_numbers_are_not_used(self):
        p = project_from({'interview 2.txt': 'Q: a?\nA: b.\n', 'interview 2 copy.txt': 'Q: a?\nA: b.\n'})
        self.assertEqual([t['pid'] for t in p['transcripts']], ['P01', 'P02'])

    def test_a_known_interviewer_is_the_interviewer_everywhere(self):
        p = project_from({'a.txt': 'Sam Ellery: Why?\nJo: Because.\nSam Ellery: How?\nJo: Slowly.\n',
                          'b.txt': 'Sam Ellery: Tell me more.\nRaj: Fine.\nSam Ellery: Go on.\nRaj: Done.\n'})
        roles = {s['label']: s['role'] for t in p['transcripts'] for s in t['speakers']}
        self.assertEqual(roles, {'Sam Ellery': 'interviewer', 'Jo': 'participant', 'Raj': 'participant'})

    def test_classify(self):
        self.assertEqual(M.classify('x.itw.json', ''), 'project')
        self.assertEqual(M.classify('x.md', ''), 'transcript')
        self.assertEqual(M.classify('c.csv', 'Theme,Code\nA,B'), 'codebook')
        self.assertEqual(M.classify('c.csv', 'Transcript,Code,Quote\n'), 'coding')
        self.assertEqual(M.classify('c.csv', 'Speaker,Time,Text\n'), 'transcript')
        self.assertEqual(M.classify('c.csv', 'Name,Role\n'), 'participants')
        self.assertEqual(M.classify('c.txt', 'Code,Quote\nx,y\n'), 'coding')
        self.assertEqual(M.classify('notes', 'hello'), 'transcript')
        self.assertEqual(M.classify('a.zip', ''), 'unknown')


if __name__ == '__main__':
    unittest.main()
