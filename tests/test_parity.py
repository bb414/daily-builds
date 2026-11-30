"""Parity tests: the Python model against the browser app's JavaScript model, run in Node.

tests/js_model.js evaluates the MODEL block of app/index.html and runs jobs given
as JSON. Each test sends the same inputs to both models and compares the results
field by field. The tests are skipped when node is not on PATH.
"""

import copy
import glob
import json
import os
import random
import shutil
import subprocess
import unittest

import support
from support import M, ROOT

NODE = shutil.which('node')
BRIDGE = os.path.join(ROOT, 'tests', 'js_model.js')
SKIP = 'node is not on PATH, so the JavaScript model cannot be run: parity tests skipped'


def js(jobs):
    """Runs one job ({"fn", "args"}) or a list of jobs in Node and returns the parsed results."""
    proc = subprocess.run([NODE, BRIDGE], input=json.dumps(jobs), capture_output=True, encoding='utf-8', timeout=120)
    if proc.returncode:
        raise RuntimeError('tests/js_model.js failed: ' + proc.stderr)
    out = json.loads(proc.stdout)
    for r in (out if isinstance(jobs, list) else [out]):
        if isinstance(r, dict) and '__error__' in r:
            raise RuntimeError('JavaScript error: ' + r['__error__'])
    return out


def job(fn, *args):
    return {'fn': fn, 'args': list(args)}


def py(fn, *args):
    """The Python port of a JavaScript export, called on a copy of the arguments."""
    return M.JS_API[fn](*copy.deepcopy(list(args)))


def plain(value):
    """What JSON.stringify would carry: Python output after a JSON round trip."""
    return json.loads(M.to_json(value))


def js_text(jobs):
    """The raw JSON text Node prints for a job, for byte-for-byte comparisons."""
    proc = subprocess.run([NODE, BRIDGE], input=json.dumps(jobs), capture_output=True, encoding='utf-8', timeout=120)
    if proc.returncode:
        raise RuntimeError('tests/js_model.js failed: ' + proc.stderr)
    return proc.stdout


def differences(a, b, path='', out=None, limit=25):
    """Paths where two JSON values differ (booleans are not numbers here, unlike in Python)."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if isinstance(a, bool) or isinstance(b, bool):
        if type(a) is not type(b) or a != b:
            out.append((path, a, b))
    elif isinstance(a, dict) and isinstance(b, dict):
        for k in list(a) + [k for k in b if k not in a]:
            if k not in a or k not in b:
                out.append((path + '.' + k, a.get(k, '<missing>'), b.get(k, '<missing>')))
            else:
                differences(a[k], b[k], path + '.' + k, out, limit)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append((path + '.length', len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            differences(x, y, '%s[%d]' % (path, i), out, limit)
    elif a != b:
        out.append((path, a, b))
    return out


def folded_lines(ics):
    """Every calendar line: since the loop 1 fixes the UID and the alarm's DESCRIPTION are folded too."""
    return ics.split('\r\n')


class ParityCase(unittest.TestCase):
    maxDiff = None

    def assertSame(self, py_value, js_value, what='value'):
        diffs = differences(plain(py_value), js_value)
        if diffs:
            lines = ['  %s: python %r, javascript %r' % (p or '(top)', a, b) for p, a, b in diffs[:12]]
            self.fail('%s differs between Python and JavaScript:\n%s' % (what, '\n'.join(lines)))

    def assertSameCalls(self, jobs):
        """Runs every job in both models and compares each result."""
        results = js(jobs)
        for j, r in zip(jobs, results):
            with self.subTest(fn=j['fn'], args=json.dumps(j['args'])[:160]):
                self.assertSame(py(j['fn'], *j['args']), r, j['fn'])


@unittest.skipUnless(NODE, SKIP)
class SampleRunParity(ParityCase):
    """run(state) on the bundled sample: squad, chat, form, fixtures and the season so far."""

    @classmethod
    def setUpClass(cls):
        squad, season = support.read_sample('squad.csv'), support.read_sample('season-so-far.csv')
        js_players = js(job('readSquad', squad))['players']
        cls.js_history = js(job('readHistory', season, js_players))
        cls.py_history = M.read_history(season, M.read_squad(squad)['players'])
        cls.js = js(job('run', support.sample_state(history=cls.js_history['history'])))
        cls.py = plain(M.run(support.sample_state(history=cls.py_history['history'])))

    def test_season_record_read(self):
        self.assertSame(self.py_history, self.js_history, 'read_history')

    def test_every_player_parsed(self):
        self.assertEqual(len(self.py['squad']['players']), 60)
        for p, q in zip(self.py['squad']['players'], self.js['squad']['players']):
            with self.subTest(player=q['id']):
                self.assertSame(p, q, q['name'])
        for key in ('problems', 'columns', 'ignored'):
            self.assertSame(self.py['squad'][key], self.js['squad'][key], 'squad.' + key)

    def test_sources(self):
        for s, t in zip(self.py['sources'], self.js['sources']):
            with self.subTest(source=t['label']):
                for key in t:
                    self.assertSame(s.get(key), t[key], t['label'] + '.' + key)

    def test_availability_per_player(self):
        av_py, av_js = self.py['availability']['avail'], self.js['availability']['avail']
        self.assertEqual(list(av_py), list(av_js))
        for pid, a in av_js.items():
            with self.subTest(player=pid):
                b = av_py[pid]
                self.assertSame([b['status'], b['by'], b['conds']], [a['status'], a['by'], a['conds']], pid)
                entry = a['entry']
                if entry:
                    for key in ('method', 'text', 'sender', 'about', 'cue', 'when', 'source', 'kind', 'status', 'conds'):
                        self.assertSame(b['entry'][key], entry[key], pid + '.entry.' + key)
                self.assertSame(b, a, pid)

    def test_unmatched_conflicts_counts(self):
        for key in ('unmatched', 'conflicts', 'counts'):
            self.assertSame(self.py['availability'][key], self.js['availability'][key], key)
        self.assertEqual(self.js['availability']['counts'], {'in': 46, 'out': 11, 'maybe': 1, 'unclear': 0, 'none': 2})

    def test_each_team(self):
        for t, u in zip(self.py['selection']['teams'], self.js['selection']['teams']):
            with self.subTest(team=u['label']):
                self.assertEqual([s['id'] for s in t['starters']], [s['id'] for s in u['starters']])
                for s, v in zip(t['starters'], u['starters']):
                    self.assertSame([s['parts'], s['reason'], s.get('nextBest')], [v['parts'], v['reason'], v.get('nextBest')], 'starter %d' % v['n'])
                self.assertEqual([(b['id'], b['cover'], b['n']) for b in t['bench']], [(b['id'], b['cover'], b['n']) for b in u['bench']])
                for b, c in zip(t['bench'], u['bench']):
                    self.assertSame(b, c, 'bench %d' % c['n'])
                self.assertSame([[c['level'], c['title'], c['text'], c['ids']] for c in t['checks']],
                                [[c['level'], c['title'], c['text'], c['ids']] for c in u['checks']], 'checks')
                self.assertSame(t, u, u['label'])

    def test_spare_reasons_decisions(self):
        for key in ('spare', 'spareReasons', 'decisions', 'deficits', 'format'):
            self.assertSame(self.py['selection'][key], self.js['selection'][key], key)

    def test_whole_result(self):
        self.assertSame(self.py, self.js, 'run(state)')

    def test_json_text_identical(self):
        # Same values, same key order, same number formatting: the JSON text matches byte for byte.
        state = support.sample_state(history=self.js_history['history'])
        self.assertEqual(M.to_json(M.run(copy.deepcopy(state))), js_text(job('run', state)))


def _settings(**changes):
    s = M.default_settings()
    s.update(changes)
    return s


VARIATIONS = {
    'fairness 0': _settings(fairness=0),
    'fairness 100': _settings(fairness=100),
    'maybes include': _settings(maybes='include'),
    'maybes never': _settings(maybes='never'),
    'front-row priority most': _settings(frPriority='most'),
    'scrums not protected': _settings(protectScrums=False),
    'three teams': _settings(teams=[{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 8}, {'label': '3rd XV', 'bench': 5}]),
    'four teams, front row short': _settings(teams=[{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 8}, {'label': '3rd XV'}, {'label': 'Vets', 'bench': 3}]),
    'bench 0': _settings(teams=[{'label': '1st XV', 'bench': 0}, {'label': '2nd XV', 'bench': 0}]),
    'bench 3': _settings(teams=[{'label': '1st XV', 'bench': 3}, {'label': '2nd XV', 'bench': 3}]),
    'odd bench values': _settings(teams=[{'label': '1st XV', 'bench': 7.6}, {'label': '2nd XV', 'bench': '4'}, {'label': '3rd XV', 'bench': 'lots'}]),
    'sevens': _settings(format='sevens', teams=[{'label': '1st VII', 'bench': 5}, {'label': '2nd VII', 'bench': 5}, {'label': '3rd VII', 'bench': 3}]),
    'football11': _settings(format='football11', teams=[{'label': '1st XI', 'bench': 5}, {'label': '2nd XI', 'bench': 7}]),
    'netball7': _settings(format='netball7', teams=[{'label': 'A team', 'bench': 3}, {'label': 'B team', 'bench': 3}]),
    'hockey11': _settings(format='hockey11', teams=[{'label': '1st XI', 'bench': 5}, {'label': '2nd XI', 'bench': 5}, {'label': '3rd XI'}]),
    'fairness window 2': _settings(fairWindow=2, fairness=100),
}


@unittest.skipUnless(NODE, SKIP)
class VariationParity(ParityCase):
    """run(state) with the settings, formats and locks a captain can change."""

    @classmethod
    def setUpClass(cls):
        base = support.sample_state()
        cls.states = {}
        for name, settings in VARIATIONS.items():
            state = copy.deepcopy(base)
            state['settings'] = settings
            cls.states[name] = state
        locked = copy.deepcopy(base)
        locked['locks'] = {'jake-summers': {'team': 0, 'slot': 'pos:12'}, 'connor-blythe': {'team': 0, 'slot': 'bench'},
                           'kofi-mensah': {'slot': 'out'}, 'sam-okoro': {'team': 0, 'slot': 'not'},
                           'mike-trelawny': {'team': 1, 'slot': 'pos:2'}, 'gus-hollins': {'team': 1, 'slot': 'pos:12'}}
        locked['manual'] = {'lewis-penhaligon': 'in', 'jack-moorcroft': 'maybe', 'harvey-linden': 'in'}
        locked['matchFixes'] = {'whitty': '__ignore', 'danny k': 'dan-whitcombe'}
        cls.states['locks, manual answers and match fixes'] = locked
        late = copy.deepcopy(base)
        late['fixtures'] = [dict(late['fixtures'][0], date='2026-10-24'), late['fixtures'][1]]
        cls.states['earlier match date'] = late
        cls.js = dict(zip(cls.states, js([job('run', s) for s in cls.states.values()])))

    def test_each_variation(self):
        for name, state in self.states.items():
            with self.subTest(variation=name):
                result = plain(M.run(copy.deepcopy(state)))
                expected = self.js[name]
                self.assertSame(result['selection']['teams'], expected['selection']['teams'], name + ': teams')
                self.assertSame(result['selection']['decisions'], expected['selection']['decisions'], name + ': decisions')
                self.assertSame(result, expected, name)

    def test_locks_were_applied(self):
        sel = self.js['locks, manual answers and match fixes']['selection']
        first, second = sel['teams']
        self.assertEqual(first['starters'][11]['id'], 'jake-summers')
        self.assertIn('connor-blythe', [b['id'] for b in first['bench']])
        self.assertEqual(second['starters'][1]['id'], 'mike-trelawny')
        self.assertTrue(second['starters'][1]['parts']['forced'])
        for t in sel['teams']:
            self.assertNotIn('kofi-mensah', [s['id'] for s in t['starters']] + [b['id'] for b in t['bench']])
        self.assertNotIn('sam-okoro', [s['id'] for s in first['starters']] + [b['id'] for b in first['bench']])


MESSY = sorted(p for p in glob.glob(os.path.join(ROOT, 'samples', 'messy', '*')) + glob.glob(os.path.join(ROOT, 'samples', 'templates', '*'))
               if p.endswith(('.csv', '.txt')))


@unittest.skipUnless(NODE, SKIP)
class MessySampleParity(ParityCase):
    """Every messy sample and template, read on its own and run with the sample squad or replies."""

    def test_reading_each_file(self):
        players = M.read_squad(support.read_sample('squad.csv'))['players']
        jobs = []
        for path in MESSY:
            text = support.read_sample(*os.path.relpath(path, os.path.join(ROOT, 'samples')).split(os.sep))
            name = os.path.basename(path)
            if 'squad' in name:
                jobs += [job('readSquad', text), job('readSquad', text, {'format': 'sevens'})]
            elif 'history' in name:
                jobs.append(job('readHistory', text, players))
            else:
                jobs += [job('readReplies', text, {'filename': name, 'format': 'union15'}), job('detectReplyKind', text, name),
                         job('looksLikeWhatsApp', text), job('readReplies', text, {'kind': 'list'})]
            jobs.append(job('parseCSV', text))
        self.assertGreater(len(jobs), 20)
        self.assertSameCalls(jobs)

    def test_runs_with_each_file(self):
        base = support.sample_state()
        states = {}
        for path in MESSY:
            name = os.path.basename(path)
            text = support.read_sample(*os.path.relpath(path, os.path.join(ROOT, 'samples')).split(os.sep))
            state = copy.deepcopy(base)
            if 'squad' in name:
                state['squadText'] = text
            elif 'history' in name:
                continue
            else:
                state['sources'].append({'label': name, 'kind': 'auto', 'filename': name, 'text': text})
            states[name] = state
        state = copy.deepcopy(base)
        state['sources'] = [{'label': os.path.basename(p), 'kind': 'auto', 'filename': os.path.basename(p), 'text': support.read_sample(*os.path.relpath(p, os.path.join(ROOT, 'samples')).split(os.sep))}
                            for p in MESSY if 'squad' not in p and 'history' not in p]
        states['every reply file together'] = state
        for name, expected in zip(states, js([job('run', s) for s in states.values()])):
            with self.subTest(file=name):
                self.assertSame(M.run(copy.deepcopy(states[name])), expected, name)


