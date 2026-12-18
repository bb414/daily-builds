"""Tests for the Python companion: the model, media.py and the command line.

The model tests follow tests/model.test.js (the browser version's tests) and
go further; the command-line tests run each command on copies of the sample
files in a temporary folder. Run with: python3 -m unittest discover -s tests -v
"""

import contextlib
import csv
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

from oncue import cli, disk, folders, media
from oncue import model as M
from oncue import sync as S
from oncue.compat import js_len, js_num, js_regex, js_slice, js_stringify, js_trim, rnd, to_fixed

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, '..')
SAMPLES = os.path.join(ROOT, 'samples')
FFMPEG = shutil.which('ffmpeg')
TRUTH = M.sample_timeline(7)['lines']


def sample_bytes(*parts):
    with open(os.path.join(SAMPLES, *parts), 'rb') as fh:
        return fh.read()


def read(*parts):
    return M.read_subtitle_bytes(sample_bytes(*parts), parts[-1])


def file_bytes(path):
    with open(path, 'rb') as fh:
        return fh.read()


_SOUND = {}


def sound():
    if 'act' not in _SOUND:
        w = M.read_wav(sample_bytes('Low.Tide.2026.wav'))
        _SOUND['act'] = M.speech_activity(w['samples'], w['sampleRate'])
    return _SOUND['act']


class JavaScriptHabits(unittest.TestCase):
    """The helpers that make Python behave as the browser does."""

    def test_rounding_halves_up_and_fixed_decimals_like_tofixed(self):
        self.assertEqual([rnd(0.5), rnd(1.5), rnd(2.5), rnd(-0.5), rnd(-1.5)], [1, 2, 3, 0, -1])
        self.assertEqual([to_fixed(0.25, 1), to_fixed(1.005, 2), to_fixed(2.5, 0), to_fixed(-0.0001, 3), to_fixed(-0.0, 1)],
                         ['0.3', '1.00', '3', '-0.000', '0.0'])
        self.assertEqual(format(0.25, '.1f'), '0.2', 'Python itself rounds half to even, which is why to_fixed exists')

    def test_numbers_print_as_javascript_prints_them(self):
        self.assertEqual([js_num(3.0), js_num(2.47), js_num(1e21), js_num(1e-7), js_num(123456789012345680000.0), js_num(-0.0),
                          js_num(float('inf')), js_num(float('nan'))],
                         ['3', '2.47', '1e+21', '1e-7', '123456789012345680000', '0', 'Infinity', 'NaN'])

    def test_regular_expressions_follow_javascript_rules(self):
        self.assertTrue(js_regex(r'^\s+$').search('\u00a0\ufeff'))
        self.assertFalse(js_regex(r'^\s+$').search('\u0085'))
        self.assertFalse(js_regex(r'^a$').search('a\n'), "'$' is the very end, as in JavaScript")
        self.assertTrue(js_regex(r'^b$', 'm').search('a\u2028b'))
        self.assertTrue(js_regex(r'p\u0159elo\u017eil', 'i').search('P\u0158ELO\u017dIL'))
        self.assertFalse(js_regex(r'\w').search('\u00e9'), '\\w is ASCII only')
        self.assertFalse(js_regex(r'a.b').search('a\rb'))

    def test_lengths_count_utf16_units_where_javascript_does(self):
        smile = '\U0001F600'
        self.assertEqual((len(smile), js_len(smile), js_len('ab' + smile)), (1, 2, 4))
        self.assertEqual(js_slice('a' + smile + 'b', 0, 3), 'a' + smile)
        self.assertEqual(js_trim('\u0085x\u001c'), '\u0085x\u001c')

    def test_json_is_written_as_json_stringify_writes_it(self):
        self.assertEqual(js_stringify({'a': [1.0, 2.5, None], '2': 'x', '1': '\u2028\u0007"'}, 1),
                         '{\n "1": "\u2028\\u0007\\"",\n "2": "x",\n "a": [\n  1,\n  2.5,\n  null\n ]\n}')


class Times(unittest.TestCase):
    def test_times_are_written_and_read_in_every_style(self):
        self.assertEqual(M.fmt_time(3723456, 'srt'), '01:02:03,456')
        self.assertEqual(M.fmt_time(3723456, 'vtt'), '01:02:03.456')
        self.assertEqual(M.fmt_time(3723456, 'ass'), '1:02:03.46')
        self.assertEqual(M.fmt_time(65432, 'lrc'), '01:05.43')
        self.assertEqual(M.fmt_time(-50, 'srt'), '00:00:00,000')
        self.assertEqual(M.fmt_time(61005, 'clock'), '1:01')
        self.assertEqual(M.fmt_time(3723456), '1:02:03.456')
        cases = {'-2.5': -2500, '1:02.5': 62500, '1:02:03,25': 3723250, '1m 2s': 62000, '+800ms': 800, 'banana': None,
                 '\u22121.5': -1500, '2h': 7200000, '90S': 90000, '': None}
        for text, ms in cases.items():
            self.assertEqual(M.parse_time_input(text), ms, text)
        self.assertEqual(M.parse_time_input('00:00:01:12', 25), 1480)
        self.assertEqual(M.fmt_span(2470), '2.47 s')
        self.assertEqual(M.fmt_span(125000), '2 min 5 s')
        self.assertEqual(M.fmt_span(119500), '2 min')
        self.assertEqual(M.fmt_span(-400), '400 ms')


class Encodings(unittest.TestCase):
    def test_utf8_utf16_and_old_windows_code_pages_are_told_apart(self):
        cs = read('Low.Tide.2026.cs.srt')
        self.assertEqual((cs['encoding']['encoding'], cs['encoding']['confidence'], cs['lang']['code']), ('windows-1250', 'likely', 'cs'))
        self.assertTrue(any('Po\u0159\u00e1d je uv\u00e1zan\u00fd' in c['text'] for c in cs['cues']))
        self.assertEqual(read('awkward', 'committee-meeting.teams.vtt')['encoding']['encoding'], 'utf-16le')
        self.assertEqual(read('Low.Tide.2026.en.srt')['encoding']['encoding'], 'utf-8')
        ascii_doc = M.read_subtitle_bytes(b'1\n00:00:01,000 --> 00:00:02,000\nHello\n', 'a.srt')
        self.assertIn('ASCII', ascii_doc['encoding']['label'])
        ru = M.encode_text('1\n00:00:01,000 --> 00:00:02,000\n\u041f\u0440\u0438\u0432\u0435\u0442, \u043a\u0430\u043a \u0434\u0435\u043b\u0430? \u042d\u0442\u043e \u044f.\n', 'windows-1251')
        self.assertEqual(M.read_subtitle_bytes(ru, 'ru.srt')['encoding']['encoding'], 'windows-1251')
        forced = M.read_subtitle_bytes(sample_bytes('Low.Tide.2026.cs.srt'), 'x.srt', {'encoding': 'windows-1252'})
        self.assertEqual(forced['encoding']['encoding'], 'windows-1252')
        self.assertIn('zav\u00f8eno', forced['cues'][0]['text'])

    def test_code_page_tables_are_the_browsers_not_pythons(self):
        self.assertEqual(M.decode_single(b'\x81\x8d', 'windows-1252'), '\u0081\u008d')
        with self.assertRaises(UnicodeDecodeError):
            b'\x81'.decode('cp1252')
        self.assertEqual(M.decode_single(b'\xd2', 'windows-1253'), '\ufffd')

    def test_text_garbled_by_an_earlier_wrong_conversion_is_turned_back(self):
        g = read('awkward', 'garbled-twice.cs.srt')
        self.assertEqual(g['cues'][0]['text'], 'M\u00e1me zav\u0159eno.')
        self.assertTrue(any(w['kind'] == 'mojibake' for w in g['warnings']))
        self.assertEqual(M.fix_mojibake('Nothing wrong here, caf\u00e9.')['lines'], 0)

    def test_saving_in_an_old_code_page_warns_about_letters_it_cannot_hold(self):
        self.assertEqual(M.unencodable('\u0158ekl, \u017ee ano', 'windows-1252'), ['\u0158'])
        self.assertEqual(M.unencodable('\u0158ekl, \u017ee ano', 'windows-1250'), [])
        self.assertEqual(M.encode_text('\u0158\u00ed', 'windows-1250'), bytes([0xD8, 0xED]))
        self.assertEqual(M.encode_text('x', 'utf-8-bom')[0], 0xEF)
        self.assertEqual(M.encode_text('A', 'utf-16le'), bytes([0xFF, 0xFE, 0x41, 0x00]))
        self.assertEqual(M.encode_text('\U0001F600', 'windows-1250'), b'?')


