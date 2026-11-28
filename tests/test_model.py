"""Unit tests of the Python model: reading, checks, scoring, the plan, charters, evidence and project files."""

import json
import unittest

import helpers as h

m = h.m


def sample():
    return m.read_project(h.sample_text('sample-project.json'))['project']


class ReadingTest(unittest.TestCase):
    def test_survey_export_columns_by_meaning(self):
        r = m.read_ideas(h.sample_text('kettlewick-ideas-form.csv'), 'form.csv')
        self.assertEqual(r['error'], '')
        self.assertEqual(len(r['ideas']), 22)
        self.assertEqual(sorted(x['field'] for x in r['mapping'] if x['field']), sorted(m.FIELD_KEYS))
        third = r['ideas'][2]
        self.assertEqual(third['volume'], [None, 1200, None])
        self.assertEqual(third['errRate'], [None, 5, None], '"1 in 200" is half a mistake per 100')
        self.assertEqual(third['dept'], 'Bakehouse', 'team names are kept as typed')
        self.assertEqual(m.team_group(third['dept']), 'Production', '"Bakehouse" counts as a production team')
        self.assertIn('"getting it wrong"', third['process'], 'quotes inside a quoted field survive')

    def test_messy_export(self):
        r = m.read_ideas(h.sample_text('kettlewick-shop-workshop.csv'), 'messy.csv')
        self.assertEqual(len(r['ideas']), 7)
        self.assertEqual(r['blank'], 3)
        errors = [x['text'] for x in r['messages'] if x['level'] == 'error']
        self.assertEqual(len(errors), 3)
        stock = [x for x in r['ideas'] if 'Stock-take' in x['title']][0]
        self.assertEqual(stock['submitted'], '')
        self.assertIn('\n', h.sample_text('kettlewick-shop-workshop.csv'))
        self.assertEqual(stock['process'], 'Monthly stock-take: count every shelf and the back store by hand. Could AI count from photos?')
        self.assertEqual(stock['errCost'], [2000, 3000, 4000])

    def test_student_table_pasted_from_a_spreadsheet(self):
        r = m.read_ideas(h.sample_text('marrowby-workshop.tsv'), 'pasted table')
        self.assertEqual(r['error'], '')
        self.assertEqual(len(r['ideas']), 9)
        fields = {x['header']: x['field'] for x in r['mapping']}
        self.assertEqual(fields['Times per month'], 'volume')
        self.assertEqual(fields['Share AI could save'], 'share')
        self.assertEqual(fields['Owner'], 'owner')

    def test_columns_chosen_by_hand(self):
        text = 'Colour,Thing,How often\nred,Check the till,30\n'
        self.assertIn('which column holds the ideas', m.read_ideas(text, 'x.csv')['error'])
        r = m.read_ideas(text, 'x.csv', ['', 'title', 'volume'])
        self.assertEqual(r['error'], '')
        self.assertEqual(r['ideas'][0]['title'], 'Check the till')
        self.assertEqual(r['ideas'][0]['volume'], [None, 30, None])
        r2 = m.read_ideas(text, 'x.csv', ['title', 'title', ''])
        self.assertTrue(any('Two columns were set' in x['text'] for x in r2['messages']))

    def test_answers(self):
        self.assertEqual(m.read_volume('about 50 a week')['v'], [None, 217, None])
        self.assertEqual(m.read_volume('twice a day')['v'], [None, 60, None])
        self.assertEqual(m.read_volume('5 to 10')['v'], [5, 8, 10])
        self.assertEqual(m.read_volume('7 or 8')['v'], [7, 8, 8])
        self.assertEqual(m.read_minutes('1.25 hrs')['v'], [None, 750, None])
        self.assertEqual(m.read_minutes('3-4 mins')['v'], [30, 35, 40])
        self.assertEqual(m.read_minutes('ages')['err'], 'not a number')
        self.assertEqual(m.read_share('150%')['err'], 'more than 100%')
        self.assertEqual(m.read_rate('3 out of 40')['v'], [None, 75, None])
        self.assertEqual(m.read_money('about \u00a3300', False, 10000000)['v'], [None, 30000, None])
        self.assertEqual(m.read_money('dunno', False, 10000000)['err'], 'not an amount')
        self.assertEqual(m.yes_no('N/A'), 'unsure')
        self.assertEqual(m.where_category("in the driver's head"), 'paper')

    def test_reading_the_same_export_twice_adds_nothing(self):
        p = m.new_project()
        m.add_ideas(p, m.read_ideas(h.sample_text('kettlewick-ideas-form.csv'), 'a.csv'), '2026-07-27')
        again = m.add_ideas(p, m.read_ideas(h.sample_text('kettlewick-ideas-form.csv'), 'a.csv'), '2026-10-01')
        self.assertEqual(again['added'], [])
        self.assertEqual(again['repeats'], 22)
        self.assertEqual(len(p['imports']), 2)