@unittest.skipUnless(NODE, SKIP)
class OutputParity(ParityCase):
    """Messages, CSVs, calendar, season record and project file, fed the same JavaScript run to both models."""

    @classmethod
    def setUpClass(cls):
        cls.state = support.sample_state()
        cls.R = js(job('run', cls.state))

    def test_messages(self):
        sel, players, av, fixtures = self.R['selection'], self.R['squad']['players'], self.R['availability'], self.state['fixtures']
        jobs = []
        for t in sel['teams']:
            fx = fixtures[t['index']]
            for opts in ({}, {'spare': sel['spare'][:2]}, {'signoff': 'See you there, Josh'}, {'spare': sel['spare'], 'signoff': 'Up the Corvids'}):
                jobs.append(job('teamMessage', t, sel, players, fx, opts))
            jobs += [job('teamMessage', t, sel, players, {}), job('teamMessage', t, sel, players, None),
                     job('teamMessage', t, sel, players, dict(fx, home='', ko='', meet='2pm', meetAt='', venue='', notes=''))]
            jobs += [job('fixtureTitle', t, fx), job('fixtureTitle', t, dict(fx, home='')), job('fixtureTitle', t, {}), job('fixtureLine', fx),
                     job('fixtureLine', dict(fx, date='', ko='1430')), job('fixtureLine', {})]
        for args in (('Sat 5 Dec', 'Thursday 9pm'), ('', ''), ('Saturday', '')):
            jobs.append(job('chaseMessage', players, av, *args))
        everyone_in = copy.deepcopy(av)
        for a in everyone_in['avail'].values():
            a['status'] = 'in'
        jobs.append(job('chaseMessage', players, everyone_in, 'Sat 5 Dec', ''))
        jobs += [job('statusWord', w) for w in ('in', 'out', 'maybe', 'unclear', 'none', 'other')]
        self.assertSameCalls(jobs)

    def test_csv_and_calendar(self):
        sel, players, av, fixtures = self.R['selection'], self.R['squad']['players'], self.R['availability'], self.state['fixtures']
        rows, events, entries = js([job('selectionRows', sel, players, fixtures, av), job('fixtureEvents', sel, players, fixtures),
                                    job('historyEntries', sel, av, fixtures, players)])
        self.assertSame(py('selectionRows', sel, players, fixtures, av), rows, 'selectionRows')
        self.assertSame(py('fixtureEvents', sel, players, fixtures), events, 'fixtureEvents')
        self.assertSame(py('historyEntries', sel, av, fixtures, players), entries, 'historyEntries')
        no_times = [dict(f, ko='', meet='') for f in fixtures]
        self.assertSameCalls([
            job('toCSV', rows), job('makeICS', events, '20261130T180000Z'), job('makeICS', events),
            job('makeICS', [dict(e, start=-1, end=-1, alarm=0, location='', description='') for e in events], '20261130T180000Z'),
            job('fixtureEvents', sel, players, no_times), job('fixtureEvents', sel, players, []),
            job('selectionRows', sel, players, None, av),
        ])

    def test_season_record(self):
        players, history = self.R['squad']['players'], self.state['history']
        rows = js(job('historyRows', history, players))
        week = js(job('historyEntries', self.R['selection'], self.R['availability'], self.state['fixtures'], players))
        longer = history + week
        self.assertSameCalls([
            job('historyRows', history, players), job('toCSV', rows), job('readHistory', M.to_csv(rows), players),
            job('seasonStats', history, players), job('seasonStats', longer, players), job('seasonStats', [], players),
            job('depthByWeek', history, players), job('depthByWeek', longer, players),
            job('fairnessDeficits', longer, players, '2026-12-05', 6), job('fairnessDeficits', longer, players, '', 2),
            job('fairnessDeficits', longer, players, '2026-11-01', 0),
        ])

    def test_project_round_trip(self):
        state = copy.deepcopy(self.state)
        state['locks'] = {'kofi-mensah': {'slot': 'out'}}
        state['savedAt'] = '2026-11-30T21:00:00Z'
        bare = {'squadText': 'Name\r\nTom\r\n', 'sources': [{'text': 'in', 'since': 0}]}
        made = js([job('makeProject', state), job('makeProject', bare)])
        self.assertSame(py('makeProject', state), made[0], 'makeProject')
        self.assertSame(py('makeProject', bare), made[1], 'makeProject (bare)')
        texts = [json.dumps(made[0]), json.dumps(made[1]), '{not json', '[]', 'null', '{"app":"other"}', '{"app":"selection-night","version":2}',
                 '{"app":"selection-night","version":"2"}', '{"app":"selection-night","settings":{"teams":[],"fairness":75,"maybes":null},"manual":[],"club":0}',
                 '{"app":"selection-night","sources":[{"text":"in"},{"text":3},null,"x"],"fixtures":{},"history":"none"}']
        self.assertSameCalls([job('readProject', t) for t in texts])
        back = js(job('readProject', json.dumps(made[0])))['project']
        self.assertSame(M.run(copy.deepcopy(back)), js(job('run', back)), 'run(read_project(make_project(state)))')


REPLY_TEXTS = [
    'in', 'In \U0001F44D', '\U0001F44D', '\U0001F44D\U0001F3FE', '\U0001F44D\U0001F3FB in', '\U0001F44D\U0001F3FF\U0001F44D\U0001F3FF', '\u2705', '\u274c', '\U0001F44E', '\u2714\ufe0f', '\u2611\ufe0f in',
    'out', "Out sorry lads, brother's wedding", "can't", "Can't wait \U0001F525 in", "can't wait", 'cant wait for saturday',
    "Dave's out", "dave's in", 'Tom is in', 'Tom is in \U0001F44D', 'Sam will be there', 'put Sam down as a maybe', "and Dave can't make it",
    "Dave can't make it", "Harvey's out, calf still bad", "Jonny won't make it", 'Dave says he\u2019s in', 'Rob down as a maybe', 'Also Tom is out',
    "in for 2nds, can't do 1sts", 'In for 2nds', 'in for the 2nds please', '2nds only', 'can do 1sts or 2nds', 'not for the 1sts', 'available for firsts',
    "in for the 2nds only, can't do 1sts", 'can play 2nds or 1sts', 'in 2nds or 1sts', 'vets only',
    "actually can't now", "in, actually no sorry can't", "Out. Actually I'm in now", "change of plan, I'm out", 'scratch that, in',
    "I'm out, update: in actually", "Sorry can't make it", 'turns out I can play', 'in. actually away',
    "What time's the coach back?", "Who's on kit wash this week?", 'is the game on?', 'am I playing?', 'in?', 'out tonight anyone?', 'Availability for Saturday please',
    'in or out?', 'Where is the pitch? I\u2019m in',
    '\u200eimage omitted', '<Media omitted>', 'This message was deleted', 'Missed voice call', 'location: https://maps.google.com/?q=1',
    '<attached: 00000012-PHOTO-2026-11-30.jpg>', 'null', 'video omitted', 'sticker omitted', 'You deleted this message',
    'maybe', '50/50, will confirm Thurs', 'probably not, ankle', 'not sure yet', 'not 100% sure', 'possibly, depends on work', '\U0001F91E', '\U0001F914 maybe',
    'maybe \U0001F937\u200d\u2642\ufe0f', 'on standby', "I'm in if needed", 'in (if needed)', "if you're short I can do it", 'probably in',
    'in, running late though, there by 1:45', 'In but late, can get there for 2:15', 'late, there by 2pm', 'in but late \U0001F3C3\U0001F3C3\U0001F3C3\U0001F3C3\U0001F3C3 by 2',
    'in from 2', 'in after 3pm', 'arrive 1.30', 'In, there by 13:30', 'in, late \U0001F3C3\U0001F3C3 2:15',
    "in, bench only please, shoulder's still a bit sore", 'happy to do 40 mins', 'Bench please', 'half a game', 'in, need a lift though', 'in, have to leave early',
    'In. Can cover hooker too', 'in, can play 12 too', 'In, can do flanker or hooker', "I'll play anywhere", 'can play wing or full-back', 'happy to go at 9 if needed',
    'yes', 'Yes mate', 'yep in', 'Yeah in', 'aye', 'y', 'Y', 'n', 'no', 'nope', 'nah mate', 'no worries', 'No worries Theo', 'thanks', 'cheers lads', 'haha', 'lol in', '+1',
    'deffo', 'count me in', 'count me out', 'not in this week', "I'm in obviously \U0001F602", 'Im out', 'out for 2 weeks, hamstring', 'injured', 'crocked again \U0001F915',
    'away for the weekend', 'working', 'at work till 12, then in', 'stag do', 'family thing', 'in the kit bag mate', 'in town till 1', 'find out tomorrow',
    'sorted out the kit, in', 'out of breath after training', 'knocked out last week, in this week though', 'in, in, in!', 'not out', 'available', 'unavailable',
    'not available', 'avail', "I can't, sorry", 'Sorry lads, have to pull out, called into work Saturday', 'IN!!!', 'in \U0001F4AA\U0001F4AA', "I'm up for it",
    'good to go', 'playing', 'not playing', 'can make it', "can't make it", 'cannot make it', "won't make it", 'wont be there', 'give it a miss this week',
    'sit this one out', 'miss this one', 'in https://example.com/out', 'the bus is out front', 'Gus is in',
    "\U0001F602\U0001F602\U0001F602\U0001F602\U0001F602\U0001F602 Mike can't make it \U0001F602", "Tom \U0001F44D\U0001F44D can't", 'no can do', 'pull out',
    'In \u2014 see you there', '  \u00a0in\u202f ', 'IN\n\nbut might be late', 'Actually \U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D\U0001F44D out',
    "in. Actually can't now", 'definitely not', 'deffo not sorry', 'not this week lads', 'not coming', 'in\nbut might be late', 'might be a bit late but in',
    'could be slightly late', 'arriving 1pm', 'in, arriving 1pm', 'arrival 1.30, in', 'in. can play prop if needed', 'happy to play 9 if you need me',
    'can cover hooker if short', 'thanks all, team out tonight', 'team sheet out yet?', 'squad out tonight', 'yes in for 2nds or 1sts', 'maybe, hamstring',
    'possibly, knee is sore', 'also al can\'t make it', 'Unfortunately can\'t make it', 'Gutted, can\'t make it', 'Mike and Tom are in', 'Dave down as in',
    'Dave isn\'t in', 'Tom out', 'kit out of the car, in', 'paid out for the coach, in', 'in for 1sts only', 'only 2nds', 'yes for the 1sts',
    'in, actually out x' + '\U0001F915' * 20, 'in, actually out \U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915\U0001F915',
]
CLASSIFY_OPTIONS = [None, {'format': 'union15'}, {'proxy': False, 'format': 'union15'}, {'format': 'sevens'}, {'format': 'football11'}]


@unittest.skipUnless(NODE, SKIP)
class ClassifyParity(ParityCase):
    def test_reply_table(self):
        self.assertGreaterEqual(len(REPLY_TEXTS), 80)
        self.assertSameCalls([job('classifyText', t, *([o] if o else [])) for t in REPLY_TEXTS for o in CLASSIFY_OPTIONS])

    def test_list_lines(self):
        lines = [t.replace('\n', ' ') for t in REPLY_TEXTS[:60]]
        text = 'IN (4): Tom, Kofi, Rhys P & Callum\nOUT:\n' + '\n'.join(lines) + '\nMaybes: Arthur and Lewis\nInjured: Nathan (ankle)\n- Sione \u2705\n3) Matt - in\n\u2022 Jo\U0001F44DSmith in'
        self.assertSameCalls([job('readPastedList', text), job('readPastedList', text, {'format': 'union15'}),
                              job('readPastedList', 'Not heard from: Jack, Dom\nNo reply: Sam\nAwaiting: Ed\nIn \u2013 Tom, Seb\n50/50: Gus')])


NAMES = ['Tom Hadley', 'Tom', 'Tommy H', 'Thomas Hadley', 'Hads', 'tom h', 'T Hadley', 'Hadley', 'Kofi', 'Rhys P', 'Callum S', '~ Callum S', '~\u202fCallum S',
         'Callum S (1sts)', 'Callum S [2nds]', 'Whitty', 'Dan W', 'Danny K', 'Danny', 'Dan', 'Will', 'Will D', 'Ash', '+44 7700 900779', '07700 900779',
         '+44 7700 900000', '\u202a+44 7700 900779\u202c', '\u200e+44 7700 900779', 'Jonny A', 'Jon Akande', 'Johnny', 'Archie', 'Lewis P', 'Cam Frost', 'Oscar', 'Oz',
         'Ollie', 'Oliver Brennan', 'Liam C', 'Ade', 'Elliot V', 'Joe B', 'Jake', 'Jacob Summers', 'Matt Okonjo', 'Mat Okonjo', 'Matt Okonj', 'Okonjo Matt',
         'Seb', 'Sebastian', 'Zach', 'Zack Amesbury', 'Kieran', 'Kez', 'Henry', 'Harry', 'Harry Penfold', 'Hal', 'Dave', 'Mike T', 'Michael Trelawny', 'Stu',
         'Stuart G', 'Ibrahm Sesay', 'Gus', 'Angus Hollins', 'Max', 'Maxwell Delaney', 'Theo', 'Sione', 'Ed', 'Eddie Fairbairn', 'Toby M', 'Tobias Marsh', 'Iz',
         'Nate Pryor', 'Chaz', 'Josh', 'Paddy', 'Fin Galloway', 'Jim Okafor', 'Jamie', 'Lucas Fenwick', 'Al', 'Ewan', 'Euan', 'Dominic', 'Samuel Okoro',
         'Unknown Person', 'Corvid Park RFC Squad', '', 'Tom Seddon', 'Tom S', 'tom.', 'S\u00e9 Lowther', 'SEB LOWTHER', 'Seb  Lowther', "Seb O'Lowther",
         'Mo', 'Rob', 'J\u00f3sh \u00c9llery', 'Price', 'Ellery Josh', 'Rhys', 'Reece Pengelly', 'Charlie V \U0001F3C9', 'Kofi \U0001F44D\U0001F3FE']


@unittest.skipUnless(NODE, SKIP)
class MatchNameParity(ParityCase):
    def test_tricky_names(self):
        players = M.read_squad(support.read_sample('squad.csv'))['players']
        fixes = {'dave': 'dan-whitcombe', '+44 7700 900000': 'jake-summers', 'price': '__ignore'}
        jobs = [job('matchName', n, players) for n in NAMES] + [job('matchName', n, players, fixes) for n in NAMES]
        self.assertSameCalls(jobs)
        self.assertSameCalls([job('editDistance', a, b) for a, b in [('', 'abc'), ('matt', 'mat'), ('ab', 'ba'), ('okonjo', 'okojno'), ('sesay', 'sesya'), ('kitten', 'sitting')]])


@unittest.skipUnless(NODE, SKIP)
class Utf16Parity(ParityCase):
    """Lengths, slices and folding count UTF-16 code units in JavaScript; emoji-heavy input checks the port does too."""

    def test_emoji_names_calendar_and_chase(self):
        long_name = 'Jo \U0001F600\U0001F600\U0001F600 Featherstonehaugh-Worthington-Montague-Smythe'
        squad = ('Name,Positions,Front row trained,Nickname\r\n\U0001F3C9 Smith,Hooker,Yes,\r\n' + long_name + ',Prop,Yes,\r\n'
                 'Jo \U0001F600Bloggs,Wing,,\r\nJo Bloggs,Centre,,\r\nAmy \U0001F44D,Lock,,Thumbs\r\n')
        chat = ('[30/11/2026, 17:00:00] Captain ' + '\U0001F3C9' * 20 + ' changed the group description: rugby\n'
                '[30/11/2026, 18:00:00] Josh: Availability please? ' + '\U0001F3C9' * 80 + '\n[30/11/2026, 18:05:00] \U0001F3C9 Smith: in\n'
                '[30/11/2026, 18:06:00] Amy \U0001F44D: maybe \U0001F914\n[30/11/2026, 18:07:00] Thumbs: in, actually out x' + '\U0001F915' * 20 + '\n')
        fixtures = [{'date': '2026-12-05', 'opponent': 'A' * 45 + '\U0001F3C9' * 10, 'home': 'away', 'ko': '14:30', 'meet': '12:00', 'meetAt': 'the \U0001F68C', 'venue': '\U0001F3DF ' * 50, 'notes': 'Bring \U0001F9E6'}]
        settings = M.default_settings()
        settings['teams'] = [{'label': '1st XV \U0001F3C9\U0001F3C9', 'bench': 2}]
        state = {'settings': settings, 'squadText': squad, 'sources': [{'label': 'chat', 'kind': 'auto', 'filename': 'chat.txt', 'text': chat}], 'fixtures': fixtures}
        R = js(job('run', state))
        self.assertSame(M.run(copy.deepcopy(state)), R, 'run with emoji')
        sel, players, av = R['selection'], R['squad']['players'], R['availability']
        events = js(job('fixtureEvents', sel, players, fixtures))
        lone = '[\ud800-\udfff]'
        ics, chase, replies = js([job('makeICS', events, '20261130T180000Z'), job('chaseMessage', players, av, 'Sat', ''), job('readReplies', chat, {})])
        self.assertNotRegex(ics, lone)                                # folds fall between whole characters
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in folded_lines(ics)))
        self.assertRegex(chase, '@Jo ' + lone)                         # charAt(0) of a surname starting with an emoji
        self.assertRegex(replies['calls'][0]['text'], lone + '$')      # the call preview is cut at 140 units
        self.assertRegex(replies['replies'][-1]['cue'], lone + '"$')   # the changed-mind cue is cut at 40 units
        self.assertSameCalls([job('makeICS', events, '20261130T180000Z'), job('chaseMessage', players, av, 'Sat \U0001F4C5', ''),
                              job('teamMessage', sel['teams'][0], sel, players, fixtures[0], {'spare': sel['spare']}),
                              job('parseWhatsApp', chat), job('readReplies', chat, {'format': 'union15'}), job('findCalls', js(job('parseWhatsApp', chat))['messages'])])


