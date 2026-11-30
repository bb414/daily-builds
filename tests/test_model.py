"""Unit tests of the Python model, mostly against the app's sample project."""

import copy
import itertools
import json
import os
import random
import unittest

import support
from support import M


class SampleSquadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = support.sample_run()
        cls.P = {p['id']: p for p in cls.R['squad']['players']}

    def test_sixty_players(self):
        self.assertEqual(len(self.R['squad']['players']), 60)
        self.assertEqual([p['text'] for p in self.R['squad']['problems']],
                         ['Euan McAllister is marked front-row trained but lists no front-row position, so they count as able to cover '
                          'any front-row position. Add LH, HK or TH to be precise.',
                          'Jake Summers has no position the app recognised, so they will only be picked to fill a gap.'])
        self.assertEqual(self.R['squad']['ignored'], [])

    def test_player_fields(self):
        tom = self.P['tom-hadley']
        self.assertEqual(tom['positions'], [{'n': 1, 'rank': 0}, {'n': 3, 'rank': 1}])
        self.assertEqual((tom['aliases'], tom['phone'], tom['frFlag'], tom['fr'], tom['rating'], tom['team'], tom['row']),
                         (['Hads'], '7700900879', True, True, 4, '1st XV', 2))
        self.assertEqual(self.P['josh-ellery']['role'], 'C')
        self.assertEqual(self.P['rhys-pengelly']['role'], 'VC')
        self.assertTrue(self.P['henry-ashcombe']['kicker'])
        self.assertEqual((self.P['harvey-linden']['injured'], self.P['harvey-linden']['statusText']), (True, 'Injured (calf)'))
        self.assertEqual((self.P['jake-summers']['rating'], self.P['jake-summers']['ratingGiven'], self.P['jake-summers']['positions']), (3, False, []))
        # "No. 8, Flanker": number 8 first, then both flankers at the next rank.
        self.assertEqual(self.P['luke-fenwick']['positions'], [{'n': 8, 'rank': 0}, {'n': 6, 'rank': 1}, {'n': 7, 'rank': 1}])

    def test_front_row_flags(self):
        self.assertEqual(sum(1 for p in self.P.values() if p['fr']), 13)
        self.assertFalse(self.P['josh-ellery']['fr'])


class SampleAvailabilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = support.sample_run()
        cls.A = cls.R['availability']['avail']

    def test_counts(self):
        self.assertEqual(self.R['availability']['counts'], {'in': 46, 'out': 11, 'maybe': 1, 'unclear': 0, 'none': 2})
        self.assertEqual(sorted(k for k, a in self.A.items() if a['status'] == 'none'), ['connor-blythe', 'jack-moorcroft'])
        self.assertEqual(self.R['availability']['unmatched'], [])

    def test_theo_out_after_changing_his_mind(self):
        theo = self.A['theo-barnard']
        self.assertEqual((theo['status'], theo['by']), ('out', 'reply'))
        self.assertEqual([e['status'] for e in theo['history']], ['in', 'out'])
        self.assertIn('have to pull out', theo['entry']['text'])

    def test_george_matched_by_phone_number(self):
        george = self.A['george-tranter']
        self.assertEqual(george['entry']['method'], 'phone number')
        self.assertEqual(george['entry']['sender'], '+44 7700 900779')
        self.assertEqual((george['status'], george['conds']), ('in', {'team': 1}))

    def test_harvey_out_via_proxy_reply(self):
        harvey = self.A['harvey-linden']
        self.assertEqual((harvey['status'], harvey['by']), ('out', 'reply'))
        self.assertEqual((harvey['entry']['sender'], harvey['entry']['about']), ('Rhys Pengelly', 'harvey'))
        self.assertEqual(harvey['entry']['text'], "Harvey's out, calf still bad")

    def test_conditions(self):
        self.assertEqual(self.A['finn-galloway']['conds'], {'late': '13:45'})
        self.assertEqual(self.A['danny-kirwan']['conds'], {'late': '14:15'})
        self.assertEqual(self.A['gus-hollins']['conds'], {'bench': True})
        self.assertEqual(self.A['patrick-nolan']['conds'], {'lift': True})
        self.assertEqual(self.A['ollie-brennan']['conds'], {'offers': [6, 7, 2]})
        self.assertEqual(self.A['oscar-lund']['conds'], {'offers': [12]})

    def test_nicknames_and_short_names(self):
        self.assertEqual(self.A['will-ashworth']['entry']['method'], 'nickname in squad list')
        self.assertEqual(self.A['dan-whitcombe']['entry']['sender'], 'Whitty')
        self.assertEqual(self.A['joe-barrowman']['entry']['method'], 'first name and initial')

    def test_conflicts_between_sources(self):
        conflicts = {c['playerId']: c for c in self.R['availability']['conflicts']}
        self.assertEqual(sorted(conflicts), ['arthur-penrose', 'max-delaney'])
        self.assertEqual(conflicts['max-delaney']['used']['status'], 'out')
        self.assertEqual(self.A['arthur-penrose']['status'], 'in')

    def test_availability_call_found(self):
        wa = self.R['sources'][0]
        self.assertEqual((wa['kind'], wa['since'], wa['messageCount']), ('whatsapp', '2026-11-30T18:02', 71))  # the encryption notice is skipped
        self.assertEqual(wa['calls'][0]['sender'], 'Josh Ellery')


class SampleSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.R = support.sample_run()
        cls.P = {p['id']: p for p in cls.R['squad']['players']}
        cls.sel = cls.R['selection']

    def named(self, t):
        return [s['id'] for s in t['starters'] if s['id']] + [b['id'] for b in t['bench']]

    def test_first_xv(self):
        t = self.sel['teams'][0]
        ids = self.named(t)
        self.assertEqual(len(ids), 23)
        self.assertEqual(len(set(ids)), 23)
        self.assertEqual(sum(1 for i in ids if self.P[i]['fr']), 6)
        self.assertEqual([(c['level'], c['title']) for c in t['checks']], [('green', 'Good to go')])
        self.assertEqual(t['checks'][0]['text'], 'A full 23-player squad with 6 front-row players and cover for every front-row role.')
        self.assertEqual([b['n'] for b in t['bench']], list(range(16, 24)))
        self.assertEqual([(b['cover'], b['why']) for b in t['bench'][:3]], [(2, 'front-row cover'), (1, 'front-row cover'), (3, 'front-row cover')])
        self.assertEqual(t['starters'][6]['id'], 'josh-ellery')

    def test_second_xv(self):
        t = self.sel['teams'][1]
        self.assertEqual(len(self.named(t)), 18)
        self.assertEqual((t['benchSize'], t['benchAsked']), (3, 5))
        self.assertIn(('yellow', 'Bench not full'), [(c['level'], c['title']) for c in t['checks']])
        self.assertFalse(set(self.named(t)) & set(self.named(self.sel['teams'][0])))

    def test_bench_cut_decision_names_the_alternative(self):
        cut = self.sel['decisions'][0]
        self.assertEqual((cut['kind'], cut['alternative']), ('bench-cut', [7, 5]))
        self.assertIn('named 18 rather than 20 for the 2nd XV', cut['text'])
        self.assertIn('The other legal option is 22 for the 1st XV and 20 for the 2nd XV (42 named in all, against 41).', cut['text'])
        self.assertEqual(self.sel['decisions'][1]['kind'], 'fr-kept')

    def test_spare_players_and_reasons(self):
        self.assertEqual(self.sel['spare'], ['finn-galloway', 'gus-hollins', 'lewis-penhaligon', 'joe-barrowman', 'mike-trelawny', 'jake-summers'])
        self.assertEqual(self.sel['spareReasons']['jake-summers'], 'no recognised position')
        self.assertIn('arriving late (13:45)', self.sel['spareReasons']['finn-galloway'])

    def test_injured_and_out_players_left_out(self):
        for pid in ('harvey-linden', 'theo-barnard', 'max-delaney', 'aled-rowlands'):
            for t in self.sel['teams']:
                self.assertNotIn(pid, self.named(t))

    def test_most_players_option(self):
        state = support.sample_state()
        state['settings']['frPriority'] = 'most'
        sel = M.run(state)['selection']
        self.assertEqual([len(self.named(t)) for t in sel['teams']], [22, 20])
        self.assertEqual(sel['decisions'][0]['alternative'], [8, 3])

    def test_outputs(self):
        state = support.sample_state()
        t = self.sel['teams'][0]
        msg = M.team_message(t, self.sel, self.R['squad']['players'], state['fixtures'][0], {'signoff': 'Up the Corvids'})
        self.assertTrue(msg.startswith('*1st XV away at Haddon Moor*\nSat 5 Dec, KO 2:30pm, meet 11:45am at the clubhouse (coach leaves 12:00)\n'))
        self.assertIn('\n7. Josh Ellery (C)\n', msg)
        self.assertTrue(msg.endswith('Up the Corvids'))
        chase = M.chase_message(self.R['squad']['players'], self.R['availability'], 'Sat 5 Dec', 'Thursday 9pm')
        self.assertEqual(chase, 'Availability for Sat 5 Dec: please reply in or out by Thursday 9pm.\nStill need to hear from: @Jack, @Connor\nCan you confirm: @Lewis')
        rows = M.selection_rows(self.sel, self.R['squad']['players'], state['fixtures'], self.R['availability'])
        self.assertEqual(len(rows), 1 + 23 + 18)
        self.assertEqual(rows[16][5], 'Replacement (hooker)')
        ics = M.make_ics(M.fixture_events(self.sel, self.R['squad']['players'], state['fixtures']), '20261130T120000Z')
        self.assertIn('DTSTART;TZID=Europe/London:20261205T114500\r\n', ics)
        self.assertTrue(all(len(line) <= 75 for line in ics.split('\r\n')))
        entries = M.history_entries(self.sel, self.R['availability'], state['fixtures'], self.R['squad']['players'])
        self.assertEqual([len(e['available']) for e in entries], [47, 0])


