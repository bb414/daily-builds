"""The interview guide: reading guides, matching questions to the
interviewer's turns, hand-set matches, coverage, answers side by side and
the guide command. Expected values were checked against the browser app's
model."""

import contextlib
import io
import json
import os
import shutil
import tempfile
import unittest

from in_their_words import cli
from in_their_words import model as M
from in_their_words import report as R

from .support import SAMPLE, read_sample, sample_project

BULLET = '\u2022'

TRANSCRIPT = ('Interviewer: Thanks for coming. Tell me about your role.\nPat: I run the depot.\nPat: Mostly nights.\n'
              'Interviewer: What went wrong with the pilot?\nPat: Nobody owned it after the trial.\n'
              'Interviewer: And then?\nPat: It stopped.\n'
              'Interviewer: How did staff respond to the tool?\nPat: They checked everything twice.\n'
              'Interviewer: Is there anything else?\nPat: No.\n')
GUIDE = ('1. Tell me about your role.\n2. What went wrong with the pilot?\n3. How did staff respond to the tool?\n'
         '4. Who paid for it?\n5. Is there anything else?\n')


def texts(r):
    return [q['text'] for q in r['guide']]


def small(*hand):
    """One interview against a five-question guide, with matches set by hand."""
    p = M.new_project('T')
    t = M.add_transcript(p, 'interview 1.txt', TRANSCRIPT)
    p['guide'] = M.parse_guide(GUIDE)['guide']
    for qid, turn in hand:
        M.set_guide_match(p, t['id'], qid, turn)
    return p, t


def brief(matches):
    return {k: (m['turn'], m.get('set', False), m['answer'], m['from'], m['to']) for k, m in matches.items()}


class ParseGuide(unittest.TestCase):
    def test_the_sample_guide(self):
        r = M.parse_guide(read_sample('interview-guide.txt').decode('utf-8'))
        self.assertEqual(len(r['guide']), 9)
        self.assertEqual(r['guide'][3], {'id': 'q4', 'n': 4, 'topic': '',
                                         'text': 'What happened when it came to rolling it out more widely?'})
        self.assertEqual([(w['line'], w['reason']) for w in r['warnings']], [(1, 'Read as a heading, not a question')])

    def test_numbered_with_a_byte_order_mark_and_windows_line_ends(self):
        self.assertEqual(texts(M.parse_guide('\ufeff1. One\r\n2. Two\r\n\r\n')), ['One', 'Two'])

    def test_bulleted(self):
        r = M.parse_guide('- What did you try?\n* Why did it stall\n' + BULLET + ' How did staff respond?\n+ Who paid for it?\n')
        self.assertEqual(texts(r), ['What did you try?', 'Why did it stall', 'How did staff respond?', 'Who paid for it?'])
        self.assertEqual(r['warnings'], [])

    def test_q_labelled(self):
        r = M.parse_guide('Q1: Tell me about your role\nQ2. What was the pilot\nQ: Anything else?\nq3) lower case\n'
                          'Question 4: what next?\n')
        self.assertEqual(texts(r), ['Tell me about your role', 'What was the pilot', 'Anything else?', 'lower case',
                                    'what next?'])

    def test_prompts_probes_and_indented_follow_ups_are_left_out(self):
        r = M.parse_guide('  Indented first line?\nSection A\n1. First question\n   Prompt: a prompt\n  probe: more\n'
                          '\tTabbed follow up?\nProbes: none\nFollow-up: one\nfollow up: two\nfollowups: three\n'
                          '2) Second question\nNot a question\nIs this one?  \n10. Tenth\n')
        self.assertEqual(texts(r), ['Indented first line?', 'First question', 'Second question', 'Is this one?', 'Tenth'])
        self.assertEqual([q['n'] for q in r['guide']], [1, 2, 3, 4, 5])
        self.assertEqual([(w['line'], w['text']) for w in r['warnings']], [(2, 'Section A'), (12, 'Not a question')])

    def test_a_table_with_a_question_column(self):
        r = M.parse_guide('Topic,Question\r\nOpening,"Tell me, briefly, about your role"\r\nOpening,\r\n,What next?\r\n')
        self.assertEqual([(q['text'], q['topic']) for q in r['guide']],
                         [('Tell me, briefly, about your role', 'Opening'), ('What next?', '')])
        self.assertEqual([(w['line'], w['text'], w['reason']) for w in r['warnings']],
                         [(3, 'Opening, ', 'No question in this row')])
        self.assertEqual([(q['text'], q['topic']) for q in M.parse_guide('Section\tGuide question\tNotes\nA\tWhy?\tx\n')['guide']],
                         [('Why?', 'A')])
        self.assertEqual(texts(M.parse_guide('Wording;Theme\nHow did it go?;Pilot\n')), ['How did it go?'])

    def test_a_table_without_a_question_column_is_read_as_lines(self):
        r = M.parse_guide('Section,Notes\nWhat went wrong?\n')
        self.assertEqual(texts(r), ['What went wrong?'])
        self.assertEqual(r['warnings'][0]['line'], 1)

    def test_nothing(self):
        self.assertEqual(M.parse_guide(''), {'guide': [], 'warnings': []})
        self.assertEqual(M.parse_guide('\n\n  \n'), {'guide': [], 'warnings': []})


