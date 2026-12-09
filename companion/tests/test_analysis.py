"""Counting and judging: kappa, saturation, interview checks, anonymising, write-up."""

import unittest

from in_their_words import model as M

from .support import project_from, sample_project


class Kappa(unittest.TestCase):
    def test_kappa_against_a_hand_calculation(self):
        # 50 sentences: both coded 20, only me 5, only them 10, neither 15.
        # po = 35/50 = 0.7; pe = (25 x 30 + 25 x 20) / 50^2 = 0.5; kappa = (0.7 - 0.5) / 0.5 = 0.4.
        self.assertEqual(M.kappa_from(20, 5, 10, 15), {'kappa': 0.4, 'po': 0.7})
        # The sample's first code: po = 131/139, pe = (10 x 6 + 129 x 133) / 139^2, kappa 0.4715.
        self.assertEqual(M.kappa_from(4, 6, 2, 127)['kappa'], 0.4715)

    def test_no_kappa_when_chance_agreement_is_total(self):
        self.assertEqual(M.kappa_from(0, 0, 0, 30), {'kappa': None, 'po': 1})
        self.assertEqual(M.kappa_from(0, 0, 0, 0), {'kappa': None, 'po': None})

    def test_landis_and_koch_bands(self):
        got = [M.kappa_label(k) for k in (None, -0.1, 0.0, 0.2, 0.21, 0.4, 0.6, 0.8, 0.81)]
        self.assertEqual(got, ['not enough to judge', 'worse than chance', 'slight', 'slight', 'fair', 'fair', 'moderate',
                               'substantial', 'almost perfect'])

    def test_agreement_on_the_sample_matches_the_app(self):
        ag = M.agreement(sample_project())
        self.assertEqual((ag['units'], ag['pooled'], ag['pooledAgreement'], ag['pooledLabel']),
                         (138, 0.5373, 0.9725, 'moderate'))
        self.assertEqual(ag['open'], len(ag['disagreements']))
        first = ag['codes'][0]
        self.assertEqual((first['both'], first['onlyMine'], first['onlyTheirs'], first['neither']), (4, 6, 2, 126))

    def test_settling_a_disagreement(self):
        p = sample_project()
        d = next(x for x in M.agreement(p)['disagreements'] if x['kind'] == 'theirs')
        before = M.agreement(p)['open']
        M.resolve_disagreement(p, d, 'add')
        self.assertEqual(p['second']['resolved'][d['key']], 'add')
        self.assertEqual(M.agreement(p)['open'], before - 1)  # their coding is now yours too, so the run is gone


class Saturation(unittest.TestCase):
    def make(self, codes_per_case):
        p = project_from({'interview %d.txt' % (i + 1): 'Q: Why?\nA: One. Two. Three. Four.\n'
                          for i in range(len(codes_per_case))})
        for i, codes in enumerate(codes_per_case):
            for c in codes:
                if not M.code_by_id(p, 'c-' + c):
                    M.add_code(p, c)
                M.add_coding(p, p['transcripts'][i]['id'], 1, 1, 'c-' + c)
        return p

    def test_guest_namey_and_chen_base_run_and_threshold(self):
        # Base of 4 finds 10 codes; run 5-6 adds 1 (10%), run 6-7 adds 0 (0%): reached after interview 5.
        p = self.make([list('abcd'), list('efg'), ['h'], ['i', 'j'], ['k'], ['a'], ['b'], ['c']])
        sat = M.saturation(p)
        self.assertEqual(sat['baseCodes'], 10)
        self.assertEqual([(r['from'], r['to'], r['fresh'], r['ratio']) for r in sat['runs']],
                         [(5, 6, 1, 0.1), (6, 7, 0, 0.0), (7, 8, 0, 0.0)])
        self.assertEqual((sat['reachedBy'], sat['enough'], sat['by']), (5, True, 'participant number'))
        self.assertEqual([x['cumulative'] for x in sat['per']], [4, 7, 8, 10, 11, 11, 11, 11])

    def test_not_enough_interviews(self):
        sat = M.saturation(self.make([['a'], ['b'], ['c']]))
        self.assertFalse(sat['enough'])
        self.assertIsNone(sat['reachedBy'])
        self.assertEqual(M.saturation(self.make([['a'], ['b'], ['c']]), {'base': 2, 'run': 1})['enough'], True)

    def test_interview_dates_set_the_order(self):
        p = sample_project()
        self.assertEqual(M.case_order(p)['by'], 'interview date')
        self.assertEqual(M.saturation(p)['reachedBy'], 4)


