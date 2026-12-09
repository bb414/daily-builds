"""Codebooks, finding quotes, importing coding and keyword suggestions."""

import random
import unittest

from in_their_words import model as M

from .support import project_from

A = ('Interviewer: What happened?\n'
     'Jo Fry: The pilot ended in March. Nobody owned it afterwards, so it drifted. The budget had gone by then.\n'
     'Interviewer: And the data?\n'
     'Jo Fry: The data was a mess, with duplicates everywhere. We cleaned it for months.\n')
B = ('Interviewer: Tell me about training?\n'
     'Raj Mehta: Training was one hour long. Staff never felt confident with it.\n'
     'Interviewer: Anything else?\n'
     'Raj Mehta: The sponsor left in May, and support went with him.\n')
CODEBOOK = ('Theme,Code,Definition,Keywords,Colour\n'
            'Ownership,No owner after the pilot,Nobody took it on.,owner; owned; drifted,pink\n'
            'Ownership,Sponsor moved on,The backer left.,sponsor; left,\n'
            'Data,Data not ready,Data needed fixing.,data; mess; duplicates; clean,blue\n'
            'People,Skills gap,Too little training.,training; confident,\n')


def small_project():
    return project_from({'interview 1.txt': A, 'interview 2.txt': B}, CODEBOOK)


class Codebooks(unittest.TestCase):
    def test_csv_codebook_with_quotes_duplicates_and_paths(self):
        text = ('\ufeffTheme,Code,Definition,Keywords,Colour\r\n'
                'Money,Cost,"Prices, quotes and ""dear"" tools",cost; price,Pink\r\n'
                'Money,Cost,Again,,\r\n'
                ',People > Fear of job loss,,jobs | replace,\r\n'
                ',,"",,\r\n'
                'Money,"Budget\nyear",,,mauve\r\n'
                ',Input/output,,,\r\n')
        r = M.parse_codebook(text)
        cb = r['codebook']
        self.assertEqual([(c['name'], c['theme']) for c in cb['codes']],
                         [('Cost', 'th-money'), ('Fear of job loss', 'th-people'), ('Budget year', 'th-money'),
                          ('Input/output', 'th-ungrouped')])  # only " > " splits a theme from a code
        self.assertEqual(cb['codes'][0]['definition'], 'Prices, quotes and "dear" tools')
        self.assertEqual(cb['codes'][1]['keywords'], ['jobs', 'replace'])
        self.assertEqual([(t['name'], t['colour']) for t in cb['themes']],
                         [('Money', 'pink'), ('People', 'pink'), ('Ungrouped', 'blue')])
        self.assertEqual([w['reason'] for w in r['warnings']], ['This code appears twice; the second row was skipped'])

    def test_a_pasted_list_of_themes_and_codes(self):
        text = 'Barriers:\n  Cost\n  - Time\n\u2022 Old systems\nEnablers > Leadership\n#Loose code\n'
        cb = M.parse_codebook(text)['codebook']
        self.assertEqual([(c['name'], M.theme_by_id({'codebook': cb}, c['theme'])['name']) for c in cb['codes']],
                         [('Cost', 'Barriers'), ('Time', 'Barriers'), ('Old systems', 'Barriers'),
                          ('Leadership', 'Enablers'), ('Loose code', 'Barriers')])

    def test_merging_keeps_existing_codes_and_fills_gaps(self):
        p = small_project()
        added = M.merge_codebook(p, M.parse_codebook('Theme,Code,Definition,Keywords\nData,Data not ready,New words,x\n'
                                                     'Data,Systems,Old kit,\n')['codebook'])
        self.assertEqual(added, 1)
        c = M.code_by_id(p, 'c-data-not-ready')
        self.assertEqual(c['definition'], 'Data needed fixing.')
        self.assertEqual(M.code_by_id(p, 'c-systems')['theme'], 'th-data')

    def test_no_code_column_is_reported(self):
        r = M.parse_codebook('Theme,Meaning\nA,B\n')
        self.assertEqual(r['codebook']['codes'], [])
        self.assertIn('No column that looks like code names', r['warnings'][0]['reason'])