class Matching(unittest.TestCase):
    def test_score(self):
        self.assertEqual(M.guide_score('What went wrong with the pilot?', 'Thanks for joining. What went wrong?'), 0.6381)
        self.assertEqual(M.guide_score('Who paid for it, and for how long?', 'Who paid for it?'), 0.55)
        self.assertEqual(M.guide_score('How did staff respond to the tool?', 'How did staff respond to the tool?'), 1)
        self.assertEqual(M.guide_score('How did staff respond?', 'Lovely weather.'), 0)
        self.assertEqual(M.guide_score('', 'Anything'), 0)

    def test_each_question_is_matched_to_one_interviewer_turn(self):
        p, t = small()
        self.assertEqual(brief(M.match_guide(p, t)), {'q1': (0, False, [1], 2, 3), 'q2': (2, False, [3, 5], 5, 7),
                                                      'q3': (6, False, [7], 9, 9), 'q5': (8, False, [9], 11, 11)})
        self.assertEqual(M.match_guide(p, t)['q1']['score'], 0.94)

    def test_a_turn_set_by_hand(self):
        p, t = small(('q4', 6))
        self.assertEqual(brief(M.match_guide(p, t)), {'q4': (6, True, [7], 9, 9), 'q2': (2, False, [3, 5], 5, 7),
                                                      'q5': (8, False, [9], 11, 11), 'q1': (0, False, [1], 2, 3)})
        self.assertEqual(p['guideMap'], {t['id']: {'q4': 6}})

    def test_not_asked_set_by_hand(self):
        p, t = small(('q2', -1))
        m = M.match_guide(p, t)
        self.assertNotIn('q2', m)
        self.assertEqual(m['q1']['answer'], [1, 3, 5])  # the answer runs on to the next guide question
        self.assertEqual(M.guide_coverage(p)['cases'][0]['missing'], ['q2', 'q4'])

    def test_anything_but_an_interviewer_turn_or_minus_one_is_matched_afresh(self):
        auto = {'q2': (2, False, [3, 5], 5, 7), 'q3': (6, False, [7], 9, 9), 'q5': (8, False, [9], 11, 11),
                'q1': (0, False, [1], 2, 3)}
        # A turn that no longer exists, participants' turns, a fraction and a true value.
        for hand in ((('q5', 99),), (('q3', 3), ('q2', 7)), (('q2', 2.5),), (('q1', True),)):
            p, t = small(*hand)
            p['guideMap'][t['id']] = dict(hand)
            self.assertEqual(brief(M.match_guide(p, t)), auto, hand)
        p, t = small()
        p['guideMap'] = {t['id']: {'q2': '-1'}}  # a text "-1" still means not asked, as in the app
        self.assertEqual(M.guide_coverage(p)['cases'][0]['missing'], ['q2', 'q4'])

    def test_matches_set_by_hand_can_put_questions_out_of_order(self):
        p, t = small(('q3', 2), ('q2', 6))
        self.assertEqual(brief(M.match_guide(p, t)), {'q2': (6, True, [7], 9, 9), 'q3': (2, True, [3, 5], 5, 7),
                                                      'q5': (8, False, [9], 11, 11), 'q1': (0, False, [1], 2, 3)})
        case = M.guide_coverage(p)['cases'][0]
        self.assertEqual((case['asked'], case['missing'], case['outOfOrder']), (4, ['q4'], 1))

    def test_clearing_a_match(self):
        p, t = small(('q1', 0.0))
        self.assertEqual(M.match_guide(p, t)['q1']['set'], True)
        M.set_guide_match(p, t['id'], 'q1', None)
        M.set_guide_match(p, t['id'], 'q2', '')
        self.assertEqual(p['guideMap'], {t['id']: {}})
        self.assertNotIn('set', M.match_guide(p, t)['q1'])

    def test_answers_and_the_csv(self):
        p, t = small()
        a = M.answers_to(p, 'q2', False)
        self.assertEqual(a, [{'tid': t['id'], 'asked': True, 'question': 'What went wrong with the pilot?',
                              'answer': 'Nobody owned it after the trial. It stopped.', 'words': 8, 'codes': [],
                              'score': 1, 'from': 5, 'to': 7}])
        self.assertEqual(M.answers_to(p, 'q4', False), [{'tid': t['id'], 'asked': False, 'question': '', 'answer': '',
                                                         'codes': []}])
        rows = M.parse_csv(M.strip_bom(M.guide_csv(p)))
        self.assertEqual(rows[0], ['Question', 'P01'])
        self.assertEqual(rows[2], ['2. What went wrong with the pilot?', 'Nobody owned it after the trial. It stopped.'])
        self.assertEqual(rows[4], ['4. Who paid for it?', '(not asked)'])

    def test_no_guide(self):
        p = M.new_project('T')
        t = M.add_transcript(p, 'a.txt', TRANSCRIPT)
        self.assertEqual(M.match_guide(p, t), {})
        self.assertEqual(M.guide_coverage(p)['questions'], [])
        self.assertEqual(M.question_codes(p), {})
        self.assertEqual(M.parse_csv(M.strip_bom(M.guide_csv(p))), [['Question', 'P01']])