class InterviewChecks(unittest.TestCase):
    def test_leading_double_closed_and_long_questions(self):
        long_q = 'So ' + ' '.join(['really'] * 62) + ' what happened?'
        text = ('Interviewer: Don\'t you think it failed?\nJo: Maybe.\n'
                'Interviewer: How did it go, and what did the board say about it in the end?\nJo: Badly.\n'
                'Interviewer: Could you tell me more?\nJo: Yes.\nInterviewer: Was it costly, right?\nJo: Yes.\n'
                'Interviewer: ' + long_q + '\nJo: Nothing. [inaudible] Then more.\n')
        p = project_from({'a.txt': text})
        c = M.interview_checks(p, p['transcripts'][0])
        self.assertEqual(c['questions'], 5)
        self.assertEqual([x['reason'] for x in c['leading']],
                         ['Starts with a negative question that expects the answer yes', 'Ends by asking for agreement'])
        self.assertEqual(len(c['doubles']), 1)
        self.assertEqual(c['closed'], 2)  # "Don't you..." and "Was it..."; "Could you tell me" is open
        self.assertEqual(c['longTurns'], [{'turn': 8, 'words': 65}])
        self.assertEqual(c['inaudible'], 1)
        self.assertTrue(c['flags'][0].startswith('The interviewer speaks 9'))
        self.assertIn('1 inaudible passage to check against the recording.', c['flags'])


class Anonymising(unittest.TestCase):
    def setUp(self):
        self.p = project_from({'interview 1.txt': (
            'Sam Ellery: Thanks, Jo. Where do you work?\n'
            'Jo Fry: I work at Harlow Logistics, with my manager, Priyanka. Email jo@harlow.example or call 01632 960 123.\n'
            'Sam Ellery: And the office?\nJo Fry: SW1A 1AA, near www.harlow.example/about. I joined Brook & Vale too.\n')})

    def test_identifiers_found(self):
        got = {(r['text'], r['kind'], r['replacement']) for r in self.p['redactions']}
        for want in [('Jo Fry', 'speaker', 'P01'), ('Sam Ellery', 'speaker', 'Interviewer'), ('Ellery', 'speaker', 'Interviewer'),
                     ('Harlow Logistics', 'organisation', '[organisation]'), ('Priyanka', 'name', '[colleague]'),
                     ('jo@harlow.example', 'email', '[email]'), ('01632 960 123', 'phone', '[phone]'),
                     ('SW1A 1AA', 'postcode', '[postcode]'), ('www.harlow.example/about', 'link', '[link]'),
                     ('Brook & Vale', 'organisation', '[organisation]')]:
            self.assertIn(want, got)
        texts = [r['text'] for r in self.p['redactions']]
        self.assertIn('Fry', texts)
        self.assertIn('Jo', texts)  # two-letter names count; nothing shorter does
        self.assertTrue(all(r['reviewed'] is False for r in self.p['redactions']))

    def test_cue_words_may_start_a_sentence(self):
        p = project_from({'a.txt': 'Q: Where?\nA: At Harlow Logistics. I joined Vale Logistics later.\n'})
        orgs = [r['text'] for r in p['redactions'] if r['kind'] == 'organisation']
        self.assertEqual(orgs, ['Harlow Logistics', 'Vale Logistics'])

    def test_name_parts_with_apostrophes_and_capitals_inside(self):
        p = project_from({'a.txt': "Q: Hi?\nAna O'Brien-McDonald: Hello.\nQ: Ok?\nAna O'Brien-McDonald: Fine.\n"})
        self.assertIn("O'Brien-McDonald", [r['text'] for r in p['redactions']])

    def test_names_match_as_written_but_addresses_in_any_case(self):
        p = project_from({'a.txt': 'Q: Hi?\nWill Hart: Hello. Mail WILL@HART.EXAMPLE.\nQ: Ok?\nWill Hart: I will.\n'})
        self.assertEqual(M.redact(p, 'Will said I will. WILL agreed. Write to will@hart.example.'),
                         'P01 said I will. P01 agreed. Write to [email].')

    def test_redact_replaces_whole_words_longest_first(self):
        out = M.redact(self.p, 'Jo Fry told FRY and Fryer that Harlow Logistics called 01632 960 123.')
        self.assertEqual(out, 'P01 told P01 and Fryer that [organisation] called [phone].')
        self.assertEqual(M.redact(self.p, 'fry and harlow logistics'), 'fry and harlow logistics')

    def test_switching_one_off_and_adding_your_own(self):
        next(r for r in self.p['redactions'] if r['text'] == 'Priyanka')['on'] = False
        M.add_redaction(self.p, 'the north office', '[place]')
        self.assertEqual(M.redact(self.p, 'Priyanka runs The North Office, the north office and THE NORTH OFFICE.'),
                         'Priyanka runs [place], [place] and [place].')  # your own additions ignore case

    def test_anonymised_transcript_text(self):
        t = self.p['transcripts'][0]
        text = M.transcript_text(self.p, t, True)
        self.assertTrue(text.startswith('P01 transcript\r\nSource file: (withheld)\r\n\r\nInterviewer: Thanks, P01.'))
        self.assertNotIn('Priyanka', text)
        self.assertIn('Jo Fry transcript', M.transcript_text(self.p, t, False))
        self.assertEqual(M.speaker_name(self.p, t, 's2', True), 'P01')

    def test_one_letter_labels_are_not_identifiers(self):
        p = project_from({'x.txt': 'I: Why?\nR: Because I said so.\nI: Sure?\nR: Yes.\n'})
        self.assertEqual(p['redactions'], [])
        self.assertEqual(M.redact(p, 'I agree'), 'I agree')


