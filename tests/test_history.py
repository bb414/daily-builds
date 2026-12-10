"""Tests of the companion's own commands: history, rebuild, merge and weekly.

Small hand-made folders where the answer can be worked out by hand, plus the
sample data, where a rebuilt week must match the real export for that week.
"""

import collections
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, 'companion'))

from whatmoved import cli  # noqa: E402
from whatmoved import history as hist  # noqa: E402
from whatmoved import merge as merging  # noqa: E402
from whatmoved import model as wm  # noqa: E402
from whatmoved import rebuild as rb  # noqa: E402
from whatmoved.files import load_paths, read_agreed  # noqa: E402

SAMPLE = os.path.join(ROOT, 'data', 'sample')
HEADER = 'Deal ID,Deal Name,Company,Owner,Stage,Amount,Close Date\n'


def run_cli(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main(list(args))
    return code, out.getvalue(), err.getvalue()


def write(folder, name, text):
    path = os.path.join(folder, name)
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)
    return path


def read(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        return f.read()


def sample_text(*parts):
    with open(os.path.join(SAMPLE, *parts), 'rb') as f:
        return f.read().decode('utf-8')


# ------------------------------------------------------------ a small history

def deal(i, stage, close='2026-06-26', amount=1000):
    return '%d,Deal %d,Company %d,Ann Lee,%s,%d,%s\n' % (i, i, i, stage, amount, close)


# Eight deals start at Proposal; by the last export five have been won, three
# lost and one (deal 9, which started at Lead) is still open there.
WEEKS = {
    '2026-06-15': [deal(i, 'Proposal') for i in range(1, 9)] + [deal(9, 'Lead', '2026-06-30'),
                                                                deal(10, 'Negotiation', '2026-06-29', 2000)],
    '2026-06-22': [deal(i, 'Closed won', '2026-06-19') for i in (1, 2, 3)] + [deal(i, 'Closed lost') for i in (4, 5)]
    + [deal(i, 'Proposal') for i in (6, 7, 8)] + [deal(9, 'Proposal', '2026-06-30'), deal(10, 'Negotiation', '2026-06-29', 2000)],
    '2026-06-29': [deal(i, 'Closed won', '2026-06-19') for i in (1, 2, 3)] + [deal(i, 'Closed lost') for i in (4, 5, 7)]
    + [deal(6, 'Closed won'), deal(8, 'Negotiation'), deal(9, 'Proposal', '2026-06-30'),
       deal(10, 'Closed won', '2026-06-29', 2000)],
    '2026-07-06': [deal(i, 'Closed won', '2026-06-19') for i in (1, 2, 3)] + [deal(i, 'Closed lost') for i in (4, 5, 7)]
    + [deal(6, 'Closed won'), deal(8, 'Closed won', '2026-07-03'), deal(9, 'Proposal', '2026-07-31'),
       deal(10, 'Closed won', '2026-06-29', 2000)],
}


def small_folder(tmp):
    folder = os.path.join(tmp, 'exports')
    os.makedirs(folder)
    for day, rows in WEEKS.items():
        write(folder, 'deals-%s.csv' % day, HEADER + ''.join(rows))
    return folder


def small_history(tmp, settings=None):
    files = load_paths([small_folder(tmp)], [])
    return hist.run(files, settings or {'window': {'mode': 'quarter'}, 'fyStart': 1}, os.path.join(tmp, 'out'))


class StageRateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.res = small_history(cls.tmp.name)
        cls.rates = {x['name']: x for x in cls.res['rates']}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_deals_are_threaded_through_every_export(self):
        threads = hist.thread_deals(self.res['dated'], 0.75)
        self.assertEqual(len(threads), 10)
        self.assertTrue(all(len(t) == 4 for t in threads))

    def test_outcomes_and_win_rate(self):
        p = self.rates['Proposal']
        self.assertEqual((p['deals'], p['won'], p['lost'], p['open'], p['gone']), (9, 5, 3, 1, 0))
        self.assertEqual(p['winRate'], 5 / 8)
        self.assertEqual(p['reachedNext'], 1 / 9)  # only deal 8 went on to Negotiation
        self.assertEqual(p['medianDaysInStage'], 0)

    def test_too_few_closed_leaves_the_rate_out(self):
        self.assertIsNone(self.rates['Negotiation']['winRate'])
        self.assertEqual(self.rates['Lead']['reachedNext'], 1)
        self.assertEqual([x['name'] for x in self.res['rates']], ['Lead', 'Proposal', 'Negotiation'])

    def test_stage_rates_file_is_what_the_app_imports(self):
        text = read(os.path.join(self.tmp.name, 'out', 'stage-rates.json'))
        doc = json.loads(text)
        self.assertEqual(list(doc), ['app', 'kind', 'made', 'from', 'to', 'stages'])
        self.assertEqual((doc['app'], doc['kind'], doc['made'], doc['from'], doc['to']),
                         ('what-moved', 'stage-rates', '2026-07-06', '2026-06-15', '2026-07-06'))
        self.assertEqual(list(doc['stages'][1]), ['name', 'winRate', 'deals', 'won', 'lost', 'open', 'reachedNext',
                                                  'medianDaysInStage'])
        self.assertNotIn('winRate', doc['stages'][0])
        self.assertEqual(wm.read_rates_file(text), [{'name': 'Proposal', 'prob': 0.625, 'deals': 9}])

    def test_rates_learned_before_a_date_ignore_later_exports(self):
        early = {x['name']: x for x in hist.stage_rates(hist.thread_deals(self.res['dated'], 0.75), self.res['r']['stages'],
                                                        before='2026-06-29')}
        p = early['Proposal']
        self.assertEqual((p['won'], p['lost'], p['open'], p['winRate']), (3, 2, 4, 0.6))
        nothing = hist.stage_rates([], self.res['r']['stages'], before='2026-01-01')
        self.assertTrue(all(x['deals'] == 0 and x['winRate'] is None for x in nothing))


class BacktestTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.res = small_history(cls.tmp.name)
        cls.q2 = cls.res['backtest'][0]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_only_windows_that_have_ended(self):
        self.assertEqual([t['window']['label'] for t in self.res['backtest']], ['Q2 2026'])
        self.assertEqual([x['date'] for x in self.q2['rows']], ['2026-06-15', '2026-06-22', '2026-06-29'])

    def test_actual_is_what_was_won_with_a_close_date_in_the_window(self):
        self.assertEqual(self.q2['actual'], 600000)  # deals 1, 2, 3, 6 and 10; deal 8 closed in July

    def test_no_peeking(self):
        first, last = self.q2['rows'][0], self.q2['rows'][-1]
        self.assertEqual(first['values']['learned'], first['values']['weighted'])  # nothing learned yet
        self.assertEqual(last['values']['weighted'], 600000 + 75000 + 50000)
        self.assertEqual(last['values']['learned'], 600000 + 75000 + 60000)  # Proposal learned at 60%
        self.assertEqual(last['errors']['learned'], 135000)

    def test_verdict_names_the_closest_line(self):
        mean = self.q2['meanError']
        self.assertEqual(self.q2['closest'], min(mean, key=mean.get))
        self.assertIn(dict(hist.LINES)[self.q2['closest']] + ' was closest', self.q2['verdict'])

    def test_files(self):
        out = os.path.join(self.tmp.name, 'out')
        self.assertEqual(sorted(os.listdir(out)), ['backtest.csv', 'close-dates.csv', 'report.html', 'stage-rates.csv',
                                                   'stage-rates.json', 'weeks.csv'])
        weeks = read(os.path.join(out, 'weeks.csv')).split('\r\n')
        self.assertTrue(weeks[0].startswith('From,To,Own window,Own window: start,Own window: new,'))
        self.assertIn('Fixed window (Q3 2026): start', weeks[0])
        self.assertEqual([line.split(',')[:3] for line in weeks[1:4]],
                         [['2026-06-15', '2026-06-22', 'Q2 2026'], ['2026-06-22', '2026-06-29', 'Q2 2026'],
                          ['2026-06-29', '2026-07-06', 'Q3 2026']])
        close_dates = read(os.path.join(out, 'close-dates.csv'))
        self.assertIn('\r\nTotal,', close_dates)
        backtest = read(os.path.join(out, 'backtest.csv'))
        self.assertIn('Q2 2026,2026-04-01,2026-06-30,2026-06-29,6000.00,', backtest)
        self.assertIn(self.q2['verdict'], backtest)

    def test_report_is_self_contained(self):
        page = read(os.path.join(self.tmp.name, 'out', 'report.html'))
        self.assertTrue(page.startswith('<!doctype html>'))
        for outside in ('http://', 'https://', '<script', '<link', '@import', 'url('):
            self.assertNotIn(outside, page)
        self.assertEqual(page.count('<svg viewBox'), 2)
        for colour in ('#0f1c16', '#172a21', '#e7efe9', '#a8bcb1', '#7fc3ec', '#e9d25a', '#6ad49c', '#f07a80'):
            self.assertIn(colour, page)
        self.assertIn('Proposal</b>: 63%', page)
        self.assertIn('Actually won in the window: <strong>£6,000</strong>', page)
        self.assertIn('Value in GBP', page)
        self.assertNotIn('\u2014', page)

    def test_month_windows(self):
        with tempfile.TemporaryDirectory() as tmp:
            res = small_history(tmp, {'window': {'mode': 'month'}, 'fyStart': 1})
            self.assertEqual([t['window']['label'] for t in res['backtest']], ['June 2026'])
            self.assertEqual(res['weeks'][-1]['ownLabel'], 'July 2026')


class HistorySampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = os.path.join(cls.tmp.name, 'history')
        cls.code, cls.stdout, cls.stderr = run_cli('history', os.path.join(SAMPLE, 'weekly'), '--targets',
                                                   os.path.join(SAMPLE, 'targets-2026-q4.csv'), '--out', cls.out)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_command_runs(self):
        self.assertEqual(self.code, 0, self.stderr)
        self.assertIn('History of 28 exports, 1 Jun 2026 to 7 Dec 2026.', self.stdout)
        self.assertIn('Back-test Q3 2026: ', self.stdout)

    def test_sample_stage_rates(self):
        doc = json.loads(read(os.path.join(self.out, 'stage-rates.json')))
        names = [s['name'] for s in doc['stages']]
        self.assertEqual(names, ['Appointment scheduled', 'Qualified to buy', 'Presentation scheduled',
                                 'Decision maker bought-in', 'Contract sent'])
        rates = [s['winRate'] for s in doc['stages']]
        self.assertEqual(rates, sorted(rates))  # later stages win more often
        for s in doc['stages']:
            self.assertGreaterEqual(s['deals'], s['won'] + s['lost'] + s['open'])
        self.assertEqual(len(wm.read_rates_file(json.dumps(doc))), 5)

    def test_sample_weeks_balance(self):
        rows = read(os.path.join(self.out, 'weeks.csv')).strip().split('\r\n')
        self.assertEqual(len(rows), 28)  # a header and 27 weeks
        for line in rows[1:]:
            cells = [float(x) for x in line.split(',')[3:15]]
            start, flows, end = cells[0], cells[1:10], cells[10]
            signs = [wm.FLOW_SIGN[f] for f in wm.FLOW_ORDER]
            self.assertAlmostEqual(start + sum(s * v for s, v in zip(signs, flows)), end, places=2)

    def test_sample_backtest_covers_q2_and_q3(self):
        text = read(os.path.join(self.out, 'backtest.csv'))
        self.assertIn('Q2 2026,2026-04-01,2026-06-30,average error', text)
        self.assertIn('Q3 2026,2026-07-01,2026-09-30,average error', text)
        self.assertNotIn('Q4 2026', text)


# ------------------------------------------------------------ rebuild

HISTORY = (
    'Opportunity ID,Opportunity Name,Account Name,Opportunity Owner,Edit Date,Stage,Amount,Close Date,Created Date\n'
    'A1,Alpha,Alpha Ltd,Ann,01/12/2026 10:00,Proposal,"£1,000",31/12/2026,01/12/2026 10:00\n'
    'A2,Beta,Beta Ltd,Bob,02/12/2026 09:00,Lead,500,15/01/2027,02/12/2026 09:00\n'
    'A1,Alpha,Alpha Ltd,Ann,03/12/2026 11:00,Negotiation,1200,31/12/2026,01/12/2026 10:00\n'
    'A2,Beta,Beta Ltd,Bob,04/12/2026 12:00,Deleted,500,15/01/2027,02/12/2026 09:00\n'
    'A3,Gamma,Gamma Ltd,Cy,07/12/2026 09:00,Lead,700,20/01/2027,07/12/2026 09:00\n'
    'A1,Alpha,Alpha Ltd,Dee,08/12/2026 10:00,Closed won,1200,08/12/2026,01/12/2026 10:00\n'
)


class RebuildTests(unittest.TestCase):
    def history(self, text=HISTORY):
        return rb.read_history({'name': 'h.csv', 'text': text})

    def test_parse_stamp(self):
        cases = [('07/02/2026 09:41', None, '2026-02-07 09:41:00'), ('2026-12-07T10:15:30Z', None, '2026-12-07 10:15:30'),
                 ('12/31/2026 3:05 PM', 'mdy', '2026-12-31 15:05:00'), ('46363.75', None, '2026-12-07 18:00:00'),
                 ('7.12.2026 09.41', None, '2026-12-07 09:41:00'), ('7 Dec 2026', None, '2026-12-07 00:00:00'),
                 ('Monday, 7 December 2026 12:00 AM', None, '2026-12-07 00:00:00')]
        for raw, order, want in cases:
            self.assertEqual(rb.parse_stamp(raw, order), want, raw)
        self.assertIsNone(rb.parse_stamp('yesterday'))

    def test_edit_column_names(self):
        for name in ('Edit Date', 'Last Modified', 'Changed On', 'Modified Date', 'Timestamp', 'Date', 'Last Modified Date'):
            self.assertEqual(rb.edit_column(['Opportunity ID', 'Stage', name]), 2, name)
        self.assertEqual(rb.edit_column(['ID', 'Date', 'Edit Date']), 2)  # the more specific name wins
        self.assertIsNone(rb.edit_column(['ID', 'Stage']))
        with self.assertRaisesRegex(ValueError, 'no column saying when'):
            rb.read_history({'name': 'x.csv', 'text': 'ID,Name,Stage\n1,A,Lead\n'})

    def test_state_at_a_moment(self):
        h = self.history()
        week = rb.rebuild(h, [('2026-12-07', '2026-12-07 08:30:00')])['2026-12-07']
        self.assertEqual(week, ','.join(rb.TEMPLATE_HEADER) + '\r\n'
                         'A1,Alpha,Alpha Ltd,Ann,Negotiation,1200,GBP,2026-12-31,2026-12-01,2026-12-03,,\r\n')

    def test_later_moments_see_later_changes(self):
        h = self.history()
        rows = rb.rebuild(h, [('2026-12-14', '2026-12-14 08:30:00')])['2026-12-14'].split('\r\n')
        self.assertEqual(rows[1], 'A1,Alpha,Alpha Ltd,Dee,Closed won,1200,GBP,2026-12-08,2026-12-01,2026-12-08,,')
        self.assertEqual(rows[2], 'A3,Gamma,Gamma Ltd,Cy,Lead,700,,2027-01-20,2026-12-07,2026-12-07,,')
        noon = rb.rebuild(h, [('2026-12-07', '2026-12-07 12:00:00')])['2026-12-07']
        self.assertIn('A3,Gamma', noon)  # created at 09:00, so in by noon

    def test_default_moments(self):
        h = self.history()
        self.assertEqual(rb.cutoffs(h), [('2026-12-07', '2026-12-07 08:30:00'), ('2026-12-14', '2026-12-14 08:30:00')])
        self.assertEqual(rb.cutoffs(h, 'friday', '17:00'), [('2026-12-04', '2026-12-04 17:00:00'),
                                                           ('2026-12-11', '2026-12-11 17:00:00')])
        self.assertEqual(rb.cutoffs(h, start='2026-11-01', end='2026-11-20'),
                         [('2026-11-02', '2026-11-02 08:30:00'), ('2026-11-09', '2026-11-09 08:30:00'),
                          ('2026-11-16', '2026-11-16 08:30:00')])

    def test_rebuilt_files_are_read_by_the_model(self):
        week = rb.rebuild(self.history(), [('2026-12-14', '2026-12-14 08:30:00')])['2026-12-14']
        t = wm.read_table({'name': 'deals-2026-12-14.csv', 'text': week})
        self.assertEqual((t['date'], t['layout'], t['missing']), ('2026-12-14', 'Spreadsheet tracker', []))
        self.assertEqual([(d['id'], d['amount'], d['close']) for d in t['deals']],
                         [('A1', 1200.0, '2026-12-08'), ('A3', 700.0, '2027-01-20')])

    def test_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, 'history.csv', HISTORY)
            code, out, err = run_cli('rebuild', path, '--out', os.path.join(tmp, 'weeks'))
            self.assertEqual(code, 0, err)
            self.assertEqual(sorted(os.listdir(os.path.join(tmp, 'weeks'))), ['deals-2026-12-07.csv', 'deals-2026-12-14.csv'])
            self.assertIn('Rebuilt 2 weekly exports', out)
            self.assertEqual(run_cli('rebuild', path, '--time', '25:00')[0], 2)
            self.assertEqual(run_cli('rebuild', path, '--from', '2026-12-10', '--to', '2026-12-01')[0], 2)


class RebuildSampleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        history = rb.read_history({'name': 'opportunity-history.csv',
                                   'text': sample_text('history', 'opportunity-history.csv')})
        cls.weeks = rb.rebuild(history, rb.cutoffs(history, start='2026-11-30', end='2026-12-07'))

    def test_two_weeks_rebuilt(self):
        self.assertEqual(sorted(self.weeks), ['2026-11-30', '2026-12-07'])

    def test_same_deals_as_the_real_export(self):
        for day in self.weeks:
            real = wm.read_table({'name': 'deals-%s.csv' % day, 'text': sample_text('weekly', 'deals-%s.csv' % day)})
            mine = wm.read_table({'name': 'deals-%s.csv' % day, 'text': self.weeks[day]})

            def by_name(t):
                out = collections.defaultdict(collections.Counter)
                for d in t['deals']:
                    out[(d['name'], d['account'])][(d['stage'], d['amount'], d['close'])] += 1
                return out
            real_states, mine_states = by_name(real), by_name(mine)
            for key, states in real_states.items():
                # Every real deal has a rebuilt twin with the same stage, amount and close date. (The rebuilt
                # week also keeps deals closed long ago, which the weekly export had dropped.)
                self.assertEqual(states - mine_states.get(key, collections.Counter()), collections.Counter(), (day, key))
            self.assertEqual(len(real['deals']), sum(sum((real_states[k] & mine_states[k]).values()) for k in real_states))

    def test_same_bridge_as_the_real_exports(self):
        def bridge(texts):
            r = wm.analyse({'files': [{'name': 'deals-%s.csv' % day, 'text': t} for day, t in texts]})
            return r['cmp']['bridge'], r['cmp']['counts'], r['window']['label']
        real = bridge([(day, sample_text('weekly', 'deals-%s.csv' % day)) for day in ('2026-11-30', '2026-12-07')])
        mine = bridge([(day, self.weeks[day]) for day in ('2026-11-30', '2026-12-07')])
        self.assertEqual(mine, real)

    def test_compare_on_rebuilt_weeks_prints_the_same_headline(self):
        with tempfile.TemporaryDirectory() as tmp:
            for day, text in self.weeks.items():
                write(tmp, 'deals-%s.csv' % day, text)
            code, out, _ = run_cli('compare', tmp, '--out', os.path.join(tmp, 'out'))
            self.assertEqual(code, 0)
            real = wm.headline(wm.analyse({'files': [
                {'name': 'deals-%s.csv' % day, 'text': sample_text('weekly', 'deals-%s.csv' % day)}
                for day in ('2026-11-30', '2026-12-07')]}))['text']
            self.assertIn(real, out)