class ScoringTest(unittest.TestCase):
    def test_value_sums_for_the_order_idea(self):
        p = sample()
        s = m.score_idea(m.find_idea(p, 'I01'), p['settings'])
        # 300 tasks x 25 minutes x 60% saved = 4,500 minutes a month; at 14.20 an hour that is 1,065 pounds a month.
        self.assertEqual(s['drivers']['volume'], [225, 300, 375])
        self.assertEqual(s['drivers']['minutes'], [200, 250, 300])
        self.assertEqual(s['drivers']['share'], [40, 60, 80])
        self.assertEqual(s['monthly']['time'][1], 106500)
        self.assertEqual(s['hoursYear'][1], 900)
        self.assertEqual(s['expected'], m.round_div(s['annual'][0] + 4 * s['annual'][1] + s['annual'][2], 6))
        self.assertFalse(s['governance'])

    def test_flags_and_not_sure_answers(self):
        idea = m.new_idea()
        idea.update({'id': 'I01', 'n': 1, 'title': 'x', 'personal': 'unsure', 'people': 'yes'})
        flags = m.risk_flags(idea)
        self.assertEqual([f['key'] for f in flags], ['personal', 'people'])
        self.assertIn('counted until checked', flags[0]['text'])

    def test_ranking_puts_unvalued_ideas_last_and_explains(self):
        an = m.analyse(sample())
        self.assertEqual(an['scored'][-1]['id'], 'I08')
        self.assertIn('Not ranked with the others yet', an['scored'][-1]['reason'])
        self.assertIn('Behind', an['scored'][1]['reason'])
        ranks = [s['priority'] for s in an['scored'] if s['complete']]
        self.assertEqual(ranks, sorted(ranks, reverse=True))

    def test_weights_change_the_order(self):
        p = sample()
        p['settings']['weights'] = {'value': 100, 'ease': 0, 'speed': 0}
        an = m.analyse(p)
        values = [s['valueScore'] for s in an['scored'] if s['complete']]
        self.assertEqual(values, sorted(values, reverse=True))