class TheSample(unittest.TestCase):
    def test_coverage(self):
        p = sample_project()
        cov = M.guide_coverage(p)
        self.assertEqual([q['asked'] for q in cov['questions']], [8, 8, 6, 6, 3, 6, 3, 1, 4])
        self.assertTrue(all(q['of'] == 8 for q in cov['questions']))
        pid = {t['id']: t['pid'] for t in p['transcripts']}
        self.assertEqual([pid[t] for t in cov['questions'][4]['missing']], ['P01', 'P03', 'P05', 'P06', 'P08'])
        self.assertEqual({pid[c['tid']]: (c['outOfOrder'], c['missing']) for c in cov['cases']}, {
            'P01': (1, ['q5']), 'P02': (1, ['q7', 'q8']), 'P03': (0, ['q4', 'q5', 'q7', 'q8']),
            'P04': (2, ['q7', 'q8', 'q9']), 'P05': (1, ['q5', 'q8']), 'P06': (0, ['q3', 'q4', 'q5', 'q6', 'q8', 'q9']),
            'P07': (1, ['q6', 'q7', 'q8', 'q9']), 'P08': (1, ['q3', 'q5', 'q7', 'q8', 'q9'])})

    def test_answers_with_and_without_names(self):
        p = sample_project()
        first = M.answers_to(p, 'q1', True)[0]
        self.assertTrue(first['asked'])
        self.assertTrue(first['question'].startswith('Thanks for making time today, P01. To start,'))
        self.assertTrue(first['answer'].startswith('Of course. I\'m Head of Operations at [organisation]'))
        real = M.answers_to(p, 'q1', False)[0]
        self.assertIn('Priya', real['question'])
        self.assertEqual(real['words'], M.word_count(real['answer']))
        self.assertEqual(sum(1 for a in M.answers_to(p, 'q8', True) if a['asked']), 1)

    def test_question_codes(self):
        qc = M.question_codes(sample_project())
        self.assertEqual(list(qc), ['q%d' % i for i in range(1, 10)])
        self.assertEqual(qc['q6'], {'c-staff-double-check-everything': 4, 'c-skills-and-confidence-gap': 3,
                                    'c-worries-about-jobs': 2})
        self.assertEqual(qc['q1'], {'c-started-small-and-measurable': 1})
        self.assertEqual(qc['q8'], {})

    def test_hand_set_matches_change_the_counts(self):
        p = sample_project()
        tid = {t['pid']: t['id'] for t in p['transcripts']}
        M.set_guide_match(p, tid['P01'], 'q1', -1)
        M.set_guide_match(p, tid['P03'], 'q4', 10)
        self.assertEqual([q['asked'] for q in M.guide_coverage(p)['questions']], [7, 8, 6, 7, 3, 6, 3, 1, 4])
        again = M.from_json(M.to_json(p))
        self.assertEqual(again['guideMap'], {tid['P01']: {'q1': -1}, tid['P03']: {'q4': 10}})
        self.assertEqual(again['guide'], p['guide'])

    def test_the_build_log(self):
        p = sample_project()
        entry = next(e for e in p['log'] if e['kind'] == 'guide')
        self.assertEqual((entry['file'], entry['note'], len(entry['warnings'])), ('interview-guide.txt', '9 questions', 1))