class Readers(unittest.TestCase):
    def test_a_messy_srt_is_read_and_every_oddity_reported(self):
        cs = read('Low.Tide.2026.cs.srt')
        self.assertEqual(len(cs['cues']), 47)
        kinds = [w['kind'] for w in cs['warnings']]
        self.assertIn('dot', kinds)
        self.assertIn('numbers', kinds)
        cut = read('awkward', 'cut-short.srt')
        self.assertEqual(len(cut['cues']), 5)
        self.assertTrue(any(w['kind'] == 'broken-time' for w in cut['warnings']))
        self.assertNotIn('-->', cut['cues'][4]['text'])
        tricky = M.parse_srt('1\n00:00:01,0 --> 00:00:02,5\n{\\an8}<i>Top line</i>\n\n2\n0:00:03.250 --> 0:00:04.000\n1984\nwas a year\n\n'
                             '3\n00:00:05,000 --> 00:00:06,000\n<b>unclosed\n')
        self.assertEqual([(c['start'], c['end'], c['pos'], c['text']) for c in tricky['cues']],
                         [(1000, 2500, 'top', '<i>Top line</i>'), (3250, 4000, '', '1984\nwas a year'), (5000, 6000, '', '<b>unclosed</b>')])

    def test_webvtt_voices_settings_karaoke_and_entities(self):
        teams = read('awkward', 'committee-meeting.teams.vtt')
        self.assertEqual(len(teams['cues']), 8)
        self.assertEqual(teams['cues'][0]['speaker'], 'Priya Shah')
        self.assertEqual(teams['cues'][3]['text'], 'Three fifty. The room hire went up & nobody told us.')
        auto = read('awkward', 'auto-captions.youtube.vtt')
        self.assertEqual(auto['cues'][0]['text'], 'we are closed')
        self.assertTrue(any(w['kind'] == 'karaoke' for w in auto['warnings']))
        top = M.parse_vtt('WEBVTT\n\nNOTE a note\n\nid1\n00:01.000 --> 00:02.000 line:0\nTop\n')
        self.assertEqual((top['cues'][0]['pos'], top['cues'][0]['start'], top['cues'][0]['vtt']['id']), ('top', 1000, 'id1'))

    def test_ass_styles_kept_signs_marked_drawings_and_comments_left_out(self):
        a = read('awkward', 'low-tide.styled.ass')
        self.assertEqual((a['format'], len(a['cues'])), ('ass', 6))
        self.assertTrue(any(c.get('sign') and c['text'] == 'HARBOUR OFFICE' for c in a['cues']))
        radio = next(c for c in a['cues'] if c['style'] == 'Radio')
        self.assertEqual((radio['pos'], radio['text']), ('top', 'Coastguard to all vessels,\nfog expected after midnight.'))
        self.assertEqual(next(c for c in a['cues'] if 'optimistic' in c['text'])['text'], 'The sign is <i>very</i> optimistic.')
        self.assertTrue({'comments', 'drawings', 'signs'} <= {w['kind'] for w in a['warnings']})
        out = M.write_subtitles(M.apply_linear(a['cues'], 1, 1000), 'ass', {}, a['meta'])
        self.assertIn('{\\pos(960,200)\\fs90}HARBOUR OFFICE', out)
        self.assertIn('Style: Radio,Arial', out)
        self.assertEqual(len(M.parse_ass(out)['cues']), 6)

    def test_frame_based_broadcast_and_table_formats(self):
        md = read('awkward', 'low-tide.microdvd.sub')
        self.assertEqual(md['meta']['fps'], 25)
        self.assertEqual(md['cues'][6]['text'], '<i>Coastguard to all vessels,</i>\n<i>fog expected after midnight.</i>')
        assumed = M.read_subtitle_bytes(b'{24}{48}One|Two\n{60}{}Three\n', 'x.sub')
        self.assertTrue(any(w['kind'] == 'fps-assumed' for w in assumed['warnings']))
        self.assertEqual(assumed['cues'][0]['text'], 'One\nTwo')
        self.assertEqual(assumed['cues'][1]['end'], assumed['cues'][1]['start'] + 3000)
        sv = read('awkward', 'low-tide.subviewer.sub')
        self.assertEqual((sv['format'], len(sv['cues'])), ('subviewer', 5))
        tt = read('awkward', 'low-tide.streaming.dfxp')
        self.assertEqual(tt['cues'][0]['start'], TRUTH[0]['start'])
        self.assertEqual((tt['cues'][6]['pos'], tt['cues'][6]['text']), ('top', '<i>Coastguard to all vessels,\nfog expected after midnight.</i>'))
        smi = read('awkward', 'low-tide.two-languages.smi')
        self.assertEqual(len(smi['cues']), 4)
        self.assertTrue(any(w['kind'] == 'languages' for w in smi['warnings']))
        lrc = read('awkward', 'sea-shanty.lrc')
        self.assertEqual(lrc['cues'][0]['start'], 750)
        self.assertEqual(sum(1 for c in lrc['cues'] if 'ferry waits' in c['text']), 2)
        stl = read('awkward', 'broadcast.stl')
        self.assertEqual(stl['cues'][0]['start'], TRUTH[0]['start'] // 1000 * 1000 + rnd((TRUTH[0]['start'] % 1000) / 40) * 40)
        self.assertEqual(stl['cues'][1]['text'], 'The sign says the last ferry\ngoes at ten.')
        self.assertTrue(stl['cues'][2]['text'].endswith('Caf\u00e9?'))
        table = read('awkward', 'script-timings.csv')
        self.assertEqual((len(table['cues']), table['cues'][0]['speaker']), (8, 'Mara'))
        self.assertEqual(table['cues'][0]['start'], rnd(TRUTH[0]['start'] / 40) * 40)
        tr = read('awkward', 'copied-transcript.txt')
        self.assertEqual((tr['format'], len(tr['cues'])), ('transcript', 8))
        self.assertLessEqual(tr['cues'][0]['end'], tr['cues'][1]['start'])

    def test_entities_in_timed_text_paragraphs_are_turned_into_characters(self):
        doc = M.parse_ttml('<tt><body><div><p begin="1s" end="2s">Tom &amp; Jerry</p></div></body></tt>')
        self.assertEqual(doc['cues'][0]['text'], 'Tom & Jerry')
        self.assertEqual(M.decode_entities('&constructor; &amp;'), '&constructor; &')

    def test_files_that_are_not_subtitles_are_refused_with_a_reason(self):
        self.assertIn('web page', read('awkward', 'not-really-subtitles.srt')['why'])
        self.assertIn('empty', read('awkward', 'empty.srt')['why'])
        self.assertIn('pictures', read('awkward', 'dvd-pictures.sub')['why'])
        self.assertTrue(read('awkward', 'subtitles-pack.zip')['zip'])
        self.assertTrue(M.read_subtitle_bytes(sample_bytes('Low.Tide.2026.wav'), 'x.wav')['media'])
        self.assertRegex(M.read_subtitle_bytes(b'just some notes\nnothing timed here\n', 'notes.srt')['why'], re.compile('no times', re.I))
        self.assertIn('PDF', M.read_subtitle_bytes(b'%PDF-1.7', 'a.srt')['why'])


class Zips(unittest.TestCase):
    def test_subtitle_site_archives_open_and_the_zips_made_here_are_valid(self):
        z = M.read_zip(sample_bytes('awkward', 'subtitles-pack.zip'))
        self.assertTrue(z['ok'])
        self.assertEqual([e['name'] for e in z['entries']], ['Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt', 'readme.nfo'])
        en = zlib.decompress(z['entries'][0]['data'], -15)
        self.assertEqual(len(M.read_subtitle_bytes(en, 'a.srt')['cues']), 47)
        self.assertEqual(M.inflate_entry(z['entries'][0]), en)
        made = M.make_zip([{'name': 'a.srt', 'data': M.encode_utf8('hello')}, {'name': '\u010d.txt', 'data': M.encode_utf8('sv\u011bt')}])
        back = M.read_zip(made)
        self.assertEqual([e['name'] for e in back['entries']], ['a.srt', '\u010d.txt'])
        self.assertEqual(M.decode_utf8(back['entries'][1]['data']), 'sv\u011bt')
        self.assertEqual(M.crc32(M.encode_utf8('123456789')), 0xCBF43926)
        self.assertIn('damaged', M.read_zip(made[:40])['why'])
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'made.zip')
            with open(path, 'wb') as fh:
                fh.write(made)
            import zipfile
            with zipfile.ZipFile(path) as zf:
                self.assertEqual(zf.read('\u010d.txt').decode('utf-8'), 'sv\u011bt')
                self.assertIsNone(zf.testzip())