POSITION_TEXTS = ['Loosehead, Tighthead', 'LHP (can do TH)', 'back row; 4/5', 'No. 8, Flanker', '1,3', '1 3', '2 - 6', 'Hooker / Prop', 'prop either side',
                  'Utility', 'W/FB', 'Stand-off; 15', '12, 13', 'centre or wing', 'half backs', 'GK', 'goalie', 'CB & RB', 'midfield + striker',
                  'Goal defence, WD', 'centre court', 'shooting', 'C', 'Defence', 'right inner', 'left wing', 'forward', 'cf/lf', 'anywhere', '99',
                  'Fly-half (mainly), centre at a push', 'second row only', 'can also play wing too', 'either side prop', 'Front row', 'fullback']


@unittest.skipUnless(NODE, SKIP)
class HelperParity(ParityCase):
    def test_dates_and_times(self):
        dates = ['2026-12-05', '2026/12/5', '05/12/2026', '5.12.26', '12/05/2026', '13/05/2026', '05/13/2026', '31/02/2026', '29/02/2028',
                 'Sat 5th Dec 2026', '5 December 2026', 'December 5, 2026', 'Dec 5', '5th of Sept', 'sept 5th 26', 'next week', '', '1/1/1899',
                 'Injured until 12/12/2026', 'back mid Dec', '2026-13-01 or 01/12/2026', '5 Smarch 2026']
        jobs = [job('parseDate', d, o, y) for d in dates for o in ('dmy', 'mdy') for y in (None, 2026)]
        times = ['14:30', '2.30pm', '2pm', '1430', '12am', '12pm', '9:05 a.m.', '25:00', 'noon', '', '2', '14', '7.5', '13:45:10', '0900', '1:45 PM', 'ko 2']
        jobs += [job('parseTime', t) for t in times] + [job('fmtTime', m) for m in (0, 59, 870, 1439, -1)] + [job('fmtTime12', m) for m in (0, 60, 720, 870, 1439, -5)]
        iso = ['2026-12-05', '2024-02-29', '1970-01-01', '2026-1-5', '0026-12-05', 'nonsense', '']
        jobs += [job('fmtDate', d) for d in iso] + [job('fmtDate', d, True) for d in iso]
        jobs += [job('addDays', d, n) for d in ('2026-12-28', '2028-02-28', '2026-03-29') for n in (1, 7, -60, 365)]
        jobs += [job('daysBetween', a, b) for a, b in (('2026-10-17', '2026-12-05'), ('2026-12-05', '2026-10-17'), ('2026-03-28', '2026-03-30'))]
        self.assertSameCalls(jobs)

    def test_csv_and_text(self):
        texts = ['\ufeffName,"Positions, list",Note\r\n"Tom ""Hads"" Hadley","LH, TH","two\nlines"\r\n', 'a;b;c\n1;"2;3";4', 'a\tb\n1\t2\n', 'a|b|c\n1|2|3',
                 ' a\u00a0 , \u200eb\u202f ,c', '', 'a,b\n\n', 'x,"unterminated\nquote', 'a, "b" ,c', 'only one cell', '\r\n\r\n', 'q"uote,in"side']
        jobs = [job('parseCSV', t) for t in texts] + [job('parseCSV', 'a;b\n1;2', ',')]
        jobs.append(job('toCSV', [['Name', 'Note'], ['=SUM(A1)', 'a, b'], ['-x', 'say "hi"'], ['-5', 16], [None, 4.5], ['+44 7700', '@home'], ['line\nbreak', True]]))
        jobs += [job('norm', t) for t in ['  Se\u00e1n  O\u2019Brien \U0001F3C9 ', 'Z\u00fcrich-Smith', '\ufb01nn', 'ALL\u00a0CAPS', 'Dave\'s', None, 42]]
        jobs += [job('phoneKey', t) for t in ['+44 7700 900779', '07700 900779', '0044 7700 900779', '12345', '(07700) 900-779', '+1 555 010 9999']]
        jobs += [job('plural', n, 'reply', 'replies') for n in (0, 1, 2)] + [job('listText', a) for a in ([], ['a'], ['a', 'b'], ['a', 'b', 'c'])]
        self.assertSameCalls(jobs)

    def test_positions_in_every_format(self):
        squad = 'Name,Positions,Front row trained,Rating\r\n' + ''.join('P%d %s,"%s",%s,%s\r\n' % (i, 'Q' * (i % 3), t.replace('"', ''), ['', 'Yes', 'No', 'n/a'][i % 4], ['4', '8/10', '75%', 'B+', '1st team', '', 'x'][i % 7])
                                                                    for i, t in enumerate(POSITION_TEXTS))
        self.assertSameCalls([job('readSquad', squad, {'format': f}) for f in M.FORMATS])

    def test_chat_formats(self):
        android_12h = '11/27/26, 9:12 PM - Josh: Who\u2019s available Saturday? Reply in/out please\n11/30/26, 6:20 PM - Ed: in\n12/1/26, 7:15 AM - Gus: out\n'
        ios_nnbsp = '[05/12/2026, 9:15:02\u202fam] Josh: Availability for Sat please?\n[05/12/2026, 9:20:00\u202fam] ~\u202fEd: in\n'
        ymd = '[2026-12-01, 18:00:00] Josh: in or out for sat?\n[2026-12-01, 18:05:00] Ed: in\n'
        ambiguous = '[01/02/2026, 18:00] Josh: POLL:\nIn?\nOPTION: Yes (3 votes)\n[01/02/2026, 18:05] Ed: in\n'
        texts = [android_12h, ios_nnbsp, ymd, ambiguous, support.read_sample('whatsapp-chat.txt'), support.read_sample('messy', 'android-chat-us-dates.txt'), 'no messages here']
        jobs = []
        for t in texts:
            jobs += [job('parseWhatsApp', t), job('looksLikeWhatsApp', t), job('detectReplyKind', t), job('readReplies', t, {'kind': 'whatsapp'}),
                     job('readReplies', t, {'kind': 'whatsapp', 'since': ''}), job('readReplies', t, {'kind': 'whatsapp', 'since': '2026-12-01T00:00'})]
        self.assertSameCalls(jobs)

    def test_forms_with_fixture_columns(self):
        form = ('Timestamp,First name,Surname,Sat 5 Dec v Haddon Moor,Sat 12 Dec v Ashby,Comments\r\n12/13/2026 18:00,Tom,Hadley,Yes,No,\r\n'
                '12/13/2026 9:15 PM,Kofi,Mensah,Maybe,Yes,bench please\r\n,Seb,Lowther,,Yes,can\'t do 5th\r\n,,,Yes,,\r\n')
        app = 'Member;Response;Responded\r\nTom Hadley;Accepted;\r\nKofi;Declined;\r\nSeb;Waitlisted;\r\nJosh;Not responded;\r\n'
        jobs = [job('readReplyTable', form), job('readReplyTable', form, {'fixtureHint': 'Ashby'}), job('readReplyTable', form, {'fixtureColumn': 3}),
                job('readReplyTable', app), job('readReplyTable', 'Who,What\r\nTom,in\r\n'), job('readReplyTable', 'Date,Score\r\n1,2\r\n'),
                job('detectReplyKind', form, 'form.txt'), job('detectReplyKind', 'Tom in\nSeb out', 'list.csv'), job('readReplies', app, {'filename': 'app.csv'})]
        self.assertSameCalls(jobs)

    def test_hungarian_with_ties(self):
        rnd = random.Random(7)
        mats = [[[rnd.choice([0, 1, 1, 2, 1e6, 1e9, -146, -146]) for _ in range(rnd.randint(n, 8))] for _ in range(n)] for n in range(1, 7) for _ in range(15)]
        for m in mats:  # rows must share a length
            width = max(len(r) for r in m)
            for r in m:
                r.extend([1e6] * (width - len(r)))
        self.assertSameCalls([job('hungarian', m) for m in mats])

    def test_bench_planning_and_scores(self):
        formats = js([job('getFormat', f) for f in M.FORMATS])
        union, sevens = formats[0], formats[1]
        teams3 = [{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 8}, {'label': '3rd XV', 'bench': 5}]
        jobs = []
        for fr in range(0, 20, 2):
            for prio in ('top', 'most'):
                for teams in (M.default_settings()['teams'], teams3, [{'label': 'Only'}]):
                    jobs.append(job('planBenches', union, dict(M.default_settings(), frPriority=prio, teams=teams), fr))
        jobs += [job('planBenches', sevens, M.default_settings(), 1), job('frontRowNeeded', 22), job('frontRowCover', 19)]
        players = M.read_squad(support.read_sample('squad.csv'))['players']
        for p in players[:20]:
            for pos in (1, 2, 3, 7, 9, 15):
                jobs.append(job('fitAt', p, pos, union))
                jobs.append(job('fitAt', p, pos, union, [2, 9]))
        av = js(job('buildAvailability', players, [], {}))['avail']
        ctx = {'fmt': union, 'settings': M.default_settings(), 'deficits': {'tom-hadley': {'missed': 3}}, 'teamOf': {p['id']: (1 if p['team'] == '2nd XV' else 0) for p in players},
               'teamIndex': 1, 'avail': av, 'offers': {'josh-ellery': [2]}, 'forStart': True}
        jobs += [job('scoreParts', p, pos, ctx) for p in players[:15] for pos in (1, 2, 7)]
        self.assertSameCalls(jobs)

    def test_availability_options(self):
        players = M.read_squad(support.read_sample('squad.csv'))['players']
        sources = js([job('readReplies', support.read_sample('whatsapp-chat.txt'), {'format': 'union15'}),
                      job('readReplies', support.read_sample('messy', 'team-app-attendance.csv'), {'filename': 'app.csv'}),
                      job('readReplies', support.read_sample('messy', 'pasted-list.txt'))])
        for i, s in enumerate(sources):
            s['label'] = 'source %d' % i
        options = [{}, {'manual': {'jack-moorcroft': 'in', 'tom-hadley': 'out'}}, {'matchFixes': {'unknown person': 'jake-summers', 'whitty': '__ignore', 'tom': 'tom-seddon'}},
                   {'date': '2026-12-05'}, {'manual': [], 'matchFixes': None}]
        self.assertSameCalls([job('buildAvailability', players, sources, o) for o in options] + [job('buildAvailability', players, sources[1:], {})])


@unittest.skipUnless(NODE, SKIP)
class FixParity(ParityCase):
    """The JavaScript fixes: team-app notes, front-row shortages, calendar folding, chat notices and reserved names."""

    def test_team_app_notes(self):
        app = ('Member,Response,Responded,Comment\r\nGus Hollins,Accepted,2026-12-02 13:00,Bench only please\r\n'
               "Tom Hadley,Accepted,2026-12-03 21:40,can't make it now\r\nKofi Mensah,Maybe,,hamstring\r\nSeb Lowther,,,Out sorry\r\n"
               'Josh Ellery,Tentative,2026-12-01 10:02,Depends on work\r\nMatt Okonjo,Accepted,2026-12-01 10:05,in but late\r\n')
        form = ('Timestamp,Name,Available?,Notes\r\n01/12/2026 19:30,Alex Example,Yes,Can do 2nds if needed\r\n02/12/2026 08:10,Sam Sample,No,Away\r\n'
                '02/12/2026 09:10,Max Delaney,Yes,but not for the 1sts\r\n')
        self.assertSameCalls([job('readReplyTable', app), job('readReplyTable', form, {'format': 'union15'}), job('readReplies', app, {'filename': 'app.csv'})])

    def test_front_row_shortage(self):
        union = js(job('getFormat', 'union15'))
        teams3 = [{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 5}, {'label': '3rd XV', 'bench': 5}]
        jobs = [job('planBenches', union, dict(M.default_settings(), teams=t, frPriority=pr), fr)
                for fr in (0, 2, 3, 5, 7, 8, 9) for pr in ('top', 'most') for t in (M.default_settings()['teams'], teams3)]
        self.assertSameCalls(jobs)
        base = support.sample_state()
        fr_ids = [p['id'] for p in M.read_squad(base['squadText'])['players'] if p['fr']]
        states = []
        for keep in (5, 4, 7, 2):
            state = copy.deepcopy(base)
            state['manual'] = {pid: 'out' for pid in fr_ids[keep:]}
            states.append(state)
        three = copy.deepcopy(states[0])
        three['settings']['teams'] = teams3
        states.append(three)
        results = js([job('run', st) for st in states])
        self.assertEqual(results[0]['selection']['decisions'][0]['kind'], 'fr-short')
        for st, expected in zip(states, results):
            with self.subTest(front_row=len([p for p in fr_ids if p not in st['manual']]), teams=len(st['settings']['teams'])):
                self.assertSame(M.run(copy.deepcopy(st)), expected, 'run with a front-row shortage')

    def test_calendar_folding(self):
        texts = ['Caf\u00e9 ' * 20, '\U0001F3C9' * 30, 'A' * 66 + '\u00e9\u00e9\u00e9\u00e9\u00e9', 'x' * 74 + '\U0001F3C9', 'B' * 140,
                 'Pen-y-Fa\u00e9n RFC \u2013 \u00c9cole \U0001F3DF\ufe0f ' * 4, '\u00e9' * 37 + 'a', '']
        events = [{'date': '2026-12-05', 'title': t, 'start': 600, 'end': 900, 'location': t[::-1], 'description': t + '\n' + t, 'alarm': 30} for t in texts]
        self.assertSameCalls([job('makeICS', events, '20261130T180000Z')])
        ics = js(job('makeICS', events, '20261130T180000Z'))
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in folded_lines(ics)))

    def test_chat_notices(self):
        chat = ('[01/12/2026, 10:00:00] Corvid: \u200eEd added Tom\n[01/12/2026, 10:00:30] Corvid: \u200eYou were added\n'
                '[01/12/2026, 10:01:00] Tom: \u200eimage omitted\n[01/12/2026, 10:01:30] Ed: \u200e<attached: 0001-PHOTO.jpg>\n'
                '[01/12/2026, 10:02:00] Tom: I left my boots, in for sat\n[01/12/2026, 10:03:00] Club: Messages and calls are end-to-end encrypted.\n'
                '[01/12/2026, 10:04:00] Club: This chat is with a business account\n[01/12/2026, 10:05:00] Ed: \u200eEd changed the subject to "Sat"\n'
                '[01/12/2026, 10:06:00] Josh: Availability for Saturday please?\n[01/12/2026, 10:07:00] Ed: in\n'
                '12/1/26, 10:08 AM - Gus: Disappearing messages are off\n')
        self.assertSameCalls([job('parseWhatsApp', chat), job('readReplies', chat, {}), job('parseWhatsApp', support.read_sample('whatsapp-chat.txt'))])

    def test_reserved_names_and_season_rows(self):
        squad = 'Name,Positions,Front row trained\r\nConstructor,Lock,\r\nValueof Smith,Prop,Yes\r\nTo String,Wing,\r\nTom Hadley,Prop,Yes\r\n'
        players = js(job('readSquad', squad))['players']
        self.assertEqual(players[0]['id'], 'constructor-p')
        history = 'Date,Team,Number,Player,Status\r\n2026-11-28,1st XV,1,Tom Hadley,Started\r\n2026-11-28,1st XV,2,Bob,Started\r\n2026-11-28,2nd XV,1,Constructor,Started\r\n2026-11-28,,,Constructor,"Available, not picked"\r\n'
        fixes = {'bob': '__ignore', 'constructor': 'constructor-p'}
        read = js(job('readHistory', history, players, {'matchFixes': fixes}))
        self.assertSameCalls([job('readSquad', squad), job('readHistory', history, players, {'matchFixes': fixes}), job('readHistory', history, players),
                              job('historyRows', read['history'], players), job('matchName', 'constructor', players, {}),
                              job('buildAvailability', players, [{'label': 'l', 'kind': 'list', 'replies': [{'sender': 'Constructor', 'when': '', 'text': 'in', 'status': 'in', 'cue': 'in', 'conds': {}, 'about': '', 'row': 1}, {'sender': 'constructor', 'when': '', 'text': 'out', 'status': 'out', 'cue': 'out', 'conds': {}, 'about': '', 'row': 2}]}], {'manual': {'constructor-p': 'maybe'}})])