# ------------------------------------------------------------ merge

UK = ('Deal ID,Deal Name,Company,Owner,Stage,Amount,Currency,Close Date\n'
      '1,Alpha renewal,Alpha Ltd,Ann,Proposal,1000,GBP,2026-12-20\n'
      '2,Beta pilot,Beta Ltd,Bob,Closed won,2000,GBP,2026-12-01\n')
US = ('Deal ID,Deal Name,Company,Owner,Stage,Amount,Currency,Close Date,Status\n'
      '1,Alpha renewal,Alpha Ltd,Ann,Proposal,1000,GBP,2026-12-20,open\n'
      '9,Alpha renewals,Alpha Limited,Cy,Demo,500,USD,2026-12-22,open\n'
      '2,Gamma deal,Gamma Inc,Dee,Demo,300,USD,2026-12-23,won\n'
      '5,Euro deal,Euro SA,Eve,Demo,100,EUR,2026-12-24,open\n'
      '6,Old deal,Old Co,Eve,Demo,100,GBP,2026-12-24,deleted\n')


class MergeTests(unittest.TestCase):
    def merged(self, **kw):
        tables = [wm.read_table({'name': 'uk-2026-12-07.csv', 'text': UK}), wm.read_table({'name': 'us-2026-12-07.csv', 'text': US})]
        return merging.merge(tables, **kw)

    def test_rows_sources_and_conversion(self):
        res = self.merged(rates={'USD': 0.8})
        rows = res['csv'].strip().split('\r\n')
        self.assertEqual(rows[0], ','.join(rb.TEMPLATE_HEADER) + ',Source,Original amount,Original currency')
        self.assertEqual(res['base'], 'GBP')
        self.assertEqual(rows[1:], [
            '1,Alpha renewal,Alpha Ltd,Ann,Proposal,1000.00,GBP,2026-12-20,,,,,uk-2026-12-07.csv,1000.00,GBP',
            '2,Beta pilot,Beta Ltd,Bob,Closed won,2000.00,GBP,2026-12-01,,,,,uk-2026-12-07.csv,2000.00,GBP',
            '9,Alpha renewals,Alpha Limited,Cy,Demo,400.00,GBP,2026-12-22,,,,,us-2026-12-07.csv,500.00,USD',
            '2@us,Gamma deal,Gamma Inc,Dee,Closed won,240.00,GBP,2026-12-23,,,,,us-2026-12-07.csv,300.00,USD',
            '5,Euro deal,Euro SA,Eve,Demo,100.00,EUR,2026-12-24,,,,,us-2026-12-07.csv,100.00,EUR'])

    def test_repeats_clashes_and_lookalikes(self):
        res = self.merged(rates={'USD': 0.8})
        self.assertEqual([(d['id'], d['source'], d['kept']) for d in res['dropped']],
                         [('1', 'us-2026-12-07.csv', 'uk-2026-12-07.csv')])
        self.assertEqual([(c['id'], c['newId'], c['name'], c['other']) for c in res['clashes']],
                         [('2', '2@us', 'Gamma deal', 'Beta pilot')])
        self.assertEqual(merging.source_tag('crm-eu_07.12.2026.xlsx'), 'crm-eu')
        self.assertEqual([(s['a'], s['b']) for s in res['similar']], [('Alpha renewal', 'Alpha renewals')])
        self.assertEqual(res['unconverted'], {'EUR': 1})

    def test_without_a_rate_amounts_stay_as_they_were(self):
        res = self.merged(base='USD')
        self.assertIn('Alpha renewal,Alpha Ltd,Ann,Proposal,1000.00,GBP,', res['csv'])
        self.assertEqual(res['unconverted'], {'GBP': 2, 'EUR': 1})

    def test_probability_and_forecast_columns_are_kept(self):
        crm = ('Deal ID,Deal Name,Company,Owner,Stage,Amount,Close Date,Probability,Forecast Category\n'
               '7,Delta deal,Delta Ltd,Fay,Proposal,"1,234.5",2026-12-20,12.5%,Best case\n')
        tables = [wm.read_table({'name': 'uk-2026-12-07.csv', 'text': UK}), wm.read_table({'name': 'crm-2026-12-07.csv', 'text': crm})]
        rows = merging.merge(tables)['csv'].strip().split('\r\n')
        self.assertEqual(rows[0].split(',')[11:14], ['Forecast category', 'Probability', 'Source'])
        self.assertEqual(rows[1].split(',')[11:13], ['', ''])  # no probability in that export
        self.assertEqual(rows[3], '7,Delta deal,Delta Ltd,Fay,Proposal,1234.50,GBP,2026-12-20,,,,Best case,12.5%,'
                                  'crm-2026-12-07.csv,1234.50,')
        back = wm.read_table({'name': 'deals-2026-12-07.csv', 'text': '\r\n'.join(rows)})
        self.assertEqual((back['deals'][2]['crmProb'], back['deals'][2]['forecastRaw']), (0.125, 'Best case'))
        self.assertNotIn('Probability', merging.merge(tables[:1])['csv'])

    def test_merged_file_reads_back(self):
        t = wm.read_table({'name': 'deals-2026-12-07.csv', 'text': self.merged(rates={'USD': 0.8})['csv']})
        self.assertEqual([d['amount'] for d in t['deals']], [1000.0, 2000.0, 400.0, 240.0, 100.0])
        self.assertEqual((t['deals'][3]['id'], t['deals'][3]['stage']), ('2@us', 'Closed won'))
        self.assertEqual(t['skipped'], [])

    def test_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            uk, us = write(tmp, 'uk-2026-12-07.csv', UK), write(tmp, 'us-2026-12-07.csv', US)
            out_dir = os.path.join(tmp, 'merged')
            os.makedirs(out_dir)
            code, out, err = run_cli('merge', uk, us, '--out', out_dir, '--rate', 'USD=0.8')
            self.assertEqual(code, 0, err)
            self.assertEqual(os.listdir(out_dir), ['deals-2026-12-07.csv'])
            self.assertIn('Merged 5 deals from 2 exports', out)
            self.assertIn('Dropped 1 (Alpha renewal) from us-2026-12-07.csv', out)
            self.assertIn('Possible duplicate: "Alpha renewal"', out)
            self.assertIn('1 deal left in EUR', out)
            code, out, _ = run_cli('merge', uk, '--out', os.path.join(tmp, 'all.csv'))
            self.assertEqual(code, 0)
            self.assertIn('call it something like deals-2026-12-07.csv', out)
            self.assertEqual(run_cli('merge', uk, '--out', os.path.join(tmp, 'x.csv'), '--base', 'pounds')[0], 2)


