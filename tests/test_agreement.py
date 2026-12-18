"""Proof that the Python port and the browser's JavaScript model agree.

tests/dump_model.js runs the JavaScript model (the code the page runs) over
every sample file and over many small made-up inputs, and writes what it
makes of them as JSON. These tests run the Python port over exactly the same
bytes and require exactly the same JSON, key order and all. The one
allowance is the speech finder's frames, which pass through each language's
maths library: at least 99.9% of them must agree (in practice all do).

Run with: python3 -m unittest tests.test_agreement -v
"""

import base64
import json
import math
import os
import shutil
import subprocess
import unittest
import zlib

from oncue import model as M
from oncue import sync as S
from oncue.compat import js_stringify

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(HERE, '..', 'samples')
NODE = shutil.which('node')
_DUMP = {}


def dump():
    if 'js' not in _DUMP:
        done = subprocess.run([NODE, os.path.join(HERE, 'dump_model.js')], capture_output=True, check=True)
        _DUMP['js'] = json.loads(done.stdout.decode('utf-8'))
    return _DUMP['js']


def b64(data):
    return base64.b64encode(bytes(data)).decode('ascii')


def unb64(text):
    return base64.b64decode(text)


def first_difference(a, b, where='$'):
    """The first place two JSON values differ, for a readable failure."""
    if type(a) is not type(b) and not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return '%s: Python has %r, JavaScript has %r' % (where, _short(a), _short(b))
    if isinstance(a, dict):
        if list(a) != list(b):
            return '%s: keys differ: Python %r, JavaScript %r' % (where, list(a), list(b))
        for k in a:
            if a[k] != b[k]:
                return first_difference(a[k], b[k], where + '.' + str(k))
    elif isinstance(a, list):
        if len(a) != len(b):
            return '%s: Python has %d items, JavaScript %d' % (where, len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b)):
            if x != y:
                return first_difference(x, y, '%s[%d]' % (where, i))
    if a != b:
        return '%s: Python has %r, JavaScript has %r' % (where, _short(a), _short(b))
    return '%s: same values, different key order' % where


def _short(v):
    text = repr(v)
    return text if len(text) < 300 else text[:300] + '...'


def _defined(d):
    """A dict without the keys JavaScript would have left undefined."""
    return {k: v for k, v in d.items() if v is not None}


def analyse(data, name, opts=None):
    """Python's version of analyse() in dump_model.js."""
    res = M.read_subtitle_bytes(data, name, opts)
    out = {'read': res}
    if not res['ok']:
        return out
    lang = res['lang']['code']
    cues = res['cues']
    out['checks'] = {p: M.check_cues(cues, p, {'lang': lang}) for p in M.PRESETS}
    out['checks']['late'] = M.check_cues(cues, 'streaming', {'lang': lang, 'mediaEnd': 20000})
    out['checks']['anyLang'] = M.check_cues(cues, 'tv', {})
    out['fixes'] = {
        'defaults': M.fix_cues(cues, 'streaming', M.FIX_DEFAULTS, lang),
        'split': M.fix_cues(cues, 'streaming', dict(M.FIX_DEFAULTS, split=True), lang),
        'tv': M.fix_cues(cues, 'tv', dict(M.FIX_DEFAULTS, removeHI=True, removeAds=False, split=True), lang),
        'social': M.fix_cues(cues, 'social', {'split': True, 'removeHI': True, 'dedupe': False}, ''),
        'nothing': M.fix_cues(cues, 'relaxed', {'removeAds': False, 'ocr': False, 'reflow': False, 'overlaps': False, 'gaps': False,
                                                'extend': False, 'dedupe': False, 'removeEmpty': False}, lang),
    }
    title = name[:name.rfind('.')] if '.' in name else name
    fps = res['meta']['fps'] if res['meta'].get('fps') else 23.976
    out['writes'], out['writesPlain'], out['writesFixed'] = {}, {}, {}
    for fmt in M.OUTPUTS:
        meta = res['meta'] if res['format'] == fmt or (res['format'] == 'ssa' and fmt == 'ass') else (None if fmt == 'ass' else res['meta'])
        out['writes'][fmt] = M.write_subtitles(cues, fmt, {'lang': lang, 'fps': fps, 'title': title}, meta)
        out['writesPlain'][fmt] = M.write_subtitles(cues, fmt, {'speakers': True, 'stamps': True, 'crlf': True, 'cleanSettings': True,
                                                                'dropSpeakerTags': True}, res['meta'])
        out['writesFixed'][fmt] = M.write_subtitles(out['fixes']['split']['cues'], fmt, {'lang': lang, 'fps': 25, 'title': title}, meta)
    out['names'] = {fmt: M.output_name(name, fmt, {'lang': lang}) for fmt in M.OUTPUTS}
    out['names']['video'] = M.output_name(name, 'srt', {'lang': lang, 'videoName': 'Low Tide (2026).mkv'})
    out['names']['tagged'] = M.output_name(name, 'vtt', {'lang': lang, 'tag': 'synced'})
    out['names']['bare'] = M.output_name(name, 'ass')
    out['encoded'] = {enc: {'bytes': b64(M.encode_text(out['writes']['srt'], enc)), 'unencodable': M.unencodable(out['writes']['srt'], enc)}
                      for enc in M.ENCODING_LABELS}
    out['moved'] = M.apply_linear(cues, M.fps_ratio(25, 23.976), -1234.5, 1, 3)
    out['project'] = M.project_file({'files': [dict(res, original=cues, history=[])], 'settings': {'preset': 'tv'}, 'saved': '2026-12-18'})
    out['reopened'] = M.read_project(out['project'])
    return out