class Matrix(unittest.TestCase):
    def test_counts_cells_and_groups(self):
        p = sample_project()
        cs, ts = M.code_stats(p), M.theme_stats(p)
        self.assertEqual(sum(v['segments'] for v in cs.values()), len(p['segments']))
        self.assertEqual(sum(v['segments'] for v in ts.values()), len(p['segments']))
        m = M.matrix(p, 'theme')
        self.assertEqual(len(m['rows']), 8)
        self.assertEqual(sum(len(v) for v in m['cells'].values()), len(p['segments']))
        g = M.group_compare(p, 'Pilot outcome')
        self.assertEqual([x['name'] for x in g['groups']], ['Partly scaled', 'Scaled', 'Stalled'])
        self.assertEqual(g['rows'], sorted(g['rows'], key=lambda r: -r['diff']))

    def test_cooccurrence_in_turns(self):
        p = project_from({'a.txt': 'Q: Hi?\nA: One. Two. Three.\nQ: More?\nA: Four.\n'})
        a, b, c = (M.add_code(p, n)['id'] for n in ('Alpha', 'Beta', 'Gamma'))
        tid = p['transcripts'][0]['id']
        M.add_coding(p, tid, 1, 1, a)
        M.add_coding(p, tid, 2, 2, b)
        M.add_coding(p, tid, 5, 5, a)
        M.add_coding(p, tid, 5, 5, c)
        got = [(x['a'], x['b'], x['turns'], x['jaccard']) for x in M.cooccurrence(p)]
        self.assertEqual(got, [(a, b, 1, 0.5), (a, c, 1, 0.5)])

    def test_participant_details_match_by_name_number_or_file(self):
        p = project_from({'interview 1.txt': 'Q: Hi?\nA: Hi.\n', 'notes from ana.txt': 'Q: Hi?\nAna Sousa: Hello.\nQ: Ok?\n'
                          'Ana Sousa: Ok.\n'})
        r = M.parse_attributes(p, 'Participant,Sector,Interview date\nP1,Health,3/3/2026\nAna,Retail,2026-03-01\n'
                                  'Nobody,None,\n')
        self.assertEqual(r['matched'], 2)
        self.assertEqual(r['warnings'][0]['text'], 'Nobody')
        self.assertEqual(p['attributes']['names'], ['Sector', 'Interview date'])
        self.assertEqual([M.transcript_by_id(p, t)['pid'] for t in M.case_order(p)['order']], ['P02', 'P01'])