class PlanTest(unittest.TestCase):
    def test_sample_plan(self):
        p = sample()
        an = m.analyse(p)
        pf = an['portfolio']
        self.assertEqual([c['id'] for c in pf['chosen']], ['I14', 'I17', 'I05'])
        self.assertLessEqual(pf['weeks'], 16)
        self.assertTrue(pf['proven'])
        why = {x['id']: x['why'] for x in pf['left']}
        self.assertIn('already piloted', why['I01'])
        self.assertIn('not worth piloting as estimated', why['I15'])
        self.assertIn('does not fit next to the pinned ideas', why['I03'])
        self.assertIn('fitting it in means dropping', why['I09'])

    def test_pins_and_exclusions(self):
        p = sample()
        p['round']['pinned'] = ['I03']
        p['round']['excluded'] = ['I05']
        an = m.analyse(p)
        ids = [c['id'] for c in an['portfolio']['chosen']]
        self.assertIn('I03', ids)
        self.assertNotIn('I05', ids)
        self.assertEqual({x['id']: x['why'] for x in an['portfolio']['left']}['I05'], 'left out by you')

    def test_what_more_would_buy(self):
        p = sample()
        an = m.analyse(p)
        more = {(w['kind'], w['change']): w for w in m.what_more(p, an['scored'])}
        self.assertEqual(more[('weeks', 4)]['added'], ['I09'])
        self.assertEqual(more[('weeks', 4)]['dropped'], ['I17'])
        self.assertTrue(more[('weeks', 4)]['text'].startswith('With 4 more people-weeks: add Supplier invoice matching and drop Replying to online reviews'))
        self.assertEqual(more[('budget', 100000)]['text'], 'With \u00a31,000 more budget: the plan would not change.')
        self.assertEqual(more[('weeks', -4)]['dropped'], ['I17'])
        self.assertEqual(p['round']['capacity'], 16, 'the what-ifs leave the round as it was')

    def test_charter_checks(self):
        p = sample()
        an = m.analyse(p)
        by = {c['ideaId']: c for c in an['drafts']}
        checks = [k['text'] for k in m.charter_checks(by['I17'], m.from_iso('2026-11-28'))]
        self.assertIn('At about 90 tasks a month, 2 weeks of baseline gives about 42 tasks to time, fewer than the 138 needed. Make the baseline 7 weeks, or accept a wider interval.', checks)
        self.assertTrue(any(t.startswith('Book the governance review') for t in checks))
        self.assertEqual(m.charter_checks(by['I14'], m.from_iso('2026-11-28')), [])
        late = [k['text'] for k in m.charter_checks(by['I14'], m.from_iso('2027-01-05'))]
        self.assertEqual(late, ['The baseline would have started on 28 Dec 2026, which has passed. Start the pilot on Mon 25 Jan 2027 or later.'])
        c = dict(by['I14'])
        c['pilotUsers'] = 2
        c['owner'] = 'To be agreed'
        texts = [k['text'] for k in m.charter_checks(c, m.from_iso('2026-11-28'))]
        self.assertTrue(texts[0].startswith('Name an owner'))
        self.assertIn('With 2 pilot users, adoption can only be 0%, 50% or 100%', texts[1])

    def test_flagged_ideas_can_be_left_out(self):
        p = sample()
        p['round']['includeFlagged'] = False
        an = m.analyse(p)
        for c in an['portfolio']['chosen']:
            self.assertFalse(an['byId'][c['id']]['governance'])

    def test_search_matches_brute_force(self):
        import itertools
        import random
        rng = random.Random(3)
        for _ in range(80):
            items = [{'obj': rng.randint(0, 90), 'weeks': rng.randint(1, 8), 'spend': rng.randint(0, 4) * 10000} for _ in range(rng.randint(0, 9))]
            items.sort(key=lambda x: -x['obj'])
            cap, bud, mx = rng.randint(0, 18), rng.randint(0, 5) * 10000, rng.randint(0, 4)
            best = 0
            for k in range(0, len(items) + 1):
                for combo in itertools.combinations(items, k):
                    if len(combo) <= mx and sum(c['weeks'] for c in combo) <= cap and sum(c['spend'] for c in combo) <= bud:
                        best = max(best, sum(c['obj'] for c in combo))
            self.assertEqual(m.search_best(items, cap, bud, mx)['obj'], best)