XLSX_PATTERN = '^xl/(workbook\\.xml|_rels/workbook\\.xml\\.rels|sharedStrings\\.xml|styles\\.xml|worksheets/[^/]+\\.xml)$'


def zip_parts(path, pattern=None):
    """The entries of a .zip read with Python's zipfile, as the CLI reads them."""
    import re
    import zipfile
    rx = re.compile(pattern) if pattern else None
    with zipfile.ZipFile(path) as z:
        names = [i.filename for i in z.infolist() if not i.filename.endswith('/')]
        return {'names': names, 'parts': {n: z.read(n).decode('utf-8-sig', errors='replace') for n in names if not rx or rx.search(n)}}


def workbook(sheets, shared=None, styles=None, date1904=False, target='worksheets/sheet%d.xml'):
    """The XML parts of an .xlsx: sheets are (name, state, rows xml)."""
    ns = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    wb = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook %s><workbookPr%s/><sheets>' % (ns, ' date1904="1"' if date1904 else '')
          + ''.join('<sheet name="%s" sheetId="%d"%s r:id="rId%d"/>' % (n, i + 1, ' state="%s"' % st if st else '', i + 1) for i, (n, st, _) in enumerate(sheets))
          + '</sheets></workbook>')
    rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + ''.join('<Relationship Id="rId%d" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="%s"/>' % (i + 1, target % (i + 1))
                      for i in range(len(sheets))) + '</Relationships>')
    files = {'xl/workbook.xml': wb, 'xl/_rels/workbook.xml.rels': rels}
    for i, (_, _, xml) in enumerate(sheets):
        files['xl/worksheets/sheet%d.xml' % (i + 1)] = '<worksheet %s><sheetData>%s</sheetData></worksheet>' % (ns, xml)
    if shared is not None:
        files['xl/sharedStrings.xml'] = '<sst count="%d">%s</sst>' % (len(shared), ''.join(shared))
    if styles is not None:
        files['xl/styles.xml'] = styles
    return files


STYLES = ('<styleSheet><numFmts count="4"><numFmt numFmtId="164" formatCode="dd/mm/yyyy\\ hh:mm"/><numFmt numFmtId="165" formatCode="&quot;Day &quot;0"/>'
          '<numFmt numFmtId="166" formatCode="[$-809]dd mmmm yyyy;@"/><numFmt numFmtId="167" formatCode="0.00"/></numFmts>'
          '<cellXfs count="7"><xf numFmtId="0"/><xf numFmtId="14"/><xf numFmtId="164"/><xf numFmtId="165"/><xf numFmtId="166"/><xf numFmtId="167"/><xf numFmtId="22"/></cellXfs></styleSheet>')
EDGE_ROWS = (
    '<row r="1"><c r="A1" t="inlineStr"><is><t>Tom &amp; Jerry</t></is></c><c r="B1" t="inlineStr"><is><r><t>Ab</t></r><r><t xml:space="preserve"> cd </t></r></is></c>'
    '<c r="C1" t="b"><v>1</v></c><c r="D1" t="b"><v>0</v></c><c r="E1" t="e"><v>#N/A</v></c><c r="F1" t="str"><f>A1&amp;"x"</f><v>Tom x</v></c>'
    '<c r="G1" t="d"><v>2026-12-05T00:00:00</v></c><c r="H1" t="s"><v>0</v></c><c r="I1" t="s"><v>1</v></c><c r="J1" t="s"><v>2</v></c><c r="K1" t="s"><v>3</v></c><c r="L1" t="s"><v>9</v></c><c r="M1" t="s"><v>x</v></c></row>'
    '<row r="2"/><row r="4"><c r="B4" s="1"><v>45996</v></c><c r="E4" s="2"><v>45996.6875</v></c><c s="3"><v>7</v></c><c r="AA4" s="4"><v>45996.25</v></c></row>'
    '<row><c r="A5" s="5"><v>3.5</v></c><c r="B5" s="6"><v>45996.99999</v></c><c r="C5" t="s"><v></v></c><c r="D5"><v>12345678901</v></c><c r="1X"><v>dropped</v></c></row>'
    '<row r="7"><c r="C7" t="n"/><c r="D7"><v>  </v></c></row><row r="9"><c r="A9" t="inlineStr"><is><t></t></is></c></row>'
)
EDGE_SHARED = ['<si><r><t>Ki</t></r><r><t>yo</t></r><rPh sb="0" eb="1"><t>KI</t></rPh></si>', '<si><t/></si><si><t>after the empty one</t></si>',
               '<si><t>a&#x1F3C9;b&#65;&#0;&#x110000;</t></si>']


@unittest.skipUnless(NODE, SKIP)
class SpreadsheetParity(ParityCase):
    """Workbooks and zipped chat exports: xlsx_to_rows, excel_date and chat_entry against the JavaScript."""

    def test_sample_workbooks_and_zip(self):
        for rel in ('squad-register.xlsx', os.path.join('messy', 'forms-export.xlsx'), os.path.join('messy', 'whatsapp-iphone-export.zip')):
            path = os.path.join(ROOT, 'samples', rel)
            with self.subTest(file=rel):
                js_zip = js(job('__zipParts', path, XLSX_PATTERN if rel.endswith('.xlsx') else ''))
                py_zip = zip_parts(path, XLSX_PATTERN if rel.endswith('.xlsx') else None)
                self.assertEqual(js_zip['error'], '')
                self.assertEqual((js_zip['names'], js_zip['parts']), (py_zip['names'], py_zip['parts']))
                if rel.endswith('.xlsx'):
                    rows = js(job('xlsxToRows', js_zip['parts']))
                    self.assertSame(M.xlsx_to_rows(py_zip['parts']), rows, 'xlsxToRows')
                    text = M.to_csv(rows['rows'])
                    self.assertSameCalls([job('toCSV', rows['rows']), job('readSquad', text), job('readReplies', text, {'filename': os.path.basename(rel)}),
                                          job('findColumns', rows['rows'], M.REPLY_COLUMNS), job('findColumns', rows['rows'], M.SQUAD_COLUMNS)])
                else:
                    self.assertSameCalls([job('chatEntry', js_zip['names'])])
                    self.assertEqual(js_zip['parts']['_chat.txt'], support.read_sample('whatsapp-chat.txt'))
        sheets = js(job('xlsxToRows', zip_parts(os.path.join(ROOT, 'samples', 'squad-register.xlsx'), XLSX_PATTERN)['parts']))
        self.assertEqual((sheets['sheetName'], [s['hidden'] for s in sheets['sheets']]), ('Registrations', [False, True]))

    def test_zip_files_made_here(self):
        import tempfile
        import zipfile
        files = workbook([('Lookups', 'hidden', '<row r="1"><c r="A1" t="inlineStr"><is><t>secret</t></is></c></row>'), ('Players', None, EDGE_ROWS)],
                         shared=EDGE_SHARED, styles=STYLES)
        with tempfile.TemporaryDirectory() as tmp:
            for method in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
                path = os.path.join(tmp, 'made-%d.xlsx' % method)
                with zipfile.ZipFile(path, 'w', method) as z:
                    z.writestr('[Content_Types].xml', '<Types/>')
                    for name, text in files.items():
                        z.writestr(name, ('\ufeff' if name.endswith('styles.xml') else '') + text)
                js_zip = js(job('__zipParts', path, XLSX_PATTERN))
                self.assertEqual(js_zip['parts'], zip_parts(path, XLSX_PATTERN)['parts'])
                self.assertSame(M.xlsx_to_rows(js_zip['parts']), js(job('xlsxToRows', js_zip['parts'])), 'xlsxToRows (zip method %d)' % method)
            chat = os.path.join(tmp, 'chat.zip')
            with zipfile.ZipFile(chat, 'w', zipfile.ZIP_DEFLATED) as z:
                z.writestr('__MACOSX/WhatsApp Chat - Corvid/._chat.txt', 'junk')
                z.writestr('WhatsApp Chat - Corvid/IMG-0001.jpg', 'x')
                z.writestr('WhatsApp Chat - Corvid/_chat.txt', support.read_sample('whatsapp-chat.txt'))
            js_zip = js(job('__zipParts', chat, ''))
            self.assertEqual(js_zip['parts'], zip_parts(chat)['parts'])
            self.assertSameCalls([job('chatEntry', js_zip['names'])])

    def test_hand_made_workbooks(self):
        hidden_first = [('Hidden', 'hidden', '<row r="1"><c r="A1" t="inlineStr"><is><t>Name</t></is></c></row>'), ('Players', None, EDGE_ROWS)]
        all_hidden = [('One', 'veryHidden', '<row r="1"><c r="A1" t="inlineStr"><is><t>x</t></is></c></row>'), ('Two', 'hidden', '')]
        cases = [
            workbook(hidden_first, shared=EDGE_SHARED, styles=STYLES),
            workbook(hidden_first, shared=EDGE_SHARED, styles=STYLES, date1904=True),
            workbook(hidden_first, shared=EDGE_SHARED, styles=STYLES, target='/xl/worksheets/sheet%d.xml'),
            workbook(hidden_first, shared=EDGE_SHARED, styles=STYLES, target='./worksheets/sheet%d.xml'),
            workbook(hidden_first),                          # no shared strings or styles
            workbook(all_hidden), workbook([('Empty', None, '')]), workbook([]),
            {'xl/styles.xml': STYLES}, {},
            dict(workbook([('S', None, EDGE_ROWS)], shared=EDGE_SHARED, styles=STYLES.replace('<cellXfs count="7">', '<cellXfs count="7"><xf numFmtId="x"/>'))),
            {'/' + k: v for k, v in workbook([('S', None, EDGE_ROWS)], shared=EDGE_SHARED).items()},
        ]
        self.assertSameCalls([job('xlsxToRows', f) for f in cases])

    def test_excel_dates_and_chat_names(self):
        values = ['0', '0.5', '1', '59', '60', '61', '45996', '45996.6875', '45996.99999', '45996.999999', '2958465', '2958466', '-1', 'abc', '', ' 12.5e1xyz',
                  '1e5', '.5', 'Infinity', 45996, 45996.25, None]
        jobs = [job('excelDate', v, d) for v in values for d in (False, True)]
        names = [['_chat.txt'], ['WhatsApp Chat with Corvid.txt', 'notes.txt'], ['__MACOSX/_chat.txt', 'a/_CHAT.TXT'], ['readme.md', 'IMG.jpg'], [],
                 ['x/y/whatsapp.TXT', 'z.txt'], ['folder/_chat.txt.bak', 'other.txt']]
        jobs += [job('chatEntry', n) for n in names]
        self.assertSameCalls(jobs)

    def test_squad_writing(self):
        texts = [support.read_sample('squad.csv'), support.read_sample('messy', 'squad-export-semicolons.csv'),
                 M.to_csv(M.xlsx_to_rows(zip_parts(os.path.join(ROOT, 'samples', 'squad-register.xlsx'), XLSX_PATTERN)['parts'])['rows'])]
        jobs = []
        for text in texts:
            players = js(job('readSquad', text))['players']
            jobs.append(job('squadToCSV', players))
            jobs.append(job('readSquad', js(job('squadToCSV', players))))
        jobs += [job('newPlayer', n) for n in ['Tom  Hadley ', '', None, 'Constructor', 'Se\u00e1n O\u2019Brien', 'Cher', ' \u00a0 ']]
        state = support.sample_state()
        empty = dict(state, squadText='')
        unmatched = [js(job('run', empty))['availability']['unmatched']]
        messy = copy.deepcopy(state)
        for name in ('team-app-attendance.csv', 'pasted-list.txt', 'android-chat-us-dates.txt'):
            messy['sources'].append({'label': name, 'kind': 'auto', 'filename': name, 'text': support.read_sample('messy', name)})
        unmatched.append(js(job('run', messy))['availability']['unmatched'])
        unmatched.append([{'name': '+44 7700 900779'}, {'name': '\u202a+44 7700 900779\u202c'}, {'name': '~\u202fDanny K (2nds)'}, {'name': 'danny k'},
                          {'name': '07700 900 123'}, {'name': 'Jo \U0001F3C9 Bloggs'}, {'name': ''}, {}, {'name': '12345'}, {'name': "o'neill-SMITH"}])
        jobs += [job('namesFromReplies', u) for u in unmatched] + [job('namesFromReplies', None)]
        self.assertSameCalls(jobs)

    def test_squad_columns_and_project(self):
        state = support.sample_state()
        register = M.to_csv(M.xlsx_to_rows(zip_parts(os.path.join(ROOT, 'samples', 'squad-register.xlsx'), XLSX_PATTERN)['parts'])['rows'])
        with_cols = dict(copy.deepcopy(state), squadText=register, squadColumns={'headerRow': 1, 'map': {'name': 0, 'positions': 1, 'fr': 2, 'rating': 3, 'team': 4, 'phone': 5}})
        odd_cols = dict(copy.deepcopy(state), squadColumns={'headerRow': 0, 'map': {'name': 0, 'positions': None, 'team': 4}})
        no_map = dict(copy.deepcopy(state), squadColumns={'headerRow': 3})
        states = [with_cols, odd_cols, no_map]
        for st, expected in zip(states, js([job('run', s) for s in states])):
            self.assertSame(M.run(copy.deepcopy(st)), expected, 'run with squadColumns')
        made = js(job('makeProject', with_cols))
        self.assertSame(py('makeProject', with_cols), made, 'makeProject')
        texts = [json.dumps(made), json.dumps(dict(made, squadColumns={'headerRow': 2})), json.dumps(dict(made, squadColumns=[1])), json.dumps(dict(made, squadColumns='x'))]
        self.assertSameCalls([job('readProject', t) for t in texts])

    def test_header_matching_order(self):
        rows = [['ID', 'Start time', 'Completion time', 'Email', 'Name', 'Are you available?', 'Anything we should know?'], ['1', '2026-12-01 08:13', '2026-12-01 08:14', 'x', 'Tom', 'Yes', 'late']]
        flipped = [[r[0], r[2], r[1]] + r[3:] for r in rows]
        squadish = [['Players list', 'Full name', 'Player', 'Name of player', 'Position 1', 'Other positions'], ['', 'Tom Hadley', 'Tom', 'T', 'LH', 'TH']]
        self.assertSameCalls([job('findColumns', r, spec) for r in (rows, flipped, squadish) for spec in (M.REPLY_COLUMNS, M.SQUAD_COLUMNS, M.HISTORY_COLUMNS)]
                             + [job('readReplyTable', M.to_csv(r)) for r in (rows, flipped)])

    def test_long_calendar_lines(self):
        events = [{'date': '2026-12-05', 'title': '1st XV away at ' + 'Llanfairpwllgwyngyll ' * 6, 'start': 600, 'end': 900, 'alarm': 120},
                  {'date': '2026-12-05', 'title': 'Caf\u00e9 \U0001F3C9 ' * 20, 'alarm': 45}, {'date': '2026-12-05', 'title': 'Constructor', 'alarm': 0}]
        ics = js(job('makeICS', events, '20261130T180000Z'))
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in ics.split('\r\n')))
        self.assertIn('\r\nUID:1st-xv-away-at-llanfairpwllgwyngyll-llan-2026-12-05-0@selection-night\r\n', ics)  # slug cut to 40 characters
        self.assertSameCalls([job('makeICS', events, '20261130T180000Z')])