class LawTests(unittest.TestCase):
    def test_front_row_needed(self):
        table = {n: M.front_row_needed(n) for n in range(0, 31)}
        self.assertEqual({n for n, v in table.items() if v == 3}, set(range(0, 16)))
        self.assertEqual({n for n, v in table.items() if v == 4}, {16, 17, 18})
        self.assertEqual({n for n, v in table.items() if v == 5}, {19, 20, 21, 22})
        self.assertEqual({n for n, v in table.items() if v == 6}, set(range(23, 31)))

    def test_front_row_cover(self):
        self.assertEqual(M.front_row_cover(15), [])
        self.assertEqual(M.front_row_cover(18), [[1, 2, 3]])
        self.assertEqual(M.front_row_cover(22), [[1, 3], [2]])
        self.assertEqual(M.front_row_cover(23), [[1], [3], [2]])

    def test_plan_benches(self):
        fmt, s = M.get_format('union15'), M.default_settings()
        self.assertEqual(M.plan_benches(fmt, s, 11)['bench'], [8, 5])
        self.assertEqual(M.plan_benches(fmt, s, 10)['bench'], [8, 3])
        self.assertEqual(M.plan_benches(fmt, s, 6)['bench'], [0, 0])
        short = M.plan_benches(fmt, s, 5)
        self.assertEqual(short['decisions'][0]['kind'], 'fr-short')
        no_law = dict(s, protectScrums=False)
        self.assertEqual(M.plan_benches(fmt, no_law, 2), {'bench': [8, 5], 'decisions': [], 'alternative': None, 'frAvail': 2})

    def test_fit_at_front_row_rule(self):
        fmt = M.get_format('union15')
        prop = {'fr': True, 'positions': [{'n': 1, 'rank': 0}]}
        untrained = {'fr': False, 'positions': [{'n': 1, 'rank': 0}, {'n': 6, 'rank': 1}]}
        self.assertEqual(M.fit_at(prop, 1, fmt), 100)
        self.assertEqual(M.fit_at(prop, 3, fmt), 60)      # same family (prop)
        self.assertEqual(M.fit_at(prop, 2, fmt), 45)      # linked family (hooker)
        self.assertEqual(M.fit_at(prop, 4, fmt), 25)      # same unit (forwards)
        self.assertEqual(M.fit_at(prop, 15, fmt), 8)
        self.assertIsNone(M.fit_at(untrained, 1, fmt))    # never in the front row untrained
        self.assertEqual(M.fit_at(untrained, 6, fmt), 90)
        self.assertEqual(M.fit_at(prop, 2, fmt, [2]), 82)  # offered in a reply
        keeper = M.get_format('football11')
        self.assertEqual(M.fit_at({'fr': False, 'positions': [{'n': 9, 'rank': 0}]}, 1, keeper), 5)


class HungarianTests(unittest.TestCase):
    def check(self, cost):
        ans = M.hungarian(cost)
        n, m = len(cost), len(cost[0])
        self.assertEqual(len(ans), n)
        self.assertEqual(len(set(ans)), n)
        self.assertTrue(all(0 <= c < m for c in ans))
        best = min(sum(cost[i][c] for i, c in enumerate(p)) for p in itertools.permutations(range(m), n))
        self.assertEqual(sum(cost[i][c] for i, c in enumerate(ans)), best)

    def test_small_matrices_against_brute_force(self):
        rnd = random.Random(38)
        for _ in range(250):
            n = rnd.randint(1, 5)
            m = rnd.randint(n, 6)
            span = rnd.choice([3, 10, 200])
            cost = [[rnd.randint(-span, span) for _ in range(m)] for _ in range(n)]
            with self.subTest(cost=cost):
                self.check(cost)

    def test_known_answers(self):
        self.assertEqual(M.hungarian([[4, 1, 3], [2, 0, 5], [3, 2, 2]]), [1, 0, 2])
        self.assertEqual(M.hungarian([[1, 1], [1, 1]]), [0, 1])
        self.assertEqual(M.hungarian([[-150, -146, 1e6], [-120, 1e9, 1e6]]), [1, 0])


class CsvTests(unittest.TestCase):
    def test_quotes_newlines_and_bom(self):
        rows = M.parse_csv('\ufeffName,"Positions, list",Note\r\n"Tom ""Hads"" Hadley","LH, TH","two\nlines"\r\n')
        self.assertEqual(rows, [['Name', 'Positions, list', 'Note'], ['Tom "Hads" Hadley', 'LH, TH', 'two\nlines']])

    def test_semicolons_and_tabs_are_sniffed(self):
        self.assertEqual(M.parse_csv('a;b;c\n1;"2;3";4'), [['a', 'b', 'c'], ['1', '2;3', '4']])
        self.assertEqual(M.parse_csv('a\tb\n1\t2\n'), [['a', 'b'], ['1', '2']])
        self.assertEqual(M.sniff_delimiter('a|b|c\n1|2|3'), '|')

    def test_cells_are_cleaned(self):
        self.assertEqual(M.parse_csv(' a\u00a0 , \u200eb\u202f ,c'), [['a', 'b', 'c']])
        self.assertEqual(M.parse_csv(''), [])
        self.assertEqual(M.parse_csv('a,b\n\n'), [['a', 'b'], ['']])

    def test_semicolon_squad_export(self):
        rows = M.parse_csv(support.read_sample('messy', 'squad-export-semicolons.csv'))
        self.assertEqual(rows[1][:4], ['First name', 'Surname', 'Pos.', 'FR trained?'])
        self.assertEqual(rows[2][2], 'Loose-head (can do TH)')

    def test_to_csv_quotes_and_guards_formulas(self):
        out = M.to_csv([['Name', 'Note'], ['=SUM(A1)', 'a, b'], ['-x', 'say "hi"'], ['-5', 16], [None, 4.5]])
        self.assertEqual(out, 'Name,Note\r\n\'=SUM(A1),"a, b"\r\n\'-x,"say ""hi"""\r\n-5,16\r\n,4.5\r\n')


class DateTimeTests(unittest.TestCase):
    def test_parse_date_forms(self):
        cases = [('2026-12-05', None, '2026-12-05'), ('05/12/2026', None, '2026-12-05'), ('5.12.26', None, '2026-12-05'),
                 ('12/05/2026', 'mdy', '2026-12-05'), ('13/05/2026', 'mdy', '2026-05-13'), ('31/02/2026', None, ''),
                 ('Sat 5th Dec 2026', None, '2026-12-05'), ('5 December 2026', None, '2026-12-05'), ('December 5, 2026', None, '2026-12-05'),
                 ('Dec 5', None, ''), ('', None, ''), ('next week', None, ''), ('29/02/2028', None, '2028-02-29'), ('29/02/2027', None, '')]
        for text, order, want in cases:
            with self.subTest(text=text, order=order):
                self.assertEqual(M.parse_date(text, order), want)
        self.assertEqual(M.parse_date('Dec 5', 'dmy', 2026), '2026-12-05')

    def test_parse_time(self):
        cases = {'14:30': 870, '2.30pm': 870, '2pm': 840, '1430': 870, '12am': 0, '12pm': 720, '9:05 a.m.': 545, '25:00': -1, 'noon': -1, '': -1,
                 '2': 120}  # a bare number reads as hours, as in the JavaScript
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(M.parse_time(text), want)
        self.assertEqual((M.fmt_time(870), M.fmt_time12(870), M.fmt_time12(840), M.fmt_time12(0)), ('14:30', '2:30pm', '2pm', '12am'))

    def test_calendar_helpers(self):
        self.assertEqual(M.fmt_date('2026-12-05'), 'Sat 5 Dec')
        self.assertEqual(M.fmt_date('2026-12-05', True), 'Sat 5 Dec 2026')
        self.assertEqual(M.fmt_date('2024-02-29'), 'Thu 29 Feb')
        self.assertEqual(M.fmt_date('nonsense'), 'undefined NaN undefined')
        self.assertEqual(M.add_days('2026-12-28', 7), '2027-01-04')
        self.assertEqual(M.add_days('2028-02-28', 1), '2028-02-29')
        self.assertEqual(M.days_between('2026-10-17', '2026-12-05'), 49)