class CharterAndEvidenceTest(unittest.TestCase):
    def test_charter_numbers(self):
        p = sample()
        an = m.analyse(p)
        c = an['drafts'][0]
        self.assertEqual(c['ideaId'], 'I14')
        # The sample size gives power to show the saving clears the minimum if it is near the target.
        gap = max(5, c['target'] - c['minimum'])
        self.assertEqual(c['samples'], max(20, m.ceil_div(1237 * 40 * 40, 100 * gap * gap)))
        self.assertEqual(c['review'], m.iso(m.from_iso(c['start']) + 7 * c['weeks'] + 7))
        md = m.charter_markdown(c, 'Kettlewick Bakehouse')
        self.assertTrue(md.startswith('# Pilot charter: Staff handbook questions\n'))
        self.assertIn('**Kettlewick Bakehouse** \u00b7 HR \u00b7 Idea I14 \u00b7 Draft, not yet agreed', md)

    def test_verdicts_on_the_sample(self):
        p = sample()
        a = m.judge_pilot(m.find_pilot(p, 'I01'))
        b = m.judge_pilot(m.find_pilot(p, 'I19'))
        self.assertEqual(a['verdict'], 'scale')
        self.assertEqual(b['verdict'], 'extend')
        self.assertGreaterEqual(a['saving']['lo'], m.find_pilot(p, 'I01')['minimum'] * 100)
        self.assertLess(b['saving']['lo'], m.find_pilot(p, 'I19')['minimum'] * 100)
        self.assertGreater(b['saving']['hi'], m.find_pilot(p, 'I19')['minimum'] * 100)
        self.assertEqual(len(a['log']['excluded']), 2)
        self.assertTrue(any('31/09/2026' in x for x in a['log']['messages']))
        self.assertGreater(a['value']['netPoint'], 0)

    def test_sales_pilot(self):
        p = sample()
        an = m.analyse(p)
        c = [x for x in an['drafts'] if x['ideaId'] == 'I05'][0]
        self.assertEqual(c['measure'], 'sales')
        self.assertEqual(c['samples'], 14 * c['pilotUsers'])
        m.agree_pilot(p, an, 'I05', '2026-12-01')
        pl = m.find_pilot(p, 'I05')
        pl['evidence']['saleslog'] = {'name': 's.csv', 'text': h.sample_text('example-upsell-sales-log.csv')}
        v = m.judge_pilot(pl)
        self.assertEqual(v['measure'], 'sales')
        self.assertIn(v['verdict'], ('scale', 'extend', 'stop'))
        # The difference in differences: the pilot sites' change less the comparison sites' change.
        lg = v['sales']
        did = (m.mean_of(lg['pilotAfter']) - m.mean_of(lg['pilotBefore'])) - (m.mean_of(lg['controlAfter']) - m.mean_of(lg['controlBefore']))
        self.assertEqual(v['saving']['point'], m.rnd(did))
        self.assertEqual(v['time']['controlChange'], m.rnd(m.mean_of(lg['controlAfter']) - m.mean_of(lg['controlBefore'])))
        md = m.charter_markdown(pl, 'Kettlewick Bakehouse')
        self.assertIn('**Minimum worthwhile result:** ' + m.gbp_pence(pl['salesMinimum']) + ' more a site a day', md)
        e = m.decide(p, 'I05', v['verdict'], '2027-03-01', 'Rhona', '')
        self.assertEqual(e['measure'], 'sales')
        self.assertIn('GBP a site a day', m.decisions_csv(p))

    def test_stop_when_mistakes_are_clearly_up(self):
        p = sample()
        pl = m.find_pilot(p, 'I19')
        rows = ['Date,Phase,Minutes,Mistake?']
        for i in range(60):
            rows.append('2026-09-1%d,Baseline,6,%s' % (i % 9, 'yes' if i < 2 else 'no'))
            rows.append('2026-10-1%d,Pilot,4,%s' % (i % 9, 'yes' if i < 20 else 'no'))
        pl['evidence'] = {'timelog': {'name': 'x.csv', 'text': '\n'.join(rows)}, 'errorlog': None, 'usage': None}
        v = m.judge_pilot(pl)
        self.assertEqual(v['verdict'], 'stop')
        self.assertIn('Mistakes are clearly up', v['reasons'][0])

    def test_final_review_after_an_extension(self):
        p = sample()
        m.decide(p, 'I19', 'extend', '2026-11-28', 'Grace', '')
        v = m.judge_pilot(m.find_pilot(p, 'I19'))
        self.assertIn(v['verdict'], ('scale', 'stop'))
        self.assertIn('after the one extension', v['reasons'][0])

    def test_mistakes_log_and_usage_export(self):
        c = {'ideaId': 'I02', 'start': '2026-09-07', 'weeks': 6, 'extendWeeks': 4, 'extensions': 0, 'baselineWeeks': 2, 'review': '2026-10-26', 'pilotUsers': 4}
        el = m.read_error_log('Week commencing,Phase,Orders checked,Mistakes\n31/08/2026,Before,120,9\n14/09/2026,,100,3\nbad,row,x,y\n', c)
        self.assertEqual(el['before'], {'tasks': 120, 'errors': 9})
        self.assertEqual(el['after'], {'tasks': 100, 'errors': 3})
        self.assertEqual(len(el['messages']), 1)
        us = m.read_usage('Date,User,Uses\n2026-10-10,ann,2\n2026-10-15,bo,1\n2026-09-08,cat,4\n2026-10-15,ann,0\n,dev,1\n', c)
        self.assertEqual(us['users'], 3)
        self.assertEqual(us['active'], 2)
        self.assertEqual(us['adoption'], 50)
        self.assertEqual(len(us['messages']), 1)

    def test_ics_is_valid_for_a_calendar_reader(self):
        try:
            import icalendar
        except ImportError:
            self.skipTest('the icalendar library is not installed')
        p = sample()
        an = m.analyse(p)
        cal = icalendar.Calendar.from_ical(m.ics_file(an['drafts'] + p['pilots'], m.from_iso('2026-11-28')))
        events = [e for e in cal.walk('VEVENT')]
        self.assertEqual(len(events), 10, 'three events for each draft and the overdue review; nothing for the decided pilot')
        self.assertTrue(any(str(e['SUMMARY']).startswith('Overdue review: Draft replies to customer emails') for e in events))
        self.assertTrue(all(e.decoded('DTSTART') >= __import__('datetime').date(2026, 11, 28) for e in events), 'nothing in the past')