class WritingUp(unittest.TestCase):
    def test_findings_order_and_quotes(self):
        p = sample_project()
        f = M.findings(p)
        self.assertEqual([t['cases'] for t in f], sorted((t['cases'] for t in f), reverse=True))
        self.assertTrue(all(1 <= len(t['quotes']) <= 3 for t in f))
        self.assertEqual(f[0]['prevalence'], 'Raised by 7 of 8 participants')
        whos = [q['who'] for q in f[0]['quotes']]
        self.assertEqual(len(whos), len(set(whos)))  # one quote per participant

    def test_starred_excerpts_are_chosen_first(self):
        p = sample_project()
        seg = next(i for i, s in enumerate(p['segments']) if M.code_by_id(p, s['code'])['theme'] == 'th-risk-and-sign-off')
        p['segments'][seg]['star'] = True
        self.assertEqual(M.pick_quotes(p, 'th-risk-and-sign-off', 3), [seg])

    def test_attribution_can_add_a_participant_detail(self):
        p = sample_project()
        p['settings']['attribution'] = 'Sector'
        self.assertEqual(M.attribution(p, p['transcripts'][0]), 'P01, Insurance')

    def test_methods_paragraph(self):
        text = M.methods_paragraph(sample_project())
        self.assertTrue(text.startswith('8 interview transcripts were analysed (median length 3 minutes, 327 words).'))
        self.assertIn('pooled Cohen\u2019s kappa of 0.54 across codes (moderate on the Landis and Koch scale)', text)
        self.assertIn('new codes fell to 5% or less of the base after interview 4', text)
        self.assertEqual(M.methods_paragraph(M.new_project('Empty')), '')

    def test_progress(self):
        prog = M.progress(sample_project())
        self.assertEqual((prog['transcripts'], prog['participantSentences'], prog['codedSentences'], prog['segments']),
                         (8, 138, 73, 49))
        self.assertEqual(prog['openDisagreements'], 39)
        self.assertTrue(prog['secondCoder'])


class NamesLikeObjectProperties(unittest.TestCase):
    """Names such as constructor and toString are ordinary names to the model
    now, except in the two places it still uses a plain object."""

    def test_a_speaker_called_constructor_is_read(self):
        p = M.build_from_files([{'name': 'b.csv', 'data': 'Speaker,Text\nconstructor,Hi.\nInterviewer,Why?\n'}], 'S')
        self.assertEqual([s['label'] for s in p['transcripts'][0]['speakers']], ['constructor', 'Interviewer'])

    def test_codes_and_details_named_like_object_methods(self):
        r = M.parse_codebook('Theme,Code\nPeople,Constructor\nPeople,Client\n')
        self.assertEqual([c['name'] for c in r['codebook']['codes']], ['Constructor', 'Client'])
        p = project_from({'interview 1.txt': 'Q: Why?\nA: Because it stalled. Nobody owned it.\n'})
        M.import_second_coder(p, 'Transcript,Code,Quote\nP1,toString,Because it stalled.\n')
        self.assertEqual(p['second']['codeMap'], {'toString': None})
        self.assertEqual(M.second_segments(p), [])
        M.parse_attributes(p, 'Participant,Role\nP1,toString\n')
        self.assertEqual(M.group_compare(p, 'Role')['groups'], [{'name': 'toString', 'cases': 1}])

    def test_the_lookups_that_still_find_inherited_names(self):
        # mergeRedactions keys entries by kind and text now, so "Constructor" is an ordinary name part.
        p = project_from({'a.txt': 'Q: Why?\nBob Constructor: Because.\nQ: Ok?\nBob Constructor: Yes.\n'})
        self.assertEqual([r['text'] for r in p['redactions']], ['Bob Constructor', 'Bob', 'Constructor'])
        # transcriptsZip: a file called "constructor" is renamed as if the name were taken.
        names = [n for n, _ in M.transcript_files(project_from({'constructor.txt': 'Q: a?\nA: b.\n'}), False)]
        self.assertEqual(names, ['constructor-2.txt'])


if __name__ == '__main__':
    unittest.main()
