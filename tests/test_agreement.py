"""The Python port must behave exactly like the browser model.

Each test builds a job (a list of operations), runs it through
tests/node_model_runner.js with Node against app/src/model.js, runs the same
job through the Python port, and compares the results as parsed JSON. Floats
may differ by 1e-9 relative (V8 and CPython use different maths libraries);
everything else, including the text exports, must match exactly.

Set HACEK_MODEL_FILE to check another file holding the same MODEL block
(for example app/index.html). Skipped when `node` is not on PATH.
"""
import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import unittest
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'companion'))

from hacek import model as M  # noqa: E402

NODE = shutil.which('node')
RUNNER = ROOT / 'tests' / 'node_model_runner.js'
MODEL_FILE = Path(os.environ.get('HACEK_MODEL_FILE') or ROOT / 'app' / 'src' / 'model.js')
FIXTURE = ROOT / 'tests' / 'fixtures' / 'fsrs-reference.json'
TODAY = '2026-12-11'
SAMPLE_FILES = ['quizlet-czech-lessons.txt', 'pleco-hsk1.txt', 'google-translate-saved.csv', 'slovicka-excel.csv',
                'notebook-paste.txt', 'anki-notes-export.txt', 'messy-vocab-tracker.csv']
REL_TOL = 1e-9


# ---------------------------------------------------------------- running a job on both sides

def b64(data):
    return {'$bytes': base64.b64encode(bytes(data)).decode('ascii')}


def snake(name):
    return re.sub(r'(?<!^)([A-Z])', r'_\1', name).lower()


def _decode(v, saved):
    if isinstance(v, list):
        return [_decode(x, saved) for x in v]
    if isinstance(v, dict):
        if '$bytes' in v:
            return base64.b64decode(v['$bytes'])
        if '$undefined' in v:
            return M.UNDEF
        if '$var' in v:
            x = saved[v['$var']]
            for k in v.get('path', []):
                x = x[k]
            return x
        return {k: _decode(x, saved) for k, x in v.items()}
    return v


def _encode(v):
    if isinstance(v, (bytes, bytearray)):
        return b64(v)
    if isinstance(v, (set, frozenset)):
        return {'$set': [_encode(x) for x in v]}
    if isinstance(v, (list, tuple)):
        return [None if x is M.UNDEF else _encode(x) for x in v]
    if isinstance(v, dict):
        return {(k if isinstance(k, str) else M.js_str(k)): _encode(x) for k, x in v.items() if x is not M.UNDEF}
    if isinstance(v, float) and (v != v or v in (math.inf, -math.inf)):
        return None
    return v


def _guarded(fn):
    try:
        return fn()
    except Exception as e:  # the JavaScript side reports any throw the same way
        return {'$error': str(e)}


def run_python(ops):
    saved = {}
    results = []
    for op in ops:
        kind = op['op']
        if kind == 'call':
            def call(op=op):
                value = getattr(M, snake(op['fn']))(*_decode(op.get('args', []), saved))
                if op.get('save'):
                    saved[op['save']] = value
                return None if op.get('quiet') else _encode(value)
            results.append(_guarded(call))
        elif kind == 'map':
            fn = getattr(M, snake(op['fn']))
            results.append([_guarded(lambda args=args: _encode(fn(*_decode(args, saved)))) for args in op['argsList']])
        elif kind == 'set':
            saved[op['name']] = _decode(op['value'], saved)
            results.append(None)
        elif kind == 'assign':
            def assign(op=op):
                x = saved[op['name']]
                for k in op['path'][:-1]:
                    x = x[k]
                x[op['path'][-1]] = _decode(op['value'], saved)
            results.append(_guarded(assign))
        elif kind == 'get':
            results.append(_guarded(lambda op=op: _encode(_decode({'$var': op['name'], 'path': op.get('path', [])}, saved))))
        elif kind == 'drill':
            results.append(_guarded(lambda op=op: _encode(drill(saved[op['project']], op['start'], op['days'], op.get('skip')))))
        else:
            results.append({'$error': 'Unknown op ' + kind})
    return json.loads(json.dumps(results, ensure_ascii=False))


def run_node(ops):
    proc = subprocess.run([NODE, str(RUNNER), str(MODEL_FILE)], input=json.dumps({'ops': ops}, ensure_ascii=False),
                          capture_output=True, text=True, encoding='utf-8', timeout=600)
    if proc.returncode != 0:
        raise AssertionError('node runner failed:\n' + proc.stderr)
    return json.loads(proc.stdout)['results']


# ---------------------------------------------------------------- the scripted drill (mirrors node_model_runner.js)

def scripted_answer(card, dir, today, attempt):
    h = int(M.fnv1a(card['id'] + '|' + dir + '|' + today + '|' + str(attempt)), 16) % 12
    if dir == 'recall':
        alts = M.meaning_alts(card['meaning'], card['term'])
        first = alts[0] if alts else card['meaning']
        if h <= 5:
            return first
        if h == 6:
            return ''.join(list(first)[:-1])
        if h == 7:
            return ''
        if h == 8:
            return 'no idea'
        if h == 9:
            return ', '.join(alts[:2]) if len(alts) > 1 else first.upper()
        if h == 10:
            return 'the ' + first
        return 'table'
    if card['lang'] == 'zh':
        p = M.parse_pinyin(card.get('reading') or '')
        if not p['ok']:
            return card['term']
        if h <= 4:
            return M.pinyin_numbers(card['reading'])
        if h == 5:
            return ' '.join(s['base'] for s in p['syllables'])
        if h == 6:
            return ' '.join(s['base'] + ('2' if s['tone'] == 3 else '3' if s['tone'] == 2 else str(s['tone']) if s['tone'] and s['tone'] != 5 else '')
                            for s in p['syllables'])
        if h == 7:
            return card['term']
        if h == 8:
            return ''
        if h == 9:
            return M.pinyin_marks(card['reading'])
        if h == 10:
            return 'hao3'
        return ''.join(s['base'] + '4' for s in p['syllables'])
    alts = M.term_alts(card['term'])
    word = alts[0] if alts else card['term']
    if h <= 4:
        return word
    if h == 5:
        return M.strip_marks(word)
    if h == 6:
        return word.replace('y', 'i').replace('ý', 'í')
    if h == 7:
        return ''.join(list(word)[1:])
    if h == 8:
        return ''
    if h == 9:
        return 'nevim'
    if h == 10:
        return word.upper()
    return word.replace('ě', 'e').replace('é', 'e').replace('ů', 'ú')