# ------------------------------------------------------------ weekly

def weekly_folder(tmp, high=False):
    folder = os.path.join(tmp, 'exports')
    os.makedirs(folder)
    write(folder, 'deals-2026-11-30.csv', HEADER + '1,Alpha,Alpha Ltd,Ann Lee,Proposal,1000,2026-12-20\n'
                                                   '2,Beta,Beta Ltd,Bob Ray,Proposal,2000,2026-12-21\n')
    write(folder, 'deals-2026-12-07.csv', HEADER + '1,Alpha,Alpha Ltd,Ann Lee,Closed won,1000,2026-12-04\n'
                                                   '2,Beta,Beta Ltd,Bob Ray,Proposal,2000,2026-12-21\n'
          + ('3,Gamma,Gamma Ltd,Bob Ray,Proposal,500,\n' if high else ''))
    write(folder, 'deals-2026-11-23.csv', HEADER + '1,Alpha,Alpha Ltd,Ann Lee,Lead,1000,2026-12-20\n')
    write(folder, 'targets.csv', 'Owner,Target\nAnn Lee,5000\nBob Ray,4000\n')
    write(folder, 'review-old.json', json.dumps({'app': 'what-moved', 'kind': 'agreed', 'on': '2026-11-23',
                                                 'agreed': {'id:2': {'on': '2026-11-23', 'close': '2026-12-31'}}}))
    write(folder, 'review-new.json', json.dumps({'app': 'what-moved', 'version': 1, 'files': [], 'reviewDate': '2026-11-30',
                                                 'agreed': {'id:2': {'on': '2026-11-30', 'close': '2027-01-15'}}}))
    write(folder, 'notes.json', json.dumps({'app': 'something else'}))
    return folder