def entry_view(e):
    """A zip entry as dump_model.js records it (absent keys stay absent; a null name stays)."""
    out = {'name': e['name']}
    out.update({k: e[k] for k in ('method', 'size', 'encrypted', 'error') if k in e})
    if 'data' in e:
        out['data'] = b64(e['data'])
    return out


def zip_view(z):
    out = _defined({'ok': z['ok'], 'why': z.get('why')})
    if z.get('entries') is not None:
        out['entries'] = [entry_view(e) for e in z['entries']]
    return out


def analyse_zip(data):
    z = M.read_zip(data)
    out = {'zip': _defined({'ok': z['ok'], 'why': z.get('why')}), 'members': {}}
    if not z['ok']:
        return out
    out['zip']['entries'] = zip_view(z)['entries']
    for e in z['entries']:
        if e.get('error') or e.get('encrypted') or e.get('method') not in (0, 8):
            continue
        member = zlib.decompress(e['data'], -15) if e['method'] == 8 else e['data']
        out['members'][e['name']] = analyse(member, e['name'].split('/')[-1])
    return out


def frames_text(frames):
    return ''.join('1' if f else '0' for f in frames)


@unittest.skipUnless(NODE, 'Node.js is not installed, so there is no JavaScript model to compare with')
class Agreement(unittest.TestCase):
    maxDiff = 2000

    @classmethod
    def setUpClass(cls):
        cls.js = dump()

    def same(self, py, js, where):
        """Exactly the same JSON, key order included."""
        got = json.loads(js_stringify(py))
        if got != js:
            self.fail(where + ': ' + first_difference(got, js))
        if js_stringify(py) != js_stringify(js):
            self.fail(where + ': ' + first_difference(got, js))

    def same_sections(self, py, js, where):
        self.assertEqual(list(py), list(js), where + ': sections')
        for key in js:
            self.same(py[key], js[key], where + ' ' + key)

    def test_version(self):
        self.assertEqual(M.VERSION, self.js['version'])

    def test_every_sample_file(self):
        self.assertGreaterEqual(len(self.js['files']), 20)
        for key, expected in self.js['files'].items():
            with self.subTest(file=key):
                with open(os.path.join(SAMPLES, key), 'rb') as fh:
                    data = fh.read()
                py = analyse(data, key.split('/')[-1])
                if 'unzipped' in expected:
                    py['unzipped'] = analyse_zip(data)
                self.same_sections(py, expected, key)

    def test_the_zip_from_a_subtitle_site(self):
        unzipped = self.js['files']['awkward/subtitles-pack.zip']['unzipped']
        self.assertEqual([e['name'] for e in unzipped['zip']['entries']], ['Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt', 'readme.nfo'])
        self.assertEqual(len(unzipped['members']), 3)

    def test_every_made_up_file(self):
        self.assertGreaterEqual(len(self.js['cases']), 60)
        for case in self.js['cases']:
            with self.subTest(file=case['name']):
                data = unb64(case['input'])
                py = analyse(data, case['name'], case['opts'])
                self.same_sections(py, case['result'], case['name'])
                if 'zip' in case:
                    self.same(analyse_zip(data), case['zip'], case['name'] + ' zip')

    def test_times(self):
        u = self.js['units']
        times = [-50, 0, 1, 4.5, 5, 999, 999.5, 1000, 59999, 60000, 61005, 3599999, 3600000, 3723456, 36000000, 123456789, 1234.5,
                 99999.5, 5995, 5994.9]
        styles = ['srt', 'vtt', 'sbv', 'ass', 'sub2', 'lrc', 'clock', 'default']
        self.same([[M.fmt_time(t, s) for s in styles] for t in times], u['fmtTime'], 'fmtTime')
        spans = [0, 1, 0.4, 0.5, 499.5, 999, 999.5, 1000, 1004, 1005, 2470, 9994, 9995, 9999, 10000, 59949, 59950, 59999, 60000, 89500,
                 119500, 125000, 3600000, 3659500, -2470, -60000]
        self.same([M.fmt_span(t) for t in spans], u['fmtSpan'], 'fmtSpan')
        inputs = ['-2.5', '1:02.5', '1:02:03,25', '00:00:01:12', '00:00:01;12', '1m 2s', '+800ms', 'banana', '', '  ', '\u22121.5', '2h',
                  '1.5h 2m', '3M', '90S', '1m30', '1:2:3', '12:34:56.789', '0:59.9', '62,5', '1H 2M 3S 4MS', '5ms', '1ms2', '01:02:03:04',
                  '+', '-', '1:60', '100:00:00']
        self.same([[M.parse_time_input(s), M.parse_time_input(s, 30), M.parse_time_input(s, 23.976)] for s in inputs],
                  u['parseTimeInput'], 'parseTimeInput')

    def test_seeded_numbers_and_text_measures(self):
        u = self.js['units']
        made = []
        for seed in (1, 7, 12345, 4294967295):
            r = M.rng(seed)
            made.append([r() for _ in range(12)])
        self.same(made, u['rng'], 'rng')
        texts = ['<i>Hello</i>\n<b>there</b>', 'plain', '<font color="#ff0000">Red</font> <u>u</u>', '\U0001F600 x',
                 '<I>Caps</I> <FONT COLOR=red>x</FONT>', '', '\n\n', 'a\u00a0b']
        self.same([{'plain': M.plain(t), 'visible': M.visible_length(t), 'lines': M.line_lengths(t),
                    'cps': M.cps({'start': 0, 'end': 1500, 'text': t}), 'tidy': M.tidy_tags(t)} for t in texts], u['text'], 'text')
        tags = ['<i>open', '</i>close', '<b><i>x</b></i>', '<font>no colour</font>', "<font color='#abc'>c</font>",
                '<span>gone</span> <br/> <x-y z="1">', '<i></i><b></b><u>u</u>', '<i>a<i>b</i>c</i>', '<\u00ff>keep?</\u00ff>', '<\nnot a tag>']
        self.same([M.tidy_tags(t) for t in tags], u['tidyTags'], 'tidyTags')

    def test_encodings(self):
        u = self.js['units']
        probe = '\u0158\u20ac\u0151\u0424\u03a9\u011f\u0105\u00ff\U0001F600\u2014'
        for enc in M.CODEPAGES:
            with self.subTest(encoding=enc):
                text = M.decode_single(bytes(range(256)), enc)
                self.same({'decoded': text, 'encoded': b64(M.encode_text(text, enc)), 'probe': b64(M.encode_text(probe, enc)),
                           'unencodable': M.unencodable(probe + '\u0158', enc)}, u['codepages'][enc], enc)
        self.same([b64(M.encode_text('a\u00e9\u20ac\U0001F600', enc)) for enc in ('utf-8', 'utf-8-bom', 'utf-16le', 'utf-16be')], u['utf'], 'utf')
        raw = [[0xC3, 0xA9], [0xED, 0xA0, 0x80], [0xE0, 0x80, 0x80], [0xF4, 0x90, 0x80, 0x80], [0xF0, 0x9F, 0x98, 0x80], [0xC0, 0xAF],
               [0xE2, 0x82], [0x80], [0xEF, 0xBB, 0xBF, 0x41]]
        self.same([M.decode_utf8(bytes(b)) for b in raw], u['decodeUtf8'], 'decodeUtf8')
        garbled = ['Nothing wrong here, caf\u00e9.', 'M\u00c3\u00a1me zav\u00c5\u2122eno.', 'P\u0102\u0159\u0102\u00ad', 'mixed \u00c3\u00a9 and \u4e00',
                   'Ji\u00c5\u2122\u00c3\u00ad\nsecond \u00c3\u00a1',
                   'The Society\u00e2\u20ac\u2122s \u00e2\u20ac\u0153fa\u00c3\u00a7ade\u00e2\u20ac\u009d \u00e2\u20ac\u201c \u00c2\u00a35\u00e2\u20ac\u00a6']
        self.same([M.fix_mojibake(t) for t in garbled], u['mojibake'], 'fixMojibake')

    def test_recognising_files(self):
        u = self.js['units']
        heads = [[], [0x50, 0x4B], [0x50, 0x47], [0xFF], [0xFF, 0xE0], [0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x41, 0x56, 0x45]]
        self.same([[M.sniff_binary(bytes(b), 'x.mp3'), M.sniff_binary(bytes(b), 'x.srt')] for b in heads], u['sniff'], 'sniffBinary')
        texts = ['WEBVTT\n', '\ufeff  WEBVTT', '# VobSub index file', '[Script Info]\nScriptType: v4.00\n', '[V4 Styles]\n',
                 'Dialogue: 0,0:00:01.00,0:00:02.00,,,,,,,x', 'Dialogue: Marked=0,x', '<sami>', '<SYNC Start=1>', '<tt><p>x</p></tt>',
                 '<tt>no paragraph', '<!DOCTYPE html>', '<head></head><body>', '{1}{2}x', '{1}{}x', '[INFORMATION]', '00:00:01.00,00:00:02.00',
                 '0:00:01.000,0:00:02.000', '1:02:03,4 -> 1:02:04', '01:02.500 --> 01:03.000', '[00:01.00]a\n[00:02]b', '[00:01.00] only one',
                 'start,end,text\n0:01,0:02,x\n0:03,0:04,y', '0:01 hello\n0:02 there', 'nothing', '\u2028WEBVTT']
        self.same([[M.detect_format(t, 'x.srt'), M.detect_format(t, 'x.doc')] for t in texts], u['detectFormat'], 'detectFormat')

    def test_reflow_split_slips_and_labels(self):
        u = self.js['units']
        reflows = [('Does the tide decide when the ferry leaves?', 42, 2), ('Does the tide decide when the ferry leaves?', 20, 2),
                   ('- Yes.\n- No.', 42, 2), ('- Yes, that is how it is and always has been.\n- No, it is not, and it never was, not once.', 20, 2),
                   ('a b c d e f g h i j k l m n o p q r s t u v w x y z', 9, 3), ('Supercalifragilisticexpialidocious', 10, 2),
                   ('The end. And then a new start, of a kind, in the', 20, 2), ('one two', 3, 2), ('x', 1, 4),
                   ('one two three four five six seven', 10, 4)]
        self.same([M.reflow(*a) for a in reflows], u['reflow'], 'reflow')
        splits = [('One two three four. Five six seven eight.', 83), ('One, two three four five six', 0), ('Too few words', 40),
                  ('<i>Tagged words here now</i>', 40), ('\U0001F600 \U0001F600 \U0001F600 \U0001F600 wide', 41)]
        self.same([M.split_cue({'start': 1000, 'end': 4001, 'text': t, 'speaker': 'S', 'pos': 'top', 'style': 'x',
                                'ass': {'fields': {}, 'raw': 'r', 'plain': 'p'}}, gap) for t, gap in splits], u['splitCue'], 'splitCue')
        slips = ["l'm sure he wiII.", 'lt is.', 'l think | was right', 'AII good. Wel I. WelI. wellI', 'l\u2019ll go', "I'II be", 'the lsland']
        self.same([[M.ocr_fix(t), M.ocr_fix(t, 'cs'), M.ocr_fix(t, 'en')] for t in slips], u['ocr'], 'ocrFix')
        labels = ['[DOOR SLAMS]', 'MARA: (SIGHS) Fine.', '- [GASPS] What?\n- MARA: Nothing.', '<i>(on radio) Mayday</i>', '(Mr. Smith) Hello',
                  '\u266a # \u266a', 'JOHN-PAUL: Yes\nANN: No']
        self.same([M.hi_remove(t) for t in labels], u['hi'], 'hiRemove')

    def test_frame_rates_two_lines_and_names(self):
        u = self.js['units']
        self.same({'pairs': M.FPS_PAIRS, 'ratios': [M.fps_ratio(p['from'], p['to']) for p in M.FPS_PAIRS],
                   'describe': [M.describe_ratio(r) for r in (1, 1.0000005, 1.001, 1.0427, M.fps_ratio(25, 23.976), M.fps_ratio(29.97, 30), 0.96, 1.013)]},
                  u['fps'], 'frame rates')
        self.same([M.two_point({'was': 10000, 'now': 12000}, {'was': 110000, 'now': 116280}), M.two_point({'was': 5, 'now': 1}, {'was': 5, 'now': 2}),
                   M.two_point({'was': 1000, 'now': 500}, {'was': 3000, 'now': 2500})], u['twoPoint'], 'twoPoint')
        names = [('Low.Tide.2026.cs.srt', 'srt', {'lang': 'cs'}), ('Low.Tide.2026.cs.srt', 'vtt', {'lang': 'cs', 'videoName': 'Low Tide (2026).mp4'}),
                 ('episode.srt', 'ass', {}), ('subs.en.forced.srt', 'srt', {'lang': 'en'}), ('film.pt-BR.sdh.srt', 'srt', {'lang': 'pt'}),
                 ('the.end.srt', 'srt', {}), ('site.com.srt', 'smi', {}), ('', 'srt', {}), (None, 'csv', {'tag': 'x'}), ('noext', 'subviewer', {}),
                 ('a.b.c.d.toolong', 'txt', {}), ('dir/x.srt', 'weird', {}), ('.srt', 'srt', {'lang': 'en'}),
                 ('film.en.synced.en.fixed.en.ass', 'srt', {'lang': 'en', 'tag': 'fixed'}), ('Low.Tide.2026.cs.utf8.srt', 'srt', {'lang': 'cs'}),
                 ('Mad.Max.srt', 'srt', {}), ('x.EN.Synced.srt', 'vtt', {})]
        self.same([M.output_name(*a) for a in names], u['outputName'], 'outputName')

    def test_the_sample_film(self):
        self.same({'timeline7': M.sample_timeline(7), 'timeline3': M.sample_timeline(3), 'english': M.sample_english_cues(7),
                   'czech': M.sample_czech_cues(7), 'messy': M.messy_srt(M.sample_czech_cues(7)), 'files': M.sample_files(7)},
                  self.js['units']['sample'], 'sample')

    def test_zips(self):
        u = self.js['units']['zip']
        made = M.make_zip([{'name': 'a.srt', 'data': M.encode_utf8('hello')}, {'name': '\u010d.txt', 'data': M.encode_utf8('sv\u011bt')}])
        hacked = bytearray(made)
        hacked[len(made) - 22 + 16] = 0xFF
        cut = bytearray(made)
        cut[len(made) - 22 - 51 + 42:len(made) - 22 - 51 + 46] = (9999).to_bytes(4, 'little')
        self.same({'crc': [M.crc32(M.encode_utf8(s)) for s in ('', '123456789', 'sv\u011bt')], 'made': b64(made), 'back': zip_view(M.read_zip(made)),
                   'truncated': zip_view(M.read_zip(made[:40])), 'hacked': zip_view(M.read_zip(hacked)), 'cut': zip_view(M.read_zip(cut)),
                   'tiny': zip_view(M.read_zip(bytes(10)))}, u, 'zips')

    def test_wav_files_and_resampling(self):
        u = self.js['units']
        for key, expected in u['wavs'].items():
            with self.subTest(wav=key):
                w = M.read_wav(unb64(expected['input']))
                got = {'input': expected['input'],
                       'read': w and {'sampleRate': w['sampleRate'], 'channels': w['channels'], 'bits': w['bits'], 'samples': list(w['samples'])},
                       'down': w and list(M.downsample_to_8k(w['samples'], w['sampleRate']))}
                self.same(got, expected, key)
                if w:
                    pieces = M.Downsampler(w['sampleRate'])
                    streamed = []
                    for i in range(0, len(w['samples']), 37):
                        streamed += pieces.feed(w['samples'][i:i + 37])
                    streamed += pieces.finish()
                    self.same(streamed, expected['down'], key + ' streamed')
        self.assertEqual(b64(M.write_wav([0, 1, -1, 32767, -32768, 1234], 8000)), u['writeWav'])

        def wave(n, f, rate):
            return [math.floor(math.sin(i * f / rate * 2 * math.pi) * 1000 + 0.5) / 1000 for i in range(n)]
        rates = [44100, 48000, 22050, 11025, 6000, 8000, 32000, 7999]
        self.same([list(M.downsample_to_8k(wave(257, 333, r), r)) for r in rates], u['downsample'], 'downsampleTo8k')

    def test_project_files(self):
        u = self.js['units']['projects']
        self.same(M.read_project('not json'), u['bad'], 'not JSON')
        self.same(M.read_project('{"app":"Something else"}'), u['other'], 'another app')
        self.same(M.read_project('[1,2]'), u['notObject'], 'a list')
        self.same(M.read_project('{"app":"On cue","files":[NaN]}'), u['nan'], 'NaN')
        odd = {'app': 'On cue', 'files': [{'name': 'x.srt', 'format': 'srt', 'encoding': 'windows-1250', 'lang': 'cs', 'original': [],
                                           'history': [{'label': 'h'}], 'meta': {'fps': 25},
                                           'cues': [{'start': 1, 'end': 2, 'text': 'a', 'speaker': 'S', 'pos': 'top', 'style': 'st', 'sign': 1},
                                                    {'start': '1', 'end': 2, 'text': 'b'}, {'start': 1, 'end': 3}, {'start': 2, 'end': 4, 'text': 7},
                                                    {'start': 3, 'end': 5, 'text': [1, None, 'x']}, {'start': 4, 'end': 6, 'text': {'a': 1}}]},
                                          {'cues': []}], 'settings': {'preset': 'tv', 'out': {'format': 'vtt'}}}
        self.same(M.read_project(json.dumps(odd)), u['odd'], 'odd project')
        written = M.project_file({'files': [{'name': 'n\u0159.srt', 'format': 'srt', 'encoding': {'encoding': 'utf-8'}, 'lang': {'code': 'cs'},
                                             'original': [{'start': 0, 'end': 1, 'text': 'o'}],
                                             'cues': [{'start': 0.5, 'end': 1e-7, 'text': '"q"\\\u0007\u2028\ud800', 'speaker': 'S', 'sign': True},
                                                      {'start': 1e21, 'end': 123456789012, 'text': ''}],
                                             'meta': {'header': 'WEBVTT', 'n': [1.5, -0.0, 2.25e-7]}}, {'cues': []}], 'settings': {}})
        self.assertEqual(written, u['written'])

    def test_speech_finder_on_made_up_sound(self):
        def burst(rate):
            out = []
            for i in range(rate * 6):
                t = i / rate
                on = (1 < t < 2.2) or (3 < t < 3.05) or (4 < t < 5.5)
                out.append((0.4 * math.sin(2 * math.pi * 700 * t) * math.sin(2 * math.pi * 3 * t) if on else 0) + 0.001 * math.sin(2 * math.pi * 90 * t))
            return out
        for expected in self.js['units']['speech']:
            with self.subTest(rate=expected['rate']):
                s = M.speech_activity(burst(expected['rate']), expected['rate'])
                self.assertEqual(frames_text(s['frames']), expected['frames'])
                self.assertEqual((s['weak'], s['durationMs']), (expected['weak'], expected['durationMs']))
                for key in ('floor', 'level', 'speechShare'):
                    self.assertAlmostEqual(s[key], expected[key], places=9)
                self.assertEqual(len(s['energy']), len(expected['energy']))
                for a, b in zip(s['energy'], expected['energy']):
                    self.assertAlmostEqual(a, b, places=9)
        quiet = M.speech_activity([0.0] * 24000, 8000)
        js = self.js['units']['silence']
        self.assertEqual((frames_text(quiet['frames']), quiet['floor'], quiet['level'], quiet['weak'], quiet['speechShare']),
                         (js['frames'], js['floor'], js['level'], js['weak'], js['speechShare']))

    def test_fft(self):
        re_, im = [1, 2, 3, 4, 0, -1, 0.5, 2], [0.0] * 8
        M.fft(re_, im, False)
        forward = {'re': list(re_), 'im': list(im)}
        M.fft(re_, im, True)
        js = self.js['units']['fft']
        for got, want in ((forward, js['forward']), ({'re': re_, 'im': im}, js['back'])):
            for part in ('re', 'im'):
                for a, b in zip(got[part], want[part]):
                    self.assertAlmostEqual(a, b, places=12)

    def test_lining_up_with_another_subtitle_file(self):
        u = self.js['units']['referenceSync']
        ref = M.sample_english_cues(7)
        act = M.reference_activity(ref[:30])
        stretch = 1 / M.fps_ratio(24, 25)
        got = {
            'activity': {'frames': frames_text(act['frames']), 'durationMs': act['durationMs']},
            'shifted': M.find_sync(M.apply_linear(ref[:30], 1, 3000), act),
            'stretched': M.find_sync(M.apply_linear(ref[:30], stretch, -700), act),
            'noRatios': M.find_sync(M.apply_linear(ref[:30], stretch, -700), act, {'ratios': False}),
            'nearby': M.find_sync(M.apply_linear(ref[:30], 1, 40000), act, {'maxShiftMs': 5000}),
            'signs': M.find_sync([{'start': 0, 'end': 1000, 'text': 'x', 'sign': True}], act),
            'tooShort': M.find_sync(ref, {'frames': bytearray(20)}),
            'describe': [M.describe_sync({'ok': True, 'a': 1, 'b': 30}, ref), M.describe_sync({'ok': True, 'a': 1, 'b': -2400}, ref),
                         M.describe_sync({'ok': True, 'a': 1.0427, 'b': 100, 'fps': M.describe_ratio(M.fps_ratio(25, 24))}, ref),
                         M.describe_sync({'ok': True, 'a': 0.99, 'b': 0}, ref), M.describe_sync({'ok': False}, ref), M.describe_sync(None, ref)],
            'agreement': [M.agreement(act['frames'], ref[:30], 1, 0), M.agreement(act['frames'], ref[:30], 1.001, -200),
                          M.agreement(act['frames'], ref[40:], 1, 99999999)],
            'presence': frames_text(M.presence_frames([{'start': -500, 'end': 120, 'text': 'a'}, {'start': 300, 'end': 99999, 'text': 'b'},
                                                       {'start': 50, 'end': 60, 'text': 's', 'sign': True}], 1.5, -10, 40)),
            'linear': M.apply_linear(ref[:4], 1.5, 0.5),
        }
        self.same(got, u, 'reference sync')

    def test_the_sample_sound(self):
        with open(os.path.join(SAMPLES, 'Low.Tide.2026.wav'), 'rb') as fh:
            w = M.read_wav(fh.read())
        js = self.js
        self.same({'sampleRate': w['sampleRate'], 'channels': w['channels'], 'bits': w['bits'], 'length': len(w['samples']),
                   'head': list(w['samples'][:64])}, js['wav'], 'wav')
        act = M.speech_activity(w['samples'], w['sampleRate'])
        mine, theirs = frames_text(act['frames']), js['speech']['frames']
        self.assertEqual(len(mine), len(theirs))
        agree = sum(1 for a, b in zip(mine, theirs) if a == b) / len(theirs)
        self.assertGreaterEqual(agree, 0.999, 'speech frames agree on only %.4f%%' % (agree * 100))
        self.assertAlmostEqual(act['floor'], js['speech']['floor'], places=9)
        self.assertAlmostEqual(act['level'], js['speech']['level'], places=9)
        self.assertEqual((act['weak'], act['durationMs'], act['frameMs']), (js['speech']['weak'], js['speech']['durationMs'], js['speech']['frameMs']))
        self.assertAlmostEqual(act['speechShare'], js['speech']['speechShare'], places=3)
        theirs_act = {'frames': bytearray(int(c) for c in theirs), 'weak': js['speech']['weak']}
        for source, activity in (('JavaScript frames', theirs_act), ('Python frames', act)):
            for name in ('Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt'):
                with self.subTest(source=source, file=name):
                    self.check_sync(name, activity, js['sync'][name])

    def test_captions_from_a_script(self):
        """Script cutting, timing, speech runs, rolling captions: the same in both."""
        with open(os.path.join(SAMPLES, 'Low.Tide.2026.wav'), 'rb') as fh:
            w = M.read_wav(fh.read())
        act = M.speech_activity(w['samples'], w['sampleRate'])
        js = self.js['script']
        names = {'M': 'Mara', 'T': 'Tomas', 'R': 'Radio'}
        text = '\n'.join(names[l['who']] + ': ' + M.plain(l['en']).replace('\n', ' ') for l in M.sample_timeline(7)['lines'] if l['who'] != 'H')
        odd = ('Welcome back\u2026 This is the bit where we talk for a very long time without stopping or using any punctuation at all '
               'because that is how people speak in videos\r\n\r\nSAM: "Short." Yes!\r\nNo label here, just words; and a clause, then '
               'another clause, and so on until the end of the line.\n\n\n   \nLast.')
        self.same(M.speech_runs(act['frames'], 120, act['energy']), js['runs'], 'speech runs')
        self.same(M.speech_runs(act['frames'], 150), js['runsPlain'], 'speech runs without loudness')
        odd_pieces = M.split_script(odd, 'social')
        self.same(odd_pieces, js['odd'], 'an awkward script')
        self.same(M.time_script(odd_pieces, act, 'social'), js['oddTimed'], 'an awkward script timed')
        for pre, expected in js['presets'].items():
            with self.subTest(preset=pre):
                pieces = M.split_script(text, pre)
                got = {'pieces': pieces, 'timed': M.time_script(pieces, act, pre),
                       'noSound': M.time_script(pieces, None, pre, {'startMs': 1000}),
                       'window': M.time_script(pieces, act, pre, {'startMs': 30000, 'endMs': 120000})}
                self.same(got, expected, pre + ' script')
        rolling = {}
        for name in js['rolling']:
            with open(os.path.join(SAMPLES, name), 'rb') as fh:
                doc = M.read_subtitle_bytes(fh.read(), os.path.basename(name))
            rolling[name] = M.is_rolling(doc['cues'])
        self.same(rolling, js['rolling'], 'rolling captions spotted')
        with open(os.path.join(SAMPLES, 'awkward', 'auto-captions.youtube.vtt'), 'rb') as fh:
            auto = M.read_subtitle_bytes(fh.read(), 'auto-captions.youtube.vtt')
        self.same(M.unroll(auto['cues'], 'social'), js['unrolled'], 'unrolled')
        self.same(M.unroll(auto['cues'], 'tv'), js['unrolledTv'], 'unrolled for television')
        self.same(M.split_script('Mrs Okafor: Hello there.\nZo\u00eb: Hi.\nJi\u0159\u00ed: Ahoj.\nNote that 10: thing\n'
                                 'Tom\u00e1\u0161 Nov\u00e1k ml.: Dobr\u00fd den.\n\u00c9mile: Oui.\nthe end: no\nSpeaker 2: Yes.\nZoe\u0308: Decomposed.\nnote 3: lower\nGuard 1: Halt.\nStep 2: Open it.\nOld Man 2: Hm.', 'streaming'), js['accents'], 'speakers with accents')
        flat_frames = [1 if 100 <= k < 2900 else 0 for k in range(3000)]
        flat_energy = [-20 - (12 if k % 25 >= 20 else 0) - (k % 7) * 0.5 for k in range(3000)]
        few_frames = [1 if 200 <= k < 300 or 500 <= k < 600 else 0 for k in range(3000)]
        hard = '\n'.join('Line number ' + str(k + 1) + ' is said ' + 'quite ' * (k % 5) + 'fast.' for k in range(24))
        got = {'split': M.time_script(M.split_script(hard, 'streaming'), {'frames': flat_frames, 'energy': flat_energy}, 'streaming'),
               'shared': M.time_script(M.split_script(hard, 'streaming'), {'frames': few_frames, 'energy': flat_energy}, 'streaming'),
               'spread': M.time_script(M.split_script('\n'.join(hard.split('\n')[:20]), 'streaming'), {'frames': [1 if 100 <= k % 500 < 200 else 0 for k in range(3000)],
                                                                          'energy': flat_energy}, 'streaming'),
               'runs': M.speech_runs(flat_frames, 120, flat_energy)}
        self.same(got, js['hard'], 'talking with few pauses')
        self.same(M.align_runs([10, 4, 30, 8], [800, 200, 2500, 300, 900], 70, [100, 900, 1500, 50, 0]), js['aligned'], 'alignment')

    def test_two_languages(self):
        """Pairing, lining up and every two-language output: the same in both."""
        def read(name):
            with open(os.path.join(SAMPLES, name), 'rb') as fh:
                return M.read_subtitle_bytes(fh.read(), os.path.basename(name))['cues']
        for key, expected in self.js['dual'].items():
            with self.subTest(pair=key):
                a, b = (read(n) for n in key.split(' + '))
                prep = M.prepare_dual(a, b)
                paired = M.pair_cues(prep['a'], prep['b'])
                got = {'prep': prep, 'paired': paired, 'raw': M.pair_cues(a, b), 'noAlign': M.prepare_dual(a, b, {'align': False})['note'],
                       'stack': M.dual_cues(prep['a'], prep['b'], paired, {}),
                       'yellow': M.dual_cues(prep['a'], prep['b'], paired, {'second': 'yellow'}),
                       'top': M.dual_cues(prep['a'], prep['b'], paired, {'layout': 'top'}),
                       'srt': M.write_subtitles(M.dual_cues(prep['a'], prep['b'], paired, {}), 'srt', {}),
                       'ass': M.write_dual_ass(prep['a'], prep['b'], paired, {'layout': 'top', 'title': 'T'}),
                       'assStack': M.write_dual_ass(prep['a'], prep['b'], paired, {}),
                       'csv': M.pairs_csv(prep['a'], prep['b'], paired, ['English', 'Czech']),
                       'sheet': M.study_sheet(prep['a'], prep['b'], paired, {'names': ['A & B', 'C'], 'title': 'Low <Tide>'})}
                self.same(got, expected, key)

    def test_part_by_part_sync(self):
        """findSyncParts splits only the director's cut, at the same line and
        with the same shifts in both languages."""
        with open(os.path.join(SAMPLES, 'Low.Tide.2026.wav'), 'rb') as fh:
            w = M.read_wav(fh.read())
        act = M.speech_activity(w['samples'], w['sampleRate'])
        for name, expected in self.js['parts'].items():
            with self.subTest(file=name):
                with open(os.path.join(SAMPLES, name), 'rb') as fh:
                    cues = M.read_subtitle_bytes(fh.read(), name)['cues']
                r = M.find_sync_parts(cues, act)
                got = {'sound': r, 'describe': M.describe_parts(r, cues),
                       'applied': [[c['start'], c['end']] for c in M.apply_parts(cues, r)],
                       'narrow': M.find_sync_parts(cues, act, {'rangeBlocks': 200})}
                self.same(got, expected, name + ' parts')
        self.assertEqual(len(self.js['parts']['Low.Tide.2026.directors-cut.en.srt']['sound']['parts']), 2)

    def check_sync(self, name, act, expected):
        def read(n):
            with open(os.path.join(SAMPLES, n), 'rb') as fh:
                return M.read_subtitle_bytes(fh.read(), n)
        doc = read(name)
        other = read('Low.Tide.2026.cs.srt' if name == 'Low.Tide.2026.en.srt' else 'Low.Tide.2026.en.srt')
        cues = doc['cues']
        r = M.find_sync(cues, act)
        other_sound = M.find_sync(other['cues'], act)
        got = {
            'sound': r,
            'describe': M.describe_sync(r, cues),
            'applied': [[c['start'], c['end']] for c in M.apply_linear(cues, r['a'], r['b'])],
            'reference': M.find_sync(cues, M.reference_activity(other['cues'])),
            'referenceSynced': M.find_sync(cues, M.reference_activity(M.apply_linear(other['cues'], other_sound['a'], other_sound['b']))),
            'noRatios': M.find_sync(cues, act, {'ratios': False}),
            'shortReach': M.find_sync(cues, act, {'maxShiftMs': 1000}),
            'agreement': M.agreement(act['frames'], cues, 1, 0),
            'check': M.check_cues(M.apply_linear(cues, r['a'], r['b']), 'streaming', {'lang': doc['lang']['code'],
                                                                                       'mediaEnd': len(act['frames']) * 10}),
        }
        self.same(got, expected, name + ' sync')

    @unittest.skipUnless(S.numpy is not None, 'numpy is not installed, so there is only one way to correlate')
    def test_numpy_and_plain_python_give_the_same_sync(self):
        theirs = self.js['speech']['frames']
        act = {'frames': bytearray(int(c) for c in theirs), 'weak': False}
        with open(os.path.join(SAMPLES, 'Low.Tide.2026.cs.srt'), 'rb') as fh:
            cues = M.read_subtitle_bytes(fh.read(), 'cs.srt')['cues']
        try:
            S.USE_NUMPY = False
            plain_python = M.find_sync(cues, act)
        finally:
            S.USE_NUMPY = True
        self.same(plain_python, self.js['sync']['Low.Tide.2026.cs.srt']['sound'], 'plain Python correlation')


if __name__ == '__main__':
    unittest.main()