def drill(project, start, days, skip=None):
    out = []
    for day in range(days):
        today = M.add_days(start, day)
        if day in (skip or []):
            out.append({'today': today, 'skipped': True})
            continue
        queue = M.build_queue(project, today)
        pending = list(queue)
        answers = []
        guard = attempt = 0
        while pending and guard < 600:
            guard += 1
            item = pending.pop(0)
            card = next(c for c in project['cards'] if c['id'] == item['id'])
            typed = scripted_answer(card, item['dir'], today, attempt)
            attempt += 1
            mark = M.mark_answer(project, card, item['dir'], typed)
            final = typed
            if mark['retry']:
                alts = M.term_alts(card['term'])
                final = alts[0] if alts else card['term']
                mark = M.mark_answer(project, card, item['dir'], final)
            grade = 1 if mark['grade'] is None else mark['grade']
            preview = M.preview_intervals(project, item['id'], item['dir'], today)
            res = M.grade_item(project, item, grade, today, mark, final)
            answers.append({'id': item['id'], 'dir': item['dir'], 'typed': typed, 'final': final, 'mark': mark, 'grade': grade,
                            'preview': preview, 'state': res['state'], 'requeue': res['requeue']})
            if res['requeue']:
                pending.insert(min(len(pending), 4), item)
        out.append({'today': today, 'queue': queue, 'answers': answers, 'summary': M.session_summary(project, today)})
    return out


# ---------------------------------------------------------------- comparing