@unittest.skipUnless(NODE, SKIP)
class RepairParity(ParityCase):
    """Teams marked as sent: snapshot, repair after drop-outs, bench numbers and the change message."""

    @classmethod
    def setUpClass(cls):
        cls.base = support.sample_state()
        first = js(job('run', cls.base))
        cls.sent = js(job('snapshot', first['selection'], '2026-12-03T21:00'))
        teams3 = [{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 5}, {'label': '3rd XV', 'bench': 3}]
        three = copy.deepcopy(cls.base)
        three['settings']['teams'] = teams3
        three['fixtures'] = three['fixtures'] + [{'date': '2026-12-05', 'opponent': 'Ashby Quay 3rds', 'home': 'away'}]
        sent3 = js(job('snapshot', js(job('run', three))['selection']))
        cls.states = {
            'sent, no changes': cls.state(),
            'Tom Hadley withdrawn (ill)': cls.state({'tom-hadley': 'out'}, {'tom-hadley': 'ill'}),
            'Callum Strachan withdrawn': cls.state({'callum-strachan': 'out'}),
            'Tom Hadley and Sam Okoro withdrawn': cls.state({'tom-hadley': 'out', 'sam-okoro': 'out'}, {'sam-okoro': 'hamstring'}),
            'withdrawal and a lock': cls.state({'tom-hadley': 'out'}, {}, {'jake-summers': {'team': 0, 'slot': 'pos:11'}, 'kofi-mensah': {'slot': 'out'}}),
            'three teams': dict(copy.deepcopy(three), sent=sent3, manual={'tom-hadley': 'out', 'rhys-pengelly': 'out'}, reasons={'rhys-pengelly': 'work'}),
            'three teams, no changes': dict(copy.deepcopy(three), sent=sent3, reasons={}),
            'snapshot from fewer teams': cls.state({'tom-hadley': 'out'}, teams=teams3, fixtures=three['fixtures']),
            'maybe and reply changes': cls.state({'josh-ellery': 'maybe', 'finn-galloway': 'in'}),
        }
        names = list(cls.states)
        cls.js = dict(zip(names, js([job('run', cls.states[k]) for k in names])))

    @classmethod
    def state(cls, manual=None, reasons=None, locks=None, teams=None, fixtures=None):
        st = copy.deepcopy(cls.base)
        st.update(sent=copy.deepcopy(cls.sent), manual=manual or {}, reasons=reasons or {}, locks=locks or {})
        if teams:
            st['settings']['teams'] = teams
        if fixtures:
            st['fixtures'] = fixtures
        return st

    def test_runs_after_sending(self):
        for name, st in self.states.items():
            with self.subTest(scenario=name):
                result = M.run(copy.deepcopy(st))
                expected = self.js[name]
                self.assertSame([result['selection'].get(k) for k in ('changes', 'withdrawn')],
                                [expected['selection'].get(k) for k in ('changes', 'withdrawn')], name + ': changes')
                self.assertSame(result, expected, name)
        self.assertEqual(self.js['sent, no changes']['selection']['changes'], [])
        self.assertEqual(self.js['three teams, no changes']['selection']['changes'], [])
        self.assertTrue(self.js['Tom Hadley withdrawn (ill)']['selection']['changes'])

    def test_json_text_identical(self):
        st = self.states['Tom Hadley and Sam Okoro withdrawn']
        self.assertEqual(M.to_json(M.run(copy.deepcopy(st))), js_text(job('run', st)))

    def test_change_messages(self):
        jobs = []
        for name, st in self.states.items():
            r = self.js[name]
            sel, players = r['selection'], r['squad']['players']
            jobs += [job('changeMessage', sel, players, st['fixtures'], st['reasons']), job('changeMessage', sel, players, [], None),
                     job('changeMessage', sel, players, st['fixtures'], {'tom-hadley': '', 'callum-strachan': 'stag do', 'sam-okoro': 4})]
        results = js(jobs)
        self.assertEqual(results[0], '')
        self.assertIn('Out: Tom Hadley (ill)', results[3])
        self.assertSameCalls(jobs)

    def test_snapshot_diff_and_repair_calls(self):
        r = self.js['Tom Hadley withdrawn (ill)']
        sel, players, av = r['selection'], r['squad']['players'], r['availability']
        moved = copy.deepcopy(sel)
        moved['teams'][0]['starters'][0]['id'] = ''
        moved['teams'][1]['bench'] = moved['teams'][1]['bench'][:1]
        st = self.states['withdrawal and a lock']
        self.assertSameCalls([
            job('snapshot', sel), job('snapshot', sel, ''), job('diffTeams', self.sent, sel), job('diffTeams', self.sent, moved),
            job('diffTeams', {'teams': []}, sel), job('diffTeams', self.sent, {'teams': moved['teams'][:1]}),
            job('repairTeams', players, av, st['settings'], st['history'], self.sent, {'locks': st['locks'], 'date': '2026-12-05'}),
            job('repairTeams', players, av, st['settings'], [], self.sent),
        ])

    def test_project_keeps_sent_and_reasons(self):
        st = self.states['Tom Hadley withdrawn (ill)']
        made = js(job('makeProject', st))
        self.assertSame(py('makeProject', st), made, 'makeProject')
        self.assertSame(py('makeProject', dict(st, sent=None, reasons=None)), js(job('makeProject', dict(st, sent=None, reasons=None))), 'makeProject without sent')
        texts = [json.dumps(made), json.dumps(dict(made, sent={'teams': 'x'})), json.dumps(dict(made, sent={'at': 'x'})), json.dumps(dict(made, reasons=[]))]
        self.assertSameCalls([job('readProject', t) for t in texts])
        back = js(job('readProject', texts[0]))['project']
        self.assertSame(M.run(copy.deepcopy(back)), js(job('run', back)), 'run(read_project(make_project(state)))')


@unittest.skipUnless(NODE, SKIP)
class SmallFixParity(ParityCase):
    """Loop 2's small fixes: guarded names, time-only cells and phone senders."""

    def test_guarded_names_round_trip(self):
        squad = M.to_csv([['Name', 'Positions', 'Mobile'], ['=Bob Smith', 'Lock', ''], ['-Dan Jones', 'Wing', ''], ['+44 7700 900111', 'Prop', ''], ['@Sam', 'Hooker', ''],
                          ["'Quoted", 'Centre', ''], ['Tom Hadley', 'Prop', '+44 7700 900879']])
        replies = M.to_csv([['Name', 'Response'], ['=Bob Smith', 'Yes'], ['-Dan Jones', 'No'], ["'-Dan Jones", 'Maybe']])
        players = js(job('readSquad', squad))['players']
        self.assertEqual([p['name'] for p in players][:2], ['=Bob Smith', '-Dan Jones'])
        history = M.to_csv([['Date', 'Team', 'Number', 'Player', 'Status'], ['2026-11-28', '1st XV', '1', '=Bob Smith', 'Started'], ['2026-11-28', '1st XV', '2', '-Dan Jones', 'Started']])
        self.assertSameCalls([job('readSquad', squad), job('readReplyTable', replies), job('readHistory', history, players), job('squadToCSV', players),
                              job('readSquad', js(job('squadToCSV', players)))])

    def test_time_only_cells(self):
        styles = ('<styleSheet><numFmts count="4"><numFmt numFmtId="164" formatCode="h:mm"/><numFmt numFmtId="165" formatCode="[h]:mm:ss"/>'
                  '<numFmt numFmtId="166" formatCode="dd/mm/yyyy h:mm"/><numFmt numFmtId="167" formatCode="mm:ss"/></numFmts><cellXfs count="7">'
                  '<xf numFmtId="0"/><xf numFmtId="164"/><xf numFmtId="165"/><xf numFmtId="166"/><xf numFmtId="20"/><xf numFmtId="46"/><xf numFmtId="167"/></cellXfs></styleSheet>')
        cells = ''.join('<c r="%s1" s="%d"><v>%s</v></c>' % (col, s, v) for col, s, v in
                        (('A', 1, '0.75'), ('B', 2, '1.5'), ('C', 3, '0.5'), ('D', 4, '0.6041666667'), ('E', 5, '0.999999'), ('F', 6, '0.0006944'), ('G', 1, '45996.75'), ('H', 4, '0')))
        files = workbook([('Times', None, '<row r="1">%s</row>' % cells)], styles=styles)
        jobs = [job('xlsxToRows', files)] + [job('excelDate', v, d, t) for v in ('0.75', '1.75', '0.9999999', '0', '45996.5', 'x') for d in (False, True) for t in (True, False, None)]
        self.assertSameCalls(jobs)

    def test_phone_senders(self):
        unmatched = [{'name': '~\u202f+44 7700 900779'}, {'name': '+447700900779'}, {'name': '\u200e+44 7700 900779\u202c'}, {'name': '07700 900779'},
                     {'name': '~ 07700 900123'}, {'name': '+1 (555) 010-9999'}, {'name': '\u202a+44 7700 900123\u202c'}, {'name': 'Danny K'}, {'name': '~ Danny K'}]
        self.assertSameCalls([job('namesFromReplies', unmatched)])
        self.assertEqual(js(job('namesFromReplies', unmatched))['numbers'], ['+44 7700 900779', '07700 900123', '+1 (555) 010-9999'])


def _grid(headers, rows):
    return M.to_csv([headers] + rows)


AHEAD_TEXTS = {
    'grid headers': _grid(['Timestamp', 'Name', 'Can you play? [12 Dec]', 'Can you play? [19 Dec]', 'Comments'],
                          [['01/12/2026 08:00', 'Tom Hadley', 'Yes', 'No', ''], ['01/12/2026 09:00', 'Kofi Mensah', 'Maybe', '', 'Away the 19th']]),
    'into the new year': _grid(['Name', 'Sat 19 Dec', 'Sat 26 Dec', 'Sat 2 Jan', 'Sat 9 Jan'], [['Tom Hadley', 'Yes', 'No', 'Yes', 'Yes']]),
    'back across the new year': _grid(['Name', '[2 Jan]', '[19 Dec]'], [['Tom Hadley', 'Yes', 'Yes']]),
    'explicit years': _grid(['Player', '12/12/2026', '2027-01-09', 'Sat 16 Jan 2027'], [['Tom Hadley', 'in', 'out', 'maybe']]),
    'duplicates': _grid(['Name', '[12 Dec]', '[19 Dec]'], [['Tom Hadley', 'Yes', 'Yes'], ['Kofi Mensah', 'No', 'No'], ['TOM  hadley', 'No', 'Maybe'],
                                                       ['Jos\u00e9 Silva', 'Yes', ''], ['Jose Silva', 'No', 'No']]),
    'unclear answers': _grid(['Name', '[12 Dec]', '[19 Dec]', '[26 Dec]'],
                             [['Tom Hadley', 'dunno', ' ', 'If needed'], ['Kofi Mensah', 'Available', "can't make it", '50/50'],
                              ['Rhys Pengelly', '\U0001F44D', 'Nope', 'reserve'], ['Sam Okoro', 'only if short', 'in', 'tbc']]),
    'first and last names': _grid(['First name', 'Surname', 'Notes', '[12 Dec]'], [['Tom', 'Hadley', 'fine', 'Yes'], ['', '', '', 'Yes'], ['Kofi', '', '', 'No']]),
    'no name column': _grid(['Email', '[12 Dec]', '[19 Dec]'], [['a@example.com', 'Yes', 'No']]),
    'no date column': _grid(['Name', 'Response', 'Comments'], [['Tom Hadley', 'Yes', '']]),
    'blank and nameless rows': _grid(['Name', '[12 Dec]'], [['', ''], ['', 'Yes'], ["'=Bob Smith", 'Yes'], ['Tom Hadley', 'Yes']]),
    'title line above': 'Weeks ahead\r\n' + _grid(['Name', 'Sat 12 Dec', 'Other [notes]', 'Sat 19 Dec'], [['Tom Hadley', 'Yes', 'x', 'No']]),
    'short rows': _grid(['Name', '[12 Dec]', '[19 Dec]', '[26 Dec]'], [['Tom Hadley', 'Yes']]),
}
AHEAD_OPTIONS = [{'today': '2026-11-30'}, {'today': '2027-01-05'}, {}, {'year': 2025}, {'today': '2026-11-30', 'format': 'sevens'}, {'today': 'soon'}]

FIXTURE_TEXTS = {
    'synonyms': M.to_csv([['Match date', 'Our team', 'Opposition', 'Home or away', 'Kick off', 'Meet time', 'Ground', 'Comp'],
                          ['12/12/2026', '1sts', 'Brayfield', 'Home', '2.15pm', '1pm', 'Corvid Park', 'League'],
                          ['12/12/2026', '2nds', 'Brayfield 2nds', 'away from home', '1400', '', 'Brayfield Rec', ''],
                          ['05/12/2026', '1st XV', "'=Haddon Moor", 'at home', 'TBC', '', '', 'Cup'],
                          ['5 Dec 2026', '', 'Tollmere', 'N', '00:30', '', '', ''],
                          ['', '', '', '', '', '', '', ''],
                          ['soon', '1st XV', 'Kingsferry', 'A', '14:00', '', '', '']]),
    'dates without a year': M.to_csv([['Date', 'Opponent', 'KO'], ['Sat 17 Oct', 'Ashby Quay', '14:30'], ['Sat 24 Oct', 'Elmswold', '']]),
    'no opponent or team': M.to_csv([['Date', 'Venue', 'KO'], ['17/10/2026', 'Corvid Park', '14:30']]),
    'team only': M.to_csv([['Date', 'Team', 'KO', 'H/A'], ['17/10/2026', '1st XV', '14:30', 'h'], ['17/10/2026', 'Vets', '11:00', 'a']]),
    'nothing like a list': 'just some words\r\nand more words\r\n',
}


