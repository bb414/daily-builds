"""The reading, coding and reporting rules added in the model's second round."""

import unittest

from in_their_words import model as M

from .support import project_from, sample_project


class TextAndBytes(unittest.TestCase):
    def test_squash_collapses_line_breaks_and_form_feeds(self):
        self.assertEqual(M.squash(' a\r\n b\x0c c\x0bd\t\n'), 'a b c d')

    def test_entities_in_hex_and_beyond_the_basic_plane(self):
        self.assertEqual(M.decode_entities('&#x2019;&#X201C;&#128512;&#x1F600;'), '\u2019\u201c\U0001f600\U0001f600')
        self.assertEqual(M.decode_entities('&#1114112; &#x110000; &#xZZ;'), '&#1114112; &#x110000; &#xZZ;')
        self.assertEqual(M.decode_entities('&amp;#x41;'), '&#x41;')

    def test_utf16_with_a_byte_order_mark(self):
        text = 'Q: Caf\u00e9 \U0001f600?\nA: Yes.'
        le = M.decode_bytes(b'\xff\xfe' + text.encode('utf-16-le') + b'\x00')  # an odd last byte is left out
        be = M.decode_bytes(b'\xfe\xff' + text.encode('utf-16-be'))
        self.assertEqual(le, {'text': text, 'encoding': 'utf-16'})
        self.assertEqual(be, {'text': text, 'encoding': 'utf-16'})
        t = M.parse_transcript('a.txt', b'\xff\xfe' + 'Q: Hi?\nA: Hello.\nQ: Ok?\nA: Yes.\n'.encode('utf-16-le'))
        self.assertEqual((len(t['turns']), t['warnings']), (4, []))  # only Windows-1252 gets a warning

    def test_only_plain_numbers_escape_the_formula_guard(self):
        self.assertEqual([M.csv_cell(v) for v in ('-3', '-1.5', '-3e5', '+44 1632', '-')],
                         ['-3', '-1.5', "'-3e5", "'+44 1632", "'-"])

    def test_times_with_hours_need_minutes_under_sixty(self):
        self.assertIsNone(M.parse_time('1:75:00'))
        self.assertEqual(M.parse_time('75:00'), 4500)

    def test_dates(self):
        cases = {'14th October 2026': '2026-10-14', 'October 15, 2026': '2026-10-15', 'Oct. 2nd 2026': '2026-10-02',
                 '10/25/2026': '2026-10-25', '05/06/2026': '2026-06-05', '31/02/2026': None, '2026-13-01': None,
                 '29/02/2024': '2024-02-29', '29/02/2026': None, '1.3.26': '2026-03-01'}
        for text, want in cases.items():
            self.assertEqual(M.parse_date(text), want, text)