class ProjectTests(unittest.TestCase):
    def test_errors(self):
        self.assertEqual(M.read_project('{not json'), {'error': 'This is not a Selection night project file (it is not valid JSON).'})
        self.assertEqual(M.read_project('{"app": NaN}'), {'error': 'This is not a Selection night project file (it is not valid JSON).'})
        self.assertEqual(M.read_project('[1, 2]'), {'error': 'This file was not saved by Selection night.'})
        self.assertEqual(M.read_project('{"app": "other"}'), {'error': 'This file was not saved by Selection night.'})
        self.assertEqual(M.read_project('{"app": "selection-night", "version": 2}'), {'error': 'This project was saved by a newer version of Selection night.'})

    def test_defaults_and_filtering(self):
        p = M.read_project(json.dumps({'app': 'selection-night', 'version': 1, 'settings': {'fairness': 70, 'teams': []},
                                       'sources': [{'text': 'in'}, {'text': 5}, None, 'x'], 'manual': [], 'squadText': 12}))['project']
        self.assertEqual(p['settings']['fairness'], 70)
        self.assertEqual(p['settings']['teams'], M.default_settings()['teams'])
        self.assertEqual(p['sources'], [{'text': 'in'}])
        self.assertEqual((p['manual'], p['squadText'], p['history'], p['club']), ([], '12', [], ''))

    def test_round_trip(self):
        state = support.sample_state()
        state['locks'] = {'kofi-mensah': {'slot': 'out'}}
        project = M.make_project(state)
        self.assertEqual(project['app'], 'selection-night')
        back = M.read_project(json.dumps(project))['project']
        for key in ('club', 'settings', 'squadText', 'fixtures', 'locks', 'history'):
            self.assertEqual(back[key], state[key], key)
        self.assertEqual(M.run(back)['selection']['spare'], M.run(state)['selection']['spare'])
        self.assertNotIn('kofi-mensah', M.run(back)['selection']['spare'])


class TextTests(unittest.TestCase):
    def test_norm_and_slug(self):
        self.assertEqual(M.norm('  Se\u00e1n  O\u2019Brien \U0001f3c9 '), 'sean obrien')
        self.assertEqual(M.slug('Se\u00e1n O\u2019Brien'), 'sean-obrien')
        self.assertEqual(M.slug('???'), 'player')

    def test_phone_key(self):
        self.assertEqual(M.phone_key('+44 7700 900779'), '7700900779')
        self.assertEqual(M.phone_key('07700 900779'), '7700900779')
        self.assertEqual(M.phone_key('12345'), '')

    def test_classify_examples(self):
        cases = [('In \U0001f44d', 'in', ''), ('\U0001f44d\U0001f3fe', 'in', ''), ("Can't wait \U0001f525 in", 'in', ''), ("Dave's out", 'out', 'dave'),
                 ('Out sorry lads', 'out', ''), ('50/50, will confirm Thurs', 'maybe', ''), ('What time is kick off?', None, ''),
                 ("in. actually can't make it", 'out', ''), ("in for 2nds, can't do 1sts", 'in', ''), ('<Media omitted>', None, '')]
        for text, status, about in cases:
            with self.subTest(text=text):
                c = M.classify_text(text)
                self.assertEqual((c['status'], c['about']), (status, about))
        self.assertEqual(M.classify_text("in for 2nds, can't do 1sts")['conds'], {'team': 1})
        self.assertEqual(M.classify_text("in. actually can't make it")['cue'], 'changed mind: "can\'t make it"')

    def test_match_name(self):
        players = support.sample_run()['squad']['players']
        self.assertEqual(M.match_name('Hads', players)['id'], 'tom-hadley')
        self.assertEqual(M.match_name('Tom', players)['method'], 'more than one player has this first name')
        self.assertEqual(M.match_name('Matty Okonjo', players), {'id': 'matt-okonjo', 'method': 'short name and surname', 'candidates': []})
        self.assertEqual(M.match_name('Mat Okonjo', players)['method'], 'close spelling')
        self.assertEqual(M.match_name('Ibrahm Sesay', players)['method'], 'close spelling')
        self.assertEqual(M.match_name('Dave', players, {'dave': 'dan-whitcombe'})['method'], 'your earlier choice')


class FixedBehaviourTests(unittest.TestCase):
    """Behaviour of the JavaScript fixes (title rows, proxy replies, second thoughts, list headings and more)."""

    def test_title_row_passed_over(self):
        squad = M.read_squad(support.read_sample('messy', 'squad-export-semicolons.csv'))
        self.assertEqual(squad['columns']['headerRow'], 1)
        self.assertEqual((squad['columns']['map']['name'], squad['columns']['map']['last']), (0, 1))
        self.assertEqual(squad['players'][0]['name'], 'Tom Hadley')
        self.assertIsNone(M.find_columns([['Corvid Park RFC - registered players', '']], M.SQUAD_COLUMNS))

    def test_sentence_openers_are_not_names(self):
        sorry = M.classify_text("Sorry can't make it")
        self.assertEqual((sorry['status'], sorry['about']), ('out', ''))
        self.assertEqual(M.classify_text("and Dave can't make it")['about'], 'dave')
        sam = M.classify_text('put Sam down as a maybe')
        self.assertEqual((sam['status'], sam['about']), ('maybe', 'sam'))

    def test_second_thoughts_ending_in_now(self):
        for text in ("in, actually can't now", "in. Actually can't now"):
            c = M.classify_text(text)
            self.assertEqual((c['status'], c['cue']), ('out', 'changed mind: "can\'t"'))

    def test_negations_late_and_offers(self):
        cases = [('not available', 'out', {}), ('definitely not', 'out', {}), ('in\nbut might be late', 'in', {'late': 'yes'}),
                 ('in. can play prop if needed', 'in', {'offers': [1, 3]}), ('thanks all, team out tonight', None, {}),
                 ('yes in for 2nds or 1sts', 'in', {}), ('maybe, hamstring', 'maybe', {'injured': True}), ('in, arriving 1.30', 'in', {'late': '13:30'})]
        for text, status, conds in cases:
            with self.subTest(text=text):
                c = M.classify_text(text, {'format': 'union15'})
                self.assertEqual((c['status'], c['conds']), (status, conds))
        self.assertIsNone(M.classify_text('in?')['status'])

    def test_list_headings_for_no_reply(self):
        replies = M.read_pasted_list('Not heard from: Jack, Dom\nNo reply: Sam\nNo: Ed')['replies']
        self.assertEqual([(r['sender'], r['status'], r['noReply']) for r in replies],
                         [('Jack', None, True), ('Dom', None, True), ('Sam', None, True), ('Ed', 'out', False)])
        self.assertEqual(M.read_pasted_list(None)['replies'], [])

    def test_team_app_note_carries_conditions(self):
        replies = M.read_reply_table('Member,Response,Responded,Comment\r\nGus Hollins,Accepted,2026-12-02 13:00,Bench only please\r\n'
                                     "Tom Hadley,Accepted,2026-12-03 21:40,can't make it now\r\n")['replies']
        self.assertEqual((replies[0]['status'], replies[0]['conds'], replies[0]['when']), ('in', {'bench': True}, '2026-12-02T13:00'))
        self.assertEqual(replies[1]['status'], 'unclear')

    def test_dates_and_times(self):
        self.assertEqual(M.parse_date('2026-02-30'), '')
        self.assertEqual(M.parse_date('2026-13-01 or 01/12/2026'), '')
        self.assertEqual(M.parse_time('2'), 120)  # a bare number is the hour

    def test_reserved_ids_and_ignored_names(self):
        self.assertEqual(M.slug('Constructor'), 'constructor-p')
        players = M.read_squad('Name,Positions\r\nConstructor,Lock\r\nTom Hadley,Prop\r\n')['players']
        self.assertEqual([p['id'] for p in players], ['constructor-p', 'tom-hadley'])
        text = 'Date,Team,Number,Player,Status\r\n2026-11-28,1st XV,1,Tom Hadley,Started\r\n2026-11-28,1st XV,2,Bob,Started\r\n'
        history = M.read_history(text, players, {'matchFixes': {'bob': '__ignore'}})
        self.assertEqual(history['history'][0]['starters'], [{'n': 1, 'id': 'tom-hadley'}])
        self.assertEqual(history['problems'], [])

    def test_season_record_rows_across_teams(self):
        players = M.read_squad('Name\r\nAl\r\nBo\r\n')['players']
        history = [{'date': '2026-11-28', 'team': '1st XV', 'opponent': 'X', 'starters': [{'n': 1, 'id': 'al'}], 'bench': [], 'available': ['al', 'bo'], 'unavailable': [], 'noReply': []},
                   {'date': '2026-11-28', 'team': '2nd XV', 'opponent': 'Y', 'starters': [{'n': 1, 'id': 'bo'}], 'bench': [], 'available': [], 'unavailable': [], 'noReply': []}]
        self.assertNotIn('Available, not picked', [r[6] for r in M.history_rows(history, players)])

    def test_front_row_shortage_plan(self):
        plan = M.plan_benches(M.get_format('union15'), M.default_settings(), 5)
        self.assertEqual((plan['bench'], plan['frCap']), ([7, 5], [5, 0]))
        self.assertEqual(plan['decisions'][0]['text'], 'Only 5 front-row players are available, which is not enough for every team to put out a trained front row of three, '
                         'so the higher teams take them first (named 22 rather than 23 for the 1st XV). Scrums for the 2nd XV would be uncontested unless more front-row players reply.')

    def test_whatsapp_system_notices(self):
        chat = ('[01/12/2026, 10:00:00] Corvid: \u200eEd added Tom\n[01/12/2026, 10:01:00] Tom: \u200eimage omitted\n'
                '[01/12/2026, 10:02:00] Tom: I left my boots, in for sat\n[01/12/2026, 10:03:00] Club: Messages and calls are end-to-end encrypted.\n')
        wa = M.parse_whatsapp(chat)
        self.assertEqual((wa['system'], [m['sender'] for m in wa['messages']]), (2, ['Tom', 'Tom']))