class WeeklyTests(unittest.TestCase):
    def test_monday_routine(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = weekly_folder(tmp)
            out_dir = os.path.join(tmp, 'out')
            code, out, err = run_cli('weekly', folder, '--out', out_dir)
            self.assertEqual(code, 0, err)
            lines = out.strip().split('\n')
            self.assertEqual(len(lines), 5)
            self.assertEqual(lines[0], 'What moved: deals-2026-11-30.csv (30 Nov 2026) to deals-2026-12-07.csv (7 Dec 2026), Q4 2026.')
            self.assertEqual(lines[1], 'Since Monday 30 Nov, Q4 2026 pipeline went from £3,000 to £2,000: £1,000 won.')
            self.assertIn('against a target of £9,000 (targets from targets.csv)', lines[2])
            self.assertIn('agreed in review-new.json: 1 not yet', lines[3])
            self.assertTrue(lines[4].startswith('Wrote '))
            written = os.listdir(os.path.join(out_dir, '2026-12-07'))
            self.assertIn('promises.csv', written)
            promises = read(os.path.join(out_dir, '2026-12-07', 'promises.csv'))
            self.assertIn('close date 15 Jan 2027', promises)  # from the newest review, not the old one

    def test_high_checks_give_exit_code_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            code, out, _ = run_cli('weekly', weekly_folder(tmp, high=True), '--out', os.path.join(tmp, 'out'))
            self.assertEqual(code, 2)
            self.assertIn('1 high', out)

    def test_needs_two_dated_exports(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, 'deals-2026-12-07.csv', HEADER + '1,Alpha,Alpha Ltd,Ann Lee,Proposal,1000,2026-12-20\n')
            code, _, err = run_cli('weekly', tmp)
            self.assertEqual(code, 1)
            self.assertIn('needs at least two dated exports', err)
            self.assertEqual(run_cli('weekly', os.path.join(tmp, 'missing'))[0], 1)

    def test_dates_set_by_hand(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = os.path.join(tmp, 'exports')
            os.makedirs(folder)
            write(folder, 'monday.csv', HEADER + '1,Alpha,Alpha Ltd,Ann Lee,Proposal,1000,2026-12-20\n')
            write(folder, 'this week.csv', HEADER + '1,Alpha,Alpha Ltd,Ann Lee,Proposal,1500,2026-12-20\n')
            code, out, err = run_cli('weekly', folder, '--out', os.path.join(tmp, 'out'), '--date', 'monday.csv=2026-11-30',
                                     '--date', os.path.join(folder, 'this week.csv') + '=2026-12-07', '--date', 'other.csv=2026-12-01')
            self.assertEqual(code, 0, err)
            self.assertIn('monday.csv (30 Nov 2026) to this week.csv (7 Dec 2026)', out)
            self.assertIn('--date names other.csv, but no export is called that', err)
            code, out, err = run_cli('compare', folder, '--out', os.path.join(tmp, 'c'), '--date', 'monday.csv=2026-11-30',
                                     '--date', 'this week.csv=2026-12-07')
            self.assertEqual(code, 0, err)
            self.assertIn('Comparing monday.csv (30 Nov 2026) with this week.csv (7 Dec 2026)', out)
            code, out, err = run_cli('history', folder, '--out', os.path.join(tmp, 'h'), '--date', 'monday.csv=2026-11-30',
                                     '--date', 'this week.csv=2026-12-07')
            self.assertEqual(code, 0, err)
            self.assertIn('History of 2 exports, 30 Nov 2026 to 7 Dec 2026.', out)
            self.assertEqual(run_cli('compare', folder, '--date', 'monday.csv=30/11/2026')[0], 2)
            self.assertEqual(run_cli('compare', folder, '--date', '2026-11-30')[0], 2)

    def test_saved_reviews_are_recognised(self):
        self.assertEqual(read_agreed(sample_text('agreed-2026-11-30.json'))['date'], '2026-11-30')
        project = wm.project_json({'files': [], 'agreed': {'id:1': {'close': '2027-01-01'}}, 'reviewDate': '2026-12-07'})
        self.assertEqual(read_agreed(project), {'agreed': {'id:1': {'close': '2027-01-01'}}, 'date': '2026-12-07'})
        for other in ('[]', '{"app":"what-moved","kind":"stage-rates","stages":[],"agreed":{}}', 'nope', '{"app":"x"}'):
            self.assertIsNone(read_agreed(other), other)

    def test_sample_review_with_compare(self):
        with tempfile.TemporaryDirectory() as tmp:
            weekly = os.path.join(SAMPLE, 'weekly')
            code, out, err = run_cli('compare', os.path.join(weekly, 'deals-2026-11-30.csv'),
                                     os.path.join(weekly, 'deals-2026-12-07.csv'), '--agreed',
                                     os.path.join(SAMPLE, 'agreed-2026-11-30.json'), '--out', tmp)
            self.assertEqual(code, 0, err)
            self.assertIn('Agreed last time: 1 not yet, 2 kept, 1 closed.', out)


if __name__ == '__main__':
    unittest.main()