@unittest.skipUnless(NODE, SKIP)
class AheadParity(ParityCase):
    """Loop 3: the fixture list, the weeks-ahead form, the season calendar and the shout-outs."""

    @classmethod
    def setUpClass(cls):
        squad, season = support.read_sample('squad.csv'), support.read_sample('season-so-far.csv')
        cls.players = js(job('readSquad', squad))['players']
        cls.history = js(job('readHistory', season, cls.players))['history']
        cls.fixtures_text = support.read_sample('fixtures.csv')
        cls.ahead_text = support.read_sample('availability-ahead.csv')
        cls.fixtures = js(job('readFixtureList', cls.fixtures_text))['fixtures']
        cls.ahead = js(job('readAhead', cls.ahead_text, {'today': '2026-11-30'}))
        cls.settings = M.default_settings()

    def test_reading_the_samples(self):
        self.assertSameCalls([job('readFixtureList', self.fixtures_text), job('readFixtureList', self.fixtures_text, {'year': 2026}),
                              job('readAhead', self.ahead_text, {'today': '2026-11-30'}), job('readAhead', self.ahead_text),
                              job('readFixtureList', support.read_sample('templates/fixtures-template.csv')),
                              job('readAhead', support.read_sample('templates/weeks-ahead-template.csv'), {'today': '2026-11-30'})])
        self.assertEqual([w['date'] for w in self.ahead['weeks']], ['2026-12-12', '2026-12-19', '2027-01-09', '2027-01-16'])
        self.assertEqual(len(self.fixtures), 12)

    def test_weeks_ahead_on_the_samples(self):
        opts = {'history': self.history, 'fixtureList': self.fixtures}
        jobs = [job('aheadWeeks', self.players, self.ahead, self.settings, opts)]
        self.assertSameCalls(jobs)
        self.assertEqual(M.to_json(py('aheadWeeks', self.players, self.ahead, self.settings, opts)), js_text(jobs[0]))
        res = js(jobs[0])
        self.assertEqual([w['verdict'] for w in res['weeks']], ['tight', 'short', 'ok', 'ok'])

    def test_weeks_ahead_variations(self):
        three = dict(self.settings, teams=[{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 5}, {'label': '3rd XV', 'bench': 3}])
        small = dict(self.settings, teams=[{'label': '1st XV'}, {'label': '2nd XV', 'bench': '3'}], maybes='never')
        injured = copy.deepcopy(self.players)
        for p in injured:
            if p['id'] == 'tom-hadley':
                p.update(injured=True, injuredUntil='2026-12-15')
            if p['id'] == 'kofi-mensah':
                p.update(injured=True, injuredUntil='')
        odd = {'weeks': [{'header': 'Sat 12 Dec', 'date': '2026-12-12'}, {'date': '2026-12-19'}],
               'rows': [{'name': 'Tom Hadley', 'statuses': ['in', 'out']}, {'name': 'Big T', 'statuses': ['in', 'in']},
                        {'name': 'Nobody Known', 'statuses': ['in', 'in']}, {'name': 'Tom', 'statuses': ['maybe', 'in']},
                        {'name': 'Mystery Player', 'statuses': ['in', 'maybe']}]}
        fixes = {'big t': 'callum-strachan', 'nobody known': '__ignore'}
        sevens = js(job('readSquad', support.read_sample('squad.csv'), {'format': 'sevens'}))['players']
        jobs = [job('aheadWeeks', self.players, self.ahead, self.settings),
                job('aheadWeeks', self.players, self.ahead, three, {'history': self.history, 'fixtureList': self.fixtures}),
                job('aheadWeeks', self.players, self.ahead, small, {'history': [], 'fixtureList': []}),
                job('aheadWeeks', injured, self.ahead, self.settings, {'history': self.history}),
                job('aheadWeeks', self.players, odd, self.settings, {'matchFixes': fixes}),
                job('aheadWeeks', self.players, {'weeks': [], 'rows': []}, self.settings),
                job('aheadWeeks', sevens, self.ahead, dict(self.settings, format='sevens', teams=[{'label': '7s A'}, {'label': '7s B'}]))]
        self.assertSameCalls(jobs)

    def test_read_ahead_edge_cases(self):
        jobs = [job('readAhead', text, opts) for text in AHEAD_TEXTS.values() for opts in AHEAD_OPTIONS]
        self.assertSameCalls(jobs)
        crossing = js(job('readAhead', AHEAD_TEXTS['into the new year'], {'today': '2026-11-30'}))
        self.assertEqual([w['date'] for w in crossing['weeks']], ['2026-12-19', '2026-12-26', '2027-01-02', '2027-01-09'])

    def test_fixture_lists(self):
        jobs = [job('readFixtureList', text, opts) for text in FIXTURE_TEXTS.values() for opts in (None, {'year': 2026})]
        self.assertSameCalls(jobs)

    def test_fixture_for(self):
        listed = js(job('readFixtureList', FIXTURE_TEXTS['synonyms']))['fixtures'] + self.fixtures
        teams = self.settings['teams']
        alone = [{'date': '2026-12-26', 'team': '', 'opponent': 'Boxing Day Vets'}]
        jobs = [job('fixtureFor', listed, d, label, i, teams) for d in ('2026-12-05', '2026-12-12', '2026-12-19', '2027-02-01')
                for i, label in enumerate(['1st XV', '2nd XV', '3rd XV'])]
        jobs += [job('fixtureFor', alone, '2026-12-26', '1st XV', 0, teams), job('fixtureFor', alone, '2026-12-26', '2nd XV', 1, teams),
                 job('fixtureFor', alone + alone, '2026-12-26', '1st XV', 0, teams), job('fixtureFor', None, '2026-12-26', '1st XV', 0),
                 job('fixtureFor', alone, '2026-12-26', '', 0, None), job('fixtureFor', listed, '2026-12-12', 'firsts', 5, teams)]
        self.assertSameCalls(jobs)

    def test_season_events_and_calendar(self):
        listed = js(job('readFixtureList', FIXTURE_TEXTS['synonyms']))['fixtures'] + self.fixtures
        listed.append({'date': '2026-12-26', 'team': '', 'opponent': '', 'home': '', 'ko': '', 'meet': '', 'venue': '', 'competition': ''})
        option_sets = [None, {}, {'team': '1st XV'}, {'team': '2ND xv'}, {'club': 'Corvid Park RFC', 'meetHome': 60, 'meetAway': 90, 'alarm': 1440},
                       {'meetHome': 0, 'meetAway': 0, 'alarm': 0}, {'meetHome': '45', 'meetAway': '100'}, {'team': 'Nobody'}]
        jobs = [job('seasonEvents', listed, o) for o in option_sets]
        self.assertSameCalls(jobs)
        events = js(jobs)
        ics = [job('makeICS', ev, '20261130T120000Z') for ev in events]
        self.assertSameCalls(ics)
        for j, text in zip(ics, js(ics)):
            self.assertEqual(py('makeICS', *j['args']), text)

    def test_shout_messages(self):
        res = js(job('aheadWeeks', self.players, self.ahead, self.settings, {'history': self.history, 'fixtureList': self.fixtures}))
        three = dict(self.settings, teams=[{'label': '1st XV'}])
        jobs = []
        for w in res['weeks']:
            jobs += [job('shoutMessage', w, self.settings, self.players, self.ahead), job('shoutMessage', w, three, self.players, self.ahead),
                     job('shoutMessage', w, self.settings, self.players, None), job('shoutMessage', w, self.settings, self.players, {'rows': []}),
                     job('shoutMessage', dict(w, playersShort=1, frShort=0, fixtures=[None, None]), self.settings, self.players, self.ahead)]
        self.assertSameCalls(jobs)
        first = js(jobs[0])
        self.assertTrue(first.startswith('*Sat 12 Dec: 1st XV v Brayfield (home), 2nd XV away at Brayfield 2nds*'))

    def test_project_keeps_the_new_texts(self):
        st = dict(support.sample_state(), fixtureListText=self.fixtures_text, aheadText=self.ahead_text)
        made = js(job('makeProject', st))
        self.assertSame(py('makeProject', st), made, 'makeProject')
        self.assertSame(py('makeProject', dict(st, fixtureListText=None, aheadText=0)), js(job('makeProject', dict(st, fixtureListText=None, aheadText=0))), 'makeProject without texts')
        texts = [json.dumps(made), json.dumps(dict(made, fixtureListText=5, aheadText=['x'])), json.dumps({k: v for k, v in made.items() if k not in ('fixtureListText', 'aheadText')})]
        self.assertSameCalls([job('readProject', t) for t in texts])
        self.assertEqual(js(job('readProject', texts[0]))['project']['aheadText'], self.ahead_text)


GENERIC_SQUAD = M.to_csv([['Name', 'Positions', 'Front row trained', 'Rating'],
                          ['Lou Loose', 'Loosehead', 'Yes', '4'], ['Hal Hooker', 'Hooker', 'Yes', '4'], ['Tim Tight', 'Tighthead', 'Yes', '4'],
                          ['Gene Rick', 'Lock', 'Yes', '2'], ['Lenny Lock', 'Lock', '', '4'], ['Larry Lock', 'Lock', '', '4'],
                          ['Fred Flank', 'Flanker', '', '4'], ['Frank Flank', 'Flanker', '', '4'], ['Nate Eight', 'No. 8', '', '4'],
                          ['Sid Scrum', 'Scrum half', '', '4'], ['Fly Half', 'Fly half', '', '4'], ['Cen One', 'Centre', '', '4'], ['Cen Two', 'Centre', '', '4'],
                          ['Wing One', 'Wing', '', '4'], ['Wing Two', 'Wing', '', '4'], ['Full Back', 'Full back', '', '4'],
                          ['Bob Bench', 'Flanker', '', '3'], ['Sam Spare', 'Scrum half', '', '3']])


@unittest.skipUnless(NODE, SKIP)
class SentChangesParity(ParityCase):
    """Loop 3: the cost of moving a player once the team is sent, bench numbers and generic front-row players."""

    @classmethod
    def setUpClass(cls):
        cls.base = support.sample_state()
        cls.sent = js(job('snapshot', js(job('run', cls.base))['selection'], '2026-12-03T21:00'))
        fewer = copy.deepcopy(cls.sent)
        fewer['teams'][0]['bench'][1]['n'] = 16  # two players sent with the same number
        fewer['teams'][0]['bench'][2]['n'] = 30  # and one with a number above the bench
        cls.states = {
            'Ade Ogunleye out': cls.state({'ade-ogunleye': 'out'}),
            'Jonny Akande out': cls.state({'jonny-akande': 'out'}),
            'Ade Ogunleye and Jonny Akande out': cls.state({'ade-ogunleye': 'out', 'jonny-akande': 'out'}, {'jonny-akande': 'work'}),
            'a 1st XV bench player out': cls.state({'callum-strachan': 'out', 'fraser-kilbride': 'out'}),
            'a smaller 1st XV bench': cls.state({}, teams=[{'label': '1st XV', 'bench': 7}, {'label': '2nd XV', 'bench': 3}]),
            'a smaller bench and a withdrawal': cls.state({'fraser-kilbride': 'out'}, teams=[{'label': '1st XV', 'bench': 6}, {'label': '2nd XV', 'bench': 3}]),
            'a bigger 2nd XV bench': cls.state({'sione-vake': 'out'}, teams=[{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 5}]),
            'duplicate and high bench numbers': cls.state({'ollie-brennan': 'out'}, sent=fewer),
            'a 1st XV starter out with no spares': cls.state(dict({'jonny-akande': 'out'}, **{k: 'out' for k in ('finn-galloway', 'gus-hollins', 'lewis-penhaligon', 'joe-barrowman', 'mike-trelawny', 'jake-summers')})),
        }
        names = list(cls.states)
        cls.js = dict(zip(names, js([job('run', cls.states[k]) for k in names])))

    @classmethod
    def state(cls, manual=None, reasons=None, teams=None, sent=None):
        st = copy.deepcopy(cls.base)
        st.update(sent=copy.deepcopy(sent or cls.sent), manual=manual or {}, reasons=reasons or {})
        if teams:
            st['settings']['teams'] = teams
        return st

    def test_runs_after_sending(self):
        for name, st in self.states.items():
            with self.subTest(scenario=name):
                self.assertSame(M.run(copy.deepcopy(st)), self.js[name], name)
        akande = self.js['Jonny Akande out']['selection']
        self.assertEqual([(c['n'], c['out'], c['in']) for c in akande['changes']], [(12, 'jonny-akande', 'cameron-frost'), (22, 'cameron-frost', 'gus-hollins')])
        twelve = [s for s in akande['teams'][0]['starters'] if s['n'] == 12][0]
        self.assertEqual(twelve['parts']['move'], -30)
        self.assertIn('moved since the team was sent', twelve['reason'])
        for name, r in self.js.items():
            for t in r['selection']['teams']:
                starters = len(t['starters'])
                with self.subTest(scenario=name, team=t['label']):
                    self.assertEqual([b['n'] for b in t['bench']], list(range(starters + 1, starters + 1 + len(t['bench']))))

    def test_json_text_identical(self):
        st = self.states['Ade Ogunleye and Jonny Akande out']
        self.assertEqual(M.to_json(M.run(copy.deepcopy(st))), js_text(job('run', st)))

    def test_change_messages(self):
        jobs = []
        for name, st in self.states.items():
            r = self.js[name]
            jobs.append(job('changeMessage', r['selection'], r['squad']['players'], st['fixtures'], st['reasons']))
        self.assertSameCalls(jobs)

    def test_score_parts_with_a_sent_team(self):
        r = self.js['Jonny Akande out']
        players = r['squad']['players']
        p = [x for x in players if x['id'] == 'cameron-frost'][0]
        fmt = js(job('getFormat', 'union15'))
        base = {'fmt': fmt, 'settings': M.default_settings(), 'deficits': {}, 'teamOf': {'cameron-frost': 0}, 'teamIndex': 0, 'avail': r['availability']['avail'], 'offers': {}}
        jobs = []
        for sticky in (None, {}, {'cameron-frost': {'team': 0, 'slot': 'bench'}}, {'cameron-frost': {'team': 0, 'slot': 'pos:12'}},
                       {'cameron-frost': {'team': 1, 'slot': 'pos:12'}}, {'cameron-frost': {'team': 1, 'slot': 'bench'}}):
            for team_index in (0, 1):
                for for_start in (True, False):
                    ctx = dict(base, sticky=sticky, teamIndex=team_index, forStart=for_start)
                    jobs += [job('scoreParts', p, 12, ctx), job('scoreParts', p, 13, ctx)]
        self.assertSameCalls(jobs)

    def test_generic_front_row_player(self):
        settings = dict(M.default_settings(), teams=[{'label': '1st XV', 'bench': 3}])
        everyone = {}
        squad = js(job('readSquad', GENERIC_SQUAD))
        for p in squad['players']:
            everyone[p['id']] = 'in'
        not_trained = GENERIC_SQUAD.replace('Gene Rick,Lock,Yes', 'Gene Rick,Lock,No')
        states = [{'squadText': text, 'settings': s, 'sources': [], 'manual': dict(everyone, **extra), 'fixtures': [], 'history': []}
                  for text in (GENERIC_SQUAD, not_trained)
                  for s in (settings, dict(settings, teams=[{'label': '1st XV', 'bench': 5}]), dict(settings, teams=[{'label': '1st XV', 'bench': 8}]))
                  for extra in ({}, {'bob-bench': 'out'})]
        results = js([job('run', st) for st in states])
        for st, r in zip(states, results):
            with self.subTest(bench=st['settings']['teams'][0]['bench'], squad=st['squadText'] == GENERIC_SQUAD, out=st['manual'].get('bob-bench')):
                self.assertSame(M.run(copy.deepcopy(st)), r, 'run')
        first = results[0]['selection']['teams'][0]
        self.assertIn('gene-rick', [b['id'] for b in first['bench']])
        self.assertNotIn('Front-row replacements', [c['title'] for c in first['checks'] if c['level'] == 'red'])
        self.assertIn('marked front-row trained but lists no front-row position', ' '.join(x['text'] for x in squad['problems']))
        gene = [p for p in squad['players'] if p['id'] == 'gene-rick'][0]
        fmt_jobs = [job('fitAt', gene, n, js(job('getFormat', f))) for n in (1, 2, 3, 4, 6) for f in ('union15', 'sevens')]
        self.assertSameCalls(fmt_jobs + [job('readSquad', GENERIC_SQUAD, {'format': 'sevens'}), job('readSquad', not_trained)])