class SpreadsheetTests(unittest.TestCase):
    """Workbooks, zipped chats and writing a squad list (the browser app's spreadsheet support)."""

    @staticmethod
    def parts(*rel):
        import re
        import zipfile
        pattern = re.compile(r'^xl/(workbook\.xml|_rels/workbook\.xml\.rels|sharedStrings\.xml|styles\.xml|worksheets/[^/]+\.xml)$')
        with zipfile.ZipFile(support.sample_path(*rel)) as z:
            return {n: z.read(n).decode('utf-8') for n in z.namelist() if pattern.match(n)}

    def test_squad_register(self):
        x = M.xlsx_to_rows(self.parts('squad-register.xlsx'))
        self.assertEqual((x['error'], x['sheetName']), ('', 'Registrations'))
        self.assertEqual([(s['name'], s['hidden']) for s in x['sheets']], [('Registrations', False), ('Lookups', True)])
        squad = M.read_squad(M.to_csv(x['rows']))
        self.assertEqual((len(squad['players']), squad['columns']['headerRow']), (60, 1))
        tom = squad['players'][0]
        self.assertEqual((tom['name'], tom['phone'], tom['fr'], tom['rating']), ('Tom Hadley', '7700900879', True, 4))

    def test_forms_export(self):
        x = M.xlsx_to_rows(self.parts('messy', 'forms-export.xlsx'))
        self.assertEqual(x['rows'][1][1:3], ['2026-12-01 08:13', '2026-12-01 08:14'])
        replies = M.read_replies(M.to_csv(x['rows']), {'filename': 'forms-export.xlsx'})['replies']
        self.assertEqual((replies[0]['sender'], replies[0]['when'], replies[0]['status']), ('Dom Achterberg', '2026-12-01T08:14', 'out'))  # completion time

    def test_excel_dates(self):
        self.assertEqual([M.excel_date(v) for v in ('45996', '45996.6875', '61', '0.5', 'abc', '-1')],
                         ['2025-12-05', '2025-12-05 16:30', '1900-03-01', '1899-12-30 12:00', 'abc', '-1'])
        self.assertEqual(M.excel_date('45996', True), '2029-12-06')
        self.assertTrue(M.is_date_format('dd/mm/yyyy') and not M.is_date_format('"Day "0') and not M.is_date_format('General'))

    def test_chat_entry(self):
        self.assertEqual(M.chat_entry(['__MACOSX/_chat.txt', 'Chat/_chat.txt', 'notes.txt']), 'Chat/_chat.txt')
        self.assertEqual(M.chat_entry(['IMG.jpg', 'WhatsApp Chat with Corvid.txt', 'a.txt']), 'WhatsApp Chat with Corvid.txt')
        self.assertEqual(M.chat_entry(['IMG.jpg']), '')

    def test_squad_round_trip_and_new_players(self):
        players = M.read_squad(support.read_sample('squad.csv'))['players']
        again = M.read_squad(M.squad_to_csv(players))['players']
        for key in ('name', 'positions', 'fr', 'rating', 'team', 'role', 'kicker', 'aliases', 'phone', 'injured'):
            self.assertEqual([p[key] for p in again], [p[key] for p in players], key)
        self.assertEqual(M.new_player('  Jo   Bloggs ')['id'], 'jo-bloggs')
        found = M.names_from_replies([{'name': '+44 7700 900779'}, {'name': '~ danny k (2nds)'}, {'name': 'Danny K'}, {'name': 'Ade'}])
        self.assertEqual(found, {'names': ['Danny K', 'Ade'], 'numbers': ['+44 7700 900779']})