class Readers(unittest.TestCase):
    def test_header_lines_say_who_is_who(self):
        text = ('Interviewer: Sam Ellery\nParticipant: Priya Lund\n\nSam Ellery: Why did it stall?\n'
                'Priya Lund: Nobody owned it.\nSam Ellery: And then?\nPriya Lund: It stopped.\n')
        t = M.parse_transcript('a.txt', text)
        self.assertEqual([(s['label'], s['role']) for s in t['speakers']],
                         [('Sam Ellery', 'interviewer'), ('Priya Lund', 'participant')])
        self.assertEqual([s['reason'] for s in t['skipped']], ['Says who is who; not speech'] * 2)

    def test_footers_headings_and_a_time_after_the_label(self):
        text = ('Q: (00:01:05) Who paid?\nA: Innovation money.\n## Part two\nQ: More?\nA: No.\n'
                'Meeting ended after 12 minutes\nEnd of transcript\n')
        t = M.parse_transcript('a.txt', text)
        self.assertEqual(t['turns'][0]['start'], 65)
        self.assertEqual([s['reason'] for s in t['skipped']], ['A heading, not speech',
                                                              'A note from the recording tool, not speech',
                                                              'A note from the recording tool, not speech'])
        self.assertEqual(t['turns'][-1]['text'], 'No.')

    def test_a_full_name_used_once_beside_a_role_word(self):
        t = M.parse_transcript('a.md', 'Interviewer: Hello?\nInterviewer: Ready?\nDana Whitfield: Yes, ready.\n')
        self.assertEqual([s['label'] for s in t['speakers']], ['Interviewer', 'Dana Whitfield'])

    def test_otter_footers_are_skipped(self):
        t = M.parse_transcript('o.txt', 'Kim Lowe  0:02\nHello?\nRaj Mehta  0:05\nHi.\nKim Lowe  0:09\nBye?\n'
                                        'Raj Mehta  0:12\nBye.\nThis transcript was generated automatically\n')
        self.assertEqual(t['skipped'][0]['reason'], 'A note from the recording tool, not speech')
        self.assertEqual(t['turns'][-1]['text'], 'Bye.')

    def test_caption_prefixes_count_only_when_they_look_like_names(self):
        vtt = ('WEBVTT\n\n00:01.000 --> 00:02.000\nLee Wong: The licence cost too much.\n\n'
               '00:02.000 --> 00:04.000\nand one more point: the data was a mess.\n\n'
               '00:04.000 --> 00:05.000\nlee wong: Fine.\n')
        t = M.parse_transcript('a.vtt', vtt)
        self.assertEqual([s['label'] for s in t['speakers']], ['Lee Wong'])
        self.assertEqual(t['turns'][0]['text'], 'The licence cost too much. and one more point: the data was a mess. Fine.')

    def test_cue_files_with_no_header(self):
        self.assertEqual(M.detect_format('a.txt', '00:00:01,000 --> 00:00:02,000\nHi.\n'), 'srt')
        self.assertEqual(M.detect_format('a.txt', 'Notes first\n00:00:01.000 --> 00:00:02.000\nHi.\n'), 'vtt')

    def test_bytes_are_read_as_a_zip_only_when_they_should_be(self):
        t = M.parse_transcript('odd.txt', b'PK\x03\x04 plain words that start like a zip file\n')
        self.assertEqual(t['format'], 'plain')
        self.assertRaisesRegex(ValueError, 'does not look like a zip', M.parse_transcript, 'odd', b'PK\x03\x04 not a zip')


class Projects(unittest.TestCase):
    def test_ids_are_never_reused_and_removal_tidies_up(self):
        p = project_from({'a.txt': 'Q: a?\nA: b.\n', 'b.txt': 'Q: a?\nA: b.\n'})
        p['notes']['t2|th-x'] = 'note'
        p['rejected']['t2:0:c-x'] = True
        M.remove_transcript(p, 't2')
        self.assertEqual((p['notes'], p['rejected']), ({}, {}))
        t = M.add_transcript(p, 'c.txt', 'Q: a?\nA: b.\n')
        self.assertEqual((t['id'], p['seq']), ('t3', 3))
        self.assertEqual(M.from_json(M.to_json(p))['seq'], 3)

    def test_an_interviewer_set_by_hand_is_known_elsewhere(self):
        p = project_from({'a.txt': 'Kim: Tell me.\nRaj: Fine.\nKim: Go on.\nRaj: Done.\n',
                          'b.txt': 'Kim: Hello.\nAna: Hi.\nKim: Fine.\nAna: Sure.\n'})
        self.assertEqual([s['role'] for t in p['transcripts'] for s in t['speakers']], ['participant'] * 4)
        a = p['transcripts'][0]
        M.set_speaker_role(p, a['id'], a['speakers'][0]['id'], 'interviewer')
        M.apply_known_interviewers(p)
        self.assertEqual([(s['label'], s['role']) for s in p['transcripts'][1]['speakers']],
                         [('Kim', 'interviewer'), ('Ana', 'participant')])

    def test_the_unknown_speaker_placeholder_is_not_a_name(self):
        p = project_from({'notes.txt': 'Just some notes.\n'})
        self.assertIsNone(M.resolve_ref(p, 'Unknown'))


