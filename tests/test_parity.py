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
    """Calendar lines that go through icsFold. The JavaScript writes UID and the alarm's DESCRIPTION
    without folding (see the hand-over notes), so those two are left out of the 75-octet check."""
    lines = ics.split('\r\n')
    return [l for i, l in enumerate(lines) if not l.startswith('UID:') and not (i and lines[i - 1] == 'ACTION:DISPLAY')]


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


MESSY = sorted(glob.glob(os.path.join(ROOT, 'samples', 'messy', '*'))) + sorted(glob.glob(os.path.join(ROOT, 'samples', 'templates', '*')))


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