class FindingQuotes(unittest.TestCase):
    def setUp(self):
        self.p = small_project()
        self.t1 = self.p['transcripts'][0]['id']

    def locate(self, quote, tid=None):
        r = M.locate_quote(self.p, quote, tid or self.t1)
        return r['status'], r['score'], r['from'], r['to']

    def test_word_for_word(self):
        self.assertEqual(self.locate('\u201cNobody owned it afterwards, so it drifted.\u201d'), ('exact', 1, 2, 2))

    def test_an_ellipsis_stands_for_left_out_words(self):
        self.assertEqual(self.locate('The pilot ended \u2026 so it drifted'), ('exact', 1, 1, 2))
        self.assertEqual(self.locate('The pilot ended... so it drifted'), ('exact', 1, 1, 2))

    def test_nearly_word_for_word(self):
        status, score, frm, to = self.locate('Nobody owned it afterward, so it drifted.')
        self.assertEqual((status, frm, to), ('near', 2, 2))
        self.assertEqual(score, M.js_round(2 * 6 / 14, 4))

    def test_paraphrase(self):
        status, score, frm, to = self.locate('Nobody really owned the tool afterwards so it drifted away')
        self.assertEqual((status, score, frm, to), ('paraphrase', M.js_round(12 / 17, 4), 2, 2))

    def test_missing(self):
        r = M.locate_quote(self.p, 'Completely unrelated words about weather and holidays', self.t1)
        self.assertEqual((r['status'], r['tid'], r['score'], r['elsewhere']), ('missing', None, 0, False))

    def test_a_quote_from_another_transcript(self):
        r = M.locate_quote(self.p, 'The sponsor left in May', self.t1)
        self.assertEqual((r['status'], r['tid'], r['elsewhere']), ('exact', self.p['transcripts'][1]['id'], True))

    def test_lcs_matches_the_dynamic_programme(self):
        def dp(a, b):
            prev = [0] * (len(b) + 1)
            for x in a:
                cur = [0]
                for j, y in enumerate(b):
                    cur.append(prev[j] + 1 if x == y else max(prev[j + 1], cur[j]))
                prev = cur
            return prev[-1]
        rng = random.Random(7)
        for _ in range(300):
            a = [rng.choice('abcde') for _ in range(rng.randint(0, 30))]
            b = [rng.choice('abcdef') for _ in range(rng.randint(0, 40))]
            self.assertEqual(M.lcs_len(a, b), dp(a, b))

    def test_match_tokens_drop_brackets_and_stray_apostrophes(self):
        self.assertEqual(M.match_tokens("\u2018It\u2019s\u2019 [inaudible] \u2026 ok"), ["it's", 'ok'])
        self.assertEqual(M.match_tokens("'its' 'fine' ok"), ['its', 'fine', 'ok'])
        self.assertEqual(M.match_tokens("rock 'n' roll"), ['rock', 'n', 'roll'])


class CodeNames(unittest.TestCase):
    def test_mapping_another_coders_code_names(self):
        p = small_project()
        self.assertEqual(M.map_code_name(p, 'no owner after the PILOT'),
                         {'code': 'c-no-owner-after-the-pilot', 'score': 1, 'weak': False})
        self.assertEqual(M.map_code_name(p, 'Sponsor departure', 'Ownership')['code'], 'c-sponsor-moved-on')
        self.assertEqual(M.map_code_name(p, 'Dirty data')['code'], 'c-data-not-ready')
        self.assertEqual(M.map_code_name(p, 'Weather'), {'code': None, 'score': 0, 'weak': False})
        loose = M.map_code_name(p, 'Ownership gaps after rollout')
        self.assertEqual(loose, {'code': 'c-no-owner-after-the-pilot', 'score': 0.2833, 'weak': True})

    def test_words_most_codes_share_are_ignored(self):
        p = small_project()
        for c in p['codebook']['codes']:
            c['keywords'].append('pilot')  # every code now uses "pilot"
        self.assertEqual(M.map_code_name(p, 'Pilot')['code'], None)
        self.assertEqual(M.map_code_name(p, 'Pilot data')['code'], 'c-data-not-ready')

    def test_stems_and_tokens(self):
        self.assertEqual(M.stem('measuring'), 'measur')
        self.assertEqual(M.stem('Measurements'), 'measur')
        self.assertEqual(M.stem('policies'), 'policy')
        self.assertEqual(M.tokens("Nobody\u2019s 'budget' went-down"), ["nobody's", 'budget', 'went', 'down'])
        self.assertEqual(M.stems('the budget of the team'), ['budget', 'team'])