class Project(unittest.TestCase):
    def test_classify(self):
        expect = {'interview-guide.txt': 'guide', 'topic_guide.csv': 'guide', 'Questions.md': 'guide',
                  'interview schedule.txt': 'guide', 'protocol-v2.docx': 'transcript', 'guidelines.txt': 'transcript',
                  'question bank.txt': 'transcript', 'GUIDE.TSV': 'guide', 'my_questions.markdown': 'guide',
                  'guide': 'transcript', 'pre-guide notes.txt': 'guide', 'interview protocol.vtt': 'transcript',
                  'topic guide v2.csv': 'guide'}
        self.assertEqual({n: M.classify(n, 'x') for n in expect}, expect)

    def test_new_and_opened_projects(self):
        self.assertEqual(M.new_project('T')['guide'], [])
        saved = json.loads(M.to_json(M.new_project('T')))
        saved['guide'] = [{'id': 'q1', 'n': 1, 'text': 'Why?', 'topic': ''}, {'id': 'q2', 'n': 2, 'text': ''}, None]
        saved['guideMap'] = {}
        p = M.from_json(json.dumps(saved))
        self.assertEqual([q['id'] for q in p['guide']], ['q1'])
        self.assertEqual(p['guideMap'], {})  # an empty object is kept, as in the app
        del saved['guideMap']
        self.assertNotIn('guideMap', M.from_json(json.dumps(saved)))

    def test_double_questions(self):
        found = []
        for q in ['What did you try, and why did it fail?', 'Did you like it and did it work?',
                  'What happened and how did you feel about it?', 'Was it slow and were people worried?',
                  'Tell me about it and how it went.', 'How was it, and what could have been better?']:
            p = M.new_project('T')
            t = M.add_transcript(p, 'a.txt', 'Interviewer: ' + q + '\nPat: Yes.\n')
            found.append(len(M.interview_checks(p, t)['doubles']))
        self.assertEqual(found, [1, 1, 1, 0, 0, 1])


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Command(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='itw-guide-')
        cls.project = os.path.join(cls.tmp, 'study.itw.json')
        cls.build = run('build', SAMPLE, '-o', cls.project, '--recursive')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)

    def read(self, name):
        with open(self.path(name), encoding='utf-8') as fh:
            return fh.read()

    def test_build_prints_the_coverage(self):
        code, out, _ = self.build
        self.assertEqual(code, 0)
        self.assertIn('  interview-guide.txt\n    Interview guide: 9 questions.\n    Line 1 (Interview guide: why AI '
                      'pilots stall', out)
        self.assertIn('Interview guide: 2 of 9 questions asked in every one of the 8 interviews.\n  Asked in some: '
                      '3 (6 of 8), 4 (6 of 8), 5 (3 of 8), 6 (6 of 8), 7 (3 of 8), 8 (1 of 8), 9 (4 of 8).', out)
        self.assertIn('earlier than the one before them in the guide: P01 1, P02 1, P04 2, P05 1, P07 1, P08 1.', out)

    def test_guide_writes_the_csv_and_the_page(self):
        code, out, _ = run('guide', self.project, '-o', self.path('by-question.csv'), '--html', self.path('q.html'))
        self.assertEqual(code, 0)
        self.assertIn('  5. What about the data and the systems it needed?\n     Asked in 3 of 8; not asked in P01, P03, '
                      'P05, P06, P08.', out)
        self.assertIn('  1. Tell me about your role and how AI came into your work.\n     Asked in 8 of 8.\n', out)
        self.assertIn('2 of 9 questions asked in every interview.', out)
        rows = M.parse_csv(M.strip_bom(self.read('by-question.csv')))
        self.assertEqual(rows[0], ['Question', 'P01', 'P02', 'P03', 'P04', 'P05', 'P06', 'P07', 'P08'])
        self.assertEqual(len(rows), 10)
        self.assertEqual(sum(r.count('(not asked)') for r in rows), 27)
        page = self.read('q.html')
        for q in range(1, 10):
            self.assertIn('<section class="panel" id="q%d"' % q, page)
        self.assertEqual(page.count('class="answer missing"'), 27)
        self.assertNotIn('Priya', page)
        for ref in ('<script', 'src=', 'http:', 'https:', '@import', 'url('):
            self.assertNotIn(ref, page)
        self.assertNotIn(chr(0x2014), page)

    def test_a_guide_from_the_command_line_and_real_names(self):
        with open(self.path('other guide.txt'), 'w', encoding='utf-8') as fh:
            fh.write('Opening\n- How did the pilot go?\n- Who paid for it?\n')
        code, out, _ = run('guide', self.project, '--guide', self.path('other guide.txt'), '--real-names',
                           '--html', self.path('real.html'))
        self.assertEqual(code, 0)
        self.assertIn('Line 1 (Opening): Read as a heading, not a question', out)
        self.assertIn('Read 2 questions from', out)
        self.assertIn('  2. Who paid for it?\n', out)
        self.assertIn('keep them within the research team', out)
        self.assertIn('Priya', self.read('real.html'))

    def test_without_a_guide(self):
        p = M.from_json(self.read('study.itw.json'))
        p['guide'] = []
        with open(self.path('bare.itw.json'), 'w', encoding='utf-8') as fh:
            fh.write(M.to_json(p))
        code, _, err = run('guide', self.path('bare.itw.json'))
        self.assertEqual(code, 1)
        self.assertIn('The project has no interview guide.', err)
        with open(self.path('empty.txt'), 'w', encoding='utf-8') as fh:
            fh.write('Just a heading\n')
        code, _, err = run('guide', self.path('bare.itw.json'), '--guide', self.path('empty.txt'))
        self.assertEqual(code, 1)
        self.assertIn('No questions found in', err)

    def test_the_report_has_a_questions_section_only_with_a_guide(self):
        p = M.from_json(self.read('study.itw.json'))
        page = R.build_report(p)
        self.assertIn('<a href="#questions">Questions</a>', page)
        self.assertIn('2 of 9 questions asked in every interview.', page)
        self.assertEqual(page.count('class="pin no"'), 27 + 1)  # the gaps, and the legend
        p['guide'] = []
        self.assertNotIn('id="questions"', R.build_report(p))


if __name__ == '__main__':
    unittest.main()