class Codebooks(unittest.TestCase):
    def names(self, text):
        cb = M.parse_codebook(text)['codebook']
        return [(M.theme_by_id({'codebook': cb}, c['theme'])['name'], c['name']) for c in cb['codes']]

    def test_pasted_lists_in_their_usual_forms(self):
        text = ('\n\nCodes\n## Barriers\n1. Cost\n2) Time pressure\nEnablers\n  - Leadership\n+ Training, support\n'
                'People:\nTrust\nPeople > Fear of job loss\n')
        self.assertEqual(self.names(text), [('Barriers', 'Cost'), ('Barriers', 'Time pressure'), ('Enablers', 'Leadership'),
                                            ('Enablers', 'Training, support'), ('People', 'Trust'),
                                            ('People', 'Fear of job loss')])

    def test_a_list_with_commas_is_not_a_csv_without_a_header_word(self):
        self.assertEqual(self.names('Cost, time and money\nTrust\n'),
                         [('Ungrouped', 'Cost, time and money'), ('Ungrouped', 'Trust')])
        self.assertEqual(self.names('Theme,Code\nMoney,Cost\n'), [('Money', 'Cost')])


class Coding(unittest.TestCase):
    def setUp(self):
        self.p = project_from({'interview 1.txt': ('Q: Why?\nA: The budget had gone. Nobody owned it. '
                                                   + ' '.join(['filler'] * 70) + ' The end came.\n')},
                              'Theme,Code\nMoney,Cost\nMoney,Time pressure\nPeople,Leadership\n'
                              'People,"Training, support and coaching"\n')

    def test_commas_split_codes_only_when_every_piece_is_a_code(self):
        self.assertEqual(M.split_codes(self.p, 'Cost, Time pressure'), ['Cost', 'Time pressure'])
        self.assertEqual(M.split_codes(self.p, 'Training, support and coaching'), ['Training, support and coaching'])
        self.assertEqual(M.split_codes(self.p, 'Cost; Leadership|Trust\nTime pressure'),
                         ['Cost', 'Leadership', 'Trust', 'Time pressure'])
        self.assertEqual(M.split_codes(None, 'Cost, Time pressure'), ['Cost, Time pressure'])
        self.assertEqual(M.split_codes(self.p, '  '), [])

    def test_a_long_gap_at_an_ellipsis_is_not_word_for_word(self):
        tid = self.p['transcripts'][0]['id']
        self.assertEqual(M.locate_quote(self.p, 'The budget had gone ... Nobody owned it', tid)['status'], 'exact')
        self.assertNotEqual(M.locate_quote(self.p, 'The budget had gone ... The end came', tid)['status'], 'exact')

    def test_memos_from_joined_excerpts(self):
        tid = self.p['transcripts'][0]['id']
        for memo in ('first', 'second', 'first'):
            M.add_coding(self.p, tid, 1, 2, 'c-cost', 'me', memo)
        self.assertEqual(self.p['segments'][0]['memo'], 'first / second')

    def test_a_table_of_codes_without_quotes_is_coding_not_a_codebook(self):
        self.assertEqual(M.classify('c.csv', 'Transcript,Code\nP1,Cost\n'), 'coding')
        self.assertEqual(M.classify('c.csv', 'Theme,Code,Definition\nA,B,C\n'), 'codebook')
        p = M.build_from_files([{'name': 'a.txt', 'data': 'Q: Hi?\nA: Hello.\n'},
                                {'name': 'c.csv', 'data': 'Transcript,Code\nP1,Cost\n'}], 'S')
        self.assertIn('Needs a column of quotes', p['log'][1]['warnings'][0]['reason'])


class Checks(unittest.TestCase):
    def test_curly_apostrophes_still_count_as_leading(self):
        p = project_from({'a.txt': 'Interviewer: Don\u2019t you think it failed?\nJo: Maybe.\n'
                                   'Interviewer: Wouldn\u2019t you say so?\nJo: No.\n'})
        c = M.interview_checks(p, p['transcripts'][0])
        self.assertEqual(len(c['leading']), 2)
        self.assertEqual(c['leading'][0]['text'], "Don't you think it failed?")