class Writers(unittest.TestCase):
    def test_every_writer_round_trips_through_its_own_reader(self):
        src = read('Low.Tide.2026.en.srt')['cues']
        for fmt in ('srt', 'vtt', 'ass', 'sbv', 'ttml', 'subviewer', 'smi'):
            with self.subTest(fmt=fmt):
                back = M.read_subtitle_bytes(M.encode_utf8(M.write_subtitles(src, fmt, {'lang': 'en'})), 'x.' + M.OUTPUTS[fmt]['ext'])
                self.assertTrue(back['ok'])
                self.assertEqual(len(back['cues']), len(src))
                tol = 5 if fmt in ('ass', 'subviewer') else 0
                for c, s in zip(back['cues'], src):
                    self.assertLessEqual(abs(c['start'] - s['start']), tol)
                    self.assertEqual(M.plain(c['text']), M.plain(s['text']))
        sub = M.read_subtitle_bytes(M.encode_utf8(M.write_subtitles(src, 'sub', {'fps': 25})), 'x.sub')
        self.assertEqual(sub['meta']['fps'], 25)
        self.assertTrue(all(abs(c['start'] - s['start']) <= 20 for c, s in zip(sub['cues'], src)))
        self.assertTrue(M.write_subtitles(src, 'csv', {}).startswith('number,start,end'))
        self.assertTrue(M.write_subtitles(src, 'txt', {'stamps': True}).startswith('[0:07] We\u2019re closed.'))
        self.assertIn('\r\n', M.write_subtitles(src, 'srt', {'crlf': True}))
        with self.assertRaises(ValueError):
            M.write_subtitles(src, 'docx')

    def test_the_spreadsheet_rounds_reading_speeds_as_the_browser_does(self):
        cue = {'start': 0, 'end': 4000, 'text': 'x' * 41, 'speaker': '', 'pos': '', 'style': ''}
        row = M.write_subtitles([cue], 'csv').split('\n')[1].split(',')
        self.assertEqual(row[6], '10.3', '10.25 characters a second is a tie, and toFixed rounds it up')

    def test_file_names_follow_the_film_so_players_pick_them_up(self):
        self.assertEqual(M.output_name('Low.Tide.2026.cs.srt', 'srt', {'lang': 'cs'}), 'Low.Tide.2026.cs.srt')
        self.assertEqual(M.output_name('Low.Tide.2026.cs.srt', 'vtt', {'lang': 'cs', 'videoName': 'Low Tide (2026).mp4'}), 'Low Tide (2026).cs.vtt')
        self.assertEqual(M.output_name('episode.srt', 'ass', {}), 'episode.ass')
        self.assertEqual(M.output_name('subs.en.forced.srt', 'srt', {'lang': 'en'}), 'subs.en.srt')
        self.assertEqual(M.output_name('Mad.Max.srt', 'srt', {'lang': 'en'}), 'Mad.Max.en.srt')
        self.assertEqual(M.output_name('the.end.srt', 'srt', {}), 'the.end.srt')
        self.assertEqual(M.output_name('Film.cze.srt', 'srt', {'lang': 'cs'}), 'Film.cs.srt')


class ChecksAndFixes(unittest.TestCase):
    def test_checks_find_what_the_sample_file_gets_wrong(self):
        en = read('Low.Tide.2026.en.srt')
        chk = M.check_cues(en['cues'], 'streaming', {'lang': 'en'})
        self.assertEqual(chk['counts'], {'fast': 2, 'short': 1, 'long_line': 5, 'hi': 3, 'gap': 1, 'overlap': 1, 'ocr': 2, 'lines': 1, 'ad': 1})
        relaxed = M.check_cues(en['cues'], 'relaxed', {'lang': 'en'})
        self.assertTrue(not relaxed['counts'].get('lines') and relaxed['counts']['long_line'] < 5 and not relaxed['counts'].get('gap'))
        late = M.check_cues(en['cues'], 'streaming', {'lang': 'en', 'mediaEnd': 60000})
        self.assertEqual(late['counts']['late'], sum(1 for c in en['cues'] if c['start'] > 60000))

    def test_fixes_mend_the_sample_and_leave_nothing_worse(self):
        en = read('Low.Tide.2026.en.srt')
        fixed = M.fix_cues(en['cues'], 'streaming', M.FIX_DEFAULTS, 'en')
        self.assertTrue({'ad', 'ocr', 'reflow', 'overlap', 'gap'} <= {entry['kind'] for entry in fixed['log']})
        self.assertEqual(len(fixed['cues']), len(en['cues']) - 1)
        after = M.check_cues(fixed['cues'], 'streaming', {'lang': 'en'})['counts']
        self.assertFalse(any(after.get(k) for k in ('overlap', 'gap', 'ad', 'ocr')))
        self.assertLess(after.get('long_line', 0), 5)
        self.assertTrue(any(re.search('I.m starting', c['text']) for c in fixed['cues']))
        self.assertTrue(any('He will want' in c['text'] for c in fixed['cues']))
        for a, b in zip(fixed['cues'], fixed['cues'][1:]):
            self.assertGreaterEqual(b['start'], a['end'])
        split = M.fix_cues(en['cues'], 'streaming', dict(M.FIX_DEFAULTS, split=True), 'en')
        self.assertTrue(any(entry['kind'] == 'split' for entry in split['log']))
        self.assertEqual(M.hi_remove('[DOOR SLAMS]')['text'], '')
        self.assertEqual(M.hi_remove('MARA: (SIGHS) Fine.')['text'], 'Fine.')
        self.assertEqual(M.ocr_fix("l'm sure he wiII.")['text'], "I'm sure he will.")
        self.assertEqual(M.ocr_fix('lt is.', 'cs')['count'], 0)
        self.assertEqual(M.reflow('Does the tide decide when the ferry leaves?', 42, 2)['text'], 'Does the tide decide\nwhen the ferry leaves?')

    def test_the_input_cues_are_never_changed(self):
        en = read('Low.Tide.2026.en.srt')
        before = json.dumps(en['cues'])
        M.fix_cues(en['cues'], 'tv', dict(M.FIX_DEFAULTS, split=True, removeHI=True), 'en')
        M.apply_linear(en['cues'], 1.04, 500)
        M.write_subtitles(en['cues'], 'vtt', {'speakers': True})
        self.assertEqual(json.dumps(en['cues']), before)