TRAINING_TEXTS = {
    'wide, no years': M.to_csv([['Name', 'Tue 22 Dec', 'Tue 29 Dec', 'Sat 2 Jan', 'Tue 5 Jan'],
                                ['Tom Hadley', 'Y', '\u2713', '', 'x'], ['Kofi Mensah', 'N', 'absent', 'maybe', '\u274c'],
                                ['Hads', 'yes', '', 'P', '1'], ['Stuart Gillies', 'Y', 'Y', 'Y', 'Y'], ['', 'Y', '', '', ''],
                                ["'=Rhys Pengelly", 'Present', 'inj', '\u2705', 'late']]),
    'long': M.to_csv([['Date', 'Name', 'Present'], ['01/12/2026', 'Tom Hadley', 'Y'], ['Tue 1 Dec', 'Kofi Mensah', ''], ['3 Dec', 'Tom Hadley', 'no'],
                      ['soon', 'Rhys Pengelly', 'Y'], ['03/12/2026', '', 'Y'], ['3 Dec', 'Stuart Gillies', 'Y'], ['3 Dec', 'Stuart Gillies', 'Y'],
                      ['29 Dec', 'Callum Strachan', 'maybe'], ['', '', '']]),
    'long, other headers': M.to_csv([['Session date', 'First name', 'Surname', 'Attended'], ['2026-12-01', 'Tom', 'Hadley', 'TRUE'],
                                     ['2026-12-03', 'Kofi', 'Mensah', 'FALSE'], ['2026-12-03', 'Tom', '', 'yes']]),
    'first and last names, wide': M.to_csv([['First name', 'Surname', 'Tue 1 Dec', 'Thu 3 Dec', 'Tue 1 Dec'], ['Tom', 'Hadley', 'Y', 'Y', ''], ['Kofi', '', 'n', 'y', 'y']]),
    'title line above': 'Training register, December\r\n' + M.to_csv([['Player', '1/12', '3/12', 'Notes'], ['Tom Hadley', 'Y', 'Y', 'good'], ['Kofi Mensah', '', 'Y', '']]),
    'no name column': M.to_csv([['Email', 'Tue 1 Dec'], ['x@example.com', 'Y']]),
    'no date column': M.to_csv([['Name', 'Team', 'Notes'], ['Tom Hadley', '1st XV', '']]),
    'nothing': '',
}
TRAINING_OPTIONS = [None, {'today': '2026-12-05'}, {'today': '2027-01-09'}, {'year': 2025}, {'today': '2026-11-30', 'year': 2030}, {'today': 'soon'}]
NEAR_TEXTS = ['Tue 29 Dec', 'Sat 2 Jan', '31 Dec', '1 Jan', '15 Dec', '15 Nov', '28 Feb', '29 Feb', '12/12/2026', '2027-01-09', '1/12', 'soon', '', 'Sat 12 Dec [x]']
NEAR_TODAYS = ['2027-01-03', '2026-12-28', '2026-11-30', '2027-02-20', '2026-06-15', '', None, 'soon', '2028-01-10']


@unittest.skipUnless(NODE, SKIP)
class TrainingParity(ParityCase):
    """Loop 4: training registers, training in selection, dates without a year, newest form answers and shout-outs."""

    @classmethod
    def setUpClass(cls):
        cls.base = support.sample_state(training=True)
        cls.register = support.read_sample('training-register.csv')
        cls.players = js(job('readSquad', cls.base['squadText']))['players']

    def policy_state(self, policy, **changes):
        st = copy.deepcopy(self.base)
        st['settings']['training'] = policy
        st.update(changes)
        return st

    def test_sample_under_each_policy(self):
        states = {p: self.policy_state(p) for p in ('ignore', 'prefer', 'require')}
        states['require, no fixture date'] = self.policy_state('require', fixtures=[{'opponent': 'X'}])
        states['prefer, fixture a month on'] = self.policy_state('prefer', fixtures=[dict(self.base['fixtures'][0], date='2027-01-09')] + self.base['fixtures'][1:])
        states['prefer, with match fixes'] = self.policy_state('prefer', matchFixes={'stuart gillies': 'ade-ogunleye', 'dev raman': '__ignore'})
        names = list(states)
        results = dict(zip(names, js([job('run', states[k]) for k in names])))
        for name in names:
            with self.subTest(policy=name):
                self.assertSame(M.run(copy.deepcopy(states[name])), results[name], name)
        self.assertEqual(M.to_json(M.run(copy.deepcopy(states['require']))), js_text(job('run', states['require'])))
        req = results['require']['selection']['teams'][1]
        self.assertIn('Picked without training', [c['title'] for c in req['checks']])
        reasons = ' '.join(s.get('reason', '') for t in results['prefer']['selection']['teams'] for s in t['starters'] + t['bench'])
        self.assertIn('trained this week', reasons)
        self.assertIn('did not train this week', reasons)
        self.assertEqual(results['ignore']['training']['week'], ['2026-12-01', '2026-12-03'])

    def test_repair_after_sending_with_training(self):
        sent = js(job('snapshot', js(job('run', self.policy_state('prefer')))['selection']))
        st = self.policy_state('require', sent=sent, manual={'jonny-akande': 'out'}, reasons={})
        self.assertSame(M.run(copy.deepcopy(st)), js(job('run', st)), 'run after sending')

    def test_registers(self):
        texts = dict(TRAINING_TEXTS, sample=self.register, template=support.read_sample('templates/training-template.csv'))
        self.assertSameCalls([job('readTraining', text, opts) for text in texts.values() for opts in TRAINING_OPTIONS])
        wide = js(job('readTraining', TRAINING_TEXTS['wide, no years'], {'today': '2027-01-09'}))
        self.assertEqual(wide['sessions'], ['2026-12-22', '2026-12-29', '2027-01-02', '2027-01-05'])
        self.assertEqual(js(job('readTraining', TRAINING_TEXTS['long'], {'today': '2026-12-05'}))['layout'], 'long')

    def test_training_stats(self):
        jobs = []
        for text in (self.register, TRAINING_TEXTS['wide, no years'], TRAINING_TEXTS['long'], TRAINING_TEXTS['nothing']):
            for today in ('2026-12-05', '2027-01-09'):
                reg = js(job('readTraining', text, {'today': today}))
                for date in (today, '', None, '2026-12-02', '2027-03-01'):
                    jobs.append(job('trainingStats', self.players, reg, date))
                jobs.append(job('trainingStats', self.players, reg, today, {'matchFixes': {'stuart gillies': 'ade-ogunleye', 'hads': '__ignore'}}))
        self.assertSameCalls(jobs)

    def test_date_near(self):
        jobs = [job('dateNear', text, today, lean) for text in NEAR_TEXTS for today in NEAR_TODAYS for lean in ('past', 'future', 'none', None)]
        self.assertSameCalls(jobs)
        self.assertEqual(js([job('dateNear', 'Tue 29 Dec', '2027-01-03', 'past'), job('dateNear', 'Sat 2 Jan', '2026-12-28', 'future'),
                             job('dateNear', '15 Nov', '2026-11-30', 'future'), job('dateNear', '15 Oct', '2026-11-30', 'future'),
                             job('dateNear', '1 Jan', '2026-06-15', 'none')]),
                         ['2026-12-29', '2027-01-02', '2026-11-15', '2027-10-15', '2026-01-01'])

    def test_fixture_lists_and_forms_with_today(self):
        no_year = M.to_csv([['Date', 'Team', 'Opponent'], ['Sat 17 Oct', '1st XV', 'Ashby Quay'], ['Sat 2 Jan', '1st XV', 'Elmswold'], ['Sat 24 Apr', '2nd XV', 'Larchmont']])
        jobs = [job('readFixtureList', no_year, opts) for opts in (None, {'today': '2026-11-30'}, {'today': '2027-03-01'}, {'today': '2026-11-30', 'year': 2020})]
        jobs += [job('readFixtureList', support.read_sample('fixtures.csv'), {'today': '2026-11-30'})]
        jobs += [job('readAhead', text, opts) for text in AHEAD_TEXTS.values() for opts in ({'today': '2026-11-30'}, {'today': '2027-01-05'}, {'today': '2026-12-20', 'year': 2024})]
        self.assertSameCalls(jobs)
        crossing = js(job('readAhead', AHEAD_TEXTS['into the new year'], {'today': '2027-01-05'}))
        self.assertEqual([w['date'] for w in crossing['weeks']], ['2026-12-19', '2026-12-26', '2027-01-02', '2027-01-09'])

    def test_newest_answer_by_timestamp(self):
        form = M.to_csv([['Timestamp', 'Name', '[12 Dec]', '[19 Dec]'],
                         ['02/12/2026 09:00:00', 'Tom Hadley', 'No', 'No'], ['01/12/2026 20:15:00', 'Tom Hadley', 'Yes', 'Yes'],
                         ['01/12/2026', 'Kofi Mensah', 'Yes', 'Yes'], ['01/12/2026 8.05pm', 'Kofi Mensah', 'No', 'Maybe'],
                         ['', 'Rhys Pengelly', 'Yes', 'No'], ['30/11/2026 10:00', 'Rhys Pengelly', 'No', 'No'],
                         ['03/12/2026 10:00', 'Sam Okoro', 'No', 'No'], ['', 'Sam Okoro', 'Yes', 'Yes'],
                         ['01.12.2026 08:00', 'Callum Strachan', 'Yes', 'Yes'], ['01.12.2026 07:30', 'Callum Strachan', 'No', 'No'],
                         ['05/12/2026 10:00', 'Sione Vake', 'No', 'No'], ['05/12/2026 10:00', 'Sione Vake', 'Yes', 'No']])
        self.assertSameCalls([job('readAhead', form, opts) for opts in ({'today': '2026-11-30'}, {}, {'year': 2026})])
        rows = {r['name']: r for r in js(job('readAhead', form, {'today': '2026-11-30'}))['rows']}
        self.assertEqual(rows['Tom Hadley']['statuses'], ['out', 'out'])  # the later timestamp, though the earlier row
        self.assertEqual(rows['Tom Hadley']['when'], '2026-12-02T09:00')

    def test_injury_override_and_shout_outs(self):
        injured = copy.deepcopy(self.players)
        for p in injured:
            if p['id'] in ('tom-hadley', 'kofi-mensah', 'rhys-pengelly', 'callum-strachan'):
                p.update(injured=True, injuredUntil='')
            if p['id'] == 'sione-vake':
                p.update(injured=True, injuredUntil='2026-12-15')
        ahead = {'weeks': [{'header': 'a', 'date': '2026-12-12'}, {'header': 'b', 'date': '2026-12-19'}],
                 'rows': [{'name': 'Tom Hadley', 'statuses': ['in', 'maybe']}, {'name': 'Kofi Mensah', 'statuses': ['none', 'in']},
                          {'name': 'Rhys Pengelly', 'statuses': ['out', 'unclear']}, {'name': 'Sione Vake', 'statuses': ['in', 'in']},
                          {'name': 'Big C', 'statuses': ['in', 'none']}]}
        fixes = {'big c': 'callum-strachan'}
        settings = M.default_settings()
        jobs = [job('aheadWeeks', injured, ahead, settings, {'matchFixes': fixes}), job('aheadWeeks', injured, ahead, settings)]
        self.assertSameCalls(jobs)
        results = js(jobs)
        five = injured[:5]
        football = dict(settings, format='football11', teams=[{'label': 'Firsts', 'bench': 5}])
        form = js(job('readAhead', support.read_sample('availability-ahead.csv'), {'today': '2026-11-30'}))
        kickers = js(job('readSquad', self.base['squadText'], {'format': 'football11'}))['players']
        fb = js(job('aheadWeeks', kickers, form, football))
        shouts = []
        for res in results:
            for w in res['weeks']:
                shouts += [job('shoutMessage', w, settings, five, ahead, fixes), job('shoutMessage', w, settings, five, ahead),
                           job('shoutMessage', w, settings, five, ahead, None), job('shoutMessage', w, settings, five, dict(ahead, weeks=None), fixes),
                           job('shoutMessage', w, settings, five, None, fixes), job('shoutMessage', dict(w, date='2027-05-01'), settings, five, ahead, fixes)]
        for w in fb['weeks']:
            shouts += [job('shoutMessage', w, football, kickers, form), job('shoutMessage', dict(w, teams=None), football, five, form)]
        self.assertSameCalls(shouts)
        self.assertIn('We are short (Firsts: no specialist goalkeeper). Can anyone help?', js(shouts[-2]))

    def test_project_keeps_the_register(self):
        st = dict(self.base, aheadText='a', fixtureListText='f')
        made = js(job('makeProject', st))
        self.assertSame(py('makeProject', st), made, 'makeProject')
        self.assertEqual(list(made)[-4:], ['fixtureListText', 'trainingText', 'aheadText', 'history'])
        texts = [json.dumps(made), json.dumps(dict(made, trainingText=7)), json.dumps({k: v for k, v in made.items() if k != 'trainingText'})]
        self.assertSameCalls([job('readProject', t) for t in texts] + [job('defaultSettings')])


STAMPS = ['03/12/2026 17:55:10', '2026-12-03 17:55', '12/3/2026 5:55 PM', '03.12.2026 08:00', '3/12/2026 5.55pm', '12/13/2026 9:00 a.m.', '', 'soon',
          '03/12/2026', '2026-12-03T17:55:00Z', '03/12/26 7:05:09 PM', '13/12/2026 23:59', ' 03-12-2026 00:00 ', '12/3/2026 12:30 AM', '12/3/2026 12:30 PM',
          '3 Dec 2026 10:00', '03/12/2026 25:61', '1.2.2027 7.30 p. m.', '\u200e03/12/2026, 17:55']
STAMP_COLUMNS = [[], ['03/12/2026 10:00', '13/12/2026 10:00'], ['12/3/2026 5:55 PM', '12/13/2026 9:00 AM'], ['2026-12-03 17:55', '2026-12-13 17:55'],
                 ['', None, '5/6/2026'], ['soon', '03.12.2026', '03.13.2026'], ['123/12/2026', '1/12/2026']]