class NextQuarterTest(unittest.TestCase):
    def test_changes_since_the_august_checkpoint(self):
        p = sample()
        an = m.analyse(p)
        ch = m.changes_since(p, an)
        self.assertEqual(ch['since'], '2026-08-14')
        self.assertEqual([x['id'] for x in ch['newIdeas']], ['I30', 'I31', 'I32', 'I33'])
        self.assertEqual(ch['moved'], [], 'new ideas pushing others down are not counted as moves')
        self.assertEqual([x['id'] for x in ch['decided']], ['I01'])
        text = m.changes_text(ch)
        self.assertTrue(text[0].startswith('4 new ideas since 14 Aug 2026'))
        m.take_snapshot(p, an, m.from_iso('2026-11-28'))
        self.assertEqual(m.changes_text(m.changes_since(p, m.analyse(p))), ['Nothing has changed since the save on 28 Nov 2026.'])

    def test_a_real_move_is_reported(self):
        p = sample()
        m.take_snapshot(p, m.analyse(p), m.from_iso('2026-11-28'))
        m.find_idea(p, 'I27')['volume'] = [None, 400, None]
        ch = m.changes_since(p, m.analyse(p))
        self.assertEqual(ch['moved'][0]['id'], 'I27')
        self.assertLess(ch['moved'][0]['to'], ch['moved'][0]['from'])

    def test_the_november_export_adds_only_new_responses(self):
        imports = sample()['imports']
        self.assertEqual(imports[-1]['name'], 'kettlewick-ideas-november.csv')
        self.assertEqual((imports[-1]['added'], imports[-1]['repeats']), (4, 22))


class AuditTest(unittest.TestCase):
    """Loop 6: each test here is a bug found by feeding the model odd, malformed and very large files."""

    def test_during_and_other_phase_words(self):
        for w in ('During', 'during pilot', 'In pilot', 'Live', 'AI-assisted', 'new process', 'Pilot', 'after'):
            self.assertEqual(m.phase_of(w), 'after', w)
        for w in ('Before', 'Baseline', 'old way', 'Usual', 'normal', 'existing process', 'as is', 'without'):
            self.assertEqual(m.phase_of(w), 'before', w)
        log = m.read_time_log('Phase,Minutes\n' + 'before,10\nduring,6\n' * 5, m.find_pilot(sample(), 'I19'), 'x.csv')
        self.assertEqual((len(log['before']), len(log['after'])), (5, 5))

    def test_unclosed_quote_is_reported(self):
        r = m.read_ideas('Idea,Team\n"Open quote,Shops\nNext idea,HR\n', 'q.csv')
        self.assertEqual(len(r['ideas']), 1)
        self.assertIn('quote mark opened on row 2 is never closed', r['messages'][0]['text'])
        self.assertEqual(m.read_table('a,b\n"x,y\n')['unclosed'], 2)
        self.assertEqual(m.read_table('a,b\n"x",y\n')['unclosed'], 0)

    def test_decimal_comma(self):
        self.assertEqual(m.read_minutes('12,5')['v'], [None, 125, None])
        self.assertEqual(m.read_volume('1,250')['v'], [None, 1250, None])
        self.assertEqual(m.read_money('\u00a31,50', False, 10000000)['v'], [None, 150, None])

    def test_csv_cells_that_could_run_as_formulas(self):
        self.assertEqual(m.to_csv([['-3', '-4.1%', '-cmd', '-', '-2+3', '=1', '@x', '+1', 'ok']]), "-3,-4.1%,'-cmd,-,'-2+3,'=1,'@x,'+1,ok\r\n")

    def test_the_tray_holds_at_most_5000_ideas(self):
        text = 'Idea,Team\n' + ''.join('Idea number %d,Shops\n' % i for i in range(5003))
        p = m.new_project()
        add = m.add_ideas(p, m.read_ideas(text, 'big.csv'), '2026-11-28')
        self.assertEqual((len(add['added']), add['capped']), (5000, 3))
        self.assertIn('3 more ideas from big.csv were not added', add['messages'][-1])
        self.assertEqual(len(m.analyse(p)['scored']), 5000)

    def test_what_if_cache_gives_the_same_plans(self):
        p = sample()
        a = m.analyse(p)
        cache = {}
        first = m.choose_portfolio(p, a['scored'], explain=False, cache=cache)
        self.assertEqual(first, m.choose_portfolio(p, a['scored'], explain=False))
        self.assertEqual(m.choose_portfolio(p, a['scored'], explain=False, cache=cache), first)