class SentTeamTests(unittest.TestCase):
    """Teams marked as sent: the repair after a drop-out and the change message."""

    @classmethod
    def setUpClass(cls):
        cls.state = support.sample_state()
        cls.sent = M.snapshot(support.sample_run()['selection'], '2026-12-03T21:00')

    def repaired(self, manual=None, reasons=None):
        st = dict(self.state, sent=self.sent, manual=manual or {}, reasons=reasons or {})
        r = M.run(st)
        return r, M.change_message(r['selection'], r['squad']['players'], st['fixtures'], st['reasons'])

    def test_snapshot(self):
        self.assertEqual([len(t['starters']) + len(t['bench']) for t in self.sent['teams']], [23, 18])
        self.assertEqual((self.sent['at'], self.sent['format'], self.sent['teams'][0]['starters'][0]), ('2026-12-03T21:00', 'union15', {'n': 1, 'id': 'tom-hadley'}))

    def test_nothing_changed(self):
        r, message = self.repaired()
        self.assertEqual((r['selection']['changes'], r['selection']['withdrawn'], message), ([], [], ''))
        stay = r['selection']['teams'][0]['starters'][0]
        self.assertEqual(stay['parts']['stay'], M.STAY_BONUS)
        self.assertIn('kept from the team sent', stay['reason'])

    def test_a_prop_drops_out(self):
        r, message = self.repaired({'tom-hadley': 'out'}, {'tom-hadley': 'ill'})
        sel = r['selection']
        self.assertEqual(sel['withdrawn'], ['tom-hadley'])
        self.assertEqual(sel['teams'][0]['starters'][0]['id'], 'callum-strachan')
        self.assertTrue(message.startswith('*Change to the 1st XV away at Haddon Moor*\nOut: Tom Hadley (ill)\n1. Callum Strachan, loosehead prop (up from the bench)'))
        kept = {b['id']: b['n'] for b in sel['teams'][0]['bench']}
        self.assertEqual((kept['ollie-brennan'], kept['sione-vake']), (16, 18))  # bench numbers kept

    def test_diff_teams(self):
        sel = copy.deepcopy(support.sample_run()['selection'])
        sel['teams'][0]['starters'][1]['id'] = 'aled-rowlands'
        self.assertEqual(M.diff_teams(self.sent, sel), [{'team': 0, 'n': 2, 'out': 'rhys-pengelly', 'in': 'aled-rowlands'}])

    def test_guarded_names_and_time_cells(self):
        players = M.read_squad(M.to_csv([['Name'], ['-Dan Jones'], ['=Bob']]))['players']
        self.assertEqual([p['name'] for p in players], ['-Dan Jones', '=Bob'])
        self.assertEqual(M.unguard("'+44 7700"), '+44 7700')
        self.assertEqual(M.unguard("'Tom"), "'Tom")
        self.assertEqual((M.excel_date('0.75', False, True), M.excel_date('1.75', False, True)), ('18:00', '1899-12-31 18:00'))
        found = M.names_from_replies([{'name': '~ +44 7700 900779'}, {'name': '07700 900779'}, {'name': '\u202a+44 7700 900123\u202c'}])
        self.assertEqual(found['numbers'], ['+44 7700 900779', '+44 7700 900123'])

    def test_moving_up_costs_the_stay_bonus(self):
        r, message = self.repaired({'jonny-akande': 'out'})
        sel = r['selection']
        self.assertEqual([(c['team'], c['n'], c['out'], c['in']) for c in sel['changes']],
                         [(0, 12, 'jonny-akande', 'cameron-frost'), (0, 22, 'cameron-frost', 'gus-hollins')])
        twelve = sel['teams'][0]['starters'][11]
        self.assertEqual((twelve['parts']['move'], 'stay' in twelve['parts']), (-M.STAY_BONUS, False))
        self.assertTrue(twelve['reason'].startswith('first-choice position, moved since the team was sent'))
        self.assertEqual([b['n'] for b in sel['teams'][0]['bench']], list(range(16, 24)))
        self.assertIn('12. Cameron Frost', message)

    def test_a_2nd_xv_starter_drops_out(self):
        r, message = self.repaired({'ade-ogunleye': 'out'})
        self.assertEqual(r['selection']['changes'], [{'team': 1, 'n': 6, 'out': 'ade-ogunleye', 'in': 'joe-barrowman'}])
        self.assertTrue(message.startswith('*Change to the 2nd XV'))

    def test_score_parts_move(self):
        r = support.sample_run()
        p = {x['id']: x for x in r['squad']['players']}['cameron-frost']
        ctx = {'fmt': M.get_format('union15'), 'settings': M.default_settings(), 'deficits': {}, 'teamOf': {}, 'teamIndex': 0,
               'avail': r['availability']['avail'], 'offers': {}, 'forStart': True}

        def moved(sticky, **changes):
            return M.score_parts(p, 12, dict(ctx, sticky={'cameron-frost': sticky}, **changes)).get('move', 0)
        self.assertEqual(moved({'team': 0, 'slot': 'bench'}), -30)  # off the bench into the team
        self.assertEqual(moved({'team': 1, 'slot': 'pos:12'}), -30)  # up from the 2nd XV
        self.assertEqual(moved({'team': 0, 'slot': 'pos:12'}), 0)  # staying put earns the bonus instead
        self.assertEqual(moved({'team': 0, 'slot': 'pos:13'}), 0)  # across the back line costs nothing
        self.assertEqual(moved({'team': 0, 'slot': 'bench'}, forStart=False), 0)  # staying on the bench
        self.assertEqual(moved({'team': 0, 'slot': 'pos:12'}, teamIndex=1), 0)  # down a team costs nothing

    def test_bench_numbers_close_gaps(self):
        def bench(ids_and_numbers):
            return [{'id': i, 'n': n} for i, n in ids_and_numbers]
        sent = {'teams': [{'bench': bench([('a', 16), ('b', 17), ('c', 18), ('d', 19), ('e', 20)])}]}
        sel = {'format': 'union15', 'teams': [{'bench': bench([('a', 16), ('c', 17), ('e', 18), ('x', 19)])}]}
        M.keep_bench_numbers(sel, sent)
        # e was sent as 20, above the four-man bench, so it takes the first free number like a newcomer.
        self.assertEqual([(b['id'], b['n']) for b in sel['teams'][0]['bench']], [('a', 16), ('e', 17), ('c', 18), ('x', 19)])
        twice = {'teams': [{'bench': bench([('a', 16), ('b', 16), ('c', 40)])}]}
        sel = {'format': 'union15', 'teams': [{'bench': bench([('a', 1), ('b', 2), ('c', 3)])}]}
        M.keep_bench_numbers(sel, twice)
        self.assertEqual([(b['id'], b['n']) for b in sel['teams'][0]['bench']], [('a', 16), ('b', 17), ('c', 18)])


GENERIC_SQUAD = M.to_csv([['Name', 'Positions', 'Front row trained'], ['Lou Loose', 'Loosehead', 'Yes'], ['Hal Hooker', 'Hooker', ''],
                          ['Tim Tight', 'Tighthead', ''], ['Gene Rick', 'Lock', 'Yes'], ['Lenny Lock', 'Lock', ''], ['Larry Lock', 'Lock', ''],
                          ['Fred Flank', 'Flanker', ''], ['Frank Flank', 'Flanker', ''], ['Nate Eight', 'No. 8', ''], ['Sid Scrum', 'Scrum half', ''],
                          ['Fly Half', 'Fly half', ''], ['Cen One', 'Centre', ''], ['Cen Two', 'Centre', ''], ['Wing One', 'Wing', ''],
                          ['Wing Two', 'Wing', ''], ['Full Back', 'Full back', ''], ['Bob Bench', 'Flanker', ''], ['Sam Spare', 'Scrum half', '']])


class GenericFrontRowTests(unittest.TestCase):
    """A player marked front-row trained who lists no front-row position covers any of them."""

    @classmethod
    def setUpClass(cls):
        cls.squad = M.read_squad(GENERIC_SQUAD)
        cls.P = {p['id']: p for p in cls.squad['players']}
        cls.fmt = M.get_format('union15')

    def run_team(self, text=GENERIC_SQUAD, bench=3):
        players = M.read_squad(text)['players']
        st = {'squadText': text, 'settings': dict(M.default_settings(), teams=[{'label': '1st XV', 'bench': bench}]), 'sources': [],
              'manual': {p['id']: 'in' for p in players}, 'fixtures': [], 'history': []}
        return M.run(st)['selection']['teams'][0]

    def test_squad_note(self):
        self.assertEqual([x['text'] for x in self.squad['problems']],
                         ['Gene Rick is marked front-row trained but lists no front-row position, so they count as able to cover any front-row position. '
                          'Add LH, HK or TH to be precise.'])
        self.assertNotIn('front-row trained', ' '.join(x['text'] for x in M.read_squad(GENERIC_SQUAD, {'format': 'sevens'})['problems']))

    def test_covers_and_fit(self):
        gene, lou = self.P['gene-rick'], self.P['lou-loose']
        self.assertTrue(M.generic_fr(gene, self.fmt))
        self.assertFalse(M.generic_fr(lou, self.fmt))
        self.assertEqual([M.covers_fr(gene, n, self.fmt, None) for n in (1, 2, 3)], [True, True, True])
        self.assertEqual([M.covers_fr(lou, n, self.fmt, None) for n in (1, 2, 3)], [True, False, False])
        self.assertTrue(M.covers_fr(lou, 2, self.fmt, [2]))
        self.assertEqual([M.fit_at(gene, n, self.fmt) for n in (1, 2, 3, 4)], [72, 72, 72, 100])

    def test_bench_cover(self):
        t = self.run_team()
        self.assertEqual(([b['id'] for b in t['bench']], [c['title'] for c in t['checks']]), (['gene-rick', 'bob-bench', 'sam-spare'], ['Good to go']))
        self.assertEqual(t['bench'][0]['why'], 'front-row cover')
        # Without him there are only three front-row players, so Law 3.8 allows no replacements at all.
        untrained = self.run_team(GENERIC_SQUAD.replace('Gene Rick,Lock,Yes', 'Gene Rick,Lock,No'))
        self.assertEqual((untrained['bench'], [c['title'] for c in untrained['checks']]), ([], ['Bench not full']))