@unittest.skipUnless(NODE, SKIP)
class AuditParity(ParityCase):
    """Loops 5 and 6: stale name fixes, timestamps, the long register, the assignment search, next best and spare reasons."""

    @classmethod
    def setUpClass(cls):
        cls.base = support.sample_state(training=True)
        cls.players = js(job('readSquad', cls.base['squadText']))['players']

    def test_stale_name_fixes(self):
        fixes = {'big t': 'tom-hadley', 'ghost player': 'left-the-club', 'nobody known': '__ignore', 'kofi m': 'kofi-mensah', 'old boy': 5, 'hads': None}
        jobs = [job('matchName', name, self.players, fixes) for name in ('Big T', 'Ghost Player', 'Nobody Known', 'Kofi M', 'Old Boy', 'Hads', 'Tom')]
        reg = js(job('readTraining', 'Name,Tue 1 Dec\nGhost Player,Y\nBig T,Y\n', {'today': '2026-12-05'}))
        jobs += [job('trainingStats', self.players, reg, '2026-12-05', {'matchFixes': fixes})]
        replies = M.to_csv([['Name', 'Response'], ['Ghost Player', 'Yes'], ['Big T', 'No']])
        sources = js([job('readReplies', replies, {'filename': 'r.csv'})])
        jobs += [job('buildAvailability', self.players, sources, {'matchFixes': fixes})]
        self.assertSameCalls(jobs)
        self.assertEqual(js(jobs[1])['id'], '')
        st = dict(copy.deepcopy(self.base), matchFixes=fixes)
        self.assertSame(M.run(copy.deepcopy(st)), js(job('run', st)), 'run with stale fixes')

    def test_timestamps(self):
        jobs = [job('parseStamp', t, order) for t in STAMPS for order in ('dmy', 'mdy', None)]
        jobs += [job('stampOrder', col) for col in STAMP_COLUMNS]
        us = M.to_csv([['Timestamp', 'Name', 'Response'], ['12/3/2026 5:55 PM', 'Tom Hadley', 'Yes'], ['12/3/2026 9:00 AM', 'Tom Hadley', 'No'],
                       ['12/13/2026 10:00 AM', 'Kofi Mensah', 'Yes']])
        dotted = M.to_csv([['Timestamp', 'Name', 'Response'], ['01.12.2026 08:00', 'Tom Hadley', 'Yes'], ['01.12.2026 07:30', 'Tom Hadley', 'No']])
        ahead = M.to_csv([['Timestamp', 'Name', '[12 Dec]'], ['12/1/2026 8:00 PM', 'Tom Hadley', 'Yes'], ['12/1/2026 9:00 AM', 'Tom Hadley', 'No'],
                          ['12/13/2026 9:00 AM', 'Kofi Mensah', 'No'], ['01.12.2026 08:00', 'Rhys Pengelly', 'Yes'], ['01.12.2026 07:30', 'Rhys Pengelly', 'No']])
        jobs += [job('readReplyTable', text) for text in (us, dotted)] + [job('readReplies', us, {'filename': 'us.csv'})]
        jobs += [job('readAhead', ahead, {'today': '2026-11-30'}), job('readAhead', ahead)]
        self.assertSameCalls(jobs)
        self.assertEqual(js([job('parseStamp', '12/3/2026 5:55 PM', 'mdy'), job('parseStamp', '03.12.2026 08:00', 'dmy')]),
                         ['2026-12-03T17:55', '2026-12-03T08:00'])
        rows = {r['name']: r['statuses'] for r in js(job('readAhead', ahead, {'today': '2026-11-30'}))['rows']}
        self.assertEqual((rows['Tom Hadley'], rows['Rhys Pengelly']), (['in'], ['in']))  # the evening answer and the 08:00 answer win

    def test_long_register_marks(self):
        text = M.to_csv([['Date', 'Name', 'Present'], ['01/12/2026', 'Tom Hadley', ''], ['01/12/2026', 'Kofi Mensah', 'maybe'], ['01/12/2026', 'Rhys Pengelly', 'N'],
                         ['03/12/2026', 'Tom Hadley', '\u2713'], ['03/12/2026', 'Kofi Mensah', 'late']])
        self.assertSameCalls([job('readTraining', text, opts) for opts in (None, {'today': '2026-12-05'})])
        self.assertEqual(len(js(job('readTraining', text))['problems']), 2)

    def test_assignment_search(self):
        rnd = random.Random(3)
        grids = [[], [[5]], [[1, 2], [2, 1]], [[1], [2], [3]], [[4, 1], [2, 3], [1, 1]], [[0, 0], [0, 0], [0, 0], [0, 0]], [[7, 3, 9]], [[1, 1, 1], [1, 1, 1]]]
        grids += [[[rnd.randint(0, 9) for _ in range(rnd.randint(1, 4))] for _ in range(rnd.randint(1, 6))] for _ in range(40)]
        grids = [g for g in grids if not g or len({len(r) for r in g}) == 1]
        self.assertSameCalls([job('hungarian', g) for g in grids])
        self.assertEqual(js(job('hungarian', [[1], [2], [3]])), [0, -1, -1])

    def test_next_best_and_spare_reasons(self):
        states = {p: dict(copy.deepcopy(self.base), settings=dict(M.default_settings(), training=p)) for p in ('ignore', 'prefer', 'require')}
        names = list(states)
        results = dict(zip(names, js([job('run', states[k]) for k in names])))
        for name in names:
            with self.subTest(policy=name):
                self.assertSame(M.run(copy.deepcopy(states[name])), results[name], name)
        sel = results['ignore']['selection']
        placed = {}
        for t in sel['teams']:
            for b in t['bench']:
                placed[b['id']] = t['index']
        fr = {p['id'] for p in self.players if p['fr']}
        for t in sel['teams']:
            for s in t['starters']:
                if s.get('nextBest') and not s['pos'].get('fr'):
                    self.assertFalse(s['nextBest']['id'] in placed and s['nextBest']['id'] in fr, s['reason'])
        reasons = [s['reason'] for t in sel['teams'] for s in t['starters'] if s.get('nextBest')]
        self.assertTrue(all(r.endswith(')') and ('; next best ' in r) for r in reasons))
        self.assertTrue(any(' (level on ' in r for r in reasons) or any(' to ' in r for r in reasons))
        spare = ' '.join(results['prefer']['selection']['spareReasons'].values())
        self.assertIn('did not train this week', spare)
        self.assertNotIn('did not train this week', ' '.join(sel['spareReasons'].values()))

    def test_match_cache(self):
        replies = M.to_csv([['Name', 'Response'], ['Tom Hadley', 'Yes'], ['Hads', 'No'], ['Kofi Mensah', 'Maybe']])
        sources = js([job('readReplies', replies, {'filename': 'r.csv'})])
        stale = {'Tom Hadley': {'id': 'kofi-mensah', 'method': 'cached', 'candidates': []}}
        self.assertSameCalls([job('buildAvailability', self.players, sources, {'cache': {}}), job('buildAvailability', self.players, sources, {'cache': stale}),
                              job('buildAvailability', self.players, sources, {'cache': None})])
        st = dict(copy.deepcopy(self.base), matchCache={})
        self.assertSame(M.run(copy.deepcopy(st)), js(job('run', self.base)), 'run with an empty cache')
        cache = {}
        M.build_availability(self.players, sources, {'cache': cache})
        self.assertEqual(sorted(cache), ['Hads', 'Kofi Mensah', 'Tom Hadley'])


STRANGER = os.path.join(ROOT, 'tests', 'data', 'harrowgate')  # an outside auditor's squad list and chat
LOOP7_TEXTS = ['In. What time are we meeting?', 'Yes. What time?', 'no. why?', 'Out - where are we playing?', 'what time is KO?',
               "Won't get there till 2ish", "won't be there until 3pm but in", "cant get there before 2", "can't do 80", "not right for 80, happy on the bench",
               'not fit for the full 80', 'can only do the 2nds', '2nds only', 'just the 1sts', "can't do 2nds, only 1sts", 'happy to sit on the bench',
               'bench is fine', 'only bench', "can't sit on the bench", 'Out, stag do in Bristol \U0001F37B', 'stag do in Bristol', 'Count me in', 'in for that one',
               'In', 'in \U0001F44D', 'still in', 'me in', 'in mate', 'in but late', 'in though', 'in again', 'back in the country Friday, in',
               'calf strain sorry', "groin's gone, out", 'ribs still sore, out', 'thumb broken', 'tweaked my achilles, maybe', 'quad strain',
               'Happy to play 2nds', 'available for the 2nds', 'can do 1sts', 'happy is in', 'only just made it back, in', 'late til 3', 'in, here til 5',
               'bench please', 'late but in', 'back from injury, in', 'fit and in', 'count me out', 'out of town but in', 'in town till late, out']


@unittest.skipUnless(NODE, SKIP)
class LoopSevenParity(ParityCase):
    """Loop 7: squad headers, replies, hour-only timestamps, benches for later teams, maybes sent, manual conditions."""

    @classmethod
    def setUpClass(cls):
        cls.base = support.sample_state()
        cls.players = js(job('readSquad', cls.base['squadText']))['players']

    def test_squad_headers(self):
        texts = [M.to_csv([['Player name', 'Plays', 'Scrum trained?', 'Normally plays for', 'C / VC'], ['Tom Hadley', 'Hooker', 'Y', '1s', 'C']]),
                 M.to_csv([['Name', 'Best position', 'Can scrum', 'Usual side', 'C or VC'], ['Tom Hadley', 'Loose head', 'yes', '2nd XV', 'VC']]),
                 M.to_csv([['Name', 'Position(s)', 'FR qualified', 'Plays for'], ['Tom Hadley', 'Prop', 'N', '1sts']])]
        if os.path.exists(STRANGER):
            with open(os.path.join(STRANGER, 'harrowgate-squad.csv'), encoding='utf-8', newline='') as f:
                texts.append(f.read())
        self.assertSameCalls([job('readSquad', t) for t in texts])

    def test_replies(self):
        jobs = [job('classifyText', t, o) for t in LOOP7_TEXTS for o in (None, {'format': 'union15'}, {'proxy': False})]
        self.assertSameCalls(jobs)
        got = dict(zip(LOOP7_TEXTS, [r['status'] for r in js([job('classifyText', t) for t in LOOP7_TEXTS])]))
        self.assertEqual((got['In. What time are we meeting?'], got['stag do in Bristol'], got['can only do the 2nds'], got['happy to sit on the bench']),
                         ('in', 'out', 'in', 'in'))  # a stag do is a reason to be out, and its "in" is not a yes

    def test_hour_only_stamps(self):
        stamps = ['03/12/2026 9am', '12/3/2026 9 PM', '03/12/2026 9.a.m.', '03/12/2026 9 p.m', '03/12/2026 21', '03/12/2026 9 am 10:15', '3am/12/2026']
        self.assertSameCalls([job('parseStamp', s, o) for s in stamps for o in ('dmy', 'mdy')])

    def test_benches_for_later_teams(self):
        three = dict(M.default_settings(), teams=[{'label': '1st XV', 'bench': 8}, {'label': '2nd XV', 'bench': 8}, {'label': '3rd XV', 'bench': 5}])
        states = {'three teams': dict(copy.deepcopy(self.base), settings=three),
                  'three teams, fieldAll off': dict(copy.deepcopy(self.base), settings=dict(three, fieldAll=False)),
                  'few players': dict(copy.deepcopy(self.base), manual={p['id']: 'out' for p in self.players[20:42]}),
                  'no front row': dict(copy.deepcopy(self.base), manual={p['id']: 'out' for p in self.players if p['fr']})}
        if os.path.exists(STRANGER):
            with open(os.path.join(STRANGER, 'harrowgate-squad.csv'), encoding='utf-8', newline='') as f:
                squad = f.read()
            with open(os.path.join(STRANGER, 'WhatsApp Chat with Harrowgate Vale Seniors.txt'), encoding='utf-8', newline='') as f:
                chat = f.read()
            states['Harrowgate Vale'] = {'club': 'Harrowgate Vale RFC', 'settings': M.default_settings(), 'squadText': squad,
                                         'sources': [{'label': 'WhatsApp chat', 'kind': 'whatsapp', 'filename': 'chat.txt', 'text': chat}],
                                         'fixtures': [{'date': '2026-12-05'}, {'date': '2026-12-05'}], 'manual': {}, 'matchFixes': {}, 'locks': {}, 'history': []}
        names = list(states)
        results = dict(zip(names, js([job('run', states[k]) for k in names])))
        for name in names:
            with self.subTest(scenario=name):
                self.assertSame(M.run(copy.deepcopy(states[name])), results[name], name)
        self.assertIn('bench-for-starters', [d['kind'] for d in results['few players']['selection']['decisions']])
        self.assertSameCalls([job('planBenches', js(job('getFormat', 'union15')), M.default_settings(), n) for n in (0, 1, 2, 3, 5)])
        if 'Harrowgate Vale' in results:
            teams = results['Harrowgate Vale']['selection']['teams']
            by = {p['id']: p['name'] for p in results['Harrowgate Vale']['squad']['players']}
            self.assertEqual([len([s for s in t['starters'] if s['id']]) for t in teams], [15, 15])
            self.assertEqual([len(t['bench']) for t in teams], [1, 0])  # the 1st XV names 16: a bench-only player on its bench
            self.assertIn('Jordan Pike', [by.get(s['id']) for t in teams for s in t['starters']])

    def test_sent_maybes_and_manual_conditions(self):
        sent = js(job('snapshot', js(job('run', self.base))['selection']))
        conds = {'tom-hadley': {'bench': True}, 'josh-ellery': {'team': 1}, 'sam-okoro': {'late': '14:00'}, 'finn-galloway': {'late': None, 'lift': True},
                 'gus-hollins': {'bench': False}, 'max-delaney': {'notTeam': 0}}
        states = {'maybe after sending': dict(copy.deepcopy(self.base), sent=sent, manual={'jonny-akande': 'maybe', 'seb-lowther': 'maybe'}, reasons={}),
                  'maybe after sending, never': dict(copy.deepcopy(self.base), sent=sent, manual={'jonny-akande': 'maybe'}, reasons={},
                                                     settings=dict(M.default_settings(), maybes='never')),
                  'manual conditions': dict(copy.deepcopy(self.base), manualConds=conds),
                  'manual conditions after sending': dict(copy.deepcopy(self.base), manualConds=conds, sent=sent, reasons={})}
        names = list(states)
        results = dict(zip(names, js([job('run', states[k]) for k in names])))
        for name in names:
            with self.subTest(scenario=name):
                self.assertSame(M.run(copy.deepcopy(states[name])), results[name], name)
        av = results['manual conditions']['availability']['avail']
        self.assertEqual((av['tom-hadley']['conds'].get('bench'), av['finn-galloway']['conds'].get('late'), av['finn-galloway']['conds'].get('lift')), (True, None, True))
        made = js(job('makeProject', states['manual conditions']))
        self.assertSame(py('makeProject', states['manual conditions']), made, 'makeProject')
        self.assertSameCalls([job('readProject', json.dumps(made)), job('readProject', json.dumps(dict(made, manualConds=None)))])


@unittest.skipUnless(NODE, SKIP)
class LoopSevenBParity(ParityCase):
    """Loop 7b: a narrower negation, "the 2s", front-row players sent as maybes, bench-only players and the bounded name search."""

    @classmethod
    def setUpClass(cls):
        cls.base = support.sample_state()
        cls.players = js(job('readSquad', cls.base['squadText']))['players']

    def test_harrowgate_replies(self):
        texts = ['Can only do the 2nds this week, not played for a month', 'in for the 2s', 'in for the 1s', 'only the 3s', "can only do the 2nds, can't do 1sts",
                 'not around but can do the 2nds', 'just the 2nds, not this week', 'happy on the bench, not fit for 80', 'not made it to training, in for 2nds']
        jobs = [job('classifyText', t, o) for t in texts for o in (None, {'format': 'union15'})]
        self.assertSameCalls(jobs)
        first, second = js(jobs[0]), js(jobs[2])
        self.assertEqual((first['status'], first['conds'].get('team'), first['conds'].get('teamSoft')), ('in', 1, None))
        self.assertEqual((second['status'], second['conds'].get('team'), second['conds'].get('teamSoft')), ('in', 1, None))

    def test_sent_maybe_front_row_player(self):
        sent = js(job('snapshot', js(job('run', self.base))['selection']))
        states = {'sent prop now a maybe': dict(copy.deepcopy(self.base), sent=sent, manual={'tom-hadley': 'maybe'}, reasons={}),
                  'two sent props now maybes': dict(copy.deepcopy(self.base), sent=sent, manual={'tom-hadley': 'maybe', 'george-tranter': 'maybe'}, reasons={}),
                  'sent props maybes, never': dict(copy.deepcopy(self.base), sent=sent, manual={'tom-hadley': 'maybe', 'george-tranter': 'maybe'}, reasons={},
                                                   settings=dict(M.default_settings(), maybes='never'))}
        names = list(states)
        results = dict(zip(names, js([job('run', states[k]) for k in names])))
        for name in names:
            with self.subTest(scenario=name):
                self.assertSame(M.run(copy.deepcopy(states[name])), results[name], name)

    def test_bench_only_players_and_room(self):
        out = {p['id']: 'out' for p in self.players[20:42]}
        conds = {'gus-hollins': {'bench': True}, 'finn-galloway': {'bench': True}, 'lewis-penhaligon': {'bench': True}}
        states = {'few players, bench only': dict(copy.deepcopy(self.base), manual=out, manualConds=conds),
                  'few players, bench only, fieldAll off': dict(copy.deepcopy(self.base), manual=out, manualConds=conds,
                                                                settings=dict(M.default_settings(), fieldAll=False))}
        names = list(states)
        results = dict(zip(names, js([job('run', states[k]) for k in names])))
        for name in names:
            with self.subTest(scenario=name):
                self.assertSame(M.run(copy.deepcopy(states[name])), results[name], name)

    def test_close_spellings(self):
        names = ['Tom Hadlee', 'Tom Hadly', 'Tmo Hadley', 'Kofi Mensha', 'Kofy Mensah', 'Rhys Pengely', 'Callum Strachen', 'Sione Vakee', 'Hadely', 'Mensha', 'Seb Lowthr',
                 'Jonny Akandee', 'Ade Ogunlye', 'Stuart Gilies', 'Tom Hadleyyy', 'Xx Yy', 'Okonjo', 'Matt Okonjoo', 'Isaac Mwalle', 'Liam Corigan']
        self.assertSameCalls([job('matchName', n, self.players) for n in names] + [job('editDistance', a, b) for a in ('hadley', 'mensah', 'ab') for b in ('hadlee', 'ba', '', 'hadely')])