class SpeechAndSync(unittest.TestCase):
    def test_the_speech_finder_hears_the_samples_voices(self):
        act = sound()
        self.assertTrue(0.4 < act['speechShare'] < 0.7)
        self.assertFalse(act['weak'])
        spoken = [{'start': line['start'], 'end': line['end'], 'text': 'x'} for line in TRUTH if line['who'] != 'H']
        pres = M.presence_frames(spoken, 1, 0, len(act['frames']))
        speech = sum(act['frames'])
        both = sum(1 for f, p in zip(act['frames'], pres) if f and p)
        self.assertGreater(both / speech, 0.85)

    def test_sync_finds_the_english_file_late_and_puts_every_line_within_100_ms(self):
        en = read('Low.Tide.2026.en.srt')
        r = M.find_sync(en['cues'], sound())
        self.assertEqual((r['a'], r['confidence']), (1, 'high'))
        fixed = M.apply_linear(en['cues'], r['a'], r['b'])
        for line, cue in zip(TRUTH, fixed):
            self.assertLessEqual(abs(cue['start'] - line['start']), 100)
        self.assertGreater(r['agreementAfter'], r['agreementBefore'] + 0.15)
        self.assertRegex(M.describe_sync(r, en['cues']), r'^Every line was 2\.\d+ s late\.$')

    def test_sync_spots_the_frame_rate_drift_in_the_czech_file(self):
        cs = read('Low.Tide.2026.cs.srt')
        r = M.find_sync(cs['cues'], sound())
        self.assertAlmostEqual(r['a'], M.fps_ratio(25, 23.976), places=9)
        self.assertEqual(r['fps']['from'], 25)
        fixed = M.apply_linear(cs['cues'], r['a'], r['b'])
        for line, cue in zip(TRUTH, fixed):
            self.assertLessEqual(abs(cue['start'] - line['start']), 150)
        en = read('Low.Tide.2026.en.srt')
        en_fixed = M.apply_linear(en['cues'], 1, M.find_sync(en['cues'], sound())['b'])
        r2 = M.find_sync(cs['cues'], M.reference_activity(en_fixed))
        self.assertAlmostEqual(r2['a'], r['a'], places=9)
        self.assertLessEqual(abs(r2['b'] - r['b']), 150)
        self.assertGreater(r2['agreementAfter'], 0.9)

    def test_sync_admits_when_there_is_nothing_to_go_on(self):
        silence = M.speech_activity([0.0] * (8000 * 20), 8000)
        self.assertTrue(silence['weak'])
        self.assertEqual(M.find_sync(read('Low.Tide.2026.en.srt')['cues'][:5], silence)['confidence'], 'low')
        self.assertFalse(M.find_sync([], sound())['ok'])

    def test_two_lines_heard_by_ear_set_offset_and_speed(self):
        tp = M.two_point({'was': 10000, 'now': 12000}, {'was': 110000, 'now': 116280})
        self.assertAlmostEqual(tp['a'], 1.0428, places=4)
        self.assertEqual(rnd(tp['a'] * 10000 + tp['b']), 12000)
        self.assertIsNone(M.two_point({'was': 5, 'now': 1}, {'was': 5, 'now': 2}))
        self.assertEqual(M.describe_ratio(M.fps_ratio(25, 23.976))['from'], 25)
        self.assertIsNone(M.describe_ratio(1.013))

    def test_the_speech_meter_gives_the_same_frames_fed_in_pieces(self):
        w = M.read_wav(sample_bytes('Low.Tide.2026.wav'))
        meter = M.SpeechMeter(8000)
        samples = w['samples']
        for i in range(0, len(samples), 12345):
            meter.feed(samples[i:i + 12345])
        self.assertEqual(meter.result()['frames'], sound()['frames'])

    def test_plain_python_and_numpy_correlate_alike(self):
        xs = [((i * 7) % 21) - 10 for i in range(300)]
        ys = [((i * 5) % 21) - 10 for i in range(250)]
        saved = S.USE_NUMPY
        try:
            S.USE_NUMPY = False
            plain = S.cross_correlate(xs, ys, 120)
            if S.numpy is not None:
                S.USE_NUMPY = True
                self.assertEqual(S.cross_correlate(xs, ys, 120), plain)
        finally:
            S.USE_NUMPY = saved
        for lag in (-120, -3, 0, 7, 120):
            self.assertEqual(plain[lag], sum(xs[k + lag] * ys[k] for k in range(len(ys)) if 0 <= k + lag < len(xs)))


class SoundFiles(unittest.TestCase):
    def test_wav_files_are_read_and_resampled_to_8k(self):
        w = M.read_wav(sample_bytes('Low.Tide.2026.wav'))
        self.assertEqual((w['sampleRate'], w['channels']), (8000, 1))
        import math
        up = [math.sin(i / 10) for i in range(44100)]
        self.assertEqual(len(M.downsample_to_8k(up, 44100)), 8000)
        self.assertIsNone(M.read_wav(b'not a wav'))

    def test_the_sample_film_is_made_again_byte_for_byte(self):
        audio = M.sample_audio(7)
        self.assertEqual(M.write_wav(audio['pcm'], audio['sampleRate']), sample_bytes('Low.Tide.2026.wav'))
        files = M.sample_files(7)
        self.assertEqual(M.encode_utf8(files['english']['text']), sample_bytes('Low.Tide.2026.en.srt'))
        self.assertEqual(M.encode_text(files['czech']['text'], 'windows-1250'), sample_bytes('Low.Tide.2026.cs.srt'))

    def test_a_large_wav_streams_to_the_same_samples(self):
        import math
        rate, frames = 44100, 44100 * 3
        pcm = bytearray()
        for i in range(frames):
            pcm += struct.pack('<hh', int(12000 * math.sin(i / 7)), int(9000 * math.sin(i / 13)))
        head = struct.pack('<4sI4s4sIHHIIHH', b'RIFF', 36 + len(pcm), b'WAVE', b'fmt ', 16, 1, 2, rate, rate * 4, 4, 16)
        data = head + b'data' + struct.pack('<I', len(pcm)) + bytes(pcm)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, 'long.wav')
            with open(path, 'wb') as fh:
                fh.write(data)
            streamed = list(media.read_samples(path, ffmpeg=None))
        w = M.read_wav(data)
        self.assertEqual(streamed, M.downsample_to_8k(w['samples'], w['sampleRate']))


class Projects(unittest.TestCase):
    def test_a_project_file_saves_and_reopens_every_file(self):
        en = read('Low.Tide.2026.en.srt')
        text = M.project_file({'files': [dict(en, original=en['cues'], history=[])], 'settings': {'preset': 'tv'}})
        back = M.read_project(text)
        self.assertTrue(back['ok'])
        self.assertEqual(len(back['files'][0]['cues']), 47)
        self.assertEqual(back['settings']['preset'], 'tv')
        self.assertFalse(M.read_project('{"app":"Something else"}')['ok'])
        self.assertFalse(M.read_project('not json')['ok'])