class WeeksAheadTests(unittest.TestCase):
    """The season's fixture list, the weeks-ahead form, the season calendar and the shout-outs."""

    @classmethod
    def setUpClass(cls):
        cls.R = support.sample_run()
        cls.players = cls.R['squad']['players']
        cls.history = M.read_history(support.read_sample('season-so-far.csv'), cls.players)['history']
        cls.fixtures = M.read_fixture_list(support.read_sample('fixtures.csv'))
        cls.ahead = M.read_ahead(support.read_sample('availability-ahead.csv'), {'today': '2026-11-30'})
        cls.weeks = M.ahead_weeks(cls.players, cls.ahead, M.default_settings(), {'history': cls.history, 'fixtureList': cls.fixtures['fixtures']})

    def test_fixture_list(self):
        fl = self.fixtures['fixtures']
        self.assertEqual((len(fl), self.fixtures['problems']), (12, []))
        self.assertEqual(fl[2], {'date': '2026-12-05', 'team': '1st XV', 'opponent': 'Haddon Moor', 'home': 'away', 'ko': '14:30', 'meet': '',
                                 'venue': 'Haddon Moor RFC, Moor Lane', 'competition': 'League'})
        self.assertEqual([f['date'] for f in fl], sorted(f['date'] for f in fl))
        bad = M.read_fixture_list(M.to_csv([['Date', 'Opponent', 'H/A', 'KO'], ['soon', 'Brayfield', 'H', ''], ['12/12/2026', "'=Brayfield", 'Away', '2.15pm']]))
        self.assertEqual(bad['problems'], [{'row': 2, 'text': 'Row 2: could not read the date "soon".'}])
        self.assertEqual({k: bad['fixtures'][0][k] for k in ('opponent', 'home', 'ko')}, {'opponent': '=Brayfield', 'home': 'away', 'ko': '14:15'})
        self.assertEqual(M.read_fixture_list('Venue,KO\nCorvid Park,14:30\n')['problems'][0]['text'],
                         'A fixture list needs a Date column and an Opponent (or Team) column.')

    def test_fixture_for(self):
        fl, teams = self.fixtures['fixtures'], M.default_settings()['teams']
        self.assertEqual(M.fixture_for(fl, '2026-12-12', '2nd XV', 1, teams)['opponent'], 'Brayfield 2nds')
        self.assertEqual(M.fixture_for([dict(fl[4], team='Firsts')], '2026-12-12', '1st XV', 0, teams)['opponent'], 'Brayfield')
        alone = [{'date': '2026-12-26', 'team': '', 'opponent': 'Vets'}]
        self.assertEqual(M.fixture_for(alone, '2026-12-26', 'Saturday side', 0, teams)['opponent'], 'Vets')
        self.assertIsNone(M.fixture_for(alone, '2026-12-26', '2nd XV', 1, teams))
        self.assertIsNone(M.fixture_for(fl, '2026-12-26', '1st XV', 0, teams))

    def test_season_events_and_calendar(self):
        fl = self.fixtures['fixtures']
        ev = M.season_events(fl, {'club': 'Corvid Park'})
        self.assertEqual(ev[0], {'date': '2026-10-17', 'title': 'Corvid Park 1st XV v Ashby Quay (home)', 'start': 14 * 60 + 30 - 75, 'end': 16 * 60 + 30,
                                 'location': 'Corvid Park', 'description': 'League. Kick-off 14:30. Meet 13:15', 'alarm': 0})
        self.assertEqual(ev[2]['start'], 14 * 60 + 30 - 120)  # away: two hours before kick-off
        seconds = M.season_events(fl, {'team': '2nd xv', 'meetHome': 60, 'meetAway': 90, 'alarm': 1440})
        self.assertEqual((len(seconds), seconds[0]['start'], seconds[0]['alarm']), (6, 14 * 60 - 90, 1440))
        early = M.season_events([{'date': '2026-12-26', 'team': '', 'opponent': 'Vets', 'ko': '00:30', 'meet': ''}, {'date': '2026-12-27', 'meet': '10:00'}])
        self.assertEqual([(e['title'], e['start'], e['end'], e['description']) for e in early],
                         [('Match v Vets', 0, 150, 'Kick-off 00:30. Meet 00:00'), ('Match', 600, -1, 'Meet 10:00')])
        ics = M.make_ics(ev, '20261130T120000Z')
        self.assertEqual(ics.count('BEGIN:VEVENT'), 12)
        self.assertIn('DTSTART;TZID=Europe/London:20261017T131500\r\n', ics)
        self.assertNotIn('\u2014', ics)

    def test_read_ahead(self):
        self.assertEqual([w['date'] for w in self.ahead['weeks']], ['2026-12-12', '2026-12-19', '2027-01-09', '2027-01-16'])
        self.assertEqual((len(self.ahead['rows']), self.ahead['problems']), (57, []))
        kofi = [r for r in self.ahead['rows'] if r['name'] == 'Kofi Mensah'][0]
        self.assertEqual((kofi['statuses'], kofi['note'], kofi['row']), (['in', 'out', 'in', 'in'], 'Away for Christmas from the 18th', 3))
        text = M.to_csv([['Name', 'Sat 19 Dec', 'Sat 2 Jan', 'Notes'], ['Tom Hadley', 'Yes', 'dunno', ''], ['', 'Yes', '', ''],
                         ['tom hadley', 'No', 'Maybe', 'changed'], ['Kofi Mensah', '', 'If needed', '']])
        r = M.read_ahead(text, {'today': '2026-11-30'})
        self.assertEqual([w['date'] for w in r['weeks']], ['2026-12-19', '2027-01-02'])
        self.assertEqual([(x['name'], x['statuses'], x['row']) for x in r['rows']], [('tom hadley', ['out', 'maybe'], 4), ('Kofi Mensah', ['none', 'maybe'], 5)])
        self.assertEqual([x['text'] for x in r['problems']], ['Could not tell what "dunno" means for Tom Hadley on Sat 2 Jan.', 'Row 3 has no name, so it was skipped.'])
        self.assertEqual(M.read_ahead('Email,[12 Dec]\nx@example.com,Yes\n')['problems'][0]['text'], 'Could not find a name column in this file.')
        self.assertTrue(M.read_ahead('Name,Response\nTom,Yes\n')['problems'][0]['text'].startswith('No column in this file names a date'))

    def test_weeks(self):
        w = self.weeks
        self.assertEqual((w['replied'], w['unmatched']), (57, []))
        self.assertEqual([x['verdict'] for x in w['weeks']], ['tight', 'short', 'ok', 'ok'])
        second = w['weeks'][1]
        self.assertEqual(second['text'], '1st XV: 18 named of 23; 2nd XV: no trained front row, short of starters')
        self.assertEqual((second['counts'], second['frIn'], second['expected'], second['placesWanted'], second['frWanted'], second['frShort']),
                         ({'in': 43, 'out': 10, 'maybe': 4, 'unclear': 0, 'none': 3}, 4, 45, 43, 11, 7))
        self.assertEqual([f['opponent'] for f in second['fixtures']], ['Kingsferry', 'Elmswold 2nds'])
        self.assertEqual(w['weeks'][2]['text'], 'Every team can be named in full')

    def test_injury_overrides_the_form(self):
        players = copy.deepcopy(self.players)
        for p in players:
            if p['id'] == 'tom-hadley':
                p.update(injured=True, injuredUntil='2026-12-15')
        w = M.ahead_weeks(players, self.ahead, M.default_settings())
        self.assertEqual([x['counts']['out'] - y['counts']['out'] for x, y in zip(w['weeks'], self.weeks['weeks'])], [1, 0, 0, 0])

    def test_shout_message(self):
        settings = M.default_settings()
        self.assertEqual(M.shout_message(self.weeks['weeks'][1], settings, self.players, self.ahead),
                         '*Sat 19 Dec: 1st XV away at Kingsferry, 2nd XV v Elmswold 2nds (home)*\n'
                         'We need 7 more front-row players to name every team in full. Can anyone else make it?\n'
                         'Not heard from: @Jack, @Connor, @Jake')
        quiet = dict(self.weeks['weeks'][3], playersShort=0, frShort=0, fixtures=[])
        self.assertEqual(M.shout_message(quiet, settings, self.players, {'rows': []}), '*Sat 16 Jan*\nLooking good so far. Please keep your answers up to date.')

    def test_project_keeps_the_texts(self):
        st = dict(support.sample_state(), fixtureListText='Date,Opponent\n', aheadText='Name,[12 Dec]\n')
        made = M.make_project(st)
        self.assertEqual(list(made)[-4:], ['fixtureListText', 'trainingText', 'aheadText', 'history'])
        back = M.read_project(json.dumps(made))['project']
        self.assertEqual((back['fixtureListText'], back['aheadText']), ('Date,Opponent\n', 'Name,[12 Dec]\n'))
        self.assertEqual(M.read_project(json.dumps(dict(made, aheadText=3)))['project']['aheadText'], '')