class SecondCoder(unittest.TestCase):
    def test_the_comparison_before_discussion_is_kept(self):
        p = sample_project()
        before = p['second']['before']
        self.assertEqual((before['pooled'], before['units'], len(before['disagreements'])), (0.5373, 138, 39))
        d = M.disagreements(p)[0]
        M.resolve_disagreement(p, d, 'add' if d['kind'] == 'theirs' else 'drop')
        self.assertEqual(p['second']['before']['pooled'], 0.5373)  # settling does not change the record
        self.assertEqual(M.progress(p)['openDisagreements'], 38)
        self.assertIn('Of 39 disagreements, 1 has been discussed and settled and 38 are still open.',
                      M.methods_paragraph(p))
        self.assertIn('before any discussion, agreement at sentence level gave a pooled Cohen\u2019s kappa of 0.54',
                      M.methods_paragraph(p))
        M.compare_second(p)  # a fresh record drops decisions about disagreements that are gone
        self.assertEqual(p['second']['resolved'], {})

    def test_weak_matches_are_marked(self):
        p = sample_project()
        weak = [n['name'] for n in p['second']['codeNames'] if n['weak']]
        self.assertIn('Lack of ownership post-pilot', weak)

    def test_methods_wording_for_one_interview_without_names_hidden(self):
        p = project_from({'interview 1.txt': 'Q: Hi?\nA: Hello.\n'})
        p['settings']['anonymise'] = False
        text = M.methods_paragraph(p)
        self.assertTrue(text.startswith('1 interview transcript was analysed. Transcripts were coded sentence by sentence '
                                        'against a codebook of 0 codes grouped into 0 themes.'))
        p = project_from({'interview 1.vtt': 'WEBVTT\n\n00:01.000 --> 00:20.000\n<v Kim>Hello?</v>\n'})
        self.assertIn('(median length 1 minute, 1 words)', M.methods_paragraph(p))


