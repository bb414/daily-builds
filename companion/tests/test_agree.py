"""Agreement across several coders: Krippendorff's alpha and pairwise kappa."""

import json
import os
import tempfile
import unittest

from in_their_words import agree as AG
from in_their_words import model as M

from .support import SAMPLE, sample_project


class KrippendorffAlpha(unittest.TestCase):
    def test_two_coders_by_hand(self):
        # Units: (1,1) (1,0) (0,0) (0,0). Coincidences: o11 = 2, o10 = o01 = 1, o00 = 4.
        # n1 = 3, n0 = 5, n = 8. Do = 2; De = 2 x 3 x 5 = 30. alpha = 1 - 7 x 2 / 30 = 16/30.
        self.assertAlmostEqual(AG.alpha_nominal([[1, 1], [1, 0], [0, 0], [0, 0]]), 16 / 30, places=12)

    def test_three_coders_by_hand(self):
        # Each unit has 6 ordered pairs, weighted 1/(3 - 1).
        # (1,1,1): o11 += 3. (1,1,0): o11 += 1, o10 += 1, o01 += 1. (0,0,0) twice: o00 += 6.
        # n1 = 5, n0 = 7, n = 12. Do = 2; De = 2 x 5 x 7 = 70. alpha = 1 - 11 x 2 / 70 = 48/70.
        self.assertAlmostEqual(AG.alpha_nominal([[1, 1, 1], [1, 1, 0], [0, 0, 0], [0, 0, 0]]), 48 / 70, places=12)

    def test_krippendorffs_published_example_with_missing_values(self):
        # Krippendorff (2011), "Computing Krippendorff's alpha-reliability": four observers, twelve units,
        # nominal alpha = 0.743. None marks a value an observer did not give.
        n = None
        a = [1, 2, 3, 3, 2, 1, 4, 1, 2, n, n, n]
        b = [1, 2, 3, 3, 2, 2, 4, 1, 2, 5, n, 3]
        c = [n, 3, 3, 3, 2, 3, 4, 2, 2, 5, 1, n]
        d = [1, 2, 3, 3, 2, 4, 4, 1, 2, 5, 1, n]
        self.assertEqual(round(AG.alpha_nominal(list(zip(a, b, c, d))), 3), 0.743)

    def test_perfect_and_undefined(self):
        self.assertEqual(AG.alpha_nominal([[1, 1], [0, 0]]), 1)
        self.assertIsNone(AG.alpha_nominal([[0, 0], [0, 0]]))
        self.assertIsNone(AG.alpha_nominal([[1, None], [None, 0]]))


class ManyCoders(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.p = sample_project()
        with open(os.path.join(SAMPLE, 'assistant-coding.csv'), 'rb') as fh:
            cls.second = M.decode_bytes(fh.read())['text']
        with open(os.path.join(SAMPLE, 'my-coding.csv'), 'rb') as fh:
            cls.mine = M.decode_bytes(fh.read())['text']

    def test_two_coders_give_exactly_the_apps_agreement(self):
        res = AG.agreement_many(self.p, [AG.own_coder(self.p, 'me'), AG.coder_from_table(self.p, 'them', self.second)])
        ag = M.agreement(self.p)
        pair = res['pairs'][0]
        self.assertEqual((pair['pooled'], pair['pooledAgreement']), (ag['pooled'], ag['pooledAgreement']))
        self.assertEqual(res['units'], ag['units'])
        self.assertEqual(res['codes'], [r['code'] for r in ag['codes']])
        for row in ag['codes']:
            mine = pair['codes'][row['code']]
            self.assertEqual((mine['kappa'], mine['both'], mine['onlyFirst'], mine['onlySecond'], mine['neither']),
                             (row['kappa'], row['both'], row['onlyMine'], row['onlyTheirs'], row['neither']))

    def test_three_coders(self):
        coders = [AG.own_coder(self.p, 'me'), AG.coder_from_table(self.p, 'them', self.second),
                  AG.coder_from_table(self.p, 'table', self.mine)]
        res = AG.agreement_many(self.p, coders)
        self.assertEqual([(x['a'], x['b']) for x in res['pairs']], [(0, 1), (0, 2), (1, 2)])
        self.assertEqual(res['pairs'][1]['pooled'], 1)  # my coding table is the coding in the project
        self.assertEqual(res['pairs'][0]['pooled'], res['pairs'][2]['pooled'])
        self.assertTrue(0 < res['pooledAlpha'] < 1)
        self.assertEqual(coders[1]['found'], {'exact': 34, 'near': 2, 'paraphrase': 4, 'missing': 3})
        rows = AG.agreement_rows(self.p, res)
        self.assertEqual(rows[0], ['Code', 'Theme', 'Kappa A v B', 'Kappa A v C', 'Kappa B v C', 'Krippendorff alpha',
                                   'Coders using it'])
        self.assertEqual(rows[-1][:5], ['All codes (pooled)', '', '0.54', '1.00', '0.54'])
        self.assertTrue(AG.agreement_csv(self.p, res).startswith('\ufeffCode,Theme,Kappa A v B'))

    def test_unmapped_codes_are_reported(self):
        c = AG.coder_from_table(self.p, 'x', 'Transcript,Code,Quote\nP01,Weather and holidays,"Measure first, definitely."\n'
                                              'P01,,"no code"\n')
        self.assertEqual(c['unmapped'], ['Weather and holidays'])
        self.assertEqual(c['segments'], [])
        self.assertEqual(c['warnings'], ['No code in this row'])

    def test_a_saved_project_as_a_coder(self):
        q = sample_project()
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, 'colleague.itw.json')
            with open(path, 'w', encoding='utf-8') as fh:
                fh.write(M.to_json(q))
            c = AG.load_coder(self.p, path)
            self.assertEqual(c['name'], 'colleague')
            self.assertEqual(len(c['segments']), len(q['segments']))
            # The same file as the reference project is read as its own coding.
            self.assertEqual(AG.load_coder(self.p, path, path)['found']['exact'], len(self.p['segments']))
        # A project whose transcripts were read differently: excerpts are found again by their words.
        q['transcripts'][0]['sentences'] = q['transcripts'][0]['sentences'][:]
        q['transcripts'][0]['sentences'][0] = {'turn': 0, 'text': 'Changed.'}
        c = AG.coder_from_project(self.p, 'other', json.loads(json.dumps(q)))
        self.assertEqual(sum(c['found'].values()), len(q['segments']))

    def test_no_transcript_in_common(self):
        res = AG.agreement_many(self.p, [AG.own_coder(self.p, 'me'), {'name': 'x', 'segments': []}])
        self.assertEqual((res['transcripts'], res['units'], res['pooledAlpha']), ([], 0, None))


if __name__ == '__main__':
    unittest.main()