class ImportingCoding(unittest.TestCase):
    def test_own_coding_places_exact_and_near_quotes_only(self):
        p = small_project()
        text = ('Transcript,Code,Quote,Memo\n'
                'interview 1.txt,No owner after the pilot,"Nobody owned it afterwards, so it drifted.",clear\n'
                'P1,Data not ready; Brand new,"The data was a mess, with duplicates everywere.",typo\n'
                'P2,Skills gap,Staff really never felt very confident using it at all,\n'
                ',Sponsor moved on,Something nobody said in any interview anywhere ever,\n'
                'P1,,"The budget had gone by then.",\n')
        res = M.import_own_coding(p, text)
        self.assertEqual([(r['code'], r['status']) for r in res['results']],
                         [('c-no-owner-after-the-pilot', 'exact'), ('c-data-not-ready', 'near'), ('c-brand-new', 'near'),
                          ('c-skills-gap', 'paraphrase'), ('c-sponsor-moved-on', 'missing')])
        self.assertEqual(res['added'], 3)
        self.assertEqual(res['warnings'][0]['reason'], 'No code in this row')
        self.assertEqual(M.code_by_id(p, 'c-brand-new')['theme'], 'th-ownership')
        self.assertEqual([(s['code'], s['memo'], s['origin']) for s in p['segments']],
                         [('c-no-owner-after-the-pilot', 'clear', 'imported'), ('c-data-not-ready', 'typo', 'imported'),
                          ('c-brand-new', 'typo', 'imported')])

    def test_a_table_without_quotes_is_refused(self):
        res = M.parse_coding_file('Transcript,Code\nP1,Cost\n')
        self.assertIn('Needs a column of quotes', res['warnings'][0]['reason'])

    def test_second_coder_items_and_quote_check(self):
        p = small_project()
        M.import_second_coder(p, 'Participant,Theme,Code,Supporting quote\n'
                                 'Interview 1,Ownership,Ownership gap,"Nobody owned it afterwards"\n'
                                 'Interview 1,Ownership,Leader left,"The sponsor left in May"\n'
                                 'Interview 2,Weather,Rain,"It rained all summer long in the north"\n', 'Colleague')
        sec = p['second']
        self.assertEqual(sec['name'], 'Colleague')
        self.assertEqual(sec['codeMap'], {'Ownership gap': 'c-no-owner-after-the-pilot', 'Leader left': 'c-sponsor-moved-on',
                                          'Rain': None})
        self.assertEqual(M.quote_check(p), {'exact': 2, 'near': 0, 'paraphrase': 0, 'missing': 1, 'elsewhere': 1,
                                            'total': 3})
        self.assertEqual(len(M.second_segments(p)), 2)


class Segments(unittest.TestCase):
    def test_overlapping_coding_of_one_code_joins_up(self):
        p = small_project()
        tid = p['transcripts'][0]['id']
        p['segments'] = [{'tid': tid, 'from': 3, 'to': 3, 'code': 'c-data-not-ready', 'memo': 'b', 'origin': 'suggested'},
                         {'tid': tid, 'from': 1, 'to': 2, 'code': 'c-data-not-ready', 'memo': 'a', 'star': True,
                          'origin': 'imported'},
                         {'tid': tid, 'from': 1, 'to': 1, 'code': 'c-no-owner-after-the-pilot'}]
        M.normalise_segments(p)
        self.assertEqual([(s['from'], s['to'], s['code'], s['memo'], s['star'], s['origin']) for s in p['segments']],
                         [(1, 1, 'c-no-owner-after-the-pilot', '', False, 'me'),
                          (1, 3, 'c-data-not-ready', 'a / b', True, 'imported')])

    def test_removing_part_of_a_segment_splits_it(self):
        p = small_project()
        tid = p['transcripts'][0]['id']
        M.add_coding(p, tid, 5, 1, 'c-data-not-ready', 'me', 'note')
        M.remove_coding(p, tid, 3, 3, 'c-data-not-ready')
        self.assertEqual([(s['from'], s['to']) for s in p['segments']], [(1, 2), (4, 5)])
        self.assertEqual(M.segment_text(p, p['segments'][0]), 'The pilot ended in March. Nobody owned it afterwards, '
                                                              'so it drifted.')

    def test_merging_and_deleting_codes(self):
        p = small_project()
        tid = p['transcripts'][0]['id']
        M.add_coding(p, tid, 2, 2, 'c-sponsor-moved-on')
        M.merge_codes(p, 'c-sponsor-moved-on', 'c-no-owner-after-the-pilot')
        self.assertEqual(p['segments'][0]['code'], 'c-no-owner-after-the-pilot')
        self.assertIn('sponsor', M.code_by_id(p, 'c-no-owner-after-the-pilot')['keywords'])
        M.delete_code(p, 'c-no-owner-after-the-pilot')
        self.assertEqual(p['segments'], [])
        self.assertTrue(M.delete_theme(p, 'th-ownership'))


class Suggestions(unittest.TestCase):
    def test_keywords_suggest_codes_for_uncoded_participant_sentences(self):
        p = small_project()
        t1, t2 = (t['id'] for t in p['transcripts'])
        M.add_coding(p, t1, 2, 2, 'c-no-owner-after-the-pilot')
        M.reject_suggestion(p, t2, 2, 'c-skills-gap')
        got = [(s['tid'], s['s'], s['code'], s['terms']) for s in M.suggestions(p)]
        self.assertIn((t1, 5, 'c-data-not-ready', ['data', 'mess', 'duplicates']), got)
        self.assertIn((t2, 1, 'c-skills-gap', ['training']), got)
        self.assertIn((t2, 4, 'c-sponsor-moved-on', ['sponsor', 'left']), got)
        self.assertNotIn(2, [s for tid, s, _, _ in got if tid == t1])  # already coded
        self.assertNotIn((t2, 0), [(tid, s) for tid, s, _, _ in got])  # the interviewer's question
        self.assertNotIn((t2, 2), [(tid, s) for tid, s, _, _ in got])  # rejected
        M.accept_suggestion(p, t1, 5, 'c-data-not-ready')
        self.assertEqual(p['segments'][-1]['origin'], 'suggested')


if __name__ == '__main__':
    unittest.main()