class TrainingTests(unittest.TestCase):
    """Loop 4: the training register, training in selection and dates without a year."""

    @classmethod
    def setUpClass(cls):
        cls.text = support.read_sample('training-register.csv')
        cls.players = support.sample_run()['squad']['players']

    def run_policy(self, policy, **changes):
        st = support.sample_state(training=True)
        st['settings']['training'] = policy
        st.update(changes)
        return M.run(st)

    def test_sample_register(self):
        reg = M.read_training(self.text, {'today': '2026-12-05'})
        self.assertEqual((reg['layout'], len(reg['marks']), reg['problems']), ('wide', 57 * 6, []))
        self.assertEqual(reg['sessions'], ['2026-11-17', '2026-11-19', '2026-11-24', '2026-11-26', '2026-12-01', '2026-12-03'])
        stats = M.training_stats(self.players, reg, '2026-12-05')
        self.assertEqual(stats['week'], ['2026-12-01', '2026-12-03'])
        self.assertEqual(stats['byId']['tom-hadley'], {'week': 2, 'weekSessions': 2, 'recent': 4, 'recentSessions': 6, 'last': '2026-12-03'})
        self.assertEqual(stats['byId']['seb-lowther']['week'], 0)
        self.assertEqual(M.training_stats(self.players, reg, '')['week'], ['2026-12-01', '2026-12-03'])  # the day after the last session
        self.assertEqual(M.training_stats(self.players, reg, '2027-03-01')['week'], [])

    def test_long_register_and_unreadable_cells(self):
        long = M.to_csv([['Date', 'Name', 'Present'], ['01/12/2026', 'Tom Hadley', 'Y'], ['3 Dec', 'Tom Hadley', ''], ['3 Dec', 'Kofi Mensah', 'no'], ['soon', 'Rhys', 'Y']])
        reg = M.read_training(long, {'today': '2026-12-05'})
        self.assertEqual(reg['layout'], 'long')
        self.assertEqual([m['present'] for m in reg['marks']], [True, True, False])  # a blank Present counts as there
        self.assertEqual(reg['problems'], [{'row': 5, 'text': 'Row 5: needs a name and a readable date.'}])
        wide = M.to_csv([['Name', 'Tue 1 Dec', 'Thu 3 Dec'], ['Tom Hadley', '\u2713', 'maybe'], ['Kofi Mensah', '\u274c', 'inj'], ['Nobody Known', 'Y', 'Y']])
        reg = M.read_training(wide, {'today': '2026-12-05'})
        self.assertEqual([m['present'] for m in reg['marks']], [True, False, False, False, True, True])
        self.assertEqual([x['text'] for x in reg['problems']], ['Could not read "maybe" for Tom Hadley on Thu 3 Dec; counted as not there.'])
        self.assertEqual(M.training_stats(self.players, reg, '2026-12-05')['unmatched'][0]['name'], 'Nobody Known')
        self.assertEqual(M.read_training('Email,Tue 1 Dec\nx,Y\n')['problems'][0]['text'], 'A training register needs a Name column.')

    def test_date_near(self):
        self.assertEqual(M.date_near('Tue 29 Dec', '2027-01-03', 'past'), '2026-12-29')
        self.assertEqual(M.date_near('Sat 2 Jan', '2026-12-28', 'future'), '2027-01-02')
        self.assertEqual(M.date_near('15 Oct', '2026-11-30', 'future'), '2027-10-15')  # more than six weeks gone: next year's
        self.assertEqual(M.date_near('15 Nov', '2026-11-30', 'future'), '2026-11-15')
        self.assertEqual(M.date_near('20 Dec', '2026-12-05', 'past'), '2025-12-20')  # more than a fortnight ahead: last year's
        self.assertEqual(M.date_near('12/12/2030', '2026-12-05', 'past'), '2030-12-12')
        self.assertEqual((M.date_near('1 Jan', '', 'past'), M.date_near('01/01/2027', None)), ('', '2027-01-01'))

    def test_scores_and_reasons_under_each_policy(self):
        for policy, tom, seb in (('ignore', None, None), ('prefer', 15, -10), ('require', None, -60)):
            r = self.run_policy(policy)
            ctx = {'fmt': M.get_format('union15'), 'settings': r['settings'], 'deficits': {}, 'teamOf': {}, 'teamIndex': 0,
                   'avail': r['availability']['avail'], 'offers': {}, 'forStart': True, 'training': r['training']}
            by_id = {p['id']: p for p in self.players}
            with self.subTest(policy=policy):
                self.assertEqual(M.score_parts(by_id['tom-hadley'], 1, ctx).get('train'), tom)
                self.assertEqual(M.score_parts(by_id['seb-lowther'], 6, ctx).get('train'), seb)
        prefer = self.run_policy('prefer')['selection']['teams'][0]['starters'][0]
        self.assertTrue(prefer['reason'].startswith('first-choice position, usual team, trained this week'))
        self.assertEqual(M._reason_parts({'fit': 72, 'fair': 0, 'pull': 0, 'maybe': 0, 'late': 0, 'train': -10}), 'front-row trained, did not train this week')

    def test_require_adds_a_card(self):
        teams = self.run_policy('require')['selection']['teams']
        cards = {c['title']: c for c in teams[1]['checks']}
        self.assertEqual(cards['Picked without training']['text'],
                         'Seb Lowther, Sam Okoro and Alfie Reddan have not trained this week but are needed to fill the squad.')
        self.assertEqual(cards['Picked without training']['level'], 'yellow')
        later = self.run_policy('require', fixtures=[{'date': '2027-03-06'}])
        self.assertNotIn('Picked without training', [c['title'] for t in later['selection']['teams'] for c in t['checks']])

    def test_project_keeps_the_register(self):
        made = M.make_project(support.sample_state(training=True))
        self.assertEqual(M.read_project(json.dumps(made))['project']['trainingText'], self.text)


class FormAnswerTests(unittest.TestCase):
    """Loop 4: the newest form answer, the injury list and the shout-outs."""

    def test_newest_answer_by_timestamp(self):
        form = M.to_csv([['Timestamp', 'Name', '[12 Dec]'], ['02/12/2026 09:00:00', 'Tom Hadley', 'No'], ['01/12/2026 20:15:00', 'Tom Hadley', 'Yes'],
                         ['', 'Kofi Mensah', 'Yes'], ['01/12/2026 10:00', 'Kofi Mensah', 'No']])
        rows = {r['name']: r for r in M.read_ahead(form, {'today': '2026-11-30'})['rows']}
        self.assertEqual((rows['Tom Hadley']['statuses'], rows['Tom Hadley']['when'], rows['Tom Hadley']['row']), (['out'], '2026-12-02T09:00', 2))
        self.assertEqual(rows['Kofi Mensah']['statuses'], ['out'])  # no timestamp to compare: the later row

    def test_dates_near_today(self):
        form = M.to_csv([['Name', 'Sat 19 Dec', 'Sat 2 Jan'], ['Tom Hadley', 'Yes', 'Yes']])
        self.assertEqual([w['date'] for w in M.read_ahead(form, {'today': '2027-01-01'})['weeks']], ['2026-12-19', '2027-01-02'])
        fl = M.read_fixture_list(M.to_csv([['Date', 'Opponent'], ['Sat 17 Oct', 'Ashby Quay']]), {'today': '2026-11-30'})
        self.assertEqual(fl['fixtures'][0]['date'], '2026-10-17')

    def test_injury_without_a_date_and_shout_outs(self):
        players = support.sample_run()['squad']['players']
        ahead = M.read_ahead(support.read_sample('availability-ahead.csv'), {'today': '2026-11-30'})
        res = M.ahead_weeks(players, ahead, M.default_settings())
        harvey = [r for r in ahead['rows'] if r['name'] == 'Harvey Linden'][0]
        self.assertEqual(harvey['statuses'], ['out', 'out', 'in', 'in'])
        self.assertEqual(M.ahead_status([p for p in players if p['id'] == 'harvey-linden'][0], harvey, 2, '2027-01-09'), ('in', {}))
        five = players[:5]
        small = {'weeks': ahead['weeks'], 'rows': [{'name': 'Big T', 'statuses': ['in', 'none', 'in', 'in']}, {'name': 'Kofi Mensah', 'statuses': ['none', 'in', 'in', 'in']}]}
        week = dict(res['weeks'][0], playersShort=0, frShort=0)
        self.assertTrue(M.shout_message(week, M.default_settings(), five, small, {'big t': 'tom-hadley'}).endswith('Not heard from: @Kofi, @Rhys, @Callum, @Sione'))
        self.assertTrue(M.shout_message(week, M.default_settings(), five, small).endswith('Not heard from: @Tom, @Kofi, @Rhys, @Callum, @Sione'))
        short = dict(week, teams=[{'label': 'Firsts', 'red': ['No specialist goalkeeper'], 'named': 16, 'asked': 16, 'yellow': 0}])
        self.assertIn('\nWe are short (Firsts: no specialist goalkeeper). Can anyone help?', M.shout_message(short, M.default_settings(), five, small))