@contextlib.contextmanager
def in_folder():
    with tempfile.TemporaryDirectory(prefix='oncue-test-') as tmp:
        for name in ('Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt', 'Low.Tide.2026.wav'):
            shutil.copy(os.path.join(SAMPLES, name), tmp)
        shutil.copy(os.path.join(SAMPLES, 'awkward', 'empty.srt'), tmp)
        yield tmp


def run(*argv):
    """Run a command in this process; returns (exit status, what it printed)."""
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        code = cli.main(list(argv))
    return code, buf.getvalue()


def doc_at(path):
    with open(path, 'rb') as fh:
        return M.read_subtitle_bytes(fh.read(), os.path.basename(path))


class CommandLine(unittest.TestCase):
    def test_help_is_there_for_every_command(self):
        done = subprocess.run([sys.executable, '-m', 'oncue', '--help'], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0)
        for command in ('info', 'convert', 'shift', 'fps', 'sync', 'check', 'fix', 'season', 'watch', 'mux'):
            self.assertIn(command, done.stdout)
        with self.assertRaises(SystemExit):
            with contextlib.redirect_stdout(io.StringIO()):
                cli.main(['season', '--help'])

    def test_sync_splits_a_file_made_for_another_cut_into_parts(self):
        with in_folder() as tmp:
            for name in ('Low.Tide.2026.directors-cut.en.srt', 'Low.Tide.2026.wav'):
                shutil.copy(os.path.join(SAMPLES, name), tmp)
            src, wav = os.path.join(tmp, 'Low.Tide.2026.directors-cut.en.srt'), os.path.join(tmp, 'Low.Tide.2026.wav')
            code, out = run('sync', src, '--to', wav)
            self.assertEqual(code, 0, out)
            self.assertIn('in 2 parts (made for a different cut): Lines 1 to 21: 1.1 s late; Lines 22 to 46: 10.8 s late.', out)
            with open(os.path.join(tmp, 'Low.Tide.2026.directors-cut.en.synced.srt'), 'rb') as fh:
                synced = M.read_subtitle_bytes(fh.read(), 'x.srt')['cues']
            truth = M.sample_timeline(7)['lines']
            self.assertTrue(all(abs(c['start'] - t['start']) <= 250 for c, t in zip(synced, truth)))
            code, out = run('sync', src, '--to', wav, '--parts', 'off', '--force')
            self.assertNotIn('parts', out)

    def test_caption_times_a_script_and_unroll_mends_rolling_captions(self):
        with in_folder() as tmp:
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.script.txt'), tmp)
            shutil.copy(os.path.join(SAMPLES, 'awkward', 'auto-captions.youtube.vtt'), tmp)
            code, out = run('caption', os.path.join(tmp, 'Low.Tide.2026.script.txt'), '--to', os.path.join(tmp, 'Low.Tide.2026.wav'), '--preset', 'streaming')
            self.assertEqual(code, 0, out)
            self.assertIn('49 captions cut from Low.Tide.2026.script.txt and timed to the talking', out)
            with open(os.path.join(tmp, 'Low.Tide.2026.en.captions.srt'), 'rb') as fh:
                made = M.read_subtitle_bytes(fh.read(), 'x.srt')
            self.assertEqual(made['cues'][0]['text'], 'We\u2019re closed.')
            self.assertLess(abs(made['cues'][0]['start'] - 5400), 400)
            code, out = run('caption', os.path.join(tmp, 'Low.Tide.2026.script.txt'), '--out', os.path.join(tmp, 'flat.srt'))
            self.assertEqual(code, 0, out)
            self.assertIn('laid out at reading pace', out)
            code, out = run('unroll', os.path.join(tmp, 'auto-captions.youtube.vtt'))
            self.assertEqual(code, 0, out)
            self.assertIn('4 rolling captions became 3 whole lines', out)
            code, out = run('unroll', os.path.join(tmp, 'Low.Tide.2026.en.srt'))
            self.assertIn('nothing to unroll', out)

    def test_pair_writes_two_languages_in_one(self):
        with in_folder() as tmp:
            en, cs = os.path.join(tmp, 'Low.Tide.2026.en.srt'), os.path.join(tmp, 'Low.Tide.2026.cs.srt')
            code, out = run('pair', en, cs)
            self.assertEqual(code, 0, out)
            self.assertIn('46 lines paired.', out)
            self.assertIn('made for a 25 frames-a-second release', out)
            with open(os.path.join(tmp, 'Low.Tide.2026.en-cs.srt'), encoding='utf-8') as fh:
                dual = fh.read()
            self.assertIn('We\u2019re closed.\n<i>M\u00e1me zav\u0159eno.</i>', dual)
            for to, ext in (('ass', '.ass'), ('html', '.study.html'), ('csv', '.csv')):
                code, out = run('pair', en, cs, '--to', to, '--layout', 'top')
                self.assertEqual(code, 0, out)
                self.assertTrue(os.path.exists(os.path.join(tmp, 'Low.Tide.2026.en-cs' + ext)))
            code, out = run('pair', en, cs)
            self.assertEqual(code, 1)
            self.assertIn('already exists', out)

    def test_mux_refuses_subtitles_named_as_the_film(self):
        with in_folder() as tmp:
            srt = os.path.join(tmp, 'Low.Tide.2026.en.srt')
            code, out = run('mux', srt, srt)
            self.assertEqual(code, 1)
            self.assertIn('is not a film or recording', out)

    def test_info_says_what_was_read_and_why_a_file_was_not(self):
        with in_folder() as tmp:
            code, out = run('info', os.path.join(tmp, 'empty.srt'), os.path.join(tmp, 'Low.Tide.2026.cs.srt'), os.path.join(SAMPLES, 'awkward', 'subtitles-pack.zip'))
        self.assertEqual(code, 1)
        self.assertIn('empty.srt: not read. The file is empty.', out)
        self.assertIn('Central European (Windows-1250) (very likely)', out)
        self.assertIn('in Czech', out)
        self.assertIn('7 times were written with a full stop instead of a comma', out)
        self.assertIn('subtitles-pack.zip \u203a Low.Tide.2026.en.srt', out)
        self.assertNotIn('readme.nfo', out)

    def test_convert_writes_the_new_format_and_never_overwrites(self):
        with in_folder() as tmp:
            src = os.path.join(tmp, 'Low.Tide.2026.cs.srt')
            out_dir = os.path.join(tmp, 'out')
            code, out = run('convert', src, '--to', 'vtt', '--out', out_dir)
            self.assertEqual(code, 0, out)
            vtt = os.path.join(out_dir, 'Low.Tide.2026.cs.vtt')
            with open(vtt, encoding='utf-8') as fh:
                written = fh.read()
            doc = doc_at(src)
            self.assertEqual(written, M.write_subtitles(doc['cues'], 'vtt', {'lang': 'cs', 'fps': 23.976, 'title': 'Low.Tide.2026.cs', 'stamps': True}, doc['meta']))
            code, out = run('convert', src, '--to', 'srt')
            self.assertEqual(code, 0)
            again = os.path.join(tmp, 'Low.Tide.2026.cs.converted.srt')
            with open(again, 'rb') as fh:
                self.assertIn('Po\u0159\u00e1d je uv\u00e1zan\u00fd', fh.read().decode('utf-8'))
            self.assertEqual(sample_bytes('Low.Tide.2026.cs.srt'), file_bytes(src), 'the original is untouched')
            code, out = run('convert', src, '--to', 'srt')
            self.assertEqual(code, 0, out)
            self.assertTrue(os.path.exists(os.path.join(tmp, 'Low.Tide.2026.cs.converted-2.srt')), 'a taken name gets a number, never overwritten')
            code, out = run('convert', src, '--to', 'srt', '--encoding', 'windows-1252', '--crlf', '--force')
            self.assertEqual(code, 0)
            self.assertIn('has no room for', out)
            with open(again, 'rb') as fh:
                raw = fh.read()
            self.assertIn(b'\r\n', raw)
            self.assertIn(b'?', raw)

    def test_shift_and_frame_rate_change(self):
        with in_folder() as tmp:
            src = os.path.join(tmp, 'Low.Tide.2026.en.srt')
            code, out = run('shift', src, '--by=-2.4')
            self.assertEqual(code, 0, out)
            self.assertIn('moved earlier by 2.4 s', out)
            moved = doc_at(os.path.join(tmp, 'Low.Tide.2026.en.shifted.srt'))['cues']
            original = doc_at(src)['cues']
            self.assertEqual([c['start'] for c in moved], [c['start'] - 2400 for c in original])
            code, out = run('shift', src, '--by', 'banana')
            self.assertEqual(code, 2)
            self.assertIn('not understood', out)
            code, out = run('shift', src, '--by', '1:02.5', '--out', os.path.join(tmp, 'later.vtt'), '--format', 'vtt')
            self.assertEqual(doc_at(os.path.join(tmp, 'later.vtt'))['cues'][0]['start'], original[0]['start'] + 62500)
            cs = os.path.join(tmp, 'Low.Tide.2026.cs.srt')
            code, out = run('fps', cs, '--from', '25', '--to', '23.976')
            self.assertEqual(code, 0, out)
            self.assertIn('made for a 25 frames-a-second release', out)
            ratio = M.fps_ratio(25, 23.976)
            retimed = doc_at(os.path.join(tmp, 'Low.Tide.2026.cs.retimed.srt'))['cues']
            self.assertEqual([c['start'] for c in retimed], [rnd(ratio * c['start']) for c in doc_at(cs)['cues']])

    def test_sync_to_the_sound_and_to_another_subtitle_file(self):
        with in_folder() as tmp:
            en, cs, wav = (os.path.join(tmp, n) for n in ('Low.Tide.2026.en.srt', 'Low.Tide.2026.cs.srt', 'Low.Tide.2026.wav'))
            code, out = run('sync', en, '--to', wav)
            self.assertEqual(code, 0, out)
            self.assertIn('Every line was 2.47 s late.', out)
            self.assertIn('Confidence: high', out)
            self.assertRegex(out, r'Agreement with the sound: \d+% before, \d+% after')
            synced = doc_at(os.path.join(tmp, 'Low.Tide.2026.en.synced.srt'))['cues']
            for line, cue in zip(TRUTH, synced):
                self.assertLessEqual(abs(cue['start'] - line['start']), 100)
            code, out = run('sync', cs, '--to', os.path.join(tmp, 'Low.Tide.2026.en.synced.srt'), '--out', os.path.join(tmp, 'cs.srt'))
            self.assertEqual(code, 0, out)
            self.assertIn('the file was made for a 25 frames-a-second release', out)
            for line, cue in zip(TRUTH, doc_at(os.path.join(tmp, 'cs.srt'))['cues']):
                self.assertLessEqual(abs(cue['start'] - line['start']), 250)
            code, out = run('sync', en, '--to', os.path.join(tmp, 'empty.srt'))
            self.assertEqual(code, 1)
            self.assertIn('The file is empty.', out)

    def test_check_is_a_gate_for_uploads(self):
        with in_folder() as tmp:
            en = os.path.join(tmp, 'Low.Tide.2026.en.srt')
            csv_path, html_path = os.path.join(tmp, 'problems.csv'), os.path.join(tmp, 'check.html')
            code, out = run('check', en, os.path.join(tmp, 'empty.srt'), '--csv', csv_path, '--report', html_path)
            self.assertEqual(code, 1)
            self.assertIn('12 lines of 47 need a look.', out)
            self.assertIn('empty.srt: not read.', out)
            with open(csv_path, encoding='utf-8-sig', newline='') as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(rows[0], ['file', 'line', 'start', 'end', 'kind', 'problem', 'severity', 'detail', 'text'])
            self.assertEqual(len(rows) - 1, sum(M.check_cues(doc_at(en)['cues'], 'streaming', {'lang': 'en'})['counts'].values()))
            with open(html_path, encoding='utf-8') as fh:
                page = fh.read()
            self.assert_self_contained(page)
            self.assertIn('Not ready', page)
            clean = os.path.join(tmp, 'clean.srt')
            with open(clean, 'w', encoding='utf-8') as fh:
                fh.write('1\n00:00:01,000 --> 00:00:03,500\nA calm and easy line.\n\n2\n00:00:04,000 --> 00:00:06,000\nAnd another one.\n')
            code, out = run('check', clean, '--preset', 'tv')
            self.assertEqual(code, 0, out)
            self.assertIn('Every line reads well at this pace.', out)

    def assert_self_contained(self, page):
        self.assertTrue(page.startswith('<!doctype html>'))
        for outside in ('src=', 'href=', '@import', 'url(', 'http://', 'https://', '<script'):
            self.assertNotIn(outside, page)
        self.assertNotIn('\u2014', page)

    def test_fix_mends_and_saves_beside_the_original(self):
        with in_folder() as tmp:
            en = os.path.join(tmp, 'Low.Tide.2026.en.srt')
            code, out = run('fix', en, '--split', '--remove-hi')
            self.assertEqual(code, 0, out)
            self.assertIn('adverts or credits taken out 1', out)
            fixed = doc_at(os.path.join(tmp, 'Low.Tide.2026.en.fixed.srt'))
            counts = M.check_cues(fixed['cues'], 'streaming', {'lang': 'en'})['counts']
            self.assertFalse(counts.get('overlap') or counts.get('ad') or counts.get('hi'))
            self.assertFalse(any('[' in c['text'] for c in fixed['cues']))
            code, out = run('fix', en, '--keep-ads', '--out', os.path.join(tmp, 'mended'))
            self.assertEqual(code, 0, out)
            kept = doc_at(os.path.join(tmp, 'mended', 'Low.Tide.2026.en.srt'))
            self.assertTrue(any('Nightjar' in c['text'] for c in kept['cues']))

    def make_season(self, tmp):
        show = os.path.join(tmp, 'Low Tide')
        os.makedirs(os.path.join(show, 'Season 1'))
        os.makedirs(os.path.join(show, 'subs'))
        wav = os.path.join(SAMPLES, 'Low.Tide.2026.wav')
        shutil.copy(wav, os.path.join(show, 'Season 1', 'Low Tide S01E01.wav'))
        shutil.copy(wav, os.path.join(show, 'Season 1', 'Low Tide S01E02.wav'))
        shutil.copy(wav, os.path.join(show, 'Season 1', 'Low Tide S01E04.wav'))
        shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), os.path.join(show, 'subs', 'low.tide.1x01.en.srt'))
        shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.cs.srt'), os.path.join(show, 'subs', 'Low Tide - S01E02.srt'))
        shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), os.path.join(show, 'subs', 'Low Tide S01E03.srt'))
        shutil.copy(os.path.join(SAMPLES, 'awkward', 'empty.srt'), os.path.join(show, 'subs', 'notes.srt'))
        return show

    def test_season_matches_syncs_and_reports(self):
        with tempfile.TemporaryDirectory(prefix='oncue-season-') as tmp:
            show = self.make_season(tmp)
            html_path = os.path.join(tmp, 'season.html')
            code, out = run('season', tmp, '--report', html_path)
            self.assertEqual(code, 0, out)
            first = os.path.join(show, 'Season 1', 'Low Tide S01E01.en.srt')
            second = os.path.join(show, 'Season 1', 'Low Tide S01E02.cs.srt')
            for line, cue in zip(TRUTH, doc_at(first)['cues']):
                self.assertLessEqual(abs(cue['start'] - line['start']), 100)
            for line, cue in zip(TRUTH, doc_at(second)['cues']):
                self.assertLessEqual(abs(cue['start'] - line['start']), 150)
            self.assertIn('no film with episode S01E03 was found', out)
            self.assertIn('Low Tide S01E04.wav: not matched: no subtitle file matched it.', out)
            self.assertIn('notes.srt: not matched', out)
            with open(html_path, encoding='utf-8') as fh:
                page = fh.read()
            CommandLine.assert_self_contained(self, page)
            for expected in ('Low Tide S01E01.en.srt', 'Every line was 2.47 s late.', 'made for a 25 frames-a-second release',
                             'high', 'no film with episode S01E03 was found', 'Season sync report'):
                self.assertIn(expected, page)
            before = {p: file_bytes(p) for p in (first, second)}
            code, out = run('season', tmp)
            self.assertEqual(code, 0, out)
            self.assertIn('already exists (use --force to replace it)', out)
            self.assertIn('left alone', out)
            self.assertEqual({p: file_bytes(p) for p in (first, second)}, before)
            self.assertEqual(sorted(os.listdir(os.path.join(show, 'Season 1'))),
                             ['Low Tide S01E01.en.srt', 'Low Tide S01E01.wav', 'Low Tide S01E02.cs.srt', 'Low Tide S01E02.wav', 'Low Tide S01E04.wav'])
            with open(first, 'w', encoding='utf-8') as fh:
                fh.write('1\n00:00:01,000 --> 00:00:02,000\nChanged by hand\n')
            code, out = run('season', tmp, '--force', '--to', 'srt')
            # the one hand-made line cannot be matched to the talking, which counts as a failure
            self.assertEqual(code, 1, out)
            self.assertIn('no clear match, so nothing was written', out)
            self.assertEqual(len(doc_at(first)['cues']), 47, 'with --force the file is made again from the download')

    def test_season_keeps_an_original_already_named_for_its_film(self):
        with tempfile.TemporaryDirectory(prefix='oncue-season-') as tmp:
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.wav'), os.path.join(tmp, 'Low.Tide.S01E01.wav'))
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), os.path.join(tmp, 'Low.Tide.S01E01.en.srt'))
            for attempt in range(2):
                code, out = run('season', tmp)
                self.assertEqual(code, 0, out)
            self.assertEqual(file_bytes(os.path.join(tmp, 'Low.Tide.S01E01.en.srt')), sample_bytes('Low.Tide.2026.en.srt'))
            self.assertIn('Low.Tide.S01E01.en.synced.srt: not matched: made by an earlier run, so left alone.', out)
            self.assertEqual(sorted(os.listdir(tmp)), ['Low.Tide.S01E01.en.srt', 'Low.Tide.S01E01.en.synced.srt', 'Low.Tide.S01E01.wav'])

    def test_season_run_again_makes_nothing_new(self):
        with tempfile.TemporaryDirectory(prefix='oncue-season-') as tmp:
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.wav'), os.path.join(tmp, 'Show.S01E01.wav'))
            for name in ('one.S01E01.en.srt', 'two.S01E01.en.srt'):
                shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), os.path.join(tmp, name))
            run('season', tmp)
            after_first = sorted(os.listdir(tmp))
            self.assertIn('Show.S01E01.en-2.srt', after_first)
            for attempt in range(2):
                run('season', tmp)
            self.assertEqual(sorted(os.listdir(tmp)), after_first)
            # a file that does not match leaves the episode's name to one that does
            os.remove(os.path.join(tmp, 'Show.S01E01.en-2.srt'))
            os.remove(os.path.join(tmp, 'Show.S01E01.en.srt'))
            shutil.copy(os.path.join(SAMPLES, 'awkward', 'low-tide.styled.ass'), os.path.join(tmp, 'one.S01E01.en.ass'))
            os.remove(os.path.join(tmp, 'one.S01E01.en.srt'))
            code, out = run('season', tmp)
            self.assertIn('no clear match', out)
            self.assertIn('Show.S01E01.en.srt', os.listdir(tmp))
            self.assertNotIn('Show.S01E01.en-2.srt', os.listdir(tmp))
            # a sequel is a film of its own, not an earlier run's copy
            for name in ('Paddington.srt', 'Paddington-2.srt'):
                open(os.path.join(tmp, name), 'w').close()
            self.assertFalse(folders.made_here(os.path.join(tmp, 'Paddington-2.srt')))
            shutil.copy(os.path.join(tmp, 'two.S01E01.en.srt'), os.path.join(tmp, 'one.S01E01.en.srt'))
            # a download that only has "synced" in its name is still used
            os.remove(os.path.join(tmp, 'two.S01E01.en.srt'))
            os.rename(os.path.join(tmp, 'one.S01E01.en.srt'), os.path.join(tmp, 'one.S01E01.en.synced.srt'))
            self.assertFalse(folders.made_here(os.path.join(tmp, 'one.S01E01.en.synced.srt')))

    def test_a_weak_match_is_saved_only_when_asked(self):
        with in_folder() as tmp:
            src = os.path.join(tmp, 'low-tide.styled.ass')
            shutil.copy(os.path.join(SAMPLES, 'awkward', 'low-tide.styled.ass'), src)
            code, out = run('sync', src, '--to', os.path.join(tmp, 'Low.Tide.2026.wav'))
            self.assertEqual(code, 1, out)
            self.assertIn('No clear match', out)
            self.assertFalse(any('synced' in n for n in os.listdir(tmp)))
            code, out = run('sync', src, '--to', os.path.join(tmp, 'Low.Tide.2026.wav'), '--anyway')
            self.assertEqual(code, 0, out)

    def test_speaker_names_survive_a_change_of_format(self):
        with tempfile.TemporaryDirectory(prefix='oncue-speakers-') as tmp:
            src = os.path.join(tmp, 'meeting.vtt')
            with open(src, 'w', encoding='utf-8') as fh:
                fh.write('WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n<v Zo\u00eb>Good evening.\n')
            code, out = run('convert', src, '--to', 'srt', '--out', os.path.join(tmp, 'with'))
            self.assertEqual(code, 0, out)
            code, out = run('convert', src, '--to', 'srt', '--no-speakers', '--out', os.path.join(tmp, 'without'))
            self.assertEqual(code, 0, out)
            texts = [doc_at(os.path.join(tmp, d, os.listdir(os.path.join(tmp, d))[0]))['cues'][0]['text'] for d in ('with', 'without')]
            self.assertEqual(texts, ['Zo\u00eb: Good evening.', 'Good evening.'])

    def test_episode_codes_and_names_decide_the_matches(self):
        films = ['/x/Show S01E02.mkv', '/x/Other Show S01E02.mkv', '/x/Film (2026).mp4', '/y/Show.S02E01.mkv']
        self.assertEqual(folders.match_film('/s/Show.1x02.en.srt', films)[0], '/x/Show S01E02.mkv')
        self.assertEqual(folders.match_film('/s/other.show.s01e02.srt', films)[0], '/x/Other Show S01E02.mkv')
        film, why = folders.match_film('/s/1x02.srt', films)
        self.assertIsNone(film)
        self.assertIn('several films have episode S01E02', why)
        self.assertEqual(folders.match_film('/x/Film (2026).cs.srt', films)[0], '/x/Film (2026).mp4')
        self.assertEqual(folders.match_film('/z/film.2026.srt', films)[0], '/x/Film (2026).mp4')
        self.assertEqual(folders.match_film('/m/Mad.Max.srt', ['/m/Mad.Max.mkv', '/m/Mad.mkv'])[0], '/m/Mad.Max.mkv')
        self.assertEqual(disk.name_for('Mad.Max.srt', 'vtt', 'en'), 'Mad.Max.en.vtt')
        self.assertEqual(disk.name_for('Film.pt-BR.sdh.srt', 'srt', 'pt'), 'Film.pt.srt')
        self.assertIsNone(folders.episode_code('Film.1920x1080.mkv'))
        self.assertEqual(folders.episode_code('Show - 2x05 - Title.srt')[:2], (2, 5))

    def test_watching_a_downloads_folder(self):
        with tempfile.TemporaryDirectory(prefix='oncue-watch-') as tmp:
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), os.path.join(tmp, 'here-before.srt'))
            watcher = folders.Watcher(tmp)
            self.assertEqual(watcher.poll(), [])
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.wav'), tmp)
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.cs.srt'), tmp)
            shutil.copy(os.path.join(SAMPLES, 'awkward', 'garbled-twice.cs.srt'), tmp)
            shutil.copy(os.path.join(SAMPLES, 'awkward', 'not-really-subtitles.srt'), os.path.join(tmp, 'download.srt'))
            shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), os.path.join(tmp, 'Unrelated.srt'))
            self.assertEqual(watcher.poll(), [], 'nothing is handled until it has stopped growing')
            lines = watcher.poll()
            self.assertEqual(len(lines), 4, lines)
            text = '\n'.join(lines)
            self.assertIn('Low.Tide.2026.cs.srt: synced to Low.Tide.2026.wav', text)
            self.assertIn('Windows-1250', text)
            self.assertIn('garbled-twice.cs.srt: garbled letters turned back; saved as garbled-twice.cs.utf8.srt', text)
            self.assertIn('download.srt: not read. This is a web page', text)
            self.assertIn('Unrelated.srt: already in UTF-8', text)
            self.assertNotIn('here-before', text)
            synced = doc_at(os.path.join(tmp, 'Low.Tide.2026.cs.synced.srt'))
            self.assertEqual(synced['encoding']['encoding'], 'utf-8')
            for line, cue in zip(TRUTH, synced['cues']):
                self.assertLessEqual(abs(cue['start'] - line['start']), 150)
            with open(os.path.join(tmp, 'garbled-twice.cs.utf8.srt'), encoding='utf-8') as fh:
                self.assertIn('M\u00e1me zav\u0159eno.', fh.read())
            self.assertEqual(watcher.poll(), [], 'files the watcher wrote are not handled again')
            code, out = run('watch', tmp, '--interval', '0', '--rounds', '2')
            self.assertEqual(code, 0)
            self.assertIn('Press Ctrl+C to stop.', out)

    def test_no_em_dashes_anywhere_in_the_python_code(self):
        for folder in (os.path.join(ROOT, 'oncue'), HERE):
            for name in os.listdir(folder):
                if name.endswith(('.py', '.js', '.txt')):
                    with open(os.path.join(folder, name), encoding='utf-8') as fh:
                        self.assertNotIn('\u2014', fh.read(), name)