def _is_num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def differences(a, b, path='$', out=None, limit=25):
    """Where a (JavaScript) and b (Python) differ, as readable lines."""
    out = [] if out is None else out
    if len(out) >= limit:
        return out
    if _is_num(a) and _is_num(b):
        if not (a == b or math.isclose(a, b, rel_tol=REL_TOL, abs_tol=0.0)):
            out.append('%s: js %r != py %r' % (path, a, b))
    elif isinstance(a, bool) or isinstance(b, bool) or type(a) is not type(b):
        if not (type(a) is type(b) and a == b):
            out.append('%s: js %r != py %r' % (path, a, b))
    elif isinstance(a, dict):
        if set(a) != set(b):
            out.append('%s: keys js-only %s, py-only %s' % (path, sorted(set(a) - set(b)), sorted(set(b) - set(a))))
        for k in a:
            if k in b:
                differences(a[k], b[k], '%s.%s' % (path, k), out, limit)
    elif isinstance(a, list):
        if len(a) != len(b):
            out.append('%s: length js %d != py %d' % (path, len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            differences(x, y, '%s[%d]' % (path, i), out, limit)
    elif isinstance(a, str) and a != b:
        i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        out.append('%s: strings differ at %d: js %r != py %r' % (path, i, a[max(0, i - 30):i + 30], b[max(0, i - 30):i + 30]))
    elif a != b:
        out.append('%s: js %r != py %r' % (path, a, b))
    return out


def op(fn, *args, save=None, quiet=False, label=None):
    o = {'op': 'call', 'fn': fn, 'args': list(args)}
    if save:
        o['save'] = save
    if quiet:
        o['quiet'] = True
    if label:
        o['label'] = label
    return o


def var(name, *path):
    return {'$var': name, 'path': list(path)}


def import_ops(name='p', today=TODAY):
    ops = [op('emptyProject', today, save=name)]
    for file in SAMPLE_FILES:
        data = (ROOT / 'samples' / file).read_bytes()
        ops.append(op('decodeBytes', b64(data), save='dec', label='decode ' + file))
        ops.append(op('importText', var(name), file, var('dec', 'text'), {'today': today, 'encoding': var('dec', 'encoding')}, label='import ' + file))
    return ops


# ---------------------------------------------------------------- the tests

@unittest.skipUnless(NODE, 'node is not on PATH, so the Python port cannot be compared with the browser model')
class AgreementTest(unittest.TestCase):
    maxDiff = None

    def check(self, ops, json_text_labels=()):
        js, py = run_node(ops), run_python(ops)
        self.assertEqual(len(js), len(py))
        problems = []
        for o, a, b in zip(ops, js, py):
            name = o.get('label') or o.get('fn') or o['op']
            if name in json_text_labels and isinstance(a, str) and isinstance(b, str):
                a, b = json.loads(a), json.loads(b)
            problems.extend('[%s] %s' % (name, d) for d in differences(a, b))
            if len(problems) > 25:
                break
        self.assertFalse(problems, 'JavaScript and Python disagree:\n' + '\n'.join(problems[:25]))
        return js, py

    def test_runner_reads_the_model_block(self):
        proc = subprocess.run([NODE, str(RUNNER), str(MODEL_FILE)], input='{"ops": []}', capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(proc.returncode, 0, proc.stderr)
        out = json.loads(proc.stdout)
        self.assertEqual(out['version'], M.VERSION)
        self.assertEqual(out['results'], [])

    def test_samples_import_check_and_fix(self):
        ops = import_ops()
        ops += [{'op': 'get', 'name': 'p', 'label': 'project after import'},
                op('runChecks', var('p'), label='checks'),
                op('applySafeFixes', var('p'), label='fixes applied'),
                {'op': 'get', 'name': 'p', 'label': 'project after fixes'},
                op('runChecks', var('p'), label='checks after fixes')]
        js, _ = self.check(ops)
        project = js[[o.get('label') for o in ops].index('project after import')]
        self.assertGreater(len(project['cards']), 200)
        self.assertEqual([s['name'] for s in project['sources']], SAMPLE_FILES)
        self.assertEqual(js[[o.get('label') for o in ops].index('decode slovicka-excel.csv')]['encoding'], 'Windows-1250 (Central European)')

    def test_decoding_and_mojibake(self):
        quizlet = (ROOT / 'samples' / 'quizlet-czech-lessons.txt').read_text(encoding='utf-8')
        czech = 'děkuji\tthank you\nřeka\triver\nšťastný\thappy\nkůň\thorse\n'
        cases = [
            quizlet.encode('utf-16-le'), b'\xff\xfe' + quizlet.encode('utf-16-le'), b'\xfe\xff' + quizlet.encode('utf-16-be'),
            b'\xef\xbb\xbf' + czech.encode('utf-8'), b'\xef\xbb\xbf\xef\xbb\xbfdouble bom\tx\n', b'\xff\xfe\xff\xfeA\x00\tB\x00',
            czech.encode('cp1250'), 'café\tcoffee\nnaïve\tnaive\nGröße\tsize\n'.encode('cp1252'),
            b'a\x81b\x8dc\x90d\x9de\x98f\tx\n', b'ok\t\xc3(\n', b'', b'\x00', b'abc', b'\xfe',
            czech.encode('utf-8').decode('cp1252', 'replace').encode('utf-8'),
            czech.encode('utf-8').decode('cp1250', 'replace').encode('utf-8'),
            'ahoj\thi;dobrý den\thello;děkuji\tthank you'.encode('utf-8'),
            'pivo,beer;voda,water;čaj,tea'.encode('utf-16-le'),
        ]
        ops = []
        for i, data in enumerate(cases):
            ops.append(op('decodeBytes', b64(data), save='d%d' % i))
            ops.append(op('emptyProject', TODAY, save='q%d' % i, quiet=True))
            ops.append(op('importText', var('q%d' % i), 'case%d.txt' % i, var('d%d' % i, 'text'), {'encoding': var('d%d' % i, 'encoding')}))
        texts = ['dÄ›kuji', 'Å™eka a Å¡Å¥astnÃ½', 'ÄŤaj', 'Ĺ™eka', 'plain text', 'NÃ¡draÅ¾Ã­', 'Ã© only one', '']
        ops.append({'op': 'map', 'fn': 'repairMojibake', 'argsList': [[t] for t in texts]})
        self.check(ops)

    def test_reading_options_and_formats(self):
        tsv = 'Word\tPinyin\tMeaning\tTags\n你好\tni3hao3\thello\tHSK 1\n谢谢\txie4xie5\tthank you\tHSK 1\n'
        english_first = 'Thursday, čtvrtek\nFriday, pátek\nbread, chléb\nwater, voda\nbeer, pivo\n'
        project = json.dumps({'format': 'hacek-project', 'version': 1, 'asAt': '2026-12-01',
                              'cards': [{'id': 'c1', 'term': 'pes', 'meaning': 'dog'}, {'id': 'c2'}], 'log': [{'c': 'c1', 't': '2026-12-01'}, {'c': 'c1'}]})
        texts = [
            ('a.tsv', tsv, {}), ('b.csv', english_first, {}), ('c.txt', 'kniha (f.)\tbook\nhrad, m.\tcastle\ndělat [impf]\tto do\n', {}),
            ('d.csv', 'x;y\npes;dog\nkočka;cat\n', {'roles': [{'role': 'term', 'lang': 'cs'}, {'role': 'meaning'}]}),
            ('e.txt', 'pes - dog\nkočka - cat\n', {'lang': 'sk', 'today': '2026-12-02'}),
            ('f.txt', 'pes|dog\nkočka|cat\nmyš|mouse\n', {'format': 'table', 'delimiter': '|'}),
            ('g.csv', 'a,"b\nc,d\n', {}), ('deck.hacek', project, {}),
            ('h.txt', '#separator:semicolon\n#deck:Slovak::Food\nmäso;meat\nchlieb;bread\n;\n', {}),
            ('i.txt', 'Unit 3\n1) pes = dog\n2) kočka => cat\nslovník\n', {}),
            ('j.txt', '#separator:tab\n你好\tni3hao3<br>hello\n谢谢\txie4xie5<br>thank you\n', {}),
            ('k.csv', ''.join('%s,%s,Lekce %d\n' % (w, m, i // 3) for i, (w, m) in enumerate(
                [('pes', 'dog'), ('kočka', 'cat'), ('myš', 'mouse'), ('kůň', 'horse'), ('ryba', 'fish'), ('pták', 'bird')])), {}),
            ('l.csv', '你好,nǐ hǎo,hello\n谢谢,xièxie,thank you\n再见,zàijiàn,goodbye\n', {}),
            ('m.txt', 'ahoj;hi\npivo;"beer\n', {}),
        ]
        ops = [op('emptyProject', TODAY, save='p', quiet=True)]
        for name, text, opts in texts:
            ops.append(op('detectFormat', name, text))
            ops.append(op('readText', name, text, opts))
            ops.append(op('importText', var('p'), name, text, opts))
        ops.append({'op': 'get', 'name': 'p'})
        # (A "states" array is left out: JavaScript keeps it, the port reads it as {}; see test_model.)
        bad = ['not json', '{"format": "other"}', '{"format": "hacek-project", "version": 2}', '[1, 2]', '{"format": "hacek-project", "version": "1"}',
               '\ufeff{"format": "hacek-project", "settings": {"newPerDay": 3}, "cards": [{"id": "a", "term": "b", "tags": ["x"]}, 5, null]}', 'NaN']
        ops.append({'op': 'map', 'fn': 'parseProject', 'argsList': [[t] for t in bad]})
        self.check(ops)

    def test_checks_and_fixes_on_a_crafted_deck(self):
        def card(id_, term, meaning, lang='cs', reading='', **extra):
            c = {'id': id_, 'lang': lang, 'term': term, 'reading': reading, 'meaning': meaning, 'notes': '', 'tags': ['t' + id_], 'source': 's', 'line': 1, 'added': TODAY}
            c.update(extra)
            return c
        cards = [card('a', 'pes', 'dog'), card('b', 'pes', 'dog.', notes='m.'), card('c', 'mesto', 'town'), card('d', 'město', 'town; city'),
                 card('e', 'kôň', 'horse'), card('f', 'Thursday', 'čtvrtek'), card('g', '水', 'water', 'zh'), card('h', 'byt', 'flat'),
                 card('i', 'být', 'to be'), card('j', 'auto', 'car'), card('k', 'vůz', 'car'), card('l', 'Friday', 'pátek', 'xx'),
                 card('m', 'mäso', 'meat'), card('n', 'maso', 'meat'), card('o', '你好', 'hello', 'zh', 'nihao'), card('p', '谢谢', 'thanks', 'zh', 'xie4'),
                 card('q', '好', 'good', 'zh', 'hxo3'), card('r', '中', 'middle', 'cs'), card('s', 'x' * 50, 'long'), card('t', 'ryba', 'fish'),
                 card('u', 'kočka', 'cat', suspended=True), card('v', 'prosím', 'please'), card('w', 'prosím', "you're welcome")]
        project = M.empty_project(TODAY)
        project['cards'] = cards
        project['states'] = {'b': {'recall': {'st': 'review', 's': 5, 'd': 5, 'reps': 3, 'lapses': 1, 'last': TODAY, 'due': TODAY, 'ivl': 5}},
                             'a': {'recall': {'st': 'review', 's': 2, 'd': 6, 'reps': 1, 'lapses': 0, 'last': TODAY, 'due': TODAY, 'ivl': 2}}}
        project['log'] = [{'t': TODAY, 'c': 'b', 'd': 'r', 'g': 3, 'v': 'right', 'st': 'r'}]
        ops = [{'op': 'set', 'name': 'p', 'value': project}, op('runChecks', var('p'), save='issues'),
               op('applyFix', var('p'), var('issues', 0)), op('applySafeFixes', var('p')), {'op': 'get', 'name': 'p'}, op('runChecks', var('p'))]
        js, _ = self.check(ops)
        self.assertEqual({i['kind'] for i in js[1]}, {'language-mix', 'reversed', 'duplicate', 'same-word', 'accent-twin', 'minimal-pair', 'synonyms',
                                                     'no-reading', 'pinyin-tones', 'pinyin-count', 'pinyin-invalid', 'unknown-lang', 'long-answer'})

    def test_pinyin(self):
        strings = ['ni3hao3', 'Bei3jing1', "xi'an", 'Xīān', 'tiananmen', 'Tian1an1men2', 'yi1dian3r', 'yi1dian3r5', 'na3r', 'nar3',
                   'nv3', 'lu:4', 'lü4', 'lüe4', 'lve4', 'nüe4', 'ershi', 'er4shi2', 'nihao', 'xie4 xie5', 'xie4xie0', 'hm', 'ng', 'hng2',
                   '', 'hello', 'dobrý den', 'Zhong1guo2', 'zhōngguó', 'ZHONGGUO', 'Shànghǎi', "pi2'ao3", 'piao4liang5', "xi1'an1",
                   'chu1zu1che1', 'wo3 ai4 ni3', 'wǒ ài nǐ!', 'a, o, e', 'kě’ài', 'ke3`ai4', 'nü3er2', 'lv3you2', 'shei2', 'ni 3',
                   'ni33', 'ni6', 'xyz', 'Mǎ Lì', '123', 'ér', 'zher4', 'yi1-er4-san1', 'wan3an1', 'āáǎà', 'Lǎo Wáng', 'ni3hao3ma5',
                   'dian4nao3r', "Xi'an1", 'NǏ HǍO', 'yìdiǎnr', 'xian1', 'Ān', 'qiong2', 'jiu3', 'nǚ']
        pairs = [[b, t] for b in ('ni', 'hao', 'lü', 'nüe', 'xiong', 'liu', 'gui', 'er', 'nar', 'm', 'ng', 'hm', 'zher', 'yidianr')
                 for t in (None, 1, 2, 3, 4, 5)]
        ops = [{'op': 'map', 'fn': fn, 'argsList': [[s] for s in strings]} for fn in ('parsePinyin', 'pinyinMarks', 'pinyinNumbers', 'looksLikePinyin')]
        ops.append({'op': 'map', 'fn': 'syllableWithMark', 'argsList': pairs})
        self.assertGreaterEqual(len(strings), 40)
        self.check(ops)

    def test_mark_answer(self):
        def card(id_, lang, term, meaning, reading=''):
            return {'id': id_, 'lang': lang, 'term': term, 'reading': reading, 'meaning': meaning, 'notes': '', 'tags': [], 'source': 't', 'line': 1, 'added': TODAY}
        cards = [
            card('k1', 'cs', 'řeka', 'river'), card('k2', 'cs', 'kůň', 'horse'), card('k3', 'cs', 'být', 'to be'),
            card('k4', 'cs', 'byt', 'flat; apartment'), card('k5', 'cs', 'dělat / udělat', 'to do; to make'),
            card('k6', 'cs', 'hezký / pěkný', 'nice; pretty'), card('k7', 'cs', 'krásný', 'beautiful; pretty'),
            card('k8', 'sk', 'krásny', 'beautiful'), card('k9', 'cs', 'nemocnice', 'hospital'),
            card('k10', 'cs', 'jít (pěšky)', 'to go (on foot)'), card('k11', 'cs', 'přítelkyně', 'friend (female); girlfriend'),
            card('k12', 'cs', 'jízdenka', 'ticket'), card('k13', 'sk', 'lístok', 'ticket'), card('k14', 'cs', 'nádraží', 'railway station'),
            card('k15', 'cs', 'jak se máte?', 'how are you? (formal)'), card('k16', 'cs', 'účet', 'bill'), card('k17', 'cs', 'čtvrtek', 'Thursday'),
            card('z1', 'zh', '你好', 'hello', 'nǐ hǎo'), card('z2', 'zh', '不是', 'is not', 'bù shì'), card('z3', 'zh', '一个', 'one (of something)', 'yī gè'),
            card('z4', 'zh', '谢谢', 'thank you', 'xièxie'), card('z5', 'zh', '北京', 'Beijing', 'Běijīng'), card('z6', 'zh', '喜欢', 'to like', 'xǐhuan'),
            card('z7', 'zh', '爱', 'to love; to like', 'ài'), card('z8', 'zh', '水', 'water'), card('z9', 'zh', '一点儿', 'a little', 'yìdiǎnr'),
            card('z10', 'zh', '女', 'woman', 'nǚ'), card('z11', 'zh', '妈妈', 'mum', 'mama'), card('z12', 'zh', '出租车', 'taxi', 'chūzūchē'),
            card('z13', 'zh', '一起', 'together', 'yīqǐ'), card('z14', 'zh', '你们好', 'hello (to a group)', 'nǐmen hǎo'),
        ]
        by_id = {c['id']: c for c in cards}
        cases = [
            ('k1', 'produce', 'řeka'), ('k1', 'produce', 'reka'), ('k1', 'produce', 'Řeka!'), ('k1', 'produce', 'řéka'), ('k2', 'produce', 'kún'),
            ('k2', 'produce', 'kun'), ('k3', 'produce', 'bit'), ('k3', 'produce', 'byt'), ('k4', 'produce', 'být'), ('k5', 'produce', 'dělat'),
            ('k5', 'produce', 'udělat'), ('k5', 'produce', 'delat'), ('k6', 'produce', 'pěkný'), ('k6', 'produce', 'krásný'), ('k7', 'produce', 'krásny'),
            ('k12', 'produce', 'lístok'), ('k12', 'produce', 'listok'), ('k9', 'produce', 'nemocnise'), ('k9', 'produce', 'nemoc'), ('k9', 'produce', ''),
            ('k9', 'produce', '   '), ('k11', 'produce', 'pritelkyne'), ('k11', 'produce', 'přitelkine'), ('k15', 'produce', 'jak se mate'),
            ('k15', 'produce', 'Jak se máte?'), ('k17', 'produce', 'ctvrtek'), ('k17', 'produce', 'čtvrtk'), ('k10', 'produce', 'jít'),
            ('k10', 'produce', 'jít pěšky'), ('k10', 'produce', 'jit'), ('k1', 'produce', '你好'),
            ('k1', 'recall', 'river'), ('k1', 'recall', 'a river'), ('k5', 'recall', 'to make'), ('k5', 'recall', 'make'),
            ('k5', 'recall', 'to do, to make'), ('k9', 'recall', 'hospitl'), ('k14', 'recall', 'train station'), ('k14', 'recall', 'station'),
            ('k11', 'recall', 'girlfriend'), ('k11', 'recall', 'friend (female)'), ('k1', 'recall', ''), ('k16', 'recall', 'the bill'),
            ('k16', 'recall', 'check'), ('k15', 'recall', 'how are you'), ('k3', 'recall', 'to bee'), ('z1', 'recall', 'hello'),
            ('z1', 'produce', 'ni3 hao3'), ('z1', 'produce', 'ni2 hao3'), ('z1', 'produce', 'ni hao'), ('z1', 'produce', 'nǐ hǎo'),
            ('z1', 'produce', '你好'), ('z1', 'produce', '你'), ('z1', 'produce', 'ni4 hao3'), ('z1', 'produce', 'hello'),
            ('z2', 'produce', 'bu2 shi4'), ('z2', 'produce', 'bu4 shi4'), ('z2', 'produce', 'bu3 shi4'), ('z3', 'produce', 'yi2 ge4'),
            ('z3', 'produce', 'yi4 ge4'), ('z13', 'produce', 'yi4 qi3'), ('z13', 'produce', 'yi2 qi3'), ('z4', 'produce', 'xie4 xie'),
            ('z4', 'produce', 'xie4xie5'), ('z4', 'produce', 'xie3 xie'), ('z5', 'produce', 'Bei3jing1'), ('z5', 'produce', 'beijing'),
            ('z6', 'produce', 'xi3huan5'), ('z6', 'produce', 'ai4'), ('z8', 'produce', 'shui3'), ('z8', 'produce', '水'),
            ('z9', 'produce', 'yi4dian3r'), ('z9', 'produce', 'yidianr'), ('z10', 'produce', 'nv3'), ('z10', 'produce', 'nü3'),
            ('z10', 'produce', 'nu3'), ('z11', 'produce', 'ma1 ma'), ('z12', 'produce', 'chu1zu1che1'), ('z12', 'produce', 'chu1zu1che'),
            ('z12', 'produce', 'chu1 zu1 ce1'), ('z12', 'produce', '出租'), ('z14', 'produce', 'ni2men hao3'), ('z14', 'produce', 'ni3men hao3'),
        ]
        variants = [
            ('z1', 'produce', 'ni3 hao3', {'zhAnswer': 'hanzi'}), ('z1', 'produce', '你好', {'zhAnswer': 'hanzi'}),
            ('z1', 'produce', 'ni hao', {'markTones': False}), ('z1', 'produce', 'ni4 hao3', {'markTones': False}),
            ('k1', 'produce', 'reka', {'slipGrade': 1}), ('k1', 'produce', 'řeka', {'hinted': True}),
            ('k1', 'produce', 'reka', {'hinted': True, 'slipGrade': 3}), ('z1', 'produce', 'ni4 hao3', {'slipGrade': 3}),
            ('k3', 'produce', 'bit', {'slipGrade': 1, 'hinted': True}), ('k9', 'produce', 'nemocnise', {'hinted': True}),
        ]
        args = [[var('p'), by_id[c], d, t] for c, d, t in cases] + [[var('p'), by_id[c], d, t, o] for c, d, t, o in variants]
        project = M.empty_project(TODAY)
        project['cards'] = cards
        ops = [{'op': 'set', 'name': 'p', 'value': project}, {'op': 'map', 'fn': 'markAnswer', 'argsList': args}]
        self.assertGreaterEqual(len(args), 60)
        js, _ = self.check(ops)
        verdicts = {r['verdict'] for r in js[1]}
        for v in ('right', 'accent', 'spelling', 'typo', 'synonym', 'other-language', 'wrong', 'blank', 'tone'):
            self.assertIn(v, verdicts)
        self.assertIn('close', verdicts)

    def fsrs_ops(self):
        cases = json.loads(FIXTURE.read_text(encoding='utf-8'))['cases']
        base = M.day_num('2026-01-05')
        ops = []
        for ci, case in enumerate(cases):
            ops.append({'op': 'set', 'name': 'st', 'value': None})
            for day, grade in case['steps']:
                ops.append(op('reviewState', var('st'), grade, base + day, 0.9, save='st', label='case %d' % ci))
        return cases, ops

    def assert_matches_fixture(self, cases, ops, results, side):
        it = iter(r for o, r in zip(ops, results) if o['op'] == 'call')
        checked = 0
        for ci, case in enumerate(cases):
            for k, expect in enumerate(case['expect']):
                got = next(it)
                where = '%s case %d step %d' % (side, ci, k)
                self.assertEqual(got['st'], expect['state'], where)
                self.assertEqual(got['lapses'], expect['lapses'], where)
                self.assertEqual(got['ivl'], expect['scheduled_days'], where)
                self.assertTrue(math.isclose(got['s'], expect['stability'], rel_tol=1e-4), '%s stability %r vs %r' % (where, got['s'], expect['stability']))
                self.assertTrue(math.isclose(got['d'], expect['difficulty'], rel_tol=1e-4), '%s difficulty %r vs %r' % (where, got['d'], expect['difficulty']))
                checked += 1
        return checked

    def test_review_state_matches_reference_fsrs(self):
        cases, ops = self.fsrs_ops()
        js, py = self.check(ops)
        self.assertEqual(self.assert_matches_fixture(cases, ops, js, 'JavaScript'), sum(len(c['steps']) for c in cases))
        self.assert_matches_fixture(cases, ops, py, 'Python')

    def test_drill_replay_analysis_and_exports(self):
        later = M.add_days(TODAY, 10)
        ops = import_ops()
        ops += [op('applySafeFixes', var('p')),
                # 25 new words a day, so the ten days reach the Mandarin and Slovak cards as well as the Czech ones.
                {'op': 'assign', 'name': 'p', 'path': ['settings', 'newPerDay'], 'value': 25},
                {'op': 'drill', 'project': 'p', 'start': TODAY, 'days': 10, 'skip': [4], 'label': 'drill'},
                op('analyse', var('p'), later, save='a', label='analyse'),
                {'op': 'assign', 'name': 'p', 'path': ['cards', 5, 'suspended'], 'value': True},
                op('analyse', var('p'), M.add_days(later, 20), label='analyse later'),
                op('buildQueue', var('p'), later), op('buildQueue', var('p'), M.add_days(later, 3)),
                op('sessionSummary', var('p'), M.add_days(TODAY, 2)), op('sessionSummary', var('p'), M.add_days(TODAY, 4)),
                op('toAnki', var('p')), op('toAnki', var('p'), {'lang': 'zh'}), op('toQuizlet', var('p')),
                op('toQuizlet', var('p'), {'tag': 'Lekce 2'}), op('toCsv', var('p')), op('toCsv', var('p'), {'withSuspended': True, 'lang': 'cs'}),
                op('toIcs', var('p'), later), op('toIcs', var('p'), later, {'time': '7:05', 'days': 5, 'minutes': 70}),
                op('toIcs', var('p'), later, {'time': 'late', 'minutes': -30}),
                op('sheetRows', var('p')), op('sheetRows', var('p'), {'lang': 'sk'}),
                op('practiceSets', var('p'), var('a')), op('practiceSets', var('p'), var('a'), 2), op('templateCsv'),
                op('previewIntervals', var('p'), var('p', 'cards', 0, 'id'), 'recall', later),
                op('previewIntervals', var('p'), var('p', 'cards', 0, 'id'), 'produce', later),
                op('getState', var('p'), var('p', 'cards', 0, 'id'), 'recall', save='st0'),
                op('retrievability', var('st0'), later),
                op('serialiseProject', var('p'), save='text', label='serialised'),
                op('parseProject', var('text'), save='copy', label='parsed'),
                op('rebaseProject', var('copy'), '2027-02-01', label='rebased'),
                op('analyse', var('copy'), '2027-02-01', label='analyse rebased')]
        js, _ = self.check(ops, json_text_labels=('serialised',))
        days = js[[o.get('label') for o in ops].index('drill')]
        answered = sum(len(d.get('answers', [])) for d in days)
        self.assertGreater(answered, 1000)
        lang_of = {c['id']: c['lang'] for c in js[[o.get('label') for o in ops].index('parsed')]['cards']}
        langs = {lang_of[a['id']] for d in days for a in d.get('answers', [])}
        self.assertEqual(langs, {'cs', 'sk', 'zh'})
        analysis = js[[o.get('label') for o in ops].index('analyse')]
        self.assertTrue(analysis['letters'])
        self.assertTrue(analysis['tones']['slips'])
        self.assertTrue(analysis['leeches'])

    def test_more_formats(self):
        import zipfile
        with zipfile.ZipFile(ROOT / 'samples' / 'hsk-list.ods') as z:
            content = z.read('content.xml').decode('utf-8')
        pleco_xml = (ROOT / 'samples' / 'pleco-flashcards.xml').read_text(encoding='utf-8')
        joined = 'Word,Meaning\nkniha,book\ndělat,to do, to make\nbrát,"to take, to get"\n'
        headers = '生词\t拼音\t意思\n旅游\tlv3you2\tto travel\n'
        czech_words = 'Czech word;English meaning;Language\nvlak;train;sk-SK\nkočka;cat;cs_CZ\n'
        ops = [op('odsSheets', content, save='sheets', label='ods sheets'),
               op('emptyProject', '2026-12-11', save='p', quiet=True),
               op('importSheets', var('p'), 'hsk-list.ods', var('sheets'), {'today': '2026-12-11', 'format': 'ods'}, label='ods import'),
               op('importText', var('p'), 'pleco-flashcards.xml', pleco_xml, {'today': '2026-12-11'}, label='pleco xml'),
               op('importText', var('p'), 'joined.csv', joined, {'today': '2026-12-11'}, label='joined cells'),
               op('importText', var('p'), 'headers.tsv', headers, {'today': '2026-12-11'}, label='chinese headers'),
               op('importText', var('p'), 'language-codes.csv', czech_words, {'today': '2026-12-11'}, label='language codes'),
               {'op': 'get', 'name': 'p', 'label': 'project'}]
        js, _ = self.check(ops)
        project = js[-1]
        terms = {c['term']: c for c in project['cards']}
        self.assertEqual(terms['vlak']['lang'], 'sk')
        self.assertEqual(terms['kočka']['lang'], 'cs')
        self.assertEqual(terms['dělat']['meaning'], 'to do, to make')
        self.assertEqual(terms['学习']['reading'], 'xuéxí')
        self.assertEqual(terms['旅游']['reading'], 'lǚyóu')
        self.assertEqual(terms['stanica']['lang'], 'sk')

    def test_plan_for_a_date(self):
        deck = json.loads((ROOT / 'samples' / 'sample-deck.hacek.json').read_text(encoding='utf-8'))
        ops = [op('mulberry32', 7, save='rng', quiet=True), {'op': 'set', 'name': 'p', 'value': deck}]
        cases = [{'target': '2027-02-01'}, {'target': '2027-01-01', 'lang': 'zh', 'minutes': 5}, {'target': '2026-12-20', 'tag': 'Lekce 7', 'perDay': 3},
                 {'target': '2026-12-12', 'runs': 4}, {'target': '2026-12-01'}, {'target': 'soon'}, {'target': '2026-12-31', 'tag': 'nothing'}]
        for i, case in enumerate(cases):
            ops.append(op('planForDate', var('p'), '2026-12-11', case, save='plan%d' % i, label='plan %d' % i))
        ops.append(op('planIcs', var('plan0'), {'time': '23:55'}, label='plan calendar'))
        ops = [o for o in ops if o.get('fn') != 'mulberry32']
        js, _ = self.check(ops)
        self.assertEqual(js[1]['perDay'], 2)
        self.assertIn('error', js[5])
        self.assertIn('DTEND:20261212T', js[-1])

    def test_awkward_inputs(self):
        cases = {
            'empty.txt': b'',
            'spaces.txt': b'   \n\n\t  \n',
            'binary.bin': bytes(range(256)) * 4,
            'header-only.csv': b'Word,Meaning\r\n',
            'one-column.txt': b'ahoj\nkniha\nvlak\n',
            'commas-only.csv': b',,,\n,,,\n',
            'unclosed.csv': b'word,meaning\n"kniha,book\nvlak,train\n',
            'old-mac.txt': b'ahoj - hi\rkniha - book\rvlak - train\r',
            'utf16be.txt': b'\xfe\xff' + 'kniha\tbook\nřeka\triver\n'.encode('utf-16-be'),
            'long-line.txt': ('slovo - ' + 'x' * 20000 + '\n').encode('utf-8'),
            'not-a-deck.json': b'{"format": "something-else", "cards": []}',
            'html-page.html': b'<html><body><table><tr><td>kniha</td><td>book</td></tr></table></body></html>',
            'tabs-and-spaces.tsv': b'kniha \t book\n  vlak\ttrain  \n\t\n',
            'semicolon-mixed.csv': 'slovo;význam\nkniha;book, volume\n"dělat";"to do; to make"\n'.encode('cp1250'),
        }
        ops = [op('emptyProject', '2026-12-11', save='p', quiet=True)]
        for name, data in cases.items():
            ops.append(op('decodeBytes', b64(data), save='dec', label='decode ' + name))
            ops.append(op('importText', var('p'), name, var('dec', 'text'), {'today': '2026-12-11'}, label='import ' + name))
        ops.append({'op': 'get', 'name': 'p', 'label': 'project'})
        ops.append(op('parseProject', '{"format": "something-else"}', label='not a deck'))
        ops.append(op('parseProject', 'not json at all', label='not json'))
        ops.append(op('parseProject', '{"format": "hacek-project", "version": 99}', label='newer deck'))
        js, _ = self.check(ops)
        labels = [o.get('label') for o in ops]
        project = js[labels.index('project')]
        terms = [c['term'] for c in project['cards']]
        for t in ('kniha', 'vlak', 'řeka', 'dělat'):
            self.assertIn(t, terms)
        self.assertEqual(js[labels.index('import old-mac.txt')]['report']['read'], 3)
        self.assertIn('$error', js[labels.index('not a deck')])
        self.assertIn('newer version', js[labels.index('newer deck')]['$error'])
        one_col = js[labels.index('import one-column.txt')]['report']
        self.assertEqual(one_col['read'], 0)
        self.assertEqual(len(one_col['problems']), 3)

    def test_practice_log_entries(self):
        deck = json.loads((ROOT / 'samples' / 'sample-deck.hacek.json').read_text(encoding='utf-8'))
        card = deck['cards'][0]
        ops = [{'op': 'set', 'name': 'p', 'value': deck},
               op('markAnswer', var('p'), var('p', 'cards', 0), 'produce', card['term'], save='m', label='mark'),
               op('gradeItem', var('p'), {'id': card['id'], 'dir': 'produce'}, 3, '2026-12-11', var('m'), card['term'], True, 'listen', label='practice'),
               op('gradeItem', var('p'), {'id': card['id'], 'dir': 'recall'}, 1, '2026-12-11', {'$undefined': True}, '', True, label='practice no mark'),
               {'op': 'get', 'name': 'p', 'path': ['log'], 'label': 'log'},
               {'op': 'get', 'name': 'p', 'path': ['states', card['id']], 'label': 'state unchanged'}]
        js, _ = self.check(ops)
        self.assertEqual(js[-2][-2]['m'], 'listen')
        self.assertEqual(js[-1], deck['states'].get(card['id']))

    def test_audit_fixes(self):
        csv = 'Word\tMeaning\nletiste\tairport\nletiště\tairport\nprosím\tplease\nprosím\tyou are welcome\nkufr\tsuitcase\n'
        zh = '不客气\tbú kèqi\tyou are welcome\n一个\tyí gè\tone (of something)\n你好\tní hǎo\thello\n'
        ops = [op('emptyProject', '2026-12-11', save='p', quiet=True),
               op('importText', var('p'), 'cz.tsv', csv, {'today': '2026-12-11'}, label='first import'),
               op('applySafeFixes', var('p'), label='fixes'),
               op('importText', var('p'), 'cz.tsv', csv, {'today': '2026-12-11'}, label='same file again'),
               op('runChecks', var('p'), label='checks after'),
               op('importText', var('p'), 'zh.tsv', zh, {'today': '2026-12-11', 'lang': 'zh'}, label='zh'),
               {'op': 'get', 'name': 'p', 'label': 'project'}]
        js, _ = self.check(ops)
        self.assertEqual(js[3]['report']['added'], 0)
        self.assertFalse([i for i in js[4] if i['severity'] == 'fix'])
        project = js[-1]
        cards = {c['term']: c for c in project['cards']}
        ops = [{'op': 'set', 'name': 'p', 'value': project}]
        for term, typed in (('不客气', 'bu4 ke4 qi5'), ('不客气', 'bú kèqi'), ('一个', 'yi1 ge4'), ('一个', 'yí gè'), ('你好', 'ni3 hao3')):
            ops.append(op('markAnswer', var('p'), cards[term], 'produce', typed, label='mark %s %s' % (term, typed)))
        ops.append({'op': 'assign', 'name': 'p', 'path': ['settings', 'directions'], 'value': 'produce'})
        ops.append({'op': 'assign', 'name': 'p', 'path': ['settings', 'newPerDay'], 'value': 2})
        ops.append(op('buildQueue', var('p'), '2026-12-11', label='write-only queue'))
        js, _ = self.check(ops)
        verdicts = [r['verdict'] for r in js[1:6]]
        self.assertEqual(verdicts[:4], ['right', 'right', 'right', 'right'])
        self.assertEqual(verdicts[4], 'tone')  # ní hǎo written as the card has it is not checked against the dictionary
        self.assertEqual(len(js[-1]), 2)

    def test_words_in_a_text(self):
        deck = json.loads((ROOT / 'samples' / 'sample-deck.hacek.json').read_text(encoding='utf-8'))
        texts = [
            ('Ve středu jedeme vlakem na nádraží. Řeka je krásná a most je starý. Babička peče buchty!', None),
            ('Dnes večer jdu do hospody na pivo a na knedlíky s masem.\nZítra ráno snídaně v hotelu.', 'cs'),
            ('Koľko to stojí? Ďakujem pekne, mäso a chlieb sú výborné.', 'sk'),
            ('今天天气预报说明天下雨，我想喝茶。你好！我们的老师很漂亮。', None),
            ('', 'cs'),
            ('1234 !!! ...', None),
        ]
        ops = [{'op': 'set', 'name': 'p', 'value': deck}]
        ops += [op('wordsInText', var('p'), text, lang if lang else {'$undefined': True}, label='text %d' % i) for i, (text, lang) in enumerate(texts)]
        js, _ = self.check(ops)
        first = js[1]
        self.assertIn('vlakem', [k['word'] for k in first['known']])
        self.assertEqual(js[4]['lang'], 'zh')
        self.assertIn('预报', [k['word'] for k in js[4]['unknown']])

    def test_excel_workbook(self):
        workbook = ('<workbook xmlns:r="r"><sheets><sheet name="Lekce &amp; slovíčka" sheetId="1" r:id="rId1"/>'
                    '<sheet name="List2" sheetId="2" r:id="rId2"/><sheet name="Missing" sheetId="3" r:id="rId9"/></sheets></workbook>')
        rels = ('<Relationships><Relationship Id="rId1" Type="ws" Target="worksheets/sheet1.xml"/>'
                '<Relationship Id="rId2" Type="ws" Target="/xl/worksheets/sheet2.xml"/></Relationships>')
        shared = ('<sst><si><t>Slovo</t></si><si><t>Význam</t></si><si><r><t>ře</t></r><r><t xml:space="preserve">ka</t></r>'
                  '<rPh><t>ignored</t></rPh></si><si><t>river</t></si><si><t>kůň &amp; kobyla</t></si></sst>')
        sheet1 = ('<worksheet><sheetData><row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
                  '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="B2" t="s"><v>3</v></c></row>'
                  '<row r="3"><c r="A3" t="inlineStr"><is><t>pes</t></is></c><c r="C3"><v>42</v></c><c r="B3" t="inlineStr"><is><t>dog</t></is></c></row>'
                  '<row r="5"><c r="A5" t="s"><v>4</v></c><c r="B5" t="str"><v>horse &lt;m&gt;</v></c></row>'
                  '<row r="6"><c r="A6" t="s"><v>99</v></c><c r="B6"/></row></sheetData></worksheet>')
        sheet2 = ('<worksheet><sheetData><row><c t="inlineStr"><is><t>你好</t></is></c><c t="inlineStr"><is><t>ni3hao3</t></is></c>'
                  '<c t="inlineStr"><is><t>hello</t></is></c></row><row><c t="inlineStr"><is><t>谢谢</t></is></c><c><v>7</v></c>'
                  '<c t="inlineStr"><is><t>thanks</t></is></c></row></sheetData></worksheet>')
        files = {'[Content_Types].xml': '<Types/>', 'xl/workbook.xml': workbook, 'xl/_rels/workbook.xml.rels': rels,
                 'xl/sharedStrings.xml': shared, 'xl/worksheets/sheet1.xml': sheet1, 'xl/worksheets/sheet2.xml': sheet2}
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w') as z:
            for i, (name, text) in enumerate(files.items()):
                z.writestr(name, text.encode('utf-8'), compress_type=zipfile.ZIP_DEFLATED if i % 2 else zipfile.ZIP_STORED)
        data = buf.getvalue()
        entries = M.zip_entries(data)
        parts = {e['name']: (zlib.decompress(e['data'], -15) if e['method'] == 8 else e['data']).decode('utf-8') for e in entries}
        fallback = {k: v for k, v in parts.items() if k.startswith('xl/worksheets/')}
        ops = [op('zipEntries', b64(data)), op('zipEntries', b64(b'PK not really a zip file at all')),
               op('xlsxSheets', parts, save='sheets'), op('xlsxSheets', fallback, save='fallback'),
               op('emptyProject', TODAY, save='p', quiet=True),
               op('importSheets', var('p'), 'words.xlsx', var('sheets'), {'today': TODAY}),
               op('importSheets', var('p'), 'fallback.xlsx', var('fallback')),
               op('readSheets', 'roles.xlsx', var('sheets'), {'roles': [{'role': 'meaning'}, {'role': 'term', 'lang': 'cs'}]}),
               {'op': 'get', 'name': 'p'}]
        self.check(ops)
        self.assertEqual(parts['xl/worksheets/sheet2.xml'], sheet2)

    def test_small_functions(self):
        terms = ['chléb', 'cukr', 'čaj', 'hrad', 'chata', 'ihned', 'řeka', 'rok', 'šest', 'sto', 'žena', 'zima', 'Chrudim', 'ch', 'c', 'h',
                 'ďábel', 'dům', 'ěšč', 'äno', 'ôsmy', '123', 'Ölfass', '你好', 'ŕ']
        ops = [
            {'op': 'map', 'fn': 'collationKey', 'argsList': [[t, lang] for t in terms for lang in ('cs', 'sk', 'zh')]},
            {'op': 'map', 'fn': 'compareTerms', 'argsList': [[a, b, 'cs'] for a in terms[:12] for b in terms[:12]]},
            {'op': 'map', 'fn': 'splitGrammar', 'argsList': [[t] for t in ['kniha (f.)', 'dělat [impf]', 'hrad, m.', 'stůl (m.) (pl.)', 'dveře, pomn.',
                                                                           'ano (yes)', 'pes, kočka', 'brambory (pl., f.)', '(m.)', 'x [a b c d e]']]},
            {'op': 'map', 'fn': 'meaningAlts', 'argsList': [['to do, to make'], ['the bill, please', 'účet, prosím'], ['where is it?'],
                                                           ['tea or coffee'], ['a (b; c); d / e'], ['hi; bye (informal)'], ['  '], ['x OR y']]},
            {'op': 'map', 'fn': 'termAlts', 'argsList': [['dělat / udělat'], ['jít (pěšky/autem); jet'], ['a/'], ['']]},
            {'op': 'map', 'fn': 'coreMeaning', 'argsList': [['To make (something).'], ['the "bill"'], ['an apple [fruit]'], ['A  B']]},
            {'op': 'map', 'fn': 'cleanField', 'argsList': [['<b>dělat</b>&nbsp;/ udělat [sound:x.mp3]'], ['a<br>b<div>c</div>;;; d'],
                                                          ['&#x159;eka &#345; &#0; &#xD83D;&#xDE00; &unknown; &constructor;'], ['x​y'], [None]]},
            {'op': 'map', 'fn': 'parseDelimited', 'argsList': [['a,b\n"c,d",e\r\n', ','], ['a;"b\n"\n"x""y";z', ';'], ['"never closed,a\nb,c', ','], ['', ',']]},
            {'op': 'map', 'fn': 'sniffDelimiter', 'argsList': [['a\tb\nc\td'], ['a;b;c\nd;e;f'], ['one\ntwo'], ['a,b\n# c;d;e;f\nx,y'], ['a|b\nc|d']]},
            {'op': 'map', 'fn': 'langFromName', 'argsList': [[x] for x in ['Czech', 'ČEŠTINA', 'Slovenčina', 'Chinese (Simplified)', '中文', 'English',
                                                                          ' anglictina/english ', 'Klingon', '', 'Polski']]},
            {'op': 'map', 'fn': 'guessLang', 'argsList': [[x] for x in ['řeka', 'mäso', 'kôň a řeka', '你好', 'pes', '']]},
            {'op': 'map', 'fn': 'letterSignals', 'argsList': [['Příliš žluťoučký kůň úpěl ďábelské ódy, mäso a 中文']]},
            {'op': 'map', 'fn': 'editDistance', 'argsList': [['kitten', 'sitting'], ['ab', 'ba'], ['', 'abc'], ['řeka', 'reka'], ['ca', 'abc']]},
            {'op': 'map', 'fn': 'clusters', 'argsList': [['přítelkyně'], ['é̂x'], ['́start']]},
            {'op': 'map', 'fn': 'markName', 'argsList': [['̌'], ['́̂'], ['̱']]},
            {'op': 'map', 'fn': 'fnv1a', 'argsList': [['']], },
            {'op': 'map', 'fn': 'fnv1a', 'argsList': [['a'], ['Háček'], ['你好'], ['😀']]},
            {'op': 'map', 'fn': 'dayNum', 'argsList': [['2026-12-11'], ['1970-01-01'], ['2024-02-29'], ['0050-03-01'], ['2026-13-40'], ['nope'], [None], ['2026-12-11T10:00']]},
            {'op': 'map', 'fn': 'dayStr', 'argsList': [[0], [20433], [-1], [2932896], [None]]},
            {'op': 'map', 'fn': 'addDays', 'argsList': [['2026-12-31', 1], ['2024-03-01', -1], ['bad', 3]]},
            {'op': 'map', 'fn': 'nextInterval', 'argsList': [[s, r] for s in (0.1, 1, 3.1262, 15.4722, 100, 40000) for r in (0.8, 0.9, 0.97)]},
            {'op': 'map', 'fn': 'slipLabel', 'argsList': [[['dropped', 'ř', 'r']], [['swapped', 'ů', 'ú']], [['added', 'e', 'é']], [['iy', 'y', 'i']],
                                                         [['tone', 3, 2, 'hao']], [['tone-missing', 1, 0, 'jing']], [['odd', 1, None]]]},
            {'op': 'map', 'fn': 'stripMarks', 'argsList': [['Příliš žluťoučký kůň'], ['nǚ'], [None]]},
            {'op': 'map', 'fn': 'squash', 'argsList': [['  a  b　\tc  '], ['﻿x​y'], ['\x1cx\x85']]},
            {'op': 'map', 'fn': 'mapColumns', 'argsList': [[None, [['你好', 'hello'], ['谢谢', 'thanks']], 2], [['Word', 'Czech', 'Slovak'], [['a', 'b', 'c']], 3]]},
            {'op': 'map', 'fn': 'retrievability', 'argsList': [[{'st': 'review', 's': 5, 'last': '2026-12-01'}, '2026-12-11'], [{'st': 'new'}, '2026-12-11'], [None, '2026-12-11']]},
            {'op': 'map', 'fn': 'cardKey', 'argsList': [[{'lang': 'cs', 'term': ' Pes ', 'meaning': 'dog.'}], [{'term': 'x', 'meaning': 'y'}]]},
        ]
        # One of eight right first time is 12.5%: Math.round gives 13 where Python's round() would give 12.
        log = [{'t': TODAY, 'c': 'c%d' % i, 'd': 'r', 'g': 3 if i == 0 else 1, 'v': 'right' if i == 0 else 'wrong', 'st': 'n'} for i in range(8)]
        log += [{'t': TODAY, 'c': 'c1', 'd': 'r', 'g': 2, 'v': 'accent', 'st': 'l', 'sl': [['dropped', 'ř', 'r'], ['iy', 'y', 'i']]}]
        cards = [{'id': 'c%d' % i, 'lang': 'cs', 'term': 'slovo%d' % i, 'meaning': 'word', 'tags': []} for i in range(8)]
        ops.append({'op': 'map', 'fn': 'sessionSummary', 'argsList': [[{'cards': cards, 'log': log}, TODAY], [{'cards': cards, 'log': log[:5]}, TODAY],
                                                                      [{'cards': cards, 'log': log}, '2026-12-12']]})
        js, _ = self.check(ops)
        self.assertIn('(13%)', js[-1][0])


if __name__ == '__main__':
    unittest.main()