class ProjectFileTest(unittest.TestCase):
    def test_round_trip_is_byte_identical(self):
        text = h.sample_text('sample-project.json')
        r = m.read_project(text)
        self.assertEqual(r['messages'], [])
        self.assertEqual(m.project_json(r['project'], m.from_iso('2026-11-28')), text)

    def test_damaged_files(self):
        self.assertIsNone(m.read_project('{oops')['project'])
        self.assertIsNone(m.read_project('NaN')['project'])
        r = m.read_project(json.dumps({'app': 'x', 'ideas': [{'id': 'I3', 'process': 'counting the float at close'}]}))
        self.assertIn('not saved by Proof of value', r['messages'][0])
        self.assertEqual(r['project']['ideas'][0]['title'], 'counting the float at close')


if __name__ == '__main__':
    unittest.main()


class ReviewTest(unittest.TestCase):
    """Loop 7: the independent review's findings, one test each (the agreement tests check the browser gives the same)."""

    def test_agreed_pilots_use_up_the_round(self):
        p = sample()
        a = m.analyse(p)
        for _ in range(6):
            if not a['drafts']:
                break
            m.agree_pilot(p, a, a['drafts'][0]['ideaId'], '2026-11-28')
            a = m.analyse(p)
            pf = a['portfolio']
            self.assertLessEqual(pf['weeks'] + pf['committedWeeks'], p['round']['capacity'])
            self.assertLessEqual(len(pf['chosen']) + len(pf['committed']), p['round']['maxPilots'])
        self.assertEqual(len(a['portfolio']['committed']), 3)
        self.assertEqual(a['portfolio']['chosen'], [])

    def test_merged_rows_are_not_new_next_quarter(self):
        p = m.new_project()
        text = 'Idea,Your name,Team,What task today\nChase clients,Ann Lee,Bookkeeping,Emailing clients\nChasing clients,Bob Hale,Bookkeeping,Emailing clients again\n'
        m.add_ideas(p, m.read_ideas(text, 'q1.csv'), '2027-01-25')
        m.merge_ideas(p, 'I01', 'I02')
        again = m.read_project(m.project_json(p, m.from_iso('2027-01-25')))['project']
        add = m.add_ideas(again, m.read_ideas(text, 'q1.csv'), '2027-04-25')
        self.assertEqual((len(add['added']), add['repeats']), (0, 2))

    def test_rates_say_where_they_come_from(self):
        s = m.default_settings()
        self.assertEqual(m.rate_for(s, 'Payroll'), {'pence': 2350, 'source': 'like', 'like': 'Finance'})
        self.assertEqual(m.rate_for(s, 'Tax')['source'], 'default')

    def test_a_task_too_rare_to_time_is_left_out(self):
        p = m.new_project()
        p['round']['start'] = '2027-02-01'
        m.add_ideas(p, m.read_ideas('Idea,Team,Times a month,Minutes each,How much could AI save?\nYear-end pack,Partners,6,240,About a quarter to a half\n', 'x.csv'), '2027-01-01')
        left = m.analyse(p)['portfolio']['left'][0]
        self.assertTrue(left['why'].startswith('cannot be measured in a sensible time'))