@unittest.skipUnless(FFMPEG, 'ffmpeg is not installed, so films other than WAV cannot be read')
class FilmsThroughFfmpeg(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='oncue-film-')
        cls.film = os.path.join(cls.tmp, 'Low.Tide.2026.mp4')
        cls.silent = os.path.join(cls.tmp, 'silent.mp4')
        wav = os.path.join(SAMPLES, 'Low.Tide.2026.wav')
        subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', wav, '-f', 'lavfi', '-i', 'color=c=black:s=64x64:r=5', '-shortest',
                        '-c:v', 'mpeg4', '-c:a', 'aac', '-b:a', '64k', cls.film], check=True)
        subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-f', 'lavfi', '-i', 'color=c=black:s=64x64:r=5', '-t', '2', '-c:v', 'mpeg4',
                        cls.silent], check=True)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def streams(self, path):
        done = subprocess.run([FFMPEG, '-hide_banner', '-nostdin', '-i', path], capture_output=True, text=True)
        return re.findall(r'Stream #0:\d+(?:\[\w+\])?(?:\((\w+)\))?: (\w+): (\w+)', done.stderr)

    def test_the_sound_of_a_film_is_heard_through_ffmpeg(self):
        act = media.speech_activity_of(self.film)
        self.assertAlmostEqual(act['durationMs'], sound()['durationMs'], delta=500)
        en = read('Low.Tide.2026.en.srt')
        r = M.find_sync(en['cues'], act)
        self.assertEqual((r['a'], r['confidence']), (1, 'high'))
        for line, cue in zip(TRUTH, M.apply_linear(en['cues'], r['a'], r['b'])):
            self.assertLessEqual(abs(cue['start'] - line['start']), 100)

    def test_plain_reasons_for_films_with_no_sound_and_no_ffmpeg(self):
        with self.assertRaisesRegex(media.MediaError, 'no sound track'):
            media.speech_activity_of(self.silent)
        with self.assertRaisesRegex(media.MediaError, 'ffmpeg is needed'):
            media.speech_activity_of(self.film, ffmpeg=None)
        with self.assertRaisesRegex(media.MediaError, 'could not be found'):
            media.speech_activity_of(os.path.join(self.tmp, 'missing.mkv'))
        self.assertEqual(media.speech_activity_of(os.path.join(SAMPLES, 'Low.Tide.2026.wav'), ffmpeg=None)['frames'], sound()['frames'])

    def test_sync_command_names_the_result_after_the_film(self):
        subs = os.path.join(self.tmp, 'downloaded.srt')
        shutil.copy(os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), subs)
        code, out = run('sync', subs, '--to', self.film)
        self.assertEqual(code, 0, out)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'Low.Tide.2026.en.srt')))
        code, out = run('sync', subs, '--to', self.silent)
        self.assertEqual(code, 1)
        self.assertIn('no sound track', out)

    def test_subtitles_go_into_a_copy_of_the_film_with_language_tags(self):
        en, cs = os.path.join(SAMPLES, 'Low.Tide.2026.en.srt'), os.path.join(SAMPLES, 'Low.Tide.2026.cs.srt')
        ass = os.path.join(SAMPLES, 'awkward', 'low-tide.styled.ass')
        mkv = os.path.join(self.tmp, 'with.mkv')
        path, tracks = media.mux(self.film, [en, ass, cs], mkv)
        self.assertEqual([t[1] for t in tracks], ['eng', 'eng', 'cze'])
        subs = [s for s in self.streams(path) if s[1] == 'Subtitle']
        self.assertEqual(subs, [('eng', 'Subtitle', 'subrip'), ('eng', 'Subtitle', 'ass'), ('cze', 'Subtitle', 'subrip')])
        czech = subprocess.run([FFMPEG, '-nostdin', '-v', 'error', '-i', path, '-map', '0:s:2', '-f', 'srt', '-'], capture_output=True)
        self.assertIn('Po\u0159\u00e1d je uv\u00e1zan\u00fd', czech.stdout.decode('utf-8'))
        code, out = run('mux', self.film, en, cs)
        self.assertEqual(code, 0, out)
        mp4 = os.path.join(self.tmp, 'Low.Tide.2026.subtitled.mp4')
        self.assertEqual([s for s in self.streams(mp4) if s[1] == 'Subtitle'], [('eng', 'Subtitle', 'mov_text'), ('ces', 'Subtitle', 'mov_text')])
        code, out = run('mux', self.film, en)
        self.assertEqual(code, 1)
        self.assertIn('already exists', out)
        with self.assertRaisesRegex(media.MediaError, 'replace one of the files'):
            media.mux(self.film, [en], self.film, force=True)


if __name__ == '__main__':
    unittest.main()