class ThirdRound(unittest.TestCase):
    """Footers, caption names, header lines, interviewer weights, codebook
    tables, speaker pseudonyms and the before-discussion agreement table."""

    def test_transcribed_by_is_a_footer(self):
        t = M.parse_transcript('a.txt', 'Q: Hi?\nA: Hello.\nTranscribed by Otter\nQ: Bye?\nA: Bye.\nTranscribedby nobody\n')
        self.assertEqual([s['text'] for s in t['skipped']], ['Transcribed by Otter'])
        self.assertEqual(t['turns'][-1]['text'], 'Bye. Transcribedby nobody')

    def test_caption_prefixes_used_twice_are_names(self):
        vtt = ('WEBVTT\n\n00:01.000 --> 00:02.000\nlee: The licence cost too much.\n\n00:02.000 --> 00:04.000\n'
               'and one more point: the data was a mess.\n\n00:04.000 --> 00:05.000\nkim: Why?\n\n'
               '00:05.000 --> 00:06.000\nlee: Fine.\n')
        t = M.parse_transcript('a.vtt', vtt)
        self.assertEqual([s['label'] for s in t['speakers']], ['lee'])
        self.assertEqual(t['turns'][0]['text'], 'The licence cost too much. and one more point: the data was a mess. '
                                                'kim: Why? Fine.')

    def test_header_lines_only_before_the_first_speaker(self):
        text = ('Interviewer: Sam Ellery (researcher)\nParticipant: Priya Lund, head of operations\nSam Ellery: Why?\n'
                'Priya Lund: Because.\nInterviewer: Tom Reed\nSam Ellery: Ok?\nPriya Lund: Yes.\n')
        t = M.parse_transcript('a.txt', text)
        self.assertEqual([(s['label'], s['role']) for s in t['speakers']],
                         [('Sam Ellery', 'interviewer'), ('Priya Lund', 'participant'), ('Interviewer', 'interviewer')])
        self.assertEqual(len(t['skipped']), 2)
        self.assertEqual([u['text'] for u in t['turns']], ['Why?', 'Because.', 'Tom Reed', 'Ok?', 'Yes.'])

    def test_the_interviewer_who_interviews_most_often_wins(self):
        p = project_from({'a.txt': 'Kim: Why?\nRaj: Fine.\nKim: How?\nRaj: Done.\n',
                          'b.txt': 'Kim: Why?\nAna: Fine.\nKim: How?\nAna: Done.\n',
                          'c.txt': 'Raj: Why?\nKim: Hello?\nRaj: How?\nKim: Well?\n'})
        self.assertEqual([[(s['label'], s['role']) for s in t['speakers']] for t in p['transcripts']],
                         [[('Kim', 'interviewer'), ('Raj', 'participant')], [('Kim', 'interviewer'), ('Ana', 'participant')],
                          [('Raj', 'participant'), ('Kim', 'interviewer')]])

    def test_codebook_tables_are_recognised_by_more_header_words(self):
        names = lambda text: [c['name'] for c in M.parse_codebook(text)['codebook']['codes']]
        self.assertEqual(names('Themes,Codes\nA,B\n'), ['B'])
        self.assertEqual(names('Cost, time and money\nTrust\n'), ['Cost, time and money', 'Trust'])
        r = M.parse_codebook('Money,Cost\nPeople,Trust\n')  # every line has a comma, so it is a table
        self.assertIn('No column that looks like code names', r['warnings'][0]['reason'])

    def test_speaker_pseudonyms_and_lower_case_labels(self):
        p = project_from({'a.txt': 'Q: Hi?\nJo Fry: Hello.\nlee wong: Hi.\nQ: Ok?\nJo Fry: Yes.\nlee wong: Fine.\n'})
        self.assertEqual([(r['text'], r['replacement']) for r in p['redactions']],
                         [('Jo Fry', 'P01-1'), ('Jo', 'P01-1'), ('Fry', 'P01-1'), ('lee wong', 'P01-2'), ('Lee', 'P01-2'),
                          ('Wong', 'P01-2')])
        # As in the model: the title-cased copy "Lee Wong" shares a key with "lee wong", so it is not added, and the
        # whole name is then matched in any case but left as it is, which also keeps its parts from being replaced.
        self.assertEqual(M.redact(p, 'Lee Wong and lee wong'), 'Lee Wong and P01-2')
        self.assertEqual(M.redact(p, 'Lee said hello'), 'P01-2 said hello')

    def test_second_coders_comma_lists_of_your_codes_split(self):
        p = project_from({'interview 1.txt': 'Q: Why?\nA: The budget had gone. Nobody owned it.\n'},
                         'Theme,Code\nMoney,Cost\nMoney,Time pressure\n')
        M.import_second_coder(p, 'Transcript,Code,Quote\nP1,"Cost, Time pressure",The budget had gone.\n')
        self.assertEqual(p['second']['codeMap'], {'Cost': 'c-cost', 'Time pressure': 'c-time-pressure'})

    def test_the_agreement_table_is_the_one_before_discussion(self):
        p = sample_project()
        for d in M.disagreements(p)[:10]:
            M.resolve_disagreement(p, d, 'add' if d['kind'] == 'theirs' else 'drop')
        rows = M.parse_csv(M.agreement_csv(p))
        self.assertEqual(rows[-1][:3], ['All codes (pooled before discussion)', '', '0.54'])
        self.assertNotEqual(M.agreement(p)['pooled'], 0.5373)
        p['second']['before']['transcripts'] = []  # an empty record is worked out again
        self.assertEqual(len(M.disagreements(p)), len(M.agreement(p)['disagreements']))

    def test_removing_a_transcript_updates_the_comparison(self):
        p = sample_project()
        M.remove_transcript(p, p['transcripts'][0]['id'])
        self.assertEqual(p['second']['before']['transcripts'], [t['id'] for t in p['transcripts']])
        self.assertLess(p['second']['before']['units'], 138)


if __name__ == '__main__':
    unittest.main()