class AuditFixTests(unittest.TestCase):
    """Loops 5 and 6: stale name fixes, timestamps, the assignment search and the reasons."""

    def test_stale_fixes_are_ignored(self):
        players = support.sample_run()['squad']['players']
        fixes = {'ghost player': 'left-the-club', 'big t': 'tom-hadley', 'nobody': '__ignore'}
        self.assertEqual(M.match_name('Ghost Player', players, fixes)['id'], '')
        self.assertEqual(M.match_name('Big T', players, fixes)['id'], 'tom-hadley')
        self.assertEqual(M.match_name('Nobody', players, fixes)['id'], '__ignore')
        reg = M.read_training('Name,Tue 1 Dec\nGhost Player,Y\n', {'today': '2026-12-05'})
        self.assertEqual(M.training_stats(players, reg, '2026-12-05', {'matchFixes': fixes})['unmatched'][0]['name'], 'Ghost Player')

    def test_timestamps(self):
        self.assertEqual([M.parse_stamp(t, 'dmy') for t in ('03/12/2026 17:55:10', '2026-12-03 17:55', '03.12.2026 08:00', '3/12/2026 5.55pm', '03/12/2026', 'soon')],
                         ['2026-12-03T17:55', '2026-12-03T17:55', '2026-12-03T08:00', '2026-12-03T17:55', '2026-12-03T00:00', ''])
        self.assertEqual((M.parse_stamp('12/3/2026 5:55 PM', 'mdy'), M.parse_stamp('12/3/2026 12:30 AM', 'mdy')), ('2026-12-03T17:55', '2026-12-03T00:30'))
        self.assertEqual([M.stamp_order(c) for c in (['12/3/2026', '12/13/2026'], ['3/12/2026', '13/12/2026'], [], ['2026-12-13 10:00'])],
                         ['mdy', 'dmy', 'dmy', 'dmy'])
        table = M.read_reply_table(M.to_csv([['Timestamp', 'Name', 'Response'], ['12/3/2026 5:55 PM', 'Tom', 'Yes'], ['12/13/2026 9:00 AM', 'Kofi', 'No']]))
        self.assertEqual([r['when'] for r in table['replies']], ['2026-12-03T17:55', '2026-12-13T09:00'])

    def test_assignment_with_more_rows_than_columns(self):
        self.assertEqual(M.hungarian([]), [])
        self.assertEqual(M.hungarian([[1], [2], [3]]), [0, -1, -1])
        self.assertEqual(M.hungarian([[4, 1], [2, 3], [1, 1]]), [1, -1, 0])

    def test_next_best_wording_and_spare_training(self):
        sel = support.sample_run()['selection']
        tom = sel['teams'][0]['starters'][0]
        self.assertRegex(tom['reason'], r'; next best [A-Z][a-z]+ [A-Z][a-z]+ \((level on \d+|\d+ to \d+)\)$')
        st = support.sample_state(training=True)
        st['settings']['training'] = 'prefer'
        r = M.run(st)
        self.assertTrue(any('did not train this week' in v for v in r['selection']['spareReasons'].values()))


class LoopSevenTests(unittest.TestCase):
    """Loop 7: replies, hour-only timestamps, manual conditions, benches for later teams and the outside audit."""

    def status(self, text):
        return M.classify_text(text, {'format': 'union15'})

    def test_replies(self):
        cases = {'In. What time are we meeting?': 'in', 'Out, stag do in Bristol': 'out', 'stag do in Bristol': 'out', 'can only do the 2nds': 'in',
                 '2nds only': 'in', 'happy to sit on the bench': 'in', "can't sit on the bench": 'out', 'what time is KO?': None, 'Count me in': 'in'}
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.status(text)['status'], want)
        self.assertEqual(self.status("in, won't get there till 2ish")['conds'].get('late'), '14:00')
        self.assertTrue(self.status("in but can't do 80")['conds'].get('bench'))
        self.assertTrue(self.status('out, calf strain')['conds'].get('injured'))
        self.assertEqual(self.status('happy is in')['about'], '')  # "happy" is not a name

    def test_hour_only_timestamps(self):
        self.assertEqual([M.parse_stamp(t, 'dmy') for t in ('03/12/2026 9am', '03/12/2026 9 p.m.', '03/12/2026 21')],
                         ['2026-12-03T09:00', '2026-12-03T21:00', '2026-12-03T00:00'])

    def test_manual_conditions(self):
        players = support.sample_run()['squad']['players']
        sources = support.sample_run()['sources']
        av = M.build_availability(players, sources, {'manualConds': {'tom-hadley': {'bench': True}, 'finn-galloway': {'late': None}, 'gus-hollins': {'bench': False}}})['avail']
        self.assertEqual((av['tom-hadley']['conds'].get('bench'), 'late' in av['finn-galloway']['conds'], 'bench' in av['gus-hollins']['conds']), (True, False, False))
        made = M.make_project(dict(support.sample_state(), manualConds={'tom-hadley': {'bench': True}}))
        self.assertEqual(M.read_project(json.dumps(made))['project']['manualConds'], {'tom-hadley': {'bench': True}})

    def test_benches_wait_for_later_teams(self):
        st = support.sample_state()
        st['manual'] = {p['id']: 'out' for p in support.sample_run()['squad']['players'][20:42]}
        sel = M.run(st)['selection']
        decision = [d for d in sel['decisions'] if d['kind'] == 'bench-for-starters']
        self.assertEqual(len(decision), 1)
        self.assertIn('so the 2nd XV can start 15 first', decision[0]['text'])
        self.assertEqual(len([s for s in sel['teams'][1]['starters'] if s['id']]), 15)
        plan = M.plan_benches(M.get_format('union15'), M.default_settings(), 0)
        self.assertTrue(plan['decisions'][0]['text'].startswith('No front-row players are available'))

    def test_outside_audit(self):
        folder = os.path.join(support.ROOT, 'tests', 'data', 'harrowgate')
        if not os.path.isdir(folder):
            self.skipTest('the outside audit files are not in tests/data')
        with open(os.path.join(folder, 'harrowgate-squad.csv'), encoding='utf-8', newline='') as f:
            squad = f.read()
        with open(os.path.join(folder, 'WhatsApp Chat with Harrowgate Vale Seniors.txt'), encoding='utf-8', newline='') as f:
            chat = f.read()
        r = M.run({'settings': M.default_settings(), 'squadText': squad, 'sources': [{'label': 'chat', 'kind': 'whatsapp', 'filename': 'chat.txt', 'text': chat}],
                   'fixtures': [{'date': '2026-12-05'}], 'manual': {}, 'matchFixes': {}, 'locks': {}, 'history': []})
        names = {p['id']: p['name'] for p in r['squad']['players']}
        teams = r['selection']['teams']
        self.assertEqual([len([s for s in t['starters'] if s['id']]) for t in teams], [15, 15])
        self.assertIn('Jordan Pike', [names[s['id']] for t in teams for s in t['starters'] if s['id']])


class JavaScriptBehaviourTests(unittest.TestCase):
    def test_math_round(self):
        self.assertEqual([M.js_round(x) for x in (2.5, -2.5, 0.49999999999999994, 1.4, -0.6)], [3, -2, 0, 1, -1])

    def test_number_strings(self):
        self.assertEqual([M.js_string(x) for x in (3, 3.0, 4.5, 1e21, 1e-7, 0.000001, 123456789012.5, None, True)],
                         ['3', '3', '4.5', '1e+21', '1e-7', '0.000001', '123456789012.5', 'null', 'true'])
        self.assertEqual([M.js_number(x) for x in ('', ' 12 ', '0x1A', '1e3', '12px')][:4], [0, 12, 26, 1000])
        self.assertNotEqual(M.js_number('12px'), M.js_number('12px'))
        self.assertEqual(M.js_parse_int(' 16th'), 16)

    def test_utf16_lengths_and_slices(self):
        self.assertEqual(M.u16len('a\U0001f44db'), 4)
        self.assertEqual(M.u16slice('ab\U0001f44dcd', 0, 3), 'ab\ud83d')
        self.assertEqual(M.u16slice('ab\U0001f44dcd', 0, 4), 'ab\U0001f44d')
        self.assertEqual(M.ics_fold('X' * 73 + '\U0001f44d\U0001f44d'), 'X' * 73 + '\r\n \U0001f44d\U0001f44d')  # 75 octets, whole characters
        self.assertEqual(M.ics_fold('\u00e9' * 40), '\u00e9' * 37 + '\r\n ' + '\u00e9' * 3)

    def test_object_key_order(self):
        self.assertEqual(M.js_keys({'b': 1, '10': 2, 'a': 3, '2': 4, '02': 5}), ['2', '10', 'b', 'a', '02'])


if __name__ == '__main__':
    unittest.main()
